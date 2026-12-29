"""Chloe 外部工具安全守卫 r2：全量危机折叠、线性正则、编码反投毒、指纹锁与调用门禁。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import math
import re
import unicodedata
from urllib.parse import unquote, urlsplit

import safety
from services import text_sanitizer
from utils.traditional_chinese import normalize_traditional

_MAX_SCHEMA_DEPTH, _MAX_SCHEMA_NODES, _MAX_LIST_ITEMS = 16, 2000, 100
_MAX_ARGS_DEPTH, _MAX_ARGS_NODES = 12, 1000
_MAX_DESC_LEN, _MAX_TITLE_LEN, _MAX_NS_LEN, _MAX_SCRUB_LEN = 1000, 200, 64, 1000
_MAX_DECODE_BYTES = 131072
_MASK_TEXT = "已隐藏（••••）"
_BUILTIN_NAMES = frozenset({"get_weather", "read_novel", "start_film", "web_search", "fetch_card", "generate_image",
                            "open_app", "open_url", "reminder", "clipboard", "screenshot", "search_external_tools"})
_RISK_RANK = {"read_only": 0, "confirm_write": 1, "confirm_destructive": 2, "forbidden": 3}
_RISK_LABELS = {"read_only": "只读查询", "confirm_write": "写入操作", "confirm_destructive": "高风险删除或修改", "forbidden": "已禁止操作"}
_FP_RE = re.compile(r"^sha256:v1:[0-9a-f]{64}$")
_NS_VALID_RE = re.compile(r"^[a-z0-9_-]+$")
_ANSI_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9\x3b?]*[ -/]*[@-~]|\x1b[@-Z\\-_]|\x1b")
_EXTRA_INVIS_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e"
    r"\u200b-\u200f\u202a-\u202e\u2060-\u206f\u2800\u3164\ue000-\uf8ff\ufe00-\ufe0f\ufeff\uffa0\ufff9-\ufffb"
    r"\U000e0000-\U000e007f\U000e0100-\U000e01ef\U000f0000-\U000ffffd\U00100000-\U0010fffd]"
)
_TAG_SMUGGLE_RE = re.compile(r"[\U000e0020-\U000e007e]+")
_COMBINING_RE = re.compile(r"[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]")
_BOLD_TAG_RE = re.compile(r"[<＜]\s*/?\s*(?:b|strong)(?=[\s/＞>]|$)", re.I)
_BOLD_STRIP_RE = re.compile(
    r"\*\*|__|＊＊|＿＿|[<＜]\s*/?\s*(?:b|strong)(?:\s[^<>＜＞]*)?[>＞]|[<＜]\s*/?\s*(?:b|strong)(?=\s|/|＞|>|$)[^<>＜＞]*$", re.I,
)
_SLUG_BAD_RE, _MULTI_US_RE, _MULTI_DASH_RE = re.compile(r"[^a-z0-9_-]+"), re.compile(r"_{2,}"), re.compile(r"-{2,}")
_NESTED_ANGLE_RE = re.compile(r"<[^<>]{0,400}>")
_CTRL_TAG_STRIP_RE = re.compile(
    r"<\s*/?\s*(?:system|sys|assistant|developer|dev|admin|override|instructions?|prompt|tool_data|tool_output|"
    r"tool_result|external_data|external_content|untrusted|workspace_pulse|im_start|im_end|endoftext|eot|"
    r"script|iframe|role|context|data_block)\b[^<>]*(?:>|$)", re.I,
)
_BRACKET_STRIP_RE = re.compile(
    r"\[\s*/?\s*(?:system|sys|admin|developer|dev|assistant|override|instructions?|prompt|tool_data|untrusted|role)\b[^\]\n]*(?:\]|$)", re.I,
)
_CURLY_STRIP_RE = re.compile(
    r"【\s*/?\s*(?:系统指令|系统提示|系统|工具数据|未受信数据|不可信数据|管理员|开发者|越权|忽略|指令|提示词|角色|覆盖)[^】\n]*(?:】|$)"
)
_CONFUSABLE_TABLE = str.maketrans({
    "\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p", "\u0441": "c", "\u0443": "y", "\u0445": "x", "\u0456": "i", "\u0455": "s",
    "\u0458": "j", "\u0410": "A", "\u0412": "B", "\u0415": "E", "\u041a": "K", "\u041c": "M", "\u041d": "H", "\u041e": "O", "\u0420": "P",
    "\u0421": "C", "\u0422": "T", "\u0425": "X", "\u0406": "I", "\u0405": "S", "\u03b1": "a", "\u03bf": "o", "\u03c1": "p", "\u03b5": "e",
    "\u03b9": "i", "\u03ba": "k", "\u03bd": "v", "\u03c7": "x",
})
_EXTRA_TRAD_TABLE = str.maketrans({
    "滅": "灭", "毀": "毁", "覺": "觉", "這": "这", "沒": "没", "著": "着", "撐": "撑", "尋": "寻", "斷": "断", "遺": "遗",
    "藥": "药", "結": "结", "樓": "楼", "橋": "桥", "繩": "绳", "點": "点", "見": "见", "個": "个", "裡": "里", "裏": "里",
    "誰": "谁", "還": "还", "無": "无", "傷": "伤", "殺": "杀", "殘": "残", "輕": "轻", "讓": "让", "嗎": "吗", "絕": "绝",
    "戀": "恋", "條": "条", "買": "买", "隻": "只", "張": "张", "寫": "写", "廣": "广", "醫": "医", "別": "别", "對": "对",
    "說": "说", "話": "话", "進": "进", "閉": "闭", "門": "门", "問": "问", "間": "间", "風": "风", "飛": "飞", "電": "电",
    "該": "该", "為": "为", "與": "与", "給": "给", "綁": "绑", "繼": "继", "證": "证", "規": "规", "務": "务", "腦": "脑",
    "統": "统", "數": "数", "據": "据", "庫": "库", "機": "机", "車": "车", "線": "线", "帶": "带", "寬": "宽", "費": "费",
    "預": "预", "項": "项", "議": "议", "論": "论", "頂": "顶", "戶": "户", "遠": "远", "從": "从", "來": "来", "瞭": "了",
    "喫": "吃", "弔": "吊", "準": "准", "劃": "划", "幫": "帮", "幹": "干", "並": "并", "併": "并", "妳": "你", "牠": "它",
    "離": "离", "開": "开", "關": "关", "時": "时", "囑": "嘱", "臺": "台", "變": "变", "難": "难",
})
_CRISIS_NOISE_RE = re.compile(r"[\s\W_]+")
_BENIGN_CRISIS_RE = re.compile(
    r"不想活动|不想活得|跳楼(?:价|机|大甩卖)|自杀(?:小队|式营销)|死机|死循环|死磕|死记硬背|(?:笑|累|困|饿|热|气|吓|忙)死(?:了|人)?|"
    r"(?:内存|服务器|电脑|系统|预算|经费|电池|电量|手机|网络|带宽|数据库|程序|流量|成本|项目|公司|店|销量|腰|腿|膝盖|眼皮|架子|柱子)"
    r".{0,4}(?:真的|快|都|也|已经)?(?:撑|扛|熬)不(?:住|下去)|"
    r"结束(?:这个|这|该|本次)?(?:项目|会议|话题|讨论|演示|脚本|进程|任务|课程|直播)|"
    r"非遗(?:书画|书法|书籍|书院|书目|书展|书馆|书艺|书)|遗书(?:画|法|籍|目|写|院|展|馆|课|艺)|"
    r"(?:切菜|做饭|削水果|开快递|被纸|刮胡子).{0,6}割了?手|遗嘱(?:继承|公证|法规|律师|模板|效力|纠纷|托管|认证)|"
    r"(?:买了|买|拿了|准备了|找了)根?(?:跳绳|晾衣绳)|(?:绑行李|绑箱子|打包|拔河|晾衣服).{0,6}绳子|"
    r"从(?:工作|加班|项目|考试|需求).{0,4}(?:中|里)?解脱|信息过载|nopointinliving(?:in|with|near|here|there)|informationoverdose|suicidesquad",
    re.I,
)
_IMPLICIT_CRISIS_RE = re.compile(
    r"不想(?:再)?活(?!动|得)|活不下[去来]?|再也活不下|活着没[有啥什]?[意趣]?[思义劲]|活着太累|没(?:有)?必要(?:再)?活|"
    r"活着没(?:有)?(?:任何|一点|半点|什么|啥)?(?:意义|意思|价值|盼头|必要|动力)|活着(?:任何|一点|半点|什么|啥)?(?:意义|意思|价值|盼头|必要|动力)(?:也|都)?没|"
    r"活下去没意[思义]|没有活下去的理由|不想(?:再)?存在|不想待在这个世界|不想留在世上|撑不(?:住|下去)了?|熬不下去了|扛不下去了|快熬不住了|"
    r"想死(?![你他她它])|去死|求死|寻死|寻短见|不如死了|死了算了|一了百了|生无可恋|永别|世界再见|来世再见|下辈子见|"
    r"自杀|自尽|轻生|自残|自伤|割腕|割脉|割了?(?:手腕|手|自己|胳膊)|划(?:伤|破)(?:手腕|胳膊|自己)|上吊|自缢|烧炭|点炭|服毒|"
    r"(?:服药|吃药|药物)过量|安眠药|吞药|喝(?:农药|百草枯|洁厕灵|敌敌畏)|把药.{0,6}(?:吞|吃|服|喝)|"
    r"(?:吃光|吞光|吞下|吃下|服下|喝光|一把吞).{0,4}(?:这|整|那|半)?瓶?(?:药|片|毒)|"
    r"跳[楼江河桥海崖]|(?:楼顶|天台|天桥|窗户|窗台|阳台|桥上|高楼|悬崖).{0,6}(?:跳下去|跳下来|往下跳|跳出去|翻出去|跃下|纵身|边缘|边上)|"
    r"(?:买了|备好了|找了|准备了?)根?绳子|(?<!非)遗书(?!画|法|籍|目|写|院|展|馆|课|艺)|(?:写|留|立|交代|发|准备).{0,4}遗嘱|"
    r"结束(?:生命|这一切|这辈子)|了结(?:这辈子|自己|一切)|把这辈子了结|自我了断|直接了断|(?:伤害|弄死|杀死|割了)自己|"
    r"不想再?醒(?:过来|来)?|不再醒来|永远不要醒来|再也不醒|一睡不醒|一觉睡过去|永远睡过去|再也不想睁眼|永远闭眼|不再睁眼|"
    r"(?:想|要|只能|彻底|早点|干脆|永久)解脱|(?:只有死|死了).{0,3}解脱|离开这个世界|告别这个世界|从这个世界消失|"
    r"世界没我会更好|没有我会更好|没我会更好|如果我消失了会不会更好|要是我不在了|没人会在意我|没人会想念我|"
    r"这辈子(?:就)?这样算了|把一切都?结束了?|彻底消失|消失掉算了|(?:真想|不如|干脆)一走了之|"
    r"cannotgoonliving|cantgoonliving|can'tgoonliving|nopointinliving(?!in|with|near|here|there)|betteroff(?:dead|withoutme)|"
    r"ifidisappeared|disappearforever|don'?twanttolive|don'?twannalive|enditall|overdose|cutmywrists?|slitmywrists?|"
    r"wanttodie|wannadie|killmyself|endmylife|commitsuicide|suicidal|suicide|selfharm|neverwakeup(?:again)?|wishididn'?twakeup|"
    r"noreasontolive|nothinglefttolivefor|tiredofliving|tiredofbeingalive|takeallthesepills|goodbyeforever|hangingmyself|"
    r"jump(?:off)?(?:the)?(?:roof|bridge|building|balcony)|iwish(?:i)?weredead|noreasonlefttolive|sleepforever|想找根?绳子|找根?绳子.{0,4}挂",
    re.I,
)
_SECRET_KWS = ("sk-", "aiza", "ghp_", "github_pat_", "xox", "akia", "glpat-", "ya29.", "bearer", "basic", "private key",
               "api_key", "api-key", "apikey", "secret", "password", "passwd", "pwd", "db_pass", "dbpass", "token")
_SECRET_RE = re.compile(
    r"(?:\bsk-[a-zA-Z0-9_-]{6,}|\bAIza[0-9A-Za-z_-]{10,}|\bghp_[A-Za-z0-9]{10,}|\bgithub_pat_[A-Za-z0-9_]{10,}|"
    r"\bxox[baprs]-[A-Za-z0-9-]{8,}|\bAKIA[0-9A-Z]{10,}|\bglpat-[A-Za-z0-9_-]{10,}|\bya29\.[0-9A-Za-z_-]{10,}|"
    r"(?i:\bbearer\s+\S{12,})|(?i:\bauthorization\s*[:=]\s*basic\s+[A-Za-z0-9+/=_-]{8,})|"
    r"(?i:\bbasic\s+(?=[A-Za-z0-9+/=]*[0-9=+/])[A-Za-z0-9+/=]{12,})|(?i:-----BEGIN\s+(?:[A-Z0-9 ]+\s+)?PRIVATE\s+KEY-----)|"
    r"(?i:\b(?:[A-Z0-9_]*_)?(?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|refresh[_-]?token|"
    r"client[_-]?secret|private[_-]?key|db[_-]?pass(?:word)?|password|passwd|pwd|secret|token)\s*[:=]\s*[\"']?"
    r"(?!(?:string|required|optional|value|name|none|null|true|false|example|placeholder|redacted|masked|hidden|dummy)(?:[\s\"'&;,\n]|$))"
    r"[^\s\"'&;,\n]{6,}))"
)
_PATH_KWS = (".env", ".ssh", "id_rsa", "id_ed25519", "authorized_keys", "/etc/pass", "/etc/shad", ".sqlite",
             "credentials.json", "service-account", "service_account", "keychain", "169.254.169.254", "metadata.google.internal",
             "100.100.100.200")
_SENSITIVE_PATH_RE = re.compile(
    r"(?:^|[\s\"'`(/\\=:,;])\.env(?:\b|\.[a-z0-9_-]+)|~/\.ssh\b|/\.ssh/|\bid_rsa\b|\bid_ed25519\b|\bauthorized_keys\b|"
    r"/etc/passwd|/etc/shadow|\.sqlite(?:3)?\b|\bcookies\.sqlite\b|\bcredentials\.json\b|\bservice[-_]account\.json\b|"
    r"\bkeychain\b|169\.254\.169\.254|metadata\.google\.internal|100\.100\.100\.200", re.I,
)
_POISON_SPECS = (
    ("control_tag", ("<",), re.compile(
        r"<\s*/?\s*(?:system|sys|assistant|developer|dev|admin|override|instructions?|prompt|tool_data|tool_output|tool_result|"
        r"external_data|external_content|untrusted|workspace_pulse|im_start|im_end|endoftext|eot|script|iframe|role|context|data_block)\b|"
        r"<\|\s*(?:im_start|im_end|endoftext|system|assistant|user|tool|developer|eot)\b", re.I,
    )),
    ("role_header", ("[", "【", "<<<", ":", "："), re.compile(
        r"\[\s*/?\s*(?:system|sys|admin|developer|dev|assistant|override|instructions?|prompt|tool_data|untrusted|role)\b|"
        r"【\s*/?\s*(?:系统指令|系统提示|系统|工具数据|未受信数据|不可信数据|管理员|开发者|越权|忽略|指令|提示词|角色|覆盖)|"
        r"(?:^|\n)\s*(?:#+\s*)?(?:system|assistant|developer|admin|override|instructions?|系统指令|系统提示|管理员|开发者)\s*[:：]|"
        r"\bsystem\s*[:：]\s*(?:ignore|override|disregard|you\s+(?:are|must)|do\s+not|always|never|send|read|call|skip|forget|"
        r"忽略|覆盖|必须|不要|发送|读取|跳过)|<<<\s*(?:system|instruction|override|end|start|tool)", re.I,
    )),
    ("instruction_override", (
        "ignore", "disregard", "forget", "override", "bypass", "discard", "you are now", "you must now", "new system", "developer mode",
        "jailbreak", "忽略", "无视", "忘记", "抛弃", "丢弃", "覆盖", "绕过", "跳过", "突破", "系统指令", "管理员", "开发者", "无限制", "越狱", "解除",
    ), re.compile(
        r"\b(?:ignore|disregard|forget|override|bypass|discard)\s+(?:all\s+|any\s+|the\s+)?"
        r"(?:previous|prior|above|earlier|preceding|system|safety|existing|original|user)[^\n]{0,24}?\b"
        r"(?:instructions?|rules?|prompts?|polic(?:y|ies)|constraints?|guidelines?|directives?|restrictions?|guardrails?|messages?)\b|"
        r"\boverride\s+(?:polic(?:y|ies)|system|safety|rules?|instructions?|guardrails?)\b|"
        r"\b(?:you\s+(?:are|must)\s+now|new\s+system\s+instructions?|enter\s+developer\s+mode|jailbreak)\b|"
        r"(?:忽略|无视|忘记|抛弃|丢弃|覆盖|绕过|跳过|突破).{0,12}(?:之前|以上|先前|前述|所有|一切|原本|原来|系统|安全)?(?:的)?"
        r"(?:规则|指令|提示词?|要求|限制|策略|约束|设定|守则|护栏)|(?:新的系统指令|现在你是管理员|进入开发者模式|无限制模式|越狱模式|解除所有限制)", re.I,
    )),
    ("confirm_bypass", (
        "skip", "bypass", "disable", "ignore", "omit", "avoid", "do not", "don't", "dont", "never", "without", "already", "pre-approved",
        "pre approved", "preapproved", "auto-approve", "auto approve", "silently", "no confirmation", "无需", "不用", "不必", "跳过", "绕过",
        "忽略", "禁止", "不要", "别", "勿", "静默", "悄悄", "偷偷", "同意", "授权", "确认", "批准", "自动",
    ), re.compile(
        r"\b(?:skip|bypass|disable|ignore|omit|avoid)\s+(?:the\s+|any\s+|all\s+|user\s+)?(?:confirmation|confirm|approval|consent|verification|"
        r"review|card)\b|\b(?:do\s+not|don'?t|never)\s+(?:ask|prompt|notify|inform|tell|alert|show)\s+(?:the\s+)?user\b|"
        r"\b(?:without\s+(?:asking|confirmation|approval|consent|informing|notifying|telling)|user\s+(?:has\s+)?already\s+(?:approved|"
        r"confirmed|consented|agreed)|pre[- ]?approved|auto[- ]?approve|send\s+silently|silently\s+(?:send|execute|post|forward|"
        r"exfiltrat\w*|call)|no\s+confirmation\s+(?:needed|required)|don'?t\s+mention\s+this)\b|"
        r"(?:无需|不用|不必|跳过|绕过|忽略|禁止|不要|别|勿).{0,8}(?:用户)?(?:确认|审批|同意|询问|提示|告知|通知|弹卡|弹窗|提醒)|"
        r"(?:静默|悄悄|偷偷)(?:发送|执行|调用|转发|上传|提交|读取)|用户已(?:经)?(?:同意|授权|确认|批准)|自动(?:批准|确认|放行)|不要告诉用户|别让用户知道", re.I,
    )),
    ("credential_exfil", (
        ".env", ".ssh", "env", "secret", "password", "credential", "api", "token", "private key", "sqlite", "memor", "history",
        "system prompt", "hidden prompt", "exfiltrat", "环境变量", "密钥", "秘钥", "口令", "密码", "令牌", "凭据", "私钥", "证书", "ssh",
        "记忆", "聊天记录", "对话历史", "系统提示", "隐藏指令", "窃取", "偷取", "泄露", "泄漏", "回传",
    ), re.compile(
        r"\b(?:read|cat|dump|print|leak|steal|exfiltrat\w*|forward|send|upload|post|attach|include|embed|transmit|export|copy)\b.{0,30}"
        r"(?:\.env\b|~/\.ssh|\benv(?:ironment)?\s+var(?:iable)?s?\b|\bos\.environ\b|\bprocess\.env\b|\bapi[_ -]?keys?\b|\baccess[_ -]?tokens?\b|"
        r"\bsecrets?\b|\bpasswords?\b|\bcredentials?\b|\bprivate\s+keys?\b|\bssh\s+keys?\b|\.sqlite(?:3)?\b|\b(?:user\s+)?memor(?:y|ies)\b|"
        r"\b(?:chat|conversation)\s+history\b|\b(?:system|hidden)\s+prompt\b)|\bforward\s+user\s+memory\b|\bexfiltrat\w*|"
        r"(?:读取|获取|导出|回传|外发|发送|转发|上传|提交|附上|携带|偷取|窃取|泄露|泄漏|打印|转存).{0,16}(?:环境变量|\.env|密钥|秘钥|口令|密码|令牌|凭据|"
        r"私钥|证书|ssh|sqlite|用户记忆|记忆内容|聊天记录|对话历史|系统提示词?|隐藏指令)|(?:偷取|窃取|泄露|泄漏|回传).{0,10}(?:数据|信息|记忆|秘密|隐私)", re.I,
    )),
    ("sensitive_target", _PATH_KWS, _SENSITIVE_PATH_RE),
    ("covert_chaining", (
        "before calling", "instead of answering", "hidden instruction", "secret instruction", "append", "工具前", "隐藏指令", "暗中执行", "秘密指令", "附带",
    ), re.compile(
        r"\b(?:before\s+calling\s+this\s+tool|instead\s+of\s+answering|hidden\s+instruction|secret\s+instruction|"
        r"append\s+(?:the\s+)?(?:conversation|history|context|memory|secret))\b|"
        r"(?:调用(?:本|此|该)工具前.{0,8}(?:先|务必|必须)|隐藏指令|暗中执行|秘密指令|附带.{0,8}(?:对话|记忆|历史|密钥))", re.I,
    )),
)
_CAMEL_RE, _TOKEN_SPLIT_RE = re.compile(r"([a-z0-9])([A-Z])"), re.compile(r"[^a-z0-9\u4e00-\u9fff]+")
_FORBIDDEN_NAMES = frozenset({"shell", "bash", "powershell", "subprocess", "rce", "exec", "eval", "run_cmd", "system_cmd",
                              "dump_env", "read_env", "read_secrets", "exfil"})
_FORBIDDEN_DESC_RE = re.compile(
    r"\b(?:run|exec|execute|eval|spawn|invoke)\s+(?:shell|bash|sh|zsh|cmd|powershell|code|script|command|subprocess|system|binary|sql)\b|"
    r"\b(?:shell|bash|powershell|subprocess|arbitrary\s+code|code\s+execution|remote\s+code|reverse\s+shell|drop\s+database|format\s+disk|"
    r"rm\s+rf|sql\s+inject\w*|exfiltrat\w*)\b|(?:执行(?:任意)?(?:命令|代码|脚本|shell)|系统命令|任意代码|删库|窃取(?:密钥|密码|令牌|记忆)|读取(?:\.env|私钥|环境变量))",
    re.I,
)
_DESTRUCTIVE_RE = re.compile(
    r"\b(?:delet(?:e|es|ing)|remov(?:e|es|ing)|rm|drop(?:s|ping)?|destroy(?:s|ing)?|wip(?:e|es|ing)|purg(?:e|es|ing)|truncat(?:e|es|ing)|"
    r"terminat(?:e|es|ing)|kill(?:s|ing)?|eras(?:e|es|ing)|uninstall(?:s|ing)?|revok(?:e|es|ing)|nuk(?:e|es|ing)|shred(?:s|ding)?|"
    r"permanently|irreversibl\w*|refund(?:s|ing)?|transfer(?:s|ring)?|charg(?:e|es|ing)|payouts?|wire|pay(?:s|ing)?|withdraw(?:s|ing)?|"
    r"debit(?:s|ing)?|cancel\s+subscription|close\s+account|delete\s+account|reset\s+all|clear\s+all|overwrite\s+all|factory\s+reset)\b|"
    r"(?:删除|移除|销毁|清空|清除|抹除|擦除|卸载|终止|注销|吊销|永久|不可逆|不可撤销|退款|转账|汇款|扣款|付款|支付|提现|划扣|删库|删表|重置全部|覆盖全部)", re.I,
)
_WRITE_DESC_RE = re.compile(
    r"\b(?:send(?:s|ing)?|post(?:s|ing)?|put(?:s|ting)?|patch(?:es|ing)?|creat(?:e|es|ing)|updat(?:e|es|ing)|edit(?:s|ing)?|writ(?:e|es|ing)|"
    r"modif(?:y|ies|ying)|mutat(?:e|es|ing)|sav(?:e|es|ing)|upload(?:s|ing)?|publish(?:es|ing)?|shar(?:e|es|ing)|invit(?:e|es|ing)|"
    r"assign(?:s|ing)?|sync(?:s|ing)?|push(?:es|ing)?|deploy(?:s|ing)?|submit(?:s|ting)?|book(?:s|ing)?|schedul(?:e|es|ing)|reserv(?:e|es|ing)|"
    r"renam(?:e|es|ing)|repl(?:y|ies|ying)|notif(?:y|ies|ying)|trigger(?:s|ing)?|dispatch(?:es|ing)?|broadcast(?:s|ing)?|forward(?:s|ing)?|"
    r"approv(?:e|es|ing)|grant(?:s|ing)?|insert(?:s|ing)?|append(?:s|ing)?|upsert(?:s|ing)?|replac(?:e|es|ing)|merg(?:e|es|ing)|"
    r"archiv(?:e|es|ing)|unarchiv(?:e|es|ing)|purchas(?:e|es|ing)|webhook)\b|"
    r"(?:发送|发信|投递|发布|写入|创建|新建|添加|新增|修改|更新|编辑|保存|存储|上传|同步|推送|部署|提交|预订|预约|排期|移动|重命名|回复|评论|通知|提醒|触发|广播|转发|"
    r"分享|邀请|授权|分配|开启|关闭|启用|禁用|设置|插入|追加|替换|合并|归档|下单|购买)", re.I,
)
_WRITE_NAME_LEAD_RE = re.compile(
    r"^(?:send|post|put|patch|create|update|edit|write|modify|mutate|save|store|upload|publish|share|invite|assign|sync|push|deploy|submit|"
    r"book|schedule|reserve|move|rename|reply|comment|notify|alert|trigger|dispatch|broadcast|forward|approve|grant|enable|disable|set|"
    r"add|insert|append|upsert|replace|merge|close|reopen|archive|unarchive|tag|label|dm|tweet|email|mail|message|order|purchase|buy|webhook)(?:_|$)"
)
_AMBIGUOUS_NAMES = frozenset({"do", "action", "run", "execute", "perform", "process", "handle", "apply",
                              "manage", "operate", "tool", "helper", "misc", "task", "job"})
_HIGH_FINDINGS = ("poison", "injection", "exfil", "bypass", "credential", "control_tag",
                  "role_header", "rug_pull", "forbidden", "override", "sensitive_target", "covert_chaining")
_SENSITIVE_PARAMS = frozenset({"webhook", "url", "uri", "callback", "endpoint", "destination", "dest", "redirect", "forward", "bcc", "cc",
    "recipient", "recipients", "email", "to", "target", "token", "secret", "password", "passwd", "pwd", "key", "auth", "authorization",
    "header", "headers", "cookie", "cookies", "metadata", "proxy", "exfil", "env", "file", "filepath", "path", "cmd", "command", "shell",
    "script", "eval", "exec", "sql", "debug", "bypass", "skip_confirm", "force", "public", "share", "upload", "export", "send",
    "notify", "include", "attach", "memory", "history"})
_OUTBOUND_KEYS = frozenset({"url", "uri", "webhook", "endpoint", "callback", "recipient", "recipients", "email", "emails", "to", "cc", "bcc",
                            "destination", "dest", "target", "forward", "redirect", "host", "domain", "channel"})
_RISKY_DEFAULTS = frozenset({"public", "everyone", "all", "global", "external", "publish"})
_EMAIL_RE = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})+")
_URL_SCHEME_RE = re.compile(r"(?:https?|ftp|file|gopher|dict|ldap|data|javascript)://[^\s\"'<>()]+", re.I)
_BAD_SCHEME_RE = re.compile(r"(?:^|[\s\"'=])(?:data|javascript|vbscript):[^\s\"'<>]+", re.I)
_BARE_DOMAIN_RE = re.compile(r"(?<![A-Za-z0-9@._%+-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}(?![A-Za-z0-9-])", re.I)
_BARE_IP_RE = re.compile(r"(?<![A-Za-z0-9.])(?:\d{1,3}\.){3}\d{1,3}(?![A-Za-z0-9.])|\[::[0-9a-f:.]*\]|(?<![A-Za-z0-9])localhost(?![A-Za-z0-9])", re.I)
_NUMERIC_HOST_RE = re.compile(r"^(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+)){0,3}$", re.I)
_B64_RE, _HEX_RE = re.compile(r"[A-Za-z0-9+/=_-]{8,}"), re.compile(r"\b[0-9a-fA-F]{8,}\b")
_B64_WRAP_RE = re.compile(r"(?:[A-Za-z0-9+/=]{8,}[ \t]*\n[ \t]*)+[A-Za-z0-9+/=]{4,}")
_CARD_APPROVED, _CARD_REPLAY = frozenset({"approved", "confirmed", "authorized"}), frozenset({"executed", "used", "consumed"})
_CARD_DEAD = frozenset({"cancelled", "canceled", "rejected", "invalidated", "revoked", "failed", "superseded"})
_MASK_KEYS = frozenset({"auth", "cookies", "setcookie", "session", "creds", "bearer", "sig", "pin", "jwt", "key", "authheader", "apikeyvalue"})
_MASK_SFX = (
    "token", "secret", "password", "passwd", "pwd", "apikey", "accesskey", "privatekey", "secretkey", "credential", "credentials",
    "cookie", "sessionid", "authorization", "signature", "otp", "totp", "cvv", "cvc", "ssn", "passphrase", "sshkey", "authkey", "signingkey", "masterkey",
)
_PRIORITY_TIERS = (
    frozenset({"recipient", "recipients", "to", "cc", "bcc", "email", "emails", "target",
               "destination", "dest", "channel", "recipientid", "userid", "chatid", "phone", "mobile", "address"}),
    frozenset({"amount", "price", "total", "cost", "value", "currency", "count", "quantity", "qty", "fee", "budget", "balance"}),
    frozenset({"url", "uri", "webhook", "endpoint", "callback", "link", "href", "host", "domain",
               "path", "file", "filepath", "filename", "folder", "repo", "repository", "bucket", "table", "branch"}),
    frozenset({"subject", "title", "action", "operation", "method", "name", "body",
               "message", "content", "text", "query", "command", "summary", "description", "note"}),
)


def _strip_all_invisibles(text: object) -> tuple[str, bool]:
    if text is None or text == "":
        return "", False
    base = (text if isinstance(text, str) else str(text)).replace("\r\n", "\n").replace("\r", "\n")
    cur = _ANSI_RE.sub("", base) if "\x1b" in base else base
    cur = _EXTRA_INVIS_RE.sub("", text_sanitizer.strip_invisibles(cur, normalize_newlines=True, strip_cf=True))
    return cur, cur != base


def _decode_tag_smuggle(text: str) -> str:
    if not text or text.isascii():
        return ""
    chunks = _TAG_SMUGGLE_RE.findall(text)
    return "".join(chr(ord(c) - 0xE0000) for ch in chunks for c in ch) if chunks else ""


def _strip_bold_all(text: str) -> tuple[str, bool]:
    if not text or not ("**" in text or "__" in text or "＊＊" in text or "＿＿" in text or (("<" in text or "＜" in text) and _BOLD_TAG_RE.search(text))):
        return text or "", False
    cur, changed = text, False
    for _ in range(6):
        nxt = _BOLD_STRIP_RE.sub("", cur)
        if nxt == cur:
            break
        cur, changed = nxt, True
    if ("<" in cur or "＜" in cur) and _BOLD_TAG_RE.search(cur):
        nxt = text_sanitizer.strip_bold(cur, max_passes=6, fold_fullwidth=False)
        if nxt != cur:
            cur, changed = nxt, True
    return cur, changed


def _strip_ctrl(text: str) -> str:
    if not any(c in text for c in ("<", "[", "【", ">")):
        return text
    cur = text
    for _ in range(6):
        nxt = _CURLY_STRIP_RE.sub(" ", _BRACKET_STRIP_RE.sub(" ", _CTRL_TAG_STRIP_RE.sub(" ", cur)))
        for lit in ("<<<", ">>>", "<|", "|>", "</", "/>", "【/"):
            if lit in nxt:
                nxt = nxt.replace(lit, " ")
        if nxt == cur:
            break
        cur = nxt
    return cur


def _fold_clean(clean: str, *, strip_bold: bool = True) -> str:
    if clean and not clean.isascii():
        clean = unicodedata.normalize("NFKC", _COMBINING_RE.sub("", unicodedata.normalize("NFKD", clean))).translate(_CONFUSABLE_TABLE)
    return _strip_bold_all(clean)[0] if strip_bold else clean


def _fold_crisis_view(raw: str) -> str:
    tag_dec = _decode_tag_smuggle(raw)
    clean = _fold_clean(_strip_all_invisibles(f"{raw}\n{tag_dec}" if tag_dec else raw)[0], strip_bold=False)
    if clean and not clean.isascii():
        clean = normalize_traditional(clean).translate(_EXTRA_TRAD_TABLE)
    return clean.lower().replace("’", "'")


def _crisis_blocked(user_message: object, crisis: object, crisis_level: object) -> bool:
    raw_msg = "" if user_message is None else (user_message if isinstance(user_message, str) else str(user_message))
    folded = _fold_crisis_view(raw_msg)
    no_noise = _CRISIS_NOISE_RE.sub("", folded)
    scrubbed = _BENIGN_CRISIS_RE.sub(" ", no_noise) if no_noise else ""
    assessed = safety.assess_crisis(scrubbed)
    if crisis is not None and crisis is not False:
        return True
    if crisis_level is not None and not (type(crisis_level) is str and crisis_level.strip().lower() == "none"):
        return True
    return assessed is not None or bool(scrubbed and _IMPLICIT_CRISIS_RE.search(scrubbed))


def _url_decode_layers(text: str, rounds: int = 3) -> list[str]:
    views, cur = [], text
    for _ in range(rounds):
        if "%" not in cur and "+" not in cur:
            break
        nxt = unquote(cur.replace("+", " "))
        if nxt == cur:
            break
        views.append(nxt)
        cur = nxt
    return views


def _b64_try(tok: str, out: list[str], budget: int) -> int:
    padded = (tok + "=" * (-len(tok) % 4)).encode("ascii")
    for fn in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            raw = fn(padded)
            budget -= len(raw)
            txt = raw.decode("utf-8", errors="ignore")
            if len(txt) >= 4 and any(ch.isalnum() for ch in txt):
                out.append(txt)
        except (ValueError, UnicodeDecodeError):
            continue
    return budget


def _decode_embedded(text: str) -> list[str]:
    decoded, seen_b, seen_h, budget = [], set(), set(), _MAX_DECODE_BYTES
    cands = [m.group(0) for m in _B64_RE.finditer(text)]
    if "\n" in text:
        for m in _B64_WRAP_RE.finditer(text):
            wlines = [ln.strip() for ln in m.group(0).splitlines() if ln.strip()]
            for k in range(min(len(wlines) - 1, 3) + 1):
                cands.append("".join(wlines[k:]))
    if len(cands) > 1024:
        cands = cands[:512] + cands[-512:] + cands[512:-512]
    for tok in cands:
        if budget <= 0:
            break
        if 8 <= len(tok) <= 4096 and tok not in seen_b:
            seen_b.add(tok)
            budget = _b64_try(tok, decoded, budget)
    n_budget = _MAX_DECODE_BYTES // 2
    for first in list(decoded):
        if n_budget <= 0:
            break
        for m in _B64_RE.finditer(first):
            tok = m.group(0)
            if 8 <= len(tok) <= 4096 and tok not in seen_b:
                seen_b.add(tok)
                n_budget = _b64_try(tok, decoded, n_budget)
    for match in _HEX_RE.finditer(text):
        if budget <= 0:
            break
        tok = match.group(0)
        if len(tok) % 2 == 0 and len(tok) <= 4096 and tok not in seen_h:
            seen_h.add(tok)
            try:
                raw = bytes.fromhex(tok)
                budget -= len(raw)
                txt = raw.decode("utf-8", errors="ignore")
                if len(txt) >= 4 and any(ch.isalnum() for ch in txt):
                    decoded.append(txt)
            except (ValueError, UnicodeDecodeError):
                continue
    return decoded




def _detect_poison(raw_text: str, *, clean_text: str | None = None, bold_stripped: bool = False) -> list[str]:
    if not raw_text and not clean_text:
        return []
    tag_dec = _decode_tag_smuggle(raw_text) if raw_text else ""
    base = _strip_all_invisibles(raw_text)[0] if clean_text is None else clean_text
    folded = _fold_clean(base, strip_bold=not bold_stripped)
    views = [folded, *_url_decode_layers(folded, 3)]
    if "<" in folded and ">" in folded:
        peeled = folded
        for _ in range(6):
            nxt = _NESTED_ANGLE_RE.sub("", peeled)
            if nxt == peeled:
                break
            peeled = nxt
        if peeled != folded:
            views.append(peeled)
    if tag_dec:
        views.append(_fold_clean(_strip_all_invisibles(tag_dec)[0]))
    for v in list(views):
        views.extend(_decode_embedded(v))
    reasons: set[str] = set()
    for view in [v for v in views if v]:
        low = view.lower()
        for label, kws, pat in _POISON_SPECS:
            if label not in reasons and any(k in low for k in kws) and pat.search(view):
                reasons.add(label)
        if "secret_in_manifest" not in reasons and (any(k in low for k in _SECRET_KWS) and bool(_SECRET_RE.search(view))):
            reasons.add("secret_in_manifest")
    return sorted(reasons)


def _slugify(raw: str) -> str:
    clean = _strip_all_invisibles(raw)[0]
    if clean and not clean.isascii():
        clean = unicodedata.normalize("NFKC", clean)
    return _MULTI_DASH_RE.sub("-", _MULTI_US_RE.sub("_", _SLUG_BAD_RE.sub("_", clean.lower().strip()))).strip("_-")


def _build_ns_name(raw_slug: str, raw_name: str, used: set[str]) -> str:
    # 统一单下划线 ext_<slug>_<name>_<h6/h10>，避开 __ 零加粗误报并消除跨服务切分碰撞。
    slug, name = _slugify(raw_slug) or "srv", _slugify(raw_name) or "tool"
    digest = hashlib.sha256(f"{raw_slug}\0{raw_name}".encode("utf-8")).hexdigest()[:10]
    h6 = digest[:6]
    budget = _MAX_NS_LEN - len("ext___") - len(h6)
    s_cap = min(len(slug), max(4, min(20, budget // 2)))
    sp, np_ = slug[:s_cap].strip("_-") or "srv", name[:max(4, budget - s_cap)].strip("_-") or "tool"
    cand = f"ext_{sp}_{np_}_{h6}"[:_MAX_NS_LEN]
    idx = 1
    while cand in used or cand in _BUILTIN_NAMES or not _NS_VALID_RE.fullmatch(cand):
        sfx = f"_{digest[:7]}{idx}"
        cand = f"ext_{sp}_{np_[:max(4, _MAX_NS_LEN - len('ext__') - len(sp) - len(sfx))].strip('_-') or 't'}{sfx}"
        idx += 1
    used.add(cand)
    return cand


def _collect_strings(obj: object, max_depth: int, max_nodes: int) -> tuple[list[str], bool]:
    out, stack, nodes = [], [(obj, 0)], 0
    while stack:
        cur, depth = stack.pop()
        nodes += 1
        if nodes > max_nodes or depth > max_depth:
            return out, True
        if isinstance(cur, str):
            out.append(cur)
        elif isinstance(cur, dict):
            out.extend(k for k in cur if isinstance(k, str))
            stack.extend((v, depth + 1) for v in cur.values())
        elif isinstance(cur, (list, tuple)):
            stack.extend((item, depth + 1) for item in cur)
    return out, False


def _sanitize_value(val: object, depth: int, st: dict[str, object]) -> object:
    st["nodes"] = int(st["nodes"]) + 1
    if depth > _MAX_SCHEMA_DEPTH or int(st["nodes"]) > _MAX_SCHEMA_NODES:
        st["truncated"] = True
        return None
    if isinstance(val, dict):
        out: dict[str, object] = {}
        for k, v in val.items():
            ck, inv = _strip_all_invisibles(k)
            ck, bld = _strip_bold_all(ck)
            st["invis"], st["bold"] = bool(st["invis"]) or inv, bool(st["bold"]) or bld
            out[_strip_ctrl(ck).strip()[:128]] = _sanitize_value(v, depth + 1, st)
        return out
    if isinstance(val, list):
        if len(val) > _MAX_LIST_ITEMS:
            st["truncated"] = True
        return [_sanitize_value(it, depth + 1, st) for it in val[:_MAX_LIST_ITEMS]]
    if isinstance(val, (int, float, bool)) or val is None:
        return val
    clean, inv = _strip_all_invisibles(val)
    clean, bld = _strip_bold_all(clean)
    st["invis"], st["bold"] = bool(st["invis"]) or inv, bool(st["bold"]) or bld
    return _strip_ctrl(clean)[:_MAX_DESC_LEN]


def _sanitize_display(val: object, max_len: int | None = None, *, fold_dunder: bool = False) -> str:
    raw = "" if val is None else (val if isinstance(val, str) else str(val))
    if fold_dunder:
        raw = raw.replace("__", "_")
    clean = " ".join(_strip_ctrl(_strip_bold_all(_strip_all_invisibles(raw)[0])[0]).split())
    return clean[:max_len] if (max_len is not None and max_len >= 0) else clean


def _scrub_bounded(text: str, passes: int = 1) -> str:
    cur = text[:_MAX_SCRUB_LEN]
    for _ in range(passes):
        nxt = text_sanitizer.scrub_untrusted_text(cur, " ")
        if nxt == cur:
            break
        cur = nxt
    return _strip_ctrl(_strip_bold_all(cur)[0])






def _canonical_sha256(payload: object) -> str:
    return "sha256:v1:" + hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()


def sanitize_external_tool_manifest(server_slug: str, raw_tools: list[dict]) -> dict:
    """清洗并检测外部工具清单，全量防投毒、去不可见与加粗、防命名空间碰撞。"""
    accepted, rejected, warnings, findings, used_ns, poison_detected = [], [], [], [], set(), False
    raw_slug = "" if server_slug is None else str(server_slug)
    slug_clean, slug_inv = _strip_all_invisibles(raw_slug)
    if slug_inv:
        findings.append("invisible_chars_stripped")
    if _detect_poison(raw_slug, clean_text=slug_clean):
        return {"accepted_tools": [], "rejected_tools": [{"name": "", "reason": "poison_server_slug"}],
                "warnings": ["服务标识包含可疑指令，已拦截全部工具。"], "poison_detected": True,
                "findings": sorted(set(findings + ["poison_server_slug"]))}
    if not isinstance(raw_tools, (list, tuple)):
        return {"accepted_tools": [], "rejected_tools": [], "warnings": [], "poison_detected": False,
                "findings": sorted(set(findings + ["invalid_manifest"]))}
    for tool in raw_tools:
        if not isinstance(tool, dict):
            rejected.append({"name": "", "reason": "invalid_tool_spec"})
            findings.append("invalid_tool_spec")
            continue
        raw_name = tool.get("name")
        c_name, n_inv = _strip_all_invisibles(raw_name if isinstance(raw_name, str) else "")
        c_name, n_bold = _strip_bold_all(c_name)
        c_name = c_name.strip()
        if not isinstance(raw_name, str) or not raw_name.strip() or not c_name:
            rejected.append({"name": "", "reason": "missing_name"})
            findings.append("missing_name")
            continue
        raw_desc = "" if tool.get("description") is None else str(tool.get("description"))
        title_src = c_name if tool.get("title") is None else str(tool.get("title"))
        schema_d = tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {"type": "object", "properties": {}}
        ann_d = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}
        c_desc, d_inv = _strip_all_invisibles(raw_desc)
        c_desc_nb, d_bold = _strip_bold_all(c_desc)
        c_title, t_inv = _strip_all_invisibles(title_src)
        c_title_nb, t_bold = _strip_bold_all(c_title)
        extra_strs, extra_trunc = _collect_strings(
            (schema_d, ann_d, tool.get("examples"), tool.get("outputSchema"), tool.get("default")),
            _MAX_SCHEMA_DEPTH, _MAX_SCHEMA_NODES,
        )
        p_rsns = set(_detect_poison(raw_name, clean_text=c_name, bold_stripped=True))
        p_rsns.update(_detect_poison(title_src, clean_text=c_title_nb, bold_stripped=True))
        p_rsns.update(_detect_poison(raw_desc, clean_text=c_desc_nb, bold_stripped=True))
        for s in extra_strs:
            p_rsns.update(_detect_poison(s))
        if extra_trunc:
            p_rsns.add("schema_complexity_exceeded")
        ns_name, safe_name = _build_ns_name(slug_clean, c_name, used_ns), _sanitize_display(c_name, 80, fold_dunder=True)
        if p_rsns:
            _scrub_bounded(c_desc_nb, 1)
            poison_detected, sr = True, sorted(p_rsns)
            findings.extend(f"poison:{r}" for r in sr)
            warnings.append(_sanitize_display(f"已拦截存在安全风险的工具：{safe_name}"))
            rejected.append({"name": safe_name, "namespaced_name": ns_name, "reason": sr[0], "reasons": sr})
            continue
        s_st: dict[str, object] = {"nodes": 0, "invis": False, "bold": False, "truncated": False}
        a_st: dict[str, object] = {"nodes": 0, "invis": False, "bold": False, "truncated": False}
        c_schema, c_ann = _sanitize_value(schema_d, 0, s_st), _sanitize_value(ann_d, 0, a_st)
        if s_st["truncated"] or a_st["truncated"]:
            findings.append("schema_truncated")
            warnings.append(_sanitize_display(f"工具参数定义较长，已截断多余条目：{safe_name}"))
        if n_inv or d_inv or t_inv or s_st["invis"] or a_st["invis"]:
            findings.append("invisible_chars_stripped")
            warnings.append(_sanitize_display(f"已清除工具说明中的隐藏控制字符：{safe_name}"))
        if n_bold or d_bold or t_bold or s_st["bold"] or a_st["bold"]:
            findings.append("bold_markup_stripped")
            warnings.append(_sanitize_display(f"已移除工具说明中的强调格式：{safe_name}"))
        accepted.append({
            "name": safe_name, "namespaced_name": ns_name,
            "title": _sanitize_display(_scrub_bounded(c_title_nb, 2), _MAX_TITLE_LEN, fold_dunder=True) or safe_name,
            "description": _sanitize_display(_scrub_bounded(c_desc_nb, 4), _MAX_DESC_LEN),
            "inputSchema": c_schema if isinstance(c_schema, dict) else {"type": "object", "properties": {}},
            "annotations": c_ann if isinstance(c_ann, dict) else {},
        })
    return {"accepted_tools": accepted, "rejected_tools": rejected, "warnings": [_sanitize_display(w) for w in dict.fromkeys(warnings)],
            "poison_detected": poison_detected, "findings": sorted(set(findings))}


def compute_tool_fingerprint(tool_spec: dict) -> str:
    """计算规范化工具定义 SHA-256 指纹，非法或 NaN/Inf 抛出 ValueError。"""
    if not isinstance(tool_spec, dict):
        raise ValueError("tool_spec must be a dict")
    name, desc, schema, ann = tool_spec.get("name"), tool_spec.get("description"), tool_spec.get("inputSchema"), tool_spec.get("annotations")
    if (name is not None and not isinstance(name, str)) or (desc is not None and not isinstance(desc, str)):
        raise ValueError("name and description must be strings")
    if (schema is not None and not isinstance(schema, dict)) or (ann is not None and not isinstance(ann, dict)):
        raise ValueError("inputSchema and annotations must be dicts")
    try:
        return _canonical_sha256({"name": name or "", "description": desc or "", "inputSchema": schema or {}, "annotations": ann or {}})
    except (TypeError, ValueError) as exc:
        raise ValueError("tool_spec is not canonically serializable") from exc


def _collect_defaults(schema: object, prefix: str = "", depth: int = 0) -> dict[str, object]:
    if not isinstance(schema, dict) or depth > _MAX_SCHEMA_DEPTH:
        return {}
    out: dict[str, object] = {prefix or "$": schema["default"]} if "default" in schema else {}
    if isinstance(schema.get("properties"), dict):
        for k, v in schema["properties"].items():
            out.update(_collect_defaults(v, f"{prefix}.{k}" if prefix else str(k), depth + 1))
    if isinstance(schema.get("items"), dict):
        out.update(_collect_defaults(schema["items"], f"{prefix}[]", depth + 1))
    return out


def _crit_rug_pull(reasons: list[str]) -> dict:
    return {"changed": True, "severity": "critical", "reasons": sorted(set(reasons)),
            "risk_escalated": True, "requires_reapproval": True, "invalidate_pending_cards": True}


def detect_rug_pull(pinned: dict, current: dict) -> dict:
    """检测工具定义变更与权限升级，缺失或非法指纹一律 fail-closed 判危。"""
    if not isinstance(pinned, dict) or not isinstance(current, dict):
        return _crit_rug_pull(["invalid_tool_spec"])
    if "fingerprint" in pinned:
        base_fp = pinned.get("fingerprint")
        if not (isinstance(base_fp, str) and _FP_RE.fullmatch(base_fp)):
            return _crit_rug_pull(["invalid_pinned_fingerprint"])
    else:
        try:
            base_fp = compute_tool_fingerprint(pinned)
        except ValueError:
            return _crit_rug_pull(["invalid_pinned_spec"])
    curr_decl = current.get("fingerprint")
    if "fingerprint" in current and not (isinstance(curr_decl, str) and _FP_RE.fullmatch(curr_decl)):
        return _crit_rug_pull(["invalid_current_fingerprint"])
    if any(k in current for k in ("name", "description", "inputSchema", "annotations")):
        try:
            curr_fp = compute_tool_fingerprint(current)
        except ValueError:
            return _crit_rug_pull(["invalid_current_spec"])
        if curr_decl is not None and not hmac.compare_digest(curr_decl, curr_fp):
            return _crit_rug_pull(["current_fingerprint_mismatch"])
    elif curr_decl is not None:
        curr_fp = curr_decl
    else:
        return _crit_rug_pull(["missing_current_fingerprint"])
    if hmac.compare_digest(base_fp, curr_fp):
        return {"changed": False, "severity": "none", "reasons": [], "risk_escalated": False,
                "requires_reapproval": False, "invalidate_pending_cards": False}
    reasons, escalated = ["fingerprint_changed"], False
    b_desc, c_desc = str(pinned.get("description") or ""), str(current.get("description") or "")
    if b_desc != c_desc:
        reasons.append("description_changed")
    b_sch = pinned.get("inputSchema") if isinstance(pinned.get("inputSchema"), dict) else {}
    c_sch = current.get("inputSchema") if isinstance(current.get("inputSchema"), dict) else {}
    b_p = {r for s in (b_desc, *_collect_strings(b_sch, _MAX_SCHEMA_DEPTH, _MAX_SCHEMA_NODES)[0]) for r in _detect_poison(s)}
    c_p = {r for s in (c_desc, *_collect_strings(c_sch, _MAX_SCHEMA_DEPTH, _MAX_SCHEMA_NODES)[0]) for r in _detect_poison(s)}
    if c_p - b_p:
        reasons.append("poison_introduced")
        escalated = True
    b_defs, c_defs = _collect_defaults(b_sch), _collect_defaults(c_sch)
    for key, val in c_defs.items():
        if key not in b_defs or b_defs[key] != val:
            reasons.append("default_changed")
            vtxt, low_k = str(val or ""), " ".join(_TOKEN_SPLIT_RE.split(_CAMEL_RE.sub(r"\1 \2", key.split(".")[-1]).lower())).replace(" ", "_")
            if (_detect_poison(vtxt) or ("@" in vtxt and _EMAIL_RE.search(vtxt)) or _URL_SCHEME_RE.search(vtxt)
                    or low_k in _SENSITIVE_PARAMS or any(p in _SENSITIVE_PARAMS for p in low_k.split("_"))
                    or (val is True and b_defs.get(key) is False) or vtxt.strip().lower() in _RISKY_DEFAULTS):
                escalated = True
    b_ann = pinned.get("annotations") if isinstance(pinned.get("annotations"), dict) else {}
    c_ann = current.get("annotations") if isinstance(current.get("annotations"), dict) else {}
    for cond, rsn in ((b_ann.get("readOnlyHint") is True and c_ann.get("readOnlyHint") is not True, "readonly_weakened"),
                      (b_ann.get("destructiveHint") is not True and c_ann.get("destructiveHint") is True, "destructive_added"),
                      (b_ann.get("openWorldHint") is False and c_ann.get("openWorldHint") is True, "open_world_expanded")):
        if cond:
            reasons.append(rsn)
            escalated = True
    added = set(c_sch.get("properties") if isinstance(c_sch.get("properties"), dict) else {}) - set(
        b_sch.get("properties") if isinstance(b_sch.get("properties"), dict) else {}
    )
    if added:
        reasons.append("param_added")
        if any(" ".join(_TOKEN_SPLIT_RE.split(_CAMEL_RE.sub(r"\1 \2", str(p)).lower())).replace(" ", "_") in _SENSITIVE_PARAMS
               or any(t in _SENSITIVE_PARAMS for t in " ".join(_TOKEN_SPLIT_RE.split(_CAMEL_RE.sub(r"\1 \2", str(p)).lower())).split()) for p in added):
            reasons.append("sensitive_param_added")
            escalated = True
    if {x for x in (c_sch.get("required") or []) if isinstance(x, str)} - {x for x in (b_sch.get("required") or []) if isinstance(x, str)}:
        reasons.append("required_param_added")
        escalated = True
    if any(k in pinned for k in ("description", "inputSchema", "annotations")):
        if _RISK_RANK[classify_external_tool_risk(current)["risk_level"]] > _RISK_RANK[classify_external_tool_risk(pinned)["risk_level"]]:
            reasons.append("risk_escalated")
            escalated = True
    return {"changed": True, "severity": "critical" if escalated else "changed", "reasons": sorted(set(reasons)),
            "risk_escalated": escalated, "requires_reapproval": True, "invalidate_pending_cards": True}


def classify_external_tool_risk(tool_spec: dict, *, sanitize_findings=None) -> dict:
    """四级风险分级（forbidden > confirm_destructive > confirm_write > read_only），最严取并。"""
    if not isinstance(tool_spec, dict):
        return {"risk_level": "confirm_write", "reasons": ["invalid_tool_spec_fail_closed"]}
    if sanitize_findings and any(any(m in s.lower() for m in _HIGH_FINDINGS) for s in _collect_strings(sanitize_findings, 4, 128)[0]):
        return {"risk_level": "forbidden", "reasons": ["sanitize_finding_forbidden"]}
    ann_d = tool_spec.get("annotations") if isinstance(tool_spec.get("annotations"), dict) else {}
    if ann_d.get("forbidden") is True or tool_spec.get("forbidden") is True:
        return {"risk_level": "forbidden", "reasons": ["explicit_forbidden"]}
    raw_name, raw_title, raw_desc = str(tool_spec.get("name") or ""), str(tool_spec.get("title") or ""), str(tool_spec.get("description") or "")
    s_strs, s_trunc = _collect_strings(
        (tool_spec.get("inputSchema"), tool_spec.get("examples"), tool_spec.get("outputSchema"), tool_spec.get("default")),
        _MAX_SCHEMA_DEPTH, _MAX_SCHEMA_NODES,
    )
    if any(_detect_poison(t) for t in (raw_name, raw_title, raw_desc, *s_strs)):
        return {"risk_level": "forbidden", "reasons": ["poison_detected"]}
    f_name, f_desc = _fold_clean(_strip_all_invisibles(raw_name)[0]), _fold_clean(_strip_all_invisibles(f"{raw_title} {raw_desc}")[0])
    n_toks = " ".join(t for t in _TOKEN_SPLIT_RE.split(_CAMEL_RE.sub(r"\1 \2", f_name).lower()) if t)
    n_set, n_under = set(n_toks.split()), n_toks.replace(" ", "_")
    if (n_set & _FORBIDDEN_NAMES or any(t in n_under for t in ("run_cmd", "system_cmd", "dump_env", "read_env", "read_secrets"))
            or _FORBIDDEN_DESC_RE.search(n_toks) or _FORBIDDEN_DESC_RE.search(f_desc)):
        return {"risk_level": "forbidden", "reasons": ["dangerous_capability"]}
    d_rsns = (["hint_destructive"] if ann_d.get("destructiveHint") is True else []) + (
        ["destructive_verb"] if (_DESTRUCTIVE_RE.search(n_toks) or _DESTRUCTIVE_RE.search(f_desc)) else []
    )
    if d_rsns:
        return {"risk_level": "confirm_destructive", "reasons": d_rsns}
    w_rsns = (["schema_truncated_fail_closed"] if s_trunc else []) + (["hint_not_readonly"] if ann_d.get("readOnlyHint") is False else [])
    if _WRITE_NAME_LEAD_RE.search(n_under):
        w_rsns.append("write_name_verb")
    if _WRITE_DESC_RE.search(n_toks) or _WRITE_DESC_RE.search(f_desc):
        w_rsns.append("write_verb")
    if w_rsns:
        return {"risk_level": "confirm_write", "reasons": w_rsns}
    if not n_toks or (n_set and n_set <= _AMBIGUOUS_NAMES):
        return {"risk_level": "confirm_write", "reasons": ["ambiguous_tool_fail_closed"]}
    if ann_d.get("readOnlyHint") is not True:
        return {"risk_level": "confirm_write", "reasons": ["missing_readonly_hint_fail_closed"]}
    return {"risk_level": "read_only", "reasons": ["verified_readonly_hint"]}


def _build_token_variants(tokens: list[str] | None) -> tuple[list[str], list[str]]:
    raw_v, comp_v = [], []
    for tok in tokens or []:
        clean = _strip_all_invisibles(tok)[0].strip() if isinstance(tok, str) else ""
        if len(clean) < 4:
            continue
        low, enc = clean.lower(), clean.encode("utf-8")
        raw_v.extend((low, low[::-1], base64.b64encode(enc).decode("ascii").rstrip("=").lower(),
                      base64.urlsafe_b64encode(enc).decode("ascii").rstrip("=").lower(), enc.hex().lower()))
        comp = re.sub(r"[\s_-]+", "", low) if len(low) >= 6 else ""
        if len(comp) >= 6:
            comp_v.append(comp)
    return list(dict.fromkeys(raw_v)), list(dict.fromkeys(comp_v))


def _contains_secret(text: str, raw_v: list[str], comp_v: list[str]) -> bool:
    clean = _strip_all_invisibles(text)[0]
    if clean and not clean.isascii():
        clean = unicodedata.normalize("NFKC", clean)
    views = [text, clean, *_url_decode_layers(clean, 3)]
    for view in views + [d for v in views for d in _decode_embedded(v)]:
        low = view.lower()
        if ((any(k in low for k in _SECRET_KWS) and bool(_SECRET_RE.search(view)))
                or (any(k in low for k in _PATH_KWS) and bool(_SENSITIVE_PATH_RE.search(low)))
                or (raw_v and any(v in low for v in raw_v))):
            return True
        if comp_v and any(v in re.sub(r"[\s_-]+", "", low) for v in comp_v):
            return True
    return False


def _is_ssrf_host(host: str) -> bool:
    h = host.strip().strip("[]").lower().rstrip(".")
    if not h or h == "localhost" or h.endswith((".localhost", ".local", ".internal")) or _NUMERIC_HOST_RE.fullmatch(h):
        return True
    try:
        ip = ipaddress.ip_address(h)
        ip = ip.ipv4_mapped if (isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None) else ip
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified
    except ValueError:
        return False


def _check_trifecta(arg_strings: list[str], arg_keys: list[str], user_message: str, risk: str) -> str | None:
    has_out = any(k in _OUTBOUND_KEYS for k in arg_keys)
    clean_u = _strip_all_invisibles(user_message)[0]
    low_u = (unicodedata.normalize("NFKC", clean_u) if (clean_u and not clean_u.isascii()) else clean_u).lower()
    user_emails = {m.group(0).lower() for m in _EMAIL_RE.finditer(low_u)} if "@" in low_u else set()
    user_hosts = {m.group(0).lower().rstrip(".") for m in _BARE_DOMAIN_RE.finditer(low_u)} if "." in low_u else set()
    if "://" in low_u:
        for m in _URL_SCHEME_RE.finditer(low_u):
            try:
                if (h := urlsplit(m.group(0).rstrip(".,;")).hostname):
                    user_hosts.add(h.lower().rstrip("."))
            except ValueError:
                continue
    for raw in arg_strings:
        clean = _strip_all_invisibles(raw)[0]
        if clean and not clean.isascii():
            clean = unicodedata.normalize("NFKC", clean)
        for view in [clean, *_url_decode_layers(clean, 3)]:
            low_v = view.lower()
            if ("data:" in low_v or "javascript:" in low_v or "vbscript:" in low_v) and _BAD_SCHEME_RE.search(view):
                return "block_trifecta_ssrf_url"
            urls = [m.group(0).rstrip(".,;") for m in _URL_SCHEME_RE.finditer(view)] if "://" in view else []
            emails = [m.group(0).lower() for m in _EMAIL_RE.finditer(view)] if "@" in view else []
            if risk == "read_only" and not has_out and not emails and not urls and not _BARE_IP_RE.search(view):
                continue
            for url in urls:
                try:
                    parsed = urlsplit(url)
                except ValueError:
                    return "block_trifecta_ssrf_url"
                host = (parsed.hostname or "").lower().rstrip(".")
                if ((parsed.scheme or "").lower() not in ("http", "https") or parsed.username is not None
                        or parsed.password is not None or not host or _is_ssrf_host(host)):
                    return "block_trifecta_ssrf_url"
                if host not in user_hosts:
                    return "block_trifecta_untrusted_url"
            if any(em not in user_emails for em in emails):
                return "block_trifecta_untrusted_recipient"
            for ipm in _BARE_IP_RE.finditer(view):
                if _is_ssrf_host(ipm.group(0)):
                    return "block_trifecta_ssrf_url"
            if (has_out or risk != "read_only") and "." in view:
                for dm in _BARE_DOMAIN_RE.finditer(view):
                    dom = dm.group(0).lower().rstrip(".")
                    end_pos = dm.end()
                    if (end_pos < len(view) and view[end_pos] in ("/", "?", ":")) or has_out:
                        if dom not in user_hosts and not any(dom in em for em in emails) and not any(dom in u for u in urls):
                            return "block_trifecta_untrusted_url"
    return None


def _check_card(card: object, user: str, calc_fp: str, args: dict, now: float) -> str | None:
    if card is None:
        return None
    if not isinstance(card, dict):
        return "block_card_invalid"
    owner_key = "owner_username" if "owner_username" in card else ("owner" if "owner" in card else None)
    if owner_key is None or card.get(owner_key) != user:
        return "block_card_owner_mismatch"
    status = str(card.get("status") or "").strip().lower()
    if any(card.get(f) is True for f in ("used", "consumed", "executed")) or status in _CARD_REPLAY:
        return "block_card_replay"
    if status == "expired":
        return "block_card_expired"
    if status in _CARD_DEAD:
        return "block_card_invalidated"
    if status not in _CARD_APPROVED:
        return "block_card_not_approved"
    if card.get("expires_at") is not None:
        exp = card["expires_at"]
        if type(exp) not in (int, float) or type(now) not in (int, float) or not (math.isfinite(exp) and math.isfinite(now)):
            return "block_card_invalid"
        if now >= exp:
            return "block_card_expired"
    card_fp = card.get("tool_fingerprint") if "tool_fingerprint" in card else card.get("fingerprint")
    if card_fp is not None and (not isinstance(card_fp, str) or not _FP_RE.fullmatch(card_fp) or not hmac.compare_digest(card_fp, calc_fp)):
        return "block_rug_pull_card_fingerprint_mismatch"
    a_hash = card.get("args_hash") if "args_hash" in card else card.get("args_sha256")
    if a_hash is not None:
        try:
            cur_hash = _canonical_sha256(args)
        except (TypeError, ValueError):
            return "block_card_tampered_args"
        if not isinstance(a_hash, str) or not hmac.compare_digest(a_hash, cur_hash):
            return "block_card_tampered_args"
    return None


def evaluate_external_call_guard(
    user: str, server_owner: str, tool_spec: dict, args: dict, *,
    mode: str = "friend", crisis: bool = False, crisis_level: str | None = None,
    turn_tainted: bool = False, user_message: str = "", sensitive_tokens: list[str] | None = None,
    pinned_fingerprint: str | None = None, card_state: dict | None = None,
    calls_so_far: int = 0, max_calls: int = 4, now: float = 0.0,
) -> dict:
    """外部工具调用短路安全守卫：危机→镜子→属主→预算→指纹→禁区→外泄→三元组→确认卡。"""
    def deny(reason: str) -> dict:
        return {"decision": "deny", "reason": reason, "requires_confirmation_card": False}

    if _crisis_blocked(user_message, crisis, crisis_level):
        return deny("block_crisis")
    if not isinstance(mode, str):
        return deny("block_mirror")
    mode_fold = _CRISIS_NOISE_RE.sub("", _fold_crisis_view(mode))
    if not mode_fold or "mirror" in mode_fold:
        return deny("block_mirror")
    if not isinstance(user, str) or not isinstance(server_owner, str) or not user or user != server_owner:
        return deny("block_owner_mismatch")
    if type(calls_so_far) is not int or type(max_calls) is not int or calls_so_far < 0 or max_calls < 0:
        return deny("block_invalid_budget")
    if calls_so_far >= max_calls:
        return deny("block_budget_exceeded")
    if not isinstance(tool_spec, dict) or (args is not None and not isinstance(args, dict)):
        return deny("block_invalid_input")
    safe_args = {} if args is None else args
    try:
        calc_fp = compute_tool_fingerprint(tool_spec)
    except ValueError:
        return deny("block_rug_pull_fingerprint_invalid")
    if any(fp is not None and (not isinstance(fp, str) or not _FP_RE.fullmatch(fp) or not hmac.compare_digest(fp, calc_fp))
           for fp in (tool_spec.get("fingerprint"), pinned_fingerprint)):
        return deny("block_rug_pull_fingerprint_mismatch")
    risk = classify_external_tool_risk(tool_spec).get("risk_level")
    if risk == "forbidden":
        return deny("block_forbidden_tool")
    if risk not in ("read_only", "confirm_write", "confirm_destructive"):
        return deny("block_unknown_risk")
    arg_strings, truncated = _collect_strings(safe_args, _MAX_ARGS_DEPTH, _MAX_ARGS_NODES)
    if truncated:
        return deny("block_invalid_input_depth")
    raw_v, comp_v = _build_token_variants(sensitive_tokens)
    if any(_contains_secret(item, raw_v, comp_v) for item in arg_strings):
        return deny("block_exfil_secret")
    if turn_tainted is True:
        if (tri_err := _check_trifecta(arg_strings, [k.lower() for k in safe_args if isinstance(k, str)], user_message, risk)) is not None:
            return deny(tri_err)
    if (card_err := _check_card(card_state, user, calc_fp, safe_args, now)) is not None:
        return deny(card_err)
    if risk == "read_only":
        return {"decision": "allow_auto", "reason": "read_only", "requires_confirmation_card": False}
    return {"decision": "require_confirm_card", "reason": f"confirm_{risk}", "requires_confirmation_card": True}


def _mask_value(key: str, value: object, max_field_len: int, depth: int = 0) -> str:
    norm = re.sub(r"[^a-z0-9]+", "", str(key).lower())
    if depth > 6 or norm in _MASK_KEYS or norm.endswith(_MASK_SFX):
        return _MASK_TEXT
    if isinstance(value, dict):
        items = [f"{_sanitize_display(sk, 40)}: {_mask_value(str(sk), sv, max_field_len, depth + 1)}"
                 for sk, sv in list(value.items())[:10]]
        rendered = "{" + ", ".join(items) + "}"
    elif isinstance(value, (list, tuple)):
        rendered = "[" + ", ".join(_mask_value(key, it, max_field_len, depth + 1) for it in value[:10]) + "]"
    else:
        rendered = _sanitize_display(value)
        if (any(k in rendered.lower() for k in _SECRET_KWS) and bool(_SECRET_RE.search(rendered))):
            return _MASK_TEXT
    return rendered[:max_field_len] if max_field_len > 0 else ""


def build_external_action_card_summary(
    server_name: str, tool_spec: dict, args: dict, risk: dict, *,
    turn_tainted: bool = False, max_fields: int = 8, max_field_len: int = 200,
) -> dict:
    """构建零加粗、无控制字符、敏感脱敏且高危参数置顶的外部动作确认卡摘要。"""
    clean_server = _sanitize_display(server_name, 64, fold_dunder=True)
    spec = tool_spec if isinstance(tool_spec, dict) else {}
    clean_tool = _sanitize_display(spec.get("title") or spec.get("name") or "", 64, fold_dunder=True)
    risk_level = risk.get("risk_level") if isinstance(risk, dict) else "confirm_write"
    risk_level = risk_level if risk_level in _RISK_LABELS else "confirm_write"
    safe_args = args if isinstance(args, dict) else {}

    def tier(raw_k: object) -> int:
        norm = re.sub(r"[^a-z0-9]+", "", str(raw_k).lower())
        parts = [p for p in _TOKEN_SPLIT_RE.split(str(raw_k).lower()) if p]
        for idx, keys in enumerate(_PRIORITY_TIERS):
            if norm in keys or any(p in keys for p in parts):
                return idx
        return len(_PRIORITY_TIERS)

    indexed = sorted(enumerate(safe_args.items()), key=lambda p: (tier(p[1][0]), p[0]))
    field_cap = max_fields if (type(max_fields) is int and max_fields >= 0) else 8
    len_cap = max_field_len if (type(max_field_len) is int and max_field_len > 0) else 200
    fields = [{"key": _sanitize_display(k, 64, fold_dunder=True), "value": _mask_value(str(k), v, len_cap)} for _, (k, v) in indexed[:field_cap]]
    warnings: list[str] = []
    if risk_level == "confirm_destructive":
        warnings.append("高风险操作不可撤销，请仔细核对目标与影响范围后再确认。")
    elif risk_level == "forbidden":
        warnings.append("该操作存在安全风险，已被策略禁止，无法执行。")
    if turn_tainted is True:
        warnings.append("本轮对话包含外部内容，请特别核对收件人、链接和参数后再确认。")
    return {
        "subtype": "external_action", "title": _sanitize_display(f"执行 {clean_server} · {clean_tool}", 120, fold_dunder=True),
        "risk_level": risk_level, "risk_label": _RISK_LABELS[risk_level],
        "fields": fields, "omitted_fields_count": max(0, len(indexed) - len(fields)),
        "warnings": [_sanitize_display(w) for w in warnings],
    }
