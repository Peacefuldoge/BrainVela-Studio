"""Present Core results and export only files referenced by an authorized result."""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile

from eeg_agent_ui import report
from eeg_agent_ui.artifacts import allowed, artifact_slots, verified
from eeg_agent_ui.records import output_dir
from eeg_agent_ui.workspace import encode


def files_for(root, result):
    return [p for p in artifact_slots(root, result) if p is not None]


def read_json(root, path):
    path = allowed(root, path, ".json")
    if path.stat().st_size > 64 * 1024**2:
        raise ValueError("清单过大，请直接下载 JSON")
    return json.loads(path.read_text(encoding="utf-8"))


def batch_files(root, data):
    from eeg_agent.batch import batch_outcome

    manifest = read_json(root, verified(root, data, "manifest_json"))
    if data.get("job_id") and data["job_id"] != manifest.get("job_id"):
        raise ValueError("批次清单与任务不匹配")
    return {
        "files": [{"source": name, **row} for name, row in manifest["files"].items()],
        "skipped": manifest.get("skipped", []),
        "snapshot": manifest.get("snapshot"),
        "outcome": batch_outcome(manifest),
    }


def present(root, row):
    result = row["result"]
    paths = artifact_slots(root, result)
    info = dict(
        row,
        files=[
            {"name": p.name, "index": i, "image": p.suffix.lower() == ".png", "bytes": p.stat().st_size}
            for i, p in enumerate(paths)
            if p is not None
        ],
    )
    if None in paths:
        info["file_warning"] = (
            f"{paths.count(None)} 份产物已变动、缺失或不在输出目录内，无法下载。历史读数保留。"
        )
    if row.get("status") == "failed":
        return info
    try:
        if row.get("tool") == "transform_eeg":
            from eeg_agent_ui.transform_results import plots

            info["result"] = dict(result, plots=plots(root, result))
        if row.get("tool") == "batch_preprocess":
            info["batch"] = batch_files(root, result)
        if row.get("tool") == "extract_features":
            info["units"] = read_json(root, verified(root, result, "manifest_json"))["feature_units"]
        if row.get("tool") == "compare_eeg_quality":
            info["paired"] = result
        elif result.get("qc_snapshot"):
            info["paired"] = result["qc_snapshot"]
        elif result.get("quality_comparison_json") and result.get("output_npz"):
            from eeg_agent.quality_reports import read_verified_reports

            _, info["paired"], _ = read_verified_reports(allowed(root, result["output_npz"], ".npz"))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        info["file_warning"] = f"伴随文件不可用，请检查输出目录。{exc}"
    return info


def read_arrays(root, result, key, fields):
    import numpy as np

    path = verified(root, result, key)
    with ZipFile(path) as archive:
        if sum(archive.getinfo(f"{name}.npy").file_size for name in fields) > 128 * 1024**2:
            raise ValueError("预览数据超过 128 MiB，请下载原始结果")
    with np.load(path, allow_pickle=False) as arrays:
        return [arrays[name] for name in fields]


def matrix(root, row, band):
    result = row["result"]
    if row["tool"] != "analyze_connectivity" or band not in result["metrics_by_band"]:
        raise ValueError("请先选择已有连接结果及其频段")
    values, names = read_arrays(root, result, "matrix_npz", ["fc_" + band, "channel_names"])
    if values.shape != (len(names), len(names)) or len(names) > 512:
        raise ValueError("矩阵形状不符或通道过多")
    return {
        "matrix": values.tolist(),
        "channels": names.astype(str).tolist(),
        "band": band,
        "method": result["method"],
        "estimator": result["estimator"],
    }


def distribution(root, row, feature):
    import numpy as np

    result = row["result"]
    if row["tool"] != "extract_features" or feature not in result["feature_names"]:
        raise ValueError("请选择已提取的特征")
    values, names, units = read_arrays(
        root, result, "features_npz", ["features", "feature_names", "feature_units"]
    )
    index = names.astype(str).tolist().index(feature)
    samples = values[..., index].ravel()
    valid = samples[np.isfinite(samples)]
    counts, edges = np.histogram(valid, bins=min(20, max(1, int(np.sqrt(valid.size)))))
    return {
        "feature": feature,
        "unit": str(units[index]),
        "counts": counts.tolist(),
        "edges": edges.tolist(),
        "missing": samples.size - valid.size,
    }


@contextmanager
def _archive(target):
    with TemporaryDirectory(dir=target.parent) as tmp:
        path = Path(tmp) / target.name
        with ZipFile(path, "x", compression=ZIP_DEFLATED) as archive:
            yield archive
        path.replace(target)


def transform_pair(root, rows):
    if len(rows) != 2 or not all(r["tool"] == "transform_eeg" and r["result"].get("transform_ref") for r in rows):
        return None
    from eeg_agent.transform_compare import compare_transforms

    return compare_transforms(root, *(r["result"]["transform_ref"] for r in rows))


def export_bundle(root, rows, *, get_view=None):
    """Package HTML with relative figure links, parameters and derived tables.

    Raw uploads and recording NPZs are excluded. Transform bundles contain
    the selected segment and complete coefficients. Manifests can include local paths.
    """
    if not 1 <= len(rows) <= 50:
        raise ValueError("请选择 1 至 50 项结果")
    target = output_dir(root, "reports") / f"EEG-{uuid.uuid4().hex[:12]}.zip"
    parts = [report.HEAD]
    with _archive(target) as z:
        if comparison := transform_pair(root, rows):
            parts.append(report.transform_delta(comparison))
            z.writestr("comparison.json", encode(comparison))
            parts.append('<a href="comparison.json">对比数据</a>')
        for row in rows:
            folder = f"result-{int(row['id'])}"
            parts.append(
                f"<section><h2>#{int(row['id'])} · {escape(row['title'])}</h2>"
                f"<p>{escape(Path(row['source'] or '').name)} · {escape(row['created'] or '')}</p>"
            )
            parts.append(report.summary(row))
            z.writestr(f"{folder}/result.json", encode(row))
            parts.append(f'<a href="{folder}/result.json">结果与参数</a>')
            transform = row.get("tool") == "transform_eeg" and row.get("status") != "failed"
            if transform:
                from eeg_agent_ui.transform_results import overview_png, plots

                charts = plots(root, row["result"])
                z.writestr(f"{folder}/overview.png", overview_png(row["result"], charts))
                parts.append(f'<img src="{folder}/overview.png" alt="信号变换">')
                parts.append("<p>" + escape(charts[1]["title"]) + " · CSV 对应主图，NPZ 包含所有数组。</p>")
            if row.get("tool") == "view":
                from eeg_agent_ui.views import plot_png

                signal = get_view(row)
                z.writestr(f"{folder}/view.png", plot_png(signal, row["parameters"]))
                parts.append(f'<img src="{folder}/view.png" alt="{escape(row["title"])}">')
                for warning in signal["warnings"]:
                    parts.append("<p>" + escape(warning) + "</p>")
            for p in artifact_slots(root, row["result"]):
                if p is None:
                    parts.append("<aside>一份伴随文件不可用，请核对输出目录。</aside>")
                    continue
                if p.suffix.lower() == ".npz" and not (
                    transform and p == verified(root, row["result"], "transform_npz")
                ):
                    continue
                dest = f"{folder}/{p.name}"
                z.write(p, dest)
                dest = quote(dest)
                if p.suffix.lower() == ".png":
                    parts.append(f'<img src="{escape(dest)}" alt="{escape(p.stem)}">')
                else:
                    parts.append(f'<a href="{escape(dest)}">{escape(p.name)}</a>')
            for label, key in (("参数", "parameters"), ("结果", "result")):
                text = json.dumps(row[key], indent=2, ensure_ascii=False, default=str)
                parts.append(f"<details><summary>{label}</summary><pre>{escape(text)}</pre></details>")
            parts.append("</section>")
        z.writestr("index.html", "".join(parts) + "</body></html>")
    return target
