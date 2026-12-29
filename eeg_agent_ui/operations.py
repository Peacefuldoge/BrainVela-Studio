"""Translate trusted workspace selections into validated Core invocations."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass

from eeg_agent import review_preprocessing

from eeg_agent_ui import outputs
from eeg_agent_ui.catalog import APPROVAL, NUMERIC_INPUTS, PLOT_GROUPS, TITLES
from eeg_agent_ui.records import data_path, fingerprint
from eeg_agent_ui.workspace import json_value


def parameters(session, tool, values, source=None, settings=None):
    if tool not in TITLES or tool not in session.tools.registry:
        raise ValueError("当前 Core 不支持此操作")
    if not isinstance(values, dict):
        raise ValueError("参数应为对象")  # noqa: TRY004 - bad request payload
    values = dict(values)
    spec = session.tools.registry[tool]
    if tool == "batch_preprocess":
        values["source_dir"] = str(data_path(session, values.get("source_dir", "."), directory=True))
    elif tool != "lookup_eeg_evidence":
        if not source or "source" in values:
            raise ValueError("请先选择记录，参数不能更改当前输入")
        if tool == "visualize_eeg":
            plots = values.get("plots", "default")
            if plots not in ("all", "default"):
                names = [x.strip() for x in plots.split(",") if x.strip()]
                allowed = {name for group in PLOT_GROUPS.values() for name in group}
                if not names or not set(names) <= allowed:
                    raise ValueError("请至少选择一个可用图种")
                values["plots"] = ",".join(dict.fromkeys(names))
        for k, v in (settings or {}).items():
            if k in NUMERIC_INPUTS and k in spec.args.model_fields:
                if tool == "transform_eeg" and values.get(k) not in (None, v):
                    raise ValueError("变换须沿用当前输入设置，请在记录信息中调整")
                if values.get(k) is None:
                    values[k] = v
        values["source"] = str(source)
    return spec.args.model_validate(values).model_dump(mode="json", exclude_none=tool == "transform_eeg")


@dataclass
class Review:
    """Private, single-use ticket. Never trust the browser to return the reviewed arguments."""

    ctx: str
    data: dict
    proof: object
    created: float
    pending: dict | None = None

    def check(self, session, ctx, ticket):
        if self.ctx != ctx or self.data["ticket"] != ticket or time.monotonic() - self.created > 600:
            raise ValueError("确认已过期，请重新预览")
        if self.pending is not None:
            run = session.get_run(self.pending["thread_id"])
            if (
                run["status"] != "awaiting_approval"
                or run["pending"] != self.pending["pending"]
                or run["updated_at"] != self.pending["updated_at"]
            ):
                raise ValueError("审批内容已改变，请刷新任务")
        if self.data["tool"] == "preprocess_eeg":
            if self.proof != fingerprint(session, self.data["params"]):
                raise ValueError("数据文件已改变，请重新预览")
        elif self.pending is not None:
            from eeg_agent.batch import preview_batch

            if preview_batch(session.tools, **self.data["params"])["snapshot"] != self.proof:
                raise ValueError("批次已改变，请重新预览")


def prepare(session, ctx, tool, params, *, pending=None, retry=False):
    from eeg_agent.science import effective_window

    if tool not in APPROVAL:
        raise ValueError("此操作不需要预处理确认")
    params = dict(params)
    review = {"tool": tool, "ticket": uuid.uuid4().hex, "params": params, "retry": retry}
    if tool == "batch_preprocess":
        from eeg_agent.batch import preview_batch

        plan = preview_batch(session.tools, **params)
        params["preprocessing"] = plan["preprocessing"]
        params["source_dir"] = plan["dataset_root"]
        review.update(plan=plan, warnings=plan["warnings"])
        proof = plan["snapshot"]
    else:
        report = review_preprocessing(params, input_sfreq=params.get("input_sfreq"))
        if report.errors:
            raise ValueError(" ".join(report.errors))
        proof = fingerprint(session, params)
        review.update(warnings=list(report.warnings), files=proof)
        if str(params["source"]).lower().endswith(".raw"):
            from eeg_agent.egi import check_egi

            if check_egi(params["source"])["unit_assumed"]:
                review["warnings"].append("EGI 缺少标定，当前按每计数 1 µV 读取，请核对采集设置。")
    review["effective"] = effective_window(
        params["preprocessing"] if tool == "batch_preprocess" else params
    )
    if pending is not None:
        review["thread"] = pending["thread_id"]
        review["version"] = pending["updated_at"]
        review["round"] = pending["pending"][0].get("edit_round", 0)
    return Review(ctx, review, proof, time.monotonic(), pending)


def register_batch(db, project, root, result, params):
    pairs = []
    for entry in outputs.batch_files(root, result)["files"]:
        output = None
        if entry.get("output_npz") and entry["status"] == "completed":
            output = outputs.allowed(root, entry["output_npz"], ".npz")
        pairs.append((entry["source"], output, entry.get("output_sha256")))
    settings = {
        key: value
        for key, value in params.get("preprocessing", {}).items()
        if key in NUMERIC_INPUTS and value is not None
    }
    db.remember_batch(project, pairs, settings)


def invoke(desk, tool, params, *, review=None, related_id=None):
    """Persist progress even if the browser disconnects before the last response."""
    db, session, project = desk.db, desk.session, desk.project
    root = session.output_root
    run_id = uuid.uuid4().hex
    source = (
        (params.get("source_dir") or params.get("source") or "")
        if tool != "lookup_eeg_evidence"
        else session.current_file or ""
    )
    if tool == "compare_recordings":
        source = params["sources"][0]
    if related_id is not None:
        if tool != "lookup_eeg_evidence":
            raise ValueError("仅允许将检索证据关联到结果")
        linked = db.result(project, related_id)
        if linked["tool"] == "lookup_eeg_evidence":
            raise ValueError("请选择要核查的分析结果")
        source = linked["source"]
    db.start_job(run_id, session.session_id, source, tool, params)

    def progress(event):
        desk.live = {"title": TITLES[tool], "progress": event}
        db.progress(run_id, event)

    try:
        desk.live = {"title": TITLES[tool]}
        if tool in APPROVAL and not review:
            raise ValueError("需要先确认处理参数")
        if tool == "batch_preprocess":
            from eeg_agent.batch import preprocess_dataset

            result = preprocess_dataset(
                session.tools,
                **params,
                progress=progress,
                snapshot=review.proof,
                retry_failed=review.data["retry"],
            )
        elif tool == "preprocess_eeg":
            result = session.tools.invoke(tool, params, input_proof=review.proof)
        elif tool == "compare_recordings":
            from eeg_agent.preview import compare_recordings

            result = compare_recordings(session.tools, **params)
        else:
            result = session.tools.invoke(tool, params)
        if tool == "lookup_eeg_evidence":
            # Avoid duplicating raw retrieved documents and connection details in UI archives.
            result = {k: v for k, v in result.items() if k not in {"hits", "rag_base_url"}}
        result = json_value(result)
        status = (
            "partial_failure"
            if result.get("status") == "partial_failure" or result.get("skipped_plots")
            else "completed"
        )
        title = TITLES[tool]
        if tool == "lookup_eeg_evidence":
            title += " · " + params["query"][:30]
        if tool == "analyze_connectivity":
            title += " · " + params["method"]
        result_id = db.save_result(
            project,
            title,
            source,
            result,
            session_id=session.session_id,
            run_id=run_id,
            tool=tool,
            parameters=params,
            status=status,
            related_id=related_id,
        )
        if tool == "batch_preprocess":
            register_batch(db, project, root, result, params)
        if result.get("output_npz"):
            target = outputs.allowed(root, result["output_npz"], ".npz")
            db.remember_file(
                project,
                target,
                parent=source,
                kind="windowed",
                output_sha256=(result.get("artifact_sha256") or {}).get("output_npz"),
            )
            if session is desk.session:
                session.select_output(source, target)
                desk.refresh()
        if tool == "inspect_eeg" and desk.record and desk.record["path"] == source:
            desk.record.update(
                {
                    k: result[k]
                    for k in (
                        "n_channels",
                        "sfreq",
                        "channels",
                        "annotation_count",
                        "duration_seconds",
                        "channels_assumed",
                    )
                    if k in result
                }
            )
            if "shape" in result:
                desk.record.setdefault("shape", result["shape"])
        db.finish_job(run_id, status, result_id=result_id)
    except Exception as exc:
        db.finish_job(run_id, "failed", error=str(exc))
        raise
    finally:
        desk.live = {}
    return outputs.present(root, db.result(project, result_id))
