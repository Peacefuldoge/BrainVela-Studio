"""Inspect MODMA three-column exports without inventing a voltage calibration."""

import hashlib
import io
import json
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

MAX_BYTES = 32 * 1024**2


def supported(name):
    return Path(name).name.lower().endswith("_still.txt")


def read(path, expected=None):
    path = Path(path)
    if not supported(path) or path.stat().st_size > MAX_BYTES:
        raise ValueError("仅支持不超过 32 MiB 的三列 *_still.txt")
    content = path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if expected is not None and expected != digest:
        raise ValueError("计数文件已更改，请重新打开")
    if content.strip(b"0123456789 \t\r\n"):
        raise ValueError("三通道文本只支持空白分隔的非负十进制整数")
    try:
        values = np.loadtxt(io.BytesIO(content), dtype=np.float64, comments=None, ndmin=2)
    except ValueError as exc:
        raise ValueError("请检查文本列数与计数格式") from exc
    if values.shape[1] != 3 or len(values) < 2 or values.max() >= 2**24:
        raise ValueError("文本须含三列 24 位计数与至少两个采样点")
    return digest, values


def segment(values, page):
    width = 1000
    count = (len(values) + width - 2) // width
    if type(page) is not int or not 0 <= page < count:
        raise ValueError("计数片段超出范围")
    start = page * width
    stop = len(values) if page == count - 1 else start + width
    return {
        "page": page,
        "pages": count,
        "start": start,
        "traces": values[start:stop].T.tolist(),
    }


class Calibration(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    sfreq: float = Field(gt=0, le=1e6)
    zero: float = Field(ge=0, lt=2**24)
    uv_per_count: float = Field(gt=0, le=1e6)

    def save(self, folder, digest, values):
        path = folder / "calibrated.npz"
        meta = {
            "input_sha256": digest,
            "encoding": "unsigned-decimal",
            **self.model_dump(),
        }
        with path.open("xb") as stream:
            np.savez_compressed(
                stream,
                data=(values.T - self.zero) * self.uv_per_count,
                sfreq=self.sfreq,
                data_unit="uV",
                channels_assumed=True,
                metadata_json=json.dumps(meta),
            )
        return path
