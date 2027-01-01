"""Offline contract & adversarial self-check suite for Chloe UI & Modern Web RSI (v001).

Covers:
- Zero-bold invariant across all 24 modified frontend files, DESIGN.md, and task docs.
- Zero `transition-all` across frontend/app and frontend/components.
- Native <dialog closedby="any"> + async close race guards (CommandPalette & ConfirmDialog).
- Discrete top-layer motion (@starting-style + separate transition-behavior: allow-discrete)
  and strictly two ::backdrop rules in globals.css.
- page.tsx UTF-8 BOM, field-sizing progressive fallback, and Object.groupBy.
- ClipComposer native switch attribute + min-w-5 w-auto.
- plaza/page.tsx opaque --hi caption backing and media surface zero-overlay discipline.
- localReferenceImages.ts TextDecoder usage.
- content-visibility: auto paired with contain-intrinsic-size in long-list views.
- DESIGN.md coverage of all 9 workspaces and 32-state theme matrix.
"""

from __future__ import annotations

import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
DOCS_DIR = ROOT / "docs/tasks/2027-01-01-chloe-ui-modern-rsi"

MODIFIED_FILES = [
    "frontend/app/globals.css",
    "frontend/app/history/page.tsx",
    "frontend/app/login/page.tsx",
    "frontend/app/page.tsx",
    "frontend/app/plaza/page.tsx",
    "frontend/app/settings/page.tsx",
    "frontend/components/ChatBubble.tsx",
    "frontend/components/ChatScrollArea.tsx",
    "frontend/components/CommandPalette.tsx",
    "frontend/components/ComposerImageMenu.tsx",
    "frontend/components/ConfirmDialog.tsx",
    "frontend/components/EvolutionMemorySection.tsx",
    "frontend/components/ExternalActionCard.tsx",
    "frontend/components/ExternalToolsSection.tsx",
    "frontend/components/desk/DeskChaptersView.tsx",
    "frontend/components/desk/DeskFrame.tsx",
    "frontend/components/novel/ChapterList.tsx",
    "frontend/components/studio/AssemblyStage.tsx",
    "frontend/components/studio/ClipComposer.tsx",
    "frontend/components/studio/SourceChoices.tsx",
    "frontend/components/studio/StoryboardShotCard.tsx",
    "frontend/components/studio/StoryboardStage.tsx",
    "frontend/lib/evolutionMemory.ts",
    "frontend/lib/localReferenceImages.ts",
]

BOLD_CODE_RE = re.compile(
    r"\bfont-(?:medium|semibold|bold|extrabold|black)\b"
    r"|font-weight\s*:\s*(?:[5-9]00|bold|bolder)"
    r"|fontWeight\s*:\s*(?:[5-9]00|['\"](?:[5-9]00|bold|bolder)['\"])"
    r"|<(?:b|strong)(?:\s|>)",
    re.IGNORECASE,
)

BOLD_MD_RE = re.compile(r"\*\*|__|<\/?(?:b|strong)(?:\s|>)", re.IGNORECASE)

TRANSITION_ALL_RE = re.compile(r"\btransition-all\b|transition\s*:\s*all\b")


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _strip_css_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _check_zero_bold_code(text: str, label: str) -> None:
    match = BOLD_CODE_RE.search(text)
    if match:
        line = text.count("\n", 0, match.start()) + 1
        raise AssertionError(f"{label}:{line}: forbidden bold token {match.group(0)!r}")


def _check_zero_bold_md(text: str, label: str) -> None:
    match = BOLD_MD_RE.search(text)
    if match:
        line = text.count("\n", 0, match.start()) + 1
        raise AssertionError(f"{label}:{line}: forbidden markdown/HTML bold {match.group(0)!r}")


def _check_no_transition_all(text: str, label: str) -> None:
    match = TRANSITION_ALL_RE.search(text)
    if match:
        line = text.count("\n", 0, match.start()) + 1
        raise AssertionError(f"{label}:{line}: forbidden transition-all {match.group(0)!r}")


def _jsx_handler_body(src: str, prop: str) -> str:
    """Return balanced `{...}` body for a JSX event handler prop such as `onCancel`."""
    match = re.search(rf"\b{re.escape(prop)}=\{{", src)
    if not match:
        raise AssertionError(f"missing JSX handler prop: {prop}")
    start = match.end() - 1
    depth = 0
    for idx in range(start, len(src)):
        ch = src[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[start + 1 : idx]
    raise AssertionError(f"unbalanced braces in JSX handler prop: {prop}")


def _check_command_palette(src: str) -> None:
    assert "<dialog" in src, "CommandPalette must use native <dialog>"
    assert "scrim-dialog" in src, "CommandPalette must use scrim-dialog"
    assert 'closedby="any"' in src, "CommandPalette must declare closedby='any'"
    assert "dialogRef.current?.open || unmountingRef.current || closedRef.current" in src, (
        "CommandPalette handleDialogClose must guard dialogRef.current?.open"
    )
    cancel_body = _jsx_handler_body(src, "onCancel")
    assert "isImeEvent" in cancel_body and "preventDefault()" in cancel_body, (
        "CommandPalette onCancel handler body must guard IME via isImeEvent + preventDefault()"
    )
    for token in ("closedBy", "pointerdown", "pointerup", "pointercancel", "getBoundingClientRect"):
        assert token in src, f"CommandPalette missing Safari fallback token: {token}"
    assert "restoreOpenerFocus" in src, "CommandPalette must restore opener focus"
    assert "border-l-2" in src and "border-l-[color:var(--ink)]" in src, (
        "CommandPalette active option must show 2px ink left hairline"
    )


def _check_confirm_dialog(src: str) -> None:
    assert "<dialog" in src, "ConfirmDialog must use native <dialog>"
    assert "scrim-dialog" in src, "ConfirmDialog must use scrim-dialog"
    assert 'closedby="any"' in src, "ConfirmDialog must declare closedby='any'"
    assert "openedItemRef" in src, "ConfirmDialog must track openedItemRef for race guard"
    assert "!dialogRef.current?.open && activeRef.current && openedItemRef.current === activeRef.current" in src, (
        "ConfirmDialog onClose must guard stale async close events"
    )
    for token in ("closedBy", "pointerdown", "pointerup", "pointercancel", "getBoundingClientRect"):
        assert token in src, f"ConfirmDialog missing Safari fallback token: {token}"


def _check_globals_css(raw_css: str) -> None:
    css = _strip_css_comments(raw_css)
    assert css.count("::backdrop") == 2, f"expected strictly 2 ::backdrop rules, got {css.count('::backdrop')}"
    preludes = [
        re.sub(r"\s+", " ", p).strip()
        for p in re.findall(r"([^{}]*?::backdrop)\s*\{", css)
    ]
    assert preludes == [".scrim-dialog::backdrop", ".dark .scrim-dialog::backdrop"]
    assert "@starting-style" in css, "globals.css must declare @starting-style"
    assert "transition-behavior: allow-discrete;" in css, (
        "globals.css must declare separate transition-behavior: allow-discrete"
    )
    assert not re.search(r"transition\s*:[^;]*allow-discrete", css), (
        "allow-discrete must not be inside transition shorthand"
    )
    assert "overlay" in css, "globals.css must transition overlay for top-layer exit"
    assert "overscroll-behavior: contain;" in css, (
        "globals.css must isolate backdrop scroll chaining"
    )
    for cls in (".cv-auto-item", ".cv-auto-day"):
        block = re.search(rf"{re.escape(cls)}\s*\{{([^}}]+)\}}", css)
        assert block is not None, f"globals.css missing {cls}"
        body = block.group(1)
        assert "content-visibility: auto;" in body
        assert "contain-intrinsic-size: auto " in body


def _check_page_tsx(raw_bytes: bytes) -> None:
    assert raw_bytes.startswith(b"\xef\xbb\xbf"), "frontend/app/page.tsx must retain UTF-8 BOM"
    src = raw_bytes.decode("utf-8-sig")
    assert "Object.groupBy(" in src, "page.tsx must use Object.groupBy"
    assert "[field-sizing:content]" in src, "page.tsx must apply field-sizing: content"
    assert 'CSS.supports("field-sizing", "content")' in src, (
        "page.tsx must guard scrollHeight fallback with CSS.supports"
    )
    assert "new TextDecoder()" in src, "page.tsx must retain TextDecoder"


def _check_clip_composer(src: str) -> None:
    assert 'switch: ""' in src, "ClipComposer must declare native switch attribute"
    assert 'role="switch"' in src, "ClipComposer must keep role='switch'"
    assert "min-w-5 w-auto" in src, "ClipComposer switch must avoid fixed square width squish"


def _check_plaza(src: str) -> None:
    assert 'bg-[color:var(--hi)] px-3.5 py-3' in src, (
        "plaza PostCard footer must use opaque --hi backing"
    )
    assert "[content-visibility:auto]" in src and "[contain-intrinsic-size:auto_320px]" in src, (
        "plaza below-fold PostCard must pair content-visibility with contain-intrinsic-size"
    )
    # Ensure no decorative pill overlays are placed inside the aspect-square media box.
    media_block = re.search(
        r'<div className="relative aspect-square[^"]*">(.*?)</div>\s*<div\s+className=\{\[',
        src,
        flags=re.S,
    )
    assert media_block is not None, "could not locate plaza PostCard media frame"
    assert "absolute" not in media_block.group(1), "plaza media frame must stay overlay-free"


def _check_design_md(text: str) -> None:
    assert len(text.strip()) > 3000, "DESIGN.md must be substantive"
    _check_zero_bold_md(text, "DESIGN.md")
    for required in (
        "主对话工作台",
        "我的分身工作台",
        "分身广场",
        "世界广场",
        "书斋长篇工作台",
        "短片工作室",
        "讨论群工作台",
        "案头",
        "设置",
        "4 x 8 = 32",
        "song-mountain",
        "mojave-dusk",
        "transition-all",
        "closedby",
        "allow-discrete",
    ):
        assert required in text, f"DESIGN.md missing required section/token: {required}"


def test_zero_bold_on_modified_frontend_and_docs():
    assert len(MODIFIED_FILES) == 24
    for rel in MODIFIED_FILES:
        _check_zero_bold_code(_read(rel), rel)
    _check_zero_bold_md(_read("DESIGN.md"), "DESIGN.md")
    md_files = sorted(DOCS_DIR.glob("*.md"))
    assert md_files, "task docs directory must not be empty"
    for path in md_files:
        _check_zero_bold_md(path.read_text(encoding="utf-8"), str(path.relative_to(ROOT)))

    # Adversarial self-checks
    for bad in ('className="font-semibold"', "font-weight: 700;", "style={{ fontWeight: 600 }}", "<strong>x</strong>"):
        with pytest.raises(AssertionError):
            _check_zero_bold_code(bad, "selfcheck")
    for bad_md in ("bold **word**", "bold __word__", "<b>word</b>", "<strong>word</strong>"):
        with pytest.raises(AssertionError):
            _check_zero_bold_md(bad_md, "selfcheck.md")


def test_no_transition_all_in_app_and_components():
    scanned = 0
    for sub in ("app", "components"):
        for path in (FRONTEND / sub).rglob("*"):
            if path.suffix in {".ts", ".tsx", ".css"}:
                scanned += 1
                _check_no_transition_all(
                    path.read_text(encoding="utf-8-sig"),
                    str(path.relative_to(ROOT)),
                )
    assert scanned > 100, f"expected >100 scanned frontend files, got {scanned}"
    for bad in ('className="transition-all duration-200"', "transition: all 0.2s ease;"):
        with pytest.raises(AssertionError):
            _check_no_transition_all(bad, "selfcheck")


def test_native_dialog_race_guards_and_fallbacks():
    cp_src = _read("frontend/components/CommandPalette.tsx")
    cd_src = _read("frontend/components/ConfirmDialog.tsx")
    _check_command_palette(cp_src)
    _check_confirm_dialog(cd_src)

    with pytest.raises(AssertionError):
        _check_command_palette(cp_src.replace("dialogRef.current?.open || ", ""))
    with pytest.raises(AssertionError):
        _check_command_palette(cp_src.replace("isImeEvent", "noop"))
    with pytest.raises(AssertionError):
        # M07b: hollow out onCancel handler while keeping isImeEvent elsewhere in file.
        cancel_body = _jsx_handler_body(cp_src, "onCancel")
        _check_command_palette(cp_src.replace(cancel_body, "() => {}", 1))
    with pytest.raises(AssertionError):
        _check_command_palette(cp_src.replace('closedby="any"', ""))
    with pytest.raises(AssertionError):
        _check_confirm_dialog(cd_src.replace("openedItemRef.current === activeRef.current", "true"))


def test_globals_css_top_layer_motion_and_backdrop_contract():
    css = _read("frontend/app/globals.css")
    _check_globals_css(css)

    with pytest.raises(AssertionError):
        _check_globals_css(css.replace("@starting-style", "@noop"))
    with pytest.raises(AssertionError):
        _check_globals_css(css.replace("transition-behavior: allow-discrete;", "transition: opacity 180ms allow-discrete;"))
    with pytest.raises(AssertionError):
        _check_globals_css(css + "\n.extra::backdrop { background: red; }\n")


def test_page_tsx_bom_field_sizing_and_groupby():
    raw = (ROOT / "frontend/app/page.tsx").read_bytes()
    _check_page_tsx(raw)

    with pytest.raises(AssertionError):
        _check_page_tsx(raw[3:])
    with pytest.raises(AssertionError):
        _check_page_tsx(raw.replace(b'CSS.supports("field-sizing", "content")', b"false"))


def test_modern_web_components_and_plaza_polish():
    clip_src = _read("frontend/components/studio/ClipComposer.tsx")
    _check_clip_composer(clip_src)
    with pytest.raises(AssertionError):
        _check_clip_composer(clip_src.replace('switch: ""', ""))

    plaza_src = _read("frontend/app/plaza/page.tsx")
    _check_plaza(plaza_src)
    with pytest.raises(AssertionError):
        _check_plaza(plaza_src.replace("bg-[color:var(--hi)] px-3.5 py-3", "bg-transparent px-3.5 py-3"))
    with pytest.raises(AssertionError):
        _check_plaza(
            plaza_src.replace(
                '<img',
                '<span className="absolute left-2 top-2">tag</span><img',
                1,
            )
        )

    lri_src = _read("frontend/lib/localReferenceImages.ts")
    assert "new TextDecoder()" in lri_src
    assert "String.fromCharCode(" not in lri_src

    history_src = _read("frontend/app/history/page.tsx")
    assert "Object.groupBy(" in history_src
    assert "cv-auto-day" in history_src and "cv-auto-item" in history_src
    assert "overscroll-contain" in history_src
    assert "text-balance" in history_src

    chapter_src = _read("frontend/components/novel/ChapterList.tsx")
    assert "cv-auto-item" in chapter_src and "overscroll-contain" in chapter_src

    desk_ch_src = _read("frontend/components/desk/DeskChaptersView.tsx")
    assert "cv-auto-item" in desk_ch_src and "overscroll-contain" in desk_ch_src
    assert ".toSorted(" in desk_ch_src

    for rel in (
        "frontend/components/studio/AssemblyStage.tsx",
        "frontend/components/studio/SourceChoices.tsx",
        "frontend/components/studio/StoryboardShotCard.tsx",
        "frontend/components/studio/StoryboardStage.tsx",
        "frontend/lib/evolutionMemory.ts",
    ):
        assert ".toSorted(" in _read(rel), f"{rel} should use .toSorted()"


def test_design_md_completeness_and_zero_bold():
    text = _read("DESIGN.md")
    _check_design_md(text)
    with pytest.raises(AssertionError):
        _check_design_md(text + "\n**forbidden**\n")
