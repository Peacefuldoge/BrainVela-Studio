"""Optional Chainlit client: real-time streaming + HITL + explicit session recovery.

The local Core SQLite store is not a replacement for Chainlit's optional
multi-user/authentication data layer. This UI targets trusted, single-user use.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import uuid
from pathlib import Path

import chainlit as cl
import matplotlib

# All Web plots are written to disk in worker threads. Tk/Qt can abort
# the entire process on finalisation, even after a successful download.
matplotlib.use("Agg")
from chainlit.input_widget import Select

from eeg_agent_ui.compat import STRATEGIES, SUPPORTED_RAW, EEGSession, check_web_core
from eeg_agent_ui.outputs import files_for
from eeg_agent_ui.rag_format import (
    format_rag_result,
    format_trace_citations,
    session_rag_kwargs,
)
from eeg_agent_ui.web_assets import publish
from eeg_agent_ui.workbench import Workbench

check_web_core()

_demo = Path("examples/demo_npz")
if not _demo.is_dir():
    _demo = Path(__file__).with_name("samples")
DATA_ROOT = Path(os.getenv("EEG_DATA_ROOT", str(_demo))).resolve()
OUTPUT_ROOT = Path(os.getenv("EEG_OUTPUT_ROOT", "./agent_runs")).resolve()
MODEL = os.getenv("EEG_LLM_MODEL", "qwen3-8b")
BASE_URL = os.getenv("EEG_LLM_BASE_URL", "http://127.0.0.1:8000/v1")
RAG_BASE_URL = os.getenv("EEG_RAG_BASE_URL") or os.getenv("RAG_BASE_URL") or ""
RAG_API_KEY = os.getenv("EEG_RAG_API_KEY") or os.getenv("RAG_API_KEY") or ""


def new_session(session_id=None):
    return EEGSession(
        data_root=DATA_ROOT,
        output_root=OUTPUT_ROOT,
        model=MODEL,
        base_url=BASE_URL,
        session_id=session_id,
        **session_rag_kwargs(EEGSession, RAG_BASE_URL, RAG_API_KEY),
    )


async def async_events(factory):
    """Consume the synchronous Core generator in a worker; never block Chainlit."""
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue()

    def worker():
        try:
            for event in factory():
                loop.call_soon_threadsafe(queue.put_nowait, ("event", event))
        except BaseException as exc:  # noqa: BLE001 - re-raised in the async consumer below
            loop.call_soon_threadsafe(queue.put_nowait, ("error", exc))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, ("end", None))

    threading.Thread(target=worker, daemon=True).start()
    while True:
        kind, value = await queue.get()
        if kind == "end":
            break
        if kind == "error":
            raise value
        yield value


def artifacts(report):
    files = []
    seen = set()
    for result in [report, *(e.get("result") for e in report.get("trace", []))]:
        if not isinstance(result, dict):
            continue
        for path in files_for(OUTPUT_ROOT, result):
            if path not in seen:
                files.append(cl.File(name=path.name, path=str(path)))
                seen.add(path)
    return files


async def display_events(factory):
    reply = cl.Message(content="")
    await reply.send()
    nodes = {}
    finished = None
    had_tokens = False
    async for ev in async_events(factory):
        kind = ev["type"]
        if kind == "token":
            await reply.stream_token(ev["text"])
            had_tokens = True
        elif kind == "node_started":
            name = ev["node"]
            step = cl.Step(name=name, type="tool")
            step.output = "执行中…"
            await step.send()
            nodes[name] = step
        elif kind == "node_completed":
            name = ev["node"]
            if name in nodes:
                step = nodes[name]
                step.output = "已完成 · " + ev.get("status", "running")
                await step.update()
        elif kind == "tool_progress":
            progress = ev.get("data", {})
            if progress.get("kind") == "batch_progress":
                await cl.Message(
                    content=f"Batch {progress.get('index')}/{progress.get('total')} · {progress.get('phase')} · {Path(progress.get('file', '')).name}"
                ).send()
            else:
                await cl.Message(content=f"⚙ {progress.get('tool')}: {progress.get('phase')}").send()
        elif kind in ("run_finished", "completed"):
            finished = ev.get("record", {"status": "completed", "answer": ev.get("answer", "")})
    if finished:
        if not had_tokens or finished.get("answer", "") != reply.content:
            reply.content = finished.get("answer", "") or f"Task status: {finished['status']}"
        await reply.update()
        if finished.get("thread_id"):
            desk = cl.user_session.get("desk")
            await asyncio.to_thread(desk.sync_agent, finished)
            await cl.Message(
                content=(f"**Status:** {finished['status']} · **Thread:** `{finished['thread_id']}`"),
                elements=artifacts(finished),
            ).send()
        citations_md = format_trace_citations(finished)
        if citations_md:
            await cl.Message(content=citations_md).send()
        if finished.get("status") == "awaiting_approval":
            await request_approval(finished["thread_id"], finished.get("pending") or [])
    return finished


async def request_approval(thread_id, requests):
    desk = cl.user_session.get("desk")
    info = await asyncio.to_thread(desk._review_agent, thread_id)
    review = desk.review
    details = f"- `{info['tool']}`: `{info['params']}`"
    if info.get("plan"):
        details += f"\n批次连续记录共 {info['plan']['n_files_discovered']} 条"
    details += "\n" + "\n".join(info["warnings"])
    response = await cl.AskActionMessage(
        content=f"### EEG operation requires approval\n{details}\n\nThread: `{thread_id}`",
        actions=[
            cl.Action(name="eeg_approve", payload={"approved": True}, label="Approve"),
            cl.Action(name="eeg_reject", payload={"approved": False}, label="Reject"),
            cl.Action(name="eeg_edit", payload={"edit": True}, label="Modify parameters"),
        ],
        timeout=600,
    ).send()
    if response is None:
        await cl.Message(
            content=f"未做出决定；任务已保存。可稍后输入 `/resume {thread_id}` 重新审批。"
        ).send()
        return
    payload = response.get("payload", {})
    s = desk.session
    if payload.get("edit"):
        answer = await cl.AskUserMessage(
            content='请输入修改参数的 JSON 对象，例如 {"target_sfreq": 200}；修改后必须再次审批。',
            timeout=600,
        ).send()
        if not answer:
            return
        try:
            changes = json.loads(answer["output"])
        except (ValueError, KeyError):
            await cl.Message(content="无效 JSON；任务仍等待审批。").send()
            return
        if not isinstance(changes, dict) or not changes:
            await cl.Message(content="请输入非空的 JSON 参数对象。").send()
            return
        await asyncio.to_thread(review.check, s, desk.ctx, info["ticket"])
        await display_events(
            lambda: s.resume_run(thread_id, parameters=changes, expected_updated_at=info["version"])
        )
    else:
        approved = bool(payload.get("approved", False))
        if approved:
            await asyncio.to_thread(review.check, s, desk.ctx, info["ticket"])
        desk.review = None
        await display_events(
            lambda: s.resume_run(
                thread_id,
                approved=approved,
                expected_updated_at=info["version"],
                input_proof=review.proof if approved else None,
            )
        )


def session_props(desk):
    """Only immutable boot data is sent as element props. Actions return updated views."""
    from chainlit.config import config

    settings = config.features.spontaneous_file_upload
    limit = settings.max_size_mb if settings and settings.max_size_mb else 512
    return {
        "initial": desk.snapshot(),
        "transport": cl.context.session.id,
        "upload_limit": min(limit, 512),
        "upload_enabled": not settings or settings.enabled,
    }


@cl.on_chat_start
async def start():
    from chainlit.config import public_dir

    publish(public_dir)
    desk = await asyncio.to_thread(Workbench, new_session, OUTPUT_ROOT)
    cl.user_session.set("desk", desk)
    cl.user_session.set("eeg_session", desk.session)
    await cl.ChatSettings(
        [
            Select(
                id="Strategy",
                label="Agent 策略",
                values=list(STRATEGIES),
                initial_index=STRATEGIES.index(desk.session.strategy),
            ),
            Select(id="Mode", label="对话模式", values=["chat", "agent"], initial_index=0),
        ]
    ).send()
    element = cl.CustomElement(name="EEGWorkspace", props=session_props(desk), display="inline")
    cl.user_session.set("workspace_panel", element)
    await cl.Message(content="", elements=[element]).send()


def file_reference(path):
    """Expose an already authorized result using the session-scoped Chainlit file endpoint."""
    session = cl.context.session
    if not path.is_file():
        raise ValueError("文件已移动或删除")
    key = str(uuid.uuid4())
    # The endpoint streams this path, avoiding a second 512 MB copy in memory.
    session.files[key] = {
        "id": key,
        "path": path,
        "name": path.name,
        "type": "image/png" if path.suffix == ".png" else "application/octet-stream",
        "size": path.stat().st_size,
    }
    return {"id": key, "name": path.name}


def uploaded_items(payload):
    items = []
    session = cl.context.session
    for item_id in payload["uploads"]:
        item = session.files.get(item_id)
        if not item or not Path(item["path"]).resolve().is_relative_to(
            Path(session.files_dir).resolve()
        ):
            raise ValueError("只能选择本次会话上传的文件")
        items.append((Path(item["path"]), item["name"]))
    return items


@cl.action_callback("workspace")
async def workspace_action(action):
    desk = cl.user_session.get("desk")
    payload = action.payload
    try:
        if payload.get("op") in ("download", "bundle"):
            if payload.get("ctx") != desk.ctx:
                raise ValueError("项目已切换，请刷新后重试")
            if payload["op"] == "download":
                path = await asyncio.to_thread(desk.artifact, payload["id"], payload["index"])
            else:
                path = await asyncio.to_thread(desk.bundle, payload["ids"])
            return {"file": file_reference(path)}
        uploads = uploaded_items(payload) if payload.get("op") == "upload" else None
        reply = await asyncio.to_thread(desk.dispatch, payload, uploads=uploads)
        cl.user_session.set("eeg_session", desk.session)
        return reply
    except Exception as exc:  # noqa: BLE001 - turn any tool error into an actionable UI response
        message = str(exc) or type(exc).__name__
        if hasattr(exc, "errors") and callable(exc.errors):
            from pydantic import ValidationError

            if isinstance(exc, ValidationError):
                message = " · ".join(f"{'.'.join(map(str, e['loc']))} {e['msg']}" for e in exc.errors())
        return {"error": message[:2000], "state": desk.snapshot() if not desk.lock.locked() else None}


@cl.on_settings_update
async def settings_update(settings):
    desk = cl.user_session.get("desk")
    await asyncio.to_thread(
        desk.dispatch,
        {
            "op": "settings",
            "ctx": desk.ctx,
            "strategy": settings.get("Strategy", "react"),
            "mode": settings.get("Mode", "chat"),
        },
    )


@cl.on_message
async def on_message(msg: cl.Message):
    """Preserve native streaming and slash commands for the optional chat view."""
    desk = cl.user_session.get("desk")
    if not desk.lock.acquire(blocking=False):
        await cl.Message(content="当前操作正在执行，请稍候").send()
        return
    try:
        await native_message(msg, desk)
    except Exception as exc:  # noqa: BLE001 - native chat is also a UI error boundary
        await cl.Message(content=f"操作失败 · {exc}").send()
    finally:
        desk.lock.release()


async def native_message(msg, desk):
    s = desk.session
    text = msg.content.strip()
    cmd, _, tail = text.partition(" ")
    if cmd == "/file":
        await asyncio.to_thread(desk.select, tail.strip().strip("\"'"))
        await cl.Message(content=f"已选择 EEG 文件：`{s.current_file}`").send()
    elif cmd == "/upload":
        files = await cl.AskFileMessage(
            content="选择 EEG 文件（最大 512 MB）",
            accept={"application/octet-stream": sorted(SUPPORTED_RAW)},
            max_size_mb=512,
            max_files=1,
        ).send()
        if files:
            path = await asyncio.to_thread(desk.upload, [(Path(f.path), f.name) for f in files])
            await cl.Message(content=f"上传完成：`{path}`").send()
    elif cmd in ("/chat", "/agent"):
        desk.mode = cmd.lstrip("/")
        await cl.Message(content="Mode: " + desk.mode).send()
    elif cmd == "/strategy":
        s.set_strategy(tail.strip())
        await cl.Message(content="Strategy: " + s.strategy).send()
    elif cmd == "/clear":
        s.clear()
        await cl.Message(content="Conversation history cleared").send()
    elif cmd == "/rag":
        if not tail.strip():
            await cl.Message(content="用法：`/rag <检索问题>`").send()
        elif not s.rag_enabled:
            await cl.Message(content="请设置 EEG_RAG_BASE_URL 后重启").send()
        else:
            from eeg_agent_ui.operations import invoke

            row = await asyncio.to_thread(invoke, desk, "lookup_eeg_evidence", {"query": tail.strip()})
            await cl.Message(content=format_rag_result(row["result"])).send()
    elif cmd == "/status":
        await cl.Message(
            content=f"Session `{s.session_id}` · {s.strategy} · `{s.current_file}` · RAG {s.rag_enabled}"
        ).send()
    elif cmd == "/sessions":
        await cl.Message(
            content="\n".join(f"- `{x['session_id']}` · {x['updated_at']}" for x in s.list_sessions())
        ).send()
    elif cmd == "/use":
        s = new_session(tail.strip())
        desk.db.attach(s.session_id, "未分组", s.session_id)
        desk.activate(s)
        cl.user_session.set("eeg_session", s)
        await cl.Message(content=f"已恢复 `{s.session_id}` · `{s.current_file}`").send()
    elif cmd == "/history":
        for entry in s.get_history(limit=30):
            await cl.Message(
                author="User" if entry["role"] == "user" else "EEG-Agent", content=entry["content"]
            ).send()
    elif cmd == "/runs":
        await cl.Message(
            content="\n".join(
                f"- `{r['thread_id']}` · {r['status']} · {r['task'][:80]}" for r in s.list_runs()
            )
            or "暂无任务"
        ).send()
    elif cmd == "/resume":
        run = s.get_run(tail.strip())
        if run["status"] == "awaiting_approval":
            await request_approval(tail.strip(), run["pending"] or [])
        else:
            await display_events(lambda: s.resume_run(tail.strip()))
    elif cmd == "/edit":
        thread_id, sep, params = tail.strip().partition(" ")
        if not sep:
            raise ValueError('用法 /edit THREAD_ID {"target_sfreq":200}')
        version = s.get_run(thread_id)["updated_at"]
        if desk.review and desk.review.data.get("thread") == thread_id:
            version = desk.review.data["version"]
        await display_events(
            lambda: s.resume_run(thread_id, parameters=json.loads(params), expected_updated_at=version)
        )
    elif cmd in ("/approve", "/reject"):
        thread_id = tail.strip()
        version = s.get_run(thread_id)["updated_at"]
        proof = None
        if desk.review and desk.review.data.get("thread") == thread_id:
            version = desk.review.data["version"]
        if cmd == "/approve":
            review = desk.review
            if not review or review.data.get("thread") != thread_id:
                run = s.get_run(thread_id)
                await request_approval(thread_id, run["pending"] or [])
                return
            await asyncio.to_thread(review.check, s, desk.ctx, review.data["ticket"])
            version = review.data["version"]
            proof = review.proof
        desk.review = None
        await display_events(
            lambda: s.resume_run(
                thread_id, approved=(cmd == "/approve"), expected_updated_at=version, input_proof=proof
            )
        )
    elif text and desk.mode == "chat":
        await display_events(lambda: s.stream_chat(text))
    elif text:
        desk._require_current()
        await display_events(lambda: s.stream_agent(text, input_settings=desk.record["settings"]))
