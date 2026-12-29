"""Safe recording selection, provenance checks and generated demonstration inputs."""

from __future__ import annotations

import shutil
import uuid
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from eeg_agent import SUPPORTED_RAW
from eeg_agent.lemon import raw_archive, unpack_lemon
from eeg_agent.reproducibility import (
    fingerprint_paths,
    sha256_file,
    source_bundle,
    source_paths,
)

from eeg_agent_ui import counts
from eeg_agent_ui.catalog import NUMERIC_INPUTS

SAMPLES = {
    "TDBRAIN": "synthetic_TDBRAIN.npz",
    "PRED_CT": "synthetic_PRED_CT.npz",
    "continuous": "synthetic_continuous.npz",
}
MAX_UPLOAD = 512 * 1024**2


def output_dir(root, *folders):
    path = Path(root).joinpath(*folders).resolve()
    if not path.is_relative_to(root):
        raise ValueError("输出目录超出工作区")
    path.mkdir(parents=True, exist_ok=True)
    return path


@lru_cache(maxsize=len(SAMPLES))
def _example_bytes(filename):
    """Keep expectations independent of editable copies under the output root."""
    if filename == SAMPLES["continuous"]:
        tmp = BytesIO()
        import numpy as np

        rng = np.random.default_rng(97)
        t = np.arange(250 * 16) / 250
        channels = ["Fp1", "Fp2", "F3", "F4", "C3", "C4", "P3", "P4", "O1", "O2"]
        data = np.stack(
            [
                6 * np.sin(2 * np.pi * (7 + c) * t)
                + 2 * np.sin(2 * np.pi * 10 * t)
                + rng.normal(0, 0.6, len(t))
                for c in range(len(channels))
            ]
        )
        np.savez_compressed(tmp, data=data, channel_names=channels, sfreq=250.0, data_unit="uV")
        return tmp.getvalue()
    return (Path(__file__).with_name("samples") / filename).read_bytes()


def _sample_status(root, path):
    """None for regular files, False for missing or changed sample copies."""
    if path.parent != root / "uploads" / "examples" or path.name not in SAMPLES.values():
        return None
    try:
        if path.is_symlink() or not path.is_file() or path.resolve() != path:
            return False
        expected = _example_bytes(path.name)
        return path.stat().st_size == len(expected) and path.read_bytes() == expected
    except (OSError, RuntimeError):
        return False


_CHANGED_SAMPLE = (
    "示例副本与内置数据不符，已保留原文件。请检查 uploads/examples，并将该副本移至其他位置后重开示例。"
)


def example(root, name):
    """Create the packaged demo once, without replacing an existing file."""
    if name not in SAMPLES:
        raise ValueError("未知示例")
    dest = output_dir(root, "uploads", "examples") / SAMPLES[name]
    if dest.parent != root / "uploads" / "examples" or dest.is_symlink():
        raise ValueError("示例路径无效")
    if not dest.exists():
        data = _example_bytes(dest.name)
        try:
            with dest.open("xb") as stream:
                stream.write(data)
        except FileExistsError:
            pass
    if not _sample_status(root, dest):
        raise ValueError(_CHANGED_SAMPLE)
    return dest


def import_lemon(root, src, name):
    uploads = output_dir(root, "uploads")
    dest = uploads / uuid.uuid4().hex
    with TemporaryDirectory(dir=uploads) as folder:
        path = Path(folder)
        header = unpack_lemon(src, path, name=name)
        dest.mkdir()
        for item in path.iterdir():
            item.rename(dest / item.name)
    return dest / header.name


def copy_upload(root, items):
    """Keep a format's sidecars together, never mix different upload attempts."""
    if not 1 <= len(items) <= 4:
        raise ValueError("请选择一条记录和它的配套文件")
    names = set()
    total = 0
    primary = []
    for src, name in items:
        suffix = Path(name).suffix.lower()
        if (
            not name
            or any(c in name for c in "/\\:\x00")
            or name.casefold() in names
            or not Path(src).is_file()
        ):
            raise ValueError("上传文件名无效或重名")
        names.add(name.casefold())
        total += Path(src).stat().st_size
        if raw_archive(name) and len(items) == 1 and total <= MAX_UPLOAD:
            return import_lemon(root, src, name)
        if counts.supported(name) and len(items) == 1:
            if total > counts.MAX_BYTES:
                raise ValueError("三通道计数文件不能超过 32 MiB")
            primary.append(name)
        elif suffix in SUPPORTED_RAW:
            primary.append(name)
        elif suffix not in {".eeg", ".vmrk", ".fdt"}:
            raise ValueError("不支持此格式")
    if len(primary) != 1 or total > MAX_UPLOAD:
        raise ValueError("每次只上传一个 EEG 记录及其配套文件，合计最多 512 MB")
    dest = output_dir(root, "uploads", uuid.uuid4().hex)
    for src, name in items:
        shutil.copyfile(src, dest / name)
    return dest / primary[0]


def data_path(session, value, *, directory=False):
    path = (session.data_root / str(value)).resolve(strict=True)
    if not path.is_relative_to(session.data_root) or path.is_relative_to(session.output_root):
        raise ValueError("请在数据根目录内选择输入，处理产物请从项目文件中打开")
    if directory:
        if not path.is_dir():
            raise ValueError("请选择目录")
        return path
    if raw_archive(path.name):
        source = session.tools._resolve(path, output_allowed=False, suffix={".gz"})
        return import_lemon(session.output_root, source, source.name)
    return session.tools._resolve(path, output_allowed=False, suffix=extensions(path))


def extensions(path):
    return {".txt"} if counts.supported(path) else SUPPORTED_RAW


def browse(session, path=".", *, page=0, query=""):
    here = data_path(session, path, directory=True)
    root = session.data_root
    items = []
    for p in here.iterdir():
        if p.name.startswith(".") or p.is_symlink() or query.casefold() not in p.name.casefold():
            continue
        resolved = p.resolve()
        if not resolved.is_relative_to(root) or resolved.is_relative_to(session.output_root):
            continue
        folder = p.is_dir()
        if not folder and (
            not p.is_file() or (p.suffix.lower() not in extensions(p) and not raw_archive(p.name))
        ):
            continue
        items.append(
            {
                "path": str(p.relative_to(root)),
                "name": p.name,
                "directory": folder,
                "bytes": None if folder else p.stat().st_size,
            }
        )
    items.sort(key=lambda x: (not x["directory"], x["name"].casefold()))
    page = max(0, int(page))
    return {
        "path": str(here.relative_to(root)),
        "page": page,
        "total": len(items),
        "items": items[page * 100 : (page + 1) * 100],
        "query": query,
        "parent": str(here.parent.relative_to(root)) if here != root else None,
    }


def fingerprint(session, params):
    extras = []
    if params.get("events_tsv"):
        extras.append(
            session.tools._resolve(params["events_tsv"], output_allowed=False, suffix={".tsv"})
        )
    return source_bundle(
        Path(params["source"]),
        data_root=session.data_root,
        extras=extras,
        upload_root=session.output_root / "uploads",
    )


def view_fingerprint(session, source):
    """Include linked samples for recordings, allow verified single-file outputs."""
    path = session.tools._resolve(source, suffix=SUPPORTED_RAW)
    if path.suffix.lower() in {".set", ".vhdr", ".fif"}:
        return fingerprint(session, {"source": path})
    return fingerprint_paths([path])


def stamp(path, session=None):
    """Track a recording's linked samples and markers as well as its header."""
    path = Path(path)
    stat = path.stat()
    result = [stat.st_size, stat.st_mtime_ns]
    if session is not None and path.suffix.lower() in {".set", ".vhdr"}:
        paths = source_paths(
            path,
            data_root=session.data_root,
            upload_root=session.output_root / "uploads",
        )
        for companion in paths[1:]:
            item = companion.stat()
            result.append([str(companion), item.st_size, item.st_mtime_ns])
    return result


def numeric_settings(session, source, options):
    if set(options) - NUMERIC_INPUTS:
        raise ValueError("输入设置仅支持采样率、单位与通道列表")
    spec = session.tools.registry["inspect_eeg"]
    return spec.args.model_validate({"source": str(source), **options}).model_dump(
        exclude={"source"}, exclude_none=True, exclude_unset=True
    )


def label_file(session, info):
    """Distinguish real inputs with the same basename from bundled examples."""
    path = Path(info["path"])
    parent = path.parent
    sample = _sample_status(session.output_root, path) is True
    if parent.is_relative_to(session.output_root):
        location = "examples" if sample else parent.name[:12]
    elif parent.is_relative_to(session.data_root):
        location = (
            parent.relative_to(session.data_root).as_posix()
            if parent != session.data_root
            else "数据根目录"
        )
    else:
        location = parent.name
    return {**info, "sample": sample, "location": location}


def verified_path(session, info):
    """Never open a new recording under a previous processing run's identity."""
    if _sample_status(session.output_root, Path(info["path"])) is False:
        raise ValueError(_CHANGED_SAMPLE)
    path = session.tools._resolve(info["path"], suffix=extensions(info["path"]))
    if info.get("output_sha256") and sha256_file(path) != info["output_sha256"]:
        raise ValueError("处理输出已改变，请从原始记录重新运行，或恢复与归档一致的文件。")
    return path


def describe(session, info):
    """Read numeric headers first. A suffix alone never enables a window-only tool."""
    record = dict(label_file(session, info), kind="unknown", can_preview=False)
    try:
        path = verified_path(session, info)
        inputs = info["settings"]
        record["stamp"] = stamp(path, session)
        ext = path.suffix.lower()
        if counts.supported(path):
            digest, values = counts.read(path)
            record.update(
                kind="counts",
                n_channels=3,
                n_samples=len(values),
                digest=digest,
                initial_counts=counts.segment(values, 0),
            )
            return record
        if ext in {".npz", ".npy", ".mat"}:
            from eeg_agent.mat import StructuredEEG
            from eeg_agent.preview import inspect_numeric

            try:
                head = inspect_numeric(session.tools, path, **inputs)
            except StructuredEEG:
                # Defer loading the full EEG.data structure until a signal request.
                record.update(kind="continuous", can_preview=True)
                return record
            record.update(head)
            record["n_channels"] = len(head["channels"])
            if head["kind"] == "windowed":
                if ext != ".npz":
                    raise ValueError("分窗信号需使用包含采样率和通道信息的 NPZ")
                record["n_windows"] = head["shape"][0]
                record["window_seconds"] = head["n_samples"] / head["sfreq"]
                record["metadata"] = (path.parent / "output_metadata.json").is_file()
                record["paired"] = (path.parent / "quality_comparison.json").is_file()
            else:
                record["duration_seconds"] = head["n_samples"] / head["sfreq"]
            record["can_preview"] = True
        elif ext == ".raw":
            from eeg_agent.egi import check_egi

            head = check_egi(path)
            record.update(
                head,
                kind="continuous",
                can_preview=True,
                channels_assumed=True,
                source_unit="V",
                duration_seconds=head["n_samples"] / head["sfreq"],
            )
        else:
            # Avoid preloading a large continuous recording on every session restore.
            record["kind"] = "continuous"
            record["can_preview"] = ext in {".edf", ".bdf", ".set", ".vhdr"}
    except (ValueError, KeyError, OSError, ImportError, RuntimeError, EOFError) as exc:
        record["error"] = str(exc)
    return record
