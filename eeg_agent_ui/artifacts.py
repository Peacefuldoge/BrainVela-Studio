"""Constrain downloads to authorized outputs and preserve their original identity."""

from __future__ import annotations

from pathlib import Path

from eeg_agent.reproducibility import sha256_file

ARTIFACTS = {
    "output_npz": ".npz",
    "report_html": ".html",
    "summary_json": ".json",
    "features_npz": ".npz",
    "transform_npz": ".npz",
    "matrix_npz": ".npz",
    "output_csv": ".csv",
    "quality_comparison_html": ".html",
    "quality_comparison_csv": ".csv",
    "quality_comparison_json": ".json",
    "output_metadata_json": ".json",
    "batch_metadata_json": ".json",
    "manifest_json": ".json",
    "provenance_json": ".json",
    "manifest": ".json",
}


def allowed(root, path, suffix):
    root = Path(root).resolve()
    p = Path(path).resolve(strict=True)
    if (
        not p.is_file()
        or not p.is_relative_to(root)
        or p.suffix.lower() != suffix
        or p.relative_to(root).parts[0].casefold() in {"uploads", ".cache"}
    ):
        raise ValueError("文件不在工作区的可下载目录中")
    return p


def candidates(result):
    """A missing file keeps its slot, even after a different file is removed."""
    values = [
        (key, result.get("archived_" + key, result.get(key)), suffix)
        for key, suffix in ARTIFACTS.items()
    ]
    values.extend(
        (f"figure_{i}", p, ".png") for i, p in enumerate(result.get("generated_figures") or [])
    )
    seen = set()
    for key, path, suffix in values:
        if not path or (str(path), suffix) in seen:
            continue
        seen.add((str(path), suffix))
        yield key, path, suffix


def bind_artifacts(root, result):
    """Reuse Core digests and capture any remaining artifacts when archiving."""
    hashes = dict(result.get("artifact_sha256") or {})
    for key, value, suffix in candidates(result):
        if key not in hashes:
            try:
                hashes[key] = sha256_file(allowed(root, value, suffix))
            except (OSError, ValueError, TypeError):
                # Never start trusting a new file that appears later in this slot.
                hashes[key] = ""
    return {**result, "artifact_sha256": hashes} if hashes else result


def verified(root, result, key, value=None, suffix=None):
    path = allowed(
        root, value or result.get("archived_" + key, result.get(key)), suffix or ARTIFACTS[key]
    )
    expected = (result.get("artifact_sha256") or {}).get(key)
    if expected is not None and sha256_file(path) != expected:
        raise ValueError("结果文件已改变，请核对来源并重新运行。")
    return path


def artifact_slots(root, result):
    paths = []
    for key, value, suffix in candidates(result):
        try:
            paths.append(verified(root, result, key, value, suffix))
        except (OSError, ValueError, TypeError):
            paths.append(None)
    return paths


def artifact_at(root, result, index):
    if type(index) is not int or index < 0:
        raise ValueError("产物不可用，请刷新结果")
    for slot, (key, value, suffix) in enumerate(candidates(result)):
        if slot == index:
            try:
                return verified(root, result, key, value, suffix)
            except (OSError, ValueError, TypeError) as exc:
                raise ValueError("产物已改变或不可用，请刷新结果") from exc
    raise ValueError("产物不可用，请刷新结果")
