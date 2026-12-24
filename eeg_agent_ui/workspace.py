"""Project membership and shared assets for the local Chainlit workspace."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path


class Workspace:
    def __init__(self, root):
        self.path = Path(root) / "workspace.sqlite3"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects(name TEXT PRIMARY KEY);
                INSERT OR IGNORE INTO projects VALUES ('未分组');
                CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, project TEXT, title TEXT);
                CREATE TABLE IF NOT EXISTS files(project TEXT, path TEXT, PRIMARY KEY(project,path));
                CREATE TABLE IF NOT EXISTS results(id INTEGER PRIMARY KEY, project TEXT,
                    title TEXT, source TEXT, result TEXT);
            """)

    def query(self, sql, args=()):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql, args).fetchall()

    def attach(self, session, project, title):
        self.query("INSERT OR IGNORE INTO chats VALUES (?,?,?)", (session, project, title))

    def remember_file(self, project, path):
        self.query("INSERT OR IGNORE INTO files VALUES (?,?)", (project, str(path)))

    def save_result(self, project, title, source, result):
        self.query("INSERT INTO results(project,title,source,result) VALUES (?,?,?,?)",
                   (project, title, str(source), json.dumps(result, ensure_ascii=False, default=str)))
