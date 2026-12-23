"""轻量 LaTeX 公式到 Qt 富文本的转换（常用符号、上下标、分数、根号）。"""
from __future__ import annotations

import html
import io
import re

SYMBOLS = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
    "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π", "sigma": "σ",
    "phi": "φ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ",
    "Lambda": "Λ", "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Omega": "Ω",
    "times": "×", "cdot": "·", "div": "÷", "pm": "±", "mp": "∓",
    "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠",
    "approx": "≈", "infty": "∞", "to": "→", "rightarrow": "→",
    "leftarrow": "←", "sum": "∑", "prod": "∏", "int": "∫",
    "partial": "∂", "nabla": "∇", "in": "∈", "notin": "∉",
}


def latex_to_html(source: str) -> str:
    text = html.escape(str(source or "").strip())
    for _ in range(4):
        changed = re.sub(
            r"\\frac\{([^{}]*)\}\{([^{}]*)\}",
            r"(<sup>\1</sup>&frasl;<sub>\2</sub>)",
            text,
        )
        if changed == text:
            break
        text = changed
    for _ in range(4):
        changed = re.sub(r"\\sqrt\{([^{}]*)\}", r"√(\1)", text)
        if changed == text:
            break
        text = changed
    for command, symbol in sorted(SYMBOLS.items(), key=lambda item: -len(item[0])):
        text = text.replace(f"\\{command}", symbol)
    text = re.sub(r"\^\{([^{}]*)\}", r"<sup>\1</sup>", text)
    text = re.sub(r"_\{([^{}]*)\}", r"<sub>\1</sub>", text)
    text = re.sub(r"\^([A-Za-z0-9+\-])", r"<sup>\1</sup>", text)
    text = re.sub(r"_([A-Za-z0-9])", r"<sub>\1</sub>", text)
    text = text.replace("\\,", " ").replace("\\;", " ").replace("\\!", "")
    return text


def render_formula_png(source: str, color: str = "#111111", font_size: float = 14, dpi: int = 200) -> bytes:
    """用 matplotlib mathtext 排版完整 LaTeX 公式，返回 PNG 字节。"""
    expression = str(source or "").strip()
    if not expression:
        raise ValueError("公式为空")
    if not (expression.startswith("$") and expression.endswith("$")):
        expression = f"${expression}$"
    try:
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib import mathtext
        from matplotlib.font_manager import FontProperties
    except Exception as error:  # pragma: no cover - depends on optional install
        raise RuntimeError("公式渲染组件 matplotlib 不可用") from error
    buffer = io.BytesIO()
    mathtext.math_to_image(
        expression,
        buffer,
        prop=FontProperties(size=font_size),
        dpi=dpi,
        format="png",
        color=color,
    )
    return buffer.getvalue()
