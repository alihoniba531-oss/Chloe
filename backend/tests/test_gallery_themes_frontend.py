"""画廊主题前端契约测试（离线、自包含）。

覆盖四组：
1. 16 张 WebP 壁纸资产（RIFF....WEBP 头与 256 KiB 上限）；
2. frontend/app/gallery-themes.css 中 8 套 × 4 态共 32 套令牌矩阵的 WCAG 2.x 对比度；
3. gallery-themes.css 卫生门禁（字号、var(--stamp)、container query、遗留变量、
   粗体、行宽、默认隐藏与水墨/素瓷隐藏规则）；
4. 注册表 themes.ts、layout.tsx、useTheme.ts、InkLandscape.tsx、page.tsx、
   settings/page.tsx 的接入契约。

只读取本仓库内文件，不读取 git 历史，不访问网络，不写临时文件；Node/TypeScript
仅用于 themes.ts 运行时测试，缺少依赖时该用例优雅跳过。
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
APP = FRONTEND / "app"
LIB = FRONTEND / "lib"
COMPONENTS = FRONTEND / "components"

THEMES_CSS = APP / "gallery-themes.css"
THEMES_TS = LIB / "themes.ts"
USE_THEME = LIB / "useTheme.ts"
LAYOUT = APP / "layout.tsx"
INK = COMPONENTS / "InkLandscape.tsx"
PAGE = APP / "page.tsx"
SETTINGS = APP / "settings" / "page.tsx"
PROXY = FRONTEND / "proxy.ts"
THEME_ASSETS = FRONTEND / "public" / "themes"

GALLERY_THEME_IDS = (
    "song-mountain",
    "kyoto-moss",
    "tokyo-rain",
    "kanagawa",
    "aman-light",
    "bordeaux-midnight",
    "iceland-sand",
    "mojave-dusk",
)
ALL_THEME_IDS = ("default",) + GALLERY_THEME_IDS
THEME_STATES = ("day", "night", "day-solid", "night-solid")
BOM = b"\xef\xbb\xbf"


def _read(path: Path) -> str:
    assert path.is_file(), f"missing source file: {path}"
    return path.read_text(encoding="utf-8")


# ─────────────────────────── Group 1: WebP assets ───────────────────────────

MAX_WEBP_BYTES = 256 * 1024


def _check_webp_bytes(data: bytes, label: str) -> None:
    """内存中校验 RIFF....WEBP 头与 256 KiB 上限；失败抛 AssertionError。"""
    assert isinstance(data, (bytes, bytearray)), f"{label}: expected bytes"
    data = bytes(data)
    assert len(data) > 0, f"{label}: empty file"
    assert len(data) >= 12, f"{label}: {len(data)} bytes < 12（无法容纳 RIFF/WEBP 头）"
    assert len(data) <= MAX_WEBP_BYTES, (
        f"{label}: {len(data)} bytes 超过 256 KiB（{MAX_WEBP_BYTES} bytes）"
    )
    assert data[0:4] == b"RIFF", f"{label}: 文件头前 4 字节应为 b'RIFF'，实际 {data[0:4]!r}"
    assert data[8:12] == b"WEBP", (
        f"{label}: 文件第 8-11 字节应为 b'WEBP'，实际 {data[8:12]!r}"
    )


def test_gallery_webp_assets():
    seen = []
    for theme_id in GALLERY_THEME_IDS:
        for mode in ("light", "dark"):
            name = f"{theme_id}-{mode}.webp"
            path = THEME_ASSETS / name
            assert path.is_file(), f"缺少画廊壁纸资产：frontend/public/themes/{name}"
            data = path.read_bytes()
            _check_webp_bytes(data, f"frontend/public/themes/{name}")
            seen.append(name)
    assert len(seen) == 16
    assert len(set(seen)) == 16


def test_gallery_webp_asset_validator_selfcheck_rejects_bad_copies():
    source_path = THEME_ASSETS / "song-mountain-light.webp"
    assert source_path.is_file(), "缺少用于坏副本自检的 song-mountain-light.webp"
    data = source_path.read_bytes()
    _check_webp_bytes(data, "good-copy")
    assert len(data) >= 12

    bad_copies = [
        ("bad-riff", b"RIFX" + data[4:]),
        ("bad-webp", data[:8] + b"NOPE" + data[12:]),
        ("too-large", data + b"\0" * (MAX_WEBP_BYTES + 1 - len(data))),
        ("truncated", data[:11]),
        ("empty", b""),
    ]
    for label, bad in bad_copies:
        assert bad != data
        with pytest.raises(AssertionError):
            _check_webp_bytes(bad, label)


# ──────────────── Group 2: 32-theme token matrix (WCAG 2.x) ────────────────

SURFACE_NAMES = ("paper", "hi", "slip", "glass", "glass2", "chip", "tile", "mount")
SOFT_BASES = ("paper", "hi", "glass", "glass2", "tile")
REQUIRED_THEME_TOKENS = (
    "--ink",
    "--ink2",
    "--ink3",
    "--seal",
    "--stamp",
    "--paper",
    "--hi",
    "--slip",
    "--glass",
    "--glass2",
    "--chip",
    "--tile",
    "--mount",
    "--btn",
    "--btnink",
    "--glyph",
)

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
RGBA_RE = re.compile(r"^rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)$")


def _strip_css_comments(text: str) -> str:
    """把 CSS 注释替换成等长空白，保留换行。"""
    return re.sub(
        r"/\*.*?\*/",
        lambda match: re.sub(r"[^\n]", " ", match.group(0)),
        text,
        flags=re.S,
    )


def _theme_selector(theme_id: str, state: str) -> str:
    if state == "day":
        return f':root[data-theme="{theme_id}"]'
    if state == "night":
        return f':root.dark[data-theme="{theme_id}"]'
    if state == "day-solid":
        return f':root[data-theme="{theme_id}"][data-solid]'
    if state == "night-solid":
        return f':root.dark[data-theme="{theme_id}"][data-solid]'
    raise AssertionError(f"unknown theme state: {state}")


def _theme_blocks(css: str, selector: str) -> list[dict[str, str]]:
    """顶层同名块，按源码顺序；每块转成 令牌 -> 值 的字典。"""
    pattern = re.compile(
        r"(?m)^[ \t]*" + re.escape(selector) + r"[ \t]*\{(.*?)\}",
        re.S,
    )
    return [
        dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", match.group(1)))
        for match in pattern.finditer(css)
    ]


def _parse_gallery_theme_matrix(css_text: str) -> dict[tuple[str, str], dict[str, str]]:
    """解析 8 套 × 4 态共 32 个主题块，并按浏览器层叠合并。"""
    css = _strip_css_comments(css_text)
    raw_blocks: dict[tuple[str, str], dict[str, str]] = {}
    for theme_id in GALLERY_THEME_IDS:
        for state in THEME_STATES:
            selector = _theme_selector(theme_id, state)
            blocks = _theme_blocks(css, selector)
            if len(blocks) != 1:
                raise AssertionError(
                    f"主题块 {selector} 应恰好解析到 1 个，实际 {len(blocks)} 个"
                )
            block = blocks[0]
            missing = [key for key in REQUIRED_THEME_TOKENS if key not in block]
            if missing:
                raise AssertionError(f"主题块 {selector} 缺少令牌：{missing}")
            raw_blocks[(theme_id, state)] = block

    themes: dict[tuple[str, str], dict[str, str]] = {}
    for theme_id in GALLERY_THEME_IDS:
        day = raw_blocks[(theme_id, "day")]
        night = raw_blocks[(theme_id, "night")]
        day_solid = raw_blocks[(theme_id, "day-solid")]
        night_solid = raw_blocks[(theme_id, "night-solid")]
        merged = {
            "day": dict(day),
            "night": {**day, **night},
            "day-solid": {**day, **day_solid},
            "night-solid": {**day, **night, **day_solid, **night_solid},
        }
        for state, tokens in merged.items():
            for key in REQUIRED_THEME_TOKENS:
                if key not in tokens:
                    raise AssertionError(
                        f"{theme_id}/{state} 合并后缺少令牌 {key}"
                    )
                _parse_color(tokens[key], f"{theme_id}/{state}/{key}")
            themes[(theme_id, state)] = tokens
    return themes


def _parse_color(value: str, name: str) -> tuple[float, float, float, float]:
    """参与计算的令牌只允许 #RRGGBB 或 rgba(r,g,b,a)。"""
    value = value.strip()
    if HEX_RE.match(value):
        return (
            int(value[1:3], 16),
            int(value[3:5], 16),
            int(value[5:7], 16),
            1.0,
        )
    match = RGBA_RE.match(value)
    if match is not None:
        return tuple(float(part) for part in match.groups())  # type: ignore[return-value]
    raise AssertionError(
        f"{name} 的取值 {value!r} 不是 #RRGGBB 或 rgba(r,g,b,a)"
    )


def _token(
    theme: dict[str, str],
    name: str,
    theme_name: str,
) -> tuple[float, float, float, float]:
    if name not in theme:
        raise AssertionError(f"{theme_name} 主题缺少令牌 {name}")
    return _parse_color(theme[name], name)


def _over(
    fg: tuple[float, float, float, float],
    bg: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """sRGB 里按 alpha 叠到不透明底上，逐通道四舍五入。"""
    alpha = fg[3]
    return (
        round(fg[0] * alpha + bg[0] * (1 - alpha)),
        round(fg[1] * alpha + bg[1] * (1 - alpha)),
        round(fg[2] * alpha + bg[2] * (1 - alpha)),
        1.0,
    )


def _luminance(color: tuple[float, float, float, float]) -> float:
    def channel(value: float) -> float:
        value = value / 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    return (
        0.2126 * channel(color[0])
        + 0.7152 * channel(color[1])
        + 0.0722 * channel(color[2])
    )


def _contrast(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    la, lb = _luminance(a), _luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _evaluate_gallery_matrix(
    themes: dict[tuple[str, str], dict[str, str]],
) -> list[tuple[str, str, str, str, float, float]]:
    """返回 (主题 id, 状态, 前景, 背景, 实际对比度, 门槛)。"""
    failures: list[tuple[str, str, str, str, float, float]] = []
    for theme_id in GALLERY_THEME_IDS:
        for state in THEME_STATES:
            tokens = themes.get((theme_id, state))
            if tokens is None:
                raise AssertionError(f"缺少 {theme_id}/{state} 合并后的令牌")
            label = f"{theme_id}/{state}"
            paper = _token(tokens, "--paper", label)
            hi = _token(tokens, "--hi", label)

            surfaces: dict[str, tuple[float, float, float, float]] = {}
            for name in SURFACE_NAMES:
                color = _token(tokens, f"--{name}", label)
                if color[3] < 1:
                    surfaces[f"{name}@paper"] = _over(color, paper)
                    surfaces[f"{name}@hi"] = _over(color, hi)
                else:
                    surfaces[name] = color

            stamp = _token(tokens, "--stamp", label)
            soft = (stamp[0], stamp[1], stamp[2], 0.12)
            soft_surfaces = {
                f"seal-soft@{name}": _over(soft, color)
                for name, color in surfaces.items()
                if name.split("@")[0] in SOFT_BASES
            }

            # --ink3 只当装饰，不落在 chip 上，所以排除 chip 系。
            ink3_surfaces = {
                name: color
                for name, color in surfaces.items()
                if not name.startswith("chip")
            }

            checks: list[tuple[str, str, float, float]] = []
            for fg_key, threshold, backgrounds in (
                ("--ink", 4.5, surfaces),
                ("--ink2", 4.5, surfaces),
                ("--seal", 4.5, {**surfaces, **soft_surfaces}),
                ("--ink3", 3.0, ink3_surfaces),
            ):
                fg = _token(tokens, fg_key, label)
                for bg_name, bg_color in backgrounds.items():
                    checks.append((fg_key, bg_name, _contrast(fg, bg_color), threshold))

            checks.append(
                (
                    "--btnink",
                    "--btn",
                    _contrast(
                        _token(tokens, "--btnink", label),
                        _token(tokens, "--btn", label),
                    ),
                    4.5,
                )
            )
            checks.append(
                (
                    "--glyph",
                    "--stamp",
                    _contrast(_token(tokens, "--glyph", label), stamp),
                    4.5,
                )
            )

            for fg_key, bg_name, ratio, threshold in checks:
                if ratio < threshold:
                    failures.append(
                        (theme_id, state, fg_key, bg_name, ratio, threshold)
                    )
    return failures


def _format_matrix_failures(
    failures: list[tuple[str, str, str, str, float, float]],
) -> str:
    lines = [f"不达标 {len(failures)} 条（32 套画廊令牌矩阵，WCAG 2.x）："]
    for theme_id, state, fg, bg, ratio, threshold in failures:
        lines.append(
            f"  {theme_id:18s} {state:12s} {fg:8s} 对 {bg:30s} "
            f"实际 {ratio:5.2f} < {threshold}"
        )
    counts: dict[tuple[str, str, str], int] = {}
    for theme_id, state, fg, *_ in failures:
        key = (theme_id, state, fg)
        counts[key] = counts.get(key, 0) + 1
    if counts:
        lines.append(
            "分组："
            + "，".join(
                f"{theme_id}/{state}/{fg} {count}"
                for (theme_id, state, fg), count in sorted(counts.items())
            )
        )
    return "\n".join(lines)


def test_gallery_theme_token_matrix_contrast():
    css = _read(THEMES_CSS)
    themes = _parse_gallery_theme_matrix(css)
    assert len(themes) == 32
    failures = _evaluate_gallery_matrix(themes)
    assert not failures, _format_matrix_failures(failures)


def test_gallery_theme_token_matrix_selfcheck_detects_dark_ink2():
    css = _read(THEMES_CSS)
    themes = _parse_gallery_theme_matrix(css)
    baseline = _evaluate_gallery_matrix(themes)
    assert not baseline, _format_matrix_failures(baseline)

    selector = ':root.dark[data-theme="song-mountain"]'
    block_re = re.compile(
        r"(?m)^" + re.escape(selector) + r"[ \t]*\{(.*?)\}",
        re.S,
    )
    match = block_re.search(css)
    assert match is not None, f"找不到 {selector} 主题块"
    original_line = "--ink2: #ABA69F;"
    assert match.group(1).count(original_line) == 1, (
        f"{selector} 中应恰好有一条 {original_line}"
    )
    mutated_block = match.group(1).replace(original_line, "--ink2: #101010;", 1)
    bad_css = css[: match.start(1)] + mutated_block + css[match.end(1):]
    assert bad_css != css

    bad_themes = _parse_gallery_theme_matrix(bad_css)
    failures = _evaluate_gallery_matrix(bad_themes)
    target_failures = [
        failure
        for failure in failures
        if failure[0] == "song-mountain"
        and failure[1] == "night"
        and failure[2] == "--ink2"
    ]
    assert target_failures, (
        "把 song-mountain 深色 --ink2 调暗为 #101010 后，"
        "不达标集合应包含该主题 night 状态的 --ink2：\n"
        + _format_matrix_failures(failures)
    )


# ─────────────────── Group 3: gallery-themes.css hygiene ───────────────────

BOLD_CLASS = re.compile(r"\bfont-(?:medium|semibold|bold|extrabold|black)\b")
ARBITRARY_WEIGHT = re.compile(r"\bfont-\[\d+\]")
FONT_WEIGHT_JS = re.compile(r"\bfontWeight\s*[:=]\s*([^,;}\n]+)")
FONT_WEIGHT_CSS = re.compile(r"\bfont-weight\s*:\s*([^;}\n]+)", re.I)
BOLD_TAG = re.compile(r"</?(?:b|strong)(?=\s|/?>)")

LEGACY_NAME = (
    r"(?:amber-ink|rec-soft|rec|dim|glass-border|glass-strong|glass-hi|"
    r"shadow|sidebar[\w-]*)"
)
LEGACY_RX = re.compile(
    r"var\(\s*--" + LEGACY_NAME + r"\s*[,)]|(?:^|[;{\s])--" + LEGACY_NAME + r"\s*:",
    re.M,
)


def _is_heavy_weight(raw_value: str) -> bool:
    value = raw_value.strip().strip("\"'`")
    if value.lower() in {"bold", "bolder"}:
        return True
    number = re.match(r"^(\d+)", value)
    return bool(number) and int(number.group(1)) >= 500


def _check_zero_bold(source: str, label: str) -> None:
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


def _normalize_selector(selector: str) -> str:
    selector = re.sub(r"\s+", " ", selector.strip())
    selector = re.sub(r"\s*([\[\]=])\s*", r"\1", selector)
    return selector


def _parse_declarations(body: str) -> dict[str, str]:
    declarations: dict[str, str] = {}
    for part in body.split(";"):
        if ":" not in part:
            continue
        prop, value = part.split(":", 1)
        prop = prop.strip().lower()
        value = re.sub(r"\s+", " ", value.strip()).lower()
        declarations[prop] = value
    return declarations


def _css_rules(css_text: str) -> list[tuple[list[str], dict[str, str]]]:
    css = _strip_css_comments(css_text)
    rules = []
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css, re.S):
        prelude = match.group(1)
        selectors = [
            normalized
            for normalized in (_normalize_selector(part) for part in prelude.split(","))
            if normalized
        ]
        rules.append((selectors, _parse_declarations(match.group(2))))
    return rules


def _selector_has_display(
    rules: list[tuple[list[str], dict[str, str]]],
    selector: str,
    expected: str,
) -> bool:
    target = _normalize_selector(selector)
    for selectors, declarations in rules:
        if target not in selectors:
            continue
        display = declarations.get("display", "")
        display = re.sub(r"\s*!important\s*$", "", display).strip().lower()
        if display == expected:
            return True
    return False


def _check_gallery_css_hygiene(css_text: str) -> None:
    stripped = _strip_css_comments(css_text)
    problems: list[str] = []

    def record(pattern: re.Pattern[str], description: str) -> None:
        for match in pattern.finditer(stripped):
            line = stripped.count("\n", 0, match.start()) + 1
            problems.append(
                f"{description}（第 {line} 行）：{match.group(0).strip()!r}"
            )

    record(
        re.compile(r"(?<![\w-])(?:font-size|font)\s*:", re.I),
        "禁止声明 font-size / font",
    )
    record(
        re.compile(r"var\(\s*--stamp\s*[,)]", re.I),
        "禁止引用 var(--stamp)（允许 --stamp: 定义）",
    )
    record(
        re.compile(r"container-type\s*:", re.I),
        "禁止声明 container-type",
    )
    record(
        re.compile(r"@container\b", re.I),
        "禁止使用 @container 查询",
    )
    record(
        LEGACY_RX,
        "禁止遗留变量名（使用或定义）",
    )

    try:
        _check_zero_bold(stripped, "gallery-themes.css")
    except AssertionError as exc:
        problems.append(str(exc))

    for line_no, line in enumerate(css_text.splitlines(), 1):
        if len(line) > 160:
            problems.append(
                f"第 {line_no} 行超过 160 字符（{len(line)}）：{line[:50]!r}…"
            )

    rules = _css_rules(css_text)
    required_hidden = (
        (".gallery-backdrop", "默认隐藏画廊背景"),
        (".gallery-reading-veil", "默认隐藏阅读遮罩"),
        (":root[data-theme] .ink-landscape", "画廊主题下隐藏水墨背景"),
        (
            ":root[data-theme][data-solid] .gallery-backdrop",
            "素瓷下隐藏画廊背景",
        ),
        (
            ":root[data-theme][data-solid] .gallery-reading-veil",
            "素瓷下隐藏阅读遮罩",
        ),
    )
    for selector, reason in required_hidden:
        if not _selector_has_display(rules, selector, "none"):
            problems.append(f"缺少 display:none 规则（{reason}）：{selector}")

    assert not problems, "gallery-themes.css 卫生门禁未通过：\n" + "\n".join(
        f"  - {problem}" for problem in problems
    )


def test_gallery_themes_css_hygiene():
    _check_gallery_css_hygiene(_read(THEMES_CSS))


def test_gallery_themes_css_hygiene_selfchecks_reject_bad_copies():
    css = _read(THEMES_CSS)
    _check_gallery_css_hygiene(css)

    injected = css + '\n.bad {\n  container-type: inline-size;\n}\n'
    assert injected != css
    with pytest.raises(AssertionError) as excinfo:
        _check_gallery_css_hygiene(injected)
    assert "container-type" in str(excinfo.value)

    removed = re.sub(
        r":root\[data-theme\]\[data-solid\][^{}]*\{[^{}]*\}",
        "",
        css,
        count=1,
    )
    assert removed != css, "无法删除素瓷隐藏规则，坏副本未改变文本"
    assert ":root[data-theme][data-solid]" not in removed
    with pytest.raises(AssertionError) as excinfo:
        _check_gallery_css_hygiene(removed)
    assert (
        "gallery-backdrop" in str(excinfo.value)
        or "gallery-reading-veil" in str(excinfo.value)
    )


# ───────────────────── Group 4: registry & integration ─────────────────────

def _function_block(source: str, marker: str) -> str:
    start = source.index(marker)
    opening = source.index("{", start)
    depth = 0
    for index in range(opening, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[start : index + 1]
    raise AssertionError(f"Unclosed block after {marker!r}")


def test_themes_registry_static_contract():
    source = _read(THEMES_TS)
    for marker in (
        'export const THEME_STORAGE_KEY = "chloe-theme";',
        "export type ThemeId",
        "export const THEMES",
        "export function parseThemeId",
        "export function getThemeDefinition",
        "export const GALLERY_THEME_IDS",
    ):
        assert marker in source, f"themes.ts 缺少导出契约：{marker!r}"

    type_match = re.search(r"export type ThemeId\s*=\s*(.*?);", source, re.S)
    assert type_match is not None, "无法解析 ThemeId 联合类型"
    union_ids = re.findall(r'"([^"]+)"', type_match.group(1))
    assert union_ids == list(ALL_THEME_IDS), f"ThemeId 顺序不符：{union_ids}"

    definition_ids = re.findall(r'(?m)^[ \t]*id\s*:\s*"([^"]+)"', source)
    assert definition_ids == list(ALL_THEME_IDS), (
        f"THEMES 定义顺序不符：{definition_ids}"
    )

    for theme_id in GALLERY_THEME_IDS:
        for mode in ("light", "dark"):
            preview = f"/themes/{theme_id}-{mode}.webp"
            assert preview in source, f"themes.ts 缺少预览路径 {preview}"

    gallery_match = re.search(
        r"export const GALLERY_THEME_IDS[^=]*=\s*\[(.*?)\];",
        source,
        re.S,
    )
    assert gallery_match is not None, "无法解析 GALLERY_THEME_IDS 数组"
    gallery_ids = re.findall(r'"([^"]+)"', gallery_match.group(1))
    assert gallery_ids == list(GALLERY_THEME_IDS)


THEMES_RUNNER = r"""
const fs = require('fs');
const ts = require('typescript');
const source = fs.readFileSync('lib/themes.ts', 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: {
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS,
  },
}).outputText;
const moduleShim = {exports: {}};
new Function('require', 'module', 'exports', compiled)(
  require, moduleShim, moduleShim.exports
);
const m = moduleShim.exports;
const themes = Array.from(m.THEMES);
const galleryIds = Array.from(m.GALLERY_THEME_IDS);
const payload = {
  storageKey: m.THEME_STORAGE_KEY,
  themeCount: themes.length,
  themeIds: themes.map(theme => theme.id),
  themes,
  parseBogus: m.parseThemeId('bogus'),
  parseNull: m.parseThemeId(null),
  parseUndefined: m.parseThemeId(undefined),
  parseDefault: m.parseThemeId('default'),
  galleryIds,
  galleryRoundtrip: galleryIds.map(id => m.parseThemeId(id)),
  unknownTheme: m.getThemeDefinition('bogus'),
  defaultTheme: m.getThemeDefinition('default'),
  galleryDefinitions: galleryIds.map(id => m.getThemeDefinition(id)),
  defaultExpected: themes[0],
};
process.stdout.write(JSON.stringify(payload));
"""


def test_themes_registry_runtime_behavior():
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    if not (FRONTEND / "node_modules" / "typescript" / "lib" / "typescript.js").is_file():
        pytest.skip("frontend typescript dependency is unavailable")

    result = subprocess.run(
        ["node", "-e", THEMES_RUNNER],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, (
        "themes.ts Node 运行时测试失败：\n" + result.stderr
    )
    data = json.loads(result.stdout)

    assert data["storageKey"] == "chloe-theme"
    assert data["themeCount"] == 9
    assert data["themeIds"] == list(ALL_THEME_IDS)
    assert data["themes"][0]["id"] == "default"
    assert data["themes"][0]["lightPreview"] is None
    assert data["themes"][0]["darkPreview"] is None

    assert data["parseBogus"] == "default"
    assert data["parseNull"] == "default"
    assert data["parseUndefined"] == "default"
    assert data["parseDefault"] == "default"

    assert data["galleryIds"] == list(GALLERY_THEME_IDS)
    assert data["galleryRoundtrip"] == list(GALLERY_THEME_IDS)
    assert data["unknownTheme"] == data["defaultExpected"]
    assert data["defaultTheme"] == data["defaultExpected"]

    for theme_id, got, expected in zip(
        GALLERY_THEME_IDS,
        data["galleryDefinitions"],
        data["themes"][1:],
    ):
        assert got == expected, f"getThemeDefinition({theme_id!r}) 返回对象不符"
        assert got["id"] == theme_id
        assert got["lightPreview"] == f"/themes/{theme_id}-light.webp"
        assert got["darkPreview"] == f"/themes/{theme_id}-dark.webp"


LAYOUT_THEME_COLORS = {
    "song-mountain": ("#F5F2EC", "#121110"),
    "kyoto-moss": ("#F2F5F4", "#101518"),
    "tokyo-rain": ("#F2F5F9", "#0E131B"),
    "kanagawa": ("#F2ECBC", "#1F1F28"),
    "aman-light": ("#F4F3F0", "#111112"),
    "bordeaux-midnight": ("#F7F3F2", "#141013"),
    "iceland-sand": ("#F1F5F8", "#0E1216"),
    "mojave-dusk": ("#F7F1E8", "#15110E"),
}


def test_layout_gallery_theme_integration():
    source = _read(LAYOUT)

    globals_import = 'import "./globals.css";'
    gallery_import = 'import "./gallery-themes.css";'
    assert globals_import in source, "layout.tsx 缺少 globals.css 导入"
    assert gallery_import in source, "layout.tsx 缺少 gallery-themes.css 导入"
    globals_at = source.index(globals_import)
    gallery_at = source.index(gallery_import)
    assert globals_at < gallery_at, "gallery-themes.css 必须在 globals.css 之后导入"
    assert source[globals_at + len(globals_import) : gallery_at].strip() == "", (
        "gallery-themes.css 导入必须紧跟 globals.css"
    )

    colors_match = re.search(r"var\s+THEME_COLORS\s*=\s*\{(.*?)\};", source, re.S)
    assert colors_match is not None, "layout.tsx 缺少 THEME_COLORS 映射"
    color_body = colors_match.group(1)
    entries = re.findall(
        r"""['"]([a-z0-9-]+)['"]\s*:\s*\{\s*light\s*:\s*['"]([^'"]+)['"]\s*,"""
        r"""\s*dark\s*:\s*['"]([^'"]+)['"]\s*\}""",
        color_body,
    )
    assert [entry[0] for entry in entries] == list(GALLERY_THEME_IDS), (
        f"THEME_COLORS 键或顺序不符：{[entry[0] for entry in entries]}"
    )
    for theme_id, light, dark in entries:
        assert (light, dark) == LAYOUT_THEME_COLORS[theme_id], (
            f"THEME_COLORS[{theme_id!r}] = {(light, dark)}，"
            f"期望 {LAYOUT_THEME_COLORS[theme_id]}"
        )
    assert color_body.count("light:") == 8

    assert "chloe-theme" in source, "layout.tsx 缺少 chloe-theme 存储键"
    assert "data-theme" in source, "layout.tsx 缺少 data-theme 属性同步"

    filters = re.findall(r"attributeFilter\s*:\s*\[([^\]]*)\]", source, re.S)
    assert filters, "layout.tsx 缺少 MutationObserver attributeFilter"
    assert any(
        re.search(r"['\"]data-theme['\"]", filter_body) for filter_body in filters
    ), "MutationObserver attributeFilter 必须包含 data-theme"
    assert "MutationObserver" in source

    storage_start = re.search(r"addEventListener\(\s*['\"]storage['\"]", source)
    assert storage_start is not None, "layout.tsx 缺少 storage 监听"
    storage_window = source[storage_start.start() : storage_start.start() + 500]
    assert "chloe-theme" in storage_window, "storage 监听必须处理 chloe-theme"

    assert (
        re.search(
            r"var\s+colorHex\s*=\s*pair\s*\?\s*\(\s*dark\s*\?\s*pair\.dark\s*:\s*"
            r"pair\.light\s*\)\s*:\s*\(\s*dark\s*\?\s*['\"]#161412['\"]\s*:\s*"
            r"['\"]#E8EEEA['\"]\s*\)",
            source,
        )
        is not None
    ), "theme-color 同步必须使用 THEME_COLORS 映射与默认 #161412/#E8EEEA"
    assert re.search(r"meta\[name=['\"]theme-color['\"]\]", source)
    assert re.search(r"meta\.content\s*=\s*colorHex", source)

    body_start = source.index("<body")
    body_end = source.index("</body>", body_start)
    body = source[body_start:body_end]
    assert body.count("<LensDefs") == 1
    assert body.count("<ConfirmProvider") == 1
    assert body.count("<PwaRegister") == 1
    assert (
        body.index("<LensDefs")
        < body.index("<ConfirmProvider")
        < body.index("<PwaRegister")
    ), "body 内顺序必须保持 LensDefs -> ConfirmProvider -> PwaRegister"
    confirm_start = body.index("<ConfirmProvider")
    confirm_end = body.index("</ConfirmProvider>", confirm_start)
    assert "{children}" in body[confirm_start:confirm_end]

    assert "window.parent === window" in source
    assert (
        re.search(
            r"URLSearchParams\(window\.location\.search\)\.get\(\s*['\"]embed['\"]"
            r"\s*\)\s*!==\s*['\"]1['\"]",
            source,
        )
        is not None
    ), "embed=1 壳脚本缺失"
    assert "data-shell" in source and "syncShell" in source


def test_use_theme_gallery_integration():
    source = _read(USE_THEME)

    import_match = re.search(
        r"import\s*\{([^}]*)\}\s*from\s*['\"]@/lib/themes['\"]",
        source,
        re.S,
    )
    assert import_match is not None, "useTheme.ts 必须从 @/lib/themes 导入"
    imported = import_match.group(1)
    assert re.search(r"\bTHEME_STORAGE_KEY\b", imported)
    assert re.search(r"\bparseThemeId\b", imported)
    assert re.search(r"\btype\s+ThemeId\b", imported)

    snapshot = _function_block(source, "function snapshot(")
    template_match = re.search(r"return\s*`([^`]*)`", snapshot, re.S)
    assert template_match is not None, "snapshot 必须返回模板字符串"
    assert template_match.group(1).rstrip().endswith(
        "${parseThemeId(root.dataset.theme)}"
    ), "snapshot 末尾必须读取 parseThemeId(root.dataset.theme)"

    assert '"system|false|false|false|false|default"' in source, (
        "SSR fallback 必须精确为 system|false|false|false|false|default"
    )

    filters = re.findall(r"attributeFilter\s*:\s*\[([^\]]*)\]", source, re.S)
    assert filters, "useTheme.ts 缺少 MutationObserver attributeFilter"
    assert any(
        re.search(r"['\"]data-theme['\"]", filter_body) for filter_body in filters
    ), "useTheme.ts attributeFilter 必须包含 data-theme"

    assert "export function useTheme" in source
    use_theme_block = _function_block(source, "export function useTheme")
    return_match = re.search(r"return\s*\{([^{}]*)\}", use_theme_block, re.S)
    assert return_match is not None, "useTheme 必须返回状态对象"
    returned = return_match.group(1)
    assert re.search(r"\btheme\s*:", returned), "useTheme 返回值必须包含 theme"
    assert re.search(r"\bsetTheme\b", returned), "useTheme 返回值必须包含 setTheme"
    assert re.search(
        r"persist\(\s*THEME_STORAGE_KEY\s*,\s*parseThemeId\(\s*next\s*\)\s*\)",
        use_theme_block,
    ), "setTheme 必须通过 persist(THEME_STORAGE_KEY, parseThemeId(next)) 持久化"

    assert (
        re.search(
            r"try\s*\{[^{}]*window\.top[^{}]*dispatchEvent\s*\(\s*new\s+Event"
            r"\(\s*['\"]chloe-theme-change['\"]\s*\)\s*\)[^{}]*\}\s*catch\b",
            source,
            re.S,
        )
        is not None
    ), "必须 try/catch 向 window.top 派发 chloe-theme-change"

    persist_block = _function_block(source, "function persist(")
    assert re.search(r"parseThemeId\(\s*value\s*\)", persist_block)
    assert (
        re.search(
            r"if\s*\(\s*valid\s*===\s*['\"]default['\"]\s*\)\s*"
            r"delete\s+root\.dataset\.theme",
            persist_block,
        )
        is not None
    ), "主题为 default 时必须 delete root.dataset.theme"


INK_VARIANT_MARKERS = {
    "chat": (
        "yqd-wet-near",
        "yqd-mk-main",
        "yqd-wet-far",
        "yqd-paper-noise",
    ),
    "mobile": (
        "yqm-wet-near",
        "yqm-wet-foot",
        "yqm-grain",
    ),
    "page": (
        "yqa-wet-near",
        "yqa-wet-isle",
        "yqa-grain",
    ),
    "login": (
        "yql-grain",
        "mistA",
        "mistB",
        "hillFar",
        "hillMid",
        "hillNear",
    ),
    "world": (
        "yqw-wet-near",
        "yqw-wet-far",
        "yqw-grain",
    ),
}

INK_EXPECTED_VIEWBOXES = {
    "chat": ["0 0 1440 900", "0 0 1440 900"],
    "mobile": ["0 0 390 300", "0 0 390 340"],
    "page": ["0 0 2600 900", "0 0 1440 900"],
    "login": ["0 0 1440 900"],
    "world": ["0 0 1440 900"],
}


def test_ink_landscape_gallery_integration():
    source = _read(INK)
    assert "export default function InkLandscape" in source
    func = source[source.index("export default function InkLandscape") :]

    assert "-720px" not in source, "chat 水墨背景不得回退到 margin-left: -720px"
    assert "gallery-backdrop gallery-backdrop-chat" in func, (
        "InkLandscape 函数缺少 gallery-backdrop-chat 组合类"
    )
    assert func.count("gallery-backdrop-chat") == 2, (
        "gallery-backdrop-chat 应在 chat 分支与条件表达式各出现一次"
    )
    assert func.count("gallery-backdrop-hero") == 1, (
        "gallery-backdrop-hero 应在非 chat/chat-mobile 分支出现"
    )

    chat_start = func.index('if (variant === "chat")')
    chat_end = func.index("</>;", chat_start)
    chat_branch = func[chat_start:chat_end]
    assert "gallery-backdrop gallery-backdrop-chat" in chat_branch
    assert "gallery-backdrop-hero" not in chat_branch, "chat 分支不能使用 hero 类"

    assert (
        re.search(
            r"gallery-backdrop\s+\$\{\s*variant\s*===\s*['\"]chat-mobile['\"]\s*\?"
            r"\s*['\"]gallery-backdrop-chat['\"]\s*:\s*"
            r"['\"]gallery-backdrop-hero['\"]\s*\}",
            func,
        )
        is not None
    ), "chat-mobile 必须用 chat 类，其余 variant 必须用 hero 类"
    assert 'art[variant === "chat-mobile" ? "mobile" : variant]' in func

    variants: dict[str, str] = {}
    for key in INK_VARIANT_MARKERS:
        marker = f'"{key}": `'
        assert marker in source, f"InkLandscape art 缺少 variant {key}"
        start = source.index(marker) + len(marker)
        end = source.index("`", start)
        variants[key] = source[start:end]

    for key, text in variants.items():
        assert "<svg" in text and "</svg>" in text, f"{key} 水墨层 SVG 缺失"
        assert "var(--mist)" in text and "var(--weave)" in text, (
            f"{key} 水墨层缺少 --mist / --weave 变量"
        )
        for snippet in INK_VARIANT_MARKERS[key]:
            assert snippet in text, f"{key} 水墨层缺少既有标识 {snippet!r}"

        svgs = re.findall(r"<svg\b[^>]*>", text)
        assert svgs, f"{key} has no svg"
        main_svgs = [tag for tag in svgs if "mix-blend-mode: overlay" not in tag]
        viewboxes = [
            match.group(1)
            for match in (re.search(r'viewBox="([^"]+)"', tag) for tag in main_svgs)
            if match
        ]
        assert viewboxes == INK_EXPECTED_VIEWBOXES[key], (
            f"{key} main svg viewBox 改变：{viewboxes}"
        )
        for tag in svgs:
            assert "preserveAspectRatio=" in tag, (
                f"{key} svg 缺少 preserveAspectRatio：{tag}"
            )


def _div_element_end(source: str, start: int) -> int:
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


def test_page_gallery_reading_veil_contract():
    raw = PAGE.read_bytes()
    assert raw[:3] == BOM, "page.tsx 必须以 UTF-8 BOM（EF BB BF）开头"
    source = raw.decode("utf-8-sig")

    assert source.count("data-chat-panel") == 1, (
        "page.tsx 应只有一个 data-chat-panel"
    )
    panel_marker = source.index("data-chat-panel")
    panel_start = source.rfind("<div", 0, panel_marker)
    assert panel_start != -1 and source.startswith("<div", panel_start), (
        "未找到 data-chat-panel 对应的 <div> 开标签"
    )
    panel_end = _div_element_end(source, panel_start)

    assert source.count("gallery-reading-veil") == 1, (
        "gallery-reading-veil 在 page.tsx 中应恰好出现一次"
    )
    veil_at = source.index("gallery-reading-veil")
    tag_start = source.rfind("<", 0, veil_at)
    tag_end = source.index(">", veil_at)
    veil_tag = source[tag_start : tag_end + 1]
    assert veil_tag.startswith("<span"), (
        f"gallery-reading-veil 必须是 span 元素，实际标签 {veil_tag!r}"
    )
    assert not veil_tag.startswith("<div"), (
        "gallery-reading-veil 不得使用 div 标签"
    )
    assert re.search(r'\baria-hidden="true"', veil_tag), (
        f"gallery-reading-veil 缺少 aria-hidden=\"true\"：{veil_tag!r}"
    )
    assert re.search(r'\bclassName="gallery-reading-veil"', veil_tag), (
        f"gallery-reading-veil className 不符：{veil_tag!r}"
    )
    assert veil_tag.rstrip().endswith("/>"), (
        f"gallery-reading-veil 应为自闭合 span：{veil_tag!r}"
    )

    assert panel_start < veil_at < panel_end, (
        "gallery-reading-veil 必须在 data-chat-panel 的 <div> 元素内部"
    )
    message_match = re.search(
        r'<div\b[^>]*\bclassName="chat-message-layer(?:\s|")',
        source,
    )
    assert message_match is not None, "page.tsx 缺少 chat-message-layer <div>"
    message_at = message_match.start()
    assert veil_at < message_at, (
        "gallery-reading-veil 必须位于 chat-message-layer 之前"
    )
    assert panel_start < message_at < panel_end, (
        "chat-message-layer 必须位于 data-chat-panel 元素内部"
    )

    assert re.search(r"container-type\s*:", source, re.I) is None, (
        "page.tsx 不得包含 container-type"
    )
    assert re.search(r"@container\b", source, re.I) is None, (
        "page.tsx 不得包含 @container"
    )
    _check_zero_bold(source, "page.tsx")


def test_settings_gallery_theme_contract():
    source = _read(SETTINGS)
    _check_zero_bold(source, "settings/page.tsx")

    assert "主题画境" in source
    assert 'aria-label="主题画境"' in source
    assert 'role="radiogroup"' in source
    assert "setTheme(" in source
    assert "THEMES.map(" in source, "主题画境选项必须通过 THEMES 映射生成 9 个主题"
    assert re.search(
        r"import\s*\{[^}]*\bTHEMES\b[^}]*\}\s*from\s*['\"]@/lib/themes['\"]",
        source,
        re.S,
    ), "settings 页必须从 @/lib/themes 引入 THEMES"
    assert re.search(
        r"<img\b[^>]*\bloading=\"lazy\"",
        source,
        re.S,
    ), "主题预览 img 必须保留 loading=\"lazy\""
    for field in (
        "item.id",
        "item.label",
        "item.lightPreview",
        "item.darkPreview",
        "item.lightPaper",
        "item.darkPaper",
        "item.lightAccent",
        "item.darkAccent",
    ):
        assert field in source, f"主题预览映射缺少 {field!r}"

    assert "白天是汝窑的天青" in source, "缺少默认外观动态文案"
    assert "当前画境" in source and "activeTheme.label" in source, (
        "缺少画廊主题动态文案"
    )
    assert "activeTheme.subtitle" in source
    assert "选择会记在这台设备上" in source
    assert "点选即刻切换配色与背景" in source, "缺少主题画境说明文字"
    assert "隐藏壁纸" in source and "素瓷" in source

    theme_group_at = source.index('aria-label="主题画境"')
    theme_group_head = source[theme_group_at : theme_group_at + 1200]
    for key in ("onKeyDown", "ArrowRight", "ArrowLeft", "Home", "End", "setTheme"):
        assert key in theme_group_head, (
            f"主题画境 radiogroup 键盘导航缺少 {key!r}"
        )

    h1_match = re.search(r"<h1\b[^>]*>设置</h1>", source)
    assert h1_match is not None, "缺少设置页主 h1"
    h1_tag = h1_match.group(0)
    assert "embedded" in h1_tag, "设置页 h1 必须按 embedded 条件隐藏"
    assert "sr-only" in h1_tag
    conditional = re.search(
        r"\$\{\s*embedded\s*\?\s*\"([^\"]*)\"\s*:\s*\"([^\"]*)\"\s*\}",
        h1_tag,
    )
    assert conditional is not None, "设置页 h1 需要 embedded 条件 className"
    assert "sr-only" in conditional.group(1), "embedded 分支必须含 sr-only"
    assert "sr-only" not in conditional.group(2), "非 embedded 分支不得含 sr-only"

    assert "ChatModelSection" in source
    assert "LocalWatchSection" in source
    assert "key={`chat-model:${username}`}" in source
    assert "key={`local-watch:${username}`}" in source
    chat_keys = re.findall(r"<ChatModelSection\b[^>]*\bkey=\{`([^`]*)`\}", source)
    watch_keys = re.findall(r"<LocalWatchSection\b[^>]*\bkey=\{`([^`]*)`\}", source)
    assert chat_keys == ["chat-model:${username}"]
    assert watch_keys == ["local-watch:${username}"]
    assert chat_keys != watch_keys
    assert re.findall(r"\bkey=\{username\}", source) == []


def test_settings_zero_bold_scanner_selfcheck_rejects_font_medium_mutation():
    source = _read(SETTINGS)
    _check_zero_bold(source, "settings/page.tsx")
    bad = source + '\n<span className="font-medium">bad</span>\n'
    assert bad != source
    with pytest.raises(AssertionError):
        _check_zero_bold(bad, "settings/page.tsx (bad copy)")


def _check_proxy_gallery_theme_assets(source: str) -> None:
    assert 'const PUBLIC_PATHS = ["/login"];' in source, (
        "proxy.ts 的 PUBLIC_PATHS 必须精确保持为 [\"/login\"]，不得扩大鉴权放行面"
    )
    matcher_match = re.search(r"\bmatcher\s*:\s*\[(.*?)\]", source, re.S)
    assert matcher_match is not None, "proxy.ts 缺少 config.matcher"
    matcher = matcher_match.group(1)
    assert re.search(
        r"/\(\(\?!.*?\|textures\|themes/\|.*?\)\.\*\)",
        matcher,
    ), (
        "config.matcher 负向前瞻排除段必须包含带末尾斜杠的 |textures|themes/|，"
        "仅放行 /themes/ 静态壁纸目录"
    )


def test_proxy_allows_gallery_theme_assets_without_weakening_auth():
    _check_proxy_gallery_theme_assets(_read(PROXY))


def test_proxy_gallery_theme_asset_selfcheck_rejects_bad_copies():
    source = _read(PROXY)
    _check_proxy_gallery_theme_assets(source)

    removed_themes = source.replace("themes/", "", 1)
    assert removed_themes != source
    assert "|textures|themes/|" not in removed_themes
    with pytest.raises(AssertionError):
        _check_proxy_gallery_theme_assets(removed_themes)

    expanded_public = source.replace(
        'const PUBLIC_PATHS = ["/login"];',
        'const PUBLIC_PATHS = ["/login", "/themes"];',
        1,
    )
    assert expanded_public != source
    with pytest.raises(AssertionError):
        _check_proxy_gallery_theme_assets(expanded_public)
