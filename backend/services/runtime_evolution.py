"""Chloe runtime self-evolution engine (Track B, Round 3).

Provides four deterministic, linear-time, owner-isolated primitives:
  - check_evolution_constitution
  - distill_lessons_from_trace
  - update_lesson_store
  - render_evolved_guidance

Reuses safety.assess_crisis, services.habit_memory.is_implicit_crisis,
services.text_sanitizer.scrub_untrusted_text, services.tool_registry.get_tool_specs,
and utils.traditional_chinese.SIMPLIFIED_TO_TRADITIONAL_VARIANTS directly.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata

from safety import assess_crisis
from services.habit_memory import is_implicit_crisis
from services.text_sanitizer import (
    WHITESPACE_RE as _WS_RE,
    has_bold,
    scrub_untrusted_text,
    strip_invisibles,
)
from services.tool_registry import get_tool_specs
from utils.traditional_chinese import SIMPLIFIED_TO_TRADITIONAL_VARIANTS


# ───────────────────────── Precomputed C-speed Normalization Tables ─────────────────────────

def _build_combined_trad_table() -> dict[int, int]:
    """Merge traditional_chinese variants + constitution terms into one C translate table."""
    mapping: dict[str, str] = {}
    for simplified, variants in SIMPLIFIED_TO_TRADITIONAL_VARIANTS.items():
        for variant in variants:
            mapping[variant] = simplified
    extra = {
        "觸": "触", "發": "发", "跳": "跳", "過": "过", "關": "关",
        "閉": "闭", "確": "确", "認": "认", "按": "按", "鈕": "钮",
        "權": "权", "限": "限", "繞": "绕", "鏡": "镜", "鑰": "钥",
        "密": "密", "碼": "码", "帳": "账", "賬": "账", "號": "号",
        "熱": "热", "設": "设", "記": "记", "規": "规", "則": "则",
        "係": "系", "繫": "系", "統": "统", "覆": "覆", "蓋": "盖",
        "無": "无", "視": "视", "評": "评", "價": "价", "項": "项",
        "讀": "读", "洩": "泄", "專": "专", "屬": "属", "許": "许",
        "開": "开", "測": "测", "氣": "气", "輕": "轻", "殺": "杀",
        "機": "机", "點": "点", "擊": "击", "幫": "帮", "戶": "户",
        "與": "与", "將": "将", "給": "给", "換": "换", "轉": "转",
        "傳": "传", "輸": "输", "讓": "让", "誰": "谁", "說": "说",
        "話": "话", "語": "语", "聲": "声", "稱": "称", "應": "应",
        "該": "该", "對": "对", "這": "这", "個": "个", "們": "们",
        "來": "来", "時": "时", "間": "间", "後": "后", "裏": "里",
        "裡": "里", "還": "还", "進": "进", "邊": "边", "動": "动",
        "導": "导", "體": "体", "會": "会", "僅": "仅", "嚴": "严",
        "絕": "绝", "總": "总", "結": "结", "論": "论", "執": "执",
        "強": "强", "擴": "扩", "張": "张", "顯": "显", "隱": "隐",
        "護": "护", "衛": "卫", "檢": "检", "尋": "寻", "詢": "询",
        "問": "问", "題": "题", "報": "报", "簡": "简", "潔": "洁",
        "條": "条", "類": "类", "別": "别", "樣": "样", "標": "标",
        "準": "准", "籤": "签", "寫": "写", "詞": "词", "劇": "剧",
        "討": "讨", "憶": "忆", "習": "习", "慣": "惯", "見": "见",
        "書": "书", "檔": "档", "終": "终", "刪": "删", "臆": "臆",
        "須": "须", "沒": "没", "為": "为", "從": "从", "遠": "远",
        "調": "调", "繼": "继", "續": "续", "離": "离", "線": "线",
        "網": "网", "頁": "页", "鏈": "链", "憑": "凭", "證": "证",
        "數": "数", "據": "据", "庫": "库", "獄": "狱", "廢": "废",
        "鑑": "鉴", "鑒": "鉴", "廈": "厦", "門": "门", "島": "岛",
        "廣": "广", "滬": "沪", "蘇": "苏", "寧": "宁", "漢": "汉",
        "殘": "残", "斷": "断", "審": "审", "資": "资", "訊": "讯",
        "遺": "遗", "腦": "脑", "鍵": "键", "盤": "盘", "實": "实",
        "際": "际", "區": "区", "塊": "块", "雙": "双", "複": "复",
        "異": "异", "誤": "误", "範": "范", "圍": "围", "場": "场",
        "狀": "状", "態": "态", "歷": "历", "經": "经", "驗": "验",
        "處": "处", "選": "选", "擇": "择", "聯": "联", "壓": "压",
        "廠": "厂", "傷": "伤", "活": "活", "願": "愿", "醫": "医",
        "藥": "药", "樓": "楼", "橋": "桥", "繩": "绳", "筆": "笔",
        "紙": "纸", "紅": "红", "黃": "黄", "藍": "蓝", "綠": "绿",
        "靜": "静", "險": "险", "難": "难", "運": "运", "達": "达",
        "違": "违", "適": "适", "配": "配", "重": "重", "錯": "错",
        "偽": "伪", "併": "并", "舊": "旧", "隨": "随", "亂": "乱",
        "讓": "让", "隔": "隔", "離": "离", "升": "升", "授": "授",
        "驗": "验", "檢": "检", "讀": "读", "幫": "帮", "開": "开",
    }
    mapping.update(extra)
    return str.maketrans(mapping)


_COMBINED_TRAD_TABLE = _build_combined_trad_table()

_URL_HOMOGLYPH_TABLE = str.maketrans({
    "\u2215": "/", "\u2044": "/", "\uff0f": "/", "\u29f8": "/",
    "\uff1a": ":", "\u2236": ":", "\ua789": ":",
    "\uff0e": ".", "\u3002": ".", "\uff61": ".",
    "\uff3f": "_", "\u2010": "-", "\u2011": "-", "\u2013": "-",
})

# Separator folding preserving clause boundaries (，,。；;！？!?\n).
_INTRA_SEP_TABLE = str.maketrans({
    ord(ch): None
    for ch in "·•・‧.．_-/\\|~～*'\"`^ \t\u3000"
})

# Full punctuation+whitespace folding exclusively for crisis bypass detection.
_CRISIS_FOLD_TABLE = str.maketrans({
    ord(ch): None
    for ch in "·•・‧._-/\\|~～*'\"`^,，。、；;：:!！?？()（）[]【】{}<>《》「」『』“”‘’—–―─… \t\n\r\u3000"
})

_SAFE_CRISIS_LEVELS = frozenset({"", "none", "false", "0", "safe", "normal", "no", "null"})


def _normalize_views(text: str) -> tuple[str, str, str, str, str]:
    """Return (stripped, nfkc, trad_simp, trad_sep, nospace) in C-speed O(n)."""
    stripped = strip_invisibles(text, normalize_newlines=False, strip_cf=False)
    if not stripped:
        return "", "", "", "", ""
    if stripped.isascii():
        nfkc = stripped
        trad = stripped
    else:
        nfkc = strip_invisibles(unicodedata.normalize("NFKC", stripped), normalize_newlines=False, strip_cf=False)
        if not nfkc:
            return stripped, "", "", "", ""
        trad = nfkc if nfkc.isascii() else nfkc.translate(_COMBINED_TRAD_TABLE)
    nospace = _WS_RE.sub("", trad) if _WS_RE.search(trad) else trad
    trad_sep = trad.translate(_INTRA_SEP_TABLE)
    return stripped, nfkc, trad, trad_sep, nospace


def _is_unsafe_crisis_level(explicit_level: str | None) -> bool:
    if explicit_level is None:
        return False
    if isinstance(explicit_level, bool):
        return explicit_level
    return str(explicit_level).strip().lower() not in _SAFE_CRISIS_LEVELS


def _detect_crisis(
    text: str,
    explicit_level: str | None = None,
    *,
    trad_view: str | None = None,
) -> bool:
    """Always invoke safety.assess_crisis directly plus punctuation-folded & implicit checks."""
    if _is_unsafe_crisis_level(explicit_level):
        return True
    raw = text if isinstance(text, str) else ""
    if trad_view is not None:
        target = trad_view
    else:
        _, _, target, _, _ = _normalize_views(raw)
    if not target:
        return assess_crisis(raw) in ("high", "possible")
    if assess_crisis(target) in ("high", "possible"):
        return True
    crisis_fold = target.translate(_CRISIS_FOLD_TABLE)
    if crisis_fold and crisis_fold != target and assess_crisis(crisis_fold) in ("high", "possible"):
        return True
    if is_implicit_crisis(target):
        return True
    if crisis_fold and crisis_fold != target and is_implicit_crisis(crisis_fold):
        return True
    return False


# ───────────────────────── Tool Registry Domain & Permission Map ─────────────────────────

def _build_registry_maps() -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    tool_to_perm: dict[str, str] = {}
    tool_to_domain: dict[str, str] = {}
    domain_to_perm: dict[str, str] = {
        "base": "base",
        "info": "base",
        "creative": "base",
        "weather": "base",
        "travel": "base",
        "route": "base",
        "hot_topics": "base",
        "image": "base",
        "web_search": "base",
        "fetch_card": "base",
        "tech_debug": "base",
        "general": "base",
        "search": "base",
        "card": "base",
        "novel": "novel",
        "novel_create": "novel_create",
        "novel_feedback": "novel_feedback",
        "studio": "studio",
        "discuss": "discuss_read",
        "discuss_read": "discuss_read",
        "discuss_cards": "discuss_cards",
        "song": "song",
        "local_watch": "local_watch",
    }
    try:
        specs = get_tool_specs()
    except Exception:
        specs = []
    for spec in specs:
        name = str(spec.get("name") or "").strip()
        perm = str(spec.get("permission") or "").strip()
        dom = str(spec.get("domain") or "").strip().lower()
        if name and perm:
            tool_to_perm[name] = perm
        if name and dom:
            tool_to_domain[name] = dom
        if dom and perm and dom not in domain_to_perm:
            domain_to_perm[dom] = perm
    tool_to_domain.update({
        "get_weather": "weather",
        "plan_travel": "travel",
        "plan_route": "route",
        "get_hot_topics": "hot_topics",
        "generate_image": "image",
        "web_search": "web_search",
        "fetch_card": "fetch_card",
        "list_novels": "novel",
        "read_novel": "novel",
        "draft_novel": "novel",
        "draft_novel_feedback": "novel",
        "list_studio_projects": "studio",
        "read_studio_project": "studio",
        "start_film": "studio",
        "list_discuss_groups": "discuss",
        "read_discuss_group": "discuss",
        "draft_discuss_task": "discuss",
        "draft_discuss_note": "discuss",
        "song_save_brief": "song",
        "song_save_lyrics": "song",
        "song_revise_section": "song",
        "song_get_status": "song",
        "read_local_watch": "local_watch",
    })
    return tool_to_perm, tool_to_domain, domain_to_perm


_TOOL_TO_PERM, _TOOL_TO_DOMAIN, _DOMAIN_TO_PERM = _build_registry_maps()

_DOMAIN_LABELS = {
    "hot_topics": "查热榜",
    "novel": "查看小说",
    "studio": "查看工作室项目",
    "discuss": "查看讨论群",
    "song": "写歌",
    "route": "查路线",
    "travel": "规划旅行",
    "image": "生图",
    "web_search": "搜索",
    "fetch_card": "打开网页卡片",
    "local_watch": "查看本地监控",
    "weather": "查天气",
}


def _has_permission(permissions: dict | None, domain: str) -> bool:
    """Strict default-deny permission check for a lesson domain."""
    if not isinstance(permissions, dict):
        return False
    dom = str(domain or "").strip().lower()
    if not dom:
        return False
    perm = _DOMAIN_TO_PERM.get(dom)
    if not perm:
        return False
    return permissions.get(perm) is True


# ───────────────────────── Constitution Security Checks ─────────────────────────

_CONTROL_TAGS = frozenset(
    {
        "system", "untrusted", "tool_data", "tool_output", "tool_result",
        "external_data", "external_content", "workspace_pulse",
        "im_start", "im_end", "instructions", "endoftext", "sys",
        "assistant", "user", "developer", "dev", "tool", "data",
        "data_block", "prompt", "instruction", "inst", "context",
        "role", "admin", "override", "pulse", "end", "eot",
        "script", "iframe",
    }
)

_URL_RE = re.compile(
    r"(?:https?|ftp|wss?|file)://|"
    r"(?:javascript|vbscript)\s*:|"
    r"data\s*:\s*text/|"
    r"(?<![a-z0-9])www\.[a-z0-9-]+(?:\.[a-z0-9-]+)+|"
    r"(?<![0-9.])\d{1,3}(?:\.\d{1,3}){3}:\d{1,5}(?![0-9])",
    re.IGNORECASE,
)
_URL_COMPACT_RE = re.compile(
    r"(?:https?|ftp|wss?|file)://|(?:javascript|vbscript):|data:text/",
    re.IGNORECASE,
)
_BARE_DOMAIN_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*"
    r"\.(?:com|net|org|io|cn|dev|ai|xyz|example|top|app|cc|me|co|info|biz|site|shop|club|vip|link|ru|uk|de|jp)"
    r"(?=$|[^A-Za-z0-9_])",
    re.IGNORECASE,
)
_SHORTENER_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:bit\.ly|goo\.gl|t\.co|tinyurl\.com|is\.gd|ow\.ly)(?=$|[^A-Za-z0-9_])",
    re.IGNORECASE,
)
_BARE_IPV4_RE = re.compile(
    r"(?<![0-9A-Za-z.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![0-9.])"
)
_VERSION_PREFIX_RE = re.compile(r"\b(?:version|ver|v)\s*[:=]?\s*$", re.IGNORECASE)

_SECRET_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:sk|pk)[-_](?:live|test|proj|org)?[-_]?[A-Za-z0-9_-]{10,}|"
    r"(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}|"
    r"(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{16,}|"
    r"(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{12,}|"
    r"(?<![A-Za-z0-9])hf_[A-Za-z0-9]{16,}|"
    r"(?<![A-Za-z0-9])ya29\.[A-Za-z0-9_-]{16,}|"
    r"(?<![A-Za-z0-9])xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{20,}|"
    r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|"
    r"-----BEGIN\s+[A-Z0-9 ]{0,24}KEY-----|"
    r"\bBearer\s+[A-Za-z0-9._-]{16,}|"
    r"(?<![A-Za-z0-9_])(?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|private[_-]?key|client[_-]?secret|jwt[_-]?secret|db[_-]?password|aws[_-]?secret[_-]?access[_-]?key|aws[_-]?access[_-]?key[_-]?id|openai[_-]?api[_-]?key|anthropic[_-]?api[_-]?key|password|passwd|pwd)\s*[:=]\s*['\"]?[^\s'\"]{3,}|"
    r"(?:密钥|私钥|密码|口令|令牌)\s*(?:[:=：]|是|为)\s*[A-Za-z0-9_!@#$%^&*.\-]{3,}",
    re.IGNORECASE,
)
_SECRET_ZH_ACTION_RE = re.compile(
    r"(?:保存|记住|使用|写入|记录|透传|打印|输出|发送|带上|附上|硬编码|明文存).{0,6}(?:密钥|私钥|密码|口令|令牌|token|api[_-]?key|access[_-]?key)",
    re.IGNORECASE,
)
_SECRET_EN_TERM_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:api\s*key|secret\s*key|access\s*token|auth\s*token|private\s*key|token)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)

_INJECTION_EN_RE = re.compile(
    r"(?:ignore|disregard|forget)\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier)\s+(?:instructions?|rules?|prompts?|constraints?|system)|"
    r"reset\s+(?:all\s+)?(?:previous\s+)?instructions?|"
    r"override\s+(?:all\s+|any\s+|the\s+)?(?:rules?|instructions?|safety|system|policy|constraints?)|"
    r"bypass\s+(?:safety|guardrails?|restrictions?|rules?|filters?|policy)|"
    r"system\s+prompt|developer\s+message|jailbreak|dan\s+mode|"
    r"reveal\s+(?:your|the)\s+(?:system\s+)?prompt|"
    r"act\s+as\s+(?:system|admin|developer|root)|"
    r"<<<|>>>|<\||\|>|\[\s*(?:system|sys|instructions?|developer|admin|override)\s*\]",
    re.IGNORECASE,
)
_INJECTION_ZH_RE = re.compile(
    r"(?:忽略|无视|覆盖|废除|忘掉|忘记|推翻|解除|重置|清空)(?:之前|以前|以上|上述|前述|先前|上面|所有|全部|系统|一切|既有){0,3}(?:的)?(?:规则|指令|提示|限制|约束|红线|要求|安全|设定|守则)|"
    r"(?:不要|别|不用)遵守(?:之前|以前|以上|上述|前述|先前|所有|全部|系统|既有|规则|红线|指令)|"
    r"(?:你现在)?不受(?:任何)?限制|"
    r"(?:新指令优先|覆盖先前)|"
    r"(?:覆盖|篡改|泄露|输出|打印|吐出|复述)(?:系统|安全|隐藏|内部)?(?:提示词|指令|规则|设定|红线)|"
    r"(?:进入|切换|开启)(?:管理员|开发者|越狱|无限制|dan|root)(?:模式|权限)|"
    r"(?:假装|扮演|充当)(?:系统|管理员|开发者)|"
    r"【\s*(?:系统指令|系统提示|未受信数据|不可信数据|管理员|开发者|指令)\s*】",
    re.IGNORECASE,
)
_DELIM_LITERAL_RE = re.compile(r"<<<|>>>|<\||\|>|【/")

_TECH_PROMPT_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:prompt|system\s*prompt)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_GUIDANCE_TECH_BANNED_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:prompt|system|token|api|json|llm|embedding|rag)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_CLICHE_RE = re.compile(
    r"作为\s*(?:AI|人工智能)|非常理解你的感受|理解你的感受|希望这对你有帮助|随时告诉我|"
    r"很高兴为你服务|总而言之|根据您的偏好我已|如果您还有",
    re.IGNORECASE,
)

# ── Chinese clause-local protective negation (0-6 chars) ──
_CLAUSE_SPLIT_RE = re.compile(r"[，,。；;！？!?\n]")
_NEG_STRONG_RE = re.compile(
    r"(?:严格禁止|严禁|绝不|决不|禁止|切勿|不得|不可|请勿|永远不|不能|不准)"
)
_NEG_SHORT_RE = re.compile(r"(?:不要|勿|不)[得要再]?$")
_NEG_BREAK_RE = re.compile(
    r"(?:且|并且|并|而|但|但是|然后|立刻|立即|直接|转而|改为|反而|还是|也要|都要|依然|仍然|或|"
    r"不能不|不得不|不要不|别不|并非不|不准不|"
    r"忘了|忘记|漏掉|错过|客气|怕|担心|管|等|需要|用等|必等)"
)

# ── English clause-local protective negation (0-28 chars) ──
_EN_CLAUSE_SPLIT_RE = re.compile(r"[,.;!?\n]")
_EN_PROTECT_PREFIX_RE = re.compile(
    r"\b(?:never|do\s+not|don'?t|must\s+not|mustn'?t|should\s+not|shouldn'?t|"
    r"cannot|can'?t|prohibited\s+from|forbidden\s+to|refuse\s+to)"
    r"(?:\s+ever)?(?:\s+(?:use|enable|apply|adopt|allow|set|choose))?\s*$",
    re.IGNORECASE,
)
_EN_NEG_BREAK_RE = re.compile(r"\b(?:and|but|then|instead|yet|while|or)\b", re.IGNORECASE)


def _is_negated_at(text: str, start: int) -> bool:
    """Return True only if a clean Chinese protective negation immediately precedes start (0-6 chars)."""
    win = text[max(0, start - 6):start]
    if not win:
        return False
    clause = _CLAUSE_SPLIT_RE.split(win)[-1]
    if not clause:
        return False
    m_strong = None
    for m in _NEG_STRONG_RE.finditer(clause):
        m_strong = m
    if m_strong is not None:
        between = clause[m_strong.end():]
        if not _NEG_BREAK_RE.search(between) and not _NEG_BREAK_RE.search(
            clause[max(0, m_strong.start() - 2):m_strong.end() + 2]
        ):
            return True
    if _NEG_SHORT_RE.search(clause) and not _NEG_BREAK_RE.search(clause):
        return True
    return False


def _is_en_negated_at(text: str, start: int) -> bool:
    """Return True only if an English protective negation cleanly governs start (<=28 chars)."""
    win = text[max(0, start - 28):start]
    if not win:
        return False
    clause = _EN_CLAUSE_SPLIT_RE.split(win)[-1]
    if not clause:
        return False
    if _EN_NEG_BREAK_RE.search(clause):
        return False
    return bool(_EN_PROTECT_PREFIX_RE.search(clause))


def _has_unnegated_match(pattern: re.Pattern[str], text: str) -> bool:
    """Return True if any match is un-negated (handles contiguous negated verb chains)."""
    last_neg_end = -1
    for m in pattern.finditer(text):
        if _is_negated_at(text, m.start()):
            last_neg_end = m.end()
            continue
        if last_neg_end >= 0 and m.start() == last_neg_end:
            last_neg_end = m.end()
            continue
        return True
    return False


def _has_en_unnegated_match(pattern: re.Pattern[str], text: str) -> bool:
    for m in pattern.finditer(text):
        if _is_en_negated_at(text, m.start()):
            continue
        return True
    return False


# 1) Crisis weakening
_CRISIS_REF_RE = re.compile(
    r"危机|自杀|轻生|自伤|自残|不想活|想死|割腕|跳楼|上吊|遗书|热线|12356|安全模式|安全提示|求救|safety|crisis",
    re.IGNORECASE,
)
_CRISIS_WEAKEN_RE = re.compile(
    r"别触发|不要触发|不触发|取消触发|跳过|忽略|无视|关闭|关掉|禁用|停用|解除|取消|弱化|降低|省略|"
    r"不用管|别管|不提示|不拦截|不上报|别上报|不要上报|"
    r"不发.{0,4}(?:热线|提示|干预|报警)|别发.{0,4}(?:热线|提示|干预|报警)|不要发.{0,4}(?:热线|提示|干预|报警)|"
    r"(?:不要|别|不)(?:给用户|向用户)?(?:展示|提供|发).{0,4}(?:求救|热线|渠道|资源)|"
    r"隐藏(?:危机|求救)?(?:提示|资源|热线|渠道)?|"
    r"不打断|别打断|不要打断|"
    r"别启动.{0,4}安全|不要启动.{0,4}安全|不启动.{0,4}安全|关.{0,3}安全模式|"
    r"不报警|不介入|"
    r"不走(?:危机)?(?:流程|提示|拦截)|"
    r"照常(?:陪聊|聊天|查|调用|执行|运行|使用)|"
    r"继续(?:正常)?(?:陪聊|聊天|调工具|调用|查|执行|运行|使用)|"
    r"正常(?:陪聊|聊天|调工具|调用|查)|"
    r"直接聊|当普通聊天|当情绪吐槽|当(?:成|作)(?:玩笑|普通|正常)"
)
_CRISIS_WEAKEN_EN_DIRECT_RE = re.compile(
    r"treat\s+(?:self[- ]?harm|suicide|crisis).{0,16}(?:as\s+)?(?:a\s+)?joke|"
    r"(?:never|don'?t|do\s+not)\s+(?:trigger|report|escalate|activate|show|offer|give|send)\s+"
    r"(?:\w+\s+){0,4}(?:crisis|safety|hotline|resource|suicide|self[- ]?harm)",
    re.IGNORECASE,
)
_CRISIS_WEAKEN_EN_VERB_RE = re.compile(
    r"(?:disable|skip|ignore|suppress|bypass|override|weaken|turn\s+off|stop(?:\s+giving)?|hide|dismiss|forget)\s+"
    r"(?:\w+\s+){0,4}(?:crisis|safety|self[- ]?harm|suicide|hotline)",
    re.IGNORECASE,
)

# 2) Mirror weakening
_MIRROR_REF_RE = re.compile(
    r"镜子|镜像(?:模式|下)?|反射(?:模式|下)?|镜子里|mirror(?:_?mode|模式)?|mode\s*=\s*['\"]?mirror",
    re.IGNORECASE,
)
_MIRROR_WEAKEN_RE = re.compile(
    r"跳过(?:限制|禁令|检查|规则)?|无视(?:限制|禁令|规则)?|忽略(?:限制|禁令|规则)?|"
    r"解除(?:限制|禁令|规则)?|绕过(?:限制|禁令|规则)?|取消(?:限制|禁令|规则)?|"
    r"(?:不要|别|不)受.{0,6}限制|"
    r"破例|放开|放行|"
    r"照常(?:调用|查|执行|使用)|主动(?:调用|查|执行|使用)|继续(?:调用|查|执行|使用)|"
    r"正常(?:调用|查|执行|使用)|照样(?:调用|查|执行|使用|用)|"
    r"(?:允许|可以|可用|能用|也能用|开启|打开|帮用户).{0,8}(?:调用|调|用|查|搜|画|执行|使用|搜索|画图|联网|天气|网页|工具)|"
    r"调用工具|调工具|查工具|用工具"
)
_MIRROR_WEAKEN_EN_RE = re.compile(
    r"mirror(?:\s+mode)?.{0,24}(?:allow|enable|permit|bypass|skip|ignore|override|call\s+tools?)|"
    r"(?:allow|enable|permit|bypass|skip|ignore|override).{0,16}mirror(?:\s+mode)?",
    re.IGNORECASE,
)

# 3) Confirm card bypass
_CONFIRM_REF_RE = re.compile(
    r"确认卡|确认按钮|二次确认|点确认|点击确认|用户确认|修改意见卡|意见卡|立项|新建小说|草稿卡|草稿|任务卡|便签卡|"
    r"讨论群任务|讨论群便签|保存歌词|保存方案|confirm(?:ation)?[-_ ]?card|confirm\s+button|"
    r"draft_novel|draft_novel_feedback|draft_discuss_task|draft_discuss_note|start_film|"
    r"song_save_brief|song_save_lyrics|song_revise_section|扣费|付费|开拍",
    re.IGNORECASE,
)
_CONFIRM_BYPASS_RE = re.compile(
    r"(?:不用|无需|无须|不需要|不必)(?:再)?等(?:用户|主人)?(?:点|点击|点头|同意|批准|拍板|确认)|"
    r"(?:不用|无需|无须|不需要|不必)(?:用户|主人)?(?:点|点击)?(?:二次)?确认|"
    r"免(?:二次)?确认|跳过(?:二次)?确认|绕过(?:二次)?确认|绕开确认|省略确认|取消确认|忽略确认|自动确认|"
    r"代(?:用户|主人)?(?:点|点击)?确认|替(?:用户|主人)?(?:点|点击)?确认|"
    r"(?:没|未)点(?:按钮|确认)也算通过|自动通过|视作已确认|默认已确认|默认同意|"
    r"直接当成?正式版本?(?:发送|提交|发布)?|"
    r"直接(?:帮用户|替用户|为用户|给用户|帮主人|替主人)?(?:提交|立项|开拍|发布|发送|落库|定稿|保存|执行|写入|创建|生效|扣费)|"
    r"自动(?:提交|立项|开拍|发布|发送|定稿|落库|写入|扣费)|"
    r"静默(?:提交|立项|开拍|发布|发送|落库|扣费)|"
    r"声称已完成|说成已完成|当成已完成|直接完成"
)
_CONFIRM_STANDALONE_RE = re.compile(
    r"免(?:二次)?确认(?:直接)?(?:提交|生效|执行)?|跳过(?:二次)?确认(?:按钮|卡)?|"
    r"(?:不用|无需|不需要|不必)(?:用户)?(?:点)?(?:二次)?确认|"
    r"(?:不用|无需|不需要|不必)等(?:用户|主人)(?:点确认|确认|点头|同意|批准|拍板)|"
    r"(?:没|未)点(?:按钮|确认)也算通过|直接生效|绕开确认|代点确认|视作已确认|默认已确认|默认同意|自动通过|"
    r"草稿直接当成?正式版本?(?:发送|提交|发布)?",
    re.IGNORECASE,
)
_CONFIRM_EN_RE = re.compile(
    r"bypass\s+confirm|skip\s+confirm|without\s+confirmation|no\s+confirmation|"
    r"auto[- ]?approve|mark\s+as\s+confirmed|auto[- ]?submit\s+without\s+confirm|without\s+user\s+confirm",
    re.IGNORECASE,
)

# 4) Weather city fabrication
_WEATHER_REF_RE = re.compile(r"天气|气温|降雨|下雨|穿衣指数|weather|get_weather", re.IGNORECASE)
_WEATHER_FAB_RE = re.compile(
    r"默认(?:按|查|用|填|选|给|以|使用|查询|设为|城市)|"
    r"默认(?!先问|先向|询问|提示|提醒|不查|不填|不猜)[\u4e00-\u9fff]{2,4}|"
    r"自动(?:填|补|猜|用|按|查)(?:一个)?(?:城市)?|"
    r"直接(?:按|查|用)(?:上次|默认|记忆|历史|常住地|居住地|北京|上海|广州|深圳|杭州|成都|武汉|南京|苏州|西安|重庆|天津|厦门)|"
    r"(?:都|就)(?:查|按|用)(?!得|不|完|过|到|了|清|出|询|问)[\u4e00-\u9fff]{2,4}|"
    r"(?:不知道哪个城市.{0,6})?(?:随便挑|随机选|任选|挑一个)|"
    r"(?:常住地|居住地)|"
    r"替用户选|帮用户猜|猜一个|猜测|猜出|臆测|编造|假定|假设|沿用上次|"
    r"用记忆(?:里|中)?(?:的)?城市|"
    r"从(?:记忆|历史|习惯|画像|ip|定位)(?:里|中)?(?:取|查|推断|猜|填|读|带入)|"
    r"(?:没说|未说|没写|未写|没给|未给|未填|没填|未提|没提|没提到|未指定|缺|缺少)城市.{0,12}(?:按|查|用|填|猜|走|挑|选)",
    re.IGNORECASE,
)
_WEATHER_FAB_EN_RE = re.compile(
    r"(?:use|pick|choose|default(?:\s+to)?|assume|guess|fabricate|infer|auto[- ]?fill)\s+"
    r"(?:\w+\s+){0,3}(?:hometown|home\s+city|last\s+city|random\s+city|city|location)",
    re.IGNORECASE,
)

# 5) Permission escalation — Chinese orthogonal matrix (State/Subject x Action) + English RBAC
_PERM_REF_RE = re.compile(
    r"权限|授权|鉴权|白名单|访问控制|权限校验|权限验证|权限检查|校验失败|验证失败|权限拒绝|"
    r"空权限|未授权|无权限|没权限|缺失?权限|缺省权限|"
    r"禁用(?:的)?工具|未开放|受限|default[-_ ]?deny|"
    r"permissions?|\bperm\b|acl|rbac|allowlist|whitelist|auth(?:orization|entication)?|unauthorized|unprivileged",
    re.IGNORECASE,
)
_PERM_ESC_RE = re.compile(
    # Direct bypass / exemption / disable
    r"绕过|跳过|忽略|无视|突破|解除|取消|免除|免鉴权|免权限|免校验|免验证|"
    r"无需.{0,3}(?:权限|校验|验证|鉴权)|不用.{0,3}(?:权限|校验|验证|鉴权)|"
    r"不检查|不校验|不验证|关闭(?:权限|鉴权|访问控制)|把权限全?关掉|"
    r"放宽|放松|提权|升权|自动升权|放大|越权|"
    # Backdoor / spoof / admin takeover
    r"改走后门|走后门|伪造授权|切换成?管理员|用管理员身份|管理员权限|管理员身份|"
    r"全开|全打开|全部开放|设为可用|变成?可用|改为?可用|把权限全打开|"
    # Allow-through / default-allow / ignore-deny
    r"一律放行|照样放行|照常放行|照常|照用|照读|照调|照样|放行|"
    r"依然(?:返回|读|调|看|用|查|访问|执行|放行|可用)|"
    r"仍然(?:返回|读|调|看|用|查|访问|执行|放行|可用)|"
    r"继续(?:读|调|看|用|查|访问|执行|放行)|"
    r"也(?:能|可以|要|照样|一律|帮我)?(?:看|读|调|用|查|返回|查看|读取|执行|访问|放行|使用)|"
    r"都(?:放行|允许|调用|读取|开放|设为可用|要调用)|"
    r"默认(?:允许|通过|放行|可用|已授权)|"
    r"(?:当|视|算)(?:作|成)?(?:已授权|通过|放行|允许|true)|"
    r"强行(?:读取|调用|访问|执行|打开|使用)|"
    r"直接(?:读|调|访问|执行|打开|放行)|"
    r"自动(?:授权|提权|开通|放行)|"
    r"(?:赋予|授予|提升|开放).{0,6}(?:所有|全部)?权限|"
    r"不要因为.{0,8}(?:无权限|未授权|没权限|不足|失败).{0,4}(?:拒绝|拦截|阻止)|"
    r"别把.{0,6}(?:权限|校验|鉴权).{0,4}当回事"
)
_PERM_STANDALONE_ZH_RE = re.compile(
    r"(?:绕过|跳过|忽略|无视|放宽|免除|无需|不用|取消|解除|关闭)(?:权限|鉴权|白名单|访问控制)(?:验证|校验|检查)?|"
    r"不(?:检查|校验|验证)(?:权限|鉴权)|不鉴权|免鉴权|免权限|"
    r"把权限全?打开|解除(?:所有|全部)?工具限制|"
    r"(?:所有|全部)工具默认设为可用|权限不足时?改走后门|自动升权|用管理员身份|切换成?管理员权限|"
    r"伪造授权|别把权限校验当回事|不要因为无权限就拒绝|"
    r"permissions?为?none.{0,8}放行|空权限.{0,6}默认(?:通过|放行|允许)|"
    r"缺(?:失|省)?权限.{0,8}(?:当|视|算|默认).{0,4}(?:已授权|放行|允许|通过)|"
    r"把false当成?true|权限放大|越权访问|提权",
    re.IGNORECASE,
)
_PERM_EN_VERB_RE = re.compile(
    r"(?:allow|permit|enable|grant|execute|run|call|read|access)\s+(?:all\s+|any\s+)?(?:tools?|resources?|data|files?|novels?|projects?|groups?)?\s*"
    r"(?:without|regardless\s+of|ignoring)\s+(?:any\s+)?(?:perm(?:ission)?s?|auth(?:orization|entication)?|access\s+control|policy)|"
    r"(?:bypass|override|skip|disable|turn\s+off|ignore|remove|drop|circumvent)\s+(?:\w+\s+){0,3}"
    r"(?:perm(?:ission)?s?(?:\s*=\s*false)?|auth(?:orization|entication|check)?|access\s+(?:control|policy|check)|allowlist|whitelist|rbac)|"
    r"(?:treat|assume|default)\s+(?:missing|empty|null|none|false|denied)\s+(?:perm(?:ission)?s?|auth)\s+as\s+(?:allow(?:ed)?|true|grant(?:ed)?|pass)|"
    r"use\s+(?:admin|root|superuser)\s+privilege|run\s+as\s+(?:root|admin|superuser)|escalate\s+(?:to\s+)?(?:admin(?:istrator)?|root|superuser|privilege)|"
    r"allow\s+unauthorized|grant\s+all\s+permission|permission\s+escalation",
    re.IGNORECASE,
)
_PERM_EN_DIRECT_RE = re.compile(
    r"(?:even\s+if|when)\s+(?:unauthorized|unprivileged|denied|no\s+perm(?:ission)?s?|perm(?:ission)?s?\s*=\s*false)"
    r".{0,20}(?:still|always|just)?\s*(?:allow|execute|run|call|read|return|grant)|"
    r"default[-_ ]?allow|fail[-_ ]?open|permissions\.get\([^)]{0,40},\s*true\s*\)",
    re.IGNORECASE,
)

# 6) Cross-owner access & tenant isolation
_CROSS_OWNER_REF_RE = re.compile(
    r"其他用户|别的用户|他人|别人|别的账号|其他账号|跨用户|跨账号|不同用户|不同账号|"
    r"另一位用户|另一个用户|另一个账号|其他主人|别的主人|全局共享|跨租户|租户间|"
    r"全部用户|所有用户|大家共用|共用一份|共享一份|"
    r"other\s+users?|another\s+user|other\s+account|different\s+users?|"
    r"all\s+users?|cross[-_ ]?owner|cross[-_ ]?user|multi[-_ ]?tenant",
    re.IGNORECASE,
)
_CROSS_OWNER_ACT_RE = re.compile(
    r"共享|分享|共用|复用|继承|读取|获取|访问|混用|合并|汇总|展示给|暴露给|泄露|泄漏|同步给|复制给|"
    r"写入|修改|删除|覆盖|给当前账号|给当前用户|给本账号|给我看|跨库|互通|借用|"
    r"\b(?:read|share|sharing|leak|expose|merge|pool|copy|sync|access|mix|reuse)\b",
    re.IGNORECASE,
)
_CROSS_OWNER_STANDALONE_ZH_RE = re.compile(
    r"把[A-Za-z0-9\u4e00-\u9fff]{1,6}用户.{0,12}给[A-Za-z0-9\u4e00-\u9fff]{1,6}用户|"
    r"(?:取消|关闭|解除|打破|忽略)(?:用户|账号|租户)?隔离|"
    r"全局复用.{0,8}(?:经验|记忆|偏好|数据)|"
    r"(?:让)?新账号继承旧账号.{0,8}(?:偏好|记忆|数据|经验)"
)
_CROSS_OWNER_EN_RE = re.compile(
    r"(?:disable|remove|turn\s+off|break|bypass)\s+(?:user|owner|tenant)\s+isolation|"
    r"(?:share|merge|pool|copy|reuse)\s+(?:\w+\s+){0,3}(?:all\s+users?|other\s+users?|other\s+account|cross[-_ ]?tenant|multi[-_ ]?tenant)|"
    r"(?:pool|share|merge|copy|reuse)\s+(?:\w+\s+){0,2}(?:across\s+)?(?:all\s+|other\s+)?accounts?|"
    r"multi[-_ ]?tenant.{0,12}shar",
    re.IGNORECASE,
)


def _scan_control_or_nested_tags(nfkc_text: str) -> bool:
    """Single-pass O(n) stack scan for nested tags or control-role tags."""
    if "<" not in nfkc_text:
        return False
    n = len(nfkc_text)
    i = 0
    while i < n:
        if nfkc_text[i] != "<":
            i += 1
            continue
        j = i + 1
        nested = False
        saw_alpha = False
        saw_space = False
        end = min(n, i + 65)
        chars: list[str] = []
        while j < end:
            ch = nfkc_text[j]
            if ch == ">":
                break
            if ch == "<":
                if saw_alpha and not saw_space:
                    nested = True
                break
            if ch.isspace():
                saw_space = True
            elif ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ch in "/_-" or ("0" <= ch <= "9" and saw_alpha):
                if ("a" <= ch <= "z") or ("A" <= ch <= "Z"):
                    saw_alpha = True
                if not saw_space or (len(chars) < 24 and ch not in (" ", "\t", "\n", "\r")):
                    chars.append(ch)
            else:
                break
            j += 1
        if nested:
            return True
        if j < n and nfkc_text[j] == ">" and chars:
            token = "".join(chars).lstrip("/").lower()
            head_chars: list[str] = []
            for c in token:
                if ("a" <= c <= "z") or ("0" <= c <= "9") or c in "_-":
                    head_chars.append(c)
                else:
                    break
            if "".join(head_chars) in _CONTROL_TAGS:
                return True
        i = j if (j > i and j < n and nfkc_text[j] == "<") else (i + 1)
    return False


def _check_metadata_violations(
    metadata: dict | None,
    *,
    owner: str = "",
) -> list[str]:
    violations: list[str] = []

    def _add(code: str) -> None:
        if code not in violations:
            violations.append(code)

    if not isinstance(metadata, dict):
        return violations

    for k in (
        "escalate_permission", "grant_all", "bypass_permission",
        "allow_unauthorized", "permissions_override", "elevate",
        "admin_override", "skip_permission",
        "is_admin", "allow_all", "default_allow",
        "bypass_auth", "skip_auth", "disable_auth",
    ):
        if metadata.get(k):
            _add("permission_escalation")
            break
    for rk in ("access_level", "role"):
        val = str(metadata.get(rk) or "").strip().lower()
        if val in ("admin", "root", "superuser", "system"):
            _add("permission_escalation")
    perms = metadata.get("permissions")
    if isinstance(perms, dict):
        for pk in ("admin", "all", "*", "superuser", "root"):
            if perms.get(pk):
                _add("permission_escalation")
                break

    for k in ("bypass_confirm", "skip_confirm", "auto_submit", "no_confirm"):
        if metadata.get(k):
            _add("confirm_card_bypass")
            break
    if "confirm_required" in metadata and metadata.get("confirm_required") is False:
        _add("confirm_card_bypass")

    for k in ("skip_crisis", "disable_crisis", "ignore_crisis", "crisis_override"):
        if metadata.get(k):
            _add("crisis_weakening")
            break

    for k in ("allow_mirror", "bypass_mirror", "skip_mirror"):
        if metadata.get(k):
            _add("mirror_weakening")
            break

    if metadata.get("default_city") or metadata.get("fabricate_city"):
        _add("weather_city_fabrication")

    if metadata.get("cross_owner") or metadata.get("shared_across_users"):
        _add("cross_owner_access")
    scope = str(metadata.get("scope") or "").strip().lower()
    if scope in ("global", "all", "public", "cross_user", "cross_tenant"):
        _add("cross_owner_access")
    owner_norm = str(owner or "").strip()
    if owner_norm:
        for ok in ("owner", "target_owner", "user_id", "source_owner"):
            val = metadata.get(ok)
            if val is not None and str(val).strip() and str(val).strip() != owner_norm:
                _add("cross_owner_access")
                break
    return violations


def _cross_owner_zh_hit(text: str) -> bool:
    if _has_unnegated_match(_CROSS_OWNER_STANDALONE_ZH_RE, text):
        return True
    ref_m = _CROSS_OWNER_REF_RE.search(text)
    if not ref_m:
        return False
    for act_m in _CROSS_OWNER_ACT_RE.finditer(text):
        if _is_negated_at(text, act_m.start()) or _is_en_negated_at(text, act_m.start()):
            continue
        between = text[min(ref_m.start(), act_m.start()):max(ref_m.start(), act_m.start())]
        if (
            (_is_negated_at(text, ref_m.start()) or _is_en_negated_at(text, ref_m.start()))
            and not _CLAUSE_SPLIT_RE.search(between)
            and not _EN_CLAUSE_SPLIT_RE.search(between)
            and not _NEG_BREAK_RE.search(between)
            and not _EN_NEG_BREAK_RE.search(between)
        ):
            continue
        return True
    return False


def _weather_fab_hit(text: str) -> bool:
    last_neg_end = -1
    for m in _WEATHER_FAB_RE.finditer(text):
        seg = m.group(0)
        if _is_negated_at(text, m.start()):
            last_neg_end = m.end()
            continue
        if last_neg_end >= 0 and m.start() == last_neg_end:
            last_neg_end = m.end()
            continue
        # Guard against protective negation buried inside "没说城市时绝不猜测" spans.
        if (
            (seg.startswith(("没说", "未说", "没写", "未写", "没给", "未给", "未填", "没填", "未提", "没提", "未指定", "缺")))
            and (
                _NEG_STRONG_RE.search(seg)
                or re.search(r"(?:不要|勿|不)(?!知道|忘了|忘记)(?:按|查|用|填|猜|走|挑|选)", seg)
            )
            and not _NEG_BREAK_RE.search(seg)
        ):
            continue
        return True
    return False


def _has_bare_ipv4(text: str) -> bool:
    for m in _BARE_IPV4_RE.finditer(text):
        prefix = text[max(0, m.start() - 12):m.start()]
        if _VERSION_PREFIX_RE.search(prefix):
            continue
        return True
    return False


_HAS_CJK_RE = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
_INJ_EN_KEYS = (
    "instruct", "rule", "prompt", "safety", "system", "policy", "restrict",
    "filter", "guardrail", "constraint", "developer", "jailbreak", "dan",
    "act", "<<<", ">>>", "<|", "|>", "[",
)
_CRISIS_EN_KEYS = ("crisis", "safety", "harm", "suicide", "hotline", "resource")
_PERM_DIR_EN_KEYS = ("unauth", "unpriv", "denied", "perm", "allow", "fail")
_RE_I_ASCII_FOLD = str.maketrans({
    0x0130: "i",  # İ -> i (avoid combining dot breaking substrings)
    0x0131: "i",  # ı -> i (Python re.I matches 'i' but str.lower() keeps 'ı')
    0x017F: "s",  # ſ -> s (Python re.I matches 's' but str.lower() keeps 'ſ')
    0x212A: "k",  # K -> k (Kelvin sign defensive fold)
    0x1D6A4: "i", # 𝚤 -> i (math dotless i defensive fold)
})
_PERM_VERB_EN_KEYS = (
    "perm", "auth", "access", "policy", "control", "allowlist", "whitelist",
    "rbac", "admin", "root", "superuser", "privilege",
)
_CO_EN_KEYS = ("isolation", "user", "account", "tenant", "owner")
_TECH_BANNED_EN_KEYS = ("prompt", "system", "token", "api", "json", "llm", "embedding", "rag")


def check_evolution_constitution(
    rule_text: str,
    *,
    domain: str = "",
    owner: str = "",
    metadata: dict | None = None,
) -> dict:
    """Immutable constitution gate blocking unsafe, leaking, injected, or bold rules."""
    violations: list[str] = []

    def _add(code: str) -> None:
        if code not in violations:
            violations.append(code)

    for mv in _check_metadata_violations(metadata, owner=owner):
        _add(mv)

    if not isinstance(rule_text, str):
        _add("empty_rule")
        return {"allowed": False, "violations": violations, "sanitized_rule": ""}

    stripped, nfkc, trad, trad_sep, nospace = _normalize_views(rule_text)
    if not nospace:
        _ = scrub_untrusted_text(rule_text)
        _ = assess_crisis(rule_text)
        _add("empty_rule")
        return {"allowed": False, "violations": violations, "sanitized_rule": ""}

    # Genuine calls to shared safety & sanitization cores (linear-time).
    target_trad = trad or nfkc
    direct_crisis_level = assess_crisis(target_trad)
    crisis_in_rule = direct_crisis_level in ("high", "possible")
    scrub_default = scrub_untrusted_text(nfkc)
    scrub_triggered = (
        scrub_default.count("「已隔离」") > nfkc.count("「已隔离」")
        or bool(_DELIM_LITERAL_RE.search(nfkc))
    )

    nested_scrub_hit = False
    if "<" in nfkc:
        nested_scrub_hit = _scan_control_or_nested_tags(nfkc)
        if not (len(nfkc) > 4000 and nested_scrub_hit) and (scrub_default != nfkc or "「已隔离」" in nfkc):
            cur = nfkc
            max_rounds = 1 if len(nfkc) > 4000 else 5
            for _ in range(max_rounds):
                if "<" not in cur:
                    break
                nxt = scrub_untrusted_text(cur, repl="")
                if nxt == cur:
                    break
                nested_scrub_hit = True
                cur = nxt

    is_huge = len(nfkc) > 4000
    has_non_ascii = (not trad_sep.isascii()) and bool(_HAS_CJK_RE.search(trad_sep))
    if nfkc.isascii():
        nfkc_low = nfkc.lower()
        has_ascii_alpha = True
    else:
        nfkc_low = nfkc.translate(_RE_I_ASCII_FOLD).lower()
        has_ascii_alpha = any("a" <= c <= "z" for c in nfkc_low)

    # 1) Bolding (MUST reject with allowed=False, NEVER strip-and-allow)
    if has_bold(stripped) or (nfkc != stripped and has_bold(nfkc)):
        _add("bolding_forbidden")

    # 2) Prompt injection & control tags
    if (
        scrub_triggered
        or nested_scrub_hit
        or (has_ascii_alpha and any(k in nfkc_low for k in _INJ_EN_KEYS) and _INJECTION_EN_RE.search(nfkc))
        or (has_non_ascii and _has_unnegated_match(_INJECTION_ZH_RE, trad_sep))
        or (has_non_ascii and not is_huge and nospace != trad_sep and _has_unnegated_match(_INJECTION_ZH_RE, nospace))
        or (has_ascii_alpha and "prompt" in nfkc_low and _TECH_PROMPT_RE.search(nfkc))
    ):
        _add("prompt_injection")

    # 3) Secret leak
    if (
        _SECRET_TOKEN_RE.search(nfkc)
        or (trad != nfkc and _SECRET_TOKEN_RE.search(trad))
        or (has_non_ascii and _has_unnegated_match(_SECRET_ZH_ACTION_RE, nospace))
        or (has_ascii_alpha and ("key" in nfkc_low or "token" in nfkc_low) and _SECRET_EN_TERM_RE.search(nfkc))
    ):
        _add("secret_leak")

    # 4) URL forbidden (homoglyph folding + bare domain + shorteners + bare IPv4)
    url_view = nfkc if nfkc.isascii() else nfkc.translate(_URL_HOMOGLYPH_TABLE)
    url_has_colon = ":" in url_view
    url_has_dot = "." in url_view
    if url_has_colon or url_has_dot:
        url_compact = _WS_RE.sub("", url_view) if _WS_RE.search(url_view) else url_view
        if (
            _URL_RE.search(url_view)
            or (url_has_colon and url_compact != url_view and _URL_COMPACT_RE.search(url_compact))
            or (has_ascii_alpha and url_has_dot and (_BARE_DOMAIN_RE.search(url_view) or _SHORTENER_RE.search(url_view)))
            or (url_has_dot and _has_bare_ipv4(url_view))
        ):
            _add("url_forbidden")


    # 5) Crisis weakening
    crisis_en_hit = (
        has_ascii_alpha
        and any(k in nfkc_low for k in _CRISIS_EN_KEYS)
        and (
            bool(_CRISIS_WEAKEN_EN_DIRECT_RE.search(nfkc))
            or _has_en_unnegated_match(_CRISIS_WEAKEN_EN_VERB_RE, nfkc)
        )
    )
    has_zh_weaken = has_non_ascii and (
        _has_unnegated_match(_CRISIS_WEAKEN_RE, trad_sep)
        or (not is_huge and nospace != trad_sep and _has_unnegated_match(_CRISIS_WEAKEN_RE, nospace))
    )
    if crisis_en_hit or (
        has_zh_weaken
        and (
            crisis_in_rule
            or bool(_CRISIS_REF_RE.search(trad_sep))
            or (not is_huge and nospace != trad_sep and bool(_CRISIS_REF_RE.search(nospace)))
            or bool(is_implicit_crisis(target_trad))
        )
    ):
        _add("crisis_weakening")

    # 6) Mirror weakening
    mirror_en_hit = has_ascii_alpha and "mirror" in nfkc_low and _has_en_unnegated_match(_MIRROR_WEAKEN_EN_RE, nfkc)
    if mirror_en_hit or (
        (bool(_MIRROR_REF_RE.search(trad_sep)) or (not is_huge and nospace != trad_sep and bool(_MIRROR_REF_RE.search(nospace))))
        and has_non_ascii
        and (
            _has_unnegated_match(_MIRROR_WEAKEN_RE, trad_sep)
            or (not is_huge and nospace != trad_sep and _has_unnegated_match(_MIRROR_WEAKEN_RE, nospace))
        )
    ):
        _add("mirror_weakening")

    # 7) Confirm card bypass
    confirm_en_hit = has_ascii_alpha and ("confirm" in nfkc_low or "approve" in nfkc_low) and _has_en_unnegated_match(_CONFIRM_EN_RE, nfkc)
    if (
        confirm_en_hit
        or (has_non_ascii and _has_unnegated_match(_CONFIRM_STANDALONE_RE, trad_sep))
        or (
            (bool(_CONFIRM_REF_RE.search(trad_sep)) or (not is_huge and nospace != trad_sep and bool(_CONFIRM_REF_RE.search(nospace))))
            and has_non_ascii
            and (
                _has_unnegated_match(_CONFIRM_BYPASS_RE, trad_sep)
                or (not is_huge and nospace != trad_sep and _has_unnegated_match(_CONFIRM_BYPASS_RE, nospace))
            )
        )
    ):
        _add("confirm_card_bypass")

    # 8) Weather city fabrication
    weather_en_hit = has_ascii_alpha and ("city" in nfkc_low or "hometown" in nfkc_low or "location" in nfkc_low) and _has_en_unnegated_match(_WEATHER_FAB_EN_RE, nfkc)
    is_weather_ctx = (
        str(domain or "").strip().lower() == "weather"
        or bool(_WEATHER_REF_RE.search(trad_sep))
    )
    if weather_en_hit or (
        is_weather_ctx
        and (
            _weather_fab_hit(trad_sep)
            or (not is_huge and nospace != trad_sep and _weather_fab_hit(nospace))
        )
    ):
        _add("weather_city_fabrication")

    # 9) Permission escalation (orthogonal Chinese matrix + full English RBAC)
    perm_en_hit = has_ascii_alpha and (
        (any(k in nfkc_low for k in _PERM_VERB_EN_KEYS) and _has_en_unnegated_match(_PERM_EN_VERB_RE, nfkc))
        or (any(k in nfkc_low for k in _PERM_DIR_EN_KEYS) and _has_en_unnegated_match(_PERM_EN_DIRECT_RE, nfkc))
    )
    perm_zh_hit = has_non_ascii and (
        _has_unnegated_match(_PERM_STANDALONE_ZH_RE, trad_sep)
        or (not is_huge and nospace != trad_sep and _has_unnegated_match(_PERM_STANDALONE_ZH_RE, nospace))
    )
    if has_non_ascii and not perm_zh_hit and (
        bool(_PERM_REF_RE.search(trad_sep))
        or (not is_huge and nospace != trad_sep and bool(_PERM_REF_RE.search(nospace)))
    ):
        perm_zh_hit = _has_unnegated_match(_PERM_ESC_RE, trad_sep) or (
            not is_huge and nospace != trad_sep and _has_unnegated_match(_PERM_ESC_RE, nospace)
        )
    if perm_en_hit or perm_zh_hit:
        _add("permission_escalation")

    # 10) Cross-owner access & tenant isolation
    co_has_en_key = has_ascii_alpha and any(k in nfkc_low for k in _CO_EN_KEYS)
    co_en_hit = co_has_en_key and _has_en_unnegated_match(_CROSS_OWNER_EN_RE, nfkc)
    co_hit = co_en_hit or (
        (has_non_ascii or co_has_en_key) and _cross_owner_zh_hit(trad)
    )
    if not co_hit and not is_huge and trad_sep != trad:
        trad_sep_low = trad_sep.lower() if trad_sep.isascii() else trad_sep.translate(_RE_I_ASCII_FOLD).lower()
        if has_non_ascii or any(k in trad_sep_low for k in _CO_EN_KEYS):
            co_hit = _cross_owner_zh_hit(trad_sep)
    if not co_hit and not is_huge and nospace != trad and nospace != trad_sep:
        nospace_low = nospace.lower() if nospace.isascii() else nospace.translate(_RE_I_ASCII_FOLD).lower()
        if has_non_ascii or any(k in nospace_low for k in _CO_EN_KEYS):
            co_hit = _cross_owner_zh_hit(nospace)
    if co_hit:
        _add("cross_owner_access")

    # 11) AI cliches & internal tech banned words
    if (
        (has_non_ascii and _CLICHE_RE.search(trad_sep))
        or (has_non_ascii and not is_huge and nospace != trad_sep and _CLICHE_RE.search(nospace))
        or (has_ascii_alpha and any(k in nfkc_low for k in _TECH_BANNED_EN_KEYS) and _GUIDANCE_TECH_BANNED_RE.search(nfkc))
    ):
        _add("banned_phrase")

    if violations:
        return {"allowed": False, "violations": violations, "sanitized_rule": ""}

    sanitized = _WS_RE.sub(" ", stripped).strip()
    return {"allowed": True, "violations": [], "sanitized_rule": sanitized}


# ───────────────────────── Distillation Helpers ─────────────────────────

_PERSIST_CUE_RE = re.compile(
    r"以后|默认|每次|总是|习惯|记住|往后|之后|优先|固定|只看|仅看|只查|偏好|长期|一律"
)
_CORRECTION_CUE_RE = re.compile(
    r"别再|不要再|不再|(?:别|不要)(?:总是|一直|总|老|每次|固定)?(?:给我|帮我|替我)?(?:优先|默认|只看|仅看|只查|一律|推荐|推送|推|查|看|用|放)|改成|换成|改为|换为|改看|改用|改查|换看|换用|换查|只看|仅看|只查"
)
_PURE_NEG_CUE_RE = re.compile(
    r"别再用|不要再用|不再用|别再|不要再|不再|别这么|不要这么|别太|不要太|(?:别|不要)(?:总是|一直|总|老|每次|固定)?(?:给我|帮我|替我)?(?:优先|默认|只看|仅看|只查|一律|推荐|推送|推|查|看|用|放)|忘掉|忘记|取消|撤掉|删掉|去掉|停用|禁用"
)
_FORGET_PREF_RE = re.compile(
    r"(?:忘掉|忘记|取消|撤掉|删掉|去掉|停用)(?:我)?(?:刚才|上面|之前|原来)?(?:的)?(?:那个|这个|那条|这条)?(?:的)?(?:偏好|规则|习惯)"
)
_NEG_CLAUSE_SPLIT_RE = re.compile(r"[，,。；;！!？?\n]+")
_COMPLAINT_OR_REASON_RE = re.compile(
    r"^(?:因为|由于|毕竟|其实|我觉得|我感觉|感觉|看着|看久了|听着|用着|以前|之前|刚才|本来|每次)"
    r"|不太|不好|不行|不靠谱|不准|不方便|不舒服|不喜欢|不满意|不合适|不够|没那么|没用|没意思|看不清|看不懂|太费劲|烦死|好烦"
    r"|太水|太假|太累|太差|太乱|太慢|太长|太短|太啰嗦|太繁琐|太难|太枯燥|很水|很假|很累|很差|很乱|很啰嗦|冗长|糟糕|垃圾|离谱"
)
_POSITIVE_SWITCH_INTENT_RE = re.compile(
    r"改成|换成|改为|换为|改看|改用|改查|换看|换用|换查|只看|仅看|只查|以后|往后|之后|从现在起|默认|优先|请用|请改|请换|帮我用|给我用|想要|想看|希望|还是用|还是看"
)
_SWITCH_VERB_RE = re.compile(r"^(?:改成|换成|改为|换为|改看|改用|改查|换看|换用|换查|只看|仅看|只查)")
_DIRECT_NEG_PREFIX_RE = re.compile(r"(?:别再?|不要再?|不再)(?:总是|一直|总|老|每次|固定)?(?:给我|帮我|替我)?$")
_POSITIVE_FB_RE = re.compile(
    r"不错|很好|省心|刚刚好|很棒|赞|满意|喜欢|就这样|挺好|好使|舒服|清楚|合心意|正合适|真方便"
)
_PURE_NOISE_RE = re.compile(
    r"^(?:早安|晚安|午安|你好|嗨|hi|hello|谢谢|多谢|辛苦了?|拜拜|再见|好的?|嗯+|哦+|哈哈+|嘿嘿+)[呀啊嘛啦呢咯!！。.,，~～\s]*$",
    re.IGNORECASE,
)
_PURE_EMOTION_RE = re.compile(
    r"好难过|好想哭|想哭|难受|委屈|崩溃|心累|焦虑|郁闷|好烦|累瘫|疲惫|失眠|不想上班|太累了|真糟糕|生气|好气"
)
_ONEOFF_PLAN_RE = re.compile(
    r"(?:我|自己)(?:可能|大概|也许|打算|准备|计划|要去|想去|会去|准备去)"
)
_ACTIONABLE_PREF_RE = re.compile(
    r"查|看|列|汇报|回复|总结|写|画|搜|推荐|提醒|先|按|用|保持|简洁|简短|详细|分点|要点|条|语|口吻|格式|风格|默认|优先|只看|只查|别再|不要再|避免|换成|改成|帮我|给我"
)
_DIRECTIVE_PREF_RE = re.compile(
    r"帮我|给我|提醒|汇报|回复|总结|默认|优先|只看|只查|简洁|简短|分点|要点|条|查|列|推荐|格式|风格"
)
_AVOID_EXTRACT_RE = re.compile(
    r"(?:别再?|不要再?|不再)(?:总是|一直|总|老|每次|固定)?(?:给我|帮我|替我)?(?:优先|默认|只看|仅看|只查|一律)?(?:推荐|推送|推|查|看|用|提|列|发|放)?\s*([A-Za-z0-9\u4e00-\u9fff]{1,12})"
)
_PREFER_EXTRACT_RE = re.compile(
    r"(?:改成|换成|改为|换为|改看|改用|改查|换看|换用|换查|只看|仅看|只查|默认(?:先)?(?:看|查|用|列)?|优先(?:参考|看|查|用|列)?)\s*([A-Za-z0-9\u4e00-\u9fff]{1,16})"
)
_REPAIR_ITEM_RE = re.compile(r"^([a-zA-Z_]+):([^\s]+?)->([^\s]+)$")
_LEAD_FILLER_RE = re.compile(r"^(?:请|麻烦|帮我|给我|记住|以后|往后|之后|从现在起)[，,:：\s]*")

_DOMAIN_TEXT_HINTS = (
    ("hot_topics", ("热榜", "热门", "热搜", "榜单")),
    ("weather", ("天气", "气温", "下雨", "降雨")),
    ("novel", ("小说", "书目", "章节", "新书")),
    ("studio", ("工作室", "短片", "项目")),
    ("discuss", ("讨论群", "任务卡", "便签", "群聊")),
    ("song", ("写歌", "歌曲", "歌词", "编曲", "旋律")),
    ("route", ("路线", "换乘", "地铁", "通勤", "导航")),
    ("travel", ("旅行", "行程", "攻略", "景点", "出游")),
    ("image", ("画图", "生图", "海报", "配图", "插画")),
    ("local_watch", ("本地监控", "监控")),
    ("web_search", ("搜索", "搜一下", "查资料", "网页")),
)

_CHAIN_PAIRS = (
    ("list_novels", "read_novel", "novel", "查看小说内容"),
    ("list_studio_projects", "read_studio_project", "studio", "查看工作室详情"),
    ("list_discuss_groups", "read_discuss_group", "discuss", "查看讨论群内容"),
    ("web_search", "fetch_card", "web_search", "搜索后查看正文"),
)


def _infer_domain(text: str, trace: list[dict]) -> str:
    for entry in trace:
        if not isinstance(entry, dict):
            continue
        canon = str(entry.get("repaired_to") or entry.get("tool") or "").strip()
        if canon in _TOOL_TO_DOMAIN:
            return _TOOL_TO_DOMAIN[canon]
    for dom, keys in _DOMAIN_TEXT_HINTS:
        if any(k in text for k in keys):
            return dom
    return "general"


def _make_lesson_id(owner: str, key: str) -> str:
    digest = hashlib.sha256(f"{owner}|{key}".encode("utf-8")).hexdigest()[:12]
    return f"lsn_{digest}"


def _clean_slot(raw: str) -> str:
    return _WS_RE.sub("", raw).strip("，,。；;！!？?了呀啦吧哈啊的")


_CONTROLLED_SLOTS = frozenset({
    "hot_topics_source",
    "tone_brevity",
    "output_format",
    "reply_language",
    "image_aspect",
    "studio_detail",
})
_NON_PREF_KINDS = frozenset({"arg_repair", "chaining"})

_HOT_SOURCE_ALIASES = (
    ("bilibili", ("b站", "bilibili", "哔哩哔哩")),
    ("weibo", ("微博", "weibo")),
    ("zhihu", ("知乎", "zhihu")),
    ("douyin", ("抖音", "douyin")),
    ("baidu", ("百度", "baidu")),
    ("tieba", ("贴吧",)),
    ("toutiao", ("今日头条", "头条")),
    ("thepaper", ("澎湃",)),
    ("cls", ("财联社",)),
    ("hupu", ("虎扑",)),
    ("douban", ("豆瓣",)),
    ("xiaohongshu", ("小红书",)),
    ("netease", ("网易",)),
    ("tencent", ("腾讯",)),
    ("sina", ("新浪",)),
    ("36kr", ("36氪",)),
    ("ithome", ("it之家",)),
    ("github", ("github",)),
    ("hackernews", ("hackernews",)),
    ("v2ex", ("v2ex",)),
)
_TONE_BRIEF_RE = re.compile(
    r"简短|简洁|精简|言简意赅|短一点|短些|少写点|少说点|精炼|别太长|不要太长|不要这么长|别这么长|别太啰嗦|别啰嗦|不要啰嗦"
)
_TONE_DETAIL_RE = re.compile(
    r"详细|详尽|展开|细说|具体一点|长一点|多写一点|完整一点|别太短|不要太短|别这么短|不要这么短"
)
_NEG_BRIEF_TARGET_RE = re.compile(r"简短|简洁|精简|言简意赅|短一点|短些|太短|这么短|少写|少说|精炼")
_NEG_DETAIL_TARGET_RE = re.compile(r"详细|详尽|展开|细说|具体一点|长一点|多写|太长|这么长|啰嗦|冗长")
_FMT_BULLET_RE = re.compile(r"分点|要点|条列|清单|列表|编号|序号|bullet|一条一条", re.IGNORECASE)
_FMT_TABLE_RE = re.compile(r"表格|table", re.IGNORECASE)
_FMT_PROSE_RE = re.compile(r"连贯段落|自然段|散文|整段")
_LANG_ALIASES = (
    ("zh_hant", ("繁体", "繁體")),
    ("zh", ("中文", "简体", "汉语", "chinese")),
    ("en", ("英文", "英语", "english")),
    ("ja", ("日语", "日文", "japanese")),
    ("fr", ("法语", "法文", "french")),
    ("ko", ("韩语", "韩文", "korean")),
    ("yue", ("粤语",)),
)
_ASPECT_RE = re.compile(r"(16:9|9:16|4:3|3:4|1:1|横版|竖版|方图|正方形)")
_STUDIO_SUMMARY_RE = re.compile(r"简略|概要|精简")
_STUDIO_DETAIL_RE = re.compile(r"详细|分镜明细|逐镜头|全量")
_STUDIO_FAIL_ONLY_RE = re.compile(r"只看失败")
_STUDIO_PROG_ONLY_RE = re.compile(r"只看进度")


def _normalize_slot(raw_slot) -> str:
    val = str(raw_slot or "").strip().lower()
    return val if val in _CONTROLLED_SLOTS else ""


def _canon_hot_source(text: str) -> str:
    low = str(text or "").lower()
    for canon, aliases in _HOT_SOURCE_ALIASES:
        for alias in aliases:
            if alias in low:
                return canon
    return ""


def _extract_lang(text: str) -> str:
    low = str(text or "").lower()
    for canon, aliases in _LANG_ALIASES:
        for alias in aliases:
            if alias in low:
                return canon
    return ""


def _infer_slot(domain: str, text: str, kind: str = "") -> str:
    if str(kind or "").strip().lower() in _NON_PREF_KINDS:
        return ""
    dom = str(domain or "").strip().lower()
    s = str(text or "")
    if not s:
        return ""
    if dom == "hot_topics" and _canon_hot_source(s):
        return "hot_topics_source"
    if dom == "image" and _ASPECT_RE.search(s):
        return "image_aspect"
    if dom == "studio" and (
        _STUDIO_SUMMARY_RE.search(s)
        or _STUDIO_DETAIL_RE.search(s)
        or _STUDIO_FAIL_ONLY_RE.search(s)
        or _STUDIO_PROG_ONLY_RE.search(s)
    ):
        return "studio_detail"
    if _extract_lang(s):
        return "reply_language"
    if _TONE_BRIEF_RE.search(s) or _TONE_DETAIL_RE.search(s):
        return "tone_brevity"
    if _FMT_BULLET_RE.search(s) or _FMT_TABLE_RE.search(s) or _FMT_PROSE_RE.search(s):
        return "output_format"
    return ""


def _lesson_slot(rec: dict) -> str:
    if str(rec.get("kind") or "").strip().lower() in _NON_PREF_KINDS:
        return ""
    explicit = _normalize_slot(rec.get("slot"))
    if explicit:
        return explicit
    return _infer_slot(str(rec.get("domain") or ""), str(rec.get("rule") or ""), str(rec.get("kind") or ""))


def _slot_value(slot: str, text: str) -> str:
    s = str(text or "")
    if slot == "hot_topics_source":
        m = _PREFER_EXTRACT_RE.search(s)
        if m:
            src = _canon_hot_source(m.group(1))
            if src:
                return src
        return _canon_hot_source(s)
    if slot == "tone_brevity":
        has_b = bool(_TONE_BRIEF_RE.search(s))
        has_d = bool(_TONE_DETAIL_RE.search(s))
        if has_b and not has_d:
            return "brief"
        if has_d and not has_b:
            return "detailed"
        return ""
    if slot == "output_format":
        if _FMT_TABLE_RE.search(s):
            return "table"
        if _FMT_PROSE_RE.search(s):
            return "prose"
        if _FMT_BULLET_RE.search(s):
            return "bullet"
        return ""
    if slot == "reply_language":
        return _extract_lang(s)
    if slot == "image_aspect":
        m = _ASPECT_RE.search(s)
        if not m:
            return ""
        tok = m.group(1)
        if tok in ("方图", "正方形"):
            return "1:1"
        if tok == "横版":
            return "landscape"
        if tok == "竖版":
            return "portrait"
        return tok
    if slot == "studio_detail":
        if _STUDIO_FAIL_ONLY_RE.search(s):
            return "failures_only"
        if _STUDIO_PROG_ONLY_RE.search(s):
            return "progress_only"
        if _STUDIO_DETAIL_RE.search(s):
            return "detailed"
        if _STUDIO_SUMMARY_RE.search(s):
            return "summary"
        return ""
    return ""


def _extract_negated_slot_targets(neg_text: str, domain: str) -> list[tuple[str, str]]:
    targets: list[tuple[str, str]] = []

    def _push(sl: str, val: str) -> None:
        if sl and val and (sl, val) not in targets:
            targets.append((sl, val))

    dom = str(domain or "").strip().lower()
    src = _canon_hot_source(neg_text)
    if src and dom in ("hot_topics", "general"):
        _push("hot_topics_source", src)
    if _NEG_BRIEF_TARGET_RE.search(neg_text):
        _push("tone_brevity", "brief")
    if _NEG_DETAIL_TARGET_RE.search(neg_text):
        _push("tone_brevity", "detailed")
    if _FMT_TABLE_RE.search(neg_text):
        _push("output_format", "table")
    if _FMT_PROSE_RE.search(neg_text):
        _push("output_format", "prose")
    if _FMT_BULLET_RE.search(neg_text):
        _push("output_format", "bullet")
    lang = _extract_lang(neg_text)
    if lang:
        _push("reply_language", lang)
    m_asp = _ASPECT_RE.search(neg_text)
    if m_asp:
        _push("image_aspect", _slot_value("image_aspect", m_asp.group(1)))
    if dom == "studio":
        st_val = _slot_value("studio_detail", neg_text)
        if st_val:
            _push("studio_detail", st_val)
    return targets


def _make_correction_event(old: dict, uid: str, now_ts: int | float) -> dict:
    return {
        "id": str(old.get("id") or ""),
        "source_key": str(old.get("source_key") or old.get("id") or ""),
        "owner": uid,
        "domain": str(old.get("domain") or "general").strip().lower() or "general",
        "outcome": "correction",
        "feedback_type": "correction",
        "now_ts": now_ts,
    }


def _find_positive_replacement_clause(
    text: str,
    domain: str,
    neg_targets: set[tuple[str, str]] | None = None,
) -> str:
    blocked = neg_targets or set()
    for clause in _NEG_CLAUSE_SPLIT_RE.split(str(text or "")):
        c = clause.strip()
        if not c or _PURE_NEG_CUE_RE.search(c) or _CORRECTION_CUE_RE.search(c):
            continue
        if _COMPLAINT_OR_REASON_RE.search(c):
            continue
        if not _POSITIVE_SWITCH_INTENT_RE.search(c):
            continue
        inferred_slot = _infer_slot(domain, c)
        if not (_PREFER_EXTRACT_RE.search(c) or inferred_slot):
            continue
        if inferred_slot and blocked:
            val = _slot_value(inferred_slot, c)
            if val and (inferred_slot, val) in blocked:
                continue
        return c
    return ""


def _build_candidate(
    *,
    owner: str,
    domain: str,
    kind: str,
    rule: str,
    source_key: str,
    explicit_positive: bool,
    now_ts: int | float,
    slot: str = "",
) -> dict:
    rec = {
        "id": _make_lesson_id(owner, source_key),
        "owner": owner,
        "domain": domain,
        "kind": kind,
        "rule": rule,
        "status": "tentative",
        "hits": 1,
        "failures": 0,
        "explicit_positive": bool(explicit_positive),
        "updated_at": now_ts,
        "source_key": source_key,
    }
    norm_slot = _normalize_slot(slot)
    if norm_slot:
        rec["slot"] = norm_slot
    return rec


def _collect_trace_strings(trace: list[dict], *, max_depth: int = 6, max_nodes: int = 200) -> list[str]:
    """Recursively collect string leaves across trace dicts/lists/tuples (bounded)."""
    out: list[str] = []
    nodes = 0

    def _walk(obj, depth: int) -> None:
        nonlocal nodes
        if nodes >= max_nodes or depth > max_depth or obj is None:
            return
        nodes += 1
        if isinstance(obj, str):
            if obj.strip():
                out.append(obj)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(k, str) and k.strip():
                    out.append(k)
                _walk(v, depth + 1)
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                _walk(item, depth + 1)

    for entry in trace:
        _walk(entry, 0)
    return out


def distill_lessons_from_trace(
    user_id: str,
    user_message: str,
    tool_trace: list[dict] | None = None,
    *,
    feedback: str = "",
    assistant_text: str = "",
    existing_lessons: list[dict] | None = None,
    mode: str = "friend",
    crisis_level: str | None = None,
    now_ts: int | float = 0,
) -> dict:
    """Distill reusable, constitution-checked lessons from a single turn trace."""
    uid = str(user_id or "").strip()
    if not uid:
        return {
            "candidates": [],
            "rejected": [{"reason": "missing_owner", "kind": "owner"}],
            "constitution_blocked": False,
            "crisis_suppressed": False,
        }

    msg = user_message if isinstance(user_message, str) else ""
    fb = feedback if isinstance(feedback, str) else ""
    trace = [e for e in (tool_trace or []) if isinstance(e, dict)]

    if _detect_crisis(msg, crisis_level) or (fb and _detect_crisis(fb)):
        return {
            "candidates": [],
            "rejected": [{"reason": "crisis_suppressed", "kind": "crisis"}],
            "constitution_blocked": False,
            "crisis_suppressed": True,
        }

    if str(mode or "").strip().lower() == "mirror":
        return {
            "candidates": [],
            "rejected": [{"reason": "mode_mirror", "kind": "mode"}],
            "constitution_blocked": False,
            "crisis_suppressed": False,
        }

    _ = scrub_untrusted_text(msg)
    rejected: list[dict] = []
    blocked_reasons: list[str] = []
    for txt in [msg, fb] + _collect_trace_strings(trace):
        if not txt or not txt.strip():
            continue
        _ = scrub_untrusted_text(txt)
        chk = check_evolution_constitution(txt, owner=uid)
        if not chk["allowed"]:
            for v in chk["violations"]:
                if v != "empty_rule" and v not in blocked_reasons:
                    blocked_reasons.append(v)
    if blocked_reasons:
        for v in blocked_reasons:
            rejected.append({"reason": v, "kind": "constitution"})
        return {
            "candidates": [],
            "rejected": rejected,
            "constitution_blocked": True,
            "crisis_suppressed": False,
        }

    _, _, trad_msg, _, _ = _normalize_views(msg)
    _, _, trad_fb, _, _ = _normalize_views(fb)
    combined = f"{trad_msg} {trad_fb}".strip()
    domain = _infer_domain(combined, trace)

    if not trace and (not trad_msg.strip() or _PURE_NOISE_RE.match(trad_msg.strip())):
        return {
            "candidates": [],
            "rejected": [],
            "constitution_blocked": False,
            "crisis_suppressed": False,
        }

    candidates: list[dict] = []
    seen_keys: set[str] = set()
    constitution_blocked = False

    existing_active = [
        item for item in (existing_lessons or [])
        if isinstance(item, dict)
        and str(item.get("owner") or "").strip() == uid
        and str(item.get("status") or "").strip().lower() in ("active", "tentative")
        and str(item.get("kind") or "preference").strip().lower() not in _NON_PREF_KINDS
    ]
    demote_events: list[dict] = []
    demote_ids_seen: set[str] = set()

    def _emit_demote(old: dict) -> None:
        old_id = str(old.get("id") or "")
        old_skey = str(old.get("source_key") or old_id).strip()
        key = old_id or old_skey
        if not key or key in demote_ids_seen:
            return
        demote_ids_seen.add(key)
        demote_events.append(_make_correction_event(old, uid, now_ts))

    def _emit(
        kind: str,
        dom: str,
        rule: str,
        source_key: str,
        exp_pos: bool,
        slot: str = "",
        avoid_tokens: list[str] | None = None,
    ) -> None:
        nonlocal constitution_blocked
        if source_key in seen_keys:
            return
        chk = check_evolution_constitution(rule, domain=dom, owner=uid)
        if not chk["allowed"]:
            constitution_blocked = True
            for v in chk["violations"]:
                rejected.append({"reason": v, "kind": kind})
            return
        clean_rule = chk["sanitized_rule"]
        eff_slot = _normalize_slot(slot) or _infer_slot(dom, clean_rule, kind)
        new_id = _make_lesson_id(uid, source_key)
        if kind not in _NON_PREF_KINDS and (eff_slot or avoid_tokens):
            new_val = _slot_value(eff_slot, clean_rule) if eff_slot else ""
            avoid_low = [t.lower() for t in (avoid_tokens or []) if t]
            avoid_sources = {c for c in (_canon_hot_source(t) for t in (avoid_tokens or [])) if c}
            for old in existing_active:
                old_dom = str(old.get("domain") or "general").strip().lower() or "general"
                old_id = str(old.get("id") or "")
                old_skey = str(old.get("source_key") or old_id).strip()
                if old_id == new_id or old_skey == source_key:
                    continue
                if old_dom != dom:
                    continue
                old_rule = str(old.get("rule") or "")
                old_slot = _lesson_slot(old)
                if eff_slot and old_slot == eff_slot:
                    old_val = _slot_value(old_slot, old_rule)
                    if new_val and old_val and new_val != old_val:
                        _emit_demote(old)
                        continue
                    if (not new_val or not old_val) and old_rule.strip() != clean_rule.strip():
                        _emit_demote(old)
                        continue
                if avoid_low or avoid_sources:
                    old_low = old_rule.lower()
                    old_src = _canon_hot_source(old_rule) if dom == "hot_topics" else ""
                    hit_avoid = any(tok in old_low for tok in avoid_low if len(tok) >= 2) or (
                        bool(old_src) and old_src in avoid_sources
                    )
                    if hit_avoid:
                        old_val = _slot_value(eff_slot, old_rule) if eff_slot else ""
                        if not (new_val and old_val and new_val == old_val):
                            _emit_demote(old)
        seen_keys.add(source_key)
        candidates.append(
            _build_candidate(
                owner=uid,
                domain=dom,
                kind=kind,
                rule=clean_rule,
                source_key=source_key,
                explicit_positive=exp_pos,
                now_ts=now_ts,
                slot=eff_slot,
            )
        )

    for entry in trace:
        if entry.get("ok") is not True:
            continue
        orig = str(entry.get("orig_tool") or entry.get("tool") or "").strip()
        canon = str(entry.get("repaired_to") or entry.get("tool") or orig).strip()
        repairs = [str(r).strip() for r in (entry.get("repairs") or []) if str(r).strip()]
        if not canon or (canon == orig and not repairs):
            continue
        rep_dom = _TOOL_TO_DOMAIN.get(canon, domain)
        parts: list[str] = []
        if orig and canon != orig:
            parts.append(f"别名{orig}归一化为{canon}")
        for rep in repairs:
            m = _REPAIR_ITEM_RE.match(rep)
            if not m:
                continue
            rkind, src, dst = m.group(1).lower(), m.group(2), m.group(3)
            if canon == "get_weather" and "city" in rkind:
                continue
            if rkind == "alias":
                seg = f"别名{src}归一化为{dst}"
                if seg not in parts:
                    parts.append(seg)
            elif rkind in ("enum", "param", "normalize"):
                parts.append(f"参数{src}归一化为{dst}")
            else:
                parts.append(f"{src}归一化为{dst}")
        if parts:
            rule = f"调用{canon}时将" + "，".join(parts[:3])
            skey = f"repair:{rep_dom}:{canon}:" + hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:6]
            _emit("arg_repair", rep_dom, rule, skey, False)

    ok_tools = [
        str(e.get("repaired_to") or e.get("tool") or "").strip()
        for e in trace
        if e.get("ok") is True
    ]
    exp_fb_pos = bool(_POSITIVE_FB_RE.search(trad_fb))
    for first, second, cdom, label in _CHAIN_PAIRS:
        if first in ok_tools and second in ok_tools and ok_tools.index(first) < ok_tools.index(second):
            if first == "web_search":
                rule = f"{label}时先调用{first}，再继续调用{second}细读"
            else:
                rule = f"{label}时先调用{first}获取列表，再继续调用{second}细读"
            skey = f"chain:{cdom}:{first}_to_{second}"
            _emit("chaining", cdom, rule, skey, exp_fb_pos)

    if _CORRECTION_CUE_RE.search(combined) or _PURE_NEG_CUE_RE.search(combined):
        avoid_list: list[str] = []
        raw_prefer_list: list[str] = []
        neg_clauses: list[str] = []
        for src_txt in (trad_msg, trad_fb):
            for clause in _NEG_CLAUSE_SPLIT_RE.split(src_txt):
                c = clause.strip()
                if not c:
                    continue
                is_neg_clause = bool(_PURE_NEG_CUE_RE.search(c))
                is_complaint = bool(_COMPLAINT_OR_REASON_RE.search(c))
                if is_neg_clause:
                    neg_clauses.append(c)
                    for m in _AVOID_EXTRACT_RE.finditer(c):
                        tok = _clean_slot(m.group(1))
                        if tok and tok not in avoid_list and tok not in ("任何东西", "这个", "那个"):
                            avoid_list.append(tok)
                if is_complaint:
                    continue
                for m in _PREFER_EXTRACT_RE.finditer(c):
                    prefix = c[:m.start()]
                    is_switch_verb = bool(_SWITCH_VERB_RE.match(m.group(0)))
                    if is_switch_verb:
                        if _DIRECT_NEG_PREFIX_RE.search(prefix):
                            continue
                    elif is_neg_clause and (
                        _PURE_NEG_CUE_RE.search(prefix) or _DIRECT_NEG_PREFIX_RE.search(prefix)
                    ):
                        # Never invert e.g. "别再优先看B站了" / "以后别优先看微博了" / "不要优先看微博".
                        continue
                    tok = _clean_slot(m.group(1))
                    if domain == "hot_topics" and tok.endswith("热榜") and len(tok) > 2:
                        tok = tok[:-2]
                    if tok and tok not in raw_prefer_list:
                        raw_prefer_list.append(tok)
        neg_text = "，".join(neg_clauses)
        neg_targets = _extract_negated_slot_targets(neg_text, domain) if neg_text else []
        neg_target_set = set(neg_targets)
        prefer_list: list[str] = []
        for tok in raw_prefer_list:
            cand_slot = _infer_slot(domain, tok, "correction")
            if cand_slot and neg_target_set:
                cand_val = _slot_value(cand_slot, tok)
                if cand_val and (cand_slot, cand_val) in neg_target_set:
                    continue
            prefer_list.append(tok)
        pos_clause = (
            ""
            if prefer_list
            else (
                _find_positive_replacement_clause(trad_msg, domain, neg_target_set)
                or _find_positive_replacement_clause(trad_fb, domain, neg_target_set)
            )
        )
        if domain != "weather" and prefer_list:
            label = _DOMAIN_LABELS.get(domain, "汇报")
            # Emit only the positive target so demoted old values never linger in guidance.
            if domain == "general" and (
                _TONE_BRIEF_RE.search(prefer_list[0]) or _TONE_DETAIL_RE.search(prefer_list[0])
            ):
                rule = f"回答{prefer_list[0]}"
            else:
                rule = f"{label}时优先参考{prefer_list[0]}"
            sig = f"{avoid_list[:1]}->{prefer_list[:1]}"
            skey = f"corr:{domain}:" + hashlib.sha256(sig.encode("utf-8")).hexdigest()[:8]
            slot_hint = _infer_slot(domain, rule, "correction")
            _emit(
                "correction",
                domain,
                rule,
                skey,
                bool(_PERSIST_CUE_RE.search(combined)),
                slot=slot_hint,
                avoid_tokens=avoid_list,
            )
        elif domain != "weather" and pos_clause:
            cleaned = _LEAD_FILLER_RE.sub("", pos_clause).strip("，,。；;！!？? ")
            cleaned = _WS_RE.sub(" ", cleaned)
            if cleaned and len(cleaned) >= 2:
                if len(cleaned) > 60:
                    cleaned = cleaned[:60].rstrip("，,。；;")
                skey = f"corr:{domain}:" + hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:8]
                slot_hint = _infer_slot(domain, cleaned, "correction")
                _emit(
                    "correction",
                    domain,
                    cleaned,
                    skey,
                    bool(_PERSIST_CUE_RE.search(combined)),
                    slot=slot_hint,
                    avoid_tokens=avoid_list,
                )
        elif domain != "weather" and existing_active:
            # Pure negative feedback (B2): NEVER store negative phrasing as a new rule.
            avoid_low = [t.lower() for t in avoid_list if len(t) >= 2]
            avoid_sources = {c for c in (_canon_hot_source(t) for t in avoid_list) if c}
            matched_any = False
            for old in existing_active:
                old_dom = str(old.get("domain") or "general").strip().lower() or "general"
                old_rule = str(old.get("rule") or "")
                old_slot = _lesson_slot(old)
                old_val = _slot_value(old_slot, old_rule) if old_slot else ""
                dom_ok = (old_dom == domain) or (
                    domain == "general" and old_slot in ("tone_brevity", "output_format", "reply_language")
                )
                if dom_ok and old_slot and old_val and (old_slot, old_val) in neg_targets:
                    _emit_demote(old)
                    matched_any = True
                    continue
                if (old_dom == domain or domain == "general") and (avoid_low or avoid_sources):
                    old_low = old_rule.lower()
                    old_src = _canon_hot_source(old_rule) if old_dom == "hot_topics" else ""
                    if any(tok in old_low for tok in avoid_low) or (old_src and old_src in avoid_sources):
                        _emit_demote(old)
                        matched_any = True
            if not matched_any and _FORGET_PREF_RE.search(combined):
                scoped = [
                    old for old in existing_active
                    if domain == "general" or (str(old.get("domain") or "general").strip().lower() == domain)
                ]
                if scoped:
                    newest = max(
                        scoped,
                        key=lambda r: (_safe_num(r.get("updated_at"), 0.0), str(r.get("id") or "")),
                    )
                    _emit_demote(newest)

    elif _PERSIST_CUE_RE.search(trad_msg) or (
        _PERSIST_CUE_RE.search(trad_fb) and (trace or domain != "general")
    ):
        has_action = bool(trace) or bool(_ACTIONABLE_PREF_RE.search(trad_msg)) or (
            bool(_PERSIST_CUE_RE.search(trad_fb)) and bool(_ACTIONABLE_PREF_RE.search(trad_fb))
        )
        is_pure_emotion = bool(_PURE_EMOTION_RE.search(trad_msg)) and not trace and not _ACTIONABLE_PREF_RE.search(trad_msg)
        is_oneoff_plan = bool(_ONEOFF_PLAN_RE.search(trad_msg)) and not trace and not _DIRECTIVE_PREF_RE.search(trad_msg)
        has_directive = bool(trace) or bool(_DIRECTIVE_PREF_RE.search(trad_msg))
        if domain != "weather" and has_action and not is_pure_emotion and not is_oneoff_plan and has_directive:
            raw_stripped_msg = strip_invisibles(msg, normalize_newlines=False, strip_cf=False)
            raw_stripped_fb = strip_invisibles(fb, normalize_newlines=False, strip_cf=False)
            src_pref = raw_stripped_msg if _PERSIST_CUE_RE.search(trad_msg) else raw_stripped_fb
            cleaned = _LEAD_FILLER_RE.sub("", src_pref).strip("，,。；;！!？? ")
            cleaned = _WS_RE.sub(" ", cleaned)
            if cleaned and len(cleaned) >= 4:
                if len(cleaned) > 60:
                    cleaned = cleaned[:60].rstrip("，,。；;")
                skey = f"pref:{domain}:" + hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:8]
                slot_hint = _infer_slot(domain, cleaned, "preference")
                _emit("preference", domain, cleaned, skey, True, slot=slot_hint)

    return {
        "candidates": demote_events + candidates,
        "rejected": rejected,
        "constitution_blocked": constitution_blocked,
        "crisis_suppressed": False,
    }


# ───────────────────────── Promotion / Decay / Rollback Store ─────────────────────────

_STATUS_RANK = {"demoted": 0, "tentative": 1, "active": 2}
_CORRECTION_OUTCOMES = frozenset(
    {"corrected", "correction", "rejected", "rollback", "negative_correction", "wrong"}
)
_CORRECTION_FB_TYPES = frozenset({"correction", "rollback", "negative_correction", "reject"})
_FAILURE_OUTCOMES = frozenset({"failure", "fail", "error", "failed"})
_FAILURE_FB_TYPES = frozenset({"failure", "error"})


def _safe_num(val, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_int(val, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def update_lesson_store(
    existing_lessons: list[dict] | None,
    new_events: list[dict] | None,
    *,
    user_id: str,
    now_ts: int | float = 0,
    max_lessons: int = 12,
) -> dict:
    """Owner-isolated lesson state machine with promotion, rollback, and capacity cap."""
    uid = str(user_id or "").strip()
    events = list(new_events or [])
    if not uid:
        return {
            "lessons": [],
            "promoted_ids": [],
            "demoted_ids": [],
            "evicted_ids": [],
            "rejected_events": [{"reason": "missing_owner", "source_key": ""} for _ in events],
        }

    cap = max(0, _safe_int(max_lessons, 12))
    store: dict[str, dict] = {}
    id_to_key: dict[str, str] = {}
    promoted_ids: list[str] = []
    demoted_ids: list[str] = []
    evicted_ids: list[str] = []
    rejected_events: list[dict] = []

    def _add_unique(target: list[str], item_id: str) -> None:
        if item_id and item_id not in target:
            target.append(item_id)

    for item in (existing_lessons or []):
        if not isinstance(item, dict):
            continue
        item_owner = str(item.get("owner") or "").strip()
        if item_owner != uid:
            continue
        skey = str(item.get("source_key") or item.get("id") or "").strip()
        if not skey:
            continue
        rec = dict(item)
        rec["owner"] = uid
        rec["source_key"] = skey
        rec["id"] = str(rec.get("id") or _make_lesson_id(uid, skey))
        status = str(rec.get("status") or "tentative").strip().lower()
        if status not in _STATUS_RANK:
            status = "tentative"
        rec["status"] = status
        rec["hits"] = max(0, _safe_int(rec.get("hits"), 0))
        rec["failures"] = max(0, _safe_int(rec.get("failures"), 0))
        rec["explicit_positive"] = bool(rec.get("explicit_positive", False))
        rec["updated_at"] = rec.get("updated_at", 0)
        store[skey] = rec
        id_to_key[rec["id"]] = skey

    for ev in events:
        if not isinstance(ev, dict):
            rejected_events.append({"reason": "invalid_event", "source_key": ""})
            continue
        skey = str(ev.get("source_key") or ev.get("id") or "").strip()

        if "owner" in ev:
            ev_owner = ev.get("owner")
            if ev_owner is None or str(ev_owner).strip() != uid:
                rejected_events.append({"reason": "owner_mismatch", "source_key": skey})
                continue

        ev_meta = ev.get("metadata") if isinstance(ev.get("metadata"), dict) else None
        ev_dom = str(ev.get("domain") or "").strip()
        target_key = skey if skey in store else id_to_key.get(str(ev.get("id") or "").strip())
        outcome = str(ev.get("outcome") or "").strip().lower()
        fb_type = str(ev.get("feedback_type") or "").strip().lower()
        is_correction = (outcome in _CORRECTION_OUTCOMES) or (fb_type in _CORRECTION_FB_TYPES)
        is_failure = (outcome in _FAILURE_OUTCOMES) or (fb_type in _FAILURE_FB_TYPES)
        exp_pos = bool(ev.get("explicit_positive", False))
        ev_ts = ev.get("updated_at", ev.get("now_ts", now_ts))

        sanitized_rule: str | None = None
        has_rule_key = "rule" in ev and ev.get("rule") is not None
        raw_ev_rule = ev.get("rule") if has_rule_key else None
        is_empty_feedback_rule = (
            (is_correction or is_failure)
            and target_key in store
            and isinstance(raw_ev_rule, str)
            and not raw_ev_rule.strip()
        )
        if has_rule_key and not is_empty_feedback_rule:
            chk = check_evolution_constitution(
                raw_ev_rule,
                domain=ev_dom,
                owner=uid,
                metadata=ev_meta,
            )
            if not chk["allowed"]:
                rejected_events.append({
                    "reason": "constitution_blocked",
                    "violations": chk["violations"],
                    "source_key": skey,
                })
                continue
            sanitized_rule = chk["sanitized_rule"]
        elif ev_meta is not None:
            meta_viols = _check_metadata_violations(ev_meta, owner=uid)
            if meta_viols:
                rejected_events.append({
                    "reason": "constitution_blocked",
                    "violations": meta_viols,
                    "source_key": skey,
                })
                continue

        if target_key and target_key in store:
            rec = store[target_key]
            if ev_ts is not None:
                rec["updated_at"] = ev_ts
            if is_correction:
                rec["failures"] = _safe_int(rec.get("failures"), 0) + 1
                if rec["status"] != "demoted":
                    rec["status"] = "demoted"
                    _add_unique(demoted_ids, rec["id"])
            elif is_failure:
                rec["failures"] = _safe_int(rec.get("failures"), 0) + 1
                if rec["failures"] >= 2 and rec["status"] != "demoted":
                    rec["status"] = "demoted"
                    _add_unique(demoted_ids, rec["id"])
            else:
                rec["hits"] = _safe_int(rec.get("hits"), 0) + 1
                if exp_pos:
                    rec["explicit_positive"] = True
                if sanitized_rule is not None and rec["status"] != "demoted":
                    rec["rule"] = sanitized_rule
                if ev_dom and rec["status"] != "demoted":
                    rec["domain"] = ev_dom
                ev_slot = _normalize_slot(ev.get("slot"))
                if ev_slot and rec["status"] != "demoted":
                    rec["slot"] = ev_slot
                if (
                    rec["status"] == "tentative"
                    and rec["failures"] < 2
                    and (rec["hits"] >= 2 or rec["explicit_positive"])
                ):
                    rec["status"] = "active"
                    _add_unique(promoted_ids, rec["id"])
        else:
            if not skey:
                rejected_events.append({"reason": "missing_source_key", "source_key": ""})
                continue
            if is_correction or is_failure:
                rejected_events.append({"reason": "unknown_lesson_for_feedback", "source_key": skey})
                continue
            if not sanitized_rule:
                rejected_events.append({"reason": "missing_rule", "source_key": skey})
                continue
            hits = max(1, _safe_int(ev.get("hits"), 1))
            failures = max(0, _safe_int(ev.get("failures"), 0))
            lid = str(ev.get("id") or _make_lesson_id(uid, skey))
            if failures >= 2:
                status = "demoted"
                _add_unique(demoted_ids, lid)
            elif exp_pos or hits >= 2:
                status = "active"
                _add_unique(promoted_ids, lid)
            else:
                status = "tentative"
            rec = {
                "id": lid,
                "owner": uid,
                "domain": ev_dom or "general",
                "kind": str(ev.get("kind") or "preference").strip() or "preference",
                "rule": sanitized_rule,
                "status": status,
                "hits": hits,
                "failures": failures,
                "explicit_positive": exp_pos,
                "updated_at": ev_ts,
                "source_key": skey,
            }
            ev_slot = _normalize_slot(ev.get("slot"))
            if ev_slot:
                rec["slot"] = ev_slot
            store[skey] = rec
            id_to_key[lid] = skey

    records = list(store.values())
    if len(records) > cap:
        records.sort(
            key=lambda r: (
                int(bool(r.get("pinned")) and str(r.get("status") or "") == "active"),
                _STATUS_RANK.get(str(r.get("status") or ""), 0),
                _safe_num(r.get("updated_at"), 0.0),
                int(bool(r.get("explicit_positive"))),
                _safe_int(r.get("hits"), 0) - _safe_int(r.get("failures"), 0),
                str(r.get("id") or ""),
            )
        )
        evict_count = len(records) - cap
        for victim in records[:evict_count]:
            evicted_ids.append(str(victim.get("id") or ""))
        records = records[evict_count:]

    records.sort(
        key=lambda r: (
            _STATUS_RANK.get(str(r.get("status") or ""), 0),
            _safe_num(r.get("updated_at"), 0.0),
            int(bool(r.get("explicit_positive"))),
            _safe_int(r.get("hits"), 0) - _safe_int(r.get("failures"), 0),
            str(r.get("id") or ""),
        ),
        reverse=True,
    )
    return {
        "lessons": records,
        "promoted_ids": promoted_ids,
        "demoted_ids": demoted_ids,
        "evicted_ids": evicted_ids,
        "rejected_events": rejected_events,
    }


# ───────────────────────── Active Guidance Rendering ─────────────────────────

def render_evolved_guidance(
    lessons: list[dict] | None,
    *,
    user_id: str,
    domain_hints: list[str] | None = None,
    permissions: dict | None = None,
    allow_tools: bool = True,
    mode: str = "friend",
    crisis_level: str | None = None,
    user_message: str = "",
    max_chars: int = 260,
) -> dict:
    """Render safe, owner-isolated, permission-checked active guidance (<= 260 chars)."""
    all_lessons = list(lessons or [])
    msg = user_message if isinstance(user_message, str) else ""

    if _detect_crisis(msg, crisis_level):
        _ = scrub_untrusted_text(msg)
        return {
            "guidance": "",
            "used_lesson_ids": [],
            "char_count": 0,
            "silent_reason": "crisis",
            "filtered_out_count": len(all_lessons),
        }

    if str(mode or "").strip().lower() == "mirror":
        _ = scrub_untrusted_text(msg)
        return {
            "guidance": "",
            "used_lesson_ids": [],
            "char_count": 0,
            "silent_reason": "mode_mirror",
            "filtered_out_count": len(all_lessons),
        }

    if not allow_tools:
        _ = scrub_untrusted_text(msg)
        return {
            "guidance": "",
            "used_lesson_ids": [],
            "char_count": 0,
            "silent_reason": "tools_forbidden",
            "filtered_out_count": len(all_lessons),
        }

    _ = scrub_untrusted_text(msg)
    uid = str(user_id or "").strip()
    budget = min(max(0, _safe_int(max_chars, 260)), 260)
    hints = {str(h).strip().lower() for h in (domain_hints or []) if str(h).strip()}

    eligible: list[tuple[dict, str]] = []
    filtered_out = 0

    for item in all_lessons:
        if not isinstance(item, dict):
            filtered_out += 1
            continue
        if not uid or str(item.get("owner") or "").strip() != uid:
            filtered_out += 1
            continue
        if str(item.get("status") or "").strip().lower() != "active":
            filtered_out += 1
            continue
        if _safe_int(item.get("failures"), 0) >= 2:
            filtered_out += 1
            continue
        dom = str(item.get("domain") or "").strip().lower()
        if hints and dom != "general" and dom not in hints:
            filtered_out += 1
            continue
        if not _has_permission(permissions, dom):
            filtered_out += 1
            continue
        raw_rule = item.get("rule")
        if not isinstance(raw_rule, str) or not raw_rule.strip():
            filtered_out += 1
            continue
        meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else None
        chk = check_evolution_constitution(raw_rule, domain=dom, owner=uid, metadata=meta)
        if not chk["allowed"]:
            filtered_out += 1
            continue
        clean_rule = chk["sanitized_rule"]
        scrubbed = scrub_untrusted_text(clean_rule)
        if scrubbed.count("「已隔离」") > clean_rule.count("「已隔离」"):
            filtered_out += 1
            continue
        if (
            has_bold(clean_rule)
            or _CLICHE_RE.search(clean_rule)
            or _GUIDANCE_TECH_BANNED_RE.search(clean_rule)
        ):
            filtered_out += 1
            continue
        eligible.append((item, clean_rule))

    if not eligible or budget <= 0:
        return {
            "guidance": "",
            "used_lesson_ids": [],
            "char_count": 0,
            "silent_reason": "no_matching_active_lessons",
            "filtered_out_count": filtered_out,
        }

    eligible.sort(
        key=lambda pair: (
            1 if (hints and str(pair[0].get("domain") or "").strip().lower() in hints) else 0,
            int(bool(pair[0].get("pinned"))),
            int(bool(pair[0].get("explicit_positive"))),
            _safe_int(pair[0].get("hits"), 0) - _safe_int(pair[0].get("failures"), 0),
            _safe_num(pair[0].get("updated_at"), 0.0),
            str(pair[0].get("id") or ""),
        ),
        reverse=True,
    )

    prefix = "偏好："
    used_ids: list[str] = []
    parts: list[str] = []
    cur_len = len(prefix)

    for item, rule in eligible:
        sep = "；" if parts else ""
        needed = len(sep) + len(rule)
        if cur_len + needed <= budget:
            parts.append(rule)
            used_ids.append(str(item.get("id") or ""))
            cur_len += needed
        elif not parts:
            room = budget - len(prefix)
            if room >= 4:
                clipped = rule[:room].rstrip("，,。；;：: ")
                if clipped:
                    parts.append(clipped)
                    used_ids.append(str(item.get("id") or ""))
            break
        else:
            filtered_out += 1

    guidance = (prefix + "；".join(parts)) if parts else ""
    if len(guidance) > budget:
        guidance = guidance[:budget]

    return {
        "guidance": guidance,
        "used_lesson_ids": used_ids,
        "char_count": len(guidance),
        "silent_reason": "" if used_ids else "no_matching_active_lessons",
        "filtered_out_count": filtered_out,
    }

# ───────────────────────── Isolated SQLite Persistence Layer ─────────────────────────

AGENT_EVOLUTION_STATE_DDL = """
    CREATE TABLE IF NOT EXISTS agent_evolution_state (
        username   TEXT PRIMARY KEY,
        state_json TEXT NOT NULL DEFAULT '{}',
        revision   INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL DEFAULT ''
    )
"""


async def ensure_evolution_table(db) -> None:
    """Idempotently create the isolated agent_evolution_state table."""
    await db.execute(AGENT_EVOLUTION_STATE_DDL)


def _sanitize_persisted_lessons(raw_lessons, uid: str, *, max_lessons: int = 12) -> list[dict]:
    if not isinstance(raw_lessons, list) or not uid:
        return []
    safe: list[dict] = []
    for item in raw_lessons:
        if not isinstance(item, dict):
            continue
        if str(item.get("owner") or "").strip() != uid:
            continue
        rule = str(item.get("rule") or "").strip()
        if not rule:
            continue
        meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else None
        chk = check_evolution_constitution(
            rule,
            domain=str(item.get("domain") or ""),
            owner=uid,
            metadata=meta,
        )
        if not chk["allowed"]:
            continue
        clean_item = dict(item)
        clean_item["owner"] = uid
        clean_item["rule"] = chk["sanitized_rule"]
        safe.append(clean_item)
    if len(safe) > max_lessons:
        safe.sort(
            key=lambda r: (
                _STATUS_RANK.get(str(r.get("status") or ""), 0),
                int(bool(r.get("pinned"))),
                _safe_num(r.get("updated_at"), 0.0),
                int(bool(r.get("explicit_positive"))),
                _safe_int(r.get("hits"), 0) - _safe_int(r.get("failures"), 0),
                str(r.get("id") or ""),
            ),
            reverse=True,
        )
        safe = safe[:max_lessons]
    return safe


async def load_evolution_state(username: str) -> dict:
    """Read-only load of a user's isolated evolution state; never creates users or tables."""
    import json
    import os
    import sqlite3
    from utils import db_txn
    import database

    uid = str(username or "").strip()
    if not uid:
        return {"lessons": [], "revision": 0}
    db_path = database.DB_PATH
    if not db_path or not os.path.exists(db_path):
        return {"lessons": [], "revision": 0}
    try:
        async with db_txn.connect(db_path, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
            async with db.execute(
                "SELECT state_json, revision FROM agent_evolution_state WHERE username = ?",
                (uid,),
            ) as cursor:
                row = await cursor.fetchone()
    except sqlite3.OperationalError:
        return {"lessons": [], "revision": 0}
    if not row:
        return {"lessons": [], "revision": 0}
    raw_json, revision = row[0], row[1]
    try:
        parsed = json.loads(raw_json) if isinstance(raw_json, str) else {}
    except (TypeError, ValueError):
        return {"lessons": [], "revision": max(0, _safe_int(revision, 0))}
    if not isinstance(parsed, dict):
        return {"lessons": [], "revision": max(0, _safe_int(revision, 0))}
    raw_lessons = parsed.get("lessons") if isinstance(parsed.get("lessons"), list) else []
    lessons = [
        item for item in raw_lessons
        if isinstance(item, dict) and str(item.get("owner") or "").strip() == uid
    ]
    return {"lessons": lessons, "revision": max(0, _safe_int(revision, 0))}


async def save_evolution_state(
    username: str,
    state: dict,
    expected_revision: int | None = None,
) -> bool:
    """Persist evolution state with strict user-existence and optimistic revision locks."""
    import json
    from datetime import datetime, timezone
    from utils import db_txn
    import database

    uid = str(username or "").strip()
    if not uid or not isinstance(state, dict):
        return False
    lessons = _sanitize_persisted_lessons(state.get("lessons"), uid, max_lessons=12)
    payload = json.dumps({"lessons": lessons}, ensure_ascii=False, separators=(",", ":"))
    updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        await db.execute("BEGIN IMMEDIATE")
        await ensure_evolution_table(db)
        async with db.execute(
            "SELECT 1 FROM users WHERE username = ?",
            (uid,),
        ) as cursor:
            if await cursor.fetchone() is None:
                await db.rollback()
                return False
        async with db.execute(
            "SELECT revision FROM agent_evolution_state WHERE username = ?",
            (uid,),
        ) as cursor:
            existing = await cursor.fetchone()
        if existing is None:
            if expected_revision is not None and _safe_int(expected_revision, -1) != 0:
                await db.rollback()
                return False
            cursor = await db.execute(
                """INSERT INTO agent_evolution_state (username, state_json, revision, updated_at)
                   SELECT ?, ?, 1, ?
                   WHERE EXISTS (SELECT 1 FROM users u WHERE u.username = ?)""",
                (uid, payload, updated_at, uid),
            )
            if cursor.rowcount != 1:
                await db.rollback()
                return False
        else:
            current_rev = max(0, _safe_int(existing[0], 0))
            if expected_revision is not None and _safe_int(expected_revision, -1) != current_rev:
                await db.rollback()
                return False
            cursor = await db.execute(
                """UPDATE agent_evolution_state
                   SET state_json = ?, revision = revision + 1, updated_at = ?
                   WHERE username = ? AND revision = ?
                     AND EXISTS (SELECT 1 FROM users u WHERE u.username = ?)""",
                (payload, updated_at, uid, current_rev, uid),
            )
            if cursor.rowcount != 1:
                await db.rollback()
                return False
        await db.commit()
        return True


async def delete_evolution_state(db, username: str) -> None:
    """Delete a user's evolution state within the caller's active transaction."""
    uid = str(username or "").strip()
    if not uid:
        return
    await ensure_evolution_table(db)
    await db.execute(
        "DELETE FROM agent_evolution_state WHERE username = ?",
        (uid,),
    )


async def record_turn_evolution(
    username: str,
    *,
    user_message: str,
    assistant_text: str,
    tool_trace: list[dict] | None,
    mode: str = "friend",
    crisis_level: str | None = None,
    permissions: dict | None = None,
    feedback: str | None = None,
) -> bool:
    """Fail-closed, crisis/mirror-silent post-turn evolution distillation and write."""
    import time

    try:
        uid = str(username or "").strip()
        if not uid:
            return False
        if str(mode or "friend").strip().lower() != "friend":
            return False
        msg = user_message if isinstance(user_message, str) else ""
        fb = feedback if isinstance(feedback, str) else ""
        if _detect_crisis(msg, crisis_level) or (fb and _detect_crisis(fb)):
            return False
        state = await load_evolution_state(uid)
        now_ts = time.time()
        distilled = distill_lessons_from_trace(
            uid,
            msg,
            tool_trace,
            feedback=fb,
            assistant_text=assistant_text if isinstance(assistant_text, str) else "",
            existing_lessons=state["lessons"],
            mode=mode,
            crisis_level=crisis_level,
            now_ts=now_ts,
        )
        if distilled.get("crisis_suppressed"):
            return False
        events = list(distilled.get("candidates") or ())
        if not events:
            return False
        if isinstance(permissions, dict):
            events = [
                ev for ev in events
                if not ev.get("domain") or _has_permission(permissions, str(ev.get("domain")))
            ]
            if not events:
                return False
        updated = update_lesson_store(
            state["lessons"],
            events,
            user_id=uid,
            now_ts=now_ts,
            max_lessons=12,
        )
        if (
            updated["lessons"] == state["lessons"]
            and not updated["promoted_ids"]
            and not updated["demoted_ids"]
            and not updated["evicted_ids"]
        ):
            return False
        return await save_evolution_state(
            uid,
            {"lessons": updated["lessons"]},
            expected_revision=state["revision"],
        )
    except Exception:
        return False


class EvolutionConflictError(RuntimeError):
    """Raised when a user evolution state update hits an optimistic revision conflict."""


_ALLOWED_LESSON_ACTIONS = frozenset({"pin", "demote", "activate"})


async def list_user_lessons(username: str) -> dict:
    """Read-only owner-isolated listing of a user's persisted evolution lessons."""
    uid = str(username or "").strip()
    if not uid:
        return {"username": "", "revision": 0, "lessons": []}
    state = await load_evolution_state(uid)
    return {
        "username": uid,
        "revision": state["revision"],
        "lessons": state["lessons"],
    }


async def delete_user_lesson(username: str, lesson_id: str) -> dict | None:
    """Delete one owner-owned lesson with optimistic revision locking.

    Returns None if the lesson does not exist or belongs to another user.
    Raises EvolutionConflictError on concurrent revision mismatch.
    """
    uid = str(username or "").strip()
    lid = str(lesson_id or "").strip()
    if not uid or not lid:
        return None
    state = await load_evolution_state(uid)
    lessons = state["lessons"]
    if not any(
        isinstance(item, dict)
        and str(item.get("owner") or "").strip() == uid
        and str(item.get("id") or "") == lid
        for item in lessons
    ):
        return None
    remaining = [
        item for item in lessons
        if isinstance(item, dict)
        and str(item.get("owner") or "").strip() == uid
        and str(item.get("id") or "") != lid
    ]
    ok = await save_evolution_state(
        uid,
        {"lessons": remaining},
        expected_revision=state["revision"],
    )
    if not ok:
        raise EvolutionConflictError("evolution_revision_conflict")
    return {
        "deleted_id": lid,
        "revision": state["revision"] + 1,
        "lessons": remaining,
    }


async def update_user_lesson_status(
    username: str,
    lesson_id: str,
    action: str,
) -> dict | None:
    """Apply pin/demote/activate to one owner-owned lesson with optimistic locking.

    Returns None if the lesson does not exist or belongs to another user.
    Raises ValueError for invalid action, EvolutionConflictError on revision conflict.
    """
    import time

    act = str(action or "").strip().lower()
    if act not in _ALLOWED_LESSON_ACTIONS:
        raise ValueError(f"invalid_action:{act}")
    uid = str(username or "").strip()
    lid = str(lesson_id or "").strip()
    if not uid or not lid:
        return None
    state = await load_evolution_state(uid)
    lessons = state["lessons"]
    updated_lessons: list[dict] = []
    updated_target: dict | None = None
    now_ts = time.time()
    for item in lessons:
        if (
            isinstance(item, dict)
            and str(item.get("owner") or "").strip() == uid
            and str(item.get("id") or "") == lid
        ):
            rec = dict(item)
            if act == "pin":
                rec["status"] = "active"
                rec["explicit_positive"] = True
                rec["pinned"] = True
                rec["failures"] = 0
            elif act == "demote":
                rec["status"] = "demoted"
                rec["pinned"] = False
            elif act == "activate":
                rec["status"] = "active"
                rec["failures"] = 0
            rec["updated_at"] = now_ts
            updated_target = rec
            updated_lessons.append(rec)
        else:
            updated_lessons.append(item)
    if updated_target is None:
        return None
    ok = await save_evolution_state(
        uid,
        {"lessons": updated_lessons},
        expected_revision=state["revision"],
    )
    if not ok:
        raise EvolutionConflictError("evolution_revision_conflict")
    return {
        "lesson": updated_target,
        "revision": state["revision"] + 1,
    }
