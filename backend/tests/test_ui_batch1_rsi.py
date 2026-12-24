"""Chloe UI Batch 1 contracts (2026-12-24), fully offline.

Reads only files inside this repository. No git history, no network. Node/SSR
cases probe ``frontend/node_modules`` before starting Node and skip gracefully
when dependencies are unavailable.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
APP = FRONTEND / "app"
COMPONENTS = FRONTEND / "components"
LIB = FRONTEND / "lib"

GLOBALS = APP / "globals.css"
PAGE = APP / "page.tsx"
LOGIN = APP / "login/page.tsx"
INK = COMPONENTS / "InkLandscape.tsx"
SIDEBAR = COMPONENTS / "Sidebar.tsx"
PICKER = COMPONENTS / "ConversationPicker.tsx"
BUBBLE = COMPONENTS / "ChatBubble.tsx"
GENERATED_IMAGE = COMPONENTS / "GeneratedImage.tsx"
NOVEL_DRAFT_CARD = COMPONENTS / "NovelDraftCard.tsx"
SONG_PROJECT_CARD = COMPONENTS / "SongProjectCard.tsx"
DISCUSS_TASK_CARD = COMPONENTS / "DiscussTaskCard.tsx"
DISCUSS_NOTE_CARD = COMPONENTS / "DiscussNoteCard.tsx"
DESK_DOCK = COMPONENTS / "desk/DeskDock.tsx"
DESK_FRAME = COMPONENTS / "desk/DeskFrame.tsx"
BALANCE_HOOK = LIB / "useStrawberryBalance.ts"
MOBILE_NAV = COMPONENTS / "ChatMobileNav.tsx"

BATCH_FILES = (
    GLOBALS,
    PAGE,
    LOGIN,
    INK,
    SIDEBAR,
    PICKER,
    BUBBLE,
    GENERATED_IMAGE,
    NOVEL_DRAFT_CARD,
    SONG_PROJECT_CARD,
    DISCUSS_TASK_CARD,
    DISCUSS_NOTE_CARD,
    DESK_DOCK,
    DESK_FRAME,
    BALANCE_HOOK,
    MOBILE_NAV,
)

BOM = b"\xef\xbb\xbf"

DEPENDENCIES = {
    "typescript": "typescript/lib/typescript.js",
    "react": "react/index.js",
    "react-dom/server": "react-dom/server.js",
}


def require_node_dependencies():
    missing = [
        name
        for name, entry in DEPENDENCIES.items()
        if not (FRONTEND / "node_modules" / entry).is_file()
    ]
    if missing:
        pytest.skip("frontend dependencies unavailable: " + ", ".join(missing))
    if not shutil.which("node"):
        pytest.skip("node is unavailable")


def read(path):
    assert path.is_file(), f"missing source file: {path}"
    return path.read_text(encoding="utf-8")


def balanced_block(source, marker, start=0):
    begin = source.index(marker, start)
    opening = source.index("{", begin)
    depth = 0
    for index in range(opening, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[begin : index + 1]
    raise AssertionError(f"Unclosed block after {marker!r}")


def jsx_conditional_block(source, marker):
    lines = source.splitlines()
    starts = [index for index, line in enumerate(lines) if marker in line]
    assert len(starts) == 1, f"expected one line containing {marker!r}"
    start = starts[0]
    for end in range(start + 1, len(lines)):
        if lines[end].strip() == ")}":
            return "\n".join(lines[start : end + 1])
    raise AssertionError(f"Missing closing )}} after {marker!r}")


def div_element_end(source, start):
    """Return the end offset of the ``<div>`` element opening at ``start``."""
    assert source.startswith("<div", start), f"expected <div> at {start}"
    depth = 0
    for match in re.finditer(r"<div\b|</div>", source[start:]):
        if match.group(0) == "</div>":
            depth -= 1
            if depth == 0:
                return start + match.end()
        else:
            depth += 1
    raise AssertionError("Unclosed <div> element")


# ─────────────────────────── Group 1: zero bold ───────────────────────────

BOLD_CLASS = re.compile(r"\bfont-(?:medium|semibold|bold|extrabold|black)\b")
ARBITRARY_WEIGHT = re.compile(r"\bfont-\[\d+\]")
FONT_WEIGHT_JS = re.compile(r"\bfontWeight\s*[:=]\s*([^,;}\n]+)")
FONT_WEIGHT_CSS = re.compile(r"\bfont-weight\s*:\s*([^;}\n]+)", re.I)
BOLD_TAG = re.compile(r"</?(?:b|strong)(?=\s|/?>)")


def _is_heavy_weight(raw_value):
    value = raw_value.strip().strip("\"'`")
    if value.lower() in {"bold", "bolder"}:
        return True
    number = re.match(r"^(\d+)", value)
    return bool(number) and int(number.group(1)) >= 500


def check_zero_bold(source, label):
    hits = []
    for match in BOLD_CLASS.finditer(source):
        hits.append(f"bold class {match.group(0)!r}")
    for match in ARBITRARY_WEIGHT.finditer(source):
        hits.append(f"arbitrary numeric font weight {match.group(0)!r}")
    for match in FONT_WEIGHT_JS.finditer(source):
        if _is_heavy_weight(match.group(1)):
            hits.append(f"heavy fontWeight {match.group(0).strip()!r}")
    for match in FONT_WEIGHT_CSS.finditer(source):
        if _is_heavy_weight(match.group(1)):
            hits.append(f"heavy font-weight {match.group(0).strip()!r}")
    for match in BOLD_TAG.finditer(source):
        hits.append(f"bold tag {match.group(0)!r}")
    assert not hits, f"{label} contains forbidden bold styling: {hits}"
    # globals.css keeps exactly two 400 reset rules for b/strong; those are not
    # flagged by the weight threshold above, so no other exemption is needed.


def test_batch1_frontend_files_have_no_bold_styling():
    assert len(BATCH_FILES) == 16
    for path in BATCH_FILES:
        check_zero_bold(read(path), path.relative_to(ROOT).as_posix())
    css = read(GLOBALS)
    assert "b, strong { font-weight: 400; }" in css
    assert ".readout b { font-weight:400; color:var(--ink); }" in css


def test_zero_bold_scanner_selfcheck_rejects_mutations():
    source = read(PAGE)
    check_zero_bold(source, "page.tsx")
    bad_copies = [
        source + '\n<span className="font-medium">bad</span>\n',
        source + "\n<div style={{ fontWeight: 500 }} />\n",
        source + "\n<b>bad</b>\n",
        source + '\n<span className="font-[600]">bad</span>\n',
    ]
    for bad in bad_copies:
        assert bad != source
        with pytest.raises(AssertionError):
            check_zero_bold(bad, "bad-copy")
    with pytest.raises(AssertionError):
        check_zero_bold("b, strong { font-weight: 600; }", "bad-css")


# ───────────────────────── Group 2: globals.css ─────────────────────────


def _globals_new_block(css):
    start = css.index("  .temp-range {")
    keyframes_marker = "  @keyframes chloe-header-pulse {"
    keyframes = balanced_block(css, keyframes_marker, start)
    end = css.index(keyframes_marker, start) + len(keyframes)
    return css[start:end]


def check_globals_css_contract(css):
    assert ".ceramic-card {" in css
    ceramic = balanced_block(css, ".ceramic-card {")
    assert "border-radius: 12px;" in ceramic, ".ceramic-card radius must be 12px"
    assert "@media (prefers-reduced-motion:reduce)" in css
    assert "animation:none !important;" in css

    new_block = _globals_new_block(css)
    css_semantic = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for label, region in (("new_block", new_block), ("globals.css", css_semantic)):
        assert not re.search(r"\bcontainer-type\s*:", region, flags=re.I), (
            f"{label} must not declare container-type"
        )
        assert not re.search(r"@container\b", region, flags=re.I), (
            f"{label} must not use @container queries"
        )
    lines = new_block.splitlines()
    assert len(lines) >= 80, "new CSS section should stay multi-line and readable"
    for line in lines:
        assert len(line) <= 160, f"CSS line exceeds 160 chars: {line!r}"
        if line.strip():
            assert line.startswith("  "), f"new CSS rule is not indented: {line!r}"
    assert "\n" in new_block
    assert "  .temp-range {\n    display: inline-flex;" in new_block
    assert "  .chat-toast {\n    position: absolute;" in new_block
    assert not re.search(r"\{[^{}\n]*:[^{}\n]*;[^{}\n]*\}", new_block), (
        "new CSS rules must not be compressed onto one line"
    )

    for token in (
        ".temp-range {",
        ".temp-deg {",
        ".temp-dash {",
        ".temp-dash-sm {",
        ".card-glaze-dot {",
        ".card-glaze-dot-seal {",
        ".desk-edge {",
        ".desk-edge::before",
        ".composer-cited {",
        ".chat-header-live::after {",
        "@keyframes chloe-header-pulse {",
    ):
        assert token in new_block, f"missing new CSS rule: {token}"
    assert "var(--stamp)" not in new_block, "new rules must never use var(--stamp)"

    dot = balanced_block(new_block, ".card-glaze-dot {")
    assert "background: var(--ink2);" in dot
    assert "var(--stamp)" not in dot
    dot_seal = balanced_block(new_block, ".card-glaze-dot-seal {")
    assert "background: var(--seal);" in dot_seal
    assert "var(--stamp)" not in dot_seal

    desk_edge = balanced_block(new_block, ".desk-edge {")
    assert "width: 38px;" in desk_edge and "height: 152px;" in desk_edge
    assert "right: 12px;" in desk_edge
    assert "分身 · 广场 · 世界 · 书斋 · 工作室 · 讨论群 · 设置" in new_block
    assert ".desk-edge:hover::before" in new_block
    assert ".desk-edge:focus-within::before" in new_block

    composer = balanced_block(new_block, ".composer-cited {")
    assert "inset 0 0 0 1px var(--ink)" in composer

    header_live = balanced_block(new_block, ".chat-header-live::after {")
    for token in (
        'content: "";',
        "left: 12px;",
        "right: 12px;",
        "bottom: 0;",
        "height: 1.5px;",
        "background: var(--seal);",
        "animation: chloe-header-pulse 2.2s ease-in-out infinite;",
    ):
        assert token in header_live, token
    keyframes = balanced_block(new_block, "@keyframes chloe-header-pulse {")
    assert "opacity: 0.35;" in keyframes and "opacity: 0.95;" in keyframes

    toast = balanced_block(new_block, ".chat-toast {")
    for token in (
        "position: absolute;",
        "bottom: calc(var(--composer-height) + 76px);",
        "left: 50%;",
        "transform: translateX(-50%);",
        "font-size: var(--fs-12);",
        "background: var(--glass2);",
        "border: 1px solid var(--rule2);",
        "color: var(--ink);",
        "z-index: 65;",
        "pointer-events: none;",
    ):
        assert token in toast, f".chat-toast missing {token}"
    toast_media_start = new_block.index("@media (width < 48rem)", new_block.index(".chat-toast {"))
    toast_mobile = balanced_block(new_block, ".chat-toast {", toast_media_start)
    for token in (
        "position: fixed;",
        "top: calc(56px + env(safe-area-inset-top));",
        "bottom: auto;",
    ):
        assert token in toast_mobile, f"mobile .chat-toast missing {token}"

    desktop_layer = balanced_block(css, ".chat-message-layer {")
    desktop_mask = re.sub(r"\s+", " ", desktop_layer)
    assert "transparent 48px, #000 74px" in desktop_mask
    assert "transparent 20px" not in desktop_mask
    assert "#000 64px" not in desktop_mask

    mobile_top = css.index("--chat-content-top: calc(64px + env(safe-area-inset-top));")
    mobile_layer_start = css.rindex(".chat-message-layer {", 0, mobile_top)
    mobile_layer = balanced_block(css, ".chat-message-layer {", mobile_layer_start)
    mobile_mask = re.sub(r"\s+", " ", mobile_layer)
    assert (
        "transparent calc(42px + env(safe-area-inset-top)), "
        "#000 calc(62px + env(safe-area-inset-top))"
    ) in mobile_mask
    assert "transparent calc(24px + env(safe-area-inset-top))" not in mobile_mask
    assert "#000 calc(58px + env(safe-area-inset-top))" not in mobile_mask


def test_globals_css_new_rules_are_readable_and_present():
    check_globals_css_contract(read(GLOBALS))


def test_globals_css_selfcheck_rejects_toast_bottom_regression():
    css = read(GLOBALS)
    check_globals_css_contract(css)
    assert css.count("    bottom: calc(var(--composer-height) + 76px);") == 1
    broken = css.replace(
        "    bottom: calc(var(--composer-height) + 76px);",
        "    bottom: 24px;",
        1,
    )
    assert broken != css
    with pytest.raises(AssertionError):
        check_globals_css_contract(broken)


def test_globals_css_selfcheck_rejects_edge_and_mask_regressions():
    css = read(GLOBALS)
    check_globals_css_contract(css)
    edge = css.replace("    right: 12px;", "    right: 0;", 1)
    assert edge != css
    with pytest.raises(AssertionError):
        check_globals_css_contract(edge)
    desktop_mask = css.replace(
        "      transparent 0, transparent 48px, #000 74px,",
        "      transparent 0, transparent 20px, #000 64px,",
        1,
    )
    assert desktop_mask != css
    with pytest.raises(AssertionError):
        check_globals_css_contract(desktop_mask)
    mobile_mask = css.replace(
        "        transparent 0, transparent calc(42px + env(safe-area-inset-top)), "
        "#000 calc(62px + env(safe-area-inset-top)),",
        "        transparent 0, transparent calc(24px + env(safe-area-inset-top)), "
        "#000 calc(58px + env(safe-area-inset-top)),",
        1,
    )
    assert mobile_mask != css
    with pytest.raises(AssertionError):
        check_globals_css_contract(mobile_mask)


def test_globals_css_selfcheck_rejects_container_query_regressions():
    css = read(GLOBALS)
    check_globals_css_contract(css)
    indented_type = css.replace(
        "  .chat-toast {\n",
        "  .chat-header {\n    container-type: inline-size;\n  }\n  .chat-toast {\n",
        1,
    )
    assert indented_type != css
    with pytest.raises(AssertionError):
        check_globals_css_contract(indented_type)
    outside_new_block = css.replace(
        "  .world-interest-glaze > .glaze-blur {",
        "  [data-chat-panel] {\n    container-type: inline-size;\n  }\n"
        "  .world-interest-glaze > .glaze-blur {",
        1,
    )
    assert outside_new_block != css
    with pytest.raises(AssertionError):
        check_globals_css_contract(outside_new_block)
    at_container = css.replace(
        "  .chat-toast {\n",
        "  @container (min-width: 1px) {\n    .chat-header {\n"
        "      display: block;\n    }\n  }\n  .chat-toast {\n",
        1,
    )
    assert at_container != css
    with pytest.raises(AssertionError):
        check_globals_css_contract(at_container)


# ──────────────────────── Group 3: InkLandscape ────────────────────────


def _ink_variants(source):
    variants = {}
    for key in ("chat", "mobile", "page", "login", "world"):
        marker = f'"{key}": `'
        assert marker in source, f"InkLandscape missing variant {key}"
        start = source.index(marker) + len(marker)
        end = source.index("`", start)
        variants[key] = source[start:end]
    return variants


def check_ink_landscape(source):
    assert "export default function InkLandscape" in source
    assert "-720px" not in source, "chat landscape must not use margin-left: -720px"
    variants = _ink_variants(source)
    expected_main_svgs = {"chat": 2, "mobile": 2, "page": 2, "login": 1, "world": 1}
    expected_viewboxes = {
        "chat": ["0 0 1440 900", "0 0 1440 900"],
        "mobile": ["0 0 390 300", "0 0 390 340"],
        "page": ["0 0 2600 900", "0 0 1440 900"],
        "login": ["0 0 1440 900"],
        "world": ["0 0 1440 900"],
    }
    for key, text in variants.items():
        svgs = re.findall(r"<svg\b[^>]*>", text)
        assert svgs, f"{key} has no svg"
        main = [tag for tag in svgs if "mix-blend-mode: overlay" not in tag]
        assert len(main) == expected_main_svgs[key], (
            f"{key} expected {expected_main_svgs[key]} main landscape svg(s), found {len(main)}"
        )
        viewboxes = [
            match.group(1)
            for match in (re.search(r'viewBox="([^"]+)"', tag) for tag in main)
            if match
        ]
        assert viewboxes == expected_viewboxes[key], f"{key} main viewBoxes: {viewboxes}"
        for tag in main:
            assert "preserveAspectRatio=" in tag, f"{key} main svg lacks preserveAspectRatio: {tag}"
            assert re.search(r'preserveAspectRatio="xMidY(?:Max|Min) slice"', tag), tag
            assert "width: 100%" in tag or "width:100%" in tag, tag
        # Texture/noise svgs are allowed to keep preserveAspectRatio="none".
        for tag in svgs:
            assert "preserveAspectRatio=" in tag, f"{key} svg lacks preserveAspectRatio: {tag}"

    chat = variants["chat"]
    assert "margin-left" not in chat
    assert "width: 100%; height: 100%; left: 0; bottom: 0;" in chat

    mobile = variants["mobile"]
    assert 'preserveAspectRatio="xMidYMin slice"' in mobile
    assert 'preserveAspectRatio="xMidYMax slice"' in mobile

    login = variants["login"]
    main_login = [
        tag
        for tag in re.findall(r"<svg\b[^>]*>", login)
        if "mix-blend-mode: overlay" not in tag
    ]
    assert len(main_login) == 1
    login_svg = main_login[0]
    assert 'viewBox="0 0 1440 900"' in login_svg
    assert 'preserveAspectRatio="xMidYMax slice"' in login_svg
    for layer in ("hillFar", "hillMid", "hillNear"):
        assert f'id="{layer}"' in login, f"login landscape missing {layer} gradient"
        assert f'fill="url(#{layer})"' in login, f"login landscape missing {layer} path"
    assert login.count('id="mistA"') == 1 and login.count('id="mistB"') == 1
    assert login.count("radialGradient") >= 2
    assert 'fill="url(#mistA)"' in login and 'fill="url(#mistB)"' in login
    assert "var(--mist)" in login
    assert "yql-grain" in login
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", login), "login landscape uses a hardcoded color"


def test_ink_landscape_preserve_aspect_ratio_and_login_layers():
    check_ink_landscape(read(INK))


def test_ink_landscape_selfcheck_rejects_missing_preserve_aspect_ratio():
    source = read(INK)
    check_ink_landscape(source)
    target = (
        '<svg aria-hidden="true" viewBox="0 0 1440 900" '
        'preserveAspectRatio="xMidYMax slice"'
    )
    assert source.count(target) == 1
    broken = source.replace(
        target,
        '<svg aria-hidden="true" viewBox="0 0 1440 900"',
        1,
    )
    assert broken != source
    with pytest.raises(AssertionError):
        check_ink_landscape(broken)


# ────────────────────────── Group 4: login page ──────────────────────────


def check_login_page(source):
    assert "气韵生动 · 器为神用" in source
    assert "writing-mode:vertical-rl" in source
    assert "<span>天青建盏</span>" in source
    assert "<span>静默同行</span>" in source
    assert '<Seal variant="brand"' in source
    circles = re.findall(r"<circle\b[^>]*>", source)
    ring_circles = [circle for circle in circles if 'stroke="var(--ink)"' in circle]
    assert len(ring_circles) >= 2, "login needs the double-ring Chloe svg"
    assert "手机号验证码登录" not in source
    for marker in (
        "async function handleTestLogin()",
        "async function handleRedeem()",
        "async function handleSendOtp()",
        "async function handleVerify()",
    ):
        assert marker in source, f"login lost {marker}"
    assert 'useState<Step>("invite")' in source
    assert 'process.env.NODE_ENV !== "production"' in source
    check_zero_bold(source, "login/page.tsx")


def test_login_page_ritual_layout_and_logic():
    check_login_page(read(LOGIN))


def test_login_page_selfcheck_rejects_mutations():
    source = read(LOGIN)
    check_login_page(source)
    mutations = [
        source.replace("气韵生动 · 器为神用", "", 1),
        source + '\n<button type="button">手机号验证码登录</button>\n',
        source + '\n<button className="font-medium">坏</button>\n',
    ]
    for broken in mutations:
        assert broken != source
        with pytest.raises(AssertionError):
            check_login_page(broken)


# ─────────────────── Group 5: ChatBubble weather card SSR ───────────────────

WEATHER_CARD = {
    "source": "天气",
    "subtype": "weather",
    "points": [],
    "weather": {
        "location": "上海",
        "forecast": [
            {
                "date": "2026-10-10",
                "day": "周六",
                "dayWeather": "晴",
                "nightWeather": "晴",
                "low": "18",
                "high": "25",
                "dayWind": "东风2级",
                "nightWind": "东风2级",
            },
            {
                "date": "2026-10-11",
                "day": "周日",
                "dayWeather": "多云",
                "nightWeather": "多云",
                "low": "14",
                "high": "22",
                "dayWind": "北风2级",
                "nightWind": "北风2级",
            },
        ],
    },
}

WEATHER_RUNNER = r"""
const ts = require('typescript');
const React = require('react');
const {renderToStaticMarkup} = require('react-dom/server');
const cn = (...values) => values.filter(Boolean).join(' ');
const Globe = () => null, ArrowUpRight = () => null;
const openExternal = () => {};
const toSafeExternalUrl = value => {
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch { return null; }
};
const compiled = ts.transpileModule(process.argv[1], {compilerOptions: {jsx: ts.JsxEmit.React}}).outputText;
const ChatCard = Function('React', 'cn', 'Globe', 'ArrowUpRight', 'openExternal', 'toSafeExternalUrl', compiled + '\nreturn ChatCard;')
  (React, cn, Globe, ArrowUpRight, openExternal, toSafeExternalUrl);
process.stdout.write(renderToStaticMarkup(React.createElement(ChatCard, {card: JSON.parse(process.argv[2])})));
"""


def _chat_card_helpers(source):
    helpers = []
    for marker in (
        "function weatherDayLabel(",
        "function weatherCondition(",
        "function weatherTemperature(",
        "function ChatCard(",
    ):
        assert source.count(marker) == 1, f"expected unique helper definition: {marker}"
        helpers.append(balanced_block(source, marker))
    return "\n".join(helpers)


def _render_weather_card(card, bubble_source=None):
    require_node_dependencies()
    source = bubble_source if bubble_source is not None else read(BUBBLE)
    helpers = _chat_card_helpers(source)
    result = subprocess.run(
        ["node", "-e", WEATHER_RUNNER, helpers, json.dumps(card, ensure_ascii=False)],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return result.stdout


def check_weather_card_html(html):
    for token in (
        "temp-range",
        'aria-label="18 至 25 摄氏度"',
        "18°~25°",
        "上海",
        "天气",
    ):
        assert token in html, f"weather card markup missing {token!r}"
    assert html.count('class="temp-dash"') == 1, (
        "main temperature must keep exactly one standalone temp-dash class"
    )
    assert 'class="temp-dash temp-dash-sm"' in html, (
        "forecast temperatures must keep class=\"temp-dash temp-dash-sm\""
    )
    assert "<b" not in html and "<strong" not in html, "weather card must not use bold tags"


def test_chat_bubble_weather_card_ssr():
    check_weather_card_html(_render_weather_card(WEATHER_CARD))


def test_chat_bubble_weather_card_ssr_selfchecks():
    require_node_dependencies()
    source = read(BUBBLE)
    good_html = _render_weather_card(WEATHER_CARD, source)
    check_weather_card_html(good_html)

    mutations = [
        (source.replace("temp-dash", "temp-gap", 1), "main temp-dash"),
        (source.replace("temp-dash-sm", "temp-gap-sm", 1), "forecast temp-dash-sm"),
        (
            source.replace(
                "aria-label={`${first.low} 至 ${first.high} 摄氏度`}",
                'aria-label="温度"',
                1,
            ),
            "aria-label",
        ),
        (
            source.replace(
                "? `${forecast.low}°~${forecast.high}°` : \"\";",
                "? `${forecast.low}~${forecast.high}` : \"\";",
                1,
            ),
            "18°~25°",
        ),
    ]
    for broken, label in mutations:
        assert broken != source, f"bad-copy mutation did not change source: {label}"
        broken_html = _render_weather_card(WEATHER_CARD, broken)
        assert broken_html != good_html
        with pytest.raises(AssertionError):
            check_weather_card_html(broken_html)


# ───────────────── Group 6: ChatMobileNav SSR + static ─────────────────

MOBILE_NAV_RUNNER = r"""
const fs = require('fs');
const ts = require('typescript');
const React = require('react');
const jsxRuntime = require('react/jsx-runtime');
const {renderToStaticMarkup} = require('react-dom/server');
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const compiled = ts.transpileModule(payload.source, {
  compilerOptions: {target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX},
}).outputText;
const fakeReact = Object.create(React);
fakeReact.useState = () => [payload.sheet, () => {}];
fakeReact.useEffect = () => {};
const moduleShim = {exports: {}};
function localRequire(name) {
  if (name === 'react') return fakeReact;
  if (name === 'react/jsx-runtime') return jsxRuntime;
  throw new Error('Unexpected import: ' + name);
}
new Function('require', 'module', 'exports', compiled)(localRequire, moduleShim, moduleShim.exports);
const ChatMobileNav = moduleShim.exports.default;
if (typeof ChatMobileNav !== 'function') throw new Error('ChatMobileNav default export missing');
const noop = () => {};
const props = {
  onChatClick: noop,
  onAgentClick: noop,
  agentActive: false,
  onExchangeClick: noop,
  exchangeActive: false,
  onPlazaClick: noop,
  plazaActive: false,
  worldTab: 'plaza',
  onSettingsClick: noop,
  settingsActive: false,
  settingsTab: 'settings',
  onDeskClick: noop,
  deskActive: false,
  onNovelClick: noop,
  novelActive: false,
  onStudioClick: noop,
  studioActive: false,
  studioAccessAllowed: payload.studioAccessAllowed,
  onDiscussClick: noop,
  discussActive: false,
  discussAccessAllowed: payload.discussAccessAllowed,
};
process.stdout.write(renderToStaticMarkup(React.createElement(ChatMobileNav, props)));
"""


def _render_mobile_nav(source, sheet, studio_allowed, discuss_allowed):
    require_node_dependencies()
    payload = {
        "source": source,
        "sheet": sheet,
        "studioAccessAllowed": studio_allowed,
        "discussAccessAllowed": discuss_allowed,
    }
    result = subprocess.run(
        ["node", "-e", MOBILE_NAV_RUNNER],
        cwd=FRONTEND,
        input=json.dumps(payload, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return result.stdout


def _visible_text(html):
    return re.sub(r"<[^>]+>", "", html)


def check_mobile_nav_source(source):
    assert '"use client"' in source
    assert "<dialog" not in source, "ChatMobileNav must never use a dialog tag"
    assert not re.search(r"\((?:novels|studio|discuss)\)", source)
    check_zero_bold(source, "ChatMobileNav.tsx")
    tabs = re.findall(r'data-mobile-tab="([^"]+)"', source)
    assert tabs == ["chat", "agent", "create", "world", "settings"], tabs
    for label in ("对话", "分身", "创作", "世界", "设置"):
        assert f"<span>{label}</span>" in source, label
    assert 'aria-label="主导航"' in source
    assert "mobile-tabbar" in source
    assert "md:hidden" in source

    studio_gate = jsx_conditional_block(source, "{studioAccessAllowed === true && (")
    assert ">工作室<" in studio_gate
    assert 'aria-controls="studio-drawer"' in studio_gate
    assert "onStudioClick" in studio_gate
    discuss_gate = jsx_conditional_block(source, "{discussAccessAllowed === true && (")
    assert ">讨论群<" in discuss_gate
    assert 'aria-controls="discuss-drawer"' in discuss_gate
    assert "onDiscussClick" in discuss_gate
    assert "进入短片拆解、分镜与成片" in studio_gate
    assert "协作推演与任务分工" in discuss_gate
    assert "min-h-11" in source
    assert "Escape" in source and "收起快捷导航" in source


def check_mobile_nav_tabbar_html(html):
    assert "<dialog" not in html
    tabs = re.findall(
        r'<button[^>]*data-mobile-tab="([^"]+)"[^>]*>(.*?)</button>',
        html,
        re.S,
    )
    assert [key for key, _ in tabs] == ["chat", "agent", "create", "world", "settings"]
    labels = [re.sub(r"\s+", "", _visible_text(inner)) for _, inner in tabs]
    assert labels == ["对话", "分身", "创作", "世界", "设置"], labels
    visible = _visible_text(html)
    assert not re.search(r"novels|studio|discuss", visible, re.I)
    assert not re.search(r"\((?:novels|studio|discuss)\)", visible)


def check_mobile_nav_create_sheet_html(html, studio_allowed, discuss_allowed):
    assert "<dialog" not in html
    assert "创作与案头" in html and "收起快捷导航" in html
    assert "案头" in html and "书斋" in html
    assert ("工作室" in html) is studio_allowed
    assert ("讨论群" in html) is discuss_allowed
    assert ('aria-controls="studio-drawer"' in html) is studio_allowed
    assert ('aria-controls="discuss-drawer"' in html) is discuss_allowed
    visible = _visible_text(html)
    assert not re.search(r"novels|studio|discuss", visible, re.I)
    assert "进入短片拆解、分镜与成片" in html or not studio_allowed
    assert "协作推演与任务分工" in html or not discuss_allowed


def test_chat_mobile_nav_source_contract():
    check_mobile_nav_source(read(MOBILE_NAV))


def test_chat_mobile_nav_source_selfcheck_rejects_removed_gate():
    source = read(MOBILE_NAV)
    check_mobile_nav_source(source)
    broken = source.replace("{studioAccessAllowed === true && (", "{true && (", 1)
    assert broken != source
    with pytest.raises(AssertionError):
        check_mobile_nav_source(broken)
    broken_discuss = source.replace("{discussAccessAllowed === true && (", "{true && (", 1)
    assert broken_discuss != source
    with pytest.raises(AssertionError):
        check_mobile_nav_source(broken_discuss)


def test_chat_mobile_nav_ssr_tabbar():
    html = _render_mobile_nav(read(MOBILE_NAV), None, True, True)
    check_mobile_nav_tabbar_html(html)
    assert "快捷导航" not in html, "sheet must stay collapsed on initial render"


def test_chat_mobile_nav_ssr_create_sheet_gates():
    source = read(MOBILE_NAV)
    check_mobile_nav_source(source)
    for studio_allowed, discuss_allowed in (
        (False, False),
        (True, False),
        (False, True),
        (True, True),
    ):
        html = _render_mobile_nav(source, "create", studio_allowed, discuss_allowed)
        check_mobile_nav_create_sheet_html(html, studio_allowed, discuss_allowed)


def test_chat_mobile_nav_ssr_selfcheck_rejects_removed_gate():
    source = read(MOBILE_NAV)
    broken = source.replace("{studioAccessAllowed === true && (", "{true && (", 1)
    assert broken != source
    broken_html = _render_mobile_nav(broken, "create", False, False)
    with pytest.raises(AssertionError):
        check_mobile_nav_create_sheet_html(broken_html, False, False)


# ────────────────────────── Group 7: page.tsx ──────────────────────────


def check_page_contract(raw):
    assert bytes(raw[:3]) == BOM, "page.tsx must start with the UTF-8 BOM (EF BB BF)"
    source = bytes(raw).decode("utf-8-sig")
    assert source.startswith('"use client";')
    assert "chat-left-material" not in source
    assert "desk-edge" in source
    assert source.count('aria-controls="desk-panel"') == 1
    trigger = source.index('aria-controls="desk-panel"')
    voice = source.index('aria-label="朗读"')
    assert trigger < voice
    button_start = source.rfind("<button", 0, trigger)
    button_end = source.find("</button>", trigger)
    assert button_start != -1 and button_end > trigger
    button = source[button_start:button_end]
    assert 'aria-label="案头"' in button

    assert source.count("<ChatMobileNav") == 1
    assert source.count("useStrawberryBalance()") == 1
    nav_start = source.index("<ChatMobileNav")
    nav_end = source.index("/>", nav_start)
    nav = source[nav_start:nav_end]
    for literal in (
        "onChatClick={closeDrawer}",
        'onAgentClick={() => toggleDrawer("agent")}',
        "agentActive={agentOpen}",
        'onExchangeClick={() => toggleDrawer("exchange")}',
        "exchangeActive={exchangeOpen}",
        'onPlazaClick={(tab) => { setWorldTab(tab); toggleDrawer("plaza"); }}',
        "plazaActive={plazaOpen}",
        "worldTab={worldTab}",
        'onSettingsClick={(tab) => { setSettingsTab(tab); toggleDrawer("settings"); }}',
        "settingsActive={settingsOpen}",
        "settingsTab={settingsTab}",
        "onDeskClick={() => setDeskOpenPersisted(true)}",
        "deskActive={deskOpen}",
        'onNovelClick={() => toggleDrawer("novel")}',
        "novelActive={novelOpen}",
        'onStudioClick={() => { if (studioAllowed) toggleDrawer("studio"); }}',
        "studioActive={studioOpen}",
        "studioAccessAllowed={studioAllowed}",
        'onDiscussClick={() => { if (discussAllowed) toggleDrawer("discuss"); }}',
        "discussActive={discussOpen}",
        "discussAccessAllowed={discussAllowed}",
    ):
        assert literal in nav, f"ChatMobileNav props missing {literal!r}"

    dock_start = source.index("<DeskDock")
    dock_end = source.index("/>", dock_start)
    dock = source[dock_start:dock_end]
    assert "workspaceNav={desktopWorkspaceNav}" in dock
    assert "desktopWorkspaceNav" in source

    assert source.count('className="readout font-normal"') == 4
    assert source.count("drawer-panel") == 7
    assert source.count('className="chat-toast"') == 1
    toast_at = source.index('className="chat-toast"')
    panel_marker = source.index("data-chat-panel")
    panel_start = source.rfind("<div", 0, panel_marker)
    assert panel_start != -1, "data-chat-panel opening <div> not found"
    panel_end = div_element_end(source, panel_start)
    assert (
        panel_start < panel_marker < toast_at < panel_end < nav_start
    ), "className=\"chat-toast\" must stay inside the data-chat-panel element"
    header_start = source.index('<Glaze as="header"')
    header_open = source[header_start : source.index(">", header_start)]
    assert "@container" not in source, "must not add @container to chat-header/data-chat-panel"
    assert "container-type" not in source, (
        "must not add container-type to chat-header/data-chat-panel"
    )
    assert "max-md:pl-1.5 max-md:pr-2.5" in header_open
    assert "max-md:px-1.5" not in header_open
    assert (
        'cn("flex min-w-0 items-center gap-2.5 overflow-hidden max-[980px]:hidden", '
        'deskOpen && "max-[1360px]:hidden")'
    ) in source
    assert '<Signal mode={signalMode} className="h-[26px] min-w-0 flex-1" />' in source
    assert '"shrink-0 whitespace-nowrap text-fs-12"' in source
    check_zero_bold(source, "page.tsx")


def test_page_batch1_contract():
    check_page_contract(PAGE.read_bytes())


def test_page_contract_selfcheck_rejects_mutations():
    raw = PAGE.read_bytes()
    check_page_contract(raw)
    source = raw.decode("utf-8-sig")
    toast_line = (
        '            {toastMessage && <div className="chat-toast" role="status" '
        'aria-live="polite">{toastMessage}</div>}'
    )
    assert source.count(toast_line) == 1
    without_toast = source.replace(toast_line + "\n", "", 1)
    assert without_toast != source
    moved_toast = without_toast
    moved_nav_start = moved_toast.index("<ChatMobileNav")
    moved_nav_end = moved_toast.index("/>", moved_nav_start) + 2
    moved_toast = (
        moved_toast[:moved_nav_end]
        + "\n      "
        + toast_line.strip()
        + moved_toast[moved_nav_end:]
    )
    outside_marker = without_toast.index("data-chat-panel")
    outside_start = without_toast.rfind("<div", 0, outside_marker)
    outside_end = div_element_end(without_toast, outside_start)
    outside_nav = without_toast.index("<ChatMobileNav")
    assert outside_end < outside_nav
    toast_outside_panel = (
        without_toast[:outside_nav]
        + "      "
        + toast_line.strip()
        + "\n"
        + without_toast[outside_nav:]
    )
    restored_left_material = source.replace(
        '<div className="chat-shell relative flex flex-col h-dvh overflow-clip">',
        '<div className="chat-shell relative flex flex-col h-dvh overflow-clip">\n'
        '      <div className="chat-left-material" />',
        1,
    )
    assert restored_left_material != source
    assert source.count("desk-edge") == 1
    removed_desk_edge = source.replace("desk-edge", "x", 1)
    assert removed_desk_edge != source
    page_container_type = source + (
        "\n      <style>{`\n"
        "        .chat-header {\n"
        "          container-type: inline-size;\n"
        "        }\n"
        "      `}</style>\n"
    )
    mutations = [
        raw[3:],
        raw + b"\n<!-- desk-edge duplicate -->\n" + b'<span aria-controls="desk-panel"></span>',
        (BOM + restored_left_material.encode("utf-8")),
        (BOM + removed_desk_edge.encode("utf-8")),
        (BOM + source.replace('<span className="readout font-normal"', '<span className="readout"', 1).encode("utf-8")),
        (BOM + source.replace("workspaceNav={desktopWorkspaceNav}", "", 1).encode("utf-8")),
        (BOM + source.replace(
            'onDiscussClick={() => { if (discussAllowed) toggleDrawer("discuss"); }}',
            "onDiscussClick={() => toggleDrawer(\"discuss\")}",
            1,
        ).encode("utf-8")),
        (BOM + moved_toast.encode("utf-8")),
        (BOM + toast_outside_panel.encode("utf-8")),
        (
            BOM
            + source.replace(
                "chat-header absolute", "@container chat-header absolute", 1
            ).encode("utf-8")
        ),
        (BOM + page_container_type.encode("utf-8")),
        (
            BOM
            + source.replace(
                "overflow-hidden max-[980px]:hidden", "max-[980px]:hidden", 1
            ).encode("utf-8")
        ),
        (
            BOM
            + source.replace(
                'deskOpen && "max-[1360px]:hidden"', "false", 1
            ).encode("utf-8")
        ),
        (
            BOM
            + source.replace(
                'className="h-[26px] min-w-0 flex-1"', 'className="h-[26px]"', 1
            ).encode("utf-8")
        ),
        (
            BOM
            + source.replace(
                '"shrink-0 whitespace-nowrap text-fs-12"',
                '"whitespace-nowrap text-fs-12"',
                1,
            ).encode("utf-8")
        ),
        (
            BOM
            + source.replace(
                "max-md:pl-1.5 max-md:pr-2.5", "max-md:px-1.5", 1
            ).encode("utf-8")
        ),
        (BOM + (source + '\n<span className="font-medium">bad</span>\n').encode("utf-8")),
    ]
    for broken in mutations:
        assert broken != raw
        with pytest.raises(AssertionError):
            check_page_contract(broken)
