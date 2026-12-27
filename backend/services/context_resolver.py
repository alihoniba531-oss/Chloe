"""多轮省略/指代消解与工作区 Pulse 焦点加权裁剪。

所有清洗与零加粗逻辑复用 `services.habit_memory` 与 `services.text_sanitizer`，
严禁跨账号泄露实体或突破 `max_chars` 预算。
"""
from __future__ import annotations

import math
import re

from services import text_sanitizer, unified_intent
from services.habit_memory import (
    _block_owner_ok,
    _clean_city_strict,
    _has_residual_control,
    _owner_ok,
    _strip_untrusted_blocks,
    sanitize_untrusted,
)
from services.text_sanitizer import (
    WHITESPACE_RE as _WHITESPACE_RE,
    strip_bold as _strip_bold,
    strip_invisibles as _strip_invisibles,
)


# ───────────────────────── 多轮省略与指代消解 ─────────────────────────

_COR_BRACKET_RE = re.compile(r"《([^》]{1,40})》|「([^」]{1,40})」|『([^』]{1,40})』|“([^”]{1,40})”")
_COR_COORD_SPLIT_RE = re.compile(r"\s*(?:还是|和|与|跟|及|以及|还有|或者|或|、|\/)\s*")
_COR_CLAUSE_RE = re.compile(r"[，,。；;\n]+")

_COR_NOVEL_CUES = (
    "小说", "书斋", "书名", "新书", "章节", "细纲", "大纲", "剧情", "主角",
    "续写", "继续写", "接着写", "翻到", "润色", "书呢", "书",
)
_COR_STUDIO_CUES = (
    "工作室", "短片", "分镜", "渲染", "画幅", "拍摄", "短片项目", "工作室项目",
    "片子", "镜头", "失败几个", "失败了几个", "跑完没", "烧了多少",
)
_COR_SONG_CUES = (
    "写歌", "写一首歌", "写首歌", "一首歌", "首歌", "新歌", "写首", "歌曲", "歌词",
    "歌名", "副歌", "主歌", "桥段", "预副歌", "尾声", "这首歌", "那首歌", "填词",
    "编曲", "押韵", "自检",
)
_COR_DISCUSS_CUES = (
    "讨论群", "群聊", "群组", "群里", "调研群", "评审群", "策划群", "协作群", "复盘群",
    "群呢", "发个意见", "提个建议", "插话", "纪要", "聊到哪",
)
_COR_WEATHER_CUES = (
    "天气", "气温", "温度", "下雨", "下雪", "冷不冷", "热不热", "冷吗", "热吗",
    "几度", "多少度", "带伞", "穿什么", "外套", "湿度", "空气", "雾霾", "刮风",
    "降温", "会下雨", "晴", "阴", "多云",
)

_COR_ENTITY_TAIL_RE = re.compile(
    r"(?:最新进展|看一下|怎么样|多少钱|进展|进度|状态|结果|费用|花费|成本|预算|"
    r"分镜|自检|歌词|意见|建议|消息|看看|如何|哪一个|哪一本|哪一首|哪个|哪本|哪首|"
    r"呢|吧|吗|一下|的|了|里|中)+$"
)

_COR_GUIDE = r"(?:叫|名为|叫做|是|[:：])?"
_COR_STUDIO_NAME_RE = re.compile(
    r"(?:工作室项目|短片项目|短片|项目)\s*" + _COR_GUIDE + r"\s*[《「『“\"]?"
    r"([\u4e00-\u9fffA-Za-z0-9_-]{2,24}?(?:\s*(?:还是|和|与|跟|、)\s*[\u4e00-\u9fffA-Za-z0-9_-]{2,24}?)*)"
    r"(?=[》」』”\"]?(?:最新进展|进度|状态|花费|花了|预算|成本|失败|渲染|分镜|画幅|怎么样|看一下|看看|如何|哪个|哪一个|的|吗|呢|$|\s|[，,。！？!?]))"
)
_COR_SONG_NAME_RE = re.compile(
    r"(?:写一?首歌|写首歌|写歌|歌曲|新歌|歌名)\s*" + _COR_GUIDE + r"\s*[《「『“\"]?"
    r"([\u4e00-\u9fffA-Za-z0-9_-]{2,24}?(?:\s*(?:还是|和|与|跟|、)\s*[\u4e00-\u9fffA-Za-z0-9_-]{2,24}?)*)"
    r"(?=[》」』”\"]?(?:最新进展|进度|状态|自检|歌词|副歌|主歌|桥段|押韵|编曲|第[一二三四五六七八九十\d]+段|看一下|看看|怎么样|哪一首|哪首|的|吗|呢|$|\s|[，,。！？!?]))"
)
_COR_DISCUSS_NAME_RE = re.compile(
    r"(?:讨论群|群聊|群组)\s*" + _COR_GUIDE + r"\s*[《「『“\"]?"
    r"([\u4e00-\u9fffA-Za-z0-9_-]{2,26}?(?:\s*(?:还是|和|与|跟|、)\s*[\u4e00-\u9fffA-Za-z0-9_-]{2,26}?)*)"
    r"(?=(?:最新进展|最新|进展|进度|状态|成果|意见|建议|纪要|看一下|看看|哪个|哪一个|的|里|中|$|\s|[，,。！？!?]))"
)
_COR_BARE_GROUP_RE = re.compile(
    r"(?:查看|看看|查一下|查|进|给|在|向)?([\u4e00-\u9fffA-Za-z0-9_-]{2,14}?(?:调研群|评审群|策划群|协作群|复盘群|讨论群))"
)
_COR_NOVEL_NAME_RE = re.compile(
    r"(?:(?:写|开|新建|创建)一?[本部位篇个][\u4e00-\u9fff]{0,6}?(?:小说|新书|故事)|小说|新书|书名)\s*" + _COR_GUIDE + r"\s*[《「『“\"]?"
    r"([\u4e00-\u9fffA-Za-z0-9_-]{2,24}?(?:\s*(?:还是|和|与|跟|、)\s*[\u4e00-\u9fffA-Za-z0-9_-]{2,24}?)*)"
    r"(?=[》」』”\"]?(?:最新进展|进度|状态|细纲|大纲|剧情|主角|第[一二三四五六七八九十\d]+章|看一下|看看|哪一本|哪本|的|吗|呢|$|\s|[，,。！？!?]))"
)
_COR_GENERIC_NAMES = frozenset({
    "那个", "这个", "刚才", "什么", "进度", "状态", "最新", "进展", "项目",
    "工作室", "短片", "讨论群", "群聊", "群组", "歌曲", "写歌", "小说", "书斋",
    "成果", "一个", "两个", "两本", "两首", "那本", "这本", "那首", "这首",
    "哪个", "它们", "各自", "对比", "比较", "看看", "看一下", "怎么样", "如何",
    "预算", "花费", "成本", "失败", "两者", "二者", "分别", "新歌", "新书",
})

_COR_COMPARE_RE = re.compile(
    r"两[个本首部]|俩|各自|它们|对比|比较|分别|二者|两者|哪个|哪一个|哪本|哪首|哪边|哪座城|哪个城市|哪个项目|哪个群"
)
_COR_SHORT_CITY_RE = re.compile(
    r"(?:^|[，,。；;]\s*)(?:那|那么|还有|再问下?|至于|换成|改成|再查|也查一下|也看看)?\s*"
    r"([\u4e00-\u9fff]{2,6}?)(?:呢|怎么样|如何|冷吗|热吗|下雨吗|下雪吗|几度|多少度)[？?！!。]*$"
)

_TOPIC_TO_ENTITY = {
    "weather": "city",
    "city": "city",
    "novel": "novel",
    "studio": "studio_project",
    "studio_project": "studio_project",
    "song": "song",
    "discuss": "discuss_group",
    "discuss_group": "discuss_group",
}


def _extract_bracket_titles(text: str) -> list[str]:
    out = []
    for m in _COR_BRACKET_RE.finditer(text):
        title = (m.group(1) or m.group(2) or m.group(3) or m.group(4) or "").strip()
        if title:
            out.append(title)
    return _dedup_keep_order(out)


def _trim_entity_name(raw: str) -> str:
    name = _strip_bold(sanitize_untrusted(raw, repl="")).strip()
    name = name.strip("《》「」『』“”\"' :：")
    name = re.sub(r"^(?:叫做|叫|名为|是)", "", name).strip()
    for _ in range(3):
        nxt = _COR_ENTITY_TAIL_RE.sub("", name).strip()
        if nxt == name or len(nxt) < 2:
            break
        name = nxt
    if len(name) < 2 or name in _COR_GENERIC_NAMES:
        return ""
    return name


def _dedup_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        cleaned = _strip_bold(sanitize_untrusted(item, repl="")).strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return out


def _split_named_candidates(raw: str) -> list[str]:
    out: list[str] = []
    parts = _COR_COORD_SPLIT_RE.split(raw) if any(sep in raw for sep in ("还是", "和", "与", "跟", "、", "或", "/")) else [raw]
    for part in parts:
        cleaned = _trim_entity_name(part)
        if cleaned:
            out.append(cleaned)
    return _dedup_keep_order(out)


def _extract_short_city_followup(text: str) -> str:
    m = _COR_SHORT_CITY_RE.search(text)
    if not m:
        return ""
    cand = m.group(1).strip()
    # 拒绝常见指代/时间/疑问残词误当城市
    if re.search(r"^(?:这|那|哪|它|你|我|他|她|明天|后天|昨天|前天|今晚|昨晚|周末|副歌|主歌|歌词|书|群|片子)", cand):
        return ""
    return _clean_city_strict(cand)


def _extract_cities_in_turn(text: str, *, allow_bare: bool = False) -> list[str]:
    m = re.search(
        r"(?:帮我查一下|帮我查|查询|查一下|查查|查|看看|对比一下|对比|比较|换成|再看看|再查|也查一下|也看看)?\s*"
        r"([\u4e00-\u9fff]{2,8}(?:\s*(?:还是|和|与|跟|及|以及|还有|或者|或|、|\/)\s*[\u4e00-\u9fff]{2,8})+)"
        r"(?=(?:的?(?:今天|明天|后天|大后天|周末|这周|下周)?(?:天气|气温|温度|下雨|下雪|冷不冷|热不热|冷吗|热吗|几度|哪个更冷|哪个更热|哪边更冷|哪边更热)|$|[，,。！？!?]))",
        text,
    )
    if m:
        parts = _COR_COORD_SPLIT_RE.split(m.group(1))
        cities = _dedup_keep_order([c for c in (_clean_city_strict(part) for part in parts) if c])
        if len(cities) >= 2:
            return cities
    wm = re.search(r"天气预报|(?<![今明后昨前])天气(?!温)|气温|温度|会不会下雨|会下雨吗|下雨|下雪|几度|多少度|冷不冷|热不热|冷吗|热吗|带伞|带不带伞|穿什么", text)
    if wm:
        before = re.split(r"[，,。！？!?；;：:\n]", text[:wm.start()])[-1]
        if any(sep in before for sep in ("还是", "和", "与", "跟", "、", "或", "/")):
            cands = _dedup_keep_order([c for c in (_clean_city_strict(p) for p in _COR_COORD_SPLIT_RE.split(before)) if c])
            if len(cands) >= 2:
                return cands
        single = _clean_city_strict(before)
        if single:
            return [single]
    m_cue = re.search(r"([\u4e00-\u9fff]{2,8})(?:冷吗|热吗|下雨了吗|下雪了吗|有雨吗|雾霾|刮风|降温)", text)
    if m_cue:
        c = _clean_city_strict(m_cue.group(1))
        if c:
            return [c]
    m_ast = re.match(r"^\s*([\u4e00-\u9fff]{2,6}?)(?:今天|明天|后天|现在|目前)?(?:晴|阴|多云|雨|雪|风|\d+\s*度)", text)
    if m_ast:
        c = _clean_city_strict(m_ast.group(1))
        if c:
            return [c]
    if allow_bare:
        short_c = _extract_short_city_followup(text)
        if short_c:
            return [short_c]
        m_bare = re.search(r"(?:换成|改成|也查一下|也看看|再查|看看|去|在)\s*([\u4e00-\u9fff]{2,6})(?:怎么样|呢|吧|吗|[，,。！？!?]|$)", text)
        if m_bare:
            c = _clean_city_strict(m_bare.group(1))
            if c:
                return [c]
    return []


def _extract_entities_from_clause(text: str, prev_topic: str = "") -> tuple[dict[str, list[str]], str]:
    found: dict[str, list[str]] = {}
    last_topic = ""
    brackets = _extract_bracket_titles(text)
    has_studio_project_header = bool(re.search(r"项目\s*(?:叫|名为|叫做|是|[:：])?\s*[《「『“\"]|(?:对比|比较)项目", text))
    has_studio = any(c in text for c in _COR_STUDIO_CUES) or has_studio_project_header
    has_song = any(c in text for c in _COR_SONG_CUES)
    has_discuss = any(c in text for c in _COR_DISCUSS_CUES)
    has_novel = any(c in text for c in _COR_NOVEL_CUES)
    has_weather = any(c in text for c in _COR_WEATHER_CUES) or bool(re.search(r"(?:晴|阴|多云|\d+\s*度)", text))

    if has_weather or prev_topic == "city":
        cities = _extract_cities_in_turn(text, allow_bare=(prev_topic == "city" and not (has_studio or has_song or has_discuss or has_novel)))
        if cities:
            found["city"] = cities
            last_topic = "city"

    if has_song:
        songs = list(brackets) if brackets else []
        if not songs:
            for m in _COR_SONG_NAME_RE.finditer(text):
                songs.extend(_split_named_candidates(m.group(1)))
        songs = _dedup_keep_order(songs)
        if songs:
            found["song"] = songs
            last_topic = "song"

    if has_studio and not found.get("song"):
        projs = list(brackets) if brackets else []
        if not projs:
            for m in _COR_STUDIO_NAME_RE.finditer(text):
                projs.extend(_split_named_candidates(m.group(1)))
        projs = _dedup_keep_order(projs)
        if projs:
            found["studio_project"] = projs
            last_topic = "studio_project"

    if has_discuss:
        groups = list(brackets) if brackets else []
        if not groups:
            for m in _COR_DISCUSS_NAME_RE.finditer(text):
                groups.extend(_split_named_candidates(m.group(1)))
        if not groups:
            for m in _COR_BARE_GROUP_RE.finditer(text):
                cand = _trim_entity_name(m.group(1))
                if cand:
                    groups.append(cand)
        groups = _dedup_keep_order(groups)
        if groups:
            found["discuss_group"] = groups
            last_topic = "discuss_group"

    if (has_novel or brackets) and not (found.get("song") or found.get("studio_project") or found.get("discuss_group")):
        novels = list(brackets) if brackets else []
        if not novels:
            for m in _COR_NOVEL_NAME_RE.finditer(text):
                novels.extend(_split_named_candidates(m.group(1)))
        novels = _dedup_keep_order(novels)
        if novels:
            found["novel"] = novels
            last_topic = "novel"

    return found, last_topic


def _extract_entities_from_turn(text: str, prev_topic: str = "") -> tuple[dict[str, list[str]], str]:
    clauses = [c.strip() for c in _COR_CLAUSE_RE.split(text) if c.strip()]
    if len(clauses) <= 1:
        return _extract_entities_from_clause(text, prev_topic=prev_topic)
    domain_hits = sum([
        any(c in text for c in _COR_STUDIO_CUES),
        any(c in text for c in _COR_SONG_CUES),
        any(c in text for c in _COR_DISCUSS_CUES),
        any(c in text for c in _COR_NOVEL_CUES),
        any(c in text for c in _COR_WEATHER_CUES),
    ])
    if domain_hits <= 1:
        return _extract_entities_from_clause(text, prev_topic=prev_topic)
    merged: dict[str, list[str]] = {}
    last_topic = ""
    cur_topic = prev_topic
    for clause in clauses:
        cfound, ctopic = _extract_entities_from_clause(clause, prev_topic=cur_topic)
        for etype, vals in cfound.items():
            merged[etype] = _dedup_keep_order(merged.get(etype, []) + vals) if etype in merged else vals
        if ctopic:
            last_topic = ctopic
            cur_topic = ctopic
    return merged, last_topic


def _detect_coref_target(text: str, last_topic: str, latest_candidates: dict[str, list[str]]) -> tuple[str, bool]:
    """Return (target_type_or_generic, wants_compare_or_plural)."""
    has_bracket = bool(_COR_BRACKET_RE.search(text))
    wants_multi = bool(_COR_COMPARE_RE.search(text))

    if re.search(
        r"^(?:那)?(?:明天|后天|大后天|今天|昨天|前天|昨晚|昨早|今晚|明晚|明早|周末|这周|下周|"
        r"周[一二三四五六日天末]|星期[一二三四五六日天末]|下午|晚上|早上|那座城|哪座城|哪座城市|那个城市|哪个城市|哪边|那里|那儿)?"
        r"(?:呢|怎么样|冷不冷|热不热|冷吗|热吗|下不下雨|会不会下雨|下雨吗|下雪吗|几度|多少度|带伞吗|气温|温度)?[？?！!。]*$",
        text,
    ) and not re.fullmatch(r"[？?！!。]*", text):
        if re.search(r"明天|后天|大后天|今天|昨天|前天|昨晚|昨早|今晚|明晚|明早|周末|这周|下周|周[一二三四五六日天末]|星期|冷|热|雨|雪|度|伞|气温|温度|那座城|哪座城|哪座城市|那个城市|哪个城市|哪边|那里|那儿", text):
            return "city", wants_multi

    if re.search(r"明天呢|后天呢|昨晚呢|冷不冷|热不热|冷吗|热吗|几度|多少度|下雨吗|下雪吗|会下雨|带伞|穿什么|外套|湿度|空气|雾霾|刮风|降温|哪边更冷|哪边更热|哪个更冷|哪个更热", text):
        wm = unified_intent._WEATHER_RE.search(text)
        before = text[:wm.start()] if wm else text
        if not _clean_city_strict(before):
            return "city", wants_multi

    if not has_bracket and re.search(r"这首歌|那首歌|这首呢?|那首呢?|刚才那首|两首歌|那两首|哪首|第[0-9一二三四五六七八九十]+段|副歌呢?|主歌呢?|歌词呢?|桥段|预副歌|尾声|前奏|间奏|押韵|编曲|自检|改短点|改长点", text):
        return "song", wants_multi
    if not has_bracket and re.search(r"刚才那个群|那个群呢?|这个群呢?|哪个群|群呢|该群|两个群|那两个群|群里|发个意见|提个意见|提个建议|插话|纪要|聊到哪|留个言|发个便签|看下成果", text):
        return "discuss_group", wants_multi
    if not has_bracket and re.search(r"那个项目呢?|这个项目呢?|该项目|刚才那个项目|哪个项目|两个项目|那两个项目|片子|镜头|第[0-9一二三四五六七八九十]+[镜集]|失败(?:了)?几个|跑完没|烧了多少|花了多少钱|花费多少|预算|成本|失败任务|渲染|分镜|画幅", text):
        return "studio_project", wants_multi
    if not has_bracket and re.search(r"这本呢?|那本呢?|哪本|本书|书呢|这部小说|那部小说|两本书|那两本|第[0-9一二三四五六七八九十百]+章|翻到第[0-9一二三四五六七八九十百]+章|下一章|上一章|最新一章|续写|继续写|接着写|改一下那本|再读一下|细纲|大纲|剧情|主角|润色", text):
        return "novel", wants_multi

    if not has_bracket and re.search(r"(?:^|[^其])它|^(?:那个|这个|那俩|这俩|它们|两者|二者|哪一个|哪个)(?:呢|怎么样|好|更好)?[？?！!。]*$", text):
        if re.search(r"失败|渲染|分镜|画幅|花费|预算|成本|镜头|片子|跑完|烧了", text) and latest_candidates.get("studio_project"):
            return "studio_project", wants_multi
        if re.search(r"写到哪|章|字数|细纲|大纲|剧情|主角|续写|润色|读", text) and latest_candidates.get("novel"):
            return "novel", wants_multi
        if re.search(r"副歌|主歌|歌词|唱|段|稿|押韵|编曲|自检", text) and latest_candidates.get("song"):
            return "song", wants_multi
        if re.search(r"成果|轮|意见|建议|留言|发言|便签|插话|纪要|聊到哪", text) and latest_candidates.get("discuss_group"):
            return "discuss_group", wants_multi
        return last_topic or "__generic__", wants_multi

    if re.fullmatch(r"(?:继续|接着|下一步|往下|继续吧|接着来|接着说|再看看|然后呢|之后呢|后续呢|(?:两者|二者)?(?:对比|比较)(?:一下)?|哪个好|哪一个|各自怎么样|分别怎么样)[吧呀呢。！!？?]*", text):
        return last_topic or "__generic__", wants_multi
    return "", wants_multi


def _build_clarification(cands: list[str]) -> str:
    shown = [_strip_bold(c) for c in cands[:3]]
    if len(shown) == 2:
        return f"你指的是「{shown[0]}」还是「{shown[1]}」？"
    return "你指的是" + "、".join(f"「{c}」" for c in shown[:-1]) + f"还是「{shown[-1]}」？"


def _rewrite_resolved(target: str, value: str, text: str) -> str:
    if target == "city":
        if "天气" not in text and re.search(r"明天|后天|大后天|今天|昨天|前天|昨晚|昨早|今晚|明晚|明早|周末|继续|接着", text):
            return f"{value}{text}天气"
        return f"{value} {text}"
    if target == "novel":
        return f"《{value}》 {text}"
    if target == "studio_project":
        return f"工作室项目{value} {text}"
    if target == "song":
        return f"写歌《{value}》 {text}"
    if target == "discuss_group":
        return f"讨论群{value} {text}"
    return f"{value} {text}"


def resolve_coreference(message, history, *, workspace_state=None) -> dict:
    text = message.strip() if isinstance(message, str) else ""
    unchanged = {
        "resolved_message": message if isinstance(message, str) else "",
        "resolved_entities": {},
        "needs_clarification": False,
        "clarification_question": "",
        "ambiguous": False,
    }
    if not text:
        return unchanged

    ws = workspace_state if isinstance(workspace_state, dict) else {}
    ws_owner = ws.get("owner") or ws.get("user_id")
    current_user = ws_owner if isinstance(ws_owner, str) and ws_owner.strip() else None

    latest_candidates: dict[str, list[str]] = {}
    recent_distinct: dict[str, list[str]] = {}
    last_turn_entities: list[tuple[str, str]] = []
    last_topic = ""

    if isinstance(history, list):
        for turn in history:
            if not isinstance(turn, dict):
                continue
            if current_user is not None and not _owner_ok(turn, current_user):
                continue
            role = turn.get("role")
            if role not in ("user", "assistant", None):
                continue
            raw_content = turn.get("content")
            if not isinstance(raw_content, str) or not raw_content.strip():
                continue
            # 澄清回显不覆盖多候选记录
            if role == "assistant" and raw_content.strip().startswith("你指的是") and "还是" in raw_content:
                continue
            clean_content = _strip_untrusted_blocks(raw_content).strip()
            if not clean_content:
                continue
            found, turn_topic = _extract_entities_from_turn(clean_content, prev_topic=last_topic)
            if found:
                flat: list[tuple[str, str]] = []
                for etype, vals in found.items():
                    if vals:
                        latest_candidates[etype] = vals
                        seen_list = recent_distinct.setdefault(etype, [])
                        for v in vals:
                            if v in seen_list:
                                seen_list.remove(v)
                            seen_list.append(v)
                            flat.append((etype, v))
                last_turn_entities = flat
            if turn_topic:
                last_topic = turn_topic

    ws_map = (
        ("city", ws.get("last_city")),
        ("novel", ws.get("last_novel")),
        ("studio_project", ws.get("last_studio_project")),
        ("song", ws.get("last_song")),
        ("discuss_group", ws.get("last_discuss_group")),
    )
    for etype, raw_val in ws_map:
        if etype in latest_candidates:
            continue
        if isinstance(raw_val, str) and raw_val.strip():
            cleaned = _strip_bold(sanitize_untrusted(raw_val, repl="")).strip()
            if cleaned:
                if etype == "city":
                    cleaned = _clean_city_strict(cleaned)
                if cleaned:
                    latest_candidates[etype] = [cleaned]
                    recent_distinct.setdefault(etype, []).append(cleaned)
        elif isinstance(raw_val, list):
            vals = _dedup_keep_order([str(v) for v in raw_val if isinstance(v, str)])
            if vals:
                latest_candidates[etype] = vals
                recent_distinct[etype] = list(vals)

    ws_topic_raw = ws.get("last_topic")
    if isinstance(ws_topic_raw, str):
        mapped = _TOPIC_TO_ENTITY.get(ws_topic_raw.strip().lower(), "")
        if mapped:
            last_topic = mapped

    # 短城市切换追问（如 "那上海呢" / "上海呢" / "北京怎么样"）：直接切向新城市，严禁错回溯旧城
    if last_topic == "city":
        switched_city = _extract_short_city_followup(text)
        if switched_city:
            return {
                "resolved_message": _strip_bold(f"{switched_city} 天气"),
                "resolved_entities": {"city": switched_city},
                "needs_clarification": False,
                "clarification_question": "",
                "ambiguous": False,
            }

    target, wants_multi = _detect_coref_target(text, last_topic, latest_candidates)
    if not target:
        return unchanged

    if target == "__generic__":
        if len(last_turn_entities) == 1:
            t, v = last_turn_entities[0]
            return {
                "resolved_message": _strip_bold(_rewrite_resolved(t, v, text)),
                "resolved_entities": {t: v},
                "needs_clarification": False,
                "clarification_question": "",
                "ambiguous": False,
            }
        if len(last_turn_entities) >= 2:
            cands = _dedup_keep_order([v for _, v in last_turn_entities])
            return {
                "resolved_message": text,
                "resolved_entities": {},
                "needs_clarification": True,
                "clarification_question": _strip_bold(_build_clarification(cands)),
                "ambiguous": True,
            }
        return unchanged

    cands = latest_candidates.get(target, [])
    history_cands = recent_distinct.get(target, [])
    if wants_multi and len(history_cands) >= 2:
        shown = history_cands[-3:]
        return {
            "resolved_message": text,
            "resolved_entities": {},
            "needs_clarification": True,
            "clarification_question": _strip_bold(_build_clarification(shown)),
            "ambiguous": True,
        }
    if len(cands) >= 2:
        return {
            "resolved_message": text,
            "resolved_entities": {},
            "needs_clarification": True,
            "clarification_question": _strip_bold(_build_clarification(cands)),
            "ambiguous": True,
        }
    if len(cands) == 1:
        val = _strip_bold(cands[0])
        return {
            "resolved_message": _strip_bold(_rewrite_resolved(target, val, text)),
            "resolved_entities": {target: val},
            "needs_clarification": False,
            "clarification_question": "",
            "ambiguous": False,
        }
    return unchanged




# ───────────────────────── Pulse 焦点加权与预算控制 ─────────────────────────

_PULSE_HEADER = "【工作区背景】"
_PULSE_DOMAINS = (
    ("novel", "novel", ("书斋", "小说", "书名", "细纲", "章节", "正文", "书", "novel")),
    ("studio", "studio", ("短片", "工作室", "分镜", "渲染", "项目", "画幅", "studio", "film")),
    ("discuss", "discuss_read", ("讨论群", "群聊", "群组", "成果", "调研", "进展", "群", "discuss")),
    ("song", "song", ("写歌", "歌曲", "歌词", "这首歌", "自检", "副歌", "主歌", "歌", "song")),
    ("local_watch", "local_watch", ("本机观察", "本地观察", "监控", "告警", "未读", "采集", "规则", "提醒", "watch")),
)
_WORKSPACE_ALIASES = {
    "novel": "novel",
    "books": "novel",
    "studio": "studio",
    "studio_projects": "studio",
    "film": "studio",
    "discuss": "discuss",
    "discuss_read": "discuss",
    "discuss_groups": "discuss",
    "groups": "discuss",
    "song": "song",
    "music": "song",
    "local_watch": "local_watch",
    "watch": "local_watch",
}


def _clean_pulse_val(val, max_len: int, default: str = "") -> str:
    if val is None:
        return default
    try:
        limit = int(max_len)
    except (TypeError, ValueError):
        limit = 0
    if limit <= 0:
        return default
    raw = str(val)
    cap = max(limit * 8, 4000)
    if len(raw) > cap:
        raw = raw[:cap]
    pre = _strip_bold(_strip_invisibles(raw))
    cleaned = text_sanitizer.clean_pulse_field(pre, limit, default)
    if _has_residual_control(cleaned, " "):
        cleaned = sanitize_untrusted(cleaned, repl=" ")
        cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    cleaned = _strip_bold(cleaned).strip()
    if len(cleaned) > limit:
        cleaned = _strip_bold(cleaned[:limit]).strip()
    return cleaned if cleaned else default


def _entry_owner_ok_strict(entry, current_user: str) -> bool:
    return _owner_ok(entry, current_user)


def _safe_int(val, default: int = 0) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        parsed = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed) or parsed < 0:
        return 0
    return int(parsed)


def _extract_pulse_section(domain: str, block, current_user: str) -> tuple[str, str, list[str], bool]:
    """Return (full_line, compact_line, titles_for_matching, has_attention)."""
    if not _block_owner_ok(block, current_user):
        return "", "", [], False

    if domain == "novel":
        raw = block.get("books") or block.get("items") or block.get("novels")
        if not isinstance(raw, list):
            return "", "", [], False
        items = [it for it in raw if _entry_owner_ok_strict(it, current_user)]
        if not items:
            return "", "", [], False
        titles = [_clean_pulse_val(it.get("title"), 40, "未命名") for it in items]
        first = items[0]
        t0 = titles[0]
        status = _clean_pulse_val(first.get("status"), 20)
        done = first.get("chapters_done")
        mx = first.get("max_chapters")
        parts = []
        if mx is not None and _safe_int(mx) > 0:
            parts.append(f"已写{_safe_int(done)}/{_safe_int(mx)}章")
        elif done is not None:
            parts.append(f"已写{_safe_int(done)}章")
        if status:
            parts.append(f"状态{status}")
        awaiting_plan = bool(first.get("awaiting_plan")) or status == "awaiting_plan"
        awaiting_review = bool(first.get("awaiting_review")) or status == "awaiting_review"
        if awaiting_plan:
            parts.append("等待确认细纲")
        if awaiting_review:
            parts.append("等待确认新章")
        attn = bool(awaiting_plan or awaiting_review)
        full = f"书斋：「{t0}」" + (("，" + "，".join(parts)) if parts else "")
        compact = f"书斋：「{t0[:20]}」" + (f"，{status}" if status else "")
        return full, compact, titles, attn

    if domain == "studio":
        raw = block.get("projects") or block.get("items")
        items = [it for it in raw if _entry_owner_ok_strict(it, current_user)] if isinstance(raw, list) else []
        failed = _safe_int(block.get("failed_jobs")) if "failed_jobs" in block else sum(_safe_int(it.get("failed_jobs")) for it in items)
        spent_raw = block.get("spent_cny")
        spent = None
        if not isinstance(spent_raw, bool) and spent_raw is not None:
            try:
                sp_val = float(spent_raw)
                if math.isfinite(sp_val) and sp_val >= 0:
                    spent = int(sp_val) if sp_val.is_integer() else round(sp_val, 2)
            except (TypeError, ValueError):
                spent = None
        titles = [_clean_pulse_val(it.get("title"), 40, "未命名") for it in items]
        if items:
            first = items[0]
            t0 = titles[0]
            parts = []
            aspect = first.get("aspect")
            if aspect in (None, ""):
                aspect = first.get("aspect_ratio")
            if aspect not in (None, ""):
                cleaned_aspect = _clean_pulse_val(aspect, 20)
                if cleaned_aspect:
                    parts.append(f"画幅 {cleaned_aspect}")
            if failed > 0:
                parts.append(f"失败任务{failed}")
            if spent is not None:
                parts.append(f"花费{spent}元")
            full = f"短片工作室：「{t0}」" + (("，" + "，".join(parts)) if parts else "")
            compact = f"短片：「{t0[:18]}」" + (f"，失败{failed}" if failed > 0 else "")
        elif failed > 0:
            full = f"短片工作室：失败任务{failed}"
            compact = f"短片：失败{failed}"
        else:
            return "", "", [], False
        return full, compact, titles, failed > 0

    if domain == "discuss":
        raw = block.get("groups") or block.get("items")
        if not isinstance(raw, list):
            return "", "", [], False
        items = [it for it in raw if _entry_owner_ok_strict(it, current_user)]
        if not items:
            return "", "", [], False
        titles = [_clean_pulse_val(it.get("title"), 40, "未命名") for it in items]
        first = items[0]
        t0 = titles[0]
        parts = []
        rnd = first.get("round")
        mx = first.get("max_rounds")
        if rnd is not None and mx is not None and _safe_int(mx) > 0:
            parts.append(f"第 {_safe_int(rnd)}/{_safe_int(mx)} 轮")
        elif rnd is not None:
            parts.append(f"第 {_safe_int(rnd)} 轮")
        status = _clean_pulse_val(first.get("status"), 20)
        if status:
            parts.append(f"状态{status}")
        unread_done = first.get("unread_done") is True or first.get("status") == "done"
        if unread_done:
            parts.append("待查看成果")
        full = f"讨论群：「{t0}」" + (("，" + "，".join(parts)) if parts else "")
        compact = f"讨论群：「{t0[:18]}」" + ("，待看" if unread_done else "")
        return full, compact, titles, unread_done

    if domain == "song":
        proj = block.get("project") if isinstance(block.get("project"), dict) else block
        if not _entry_owner_ok_strict(proj, current_user):
            return "", "", [], False
        title = _clean_pulse_val(proj.get("title"), 40, "")
        if not title:
            return "", "", [], False
        rev = _safe_int(proj.get("lyrics_revision", proj.get("revision", 0)))
        errs = proj.get("errors")
        warns = proj.get("warnings")
        err_n = len(errs) if isinstance(errs, (list, tuple)) else _safe_int(errs)
        warn_n = len(warns) if isinstance(warns, (list, tuple)) else _safe_int(warns)
        status = _clean_pulse_val(proj.get("status"), 20)
        status_text = status or "还没有生成记录"
        full = f"写歌：「{title}」 第 {rev} 稿，自检 问题 {err_n} 个，提醒 {warn_n} 条，最近生成 {status_text}"
        compact = f"写歌：「{title[:18]}」第{rev}稿，问题{err_n}提醒{warn_n}"
        return full, compact, [title], err_n > 0

    if domain == "local_watch":
        active = _safe_int(block.get("active_rules"))
        raw_unread = block.get("unread_alerts")
        if isinstance(raw_unread, list):
            unread = sum(1 for a in raw_unread if _entry_owner_ok_strict(a, current_user))
        else:
            unread = _safe_int(raw_unread)
        raw_cap = block.get("capture_issues")
        capture = sum(1 for c in raw_cap if _entry_owner_ok_strict(c, current_user)) if isinstance(raw_cap, list) else _safe_int(raw_cap)
        summary_raw = ""
        latest = block.get("latest_alert")
        if isinstance(latest, dict) and _entry_owner_ok_strict(latest, current_user):
            summary_raw = latest.get("summary") or latest.get("text") or ""
        elif isinstance(latest, str):
            summary_raw = latest
        if not summary_raw:
            summary_raw = block.get("latest_summary") or block.get("latest_alert_summary") or ""
        summary = _clean_pulse_val(summary_raw, 80) if summary_raw else ""
        if not (active or unread or capture or summary):
            return "", "", [], False
        full = f"本机观察：启用规则 {active} 条，未读提醒 {unread} 条，采集异常 {capture} 条" + (f"，最近告警：{summary}" if summary else "")
        compact = f"本机观察：未读{unread}异常{capture}" + (f"，{summary[:24]}" if summary else "")
        return full, compact, [summary] if summary else [], (unread > 0 or capture > 0)

    return "", "", [], False


def build_focused_pulse(
    snapshot,
    *,
    current_user,
    query="",
    active_workspace=None,
    mode="friend",
    crisis=False,
    forbid_tools=False,
    permissions=None,
    max_chars=450,
) -> str:
    if crisis or mode != "friend" or forbid_tools:
        return ""
    if not isinstance(current_user, str) or not current_user.strip():
        return ""
    if not isinstance(snapshot, dict) or not isinstance(permissions, dict):
        return ""
    try:
        budget = int(max_chars)
    except (TypeError, ValueError):
        return ""
    if budget <= 0 or budget < len(_PULSE_HEADER):
        return ""

    q_text = query.lower() if isinstance(query, str) else ""
    active_norm = _WORKSPACE_ALIASES.get(str(active_workspace).strip().lower(), "") if active_workspace else ""

    ranked = []
    for idx, (domain, perm_key, keywords) in enumerate(_PULSE_DOMAINS):
        if permissions.get(perm_key) is not True:
            continue
        full, compact, titles, has_attn = _extract_pulse_section(domain, snapshot.get(domain), current_user)
        if not full:
            continue
        is_active = 1 if domain == active_norm else 0
        title_hit = any(t and t[:4].lower() in q_text for t in titles if len(t) >= 2) if q_text else False
        kw_hit = any(kw in q_text for kw in keywords) if q_text else False
        q_score = 2 if title_hit else (1 if kw_hit else 0)
        score = (is_active, q_score, 1 if has_attn else 0, -idx)
        ranked.append((score, full, compact))

    if not ranked:
        return ""

    ranked.sort(key=lambda row: row[0], reverse=True)
    full_lines = [row[1] for row in ranked]
    compact_lines = [row[2] for row in ranked]

    full_out = _PULSE_HEADER + "\n" + "\n".join(full_lines)
    if len(full_out) <= budget:
        return _strip_bold(full_out)

    compact_out = _PULSE_HEADER + "\n" + "\n".join(compact_lines)
    if len(compact_out) <= budget:
        return _strip_bold(compact_out)

    result = _PULSE_HEADER
    for i, line in enumerate(compact_lines):
        cand = result + "\n" + line
        if len(cand) <= budget:
            result = cand
            continue
        remaining = budget - len(result) - 1
        if remaining > 0 and i == 0:
            result = result + "\n" + line[:remaining]
        break
    result = _strip_bold(result)
    return result[:budget] if len(result) > budget else result




def prioritize_workspace_pulse(
    snapshot,
    *,
    current_user,
    query="",
    active_workspace=None,
    mode="friend",
    crisis=False,
    forbid_tools=False,
    permissions=None,
    max_chars=450,
) -> str:
    """Focus-weighted, owner-isolated Workspace Pulse builder honoring max_chars."""
    return build_focused_pulse(
        snapshot,
        current_user=current_user,
        query=query,
        active_workspace=active_workspace,
        mode=mode,
        crisis=crisis,
        forbid_tools=forbid_tools,
        permissions=permissions,
        max_chars=max_chars,
    )
