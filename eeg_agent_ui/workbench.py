"""Stateful, per-browser adapter shared by the Chainlit app and offline tests."""

from __future__ import annotations

import uuid
from pathlib import Path
from threading import Lock

from eeg_agent import STRATEGIES, SUPPORTED_RAW
from eeg_agent.transform_catalog import transform_catalog

from eeg_agent_ui import catalog, counts, operations, outputs, records, views
from eeg_agent_ui.message_markup import markup
from eeg_agent_ui.local_models import CLOUD_MODELS, DEEPSEEK, cloud_ready, discover, is_cloud, local_endpoint
from eeg_agent_ui.workspace import Workspace, json_value


def _title(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 100:
        raise ValueError("请输入 1 至 100 个字符的名称")
    return value.strip()


class Workbench:
    def __init__(self, factory, root=None):
        self.factory = factory
        self.lock = Lock()
        self.mode = "chat"
        self.live = {}
        seed = factory() if root is None else None
        self.db = Workspace(root or seed.output_root)
        sid = self.db.last_chat()
        try:
            initial = factory(sid) if sid else seed or factory()
        except ValueError:
            # A workspace index can outlive a replaced Core database.
            initial = seed or factory()
        self.db.attach(initial.session_id, "未分组", "默认对话")
        for row in initial.list_sessions(limit=200):
            self.db.attach(row["session_id"], "未分组", row["session_id"])
        self.activate(initial)

    @property
    def project(self):
        return self.chat["project"]

    @property
    def enabled(self):
        return catalog.available(self.session, self.record)

    def still_current(self):
        saved = self.session.store.get(self.session.session_id)
        return (self.session.current_file == saved["current_file"]
                and self.session.model_name == saved["model"] and self.session.base_url == saved["base_url"])

    def refresh(self):
        self.ctx = uuid.uuid4().hex
        self.review = None
        source = self.session.current_file
        self.record = None
        if source:
            self.db.remember_file(self.project, source)
            self.record = records.describe(self.session, self.db.file(self.project, source))
            self.db.remember_file(self.project, source, kind=self.record["kind"])

    def activate(self, session):
        self.session = session
        self.chat = self.db.chat(session.session_id)
        self.db.activate(session.session_id)
        self.refresh()

    def select(self, source):
        resolved = self.session.tools._resolve(source, suffix=records.extensions(source))
        self.session.set_file(resolved)
        self.refresh()

    def upload(self, items):
        target = records.copy_upload(self.session.output_root, items)
        self.select(target)
        return target

    def snapshot(self):
        s = self.session
        jobs = self.db.jobs(self.project)
        runs = []
        for r in s.list_runs():
            run = {
                k: r.get(k)
                for k in (
                    "thread_id",
                    "task",
                    "input_file",
                    "strategy",
                    "status",
                    "error",
                    "pending",
                    "updated_at",
                    "session_id",
                )
            }
            if run["status"] == "running":
                run["active"] = s.store.run_is_active(run["thread_id"])
                if not run["active"]:
                    run["status"] = "interrupted"
            # A completed graph can have failed scientific steps. A terminal
            # failure with a final manifest has no pending checkpoint to replay.
            run["resumable"] = run["status"] == "interrupted" or (
                run["status"] == "failed" and not r.get("manifest") and bool(s.checkpoint)
            )
            runs.append(run)
        return json_value(
            {
                "ctx": self.ctx,
                "session": s.session_id,
                "project": self.project,
                "chat": self.chat["title"],
                "projects": self.db.projects(),
                "chats": self.db.chats(self.project),
                "files": [records.label_file(s, f) for f in self.db.files(self.project)],
                "results": self.db.results(self.project),
                "jobs": jobs,
                "runs": runs,
                "mode": self.mode,
                "strategy": s.strategy,
                "strategies": list(STRATEGIES),
                "model": s.model_name,
                "provider": "deepseek" if is_cloud(s.base_url) else "configured",
                "cloud_models": CLOUD_MODELS,
                "cloud_ready": cloud_ready(),
                "history": [
                    {**m, "markup": markup(m["content"])} for m in s.get_history(limit=30)
                ],
                "rag": s.rag_enabled,
                "record": self.record,
                "source": s.current_file or "",
                "enabled": self.enabled,
                "titles": catalog.TITLES,
                "defaults": catalog.defaults(s),
                "plots": catalog.PLOT_GROUPS,
                "transforms": transform_catalog(sample_domain=bool(self.record and self.record["kind"] == "counts")),
                "samples": records.SAMPLES,
                "extensions": sorted(SUPPORTED_RAW | {".gz", ".txt"}),
                "data_root": str(s.data_root),
            }
        )

    def artifact(self, result_id, index):
        from eeg_agent_ui.artifacts import artifact_at

        row = self.db.result(self.project, result_id)
        return artifact_at(self.session.output_root, row["result"], index)

    def bundle(self, ids):
        if not isinstance(ids, list) or not 1 <= len(ids) <= 50:
            raise ValueError("请选择 1 至 50 项结果")
        project = self.project
        return outputs.export_bundle(
            self.session.output_root,
            [self.db.result(project, i) for i in dict.fromkeys(ids)],
            get_view=self._saved_signal,
        )

    def _require_current(self):
        if not self.record or self.record.get("error"):
            raise ValueError("请先选择有效的 EEG 记录")
        if (
            not self.still_current()
            or records.stamp(self.session.current_file, self.session) != self.record["stamp"]
            or self.db.file(self.project, self.session.current_file)["settings"]
            != self.record["settings"]
        ):
            raise ValueError("当前记录已改变，请刷新后重试")
        if self.record.get("output_sha256") or self.record.get("sample"):
            records.verified_path(self.session, self.record)
        if self.record.get("digest") and self.record["kind"] == "counts":
            from eeg_agent.reproducibility import sha256_file

            if sha256_file(Path(self.session.current_file)) != self.record["digest"]:
                raise ValueError("计数文件已更改，请重新打开")

    def _parse(self, tool, params):
        if tool not in self.enabled:
            raise ValueError("当前记录或服务不支持此操作")
        if tool not in ("batch_preprocess", "lookup_eeg_evidence"):
            self._require_current()
        return operations.parameters(
            self.session,
            tool,
            params,
            self.session.current_file,
            self.record["settings"] if self.record else None,
        )

    def _signal(self, p):
        from eeg_agent.preview import signal_preview

        self._require_current()
        options = {
            k: p[k]
            for k in ("window", "channels", "max_windows", "max_points", "zoom", "offset")
            if k in p
        }
        return signal_preview(
            self.session.tools, self.session.current_file, **self.record["settings"], **options
        )

    def _pin_view(self, view):
        self._require_current()
        parsed = views.View.model_validate(view)
        proof = records.view_fingerprint(self.session, self.session.current_file)
        signal = self._signal(view)
        params = parsed.checked(signal)
        title = f"{views.LABELS[parsed.tab]} · 窗 {signal['window'] + 1} · {parsed.channel}"
        self._require_current()
        if len(proof) > 1 and proof != records.view_fingerprint(
            self.session, self.session.current_file
        ):
            raise ValueError("配套文件已更改，请刷新后重试")
        self.db.save_result(
            self.project,
            title,
            self.session.current_file,
            {
                "stamp": self.record["stamp"],
                "settings": self.record["settings"],
                "sha256": proof[0]["sha256"],
                "companions": proof[1:],
                "warnings": signal["warnings"],
                "sfreq": signal["sfreq"],
                "source_unit": signal["source_unit"],
                "unit_assumed": signal["unit_assumed"],
            },
            session_id=self.session.session_id,
            tool="view",
            parameters=params,
            pinned=True,
        )

    def _saved_signal(self, row):
        from eeg_agent.preview import signal_preview

        info = self.db.file(row["project"], row["source"])
        path = records.verified_path(self.session, info)
        saved = row["result"]
        proof = records.view_fingerprint(self.session, path)
        if (
            saved["stamp"] != records.stamp(path, self.session)
            or saved["settings"] != info["settings"]
            or (saved.get("sha256") and saved["sha256"] != proof[0]["sha256"])
            or saved.get("companions", []) != proof[1:]
        ):
            raise ValueError("来源文件或输入参数已更改，无法复现固定视图")
        p = views.View.model_validate(row["parameters"])
        signal = signal_preview(
            self.session.tools,
            path,
            window=p.window,
            channels=p.channels,
            zoom=p.zoom,
            offset=p.offset,
            max_windows=p.max_windows,
            **info["settings"],
        )
        if len(proof) > 1 and proof != records.view_fingerprint(self.session, path):
            raise ValueError("配套文件已更改，无法复现固定视图")
        row["parameters"] = p.checked(signal)
        return signal

    def _pair(self, ids):
        if not isinstance(ids, list) or len(ids) != 2 or ids[0] == ids[1]:
            raise ValueError("请选择两项不同的结果")
        pair = []
        for identity in ids:
            row = self.db.result(self.project, identity)
            if row["tool"] == "view":
                row["signal"] = self._saved_signal(row)
                pair.append(row)
            else:
                pair.append(outputs.present(self.session.output_root, row))
        if comparison := outputs.transform_pair(self.session.output_root, pair):
            pair[0]["transform_comparison"] = comparison
        return pair

    def _result(self, row):
        if row["tool"] == "view":
            signal = self._saved_signal(row)
            self.select(row["source"])
            return {"view": row["parameters"], "signal": signal}
        return {"detail": outputs.present(self.session.output_root, row)}

    def _review_agent(self, thread):
        self.review = None
        s = self.session
        run = s.get_run(thread)
        if run["status"] != "awaiting_approval" or len(run["pending"] or []) != 1:
            raise ValueError("当前任务没有可审批的单步操作")
        request = run["pending"][0]
        tool = request["tool"]
        args = dict(request["arguments"])
        source = args.pop("source", None)
        if source == "$input":
            source = run["input_file"]
        if source:
            source = s.tools._resolve(source, suffix=SUPPORTED_RAW)
        params = operations.parameters(s, tool, args, source)
        self.review = operations.prepare(s, self.ctx, tool, params, pending=run)
        if request.get("previous_arguments") is not None:
            from eeg_agent.execution import tool_arguments

            old = tool_arguments(s.tools, tool, request["previous_arguments"])
            current = self.review.data["params"]

            def flat(values):
                return {
                    **{k: v for k, v in values.items() if k != "preprocessing"},
                    **values.get("preprocessing", {}),
                }

            before = flat(old)
            self.review.data["changes"] = {
                k: [before.get(k), v] for k, v in flat(current).items() if before.get(k) != v
            }
        return self.review.data

    def _consume(self, events):
        stream = {"title": "助手正在处理", "text": ""}
        self.live = stream
        record = None
        try:
            for ev in events:
                kind = ev["type"]
                if kind == "token":
                    stream["text"] += ev["text"]
                elif kind == "tool_progress":
                    stream["progress"] = ev["data"]
                elif kind == "node_started":
                    stream["title"] = ev["node"]
                elif kind == "run_finished":
                    record = ev["record"]
                    self.sync_agent(record)
        finally:
            self.live = {}
        if record and record["status"] == "awaiting_approval":
            return {"review": self._review_agent(record["thread_id"])}
        answer = record["answer"] if record else stream["text"]
        return {"answer": answer, "markup": markup(answer)}

    def sync_agent(self, record):
        self.db.archive_agent(record)
        for step in record.get("trace", []):
            if step.get("tool") == "batch_preprocess" and step.get("result", {}).get("manifest_json"):
                project = self.db.chat(record["session_id"])["project"]
                try:
                    operations.register_batch(
                        self.db,
                        project,
                        self.session.output_root,
                        step["result"],
                        step.get("arguments", {}),
                    )
                except (OSError, ValueError, KeyError):
                    # A missing manifest is still represented by the archived result and warning.
                    pass
        if record["session_id"] == self.session.session_id:
            self.refresh()

    def _confirm(self, payload):
        review, self.review = self.review, None
        if review is None:
            raise ValueError("没有待确认的操作，请重新预览")
        if review.data["tool"] == "preprocess_eeg" and not review.pending:
            self._require_current()
        review.check(self.session, self.ctx, payload["ticket"])
        if review.pending:
            return self._consume(
                self.session.resume_run(
                    review.data["thread"],
                    approved=True,
                    input_proof=review.proof,
                    expected_updated_at=review.data["version"],
                )
            )
        return {
            "detail": operations.invoke(self, review.data["tool"], review.data["params"], review=review)
        }

    def _retry(self, p):
        job = self.db.job(self.project, p["id"])
        if job["tool"] != "batch_preprocess" or job["status"] == "running":
            raise ValueError("请选择已停止的批次")
        params = self._parse("batch_preprocess", job["parameters"])
        self.review = operations.prepare(self.session, self.ctx, "batch_preprocess", params, retry=True)
        prior = job["progress"].get("manifest_json")
        if job["result_id"]:
            prior = self.db.result(self.project, job["result_id"])["result"]["manifest_json"]
        if not prior or prior != self.review.data["plan"]["manifest_json"]:
            self.review = None
            raise ValueError("批次来源或参数已变化，请重新预览并运行")
        return self.review.data

    def dispatch(self, payload, *, uploads=None):
        """The browser sends choices, never a trusted session, tool call or filesystem result."""
        op = payload["op"]
        if op == "models":
            if payload.get("ctx") != self.ctx:
                raise ValueError("对话已切换，请刷新")
            return discover(local_endpoint(self.session.base_url))
        if op == "live":
            live = json_value(self.live)
            if live.get("text"):
                live["markup"] = markup(live["text"])
            return live
        if not self.lock.acquire(blocking=False):
            raise ValueError("当前操作正在执行，请稍候")
        try:
            if op != "sync" and payload.get("ctx") != self.ctx:
                raise ValueError("项目或记录已切换，请刷新工作区")
            return json_value(self._dispatch(op, payload, uploads))
        finally:
            self.live = {}
            self.lock.release()

    def _dispatch(self, op, p, uploads):
        s = self.session
        response = {}
        params = p.get("params", {})
        if op == "sync":
            if not self.still_current():
                self.activate(self.factory(s.session_id))
            elif p.get("reload"):
                self.refresh()
        elif op == "browse":
            return {
                "directory": records.browse(
                    s, p.get("path", "."), page=p.get("page", 0), query=p.get("query", "")
                )
            }
        elif op in ("new_project", "new_chat"):
            name = _title(p.get("name"))
            if op == "new_project" and name in self.db.projects():
                raise ValueError("项目名称已存在")
            created = self.factory()
            self.db.attach(
                created.session_id,
                name if op == "new_project" else self.project,
                "项目讨论" if op == "new_project" else name,
            )
            self.activate(created)
        elif op == "project":
            sid = self.db.last_chat(_title(p["name"]))
            if not sid:
                raise ValueError("该项目没有有效对话")
            self.activate(self.factory(sid))
        elif op == "chat":
            if self.db.chat(p["id"])["project"] != self.project:
                raise ValueError("对话不属于当前项目")
            self.activate(self.factory(p["id"]))
        elif op == "open":
            self.select(records.data_path(s, p["path"]))
        elif op == "file":
            self.select(self.db.file(self.project, p["path"])["path"])
        elif op == "upload" and uploads:
            self.upload(uploads)
        elif op == "demo":
            self.select(records.example(s.output_root, p["name"]))
        elif op in ("count_segment", "calibrate"):
            self._require_current()
            if self.record["kind"] != "counts":
                raise ValueError("请先打开三列计数文件")
            path = records.verified_path(s, self.record)
            digest, values = counts.read(path, self.record["digest"])
            if op == "count_segment":
                return {"segment": counts.segment(values, p["page"])}
            from eeg_agent.reproducibility import sha256_file

            calibration = counts.Calibration.model_validate(params)
            target = calibration.save(
                records.output_dir(s.output_root, "uploads", uuid.uuid4().hex),
                digest,
                values,
            )
            self.db.remember_file(
                self.project, target, parent=path, output_sha256=sha256_file(target)
            )
            self.select(target)
        elif op == "configure":
            if self.record and (
                self.record.get("kind") == "windowed" or self.record.get("output_sha256")
            ):
                raise ValueError("只有连续信号可手动配置输入参数。分窗记录请核对源文件中的元数据。")
            if not s.current_file or Path(s.current_file).suffix.lower() not in {
                ".npy",
                ".npz",
                ".mat",
            }:
                raise ValueError("只有数值文件需要设置输入信息")
            settings = records.numeric_settings(s, s.current_file, params)
            self.db.remember_file(self.project, s.current_file, settings=settings)
            self.refresh()
        elif op == "signal":
            return {"signal": self._signal(p)}
        elif op == "transform_info":
            from eeg_agent.transforms import transform_info

            self._require_current()
            if "transform_eeg" not in self.enabled:
                raise ValueError("请先选择有效的 EEG 记录或三列计数文件")
            return {"info": transform_info(s.tools, s.current_file, **self.record["settings"])}
        elif op == "pin_view":
            self._pin_view(p["view"])
        elif op == "pin":
            self.db.pin(self.project, p["id"], bool(p["pinned"]))
        elif op == "result":
            response = self._result(self.db.result(self.project, p["id"]))
        elif op == "pair":
            return {"pair": self._pair(p["ids"])}
        elif op == "transform_plot":
            from eeg_agent_ui.transform_results import plots

            row = self.db.result(self.project, p["id"])
            if row["tool"] != "transform_eeg" or row["status"] != "completed" or p.get("plot") is None:
                raise ValueError("请选择已完成的变换结果")
            return {"plot": plots(s.output_root, row["result"], index=p["plot"],
                                  bounds=(p.get("xmin"), p.get("xmax")))[0]}
        elif op == "matrix":
            return {
                "matrix": outputs.matrix(
                    s.output_root, self.db.result(self.project, p["id"]), p["band"]
                )
            }
        elif op == "distribution":
            return outputs.distribution(
                s.output_root, self.db.result(self.project, p["id"]), p["feature"]
            )
        elif op == "compare":
            if not isinstance(p["sources"], list) or not 2 <= len(p["sources"]) <= 8:
                raise ValueError("请选择 2 至 8 份已分窗的记录")
            sources = [
                str(records.verified_path(s, self.db.file(self.project, path))) for path in p["sources"]
            ]
            response["detail"] = operations.invoke(
                self,
                "compare_recordings",
                {"sources": sources, "max_windows": p.get("max_windows", 32)},
            )
        elif op == "prepare":
            self.review = None
            tool = p["tool"]
            values = self._parse(tool, params)
            self.review = operations.prepare(s, self.ctx, tool, values)
            return {"review": self.review.data}
        elif op == "cancel":
            self.review = None
        elif op == "confirm":
            response = self._confirm(p)
        elif op == "retry":
            return {"review": self._retry(p)}
        elif op == "run":
            tool = p["tool"]
            if tool in catalog.APPROVAL:
                raise ValueError("请预览并确认处理参数")
            response["detail"] = operations.invoke(
                self, tool, self._parse(tool, params), related_id=p.get("related_id")
            )
        elif op == "settings":
            mode = p.get("mode", self.mode)
            if mode not in ("chat", "agent"):
                raise ValueError("未知助手模式")
            if "model" in p:
                if not hasattr(s, "set_model"):
                    raise ValueError("请更新至 BrainVela Core v0.5.1 后再切换模型")
                if p.get("provider") == "deepseek":
                    if p["model"] not in CLOUD_MODELS or not cloud_ready():
                        raise ValueError("请检查 DeepSeek 模型及服务端 API Key")
                    endpoint = DEEPSEEK
                else:
                    endpoint = local_endpoint(s.base_url)
                    available = discover(endpoint)
                    if p["model"] not in available["models"]:
                        raise ValueError(available.get("notice") or "本地模型不可用，请刷新列表")
                s.set_model(p["model"], base_url=endpoint)
            s.set_strategy(p.get("strategy", s.strategy))
            self.mode = mode
        elif op == "ask":
            if not self.still_current():
                raise ValueError("会话已在其他窗口更改，请刷新并确认模型")
            text = p["text"].strip()
            if not text or len(text) > 16000:
                raise ValueError("请输入 1 至 16000 字符的消息")
            if self.mode == "agent":
                self._require_current()
            response = self._consume(
                s.stream_agent(text, input_settings=self.record["settings"])
                if self.mode == "agent"
                else s.stream_chat(text)
            )
        elif op == "resume":
            run = s.get_run(p["id"])
            if run["status"] == "awaiting_approval":
                return {"review": self._review_agent(run["thread_id"])}
            response = self._consume(
                s.resume_run(run["thread_id"], expected_updated_at=run["updated_at"])
            )
        elif op == "reject":
            version = p.get("version")
            if not version and self.review and self.review.data.get("thread") == p["id"]:
                version = self.review.data.get("version")
            if not version:
                raise ValueError("请先刷新任务，核对要拒绝的操作")
            self.review = None
            response = self._consume(s.resume_run(p["id"], approved=False, expected_updated_at=version))
        elif op == "edit":
            run = s.get_run(p["id"])
            if (
                not self.review
                or not self.review.pending
                or run["pending"] != self.review.pending["pending"]
                or run["thread_id"] != self.review.data["thread"]
                or p.get("ticket") != self.review.data["ticket"]
            ):
                raise ValueError("审批已过期，请重新打开任务")
            if "source" in params or "source_dir" in params:
                raise ValueError("审批时不能更换输入")
            self.review.check(s, self.ctx, p["ticket"])
            response = self._consume(
                s.resume_run(
                    run["thread_id"], parameters=params, expected_updated_at=self.review.data["version"]
                )
            )
        elif op == "rag_health":
            if not s.rag_enabled:
                raise ValueError("知识库未配置，请设置 BRAINVELA_RAG_BASE_URL 后重启")
            return {"health": s.rag_client.health()}
        else:
            raise ValueError("不支持的工作台操作")
        response["state"] = self.snapshot()
        return response
