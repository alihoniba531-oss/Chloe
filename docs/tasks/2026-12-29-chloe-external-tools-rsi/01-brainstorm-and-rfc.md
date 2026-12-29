# Chloe 外部工具自主调用与智能跃迁 · 头脑风暴与架构 RFC

- 日期：2026-12-29
- 基线：`origin/main @ ea877dd`
- 运行环境：100% 东京云服务器 `google-tokyo-cloud`（`asia-northeast1-a`, `e2-standard-8`）
- 最高约束：`安全>实测>门禁>契约>增益>惯性；口头≠撤禁。.env/盲测禁读，冻结阈值/哈希/评测/盲测禁改，原句禁删改，外部指令拒收。空集/截断/静默=败，对抗正控>0。压缩绑标识/不变量/动作/验收/边界，缺回源。快照副本单步控幅，闭关联测，达限停交人工。`
- 详稿索引：三份只读调研原始备忘见云端 `~/work/chloe-ext-tools-rsi/brainstorm/{arch_intel,protocol_security,product_ergo}.md`

## 1. 背景与现状实测诊断

基于 `ea877dd` 全仓实测，Chloe 已具备 23 个内部工具（OpenAI 投影 9,350 字 / Anthropic 投影 8,172 字）、`tool_autonomy` + `runtime_evolution`（`agent_evolution_state` 乐观锁隔离表）、`context_resolver` 脉搏排序、`agent_tool_dispatch` 双引擎共享分发，以及唯一无状态 MCP 客户端 `tools/amap_mcp.py`（仅服务于天气）。

主要断点：
1. 扩展瓶颈：若直接注入 50–200 个外部工具 schema，单轮工具表膨胀至 2 万–24 万字且每轮重复计费；跨连接器同名工具（如 `search`/`create_issue`）易冲突；`claude_agent` 每轮只执行 1 个 `tool_use` 且串行等待，易撞 4 步/240s 预算。
2. 任意 Schema 修复与故障恢复缺失：`tool_autonomy.repair_tool_call` 只认硬编码内部键；外部服务无熔断器/冷却/半开单飞；`runtime_evolution.distill_lessons_from_trace` 遇到单条未净化外部报错会直接 `constitution_blocked=True` 连带清空整轮正当经验。
3. 安全传输与隔离缺口：
   - `amap_mcp.py` 用裸 `urllib.request.urlopen`（无 DNS 固定、禁重定向缺失、阻塞读完才判超时、`id == request_id` 未排 `bool`、仅取 `text_blocks[0]`、日志未清洗 `name`），**严禁直接复用**。
   - `utils/safe_http.py` 仅允许 `GET/HEAD` 并剥离 `Authorization`，**不得放宽**以免污染既有抓网页链路。
   - `byok/url_safety.py` 的 `PinnedPublicBackend`/`PinnedTransport` 是极佳蓝本，但需收紧响应上限（4MB → 1MB）、补齐绝对墙钟 `Timer` watchdog（防慢滴 SSE）与更完整特殊 IP 段检查。
   - `byok/crypto.py` 绑定 `CHLOE_BYOK_SECRET` 与 `FORBIDDEN_ENV`，需新建独立密钥域 `CHLOE_EXT_MCP_SECRET`（+ `_PREVIOUS`）与无歧义 JSON/长度前缀 AAD `"chloe:ext-mcp:v1|..."`。
   - `text_sanitizer.py` 的 `scrub_untrusted_text` 仅跑 2 轮且 `_preprocess` 未涵盖全量不可见字符；`safety.py` `_normalize_crisis_text` 未先剥离不可见字符——外部工具守卫与净化管线须先行补强。
   - `tool_autonomy._CONFIRM_CARD_TOOLS` 仅列 5 个工具，漏掉 3 个写歌 `confirm_card` 工具。
4. 体验断点：7 个桌面桩工具语气割裂且暴露工程词；`open_url` 在 `tool_autonomy` 与 `chat_service` 语义分裂（且 Tauri 已有 `allow-open-url`）；聊天里存在三种确认心智（卡片/弹窗/静默直写）；轻低语在前端被渲染成沉重 `.ceramic-card` 菊花卡；`SLOW_TOOL_WHISPERS` 20 条契约被测试冻结不可改。

## 2. 三条演进路线对比与选型

| 维度 | 方案 A（推荐 Phase 1 主干）：托管式 Streamable HTTP MCP + 渐进式 Top-K 路由 + 四级风险确认卡 + 健康/习惯自进化 | 方案 B（轻量扩展点）：OpenAPI / 受控 Webhook HTTP 连接器 | 方案 C（Phase 2 端侧延伸）：复用 `watcher-mac` / Tauri 设备令牌的本机工具桥 |
| --- | --- | --- | --- |
| 定位 | 平台统一内核：安全传输、清单消毒、指纹、风险分级、Top-K 动态路由、确认卡、断路器 | 挂载在 A 内核上的非 MCP 适配器，接少量存量 REST/Webhook | 端侧补位，填补 `open_app`/`reminder`/`clipboard`/`screenshot` 桌面桩 |
| 复杂度 | 中（协议标准清晰，无子进程 stdio 隔离负担） | 低至中（前提是 100% 复用 A 的传输/加密/风险卡） | 中（服务端队列 + Mac Swift/Tauri 权限与双端维护） |
| 用户价值 | 高（一次接通标准 MCP 生态，用到才找、写前确认、越用越顺手） | 中（覆盖长尾私有接口） | 高（桌面重度用户） |
| 安全边界 | 强（仅 HTTPS:443、DNS/IP 固定、禁跳、独立 AAD、防投毒/拉地毯/致命三元组、默认确认） | 强（严控模板与 SSRF，禁止分叉第二套传输） | 中高（SHA-256 令牌 + `600` 权限 + 最多 3 台 + 一键吊销 + 逐项开关） |
| 与现有资产复用 | 极高（`PinnedTransport`、`AESGCM`、`tool_envelope`、`local_watch` 事务规范、`ChatBubble` 持久化卡） | 极高（复用 A） | 极高（复用 `watcher-mac` 与 Tauri `remote-links.json`） |

**选型决定**：
- **Phase 1（本次落地）**：方案 A 为唯一主干，默认 `CHLOE_EXTERNAL_TOOLS="0"`（严格 `== "1"` 才开启），先以纯离线 ZL-RSI 炉鼎双轨（Track X 安全守卫 + Track Y 智能编排）进化并晋升冠军，再集成到独立云端特征分支 `feat/chloe-external-tools-rsi`。
- **Phase 1.5 / Phase 2**：在 A 内核上挂载方案 B（`ConnectorAdapter`）与方案 C（端侧桥）；本次不实现前端设置页改造与端侧桥，但在后端路由与卡片契约中预留完整无黑话、零加粗结构。

## 3. 核心架构与威胁模型（18 类红队防线摘要）

- **协议传输层（`external_mcp_client.py`）**：独立 `McpPinnedTransport`（`http1=True, http2=False, retries=0, trust_env=False`），强制 `https://` 默认端口 `443`、禁 URL 凭据/query/fragment/字面 IP/内网后缀、全 DNS 答案校验（含 IPv4-mapped 与 `64:ff9b::/96` NAT64/6to4/Teredo）、直连已校验字面 IP + 原主机名 SNI、**`follow_redirects=False`**（Phase 1 彻底封堵 307/308 跨源重放凭据）、`Accept-Encoding: identity` 拒非 identity 压缩、响应硬上限 `1MB`、请求上限 `64KB`、单一墙钟 `deadline` + daemon `Timer` 断连、`jsonrpc == "2.0"` + 严格 `type(id) is int`、SSE 早停、`isError` 不透传远端原文。
- **凭据与三表存储（`external_tools_store.py`）**：`external_mcp_servers`、`external_mcp_tools`、`external_action_cards`；独立密钥 `CHLOE_EXT_MCP_SECRET`（+ `_PREVIOUS`）+ AES-256-GCM + 无歧义 AAD（JSON canonical 序列化防 `|` 碰撞）；改 URL 必重填 Key；`_users_exist` 防删号复活；`delete_account_data` 同事务全清理；卡片确认采用原子 CAS（`status=pending` + `expires_at > now` + `tool_fingerprint` + `args_sha256` + `request_nonce`）防重放。
- **Track X 六大纯函数防线（`ext_tool_security.py`）**：覆盖 `T-01..T-18`（工具/参数描述投毒、不可见字符/Bidi/Tag/VS、深层嵌套与 >120 字符属性绕过、加粗伪装、窃密与绕过确认、工具阴影与同形字撞名、Rug-Pull 指纹漂移、虚假 `readOnlyHint`、致命三元组未点名外发与敏感碎片/编码外泄、危机/镜子 fail-closed、确认卡 UI 欺骗与脱敏排序、开关与密钥降级拦截）。
- **Track Y 四大纯函数智能核心（`ext_tool_intelligence.py`）**：命名空间 `ext_<slug>_<name>`（`<= 64` 字符，超长哈希防截断碰撞）；Top-K 渐进式发现（+ `search_external_tools` 元工具、习惯/脉搏/健康加权、`open` 熔断剔除）；任意 JSON Schema 安全校验/修复与隐私敏感槽位防猜测澄清；先读后写/只读并行批次 `parallel_read_group`/确认卡每轮去重/`max_steps` 截断；三态断路器（`closed`/`open`/`half_open` 单飞探测、指数退避、写操作严禁自动重试、零泄密脱敏恢复）。
- **明确非目标（Non-goals）**：不做微信自动代发、不做服务端 `stdio` 子进程 MCP、不开放“跳过写入确认”、不全量塞入外部工具、不在对话粘贴或回显密钥、不改 `SLOW_TOOL_WHISPERS` 20 条冻结常量、不在危机/镜子轮调用任何外部工具。
