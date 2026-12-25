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

# C0 except \n and \t, DEL, and U+034F are removed during preprocessing.
_DELETE_TABLE = {i: None for i in range(32) if i not in (9, 10)}
_DELETE_TABLE[127] = None
_DELETE_TABLE[0x034F] = None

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
    for base in _CONTROL_PREFIXES:
        if len(name) > len(base) and name.startswith(base):
            if name[len(base)] in ("_", "-"):
                return True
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
    # Second pass closes nested constructions such as <s<system>ystem>.
    cleaned = _scrub_pass(cleaned, repl)
    for literal in ("<<<", ">>>", "<|", "|>", "</", "/>", "【/"):
        cleaned = cleaned.replace(literal, " ")
    return cleaned


_WHITESPACE_RE = re.compile(r"\s+")


def clean_pulse_field(val, max_len: int, default: str = "") -> str:
    """Sanitize and flatten one Workspace Pulse field."""
    try:
        limit = int(max_len)
    except (TypeError, ValueError):
        limit = 0
    if limit <= 0:
        return default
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
