# Chloe 设计系统权威规范（天青 · 建盏 · 素瓷）

版本基线：704c62a
适用范围：`frontend/app/`、`frontend/components/`、`frontend/lib/` 全量界面、样式与客户端交互代码

---

## 1. 产品哲学与九大工作台定位

### 1.1 器物美学：天青、建盏与素瓷

Chloe（克洛伊）不是堆满控制面板与霓虹徽章的通用 SaaS 后台，而是一件安静、温润、有分量的现代数字器物。视觉语言取法宋瓷与东方书案：

- 昼色取汝窑「天青」（微冷灰青釉底 `#D9E2DF`，墨色 `#1F2926`），清透克制，久视不刺目。
- 夜色取建窑「建盏」（深铁胎釉底 `#0F0E0D`，暖银毫白 `#EDE8DF`），幽深沉静，拒绝赛博霓虹紫与纯黑死白。
- 实底取定窑「素瓷」（`:root[data-solid]` 暖白宣底 `#F6F5F1`，`.dark[data-solid]` 玄墨实底 `#121210`），在关闭半透釉面或追求极致阅读清晰度时，以纯粹纸墨质感承托长文。
- 点睛唯一朱砂印色为 `--seal`（印泥红）与 `--stamp`（钤印底胎），仅用于主行动落款、品牌印章与关键提醒，绝不泛滥成大面积背景或装饰色块。

设计第一性原理：让字阶比例、呼吸留白、微刻边线（`1px` `--carve` / `--etch`）、器物表面层次与精准动效承担全部信息秩序，彻底摒弃装饰性 UI 镀铬、预标题眉标、嵌套边框笼子与无意义的视觉噪音。

### 1.2 九大工作台空间定位与首屏直达准则

所有工作台遵循功能直达（Direct-to-Workspace）原则，首屏直接进入核心创作或对话现场，严禁在工具页顶部插入营销式全屏横幅或三四列数字指标条：

1. 主对话工作台（`/`，`app/page.tsx`）
   全站中枢。左侧单列紧凑导航栏（`Sidebar`），中央为沉浸式对话卷轴（`ChatScrollArea` + `.gallery-reading-veil` 阅读轻纱 + `ChatBubble`），底部为自适应输入器（`Glaze` 底栏 + `ComposerImageMenu` + `ChatModelFooter`），右侧按需滑出七类抽屉面板（`.drawer-panel`）与案头停靠栏（`DeskDock`）。移动端退化为全高单栏与底部 `ChatMobileNav`。
2. 我的分身工作台（`/agents/me`）
   个人数字分身的人格设定、语调校准、知识边界与自动应答席位管理，采用表单与实时预览分栏结构。
3. 分身广场（`/agents`）
   公共分身名录与检索目录，首屏直入搜索筛选栏与素瓷名片网格，以清晰身份摘要与直接开聊动作为主轴。
4. 世界广场与灵魂匹配（`/plaza` 与 `/match`）
   图文动态流与同频连接场域。`/plaza` 以干净的方形影像与独立正文区呈现动态，图片表面保持零装饰遮挡；发布流与评论流层次分明。
5. 书斋长篇工作台（`/novels`）
   面向多章节小说与长文写作的沉浸书案，包含卷章目录（`ChapterList`）、正文撰写、设定集与成片转化对话框，强调低干扰长阅读行宽（`<= 65ch`）与清晰目录定位。
6. 短片工作室（`/studio`）
   从剧本拆解（`SourceChoices`）、分镜卡片（`StoryboardStage` / `StoryboardShotCard`）、片段合成（`ClipComposer`）到成片混音拼装（`AssemblyStage`）的多阶段影视制作台，依赖高可读的 `.readout` 等宽数字对齐（时长、帧序、报价）与明确阶段状态。
7. 讨论群工作台（`/discuss`）
   多智能体与多角色协同研讨空间，聚焦发言脉络、轮次推进与纪要沉淀。
8. 案头常驻伴读抽屉（`DeskDock` / `DeskFrame` / `DeskChaptersView`）
   跨会话可唤出的侧边书案（桌面端 `420px` / `476px` 定宽，移动端 `45dvh` 底抽屉），集中承载习惯追踪、读书笔记、章节摘录与待办事项；纯靠令牌表面与细刻线分界，不套 `.ceramic-card` 外壳。
9. 设置、历史归档与登录仪式页（`/settings`、`/history`、`/login`）
   - `/settings`：统一采用桌面 `160px + 1fr` 左题右器双栏网格（移动端折叠为单栏），管理模型偏好、主题画境、外部工具授权（`ExternalToolsSection`）与进化记忆（`EvolutionMemorySection`）。
   - `/history`：按北京时间自然日归档的全量检索账册，配备原生日期选择器与高亮命中摘要。
   - `/login`：全站唯一承担东方仪式感开场的独立门户页，左设竖排题跋（「气韵生动 · 器为神用」「天青建盏」「静默同行」），右置钤印与单焦点邀请码/验证码表单，克制留白。

---

## 2. 四套基础色板与八套画境主题（32 态令牌矩阵）

### 2.1 四套基础色板契约

`frontend/app/globals.css` 顶层定义四套键集合完全一致的基础色板，任何新增或修改不得破坏四块键名对称与 WCAG 2.x 对比度门禁（正文与说明文字相对真实合成底色对比度 `>= 4.5:1`，焦点环与非文本边界 `>= 3.0:1`）：

| 语义令牌 | 作用说明 | 昼·天青 `:root` | 夜·建盏 `.dark` | 昼·素瓷 `:root[data-solid]` | 夜·素瓷 `.dark[data-solid]` |
|---|---|---|---|---|---|
| `--bg` | 页面主胎底色 | `#D9E2DF` | `#0F0E0D` | `#F6F5F1` | `#121210` |
| `--bg2` | 次级底色与过渡底 | `#CBD7D3` | `#191714` | `#ECEAE3` | `#1A1916` |
| `--ink` | 一级主墨色（标题/正文） | `#1F2926` | `#EDE8DF` | `#1A1D1B` | `#ECEAE3` |
| `--ink2` | 二级副墨色（摘要/标签/辅助说明） | `#41504C` | `#A59D92` | `#525855` | `#A6A29A` |
| `--ink3` | 三级刻度色（仅限图标/装饰刻度，严禁作文字色） | `#52635E` | `#7A736A` | `#626865` | `#78726A` |
| `--seal` | 朱砂印泥主强调色（文字/焦点/语义强调） | `#A8322A` | `#E36F5D` | `#A8322A` | `#E56F5D` |
| `--stamp` | 印章实底色（仅限 `Seal.tsx` 与 `--seal-soft` 派生） | `#C53F35` | `#BD4537` | `#C53F35` | `#BF4537` |
| `--glaze` | 釉面半透容器底 | `rgba(241,246,244,.30)` | `rgba(28,25,22,.46)` | `#FFFFFF` | `#181715` |
| `--hi` | 浮层/素瓷卡片/模态框高亮实底 | `rgba(247,250,249,.68)` | `rgba(38,34,30,.72)` | `#FFFFFF` | `#1D1C19` |
| `--slip` | 悬停/选中浅泥浆态底色 | `rgba(31,41,38,.055)` | `rgba(255,245,230,.055)` | `rgba(26,29,27,.045)` | `rgba(255,248,236,.055)` |
| `--mount` | 内嵌托裱区/代码块/输入框底色 | `rgba(250,252,251,.55)` | `rgba(22,20,17,.66)` | `#F1EFE9` | `#161513` |
| `--carve` | 常规器物分割刻线（`1px`） | `rgba(31,41,38,.11)` | `rgba(255,240,215,.08)` | `rgba(26,29,27,.10)` | `rgba(255,245,230,.09)` |
| `--etch` | 次级极细内刻线（`1px`） | `rgba(31,41,38,.06)` | `rgba(255,240,215,.05)` | `rgba(26,29,27,.06)` | `rgba(255,245,230,.05)` |
| `--scrim` | 模态框顶层遮罩色 | `rgba(31,41,38,.18)` | `rgba(0,0,0,.45)` | `rgba(26,29,27,.22)` | `rgba(0,0,0,.55)` |

此外，别名 `:root` 块统一派生 `--seal-soft: color-mix(in srgb, var(--stamp) 12%, transparent)` 作为唯一允许的低饱和朱砂柔底；状态语义色仅保留 `--ok`（青绿通过态）与 `--amber`（琥珀警示态）。

### 2.2 八套画境主题与阅读轻纱

`frontend/app/gallery-themes.css` 在 `html[data-gallery="<id>"]` 维度上叠加八套艺术画境，与四种基础明暗/素瓷模式正交组合为 `4 x 8 = 32` 种受检主题态：

1. `song-mountain`（宋山烟雨 · 默认水墨青绿底韵）
2. `kyoto-moss`（京都苔庭 · 幽林苍苔色系）
3. `tokyo-rain`（东京夜雨 · 冷石青灰雨幕）
4. `kanagawa`（神奈川冲浪 · 靛蓝浪沫对比）
5. `aman-light`（安缦晨光 · 暖砂石灰岩与晨晖）
6. `bordeaux-midnight`（波尔多子夜 · 深酒红木与暖金微光）
7. `iceland-sand`（冰岛黑沙滩 · 玄武岩冷灰与雾白）
8. `mojave-dusk`（莫哈韦暮色 · 荒漠暮色陶土与岩影）

画境安全护栏：
- 主对话阅读区必须在 `data-chat-panel` 内、`chat-message-layer` 之前保留 `.gallery-reading-veil` 轻纱层，确保任何背景画境壁纸下气泡与正文的对比度恒定达标。
- 严禁修改四套基础色板与八套画境中已通过对比度矩阵校验的色值。

---

## 3. 锁死十级字阶与令牌颜色写法规范

### 3.1 字体栈与十级锁定 `--fs-*` 字阶

全站最多使用两套字体族（无衬线正文栈 `--font-sans-stack` 与人文衬线展示栈 `--font-serif-stack`），严禁为数字、价格、计时器或时间戳引入第三套等宽代码字体——所有数值列与统计读数一律使用 `.readout` 类（`font-variant-numeric: tabular-nums`）。

全站字号严格锁死在别名 `:root` 定义的 10 级 `--fs-*` 令牌与 `@theme inline` 映射的 `text-fs-*` 工具类上，严禁在任何 `.css` 中手写裸 `font-size`（顶层移动端输入框防缩放护栏 `max(var(--fs-16-5), 1em)` 等既有白名单除外），严禁在 `.tsx` 中使用 Tailwind 默认字号类（如 `text-xs`、`text-sm`、`text-base`、`text-lg`、`text-xl`、`text-2xl` 等）或任意像素字号 `text-[14px]`：

| 令牌 | 像素值 | Tailwind 工具类 | 默认行高契约 | 典型层级用途 |
|---|---|---|---|---|
| `--fs-11` | `11px` | `text-fs-11` | 紧凑单行 | 仅限次要角标、折叠区底部法律备案或快捷键提示，严禁置于首屏核心阅读流上方 |
| `--fs-12` | `12px` | `text-fs-12` | `calc(16 / 12)` | 时间戳、状态胶囊（`.tag`）、表格列头说明、辅助元数据 |
| `--fs-13` | `13px` | `text-fs-13` | `calc(20 / 13)` | 次级按钮、设置项说明、卡片页眉与底栏操作项、紧凑列表项 |
| `--fs-15` | `15px` | `text-fs-15` | `1.5` | 密集工作台控件正文、对话框正文、卡片主体摘要、导航项 |
| `--fs-16-5` | `16.5px` | `text-fs-16.5` | `1.65-1.75` | `body` 基准字号、主对话阅读流正文、长文段落与移动端输入框防缩放基线 |
| `--fs-18` | `18px` | `text-fs-18` | `1.45` | 卡片主标题、抽屉栏标题、分组小节主标题（`h2` / `h3`） |
| `--fs-22` | `22px` | `text-fs-22` | `calc(28 / 22)` | 工作台页面主标题（`h1`）、核心模态框主标题 |
| `--fs-30` | `30px` | `text-fs-30` | `1.2` | 独立门户章节大标题、空状态主视觉题字 |
| `--fs-46` | `46px` | `text-fs-46` | `1.08` | 仪式页展示级大字、天气或核心读数大号展示 |
| `--fs-76` | `76px` | `text-fs-76` | `1.0` | 超大号气象/仪式展示读数（配合 `.readout`） |

单页正文三字阶纪律：除页面主标题（`h1`）与导航品牌字标外，同一工作台正文区内的段落、列表与卡片应收敛在 3 个核心字阶（通常为 `text-fs-18` 小节标题、`text-fs-15` 或 `text-fs-16.5` 统一正文、`text-fs-13` 或 `text-fs-12` 辅助说明），同一正文流内的段落与列表项必须保持相同字号，不得把列表缩成说明小字。

### 3.2 颜色工具类强制语法 `[color:var(--...)]`

由于 Tailwind v4 对 `text-[var(--x)]` 存在字号与颜色歧义解析，全站所有自定义属性颜色类名必须遵守以下硬性语法（由 `test_design_system_gate.py` 静态拦截）：

1. 文字颜色必须显式声明 `color:` 前缀：
   正确：`text-[color:var(--ink)]`、`text-[color:var(--ink2)]`、`text-[color:var(--seal)]`
   严禁：`text-[var(--ink)]`、`text-(--ink)`
2. 背景、边框与装饰色统一使用括号 `var(...)` 形式：
   正确：`bg-[color:var(--hi)]`、`bg-[color:var(--mount)]`、`border-[color:var(--carve)]`
   严禁：`bg-(--slip)`、`border-(--carve)`、裸十六进制色值（如 `text-[#333]`、`bg-[#fff]`）、裸 `rgb()`/`rgba()` 内联颜色（案头 `components/desk/` 下更实行零十六进制、零 `rgb(` 绝对封锁）。
3. 严禁使用 shadcn 语义颜色类（如 `text-muted-foreground`、`bg-background`、`bg-secondary`、`text-primary`、`border-border`）与已废弃旧变量（`--dim`、`--rec`、`--amber-ink` 等）。
4. 严禁将 `--ink3` 用作任何文字前景色（仅允许用于非文本图标或装饰线，且不得承担唯一语义达标职责）。
5. 严禁在文字颜色类后追加斜杠透明度（如 `text-[color:var(--ink)]/60`），透明度降低会直接击穿 32 态对比度底线；次级文字一律改用 `text-[color:var(--ink2)]`。
6. 严禁在 `globals.css` 的 `--seal-soft` 定义与 `Seal.tsx` 之外直接引用 `var(--stamp)`。
7. 严禁在 `globals.css` 或 `page.tsx` 中引入 `@container` 或 `container-type` 容器查询（防止破坏固定视口抽屉与虚拟/长滚动层合成边界）。

---

## 4. 全站零粗体铁律

Chloe 奉行彻底的「宋刻轻墨」零粗体铁律——全站字重上限锁死为 `400`（Regular / Normal）：

1. 源码级禁令：
   在 `frontend/` 全部 `.tsx`、`.ts`、`.css` 中，严禁出现任何字重 `>= 500` 的声明，包括但不限于：
   - Tailwind 字重类：`font-medium`、`font-semibold`、`font-bold`、`font-extrabold`、`font-black`
   - CSS 属性与内联样式：`font-weight: 500/600/700/800/900/bold/bolder` 或 `fontWeight: 500+ / "bold"`
   - HTML 语义粗体标签：严禁书写 HTML b 标签与 strong 标签（`globals.css` 已将此类标签全局压平为 `font-weight: 400`，组件源码禁止新增）
2. 文档级禁令：
   本项目设计规范（`DESIGN.md`）、任务规格书（`02-spec.md`）与进化策略文件（`rsi_policy.md`）全程实行零加粗书写，严禁出现 Markdown 双星号加粗标记、双下划线加粗标记以及 HTML b 或 strong 标签。
3. 无粗体层级构建法：
   既然禁用粗体，信息主次依靠以下四项纯粹手段建立：
   - 字阶差：`text-fs-22`（页题） > `text-fs-18`（节题） > `text-fs-16.5` / `text-fs-15`（正文） > `text-fs-13` / `text-fs-12`（注脚）。
   - 墨色差：`--ink`（主墨）与 `--ink2`（副墨）形成天然的视觉退让；关键状态点缀 `--seal`。
   - 字体气质差：仪式标题或文学性章节题可调用 `--font-serif-stack`（`font-serif font-normal`），功能界面保持 `--font-sans-stack`。
   - 空间与刻线：以 `16px-32px` 段落呼吸间距与 `1px solid var(--carve)` 细刻线划分区块，远比加粗标题更显从容。

---

## 5. 三段素瓷卡片规范与 ExternalActionCard 准则

### 5.1 `.ceramic-card` 三段式解剖结构

`.ceramic-card` 是 Chloe 承载独立业务实体（待确认动作、外部工具连接器、广场作品、分镜单元）的标准器皿（`border-radius: 12px`，`background: var(--hi)`，釉面内高光与微投影）。每一张素瓷卡片内部最多划分为三个水平层次，层间仅以留白或单根 `1px` `--etch` / `--carve` 细刻线过渡：

1. 页眉标识区（Header Bar）
   左侧放置实体主名称（`text-fs-15` 或 `text-fs-16.5`，`text-[color:var(--ink)]`）与必要的来源副标（`text-fs-12`，`text-[color:var(--ink2)]`）；右侧放置单一状态胶囊（`.tag` / `.tag-amber` / `.tag-rec`）或时间戳（`.readout`）。严禁在主名称上方再叠一行大写英文眉标（eyebrow / kicker）。
2. 内容主体区（Body Stage）
   承载核心描述、键值参数摘要或预览内容（正文行宽 `<= 65ch`，`text-wrap: pretty`）。当主体内需展示结构化参数、目标摘要或错误信息时，使用无外框轻托裱底色块（`bg-[color:var(--mount)] rounded-[8px] px-3 py-2.5`，无 `border`）或顶底 `1px` `--etch` 分割行，严禁在 `.ceramic-card` 内部再套一层带 `border` 的矩形线框卡片（消除「卡套卡」双层牢笼感）。
3. 动作与回执底栏（Action / Status Footer）
   以 `border-t border-[color:var(--etch)] pt-3` 与主体区自然分隔。同一底栏最多呈现一个主行动按钮（`.btn .btn-primary`），可配一个轻量次级取消/收起动作（`.btn .btn-ghost` 或文本按钮），按钮最小触控高度 `>= 36px`（移动端关键操作 `min-h-10` 即 `40px`），禁止排成三四个并排线框按钮墙。

### 5.2 `ExternalActionCard` 六态排版契约

`frontend/components/ExternalActionCard.tsx` 是主对话流内承接外部工具写操作（如建日程、发消息、写文档）的安全确认闸口，必须严格满足以下交互与视觉契约：

1. 六种确定性状态清晰可辨：
   - `pending`（待确认）：展示动作标题、工具连接器名称、风险等级提示与参数摘要；底栏提供唯一的「确认执行」主按钮与「取消」次按钮。并发防重入锁（`busyRef.current`）在请求飞行期间必须锁死双按钮，防止双击重复触发外部副作用。
   - `executing`（执行中）：主按钮进入禁用态并呈现克制的文案反馈（「执行中…」），不跳动卡片高度。
   - `executed` / `succeeded`（已执行）：顶栏状态签转为青绿完成态，底栏收起操作按钮，转为安静的执行回执摘要与完成时间（`.readout`）。
   - `cancelled`（已取消）：状态签退为次墨色（`--ink2`），底栏隐藏操作按钮，仅留单行简明记录。
   - `expired`（已过期）与 `invalidated` / `failed`（已失效或失败）：以琥珀色或印泥色语义文字温和提示原因与重试指引，严禁使用高饱和刺眼红底框。
2. 零卡套卡去笼化：
   `ExternalActionCard` 外层已是 `.ceramic-card`。其内部的参数预览区与结果回执区一律采用轻底色托裱（`bg-[color:var(--mount)]`）加左缘或顶缘细微层次，去除多余的内层 `border` 矩形框，让参数键值以干净的对齐列表呼吸呈现。

---

## 6. 设置页「外部工具」与「进化记忆」排版准则

`/settings` 页面（及主对话内嵌设置抽屉）统摄全局配置，采用桌面端 `md:grid-cols-[160px_1fr]` 左题右器双栏网格、移动端单栏堆叠节奏。其中 `ExternalToolsSection.tsx` 与 `EvolutionMemorySection.tsx` 遵守以下专项排版准则：

### 6.1 外部工具区（`ExternalToolsSection`）

1. 连接器列表去笼化：
   每个外部连接器条目若已采用 `.ceramic-card` 承载，其内部的「工具能力清单」「授权凭据配置表单」「健康检查回执」必须通过 `border-t border-[color:var(--etch)]` 细刻线或纯粹背景色差（`bg-[color:var(--mount)]`）分段，严禁在卡片 `<li>` 内部继续嵌套带 `rounded-[8px] border` 的子卡片框。
2. 开关与模式选择去按钮墙：
   启用/停用切换、读写权限筛选或筛选视图时，优先使用分段切换条、语义复选/开关或简洁表单控件，不为每个次要子项堆砌一排等权重的描边按钮。
3. 风险与状态标识克制：
   只读能力与需确认写能力通过安静的语义文字或单一 `.tag` 区分，列表行保持统一基线对齐，数字配额与延迟统一加 `.readout`。

### 6.2 进化记忆区（`EvolutionMemorySection`）

1. 账册式可读性：
   进化记忆与经验教训（Lessons）本质是 Chloe 与用户共同沉淀的长期偏好账册。条目排版应像书案札记一样清爽：记忆正文使用统一的 `text-fs-15` 行高 `1.6`，来源类别、置信度或更新时间退居次行或尾注（`text-fs-12 text-[color:var(--ink2)]` + `.readout`）。
2. 操作降噪：
   筛选与排序结果保持不可变派生（`.toSorted()`），单条记忆的编辑与忘却（删除）操作保持轻量低干扰，空状态直接给出平实的一句话说明，不画夸张插画或虚假遥测指标。

---

## 7. 界面去噪七原则

融汇现代编辑级界面设计纪律，全站新建与重构界面严格执行以下七条去噪红线：

1. 禁预标题眉标（No Pre-Heading Eyebrows）：
   任何页面、抽屉或设置分区直接以 `<h1>` 或 `<h2>` 开口，严禁在标题上方悬挂大写英文小字、`01 / 04` 伪序号或「MODULE · STATUS」式装饰眉标。
2. 禁影像叠层杂讯（No Decorative Badges Over Media）：
   在世界广场（`/plaza`）等图文卡片中，图片容器（如 `aspect-square` 画框）专门呈现影像本身，严禁在图片四角叠加非交互性的「热门」火焰徽章、`#标签` 胶囊或 `+N` 贴纸角标。所有标签、热度与时间元数据一律移入图片下方的素瓷正文区内以纯排版层次呈现（多图计数等纯粹服务于画幅认知的极简指示若保留，亦不得堆叠成彩色徽章串）。
3. 禁卡套卡（No Nested Card Cages）：
   `.ceramic-card` 或抽屉面板内部严禁再嵌套带完整四周边框的子卡片；用 `16px-24px` 留白、`1px` `--etch` 分割线或无边框 `--mount` 浅底色分组。
4. 禁按钮墙（No Button Walls）：
   每个内容区块或卡片底栏最多保留一个主视觉 CTA；过滤、视图切换与档位选择一律采用分段单选组（`radiogroup`）、标签页（`tablist`）、开关（`switch`）或原生下拉框。
5. 禁虚假遥测与机械编号（No Fake Telemetry）：
   除非是短片分镜帧序或真实步骤向导，否则绝不在标题前加 `01`、`02` 或罗马数字，绝不放置闪烁的伪造「LIVE」绿点。
6. 禁 `transition-all` 与含糊缓动：
   所有 CSS 与 Tailwind 过渡必须显式点名受控属性（如 `transition-colors`、`transition-opacity`、`transition-[opacity,transform]`），时长控制在 `140ms-240ms` 之间，采用干净的减速曲线 `cubic-bezier(0.22, 1, 0.36, 1)`，严禁全站任何位置出现 `transition-all` 或 `transition: all`。
7. 严格尊重减少动态偏好：
   所有新增过渡、顶层对话框进出场动画与抽屉滑入必须在 `@media (prefers-reduced-motion: reduce)` 下立即归零或降级为瞬时切换，绝不强迫前庭敏感用户承受位移缩放。

---

## 8. 现代 Web Baseline 工程策略

Chloe 前端在遵循现代 Web 平台原生标准（Modern Web Guidance）的前提下，针对尚未在所有存量内核达成 Baseline Widely Available 的新特性，统一实施「原生优先 + 特性探测渐进回退 + 严守既有契约锁」的工程策略：

### 8.1 原生 `<dialog>`、`closedby="any"` 与 Safari 轻触关闭回退

1. 模态层统一归口原生 `<dialog>`：
   全站命令面板（`CommandPalette`）、确认弹窗（`ConfirmDialog`）及各类业务模态框统一采用原生 `<dialog>` 元素并通过 `ref.current.showModal()` 推入浏览器顶层（Top Layer），自动获得原生焦点捕获（Focus Trap）、背景层惰性化（Inert Background）、`Escape` 关闭语义与顶层堆叠（彻底告别手写 `z-50` 遮罩套 `div role="dialog"`）。
2. 共享 `.scrim-dialog` 静态类名契约：
   每个 `<dialog>` 标签的 `className` 必须为单一定长静态字符串字面量（或唯一 `const` 字符串标识符）且包含 `scrim-dialog`；严禁在 `<dialog>` 上使用动态拼接函数包裹类名，严禁使用 Tailwind `backdrop:` 变体。`<dialog>` 自身设为 `padding: 0`，内边距一律交给内部包裹容器，以确保点击坐标落点判定零误差。
3. 声明式轻触关闭与旧内核回退：
   在可点击遮罩关闭的模态 `<dialog>` 上声明原生 `closedby="any"`（不可点遮罩关闭的强制确认框可用 `closedby="closerequest"` 或按业务语义处理），同时通过 `'closedBy' in HTMLDialogElement.prototype` 特性探测为旧版 Safari 挂载成对的 `pointerdown` + `pointerup` 矩形边界外点击回退监听（校验按下与抬起均落在 `getBoundingClientRect()` 之外且 `target === dialog`，防止框内拖选文本滑出框外误关弹窗），并监听原生 `close` 事件同步 React 状态。

### 8.2 顶层进出场动画：`@starting-style` 与分离式 `transition-behavior: allow-discrete`

1. 离散顶层过渡：
   针对 `.scrim-dialog` 与 `.scrim-dialog::backdrop`，采用 `@starting-style` 定义首次进入顶层时的起始透明与微位移态（如 `opacity: 0; transform: translateY(6px) scale(0.985)`），并显式过渡 `opacity, transform, overlay, display`（遮罩层过渡 `opacity, overlay, display`）。
2. 严禁简写合并 `allow-discrete`：
   必须使用分离式长属性书写 `transition-property`、`transition-duration`、`transition-timing-function` 与独立的 `transition-behavior: allow-discrete;`。严禁把 `allow-discrete` 塞进 `transition` 简写（Firefox 与部分 Safari 版本在简写含 `allow-discrete` 或 `overlay` 时会整条丢弃过渡声明；分离式书写可确保不支持离散退场动画的浏览器依然平滑播放入场动画并安全退化为瞬时关闭）。
3. 严守双 `::backdrop` 规则上限：
   `globals.css` 全文严格只保留 `.scrim-dialog::backdrop` 与 `.dark .scrim-dialog::backdrop` 两条 `::backdrop` 选择器（且各自保留 `var(--scrim, ...)` 旧版 Safari 颜色兜底），`@starting-style` 以 CSS 原生嵌套形式置于 `.scrim-dialog::backdrop` 块内部，绝不派生第三条 `::backdrop` 规则。

### 8.3 模态滚动隔离与 `overscroll-behavior: contain`

1. 顶层背景防穿透：
   在 `.scrim-dialog::backdrop` 上声明 `overflow: hidden; overscroll-behavior: contain;`，利用现代顶层遮罩滚动链阻断机制防止模态框外滚轮穿透，严禁在打开弹窗时粗暴篡改 `document.body.style.overflow = "hidden"`（避免桌面滚动条消失引发全页水平抖动与滚动位置丢失）。
2. 独立滚动容器边界锁：
   在主对话视口（`ChatScrollArea`）、侧边抽屉与案头列表（`DeskFrame`）、命令面板结果列表（`CommandPalette`）、浮层菜单（`ComposerImageMenu`）与历史归档长列表（`history/page.tsx`）上统一施加 `overscroll-behavior: contain`（或 Tailwind `overscroll-contain`），阻止内部触底后带动底层页面橡皮筋回弹。

### 8.4 折叠下方长列表延迟渲染：`content-visibility: auto`

在历史记录按日分组卡片（`/history`）、书斋长章节目录（`ChapterList` / `DeskChaptersView`）等折叠下方重复渲染的长列表单元上，启用原生渲染跳过优化：
- 必须成对声明 `content-visibility: auto` 与贴近真实高度的 `contain-intrinsic-size: auto <估算高度>`（例如 `contain-intrinsic-size: auto 96px` 或通过共享工具类封装），既跳过视口外布局与绘制开销，又防止滚动条高度剧烈跳动。
- 严禁对首屏主视觉区域或包含需跨边界溢出浮层（未进顶层的绝对定位下拉菜单）的容器盲目施加 `content-visibility: auto`。

### 8.5 输入框内容自适应高：`field-sizing: content` 与渐进护栏

主对话底部消息输入 `<textarea>`（`app/page.tsx`）采用 CSS `field-sizing: content`（配合 `min-h` 与 `max-h-[120px]` 上限约束）实现零重排原生增高；同时考虑到 Safari / Firefox 存量兼容与既有契约测试锁，将原有的 `scrollHeight` 测量逻辑包裹在 `typeof CSS === "undefined" || !CSS.supports("field-sizing", "content")` 条件回退内——支持的浏览器完全交由 CSS 引擎原生排版，旧内核无缝回退至 `Math.min(el.scrollHeight, 120)`。

### 8.6 文本排版均衡：`text-wrap: balance` 与 `text-wrap: pretty`

- 页面主标题、空状态标题、登录仪式标题与模态框标题（`<= 6` 行短标题）施加 `text-wrap: balance`（`text-balance`），消除末行孤字与参差断行。
- 对话气泡正文、卡片说明段落、进化记忆条目与错误提示长句施加 `text-wrap: pretty`（`text-pretty`），改善多行尾字孤立，且在不支持内核上零成本自然退化。

### 8.7 原生开关控件：`<input type="checkbox" switch>`

短片工作室片段合成器（`ClipComposer.tsx`）等原生二态开关控件，在保留 `type="checkbox"` 与 `role="switch"` 无障碍语义的基础上，补齐 HTML 标准布尔属性 `switch`（在 TypeScript JSX 中通过 `{...({ switch: "" } as Record<string, string>)}` 类型安全注入，严禁使用 `as any`、`namespace` 或 `@ts-ignore`），使支持原生触觉轨道开关的内核获得原生开关呈现，其余浏览器平滑回退为 `accent-[color:var(--ink)]` 复选框且完整保留键盘空格切换与屏幕阅读器播报。

### 8.8 现代 JavaScript 数据原语：`.toSorted()`、`Object.groupBy()` 与 `TextDecoder`

1. 不可变排序 `.toSorted()`（Baseline Widely Available）：
   全面替代 `[...arr].sort(...)` 与 `arr.slice().sort(...)` 等先浅拷贝再原地变异的冗余写法（覆盖 `DeskChaptersView`、`AssemblyStage`、`SourceChoices`、`StoryboardShotCard`、`StoryboardStage`、`evolutionMemory`、`history/page` 等），直接以 `arr.toSorted(compareFn)` 表达零副作用派生。
2. 分组聚合 `Object.groupBy()`（Baseline 2024）：
   替代手动初始化空对象并在 `forEach` 中判空 `push` 的样板循环（覆盖 `history/page.tsx` 与 `app/page.tsx` 的按日消息归组）。使用 `Object.groupBy` 时须注意其返回值为空原型对象 `Partial<Record<K, T[]>>`，消费分组值时做空数组兜底 `?? []`，且必须完整保留既有业务日期键计算语句（如北京时间格式化调用）。
3. 二进制字节解码 `TextDecoder`（Baseline Widely Available）：
   在解析本地参考图文件头魔数（如 `localReferenceImages.ts` 校验 WebP 容器的 `"RIFF"` 与 `"WEBP"` 字节段）时，统一采用 `new TextDecoder().decode(header.subarray(0, 4))`（或 `slice`）替代 `String.fromCharCode(...bytes)` 展开调用，避免长字节数组触发调用栈溢出并明确表达字节到文本的解码意图（注：面向 `btoa` 的任意二进制 Latin-1 字节桥接不属于 UTF-8/ASCII 文本解码，保持既有安全编码路径不误改）。
