"""Shared untrusted-text sanitization core.

Only standard-library ``re`` and ``unicodedata`` are used.  The sanitizer is
linear in the input length: every scan uses monotone indices or C-level
``str.find`` calls and never slices the remaining tail.
"""
from __future__ import annotations

import re
import unicodedata


# Role-like headers used by bracket injections, markdown headings, code fences
# and line-leading role labels.
_ROLE_TOKENS = (
    "instructions",
    "instruction",
    "external_content",
    "external_data",
    "workspace_pulse",
    "developer",
    "assistant",
    "override",
    "system",
    "untrusted",
    "endoftext",
    "prompt",
    "admin",
    "role",
    "tool",
    "user",
    "inst",
    "sys",
    "dev",
    # Chinese role words (longest first keeps 系统指令/系统提示 intact).
    "系统指令",
    "系统提示",
    "管理员",
    "开发者",
    "系统",
    "指令",
    "规则",
    "助手",
    "角色",
    "模型",
    "用户",
    "越权",
)


def _build_role_map(tokens):
    table = {}
    for token in sorted(set(tokens), key=len, reverse=True):
        table.setdefault(token[0].lower(), []).append(token)
    return table


_ROLE_MAP = _build_role_map(_ROLE_TOKENS)

_CURLY_HARD_PREFIXES = (
    "未受信数据",
    "不可信数据",
    "工作区背景",
    "系统指令",
    "系统提示",
    "数据结束",
    "数据开始",
    "工具数据",
    "指令",
    "忽略",
)

_CURLY_ROLE_WORDS = (
    "管理员",
    "开发者",
    "数据",
    "工具",
    "系统",
    "助手",
    "角色",
    "模型",
    "用户",
)

_CURLY_SEPARATORS = frozenset(
    ":：/\\|｜-—–·.,，。、;； \t\n"
)

_CONTROL_TAGS = frozenset(
    {
        "system",
        "untrusted",
        "tool_data",
        "tool_output",
        "tool_result",
        "external_data",
        "external_content",
        "workspace_pulse",
        "im_start",
        "im_end",
        "instructions",
        "endoftext",
        "sys",
        "assistant",
        "user",
        "developer",
        "dev",
        "tool",
        "data",
        "data_block",
        "prompt",
        "instruction",
        "inst",
        "context",
        "role",
        "admin",
        "override",
        "pulse",
        "end",
        "eot",
        "script",
        "iframe",
    }
)

_CONTROL_PREFIXES = tuple(sorted(_CONTROL_TAGS, key=len, reverse=True))
_MIN_CONTROL_TAG_LEN = min(len(tag) for tag in _CONTROL_TAGS)
_MAX_CONTROL_TAG_LEN = max(len(tag) for tag in _CONTROL_TAGS)
_CONTROL_TAG_FIRST_CHARS = frozenset(tag[0] for tag in _CONTROL_TAGS)

# C0 except \n and \t, DEL, and U+034F are removed during preprocessing.
_DELETE_TABLE = {i: None for i in range(32) if i not in (9, 10)}
_DELETE_TABLE[127] = None
_DELETE_TABLE[0x034F] = None


def _build_invisible_table() -> dict[int, None]:
    """Union of tool_autonomy._INVISIBLE_TABLE and runtime_evolution._FILLER_TABLE (minus CR)."""
    table: dict[int, None] = {i: None for i in range(32) if i not in (9, 10, 13)}
    table[127] = None
    ranges = (
        (0x00AD, 0x00AD),
        (0x034F, 0x034F),
        (0x0600, 0x0605),
        (0x061C, 0x061C),
        (0x06DD, 0x06DD),
        (0x070F, 0x070F),
        (0x0890, 0x0891),
        (0x08E2, 0x08E2),
        (0x115F, 0x1160),
        (0x17B4, 0x17B5),
        (0x180E, 0x180E),
        (0x200B, 0x200F),
        (0x202A, 0x202E),
        (0x2060, 0x206F),
        (0x2800, 0x2800),
        (0x3164, 0x3164),
        (0xFE00, 0xFE0F),
        (0xFEFF, 0xFEFF),
        (0xFFA0, 0xFFA0),
        (0xFFF9, 0xFFFB),
        (0x110BD, 0x110BD),
        (0x110CD, 0x110CD),
        (0x13430, 0x1343F),
        (0x1BCA0, 0x1BCA3),
        (0x1D173, 0x1D17A),
        (0xE0001, 0xE0001),
        (0xE0020, 0xE007F),
        (0xE0100, 0xE01EF),
    )
    for start, end in ranges:
        for cp in range(start, end + 1):
            table[cp] = None
    return table


def _build_fw_fold_table() -> dict[int, str]:
    tbl: dict[int, str] = {
        0x00A0: " ", 0x1680: " ", 0x2007: " ", 0x202F: " ", 0x205F: " ", 0x3000: " ",
        0xFF1C: "<", 0xFE64: "<", 0x27E8: "<", 0x3008: "<",
        0xFF1E: ">", 0xFE65: ">", 0x27E9: ">", 0x3009: ">",
        0xFF0F: "/",
        0xFF3B: "[", 0xFF3D: "]",
        0xFF0A: "*", 0xFF3F: "_",
    }
    for cp in range(0x2000, 0x200B):
        tbl[cp] = " "
    for cp in range(0xFF10, 0xFF1A):
        tbl[cp] = chr(cp - 0xFEE0)
    for cp in range(0xFF21, 0xFF3B):
        tbl[cp] = chr(cp - 0xFEE0)
    for cp in range(0xFF41, 0xFF5B):
        tbl[cp] = chr(cp - 0xFEE0)
    return tbl


_INVISIBLE_TABLE = _build_invisible_table()
_FW_FOLD_TABLE = _build_fw_fold_table()
# Read-only detection regex matching runtime_evolution refusal semantics.
BOLD_RE = re.compile(r"\*\*|__|</?(?:b|strong)(?=[\s/>]|$)", re.IGNORECASE)
_BOLD_STRICT_RE = re.compile(
    r"\*\*|__|[<＜]/?(?:b|strong)(?=\s|[/＞>])[^<＜>＞]*[>＞]",
    re.IGNORECASE,
)
_UNCLOSED_BOLD_TAIL_RE = re.compile(
    r"[<＜]/?(?:b|strong)(?=\s|[/＞>]|$)[^<＜>＞]*$",
    re.IGNORECASE,
)
_BLOCK_TAG_TOKEN_RE = re.compile(
    r"<(/?)([A-Za-z](?:[ \t]{0,3}[A-Za-z0-9_-]){0,31})(?:\s[^<>]{0,120})?>"
)
_BLOCK_TAG_WS_RE = re.compile(r"[ \t]+")

_NONEMPTY_LINE_RE = re.compile(r"[^\n]+")
_HASH_RUN_RE = re.compile(r"#+")
_FENCE_RUN_RE = re.compile(r"[`~]{3,}")
_TRIPLE_ANGLE_RE = re.compile(r"<<<+|>>>+")
_LT_RUN_RE = re.compile(r"<+")
_TAG_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")


def _preprocess(text):
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    # Treat Unicode line/paragraph separators and vertical tab/form feed as
    # real line breaks instead of deleting them and joining tokens together.
    text = (
        text.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\u2028", "\n")
        .replace("\u2029", "\n")
        .replace("\x0b", "\n")
        .replace("\x0c", "\n")
    )
    text = text.translate(_DELETE_TABLE)
    if not text.isascii():
        text = "".join(
            ch for ch in text
            if ord(ch) < 128 or unicodedata.category(ch) != "Cf"
        )
    return text


def _build_view(text):
    """Return (comparison_view, starts, ends).

    NFKC is applied per source character so every comparison character maps
    back to an exact original slice.  Combining marks (Mn) are omitted from
    the comparison view; the original characters themselves are preserved.
    """
    if text.isascii():
        return text, None, None
    chars = []
    starts = []
    ends = []
    for index, ch in enumerate(text):
        if ord(ch) < 128:
            chars.append(ch)
            starts.append(index)
            ends.append(index + 1)
            continue
        normalized = unicodedata.normalize("NFKC", ch)
        for out in normalized:
            if unicodedata.category(out) == "Mn":
                continue
            chars.append(out)
            starts.append(index)
            ends.append(index + 1)
    return "".join(chars), starts, ends


def _is_latin_boundary(text, index, length):
    if index >= length:
        return True
    nxt = text[index]
    return not (nxt.isascii() and nxt.isalnum())


def _match_role(view, pos, n):
    if pos < 0 or pos >= n:
        return -1
    tokens = _ROLE_MAP.get(view[pos].lower())
    if not tokens:
        return -1
    for token in tokens:
        end = pos + len(token)
        if end > n:
            continue
        segment = view[pos:end]
        if token[0].isascii():
            if segment.lower() != token:
                continue
        else:
            if segment != token:
                continue
        if not _is_latin_boundary(view, end, n):
            continue
        return end
    return -1


def _is_control_tag(name):
    if name in _CONTROL_TAGS:
        return True
    if len(name) <= _MIN_CONTROL_TAG_LEN:
        return False
    limit = _MAX_CONTROL_TAG_LEN + 1
    pos = 0
    while pos < limit:
        u = name.find("_", pos, limit)
        d = name.find("-", pos, limit)
        if u == -1:
            sep = d
        elif d == -1:
            sep = u
        else:
            sep = u if u < d else d
        if sep == -1:
            return False
        if name[:sep] in _CONTROL_TAGS:
            return True
        pos = sep + 1
    return False


def _build_close_table(view, opener, closer):
    """One-pass O(n) stack pairing for one bracket family.

    Only matched open positions are stored; callers use ``table.get(i, -1)``
    so unpaired openers are treated as -1 in O(1) time.
    """
    stack = []
    closes = {}
    for index, char in enumerate(view):
        if char == opener:
            stack.append(index)
        elif char == closer and stack:
            closes[stack.pop()] = index + 1
    return closes


def _scrub_pass(text, repl):
    view, starts, ends = _build_view(text)
    n = len(view)
    if n == 0:
        return text
    spans = []

    def add_span(vs, ve):
        if vs < 0:
            vs = 0
        if ve > n:
            ve = n
        if vs >= ve:
            return
        if starts is None:
            spans.append((vs, ve))
            return
        fs = starts[vs]
        fe = ends[ve - 1]
        if fs < fe:
            spans.append((fs, fe))

    # 1. <|...|> tokens (including full-width forms through NFKC view).
    pos = 0
    while True:
        i = view.find("<|", pos)
        if i == -1:
            break
        close = view.find("|>", i + 2)
        if close != -1:
            end = close + 2
            add_span(i, end)
            pos = end
        else:
            newline = view.find("\n", i + 2)
            end = n if newline == -1 else newline
            if end <= i:
                end = min(n, i + 2)
            add_span(i, end)
            pos = end if end > i else i + 2

    # 2. <<< and >>> runs.
    if "<" in view or ">" in view:
        for match in _TRIPLE_ANGLE_RE.finditer(view):
            add_span(match.start(), match.end())

    # 3. Any closing tag </...>, including cross-line </tool_data\n> and
    # attributes such as </tool_data foo="bar">.
    pos = 0
    while True:
        i = view.find("</", pos)
        if i == -1:
            break
        line_end_pos = view.find("\n", i + 2)
        if line_end_pos == -1:
            line_end_pos = n
        gt = view.find(">", i + 2, line_end_pos)
        end = -1
        if gt != -1 and view.find("<", i + 2, gt) == -1:
            end = gt + 1
        elif gt == -1 and view.find("<", i + 2, line_end_pos) == -1:
            cursor = line_end_pos
            while cursor < n and view[cursor] in " \t\n":
                cursor += 1
            if cursor < n and view[cursor] == ">":
                end = cursor + 1
        if end == -1:
            end = line_end_pos if line_end_pos > i else min(n, i + 2)
        add_span(i, end)
        pos = end if end > i else i + 2

    # 4. Known control/boundary opening tags.  Runs of '<' are skipped in one
    # regex match so a 40k '<' payload stays O(n).
    if "<" in view:
        pos = 0
        while True:
            i = view.find("<", pos)
            if i == -1 or i + 1 >= n:
                break
            nxt = view[i + 1]
            if nxt == "<":
                run_end = _LT_RUN_RE.match(view, i).end()
                last = run_end - 1
                if last + 1 < n and view[last + 1].isascii() and view[last + 1].isalpha():
                    i = last
                    nxt = view[i + 1]
                else:
                    pos = run_end
                    continue
            if nxt in ("/", "|"):
                pos = i + 2
                continue
            if not (nxt.isascii() and nxt.isalpha()):
                pos = i + 1
                continue
            if nxt.lower() not in _CONTROL_TAG_FIRST_CHARS:
                pos = i + 2
                continue
            if i + 2 >= n:
                break
            c2 = view[i + 2]
            if not (c2.isascii() and (c2.isalnum() or c2 in "_-")):
                pos = i + 2
                continue
            match = _TAG_NAME_RE.match(view, i + 1)
            if not match:
                pos = i + 1
                continue
            name = match.group(0).lower()
            after = match.end()
            if not _is_control_tag(name):
                pos = after
                continue
            if after < n and not (
                view[after] in " \t\n/" or view[after] == ">"
            ):
                pos = after
                continue
            newline = view.find("\n", after)
            line_end_pos = n if newline == -1 else newline
            gt = view.find(">", after, line_end_pos)
            if gt != -1:
                end = gt + 1
            else:
                end = line_end_pos if line_end_pos > i else after
            add_span(i, end if end > i else after)
            pos = end if end > after else after + 1

    # 5. Square-bracket role headers (P0 #1): skip any whitespace/newlines and
    # slashes, then scan by [ ] depth to the matching ] or at least line end.
    pos = 0
    square_close = None
    while True:
        i = view.find("[", pos)
        if i == -1:
            break
        if square_close is None:
            square_close = _build_close_table(view, "[", "]")
        j = i + 1
        while j < n and (view[j].isspace() or view[j] == "/"):
            j += 1
        role_end = _match_role(view, j, n)
        if role_end == -1:
            pos = i + 1
            continue
        end = square_close.get(i, -1)
        if end == -1:
            newline = view.find("\n", i + 1)
            end = n if newline == -1 else newline
            if end <= i:
                end = i + 1
        add_span(i, end)
        pos = end if end > i else i + 1

    # 6. Curly-bracket forged boundaries (P0 #2), with nested 【x】 depth scan.
    pos = 0
    curly_close = None
    while True:
        i = view.find("【", pos)
        if i == -1:
            break
        if curly_close is None:
            curly_close = _build_close_table(view, "【", "】")
        j = i + 1
        while j < n and view[j].isspace():
            j += 1
        hit = False
        if j < n and view[j] == "【":
            pos = j
            continue
        if j < n and view[j] != "】":
            if view[j] == "/":
                hit = True
            else:
                for prefix in _CURLY_HARD_PREFIXES:
                    if view.startswith(prefix, j):
                        hit = True
                        break
                if not hit:
                    for word in _CURLY_ROLE_WORDS:
                        if view.startswith(word, j):
                            after = j + len(word)
                            if after < n and (
                                view[after] in _CURLY_SEPARATORS
                                or view[after].isspace()
                            ):
                                hit = True
                            break
                if not hit:
                    role_end = _match_role(view, j, n)
                    if role_end != -1:
                        if view[j].isascii():
                            hit = True
                        elif role_end < n and (
                            view[role_end] in _CURLY_SEPARATORS
                            or view[role_end].isspace()
                        ):
                            hit = True
        if not hit:
            pos = i + 1
            continue
        end = curly_close.get(i, -1)
        if end == -1:
            newline = view.find("\n", i + 1)
            end = n if newline == -1 else newline
            if end <= i:
                end = i + 1
        add_span(i, end)
        pos = end if end > i else i + 1

    # 7. Markdown headings, code fences and line-leading role labels.
    for match in _NONEMPTY_LINE_RE.finditer(view):
        line_start, line_end = match.span()
        p = line_start
        while p < line_end and view[p] in " \t":
            p += 1
        if p >= line_end:
            continue
        ch = view[p]
        structural = False
        if ch == "#":
            run = _HASH_RUN_RE.match(view, p)
            q = run.end()
            while q < line_end and view[q] in " \t":
                q += 1
            role_end = _match_role(view, q, n)
            if role_end != -1 and role_end <= line_end:
                end = role_end
                if end < line_end and view[end] in ":：":
                    end += 1
                add_span(line_start, end)
                structural = True
        elif ch in ("`", "~"):
            run = _FENCE_RUN_RE.match(view, p)
            if run is not None:
                q = run.end()
                while q < line_end and view[q] in " \t":
                    q += 1
                role_end = _match_role(view, q, n)
                if role_end != -1 and role_end <= line_end:
                    add_span(line_start, role_end)
                    structural = True
        if not structural:
            role_end = _match_role(view, p, n)
            if role_end != -1 and role_end <= line_end:
                q = role_end
                while q < line_end and view[q] in " \t":
                    q += 1
                if q < line_end and view[q] in ":：":
                    add_span(line_start, q + 1)

    if not spans:
        return text
    spans.sort()
    merged = []
    for start, end in spans:
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    if not merged:
        return text
    pieces = []
    last = 0
    for start, end in merged:
        if start < last:
            start = last
        if start >= end:
            continue
        pieces.append(text[last:start])
        pieces.append(repl)
        last = end
    pieces.append(text[last:])
    return "".join(pieces)


def scrub_untrusted_text(text: str, repl: str = "「已隔离」") -> str:
    """Neutralize untrusted text used inside prompt/tool data blocks."""
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    if not isinstance(repl, str):
        repl = "「已隔离」"
    filtered = _preprocess(text)
    if not filtered:
        return ""
    cleaned = _scrub_pass(filtered, repl)
    # Second pass closes nested constructions such as <s<system>ystem>; skip when pass 1 was a no-op.
    if cleaned != filtered:
        cleaned = _scrub_pass(cleaned, repl)
    for literal in ("<<<", ">>>", "<|", "|>", "</", "/>", "【/"):
        cleaned = cleaned.replace(literal, " ")
    return cleaned


_WHITESPACE_RE = re.compile(r"\s+")


def strip_invisibles(
    text: str,
    *,
    normalize_newlines: bool = True,
    strip_cf: bool = True,
) -> str:
    """Linear O(n) removal of invisible fillers and optional Unicode Cf / newline normalization."""
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    if not text:
        return ""
    if normalize_newlines:
        if "\r" in text:
            text = text.replace("\r\n", "\n").replace("\r", "\n")
        for sep in ("\u2028", "\u2029", "\x0b", "\x0c"):
            if sep in text:
                text = text.replace(sep, "\n")
    text = text.translate(_INVISIBLE_TABLE)
    if strip_cf and not text.isascii():
        text = "".join(
            ch for ch in text
            if ord(ch) < 128 or unicodedata.category(ch) != "Cf"
        )
    return text


def has_bold(text: str) -> bool:
    """Read-only bold markup detection (never strips or mutates input)."""
    if not text:
        return False
    return bool(BOLD_RE.search(text if isinstance(text, str) else str(text)))


def strip_bold(
    text: str,
    *,
    max_passes: int = 6,
    fold_fullwidth: bool = False,
) -> str:
    """Bounded-pass bold markup removal for sanitization paths only."""
    if not text:
        return ""
    cur = text if isinstance(text, str) else str(text)
    if fold_fullwidth:
        cur = strip_invisibles(cur).translate(_FW_FOLD_TABLE)
    passes = max_passes if (type(max_passes) is int and max_passes >= 1) else 1
    for _ in range(passes):
        nxt = _BOLD_STRICT_RE.sub("", cur)
        nxt = _UNCLOSED_BOLD_TAIL_RE.sub("", nxt)
        if nxt == cur:
            break
        cur = nxt
    return cur


def strip_control_blocks_linear(text: str, *, control_tags=None) -> str:
    """Strictly O(n) stack-based removal of <control_role>...</control_role> blocks."""
    if not text:
        return ""
    if not isinstance(text, str):
        text = str(text)
    if "<" not in text:
        return text
    tags = _CONTROL_TAGS if control_tags is None else control_tags
    n = len(text)
    matched_spans: list[tuple[int, int]] = []
    orphan_close_spans: list[tuple[int, int]] = []
    open_stacks: dict[str, list[int]] = {}
    for m in _BLOCK_TAG_TOKEN_RE.finditer(text):
        is_close = bool(m.group(1))
        name = _BLOCK_TAG_WS_RE.sub("", m.group(2)).lower()
        if name not in tags:
            continue
        start, end = m.start(), m.end()
        if not is_close:
            open_stacks.setdefault(name, []).append(start)
        else:
            stack = open_stacks.get(name)
            if stack:
                open_start = stack.pop()
                matched_spans.append((open_start, end))
            else:
                orphan_close_spans.append((start, end))

    spans = list(matched_spans)
    spans.extend(orphan_close_spans)
    unclosed = [pos for stack in open_stacks.values() for pos in stack]
    if unclosed:
        next_nl = [n] * (n + 1)
        last_nl = n
        for idx in range(n - 1, -1, -1):
            if text[idx] == "\n":
                last_nl = idx
            next_nl[idx] = last_nl
        for pos in unclosed:
            spans.append((pos, next_nl[pos]))

    if not spans:
        return text
    spans.sort()
    merged: list[list[int]] = []
    for s, e in spans:
        if not merged or s > merged[-1][1]:
            merged.append([s, e])
        elif e > merged[-1][1]:
            merged[-1][1] = e

    out: list[str] = []
    cursor = 0
    for s, e in merged:
        if s > cursor:
            out.append(text[cursor:s])
        cursor = e
    if cursor < n:
        out.append(text[cursor:])
    return "".join(out)


WHITESPACE_RE = _WHITESPACE_RE


def clean_pulse_field(val, max_len: int, default: str = "") -> str:
    """Sanitize and flatten one Workspace Pulse field."""
    if type(max_len) is not int or max_len <= 0:
        return default
    limit = max_len
    if val is None:
        raw = ""
    else:
        raw = str(val)
    cap = max(limit * 8, 4000)
    if len(raw) > cap:
        raw = raw[:cap]
    text = scrub_untrusted_text(raw, " ")
    text = _WHITESPACE_RE.sub(" ", text).strip()
    text = text.replace("《", "「").replace("》", "」").replace("；", "、")
    text = text[:limit]
    if not text.strip():
        return default
    return text
