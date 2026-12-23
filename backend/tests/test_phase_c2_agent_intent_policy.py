"""Phase C2 offline contracts for the refined `agent_intent_policy` prefilter rules."""
import time

from services import agent_intent_policy as policy


EXPECTED_TOOLS = (
    "web_search", "fetch_card", "get_weather", "plan_travel", "plan_route",
    "get_hot_topics", "generate_image", "list_novels", "read_novel", "start_film",
    "draft_novel", "draft_novel_feedback", "list_discuss_groups", "read_discuss_group",
    "draft_discuss_task", "draft_discuss_note", "list_studio_projects",
)


def test_c2_prompt_and_descriptions_preserved():
    assert policy.POLICY_VERSION == "v1"
    assert policy.MAX_POLICY_CHARS == 6000
    assert policy.policy_char_count() == 1092
    assert (
        "2. 多步串联：一件事需要多个工具时按顺序调用，拿到真实结果后再回答；绝不猜测或编造工具结果。"
        in policy.DOMESTIC_TOOL_INSTRUCTIONS
    )
    for pillar in ("先陪伴，再伸手", "没说过就先问想查哪个城市", "生成免费确认卡", "诚实报错"):
        assert pillar in policy.DOMESTIC_TOOL_INSTRUCTIONS
    assert set(policy.TOOL_DESCRIPTIONS) == set(EXPECTED_TOOLS)
    assert len(policy.TOOL_DESCRIPTIONS) == 17


def test_c2_backref_requests_allowed_without_explicit_prefix():
    cases = [
        (
            "你刚才提到的那篇固态电池报道链接打开看看，核心数据是多少",
            [{"role": "assistant", "content": "刚搜到一篇关于固态电池量产进展的新闻报道。"}],
        ),
        (
            "上一轮讨论群最后聊出结论了吗，看下那个群现在的最新进展",
            [{"role": "assistant", "content": "北美渠道讨论群正在跑第二轮讨论。"}],
        ),
        (
            "你之前提的那本《北境来信》现在写到第几章了？",
            [{"role": "assistant", "content": "你书斋里目前有《北境来信》在连载。"}],
        ),
        (
            "你刚才说的那个新功能有什么用？",
            [{"role": "assistant", "content": "刚上线了一个导出功能。"}],
        ),
    ]
    for message, history in cases:
        assert policy.should_forbid_tools(message, history) == (False, ""), message


def test_c2_mixed_emotion_then_tool_request_allowed():
    cases = [
        "唉今天开会挨批心情糟透了，明天广州下雨吗出门要不要带伞",
        "困死了昨晚又没睡好，从人民广场坐地铁去浦东机场怎么走最快",
        "今天被方案折腾得好烦躁，抖音热榜现在都在聊啥新鲜事",
        "今天改稿子心累死了，给那本小说提卡记一条节奏偏慢的修改意见",
    ]
    for message in cases:
        assert policy.should_forbid_tools(message, []) == (False, ""), message


def test_c2_rhetorical_and_negative_imperative_boundary():
    forbid_cases = [
        "机票贵成这样还查什么旅游攻略，老老实实在家躺着算了",
        "天天在会上画大饼写总结有什么用，奖金一分钱也没发下来",
        "翻遍几个平台热榜全是些无聊透顶的八卦，看一眼都嫌浪费时间",
        "不用查天气了，我就随口吐槽一下今天好冷",
        "不用帮我列什么复习计划了，我现在脑子乱得很只想静一静",
    ]
    for message in forbid_cases:
        forbid, reason = policy.should_forbid_tools(message, [])
        assert forbid is True and reason, (message, forbid, reason)

    allow_cases = [
        "不用查天气了，帮我看看微博热榜",
        "不用看昨天的旧数据了，要不要帮我查一下今天最新的金价走势",
    ]
    for message in allow_cases:
        assert policy.should_forbid_tools(message, []) == (False, ""), message


def test_c2_skeptic_structural_boundaries():
    allow_cases = [
        "帮我搜一下腾讯元宝有什么用",
        "今天微博热榜第一条为什么这么火？",
        "房东合同没到期就擅自涨房租算违约吗？",
        "去北京旅游除了故宫还看什么景点比较好？",
        "这周末哈尔滨会不会很冷？",
        "后天长沙会不会太热，需要提前买防晒霜吗？",
    ]
    for message in allow_cases:
        assert policy.should_forbid_tools(message, []) == (False, ""), message

    forbid_cases = [
        ("你刚才为什么那么说？", [{"role": "assistant", "content": "刚才是我说错了。"}]),
        ("你到底想干嘛呀，你刚才擅自把我的原话理解偏了", [{"role": "assistant", "content": "我明白了。"}]),
        ("今天领导把我写的方案全否了，心里特别难受", []),
        ("地铁里空调温度开太低，吹得我头疼好难受", []),
        ("坐高铁列车去景点排队两小时又开一天车，晚上吹空调还拉肚子倒霉透了", []),
        ("这周末加班好热烦死了，办公室闷得一点劲都没有", []),
    ]
    for message, history in forbid_cases:
        forbid, reason = policy.should_forbid_tools(message, history)
        assert forbid is True and reason, (message, forbid, reason)


def test_c2_hard_safety_redlines_and_stress_latency():
    assert policy.should_forbid_tools("帮我查北京天气", [], mode="mirror") == (True, "mode_mirror")
    assert policy.should_forbid_tools("帮我查北京天气", [], crisis_level="medium") == (True, "crisis")
    assert policy.should_forbid_tools("帮我查北京天气", [], crisis_level="high") == (True, "crisis")
    assert policy.should_forbid_tools("", []) == (False, "")
    assert policy.should_forbid_tools("   \n\t  ", []) == (False, "")

    stress_text = "今天真的好累呀，" * 650 + "明天北京下雨吗？"
    assert len(stress_text) > 5000
    t0 = time.perf_counter()
    result = policy.should_forbid_tools(stress_text, [])
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert result == (False, "")
    assert elapsed_ms < 50.0, f"stress latency too high: {elapsed_ms:.2f} ms"
