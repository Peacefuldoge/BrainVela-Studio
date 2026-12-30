"""Compatibility contracts for the BrainVela Studio migration."""

import importlib
import tomllib
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import brainvela_studio
import eeg_agent_ui
from brainvela_studio import rag_format, web_assets, web_launcher


def test_script_targets_and_namespaces():
    path = Path(__file__).parents[1] / "pyproject.toml"
    project = tomllib.loads(path.read_text(encoding="utf8"))["project"]
    assert project["name"] == "brainvela-studio"
    assert brainvela_studio.__version__ == eeg_agent_ui.__version__ == project["version"]
    scripts = project["scripts"]
    for command in ("web", "chat", "run"):
        new = scripts[f"brainvela-{command}"].split(":")[0]
        old = scripts[f"eeg-agent-{command}"].split(":")[0]
        assert importlib.import_module(new) is importlib.import_module(old)
    assert scripts["brainvela-studio"] == scripts["brainvela-web"]
    for module in ("compat", "workbench", "workspace", "catalog"):
        assert importlib.import_module("brainvela_studio." + module) is importlib.import_module(
            "eeg_agent_ui." + module
        )


def test_local_service_masks_external_configuration(monkeypatch):
    monkeypatch.setenv("EEG_RAG_BASE_URL", "legacy")
    monkeypatch.setenv("BRAINVELA_RAG_BASE_URL", "external")
    monkeypatch.setenv("BRAINVELA_RAG_API_KEY", "remote-key")

    @contextmanager
    def service():
        yield "local", "temp-key"

    with web_launcher.with_service(service):
        assert rag_format.get_rag_env() == ("local", "temp-key")
    assert rag_format.get_rag_env() == ("external", "remote-key")
    monkeypatch.delenv("BRAINVELA_RAG_BASE_URL")
    assert rag_format.get_rag_env()[0] == "legacy"


def test_default_brand_keeps_custom_studio_settings(tmp_path):
    ui = SimpleNamespace(name="Assistant", logo_file_url="")
    web_assets.brand_studio(ui, tmp_path)
    assert ui.name == "BrainVela Studio"
    assert ui.logo_file_url == "/public/brainvela.svg"
    assert b"BrainVela Studio" in (tmp_path / "favicon.svg").read_bytes()
    assert (tmp_path / "favicon.svg").read_bytes() == (tmp_path / "brainvela.svg").read_bytes()
    ui.name = "My Lab"
    ui.logo_file_url = "/public/my-logo.svg"
    (tmp_path / "favicon.svg").write_bytes(b"lab")
    web_assets.brand_studio(ui, tmp_path)
    assert ui.name == "My Lab"
    assert ui.logo_file_url == "/public/my-logo.svg"
    assert (tmp_path / "favicon.svg").read_bytes() == b"lab"
