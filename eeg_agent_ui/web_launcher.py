"""Start the optional Web client in the active Python environment."""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager, nullcontext
from pathlib import Path


def options(argv):
    args = list(argv)
    local = "--local-rag" in args
    if local:
        args.remove("--local-rag")
    for name, default in (("--host", "127.0.0.1"), ("--port", "8002")):
        if not any(arg == name or arg.startswith(name + "=") for arg in args):
            args.extend([name, default])
    return args, local


@contextmanager
def with_service(service):
    """Use a temporary index for this invocation only."""
    with service() as (url, key):
        settings = {
            "BRAINVELA_RAG_BASE_URL": url,
            "BRAINVELA_RAG_API_KEY": key,
            "EEG_RAG_BASE_URL": url,
            "EEG_RAG_API_KEY": key,
        }
        before = {name: os.getenv(name) for name in settings}
        os.environ.update(settings)
        try:
            yield
        finally:
            for name, value in before.items():
                if value is not None:
                    os.environ[name] = value
                else:
                    os.environ.pop(name, None)


def main(argv=None):
    from .compat import check_web_core

    check_web_core()
    args, local = options(sys.argv[1:] if argv is None else argv)
    try:
        from chainlit.cli import cli
    except ImportError as exc:
        raise SystemExit("请先安装 brainvela-studio[web]。") from exc
    service = nullcontext()
    if local:
        try:
            try:
                from brainvela_knowledge.workbench import local_workbench_service
            except ModuleNotFoundError as exc:
                if exc.name != "brainvela_knowledge":
                    raise
                from eeg_agent_rag.workbench import local_workbench_service
        except ImportError as exc:
            raise SystemExit("使用 --local-rag 需要配套的 BrainVela-Knowledge 工作区版本。") from exc
        service = with_service(local_workbench_service)
    with service:
        app = Path(__file__).with_name("web_app.py")
        return cli.main(args=["run", str(app), *args], prog_name="chainlit", standalone_mode=False)


if __name__ == "__main__":
    raise SystemExit(main())
