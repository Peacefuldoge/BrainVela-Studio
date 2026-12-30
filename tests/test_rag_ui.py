"""Unit tests for BrainVela Studio RAG formatting, CLI routing, and version alignment."""
from __future__ import annotations

import builtins
import json
import sys

import eeg_agent_ui
from eeg_agent_ui import batch_cli, chat_cli
from eeg_agent_ui.rag_format import (
    extract_trace_citations,
    format_rag_result,
    format_trace_citations,
)


def test_version_matches_pyproject():
    import tomllib
    from pathlib import Path

    project = Path(__file__).parents[1] / "pyproject.toml"
    assert eeg_agent_ui.__version__ == tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"]


def test_format_rag_result_renders_citations_and_snippets():
    result = {
        "query": "静息态 EEG 滤波规范",
        "mode": "hybrid",
        "hit_count": 2,
        "citations": [
            {
                "id": "S1",
                "title": "IFCN Guidelines for Resting-State EEG",
                "source": "Clinical Neurophysiology",
                "year": 2020,
                "doi": "10.1016/j.clinph.2020.01.001",
                "page": 12,
                "section": "Preprocessing",
                "score": 0.91,
                "snippet": "Apply a 0.5-45 Hz bandpass filter before ICA artifact removal.",
            },
            {
                "id": "S2",
                "title": "BIDS-EEG Specification",
                "source": "Scientific Data",
                "year": 2019,
                "page": 4,
                "snippet": "Store sampling frequency and power line frequency in sidecar JSON.",
            },
        ],
        "rag_base_url": "http://127.0.0.1:8010",
        "note": "",
    }
    md = format_rag_result(result)
    assert "[S1] IFCN Guidelines for Resting-State EEG (2020 · Clinical Neurophysiology · p.12 · Preprocessing · DOI: 10.1016/j.clinph.2020.01.001)" in md
    assert "Apply a 0.5-45 Hz bandpass filter before ICA artifact removal." in md
    assert "[S2] BIDS-EEG Specification (2019 · Scientific Data · p.4)" in md
    assert "命中：2" in md


def test_format_rag_result_handles_empty_hits_and_note():
    md = format_rag_result(
        {
            "query": "unknown topic",
            "mode": "hybrid",
            "hit_count": 0,
            "citations": [],
            "note": "No matching chunks above threshold.",
        }
    )
    assert "未检索到相关文献或规范" in md
    assert "No matching chunks above threshold." in md


def test_extract_and_format_trace_citations_deduplicates():
    report = {
        "status": "completed",
        "answer": "Done.",
        "trace": [
            {"tool": "inspect_eeg", "result": {"sfreq": 250}},
            {
                "tool": "lookup_eeg_evidence",
                "result": {
                    "citations": [
                        {
                            "id": "S1",
                            "title": "EEG Preprocessing Best Practices",
                            "source": "NeuroImage",
                            "year": 2022,
                            "page": 7,
                            "snippet": "High-pass filter at 0.5 Hz.",
                        },
                        {
                            "id": "S2",
                            "title": "EEG Preprocessing Best Practices",
                            "source": "NeuroImage",
                            "year": 2022,
                            "page": 7,
                            "snippet": "High-pass filter at 0.5 Hz.",
                        },
                    ]
                },
            },
            {
                "tool": "lookup_eeg_evidence",
                "result": {
                    "citations": [
                        {
                            "id": "S1",
                            "title": "ICA Artifact Rejection",
                            "source": "Psychophysiology",
                            "year": 2021,
                            "page": 15,
                            "snippet": "Remove ocular components using ICLabel.",
                        }
                    ]
                },
            },
        ],
    }
    citations = extract_trace_citations(report)
    assert len(citations) == 2
    assert citations[0]["id"] == "S1"
    assert citations[1]["id"] == "S2"
    assert citations[1]["title"] == "ICA Artifact Rejection"

    block = format_trace_citations(report)
    assert "**参考文献与规范引用**" in block
    assert "[S1] EEG Preprocessing Best Practices (2022 · NeuroImage · p.7)" in block
    assert "[S2] ICA Artifact Rejection (2021 · Psychophysiology · p.15)" in block
    assert format_trace_citations({"trace": []}) == ""


def test_chat_cli_rag_enabled_and_trace_citations(monkeypatch, tmp_path, capsys):
    captured = {}

    class FakeSession:
        def __init__(
            self,
            *,
            data_root,
            output_root,
            model,
            base_url,
            strategy,
            checkpoint,
            session_id=None,
            rag_base_url=None,
            rag_api_key=None,
        ):
            captured["rag_base_url"] = rag_base_url
            captured["rag_api_key"] = rag_api_key
            self.strategy = strategy
            self.base_url = base_url
            self.current_file = None
            self.output_root = tmp_path
            self.session_id = session_id or "rag_on_session"
            self.rag_enabled = bool(rag_base_url)

        def query_rag(self, query, **kwargs):
            captured["query"] = query
            return {
                "query": query,
                "mode": "hybrid",
                "hit_count": 1,
                "citations": [
                    {
                        "id": "S1",
                        "title": "Alpha Asymmetry Protocol",
                        "source": "Biological Psychology",
                        "year": 2023,
                        "page": 3,
                        "snippet": "Use eyes-closed resting state segments.",
                    }
                ],
            }

        def stream_agent(self, text):
            yield {
                "type": "run_finished",
                "record": {
                    "status": "completed",
                    "answer": "Alpha asymmetry computed.",
                    "thread_id": "t_rag",
                    "trace": [
                        {
                            "tool": "lookup_eeg_evidence",
                            "result": {
                                "citations": [
                                    {
                                        "id": "S1",
                                        "title": "Alpha Asymmetry Protocol",
                                        "source": "Biological Psychology",
                                        "year": 2023,
                                        "page": 3,
                                        "snippet": "Use eyes-closed resting state segments.",
                                    }
                                ]
                            },
                        }
                    ],
                },
            }

    monkeypatch.setattr(chat_cli, "EEGSession", FakeSession)
    monkeypatch.setitem(sys.modules, "prompt_toolkit", None)
    monkeypatch.setitem(sys.modules, "rich", None)
    monkeypatch.setenv("EEG_RAG_BASE_URL", "http://127.0.0.1:8010")
    monkeypatch.setenv("EEG_RAG_API_KEY", "secret-key")

    inputs = iter(["/status", "/rag alpha asymmetry", "/agent", "analyze alpha", "/exit"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(inputs))

    chat_cli.main(["--data-root", str(tmp_path), "--output-root", str(tmp_path / "out")])
    out = capsys.readouterr().out

    assert captured["rag_base_url"] == "http://127.0.0.1:8010"
    assert captured["rag_api_key"] == "secret-key"
    assert captured["query"] == "alpha asymmetry"
    assert "rag=enabled" in out
    assert "[S1] Alpha Asymmetry Protocol (2023 · Biological Psychology · p.3)" in out
    assert "**参考文献与规范引用**" in out


def test_chat_cli_rag_disabled_message(monkeypatch, tmp_path, capsys):
    class FakeSession:
        def __init__(self, **kwargs):
            self.strategy = kwargs.get("strategy", "react")
            self.base_url = kwargs.get("base_url", "")
            self.current_file = None
            self.output_root = tmp_path
            self.session_id = "rag_off_session"
            self.rag_enabled = False

    monkeypatch.setattr(chat_cli, "EEGSession", FakeSession)
    monkeypatch.setitem(sys.modules, "prompt_toolkit", None)
    monkeypatch.setitem(sys.modules, "rich", None)
    monkeypatch.delenv("EEG_RAG_BASE_URL", raising=False)
    monkeypatch.delenv("RAG_BASE_URL", raising=False)

    inputs = iter(["/status", "/rag filter cutoff", "/exit"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(inputs))

    chat_cli.main(["--data-root", str(tmp_path), "--output-root", str(tmp_path / "out")])
    out = capsys.readouterr().out

    assert "rag=disabled" in out
    assert "EEG_RAG_BASE_URL" in out


def test_batch_cli_rag_url_wiring(monkeypatch, tmp_path, capsys):
    captured = {}

    class DummySession:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.session_id = "s_batch"

        def set_strategy(self, value):
            pass

        def set_file(self, value):
            pass

        def stream_agent(self, text):
            yield {
                "type": "run_finished",
                "record": {
                    "status": "completed",
                    "thread_id": "t_batch",
                    "answer": "ok",
                    "pending": [],
                    "manifest": "manifest.json",
                    "trace": [
                        {
                            "tool": "lookup_eeg_evidence",
                            "result": {
                                "citations": [
                                    {
                                        "id": "S1",
                                        "title": "Batch Ref",
                                        "source": "J Neurosci Methods",
                                        "year": 2024,
                                        "page": 9,
                                        "snippet": "Reference snippet.",
                                    }
                                ]
                            },
                        }
                    ],
                },
            }

    monkeypatch.setattr(batch_cli, "EEGSession", DummySession)
    monkeypatch.setenv("EEG_RAG_API_KEY", "batch-key")

    batch_cli.main(
        [
            "--data-root",
            str(tmp_path),
            "--input",
            str(tmp_path / "sample.edf"),
            "--task",
            "check guidelines",
            "--rag-url",
            "http://127.0.0.1:8010",
        ]
    )

    assert captured["rag_base_url"] == "http://127.0.0.1:8010"
    assert captured["rag_api_key"] == "batch-key"
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == "completed"
    assert len(data["citations"]) == 1
    assert data["citations"][0]["title"] == "Batch Ref"



def test_v043_literature_sources_share_workbench_citations():
    source = {"citation": "S1", "title": "EEG", "excerpt": "wPLI", "doi": "10.test/1"}
    record = {"trace": [
        {"tool": "search_eeg_literature", "result": {"sources": [source]}},
        {"tool": "lookup_eeg_evidence", "result": {"citations": [
            {"id": "S1", "title": "EEG", "snippet": "wPLI", "doi": "10.test/1"}
        ]}},
    ]}
    citations = extract_trace_citations(record)
    assert len(citations) == 1 and citations[0]["snippet"] == "wPLI"
    assert "[S1]" in format_trace_citations(record)
