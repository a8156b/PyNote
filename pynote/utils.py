"""通用小工具：时间格式化、HTML 纯文本、文件名处理。"""
from __future__ import annotations

import html
import re
from datetime import datetime, timedelta

_TAG_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.I | re.S)
_BLOCK_RE = re.compile(r"</?(p|div|br|li|h[1-6]|tr|blockquote)[^>]*>", re.I)
_ANY_TAG_RE = re.compile(r"<[^>]+>")


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None


def relative_time(value: str | None, with_time: bool = True) -> str:
    """把时间显示成「今天 14:32 / 昨天 / 12月03日 / 2025年1月1日」。"""
    dt = parse_dt(value)
    if dt is None:
        return ""
    today = datetime.now().date()
    delta = (today - dt.date()).days
    if delta == 0:
        text = f"今天 {dt:%H:%M}"
    elif delta == 1:
        text = "昨天"
        if with_time:
            text += f" {dt:%H:%M}"
    elif dt.year == today.year:
        text = f"{dt.month}月{dt.day}日"
        if with_time:
            text += f" {dt:%H:%M}"
    else:
        text = f"{dt.year}年{dt.month}月{dt.day}日"
    return text


def full_time(value: str | None) -> str:
    dt = parse_dt(value)
    if dt is None:
        return ""
    return f"{dt.year}年{dt.month}月{dt.day}日 {dt:%H:%M}"


def html_to_text(raw: str) -> str:
    """粗略地从 HTML 提取纯文本（用于示例数据与搜索）。"""
    if not raw:
        return ""
    text = _TAG_RE.sub("", raw)
    text = _BLOCK_RE.sub("\n", text)
    text = _ANY_TAG_RE.sub("", text)
    text = html.unescape(text).replace("\xa0", " ")
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def snippet(text: str, query: str = "", radius: int = 34) -> str:
    """生成搜索结果的上下文摘要。"""
    flat = " ".join((text or "").split())
    if not flat:
        return ""
    if query:
        idx = flat.lower().find(query.lower())
        if idx >= 0:
            start = max(0, idx - radius)
            end = min(len(flat), idx + len(query) + radius + 20)
            prefix = "…" if start > 0 else ""
            suffix = "…" if end < len(flat) else ""
            return f"{prefix}{flat[start:end]}{suffix}"
    return flat[: radius * 2 + 20] + ("…" if len(flat) > radius * 2 + 20 else "")


def word_count(text: str) -> int:
    """中文按字，英文按词。"""
    text = text or ""
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    words = len(re.findall(r"[A-Za-z0-9_]+", text))
    return cjk + words


def safe_filename(name: str, default: str = "未命名") -> str:
    name = (name or "").strip() or default
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name)
    return name[:80]


def escape_html(text: str) -> str:
    return html.escape(text or "", quote=False).replace("\n", "<br>")


def text_to_html(text: str) -> str:
    """把纯文本转成简单的 HTML 段落（导入 txt / md 时使用）。"""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    parts = []
    for line in lines:
        if line.strip():
            parts.append(f"<p>{html.escape(line)}</p>")
        else:
            parts.append("<p><br></p>")
    return "\n".join(parts)


def days_ago(days: int) -> datetime:
    return datetime.now() - timedelta(days=days)
