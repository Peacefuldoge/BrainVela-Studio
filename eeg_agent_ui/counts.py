"""Browse uncalibrated samples, optionally save an explicitly calibrated EEG copy."""

import json

import numpy as np
from eeg_agent.counts import MAX_BYTES, read, supported
from pydantic import BaseModel, ConfigDict, Field

__all__ = ["MAX_BYTES", "read", "supported", "segment", "Calibration"]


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
