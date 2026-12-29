"""Assemble small maintainable JSX modules for Chainlit's one-file React runner."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path


def publish(public_dir):
    source = Path(__file__).parent
    folder = source / "frontend"
    shell = (source / "EEGWorkspace.jsx").read_text(encoding="utf-8")
    for marker in ("/* COMPONENTS */", "/* STYLES */"):
        if shell.count(marker) != 1:
            raise RuntimeError(f"工作台模板缺少唯一的 {marker} 标记，请检查前端资源。")
    css = (folder / "workbench.css").read_text(encoding="utf-8")
    modules = "\n".join(p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.jsx")))
    if not css.strip() or not modules.strip():
        raise RuntimeError("工作台前端资源不全，请检查安装包。")
    bundle = shell.replace("/* COMPONENTS */", modules).replace("/* STYLES */", json.dumps(css))
    dest = Path(public_dir) / "elements" / "EEGWorkspace.jsx"
    dest.parent.mkdir(parents=True, exist_ok=True)
    content = bundle.encode("utf-8")
    if not dest.exists() or dest.read_bytes() != content:
        tmp = dest.with_suffix(f".{uuid.uuid4().hex}.tmp")
        tmp.write_bytes(content)
        os.replace(tmp, dest)
