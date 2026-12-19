"""Visual layer: theme CSS, logo, animated voice hero, progress stepper.

Purely additive: nothing here changes app logic. Every function is safe to call
on every rerun.
"""

import re
from pathlib import Path

import streamlit as st

_ASSETS = Path(__file__).resolve().parent.parent / "assets"

BRAND_NAME = "মাতৃকণ্ঠ"
BRAND_TAGLINE = "আপনার কণ্ঠই আপনার সুরক্ষা"

STEPS = ("বলুন", "নিশ্চিত করুন", "ফলাফল")

MIC_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<rect x="9" y="2.5" width="6" height="12" rx="3" fill="currentColor" fill-opacity=".18"/>'
    '<path d="M5 11.5a7 7 0 0 0 14 0"/><path d="M12 18.5V22"/><path d="M8.5 22h7"/></svg>'
)


def _read(name: str) -> str:
    try:
        return (_ASSETS / name).read_text(encoding="utf-8")
    except OSError:
        return ""


def _minify(css: str) -> str:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return "\n".join(line.strip() for line in css.splitlines() if line.strip())


def _html(markup: str) -> None:
    """st.html where available (does not go through Markdown), else st.markdown."""
    html = getattr(st, "html", None)
    if callable(html):
        html(markup)
    else:
        st.markdown(markup, unsafe_allow_html=True)


def _logo_svg() -> str:
    svg = _read("logo.svg")
    # keep it a single inline element; drop the XML prolog/comments if any
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S).strip()
    return svg


def inject_theme() -> None:
    css = _minify(_read("theme.css"))
    if css:
        _html(f"<style>{css}</style>")


def render_brand() -> None:
    """Logo + name + tagline (call once at the very top of the page)."""
    _html(
        f'<div class="mk-brand">{_logo_svg()}'
        f'<div><div class="mk-brand-name">{BRAND_NAME}</div>'
        f'<div class="mk-brand-tag">{BRAND_TAGLINE}</div></div></div>'
    )


def current_step() -> int:
    """1 = speak, 2 = confirm symptoms, 3 = result (from session state)."""
    if st.session_state.get("result") is not None:
        return 3
    if st.session_state.get("extraction") is not None:
        return 2
    return 1


def render_stepper(step: int | None = None) -> None:
    step = step or current_step()
    parts = []
    for i, label in enumerate(STEPS, start=1):
        state = "done" if i < step else "active" if i == step else ""
        if i == step - 1:
            state += " just"  # the step finished most recently gets the tick pop
        mark = "✓" if i < step else str(i)
        parts.append(f'<div class="mk-step {state}"><span class="n">{mark}</span>{label}</div>')
        if i < len(STEPS):
            line = "filled" if i < step - 1 else "fill" if i == step - 1 else ""
            parts.append(f'<div class="mk-step-line {line}"></div>')
    _html(f'<div class="mk-steps">{"".join(parts)}</div>')


def render_hero(speaker: str = "mother") -> None:
    """Animated centerpiece shown above the recorder."""
    if speaker == "health_worker":
        title = "রোগীর সমস্যার কথা বলুন"
        sub = "রোগী যা বলছেন বা আপনি যা দেখছেন, নিজের ভাষায় বলুন। আমরা লক্ষণ চিহ্নিত করে দেব।"
    else:
        title = "আপনার শারীরিক সমস্যার কথা বলুন"
        sub = (
            "আসসালামু আলাইকুম, আমি মাতৃকণ্ঠ। আপনার সমস্যাগুলো নিজের ভাষায় আমাদের জানান। "
            "আমরা আপনাকে সঠিক পরামর্শ দিতে সাহায্য করব।"
        )
    bars = "<i></i>" * 15
    _html(
        '<div class="mk-hero">'
        '<div class="mk-mic-wrap"><span class="ring mk-ring r1"></span>'
        '<span class="ring mk-ring r2"></span><span class="ring mk-ring r3"></span>'
        f'<div class="mk-mic">{MIC_SVG}</div></div>'
        f'<div class="mk-wave" aria-hidden="true">{bars}</div>'
        f'<div class="mk-title">{title}</div>'
        f'<div class="mk-sub">{sub}</div>'
        '<div class="mk-hint"><span class="dot"></span>নিচের রেকর্ডার চেপে কথা বলুন, শেষ হলে থামান</div>'
        "</div>"
    )
