"""Shared RAG formatting and session-wiring helpers for BrainVela Studio."""
from __future__ import annotations

import inspect
import os
from typing import Any


def setting(name: str, default: str = "") -> str:
    """Prefer explicit BrainVela settings, including an intentionally empty value."""
    return os.getenv("BRAINVELA_" + name, os.getenv("EEG_" + name, default))


def get_rag_env() -> tuple[str, str]:
    """Return (rag_base_url, rag_api_key) from standard env vars with fallbacks."""
    base_url = os.getenv(
        "BRAINVELA_RAG_BASE_URL", os.getenv("EEG_RAG_BASE_URL") or os.getenv("RAG_BASE_URL") or ""
    ).strip()
    api_key = os.getenv(
        "BRAINVELA_RAG_API_KEY", os.getenv("EEG_RAG_API_KEY") or os.getenv("RAG_API_KEY") or ""
    ).strip()
    return base_url, api_key


def session_rag_kwargs(session_cls: Any, rag_base_url: str = "", rag_api_key: str = "") -> dict[str, Any]:
    """Return EEGSession RAG kwargs supported by session_cls's signature."""
    try:
        sig = inspect.signature(session_cls)
    except (TypeError, ValueError):
        return {}
    params = sig.parameters
    accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    kwargs: dict[str, Any] = {}
    if accepts_var_kw or "rag_base_url" in params:
        kwargs["rag_base_url"] = rag_base_url or None
    if accepts_var_kw or "rag_api_key" in params:
        kwargs["rag_api_key"] = rag_api_key or None
    return kwargs


def _clean_snippet(text: Any, max_chars: int = 320) -> str:
    snippet = " ".join(str(text or "").split())
    if len(snippet) > max_chars:
        return snippet[: max_chars - 1].rstrip() + "…"
    return snippet


def format_citation(citation: dict[str, Any], index: int = 1) -> str:
    """Format a single citation as Markdown: [S1] Title (Year · Source · p.X) + snippet."""
    cid = str(citation.get("id") or f"S{index}").strip()
    title = str(citation.get("title") or citation.get("source") or "Untitled").strip()

    meta: list[str] = []
    year = citation.get("year")
    if year is not None and str(year).strip():
        meta.append(str(year).strip())
    source = str(citation.get("source") or "").strip()
    if source:
        meta.append(source)
    page = citation.get("page")
    if page is not None and str(page).strip():
        meta.append(f"p.{str(page).strip()}")
    section = str(citation.get("section") or "").strip()
    if section:
        meta.append(section)
    doi = str(citation.get("doi") or "").strip()
    if doi:
        meta.append(f"DOI: {doi}")

    line = f"- [{cid}] {title}"
    if meta:
        line += f" ({' · '.join(meta)})"

    snippet = _clean_snippet(citation.get("snippet") or citation.get("content") or "")
    if snippet:
        line += f"\n  > {snippet}"
    return line


def format_rag_result(result: dict[str, Any]) -> str:
    """Format a session.query_rag(...) result dictionary cleanly in Markdown."""
    if not isinstance(result, dict):
        return "RAG 检索返回了无效结果。"

    query = str(result.get("query") or "").strip()
    mode = str(result.get("mode") or "hybrid").strip()
    citations = result.get("citations") or []
    hit_count = result.get("hit_count")
    if hit_count is None:
        hit_count = len(citations)

    lines = ["### 文献与规范检索结果"]
    header_parts: list[str] = []
    if query:
        header_parts.append(f"查询：`{query}`")
    if mode:
        header_parts.append(f"模式：`{mode}`")
    header_parts.append(f"命中：{hit_count}")
    lines.append(" · ".join(header_parts))

    note = str(result.get("note") or "").strip()
    if note:
        lines.append(f"\n> {note}")

    if not citations:
        lines.append("\n未检索到相关文献或规范。")
        return "\n".join(lines)

    lines.append("")
    for idx, citation in enumerate(citations, start=1):
        if isinstance(citation, dict):
            lines.append(format_citation(citation, index=idx))
    return "\n".join(lines)


def extract_trace_citations(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract deduplicated citations from lookup_eeg_evidence entries in report['trace']."""
    if not isinstance(report, dict):
        return []
    trace = report.get("trace")
    if not isinstance(trace, list):
        return []

    deduped: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str, str, str, str]] = set()
    used_ids: set[str] = set()

    for entry in trace:
        if not isinstance(entry, dict) or entry.get("tool") not in ("lookup_eeg_evidence", "search_eeg_literature"):
            continue
        result = entry.get("result")
        if not isinstance(result, dict):
            continue
        citations = result.get("citations")
        if citations is None and isinstance(result.get("sources"), list):
            citations = [
                {**item, "id": item.get("citation"), "snippet": item.get("excerpt")}
                for item in result["sources"] if isinstance(item, dict)
            ]
        if not isinstance(citations, list):
            continue
        for item in citations:
            if not isinstance(item, dict):
                continue
            key = (
                str(item.get("doi") or "").strip().lower(),
                str(item.get("title") or "").strip().lower(),
                str(item.get("source") or "").strip().lower(),
                str(item.get("page") if item.get("page") is not None else "").strip(),
                str(item.get("section") or "").strip().lower(),
                _clean_snippet(item.get("snippet") or item.get("content") or "", max_chars=120).lower(),
            )
            if key in seen_keys:
                continue
            seen_keys.add(key)
            copied = dict(item)
            cid = str(copied.get("id") or "").strip()
            if not cid or cid in used_ids:
                cid = f"S{len(deduped) + 1}"
            copied["id"] = cid
            used_ids.add(cid)
            deduped.append(copied)

    return deduped


def format_trace_citations(report: dict[str, Any]) -> str:
    """Format deduplicated trace citations as a Markdown reference block."""
    citations = extract_trace_citations(report)
    if not citations:
        return ""
    lines = ["**参考文献与规范引用**", ""]
    for idx, citation in enumerate(citations, start=1):
        lines.append(format_citation(citation, index=idx))
    return "\n".join(lines)
