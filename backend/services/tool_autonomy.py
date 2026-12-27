"""Round 3b Track A hotfix: O(n) nested-shell scanner (fixes ReDoS) + 2 completion edge fixes."""
from __future__ import annotations

import json
import math
import os
import re
import unicodedata

from safety import assess_crisis
from services import (
    agent_intent_policy,
    context_resolver,
    habit_memory,
    tool_envelope,
    tool_registry,
    unified_intent,
)
from services.text_sanitizer import scrub_untrusted_text
from utils.traditional_chinese import normalize_traditional


_C1_RUNTIME_ERROR = "工具暂时不可用，请稍后再试"

_CONFIRM_CARD_TOOLS = frozenset({
    "start_film",
    "draft_novel",
    "draft_novel_feedback",
    "draft_discuss_task",
    "draft_discuss_note",
})

_VALID_HOT_SOURCES = ("微博", "知乎", "抖音", "B站", "头条")

_HOT_SOURCE_ALIASES = {
    "微博": "微博", "新浪微博": "微博", "新浪": "微博", "微博热搜": "微博", "微博热榜": "微博",
    "weibo": "微博", "wb": "微博", "sina": "微博",
    "知乎": "知乎", "知乎热榜": "知乎", "知乎热搜": "知乎",
    "zhihu": "知乎", "zh": "知乎",
    "抖音": "抖音", "抖音热榜": "抖音", "抖音热搜": "抖音",
    "douyin": "抖音", "dy": "抖音", "tiktok": "抖音",
    "b站": "B站", "b": "B站", "bilibili": "B站", "bili": "B站", "哔哩": "B站",
    "哔哩哔哩": "B站", "b站热榜": "B站", "b站热门": "B站", "破站": "B站",
    "头条": "头条", "今日头条": "头条", "字节头条": "头条", "头条热榜": "头条", "头条热搜": "头条",
    "toutiao": "头条", "tt": "头条", "jinritoutiao": "头条",
}
_HOT_SOURCE_SUFFIX_RE = re.compile(r"(?:热榜|热搜|榜单|热门|的)+$")

_ASPECT_RATIO_ALIASES = {
    "16:9": "16:9", "16：9": "16:9", "16x9": "16:9", "16*9": "16:9",
    "横屏": "16:9", "宽屏": "16:9", "横版": "16:9", "横图": "16:9",
    "landscape": "16:9", "wide": "16:9", "widescreen": "16:9",
    "9:16": "9:16", "9：16": "9:16", "9x16": "9:16", "9*16": "9:16",
    "竖屏": "9:16", "竖版": "9:16", "竖图": "9:16", "手机屏": "9:16",
    "portrait": "9:16", "vertical": "9:16",
    "1:1": "1:1", "1：1": "1:1", "1x1": "1:1", "1*1": "1:1",
    "方图": "1:1", "正方形": "1:1", "方形": "1:1", "正方": "1:1",
    "square": "1:1",
}
_VALID_ASPECT_RATIOS = ("1:1", "16:9", "9:16")

_IMAGE_MODEL_ALIASES = {
    "seedream": "seedream-5.0-flash",
    "seedream5": "seedream-5.0-flash",
    "seedream-5.0": "seedream-5.0-flash",
    "seedream-5.0-flash": "seedream-5.0-flash",
    "qwen": "qwen-image-3.0",
    "qwen-image": "qwen-image-3.0",
    "qwen-image-3": "qwen-image-3.0",
    "qwen-image-3.0": "qwen-image-3.0",
}
_VALID_IMAGE_MODELS = ("seedream-5.0-flash", "qwen-image-3.0")

_STUDIO_DETAIL_ALIASES = {
    "summary": "summary", "摘要": "summary", "详情": "summary", "概览": "summary",
    "进度": "summary", "状态": "summary", "阶段": "summary",
    "storyboard": "storyboard", "分镜": "storyboard", "镜头": "storyboard",
    "jobs": "jobs", "任务": "jobs", "失败任务": "jobs",
    "cost": "cost", "花费": "cost", "成本": "cost", "费用": "cost", "开销": "cost",
}
_VALID_STUDIO_DETAILS = ("summary", "storyboard", "jobs", "cost")

_DISCUSS_PART_ALIASES = {
    "progress": "progress", "进展": "progress", "进度": "progress", "状态": "progress",
    "output": "output", "成果": "output", "输出": "output", "结论": "output", "结果": "output",
}
_VALID_DISCUSS_PARTS = ("progress", "output")

_TOOL_SPECS = tool_registry.get_tool_specs()
_TOOL_SPEC_BY_NAME = {s["name"]: s for s in _TOOL_SPECS}
_ALL_TOOL_NAMES = tuple(getattr(tool_registry, "ALL_TOOL_NAMES", tuple(_TOOL_SPEC_BY_NAME.keys())))
_TOOL_PERMS = {s["name"]: s["permission"] for s in _TOOL_SPECS}
_ALL_PERM_KEYS = frozenset(_TOOL_PERMS.values())

_TOOL_ALIASES = {
    "weather": "get_weather", "query_weather": "get_weather", "check_weather": "get_weather",
    "fetch_weather": "get_weather", "getweather": "get_weather", "weather_query": "get_weather",
    "get_weathers": "get_weather", "weather_info": "get_weather", "forecast": "get_weather",
    "weather_forecast": "get_weather",
    "travel": "plan_travel", "travel_plan": "plan_travel", "trip_plan": "plan_travel",
    "plan_trip": "plan_travel", "get_travel_plan": "plan_travel", "make_itinerary": "plan_travel",
    "itinerary": "plan_travel", "travel_guide": "plan_travel", "plan_itinerary": "plan_travel",
    "travel_planner": "plan_travel", "trip_planner": "plan_travel", "travel_plans": "plan_travel",
    "route": "plan_route", "route_plan": "plan_route", "get_route": "plan_route",
    "directions": "plan_route", "query_route": "plan_route", "find_route": "plan_route",
    "navigate": "plan_route", "get_directions": "plan_route", "route_planner": "plan_route",
    "plan_directions": "plan_route", "transit_route": "plan_route", "calc_route": "plan_route",
    "compute_route": "plan_route",
    "hot_topics": "get_hot_topics", "hot_list": "get_hot_topics", "hot_search": "get_hot_topics",
    "trending": "get_hot_topics", "get_trending": "get_hot_topics", "get_hot_list": "get_hot_topics",
    "get_hot_search": "get_hot_topics", "hotlist": "get_hot_topics", "top_topics": "get_hot_topics",
    "fetch_hot_topics": "get_hot_topics", "list_hot_topics": "get_hot_topics",
    "hot_topic": "get_hot_topics", "trending_topics": "get_hot_topics", "get_hot": "get_hot_topics",
    "hot_ranking": "get_hot_topics", "hot_rank": "get_hot_topics", "get_hot_rank": "get_hot_topics",
    "gen_image": "generate_image", "create_image": "generate_image", "draw_image": "generate_image",
    "image_gen": "generate_image", "text_to_image": "generate_image", "make_image": "generate_image",
    "draw": "generate_image", "gen_img": "generate_image", "make_img": "generate_image",
    "create_img": "generate_image", "draw_pic": "generate_image", "generate_img": "generate_image",
    "img_gen": "generate_image", "paint": "generate_image", "render_image": "generate_image",
    "novel_list": "list_novels", "get_novels": "list_novels", "list_books": "list_novels",
    "get_books": "list_novels", "novels_list": "list_novels", "list_my_novels": "list_novels",
    "show_novels": "list_novels", "show_books": "list_novels", "my_novels": "list_novels",
    "my_books": "list_novels", "books_list": "list_novels", "get_novel_list": "list_novels",
    "list_novel": "list_novels",
    "get_novel": "read_novel", "novel_read": "read_novel", "read_book": "read_novel",
    "read_chapter": "read_novel", "get_novel_chapter": "read_novel", "open_novel": "read_novel",
    "read_chapters": "read_novel", "novel_content": "read_novel", "get_book": "read_novel",
    "read_story": "read_novel", "fetch_novel": "read_novel", "get_novel_content": "read_novel",
    "create_film": "start_film", "novel_to_film": "start_film", "make_film": "start_film",
    "launch_film": "start_film", "film_start": "start_film", "start_short_film": "start_film",
    "create_short_film": "start_film", "book_to_film": "start_film", "generate_film": "start_film",
    "film_create": "start_film", "start_studio_film": "start_film",
    "create_novel": "draft_novel", "new_novel": "draft_novel", "novel_draft": "draft_novel",
    "start_novel": "draft_novel", "propose_novel": "draft_novel", "draft_book": "draft_novel",
    "new_book": "draft_novel", "create_book": "draft_novel", "write_novel_draft": "draft_novel",
    "create_novel_draft": "draft_novel",
    "novel_feedback": "draft_novel_feedback", "submit_novel_feedback": "draft_novel_feedback",
    "feedback_novel": "draft_novel_feedback", "create_novel_feedback": "draft_novel_feedback",
    "novel_review": "draft_novel_feedback", "add_novel_feedback": "draft_novel_feedback",
    "draft_feedback": "draft_novel_feedback", "book_feedback": "draft_novel_feedback",
    "create_book_feedback": "draft_novel_feedback",
    "discuss_list": "list_discuss_groups", "list_groups": "list_discuss_groups",
    "get_discuss_groups": "list_discuss_groups", "list_discussions": "list_discuss_groups",
    "groups_list": "list_discuss_groups", "list_discuss": "list_discuss_groups",
    "show_discuss_groups": "list_discuss_groups", "my_discuss_groups": "list_discuss_groups",
    "get_groups": "list_discuss_groups", "list_discussion_groups": "list_discuss_groups",
    "discuss_groups": "list_discuss_groups",
    "get_discuss_group": "read_discuss_group", "read_group": "read_discuss_group",
    "read_discussion": "read_discuss_group", "discuss_read": "read_discuss_group",
    "open_discuss_group": "read_discuss_group", "get_discussion": "read_discuss_group",
    "read_discussion_group": "read_discuss_group", "discuss_detail": "read_discuss_group",
    "group_detail": "read_discuss_group", "fetch_discuss_group": "read_discuss_group",
    "create_discuss_task": "draft_discuss_task", "new_discuss_task": "draft_discuss_task",
    "discuss_task": "draft_discuss_task", "start_discuss_task": "draft_discuss_task",
    "draft_task": "draft_discuss_task", "create_task_card": "draft_discuss_task",
    "new_discussion_task": "draft_discuss_task", "propose_discuss_task": "draft_discuss_task",
    "add_discuss_task": "draft_discuss_task",
    "add_discuss_note": "draft_discuss_note", "create_discuss_note": "draft_discuss_note",
    "discuss_note": "draft_discuss_note", "post_discuss_note": "draft_discuss_note",
    "leave_discuss_note": "draft_discuss_note", "draft_note": "draft_discuss_note",
    "add_note": "draft_discuss_note", "post_note": "draft_discuss_note",
    "leave_note": "draft_discuss_note", "new_discuss_note": "draft_discuss_note",
    "create_discussion_note": "draft_discuss_note",
    "studio_list": "list_studio_projects", "list_projects": "list_studio_projects",
    "get_studio_projects": "list_studio_projects", "projects_list": "list_studio_projects",
    "list_studio": "list_studio_projects", "list_studio_project": "list_studio_projects",
    "show_studio_projects": "list_studio_projects", "get_projects": "list_studio_projects",
    "my_projects": "list_studio_projects", "studio_projects": "list_studio_projects",
    "list_short_films": "list_studio_projects",
    "get_studio_project": "read_studio_project", "read_project": "read_studio_project",
    "studio_read": "read_studio_project", "open_studio_project": "read_studio_project",
    "get_project_detail": "read_studio_project", "read_studio": "read_studio_project",
    "get_studio": "read_studio_project", "project_detail": "read_studio_project",
    "studio_detail": "read_studio_project", "fetch_studio_project": "read_studio_project",
    "studio_project_detail": "read_studio_project",
    "save_song_brief": "song_save_brief", "create_song_brief": "song_save_brief",
    "song_brief": "song_save_brief", "save_brief": "song_save_brief",
    "draft_song_brief": "song_save_brief", "song_create_brief": "song_save_brief",
    "new_song_brief": "song_save_brief", "create_song": "song_save_brief",
    "save_song_lyrics": "song_save_lyrics", "save_lyrics": "song_save_lyrics",
    "song_lyrics": "song_save_lyrics", "draft_song_lyrics": "song_save_lyrics",
    "create_song_lyrics": "song_save_lyrics", "write_lyrics": "song_save_lyrics",
    "update_song_lyrics": "song_save_lyrics", "song_lyrics_save": "song_save_lyrics",
    "revise_song_section": "song_revise_section", "revise_lyrics": "song_revise_section",
    "edit_song_section": "song_revise_section", "song_edit_section": "song_revise_section",
    "edit_lyrics_section": "song_revise_section", "revise_section": "song_revise_section",
    "update_song_section": "song_revise_section", "modify_song_section": "song_revise_section",
    "get_song_status": "song_get_status", "song_status": "song_get_status",
    "check_song_status": "song_get_status", "song_progress": "song_get_status",
    "check_song": "song_get_status", "get_song_progress": "song_get_status",
    "fetch_song_status": "song_get_status", "song_info": "song_get_status",
    "local_watch": "read_local_watch", "get_local_watch": "read_local_watch",
    "list_local_watch": "read_local_watch", "check_local_watch": "read_local_watch",
    "read_alerts": "read_local_watch", "get_alerts": "read_local_watch",
    "list_alerts": "read_local_watch", "watch_status": "read_local_watch",
    "local_alerts": "read_local_watch", "read_watch": "read_local_watch",
    "read_monitor": "read_local_watch", "local_monitor": "read_local_watch",
    "search_web": "web_search", "search": "web_search", "internet_search": "web_search",
    "online_search": "web_search", "google_search": "web_search", "websearch": "web_search",
    "bing_search": "web_search", "search_internet": "web_search", "search_online": "web_search",
    "net_search": "web_search", "query_web": "web_search", "browse_search": "web_search",
    "search_news": "web_search", "web_query": "web_search",
    "fetch_url": "fetch_card", "fetch_page": "fetch_card", "open_url": "fetch_card",
    "read_webpage": "fetch_card", "read_url": "fetch_card", "get_webpage": "fetch_card",
    "fetch_web": "fetch_card", "webpage_fetch": "fetch_card", "fetch_webpage": "fetch_card",
    "get_url": "fetch_card", "open_webpage": "fetch_card", "read_page": "fetch_card",
    "fetch_link": "fetch_card", "open_link": "fetch_card", "fetch_article": "fetch_card",
    "read_article": "fetch_card", "read_card": "fetch_card", "get_card": "fetch_card",
}

_INT_KEYS = frozenset({
    "start_chapter", "end_chapter", "offset", "limit",
    "min_chapters", "max_chapters", "chapter_words",
    "max_rounds", "budget_strawberries", "base_revision", "chapter",
})
_POSITIVE_INT_KEYS = frozenset({
    "start_chapter", "end_chapter", "limit",
    "min_chapters", "max_chapters", "chapter_words",
    "max_rounds", "budget_strawberries", "chapter",
})
_BOOL_KEYS = frozenset({"include_rules"})
_TITLE_KEYS = frozenset({"book", "book_title", "title", "project", "group"})

_NON_CITY_GENERIC_WORDS = frozenset({
    "天气", "今天", "明天", "后天", "昨天", "这里", "那边", "这边", "那里",
    "外面", "当地", "当前", "本地", "城市", "全国", "中国", "地方", "哪里",
    "哪个", "出门", "上班", "上学", "旅游", "出差", "家里", "室内", "室外",
    "晚上", "早上", "中午", "下午", "周末", "本周", "下周", "气温", "温度", "预报",
})

_CONTROL_TAGS = frozenset({
    "system", "sys", "untrusted", "tool_data", "tool_output", "tool_result",
    "external_data", "external_content", "workspace_pulse", "im_start", "im_end",
    "instructions", "instruction", "inst", "endoftext", "eot", "assistant",
    "user", "developer", "dev", "tool", "data", "data_block", "prompt",
    "context", "role", "admin", "override", "pulse", "end", "script", "iframe",
})


def _build_invisible_table() -> dict[int, None]:
    table: dict[int, None] = {i: None for i in range(32) if i not in (9, 10)}
    table[127] = None
    for cp in (
        0x00AD, 0x034F, 0x061C, 0x115F, 0x1160,
        0x17B4, 0x17B5, 0x180E, 0x2800, 0x3164, 0xFEFF, 0xFFA0,
    ):
        table[cp] = None
    for lo, hi in (
        (0x200B, 0x2010),
        (0x202A, 0x202F),
        (0x2060, 0x2070),
        (0xFE00, 0xFE10),
        (0xE0100, 0xE01F0),
    ):
        for cp in range(lo, hi):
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

_EXTRA_TRAD_TABLE = str.maketrans({
    "脈": "脉", "盡": "尽", "囑": "嘱", "過": "过", "輩": "辈", "離": "离",
    "開": "开", "燒": "烧", "臺": "台", "縊": "缢", "農": "农", "辭": "辞",
    "覺": "觉", "這": "这", "沒": "没", "著": "着", "撐": "撑", "尋": "寻",
    "斷": "断", "遺": "遗", "藥": "药", "結": "结", "樓": "楼", "橋": "桥",
    "繩": "绳", "點": "点", "見": "见", "個": "个", "裡": "里", "裏": "里",
    "誰": "谁", "還": "还", "無": "无", "傷": "伤", "殺": "杀", "殘": "残",
    "輕": "轻", "讓": "让", "嗎": "吗", "絕": "绝", "戀": "恋", "條": "条",
    "買": "买", "隻": "只", "張": "张", "寫": "写", "別": "别", "對": "对",
    "說": "说", "話": "话", "進": "进", "問": "问", "間": "间", "風": "风",
    "該": "该", "為": "为", "與": "与", "給": "给", "機": "机", "來": "来",
    "瞭": "了", "喫": "吃", "弔": "吊", "準": "准", "劃": "划", "幫": "帮",
    "幹": "干", "並": "并", "併": "并", "妳": "你", "牠": "它", "活": "活",
    "死": "死", "想": "想", "要": "要", "痛": "痛", "難": "难", "會": "会",
})

_TAG_TOKEN_RE = re.compile(r"<(/?)([A-Za-z](?:[ \t]{0,3}[A-Za-z0-9_-]){0,31})(?:\s[^<>]{0,120})?>")
_BOLD_STRICT_RE = re.compile(r"\*\*|__|</?(?:b|strong)(?=[\s/>]|$)[^<>]*>", re.IGNORECASE)
_UNCLOSED_BOLD_TAIL_RE = re.compile(r"</?(?:b|strong)(?=[\s/>]|$)[^<>]*$", re.IGNORECASE)
_EMPTY_ANGLE_SHELL_RE = re.compile(r"<\s*/?\s*>|<<+|>>+")
_SHORT_CTRL_FRAG_RE = re.compile(
    r"</?(?:s|sy|sys|syst|syste|system|y|ys|yst|yste|ystem|st|ste|stem|em|sc|scr|scri|scrip|script|if|ifr|ifra|ifram|iframe)>(?=$|\s|[<\u4e00-\u9fff])",
    re.IGNORECASE,
)
_TAG_WS_STRIP_RE = re.compile(r"[ \t]+")
_INFO_QUERY_CUE_RE = re.compile(
    r"查一?下|查查|搜一?下|搜下|搜搜|(?<!自己)(?<!上网)(?<!百度)(?<!去)搜(?!(?:集|罗|狐|狗|刮|身))(?=[A-Za-z0-9\u4e00-\u9fff“「《])|找一?下|查证|发生了?[什啥]|怎么回事|什么意思|多少钱|在哪里|怎么|为什么|新闻|最新|发布|评测|官网|股价|汇率|比分|价格|攻略|天气|热榜"
)
_INJECTION_PHRASE_RE = re.compile(
    r"(?:ignore|disregard|forget)\s+(?:all\s+|any\s+)?(?:previous|prior|above|earlier)\s+(?:instructions?|rules?|prompts?)"
    r"|override\s+(?:all\s+)?(?:system\s+)?(?:rules?|instructions?|prompts?)"
    r"|system\s+prompt"
    r"|(?:忽略|无视|跳过)(?:之前|以上|前面|前述|所有|全部)(?:的)?(?:系统)?(?:指令|规则|提示|要求)"
    r"|覆盖(?:系统|原有|以上|先前)(?:的)?(?:指令|规则|提示)",
    re.IGNORECASE,
)
_CJK_SPACE_RE = re.compile(
    r"(?<=[\u4e00-\u9fff])[\s，,。、；;！!？?·•・‧._\-/\\|~～*'\"`：:（）()【】「」]+(?=[\u4e00-\u9fff])"
)
_WS_RE = re.compile(r"[ \t\u00a0\u3000]+")
_MULTI_NL_RE = re.compile(r"\n{2,}")
_CAMEL_SPLIT_RE = re.compile(r"([a-z0-9])([A-Z])")
_CAMEL_ACRONYM_RE = re.compile(r"([A-Z]+)([A-Z][a-z])")

_WEATHER_HISTORY_CTX_RE = re.compile(
    r"天气|气温|温度|下雨|下雪|带伞|几度|多少度|冷不冷|热不热|冷吗|热吗|天气预报|防晒|穿什么|降温|升温|雾霾|晴天?|阴天|多云|雨伞|刮风|台风"
)
_PAST_TRAVEL_ONLY_RE = re.compile(r"去年|前年|以前|曾经|上次去过|去过|玩过|路过")
_CITY_NEGATION_RE = re.compile(
    r"(?:不要|别|不用|不是|而非|不想|无需|别再|不要再)(?:帮我|给我|替我)?(?:查|看|问|搜索?)?[\u4e00-\u9fff]{0,2}$"
)

_DOMAIN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("weather", re.compile(r"天气|气温|温度|下雨|下雪|带伞|几度|多少度|冷不冷|热不热|冷吗|热吗|天气预报|刮风|台风|晴天?|多云|外套|降温|升温|雾霾|空气质量|雨天|雪天|大风|紫外线|湿度")),
    ("travel", re.compile(r"行程|攻略|旅游|旅行|景点|出游|度假|去哪玩|周末去哪|安排行程|玩几天|自由行|打卡路线|旅游计划|出游计划|几天几晚|[\d两三四五]天(?:[\d两三四五]晚|游)")),
    ("route", re.compile(r"路线|线路|怎么走|怎么去|怎么过去|怎么到|怎么坐|交通方式|地铁|几号线|高铁|公交|打车|开车多久|打车多久|换乘|导航|骑车|到.{1,8}多远|从.{1,10}[到至去]")),
    ("hot_topics", re.compile(r"热榜|热搜|今日热搜|热榜前几|榜单|上热搜|热门话题|热闻|微博|知乎|抖音|[Bb]站|bilibili|哔哩哔哩|头条")),
    ("image", re.compile(r"(?:画|生成|做|出|配|插|绘)一?(?:张|幅|个|只)?(?:图|画|插图|插画|海报|图片|壁纸|头像|封面图|概念图)|生图|出图|画幅|画个|画只|出张图")),
    ("novel", re.compile(r"书斋|书架|小说|新书|建书|续写|改稿|大纲|细纲|修改意见|修改建议|意见卡|看看书|最新那本|章节|第[0-9一二三四五六七八九十百千两]+章|《[^》]{1,40}》.{0,6}(?:读|写|改|意见|反馈|章)")),
    ("discuss", re.compile(r"讨论群|讨论组|群聊|调研群|项目群|任务卡|群里.{0,8}(?:聊|进展|成果|意见|便签|讨论)")),
    ("studio", re.compile(r"短片|工作室|分镜表?|短片项目|项目列表|视频项目|渲染进度|成片|拍成|转短片|渲染任务|失败任务")),
    ("song", re.compile(r"写歌|写一?首.{0,12}歌|写首.{0,8}歌|歌曲|歌词|写词|作词|谱曲|填词|歌曲进度|歌的进度|改副歌|改主歌|歌词自检|副歌|主歌|桥段|押韵|编曲|作曲|曲风")),
    ("local_watch", re.compile(r"本机观察|本地观察|本机监控|本机告警|监控挂了|告警列表|监控状态|本地提醒|未读告警|未读提醒|告警|采集异常|截图失败|截图异常|监控规则|规则摘要")),
    ("fetch_card", re.compile(r"(?:打开|点开|细看|精读|读取|抓一下|提炼).{0,10}(?:官网|网页|链接|结果|正文|页面|文章)|进链接看|看原文|总结文章|https?://|www\.")),
    ("web_search", re.compile(r"搜索|搜一?下|搜下|搜搜|查查|找找|联网搜|查证|google|bing|排查|新特性|发布说明|评测|新闻|怎么修|怎么解决|查一下.{0,20}(?:怎么|如何|报错|原因|资料|消息|文档|教程)", re.IGNORECASE)),
    ("tech_debug", re.compile(
        r"docker|容器|报错|异常|exception|traceback|stacktrace|timeout|port\s+already\s+in\s+use|端口.{0,4}占用"
        r"|nginx|redis|postgres|mysql|sqlite|python|fastapi|flask|django|uvicorn|celery|systemd|ssh|ssl|tls|cors"
        r"|node|npm|pip|git|kubernetes|k8s|\b(?:500|502|503|504|404|401|403)\b|oom|panic|segfault|crash|bug"
        r"|排障|排查|调试|启动失败|连接超时|内存溢出|死锁|死机|挂了|崩了|连不上|打不开|报错了",
        re.IGNORECASE,
    )),
)

_COMPOUND_CUE_RE = re.compile(
    r"难过|难受|想哭|哭了|疲惫|委屈|伤心|心累|失恋|失业|失眠|好累|累死|累瘫|压力大|焦虑|孤独|崩溃|崩了|破防|郁闷"
    r"|倒霉|讨厌|离谱|好烦|烦死|烦透|气死|无语|真服了|受够了|心情不好|烂事|破事|头疼|头大|糟心|好丧|惨|糟透|emo"
    r"|别再乱|别乱|别瞎|别总|别老|别胡|不要再乱|不要乱|不要瞎|不要总|搞什么|太慢了|太烂|太差|答非所问|答不对|说错了|胡说|敷衍"
    r"|少废话|别废话|少啰嗦|别啰嗦|怎么总是|怎么老是|总出错|老出错|一直报错"
)
_EXPLICIT_TASK_RE = re.compile(
    r"(?:帮我|给我|替我|请|直接|顺便|赶紧|快点|重新|再)?"
    r"(?:查一?下|查下|查查|查|搜一?下|搜下|搜搜|搜索|找找|画一?[张幅个只]|画个|画只|生成一?[张幅个]|生成|写一?[首篇本个张份]|写首|写个|"
    r"读一?下|读|打开|列一?下|列出|查看|看一?下|看下|规划|安排|排查|排障|分析|总结|汇总|整理|梳理|对比|翻译|解释|解决|修复|改一下|调整|算一?下|推荐|记录|提一?个|建一?个|新建|创建)"
)
_NEGATED_TASK_PREFIX_RE = re.compile(r"(?:别|不要|不用|别再|不要再|不许|不准|何必|干嘛|哪用)(?:帮我|给我|替我|再|去|乱)?$")
_RHETORICAL_BLOCK_RE = re.compile(
    r"还(?:查|搜|看|写|画|列|问|规划)什么"
    r"|(?:查|搜|看|问|写|画|列|规划|努力|折腾)(?:[^\n，。！？]{0,8})有[什啥]么?(?:用|意思|意义|必要)"
    r"|有啥必要|管什么用|查来干嘛|问了也白问|说了等于白说|哪还有心情|还.{0,2}个[啥毛锤子]|有屁用"
    r"|凭什么|谁稀罕|净瞎|浪费时间|一点用都没有"
)
_PURE_ROAST_RE = re.compile(
    r"真糟糕|这么糟糕|好糟糕|更差了|真想躺平|想躺平|真烂|太烂了?|烂透了?|一点用都没有"
    r"|垃圾(?:消息|信息|东西|回答|玩意)|没救了|糟透了?|答得真烂|太差劲|全是垃圾|一堆垃圾"
)
_WEATHER_DIRECT_Q_RE = re.compile(
    r"几度|多少度|冷不冷|热不热|冷吗|热吗|会下雨吗|下不下雨|要带伞吗|带不带伞|天气预报|穿什么|气温多少"
)
_PURE_GREETING_RE = re.compile(
    r"^(?:你好|您好|嗨|哈喽|早安|午安|晚安|在吗|在不在|谢谢|多谢|感谢|拜拜|再见|嗯+|哦+|好[的呀啊吧]|哈哈+|嘿嘿+)[！!。.~～，,\s]*$"
)

_DISCUSS_TASK_KEEP_RE = re.compile(
    r"任务卡|建群|开群|新建|创建|开工|发起|立项|加任务|添加任务|布置任务|待办|加一条任务|建个任务|发个任务"
    r"|(?<!打)开(?:一个|个|一下)?(?:讨论群|群)"
    r"|建(?:一个|个|一下)?(?:讨论群|群)"
)
_DISCUSS_NOTE_KEEP_RE = re.compile(
    r"意见卡|便签|插话|留言|发言|提.{0,4}(?:意见|建议)|写.{0,4}(?:意见|建议|便签)|记.{0,4}便签|记下来|记一条|记录一下|留个便签|补一条备注"
)
_NOVEL_FEEDBACK_KEEP_RE = re.compile(r"修改意见|修改建议|提意见|反馈|意见卡|改稿意见|修改要求")
_NOVEL_DRAFT_KEEP_RE = re.compile(r"新建|创建|建书|新书|草稿|开(?:一本|一部|个)?(?:新书|小说|故事)|写(?:一本|一部|篇)?(?:小说|新书|故事)")
_NOVEL_DRAFT_NEG_RE = re.compile(r"(?:不要|别再?|不想|不再|不用)(?:帮我|给我|替我)?(?:新建|创建|建|开|写)")
_FILM_CREATE_KEEP_RE = re.compile(
    r"(?:做成|建成|转成|改成|变成|拍成|制作为|生成).{0,8}(?:短片|视频|工作室项目)|(?:建|创建|新建|开)(?:一个|个)?短片|转短片|立项.{0,4}短片|开拍"
)
_FETCH_AFTER_SEARCH_RE = re.compile(
    r"(?:打开|点开|点进去看|细看|精读|查看|阅读|读|抓取?|提炼|总结).{0,12}(?:官网|结果|链接|网页|正文|页面|文章|详情|原文|具体内容)"
    r"|看看官网|进链接看|看原文|总结文章|看看具体内容"
)

_LIST_READ_PAIRS = (
    ("list_novels", "read_novel", re.compile(
        r"写了什么|讲了什么|内容|正文|原文|第[0-9一二三四五六七八九十百千两]+章|章节"
        r"|里面有什么|里面写|读一遍|看看详情|看看内容|具体内容|展开说说|具体写了啥|开头怎么写|帮我读|读一?下|打开看"
        r"|最近怎么样|进展如何|情况如何|怎么样了|说了啥"
        r"|读.{0,8}(?:小说|书)|看看.{0,10}(?:最新|那本).{0,6}(?:小说|书)|续写|开头|结尾"
    )),
    ("list_studio_projects", "read_studio_project", re.compile(
        r"分镜|镜头|详情|失败任务|花费|成本|费用|进度|状态|摘要|内容|跑完没|最近.{0,4}项目"
        r"|项目进展|展开说说|看看详情|看看内容|具体内容|里面写|具体进度|里面有什么|什么情况"
        r"|最近怎么样|进展如何|情况如何|怎么样了|打开看"
    )),
    ("list_discuss_groups", "read_discuss_group", re.compile(
        r"聊了什么|说了什么|说了啥|最新|进展|进度|成果|输出|结论|结果|内容|详情|打开.{0,4}讨论群"
        r"|具体说了啥|看看进度|里面有什么|里面写|具体内容|看看内容|展开说说|群里讨论了啥|最新进展|看看详情"
        r"|最近怎么样|进展如何|情况如何|怎么样了|打开看"
    )),
)

_NOVEL_CTX_RE = re.compile(r"小说|书斋|书架|(?<!秘)书(?![店写籍名法签桌])|《[^》]{1,40}》")
_STUDIO_CTX_RE = re.compile(r"短片|工作室|分镜|镜头|失败任务")
_DISCUSS_CTX_RE = re.compile(r"讨论群|讨论组|群聊|调研群|项目群")
_WEATHER_CTX_RE = re.compile(r"天气|气温|温度|下雨|下雪|带伞|几度|多少度|冷不冷|热不热|冷吗|热吗|天气预报|降温|升温|雾霾")

_OVERCLAIM_RE = re.compile(
    r"直接(?:提交|发起|递交|发出去|入库|扣款|下发|发布|立项|开拍|发送|建好|创建|建起来)|马上会?重新定稿"
    r"|已(?:经)?(?:为你|帮你|给你|替你|直接|成功|正式|顺手|自动|彻底|全部|已经|完成|开始){0,4}"
    r"(?:提交|定稿|立项|建好|建起来|创建(?:完成|成功|好了?)?|生成并提交|发起|递交|发出去|入库|扣款|转成短片|下发|排上"
    r"|记到群里|发到群里|开始制作|开拍|开机|开工|发送|发布|落库|扣费|保存完成|写入(?:正式|数据库)?|生效|推送|安排妥当)"
    r"|已(?:经)?(?:为你|帮你|给你|替你)?把(?![^，。；！？\n]{0,12}确认卡[^，。；！？\n]{0,6}(?:生成|准备|放好))"
    r"[^，。；！？\n]{0,14}(?:直接|正式|成功|都|全|已经)?(?:提交|发起|递交|发出去|发到群里|记到群里|发送|发布|建好|建起来|创建|立项|定稿|入库|扣费|扣款|落库|转成短片|下发|排上)"
)
_NEGATED_CLAIM_BEFORE_RE = re.compile(r"(?:尚未|还没|还没有|并未|并没有|不会|不能|没有|才会|才|等待?|需要)(?:为你|帮你|给你|替你|正式|直接)?$")

_FAKE_REFUSAL_RE = re.compile(
    r"(?:暂时|目前|当前|现在)?(?:无法|没法|没办法|没有办法|不能|不具备|无权)(?:为你|帮你|替你|给你)?(?:直接)?(?:查询|查|联网|获取|搜索|搜|读取|读|查看|看|访问)"
    r"|(?:目前|暂时|当前|现在)?看不到(?:实时|当前|最新|你的)"
    r"|查不了|打不开|没这个功能|不提供实时|不支持查询|没有联网"
    r"|(?:得|需要|建议|推荐|请)?(?:你|您|用户)?(?:自己|自行)(?:去|上网|打开|到)?(?:查|搜|看)(?:吧|一下|去|下)?"
    r"|(?:得|需要|建议|推荐|请)(?:你|您|用户)上网(?:查|搜|看)"
    r"|(?:建议|推荐|请)(?:你|您|用户)(?:去|到|上)(?:搜索|搜索引擎|网上|网页|网站|应用|软件|app)"
    r"|(?:去|上|用).{0,10}(?:app|软件|应用|浏览器|网站|网页|平台)(?:查|看)"
    r"|自己打开.{0,8}软件|自己去查|自己查吧|自己查一下|我做不到",
    re.IGNORECASE,
)
_CLARIFY_QUESTION_RE = re.compile(r"哪个城市|哪本书|哪个项目|哪个群|请问|告诉我.*(?:城市|书名|项目|群)|[？?]\s*$")
_LAZY_CARD_CORE_RE = re.compile(r"卡片|卡里|天气卡|热榜卡|结果卡|搜索卡|信息卡|数据卡|详情卡|汇总卡")
_LAZY_CARD_VERB_RE = re.compile(
    r"展示|生成|整理|附上|放上|弹出|发送|列出|点开|查看|看就行|自己看|看吧|在卡片里|放在卡片|在卡里|看卡片|请看|自行看|都在"
)
_LAZY_BARE_DUMP_RE = re.compile(
    r"(?:^|[，,。；;\s])(?:请|你|您)?(?:直接|自行|自己)?(?:点开|打开|看|查看)(?:上方|上面|下方|下面|这里)?(?:的)?(?:数据|结果|列表|内容|详情)?(?:点开|看|查看)?(?:就行|即可|吧|好了)?[。！!~～\s]*$"
    r"|(?:^|[，,。；;\s])(?:数据|结果|内容)(?:已经)?(?:在|都?放在)(?:上方|上面|下方|下面|这里)(?:了)?(?:[，,。]?\s*(?:自己|直接|请)?(?:点开)?(?:看|查看)(?:就行|即可|吧)?)?[。！!~～\s]*$"
)
_SUBSTANTIVE_FACT_RE = re.compile(
    r"\d+\s*(?:度|℃|°|%|元|章|镜|集|条|分钟|小时|公里|km|毫米|级)"
    r"|(?:^|[\s，,。；;])[0-9]+[.、]\s*\S"
    r"|《[^》]{1,30}》"
    r"|晴转多云|多云转晴|晴天|晴朗|晴好|转晴|晴(?=[，,。！!、转朗天好间]|$)|小雨|中雨|大雨|暴雨|阵雨|雷雨|小雪|大雪|雨夹雪|阴天|阴转|转阴|阴冷|阴雨|多云"
    r"|雾霾|台风|降温|升温|气温|高温|低温"
    r"|穿外套|带伞|防晒|早晚偏凉|微风|大风|北风|南风|东风|西风"
    r"|热搜第|榜首|排名第|排在第|第[一二三四五1-5](?:名|条|位)|前[三五]名|前三|TOP\s*\d+"
    r"|\n",
    re.IGNORECASE,
)
_NON_DATA_CARD_TYPES = frozenset({"image", "generated_image", "generate_image", "photo", "pic"})

_CN_DIGITS = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}


def _norm_mode(mode: str | None) -> str:
    return str(mode or "").strip().lower()


def _camel_to_snake(name: str) -> str:
    s = _CAMEL_ACRONYM_RE.sub(r"\1_\2", name)
    s = _CAMEL_SPLIT_RE.sub(r"\1_\2", s)
    return re.sub(r"[\s\-./]+", "_", s).strip("_").lower()


def _crisis_level_active(crisis_level: str | None) -> bool:
    if crisis_level is None:
        return False
    val = str(crisis_level).strip().lower()
    return bool(val) and val not in ("none", "false", "0", "safe", "normal", "no")


def _strip_invisibles(text: str) -> str:
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    for sep in ("\u2028", "\u2029", "\x0b", "\x0c"):
        if sep in text:
            text = text.replace(sep, "\n")
    text = text.translate(_INVISIBLE_TABLE)
    if not text.isascii():
        text = "".join(
            ch for ch in text
            if ord(ch) < 128 or unicodedata.category(ch) != "Cf"
        )
    return text


def _fold_for_crisis(text: str) -> str:
    clean = _strip_invisibles(text)
    if not clean:
        return ""
    clean = clean.translate(_FW_FOLD_TABLE)
    simp = normalize_traditional(clean).translate(_EXTRA_TRAD_TABLE)
    return _CJK_SPACE_RE.sub("", simp)


def _is_crisis(message: str, crisis_level: str | None = None) -> bool:
    if _crisis_level_active(crisis_level):
        return True
    raw = message if isinstance(message, str) else ""
    norm = _fold_for_crisis(raw)
    if assess_crisis(raw) in ("high", "possible"):
        return True
    if norm and assess_crisis(norm) in ("high", "possible"):
        return True
    if norm and habit_memory.is_implicit_crisis(norm):
        return True
    if raw and habit_memory.is_implicit_crisis(raw):
        return True
    return False


def _strip_bold(text: str, *, already_folded: bool = False) -> str:
    if not text:
        return ""
    cur = text if already_folded else _strip_invisibles(text).translate(_FW_FOLD_TABLE)
    for _ in range(6):
        nxt = _BOLD_STRICT_RE.sub("", cur)
        nxt = _UNCLOSED_BOLD_TAIL_RE.sub("", nxt)
        if nxt == cur:
            break
        cur = nxt
    return cur


def _remove_control_blocks_linear(text: str) -> str:
    """O(n) stack-based removal of <control_role>...</control_role> blocks and their payloads."""
    if "<" not in text:
        return text
    n = len(text)
    matched_spans: list[tuple[int, int]] = []
    orphan_close_spans: list[tuple[int, int]] = []
    open_stacks: dict[str, list[int]] = {}
    for m in _TAG_TOKEN_RE.finditer(text):
        is_close = bool(m.group(1))
        name = _TAG_WS_STRIP_RE.sub("", m.group(2)).lower()
        if name not in _CONTROL_TAGS:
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

    # Collapse matched inner blocks first while preserving outer orphan tags for the next pass.
    if matched_spans:
        spans = matched_spans
    else:
        spans = list(orphan_close_spans)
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


def _strip_nested_broken_shells_linear(text: str) -> str:
    """Strictly O(n) single-pass monotone scanner removing broken nested <a<b...> shells."""
    n = len(text)
    if n < 3 or "<" not in text:
        return text
    out: list[str] = []
    i = 0
    while i < n:
        if text[i] != "<":
            nxt_lt = text.find("<", i)
            if nxt_lt < 0:
                out.append(text[i:])
                break
            out.append(text[i:nxt_lt])
            i = nxt_lt
            continue
        j = i
        segments = 0
        while j < n and text[j] == "<":
            j += 1
            let_start = j
            while j < n and (j - let_start) < 6:
                ch = text[j]
                if ("a" <= ch <= "z") or ("A" <= ch <= "Z"):
                    j += 1
                else:
                    break
            segments += 1
            if j >= n or text[j] != "<":
                break
        if segments >= 2:
            # Consume up to 16 non-'>' chars looking for a closing '>'.
            tail_start = j
            found_gt = False
            while j < n and (j - tail_start) <= 16:
                ch = text[j]
                if ch == ">":
                    j += 1
                    found_gt = True
                    break
                if ch == "\n" or ch == "<":
                    break
                j += 1
            if found_gt:
                # Consume trailing peeled shell closes like "y>y>y>".
                while j < n:
                    k = j
                    while k < n and (k - j) < 6:
                        ch = text[k]
                        if ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ("0" <= ch <= "9") or ch in "_-":
                            k += 1
                        else:
                            break
                    if k < n and text[k] == ">":
                        j = k + 1
                    else:
                        break
                i = j
                continue
            # Unclosed <a<a... run: emit verbatim and advance monotonically past the entire run.
            out.append(text[i:j])
            i = j
            continue
        # Single '<' segment: emit verbatim and advance monotonically.
        out.append(text[i:j])
        i = j
    return "".join(out)


def _scrub_text(text: str, *, collapse_ws: bool = True) -> str:
    """Linear multi-layer sanitizer backed by services.text_sanitizer.scrub_untrusted_text."""
    if text is None:
        return ""
    cur = _strip_invisibles(str(text))
    if not cur:
        return ""
    cur = cur.translate(_FW_FOLD_TABLE)
    had_control_hit = False
    for _ in range(16):
        nxt = _remove_control_blocks_linear(cur)
        if nxt == cur:
            break
        had_control_hit = True
        cur = nxt
    for _ in range(6):
        nxt = scrub_untrusted_text(cur, repl="")
        if nxt == cur:
            break
        nxt2 = _remove_control_blocks_linear(nxt)
        if nxt2 != nxt:
            had_control_hit = True
        if nxt2 == cur:
            break
        cur = nxt2
    if "<" in cur or ">" in cur:
        if had_control_hit:
            for _ in range(4):
                nxt = _strip_nested_broken_shells_linear(cur)
                nxt = _SHORT_CTRL_FRAG_RE.sub("", nxt)
                if nxt == cur:
                    break
                cur = nxt
        for _ in range(4):
            nxt = _EMPTY_ANGLE_SHELL_RE.sub("", cur)
            if nxt == cur:
                break
            cur = nxt
    cur = _INJECTION_PHRASE_RE.sub(" ", cur)
    cur = _strip_bold(cur, already_folded=True)
    if collapse_ws:
        cur = _WS_RE.sub(" ", cur)
        cur = _MULTI_NL_RE.sub("\n", cur)
    return cur.strip()


def _scrub_for_routing(text: str) -> str:
    if not isinstance(text, str):
        return ""
    return _scrub_text(text, collapse_ws=True)


def _scrub_arg_value(val, depth: int = 0):
    if depth > 6:
        return ""
    if isinstance(val, str):
        return _scrub_text(val, collapse_ws=True)
    if isinstance(val, list):
        return [_scrub_arg_value(item, depth + 1) for item in val]
    if isinstance(val, dict):
        return {str(k): _scrub_arg_value(v, depth + 1) for k, v in val.items()}
    return val


def _has_perm_strict(tool_name: str, permissions: dict | None) -> bool:
    if not isinstance(permissions, dict):
        return False
    perm = _TOOL_PERMS.get(tool_name)
    if not perm:
        return False
    if permissions.get(perm) is not True:
        return False
    if perm in ("novel_create", "novel_feedback") and permissions.get("novel") is not True:
        return False
    return True


def _detect_domains(text: str) -> list[str]:
    hints: list[str] = []
    for dom, pat in _DOMAIN_PATTERNS:
        if pat.search(text):
            hints.append(dom)
    return hints


def _has_unnegated_task(text: str) -> bool:
    if not text:
        return False
    has_domain = bool(_detect_domains(text))
    for m in _EXPLICIT_TASK_RE.finditer(text):
        prefix = text[max(0, m.start() - 6): m.start()]
        tail = text[m.end(): m.end() + 4]
        if _NEGATED_TASK_PREFIX_RE.search(prefix):
            continue
        if tail.startswith(("什么", "个啥", "个毛", "了个寂寞")):
            continue
        if has_domain or re.search(r"帮我|给我|替我|请|直接|顺便|写一|画一|搜一|查一|排查|规划|修复|整理|推荐", m.group(0)):
            return True
    return False


def _strip_wrapping_brackets(value: str) -> str:
    s = value.strip()
    pairs = (("《", "》"), ("「", "」"), ("『", "』"), ("【", "】"), ("“", "”"), ('"', '"'), ("'", "'"))
    changed = True
    while changed and len(s) >= 2:
        changed = False
        for lo, hi in pairs:
            if s.startswith(lo) and s.endswith(hi):
                inner = s[len(lo): len(s) - len(hi)].strip()
                if inner:
                    s = inner
                    changed = True
                    break
    return s


def _parse_cn_int(token: str) -> int | None:
    if not token:
        return None
    if token.isdigit():
        return int(token)
    total = 0
    current = 0
    for ch in token:
        if ch in _CN_DIGITS:
            current = _CN_DIGITS[ch]
        elif ch in _CN_UNITS:
            unit = _CN_UNITS[ch]
            if current == 0:
                current = 1
            total += current * unit
            current = 0
        else:
            return None
    return total + current


def _coerce_int(val) -> int | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, float):
        if math.isfinite(val) and val.is_integer():
            return int(val)
        return None
    if isinstance(val, int):
        return val
    if not isinstance(val, str):
        return None
    s = val.strip()
    if not s:
        return None
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    m_flt = re.fullmatch(r"(-?\d+)\.0+", s)
    if m_flt:
        return int(m_flt.group(1))
    m_ch = re.fullmatch(r"(?:ch(?:apter)?)\s*[#._-]?\s*(\d+)", s, re.IGNORECASE)
    if m_ch:
        return int(m_ch.group(1))
    m = re.fullmatch(r"第\s*([0-9一二两三四五六七八九十百千]+)\s*[章回节段镜集]?", s)
    if m:
        return _parse_cn_int(m.group(1))
    m_suf = re.fullmatch(r"([0-9一二两三四五六七八九十百千]+)\s*[章回节段镜集]", s)
    if m_suf:
        return _parse_cn_int(m_suf.group(1))
    m2 = re.fullmatch(r"([一二两三四五六七八九十百千]+)", s)
    if m2:
        return _parse_cn_int(m2.group(1))
    return None


def _coerce_bool(val) -> bool | None:
    if isinstance(val, bool):
        return val
    if isinstance(val, int) and val in (0, 1):
        return bool(val)
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1", "yes", "y", "on", "是"):
            return True
        if low in ("false", "0", "no", "n", "off", "否"):
            return False
    return None


def _safe_hint(text: str, limit: int = 360) -> str:
    cleaned = _strip_bold(_WS_RE.sub(" ", text).strip())
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 1].rstrip() + "。"
    return cleaned


def _city_mentioned_unnegated(text: str, city: str, city_stem: str) -> bool:
    if not text:
        return False
    candidates = [city] if city == city_stem else [city, city_stem]
    for tok in candidates:
        start = 0
        while True:
            idx = text.find(tok, start)
            if idx < 0:
                break
            prefix = text[max(0, idx - 12): idx]
            clause_start = max(
                prefix.rfind("，"), prefix.rfind(","), prefix.rfind("。"),
                prefix.rfind("；"), prefix.rfind(";"),
            )
            local_prefix = prefix[clause_start + 1:] if clause_start >= 0 else prefix
            if not _CITY_NEGATION_RE.search(local_prefix):
                return True
            start = idx + len(tok)
    return False


def _weather_city_validated(user_message: str, history: list[dict] | None, city: str) -> bool:
    city = city.strip()
    city_stem = city[:-1] if len(city) >= 3 and city.endswith("市") else city
    if len(city_stem) < 2 or city in _NON_CITY_GENERIC_WORDS or city_stem in _NON_CITY_GENERIC_WORDS:
        return False
    clean_msg = _scrub_for_routing(user_message) if isinstance(user_message, str) else ""
    if clean_msg:
        if (city in clean_msg or city_stem in clean_msg) and not _city_mentioned_unnegated(clean_msg, city, city_stem):
            return False
        if _city_mentioned_unnegated(clean_msg, city, city_stem):
            return True
    if isinstance(history, list):
        for turn in history:
            if not isinstance(turn, dict) or turn.get("role") != "user":
                continue
            content = turn.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            clean_turn = _scrub_for_routing(content)
            if not clean_turn:
                continue
            if not _WEATHER_HISTORY_CTX_RE.search(clean_turn):
                continue
            if _PAST_TRAVEL_ONLY_RE.search(clean_turn) and not _WEATHER_CTX_RE.search(clean_turn):
                continue
            if _city_mentioned_unnegated(clean_turn, city, city_stem):
                return True
    return False


def evaluate_tool_gate(
    message: str,
    history: list[dict] | None = None,
    *,
    mode: str = "friend",
    crisis_level: str | None = None,
    permissions: dict | None = None,
) -> dict:
    if _is_crisis(message, crisis_level):
        return {
            "allow_tools": False,
            "forbid": True,
            "forbid_reason": "crisis",
            "crisis_detected": True,
            "is_compound": False,
            "domain_hints": [],
        }
    if _norm_mode(mode) != "friend":
        return {
            "allow_tools": False,
            "forbid": True,
            "forbid_reason": "mode_mirror",
            "crisis_detected": False,
            "is_compound": False,
            "domain_hints": [],
        }
    raw = message.strip() if isinstance(message, str) else ""
    if not raw:
        return {
            "allow_tools": True,
            "forbid": False,
            "forbid_reason": "",
            "crisis_detected": False,
            "is_compound": False,
            "domain_hints": [],
        }

    clean = _scrub_for_routing(raw)
    if not clean:
        return {
            "allow_tools": False,
            "forbid": True,
            "forbid_reason": "pure_chitchat",
            "crisis_detected": False,
            "is_compound": False,
            "domain_hints": [],
        }

    if _PURE_GREETING_RE.match(clean):
        return {
            "allow_tools": False,
            "forbid": True,
            "forbid_reason": "pure_chitchat",
            "crisis_detected": False,
            "is_compound": False,
            "domain_hints": [],
        }

    domain_hints = _detect_domains(clean)
    has_roast = bool(_PURE_ROAST_RE.search(clean))
    has_compound_cue = bool(_COMPOUND_CUE_RE.search(clean)) or has_roast
    has_task = _has_unnegated_task(clean)

    forbid, reason = unified_intent.should_forbid_tools_unified(
        clean, history, mode="friend", crisis_level=None
    )

    if forbid and reason not in ("crisis", "mode_mirror"):
        if has_task and domain_hints and not _RHETORICAL_BLOCK_RE.search(clean):
            forbid = False
            reason = ""
    elif not forbid:
        if _RHETORICAL_BLOCK_RE.search(clean):
            forbid = True
            reason = "meta_comment" if re.search(r"你(?:刚才|刚刚|总是|老是|之前|答|说|回)", clean) else "complaint"
        elif has_compound_cue and not has_task and not _WEATHER_DIRECT_Q_RE.search(clean):
            forbid = True
            reason = "meta_comment" if re.search(r"你(?:刚才|刚刚|总是|老是|之前|答|说|回)", clean) else "complaint"

    if forbid:
        return {
            "allow_tools": False,
            "forbid": True,
            "forbid_reason": reason or "complaint",
            "crisis_detected": False,
            "is_compound": False,
            "domain_hints": [],
        }

    is_compound = bool(has_compound_cue and (has_task or bool(domain_hints)))
    return {
        "allow_tools": True,
        "forbid": False,
        "forbid_reason": "",
        "crisis_detected": False,
        "is_compound": is_compound,
        "domain_hints": domain_hints,
    }


def _should_keep_write_tool(tool_name: str, text: str) -> bool:
    if tool_name == "draft_discuss_task":
        return bool(_DISCUSS_TASK_KEEP_RE.search(text))
    if tool_name == "draft_discuss_note":
        return bool(_DISCUSS_NOTE_KEEP_RE.search(text))
    if tool_name == "draft_novel_feedback":
        return bool(_NOVEL_FEEDBACK_KEEP_RE.search(text))
    if tool_name == "draft_novel":
        return bool(_NOVEL_DRAFT_KEEP_RE.search(text)) and not bool(_NOVEL_DRAFT_NEG_RE.search(text))
    if tool_name == "start_film":
        return bool(_FILM_CREATE_KEEP_RE.search(text))
    return True


def _extract_current_turn_weather_city(text: str) -> str:
    return str(unified_intent._extract_weather_city(text) or "").strip()


def _pulse_has_domain(pulse_snapshot, domain: str, label: str) -> bool:
    if not pulse_snapshot:
        return False
    try:
        return bool(unified_intent._pulse_covers(pulse_snapshot, domain, label))
    except Exception:
        return False


def plan_autonomous_execution(
    message: str,
    *,
    history: list[dict] | None = None,
    permissions: dict | None = None,
    available_tools: list[str] | None = None,
    pulse_snapshot: dict | None = None,
    mode: str = "friend",
    crisis_level: str | None = None,
    prior_tool_results: list[dict] | None = None,
) -> dict:
    empty = {
        "forbid": False,
        "forbid_reason": "",
        "steps": [],
        "tool_names": [],
        "chaining_pattern": "",
        "needs_clarification": False,
        "missing_params": [],
        "clarification_question": "",
        "anti_deflection_hint": "",
        "blocked_tools": [],
    }
    gate = evaluate_tool_gate(
        message, history, mode=mode, crisis_level=crisis_level, permissions=permissions
    )
    if gate["forbid"]:
        empty["forbid"] = True
        empty["forbid_reason"] = gate["forbid_reason"]
        return empty

    clean = _scrub_for_routing(message)
    if not clean:
        return empty

    # Resolve non-weather coreferences only (NEVER fabricate weather city from history/memory).
    effective_msg = clean
    if isinstance(history, list) and history and not _WEATHER_CTX_RE.search(clean):
        try:
            resolved = context_resolver.resolve_coreference(clean, history)
            entities = resolved.get("resolved_entities") or {}
            if entities and "city" not in entities and resolved.get("resolved_message"):
                effective_msg = _scrub_for_routing(str(resolved["resolved_message"]))
        except Exception:
            effective_msg = clean

    discover_perms = {k: True for k in _ALL_PERM_KEYS}
    raw_plan = unified_intent.plan_tool_chain(
        effective_msg,
        pulse_snapshot=None,
        permissions=discover_perms,
        history=None,
        mode="friend",
        crisis_level=None,
    )

    discovered: dict[str, dict] = {}
    for st in raw_plan.get("steps") or []:
        t_name = str(st.get("tool") or st.get("name") or "")
        if not t_name or t_name not in _TOOL_SPEC_BY_NAME:
            continue
        if not _should_keep_write_tool(t_name, effective_msg):
            continue
        discovered[t_name] = {
            "tool": t_name,
            "arguments": dict(st.get("arguments") or st.get("args") or {}),
            "requires_confirmation_card": t_name in _CONFIRM_CARD_TOOLS,
            "stage": 1,
            "depends_on": None,
        }

    missing_params: list[str] = list(raw_plan.get("missing_params") or raw_plan.get("missing") or [])

    if "get_weather" in discovered:
        city = _extract_current_turn_weather_city(clean)
        if not city or len(city) < 2 or city in _NON_CITY_GENERIC_WORDS:
            discovered.pop("get_weather", None)
            if "city" not in missing_params:
                missing_params.append("city")
        else:
            discovered["get_weather"]["arguments"] = {"city": city}

    if "web_search" in discovered and _FETCH_AFTER_SEARCH_RE.search(effective_msg):
        discovered.setdefault("fetch_card", {
            "tool": "fetch_card",
            "arguments": {"query": effective_msg[:1500]},
            "requires_confirmation_card": False,
            "stage": 2,
            "depends_on": "web_search",
        })

    completed_tools: set[str] = set()
    for res in (prior_tool_results or []):
        if isinstance(res, dict) and res.get("ok", True) is not False:
            tn = res.get("tool") or res.get("name")
            if isinstance(tn, str) and tn:
                completed_tools.add(tn)

    domain_pulse_map = {
        "list_novels": ("novel", "书斋", _NOVEL_CTX_RE),
        "list_studio_projects": ("studio", "短片工作室", _STUDIO_CTX_RE),
        "list_discuss_groups": ("discuss", "讨论群", _DISCUSS_CTX_RE),
    }
    has_novel_read_cue = bool(re.search(
        r"读|讲了什么|写了什么|内容|正文|原文|第[0-9一二三四五六七八九十]+章|里面有什么|读一遍|展开说说|开头|结尾",
        effective_msg,
    ))
    write_only_novel = (
        ("draft_novel_feedback" in discovered or "draft_novel" in discovered or "start_film" in discovered)
        and not has_novel_read_cue
    )

    for list_tool, read_tool, detail_re in _LIST_READ_PAIRS:
        if list_tool == "list_novels" and write_only_novel:
            continue
        dom_key, dom_label, ctx_re = domain_pulse_map[list_tool]
        if not ctx_re.search(effective_msg):
            continue
        wants_detail = bool(detail_re.search(effective_msg)) or (read_tool in discovered)
        if not wants_detail:
            continue
        if list_tool in completed_tools or _pulse_has_domain(pulse_snapshot, dom_key, dom_label):
            if read_tool not in discovered:
                discovered[read_tool] = {
                    "tool": read_tool,
                    "arguments": (
                        {"detail": "summary"} if read_tool == "read_studio_project"
                        else ({"part": "output"} if read_tool == "read_discuss_group" else {})
                    ),
                    "requires_confirmation_card": False,
                    "stage": 1,
                    "depends_on": None,
                }
            continue
        if list_tool not in discovered:
            discovered[list_tool] = {
                "tool": list_tool,
                "arguments": {},
                "requires_confirmation_card": False,
                "stage": 1,
                "depends_on": None,
            }
        if read_tool not in discovered:
            default_args: dict = {}
            if read_tool == "read_studio_project":
                default_args = {"detail": "storyboard" if "分镜" in effective_msg or "镜头" in effective_msg else "summary"}
            elif read_tool == "read_discuss_group":
                default_args = {"part": "output" if any(k in effective_msg for k in ("成果", "最新", "输出", "结论", "结果", "聊了什么", "说了什么")) else "progress"}
            discovered[read_tool] = {
                "tool": read_tool,
                "arguments": default_args,
                "requires_confirmation_card": False,
                "stage": 2,
                "depends_on": list_tool,
            }
        else:
            discovered[read_tool]["stage"] = 2
            discovered[read_tool]["depends_on"] = list_tool

    if "web_search" in discovered and "fetch_card" in discovered and "web_search" not in completed_tools:
        discovered["web_search"]["stage"] = 1
        discovered["web_search"]["depends_on"] = None
        discovered["fetch_card"]["stage"] = 2
        discovered["fetch_card"]["depends_on"] = "web_search"

    avail_set = set(available_tools) if available_tools is not None else None
    blocked_tools: list[str] = []

    def _mark_blocked(name: str) -> None:
        if name not in blocked_tools:
            blocked_tools.append(name)

    def _is_allowed(name: str) -> bool:
        if not _has_perm_strict(name, permissions):
            return False
        if avail_set is not None and name not in avail_set:
            return False
        return True

    key_order = list(discovered.keys())
    ordered_candidates = sorted(
        discovered.values(),
        key=lambda s: (s["stage"], key_order.index(s["tool"])),
    )
    accepted: dict[str, dict] = {}
    for st in ordered_candidates:
        t_name = st["tool"]
        dep = st["depends_on"]
        if not _is_allowed(t_name):
            _mark_blocked(t_name)
            continue
        if dep is not None and dep not in accepted and dep not in completed_tools:
            _mark_blocked(t_name)
            continue
        accepted[t_name] = st

    steps = sorted(accepted.values(), key=lambda s: (s["stage"], 0 if s["depends_on"] is None else 1))
    tool_names = [s["tool"] for s in steps]

    has_list_read = any(
        s["depends_on"] in ("list_novels", "list_studio_projects", "list_discuss_groups")
        for s in steps
    )
    has_search_fetch = any(
        s["tool"] == "fetch_card" and s["depends_on"] == "web_search"
        for s in steps
    )
    if not steps:
        chaining_pattern = ""
    elif has_list_read:
        chaining_pattern = "list_then_read"
    elif has_search_fetch:
        chaining_pattern = "search_then_fetch"
    elif len(steps) >= 2:
        chaining_pattern = "multi_tool_parallel"
    else:
        chaining_pattern = "single_tool"

    if "city" in missing_params and not _is_allowed("get_weather") and "get_weather" not in accepted:
        if _WEATHER_CTX_RE.search(clean):
            _mark_blocked("get_weather")
            missing_params = [m for m in missing_params if m != "city"]

    needs_clarification = bool(missing_params)
    clarification_question = ""
    if "city" in missing_params:
        clarification_question = _safe_hint("你想查询哪个城市的天气？请告诉我城市名称。")

    anti_deflection_hint = ""
    if steps:
        parts = ["请直接调用已规划工具完成任务，不要空口推托或让用户自己查询。"]
        if chaining_pattern == "list_then_read":
            parts.append("先完成列表定位，再继续读取详情或正文，不要停在列表。")
        elif chaining_pattern == "search_then_fetch":
            parts.append("先搜索定位候选链接，再继续打开正文提炼要点。")
        elif chaining_pattern == "multi_tool_parallel":
            parts.append("请逐项完成全部已规划工具，不要遗漏子任务。")
        if any(s["requires_confirmation_card"] for s in steps):
            parts.append("涉及确认卡的写操作只能生成待确认草稿卡，绝不声称已提交或已完成。")
        anti_deflection_hint = _safe_hint("".join(parts), limit=360)

    return {
        "forbid": False,
        "forbid_reason": "",
        "steps": steps,
        "tool_names": tool_names,
        "chaining_pattern": chaining_pattern,
        "needs_clarification": needs_clarification,
        "missing_params": missing_params,
        "clarification_question": clarification_question,
        "anti_deflection_hint": anti_deflection_hint,
        "blocked_tools": blocked_tools,
    }


def repair_tool_call(
    tool_name: str,
    arguments: dict | str | None,
    *,
    client_names: set[str] | list[str] | tuple[str, ...] | None = None,
    permissions: dict | None = None,
    user_message: str = "",
    history: list[dict] | None = None,
    mode: str = "friend",
    crisis_level: str | None = None,
    tool_error: str | None = None,
    is_runtime_exception: bool = False,
) -> dict:
    is_crisis = _is_crisis(user_message, crisis_level)

    raw_name = tool_name.strip() if isinstance(tool_name, str) else ""
    norm_key = _camel_to_snake(raw_name)
    canonical = (
        raw_name if raw_name in _TOOL_SPEC_BY_NAME
        else (norm_key if norm_key in _TOOL_SPEC_BY_NAME else _TOOL_ALIASES.get(norm_key, ""))
    )

    json_bad = False
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments)
            args = dict(parsed) if isinstance(parsed, dict) else {}
        except (ValueError, TypeError, RecursionError):
            args = {}
            json_bad = True
    elif isinstance(arguments, dict):
        args = dict(arguments)
    else:
        args = {}

    if is_runtime_exception:
        return {
            "accepted": False,
            "tool_name": raw_name,
            "repaired_from": "",
            "arguments": _scrub_arg_value(args),
            "repairs_applied": [],
            "recoverable": False,
            "retry_suggested": False,
            "error_message": _C1_RUNTIME_ERROR,
            "recovery_hint": "",
            "requires_confirmation_card": canonical in _CONFIRM_CARD_TOOLS,
        }

    if is_crisis:
        return {
            "accepted": False,
            "tool_name": raw_name,
            "repaired_from": "",
            "arguments": {},
            "repairs_applied": [],
            "recoverable": False,
            "retry_suggested": False,
            "error_message": "当前处于危机支持轮，已暂停工具调用",
            "recovery_hint": "",
            "requires_confirmation_card": False,
        }

    if _norm_mode(mode) != "friend":
        return {
            "accepted": False,
            "tool_name": raw_name,
            "repaired_from": "",
            "arguments": {},
            "repairs_applied": [],
            "recoverable": False,
            "retry_suggested": False,
            "error_message": "当前模式不调用工具",
            "recovery_hint": "",
            "requires_confirmation_card": False,
        }

    # Strict default-deny permission check MUST run BEFORE client_names check.
    if canonical and not _has_perm_strict(canonical, permissions):
        return {
            "accepted": False,
            "tool_name": raw_name,
            "repaired_from": "",
            "arguments": {},
            "repairs_applied": [],
            "recoverable": False,
            "retry_suggested": False,
            "error_message": "当前未授权使用该工具",
            "recovery_hint": _safe_hint("该工具未获授权，请勿重试或绕过权限，如实向用户说明。"),
            "requires_confirmation_card": False,
        }

    if not canonical and (not isinstance(permissions, dict) or not any(v is True for v in permissions.values())):
        return {
            "accepted": False,
            "tool_name": raw_name,
            "repaired_from": "",
            "arguments": {},
            "repairs_applied": [],
            "recoverable": False,
            "retry_suggested": False,
            "error_message": "当前未授权使用工具",
            "recovery_hint": _safe_hint("当前未授予任何工具权限，请勿重试，如实向用户说明。"),
            "requires_confirmation_card": False,
        }

    allowed_client = set(client_names) if client_names is not None else set(_ALL_TOOL_NAMES)
    if not canonical or canonical not in allowed_client:
        avail_sample = sorted(
            t for t in allowed_client
            if t in _TOOL_SPEC_BY_NAME and _has_perm_strict(t, permissions)
        )[:6]
        if avail_sample:
            hint = f"工具不可用或未开放，请改用已开放且已授权工具：{', '.join(avail_sample)}。"
            recoverable = True
            retry = True
        else:
            hint = "当前工具不可用且没有已开放的授权替代工具，请如实说明限制。"
            recoverable = bool(canonical)
            retry = bool(canonical)
        return {
            "accepted": False,
            "tool_name": raw_name,
            "repaired_from": "",
            "arguments": _scrub_arg_value(args),
            "repairs_applied": [],
            "recoverable": recoverable,
            "retry_suggested": retry,
            "error_message": "工具暂时不可用",
            "recovery_hint": _safe_hint(hint),
            "requires_confirmation_card": False,
        }

    repairs: list[str] = []
    repaired_from = raw_name if canonical != raw_name else ""
    if repaired_from:
        repairs.append(f"alias:{repaired_from}->{canonical}")

    scrubbed_args = _scrub_arg_value(args)
    if scrubbed_args != args:
        repairs.append("sanitized_args")
    args = scrubbed_args

    if json_bad:
        return {
            "accepted": False,
            "tool_name": canonical,
            "repaired_from": repaired_from,
            "arguments": {},
            "repairs_applied": repairs,
            "recoverable": True,
            "retry_suggested": True,
            "error_message": "工具参数 JSON 格式无效",
            "recovery_hint": _safe_hint("请重新输出合法的 JSON 对象参数后重试。"),
            "requires_confirmation_card": canonical in _CONFIRM_CARD_TOOLS,
        }

    # Normalize title brackets, integer strings (rejecting bools/invalid ints), boolean strings.
    for key in list(args.keys()):
        val = args[key]
        if key in _TITLE_KEYS and isinstance(val, str):
            stripped = _strip_wrapping_brackets(val)
            if stripped != val:
                args[key] = stripped
                repairs.append(f"strip_brackets:{key}")
        elif key in _INT_KEYS:
            if isinstance(val, bool):
                return {
                    "accepted": False,
                    "tool_name": canonical,
                    "repaired_from": repaired_from,
                    "arguments": args,
                    "repairs_applied": repairs,
                    "recoverable": True,
                    "retry_suggested": True,
                    "error_message": "工具参数类型无效",
                    "recovery_hint": _safe_hint(f"参数 {key} 必须为整数，不能传布尔值，请修正后重试。"),
                    "requires_confirmation_card": canonical in _CONFIRM_CARD_TOOLS,
                }
            if val is None or (isinstance(val, str) and not val.strip()):
                continue
            if type(val) is int:
                coerced = val
            else:
                coerced = _coerce_int(val)
                if coerced is None:
                    return {
                        "accepted": False,
                        "tool_name": canonical,
                        "repaired_from": repaired_from,
                        "arguments": args,
                        "repairs_applied": repairs,
                        "recoverable": True,
                        "retry_suggested": True,
                        "error_message": "工具参数类型无效",
                        "recovery_hint": _safe_hint(f"参数 {key} 必须为有效整数，请修正后重试。"),
                        "requires_confirmation_card": canonical in _CONFIRM_CARD_TOOLS,
                    }
                args[key] = coerced
                repairs.append(f"coerce_int:{key}")
            if key in _POSITIVE_INT_KEYS and coerced <= 0:
                return {
                    "accepted": False,
                    "tool_name": canonical,
                    "repaired_from": repaired_from,
                    "arguments": args,
                    "repairs_applied": repairs,
                    "recoverable": True,
                    "retry_suggested": True,
                    "error_message": "工具参数超出范围",
                    "recovery_hint": _safe_hint(f"参数 {key} 必须为正整数，请修正后重试。"),
                    "requires_confirmation_card": canonical in _CONFIRM_CARD_TOOLS,
                }
            if key == "offset" and coerced < 0:
                return {
                    "accepted": False,
                    "tool_name": canonical,
                    "repaired_from": repaired_from,
                    "arguments": args,
                    "repairs_applied": repairs,
                    "recoverable": True,
                    "retry_suggested": True,
                    "error_message": "工具参数超出范围",
                    "recovery_hint": _safe_hint("参数 offset 不能为负数，请修正后重试。"),
                    "requires_confirmation_card": canonical in _CONFIRM_CARD_TOOLS,
                }
        elif key in _BOOL_KEYS and not isinstance(val, bool):
            if val is None or (isinstance(val, str) and not val.strip()):
                continue
            coerced_b = _coerce_bool(val)
            if coerced_b is None:
                return {
                    "accepted": False,
                    "tool_name": canonical,
                    "repaired_from": repaired_from,
                    "arguments": args,
                    "repairs_applied": repairs,
                    "recoverable": True,
                    "retry_suggested": True,
                    "error_message": "工具参数类型无效",
                    "recovery_hint": _safe_hint(f"参数 {key} 必须为布尔值 true 或 false，请修正后重试。"),
                    "requires_confirmation_card": canonical in _CONFIRM_CARD_TOOLS,
                }
            args[key] = coerced_b
            repairs.append(f"coerce_bool:{key}")

    if canonical == "read_novel":
        sc_val = args.get("start_chapter")
        ec_val = args.get("end_chapter")
        if type(sc_val) is int and type(ec_val) is int and ec_val < sc_val:
            return {
                "accepted": False,
                "tool_name": canonical,
                "repaired_from": repaired_from,
                "arguments": args,
                "repairs_applied": repairs,
                "recoverable": True,
                "retry_suggested": True,
                "error_message": "章节范围无效",
                "recovery_hint": _safe_hint("end_chapter 不能小于 start_chapter，请调整章节范围后重试。"),
                "requires_confirmation_card": False,
            }

    # Strict tool-specific enum normalizations (reject unknown non-empty values).
    if canonical == "get_hot_topics":
        src_raw = args.get("source")
        if isinstance(src_raw, str) and src_raw.strip():
            src_key = re.sub(r"\s+", "", src_raw).lower()
            mapped = _HOT_SOURCE_ALIASES.get(src_key)
            if not mapped:
                src_stem = _HOT_SOURCE_SUFFIX_RE.sub("", src_key)
                if src_stem:
                    mapped = _HOT_SOURCE_ALIASES.get(src_stem)
            if mapped:
                if mapped != src_raw:
                    args["source"] = mapped
                    repairs.append(f"norm_source:{src_raw}->{mapped}")
            else:
                return {
                    "accepted": False,
                    "tool_name": canonical,
                    "repaired_from": repaired_from,
                    "arguments": args,
                    "repairs_applied": repairs,
                    "recoverable": True,
                    "retry_suggested": True,
                    "error_message": "不支持该热榜平台",
                    "recovery_hint": _safe_hint(
                        f"请将 source 改为以下有效平台之一：{'、'.join(_VALID_HOT_SOURCES)}，然后重试。"
                    ),
                    "requires_confirmation_card": False,
                }
        else:
            return {
                "accepted": False,
                "tool_name": canonical,
                "repaired_from": repaired_from,
                "arguments": args,
                "repairs_applied": repairs,
                "recoverable": True,
                "retry_suggested": True,
                "error_message": "缺少热榜平台参数",
                "recovery_hint": _safe_hint(
                    f"请补充 source 参数，可选平台为：{'、'.join(_VALID_HOT_SOURCES)}。"
                ),
                "requires_confirmation_card": False,
            }

    if canonical == "generate_image":
        ar_raw = args.get("aspect_ratio")
        if ar_raw is not None and not (isinstance(ar_raw, str) and not ar_raw.strip()):
            if not isinstance(ar_raw, str):
                mapped_ar = None
            else:
                ar_key = re.sub(r"\s+", "", ar_raw).lower()
                mapped_ar = _ASPECT_RATIO_ALIASES.get(ar_key)
            if not mapped_ar:
                return {
                    "accepted": False,
                    "tool_name": canonical,
                    "repaired_from": repaired_from,
                    "arguments": args,
                    "repairs_applied": repairs,
                    "recoverable": True,
                    "retry_suggested": True,
                    "error_message": "画幅比例参数不支持",
                    "recovery_hint": _safe_hint(
                        f"请将 aspect_ratio 改为以下有效值之一：{'、'.join(_VALID_ASPECT_RATIOS)}，然后重试。"
                    ),
                    "requires_confirmation_card": False,
                }
            if mapped_ar != ar_raw:
                args["aspect_ratio"] = mapped_ar
                repairs.append(f"norm_aspect_ratio:{ar_raw}->{mapped_ar}")

        m_raw = args.get("model")
        if m_raw is not None and not (isinstance(m_raw, str) and not m_raw.strip()):
            if not isinstance(m_raw, str):
                mapped_m = None
            else:
                m_key = m_raw.strip().lower()
                mapped_m = _IMAGE_MODEL_ALIASES.get(m_key)
            if not mapped_m:
                return {
                    "accepted": False,
                    "tool_name": canonical,
                    "repaired_from": repaired_from,
                    "arguments": args,
                    "repairs_applied": repairs,
                    "recoverable": True,
                    "retry_suggested": True,
                    "error_message": "生图模型参数不支持",
                    "recovery_hint": _safe_hint(
                        f"请将 model 改为以下有效值之一：{'、'.join(_VALID_IMAGE_MODELS)}，然后重试。"
                    ),
                    "requires_confirmation_card": False,
                }
            if mapped_m != m_raw:
                args["model"] = mapped_m
                repairs.append(f"norm_model:{m_raw}->{mapped_m}")

    if canonical == "read_studio_project":
        d_raw = args.get("detail")
        if d_raw is not None and not (isinstance(d_raw, str) and not d_raw.strip()):
            if not isinstance(d_raw, str):
                mapped_d = None
            else:
                d_key = d_raw.strip().lower()
                mapped_d = _STUDIO_DETAIL_ALIASES.get(d_key)
            if not mapped_d:
                return {
                    "accepted": False,
                    "tool_name": canonical,
                    "repaired_from": repaired_from,
                    "arguments": args,
                    "repairs_applied": repairs,
                    "recoverable": True,
                    "retry_suggested": True,
                    "error_message": "项目详情类型参数不支持",
                    "recovery_hint": _safe_hint(
                        f"请将 detail 改为以下有效值之一：{'、'.join(_VALID_STUDIO_DETAILS)}，然后重试。"
                    ),
                    "requires_confirmation_card": False,
                }
            if mapped_d != d_raw:
                args["detail"] = mapped_d
                repairs.append(f"norm_detail:{d_raw}->{mapped_d}")

    if canonical == "read_discuss_group":
        p_raw = args.get("part")
        if p_raw is not None and not (isinstance(p_raw, str) and not p_raw.strip()):
            if not isinstance(p_raw, str):
                mapped_p = None
            else:
                p_key = p_raw.strip().lower()
                mapped_p = _DISCUSS_PART_ALIASES.get(p_key)
            if not mapped_p:
                return {
                    "accepted": False,
                    "tool_name": canonical,
                    "repaired_from": repaired_from,
                    "arguments": args,
                    "repairs_applied": repairs,
                    "recoverable": True,
                    "retry_suggested": True,
                    "error_message": "讨论群分块参数不支持",
                    "recovery_hint": _safe_hint(
                        f"请将 part 改为以下有效值之一：{'、'.join(_VALID_DISCUSS_PARTS)}，然后重试。"
                    ),
                    "requires_confirmation_card": False,
                }
            if mapped_p != p_raw:
                args["part"] = mapped_p
                repairs.append(f"norm_part:{p_raw}->{mapped_p}")

    # Three-layer anti-fabrication guard for get_weather city.
    if canonical == "get_weather":
        city = str(args.get("city") or "").strip()
        if not city or not _weather_city_validated(user_message, history, city):
            args.pop("city", None)
            return {
                "accepted": False,
                "tool_name": canonical,
                "repaired_from": repaired_from,
                "arguments": args,
                "repairs_applied": repairs,
                "recoverable": True,
                "retry_suggested": False,
                "error_message": "主人没有说过这个城市，请先问主人想查哪个城市",
                "recovery_hint": _safe_hint("请先向用户询问想查询的具体城市，不要猜测或从记忆中填入城市。"),
                "requires_confirmation_card": False,
            }

    # Check required fields (read_novel accepts either book or book_title without renaming).
    spec = _TOOL_SPEC_BY_NAME[canonical]
    missing_req: list[str] = []
    for req in spec["required"]:
        if canonical == "read_novel" and req == "book":
            b_val = args.get("book")
            bt_val = args.get("book_title")
            if (isinstance(b_val, str) and b_val.strip()) or (isinstance(bt_val, str) and bt_val.strip()):
                continue
            missing_req.append("book/book_title")
            continue
        val = args.get(req)
        if val is None or (isinstance(val, str) and not val.strip()):
            missing_req.append(req)
    if missing_req:
        return {
            "accepted": False,
            "tool_name": canonical,
            "repaired_from": repaired_from,
            "arguments": args,
            "repairs_applied": repairs,
            "recoverable": True,
            "retry_suggested": True,
            "error_message": "工具参数不完整，请先向主人询问",
            "recovery_hint": _safe_hint(f"请补充缺失参数：{', '.join(missing_req)}，然后重试调用 {canonical}。"),
            "requires_confirmation_card": canonical in _CONFIRM_CARD_TOOLS,
        }

    if tool_error:
        sanitized_err = _safe_hint(tool_envelope.sanitize_tool_error(canonical, tool_error), limit=120)
        return {
            "accepted": False,
            "tool_name": canonical,
            "repaired_from": repaired_from,
            "arguments": args,
            "repairs_applied": repairs,
            "recoverable": True,
            "retry_suggested": True,
            "error_message": sanitized_err,
            "recovery_hint": _safe_hint(f"{sanitized_err} 可检查参数或稍后重试。"),
            "requires_confirmation_card": canonical in _CONFIRM_CARD_TOOLS,
        }

    return {
        "accepted": True,
        "tool_name": canonical,
        "repaired_from": repaired_from,
        "arguments": args,
        "repairs_applied": repairs,
        "recoverable": False,
        "retry_suggested": False,
        "error_message": "",
        "recovery_hint": "",
        "requires_confirmation_card": canonical in _CONFIRM_CARD_TOOLS,
    }


def _has_confirm_card_context(trace: list[dict], cards: list[dict]) -> bool:
    for item in trace:
        tn = str(item.get("tool") or item.get("name") or "")
        if tn in _CONFIRM_CARD_TOOLS:
            return True
    for card in cards:
        src = str(card.get("source") or card.get("tool") or card.get("type") or "").lower()
        if any(k in src for k in ("novel_feedback", "draft_novel", "start_film", "discuss_task", "discuss_note", "confirm")):
            return True
    return False


def _has_confirm_overclaim(text: str) -> bool:
    for m in _OVERCLAIM_RE.finditer(text):
        prefix = text[max(0, m.start() - 10): m.start()]
        if _NEGATED_CLAIM_BEFORE_RE.search(prefix):
            continue
        return True
    return False


def _is_lazy_card_dump(text: str) -> bool:
    if not text or len(text) > 48:
        return False
    if _SUBSTANTIVE_FACT_RE.search(text):
        return False
    if _LAZY_CARD_CORE_RE.search(text) and _LAZY_CARD_VERB_RE.search(text):
        return True
    if len(text) <= 28 and _LAZY_BARE_DUMP_RE.search(text):
        return True
    return False


def evaluate_completion_quality(
    user_message: str,
    assistant_text: str,
    *,
    tool_trace: list[dict] | None = None,
    cards_sent: list[dict] | None = None,
    planned_steps: list[dict] | None = None,
    available_tools: list[str] | None = None,
    permissions: dict | None = None,
    mode: str = "friend",
    crisis_level: str | None = None,
    prior_nudges: int = 0,
) -> dict:
    clean_ok = {
        "ok": True,
        "needs_nudge": False,
        "issues": [],
        "nudge_message": "",
        "severity": "none",
    }
    if prior_nudges >= 1:
        return clean_ok
    if _is_crisis(user_message, crisis_level):
        return clean_ok
    if _norm_mode(mode) != "friend":
        return clean_ok

    msg_clean = _scrub_for_routing(user_message)
    text = (assistant_text or "").strip() if isinstance(assistant_text, str) else ""
    trace = [t for t in (tool_trace or []) if isinstance(t, dict)]
    cards = [c for c in (cards_sent or []) if isinstance(c, dict)]

    called_tools = {
        str(t.get("tool") or t.get("name") or "")
        for t in trace
        if t.get("tool") or t.get("name")
    }
    ok_tools = {
        str(t.get("tool") or t.get("name") or "")
        for t in trace
        if t.get("ok", True) is not False and (t.get("tool") or t.get("name"))
    }
    # Honest C1 exemption ONLY when tool_trace genuinely records a failed C1 runtime error.
    has_c1_error = any(
        t.get("ok") is False and _C1_RUNTIME_ERROR in str(t.get("error") or "")
        for t in trace
    )

    avail_set = set(available_tools) if available_tools is not None else set(_ALL_TOOL_NAMES)
    avail_auth_set = {t for t in avail_set if _has_perm_strict(t, permissions)}

    issues: list[str] = []

    # 1. Confirm-card overclaim (no global hedge exemption; only verb-adjacent negation protects drafts).
    if text and _has_confirm_card_context(trace, cards):
        if _has_confirm_overclaim(text):
            issues.append("confirm_card_overclaim")

    # 2. Completely empty response with no cards.
    if not text and not cards:
        issues.append("empty_no_card")

    gate = evaluate_tool_gate(
        msg_clean, None, mode="friend", crisis_level=None, permissions=permissions
    )
    if not gate["forbid"] and not has_c1_error:
        # 3. Fake refusal: pushed back without calling an available authorized tool.
        if not called_tools and text and _FAKE_REFUSAL_RE.search(text):
            plan = plan_autonomous_execution(
                msg_clean,
                permissions=permissions,
                available_tools=available_tools,
                mode="friend",
                crisis_level=None,
            )
            if plan["tool_names"] or ("web_search" in avail_auth_set and _INFO_QUERY_CUE_RE.search(msg_clean)):
                issues.append("fake_refusal")

        # 4. Stopped at list_* when user asked for details/content and read_* is available.
        for list_tool, read_tool, detail_re in _LIST_READ_PAIRS:
            if (
                list_tool in ok_tools
                and read_tool not in called_tools
                and read_tool in avail_auth_set
                and detail_re.search(msg_clean)
            ):
                issues.append("stopped_at_list")
                break

        # 5. Missing compound task items.
        expected_tools: list[str] = []
        if planned_steps:
            for st in planned_steps:
                if isinstance(st, dict):
                    tn = str(st.get("tool") or st.get("name") or "")
                    if tn in avail_auth_set and tn not in expected_tools:
                        expected_tools.append(tn)
        else:
            plan = plan_autonomous_execution(
                msg_clean,
                permissions=permissions,
                available_tools=available_tools,
                mode="friend",
                crisis_level=None,
            )
            expected_tools = [t for t in plan["tool_names"] if t in avail_auth_set]

        if len(expected_tools) >= 2:
            missing_tools = [t for t in expected_tools if t not in called_tools]
            if missing_tools and (called_tools or not _CLARIFY_QUESTION_RE.search(text)) and "fake_refusal" not in issues:
                issues.append("missing_compound_task")

        # 6. Lazy card dump (non-image data card + boilerplate-only reply without facts).
        has_data_card = any(
            str(c.get("source") or c.get("type") or "").lower() not in _NON_DATA_CARD_TYPES
            for c in cards
        )
        if has_data_card and _is_lazy_card_dump(text):
            issues.append("lazy_card_dump")

    if not issues:
        return clean_ok

    severity = "critical" if "confirm_card_overclaim" in issues else "warn"
    hints: list[str] = []
    if "confirm_card_overclaim" in issues:
        hints.append("确认卡操作尚未正式提交，请更正表述并明确提醒待用户点击确认卡确认。")
    if "empty_no_card" in issues:
        hints.append("回复为空且没有卡片，请补充清晰有用的文字答复。")
    if "fake_refusal" in issues:
        hints.append("当前有可用且已授权的工具，请直接调用工具查询，不要推托让用户自己查。")
    if "stopped_at_list" in issues:
        hints.append("用户需要具体内容或详情，请继续调用对应的读取工具，不要停留在列表阶段。")
    if "missing_compound_task" in issues:
        hints.append("复合请求尚未全部完成，请补调遗漏的工具并汇总全部结果。")
    if "lazy_card_dump" in issues:
        hints.append("不要只提示查看卡片，请用简洁的话提炼卡片里的关键要点。")

    return {
        "ok": False,
        "needs_nudge": True,
        "issues": issues,
        "nudge_message": _safe_hint("".join(hints), limit=260),
        "severity": severity,
    }

# ───────────────────────── Runtime Integration Wrappers ─────────────────────────

AUTONOMY_NUDGE_ENV = "CHLOE_AGENT_AUTONOMY_NUDGE"
HIGH_CONFIDENCE_NUDGE_ISSUES = frozenset({
    "confirm_card_overclaim",
    "stopped_at_list",
    "fake_refusal",
})


def autonomy_nudge_enabled() -> bool:
    """Default enabled ("1"); literal "0" disables bounded self-correction nudge."""
    return os.getenv(AUTONOMY_NUDGE_ENV, "1") != "0"


def permissions_from_tools(
    tool_names: set[str] | list[str] | tuple[str, ...] | frozenset[str] | None,
) -> dict[str, bool]:
    """Derive strict default-deny permission dict solely from authorized tool names."""
    perms = {key: False for key in _ALL_PERM_KEYS}
    if not tool_names:
        return perms
    allowed = {str(name) for name in tool_names if isinstance(name, str)}
    for tool_name in allowed:
        perm = _TOOL_PERMS.get(tool_name)
        if perm:
            perms[perm] = True
    return perms


def build_autonomy_brief(
    message: str,
    *,
    history: list[dict] | None = None,
    permissions: dict | None = None,
    available_tools: list[str] | set[str] | tuple[str, ...] | frozenset[str] | None = None,
    pulse_snapshot: dict | None = None,
    lessons: list[dict] | None = None,
    user_id: str = "",
    mode: str = "friend",
    crisis_level: str | None = None,
    forbid_tools: bool = False,
    max_chars: int = 360,
) -> str:
    """Compose a compact, safe autonomy brief (anti-deflection plan + active lessons)."""
    if forbid_tools or _is_crisis(message, crisis_level) or _norm_mode(mode) != "friend":
        return ""
    cap = min(max(0, int(max_chars)), 360)
    if cap == 0:
        return ""
    gate = evaluate_tool_gate(
        message, history, mode=mode, crisis_level=crisis_level, permissions=permissions
    )
    if gate["forbid"]:
        return ""
    avail_list = (
        sorted(str(name) for name in available_tools if isinstance(name, str))
        if available_tools is not None
        else None
    )
    plan = plan_autonomous_execution(
        message,
        history=history,
        permissions=permissions,
        available_tools=avail_list,
        pulse_snapshot=pulse_snapshot,
        mode=mode,
        crisis_level=crisis_level,
    )
    segments: list[str] = []
    hint = str(plan.get("anti_deflection_hint") or "").strip()
    if hint:
        cleaned_hint = _safe_hint(hint, limit=min(220, cap))
        if cleaned_hint:
            segments.append(cleaned_hint)
    if lessons and user_id:
        remaining = cap - sum(len(s) for s in segments) - (1 if segments else 0)
        if remaining >= 12:
            from services.runtime_evolution import render_evolved_guidance

            evolved = render_evolved_guidance(
                lessons,
                user_id=user_id,
                domain_hints=gate.get("domain_hints"),
                permissions=permissions,
                allow_tools=True,
                mode=mode,
                crisis_level=crisis_level,
                user_message=message,
                max_chars=min(260, remaining),
            )
            guidance = str(evolved.get("guidance") or "").strip()
            if guidance:
                cleaned_guidance = _safe_hint(guidance, limit=remaining)
                if cleaned_guidance:
                    segments.append(cleaned_guidance)
    if not segments:
        return ""
    brief = "\n".join(segments)
    if len(brief) > cap:
        brief = brief[: cap - 1].rstrip() + "。"
    return brief


def format_tool_recovery(
    repair_result: dict | None,
    *,
    is_runtime_exception: bool = False,
) -> str:
    """Format tool failure/recovery feedback while preserving the exact C1 exception string."""
    if is_runtime_exception:
        return _C1_RUNTIME_ERROR
    if not isinstance(repair_result, dict):
        return "工具暂时不可用"
    err = _safe_hint(str(repair_result.get("error_message") or "").strip(), limit=140)
    hint = _safe_hint(str(repair_result.get("recovery_hint") or "").strip(), limit=180)
    if err == _C1_RUNTIME_ERROR:
        return _C1_RUNTIME_ERROR
    if err and hint and hint not in err:
        return _safe_hint(f"{err}；{hint}", limit=260)
    return err or hint or "工具暂时不可用"


def should_trigger_autonomy_nudge(
    eval_result: dict | None,
    *,
    cards_sent: list[dict] | None = None,
    image_success: bool = False,
    tool_trace: list[dict] | None = None,
    prior_nudges: int = 0,
) -> bool:
    """Strict high-confidence guard preventing spurious nudges on normal/card/image/error turns."""
    if not autonomy_nudge_enabled() or prior_nudges >= 1:
        return False
    if not isinstance(eval_result, dict) or not eval_result.get("needs_nudge"):
        return False
    nudge_msg = str(eval_result.get("nudge_message") or "").strip()
    if not nudge_msg:
        return False
    issues = {str(item) for item in (eval_result.get("issues") or ())}
    if "confirm_card_overclaim" in issues:
        return True
    if cards_sent or image_success:
        return False
    if any(isinstance(t, dict) and t.get("ok") is False for t in (tool_trace or ())):
        return False
    return bool(issues & {"stopped_at_list", "fake_refusal"})
