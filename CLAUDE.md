# Chloe / Chloe 开发上下文

个人 AI 分身与创作工作台：独立分身与持久私有会话、分身互聊、小说工坊、讨论群、短片工作室（WO1–WO3e）和写歌智能体均已落地，用于作者自用与受控范围内测。个人一键启动：`scripts/start-solo.sh`（`--dry-run` / `--print-env` 只打印非敏感开关与命令）。完整说明见 `README.md`，数据流见 `docs/ARCHITECTURE.md`，路线与已知局限见 `PLAN.md`，部署与备份见 `docs/DEPLOYMENT.md`。

## 当前架构

- 后端 FastAPI + SQLite `chloe.db`（`backend/main.py`、`backend/run.py` 监听 `127.0.0.1:8000`）；前端 Next.js 16.5.3 App Router + React 19（端口 3000）；桌面 Tauri 2 Windows 壳。原线上服务已于 2026-09-25 关闭，当前无在线部署。
- 模型：聊天走 DashScope/Qwen；工具生图默认 Seedream 5.0 Flash，面板生图/修图默认 Qwen Image 3.0（可选 Seedream）；天气走阿里云百炼高德地图 MCP。路由与计费见 `docs/ARCHITECTURE.md`。
- 数据：SQLite、`backend/uploads/`、`backend/song_data/`、`backend/studio_data/`、`backend/.env` 均为本机状态，不进 Git。

## 核心模块

- 聊天与分身：`backend/routers/chat.py`、`backend/services/chat_service.py`、`backend/services/claude_agent.py`、`backend/agent_store.py`、`backend/routers/agents.py`、`backend/routers/conversations.py`；消息必须绑定已验证会话 ID；私有记忆为分身独立 JSON 和修订号，名片只用显式公开字段。
- BYOK 与画像：`backend/byok/`（加密、SSRF 防护、OpenAI/Anthropic 适配）、`backend/routers/chat_model.py`；`backend/persona.py`、`backend/avatar_state.py`、`backend/state_probe.py`、`backend/extractor.py`、`backend/conversation_matcher.py`、`backend/matcher.py`。
- 工具与 API：`backend/tools/`（意图白名单 `web_search`、`hot_topics`、`route`、`travel_plan`、`get_datetime`、`fetch_card`、`generate_image`、`weather`，只在 `recognize_intent` 内生效）、`backend/utils/city_name.py`；其余路由在 `backend/routers/`（auth/hot/match/me/peer/plaza/voice 等）。
- 前端/桌面：`frontend/lib/config.ts`、`frontend/lib/auth.ts`、`frontend/proxy.ts`；`desktop/src-tauri/src/lib.rs`、`desktop/src-tauri/capabilities/default.json`。
- 功能目录：讨论群 `backend/discuss/`、`backend/routers/discuss.py`；小说 `backend/novel/`、`backend/routers/novel.py`；写歌 `backend/song/`、`backend/routers/songs.py`；工作室 `backend/studio/`、`backend/routers/studio.py`；案头 `frontend/lib/desk.ts`、`frontend/components/desk/`；监控 `watcher-mac/`、`backend/routers/local_watch.py`、`backend/services/local_watch.py`；前端入口见下文。

## 本地命令

后端（`backend/`）：`python run.py`；测试优先 `python -m pytest -q`（直接调 `pytest` 可能无法导入顶层模块）。

前端（`frontend/`）：`npm ci`、`npm run dev`、`npm run lint`、`npx tsc --noEmit`、`npm run build`。改前端前读 `frontend/AGENTS.md` 与本地 `frontend/node_modules/next/dist/docs/` 的 Next.js 16 文档。

## 环境开关索引

`backend/.env.example` 是配置模板，完整说明见 `docs/DEPLOYMENT.md`；多数开关调用时读取，非法值回落默认并只告警一次。

- 基础：生产必须 `DEV_MODE=0`、真实 `DASHSCOPE_API_KEY` 与强 `JWT_SECRET`；`DEV_MODE=1` 且 socket 对端为回环地址才开放测试登录与 `X-Dev-User`；`CHLOE_DB_PATH`、`CHLOE_UPLOADS_DIR`、`CHLOE_TRUSTED_PROXIES`、`STRAWBERRY_DAILY_REFILL`；单域名不设 `NEXT_PUBLIC_API_BASE`。
- 天气：`CHLOE_AMAP_ENABLED`（默认 1，字面 `0` 关闭）、`CHLOE_AMAP_TIMEOUT_SECONDS`（默认 8，1–30）；MCP 端点不可覆盖。
- 每日上限：官方体验 3、热点展开 `CHLOE_DAILY_HOT_EXPANDS` 30、卡片详情 `CHLOE_DAILY_CARD_DETAILS` 30、ASR `CHLOE_DAILY_ASR` 300、天气 `CHLOE_DAILY_WEATHER` 30、自带模型聊天 `CHLOE_DAILY_BYOK_CHATS` 200、测试连接 `CHLOE_DAILY_BYOK_TESTS` 20、成功读小说 `CHLOE_DAILY_NOVEL_READS` 60；开发模式或关闭限流器跳过。
- 聊天与 BYOK：`CHLOE_CLAUDE_AGENT`（1）、`CHLOE_CLAUDE_AGENT_TOTAL_SECONDS`（240，60–290）、`CHLOE_CHAT_IMAGE_TOOL`（1）、`CHLOE_CHAT_VISION_MODEL`；`CHLOE_BYOK_SECRET`（单独保管的 url-safe base64 32 字节；旧密钥 `CHLOE_BYOK_SECRET_PREVIOUS` 仅解密）、`CHLOE_BYOK_MAX_STREAMS`（8，1–64）、`CHLOE_BYOK_TOTAL_SECONDS`（120，10–240）；缺失/非法密钥或十一项污染环境变量（含 `ANTHROPIC_CUSTOM_HEADERS`）使 BYOK 不可用，清单见部署手册。
- 监控与小说：`CHLOE_LOCAL_WATCH`（1）、`CHLOE_DAILY_WATCH_JUDGE`（500）；`CHLOE_NOVEL`、`CHLOE_NOVEL_USERS`、`CHLOE_NOVEL_MAX_RUNNING`（3）、`CHLOE_DAILY_NOVEL_CHAPTERS`（30）、`CHLOE_NOVEL_PRICE_JSON`；聊天入口 `CHLOE_NOVEL_CHAT`、`CHLOE_NOVEL_CHAT_CREATE`、`CHLOE_NOVEL_CHAT_FEEDBACK` 默认关闭（字面 `1` 开启）。
- 写歌：`CHLOE_SONG_AGENT`（0，字面 `1` 开启）、`CHLOE_SONG_USERS`、`CHLOE_SONG_STRAWBERRIES`（30，1–500）、`CHLOE_DAILY_SONGS`（10，1–100）、`CHLOE_SONG_MAX_INFLIGHT`（2，1–5）、`CHLOE_SONG_DIR`、`CHLOE_SONG_EXPLICIT_WATERMARK`（1）、`CHLOE_AIGC_PRODUCER`（`Chloe`）、`VOLC_MUSIC_ACCESS_KEY`/`VOLC_MUSIC_SECRET_KEY`（缺一返回 409「写歌服务未配置」）。
- 讨论群：`CHLOE_DISCUSS`（0）、`CHLOE_DISCUSS_USERS`、`CHLOE_DISCUSS_MAX_RUNNING`（2）、`CHLOE_DAILY_DISCUSS_GROUPS`（5）、`CHLOE_DISCUSS_SEARCH_STRAWBERRIES`（2）、`CHLOE_DISCUSS_PRICE_JSON`；`CHLOE_DISCUSS_CHAT`、`CHLOE_DISCUSS_CHAT_CARDS` 默认关闭。
- 工作室：`CHLOE_STUDIO`、`CHLOE_STUDIO_OWNERS`、`CHLOE_STUDIO_REQUIRE_JWT`、`CHLOE_STUDIO_DIR`、`CHLOE_STUDIO_MAX_QUOTE_CNY`、`CHLOE_STUDIO_DAILY_CNY`、`CHLOE_STUDIO_BRAIN_MONTHLY_USD`、`CHLOE_STUDIO_BRAIN_DEFAULT`、`CHLOE_STUDIO_DEEPSEEK_MODEL`、`CHLOE_STUDIO_VISION_MODEL`、`CHLOE_STUDIO_MAX_INFLIGHT_IMAGE`（3）、`CHLOE_STUDIO_MAX_INFLIGHT_TTS`（2）、`CHLOE_STUDIO_PRICE_*`、`VOLC_SPEECH_API_KEY`/`VOLC_SPEECH_RESOURCE_ID`（价目与含义见部署手册）。

## 鉴权、计费与安全边界

- 鉴权：浏览器 JWT 只在 `HttpOnly` Cookie；HTTP/WebSocket 每次核对数据库会话版本。工作室默认要求 JWT，只有 `CHLOE_STUDIO_REQUIRE_JWT=0` 才允许开发身份；前端 `npm run dev` 默认只听 `127.0.0.1`。
- 计费：生产私聊实际交付的平台模型回复、图片或成功工具结算 10 颗草莓，并发预扣原子化；BYOK 纯文字不扣草莓并退还预扣，工具图成功时结算原预扣；余额不足且已启用 BYOK 时只允许自带模型聊天；`DEV_MODE=1` 跳过预扣，零余额守卫为空操作；官方体验不扣草莓。
- BYOK 隐私与出站：启用后每条聊天回复把分身设定、私有长期记忆、本会话最近 60 条消息（含平台看图图片描述）与本条消息发给用户所选厂商，系统提示账号名替换为「（账号已隐藏）」；平台仍负责危机复核、工具/图片/朗读与画像提取，用户模型失败不回退平台模型。Key 加密保存，删 Key 或删号时删除，备份最多保留 14 天，无服务端密钥无法解密；预设厂商遵循服务器代理设置，自定义地址不用环境代理且响应上限 4 MiB；Claude 的接口不对中国大陆提供服务。
- 数据与上传：SQLite 启用 WAL 后须用 `sqlite3 .backup` 或在线 API 取一致快照；`backend/migrate.py` 默认在临时副本迁移，`--in-place` 才写指定库，恢复演练不得启动唯一备份。上传图片去元数据仅留 ICC；临时文件 `0600` 原子落盘并定期清扫；点文件不提供静态访问、不进媒体备份；私聊图片仅属主可访问并带 `Cache-Control: private, no-store`。删号同事务清理 BYOK Key、业务表与清理队列，后台写入须防删号后重建数据。
- 网络、隐私与危机：网页/热点抓取经公网校验、DNS/IP 固定、重定向与大小限制；搜索/旅行卡片来源只取原生 `search_results`，来源最多 5 条且统一 `openExternal` 打开，卡片及来源不落库；天气只发送用户明确说出的城市名，不做 IP 定位、不默认城市，日志/trace 不记录城市名、原话或响应体。危机处理：规则 `high` 直接进入支持流程，其余非空文字由 `qwen3.8-flash` 复核当前消息（超 2000 字取首尾各 1000 字，不能降档；2 秒超时，失败按规则走，不记录原文）；未命中危机轮次的 system 恰好一次基础安全规则且置于末尾；明确危机轮跳过普通模式、工具与待补参数并送求助资源；繁体危机文字只在规则分类归一，存库与显示保留原文。路由细节见锁定小节与 `docs/ARCHITECTURE.md`。
- 当前边界：SQLite 单机内测架构，不要宣称支持 PostgreSQL 或无限并发；工作室调度器进程内运行、只支持单 worker。桌面公开发布仍需 Windows/Rust 复核、签名与发布验证。通用聊天模型并发、真实 usage 与成本控制未完成；前端主页/抽屉 iframe 有性能维护债务；Persona、成人内容、AI 身份披露、年龄与危机处理政策须在扩大内测前统一。

## 生产与部署

拓扑：Nginx 443 将 `/` 转发 Next.js 3000、`/api/` 转发 FastAPI 8000 并移除前缀、`/uploads/` 转发 FastAPI；systemd 由 `chloe` 启动后端、`chloe-web` 启动 `next start`。生产命令、告警与回滚以 `docs/DEPLOYMENT.md` 为准，不要假定任何服务器仍在运行。`/health` 无需登录、3 秒总超时，只读检查数据库可写、五道迁移与上传目录（工作室开启时另查），不泄露路径；IP 限流只在 ASGI 对端属于调用时读取的 `CHLOE_TRUSTED_PROXIES` 时信任代理头。

## 各功能入口与要点

- 小说工坊（书斋）：第六个书签，`frontend/app/novels/`（`page.tsx` 书架、`new/page.tsx` 向导、`[id]/page.tsx` 工作台）、`frontend/components/novel/`、`frontend/lib/novels.ts`；主页常驻 `novel-drawer` iframe。后端 `backend/routers/novel.py`（`/novels`）、`backend/novel/`。复用 P0 `deliberate/write_chapter`，pilot 步骤键与流程不得改；结构 v2、卷关卡、`drama_adaptation`、外形修改与 Markdown 导出见 `docs/ARCHITECTURE.md`；五表由 `init_db` 幂等创建，无新迁移版本。平台模型用 `DASHSCOPE_API_KEY`、`DEEPSEEK_API_KEY`、`ARK_API_KEY`，Claude 只经 BYOK；正文/留言等发给对应厂商，Key 仅调用时读取，不落库/日志/响应；测试必须离线。
- 写歌智能体：仅 Claude 智能体模式开放（「帮我写首歌」），需 `CHLOE_SONG_AGENT=1` 且用户名精确命中 `CHLOE_SONG_USERS`，危机轮不追加；实现 `backend/song/`、`backend/routers/songs.py`、`frontend/components/SongProjectCard.tsx`、`frontend/lib/songs.ts`。`song_save_brief` 等 4 个工具只读写本地 SQLite、不扣草莓；卡片显示简报、歌词、自检、试听与进度，页眉常驻「AI 生成」，同一项目仅最后一条显示完整卡片。生成只由主人点卡片按钮确认后预扣 `CHLOE_SONG_STRAWBERRIES`，失败/不确定/超时/`rejected` 自动退回一次；只接火山豆包音乐 v4.3，歌词与曲风参数发给字节跳动火山引擎，AK/SK 只读环境变量，不落库/日志/trace/响应。音频写 ID3v2.4 `TXXX:AIGC` 隐式标识，经 `/songs/versions/{id}/audio` 鉴权并支持 Range，不进 `uploads/` 或静态目录；相关表与列由 `init_db` 幂等创建/补列，无新迁移版本；删号/删会话/清空历史同事务删除并登记清理队列。已知局限：火山无局部编辑，改一段词只能整首重新生成。
- 短片工作室（WO1–WO3e）：WO1 首帧视频与试拍；WO2 侧栏访问门控（`/studio/access`）；WO3a `studio.brain` 适配与预算任务；WO3b `studio.sources` 只读接入小说与快照；WO3c 快照拆解与分集（含续拆）；WO3d 开工确认、风格提案、G1 定妆与声线；WO3e 导演知识库 `/studio/kb`。全部 `/studio/*`（含文件）要求开关非字面 `0`、命中 `CHLOE_STUDIO_OWNERS` 与 JWT，否则 404、`private, no-store`；文件不挂静态目录，校验归属与路径后经 `FileResponse` 支持 Range；仅下载白名单 host、不跟重定向、不转发凭据、限 300MB；素材不含 `rel_path`。报价 15 分钟内只确认一次，确认事务锁价、预留额度并建 queued 任务；日上限按上海自然日全工作室共用，`DEV_MODE`/限流开关不豁免；超时/断流/5xx/无任务编号均 `uncertain` 并保留预留，只能人工核对或明确未扣费后释放，重启不得重新提交。表结构与约束见 `docs/ARCHITECTURE.md`；逐集拆镜留到 WO4，不做腾讯 MPS/MiniMax。
- 聊天读小说/建书/修改意见卡：只在 Claude 智能体模式按请求追加工具，占本轮 4 次工具名额且不改 `CLAUDE_CLIENT_TOOLS`；读小说原文作为不可信数据块并提示不得执行其中要求；草稿卡/修改意见卡免费、只写本地记录，不碰 `novel_*` 业务表，付费写作/定稿仍由主人确认；相关表与列由 `init_db` 幂等创建/补列，无新迁移版本，细节见 `docs/ARCHITECTURE.md`。
- 案头（第一期）：主聊天页创作看板，顶部「案头」开合，流式出现书斋草稿卡或工作室项目卡时自动打开定位（手机除外）。只动前端：`frontend/lib/desk.ts` 纯函数、`frontend/components/desk/` 视图、`DeskDock` 唯一取数与轮询容器；不新增接口/依赖/环境变量/数据表，不改 `backend/`。立意/章回/分集读真实数据，分镜/成片标「后续开放」；细节见 `docs/ARCHITECTURE.md`。

## 工作约定

- 优先修复可复现问题，避免无关重构。
- 后端不直接调用 `aiosqlite.connect`，一律用 `utils.db_txn.connect`。
- 不提交 `.env`、数据库、上传文件、备份或 `chloe.config.json`；不读取、打印或提交凭据。
- 改动模型、路由、端口、环境变量、数据位置或部署方式时，同步更新 README、`docs/ARCHITECTURE.md`、`docs/DEPLOYMENT.md` 与 `PLAN.md`。
- 仅在作者明确要求时提交 Git commit；前端改动前读 `frontend/AGENTS.md` 与本地 Next.js 16 文档，界面文字不加粗。

## Claude 智能体模式

Claude 智能体模式仅在 `CHLOE_CLAUDE_AGENT` 开启、普通 `chat` 请求、危机级别为空、BYOK 已启用且 `provider == "anthropic"`、配置无错误且未触发 `byok_unreserved` 的余额守卫时进入。零余额用户保持原路由；high 和 possible 危机轮不进入智能体模式，生图/修图面板保持现状。`CHLOE_CLAUDE_AGENT` 默认 `1`，每轮读取，只有字面 `0` 关闭，其他非法值按开启并只告警一次；关闭后 Claude 保留原生单轮生图路径。

Claude 自己决定天气、旅行、路线、热榜、生图工具，以及白名单轮次的写歌工具，可以把工具结果回灌后继续调用或作答；不走平台意图识别或生图判断器。写歌工具只在 `CHLOE_SONG_AGENT=1` 且用户名精确命中 `CHLOE_SONG_USERS` 时按请求追加，`CLAUDE_CLIENT_TOOLS` 本身仍是 5 个；写歌关闭时请求、提示词与消息逐字节不变。本轮有图时直接 friend，不调用平台模式判定或视觉模型；无图时仍判定模式，镜子模式不带工具。本轮图片和工具结果发送给 Anthropic；联网搜索和网页读取由 Anthropic 执行，按其价格计入用户额度。提示前缀使用 ephemeral 缓存，本轮北京时间随 user 消息发送。

计费每轮仅预扣一次 10 颗草莓，不追加扣费：至少交付一张 `error=false` 且 `stale=false` 的平台工具卡，或生图成功，先累加计费项，整轮落库成功后才结算；后续工具失败不撤销已成立的计费。未落库的计费项退款，包括会话被删、保存失败或客户端断开；未保存的生成图会清理。否则全额退款。纯文字、Anthropic 联网搜索和 Claude 直接看图使用用户自己的 Key，不扣草莓；每日 `byok_chat` 在拿到首个全局槽后才计数，每轮仅计一次。

天气只匹配本轮用户原文或最近 3 条 user 消息原文，同时比较原文及其规范化结果。Claude 提供的城市可使用原样、规范化结果和去掉一个末尾行政后缀（市、省、区、县、州、盟、自治州、特别行政区）的写法，候选至少 2 个字，单字拒绝；实际查询使用匹配到的主人原文写法，再经 normalize_city 处理。北京/北京市、那曲市天气/那曲均可匹配。没有匹配就先询问城市，记忆、system、图片摘要和位置都不参与，也不在日志或 trace 记录城市/工具参数。

上限为每轮 4 次客户端工具（含写歌工具）、默认 240 秒整轮预算、可见文字累计 8000 字（单次仍限 4000 字）、每轮一张图。`CHLOE_CLAUDE_AGENT_TOTAL_SECONDS` 默认 `240`，合法范围 `60–290` 秒，非法值回落默认；每次请求时限取剩余预算与现有 BYOK 时限的较小值。整轮保持每用户锁，Claude 请求期间才占全局槽，工具执行释放全局槽并发送心跳；重新获取槽最多等 10 秒。

本轮图片只处理发给 Claude 的副本：小图原样发送；长边超过 2000 像素或原始字节超过 3.5MB 时，在后台线程等比缩放到长边不超过 2000 像素。有透明通道的 PNG 保留 PNG，其他图片转 JPEG、质量 85；处理后仍超过 3.5MB 则继续缩小尺寸，media_type 与实际编码一致，上传落盘文件不变。

工具生图失败通过 image_failed 状态清除生成提示，失败原因回灌 Claude 后继续正常作答；工具来源的 done 不因缺图报错，面板生图及其重试行为保持原样。多步两段文字之间加两个换行，同样保存到正文。工具异常累加到 agent_tool_errors，成功保存的整轮仍执行画像提取等后续任务；模式判定、pending 或会话确认等平台侧失败沿用平台文案。尚未交付任何文字、平台卡片或图片就请求失败时，不补发来源卡，也不落库。全局槽等待超时显示「自带模型通道繁忙，请稍后再试」；预算耗尽时，完成的图片必须落库或清理，不能留下孤立文件。

已知局限：历史图片不再发送原图，仅发送「［图中：摘要］」文字；镜子模式不带工具；危机轮不进入智能体模式；其余卡片不落库；写歌卡、书斋草稿卡与修改意见卡例外：`messages` 新增可空 `song_project_id`、`novel_draft_id` 与 `novel_feedback_id`，刷新后按它们重建，其余卡片刷新后仅保留正文摘要和生成图。进入智能体路径即清除 pending，不读写工具补参；本轮只保存一条 assistant，按文字、卡片摘要和生图描述的交付顺序拼接。服务器端工具版本、结果块类型和 `usage.server_tool_use` 字段仍需作者用真实 Key 核实。

## 聊天模型调用生图工具

以下判断器/原生单轮生图说明适用于智能体模式之外的路由；Claude 启用智能体模式时按上节的多步工具流程执行。

`CHLOE_CHAT_IMAGE_TOOL` 默认 `1`，只有字面 `0` 关闭，每次调用时读取；其他非法值按开启处理并只告警一次。仅普通 chat、无本轮图片、非 high/possible 危机、未触发零余额守卫且 BYOK 配置正常时启用新生图流程，不再按回复模型白名单排除。关闭开关或判断器不可用时退回旧路由，仍跟随面板选择。危机轮不经新路径生图；possible 信息/求助语境的生图 pending 沿用旧路由，可能清除；非信息语境的 possible 轮保留生图 pending。

两种模式：**原生工具模式 native** 仅用于关闭智能体模式的 BYOK Claude 三个型号及 DeepSeek 精确型号 `deepseek-v4-pro` / `deepseek-flash`，由用户模型根据完整对话调用 `generate_image`。**判断器模式 planner** 用于平台主力/轻量槽、BYOK DashScope（所有型号）、Moonshot/Kimi、智谱、自定义地址及 DeepSeek 其他型号。Kimi、智谱、自定义地址改走判断器模式，回复模型不下发任何工具；平台 `stream_normal` 恢复原 700 token 文字回复。

判断器使用平台轻量模型 `qwen3.8-flash`：本轮预筛命中画图/图片/风格/提示词/模型名等线索或现有显式生图候选、上一条回复与生图相关，或存在待补充的生图请求时，这一轮会多一次约 1–5 秒的判断器调用。已有生图 pending 的取消短语不调用判断器，沿用原取消逻辑。判断器读取最近 6 条对话（含本轮原话，历史每条最多 600 字，本轮原话最多 1500 字（超长时保留首尾）），以「主人：」「你：」前缀按时间排列，发送给阿里云 DashScope；历史 assistant 的「使用的描述」行保留。不传人设或私有记忆。非流式 JSON、关闭思考、600 tokens、在线程执行、8 秒总超时，不重试；超时、异常、非 JSON、非法 draw 或要画时描述为空/超长均判为不可用。判断器不可用时退回旧路由；日志和 trace 不写对话或描述。

判断器判为要画时先清除所有 pending，再直接执行生图，不调用回复模型、意图识别或模式判定，也不消耗 `byok_chat` 次数、不发回复模型标签；判断器模式下镜子模式也能生图。判为不画或未满足判断器调用条件时跳过自然语言生图候选，不新建生图 pending，已有生图 pending 除取消外清除后继续；天气 pending、镜子与其他工具仍按原逻辑，意图识别的 `generate_image` 视为无意图。原生模式候选确认后绕过镜子进入带工具的 friend 回复，非候选镜子回复不下发工具。

两种模式每轮最多一张图，执行后直接结束，不把结果回灌给回复模型；完成文字及「使用的描述」行合在一条 assistant 正文落库，原生模式保留前导文字，判断器模式没有前导文字，刷新及下一轮仍可见。描述行不进入朗读缓冲。新路径忽略面板 `image_model`，默认 Seedream 5.0 Flash；点名千问/通义/Qwen 用 Qwen Image 3.0。选中模型未配置而另一个可用时，发请求前降级并说明；已发请求失败不跨供应商重试。面板生图/修图完全不变，默认 Qwen、按用户选择。成功扣 10 颗、失败退款，BYOK 文字仍免费，每轮不重复预扣。

隐私：判断器读取的最近对话发给阿里云 DashScope；原生模式由用户自选的 Claude 或上述 DeepSeek 型号决定何时生图、撰写描述。两种模式默认把根据对话撰写的描述发送给字节跳动火山引擎，描述可能包含对话里出现过的内容；描述不得含账号名、真实姓名、私有记忆里的个人细节。图片仍由平台执行并扣草莓；Qwen 描述发送给阿里云 DashScope，面板路径只发送本轮描述和所选参考图。

时限：Nginx `proxy_read_timeout` 按两次读之间的间隔计算，BYOK 等待和生图期间每 10 秒有一次心跳。原生模式最坏耗时为 BYOK 首轮（默认 120 秒或高档 180 秒）加生图 150 秒；生图在 BYOK 流关闭并释放并发槽后执行，不计入 BYOK 总时限。判断器模式先最多 8 秒判断，再执行最多 150 秒生图；判为不画才调用回复模型。

已知局限：原生模式下镜子非候选句不出图，其他工具意图仍优先；判断器模式由判断器先裁决，判为不画才进入天气、搜索等意图路由。Qwen 的 `prompt_extend` 会改写描述，显示描述不等于最终渲染所用描述；「改成动漫风」是重新生成新图，不保留原图构图，修改已有图应点「以此图修改」；已配置 Key 但 Seedream 未开通时，每次都会失败并提示「用千问画」。

## 本机监控（2026-10-11）

`watcher-mac/` 是 macOS 14+ 的独立 Swift Package，不改 Windows `desktop/`。数据流：本机 OCR → 只上报新增行 → `routers/local_watch.py` / `services/local_watch.py` 判断 → 用 `database.save_message` 写进聊天，同时保存 `watch_alerts`。不进入现有聊天路由、画像提取、匹配、危机流程或计费；提醒不扣草莓。截图和整页文字留在 Mac 内存，新增文字不落日志、不写 trace，持久化的只有提醒摘要。关键词/数值不调用模型，AI 使用阿里云千问或已启用的 Anthropic BYOK，Claude 失败不回退。

`CHLOE_LOCAL_WATCH=1` 默认开启，`0` 使全部监控接口返回 404；`CHLOE_DAILY_WATCH_JUDGE=500` 是每账号每日 AI 判断上限，开发模式与通用限流关闭也不跳过。设备令牌只显示一次，数据库仅存 SHA-256 哈希；不要记录或提交令牌，文件须为 `600`，用 `umask 077` 写入，泄露后立即在设置页吊销。旧库启动以 `CREATE TABLE IF NOT EXISTS` 建三张监控表，删号同事务清理。

已知局限：只支持 macOS；窗口最小化后截不到；OCR 可能有错字；只能看到窗口当前显示的内容。Chloe 页面关闭时不会实时弹出，但提醒照样落库。浏览器通知默认不弹，需用户主动允许。实现和验收细节见 `docs/tasks/2026-10-11-local-watch/03-report.md` 与 `watcher-mac/README.md`。

屏幕锁定或显示器休眠时 macOS 不允许截取窗口，期间无法监控。如果需要离开电脑时也能监控，可以在 系统设置 → 锁定屏幕 中延长自动锁定时间，但要自行权衡安全。截图状态随心跳按规则上报，后端只在内存保留 5 分钟并映射中文提示；设置页逐条显示正常、截图失败、窗口未找到或监控程序未在运行。

## 讨论群（第一期）

讨论群（第一期，仅后端）只有引擎与接口，默认关闭：`CHLOE_DISCUSS=1` 且用户名命中 `CHLOE_DISCUSS_USERS` 才开放，全部 `/discuss/*` 走 `discuss_user`。入口 `backend/discuss/`（流程 `engine.py`、后台 `runner.py`、存储 `store.py`、计费 `billing.py`、搜索 `research.py`）和 `backend/routers/discuss.py`。状态为 `planning`、`awaiting_start`、`running`、`paused`、`awaiting_user`、`done`、`closed`、`failed`；暂停、继续或重启都从第 1 轮重放，已完成的步骤命中 `discuss_steps` 缓存，不重复调模型。隐私：诉求、材料与成员发言发给各成员所用模型的厂商（阿里云百炼、DeepSeek、火山方舟或作者自带的厂商），搜索问题与任务目标发给阿里云百炼；分身进群时资料与私有长期记忆发给分身所用模型的厂商，其发言会进入群聊上下文、被其他成员的模型厂商看到；Key 只在调用时读取，不写库、日志或响应。联网搜索按次另扣草莓，与成员用哪个模型无关。细节见 `docs/ARCHITECTURE.md`。

## 讨论群界面（第二期）

入口文件：书签与抽屉在 `frontend/components/Sidebar.tsx` 和 `frontend/app/page.tsx`，三个页面在 `frontend/app/discuss/`，部件在 `frontend/components/discuss/`，类型与请求在 `frontend/lib/discuss.ts`。两条约定：侧栏不自己请求访问检查，权限由主页传入；凡是按状态决定显示什么，都写在 `frontend/lib/discussLogic.ts` 里。

## 讨论群聊天互通（第三期）

CHLOE_DISCUSS_CHAT、CHLOE_DISCUSS_CHAT_CARDS 默认关。入口 backend/discuss/chat.py、backend/discuss/cards.py。细节见 docs/ARCHITECTURE.md。
