"""统一意图策略层与离线跨工具规划器（纯规则、零 I/O、不调用模型）。

- `UNIFIED_TOOL_DESCRIPTIONS` 直接复用 `tool_registry.canonical_descriptions()`；
- `should_forbid_tools_unified` 保留 C2 策略边界，先做元批评特判，再对邻接技术词脱敏；
- `plan_tool_chain` 给出默认拒绝（default-deny）权限下的可执行步骤、确认卡与追溯别名。
"""
from __future__ import annotations

import re

from services import agent_intent_policy, habit_memory, tool_registry
from utils.city_name import normalize_city


UNIFIED_TOOL_DESCRIPTIONS = tool_registry.canonical_descriptions()

_CONFIRM_CARD_TOOLS = frozenset({
    "generate_image",
    "start_film",
    "draft_novel",
    "draft_novel_feedback",
    "draft_discuss_task",
    "draft_discuss_note",
    "song_save_brief",
    "song_save_lyrics",
    "song_revise_section",
})

_PULSE_LIST_DOMAINS = {
    "list_novels": ("novel", "书斋"),
    "list_discuss_groups": ("discuss", "讨论群"),
    "list_studio_projects": ("studio", "短片工作室"),
}


# ───────────────────────── 拒调预筛：元批评 + 邻接技术词脱敏 ─────────────────────────

_TECH_ADJ_RE = re.compile(
    r"失败(?:的)?(?:任务|记录|原因|详情|日志|列表|情况|次数?|信息|提示|项目)"
    r"|(?:任务|加载|生成|执行|读取|保存|请求|工具|接口|调用|网络|连接|解析|写入|查询|同步|提交|"
    r"下载|上传|渲染|拆解|拆分|转码|出图|生图|模型|视频|音频|图片|文件|服务|系统|程序|运行|"
    r"安装|更新|导出|编译|启动)(?:的)?(?:失败|异常|错误|报错|超时|中断)"
    r"|失败任务数?|任务异常数?|接口错误|采集异常|异常任务|错误任务"
    r"|(?<![A-Za-z0-9_])(?:failed_jobs?|errors?|warnings?)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)

_META_MARKERS = ("不要再", "别再", "不要", "请勿", "不许", "不准", "禁止")


def _has_perm(tool_name, permissions=None, *, crisis=False):
    """与 tool_registry.check_permission 完全同源，严格 default-deny。"""
    return tool_registry.check_permission(tool_name, permissions, crisis=crisis)


def should_forbid_tools_unified(
    message,
    history=None,
    *,
    mode: str = "friend",
    crisis_level: str | None = None,
) -> tuple[bool, str]:
    """统一拒调预筛：模式/危机 → 元批评特判 → 技术搭配脱敏 → C2 策略。"""
    if mode != "friend":
        return True, "mode_mirror"
    if crisis_level is not None:
        return True, "crisis"
    text = message.strip() if isinstance(message, str) else ""
    if not text:
        return False, ""
    if "擅自" in text:
        last_act = text.rfind("擅自")
        for marker in _META_MARKERS:
            index = text.find(marker)
            if 0 <= index < last_act:
                return True, "meta_comment"
    if habit_memory.is_implicit_crisis(text):
        return True, "crisis"
    sanitized = _TECH_ADJ_RE.sub(" ", text)
    return agent_intent_policy.should_forbid_tools(
        sanitized, history, mode=mode, crisis_level=crisis_level
    )


# ───────────────────────── Pulse 覆盖检测 ─────────────────────────

_PULSE_DOMAIN_ALIASES = {
    "novel": ("novels", "books", "书斋"),
    "studio": ("studio_projects", "projects", "短片工作室"),
    "discuss": ("discuss_groups", "groups", "讨论群"),
}


def _pulse_covers(pulse_snapshot, domain: str, label: str) -> bool:
    if pulse_snapshot is None:
        return False
    if isinstance(pulse_snapshot, str):
        stripped = pulse_snapshot.strip()
        if not stripped:
            return False
        if label in stripped:
            return True
        for alias in _PULSE_DOMAIN_ALIASES.get(domain, ())[:-1]:
            if alias in stripped:
                return True
        return False
    if not isinstance(pulse_snapshot, dict):
        return False
    # 某些调用方可能传入包装成 {"text": "..."} 的 Pulse 文本。
    for text_key in ("text", "pulse", "workspace_pulse"):
        wrapped = pulse_snapshot.get(text_key)
        if isinstance(wrapped, str):
            return _pulse_covers(wrapped, domain, label)
    value = pulse_snapshot.get(domain)
    if value is None:
        for key in _PULSE_DOMAIN_ALIASES.get(domain, ()):
            if key in pulse_snapshot:
                value = pulse_snapshot[key]
                break
    if value is None or value is False:
        return False
    if value is True:
        return True
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return len(value) > 0
    if isinstance(value, dict):
        for key in ("books", "items", "entries", "projects", "groups", "rows", "list",
                    "latest", "recent", "current", "book", "project", "group"):
            inner = value.get(key)
            if isinstance(inner, (list, dict)) and len(inner) > 0:
                return True
            if isinstance(inner, str) and inner.strip():
                return True
        for key in ("title", "name", "summary", "latest_summary", "status"):
            inner = value.get(key)
            if isinstance(inner, str) and inner.strip():
                return True
        for key in ("books_count", "projects_count", "groups_count", "count", "total", "unread_done"):
            inner = value.get(key)
            if type(inner) is int and inner > 0:
                return True
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value > 0
    return bool(value)


# ───────────────────────── 通用文本提取 ─────────────────────────

_BRACKET_TITLE_RE = re.compile(r"《([^》]{1,80})》")
_QUOTE_TITLE_RE = re.compile(r"[「“\"]([^」”\"]{1,60})[」”\"]")
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_PROJECT_ID_RE = re.compile(
    r"(?i)(?<![A-Za-z])(?:项目\s*)?(?:id|编号)\s*(?:是|为)?\s*[=:：]?\s*"
    r"([A-Za-z0-9][A-Za-z0-9_-]{1,63})"
)
_NAMED_TITLE_RE = re.compile(
    r"(?:标题|名字|名叫|叫|名为|书名[是为]?|歌名[是为]?)\s*[:：]?\s*[《「“\"]?"
    r"([\u4e00-\u9fffA-Za-z0-9_-]{1,30})"
)


def _bracket_title(text: str) -> str:
    match = _BRACKET_TITLE_RE.search(text)
    return match.group(1).strip() if match else ""


def _named_title(text: str) -> str:
    match = _NAMED_TITLE_RE.search(text)
    return match.group(1).strip() if match else ""


def _extract_id(text: str) -> str:
    match = _UUID_RE.search(text)
    if match:
        return match.group(0)
    match = _PROJECT_ID_RE.search(text)
    if match:
        return match.group(1)
    return ""


# ───────────────────────── 天气城市抽取 ─────────────────────────

_WEATHER_WORDS = (
    "天气预报", "天气", "气温", "温度", "会不会下雨", "会下雨吗", "下雨", "下雪",
    "几度", "多少度", "冷不冷", "热不热", "冷吗", "热吗", "冷热", "带伞",
    "带不带伞", "穿什么",
)
_WEATHER_RE = re.compile("|".join(re.escape(word) for word in _WEATHER_WORDS))

_TIME_WORDS = (
    "大后天", "今天", "明天", "后天", "今晚", "明晚", "明早", "今早", "现在", "目前",
    "这周", "本周", "下周", "周末", "早上", "上午", "中午", "下午", "晚上", "夜里",
    "白天", "最近", "这几天", "未来几天",
)
_CITY_FILLER_PREFIXES = (
    "帮我查一下", "帮我看看", "帮我", "帮忙", "麻烦", "请帮我", "请", "给我", "我想知道",
    "想知道", "我想", "我要", "查一下", "查一查", "查询", "查查", "查下", "查",
    "看看", "看一下", "看下", "看", "问一下", "问问", "问", "告诉我", "说一下", "说说",
    "请问", "我人在", "我在", "人在", "了解一下", "了解", "觉得", "我感觉", "感觉",
    "听说", "那个", "这个", "一下", "我打算", "打算", "我", "你",
)
_CITY_TRAILING = "的了呢吗啊呀吧么会要能想"
_TIME_EXTRA_RE = re.compile(r"(?:这|本|下|上)?(?:周|星期|礼拜)[一二三四五六日天末]")
_NON_CITY_WORDS = frozenset({
    "出门", "外出", "外面", "上班", "下班", "上学", "放学", "回家",
    "出去", "旅游", "旅行", "出差", "上课", "当地", "这边", "那里", "这里",
    "多少", "怎么", "如何", "要不要", "用不用", "需要", "记得", "别忘",
})


def _clean_city_candidate(raw: str) -> str:
    segment = re.sub(r"[^\u4e00-\u9fff]", "", str(raw or ""))
    if not segment:
        return ""
    segment = _TIME_EXTRA_RE.sub("", segment)
    changed = True
    while changed and segment:
        changed = False
        for word in _TIME_WORDS:
            if segment.startswith(word) and len(segment) > len(word):
                segment = segment[len(word):]
                changed = True
                break
        if changed:
            continue
        for word in _CITY_FILLER_PREFIXES:
            if segment.startswith(word) and len(segment) > len(word):
                segment = segment[len(word):]
                changed = True
                break
    for word in _TIME_WORDS:
        if word in segment:
            segment = segment.replace(word, "")
    segment = _TIME_EXTRA_RE.sub("", segment)
    while segment and segment[-1] in _CITY_TRAILING:
        segment = segment[:-1]
    if len(segment) < 2:
        return ""
    city = normalize_city(segment)
    if not city or city in _NON_CITY_WORDS:
        return ""
    return city


def _extract_weather_city(text: str) -> str:
    match = _WEATHER_RE.search(text)
    if match is None:
        return ""
    before = text[:match.start()]
    segment = re.split(r"[，,。！？!?；;：:\n]", before)[-1]
    city = habit_memory.clean_city_strict(segment) or _clean_city_candidate(segment)
    if city and habit_memory.validate_weather_city(city, text):
        return city
    for candidate in re.findall(r"(?:我在|我人在|人在|位于)\s*([\u4e00-\u9fff]{2,10})", text):
        cleaned = habit_memory.clean_city_strict(candidate) or _clean_city_candidate(candidate)
        if cleaned and habit_memory.validate_weather_city(cleaned, text):
            return cleaned
    return ""


# ───────────────────────── 路线起终点抽取 ─────────────────────────

_ROUTE_FILLER_PREFIXES = (
    "帮我规划一下", "帮我规划", "帮我查一下", "帮我看看", "帮我", "帮忙", "麻烦", "请问",
    "请", "给我", "告诉我", "我想知道", "想知道", "我想", "我要", "规划一下", "规划",
    "安排一下", "安排", "查询一下", "查询", "查一下", "查查", "查", "看看", "看一下",
    "看下", "问一下", "问问", "怎么", "怎样", "如何", "能", "可以", "从",
)
_ROUTE_CLAUSE_RE = re.compile(
    r"^(.{1,12}?)\s*(?:到|去|至)\s*(.{1,12}?)"
    r"(?=\s*(?:怎么走|怎么去|怎么到|怎么坐|如何|怎么|的路线|路线|线路|多远|多久|交通|"
    r"坐车|开车|公交|地铁|打车|骑车|步行|走|$))"
)
_ROUTE_DEST_ONLY_RE = re.compile(
    r"^(?:怎么|怎样|如何)?(?:去|到|至)\s*(.{1,12}?)"
    r"(?=\s*(?:怎么走|怎么去|怎么到|怎么坐|如何|的路线|路线|线路|多远|多久|交通|"
    r"坐车|开车|公交|地铁|打车|骑车|步行|走|$))"
)


def _clean_place(token: str) -> str:
    value = str(token or "").strip()
    value = re.sub(r"^(?:从|到|去|至)", "", value).strip()
    value = re.sub(r"(?:的|怎么|怎样|如何|要|该|有)$", "", value).strip()
    value = re.sub(r"(?:怎么|怎样|如何)$", "", value).strip()
    return value


def _extract_route(text: str) -> tuple[str, str]:
    for clause in re.split(r"[，,。；;！？!?\n]+", text):
        segment = clause.strip()
        changed = True
        while changed and segment:
            changed = False
            for word in _ROUTE_FILLER_PREFIXES:
                if segment.startswith(word) and len(segment) > len(word):
                    segment = segment[len(word):].strip()
                    changed = True
                    break
        if not segment:
            continue
        dest_only = _ROUTE_DEST_ONLY_RE.match(segment)
        if dest_only:
            destination = _clean_place(dest_only.group(1))
            if destination:
                return "", destination
        match = _ROUTE_CLAUSE_RE.match(segment)
        if match:
            origin = _clean_place(match.group(1))
            destination = _clean_place(match.group(2))
            if destination and origin not in {"怎么", "怎样", "如何"}:
                return origin, destination
    # 整句再兜底一次，允许中间带“怎么去/如何到”。
    match = _ROUTE_CLAUSE_RE.search(text.strip())
    if match:
        origin = _clean_place(match.group(1))
        destination = _clean_place(match.group(2))
        if destination and origin not in {"怎么", "怎样", "如何"}:
            return origin, destination
    return "", ""


# ───────────────────────── 工作室项目识别 ─────────────────────────

_STUDIO_STORYBOARD_CUES = ("分镜", "镜头")
_STUDIO_JOBS_CUES = ("失败任务", "失败的任务", "任务", "jobs")
_STUDIO_COST_CUES = ("花费", "成本", "费用", "花了多少", "花多少钱", "开销", "账单", "cost")
_STUDIO_SUMMARY_CUES = (
    "摘要", "详情", "进度", "状态", "阶段", "关卡", "待确认", "概览", "进展",
    "情况", "查看", "检查", "summary", "明细", "统计",
)
_STUDIO_PROJECT_TITLE_RE = re.compile(
    r"(?:项目|短片)\s*(?:标题|名字|名叫|叫|名为)\s*[:：]?\s*[《「“\"]?"
    r"([\u4e00-\u9fffA-Za-z0-9_-]{1,40})"
)
_STUDIO_QUOTED_PROJECT_RE = re.compile(
    r"(?:项目|短片|工作室)\s*[「“\"]([^」”\"]{1,60})[」”\"]"
    r"|[「“\"]([^」”\"]{1,60})[」”\"]\s*(?:这个|的)?(?:短片|工作室)?项目"
)
_FILM_CREATE_RE = re.compile(
    r"(?:做成|建成|转成|改成|变成|拍成|制作为|制作成|生成).{0,8}"
    r"(?:短片|视频|工作室项目|短片项目|工作室|项目)"
    r"|(?:建|创建|新建|开)(?:一个|个|一下)?短片(?:工作室)?项目"
    r"|(?:小说|书).{0,6}(?:转|变|改|做).{0,4}短片"
)


def _studio_detail(text: str) -> str | None:
    if any(word in text for word in _STUDIO_STORYBOARD_CUES):
        return "storyboard"
    if any(word in text for word in _STUDIO_JOBS_CUES):
        return "jobs"
    if any(word in text for word in _STUDIO_COST_CUES):
        return "cost"
    if any(word in text for word in _STUDIO_SUMMARY_CUES):
        return "summary"
    return None


def _extract_studio_project(text: str) -> str | None:
    title = _bracket_title(text)
    if title:
        return title
    uuid = _UUID_RE.search(text)
    if uuid:
        return uuid.group(0)
    id_match = _PROJECT_ID_RE.search(text)
    if id_match:
        return id_match.group(1)
    token_match = re.search(
        r"(?:项目|短片)\s*[#：:]?\s*([A-Za-z0-9][A-Za-z0-9_-]{1,63})", text
    )
    if token_match:
        return token_match.group(1)
    title_match = _STUDIO_PROJECT_TITLE_RE.search(text)
    if title_match:
        return title_match.group(1)
    quoted = _STUDIO_QUOTED_PROJECT_RE.search(text)
    if quoted:
        value = (quoted.group(1) or quoted.group(2) or "").strip()
        if value:
            return value
    return None


# ───────────────────────── 小说/讨论群/写歌识别 ─────────────────────────

_NOVEL_FEEDBACK_WORDS = ("修改意见", "修改建议", "提意见", "反馈", "意见卡", "改稿意见", "修改要求")
_DISCUSS_WORDS = ("讨论群", "群聊", "调研群")
_DISCUSS_LIST_CUES = ("列", "列出", "列表", "哪些", "所有", "全部", "我的", "看看", "看一下", "几个", "多少", "有什么")
_DISCUSS_LIST_STRONG = ("列", "列出", "列表", "哪些", "所有", "全部", "几个", "多少", "有什么")
_DISCUSS_READ_CUES = ("进展", "成果", "最新", "内容", "读", "查看", "输出", "结论", "结果")
_DISCUSS_NOTE_CUES = ("意见卡", "插话", "意见", "留言", "说一句", "发言", "建议", "回复")
_DISCUSS_TASK_CUES = ("任务卡", "建群", "开群", "新建", "创建", "开工", "发起", "建一个", "开一个")
_DISCUSS_GROUP_CREATE_RE = re.compile(r"(?:建|开|新建|创建|发起)(?:一个|个|一下)?(?:讨论群|群)")
_CHAPTER_RE = re.compile(r"第\s*([0-9一二三四五六七八九十百千两]+)\s*章")
_STRONG_READ_RE = re.compile(r"朗读|阅读|原文|正文|章节|念|(?<!未)读")
_READ_VERB_RE = re.compile(
    r"(?:朗读|阅读|打开|看看|看一下|瞅瞅|念|读|看).{0,5}(?:书|小说|《[^》]{1,60}》)"
)
_READ_WORD_RE = re.compile(r"朗读|阅读|打开|看看|看一下|瞅瞅|念|读|看")
_DRAFT_NOVEL_RE = re.compile(
    r"(?:建|新建|创建)(?:一?本|个|一部)?[\u4e00-\u9fff]{0,6}?(?:新)?书(?!斋|名|店)"
    r"|(?<!打)开(?:一?本|个|一部)?[\u4e00-\u9fff]{0,6}?(?:书(?!斋|名|店)|小说|故事)"
    r"|(?:建|新建|创建)(?:一?本|一个|一部|个)?[\u4e00-\u9fff]{0,6}?(?:小说|故事)"
    r"|建书|新书|新建书"
    r"|(?:小说|故事|书).{0,4}草稿|草稿.{0,4}(?:小说|故事|书)"
    r"|写(?:一?本|一部|个|篇)?[\u4e00-\u9fff]{0,6}?(?:小说|故事)"
    r"|准备建书|小说草稿|草稿卡"
)
_DRAFT_NOVEL_NEG_RE = re.compile(
    r"(?:不要|别再?|不想|没想|不再|不用)\s*(?:帮我|给我|替我)?(?:新建|创建|建|开|写)"
    r"(?:一?[本部位篇个])?[\u4e00-\u9fff]{0,6}?(?:小说|新书|故事)"
)

_SONG_SECTION_LABELS = (
    ("预副歌", "预副歌"), ("主歌", "主歌"), ("副歌", "副歌"), ("桥段", "桥段"),
    ("前奏", "前奏"), ("间奏", "间奏"), ("尾声", "尾声"),
)
_SONG_REVISE_CONTEXT = (
    "歌曲", "歌词", "段落", "主歌", "副歌", "桥段", "这首歌", "歌里", "歌的", "歌中",
    "写歌", "改歌", "前奏", "间奏", "尾声", "预副歌",
)
_SONG_REVISE_ACTION = ("改", "修改", "重写", "调整", "换", "替换", "润色", "优化", "重填", "改写")
_SONG_BRIEF_CONTEXT = ("写歌", "歌曲", "写首歌", "写一首歌", "这首歌", "歌名")
_SONG_BRIEF_CUES = ("简报", "结构", "蓝图", "大纲", "创作", "方案", "风格", "主题", "人设", "要求", "设定")
_SONG_STATUS_CUES = ("进度", "状态", "查看", "自检", "怎么样了", "到哪了", "检查", "看看", "看一下")
_WRITE_SONG_RE = re.compile(r"写(?:一?首|首|个)?歌(?!词)")
_SONG_LYRICS_CUES = ("提交", "整首", "完整", "草稿", "写", "保存", "填词", "写词", "新词", "更新")
_IMAGE_RE = re.compile(
    r"生图|生成图片|生成一张图|生成一?[张幅个]?(?:图片|海报|插画|头像|图|画)"
    r"|海报|插画|头像|配图|绘图|作图|作画"
    r"|(?<![动漫画])画(?!面|幅|风|家|廊|质|布|笔|板|像|册|报)(?:一?[张幅个只位]|个|一下|出来|点|图|画|[\u4e00-\u9fff])"
)
_FETCH_CARD_WORDS = ("网页", "链接", "网址", "页面", "细看", "这篇文章")
_SEARCH_WORDS = (
    "搜索", "搜一下", "搜一搜", "搜搜", "联网", "上网查", "查新闻", "新闻",
    "最新消息", "最新进展", "百度", "谷歌", "查资料", "查一下资料",
)
_HOT_WORDS = ("热榜", "热搜", "热点", "热门话题")
_HOT_SOURCE_NEEDLES = (
    ("微博", "微博"), ("知乎", "知乎"), ("抖音", "抖音"), ("B站", "B站"),
    ("b站", "B站"), ("哔哩哔哩", "B站"), ("头条", "头条"),
)


def _extract_book_title(text: str) -> str:
    title = _bracket_title(text)
    if title:
        return title
    named = _named_title(text)
    if named:
        return named
    return ""


def _cn_number(token: str) -> int:
    digits = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}
    if token.isdigit():
        try:
            return int(token)
        except ValueError:
            return 1
    total = 0
    current = 0
    for char in token:
        if char in digits:
            current = digits[char]
        elif char == "十":
            total += (current or 1) * 10
            current = 0
        elif char == "百":
            total += (current or 1) * 100
            current = 0
        elif char == "千":
            total += (current or 1) * 1000
            current = 0
    total += current
    return total or 1


def _chapter_number(text: str) -> int:
    match = _CHAPTER_RE.search(text)
    if not match:
        return 1
    number = _cn_number(match.group(1))
    return max(1, min(300, number))


def _hot_source(text: str) -> str:
    best_index = None
    best_source = "微博"
    for needle, source in _HOT_SOURCE_NEEDLES:
        index = text.find(needle)
        if index >= 0 and (best_index is None or index < best_index):
            best_index = index
            best_source = source
    return best_source


def _song_section(text: str) -> str:
    for needle, label in _SONG_SECTION_LABELS:
        if needle in text:
            return label
    match = re.search(r"第\s*[0-9一二三四五六七八九十]+\s*段", text)
    if match:
        return match.group(0)
    return ""


def _local_watch_args(text: str) -> dict:
    limit = 5
    match = re.search(r"(\d{1,2})\s*条", text)
    if match:
        try:
            limit = max(1, min(10, int(match.group(1))))
        except ValueError:
            limit = 5
    include_rules = not any(
        word in text for word in ("不要规则", "不用规则", "不看规则", "不要列规则", "不用列规则", "只看告警")
    )
    return {"limit": limit, "include_rules": include_rules}


def _ordered_tool_names(names) -> list[str]:
    order = getattr(tool_registry, "ALL_TOOL_NAMES", ())
    rank = {name: index for index, name in enumerate(order)}
    return sorted(names, key=lambda name: (rank.get(name, len(rank)), name))


def plan_tool_chain(
    message,
    *,
    pulse_snapshot=None,
    permissions=None,
    history=None,
    mode: str = "friend",
    crisis_level: str | None = None,
) -> dict:
    """离线确定性规划：把自然中文请求映射为 23 工具步骤与确认卡标记。"""
    forbidden, forbid_reason = should_forbid_tools_unified(
        message, history, mode=mode, crisis_level=crisis_level
    )
    if forbidden:
        return {
            "forbid": True,
            "forbid_reason": forbid_reason,
            "reason": forbid_reason,
            "needs_clarification": False,
            "missing": [],
            "missing_params": [],
            "question": "",
            "steps": [],
            "tools": [],
            "tool_names": [],
            "chain": [],
            "requires_confirmation_card": False,
            "used_pulse": [],
        }

    text = message.strip() if isinstance(message, str) else ""
    found: dict[str, dict] = {}
    perm_cache: dict[str, bool] = {}

    def allowed(tool_name: str) -> bool:
        if tool_name not in perm_cache:
            perm_cache[tool_name] = bool(_has_perm(tool_name, permissions))
        return perm_cache[tool_name]

    def add_step(tool_name: str, arguments: dict) -> None:
        if tool_name in found or not allowed(tool_name):
            return
        payload = dict(arguments)
        found[tool_name] = {
            "tool": tool_name,
            "name": tool_name,
            "arguments": dict(payload),
            "args": payload,
            "requires_confirmation_card": tool_name in _CONFIRM_CARD_TOOLS,
        }

    missing: list[str] = []
    lower = text.lower()

    if text:
        # ── 信息类（base） ──
        if _WEATHER_RE.search(text) and allowed("get_weather"):
            city = _extract_weather_city(text)
            if city:
                add_step("get_weather", {"city": city})
            else:
                missing.append("city")

        if any(word in text for word in ("旅行", "行程", "攻略", "旅游", "出游", "度假")):
            add_step("plan_travel", {"query": text[:2000]})

        route_trigger = any(
            word in text for word in ("路线", "线路", "怎么走", "怎么去", "怎么到", "怎么坐", "交通方式")
        ) or "怎么从" in text or "如何从" in text or (
            "从" in text and any(word in text for word in ("到", "至"))
        )
        if route_trigger:
            origin, destination = _extract_route(text)
            add_step("plan_route", {"origin": origin, "destination": destination})

        if any(word in text for word in _HOT_WORDS):
            add_step("get_hot_topics", {"source": _hot_source(text)})

        search_trigger = any(word in text for word in _SEARCH_WORDS) or "google" in lower or "bing" in lower
        if search_trigger:
            add_step("web_search", {"query": text[:1500]})
        if any(word in text for word in _FETCH_CARD_WORDS) or "http" in lower or "www." in lower:
            add_step("fetch_card", {"query": text[:1500]})

        if _IMAGE_RE.search(text):
            add_step("generate_image", {"prompt": text[:1500]})

        # ── 书斋 / 小说 ──
        has_zhaishu = "书斋" in text
        has_xiaoshuo = "小说" in text
        has_book = "书" in text
        novel_context = has_zhaishu or has_xiaoshuo or has_book
        look_cue = any(word in text for word in ("看看", "看一下", "查看"))
        list_novels_trigger = False
        novel_list_only_look = False
        if novel_context:
            if has_zhaishu:
                zhaishu_cues = ("列", "列出", "列表", "所有", "全部", "哪些", "几本", "书目",
                                "书单", "进度", "状态", "有什么", "看看", "看一下", "查看", "我的")
                if any(word in text for word in zhaishu_cues):
                    list_novels_trigger = True
            if has_xiaoshuo:
                xiaoshuo_cues = ("列", "列出", "列表", "所有", "全部", "哪些", "几本", "书目",
                                 "书单", "进度", "状态", "我的", "看看", "看一下", "查看", "有什么")
                if any(word in text for word in xiaoshuo_cues):
                    list_novels_trigger = True
            if has_book and not has_zhaishu and not has_xiaoshuo:
                book_cues = ("列", "列出", "列表", "所有", "全部", "哪些", "几本", "书目", "书单", "我的")
                if any(word in text for word in book_cues):
                    list_novels_trigger = True
            if not list_novels_trigger and look_cue and novel_context and not has_xiaoshuo:
                # 单独的“看看书”之类归到阅读，不硬列为书单。
                list_novels_trigger = False

        chapter_match = _CHAPTER_RE.search(text)
        has_bracket_title = bool(_BRACKET_TITLE_RE.search(text))
        strong_read = bool(chapter_match or has_bracket_title or _STRONG_READ_RE.search(text))
        read_novel_trigger = False
        read_verb_match = _READ_VERB_RE.search(text)
        if novel_context and (chapter_match or read_verb_match):
            read_novel_trigger = True
        elif chapter_match and (has_bracket_title or _READ_WORD_RE.search(text)):
            read_novel_trigger = True
        elif read_verb_match and has_bracket_title and not any(
            word in text for word in ("短片", "工作室", "讨论群", "写歌", "歌曲", "歌词")
        ):
            read_novel_trigger = True

        explicit_novel_list = strong_read and list_novels_trigger and any(
            word in text for word in ("列", "所有", "全部", "哪些", "几本", "书目", "书单", "进度", "状态", "有什么")
        )
        if list_novels_trigger and read_novel_trigger and not explicit_novel_list:
            # “看看我的小说/看一下小说第3章”等只按更强的一侧处理，避免一次点两张用途相同的卡/工具。
            if strong_read:
                list_novels_trigger = False
                novel_list_only_look = False
            else:
                read_novel_trigger = False
        if list_novels_trigger:
            add_step("list_novels", {})
        if read_novel_trigger:
            book_title = _extract_book_title(text)
            add_step("read_novel", {"book": book_title, "start_chapter": _chapter_number(text)})

        film_create_cue = bool(_FILM_CREATE_RE.search(text))
        if film_create_cue:
            title = _bracket_title(text)
            if not title:
                fallback = re.search(
                    r"(?:把|将)(?:我的)?(?:小说|书)?([\u4e00-\u9fffA-Za-z0-9]{2,20}?)"
                    r"(?:做成|建成|转成|改成|变成|拍成)",
                    text,
                )
                if fallback:
                    title = fallback.group(1).strip()
                    if title in {"小说", "书", "作品", "我的书", "我的小说"}:
                        title = ""
            add_step("start_film", {"book": title})

        if _DRAFT_NOVEL_RE.search(text) and not _DRAFT_NOVEL_NEG_RE.search(text):
            add_step("draft_novel", {
                "title": _extract_book_title(text),
                "seed_idea": text[:1500],
            })

        feedback_trigger = any(word in text for word in _NOVEL_FEEDBACK_WORDS)
        if feedback_trigger and any(word in text for word in _DISCUSS_WORDS) and not any(
            word in text for word in ("小说", "书", "书斋", "《")
        ):
            feedback_trigger = False
        if feedback_trigger:
            add_step("draft_novel_feedback", {"book": _extract_book_title(text)})

        # ── 讨论群 ──
        discuss_context = any(word in text for word in _DISCUSS_WORDS)
        discuss_read_trigger = discuss_context and any(word in text for word in _DISCUSS_READ_CUES)
        discuss_list_trigger = discuss_context and any(word in text for word in _DISCUSS_LIST_CUES)
        if discuss_read_trigger and discuss_list_trigger and not any(
            word in text for word in _DISCUSS_LIST_STRONG
        ):
            discuss_list_trigger = False
        if discuss_list_trigger:
            add_step("list_discuss_groups", {})
        if discuss_read_trigger:
            part = "output" if any(word in text for word in ("成果", "最新", "输出", "结论", "结果")) else "progress"
            group = _bracket_title(text)
            if group:
                add_step("read_discuss_group", {"part": part, "group": group})
            else:
                add_step("read_discuss_group", {"part": part})

        discuss_task_trigger = (
            (discuss_context and "任务卡" in text)
            or (discuss_context and any(word in text for word in _DISCUSS_TASK_CUES))
            or ("任务卡" in text and "调研" in text)
            or bool(_DISCUSS_GROUP_CREATE_RE.search(text))
        )
        if discuss_task_trigger:
            add_step("draft_discuss_task", {"request": text[:1500]})
        discuss_note_trigger = discuss_context and any(word in text for word in _DISCUSS_NOTE_CUES)
        if discuss_note_trigger:
            group = _bracket_title(text)
            if group:
                add_step("draft_discuss_note", {"group": group, "text": text[:1500]})
            else:
                add_step("draft_discuss_note", {"text": text[:1500]})

        # ── 短片工作室 ──
        has_studio_explicit = "短片" in text or "工作室" in text
        other_studio_domain = any(
            word in text for word in ("写歌", "歌曲", "歌词", "主歌", "副歌", "桥段", "讨论群", "群聊", "调研")
        )
        has_studio_ctx = has_studio_explicit or ("项目" in text and not other_studio_domain)
        studio_detail = _studio_detail(text) if has_studio_ctx else None
        studio_project = _extract_studio_project(text) if has_studio_ctx else None
        studio_list_trigger = False
        if has_studio_ctx and ("项目" in text or "工作室" in text):
            plural_list = any(
                word in text for word in ("列", "列出", "列表", "清单", "所有", "全部", "有哪些", "哪些", "几个", "多少个")
            )
            look_list = any(word in text for word in ("看看", "看一下", "瞧瞧"))
            if plural_list:
                if "项目" in text or "工作室" in text or (studio_detail is None and studio_project is None):
                    studio_list_trigger = True
            elif (look_list or "我的" in text) and studio_detail is None and studio_project is None:
                if not film_create_cue:
                    studio_list_trigger = True
        if studio_list_trigger:
            add_step("list_studio_projects", {})
        if has_studio_ctx and (studio_detail is not None or studio_project):
            if not (film_create_cue and studio_detail is None):
                detail = studio_detail or "summary"
                args: dict = {"detail": detail}
                if studio_project:
                    args["project"] = studio_project
                add_step("read_studio_project", args)

        # ── 写歌 ──
        song_context = any(word in text for word in ("写歌", "歌曲", "歌词", "写首歌", "写一首歌", "这首歌"))
        revise_context = any(word in text for word in _SONG_REVISE_CONTEXT) or bool(
            re.search(r"第\s*[0-9一二三四五六七八九十]+\s*段", text)
        )
        revise_action = any(word in text for word in _SONG_REVISE_ACTION)
        revise_trigger = revise_context and revise_action
        if revise_trigger:
            project_id = _extract_id(text)
            add_step("song_revise_section", {
                "project_id": project_id,
                "base_revision": 0,
                "section_id": _song_section(text),
                "lines": [],
                "reason": text[:60],
            })

        strong_lyrics = any(word in text for word in ("整首", "提交", "完整", "草稿", "保存"))
        lyrics_trigger = (
            any(word in text for word in ("歌词", "写词", "填词"))
            and any(word in text for word in _SONG_LYRICS_CUES)
            and not (revise_trigger and not strong_lyrics)
        )
        if lyrics_trigger:
            add_step("song_save_lyrics", {
                "project_id": _extract_id(text),
                "base_revision": 0,
                "sections": [],
            })

        brief_trigger = (
            (any(word in text for word in _SONG_BRIEF_CONTEXT) and any(word in text for word in _SONG_BRIEF_CUES))
            or (_WRITE_SONG_RE.search(text) is not None and "歌词" not in text)
        )
        status_cue = any(word in text for word in _SONG_STATUS_CUES)
        brief_cue = any(word in text for word in _SONG_BRIEF_CUES)
        if brief_trigger and status_cue and not brief_cue:
            brief_trigger = False
        if brief_trigger:
            add_step("song_save_brief", {
                "title": _extract_book_title(text),
                "brief": text[:1500],
                "structure": [],
            })

        strong_status = any(word in text for word in ("进度", "状态", "自检", "怎么样了", "到哪了", "检查"))
        if song_context and (strong_status or (status_cue and not (brief_trigger or lyrics_trigger))):
            add_step("song_get_status", {"project_id": _extract_id(text)})

        # ── 本机观察 ──
        local_watch_trigger = (
            any(word in text for word in (
                "本机观察", "本地观察", "本机监控", "监控", "未读提醒", "告警", "采集异常",
                "截图失败", "截图异常", "规则",
            ))
            or ("提醒" in text and any(word in text for word in ("未读", "本机", "监控", "告警")))
        )
        if local_watch_trigger:
            add_step("read_local_watch", _local_watch_args(text))

    # ── Pulse 省去冗余 list_*（只去掉对应被覆盖的列表工具） ──
    used_pulse: list[str] = []
    if pulse_snapshot:
        for tool_name in list(_ordered_tool_names(found)):
            info = _PULSE_LIST_DOMAINS.get(tool_name)
            if info and _pulse_covers(pulse_snapshot, info[0], info[1]):
                found.pop(tool_name, None)
                used_pulse.append(tool_name)

    ordered_names = _ordered_tool_names(found)
    steps = [found[name] for name in ordered_names]
    tools = list(ordered_names)
    needs_clarification = bool(missing)
    question = ""
    if "city" in missing:
        question = "想看哪个城市的天气？请告诉我城市名（city）。"
    requires_card = any(step["requires_confirmation_card"] for step in steps)

    return {
        "forbid": False,
        "forbid_reason": "",
        "reason": "",
        "needs_clarification": needs_clarification,
        "missing": list(missing),
        "missing_params": list(missing),
        "question": question,
        "steps": steps,
        "tools": tools,
        "tool_names": list(tools),
        "chain": list(tools),
        "requires_confirmation_card": requires_card,
        "used_pulse": used_pulse,
    }
