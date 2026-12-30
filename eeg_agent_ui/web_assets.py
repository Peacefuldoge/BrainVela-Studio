"""Assemble small maintainable JSX modules for Chainlit's one-file React runner."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path


def brand_studio(ui, public_dir):
    """Brand this Chainlit process without editing the user's configuration."""
    folder = Path(public_dir)
    folder.mkdir(parents=True, exist_ok=True)
    logo = Path(__file__).with_name("brainvela.svg").read_bytes()
    (folder / "brainvela.svg").write_bytes(logo)
    favicon = folder / "favicon.svg"
    # Upgrade the bundled 0.5.x icon only. Labs may supply their own artwork.
    previous_icons = {
        "b2ad88d3e9630a2cac0221fafeef694129b7986be1b49a5cf44cf69758554b73",
        "32a1b6f7154b537ad8b5d95e42901c6e21760006e1f11f0c1da776388506335d",
        "c278f45533c82fd1682d14ca01d062872a0c549546627db3c5a8924a4073cfb5",
        "94d2e7620c80cbcc861c83cee2a401bafe5a0bac30c93092325e49738b95f36f",
    }
    icons = list(folder.glob("favicon.*"))
    if not icons or (
        icons == [favicon] and favicon.is_file() and not favicon.is_symlink()
        and hashlib.sha256(favicon.read_bytes().replace(b"\r\n", b"\n")).hexdigest() in previous_icons
    ):
        favicon.write_bytes(logo)
    if ui.name in ("Assistant", "Chainlit", "EEG-Agent", ""):
        ui.name = "BrainVela Studio"
    if not ui.logo_file_url:
        ui.logo_file_url = "/public/brainvela.svg"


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
