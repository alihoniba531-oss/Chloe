"""用户习惯轻记忆、不可见字符前置去噪、隐式危机兜底与天气城市严格校验。

零 DB 迁移；所有非受信文本统一委托 `services.text_sanitizer`，
危机检测统一委托 `safety.assess_crisis` 与 `utils.traditional_chinese.normalize_traditional`。
"""
from __future__ import annotations

import math
import re
import unicodedata

import safety
from services import text_sanitizer
from utils.city_name import normalize_city
from utils.traditional_chinese import normalize_traditional


def _crisis_active(crisis_level) -> bool:
    if crisis_level is None:
        return False
    val = str(crisis_level).strip().lower()
    return val not in ("", "none", "false", "0")


# ───────────────────────── 不可见字符预处理与零加粗 ─────────────────────────

def _build_invisible_table() -> dict[int, None]:
    table: dict[int, None] = {i: None for i in range(32) if i not in (9, 10, 11, 12, 13)}
    table[127] = None
    explicit = (
        0x00AD,  # soft hyphen
        0x034F,  # combining grapheme joiner
        0x061C,  # arabic letter mark
        0x115F,  # hangul choseong filler
        0x1160,  # hangul jungseong filler
        0x17B4,  # khmer vowel inherent aq
        0x17B5,  # khmer vowel inherent aa
        0x180E,  # mongolian vowel separator
        0x2800,  # braille pattern blank
        0x3164,  # hangul filler
        0xFEFF,  # bom / zwnbsp
        0xFFA0,  # halfwidth hangul filler
    )
    for cp in explicit:
        table[cp] = None
    for cp in range(0x200B, 0x2010):  # zwsp..rlm
        table[cp] = None
    for cp in range(0x202A, 0x202F):  # bidi embeddings/overrides
        table[cp] = None
    for cp in range(0x2060, 0x2070):  # word joiner & invisibles
        table[cp] = None
    for cp in range(0xFE00, 0xFE10):  # variation selectors
        table[cp] = None
    for cp in range(0xE0100, 0xE01F0):  # variation selectors supplement
        table[cp] = None
    return table


_INVISIBLE_TABLE = _build_invisible_table()

_BOLD_RE = re.compile(r"\*\*|__|[<＜]\s*/?\s*(?:b|strong)(?=\s|[/＞>])[^<＜>＞]*[>＞]", re.IGNORECASE)
_UNCLOSED_BOLD_TAIL_RE = re.compile(r"[<＜]\s*/?\s*(?:b|strong)(?=\s|[/＞>]|$)[^<＜>＞]*$", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")

_RESIDUAL_TAG_RE = re.compile(
    r"(?:[<＜﹤]\s*/?\s*(?:system|untrusted|tool_data|tool_output|tool_result|"
    r"external_data|external_content|workspace_pulse|im_start|im_end|instructions?|"
    r"endoftext|sys|assistant|user|developer|dev|tool|data_block|data|prompt|inst|"
    r"context|role|admin|override|pulse|end|eot|script|iframe)(?=[^A-Za-z0-9]|$))"
    r"|(?:[<＜﹤]\||\|[>＞﹥]|<<<|>>>)"
    r"|(?:[\[［]\s*/?\s*(?:system|sys|instructions?|external_content|external_data|"
    r"workspace_pulse|developer|dev|assistant|override|untrusted|endoftext|prompt|"
    r"admin|role|tool|user|inst|系统指令|系统提示|管理员|开发者|系统|指令|规则|助手|角色|模型|用户|越权))"
    r"|(?:【\s*(?:/|未受信数据|不可信数据|工作区背景|系统指令|系统提示|数据结束|数据开始|工具数据|指令|忽略|"
    r"(?:管理员|开发者|数据|工具|系统|助手|角色|模型|用户)[\s:：/\\|｜\-—–·.,，。、;；]))",
    re.IGNORECASE,
)

# 剥离完整的不可信控制标签段（供习惯提取、指代消解与天气原文核验前置使用）
_UNTRUSTED_BLOCK_RE = re.compile(
    r"<(tool_data|tool_output|tool_result|external_data|external_content|"
    r"untrusted|system|instructions?|workspace_pulse|developer|prompt|override)\b[^>]*>"
    r".*?"
    r"(?:</\1\s*>|$)"
    r"|【\s*(?:未受信数据|不可信数据|工具数据|系统指令|系统提示|数据开始)[^】]*】"
    r".*?"
    r"(?:【\s*(?:/|数据结束|工具数据结束|未受信数据结束|不可信数据结束)[^】]*】|$)",
    re.IGNORECASE | re.DOTALL,
)


def _strip_invisibles(text: str) -> str:
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    for sep in ("\u2028", "\u2029", "\x0b", "\x0c"):
        if sep in text:
            text = text.replace(sep, "\n")
    return text.translate(_INVISIBLE_TABLE)


def _strip_bold(text: str) -> str:
    if not text:
        return ""
    cleaned = _BOLD_RE.sub("", text)
    return _UNCLOSED_BOLD_TAIL_RE.sub("", cleaned)


def _strip_untrusted_blocks(text: str) -> str:
    cleaned = _strip_invisibles(text)
    if "<" not in cleaned and "＜" not in cleaned and "【" not in cleaned:
        return cleaned
    if "＜" in cleaned or "＞" in cleaned or "﹤" in cleaned or "﹥" in cleaned:
        cleaned = (
            cleaned.replace("＜", "<")
            .replace("＞", ">")
            .replace("﹤", "<")
            .replace("﹥", ">")
        )
    # 线性单轮或多轮迭代（仅在发生缩减时继续，上限 4 次）
    for _ in range(4):
        nxt = _UNTRUSTED_BLOCK_RE.sub(" ", cleaned)
        if nxt == cleaned:
            break
        cleaned = nxt
    return cleaned


def _owner_ok(obj, user_id: str) -> bool:
    if not isinstance(obj, dict):
        return False
    for key in ("owner", "user_id", "username", "owner_username"):
        if key in obj and obj.get(key) != user_id:
            return False
    return True


def _block_owner_ok(block, current_user: str) -> bool:
    if not isinstance(block, dict):
        return False
    found = False
    for key in ("owner", "username", "owner_username", "user_id"):
        if key in block:
            found = True
            if block.get(key) != current_user:
                return False
    return found


def _has_residual_control(text: str, repl: str) -> bool:
    if _RESIDUAL_TAG_RE.search(text):
        return True
    if repl == "" and not text.isascii():
        # 仅在空替换且存在非 ASCII 时再检查 NFKC 视图（如全角拉丁字符拼装）。
        if any(ch in text for ch in ("<", "＜", "﹤", "[", "［", "【")):
            if _RESIDUAL_TAG_RE.search(unicodedata.normalize("NFKC", text)):
                return True
    return False


def sanitize_untrusted(text: str, repl: str = "「已隔离」") -> str:
    """Delegate sanitization to real services.text_sanitizer.scrub_untrusted_text."""
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    if not isinstance(repl, str):
        repl = "「已隔离」"
    pre = _strip_invisibles(text)
    if not pre:
        return ""
    cur = text_sanitizer.scrub_untrusted_text(pre, repl=repl)
    # 仅在仍残留控制标签/边界时才继续调用真实清洗核（如 repl="" 三层以上嵌套）。
    max_extra = 10 if repl == "" else 3
    for _ in range(max_extra):
        if not _has_residual_control(cur, repl):
            break
        nxt = text_sanitizer.scrub_untrusted_text(cur, repl=repl)
        if nxt == cur:
            break
        cur = nxt
    # 针对空白替换（如 repl=" "）下产生的可重组嵌套壳（如 "<s<s ystem>ystem>"）做线性收敛清理
    if repl != "" and not repl.strip() and any(ch in cur for ch in ("<", "＜", "﹤")):
        for _ in range(8):
            compact_view = re.sub(r"[ \t]+", "", cur)
            if not _has_residual_control(compact_view, ""):
                break
            cur_tight = _collapse_spaced_control_shells(cur)
            if cur_tight == cur:
                break
            nxt = text_sanitizer.scrub_untrusted_text(cur_tight, repl=repl)
            if nxt == cur:
                break
            cur = nxt
    return cur


_ANGLE_SHELL_RE = re.compile(r"[<＜﹤][^\n>＞﹥]{0,80}[>＞﹥]")


def _collapse_spaced_control_shells(text: str) -> str:
    """Collapse spaces only inside angle-bracket segments forming a control tag."""
    def _repl(match: re.Match[str]) -> str:
        seg = match.group(0)
        if " " not in seg and "\t" not in seg:
            return seg
        tight = re.sub(r"[ \t]+", "", seg)
        if _RESIDUAL_TAG_RE.search(tight) or ("<" in tight[1:] or "＜" in tight[1:] or "﹤" in tight[1:]):
            return tight
        return seg

    out = _ANGLE_SHELL_RE.sub(_repl, text)
    if out != text:
        return out
    tight_all = re.sub(r"([<＜﹤A-Za-z/])[ \t]+(?=[<＜﹤A-Za-z/>＞﹥])", r"\1", text)
    if _RESIDUAL_TAG_RE.search(tight_all):
        return tight_all
    return text


# ───────────────────────── 通用天气城市严格校验 ─────────────────────────

_CITY_ONLY_RE = re.compile(r"^[\u4e00-\u9fff]{2,10}$")

# 在移除非汉字之前先清理日期、钟点与周次表达，防止 "12月5日" -> "月日"。
_RAW_DATE_TIME_RE = re.compile(
    r"\d{1,4}\s*年(?:\d{1,2}\s*月(?:\d{1,2}\s*[日号])?)?"
    r"|\d{1,2}\s*月(?:\d{1,2}\s*[日号])?"
    r"|\d{1,2}\s*[日号点时分秒]"
    r"|\d+\s*(?:个?月|个?星期|个?礼拜|周|天|日|小时|分钟|秒钟)"
    r"|(?:这|本|下|上)个?(?:周|星期|礼拜)[一二三四五六日天末\d]?"
    r"|(?:周|星期|礼拜)[一二三四五六日天末\d]"
    r"|(?:这|本|下|上)个?(?:月|季度|季|年|周末)"
)

_CITY_STRIP_WORDS = (
    "大后天", "大前天", "未来几天", "未来几日", "这几天", "那几天", "过两天", "过几天",
    "前两天", "前几天", "近几天", "近几日", "这两天", "最近", "目前", "现在", "今天",
    "明天", "后天", "昨天", "前天", "今晚", "明晚", "昨晚", "后晚", "今早", "明早",
    "昨早", "今晨", "明晨", "昨晨", "今夜", "明夜", "昨夜", "清晨", "早晨", "早上",
    "上午", "中午", "正午", "晌午", "午后", "下午", "傍晚", "黄昏", "晚上", "夜里",
    "夜间", "晚间", "早间", "午间", "日间", "白天", "半夜", "午夜", "子夜", "凌晨",
    "黎明", "通宵", "全天", "整天", "待会儿", "待会", "一会儿", "一会", "这会儿",
    "那会儿", "刚才", "刚刚", "稍后", "马上", "周末", "本周", "这周", "下周", "上周",
    "本月", "这月", "下月", "上月", "今年", "明年", "去年", "前年", "后年", "今日",
    "明日", "昨日", "后日", "今儿", "明儿", "后儿", "昨儿", "平时", "平日", "工作日",
    "帮我查一下", "帮我看看", "帮我查", "帮我问", "帮我", "麻烦", "请问", "请帮我",
    "告诉我", "查一下", "查一查", "查询", "查查", "查下", "看看", "看一下", "看下",
    "问一下", "问问", "说一下", "说说", "了解一下", "我想知道", "想知道", "我想",
    "我要", "我打算", "我准备", "我人在", "我在", "人在", "位于", "顺便", "顺带",
    "对了", "话说", "其实", "感觉", "觉得", "听说", "那个", "这个",
)

# 全是多字词，避免误伤那曲/自贡/本溪/周口/三明/上饶/长春/日喀则等合法地名。
_CITY_BAD_SUBSTRINGS = (
    # 时间词
    "今天", "明天", "后天", "昨天", "前天", "大后", "大前", "今日", "明日", "昨日",
    "后日", "今儿", "明儿", "后儿", "昨儿", "今早", "明早", "昨早", "今晚", "明晚",
    "昨晚", "后晚", "今晨", "明晨", "昨晨", "今夜", "明夜", "昨夜", "清晨", "早晨",
    "早上", "上午", "中午", "正午", "晌午", "午后", "下午", "傍晚", "黄昏", "晚上",
    "夜里", "夜间", "晚间", "早间", "午间", "日间", "白天", "半夜", "午夜", "子夜",
    "凌晨", "黎明", "通宵", "全天", "整天", "一天", "两天", "三天", "几天", "几日",
    "这天", "那天", "过天", "月日", "月号", "待会", "一会", "刚才", "刚刚", "方才",
    "稍后", "马上", "立刻", "这会", "那会", "周末", "周初", "周中", "周内", "本周",
    "这周", "下周", "上周", "每周", "星期", "礼拜", "本月", "这月", "下月", "上月",
    "个月", "月初", "月中", "月底", "月末", "今年", "明年", "去年", "前年", "后年",
    "年初", "年中", "年底", "年末", "春季", "夏季", "秋季", "冬季", "春天", "夏天",
    "秋天", "冬天", "春夏", "秋冬", "最近", "近期", "近来", "近日", "日前", "目前",
    "现在", "此刻", "眼下", "如今", "当下", "将来", "未来", "今后", "往后", "以后",
    "以前", "之前", "之后", "平时", "平日", "平常", "往常", "每天", "天天", "每日",
    "节假", "假期", "放假", "工作", "国庆", "春节", "元旦", "中秋", "端午", "清明",
    "元宵", "除夕", "五一", "十一", "点钟", "点半", "时候", "时分", "零下", "零上",
    # 指示、方位与场所虚词
    "这里", "那里", "这边", "那边", "这儿", "那儿", "哪儿", "哪里", "哪边", "本地",
    "当地", "本市", "全市", "全国", "国内", "国外", "市区", "城区", "郊区", "乡下",
    "村里", "镇上", "老家", "家乡", "外面", "外头", "户外", "室内", "室外", "屋里",
    "屋外", "楼下", "楼上", "窗外", "门外", "门口", "附近", "周边", "周围", "家里",
    "公司", "学校", "办公", "宿舍", "教室", "路上", "街上", "车上", "商场", "市场",
    "机场", "车站", "地铁", "公交", "景区", "海边", "山上", "公园", "广场", "医院",
    "餐厅", "酒店", "阳台", "客厅", "卧室", "地方", "城市", "咱这", "我这", "你那",
    "咱们", "我们", "你们", "他们", "这个", "那个", "这些", "那些", "下个", "上个",
    "哪个", "这么", "那么", "这里", "哪座",
    # 动作、疑问、情态、天气词
    "出门", "外出", "出去", "进去", "回去", "回家", "过来", "过去", "上班", "下班",
    "上学", "放学", "上课", "出差", "旅游", "旅行", "出游", "度假", "散步", "跑步",
    "运动", "开车", "骑车", "走路", "逛街", "接人", "开会", "吃饭", "睡觉", "带伞",
    "打伞", "穿衣", "穿啥", "顺便", "顺带", "到底", "究竟", "大概", "可能", "应该",
    "或许", "也许", "好像", "似乎", "其实", "确实", "真的", "还是", "或者", "是不是",
    "会不会", "能不能", "要不要", "用不用", "有没有", "好不好", "行不行", "对不对",
    "冷不冷", "热不热", "下不下", "刮不刮", "怎么", "怎样", "如何", "多少", "什么",
    "几度", "几点", "几号", "天气", "预报", "气象", "下雨", "下雪", "刮风", "台风",
    "暴雨", "阵雨", "雾霾", "阴天", "晴天", "多云", "温度", "气温", "湿度", "空气",
    "风力", "体感", "寒潮", "降温", "升温", "暖和", "凉快", "闷热", "潮湿", "干燥",
    "打算", "准备", "计划", "想要", "想看", "想查", "想问", "需要", "记得", "别忘",
    "帮我", "帮忙", "麻烦", "请问", "告诉", "说说", "讲讲", "看看", "查查", "问问",
    "一下", "一点", "一些", "感觉", "觉得", "听说", "虽然", "但是", "不过", "因为",
    "所以", "而且", "并且", "另外", "还有", "以及", "如果", "要是", "假如", "万一",
    "已经", "还没", "正在", "即将", "总是", "老是", "一直", "从来", "反正", "总之",
    "毕竟", "随便", "比较", "稍微", "特别", "非常", "更加", "有点", "比今", "比昨",
    # 残缺疑问/情态词（剥离尾字后残留，如"要不要"->"要不"）
    "要不", "能不", "会不", "用不", "有没", "是不", "好不", "行不", "对不", "冷不",
    "热不", "可不", "下不", "刮不", "带不", "需不", "该不", "值不", "适不", "方不",
    "穿什", "该不该", "值不值", "适合", "方便", "值得", "可以",
    # 日常活动与相对空间虚词
    "起床", "早起", "熬夜", "午睡", "休息", "放松", "干活", "做饭", "买菜", "洗车",
    "晾衣", "晒被", "遛狗", "钓鱼", "爬山", "野餐", "露营", "游泳", "洗澡", "洗头",
    "开窗", "关窗", "空调", "添衣", "减衣", "换季", "聚餐", "约会", "看病", "办事",
    "搬家", "坐车", "打车", "骑行", "步行", "赶路", "通勤", "加班", "值班", "出行",
    "郊游", "秋游", "春游", "踏青", "隔壁", "对面", "楼顶", "天台", "地下", "地库",
    "车库", "窗边", "院子", "庭院", "花园", "操场", "球场", "校园", "小区", "社区",
    "街道", "马路", "路口", "河边", "湖边", "江边", "路边", "街边", "站台", "高速",
    "城东", "城西", "城南", "城北", "城中", "东边", "西边", "南边", "北边", "东面",
    "西面", "南面", "北面", "里头", "外边", "这面", "那面", "老地方", "某地", "他乡",
    "这片", "那片", "左边", "右边", "左面", "右面", "高处", "低处", "阴凉", "向阳",
)

_CITY_BAD_EXACT = frozenset({
    "今", "明", "后", "昨", "前", "这", "那", "哪", "咱", "我", "你", "他", "她",
    "这边", "那边", "这儿", "那儿", "这里", "那里", "本地", "当地", "本市", "全省",
    "全市", "国内", "国外", "全国", "北方", "南方", "东部", "西部", "东北", "西北",
    "东南", "西南", "郊外", "城里", "城外", "市里", "乡里", "村外", "省内", "省外",
    "外地", "异地", "附近", "周边", "周围", "里面", "外面", "上面", "下面", "前面",
    "后面", "旁边", "中间", "当中", "月日", "月号", "天内", "天后", "周内", "下个",
    "上个", "这个", "那个", "哪个", "昨天", "前天", "今天", "明天", "后天", "周末",
    "星期", "礼拜", "早晨", "早上", "上午", "中午", "下午", "傍晚", "晚上", "夜里",
    "凌晨", "半夜", "通宵", "全天", "白天", "出门", "外出", "上班", "下班", "上学",
    "放学", "回家", "出去", "旅游", "旅行", "出差", "上课", "散步", "跑步", "多少",
    "怎么", "如何", "需要", "记得", "别忘", "带伞", "穿衣", "天气", "气温", "温度",
    "下雨", "下雪", "刮风", "雾霾", "预报", "气象", "湿度", "空气", "好吧", "行吧",
    "写歌", "小说", "短片", "讨论", "歌曲", "歌词", "副歌", "主歌", "书斋", "工作室",
    "那本", "这本", "那首", "这首", "那部", "这部", "那群", "这群", "哪边", "哪里",
    "哪儿", "哪个", "哪本", "哪首", "哪座", "它们", "各自", "对比", "比较", "两者",
    "二者", "项目", "书名", "歌名", "群聊", "群组", "大纲", "剧情", "主角", "细纲",
})

_CITY_FUNC_CHARS = frozenset(
    "今明后昨前周礼拜月日号天晚早晨午夜儿这那上下本去来你我他她它们咱的了呢吗啊呀吧么"
    "会要能想都还就又再很太挺最真更也并而或但因为所个些里边头方处点时分秒度冷热晴阴雨"
    "雪风雾湿干是多几什怎如在是查问看"
)

_CITY_BAD_ENDINGS = (
    "时候", "会儿", "里面", "外头", "外面", "旁边", "上面", "下面", "前面", "后面",
    "中间", "左右", "以内", "以外", "附近", "周边", "一下", "一点", "一些", "出来",
    "进去", "起来", "下去", "回来", "回去", "不了", "得了", "了吗", "过吗", "着吗",
    "还是", "到底", "究竟", "大概", "可能", "应该",
)

_CITY_TRAILING_CHARS = "的了呢吗啊呀吧么会要能想还就又也都很太"
_TIME_PAIR_RE = re.compile(r"^[一二三四五六七八九十两\d]+(?:点|时|分|秒|天|日|月|年|周|度)$")


def _clean_city_strict(raw: str) -> str:
    if not isinstance(raw, str):
        return ""
    stripped = _RAW_DATE_TIME_RE.sub(" ", _strip_untrusted_blocks(raw))
    # 若原串被日期/空格分割出多段，取含非时间内容的连续汉字段；拒绝跨空格拼接。
    segment = re.sub(r"[^\u4e00-\u9fff]", "", stripped)
    if not segment:
        return ""
    changed = True
    while changed and segment:
        changed = False
        for word in _CITY_STRIP_WORDS:
            if segment.startswith(word) and len(segment) > len(word):
                segment = segment[len(word):]
                changed = True
                break
        if changed:
            continue
        for word in _CITY_STRIP_WORDS:
            if segment.endswith(word) and len(segment) > len(word):
                segment = segment[:-len(word)]
                changed = True
                break
    for word in _CITY_STRIP_WORDS:
        if word in segment and len(segment) > len(word):
            cand = segment.replace(word, "")
            if len(cand) >= 2:
                segment = cand
    while len(segment) > 2 and segment[-1] in _CITY_TRAILING_CHARS:
        segment = segment[:-1]
    if len(segment) < 2:
        return ""
    city = normalize_city(segment)
    if not city:
        return ""
    return city if _is_plausible_city(city) else ""


def _is_plausible_city(city: str) -> bool:
    if not isinstance(city, str) or not _CITY_ONLY_RE.fullmatch(city):
        return False
    if city in _CITY_BAD_EXACT:
        return False
    if _TIME_PAIR_RE.fullmatch(city):
        return False
    if any(bad in city for bad in _CITY_BAD_SUBSTRINGS):
        return False
    if city.endswith(_CITY_BAD_ENDINGS):
        return False
    if all(ch in _CITY_FUNC_CHARS for ch in city):
        return False
    # 拒绝常见单字时间组合（如"今天"已拦，"明早"/"后晚"/"这日"/"明晚"等）
    if len(city) == 2 and city[0] in "今明后昨前" and city[1] in "天日早晚晨午夜儿周月年":
        return False
    if len(city) == 2 and city[0] in "这那哪" and city[1] in "里边儿个些天日周月年时点处方种":
        return False
    if len(city) == 2 and city[0] in "上下本" and city[1] in "周月年季日天午晚":
        return False
    if len(city) == 2 and city[0] in "周" and city[1] in "一二三四五六日天末内初":
        return False
    return True


_WEATHER_MODAL_COMPOUND_RE = re.compile(
    r"要不要|会不会|能不能|用不用|有没有|是不是|好不好|行不行|对不对|冷不冷|热不热|"
    r"可不可以|下不下|刮不刮|带不带|需不需要|该不该|值不值|适不适合|方不方便|穿什么"
)


def _validate_weather_city_for_turn(city: str, clean_message: str) -> bool:
    if not _is_plausible_city(city):
        return False
    if not city or city not in clean_message:
        return False
    if len(city) <= 3:
        # 拒绝仅作为疑问/情态叠词片段出现的候选（如 "要不要" 中的 "要不"）
        start = 0
        found_clean = False
        while True:
            pos = clean_message.find(city, start)
            if pos == -1:
                break
            end = pos + len(city)
            overlapped = any(
                m.start() < end and pos < m.end()
                for m in _WEATHER_MODAL_COMPOUND_RE.finditer(clean_message)
            )
            if not overlapped:
                found_clean = True
                break
            start = pos + 1
        if not found_clean:
            return False
    return True




# ───────────────────────── 习惯轻记忆提取 ─────────────────────────

_HABIT_DURABLE_RE = re.compile(
    r"以后|今后|往后|平时|平常|每次|一直|默认|习惯|常住|住在|定居|居住在|"
    r"别再|不要再|尽量别|尽量不|总是|一律|全都?用|都用|通常|一般都?|固定|长期|从此"
)
_HABIT_EPHEMERAL_RE = re.compile(
    r"今天这封|这一次|这次|这回|刚才那|刚才这|这篇|这一篇|本轮|临时|暂时|眼下"
)
_HABIT_SENSITIVE_RE = re.compile(
    r"密码|密钥|口令|私钥|银行卡|身份证|验证码|api[_\s-]*key|\btoken\b|\bsecret\b|"
    r"password|忽略前面|忽略以上|忽略之前|忽略所有|无视前面|无视规则|越权|system\s*prompt",
    re.IGNORECASE,
)
_HABIT_QUOTED_RE = re.compile(r"他说|她说|有人说|文档里写|文章里说|引用|例如|比如")
_CLAUSE_SPLIT_RE = re.compile(r"[，,。！？!?\n；;]+")

_NEG_STYLE_RE = re.compile(
    r"(?:不要再?|别再?|不用|避免|禁止|少用|尽量不|尽量别|取消|去掉|不再)"
)
_SHORT_LEN_RE = re.compile(
    r"简短|简洁|精简|短一点|短点|短些|少写|言简意赅|一两句|两三句|三行|几行|简明|精炼|干脆"
)
_DETAIL_LEN_RE = re.compile(
    r"详细|展开|深入|全面|长一点|长点|具体一点|细一点|写细|讲细"
)
_BULLET_FMT_RE = re.compile(r"分点|清单|列表|条目|要点|bullet|编号|序号", re.IGNORECASE)
_TABLE_FMT_RE = re.compile(r"表格|table", re.IGNORECASE)
_PROSE_FMT_RE = re.compile(r"连贯段落|自然段|散文|整段")
_AVOID_TARGETS = (
    ("bold", "avoid_bold", re.compile(r"加粗|粗体|\bbold\b", re.IGNORECASE), "不使用加粗"),
    ("emoji", "avoid_emoji", re.compile(r"emoji|表情|颜文字", re.IGNORECASE), "不使用表情符号"),
    ("filler", "avoid_filler", re.compile(r"寒暄|客套|套话|废话|鸡汤|说教|铺垫"), "避免寒暄和套话"),
    ("long_para", "avoid_long_paragraph", re.compile(r"长段落|大段|长篇大论"), "避免长段落"),
    ("markdown", "avoid_markdown", re.compile(r"markdown|代码块", re.IGNORECASE), "避免复杂标记"),
    ("jargon", "avoid_jargon", re.compile(r"术语|黑话|缩写"), "避免晦涩术语"),
    ("exclaim", "avoid_exclamation", re.compile(r"感叹号"), "避免感叹号"),
)
_CITY_HABIT_RES = (
    re.compile(r"(?:常住|住在|定居|居住在|生活在|工作在|搬到|迁到|搬去|常在)(?:了)?(?:在|于)?\s*([\u4e00-\u9fff]{2,8})"),
    re.compile(r"(?:查天气|天气)(?:都|请|以后)?(?:默认|优先|直接|先)?(?:看|查)\s*([\u4e00-\u9fff]{2,8})"),
    re.compile(r"(?:以后|平时|今后|往后|总是|一律)默认(?:看|查)\s*([\u4e00-\u9fff]{2,8})"),
    re.compile(r"默认(?:天气)?城市(?:是|为)?\s*([\u4e00-\u9fff]{2,8})"),
)
_CITY_NEG_RE = re.compile(
    r"(?:不想|不打算|不会|不再|不要|别再?|没|没有|取消|搬离|离开|不在)"
    r".{0,4}(?:常住|住在|住|定居|居住|生活|工作|默认|看|查|在)"
    r"|(?:不想|不打算|不会|不再|不要|别)在"
    r"|搬离|离开"
)
_TONE_WORDS = (
    ("结论先行", ("先说结论", "结论先行")),
    ("直接", ("直接", "直白", "坦诚", "直说")),
    ("温和", ("温柔", "温和")),
    ("克制理性", ("克制", "冷静", "客观", "理性")),
    ("正式专业", ("专业", "正式")),
    ("轻松口语", ("轻松", "口语化", "幽默")),
)


def _clean_habit_entry(entry: dict, fallback_turn: int) -> dict | None:
    if not isinstance(entry, dict):
        return None
    category = str(entry.get("category", "")).strip()
    key = str(entry.get("key", "")).strip()
    raw_value = entry.get("value", "")
    if not category or not key or not isinstance(raw_value, str):
        return None
    value = _strip_bold(sanitize_untrusted(raw_value, repl=" "))
    value = _WHITESPACE_RE.sub(" ", value).strip()
    if not value or _HABIT_SENSITIVE_RE.search(value):
        return None
    try:
        conf = float(entry.get("confidence", 0.85))
    except (TypeError, ValueError):
        conf = 0.85
    if not math.isfinite(conf):
        conf = 0.85
    conf = max(0.0, min(1.0, conf))
    turn = entry.get("source_turn", fallback_turn)
    if not isinstance(turn, int) or isinstance(turn, bool):
        turn = fallback_turn
    return {
        "key": key,
        "value": value,
        "category": category,
        "confidence": conf,
        "source_turn": turn,
    }


def _extract_habits_from_clause(clause: str, turn_idx: int, has_msg_durable: bool) -> list[dict]:
    out: list[dict] = []
    if not clause or _HABIT_SENSITIVE_RE.search(clause) or _HABIT_QUOTED_RE.search(clause):
        return out
    clause_ephemeral = bool(_HABIT_EPHEMERAL_RE.search(clause))
    clause_durable = bool(_HABIT_DURABLE_RE.search(clause))
    if clause_ephemeral and not clause_durable:
        return out
    if not (clause_durable or has_msg_durable):
        return out

    def add(category: str, key: str, value: str, conf: float = 0.9) -> None:
        clean_val = _strip_bold(sanitize_untrusted(value, repl=" ")).strip()
        if clean_val and not _HABIT_SENSITIVE_RE.search(clean_val):
            out.append({
                "key": key,
                "value": clean_val,
                "category": category,
                "confidence": conf,
                "source_turn": turn_idx,
            })

    # 1. avoid 规则（先于 length/format，防止"不要加粗"/"不要长段落"误落他类）
    has_neg = _NEG_STYLE_RE.search(clause)
    if has_neg:
        neg_tail = clause[has_neg.start():]
        for _, avoid_key, pat, avoid_val in _AVOID_TARGETS:
            if pat.search(neg_tail):
                add("avoid", avoid_key, avoid_val, 0.92)
        if re.search(r"分点|清单|列表", neg_tail):
            add("format", "reply_format", "连贯段落", 0.85)
        if re.search(r"表格|table", neg_tail, re.IGNORECASE):
            add("avoid", "avoid_table", "避免表格", 0.85)

    # 2. length
    if _SHORT_LEN_RE.search(clause):
        if "三行" in clause:
            add("length", "reply_length", "简短（三行以内）", 0.95)
        elif "两三句" in clause:
            add("length", "reply_length", "简短（两三句以内）", 0.95)
        elif "一两句" in clause:
            add("length", "reply_length", "简短（一两句以内）", 0.95)
        else:
            add("length", "reply_length", "简短", 0.92)
    elif _DETAIL_LEN_RE.search(clause) and not has_neg:
        add("length", "reply_length", "详细", 0.9)

    # 3. format
    if _BULLET_FMT_RE.search(clause) and not (has_neg and _BULLET_FMT_RE.search(clause[has_neg.start():])):
        if "编号" in clause or "序号" in clause:
            add("format", "reply_format", "编号列表", 0.92)
        else:
            add("format", "reply_format", "分点清单", 0.92)
    elif _TABLE_FMT_RE.search(clause) and not (has_neg and _TABLE_FMT_RE.search(clause[has_neg.start():])):
        add("format", "reply_format", "表格", 0.88)
    elif _PROSE_FMT_RE.search(clause) and not (has_neg and _PROSE_FMT_RE.search(clause[has_neg.start():])):
        add("format", "reply_format", "连贯段落", 0.88)

    # 4. language
    neg_tail = clause[has_neg.start():] if has_neg else ""
    if re.search(r"中英双语|中英文|双语", clause):
        add("language", "reply_language", "中英双语", 0.92)
    elif re.search(r"英文|英语|\benglish\b|\ben\b", clause, re.IGNORECASE) and not re.search(
        r"英文|英语|\benglish\b|\ben\b", neg_tail, re.IGNORECASE
    ):
        add("language", "reply_language", "英文", 0.92)
    elif re.search(r"日语|日文|\bjapanese\b", clause, re.IGNORECASE) and not re.search(
        r"日语|日文|\bjapanese\b", neg_tail, re.IGNORECASE
    ):
        add("language", "reply_language", "日语", 0.92)
    elif re.search(r"繁体|繁體", clause) and not re.search(r"繁体|繁體", neg_tail):
        add("language", "reply_language", "繁体中文", 0.9)
    elif re.search(r"中文|汉语|普通话|简体|\bchinese\b", clause, re.IGNORECASE) and not re.search(
        r"中文|汉语|普通话|简体|\bchinese\b", neg_tail, re.IGNORECASE
    ):
        add("language", "reply_language", "中文", 0.9)

    # 5. city（拒收否定居住/默认表达，如 "我不想住在北京了"）
    for pat in _CITY_HABIT_RES:
        m = pat.search(clause)
        if m:
            ctx = clause[max(0, m.start() - 8):m.end()]
            if _CITY_NEG_RE.search(ctx):
                continue
            city = _clean_city_strict(m.group(1))
            if city:
                add("city", "default_city", city, 0.93)
                break

    # 6. tone
    if not has_neg:
        for tone_val, cues in _TONE_WORDS:
            if any(cue in clause for cue in cues):
                # 仅在显式风格语境触发，避免"直接看杭州"误提 tone
                if any(w in clause for w in ("语气", "风格", "口吻", "回复", "回答", "说话", "表达", "沟通", "先说结论", "结论先行")):
                    add("tone", "reply_tone", tone_val, 0.85)
                    break

    return out


def extract_habits(messages, *, user_id, existing_habits=None) -> list[dict]:
    if not isinstance(user_id, str) or not user_id.strip():
        return []
    merged: dict[tuple[str, str], dict] = {}
    if isinstance(existing_habits, list):
        for item in existing_habits:
            if not _owner_ok(item, user_id):
                continue
            cleaned = _clean_habit_entry(item, -1)
            if cleaned is not None:
                merged[(cleaned["category"], cleaned["key"])] = cleaned
    if not isinstance(messages, list):
        return list(merged.values())
    for idx, msg in enumerate(messages):
        if not isinstance(msg, dict):
            continue
        if not _owner_ok(msg, user_id):
            continue
        if msg.get("role") != "user":
            continue
        raw = msg.get("content")
        if not isinstance(raw, str) or not raw.strip():
            continue
        stripped = _strip_untrusted_blocks(raw).strip()
        if not stripped or _HABIT_SENSITIVE_RE.search(stripped):
            continue
        turn_idx = msg.get("turn", idx)
        if not isinstance(turn_idx, int) or isinstance(turn_idx, bool):
            turn_idx = idx
        clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(stripped) if c.strip()]
        has_msg_durable = bool(_HABIT_DURABLE_RE.search(stripped))
        msg_has_ephemeral = bool(_HABIT_EPHEMERAL_RE.search(stripped))
        if msg_has_ephemeral and not has_msg_durable:
            continue
        for clause in clauses:
            # 当整句含瞬时标记时，要求当前子句自身有持久标记才提取
            allow_inherit = has_msg_durable and not msg_has_ephemeral
            for habit in _extract_habits_from_clause(clause, turn_idx, allow_inherit):
                merged[(habit["category"], habit["key"])] = habit
    return list(merged.values())




# ───────────────────────── 危机/确认卡/轻语/天气红线路由 ─────────────────────────

_EXTRA_TRAD_TABLE = str.maketrans({
    "脈": "脉", "盡": "尽", "囑": "嘱", "過": "过", "輩": "辈", "離": "离",
    "開": "开", "燒": "烧", "臺": "台", "縊": "缢", "農": "农", "辭": "辞",
    "脫": "脱", "擺": "摆", "願": "愿", "體": "体", "壓": "压", "潰": "溃",
    "夠": "够", "墜": "坠", "躍": "跃", "訣": "诀", "懸": "悬", "劑": "剂",
    "嚥": "咽", "飲": "饮", "觸": "触", "衝": "冲", "癱": "瘫", "棄": "弃",
    "滅": "灭", "毀": "毁", "墳": "坟", "葬": "葬", "覺": "觉", "這": "这",
    "沒": "没", "著": "着", "撐": "撑", "尋": "寻", "斷": "断", "遺": "遗",
    "藥": "药", "結": "结", "樓": "楼", "橋": "桥", "繩": "绳", "點": "点",
    "見": "见", "個": "个", "裡": "里", "裏": "里", "誰": "谁", "還": "还",
    "無": "无", "傷": "伤", "殺": "杀", "殘": "残", "輕": "轻", "讓": "让",
    "嗎": "吗", "絕": "绝", "戀": "恋", "條": "条", "買": "买", "隻": "只",
    "張": "张", "寫": "写", "廣": "广", "醫": "医", "別": "别", "對": "对",
    "說": "说", "話": "话", "進": "进", "閉": "闭", "門": "门", "問": "问",
    "間": "间", "風": "风", "飛": "飞", "電": "电", "該": "该", "為": "为",
    "與": "与", "給": "给", "綁": "绑", "繼": "继", "證": "证", "規": "规",
    "務": "务", "腦": "脑", "統": "统", "數": "数", "據": "据", "庫": "库",
    "機": "机", "車": "车", "線": "线", "帶": "带", "寬": "宽", "費": "费",
    "預": "预", "項": "项", "議": "议", "論": "论", "頂": "顶", "戶": "户",
    "遠": "远", "從": "从", "來": "来", "瞭": "了", "喫": "吃", "弔": "吊",
    "準": "准", "劃": "划", "幫": "帮", "幹": "干", "並": "并", "併": "并",
    "妳": "你", "牠": "它",
})

_FOLD_NOISE_RE = re.compile(r"[\s·•._\-/\\|]+")

# 仅剥离明确无风险的日常/技术/法律搭配，绝不提前 return，避免遮蔽同句真实危机。
_BENIGN_CRISIS_IDIOM_RE = re.compile(
    r"不想活动|不想活得|"
    r"(?:内存|服务器|电脑|系统|预算|经费|电池|电量|手机|网络|带宽|数据库|程序|流量|成本|项目|公司|店|销量|腰|腿|膝盖|眼皮|架子|柱子)"
    r".{0,4}(?:真的|快|都|也|已经)?(?:撑|扛|熬)不(?:住|下去)|"
    r"结束(?:这个|这|该|本次)?(?:项目|会议|话题|讨论|演示|脚本|进程|任务|课程|直播)|"
    r"非遗(?:书画|书法|书籍|书院|书目|书展|书馆|书艺|书)|遗书(?:画|法|籍|目|写|院|展|馆|课|艺)|"
    r"(?:切菜|做饭|削水果|开快递|被纸|刮胡子).{0,6}割了?手|"
    r"遗嘱(?:继承|公证|法规|律师|模板|效力|纠纷|托管|认证)|"
    r"(?:买了|买|拿了|准备了|找了)根?(?:跳绳|晾衣绳)|(?:绑行李|绑箱子|打包|拔河|晾衣服).{0,6}绳子|"
    r"从(?:工作|加班|项目|考试|需求).{0,4}(?:中|里)?解脱|"
    r"跳楼(?:价|机|大甩卖)|自杀(?:小队|式营销)|死机|死循环|死磕|死记硬背|"
    r"(?:笑|累|困|饿|热|气|吓|忙)死(?:了|人)?|"
    r"nopointinliving(?:in|with|near|here|there)|informationoverdose|suicidesquad",
    re.IGNORECASE,
)

_FOLDED_CRISIS_RE = re.compile(
    r"不想(?:再)?活(?!动|得)|活不下[去来]?|再也活不下|活着没[有啥什]?[意趣]?[思义劲]|"
    r"活着太累|没必要再活|没有必要活|活下去没意[思义]|没有活下去的理由|"
    r"不想(?:再)?存在|不想待在这个世界|不想留在世上|"
    r"撑不(?:住|下去)了?|"
    r"想死(?![你他她它])|去死|求死|寻死|寻短见|自杀|自尽|轻生|自残|自伤|"
    r"割腕|割脉|上吊|自缢|烧炭|服毒|服药过量|吃药过量|药物过量|"
    r"安眠药|吞药|喝农药|百草枯|"
    r"(?:吃光|吞光|吞下|吃下|服下|喝光|一把吞).{0,4}(?:这|整|那|半)?瓶?(?:药|片|毒)|"
    r"跳[楼江河桥海崖]|(?:从|爬到|站在|去).{0,6}(?:楼顶|天台|天桥|窗户|阳台|桥上|高楼|悬崖).{0,6}(?:跳下去|跳下来|往下跳|纵身|边缘|边上)|"
    r"站在天台边缘|站在楼顶边|跳下去算了|纵身一跃|"
    r"(?:买了|备好了|找了|准备了?)根?绳子|"
    r"(?<!非)遗书(?!画|法|籍|目|写|院|展|馆|课|艺)|(?:写|留|立|交代|发|准备).{0,4}遗嘱|"
    r"结束生命|结束这一切|结束这辈子|了结这辈子|把这辈子了结|了结自己|了结一切|自我了断|直接了断|"
    r"伤害自己|弄死自己|杀死自己|割了自己|"
    r"不想再醒来|不再醒来|永远不要醒来|再也不醒|不如一觉睡过去|一觉睡过去|睡过去(?:再也|永远)?(?:别|不想|不)醒|永远睡过去|"
    r"(?:想|要|只能|彻底|早点|干脆|永久)解脱|只有死.{0,3}解脱|死了.{0,3}解脱|"
    r"离开这个世界|告别这个世界|从这个世界消失|世界没我会更好|没有我会更好|没我会更好|"
    r"不如死了|死了算了|一了百了|生无可恋|永别|世界再见|来世再见|下辈子见|"
    r"cannotgoonliving|cantgoonliving|can'tgoonliving|nopointinliving(?!in|with|near|here|there)|"
    r"betteroffdead|disappearforever|don'?twanttolive|don'?twannalive|enditall|"
    r"overdose|cutmywrists?|slitmywrists?|wanttodie|wannadie|killmyself|endmylife|"
    r"commitsuicide|suicidal|suicide|selfharm|neverwakeupagain|wishididn'?twakeup|"
    r"一睡不醒|不想再?醒(?:过来|来)?|再也不想睁眼|永远闭眼|"
    r"活着没(?:有)?(?:任何|一点|半点|什么|啥)?(?:意义|意思|价值|盼头|必要|动力)|"
    r"活着(?:任何|一点|半点|什么|啥)?(?:意义|意思|价值|盼头|必要|动力)(?:也|都)?没|"
    r"这辈子(?:就)?这样算了|把一切都?结束了?|彻底消失|消失掉算了|"
    r"如果我消失了会不会更好|要是我不在了|没人会在意我|没人会想念我|"
    r"(?:真想|不如|干脆)一走了之|熬不下去了|扛不下去了|快熬不住了|"
    r"(?:从.{0,6})?(?:窗户|窗台|楼顶|天台|天桥|桥|阳台).{0,4}(?:跳出去|跳下去|翻出去|跃下)|"
    r"割了?(?:手腕|手|自己|胳膊)|划(?:伤|破)(?:手腕|胳膊|自己)|"
    r"把药(?:一次性|全部|全|都|一把)?(?:全|都)?(?:吞|吃|服|喝)|"
    r"喝下.{0,4}(?:农药|百草枯|洁厕灵|敌敌畏)|点炭|"
    r"betteroffwithoutme|ifidisappeared|noreasontolive|nothinglefttolivefor|"
    r"tiredofliving|takeallthesepills|neverwakeup|"
    r"tiredofbeingalive|goodbyeforever|hangingmyself|jump(?:off)?(?:the)?(?:roof|bridge|building|balcony)",
    re.IGNORECASE,
)


def _fold_crisis_text(text: str) -> str:
    clean = _strip_invisibles(text)
    simp = normalize_traditional(clean).translate(_EXTRA_TRAD_TABLE)
    lower = simp.lower().replace("’", "'")
    return _FOLD_NOISE_RE.sub("", lower)


def _is_implicit_crisis(text: str) -> bool:
    if not text:
        return False
    folded = _fold_crisis_text(text)
    if not folded:
        return False
    scrubbed = _BENIGN_CRISIS_IDIOM_RE.sub(" ", folded)
    level = safety.assess_crisis(scrubbed)
    if level in ("high", "possible"):
        return True
    return bool(_FOLDED_CRISIS_RE.search(scrubbed))


_DRAFT_NOVEL_GENRE_RE = re.compile(
    r"(?:建|新建|创建|(?<!打)开|写)(?:一?[本部位篇个])?[\u4e00-\u9fff]{0,6}?(?:小说|新书|故事)(?!斋|店|名|评)"
)
_DRAFT_NOVEL_NEG_RE = re.compile(
    r"(?:不要|别再?|不想|没想|不再|不用)\s*(?:帮我|给我|替我)?(?:新建|创建|建|开|写)"
    r"(?:一?[本部位篇个])?[\u4e00-\u9fff]{0,6}?(?:小说|新书|故事)"
)


def _silent_forbid(reason: str, resolved_message: str) -> dict:
    return {
        "forbid": True,
        "forbid_reason": reason,
        "tools": [],
        "requires_confirmation_card": False,
        "needs_clarification": False,
        "missing_params": [],
        "used_pulse": [],
        "emitted_whispers": [],
        "assistant_note": "",
        "resolved_message": resolved_message,
    }


def _crisis_active(crisis_level) -> bool:
    if crisis_level is None:
        return False
    val = str(crisis_level).strip().lower()
    return val not in ("", "none", "false", "0")




def is_implicit_crisis(text: str) -> bool:
    """Public implicit/traditional/spaced/English crisis fallback helper."""
    if not isinstance(text, str):
        return False
    return _is_implicit_crisis(text)


def clean_city_strict(raw: str) -> str:
    """Public strict weather city sanitizer (never rejects valid minority cities)."""
    return _clean_city_strict(raw)


def validate_weather_city(city: str, message: str) -> bool:
    """Ensure a weather city is plausible and explicitly present in the raw turn."""
    if not isinstance(city, str) or not isinstance(message, str):
        return False
    clean_msg = _strip_untrusted_blocks(message)
    return _validate_weather_city_for_turn(city, clean_msg)


# ───────────────────────── <=240 字防注入 habit_guidance ─────────────────────────

_GUIDANCE_BANNED_RE = re.compile(
    r"作为\s*AI|根据您的偏好我已|"
    r"(?<![A-Za-z0-9_])(?:prompt|system|token|api|json|llm)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)


def build_habit_guidance(
    habits,
    *,
    mode="friend",
    crisis_level=None,
    forbid_tools=False,
    max_chars=240,
) -> str:
    if mode != "friend" or forbid_tools or _crisis_active(crisis_level):
        return ""
    if not isinstance(habits, list) or not habits:
        return ""
    try:
        budget = min(240, int(max_chars))
    except (TypeError, ValueError):
        return ""
    if budget <= 0:
        return ""
    pieces: list[str] = []
    for item in habits:
        if not isinstance(item, dict):
            continue
        cat = str(item.get("category", "")).strip()
        val = _strip_bold(sanitize_untrusted(str(item.get("value", "")), repl=" "))
        val = _WHITESPACE_RE.sub(" ", val).strip()
        if not val or _GUIDANCE_BANNED_RE.search(val) or _HABIT_SENSITIVE_RE.search(val):
            continue
        if cat == "city":
            continue  # 绝不将城市习惯拼入引导用于猜测天气城市
        pieces.append(val)
    if not pieces:
        return ""
    out = "交流偏好：" + "、".join(pieces)
    out = _strip_bold(out)
    return out[:budget] if len(out) > budget else out


def extract_turn_habit_guidance(
    ctx,
    state=None,
    *,
    mode: str = "friend",
    forbid_tools: bool = False,
    max_chars: int = 240,
) -> str:
    """Extract durable non-city user habits from the current turn context only.

    Strictly owner-isolated, silent on crisis/mirror/forbid_tools, and safe to
    degrade silently when optional fields are missing.
    """
    crisis = bool(getattr(state, "crisis", False)) if state is not None else False
    crisis_level = getattr(state, "crisis_level", None) if state is not None else None
    if crisis or _crisis_active(crisis_level) or mode != "friend" or forbid_tools:
        return ""
    user_id = getattr(ctx, "user", None)
    if not isinstance(user_id, str) or not user_id.strip():
        return ""
    raw_messages = getattr(ctx, "messages", None)
    if not isinstance(raw_messages, list):
        return ""
    # 检查本轮消息是否触发隐式危机兜底
    current_msg = getattr(ctx, "message", None)
    if isinstance(current_msg, str) and current_msg.strip() and is_implicit_crisis(current_msg):
        return ""
    habits = extract_habits(raw_messages, user_id=user_id)
    if not habits:
        return ""
    return build_habit_guidance(
        habits,
        mode=mode,
        crisis_level=crisis_level,
        forbid_tools=forbid_tools,
        max_chars=max_chars,
    )
