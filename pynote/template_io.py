"""自定义模板包导入/导出（templates.json + assets/）。"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

from . import asset_codec
from .canvas_data import decode_json, normalize_objects
from .config import ASSET_DIR
from .store import Store

_HTML_ASSET = re.compile(r"asset:([^\"'\\s<>)]+)")


def _template_assets(template: dict) -> set[str]:
    names = set(_HTML_ASSET.findall(str(template.get("html") or "")))
    objects, _ = normalize_objects(decode_json(template.get("objects"), {}))
    for item in objects["items"]:
        if str(item.get("type") or "") == "file":
            if item.get("asset"):
                names.add(Path(str(item["asset"])).name)
        elif item.get("name"):
            names.add(Path(str(item["name"])).name)
    return {name for name in names if name}


def export_template_package(store: Store, template_ids: list[int], target: Path | str) -> int:
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    templates: list[dict] = []
    assets: set[str] = set()
    for template_id in template_ids:
        template = store.get_template(int(template_id))
        if not template or int(template.get("builtin") or 0):
            continue
        entry = {
            "name": template.get("name") or "模板",
            "description": template.get("description") or "",
            "title": template.get("title") or template.get("name") or "",
            "category": template.get("category") or "未分类",
            "html": template.get("html") or "",
            "ink": template.get("ink") or "{}",
            "objects": template.get("objects") or "{}",
        }
        templates.append(entry)
        assets.update(_template_assets(entry))
    if not templates:
        raise ValueError("没有可导出的自定义模板")
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "templates.json",
            json.dumps(
                {"format": "pynote-template-package", "version": 1, "templates": templates, "assets": sorted(assets)},
                ensure_ascii=False,
                indent=2,
            ),
        )
        for name in sorted(assets):
            try:
                data = asset_codec.read_bytes(ASSET_DIR / name)
            except (OSError, ValueError):
                continue
            archive.writestr(f"assets/{name}", data)
    return len(templates)


def import_template_package(store: Store, source: Path | str) -> int:
    source = Path(source)
    with zipfile.ZipFile(source, "r") as archive:
        names = set(archive.namelist())
        if "templates.json" not in names:
            raise ValueError("模板包里没有 templates.json")
        for name in names:
            if name.startswith("/") or ".." in Path(name).parts:
                raise ValueError("模板包包含不安全的路径")
        manifest = json.loads(archive.read("templates.json").decode("utf-8"))
        templates = manifest.get("templates") if isinstance(manifest, dict) else None
        if not isinstance(templates, list) or not templates:
            raise ValueError("模板包内容为空")
        for asset in manifest.get("assets") or []:
            name = Path(str(asset)).name
            member = f"assets/{name}"
            if not name or member not in names:
                continue
            destination = ASSET_DIR / name
            if not destination.exists():
                asset_codec.write_bytes(destination, archive.read(member))
        existing = {str(item.get("name") or "").casefold() for item in store.list_templates()}
        imported = 0
        for template in templates:
            if not isinstance(template, dict):
                continue
            name = " ".join(str(template.get("name") or "").split())[:60].strip()
            if not name:
                continue
            base = name
            counter = 2
            while name.casefold() in existing:
                name = f"{base} ({counter})"
                counter += 1
            store.create_template(
                name,
                str(template.get("description") or ""),
                str(template.get("html") or ""),
                str(template.get("title") or name),
                ink=str(template.get("ink") or "{}"),
                objects=str(template.get("objects") or "{}"),
                category=str(template.get("category") or "未分类"),
            )
            existing.add(name.casefold())
            imported += 1
        return imported
