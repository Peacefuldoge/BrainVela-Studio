"""Launch the workbench from sibling checkouts with the current Python interpreter."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    # Resolve the checkout only from this script's directory, never by scanning
    # user data. Do not change the installed packages or the parent environment.
    def sibling(current, previous):
        path = root.parent / current
        return path if path.is_dir() else root.parent / previous

    sources = [root, sibling("BrainVela-Core", "EEG-Agent-Core")]
    if "--local-rag" in sys.argv[1:]:
        sources.append(sibling("BrainVela-Knowledge", "EEG-Agent-RAG") / "src")
    sys.path[:0] = [str(p) for p in sources if p.is_dir()]
    os.chdir(root)
    os.environ.setdefault("CHAINLIT_APP_ROOT", str(root))
    from brainvela_studio.web_launcher import main as launch

    return launch()


if __name__ == "__main__":
    raise SystemExit(main())
