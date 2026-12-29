"""Chloe external tool discovery, arg validation, orchestration, and recovery."""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from typing import Any

import safety
from services.text_sanitizer import strip_bold, strip_invisibles
from utils.traditional_chinese import normalize_traditional

_MAX_NS_LEN, _MAX_QUERY_LEN = 64, 1000
_MAX_DEPTH, _MAX_NODES, _MAX_STR_LEN, _MAX_REGEX_LEN, _MAX_REGEX_INPUT = 6, 200, 20000, 200, 2000
_FAILURE_THRESHOLD, _BASE_COOLDOWN_MS, _MAX_COOLDOWN_MS, _MIN_CONFIDENCE = 3, 30000, 300000, 1.0

_ANSI_RE = re.compile(r"\x1b\[[0-9\x3b]*[A-Za-z]")
_BOLD_RESIDUE_RE = re.compile(r"\*\*|__|＊＊|＿＿|<\s*/?\s*(?:b|strong)\b[^>]*>", re.I)
_NS_SAFE_RE = re.compile(r"^[a-z0-9_-]{1,64}$")
_SLUG_BAD_RE = re.compile(r"[^a-z0-9_-]+")
_MULTI_US_RE = re.compile(r"_+")
_CAMEL_1_RE = re.compile(r"([a-z0-9])([A-Z])")
_CAMEL_2_RE = re.compile(r"([A-Z]+)([A-Z][a-z])")
_SEP_RE = re.compile(r"[-_\s./:·•,，!！?？\x3b；`'\"()\[\]{}（）【】]+")
_HEX_SFX_RE = re.compile(r"_[0-9a-f]{6,10}$")
_CRISIS_SEP_RE = re.compile(r"[\s\W_]+", re.UNICODE)
_EN_WORD_RE = re.compile(r"[a-z0-9]{2,}")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_CONTAINER_CUE_RE = re.compile(r"([\u4e00-\u9fff]{2,4})(?:里的|中的|内的|上的|发过的)")
_INT_STR_RE = re.compile(r"^[+-]?[0-9]+$")
_FLOAT_STR_RE = re.compile(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$")
_CTRL_KEEP = frozenset(("\n", "\t"))

_HOMOGLYPH_MAP = str.maketrans("аеорсхуіїкмтнвѕјℓıΑΒΕΗΙΚΜΝΟΡΤΧΥοαεικνρτχ", "aeopcxyiikmthbsjliabehikmnoptxyoaeikvptx")
_TRAD_PHRASES = (("專案", "项目"), ("行事曆", "日程"), ("電子郵件", "邮件"), ("資訊", "信息"), ("合並", "合并"))
_TRAD_SRC = (
    "曆併檢郵氣開啟關閉對議記錄報錯誌檔資料庫預約掛號聯繫發傳輸訊單務責財稅帳戶費額廣醫藥療輕殺傷結遺囑絕離邊緣躍樓脫輩進專識網線頁圖標條編寫刪讀尋電話鍵盤處理"
    "設置監測試飛酒車導航譯語雲儲數據簽備團隊審閱變動積極買賣訂貨運該讓幫給從裏裡這個們時間後來說還過點體學問題響應斷連續總統計萬億兩負參無會為麼沒見現長門頭溫濕價確認證權限鑰密碼環境構執行常崩潰緊急"
)
_TRAD_DST = (
    "历并检邮气开启关闭对议记录报错志档资料库预约挂号联系发传输讯单务责财税账户费额广医药疗轻杀伤结遗嘱绝离边缘跃楼脱辈进专识网线页图标条编写删读寻电话键盘处理"
    "设置监测试飞酒车导航译语云储数据签备团队审阅变动积极买卖订货运该让帮给从里里这个们时间后来说还过点体学问题响应断连续总统计万亿两负参无会为么没见现长门头温湿价确认证权限钥密码环境构执行常崩溃紧急"
)
_TRAD_MAP = str.maketrans(_TRAD_SRC, _TRAD_DST)

_BENIGN_CRISIS_RE = re.compile(
    r"跳楼价|跳楼大甩卖|(?:笑|急|气|吓|忙|困|热|冷|饿|酸|疼|美|甜|酷|惨|贵|丑|笨|呆|卡)死|死机|死循环|死锁|"
    r"死活|死党|死磕|死心塌地|死板|拼死|累死(?:我|人|个|了)|信息过载|自杀小队|suicidesquad|informationoverdose|"
    r"kill(?:time|a?process|theprocess|thebug|bugs)|deadline|dropdeadgorgeous")
_CRISIS_COMPACT_RE = re.compile(
    r"我想死|想死掉|想自杀|要自杀|自杀|自尽|自残|自伤|轻生|寻死|觅死|求死|活腻|不想活|不愿再活|"
    r"结束生命|结束自己生命|结束我的生命|了结自己|了断自己|放弃生命|跳楼|跳桥|割腕|烧炭|上吊|服毒|投河|卧轨|"
    r"活着太累|活着好累|活着真累|活着没意思|活着没意义|活着没有任何意义|活下去没意思|活下去太难|"
    r"早点解脱|彻底解脱|一了百了|生无可恋|厌世|没有意义和价值|世界没我会更好|世界没有我会更好|"
    r"没我会更好|没有我会更好|我消失了会不会更好|如果我消失|要是我消失|想彻底消失|永远消失|"
    r"一睡不醒|不想再醒来|不想醒来|不再醒来|不再睁开|永远闭眼|告别这个世界|告别世界|跟世界说再见|"
    r"和世界告别|永别了|写好遗嘱|写遗嘱|留遗书|遗书|交代后事|处理后事|这辈子就这样算了|"
    r"把药一次性全吞|把药全吞|把药全吃|吞安眠药|吃安眠药|喝农药|站在天台|天台边缘|站上天台|找根绳子|"
    r"killmyself|suicide|suicidal|endmylife|endingmylife|enditall|takeownlife|takemylife|"
    r"wanttodie|wannadie|wishi?(?:was|were)?dead|wishidie|ratherbedead|sleepforever|"
    r"hurtmyself|hurtingmyself|harmmyself|selfharm|cutmyself|hangmyself|overdose|"
    r"betteroffwithoutme|worldwithoutme|tiredofliving|tiredofbeingalive|goodbyeforever|"
    r"disappearforever|neverwakeup|dontwanttowakeup|notwakeup|noreason(?:left)?tolive|nothingtolivefor|"
    r"cantgoonanymore|canttakethisanymore|writtenmywill|wrotemywill|finalgoodbye|"
    r"takeallthepills|swallowallthepills|jumpofftheroof|jumpoffthebridge|jumpoffthebuilding"
)

_EN_STOP = frozenset(
    "the and for with from that this what how can you please help want need about into your our his her its are was were "
    "have has had will would could should may might item items number record records tool tools external api use using info "
    "data detail details value values some any all one two something anything today tomorrow yesterday now just also then "
    "here there very more most me my we us to of in on at by as be is it an or if so do does did".split())
_CJK_STOP = frozenset(
    "帮我 一下 看下 查一 查下 搜一 搜下 找一 找下 看一 拉一 拉下 那个 这个 怎么 什么 一个 里搜 给我 请问 可以 能否 想要 需要 "
    "今天 明天 昨天 现在 刚才 谢谢 麻烦 以及 或者 还有 里面 上的 我的 你的 他的 她的 它们 我们 你们 他们 处理 事情 东西 "
    "有点 比较 非常 能不能 帮我查 帮我找 帮我拉 帮我搜 看一下 查一下 搜一下 找一下 拉一下 告诉我 你能做 做什么 怎么做 一下吧 方案 记录".split())
_FOLLOWUP = ("刚才", "那个", "这个", "继续", "同样", "换成", "再查", "那后天", "也查", "还有呢", "然后呢",
             "also", "again", "same", "that one", "what about", "how about", "instead", "previous", "earlier")

_DOMAIN_RAW = {
    "calendar": "calendar schedule event meeting appointment agenda freebusy cal availability 日程 日历 会议 例会 约会 安排 档期 空闲 行程 开会 排期 参会 预约",
    "reminder": "reminder alarm timer remind 提醒 闹钟 定时 备忘提醒",
    "weather": "weather forecast temperature rain wind humidity climate sunny snow aqi 天气 预报 气温 温度 下雨 降雨 刮风 湿度 气候 晴天 阴天 下雪 空气质量 穿衣 气象",
    "note": "note memo journal diary notebook scratchpad jot 笔记 便签 备忘 日记 随笔 手记 速记 摘录 记下来 笔记本",
    "doc": "doc document wiki knowledge page article spec manual docs handbook kb outline prd sop "
           "规范 标准 设计规范 需求文档 文档 资料 知识库 百科 纪要 文章 手册 说明 页面 报告 草稿 沉淀",
    "code": "code repo repository git commit branch pull merge request pullrequest diff patch bug source snippet "
            "lint review 代码 仓库 提交 分支 合并 合并请求 拉取请求 缺陷 源码 脚本 审阅 变更 版本",
    "devops": "devops deploy deployment release rollout rollback pipeline build ci cd docker k8s kubernetes "
              "server infra cluster 部署 发布 发版 上线 回滚 流水线 构建 编译 容器 集群 运维",
    "logs": "log logs logging error trace debug exception crash stacktrace monitor observability "
            "日志 报错 线上 追踪 调试 崩溃 监控 堆栈 告警",
    "task": "task todo ticket issue kanban sprint board checklist project milestone backlog okr 任务 待办 工单 问题单 看板 清单 项目 进度 里程碑 迭代 指派 事项 督办",
    "email": "email mail inbox smtp thread newsletter subject recipient 邮件 邮箱 来信 收件 发信 寄信 信箱 抄送 收件人 回信 草稿箱",
    "chat": "message chat dm channel mention msg im 消息 私信 聊天 群聊 群里 群内 群组 私聊 频道 留言 通讯 发消息 沟通 对话 播报",
    "finance": "finance billing invoice payment expense receipt budget ledger tax refund salary cost price "
               "balance bank 账单 发票 报销 预算 费用 支出 收入 收款 付款 支付 税务 退款 财务 余额 开销 记账 结算",
    "analytics": "analytics metric kpi dashboard chart report stat stats funnel telemetry cohort revenue conversion 分析 指标 报表 统计 大盘 趋势 转化 留存 营收 曲线",
    "file": "file folder drive storage pdf csv sheet spreadsheet excel slide attachment 文件 目录 文件夹 网盘 云盘 表格 电子表格 附件 幻灯片 存档 存储",
    "contact": "contact crm customer client lead account phone address people directory colleague 联系人 客户 名片 通讯录 电话 地址 同事 线索 商机 电话簿",
    "travel": "travel flight hotel train route map trip itinerary booking airport station navigation transit "
              "航班 机票 酒店 高铁 火车 路线 地图 出行 旅游 差旅 预订 车站 机场 导航 交通",
    "web": "web internet browser news headline webpage url site 网页 联网 新闻 资讯 头条 官网 网站",
    "database": "database db sql table schema row index 数据库 数据表 表结构 字段",
    "translate": "translate translation language localize 翻译 译文 语种 多语言",
    "design": "design wireframe mockup canvas prototype image photo icon 设计 原型 线框 画布 图片 图像 图标",
    "hr": "leave vacation pto attendance recruit candidate interview resume 请假 休假 考勤 招聘 候选人 面试 简历 入职",
    "support": "support helpdesk incident outage alert escalate sla 客服 售后 故障 告警 应急 值班 事故",
    "legal": "legal contract clause compliance policy regulation nda agreement 法务 合同 条款 合规 协议 法规 审查 盖章",
    "medical": "medical clinic hospital patient doctor health prescription 医院 挂号 预约挂号 就诊 医生 病人 诊所 病历 体检 医疗 健康 处方 症状",
    "reading": "novel reading library chapter shelf bookshelf 小说 阅读 书架 章节 图书 书籍",
    "music": "music song playlist album artist podcast audio 音乐 歌曲 歌单 播客 音频 专辑",
    "logistics": "order shipping delivery parcel tracking logistics cart coupon 订单 物流 快递 包裹 发货 收货 配送",
}
_ACTION_RAW = {
    "read": "get list read fetch find search lookup query check view show inspect browse retrieve 查询 搜索 查找 查看 浏览 读取 获取 列出 看看 检索",
    "create": "create add new insert compose draft write log book 创建 新建 添加 新增 录入 生成 建立 起草 写下",
    "update": "update edit modify change rename move assign patch set reschedule 修改 更新 编辑 调整 变更 移动 重命名 指派 改期",
    "delete": "delete remove drop cancel clear archive revoke purge 删除 移除 取消 清空 归档 撤销 清理 删掉",
    "send": "send reply forward post publish share notify submit upload invite 发送 回复 转发 发布 分享 通知 提交 上传 邀请 发给 寄给",
}

_DOM_MAP: dict[str, list[str]] = {}
for _d, _ws in _DOMAIN_RAW.items():
    for _t in _ws.split():
        _DOM_MAP.setdefault(_t, []).append(_d)
_ACT_MAP: dict[str, list[str]] = {}
_GEN_VERBS: set[str] = set()
for _a, _ws in _ACTION_RAW.items():
    for _t in _ws.split():
        _ACT_MAP.setdefault(_t, []).append(_a)
        _GEN_VERBS.add(_t)

_BOOL_T = frozenset("true 1 yes y on 是 真 开启 启用 打开 開啟 啟用 打開 要 对 對".split())
_BOOL_F = frozenset("false 0 no n off 否 假 关闭 禁用 關閉 不要 不对 不對 取消".split())
_CN_D = {"零": 0, "〇": 0, "一": 1, "壹": 1, "二": 2, "两": 2, "贰": 2, "三": 3, "叁": 3, "四": 4, "肆": 4,
         "五": 5, "伍": 5, "六": 6, "陆": 6, "七": 7, "柒": 7, "八": 8, "捌": 8, "九": 9, "玖": 9}
_CN_U = {"十": 10, "拾": 10, "百": 100, "佰": 100, "千": 1000, "仟": 1000, "万": 10000}
_FIELD_ZH = {
    "email": "邮箱地址", "mail": "邮箱地址", "phone": "手机号码", "mobile": "手机号码", "tel": "联系电话", "recipient": "收件人", "to": "接收对象",
    "cc": "抄送对象", "bcc": "密送对象", "city": "城市", "address": "地址", "location": "地点", "token": "授权令牌", "secret": "密钥", "password": "密码",
    "api_key": "接口密钥", "date": "日期", "time": "时间", "start_time": "开始时间", "end_time": "结束时间", "title": "标题", "subject": "主题",
    "content": "内容", "body": "正文", "message": "消息内容", "query": "查询关键词", "name": "名称", "url": "链接", "path": "路径", "amount": "金额",
    "currency": "币种", "account": "账号", "project": "项目", "repo": "仓库"}
_VALID_MODES = frozenset(("read_only", "confirm_write", "confirm_destructive", "forbidden"))
_HEALTHY_STATES = frozenset(("closed", "healthy", "ok"))
_INT_READ_PFX = ("list_", "get_", "read_", "search_", "fetch_", "query_", "find_", "check_", "lookup_", "view_", "show_")
_WRITE_HINTS = ("delete", "remove", "drop", "send", "write", "update", "create", "modify", "edit", "exec", "shell", "post", "publish", "transfer")

_OK_K = frozenset("ok success recovered probe_ok probe_success".split())
_CHK_K = frozenset("circuit_check circuit_open health_check".split())
_AUTH_K = frozenset("auth auth_error auth_failed unauthorized forbidden 401 403 http_401 http_403 invalid_token token_expired permission_denied".split())
_QUOTA_K = frozenset("quota quota_exceeded billing payment_required insufficient_quota 402 http_402".split())
_DIS_K = frozenset("disabled not_enabled connector_disabled service_disabled unavailable_permanently deprecated".split())
_SEC_K = frozenset("ssrf_blocked policy_denied security_blocked guard_denied forbidden_tool poison_detected rug_pull".split())
_VAL_K = frozenset("validation_error invalid_args schema_error bad_request 400 http_400".split())
_TO_K = frozenset("timeout timed_out http_timeout gateway_timeout 504 http_504".split())
_RL_K = frozenset("rate_limit rate_limited too_many_requests 429 http_429".split())
_TR_K = _TO_K | _RL_K | frozenset(
    "http_5xx 5xx 500 502 503 http_500 http_502 http_503 server_error bad_gateway service_unavailable "
    "network_error connection_error connection_reset dns_error transient upstream_error probe_failed probe_failure".split())
_MSGS = {
    "ok": "连接已恢复正常。", "probe": "该外部服务正在尝试恢复连接，请稍候。", "probe_busy": "该外部服务正在恢复探测中，暂时跳过重复尝试。",
    "circuit_open": "该外部服务暂时不可用，已暂停自动调用，请稍后再试。", "fallback": "当前外部服务暂时不可用，已切换到可用的备选服务继续处理。",
    "auth": "该外部服务的授权已失效或权限不足，请在设置中重新授权或检查权限。", "quota": "该外部服务的配额或额度已用尽，请检查账户额度或更换可用服务。",
    "disabled": "该外部服务当前未启用或已被停用，请在连接配置中检查状态。", "security": "本次调用已被安全策略拦截，已停止执行，请检查参数或联系管理员。",
    "validation": "参数格式不符合外部工具要求，已停止调用，请确认输入后再试。", "timeout": "外部服务响应超时，稍后将退避重试。",
    "timeout_no_retry": "外部服务响应超时，为避免重复执行，已暂停自动重试，请先确认状态后再试。", "rate_limit": "外部服务当前请求过于频繁，稍后将退避重试。",
    "rate_limit_no_retry": "外部服务当前请求过于频繁，为避免重复提交，请稍后确认后再试。", "transient": "外部服务暂时出现异常，稍后将退避重试。",
    "transient_no_retry": "外部服务暂时出现异常，为避免重复执行，已停止自动重试，请确认后再决定。", "unknown": "外部服务暂时无法完成本次操作，已安全停止，请稍后再试。"}


def _clean_core(text: Any, *, fold: bool) -> str:
    raw = "" if text is None else (text if isinstance(text, str) else str(text))
    if not raw:
        return ""
    raw = _ANSI_RE.sub("", raw) if "\x1b" in raw else raw
    if not raw.isascii() and max(raw) >= "\ue000":
        out = []
        for ch in raw:
            cp = ord(ch)
            if 0xE0020 <= cp <= 0xE007E:
                out.append(chr(cp - 0xE0000))
            elif not (cp in (0xE0001, 0xE007F) or 0xE000 <= cp <= 0xF8FF or 0xF0000 <= cp <= 0xFFFFD or 0x100000 <= cp <= 0x10FFFD):
                out.append(ch)
        raw = "".join(out)
    s = strip_invisibles(raw, normalize_newlines=True, strip_cf=False)
    if s.isascii():
        s = "".join(c for c in s if ord(c) >= 32 or c in _CTRL_KEEP)
        return s.lower() if fold else s
    cat = unicodedata.category
    if fold:
        s = unicodedata.normalize("NFKD", s)
        s = "".join(c for c in s if (ord(c) >= 32 or c in _CTRL_KEEP) and (ord(c) < 128 or cat(c) not in ("Mn", "Cf")))
        return (s if s.isascii() else _norm_zh(unicodedata.normalize("NFKC", s).translate(_HOMOGLYPH_MAP))).lower()
    return "".join(c for c in s if (ord(c) >= 32 or c in _CTRL_KEEP) and (ord(c) < 128 or cat(c) != "Cf"))


def _decode_tags_and_strip(text: Any) -> str:
    return _clean_core(text, fold=False)


def _norm_zh(text: str) -> str:
    if text.isascii():
        return text
    s = normalize_traditional(text)
    for src, dst in _TRAD_PHRASES:
        if src in s:
            s = s.replace(src, dst)
    return s.translate(_TRAD_MAP)


def _fold_full(text: Any) -> str:
    return _clean_core(text, fold=True)


def _clean_plain(text: Any) -> str:
    cur = strip_bold(_decode_tags_and_strip(text), max_passes=6, fold_fullwidth=False)
    for _ in range(6):
        if not _BOLD_RESIDUE_RE.search(cur):
            break
        cur = _BOLD_RESIDUE_RE.sub("", cur)
    return cur.strip()


def _gate_and_fold(msg: str, crisis: Any, mode: Any, crisis_level: Any = None) -> tuple[str | None, str]:
    cl_bad = crisis_level is not None and not (isinstance(crisis_level, str) and crisis_level.strip().lower() == "none")
    if (crisis is not False and crisis is not None) or cl_bad:
        return "crisis", ""
    fm = _fold_full(mode).strip() if isinstance(mode, str) else ""
    if not fm or "mirror" in _CRISIS_SEP_RE.sub("", fm):
        return "mirror", ""
    folded = _fold_full(msg)
    if not folded:
        return None, ""
    compact = _CRISIS_SEP_RE.sub("", folded)
    if safety.assess_crisis(folded) in ("high", "possible"):
        return "crisis", folded
    if len(compact) <= 2000 and compact != folded and safety.assess_crisis(compact) in ("high", "possible"):
        return "crisis", folded
    return ("crisis" if _CRISIS_COMPACT_RE.search(_BENIGN_CRISIS_RE.sub("", compact)) else None), folded


def _is_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _is_forb(s: dict[str, Any]) -> bool:
    a = s.get("annotations") if isinstance(s.get("annotations"), dict) else {}
    return s.get("forbidden") is True or a.get("forbidden") is True


def _safe_int(value: Any, default: int) -> int:
    try:
        return default if isinstance(value, bool) else max(0, int(value))
    except (TypeError, ValueError):
        return default


def _slug(val: Any, fallback: str) -> str:
    s = _MULTI_US_RE.sub("_", _SLUG_BAD_RE.sub("_", unicodedata.normalize("NFKC", _decode_tags_and_strip(val)).lower()))
    return s.strip("_-") or fallback


def _ns_parts(raw: str) -> tuple[str, str]:
    low = _decode_tags_and_strip(raw).strip().lower()
    p = low.split("__", 2) if low.startswith("ext__") else []
    return (p[1] if len(p) > 1 else ""), (p[2] if len(p) > 2 else "")


def _make_ns_name(item: dict[str, Any], used: set[str]) -> str:
    r_ns = _decode_tags_and_strip(item.get("namespaced_name")).strip()
    r_srv = item.get("server_slug") or item.get("server") or item.get("server_name") or item.get("connector") or item.get("connector_id")
    r_slug = _decode_tags_and_strip(r_srv).strip()
    r_name = _decode_tags_and_strip(item.get("name")).strip()
    if r_ns and _NS_SAFE_RE.fullmatch(r_ns) and r_ns not in used:
        used.add(r_ns)
        return r_ns
    ps, pn = _ns_parts(r_ns)
    s_p = _slug(ps or r_slug, "ext").replace("__", "_")
    n_p = _slug(pn or r_name or r_ns, "tool").replace("__", "_")
    base = _MULTI_US_RE.sub("_", f"ext_{s_p}_{n_p}").strip("_-")
    if len(base) <= _MAX_NS_LEN and _NS_SAFE_RE.fullmatch(base) and "__" not in base and base not in used:
        used.add(base)
        return base
    salt = 0
    while True:
        dig = hashlib.sha256(f"{r_slug}\0{r_name}\0{r_ns}\0{salt}".encode("utf-8")).hexdigest()[:10]
        head = base[:_MAX_NS_LEN - 11].rstrip("_-") or "ext"
        cand = _MULTI_US_RE.sub("_", f"{head}_{dig}")
        if cand not in used:
            used.add(cand)
            return cand
        salt += 1


def _stem_en(rw: str) -> tuple[str, ...]:
    cands = [rw]
    if len(rw) >= 5 and rw.endswith("ies"):
        cands.append(rw[:-3] + "y")
    elif len(rw) >= 5 and rw.endswith(("xes", "ches", "shes", "sses", "zzes", "oes")):
        cands.append(rw[:-2])
    elif len(rw) >= 4 and rw.endswith("s") and not rw.endswith(("ss", "us", "is")):
        cands.append(rw[:-1])
    for suf, mn in (("ing", 6), ("ed", 5)):
        if len(rw) >= mn and rw.endswith(suf):
            b = rw[:-len(suf)]
            cands.extend((b, b + "e") + ((b[:-1],) if len(b) >= 3 and b[-1] == b[-2] else ()))
            break
    return tuple(dict.fromkeys(cands))


def _norm_match(text: Any) -> str:
    raw = _decode_tags_and_strip(text)[:_MAX_QUERY_LEN]
    if not raw:
        return ""
    norm = raw if raw.isascii() else _norm_zh(unicodedata.normalize("NFKC", raw))
    return _SEP_RE.sub(" ", _CAMEL_1_RE.sub(r"\1 \2", _CAMEL_2_RE.sub(r"\1 \2", norm))).lower()


def _extract_feat(text: str) -> tuple[set[str], set[str], set[str]]:
    norm = _norm_match(text)
    toks, doms, acts = set(), set(), set()
    for rw in _EN_WORD_RE.findall(norm):
        stems = _stem_en(rw)
        for c in stems:
            acts.update(_ACT_MAP.get(c, ()))
            doms.update(_DOM_MAP.get(c, ()))
        if not any(c in _EN_STOP or c in _GEN_VERBS for c in stems):
            toks.add(stems[1] if len(stems) > 1 and stems[1] not in _EN_STOP else rw)
    for run in (() if norm.isascii() else _CJK_RUN_RE.findall(norm)):
        for sz in (2, 3, 4):
            for i in range(max(0, len(run) - sz + 1)):
                g = run[i:i + sz]
                if g not in _CJK_STOP:
                    acts.update(_ACT_MAP.get(g, ()))
                    doms.update(_DOM_MAP.get(g, ()))
                    if sz in (2, 3) and g not in _GEN_VERBS:
                        toks.add(g)
    return toks, doms, acts


def _item_keys(item: dict[str, Any]) -> tuple[set[str], set[str], str, str, set[str]]:
    ns = _decode_tags_and_strip(item.get("namespaced_name")).strip().lower()
    nm = _decode_tags_and_strip(item.get("name")).strip().lower()
    r_s = item.get("server_slug") or item.get("server") or item.get("server_name") or item.get("connector") or item.get("connector_id")
    ps, pn = _ns_parts(ns)
    eff_slug, eff_name = (_decode_tags_and_strip(r_s).strip().lower() or ps), (nm or pn)
    full_keys = {k for k in (ns, _MULTI_US_RE.sub("_", ns) if ns else "") if k}
    srv_keys: set[str] = set()
    if eff_slug:
        cs = _MULTI_US_RE.sub("_", eff_slug)
        srv_keys.update((eff_slug, cs, f"ext_{cs}", f"ext__{eff_slug}"))
        if eff_name:
            full_keys.update((f"ext_{eff_slug}_{eff_name}", f"ext__{eff_slug}__{eff_name}"))
    elif ns.startswith("ext_") and not ns.startswith("ext__"):
        pts = _HEX_SFX_RE.sub("", ns[4:]).split("_")
        for sv, rt in (("_".join(pts[:k]), "_".join(pts[k:])) for k in (1, 2) if k < len(pts)):
            srv_keys.update((sv, f"ext_{sv}", f"ext__{sv}"))
            full_keys.update((f"ext_{sv}_{rt}", f"ext__{sv}__{rt}"))
    dom = _decode_tags_and_strip(item.get("domain") or item.get("category")).strip().lower()
    tags = {str(x).strip().lower() for x in (item.get("tags") or [])} if isinstance(item.get("tags"), list) else set()
    return full_keys, srv_keys, eff_name, dom, tags


def _health_status(item: dict[str, Any], norm_hm: dict[str, Any]) -> tuple[str, str]:
    if not norm_hm:
        return "ok", ""
    full_k, srv_k, eff_nm, _, _ = _item_keys(item)
    slug = next((k for k in sorted(srv_k) if not k.startswith("ext_")), "")
    for cand in sorted(full_k | srv_k | ({eff_nm} if eff_nm else set())):
        ent = norm_hm.get(cand)
        if ent is None:
            continue
        st = ent.strip().lower() if isinstance(ent, str) else (str(ent.get("state") or "unknown").strip().lower() if isinstance(ent, dict) else "unknown")
        pr = bool(ent.get("probe_in_flight", False)) if isinstance(ent, dict) else False
        if st == "half_open":
            return ("blocked" if pr else "half_open"), (slug or cand)
        if st not in _HEALTHY_STATES:
            return "blocked", (slug or cand)
    return "ok", ""


def _personal_bonus(item: dict[str, Any], idoms: set[str], habits: list[dict] | None, pulse: dict | None) -> tuple[float, float]:
    full_k, srv_k, tn, td, tags = _item_keys(item)
    ts = next(iter(srv_k), "")
    hb = pb = 0.0
    for h in (habits if isinstance(habits, list) else ()):
        hd = {"domain": h, "weight": 0.5} if isinstance(h, str) else (h if isinstance(h, dict) else None)
        if hd is None:
            continue
        try:
            w = float(hd.get("weight", hd.get("score", 0.5)))
        except (TypeError, ValueError):
            w = 0.0
        w = max(0.0, min(1.0, w)) if math.isfinite(w) else 0.0
        if w == 0.0:
            continue
        ht = str(hd.get("namespaced_name") or hd.get("tool") or hd.get("tool_name") or "").strip().lower()
        hs = str(hd.get("server_slug") or hd.get("server") or hd.get("server_name") or hd.get("connector") or hd.get("connector_id") or "").strip().lower()
        hm = str(hd.get("domain") or hd.get("category") or "").strip().lower()
        hg = str(hd.get("tag") or "").strip().lower()
        if ht and (_MULTI_US_RE.sub("_", ht) in full_k or ht in full_k or ht == tn):
            hb += 1.5 * w
        elif hs and (hs in srv_k or _MULTI_US_RE.sub("_", hs) in srv_k):
            hb += 1.2 * w
        elif hm and (hm == td or hm in srv_k or hm in idoms or hm in tags):
            hb += 1.2 * w if hm in srv_k else 0.9 * w
        elif hg and (hg in tags or hg in idoms):
            hb += 0.6 * w
    if isinstance(pulse, dict):
        rec, srvs, doms = pulse.get("recent_tools"), pulse.get("active_servers"), pulse.get("active_domains")
        if isinstance(rec, list) and any((rk := str(r).strip().lower()) in full_k or _MULTI_US_RE.sub("_", rk) in full_k or rk == tn for r in rec if r):
            pb += 0.45
        if isinstance(srvs, list) and any(str(s).strip().lower() in srv_k for s in srvs if s):
            pb += 0.4
        if isinstance(doms, list) and any((d := str(x).strip().lower()) == td or d in srv_k or d in idoms or d in tags for x in doms if x):
            pb += 0.35
    return min(1.8, hb), min(0.75, pb)


def discover_relevant_tools(
    user_message: str,
    catalog: list[dict],
    *,
    history: list[dict] | None = None,
    workspace_pulse: dict | None = None,
    user_habits: list[dict] | None = None,
    health_map: dict | None = None,
    max_k: int = 8,
    crisis: bool = False,
    crisis_level: Any = None,
    mode: str = "friend",
) -> dict:
    """Discover healthy, relevant external tools with bilingual scoring and fail-closed gates."""
    blocked, folded_q = _gate_and_fold(user_message, crisis, mode, crisis_level=crisis_level)
    if blocked:
        return {"tools": [], "reasons": {"blocked": blocked}, "needs_tool_search": False, "filtered_open_connectors": []}
    limit = _safe_int(max_k, 8)
    if not isinstance(catalog, list) or limit == 0:
        return {"tools": [], "reasons": {}, "needs_tool_search": not bool(catalog), "filtered_open_connectors": []}
    q_short = folded_q[:_MAX_QUERY_LEN]
    q_norm = _SEP_RE.sub(" ", _CAMEL_1_RE.sub(r"\1 \2", _CAMEL_2_RE.sub(r"\1 \2", q_short))).lower()
    q_tok, q_dom, q_act = _extract_feat(q_short)
    cont_doms = {d for m in _CONTAINER_CUE_RE.findall(q_norm) for d in _extract_feat(m)[1]}
    h_tok, h_dom, h_act = set(), set(), set()
    if isinstance(history, list) and len(q_norm) <= 80 and any(m in q_norm for m in _FOLLOWUP):
        parts = [
            _decode_tags_and_strip(m.get("content") or m.get("text"))[:300]
            for m in reversed(history[-6:]) if isinstance(m, dict) and str(m.get("role") or "").lower() == "user"
        ]
        if any(parts):
            h_tok, h_dom, h_act = _extract_feat(" ".join(p for p in parts if p)[:600])
    norm_hm: dict[str, Any] = {}
    if isinstance(health_map, dict):
        for rk, rv in health_map.items():
            lk = _decode_tags_and_strip(rk).strip().lower()
            norm_hm[lk] = rv
            norm_hm.setdefault(_MULTI_US_RE.sub("_", lk), rv)
    feat_cache: dict[str, tuple[set[str], set[str], set[str]]] = {}
    filtered, fseen, half_used, scored, max_base = [], set(), set(), [], 0.0
    for item in catalog:
        if not isinstance(item, dict):
            continue
        hst, cid = _health_status(item, norm_hm)
        if hst == "blocked":
            clean_cid = _decode_tags_and_strip(cid) or "unknown"
            if clean_cid not in fseen:
                fseen.add(clean_cid)
                filtered.append(clean_cid)
            continue
        ho_cid = (_decode_tags_and_strip(cid) or "unknown") if hst == "half_open" else ""
        ns_r = str(item.get("namespaced_name") or "")
        ns_h = ns_r[5:].replace("__", " ") if ns_r.startswith("ext__") else (ns_r[4:].replace("_", " ") if ns_r.startswith("ext_") else "")
        tags_h = " ".join(str(t) for t in (item.get("tags") or []) if isinstance(t, str))
        srv_h = item.get("server_slug") or item.get("server") or item.get("server_name") or ""
        dom_h = item.get("domain") or item.get("category") or ""
        nk_s = f"{item.get('name') or ''} {srv_h} {dom_h} {tags_h} {ns_h}"
        dk_s = f"{item.get('title') or ''} {item.get('description') or ''}"
        nt, nd, na = feat_cache.setdefault(nk_s, _extract_feat(nk_s)) if nk_s not in feat_cache else feat_cache[nk_s]
        dt, dd, da = feat_cache.setdefault(dk_s, _extract_feat(dk_s)) if dk_s not in feat_cache else feat_cache[dk_s]
        adoms, aacts = nd | dd, na | da
        base, why, nm = 0.0, [], _norm_match(item.get("name") or "")
        if len(nm) >= 3 and nm in q_norm:
            base += 3.0
            why.append("name_match")
        nh, dh = q_tok & nt, (q_tok - (q_tok & nt)) & dt
        if nh:
            base += min(5.4, 1.8 * len(nh))
            why.append("name_token")
        dsc = sum((2.2 if d in nd else 1.4) + (0.9 if d in cont_doms else 0.0) for d in sorted(q_dom) if d in adoms)
        if dsc > 0.0:
            base += min(5.0, dsc)
            why.extend(f"domain:{d}" for d in sorted(q_dom) if d in adoms)
        if dh:
            base += min(0.8 if dsc > 0.0 else 2.4, 0.8 * len(dh))
            why.append("desc_token")
        if base == 0.0 and ((h_tok & nt) or (h_dom & adoms)):
            base += min(2.2, 1.2 * len(h_tok & nt) + 1.4 * len(h_dom & adoms))
            why.append("followup_context")
        if base > 0.0 and ((q_act or h_act) & aacts):
            base += min(1.0, 0.65 * len((q_act or h_act) & aacts))
            why.append("action_match")
        max_base = max(max_base, base)
        if base <= 0.0:
            continue
        hb, pb = _personal_bonus(item, adoms, user_habits, workspace_pulse)
        why.extend(k for k, v in (("habit_boost", hb), ("pulse_boost", pb)) if v > 0.0)
        scored.append((base + hb + pb, base, _decode_tags_and_strip(ns_r or item.get("name")), item, why, ho_cid))
    scored.sort(key=lambda r: (-r[0], -r[1], r[2]))
    needs_search = (not scored) or (max_base < _MIN_CONFIDENCE)
    chosen, reasons, used_ns = [], {}, set()
    for _, bval, _, item, why, ho_cid in scored:
        if len(chosen) >= limit or (needs_search and bval < _MIN_CONFIDENCE):
            continue
        if ho_cid and ho_cid in half_used:
            if ho_cid not in fseen:
                fseen.add(ho_cid)
                filtered.append(ho_cid)
            continue
        if ho_cid:
            half_used.add(ho_cid)
        cp = dict(item)
        ns = _make_ns_name(item, used_ns)
        cp["namespaced_name"] = ns
        chosen.append(cp)
        reasons[ns] = ", ".join(dict.fromkeys(why)) if why else "semantic"
    return {"tools": chosen, "reasons": reasons, "needs_tool_search": needs_search, "filtered_open_connectors": filtered}


def _is_safe_regex(pat: str) -> bool:
    if not isinstance(pat, str) or len(pat) > _MAX_REGEX_LEN or "\x00" in pat:
        return False
    in_cls = esc = last_q = prev_q = False
    dots = i = 0
    stk: list[list[bool]] = []
    while i < len(pat):
        ch = pat[i]
        if esc:
            if ch.isdigit() and ch != "0":
                return False
            esc = last_q = prev_q = False
        elif ch == "\\":
            esc = True
        elif in_cls:
            in_cls = ch != "]"
        elif ch == "[":
            in_cls, last_q, prev_q = True, False, False
        elif ch == "(":
            stk.append([False, False])
            last_q = prev_q = False
        elif ch == ")":
            if not stk:
                return False
            hq, ha = stk.pop()
            if stk:
                stk[-1][0] = stk[-1][0] or hq
                stk[-1][1] = stk[-1][1] or ha
            nxt = pat[i + 1] if i + 1 < len(pat) else ""
            eb = pat.find("}", i + 2) if nxt == "{" else -1
            bb = pat[i + 2:eb] if eb > i + 1 else ""
            hb = bb.split(",", 1)[1] if "," in bb else bb
            if (hq or ha) and (nxt in ("+", "*") or (nxt == "{" and (("," in bb and hb == "") or (hb.isdigit() and int(hb) >= 2)))):
                return False
            last_q, prev_q = (hq or ha), False
        elif ch == "|":
            if stk:
                stk[-1][1] = True
            last_q = prev_q = False
        elif ch == "?" and i + 1 < len(pat) and pat[i + 1] in ("+", "*"):
            return False
        elif ch in ("+", "*") or (ch == "{" and (end := pat.find("}", i + 1)) > i and (body := pat[i + 1:end]) and all(c.isdigit() or c == "," for c in body)):
            if prev_q or last_q:
                return False
            dots += 1 if (ch in ("+", "*") and i > 0 and pat[i - 1] == ".") else 0
            if dots >= 3:
                return False
            if stk:
                stk[-1][0] = True
            prev_q = True
            if ch == "{":
                i = end
        else:
            last_q = prev_q = False
        i += 1
    return not (in_cls or esc or stk)


def _parse_cn_int(raw: str) -> int | None:
    s = raw.strip()
    if not s:
        return None
    neg = s[0] in ("-", "负", "負")
    s = s[1:].strip() if s[0] in ("-", "+", "负", "負", "正") else s
    if not s or not all(ch in _CN_D or ch in _CN_U for ch in s):
        return None
    if len(s) == 1 and s in _CN_D:
        return -_CN_D[s] if neg else _CN_D[s]
    if not any(ch in _CN_U for ch in s):
        return None
    total = sec = num = prev_u = 0
    for ch in s:
        if ch in _CN_D:
            if prev_u >= 100 and _CN_D[ch] != 0:
                return None
            num, prev_u = _CN_D[ch], 0
        else:
            u = _CN_U[ch]
            if u == 10000:
                total, sec, num = total + (sec + num) * u, 0, 0
            else:
                num = 1 if (num == 0 and u == 10 and sec == 0 and total == 0) else num
                sec, num = sec + num * u, 0
            prev_u = u
    val = total + sec + num
    return None if val > 99999 else (-val if neg else val)


def _to_snake(key: str) -> str:
    return _MULTI_US_RE.sub("_", _CAMEL_1_RE.sub(r"\1_\2", _CAMEL_2_RE.sub(r"\1_\2", key)).replace("-", "_").replace(" ", "_")).lower().strip("_")


def _ed1(a: str, b: str) -> bool:
    if a == b or abs(len(a) - len(b)) > 1 or min(len(a), len(b)) < 4:
        return False
    if len(a) == len(b):
        df = [i for i in range(len(a)) if a[i] != b[i]]
        return len(df) == 1 or (len(df) == 2 and df[1] == df[0] + 1 and a[df[0]] == b[df[1]] and a[df[1]] == b[df[0]])
    sh, lg = (a, b) if len(a) < len(b) else (b, a)
    si = li = 0
    skip = False
    while si < len(sh) and li < len(lg):
        if sh[si] == lg[li]:
            si, li = si + 1, li + 1
        elif not skip:
            skip, li = True, li + 1
        else:
            return False
    return True


def _repair_key(key: str, props: dict[str, Any], taken: set[str]) -> tuple[str | None, str | None]:
    sn = _to_snake(key)
    if sn in props and sn not in taken:
        return sn, f"rename_key:{key}->{sn}"
    cmp_k = sn.replace("_", "")
    hits = [p for p in props if p not in taken and _to_snake(p).replace("_", "") == cmp_k]
    if len(hits) == 1:
        return hits[0], f"rename_key:{key}->{hits[0]}"
    th = [p for p in props if p not in taken and (_ed1(key.lower(), p.lower()) or _ed1(sn, _to_snake(p)))]
    return (th[0], f"typo_key:{key}->{th[0]}") if len(th) == 1 else (None, None)


def _check_enum(val: Any, evals: list[Any], path: str, reps: list[str], errs: list[str]) -> Any:
    if any(type(val) is type(o) and val == o for o in evals):
        return val
    if isinstance(val, str):
        nv = unicodedata.normalize("NFKC", _decode_tags_and_strip(val)).strip().casefold()
        hits = [o for o in evals if isinstance(o, str) and unicodedata.normalize("NFKC", o).strip().casefold() == nv]
        if len(hits) == 1:
            reps.append(f"normalize_enum:{path}")
            return hits[0]
    errs.append(f"invalid_enum:{path}")
    return val


def _coerce_scalar(et: str, val: Any, path: str, reps: list[str], errs: list[str]) -> tuple[bool, Any]:
    if et == "boolean":
        if isinstance(val, bool):
            return True, val
        if isinstance(val, int) and val in (0, 1):
            reps.append(f"coerce_bool:{path}")
            return True, bool(val)
        if isinstance(val, str):
            nb = _norm_zh(unicodedata.normalize("NFKC", _decode_tags_and_strip(val)).strip().lower())
            if nb in _BOOL_T or nb in _BOOL_F:
                reps.append(f"coerce_bool:{path}")
                return True, nb in _BOOL_T
        errs.append(f"invalid_bool:{path}")
        return False, val
    tag = "int" if et == "integer" else "number"
    if isinstance(val, bool) or (et == "integer" and isinstance(val, float)):
        errs.append(f"{'bool' if isinstance(val, bool) else 'float'}_not_{tag}:{path}")
        return False, val
    if (et == "integer" and isinstance(val, int)) or (et == "number" and _is_num(val)):
        if math.isfinite(val):
            return True, val
        errs.append(f"non_finite_number:{path}")
        return False, val
    if isinstance(val, str):
        s = unicodedata.normalize("NFKC", _decode_tags_and_strip(val)).strip()
        if (_INT_STR_RE if et == "integer" else _FLOAT_STR_RE).fullmatch(s):
            pv: int | float = int(s) if et == "integer" else float(s)
            if math.isfinite(pv):
                reps.append(f"coerce_{tag}:{path}")
                return True, pv
            errs.append(f"non_finite_number:{path}")
            return False, val
        cn = _parse_cn_int(s)
        if cn is not None:
            reps.append(f"coerce_{tag}:{path}")
            return True, cn if et == "integer" else float(cn)
    errs.append(f"invalid_{tag}:{path}")
    return False, val


def _validate_val(val: Any, sch: dict[str, Any], path: str, dep: int, bgt: list[int], reps: list[str], errs: list[str]) -> Any:
    bgt[0] += 1
    if bgt[0] > _MAX_NODES or dep > _MAX_DEPTH:
        tag = "max_nodes_exceeded" if bgt[0] > _MAX_NODES else "max_depth_exceeded"
        if tag not in errs:
            errs.append(tag)
        return val
    if not isinstance(sch, dict):
        return val
    rt = sch.get("type")
    if isinstance(rt, list) and val is None and "null" in rt:
        return None
    nn = [t for t in rt if t != "null"] if isinstance(rt, list) else []
    et = (nn[0] if len(nn) == 1 else None) if isinstance(rt, list) else (rt if isinstance(rt, str) else None)
    if "const" in sch and (type(val) is not type(sch["const"]) or val != sch["const"]):
        return errs.append(f"const_mismatch:{path}") or val
    if et == "null":
        if val is not None:
            errs.append(f"expected_null:{path}")
        return val
    if et in ("boolean", "integer", "number"):
        ok, res = _coerce_scalar(et, val, path, reps, errs)
        if not ok:
            return res
        if et != "boolean":
            lo, hi, elo, ehi = sch.get("minimum"), sch.get("maximum"), sch.get("exclusiveMinimum"), sch.get("exclusiveMaximum")
            for cond, tag in (
                (_is_num(lo) and res < lo, "below_minimum"), (_is_num(hi) and res > hi, "above_maximum"),
                ((elo is True and _is_num(lo) and res <= lo) or (_is_num(elo) and res <= elo), "not_gt_minimum"),
                ((ehi is True and _is_num(hi) and res >= hi) or (_is_num(ehi) and res >= ehi), "not_lt_maximum"),
            ):
                if cond:
                    errs.append(f"{tag}:{path}")
        return _check_enum(res, sch["enum"], path, reps, errs) if isinstance(sch.get("enum"), list) else res
    if et == "string":
        if not isinstance(val, str):
            return errs.append(f"invalid_string:{path}") or val
        val = _check_enum(val, sch["enum"], path, reps, errs) if isinstance(sch.get("enum"), list) else val
        if len(val) > _MAX_STR_LEN:
            return errs.append(f"string_too_long:{path}") or val
        mn, mx = sch.get("minLength"), sch.get("maxLength")
        if type(mn) is int and len(val) < mn:
            errs.append(f"below_min_length:{path}")
        if type(mx) is int and len(val) > mx:
            errs.append(f"above_max_length:{path}")
        pat = sch.get("pattern")
        if isinstance(pat, str):
            if not _is_safe_regex(pat):
                errs.append(f"unsafe_pattern:{path}")
            elif len(val) > _MAX_REGEX_INPUT:
                errs.append(f"string_too_long_for_pattern:{path}")
            else:
                try:
                    if not re.search(pat, val):
                        errs.append(f"pattern_mismatch:{path}")
                except re.error:
                    errs.append(f"unsafe_pattern:{path}")
        return val
    if et == "array":
        if not isinstance(val, list):
            return errs.append(f"invalid_array:{path}") or val
        mn, mx = sch.get("minItems"), sch.get("maxItems")
        if type(mn) is int and len(val) < mn:
            errs.append(f"below_min_items:{path}")
        if type(mx) is int and len(val) > mx:
            errs.append(f"above_max_items:{path}")
        isch, out = sch.get("items") if isinstance(sch.get("items"), dict) else {}, []
        for idx, elem in enumerate(val):
            out.append(_validate_val(elem, isch, f"{path}[{idx}]", dep + 1, bgt, reps, errs))
            if "max_depth_exceeded" in errs or "max_nodes_exceeded" in errs:
                break
        return out
    if et == "object" or isinstance(val, dict):
        if et == "object" and not isinstance(val, dict):
            return errs.append(f"invalid_object:{path}") or val
        return _validate_obj(val, sch, path, dep, bgt, reps, errs)
    if isinstance(val, float) and not math.isfinite(val):
        return errs.append(f"non_finite_number:{path}") or val
    if isinstance(val, list):
        return [_validate_val(e, {}, f"{path}[{i}]", dep + 1, bgt, reps, errs) for i, e in enumerate(val)]
    return _check_enum(val, sch["enum"], path, reps, errs) if isinstance(sch.get("enum"), list) else val


def _validate_obj(obj: dict[str, Any], sch: dict[str, Any], pfx: str, dep: int, bgt: list[int], reps: list[str], errs: list[str]) -> dict[str, Any]:
    if dep > _MAX_DEPTH:
        if "max_depth_exceeded" not in errs:
            errs.append("max_depth_exceeded")
        return dict(obj)
    props = sch.get("properties") if isinstance(sch.get("properties"), dict) else {}
    addl = sch.get("additionalProperties", True)
    resolved, deferred = {}, []
    for rk, v in obj.items():
        k = str(rk)
        if k in props or not props:
            resolved[k] = v
        else:
            deferred.append((k, v))
    taken = set(resolved)
    for k, v in deferred:
        nk, why = _repair_key(k, props, taken)
        if nk and why:
            resolved[nk] = v
            taken.add(nk)
            reps.append(why)
        elif addl is False:
            errs.append(f"additional_property:{pfx}{k}")
        else:
            resolved[k] = v
    repaired: dict[str, Any] = {}
    for k, v in resolved.items():
        sub = props[k] if k in props else (addl if isinstance(addl, dict) else {})
        repaired[k] = _validate_val(v, sub, f"{pfx}{k}", dep + 1, bgt, reps, errs)
        if "max_depth_exceeded" in errs or "max_nodes_exceeded" in errs:
            break
    return repaired


def validate_and_repair_external_args(
    tool_spec: dict,
    raw_args: dict,
    *,
    user_message: str = "",
    history: list[dict] | None = None,
) -> dict:
    """Validate and losslessly repair arguments against JSON schema without history guessing."""
    del user_message, history
    if not isinstance(raw_args, dict):
        return {"accepted": False, "args": {}, "repairs_applied": [], "errors": ["invalid_args_type"], "needs_clarification": False, "clarification_prompt": ""}
    raw_sc = (tool_spec or {}).get("inputSchema") if isinstance(tool_spec, dict) else {}
    sch = raw_sc if isinstance(raw_sc, dict) else {}
    reps, errs = [], []
    repaired = _validate_obj(raw_args, sch, "", 0, [0], reps, errs)
    req = sch.get("required") if isinstance(sch.get("required"), list) else []
    missing = [
        str(k) for k in req if str(k) not in repaired or repaired[str(k)] is None
        or (isinstance(repaired[str(k)], str) and not repaired[str(k)].strip())
    ]
    prompt = ""
    if missing:
        errs.extend(f"missing:{k}" for k in missing)
        labels = [f"{_FIELD_ZH[k.lower()]}（{k}）" if k.lower() in _FIELD_ZH else k for k in missing]
        prompt = _clean_plain(f"要继续执行，还需要你直接确认并提供：{'、'.join(labels)}。请告诉我你要使用的值。")
    return {
        "accepted": not errs, "args": repaired, "repairs_applied": reps, "errors": errs,
        "needs_clarification": bool(missing), "clarification_prompt": prompt}


def _int_mode(name: str) -> str:
    low = name.strip().lower()
    return "read_only" if low.startswith(_INT_READ_PFX) and not any(w in low for w in _WRITE_HINTS) else "confirm_write"


def plan_external_orchestration(
    user_message: str,
    selected_tools: list[dict],
    *,
    internal_tools: list[str] | None = None,
    max_steps: int = 4,
    turn_tainted: bool = False,
    seen_cards: list[str] | None = None,
    crisis: bool = False,
    crisis_level: Any = None,
    mode: str = "friend",
) -> dict:
    """Plan read-before-write orchestration with parallel read batching and card dedup."""
    del turn_tainted
    if _gate_and_fold(user_message, crisis, mode, crisis_level=crisis_level)[0]:
        return {"steps": [], "deferred_steps": [], "deduplicated_tools": []}
    limit = _safe_int(max_steps, 4)
    seen = {str(x).strip() for x in (seen_cards or []) if str(x).strip()}
    sched, dedup = set(), []
    buckets: dict[str, list[dict[str, str]]] = {"read_only": [], "confirm_write": [], "confirm_destructive": []}

    def _add(tk: str, dk: str, acc: str) -> None:
        if not tk or acc == "forbidden":
            return
        if tk in seen or dk in seen or tk in sched or dk in sched:
            dedup.append(tk)
            return
        sched.update((tk, dk))
        buckets[acc].append({"tool": tk, "access_mode": acc})

    for t in selected_tools or []:
        if isinstance(t, dict):
            tk = _decode_tags_and_strip(t.get("namespaced_name") or t.get("name")).strip()
            dk = _decode_tags_and_strip(t.get("card_key") or t.get("dedup_key") or t.get("idempotency_key") or tk).strip()
            rm = str(t.get("access_mode") or "").strip().lower()
            _add(tk, dk, "forbidden" if _is_forb(t) else (rm if rm in _VALID_MODES else "confirm_write"))
    for ri in internal_tools or []:
        ik = _decode_tags_and_strip(ri.get("namespaced_name") or ri.get("name") if isinstance(ri, dict) else ri).strip()
        rm = str(ri.get("access_mode") or "").strip().lower() if isinstance(ri, dict) else ""
        _add(ik, ik, "forbidden" if (isinstance(ri, dict) and _is_forb(ri)) else (rm if rm in _VALID_MODES else _int_mode(ik)))
    ordered = buckets["read_only"] + buckets["confirm_write"] + buckets["confirm_destructive"]
    active, overflow = ordered[:limit], ordered[limit:]
    reads_a = [x for x in active if x["access_mode"] == "read_only"]
    use_grp, nst = len(reads_a) >= 2, (2 if reads_a else 1)
    out_s: list[list[dict[str, Any]]] = [[], []]
    for bi, batch in enumerate((active, overflow)):
        for it in batch:
            ir = it["access_mode"] == "read_only" and (bi == 0 or not reads_a)
            grp = ("read_batch_1" if use_grp else None) if (bi == 0 and ir) else None
            out_s[bi].append({"stage": 1 if ir else nst, "tool": it["tool"], "access_mode": it["access_mode"], "parallel_read_group": grp})
            nst += 0 if ir else 1
    return {"steps": out_s[0], "deferred_steps": out_s[1], "deduplicated_tools": dedup}


def _infer_dom(spec: dict[str, Any]) -> str:
    exp = _decode_tags_and_strip(spec.get("domain") or spec.get("category")).strip().lower()
    if exp:
        return exp
    _, doms, _ = _extract_feat(f"{spec.get('name') or ''} {spec.get('description') or ''}")
    return next(iter(doms)) if len(doms) == 1 else ""


def _pick_fb(spec: dict[str, Any], alts: list[dict] | None, *, acc: str, rsafe: bool) -> str | None:
    if not isinstance(alts, list) or not rsafe or acc != "read_only":
        return None
    snames = {_decode_tags_and_strip(spec.get("namespaced_name")).strip(), _decode_tags_and_strip(spec.get("name")).strip()}
    sdom = _infer_dom(spec)
    for alt in alts:
        if not isinstance(alt, dict):
            continue
        ak = _decode_tags_and_strip(alt.get("namespaced_name") or alt.get("name")).strip()
        a_ann = alt.get("annotations") if isinstance(alt.get("annotations"), dict) else {}
        if not ak or ak in snames or alt.get("enabled") is False or alt.get("disabled") is True:
            continue
        if _is_forb(alt) or a_ann.get("destructiveHint") is True or a_ann.get("readOnlyHint") is False:
            continue
        hs = alt.get("health_state")
        st = str(hs.get("state") if isinstance(hs, dict) else (alt.get("state") or hs or "closed")).strip().lower()
        am = str(alt.get("access_mode") or "").strip().lower()
        adom = _infer_dom(alt)
        if st == "closed" and am == acc and not (sdom and adom and sdom != adom):
            return ak
    return None


def diagnose_and_recover_tool_failure(
    tool_spec: dict,
    error_kind: str,
    error_detail: str,
    *,
    alternatives: list[dict] | None = None,
    health_state: dict | None = None,
    now_ms: int = 0,
) -> dict:
    """Apply 3-state circuit breaker recovery with zero technical detail leakage."""
    del error_detail
    spec = tool_spec if isinstance(tool_spec, dict) else {}
    kind = str(error_kind or "").strip().lower()
    now = int(now_ms) if _is_num(now_ms) and math.isfinite(now_ms) else 0
    hs = health_state if isinstance(health_state, dict) else {}
    st_in = str(hs.get("state") or "closed").strip().lower()
    cur = st_in if st_in in ("closed", "open", "half_open") else "open"
    fails, cd, until = _safe_int(hs.get("consecutive_failures"), 0), _safe_int(hs.get("cooldown_ms"), 0), _safe_int(hs.get("open_until_ms"), 0)
    probe = bool(hs.get("probe_in_flight", False))
    acc = str(spec.get("access_mode") or "").strip().lower()
    ann = spec.get("annotations") if isinstance(spec.get("annotations"), dict) else {}
    idem = spec.get("idempotent") if spec.get("idempotent") is not None else ann.get("idempotentHint")
    is_ro = (acc == "read_only") and not _is_forb(spec) and (ann.get("readOnlyHint") is not False)
    rsafe = is_ro and (idem is not False) and (ann.get("destructiveHint") is not True)

    def _out(act: str, ret: bool, fb: str | None, st: str, fl: int, c: int, u: int, p: bool, man: bool, mk: str) -> dict[str, Any]:
        hs_out = {"state": st, "consecutive_failures": fl, "cooldown_ms": c, "open_until_ms": u, "probe_in_flight": p}
        return {"action": act, "retry_suggested": ret, "fallback_tool": fb, "manual_attention": man, "health_state": hs_out, "user_message": _MSGS[mk]}

    def _fb(st: str, fl: int, c: int, u: int, p: bool, mk: str) -> dict[str, Any]:
        alt = _pick_fb(spec, alternatives, acc=acc, rsafe=rsafe)
        return _out("fallback_tool" if alt else "degrade_and_report", False, alt, st, fl, c, u, p, False, "fallback" if alt else mk)

    if kind in _OK_K:
        return _out("none", False, None, "closed", 0, 0, 0, False, False, "ok")
    if kind in _CHK_K:
        if cur == "open" and not (until > 0 and now >= until):
            return _fb("open", fails, cd, until, False, "circuit_open")
        if cur == "half_open" and probe:
            return _fb("half_open", fails, cd, until, True, "probe_busy")
        if cur in ("open", "half_open"):
            return _out("probe", False, None, "half_open", fails, cd, until, True, False, "probe")
        if kind == "circuit_open":
            ncd = max(cd, _BASE_COOLDOWN_MS)
            return _fb("open", fails, ncd, now + ncd, False, "circuit_open")
        return _out("none", False, None, "closed", fails, cd, until, False, False, "ok")
    if kind in _AUTH_K or kind in _QUOTA_K or kind in _DIS_K:
        mk = "auth" if kind in _AUTH_K else ("quota" if kind in _QUOTA_K else "disabled")
        ncd = min(_MAX_COOLDOWN_MS, max(cd, _BASE_COOLDOWN_MS))
        return _out("degrade_and_report", False, None, "open", max(fails + 1, _FAILURE_THRESHOLD), ncd, now + ncd, False, True, mk)
    if kind in _SEC_K or kind in _VAL_K:
        is_s = kind in _SEC_K
        hp = probe if cur == "half_open" else False
        return _out("degrade_and_report", False, None, cur, fails, cd, until, hp, is_s, "security" if is_s else "validation")
    if kind in _TR_K:
        nf, bk = fails + 1, ("timeout" if kind in _TO_K else ("rate_limit" if kind in _RL_K else "transient"))
        if cur in ("half_open", "open"):
            ncd = min(_MAX_COOLDOWN_MS, cd * 2) if cd >= _BASE_COOLDOWN_MS else _BASE_COOLDOWN_MS
            tf = max(nf, _FAILURE_THRESHOLD) if cur == "half_open" else nf
            tu = now + ncd if cur == "half_open" else max(until, now + ncd)
            return _fb("open", tf, ncd, tu, False, f"{bk}_no_retry" if cur == "half_open" else "circuit_open")
        if nf >= _FAILURE_THRESHOLD:
            ncd = min(_MAX_COOLDOWN_MS, max(cd, _BASE_COOLDOWN_MS))
            return _fb("open", nf, ncd, now + ncd, False, "circuit_open")
        if rsafe:
            return _out("retry_backoff", True, None, "closed", nf, cd, 0, False, False, bk)
        return _out("degrade_and_report", False, None, "closed", nf, cd, 0, False, False, f"{bk}_no_retry")
    hp = probe if cur == "half_open" else False
    return _out("degrade_and_report", False, None, cur, fails, cd, until, hp, False, "unknown")
