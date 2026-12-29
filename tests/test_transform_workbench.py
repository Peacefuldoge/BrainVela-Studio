"""End-to-end transform calls through the workbench, real graphs and saved results."""

from __future__ import annotations

import json
import os
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from eeg_agent import EEGSession

from eeg_agent_ui.workbench import Workbench


class Model:
    """Provide only decisions. Graph execution, I/O, metrics and checkpoints are real."""

    def __init__(self, counts=False):
        self.counts = counts
        self.seen = False

    def steps(self):
        args = {"source": "$input", "method": "fft", "detrend": "constant"}
        if self.counts:
            args.update(channel="列2", sample_count=512)
        else:
            args.update(channel="F4", duration_sec=2.0, mat_unit=None)
        offset = {"start_sample": 512} if self.counts else {"start_sec": 2}
        return [
            {"id": "E1", "tool": "transform_eeg", "args": args},
            {"id": "E2", "tool": "transform_eeg", "args": {**args, **offset}},
            {
                "id": "E3",
                "tool": "compare_transforms",
                "depends_on": ["E1", "E2"],
                "args": {"left": "$E1.transform_ref", "right": "$E2.transform_ref"},
            },
        ]

    def plan(self, state, tools, **kwargs):
        if self.counts:
            assert state["qc_summary"]["status"] == "uncalibrated"
        self.seen = True
        return self.steps()

    def react(self, messages, tool_schemas):
        from langchain_core.messages import AIMessage

        assert {"transform_eeg", "compare_transforms"} <= {
            t["function"]["name"] for t in tool_schemas
        }
        if self.seen:
            assert all("arrays" not in str(msg.content) for msg in messages[-3:])
            return AIMessage(content="已完成比较")
        self.seen = True
        if self.counts:
            assert "uncalibrated" in messages[-1].content
        return AIMessage(
            content="",
            tool_calls=[
                {"id": "call" + step["id"], "name": step["tool"], "args": step["args"]}
                for step in self.steps()
            ],
        )

    def summarize(self, state):
        assert state["evidence"]["E3"]["comparable"]
        assert state.get("latest_npz") is None
        return "已完成比较"


def act(w, operation, **payload):
    reply = w.dispatch(dict(op=operation, ctx=w.ctx, **payload))
    json.dumps(reply, allow_nan=False)
    return reply


def make_desk(tmp_path, counts=False):
    folder = tmp_path / "input"
    folder.mkdir()
    model = Model(counts)
    w = Workbench(
        lambda sid=None: EEGSession(
            data_root=folder,
            output_root=tmp_path / "out",
            session_id=sid,
            llm=model,
        )
    )
    n = np.arange(512)
    series = np.concatenate([8 * np.sin(2 * np.pi * n * hz / 256) for hz in (10, 18)])
    source = folder / ("tones_still.txt" if counts else "tones.npy")
    if counts:
        v = np.round(1000 + 100 * series).astype(int)
        np.savetxt(source, np.column_stack([v + 100, v, v - 100]), fmt="%d")
    else:
        np.save(source, np.stack([series * 0, series]) / 1000.0)
    act(w, "open", path=source.name)
    if not counts:
        act(
            w,
            "configure",
            params={"input_sfreq": 256, "input_channels": ["F3", "F4"], "mat_unit": "mV"},
        )
    return w, model, source


@pytest.mark.parametrize("strategy", ["plan-execute", "react", "rewoo"])
@pytest.mark.parametrize("counts", [False, True])
def test_two_transforms_through_graph_with_durable_results(tmp_path, strategy, counts):
    pytest.importorskip("langgraph")
    w, model, source = make_desk(tmp_path, counts)
    before = source.read_bytes()
    act(w, "settings", mode="agent", strategy=strategy)
    res = act(w, "ask", text="FFT 对比两个片段的主峰")
    state = res["state"]
    assert model.seen
    assert state["runs"][0]["status"] == "completed", state["runs"][0]
    assert "已完成比较" in res["answer"]
    rows = sorted(state["results"], key=lambda x: x["id"])
    assert [r["tool"] for r in rows] == ["transform_eeg", "transform_eeg", "compare_transforms"]
    assert all(r["status"] == "completed" for r in rows)
    assert state["source"] == str(source)
    w.activate(w.factory(w.session.session_id))
    ids = [r["id"] for r in rows]
    detail = [act(w, "result", id=i)["detail"] for i in ids]
    for r in detail[:2]:
        assert r["result"]["plots"][1]["kind"] == "line"
        assert "output_npz" not in r["result"]
        with np.load(r["result"]["transform_npz"], allow_pickle=False) as data:
            assert data["signal"].max() == pytest.approx(800 if counts else 8)
    comparison = detail[-1]["result"]
    assert comparison["comparable"]
    freq = "峰值频率 (cycles/sample)" if counts else "峰值频率 (Hz)"
    peak = next(m for m in comparison["metrics"] if m["label"] == freq)
    assert peak["delta"] == pytest.approx(8 / 256 if counts else 8)
    pair = act(w, "pair", ids=ids[:2])["pair"]
    assert pair[0]["transform_comparison"] == comparison
    with ZipFile(w.bundle(ids[:2])) as archive:
        assert archive.testzip() is None
        assert json.loads(archive.read("comparison.json")) == comparison
        assert archive.read("index.html").decode().count("B − A") >= 1
    assert before == source.read_bytes()


def test_preserve_extrema_zoom_and_archived_hash_validation(tmp_path):
    w, _, source = make_desk(tmp_path)
    params = {"method": "fft", "channel": "F4", "n_fft": 65536}
    detail = act(w, "run", tool="transform_eeg", params=params)["detail"]
    rid = detail["id"]
    result = detail["result"]
    chart = result["plots"][1]
    assert chart["reduced"] and len(chart["x"]) <= 1600
    assert chart["x"][int(np.argmax(chart["y"]))] == pytest.approx(10, abs=0.02)
    zoom = act(w, "transform_plot", id=rid, plot=1, xmin=9.75, xmax=10.25)["plot"]
    assert not zoom["reduced"] and len(zoom["x"]) == 129
    for lo, hi in [(1.0, 0.0), (np.nan, 1.0), (False, 1.0), (300, 400)]:
        with pytest.raises(ValueError):
            act(w, "transform_plot", id=rid, plot=1, xmin=lo, xmax=hi)
    with pytest.raises(ValueError):
        act(w, "run", tool="transform_eeg", params={**params, "mat_unit": "V"})
    with pytest.raises(ValueError):
        act(w, "run", tool="transform_eeg", params={**params, "source": str(source)})
    index = next(slot["index"] for slot in detail["files"] if slot["name"] == "coefficients.npz")
    assert w.artifact(rid, index) == Path(result["transform_npz"])
    Path(result["transform_npz"]).write_bytes(b"replaced")
    damaged = act(w, "result", id=rid)["detail"]
    assert "file_warning" in damaged and not damaged["result"].get("plots")
    with pytest.raises(ValueError):
        act(w, "transform_plot", id=rid, plot=1, xmin=9, xmax=10)
    with pytest.raises(ValueError):
        w.artifact(rid, index)
    with pytest.raises(ValueError):
        w.bundle([rid])


def test_count_file_replaced_even_with_same_timestamp(tmp_path):
    w, _, source = make_desk(tmp_path, True)
    stamp = source.stat()
    source.write_bytes(source.read_bytes().replace(b"1", b"2", 1))
    os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with pytest.raises(ValueError, match="计数文件已更改"):
        act(w, "run", tool="transform_eeg", params={"method": "stft"})
