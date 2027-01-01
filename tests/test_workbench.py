"""Exercise the same controller as Chainlit without requiring a browser or model."""

import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from eeg_agent import EEGSession

from eeg_agent_ui import workbench


@pytest.fixture
def desk(tmp_path):
    data = tmp_path / "inputs"
    data.mkdir()
    sample = np.arange(2500) / 250
    recording = np.asarray([6 * np.sin(2 * np.pi * f * sample) for f in [8, 11, 13, 15]])
    names = ["F3", "F4", "C3", "C4"]
    np.savez(data / "raw.npz", data=recording, sfreq=250, channel_names=names)
    np.savez(
        data / "ready.npz",
        data=recording.reshape(4, 5, 500).transpose(1, 0, 2),
        sfreq=250,
        channel_names=names,
        data_unit="uV",
    )
    np.save(data / "numeric.npy", recording / 1e6)
    np.savez(data / "features.npz", features=recording)
    (data / "other").mkdir()

    def factory(sid=None):
        return EEGSession(data_root=data, output_root=tmp_path / "out", session_id=sid)

    return workbench.Workbench(factory)


def action(desk, op, **values):
    response = desk.dispatch(dict(op=op, ctx=desk.ctx, **values))
    json.dumps(response, allow_nan=False)
    return response


def test_markdown_live_and_final_preserve_source(desk):
    from eeg_agent_ui.message_markup import markup

    text = "### 频谱\n\n2. **主峰**\n3. `EEG2`\n\n---\n\n~~待核实~~"

    def events():
        yield {"type": "token", "text": text[:13]}
        preview = desk.dispatch({"op": "live"})
        assert preview["markup"][0][0] == "h3"
        assert preview["text"] == text[:13]
        yield {"type": "token", "text": text[13:]}

    reply = desk._consume(events())
    assert reply["answer"] == text
    assert reply["markup"] == markup(text)
    assert reply["markup"][1][2] == 2
    assert desk.dispatch({"op": "live"}) == {}


def test_button_eligibility_and_untrusted_payloads(desk):
    s = action(desk, "open", path="raw.npz")["state"]
    assert s["record"]["kind"] == "continuous"
    assert "preprocess_eeg" in s["enabled"] and "visualize_eeg" not in s["enabled"]
    assert "window_seconds" in s["defaults"]["preprocess_eeg"]
    with pytest.raises(ValueError):
        action(desk, "run", tool="preprocess_eeg")
    with pytest.raises(ValueError):
        action(desk, "run", tool="assess_eeg_quality", params={"source": "ready.npz"})
    with pytest.raises(ValueError):
        action(desk, "run", tool="visualize_eeg")
    s = action(desk, "open", path="ready.npz")["state"]
    assert s["record"]["kind"] == "windowed" and "visualize_eeg" in s["enabled"]
    assert "compare_eeg_quality" not in s["enabled"]
    with pytest.raises(ValueError):
        action(desk, "prepare", tool="preprocess_eeg")
    with pytest.raises(ValueError):
        action(desk, "open", path="../out/workspace.sqlite3")
    with pytest.raises(ValueError):
        action(desk, "browse", path="..")
    bad = action(desk, "open", path="features.npz")["state"]
    assert bad["record"]["error"] and "preprocess_eeg" not in bad["enabled"]


def test_confirmation_matches_validated_params_once_and_links_to_qc(desk):
    s = action(desk, "open", path="raw.npz")["state"]
    with pytest.raises(ValueError):
        action(desk, "prepare", tool="preprocess_eeg", params={"bandpass_high": 130})
    check = action(desk, "prepare", tool="preprocess_eeg", params={"use_ica": False})["review"]
    assert check["params"]["window_seconds"] == 2 and check["params"]["use_ica"] is False
    assert not list(desk.session.output_root.rglob("*_preprocessed.npz"))
    result = action(desk, "confirm", ticket=check["ticket"])
    data = result["detail"]["result"]
    assert data["window_seconds"] == 2
    assert result["detail"]["parameters"] == check["params"]
    assert result["state"]["source"] == data["output_npz"]
    assert result["state"]["record"]["parent"] == s["source"]
    assert "compare_eeg_quality" in result["state"]["enabled"]
    assert action(desk, "run", tool="compare_eeg_quality")["detail"]["result"]["paired_windows"] > 0
    with pytest.raises(ValueError):
        action(desk, "confirm", ticket=check["ticket"])


def test_processed_view_can_be_pinned_and_exported_outside_data_root(desk):
    action(desk, "open", path="raw.npz")
    review = action(desk, "prepare", tool="preprocess_eeg", params={"use_ica": False})["review"]
    result = action(desk, "confirm", ticket=review["ticket"])
    assert not Path(result["state"]["source"]).is_relative_to(desk.session.data_root)
    view = {
        "tab": "wave",
        "channel": "F3",
        "channels": ["F3", "F4"],
        "window": 0,
        "wave_scale": "channel",
    }
    identity = action(desk, "pin_view", view=view)["state"]["results"][0]["id"]
    action(desk, "open", path="ready.npz")
    assert action(desk, "result", id=identity)["view"]["wave_scale"] == "channel"
    with ZipFile(desk.bundle([identity])) as archive:
        assert any(item.endswith(".png") for item in archive.namelist())


def test_counts_require_explicit_calibration_and_preserve_original(desk):
    source = desk.session.data_root / "test_still.txt"
    values = np.arange(3003).reshape(-1, 3) + 70000
    np.savetxt(source, values, fmt="%d")
    before = source.read_bytes()
    s = action(desk, "open", path=source.name)["state"]
    assert s["record"]["kind"] == "counts"
    assert not {"preprocess_eeg", "inspect_eeg", "assess_eeg_quality"}.intersection(s["enabled"])
    assert s["record"]["initial_counts"]["traces"] == values.T.tolist()
    for page in (-1, 1, True):
        with pytest.raises(ValueError):
            action(desk, "count_segment", page=page)
    with pytest.raises(ValueError):
        action(desk, "run", tool="assess_eeg_quality")
    for params in ({}, {"sfreq": 250, "zero": 0, "uv_per_count": -1}):
        with pytest.raises(ValueError):
            action(desk, "calibrate", params=params)
    assert not list(desk.session.output_root.rglob("calibrated.npz"))
    params = {"sfreq": 250, "zero": 70000, "uv_per_count": 0.125}
    state = action(desk, "calibrate", params=params)["state"]
    assert state["record"]["parent"] == str(source)
    assert state["record"]["kind"] == "continuous"
    assert "assess_eeg_quality" in state["enabled"] and "preprocess_eeg" in state["enabled"]
    with np.load(state["source"], allow_pickle=False) as calibrated:
        np.testing.assert_array_equal(calibrated["data"], (values.T - 70000) * 0.125)
        assert calibrated["sfreq"] == 250 and calibrated["data_unit"] == "uV"
        meta = json.loads(str(calibrated["metadata_json"]))
        assert meta["input_sha256"] == hashlib.sha256(before).hexdigest()
    assert source.read_bytes() == before
    assert action(desk, "signal")["signal"]["sfreq"] == 250


def test_counts_integrity_and_format_guards(desk):
    import os

    source = desk.session.data_root / "test_still.txt"
    source.write_bytes(b"1 2 3\n" * 1000 + b"4 5 6\n7 8 9\n")
    action(desk, "open", path=source.name)
    segment = action(desk, "count_segment", page=1)["segment"]
    assert segment["traces"] == [[4, 7], [5, 8], [6, 9]]
    stat = source.stat()
    source.write_bytes(source.read_bytes().replace(b"1", b"0"))
    os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    with pytest.raises(ValueError, match="计数文件已更改"):
        action(desk, "count_segment", page=0)
    for invalid in (b"1 2", b"1.5 2 3", b"1 2 16777216", b"1 -2 3", b"1 2 3 #"):
        source.write_bytes(invalid + b"\n" + invalid)
        assert action(desk, "open", path=source.name)["state"]["record"]["error"]


def test_cancel_switch_or_replaced_input_invalidates_confirmation(desk):
    state = action(desk, "open", path="raw.npz")["state"]

    def prepare():
        return action(desk, "prepare", tool="preprocess_eeg")["review"]["ticket"]

    ticket = prepare()
    action(desk, "cancel")
    with pytest.raises(ValueError):
        action(desk, "confirm", ticket=ticket)
    ticket = prepare()
    action(desk, "open", path="ready.npz")
    action(desk, "open", path="raw.npz")
    with pytest.raises(ValueError):
        action(desk, "confirm", ticket=ticket)
    ticket = prepare()
    with Path(state["source"]).open("ab") as f:
        f.write(b"changed")
    with pytest.raises(ValueError):
        action(desk, "confirm", ticket=ticket)
    assert not list(desk.session.output_root.rglob("*_preprocessed.npz"))


def test_switching_projects_changes_every_list_and_rejects_stale_session(desk):
    first = action(desk, "open", path="ready.npz")["state"]
    result = action(desk, "run", tool="inspect_eeg")["detail"]
    second = action(desk, "new_project", name="研究二")["state"]
    assert second["project"] == "研究二" and not second["files"] and not second["results"]
    with pytest.raises(ValueError):
        action(desk, "file", path=first["source"])
    with pytest.raises(ValueError):
        action(desk, "result", id=result["id"])
    with pytest.raises(ValueError):
        desk.dispatch({"op": "run", "ctx": first["ctx"], "tool": "inspect_eeg"})
    restored = action(desk, "project", name=first["project"])["state"]
    assert restored["source"] == first["source"] and restored["session"] == first["session"]
    assert len(restored["results"]) == 1
    assert workbench.Workbench(desk.factory).snapshot()["project"] == first["project"]


def test_mixed_batch_preview_no_execution_until_confirm_and_recovery(desk):
    # This directory uses a single default unit for files without unit metadata.
    with np.load(desk.session.data_root / "raw.npz") as raw:
        np.save(desk.session.data_root / "numeric.npy", raw["data"])
    params = {"source_dir": ".", "preprocessing": {"use_ica": False, "input_sfreq": 250}}
    review = action(desk, "prepare", tool="batch_preprocess", params=params)["review"]
    assert review["plan"]["n_files_discovered"] == 2
    assert len(review["plan"]["skipped"]) == 2
    (desk.session.data_root / "raw.npz").rename(desk.session.data_root / "raw2.npz")
    with pytest.raises(ValueError):
        action(desk, "confirm", ticket=review["ticket"])
    new = action(desk, "prepare", tool="batch_preprocess", params=params)["review"]
    result = action(desk, "confirm", ticket=new["ticket"])
    assert len(result["detail"]["batch"]["files"]) == 2
    outcome = result["detail"]["batch"]["outcome"]
    assert outcome["counts"]["completed"] == outcome["counts"]["skipped"] == 2
    assert outcome == result["detail"]["result"]["outcome"]
    assert result["state"]["jobs"][0]["progress"]["total"] == 2
    numeric = next(e for e in result["detail"]["batch"]["files"] if e["source"].endswith("numeric.npy"))
    item = action(desk, "file", path=numeric["output_npz"])["state"]["record"]
    raw = action(desk, "file", path=item["parent"])["state"]["record"]
    assert raw["kind"] == "continuous" and raw["settings"]["input_sfreq"] == 250


def test_real_numeric_preview_and_reopening_a_pinned_window(desk):
    action(desk, "open", path="ready.npz")
    sig = action(desk, "signal", window=3, channels=["C4"])["signal"]
    assert len(sig["traces"][0]) == 500 and sig["selected_channels"] == ["C4"]
    assert sig["psd"]["freq_hz"][int(np.argmax(sig["psd"]["values"][0]))] == 15
    assert sig["window"] == 3 and len(sig["fc"]["matrix"]) == 4
    state = action(
        desk,
        "pin_view",
        view={"tab": "psd", "window": 3, "channels": ["C4"], "channel": "C4", "gain": 1.5},
    )["state"]
    action(desk, "open", path="raw.npz")
    row = action(desk, "result", id=state["results"][0]["id"])
    assert row["view"]["window"] == 3 and row["view"]["channel"] == "C4"
    assert row["state"]["source"] == state["source"]


def test_trace_layout_preserves_raw_legacy_and_centers_each_channel(desk):
    from eeg_agent_ui.views import View, waveform_layout

    signal = {
        "selected_channels": ["F3", "F4", "Cz"],
        "max_abs_uv": [50005, 1200, 0],
        "median_uv": [50000, -1000, 0],
        "ptp_uv": [10, 200, 0],
        "p99_abs_dev_uv": [5, 50, 0],
    }
    view = {
        "tab": "wave",
        "channel": "F3",
        "channels": signal["selected_channels"],
        "window": 0,
    }
    center, spans = waveform_layout(signal, View(**view))
    np.testing.assert_array_equal(center, [0, 0, 0])
    np.testing.assert_array_equal(spans, [115015] * 3)
    center, spans = waveform_layout(signal, View(**view, wave_scale="channel", gain=2))
    np.testing.assert_array_equal(center, signal["median_uv"])
    np.testing.assert_allclose(spans, [6, 60, 33])
    _, spans = waveform_layout(signal, View(**view, wave_scale="common"))
    np.testing.assert_allclose(spans, [66] * 3)
    action(desk, "open", path="raw.npz")
    pinned = {**view, "channels": ["F3", "F4"], "wave_scale": "channel"}
    state = action(desk, "pin_view", view=pinned)["state"]
    identity = state["results"][0]["id"]
    assert action(desk, "result", id=identity)["view"]["wave_scale"] == "channel"
    with ZipFile(desk.bundle([identity])) as archive:
        assert any(item.endswith(".png") for item in archive.namelist())


def test_pinned_set_requires_original_external_samples(desk):
    import os

    from scipy.io import savemat

    folder = desk.session.data_root
    fdt = folder / "linked.fdt"
    values = np.arange(2000, dtype="<f4")
    values.tofile(fdt)
    fields = {
        "data": fdt.name,
        "srate": 250,
        "nbchan": 2,
        "pnts": 1000,
        "trials": 1,
        "chanlocs": [{"labels": "F3"}, {"labels": "F4"}],
    }
    savemat(folder / "demo.set", {"EEG": fields}, appendmat=False)
    action(desk, "open", path="demo.set")
    view = {"tab": "wave", "channel": "F3", "channels": ["F3"], "window": 0}
    identity = action(desk, "pin_view", view=view)["state"]["results"][0]["id"]
    assert action(desk, "result", id=identity)["view"]["channel"] == "F3"
    stamp = fdt.stat()
    (values + 99).tofile(fdt)
    os.utime(fdt, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with pytest.raises(ValueError, match="更改"):
        action(desk, "result", id=identity)


def test_eeglab_mat_can_preview_and_inspect(desk):
    from scipy.io import savemat

    path = desk.session.data_root / "struct.mat"
    savemat(path, {"EEG": {"data": np.ones((2, 500)), "srate": 128}})
    record = action(desk, "open", path=path.name)["state"]["record"]
    assert record["can_preview"] and "error" not in record
    assert action(desk, "signal")["signal"]["sfreq"] == 128
    record = action(desk, "run", tool="inspect_eeg")["state"]["record"]
    assert record["shape"] == [2, 500] and record["sfreq"] == 128


def test_mat_overview_preview_validation_qc_and_processing(desk):
    from scipy.io import savemat

    path = desk.session.data_root / "record.mat"
    with np.load(path.with_name("raw.npz")) as raw:
        data = raw["data"]
    savemat(path, {"EEG": data, "samplingRate": 250, "Impedances_0": np.zeros((4, 1))})
    record = action(desk, "open", path=path.name)["state"]["record"]
    assert record["can_preview"] and record["shape"] == [4, 2500]
    assert record["sfreq"] == 250 and record["duration_seconds"] == 10
    assert record["channels_assumed"] and record["unit_assumed"]
    assert action(desk, "signal")["signal"]["ptp_uv"][0] == pytest.approx(12, abs=0.1)
    assert action(desk, "run", tool="inspect_eeg")["state"]["record"]["shape"] == [4, 2500]
    assert action(desk, "run", tool="validate_eeg")["detail"]["result"]["status"] == "pass"
    assert action(desk, "run", tool="assess_eeg_quality")["detail"]["result"]["n_channels"] == 4
    check = action(desk, "prepare", tool="preprocess_eeg", params={"use_ica": False})["review"]
    assert action(desk, "confirm", ticket=check["ticket"])["state"]["record"]["kind"] == "windowed"


def test_numeric_parameters_bare_npy_reused_for_qc_and_preview(desk):
    assert action(desk, "open", path="numeric.npy")["state"]["record"]["error"]
    result = action(
        desk,
        "configure",
        params={"input_sfreq": 250, "mat_unit": "V", "input_channels": ["F3", "F4", "C3", "C4"]},
    )
    assert result["state"]["record"]["kind"] == "continuous"
    assert action(desk, "signal")["signal"]["ptp_uv"][0] == pytest.approx(12, abs=0.1)
    assert not action(desk, "run", tool="assess_eeg_quality")["detail"]["result"]["flagged_channels"]


def test_outputs_matrix_feature_and_report_downloads_are_scoped(desk, tmp_path):
    action(desk, "open", path="ready.npz")
    fc = action(desk, "run", tool="analyze_connectivity", params={"method": "plv"})["detail"]
    alpha = action(desk, "matrix", id=fc["id"], band="alpha")["matrix"]
    assert alpha["method"] == "plv" and len(alpha["matrix"]) == 4
    features = action(desk, "run", tool="extract_features")["detail"]
    assert features["result"]["n_features"] == 34
    assert len(features["files"]) >= 3
    hist = action(
        desk, "distribution", id=features["id"], feature=features["result"]["feature_names"][0]
    )
    assert sum(hist["counts"]) + hist["missing"] == 20
    gallery = action(desk, "run", tool="visualize_eeg", params={"plots": "traces,psd"})["detail"]
    assert sum(f["image"] for f in gallery["files"]) == 2
    path = desk.bundle([features["id"], gallery["id"]])
    with ZipFile(path) as archive:
        assert "index.html" in archive.namelist()
        assert any(p.endswith("psd.png") for p in archive.namelist())
        assert any(p.endswith(".csv") for p in archive.namelist())
    secret = tmp_path / "private.csv"
    secret.write_text("hidden")
    item = desk.db.save_result(desk.project, "outside", "x", {"output_csv": str(secret)})
    assert not action(desk, "result", id=item)["detail"]["files"]
    with pytest.raises(ValueError):
        desk.artifact(item, 0)


def test_copy_upload_and_demo_do_not_mutate_source(desk, tmp_path):
    data = desk.session.data_root / "raw.npz"
    original = hashlib.sha256(data.read_bytes()).hexdigest()
    target = desk.upload([(data, "测试.npz")])
    assert target.is_relative_to(desk.session.output_root / "uploads")
    assert hashlib.sha256(target.read_bytes()).hexdigest() == original
    assert hashlib.sha256(data.read_bytes()).hexdigest() == original
    with pytest.raises(ValueError):
        desk.upload([(data, "../bad.npz")])
    state = action(desk, "demo", name="TDBRAIN")["state"]
    assert state["record"]["kind"] == "windowed"
    assert action(desk, "signal")["signal"]["n_windows"] == 5
    state = action(desk, "demo", name="continuous")["state"]
    assert state["record"]["kind"] == "continuous"


class RecordedAgent:
    """Deterministic decisions only. Real LangGraph, checkpoints and EEG tools."""

    def react(self, messages, tools):
        from langchain_core.messages import AIMessage, ToolMessage

        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="已执行预处理。")
        return AIMessage(
            content="",
            tool_calls=[
                {"id": "prep", "name": "preprocess_eeg", "args": {"source": "$input", "use_ica": False}}
            ],
        )

    def plan(self, *args, **kwargs):
        raise AssertionError("unexpected planner")

    def summarize(self, state):
        return "done"


def agent_desk(desk):
    def factory(sid=None):
        return EEGSession(
            data_root=desk.session.data_root,
            output_root=desk.session.output_root,
            session_id=sid,
            llm=RecordedAgent(),
        )

    return workbench.Workbench(factory, root=desk.session.output_root)


def begin_approval(desk):
    action(desk, "open", path="raw.npz")
    action(desk, "settings", mode="agent")
    return action(desk, "ask", text="预处理 EEG")["review"]


def test_real_agent_edit_resume_deduplicates_and_records_approved_parameters(desk):
    browser = agent_desk(desk)
    review = begin_approval(browser)
    assert review["params"]["window_seconds"] == 2
    thread = review["thread"]
    assert browser.session.get_run(thread)["status"] == "awaiting_approval"
    assert not browser.db.results(browser.project)
    with pytest.raises(ValueError):
        action(browser, "edit", id=thread, ticket=review["ticket"], params={"source": "ready.npz"})
    edit = action(browser, "edit", id=thread, ticket=review["ticket"], params={"window_seconds": 1.5})[
        "review"
    ]
    assert edit["round"] == 1
    assert edit["params"]["window_seconds"] == 1.5
    assert not list(browser.session.output_root.rglob("*_preprocessed.npz"))
    reopened = agent_desk(desk)
    restored = action(reopened, "resume", id=thread)["review"]
    assert restored["params"] == edit["params"]
    finished = action(reopened, "confirm", ticket=restored["ticket"])["state"]
    assert finished["record"]["kind"] == "windowed"
    assert finished["record"]["window_seconds"] == 1.5
    assert finished["record"]["parent"] == review["params"]["source"]
    result = reopened.db.result(reopened.project, finished["results"][0]["id"])
    assert result["origin"] == "agent"
    assert result["parameters"] == restored["params"]
    assert finished["runs"][0]["status"] == "completed"
    with pytest.raises(ValueError):
        action(browser, "confirm", ticket=edit["ticket"])
    assert len(reopened.db.results(reopened.project)) == 1


def test_late_approval_does_not_switch_a_new_selection(desk):
    browser = agent_desk(desk)
    review = begin_approval(browser)
    other = agent_desk(desk)
    current = action(other, "open", path="ready.npz")["state"]["source"]
    again = action(other, "resume", id=review["thread"])["review"]
    assert again["params"]["source"].endswith("raw.npz")
    assert action(other, "confirm", ticket=again["ticket"])["state"]["source"] == current
    assert other.session.store.get(other.session.session_id)["current_file"] == current
    assert any(e["parent"] == review["params"]["source"] for e in other.db.files(other.project))


def test_agent_review_expiry_and_rejection(desk):
    browser = agent_desk(desk)
    review = begin_approval(browser)
    browser.review.created -= 610
    with pytest.raises(ValueError, match="过期"):
        action(
            browser, "edit", id=review["thread"], ticket=review["ticket"], params={"window_seconds": 1}
        )
    reply = action(browser, "reject", id=review["thread"])
    assert reply["state"]["runs"][0]["status"] == "rejected"
    assert not list(browser.session.output_root.rglob("*_preprocessed.npz"))


def test_artifact_locator_cannot_drift_and_old_snapshots_revalidate_inputs(desk):
    folder = desk.session.output_root / "reports"
    folder.mkdir()
    items = [folder / x for x in ("file.csv", "report.json")]
    for path in items:
        path.write_text("{}", encoding="utf-8")
    result_id = desk.db.save_result(
        desk.project, "测试", "x", {"output_csv": str(items[0]), "manifest_json": str(items[1])}
    )
    info = action(desk, "result", id=result_id)["detail"]["files"]
    first = desk.artifact(result_id, info[0]["index"])
    second = desk.artifact(result_id, info[1]["index"])
    first.unlink()
    with pytest.raises(ValueError):
        desk.artifact(result_id, info[0]["index"])
    assert desk.artifact(result_id, info[1]["index"]) == second
    assert action(desk, "result", id=result_id)["detail"]["file_warning"]
    action(desk, "open", path="numeric.npy")
    action(desk, "configure", params={"input_sfreq": 250, "mat_unit": "uV"})
    browser = workbench.Workbench(desk.factory, root=desk.session.output_root)
    action(browser, "configure", params={"input_sfreq": 125, "mat_unit": "uV"})
    with pytest.raises(ValueError, match="刷新"):
        action(desk, "signal")


def test_corrupt_input_is_recoverable(desk):
    path = desk.session.data_root / "broken.npz"
    path.write_bytes(b"PK\x03\x04bad")
    info = action(desk, "open", path=path.name)["state"]
    assert info["record"]["error"] and "preprocess_eeg" not in info["enabled"]
    assert action(desk, "open", path="raw.npz")["state"]["record"]["kind"] == "continuous"


def test_pinned_compare_keeps_selection_and_exports_readable_snapshot(desk):
    import os

    original = action(desk, "open", path="ready.npz")["state"]
    base = {
        "tab": "psd",
        "window": 1,
        "channels": ["F3", "F4"],
        "channel": "F4",
        "gain": 1,
        "db": True,
        "full": True,
    }
    for value in [{"zoom": 0}, {"offset": 2}, {"tab": "qc"}, {"db": "false"}, {"band": "missing"}]:
        with pytest.raises(ValueError):
            action(desk, "pin_view", view={**base, **value})
    action(desk, "pin_view", view=base)
    action(desk, "pin_view", view={**base, "window": 3})
    ids = [r["id"] for r in desk.snapshot()["results"]]
    new = action(desk, "open", path="raw.npz")["state"]
    pair = action(desk, "pair", ids=ids)["pair"]
    assert desk.session.current_file == new["source"]
    assert pair[0]["parameters"]["db"] and pair[0]["parameters"]["full"]
    assert {p["signal"]["window"] for p in pair} == {1, 3}
    assert all(r["signal"]["selected_channels"] == ["F3", "F4"] for r in pair)
    with ZipFile(desk.bundle(ids)) as z:
        assert len([p for p in z.namelist() if p.endswith("view.png")]) == 2
        assert "F4" in z.read("index.html").decode()
        assert not any(p.endswith(".npz") for p in z.namelist())
    assert action(desk, "result", id=ids[0])["state"]["source"] == original["source"]
    source = Path(original["source"])
    before = source.stat()
    altered = bytearray(source.read_bytes())
    altered[-4] ^= 1
    source.write_bytes(altered)
    os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))
    for op in ["pair", "result"]:
        with pytest.raises(ValueError, match="更改"):
            action(desk, op, ids=ids, id=ids[0])


def test_rounding_and_input_units_are_explained_in_confirmation(desk):
    action(desk, "open", path="raw.npz")
    params = {"window_seconds": 1.25, "stride_seconds": 0.625, "use_ica": False}
    review = action(desk, "prepare", tool="preprocess_eeg", params=params)["review"]
    assert review["effective"] == {
        "window_samples": 312,
        "stride_samples": 156,
        "window_seconds": 1.248,
        "stride_seconds": 0.624,
    }
    done = action(desk, "confirm", ticket=review["ticket"])["detail"]
    assert done["parameters"]["window_seconds"] == 1.25
    assert done["result"]["window_seconds"] == 1.248
    action(desk, "open", path="raw.npz")
    with pytest.raises(ValueError):
        action(desk, "prepare", tool="preprocess_eeg", params={"stride_seconds": 0.00001})


def test_agent_numeric_settings_survive_pause_and_rejected_edit_can_be_fixed(desk):
    browser = agent_desk(desk)
    action(browser, "open", path="numeric.npy")
    settings = {"input_sfreq": 250, "input_channels": ["F3", "F4", "C3", "C4"], "mat_unit": "V"}
    action(browser, "configure", params=settings)
    action(browser, "settings", mode="agent")
    initial = action(browser, "ask", text="预处理当前记录")["review"]
    assert all(initial["params"][k] == v for k, v in settings.items())
    ticket = {"id": initial["thread"], "ticket": initial["ticket"]}
    with pytest.raises(ValueError):
        action(browser, "edit", **ticket, params={"window_seconds": -9})
    changed = action(browser, "edit", **ticket, params={"window_seconds": 1.5})["review"]
    assert changed["changes"]["window_seconds"] == [2.0, 1.5]
    reopened = agent_desk(desk)
    review = action(reopened, "resume", id=ticket["id"])["review"]
    assert review["changes"] == changed["changes"]
    state = action(reopened, "confirm", ticket=review["ticket"])["state"]
    assert state["record"]["kind"] == "windowed"
    assert state["runs"][0]["status"] == "completed"


@pytest.mark.parametrize("mutation", [False, True])
def test_agent_batch_uses_the_reviewed_directory_and_registers_outputs(desk, monkeypatch, mutation):
    from langchain_core.messages import AIMessage, ToolMessage

    class BatchAgent(RecordedAgent):
        def react(self, messages, tools):
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="批处理返回")
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "batch",
                        "name": "batch_preprocess",
                        "args": {"source_dir": ".", "preprocessing": {"use_ica": False}},
                    }
                ],
            )

    desk.session._model = BatchAgent()
    review = begin_approval(desk)
    assert review["params"]["source_dir"] == str(desk.session.data_root)
    if mutation:
        original = desk.review.check

        def change_in_gap(*args):
            original(*args)
            new = desk.session.data_root / "not-approved.npz"
            new.write_bytes((desk.session.data_root / "raw.npz").read_bytes())

        monkeypatch.setattr(desk.review, "check", change_in_gap)
    state = action(desk, "confirm", ticket=review["ticket"])["state"]
    if mutation:
        assert not list(desk.session.output_root.rglob("*_preprocessed.npz"))
        assert not list((desk.session.output_root / "batches").glob("*.json"))
        manifest = Path(desk.session.get_run(review["thread"])["manifest"])
        assert "Batch snapshot expired" in manifest.read_text(encoding="utf-8")
        run = state["runs"][0]
        assert run["status"] == "failed" and not run["resumable"]
        assert "Batch snapshot expired" in run["error"]
        return
    row = desk.db.result(desk.project, state["results"][0]["id"])
    assert row["status"] == "completed", row
    assert row["parameters"] == review["params"]
    assert any(x["parent"] and x["parent"].endswith("raw.npz") for x in state["files"])


def test_evidence_bound_to_results_without_sending_file_paths(desk):
    observed = []

    class Library:
        def retrieve(self, settings):
            observed.append(settings.model_dump())
            return {
                "query": settings.query,
                "hit_count": 1,
                "mode": "hybrid",
                "citations": [
                    {
                        "id": "S1",
                        "title": "质控",
                        "snippet": "第一段",
                        "section": "配对",
                        "source": "guide",
                        "document_id": "doc-test-42",
                        "chunk_id": "chunk-test-05",
                    }
                ],
                "hits": [{"irrelevant": "skip"}],
                "rag_base_url": "private",
            }

    from eeg_agent.rag import register_rag_tool

    desk.session.rag_client = register_rag_tool(desk.session.tools, client=Library())
    state = action(desk, "open", path="ready.npz")["state"]
    result = action(desk, "run", tool="assess_eeg_quality")["detail"]
    action(desk, "open", path="raw.npz")
    evidence = action(
        desk, "run", tool="lookup_eeg_evidence", params={"query": "质控"}, related_id=result["id"]
    )["detail"]
    assert evidence["source"] == state["source"] and evidence["related_id"] == result["id"]
    assert "hits" not in evidence["result"] and "rag_base_url" not in evidence["result"]
    assert "npz" not in json.dumps(observed)
    assert [x["related_id"] for x in desk.db.results(desk.project)] == [result["id"], None]
    with ZipFile(desk.bundle([result["id"], evidence["id"]])) as report:
        html = report.read("index.html").decode()
        assert all(
            word in html for word in ("BrainVela Studio", "高幅窗", "引用片段", "第一段", "doc-test-42", "chunk-test-05")
        )
    action(desk, "new_project", name="隔离")
    desk.session.rag_client = register_rag_tool(desk.session.tools, client=Library())
    with pytest.raises(ValueError):
        action(
            desk, "run", tool="lookup_eeg_evidence", params={"query": "test"}, related_id=result["id"]
        )
    assert len(observed) == 1


def test_active_run_protects_checkpoint_and_competing_review_invalidates_ticket(desk, monkeypatch):
    browser = agent_desk(desk)
    action(browser, "open", path="raw.npz")
    runner = browser.session.stream_agent("预处理 EEG")
    started = next(runner)
    thread = started["thread_id"]
    alternate = agent_desk(desk)
    run = alternate.snapshot()["runs"][0]
    assert run["active"]
    with pytest.raises(ValueError, match="already running"):
        list(alternate.session.resume_run(thread))
    events = list(runner)
    assert events[-1]["status"] == "awaiting_approval"
    review = action(browser, "resume", id=thread)["review"]
    pending = browser.session.get_run(thread)
    original = browser.review.check

    def change_in_gap(*args):
        original(*args)
        events = list(alternate.session.resume_run(thread, parameters={"window_seconds": 1}))
        assert events[-1]["status"] == "awaiting_approval"

    monkeypatch.setattr(browser.review, "check", change_in_gap)
    with pytest.raises(ValueError, match="changed"):
        action(browser, "confirm", ticket=review["ticket"])
    assert not list(browser.session.output_root.rglob("*_preprocessed.npz"))
    with pytest.raises(ValueError, match="changed"):
        action(browser, "reject", id=thread, version=pending["updated_at"])
    new = browser.session.get_run(thread)
    assert new["status"] == "awaiting_approval"
    assert (
        action(browser, "reject", id=thread, version=new["updated_at"])["state"]["runs"][0]["status"]
        == "rejected"
    )


def test_historical_paired_qc_does_not_follow_replaced_report(desk):
    action(desk, "open", path="raw.npz")
    review = action(desk, "prepare", tool="preprocess_eeg", params={"use_ica": False})["review"]
    processed = action(desk, "confirm", ticket=review["ticket"])["detail"]
    comparison = action(desk, "run", tool="compare_eeg_quality")["detail"]
    original = comparison["paired"]
    assert original["per_channel"] and original["summary"]
    file = Path(comparison["result"]["quality_comparison_json"])
    altered = json.loads(file.read_text(encoding="utf-8"))
    altered["summary"] = {"bogus": 123}
    file.write_text(json.dumps(altered), encoding="utf-8")
    for row in (comparison, processed):
        restored = action(desk, "result", id=row["id"])["detail"]
        assert restored["paired"]["summary"] == original["summary"]
        assert restored["file_warning"]
        assert all(f["name"] != file.name for f in restored["files"])
        with ZipFile(desk.bundle([row["id"]])) as archive:
            assert not any(n.endswith(file.name) for n in archive.namelist())
    with pytest.raises(ValueError, match="SHA256"):
        action(desk, "run", tool="compare_eeg_quality")


@pytest.mark.parametrize("cache,repeat", [(False, False), (True, False), (True, True)])
def test_replaced_provenance_never_downloaded_or_exported(desk, cache, repeat):
    for _ in range(2 if repeat else 1):
        action(desk, "open", path="raw.npz")
        r = action(
            desk, "prepare", tool="preprocess_eeg", params={"use_cache": cache, "use_ica": False}
        )["review"]
        out = action(desk, "confirm", ticket=r["ticket"])["detail"]
    assert out["result"]["cache_hit"] is repeat
    path = Path(out["result"]["provenance_json"])
    idx = next(row["index"] for row in out["files"] if row["name"] == path.name)
    path.write_text('{"changed":true}', encoding="utf-8")
    with pytest.raises(ValueError):
        desk.artifact(out["id"], idx)
    assert "file_warning" in action(desk, "result", id=out["id"])["detail"]
    with ZipFile(desk.bundle([out["id"]])) as z:
        assert all(not name.endswith(path.name) for name in z.namelist())


@pytest.mark.parametrize("method", ["pearson", "coh", "imcoh", "plv", "pli", "wpli"])
def test_every_connectivity_method_uses_selected_band_and_checks_archived_matrix(desk, method):
    action(desk, "open", path="ready.npz")
    bands = None if method == "pearson" else {"alpha_user": [8, 12]}
    args = {"method": method, "max_windows": 3, "bands": bands}
    r = action(desk, "run", tool="analyze_connectivity", params=args)["detail"]
    key = "broadband" if method == "pearson" else "alpha_user"
    assert r["parameters"]["bands"] == bands
    assert r["result"]["n_windows_sampled"] == 3
    matrix = action(desk, "matrix", id=r["id"], band=key)["matrix"]
    assert matrix["method"] == method and matrix["band"] == key
    values = np.array(matrix["matrix"])
    assert values.shape == (4, 4) and np.isfinite(values).all()
    assert np.abs(values).max() <= 1 + 1e-6
    with np.load(r["result"]["matrix_npz"]) as saved:
        np.testing.assert_allclose(values, saved["fc_" + key])
    if method == "pearson":
        with np.load(r["source"]) as z:
            from eeg_visualization import read_npz

            ref = read_npz(r["source"], max_windows=3)
            expected = np.mean([np.corrcoef(z["data"][i]) for i in ref.indices], axis=0)
        np.testing.assert_allclose(values, expected, atol=1e-6)
    # Different, structurally valid content must not change an old result.
    np.savez(
        r["result"]["matrix_npz"], channel_names=matrix["channels"], **{"fc_" + key: np.zeros((4, 4))}
    )
    with pytest.raises(ValueError, match="已改变"):
        action(desk, "matrix", id=r["id"], band=key)
    assert action(desk, "result", id=r["id"])["detail"]["file_warning"]


def test_single_channel_allows_spectrum_but_rejects_connectivity(desk):
    with np.load(desk.session.data_root / "ready.npz") as src:
        np.savez(
            desk.session.data_root / "one.npz",
            data=src["data"][:, :1],
            sfreq=250,
            channel_names=["F3"],
            data_unit="uV",
        )
    state = action(desk, "open", path="one.npz")["state"]
    assert state["record"]["n_channels"] == 1
    assert "analyze_spectrum" in state["enabled"]
    assert "analyze_connectivity" not in state["enabled"]
    with pytest.raises(ValueError, match="不支持"):
        action(desk, "run", tool="analyze_connectivity")
    assert len(action(desk, "signal")["signal"]["traces"]) == 1


def test_matrix_pin_rejects_invalid_threshold_and_exports_saved_selection(desk):
    action(desk, "open", path="ready.npz")
    view = {
        "tab": "fc",
        "window": 2,
        "channels": ["F3", "F4"],
        "channel": "F4",
        "fc_pair": ["F3", "F4"],
    }
    for threshold in (-0.01, 1.1, float("nan")):
        with pytest.raises(ValueError):
            action(desk, "pin_view", view={**view, "threshold": threshold})
    state = action(desk, "pin_view", view={**view, "threshold": 0.35})["state"]
    identity = state["results"][0]["id"]
    row = action(desk, "result", id=identity)
    assert row["view"]["threshold"] == 0.35 and row["view"]["fc_pair"] == ["F3", "F4"]
    with ZipFile(desk.bundle([identity])) as archive:
        assert archive.testzip() is None
        png = next(name for name in archive.namelist() if name.endswith("view.png"))
        assert archive.read(png).startswith(b"\x89PNG")
        assert "0.35" in archive.read("index.html").decode()


@pytest.mark.parametrize("kind", ["direct", "batch", "agent"])
def test_file_tree_and_comparison_reject_replaced_outputs_even_after_restart(desk, kind):
    import os

    action(desk, "open", path="ready.npz")
    ready = desk.session.current_file
    action(desk, "open", path="raw.npz")
    if kind == "batch":
        params = {"source_dir": ".", "preprocessing": {"use_ica": False, "input_sfreq": 250}}
        review = action(desk, "prepare", tool="batch_preprocess", params=params)["review"]
    elif kind == "agent":
        desk = agent_desk(desk)
        review = begin_approval(desk)
    else:
        review = action(desk, "prepare", tool="preprocess_eeg", params={"use_ica": False})["review"]
    reply = action(desk, "confirm", ticket=review["ticket"])
    item = next(
        f for f in reply["state"]["files"] if f.get("parent") and f["parent"].endswith("raw.npz")
    )
    output = Path(item["path"])
    assert action(desk, "file", path=str(output))["state"]["record"]["kind"] == "windowed"
    expected = output.stat()
    # Still a valid NPZ with an entirely different waveform, even at matching size and mtime.
    with np.load(output) as z:
        shape = z["data"].shape
    np.savez_compressed(output, data=np.zeros(shape), sfreq=250, channel_names=["F3", "F4", "C3", "C4"])
    with ZipFile(output, "a") as archive:
        archive.comment = b"x" * (expected.st_size - output.stat().st_size)
    assert output.stat().st_size == expected.st_size
    with np.load(output) as z:
        assert not z["data"].any()
    os.utime(output, ns=(expected.st_atime_ns, expected.st_mtime_ns))
    resumed = workbench.Workbench(desk.factory, desk.session.output_root)
    state = resumed.snapshot()
    assert "已改变" in state["record"].get("error", "")
    assert "analyze_spectrum" not in state["enabled"]
    action(resumed, "file", path=ready)
    with pytest.raises(ValueError, match="已改变"):
        action(resumed, "compare", sources=[ready, str(output)])
    assert resumed.session.current_file == ready
    broken = action(resumed, "file", path=str(output))["state"]
    assert "已改变" in broken["record"]["error"] and not broken["record"]["can_preview"]
    with pytest.raises(ValueError):
        action(resumed, "signal")


def test_same_basename_does_not_make_a_record_a_demo(desk):
    action(desk, "demo", name="TDBRAIN")
    fake = desk.session.data_root / "synthetic_TDBRAIN.npz"
    fake.write_bytes((desk.session.data_root / "ready.npz").read_bytes())
    state = action(desk, "open", path=fake.name)["state"]
    files = state["files"]
    assert len(files) == 2
    assert [f["sample"] for f in files] == [False, True]
    assert len({f["location"] for f in files}) == 2
    assert not state["record"]["sample"]
    with pytest.raises(ValueError, match="连续"):
        action(desk, "configure", params={"mat_unit": "V"})


@pytest.mark.parametrize("sample", ["continuous", "PRED_CT", "TDBRAIN"])
def test_demo_cache_is_verified_before_labeling_or_opening(desk, sample):
    state = action(desk, "demo", name=sample)["state"]
    assert state["record"]["sample"]
    dest = Path(state["source"])
    original = dest.stat()
    assert action(desk, "demo", name=sample)["state"]["source"] == str(dest)
    assert dest.stat().st_mtime_ns == original.st_mtime_ns
    changed = (desk.session.data_root / "ready.npz").read_bytes()
    dest.write_bytes(changed)
    updated = action(desk, "sync", reload=True)["state"]
    assert not updated["files"][0]["sample"] and not updated["record"]["sample"]
    assert "示例" in updated["record"]["error"]
    with pytest.raises(ValueError, match="示例"):
        action(desk, "demo", name=sample)
    assert dest.read_bytes() == changed


def test_local_models_are_validated_and_persist_per_chat(desk, monkeypatch):
    monkeypatch.setattr(workbench, "discover", lambda url: {"models": ["a", "b"]})
    previous = desk.session
    previous._model = object()
    assert action(desk, "models")["models"] == ["a", "b"]
    with pytest.raises(ValueError, match="不可用"):
        action(desk, "settings", model="missing")
    assert action(desk, "settings", model="b")["state"]["model"] == "b"
    assert previous._model is None
    assert desk.factory(previous.session_id).model_name == "b"


def test_model_detection_rejects_nonlocal_endpoints():
    from eeg_agent_ui.local_models import discover
    for url in ("https://remote.invalid/v1", "http://localhost@remote.invalid", "file:///tmp"):
        assert discover(url)["models"] == []


def test_cloud_switch_never_stores_the_key(desk, monkeypatch):
    monkeypatch.setenv("BRAINVELA_DEEPSEEK_API_KEY", "")
    with pytest.raises(ValueError, match="DeepSeek"):
        action(desk, "settings", provider="deepseek", model="deepseek-flash")
    monkeypatch.setenv("BRAINVELA_DEEPSEEK_API_KEY", "secret-for-test")
    state = action(desk, "settings", provider="deepseek", model="deepseek-v4-pro")["state"]
    assert state["provider"] == "deepseek"
    assert "secret-for-test" not in json.dumps(state)
    saved = desk.session.store.get(desk.session.session_id)
    assert saved["base_url"] == "https://api.deepseek.com"
    assert "secret-for-test" not in str(saved)
    monkeypatch.setattr(workbench, "discover", lambda url: {"models": ["qwen4"]})
    result = action(desk, "settings", model="qwen4")
    assert result["state"]["provider"] == "configured"
    assert desk.session.base_url != saved["base_url"]
