"""只读 HTML 分享包：index、每页独立 HTML 和引用到的资源。"""
from __future__ import annotations

import base64
import re
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from . import asset_codec
from .canvas_data import decode_json, normalize_objects
from .config import ASSET_DIR
from .exporter import export_html
from .utils import escape_html

_HTML_ASSET = re.compile(r"asset:([^\"'\\s<>)]+)")


def _page_assets(page: dict) -> set[str]:
    names = set(_HTML_ASSET.findall(page.get("html") or ""))
    objects, _ = normalize_objects(decode_json(page.get("objects"), {}))
    for item in objects["items"]:
        if str(item.get("type") or "") == "file":
            if item.get("asset"):
                names.add(Path(str(item["asset"])).name)
        elif item.get("name"):
            names.add(Path(str(item["name"])).name)
    return {name for name in names if name}


def export_share_zip(pages: list[dict], target: Path | str, bundle_title: str = "PyNote 分享") -> int:
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pynote-share-") as tmp:
        root = Path(tmp)
        page_files: list[tuple[str, str, bytes]] = []
        assets: set[str] = set()
        for index, page in enumerate(pages, 1):
            filename = f"page-{index:03d}.html"
            path = root / filename
            export_html(page, path)
            title = page.get("title") or "无标题页面"
            page_files.append((filename, title, path.read_bytes()))
            assets.update(_page_assets(page))

        links = "".join(
            f'<li><a href="pages/{filename}">{escape_html(title)}</a></li>'
            for filename, title, _data in page_files
        )
        index_html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape_html(bundle_title)}</title>
<style>
body{{margin:0;background:#f5f3f0;color:#252321;font-family:"Microsoft YaHei UI","Segoe UI",sans-serif;}}
main{{max-width:760px;margin:48px auto;padding:36px 44px;background:#fff;border-radius:10px;box-shadow:0 2px 18px rgba(0,0,0,.07);}}
h1{{margin-top:0}} li{{margin:9px 0}} a{{color:#7719aa}}
small{{color:#8a8a8a}}
</style></head><body><main>
<h1>{escape_html(bundle_title)}</h1>
<p><small>只读分享包 · 由 PyNote 导出于 {datetime.now():%Y-%m-%d %H:%M}</small></p>
<ul>{links}</ul>
</main></body></html>"""

        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("index.html", index_html.encode("utf-8"))
            for filename, _title, data in page_files:
                archive.writestr(f"pages/{filename}", data)
            for name in sorted(assets):
                try:
                    data = asset_codec.read_bytes(ASSET_DIR / name)
                except (OSError, ValueError):
                    continue
                archive.writestr(f"assets/{name}", data)
            archive.writestr(
                "README.txt",
                "PyNote 只读 HTML 分享包\n解压后用浏览器打开 index.html 即可阅读。\n",
            )
    return len(page_files)
