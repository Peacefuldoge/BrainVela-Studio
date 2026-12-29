import os
from contextlib import contextmanager

import pytest

from eeg_agent_ui import compat, web_launcher


def test_launcher_preserves_explicit_options_and_loopback_defaults():
    assert web_launcher.options([]) == (["--host", "127.0.0.1", "--port", "8002"], False)
    args, local = web_launcher.options(["--headless", "--port", "8139", "--local-rag"])
    assert local and "--local-rag" not in args
    assert args.count("--port") == 1 and args[args.index("--host") + 1] == "127.0.0.1"
    args, local = web_launcher.options(["--host=localhost", "--port=8819"])
    assert args == ["--host=localhost", "--port=8819"] and not local


def test_optional_service_lifetime_and_config(monkeypatch):
    monkeypatch.setenv("EEG_RAG_BASE_URL", "separate")
    monkeypatch.delenv("EEG_RAG_API_KEY", raising=False)
    closed = []

    @contextmanager
    def mock_service():
        try:
            yield "temporary", "test"
        finally:
            closed.append(True)

    with pytest.raises(ValueError), web_launcher.with_service(mock_service):
        assert os.getenv("EEG_RAG_BASE_URL") == "temporary" and os.getenv("EEG_RAG_API_KEY") == "test"
        raise ValueError("stop")
    assert (
        closed and os.getenv("EEG_RAG_BASE_URL") == "separate" and "EEG_RAG_API_KEY" not in os.environ
    )


def test_web_requires_preview_and_batch(monkeypatch):
    from eeg_agent import preview

    compat.check_web_core()
    monkeypatch.delattr(preview, "signal_preview")
    with pytest.raises(RuntimeError, match="Core"):
        compat.check_web_core()
    assert compat.check_core()


def test_publish_assembles_jsx_and_css_and_skips_unchanged_files(tmp_path):
    from eeg_agent_ui import web_assets

    web_assets.publish(tmp_path)
    page = tmp_path / "elements" / "EEGWorkspace.jsx"
    text = page.read_text(encoding="utf-8")
    assert "/* COMPONENTS */" not in text and "/* STYLES */" not in text
    assert "function SignalDesk(" in text and "function Preprocess(" in text
    assert ".eeg-app" in text and 'data-testid="workbench"' in text
    assert text.count("export default function EEGWorkspace(") == 1
    os.utime(page, (1000000000, 1000000000))
    saved = page.stat().st_mtime_ns
    web_assets.publish(tmp_path)
    assert page.stat().st_mtime_ns == saved


def test_missing_bundle_marker_leaves_existing_asset_intact(tmp_path, monkeypatch):
    from eeg_agent_ui import web_assets

    web_assets.publish(tmp_path)
    page = tmp_path / "elements" / "EEGWorkspace.jsx"
    previous = page.read_bytes()
    (tmp_path / "EEGWorkspace.jsx").write_text("/* STYLES */", encoding="utf-8")
    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "workbench.css").write_text(".eeg-app {}", encoding="utf-8")
    (tmp_path / "frontend" / "common.jsx").write_text("function Button(){}", encoding="utf-8")
    monkeypatch.setattr(web_assets, "__file__", str(tmp_path / "web_assets.py"))
    with pytest.raises(RuntimeError, match="COMPONENTS"):
        web_assets.publish(tmp_path)
    assert page.read_bytes() == previous
