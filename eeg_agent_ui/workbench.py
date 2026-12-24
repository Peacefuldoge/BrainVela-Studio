"""Button-based navigation and direct Core tools for a single-user workspace."""
import asyncio
import json
from pathlib import Path

import chainlit as cl

from eeg_agent_ui.rag_format import format_rag_result
from eeg_agent_ui.workspace import Workspace

PLOTS = {"traces": "波形", "psd": "功率谱", "fc_heatmap": "连接矩阵", "channel_qc": "通道质控"}


def store(session):
    return Workspace(session.output_root)


def project_of(session):
    db = store(session)
    db.attach(session.session_id, "未分组", session.session_id)
    return db.query("SELECT project FROM chats WHERE id=?", (session.session_id,))[0][0]


def button(op, label, value=""):
    session = cl.user_session.get("eeg_session")
    return cl.Action(name="workspace", label=label,
                     payload={"op": op, "value": str(value), "session": session.session_id})


async def panel(session):
    project = project_of(session)
    db = store(session)
    title = db.query("SELECT title FROM chats WHERE id=?", (session.session_id,))[0][0]
    files = db.query("SELECT path FROM files WHERE project=? ORDER BY path", (project,))
    results = db.query("SELECT id,title,source FROM results WHERE project=? ORDER BY id DESC", (project,))
    source = session.current_file or ""
    props = dict(project=project, title=title, session=session.session_id, source=source,
                 filename=Path(source).name, projects=[r[0] for r in db.query("SELECT name FROM projects ORDER BY name")],
                 chats=db.query("SELECT id,project,title FROM chats ORDER BY rowid DESC"),
                 files=[(path, Path(path).name) for path, in files],
                 results=[(i, f"#{i} {name} · {Path(path).name}") for i, name, path in results],
                 plots=list(PLOTS.items()) if source.lower().endswith(".npz") else [],
                 rag_enabled=bool(getattr(session, "rag_enabled", False)))
    element = cl.user_session.get("workspace_panel")
    if element:
        element.props = props
        element.content = json.dumps(props)
        await element.update()
    else:
        element = cl.CustomElement(name="EEGWorkspace", props=props, display="inline")
        await cl.Message(content="", elements=[element]).send()
        cl.user_session.set("workspace_panel", element)


async def show_result(title, source, result, root):
    if isinstance(result, dict) and "citations" in result and "query" in result:
        await cl.Message(content=format_rag_result(result)).send()
        return
    figures = []
    for name in result.get("generated_figures", []):
        path = Path(name).resolve()
        if path.is_relative_to(root) and path.is_file() and path.suffix.lower() == ".png":
            figures.append(cl.Image(path=str(path), name=title, display="inline"))
    content = f"**{title}** · {Path(source).name}"
    if not figures or result.get("skipped_plots"):
        content += "\n```json\n" + json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n```"
    await cl.Message(content=content, elements=figures).send()


async def handle(payload, new_session, upload):
    s = cl.user_session.get("eeg_session")
    if payload["session"] != s.session_id:
        await panel(s)
        return
    db = store(s)
    project = project_of(s)
    op, value = payload["op"], payload["value"]
    if op == "projects":
        rows = db.query("SELECT name FROM projects ORDER BY name")
        actions = [button("open_project", name, name) for name, in rows]
        await cl.Message(content="项目", actions=actions + [button("new_project", "新建项目")]).send()
    elif op in ("new_project", "new_chat"):
        answer = await cl.AskUserMessage(content="输入项目名称" if op == "new_project" else "输入对话标题").send()
        if not answer or not answer["output"].strip():
            return
        name = answer["output"].strip()
        if op == "new_project":
            db.query("INSERT INTO projects VALUES (?)", (name,))
            project = name
        elif value:
            project = value
        s = new_session()
        db.attach(s.session_id, project, "项目讨论" if op == "new_project" else name)
        cl.user_session.set("eeg_session", s)
        await panel(s)
    elif op in ("chats", "open_project"):
        project = value if op == "open_project" else project
        rows = db.query("SELECT id,title FROM chats WHERE project=? ORDER BY rowid DESC", (project,))
        actions = [button("open_chat", title, sid) for sid, title in rows]
        if project == project_of(s):
            actions.append(button("new_chat", "新建对话"))
        await cl.Message(content=f"{project} · 选择对话", actions=actions).send()
    elif op == "open_chat":
        s = new_session(value)
        cl.user_session.set("eeg_session", s)
        await panel(s)
        for entry in s.get_history(limit=30):
            await cl.Message(author="User" if entry["role"] == "user" else "EEG-Agent",
                             content=entry["content"]).send()
    elif op == "upload":
        await upload()
    elif op == "files":
        rows = db.query("SELECT path FROM files WHERE project=? ORDER BY path", (project,))
        await cl.Message(content="选择共享文件" if rows else "项目中还没有文件",
                         actions=[button("file", Path(p).name, p) for p, in rows]).send()
    elif op == "file":
        if not db.query("SELECT 1 FROM files WHERE project=? AND path=?", (project, value)):
            raise ValueError("此文件不属于当前项目")
        s.set_file(value)
        await panel(s)
    elif op in ("inspect", "plot", "preprocess"):
        source = s.current_file
        if "source" in payload and payload["source"] != source:
            raise ValueError("当前记录已切换，请重新选择工具")
        if not source:
            raise ValueError("请先选择文件")
        tool, title, args = "inspect_eeg", "检查记录", {"source": source}
        if op == "plot":
            tool, title = "visualize_eeg", PLOTS[value]
            args["plots"] = value
        if op == "preprocess":
            tool, title = "preprocess_eeg", "预处理"
            confirmation = await cl.AskActionMessage(
                content=f"对 {Path(source).name} 执行 Core 默认预处理？目标 250 Hz，带通 0.5–45 Hz，窗长 1 秒，启用 ICA。",
                actions=[cl.Action(name="confirm_process", label="确认运行", payload={"run": True}),
                         cl.Action(name="cancel_process", label="取消", payload={"run": False})],
            ).send()
            if not confirmation or not confirmation.get("payload", {}).get("run"):
                return
        async with cl.Step(name=title, type="tool"):
            result = await asyncio.to_thread(s.tools.invoke, tool, args)
        if result.get("output_npz"):
            db.remember_file(project, result["output_npz"])
        db.save_result(project, title, source, result)
        await panel(cl.user_session.get("eeg_session"))
        await show_result(title, source, result, s.output_root)
    elif op == "rag_search":
        if not getattr(s, "rag_enabled", False):
            await cl.Message(content="RAG 知识库未启用。请设置环境变量 `EEG_RAG_BASE_URL`（例如 `http://127.0.0.1:8010`）后重启。").send()
            return
        answer = await cl.AskUserMessage(content="请输入要检索的 EEG 文献或规范问题").send()
        if not answer or not answer["output"].strip():
            return
        query = answer["output"].strip()
        async with cl.Step(name="检索文献/规范", type="tool"):
            result = await asyncio.to_thread(s.query_rag, query)
        db.save_result(project, f"文献检索: {query[:30]}", s.current_file or "RAG", result)
        await panel(cl.user_session.get("eeg_session"))
        await cl.Message(content=format_rag_result(result)).send()
    elif op == "results":
        rows = db.query("SELECT id,title,source FROM results WHERE project=? ORDER BY id DESC", (project,))
        await cl.Message(content="项目分析结果" if rows else "尚无工具结果",
                         actions=[button("result", f"#{i} {title} · {Path(src).name}", i)
                                  for i, title, src in rows]).send()
    elif op == "result":
        title, src, data = db.query("SELECT title,source,result FROM results WHERE project=? AND id=?",
                                    (project, value))[0]
        await show_result(title, src, json.loads(data), s.output_root)
