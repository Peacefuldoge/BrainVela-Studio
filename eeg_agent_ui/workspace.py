"""Local workspace index. Core remains the owner of conversations and checkpoints."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import uuid
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from eeg_agent_ui.artifacts import bind_artifacts
from eeg_agent_ui.catalog import TITLES

# Do not display a job from a previous process as still running.
_PROCESS = uuid.uuid4().hex


def utcnow():
    return datetime.now(UTC).isoformat()


def json_value(obj):
    """Convert scientific results to strict JSON. Missing measurements stay missing."""
    if isinstance(obj, dict):
        return {str(k): json_value(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_value(v) for v in obj]
    if hasattr(obj, "tolist"):
        return json_value(obj.tolist())
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, Path):
        return str(obj)
    return obj


def encode(obj):
    return json.dumps(json_value(obj), ensure_ascii=False, allow_nan=False, default=str)


class Workspace:
    def __init__(self, root):
        self.path = Path(root) / "workspace.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > 4:
                raise RuntimeError("当前项目数据库版本更高，请升级工作台。")
            if version == 4:
                return
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS projects(name TEXT PRIMARY KEY);
                INSERT OR IGNORE INTO projects VALUES ('未分组');
                CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, project TEXT, title TEXT);
                INSERT OR IGNORE INTO projects SELECT DISTINCT project FROM chats;
                CREATE TABLE IF NOT EXISTS files(project TEXT, path TEXT, PRIMARY KEY(project,path));
                CREATE TABLE IF NOT EXISTS results(id INTEGER PRIMARY KEY, project TEXT,
                    title TEXT, source TEXT, result TEXT);
                CREATE TABLE IF NOT EXISTS jobs(
                    id TEXT PRIMARY KEY, session_id TEXT, project TEXT, tool TEXT, source TEXT,
                    parameters TEXT, status TEXT, progress TEXT, error TEXT, result_id INTEGER,
                    started TEXT, updated TEXT, process TEXT);
                CREATE INDEX IF NOT EXISTS jobs_project ON jobs(project,updated);
            """)
            additions = {
                "chats": {"activated": "INTEGER DEFAULT 0"},
                "files": {
                    "parent": "TEXT",
                    "settings": "TEXT DEFAULT '{}'",
                    "kind": "TEXT",
                    "output_sha256": "TEXT",
                },
                "results": {
                    "session_id": "TEXT",
                    "run_id": "TEXT",
                    "step": "TEXT",
                    "tool": "TEXT",
                    "origin": "TEXT DEFAULT 'direct'",
                    "parameters": "TEXT DEFAULT '{}'",
                    "created": "TEXT",
                    "status": "TEXT DEFAULT 'completed'",
                    "pinned": "INTEGER DEFAULT 0",
                    "related_id": "INTEGER",
                },
            }
            for table, columns in additions.items():
                existing = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
                for column, datatype in columns.items():
                    if column not in existing:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {datatype}")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS result_step ON results(project,run_id,step)")
            db.execute("CREATE INDEX IF NOT EXISTS result_project ON results(project,pinned,id)")
            # An older result may already include the original SHA-256. Bind the
            # earliest such digest for this exact project and path. Never hash a
            # present-day file to manufacture evidence about a previous run.
            for row in db.execute(
                "SELECT project,result FROM results WHERE result LIKE '%artifact_sha256%' ORDER BY id"
            ):
                try:
                    result = json.loads(row["result"])
                except (TypeError, ValueError, RecursionError):
                    continue
                if not isinstance(result, dict) or not isinstance(result.get("artifact_sha256"), dict):
                    continue
                digest = result["artifact_sha256"].get("output_npz")
                path = result.get("output_npz")
                if (
                    isinstance(path, str)
                    and path
                    and isinstance(digest, str)
                    and re.fullmatch("[a-fA-F0-9]{64}", digest)
                ):
                    db.execute(
                        "UPDATE files SET output_sha256=? WHERE project=? AND path=? AND output_sha256 IS NULL",
                        (digest.lower(), row["project"], path),
                    )
            db.execute("PRAGMA user_version=4")

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def query(self, sql, args=()):
        with self.connect() as db:
            return [tuple(r) for r in db.execute(sql, args)]

    def rows(self, sql, args=()):
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql, args)]

    def _one(self, sql, args, error):
        rows = self.rows(sql, args)
        if not rows:
            raise ValueError(error)
        return rows[0]

    def projects(self):
        return [r[0] for r in self.query("SELECT name FROM projects ORDER BY name")]

    def attach(self, session, project, title):
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO projects(name) VALUES (?)", (project,))
            db.execute(
                "INSERT OR IGNORE INTO chats(id,project,title) VALUES (?,?,?)",
                (session, project, title),
            )

    def chat(self, session):
        return self._one("SELECT id,project,title FROM chats WHERE id=?", (session,), "对话不存在")

    def chats(self, project):
        return self.rows(
            "SELECT id,title FROM chats WHERE project=? ORDER BY activated DESC,rowid DESC", (project,)
        )

    def activate(self, session):
        self.query(
            "UPDATE chats SET activated=(SELECT MAX(activated)+1 FROM chats) WHERE id=?", (session,)
        )

    def last_chat(self, project=None):
        rows = self.query(
            "SELECT id FROM chats WHERE ? IS NULL OR project=? "
            "ORDER BY activated DESC,rowid DESC LIMIT 1",
            (project, project),
        )
        return rows[0][0] if rows else None

    def remember_file(
        self, project, path, *, parent=None, settings=None, kind=None, output_sha256=None
    ):
        with self.connect() as db:
            db.execute(
                """INSERT INTO files(project,path,parent,settings,kind,output_sha256) VALUES (?,?,?,?,?,?)
                        ON CONFLICT(project,path) DO UPDATE SET
                        parent=COALESCE(excluded.parent,files.parent),
                        kind=COALESCE(excluded.kind,files.kind),
                        output_sha256=COALESCE(files.output_sha256,excluded.output_sha256),
                        settings=CASE WHEN ? THEN excluded.settings ELSE files.settings END""",
                (
                    project,
                    str(path),
                    str(parent) if parent else None,
                    encode(settings or {}),
                    kind,
                    output_sha256,
                    settings is not None,
                ),
            )

    def remember_batch(self, project, pairs, settings):
        """Register a batch in one transaction. Preserve existing input settings."""
        with self.connect() as db:
            db.executemany(
                """INSERT OR IGNORE INTO files(project,path,settings,kind)
                              VALUES (?,?,?,'continuous')""",
                (
                    (
                        project,
                        source,
                        encode(
                            settings if Path(source).suffix.lower() in (".npz", ".npy", ".mat") else {}
                        ),
                    )
                    for source, _, _ in pairs
                ),
            )
            db.executemany(
                """INSERT INTO files(project,path,parent,kind,output_sha256) VALUES (?,?,?,'windowed',?)
                              ON CONFLICT(project,path) DO UPDATE SET parent=excluded.parent,kind='windowed',
                              output_sha256=COALESCE(files.output_sha256,excluded.output_sha256)""",
                ((project, str(output), source, digest) for source, output, digest in pairs if output),
            )

    @staticmethod
    def _file(row):
        row["settings"] = json.loads(row["settings"] or "{}")
        row["name"] = Path(row["path"]).name
        return row

    def file(self, project, path):
        return self._file(
            self._one(
                "SELECT path,parent,settings,kind,output_sha256 FROM files WHERE project=? AND path=?",
                (project, str(path)),
                "文件不属于当前项目",
            )
        )

    def files(self, project):
        return [
            self._file(row)
            for row in self.rows(
                "SELECT path,parent,settings,kind FROM files WHERE project=? ORDER BY rowid DESC",
                (project,),
            )
        ]

    def save_result(
        self,
        project,
        title,
        source,
        result,
        *,
        session_id=None,
        run_id=None,
        step="0",
        tool=None,
        parameters=None,
        origin="direct",
        status="completed",
        pinned=False,
        related_id=None,
    ):
        result = bind_artifacts(self.path.parent, result)
        if tool == "transform_eeg" and result.get("channel"):
            where = (f"点 {result['start_sample'] + 1}" if result.get("kind") == "counts"
                     else f"{result['start_sec']:g} s")
            title = f"{result['method'].upper()} · {result['channel']} · {where}"
            if result.get("kind") == "windowed":
                title += f" · 窗 {result['window'] + 1}"
        with self.connect() as db:
            cursor = db.execute(
                """
                INSERT INTO results(project,title,source,result,session_id,run_id,step,tool,
                                      parameters,created,origin,status,pinned,related_id)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(project,run_id,step) DO NOTHING""",
                (
                    project,
                    title,
                    str(source),
                    encode(result),
                    session_id,
                    run_id,
                    str(step),
                    tool,
                    encode(parameters or {}),
                    utcnow(),
                    origin,
                    status,
                    int(pinned),
                    related_id,
                ),
            )
            if cursor.rowcount:
                return cursor.lastrowid
            return db.execute(
                "SELECT id FROM results WHERE project=? AND run_id=? AND step=?",
                (project, run_id, str(step)),
            ).fetchone()[0]

    def results(self, project):
        return self.rows(
            """SELECT id,title,source,tool,session_id,run_id,origin,created,status,pinned,related_id,
                          CASE WHEN tool='transform_eeg' THEN json_extract(result, '$.kind') END AS transform_kind
                          FROM results WHERE project=? ORDER BY pinned DESC,id DESC""",
            (project,),
        )

    def result(self, project, result_id):
        row = self._one(
            "SELECT * FROM results WHERE project=? AND id=?",
            (project, result_id),
            "结果不属于当前项目或已不可用",
        )
        row["result"] = json.loads(row["result"])
        row["parameters"] = json.loads(row["parameters"])
        return row

    def pin(self, project, result_id, pinned):
        with self.connect() as db:
            changed = db.execute(
                "UPDATE results SET pinned=? WHERE project=? AND id=?",
                (int(pinned), project, result_id),
            )
            if not changed.rowcount:
                raise ValueError("结果不属于当前项目")

    def archive_agent(self, record):
        """A resumed graph includes earlier trace entries. Store each step only once."""
        session_id = record["session_id"]
        project = self.chat(session_id)["project"]
        run_id = record["thread_id"]
        saved = []
        for index, entry in enumerate(record.get("trace", [])):
            tool = entry.get("tool")
            if tool == "search_eeg_literature":
                tool = "lookup_eeg_evidence"
            if not tool or not ("result" in entry or "error" in entry):
                continue
            params = entry.get("arguments") or {}
            data = entry.get("result") or {"error": entry.get("error")}
            if not isinstance(data, dict):
                data = {"value": data}
            source = params.get("source_dir") or params.get("source") or data.get("source")
            if not source or tool == "lookup_eeg_evidence":
                source = record.get("input_file") or ""
            if data.get("output_npz"):
                self.remember_file(project, source, kind="continuous")
                self.remember_file(
                    project,
                    data["output_npz"],
                    parent=source,
                    kind="windowed",
                    output_sha256=(data.get("artifact_sha256") or {}).get("output_npz"),
                )
            if tool == "lookup_eeg_evidence":
                data = {k: v for k, v in data.items() if k not in {"hits", "rag_base_url"}}
            status = "failed" if "error" in entry else "completed"
            if data.get("status") == "partial_failure" or data.get("skipped_plots"):
                status = "partial_failure"
            saved.append(
                self.save_result(
                    project,
                    TITLES.get(tool, tool),
                    source,
                    data,
                    session_id=session_id,
                    run_id=run_id,
                    tool=tool,
                    step=str(index),
                    origin="agent",
                    parameters=params,
                    status=status,
                )
            )
        if record.get("latest_npz"):
            self.remember_file(project, record["latest_npz"])
        return saved

    def start_job(self, job_id, session_id, source, tool, parameters):
        now = utcnow()
        project = self.chat(session_id)["project"]
        self.query(
            """INSERT INTO jobs(id,session_id,project,tool,source,parameters,status,progress,
                   started,updated,process) VALUES(?,?,?,?,?,?,'running','{}',?,?,?)""",
            (job_id, session_id, project, tool, str(source), encode(parameters), now, now, _PROCESS),
        )

    def progress(self, job_id, progress):
        self.query(
            "UPDATE jobs SET progress=?,updated=? WHERE id=?", (encode(progress), utcnow(), job_id)
        )

    def finish_job(self, job_id, status, *, result_id=None, error=None):
        self.query(
            "UPDATE jobs SET status=?,result_id=?,error=?,updated=? WHERE id=?",
            (status, result_id, error, utcnow(), job_id),
        )

    @staticmethod
    def _job(row):
        row["progress"] = json.loads(row["progress"] or "{}")
        if "parameters" in row:
            row["parameters"] = json.loads(row["parameters"])
        if row.pop("process") != _PROCESS and row["status"] == "running":
            row["status"] = "interrupted"
        return row

    def jobs(self, project):
        return [
            self._job(r)
            for r in self.rows(
                """SELECT id,session_id,tool,source,status,progress,error,result_id,started,updated,process
               FROM jobs WHERE project=? ORDER BY updated DESC LIMIT 100""",
                (project,),
            )
        ]

    def job(self, project, job_id):
        return self._job(
            self._one(
                "SELECT * FROM jobs WHERE project=? AND id=?", (project, job_id), "任务不属于当前项目"
            )
        )
