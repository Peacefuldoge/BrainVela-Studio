"""Migration and storage tests against on-disk SQLite."""

import json
import sqlite3

import pytest

from eeg_agent_ui.workspace import Workspace


def test_old_results_remain_readable_and_pins_survive_restart(tmp_path):
    db = sqlite3.connect(tmp_path / "workspace.sqlite3")
    db.executescript("""
        CREATE TABLE chats(id TEXT PRIMARY KEY, project TEXT, title TEXT);
        INSERT INTO chats VALUES ('old','研究','原对话');
        CREATE TABLE files(project TEXT, path TEXT, PRIMARY KEY(project,path));
        INSERT INTO files VALUES ('研究','sample.npz');
        CREATE TABLE results(id INTEGER PRIMARY KEY, project TEXT, title TEXT, source TEXT, result TEXT);
        INSERT INTO results VALUES(1,'研究','旧记录','sample.npz','{"sfreq": 128}');
    """)
    db.close()
    store = Workspace(tmp_path)
    store.attach("old", "未分组", "新标题")
    assert store.chat("old") == {"id": "old", "project": "研究", "title": "原对话"}
    assert store.result("研究", 1)["result"] == {"sfreq": 128}
    store.pin("研究", 1, True)
    restored = Workspace(tmp_path)
    assert restored.results("研究")[0]["pinned"]
    assert restored.files("研究")[0]["path"] == "sample.npz"
    assert "研究" in restored.projects()
    with pytest.raises(ValueError):
        restored.result("未分组", 1)
    with pytest.raises(ValueError):
        restored.pin("未分组", 1, False)


def test_active_project_uses_last_activated_chat_and_keeps_input_settings(tmp_path):
    store = Workspace(tmp_path)
    for i in ["a", "b", "c"]:
        store.attach(i, "A" if i != "c" else "B", "title")
        store.activate(i)
    store.activate("a")
    assert store.last_chat("A") == "a"
    assert store.last_chat("B") == "c"
    store.remember_file("A", "one.npy", settings={"input_sfreq": 250})
    store.remember_file("A", "one.npy")
    assert store.file("A", "one.npy")["settings"] == {"input_sfreq": 250}
    with pytest.raises(ValueError):
        store.file("B", "one.npy")
    assert Workspace(tmp_path).last_chat() == "a"


def test_archive_deduplicates_replayed_agent_steps_and_preserves_origin(tmp_path):
    store = Workspace(tmp_path)
    store.attach("s", "A", "session")
    source = tmp_path / "source.edf"
    new = tmp_path / "output.npz"
    new.touch()
    step = {
        "tool": "preprocess_eeg",
        "step": "E1",
        "status": "ok",
        "arguments": {"window_seconds": 2},
        "result": {"output_npz": str(new)},
    }
    record = {
        "input_file": str(source),
        "session_id": "s",
        "thread_id": "th",
        "trace": [step],
        "latest_npz": str(new),
        "status": "awaiting_approval",
    }
    store.archive_agent(record)
    record["trace"].append(
        {
            "tool": "inspect_eeg",
            "step": "E2",
            "status": "ok",
            "arguments": {"source": str(new)},
            "result": {"sfreq": 250},
        }
    )
    store.archive_agent(record)
    rows = store.results("A")
    assert len(rows) == 2
    assert store.result("A", rows[-1]["id"])["parameters"] == {"window_seconds": 2}
    assert {r["source"] for r in rows} == {str(source), str(new)}
    assert all(r["run_id"] == "th" and r["origin"] == "agent" for r in rows)
    assert store.file("A", new)["parent"] == str(source)
    assert store.results("B") == []
    assert json.dumps(rows)


def test_task_logs_remain_bound_to_the_input_project(tmp_path):
    store = Workspace(tmp_path)
    store.attach("session", "A", "s")
    store.start_job("x", "session", "f", "batch_preprocess", {"recursive": True})
    store.progress("x", {"index": 1, "total": 2})
    assert store.jobs("A")[0]["progress"]["total"] == 2
    store.finish_job("x", "failed", error="Missing data")
    assert Workspace(tmp_path).jobs("A")[0]["error"] == "Missing data"
    assert not store.jobs("B")
    with pytest.raises(ValueError):
        store.job("B", "x")


def test_v3_records_gain_output_digest_without_rebinding_history(tmp_path):
    store = Workspace(tmp_path)
    store.attach("s", "A", "session")
    store.remember_file("A", "raw.npy", settings={"input_sfreq": 250})
    store.remember_file("A", "processed.npz", parent="raw.npy", kind="windowed")
    # Reproduce the previous files table independently of the latest migration.
    with store.connect() as db:
        db.executescript("""
            ALTER TABLE files RENAME TO previous_files;
            CREATE TABLE files(project TEXT,path TEXT,parent TEXT,settings TEXT DEFAULT '{}',kind TEXT,
                               PRIMARY KEY(project,path));
            INSERT INTO files SELECT project,path,parent,settings,kind FROM previous_files;
            DROP TABLE previous_files;
            PRAGMA user_version=3;
        """)
    restored = Workspace(tmp_path)
    assert restored.file("A", "processed.npz")["output_sha256"] is None
    assert restored.file("A", "raw.npy")["settings"] == {"input_sfreq": 250}
    restored.remember_file("A", "processed.npz", output_sha256="a" * 64)
    restored.remember_file("A", "processed.npz", output_sha256="b" * 64)
    assert restored.file("A", "processed.npz")["output_sha256"] == "a" * 64
    assert restored.file("A", "processed.npz")["parent"] == "raw.npy"
    assert restored.query("PRAGMA user_version") == [(4,)]


def test_migration_uses_only_preexisting_digests_for_matching_record_and_project(tmp_path):
    db = sqlite3.connect(tmp_path / "workspace.sqlite3")
    db.executescript("""
        CREATE TABLE files(project TEXT,path TEXT, PRIMARY KEY(project,path));
        INSERT INTO files VALUES ('A','one.npz'), ('B','one.npz'),('A','two.npz'),('A','bad.npz');
        CREATE TABLE results(id INTEGER PRIMARY KEY, project TEXT, title TEXT,source TEXT,result TEXT);
        PRAGMA user_version=3;
    """)
    for i, (name, value) in enumerate(
        [("one.npz", "a" * 64), ("two.npz", "bad"), ("one.npz", "b" * 64)]
    ):
        result = {"output_npz": name, "artifact_sha256": {"output_npz": value}}
        db.execute("INSERT INTO results VALUES (?,'A','old','raw',?)", (i + 1, json.dumps(result)))
    db.execute("INSERT INTO results VALUES (42,'A','bad','raw','{broken json')")
    db.commit()
    db.close()
    store = Workspace(tmp_path)
    assert store.file("A", "one.npz")["output_sha256"] == "a" * 64
    assert store.file("B", "one.npz")["output_sha256"] is None
    assert store.file("A", "two.npz")["output_sha256"] is None
    assert store.file("A", "bad.npz")["output_sha256"] is None
