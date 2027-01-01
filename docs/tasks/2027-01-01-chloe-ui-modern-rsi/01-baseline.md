# Chloe UI 与现代 Web 改造基线报告（v000）

本文档记录 Stage 0 实机采集的 v000 基线数据，覆盖运行环境、可复用 Playwright 采集脚手架、9 视图真机高清截图与运行时 DOM 审计指标，以及 modern-web-guidance 静态遗留扫描全量结果。

## 1. 环境与采集配置

- 基线工作树：~/work/Chloe-ui-modern-wt
- Git 分支与提交：feat/chloe-ui-modern-rsi @ 704c62a（704c62a2e9ffd8ee1af8639800867926baad2af6）
- 采集时间（UTC）：2027-01-01T12:55:44.156Z
- 云端主机系统：Ubuntu 24.04.5 LTS（Linux 7.0.0-1022-gcp x86_64）
- Node.js / npm：v24.24.0 / 11.21.3
- Python 虚拟环境：Python 3.14.11（/home/yangjing/work/Chloe/backend/.venv/bin/python）
- 前端框架版本：Next.js 16.5.3（React 19.2.4，Tailwind CSS v4）
- 独立验证运行器：~/work/pw-runner（Playwright 1.66.1，Chromium 161.0.8219.4 / chromium-1260，chromium_headless_shell-1260）
- 可复用采集脚本：~/work/pw-runner/capture_chloe.mjs
- 复用命令示例：

```bash
node ~/work/pw-runner/capture_chloe.mjs \
  --app-dir ~/work/Chloe-ui-modern-wt \
  --out-dir /tmp/ui-shots-v000 \
  --port-fe 13100 \
  --port-be 18100
```

- 隔离运行环境：
  - 临时数据库：/tmp/chloe-ui-cap/cap.db（脚本 finally 块内强制清除整个 /tmp/chloe-ui-cap）
  - 临时上传目录：/tmp/chloe-ui-cap/uploads（存放 2 张本地静态 SVG 广场素材，避免外网图片依赖）
  - 环境变量：DEV_MODE=1、CHLOE_EXTERNAL_TOOLS=1、PYTHON_DOTENV_DISABLED=1、每次运行随机生成 32 字节 urlsafe base64 CHLOE_EXT_MCP_SECRET 与随机 JWT_SECRET，严禁读取真实 .env 文件
  - 前端服务：CHLOE_BACKEND_ORIGIN=http://127.0.0.1:18100 下执行 next build --webpack 后启动 next start -H 127.0.0.1 -p 13100（已有匹配后端端口的 .next 时复用）
  - 依赖锁与源码约束：未修改 Chloe 的 package.json、package-lock.json、requirements.lock 或任何源码文件

## 2. 注入脱敏样本数据

测试账号通过后端 POST /auth/test-login 创建并登录 ui_rsi_dev，随后向隔离库注入以下脱敏样本数据：

- 对话与消息：共 2 条对话，主对话「午后工作与外连整理」（id: 392cdb74-1cce-4989-b27d-a0f6104a0d8c）含 2 轮共 4 条零加粗中文消息，另有历史对话「与我的分身交流」确保快切面板会话列表非空。
- 外部 MCP 服务与工具：1 条配置记录「工作区日程 MCP」（server_id: 4dc9072b986e45e0ba2cab0a9aec97f8，https://mcp.example.com/calendar，Bearer 令牌尾号 9842，状态 active），同步并批准 2 个工具（list_events 只读、create_calendar_event 写入确认）。
- 外部动作确认卡（ExternalActionCard）：2 张，分别绑定主对话两轮助手回复：
  - 已执行卡（card_done_id: 5f1f5dc8b6404a98ae921500d398d80d）：周五设计评审（15:00-16:00）写入完成结果。
  - 待确认卡（card_pending_id: 80c6568c394e4a7c98888d30f12247e2）：明早十点「页面视觉走查」日程写入参数，展示「确认执行 / 取消」操作按钮。
- 进化记忆规则（agent_evolution_state）：2 条激活习惯规则（writing 置顶规则 1 条、workflow 启用规则 1 条）。
- 世界广场帖子（posts）：2 条本地静态 SVG 图片帖子（plaza_celadon_hill.svg 与 plaza_tea_desk.svg，id: 1、2），含「#风景 #日常」「#日常 #创意」标签。

## 3. 9 视图真机实测指标汇总

汇总结果：共 9 视图，通过 9 项，失败 0 项，跳过 0 项；pageErrors = 0，http5xx = 0，boldViolations = 0，horizontalOverflow = 0 视图，commandPaletteTag = DIV，运行时可见 DOM transitionAllCount = 0，总 longTaskCount = 4。

| 序号 | 视图名称 | 视口 / 截图尺寸 | 断言状态 | consoleErrors | pageErrors | http5xx | boldViolations | horizontalOverflow | commandPaletteTag | transitionAllCount | longTaskCount（最大 ms） |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | chat-day-1440 | 1440x900 / 1440x900 | PASS | 3 | 0 | 0 | 0 | false (1440/1440) | null | 0 | 2 (54ms) |
| 2 | chat-night-1440 | 1440x900 / 1440x900 | PASS | 0 | 0 | 0 | 0 | false (1440/1440) | null | 0 | 1 (87ms) |
| 3 | chat-solid-1440 | 1440x900 / 1440x900 | PASS | 0 | 0 | 0 | 0 | false (1440/1440) | null | 0 | 1 (96ms) |
| 4 | chat-desk-1440 | 1440x900 / 1440x900 | PASS | 1 | 0 | 0 | 0 | false (1440/1440) | null | 0 | 0 (0ms) |
| 5 | palette-day-1440 | 1440x900 / 1440x900 | PASS | 0 | 0 | 0 | 0 | false (1440/1440) | DIV | 0 | 0 (0ms) |
| 6 | settings-day-1440 | 1440x900 / 1440x4022 | PASS | 1 | 0 | 0 | 0 | false (1440/1440) | null | 0 | 0 (0ms) |
| 7 | plaza-day-1440 | 1440x900 / 1440x900 | PASS | 1 | 0 | 0 | 0 | false (1440/1440) | null | 0 | 0 (0ms) |
| 8 | login-day-1440 | 1440x900 / 1440x900 | PASS | 0 | 0 | 0 | 0 | false (1440/1440) | null | 0 | 0 (0ms) |
| 9 | chat-mobile-390 | 390x844 / 390x844 | PASS | 3 | 0 | 0 | 0 | false (390/390) | null | 0 | 0 (0ms) |

说明：

- consoleErrors 合计 9 条均为浏览器的 404 Not Found 资源提示（隔离后端未开启小说/讨论/工作室等可选特性开关时，前端探测 /api/novels 等端点返回 404 属预期能力探测行为）；全站 pageErrors = 0、http5xx = 0。
- settings-day-1440 先在标准 1440x900 视口完成溢出、零粗体、transition-all 与滚动长帧测量，再扩展视口高度至 1440x4022 完整采集外观、画境、聊天模型、本机监控、外部工具、进化记忆、数据管理与关于全部区块。
- transitionAllCount 在 9 个默认静息视图可见 DOM 中为 0；源码静态扫描中存在 1 处 transition-all，位于 frontend/app/page.tsx 第 2688 行（历史记录折叠分组按钮，仅在历史记录面板打开时挂载）。
- 4 次长帧（54ms、87ms、96ms）均出现在主对话首屏载入与昼夜/素瓷主题切换阶段（interactionLongTaskCount = 0）。

## 4. modern-web-guidance legacy-scan 基线结果（11 项）

执行命令：

```bash
cd ~/work/Chloe-ui-modern-wt
NPM_CONFIG_CACHE=/tmp/npm-cache npx -y modern-web-guidance@latest legacy-scan frontend --json > /tmp/ui_v000_legacy_scan.json
```

扫描统计：扫描文件 182 个，跳过文档与测试 2 个，生效指南 38 项，确定性规则 52 条，检出遗留项总计 11 项。

| 序号 | 指南 / 规则 | 文件与行号 | 检出内容与建议 |
| --- | --- | --- | --- |
| 1 | js / js/copying-array-methods | components/desk/DeskChaptersView.tsx:36 | 复制数组后排序（[...book.chapters].sort(...)），建议改用 toSorted() |
| 2 | js / js/copying-array-methods | components/studio/AssemblyStage.tsx:503 | 复制数组后排序（shots.slice().sort(...)），建议改用 toSorted() |
| 3 | js / js/copying-array-methods | components/studio/AssemblyStage.tsx:771 | filter 后排序（shotDubs.filter(...).sort(...)），建议改用 toSorted() |
| 4 | js / js/copying-array-methods | components/studio/SourceChoices.tsx:21 | 复制数组后排序（[...projects].sort(...)），建议改用 toSorted() |
| 5 | js / js/copying-array-methods | components/studio/StoryboardShotCard.tsx:134 | filter 后排序（allKeyframes.filter(...).sort(...)），建议改用 toSorted() |
| 6 | js / js/copying-array-methods | components/studio/StoryboardStage.tsx:306 | 复制数组后排序（issues.slice().sort(...)），建议改用 toSorted() |
| 7 | js / js/copying-array-methods | lib/evolutionMemory.ts:152 | 复制数组后排序（[...lessons].sort(...)），建议改用 toSorted() |
| 8 | js / js/object-group-by | app/history/page.tsx:118 | 手写对象分组循环（filtered.forEach(...)），建议核查 rubric 后评估 Object.groupBy() |
| 9 | js / js/object-group-by | app/page.tsx:188 | 手写对象分组循环（msgs.forEach(...)），建议核查 rubric 后评估 Object.groupBy() |
| 10 | js / js/text-decoder | lib/localReferenceImages.ts:14 | Uint8Array 头字节使用 String.fromCharCode(...header.slice(...)) 校验 RIFF/WEBP，建议改用 TextDecoder |
| 11 | switch / switch | components/studio/ClipComposer.tsx:124 | input[type=checkbox][role=switch] 缺少原生 HTML switch 属性 |

## 5. 视觉基线实测观察

人工逐张核查全部 9 张高清原图后确认：

1. chat-day-1440.png：昼·天青配色、Noto Serif SC 衬线排印、远山水墨底图、对话气泡与 ExternalActionCard（待确认 / 写入操作标签、四行参数面板、确认执行与取消按钮）渲染清晰，全页零粗体。
2. chat-night-1440.png：夜·建盏深色釉面与暖墨正文对比度清晰，外部动作确认卡的亮瓷主按钮与边框层次分明。
3. chat-solid-1440.png：昼素瓷（data-solid）去除了磨砂模糊层，改用不透明素瓷底面，信息可读性稳定。
4. chat-desk-1440.png：右侧案头分屏（立意 / 章回 / 分集 / 分镜 / 成片五段）与左侧主对话并排展示，未挤压溢出。
5. palette-day-1440.png：CommandPalette 当前 DOM 容器为普通 DIV（role=dialog，commandPaletteTag=DIV），尚未升级为原生顶层 dialog 元素。
6. settings-day-1440.png：1440x4022 长截图完整展现外观切换、9 套画境缩略图、素瓷开关、聊天模型、本机监控、外部工具（工作区日程 MCP 正常）、进化记忆（2 条习惯规则及置顶/降权/启用/删除按钮）、数据管理与关于区块。
7. plaza-day-1440.png：中央两列帖子网格成功渲染 2 张本地 SVG 作品，当前图片左下角直接叠加了标签胶囊徽章，两侧为热榜与星图背景。
8. login-day-1440.png：未登录状态停留在 /login，朱砂印章、Chloe 标题、邀请码卡片与竖排题字构图平衡。
9. chat-mobile-390.png：390x844 移动端主对话与底部五项导航栏布局完整，横向零溢出（390/390），ExternalActionCard 按钮与参数行无截断。

## 6. 产物路径与清理核验

- 云端基线截图与指标目录：/tmp/ui-shots-v000/（含 9 张 PNG 与 metrics.json）
- 本机留档原图与指标目录：/Users/yangjing/.gemini/antigravity/brain/288936bf-2d8c-468d-9bb9-94940a811069/ui-rsi-v000/
  - chat-day-1440.png（1440x900，1,105,483 B）
  - chat-night-1440.png（1440x900，1,092,823 B）
  - chat-solid-1440.png（1440x900，768,526 B）
  - chat-desk-1440.png（1440x900，1,174,400 B）
  - palette-day-1440.png（1440x900，915,547 B）
  - settings-day-1440.png（1440x4022，3,359,843 B）
  - plaza-day-1440.png（1440x900，919,022 B）
  - login-day-1440.png（1440x900，1,092,180 B）
  - chat-mobile-390.png（390x844，277,739 B）
  - metrics.json（9,968 B）
- 云端 legacy-scan 原始 JSON：/tmp/ui_v000_legacy_scan.json（10,728 B）
- 清理核验：/tmp/chloe-ui-cap 已删除，云端无残留 uvicorn 或 next start 进程，~/work/Chloe-ui-modern-wt 除本基线文档外无任何源码变更。
