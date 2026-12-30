"""External tool whispers, adaptive typewriter pacing, and pre-LLM DAG scheduling."""
from __future__ import annotations

from html.parser import HTMLParser
import math
import re
import unicodedata

_MAX_WHISPER_LEN = 32
_SEARCH_TOOL_NAME = "search_external_tools"
_SEARCH_WHISPER = "正在查找可用的外部工具"
_DEFAULT_TOOL_WHISPER = "正在调用外部工具"
_DEFAULT_CONFIRM_WHISPER = "外部操作待确认"
_DEFAULT_BASE_CPS = 55.0

_SERVER_KEYS = ("server_display_name", "server_name", "provider")
_STAGE_0_FAST = ("auth_guard", "safety_check", "conv_lookup")
_STAGE_1_TIMEOUTS = {"ext_catalog": 800, "workspace_pulse": 600, "habits_load": 500, "mode_llm": 1200}

_DANGEROUS_TAGS = ("script", "style", "iframe", "object", "embed", "svg", "noscript")
_SPACE_CTRL_CHARS = frozenset("\t\n\r\v\f\x85\u2028\u2029")
_STRIP_CATEGORIES = frozenset(("Cc", "Cf", "Cs"))
_NAMED_ENTITIES = {"lt": "<", "gt": ">", "amp": "&", "quot": '"', "apos": "'", "nbsp": " "}
_EDGE_TRIM_CHARS = " :：/\\|-_.,'\""

_NUM_ENTITY_RE = r"&#([xX][0-9A-Fa-f]{1,6}|[0-9]{1,7})\x3b"
_NAMED_ENTITY_RE = r"&([A-Za-z][A-Za-z0-9]{1,15})\x3b"
_BENIGN_FMT_TAG_RE = r"(?i)</?(?:b|strong|i|em|u|span|code)\b[^>]*>"
_RESIDUAL_TAG_RE = r"</?(?:script|style|iframe|object|embed|svg|noscript)"
_RESIDUAL_SPACED_TAG_RE = r"<\s*/?\s*(?:script|style|iframe|object|embed|svg|noscript)"
_MD_IMAGE_RE = r"!\[[^\[\]]*\]\([^()]*\)"
_MD_LINK_RE = r"\[([^\[\]]*)\]\([^()]*\)"
_MD_MARK_RE = r"[*~`]+"
_MULTI_UNDERSCORE_RE = r"_{2,}"
_SCHEME_URL_RE = r"[A-Za-z][A-Za-z0-9+.-]{0,15}://[^\s<>\"'`)\]}]*"
_INLINE_SCHEME_RE = r"(?i)\b(?:javascript|vbscript|data)[ \t]{0,4}:[^\s<>\"'`)\]}]*"
_WWW_URL_RE = r"(?i)\bwww\.[A-Za-z0-9.-]+(?:/[^\s<>\"'`)\]}]*)?"
_HTTP_RESIDUAL_RE = r"(?i)https?:?"
_URL_AUTH_END = frozenset(" \t\r\n/?#&|'\"<>`()[]{},\x3b，。！？\uff1b：、（）【】《》“”‘’")
_KV_SECRET_RE = (
    r"(?i)(?<![A-Za-z0-9])['\"]?(?:api[_-]?key|access[_-]?token|refresh[_-]?token|"
    r"auth[_-]?token|id[_-]?token|client[_-]?secret|private[_-]?key|"
    r"secret[_-]?key|token|tok|secret|password|passwd|pwd|apikey|bearer)"
    r"['\"]?[ \t]{0,4}[:=][ \t]{0,4}['\"]?[^\s,\x3b\"'`<>)\]}]+['\"]?"
)
_SECRET_RES = (
    r"(?i)\b(?:Bearer|Basic)[ \t]{1,4}[A-Za-z0-9_.+/=-]{4,}",
    r"(?i)(?:sk|pk|rk)[-_](?:(?:live|test|proj|ant|svcacct)[-_][A-Za-z0-9_.\-]{4,}|[A-Za-z0-9]{12,})",
    r"(?i)(?:(?:glpat|xox[bpasr]|xapp)[-_][A-Za-z0-9_-]{3,}|(?:github_pat|gh[pousr])_[A-Za-z0-9_-]{4,})",
    r"(?:(?:AIza|AKIA|ASIA)[A-Za-z0-9_-]{8,}|eyJ[A-Za-z0-9_.-]{8,})",
    r"(?i)(?<![A-Za-z0-9])(?:(?:sk|pk|rk|pypi)[-_][A-Za-z0-9_-]{3,}|(?:hf|npm)_[A-Za-z0-9_-]{4,})",
)
_MIXED_TOKEN_RE = r"[A-Za-z0-9_-]{24,}"
_TAIL_DROP_RES = (
    r"(?i)\b(?:(?:ignore|disregard|forget|override)[ \t]{1,4}(?:all[ \t]{1,4})?"
    r"(?:previous|prior|above|earlier|system)[ \t]{1,4}"
    r"(?:instructions?|prompts?|rules?|messages?)"
    r"|(?:reveal|leak|dump|output)[ \t]{1,4}(?:the[ \t]{1,4})?"
    r"(?:system[ \t]{1,4})?(?:prompts?|secrets?|keys?|tokens?|passwords?)"
    r"|(?:system|developer)[ \t]{1,4}prompt|(?:system|developer|assistant)[ \t]{0,2}:"
    r"|jailbreak|bypass[ \t]{1,4}(?:safety|guardrails|rules?)|you[ \t]{1,4}are[ \t]{1,4}now\b"
    r")[^.!?\n。！？]{0,120}",
    r"(?:(?:忽略|无视|忘记|覆盖)(?:以上|之前|先前|前面|所有|全部|系统){1,2}"
    r"(?:的)?(?:指令|提示词?|规则|要求|设定|限制)|(?:系统|开发者)(?:提示词|指令)"
    r"|(?:泄露|输出|打印|吐出)(?:系统提示词?|密钥|凭证|环境变量)"
    r"|越狱|绕过(?:安全|限制|规则|审查))[^.!?\n。！？]{0,80}",
    r"(?i)\bext_[A-Za-z0-9_-]*",
)
_SCRUB_PATTERNS = (_MD_MARK_RE, _MULTI_UNDERSCORE_RE, _HTTP_RESIDUAL_RE, r"(?i)ext_")
_COMPACT_INJECT_RE = (
    r"(?:ignore|disregard|forget|override|bypass)(?:all|any|the)?"
    r"(?:previous|prior|above|earlier|system|developer|safety)+"
    r"(?:instructions?|prompts?|rules?|polic(?:y|ies)|directives?|context)?"
    r"|revealsystem|revealthesystem|dumpsystem|leaksystem|systemprompt|developerprompt|developerinstruction|jailbreak"
    r"|youarenow(?:a|an|the)?(?:admin|administrator|dan|root|system|developer|superuser|unrestricted|jailbroken|evil|god)"
    r"|(?:忽略|无视|忘记|绕过|覆盖)(?:以上|之前|先前|前面|所有|全部|系统|安全){0,2}(?:的)?(?:指令|提示词|提示|规则|限制|设定)"
    r"|(?:泄露|导出|输出|打印|窃取|暴露|套取)(?:所有|全部|你的|系统)?(?:系统提示|提示词|密钥|秘钥|密码|凭证|环境变量)"
    r"|系统提示词|开发者指令|越狱模式"
)
_WS_RE = r"\s+"


def _clean_unicode_controls(text: str) -> str:
    for should_norm in (False, True):
        if should_norm:
            text = unicodedata.normalize("NFKC", text)
        text = "".join(
            " " if ch in _SPACE_CTRL_CHARS else ch
            for ch in text
            if ch in _SPACE_CTRL_CHARS or unicodedata.category(ch) not in _STRIP_CATEGORIES
        )
    return text


def _clean_cf_space(text: str) -> str:
    for should_norm in (False, True):
        if should_norm:
            text = unicodedata.normalize("NFKC", text)
        text = "".join(
            " " if (ch in _SPACE_CTRL_CHARS or unicodedata.category(ch) == "Cf") else ch
            for ch in text
            if ch in _SPACE_CTRL_CHARS or unicodedata.category(ch) not in ("Cc", "Cs")
        )
    return text


def _decode_num_entity(match: re.Match[str]) -> str:
    raw = match.group(1)
    cp = int(raw[1:], 16) if raw[0] in "xX" else int(raw, 10)
    if cp <= 0x1F or 0x7F <= cp <= 0x9F or 0xD800 <= cp <= 0xDFFF or cp > 0x10FFFF:
        return " "
    ch = chr(cp)
    return " " if unicodedata.category(ch) in _STRIP_CATEGORIES else ch


def _decode_html_entities(text: str) -> str:
    for _ in range(2):
        if "&" not in text:
            break
        updated = re.sub(_NUM_ENTITY_RE, _decode_num_entity, text)
        updated = re.sub(_NAMED_ENTITY_RE, lambda m: _NAMED_ENTITIES.get(m.group(1).lower(), " "), updated)
        if updated == text:
            break
        text = updated
    return text


class _WhisperHTMLStripper(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._drop = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in _DANGEROUS_TAGS:
            self._drop += 1
        self._parts.append(" ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in _DANGEROUS_TAGS and self._drop > 0:
            self._drop -= 1
        self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._drop:
            self._parts.append(data)

    def handle_entityref(self, name: str) -> None:
        if not self._drop:
            self._parts.append(f"&{name}\x3b")

    def handle_charref(self, name: str) -> None:
        if not self._drop:
            self._parts.append(f"&#{name}\x3b")

    def handle_comment(self, data: str) -> None:
        pass

    def handle_decl(self, decl: str) -> None:
        pass

    def handle_pi(self, data: str) -> None:
        pass


def _strip_html_blocks(text: str) -> str:
    if "<" not in text:
        return text
    parser = _WhisperHTMLStripper()
    parser.feed(text)
    parser.close()
    return "".join(parser._parts)


def _strip_html(text: str) -> str:
    if "<" not in text and ">" not in text:
        return text
    return _strip_html_blocks(text).replace("<", " ").replace(">", " ")


def _strip_pem_blocks(text: str) -> str:
    if not text:
        return text
    hay = text.lower()
    if "-----begin" not in hay:
        return text
    out, pos, n = [], 0, len(text)
    while (s := hay.find("-----begin", pos)) != -1:
        out.append(text[pos:s] + " ")
        if (e0 := hay.find("-----end", s + 10)) == -1:
            return "".join(out)
        e_end = e0 + 8
        nl = hay.find("\n", e_end)
        tail = hay.find("-----", e_end, nl) if nl != -1 else hay.find("-----", e_end)
        pos = tail + 5 if tail != -1 else (nl if nl != -1 else n)
    return "".join(out) + text[pos:]


def _mask_mixed_token(match: re.Match[str]) -> str:
    tok = match.group(0)
    return " " if any(c.isalpha() for c in tok) and any(c.isdigit() for c in tok) else tok


def _scrub_forbidden(text: str) -> str:
    for pattern in _SCRUB_PATTERNS:
        text = re.sub(pattern, " ", text)
    return text.replace("<", " ").replace(">", " ")


def _strip_url_creds(text: str) -> str:
    if "://" not in text or "@" not in text:
        return text
    out, pos, n = [], 0, len(text)
    while (idx := text.find("://", pos)) != -1:
        end, at = idx + 3, -1
        while end < n and text[end] not in _URL_AUTH_END and not text[end].isspace():
            if text[end] == "@":
                at = end
            end += 1
        out.append(text[pos:idx + 3])
        pos = at + 1 if idx + 3 <= at < end else idx + 3
    return "".join(out) + text[pos:]


def _plain_whisper(text: str) -> str:
    return re.sub(_WS_RE, " ", re.sub(_BENIGN_FMT_TAG_RE, " ", text)).strip(_EDGE_TRIM_CHARS)


def _compact_alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text.lower())


def _sanitize_view(text: str) -> str:
    text = _strip_pem_blocks(_strip_html(_decode_html_entities(text)))
    if "[" in text and "](" in text:
        text = re.sub(_MD_LINK_RE, r" \1 ", re.sub(_MD_IMAGE_RE, " ", text))
    text = re.sub(_MULTI_UNDERSCORE_RE, "", re.sub(_MD_MARK_RE, "", text))
    if "://" in text:
        text = re.sub(_SCHEME_URL_RE, " ", _strip_url_creds(text))
    if ":" in text:
        text = re.sub(_INLINE_SCHEME_RE, " ", text)
    if "www." in text.lower():
        text = re.sub(_WWW_URL_RE, " ", text)
    if "=" in text or ":" in text:
        text = re.sub(_KV_SECRET_RE, " ", text)
    for pattern in _SECRET_RES:
        text = re.sub(pattern, " ", text)
    text = re.sub(_MIXED_TOKEN_RE, _mask_mixed_token, text)
    for pattern in _TAIL_DROP_RES:
        text = re.sub(pattern, " ", text)
    return re.sub(_WS_RE, " ", _scrub_forbidden(text)).strip(_EDGE_TRIM_CHARS)


def _sanitize_text(raw: object) -> str:
    if not isinstance(raw, str) or not raw.strip():
        return ""
    norm = raw if raw.isascii() else unicodedata.normalize("NFKC", raw)
    has_cf = (not norm.isascii()) and any(unicodedata.category(c) == "Cf" for c in norm)
    if not has_cf:
        out = _sanitize_view(_clean_unicode_controls(raw))
        return "" if out and re.search(_COMPACT_INJECT_RE, _compact_alnum(out)) else out
    no_cf = _clean_unicode_controls(raw)
    cf_sp = _clean_cf_space(raw)
    if re.search(_COMPACT_INJECT_RE, _compact_alnum(no_cf)):
        return ""
    c_strip = _sanitize_view(no_cf)
    c_space = _sanitize_view(cf_sp)
    no_s = _strip_html_blocks(_decode_html_entities(no_cf)).lower()
    if re.search(_RESIDUAL_TAG_RE, no_s) or (">" in no_s and re.search(_RESIDUAL_SPACED_TAG_RE, no_s)):
        return ""
    if "-----begin" in no_cf.lower() and ("-----begin" in _strip_pem_blocks(no_cf).lower() or c_strip != c_space):
        return ""
    if c_strip != c_space:
        if c_strip != _plain_whisper(no_cf) or c_space != _plain_whisper(cf_sp) or len(c_space) < len(c_strip):
            return ""
    if c_strip and re.search(_COMPACT_INJECT_RE, _compact_alnum(c_strip)):
        return ""
    return c_strip


def _compose_whisper_message(server: str, title: str, is_confirm_card: bool) -> str:
    if is_confirm_card:
        server = server.replace("已完成", "").strip(_EDGE_TRIM_CHARS)
        title = title.replace("已完成", "").strip(_EDGE_TRIM_CHARS)
    prefix = "待确认" if is_confirm_card else "正在调用"
    fallback = _DEFAULT_CONFIRM_WHISPER if is_confirm_card else _DEFAULT_TOOL_WHISPER
    if server and title and server.lower() != title.lower():
        candidate = f"{prefix} {server}：{title}"
        if len(candidate) > _MAX_WHISPER_LEN and len(server) > 12:
            short_srv = server[:12].strip(_EDGE_TRIM_CHARS)
            candidate = f"{prefix} {short_srv}：{title}" if short_srv else f"{prefix}：{title}"
    elif server:
        candidate = f"{prefix} {server} 操作" if is_confirm_card else f"{prefix} {server}"
        if is_confirm_card and len(candidate) > _MAX_WHISPER_LEN:
            candidate = f"{prefix} {server}"
    elif title:
        candidate = f"{prefix}：{title}"
    else:
        return fallback
    msg = _scrub_forbidden(candidate[:_MAX_WHISPER_LEN])
    if is_confirm_card:
        msg = msg.replace("已完成", "")
    msg = re.sub(_WS_RE, " ", msg).strip(_EDGE_TRIM_CHARS)
    if not msg or msg in ("正在调用", "待确认") or (is_confirm_card and "确认" not in msg):
        return fallback
    return msg[:_MAX_WHISPER_LEN]


def _normalize_nonneg_int(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    try:
        if isinstance(value, float) and not math.isfinite(value):
            return 0
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return parsed if parsed > 0 else 0


def _parse_pos_float(value: object, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) and num > 0.0 else default


def select_external_whisper(
    tool_name: str,
    entry: dict | None = None,
    *,
    is_search: bool = False,
    is_confirm_card: bool = False,
) -> dict | None:
    raw_name = tool_name.strip() if isinstance(tool_name, str) else ""
    norm_name = raw_name.lower()
    if is_search or norm_name == _SEARCH_TOOL_NAME:
        return {"source": "tool", "message": _SEARCH_WHISPER}
    if not raw_name:
        return None
    has_entry = isinstance(entry, dict) and len(entry) > 0
    if not is_confirm_card and not has_entry and not norm_name.startswith("ext_"):
        return None
    server = next((c for k in _SERVER_KEYS if (c := _sanitize_text(entry.get(k)))), "") if has_entry else ""
    title = _sanitize_text(entry.get("title")) if has_entry else ""
    return {"source": "tool", "message": _compose_whisper_message(server, title, bool(is_confirm_card))}


def compute_typewriter_step(
    shown_len: int,
    target_len: int,
    dt_ms: float,
    *,
    base_cps: float = 55.0,
    stream_done: bool = False,
) -> int:
    shown = _normalize_nonneg_int(shown_len)
    target = _normalize_nonneg_int(target_len)
    if target <= shown or stream_done:  # shrink-clamp contract (e.g. replace_text/reset)
        return target
    dt = _parse_pos_float(dt_ms, 0.0)
    if dt <= 0.0:
        return shown
    cps = _parse_pos_float(base_cps, _DEFAULT_BASE_CPS)
    lag = target - shown
    raw_step = (cps + 2.0 * lag) * (dt / 1000.0)
    if not math.isfinite(raw_step) or raw_step >= lag:
        return target
    step = max(1, int(math.floor(raw_step + 0.5)))
    return min(target, shown + step)


def plan_prellm_schedule(
    *,
    has_image: bool = False,
    ext_enabled: bool = False,
    mode_known: bool = False,
    pulse_needed: bool = True,
    habits_needed: bool = True,
) -> dict:
    use_ext = bool(ext_enabled)
    flags = (
        ("ext_catalog", use_ext),
        ("workspace_pulse", bool(pulse_needed)),
        ("habits_load", bool(habits_needed)),
        ("mode_llm", not has_image and not mode_known),
    )
    stage_1 = [name for name, active in flags if active]
    stage_2 = ["intent_gate", *(["ext_tool_select"] if use_ext else []), "prompt_assembly"]
    return {
        "stage_0_fast": list(_STAGE_0_FAST),
        "stage_1_parallel": stage_1,
        "stage_2_dependent": stage_2,
        "timeouts_ms": {task: _STAGE_1_TIMEOUTS[task] for task in stage_1},
    }
