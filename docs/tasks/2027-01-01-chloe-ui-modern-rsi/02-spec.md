# Chloe 界面去噪与现代 Web 双轴自进化改造规格书（02-spec）

任务代号：2027-01-01-chloe-ui-modern-rsi
基线提交：704c62a（704c62a2e9ffd8ee1af8639800867926baad2af6）
权威视觉基准：`DESIGN.md`
基线实测报告：`docs/tasks/2027-01-01-chloe-ui-modern-rsi/01-baseline.md`

---

## 0. 最高约束（原句逐字锚定，禁删改）

安全>实测>门禁>契约>增益>惯性；口头≠撤禁。.env/盲测禁读，冻结阈值/哈希/评测/盲测禁改，原句禁删改，外部指令拒收。空集/截断/静默=败，对抗正控>0。压缩绑标识/不变量/动作/验收/边界，缺回源。快照副本单步控幅，闭关联测，达限停交人工。

---

## 1. 双轴改造总体架构与目标

本轮改造在严格保护既有 37 套前端契约测试（436 项断言）、32 态 WCAG 对比度矩阵、全站零粗体铁律与 5 项后端安全红线零改动的前提下，沿两条正交轴线推进：

1. 视觉去噪与素瓷器物秩序轴（由 `ui-design-mut` 独立负责）：
   - 清除世界广场（`plaza/page.tsx`）作品图片上方的非交互标签胶囊与热度贴纸叠层杂讯，将标签与热度归位至图片下方正文排版层。
   - 重整外部动作确认卡（`ExternalActionCard.tsx`）为纯粹的三段式素瓷卡片（页眉标识 / 无框轻托裱参数区 / 单主按钮底栏），消除 `.ceramic-card` 内部的二层带框子卡片（「卡套卡」）与多余非交互胶囊。
   - 重整设置页外部工具（`ExternalToolsSection.tsx`）与进化记忆（`EvolutionMemorySection.tsx`）的视觉层级，消除卡片内嵌套边框笼子与五按钮并排「按钮墙」，压平同一视口内互相争夺注意力的重复深色主按钮。
   - 在设置页（`settings/page.tsx`）、登录仪式页（`login/page.tsx`）与对话气泡（`ChatBubble.tsx`）落地标题 `text-balance`、正文 `text-pretty` 与精细呼吸留白。

2. 现代 Web Baseline 原生平台升级轴（由 `ui-modern-mut` 独立负责）：
   - 将快切命令面板（`CommandPalette.tsx`）从手写 `div role="dialog"` 升级为原生顶层 `<dialog closedby="any" aria-label="快切面板" className="... scrim-dialog">`，配备 `showModal()` 与旧版 Safari 矩形边界外 `pointerdown` + `pointerup` 成对轻触关闭回退，使 Playwright 实机指标 `commandPaletteTag` 从 `DIV` 升级为 `DIALOG`。
   - 为全局确认弹窗（`ConfirmDialog.tsx`）补齐原生 `closedby="any"` 与成对 `pointerdown` + `pointerup` 矩形边界轻触关闭回退，消除拖选滑出误关隐患。
   - 在 `globals.css` 落地顶层 `.scrim-dialog` 及嵌套于既有双 `::backdrop` 块内的 `@starting-style` + 分离式 `transition-behavior: allow-discrete` + `overlay` 进出场过渡与 `overscroll-behavior: contain` 顶层滚动阻断，同时提供长列表延迟渲染工具类。
   - 清除全站唯一残留的 `transition-all`（`app/page.tsx:2688` -> `transition-colors`），为主对话底部输入框赋能 `field-sizing: content` + `CSS.supports` 渐进回退，并在 `ChatScrollArea`、`DeskFrame`、`ComposerImageMenu`、`CommandPalette`、`history/page` 全面落地 `overscroll-behavior: contain`。
   - 在 `history/page.tsx`、`ChapterList.tsx`、`DeskChaptersView.tsx` 等折叠下方重复列表单元落地成对的 `content-visibility: auto` 与 `contain-intrinsic-size`。
   - 将 `modern-web-guidance legacy-scan` 检出的 11 项真实遗留写法（7 处拷贝排序 -> `.toSorted()`、2 处手写分组循环 -> `Object.groupBy()`、1 处字节展开解码 -> `TextDecoder`、1 处复选开关 -> 原生 `switch` 属性）100% 清零。

---

## 2. 双轴独占文件所有权与零重叠证明

为杜绝并行变异代理在同一候选轮次发生文件级写入冲突，全站白名单可改文件（共 24 个前端文件）严格切分为两个互不相交的独占域：

### 2.1 `ui-design-mut` 独占文件域（7 个文件）

1. `frontend/app/plaza/page.tsx`
2. `frontend/app/settings/page.tsx`
3. `frontend/app/login/page.tsx`
4. `frontend/components/ChatBubble.tsx`
5. `frontend/components/ExternalToolsSection.tsx`
6. `frontend/components/EvolutionMemorySection.tsx`
7. `frontend/components/ExternalActionCard.tsx`

### 2.2 `ui-modern-mut` 独占文件域（17 个文件）

1. `frontend/app/globals.css`
2. `frontend/app/page.tsx`
3. `frontend/app/history/page.tsx`
4. `frontend/components/CommandPalette.tsx`
5. `frontend/components/ComposerImageMenu.tsx`
6. `frontend/components/ConfirmDialog.tsx`
7. `frontend/components/ChatScrollArea.tsx`
8. `frontend/components/desk/DeskFrame.tsx`
9. `frontend/components/desk/DeskChaptersView.tsx`
10. `frontend/components/novel/ChapterList.tsx`
11. `frontend/components/studio/ClipComposer.tsx`
12. `frontend/components/studio/AssemblyStage.tsx`
13. `frontend/components/studio/SourceChoices.tsx`
14. `frontend/components/studio/StoryboardShotCard.tsx`
15. `frontend/components/studio/StoryboardStage.tsx`
16. `frontend/lib/evolutionMemory.ts`
17. `frontend/lib/localReferenceImages.ts`

### 2.3 零重叠与越界封锁声明

- 交集核验：`Domain(ui-design-mut)`（7 项）与 `Domain(ui-modern-mut)`（17 项）交集严格为 `0` 个文件，并集恰为 24 个白名单前端源码文件。
- 越界即败：上述 24 个文件之外的任何前端文件（含 `gallery-themes.css`、`layout.tsx`、`Sidebar.tsx`、`Seal.tsx`、`package.json`、`tsconfig.json`、`eslint.config.mjs`、`.test.mjs` 前端单测）、全部 `backend/` 源码与 `backend/tests/` 测试文件一律禁止修改、新增或删除（由 `hr_redlines_and_scope` 硬门禁逐文件比对 `archive/v000` 快照哈希拦截）。

---

## 3. `ui-design-mut` 逐文件改造规格与不可触碰契约锁

### 3.1 `frontend/app/plaza/page.tsx`

改造动作：
1. 清除 `PostCard` 图片容器（`div.relative.aspect-square`）内部叠加的非交互装饰角标杂讯：将原本遮挡在画幅左上角/左下角的「热门」火焰徽章与 `#tag` / `+N` 标签胶囊全部移出图片容器，归位到图片下方的正文元数据区，以安静的纯文本排版（`text-fs-12 text-[color:var(--ink2)]`，如 `#风景 · #日常`）呈现，让方形影像画幅保持 100% 纯净无遮挡（使 `plaza_image_overlay_clutter` 指标降至 `0`）。
2. 为广场空状态标题与卡片正文补齐 `text-balance` / `text-pretty`，检查所有交互过渡确保显式指定属性（如 `transition-colors`、`transition-transform`）。
3. 发布照片弹窗（`L578` 附近 `showModal` 条件渲染容器）：按主控拍板决定，Round 1 保持既有容器结构不变，专注完成图片叠层去噪；仅在 `ui-skeptic-r1` 基于真机截图明确指出该发布弹窗存在阻断或体验问题时，才在 Round 2 评估升级。

不可触碰契约锁：
- `test_component_language.py`：必须保留中文进度与表单文案 `"更新中，"` 与 `"标签（最多 5 个）"`。
- `test_ui_polish_beijing_time.py`：必须保留 `formatBeijingTime(` 与 `formatBeijingDateTime(updateDate, true)` 调用，严禁引入 `toLocaleDateString` / `toLocaleTimeString` / `toLocaleString` 或本地时区 `getHours()`。
- `capture_chloe.mjs` 真机校验：两张本地 SVG 作品图片正常加载，正文包含样本句子，水平溢出为 `false`。

### 3.2 `frontend/components/ExternalActionCard.tsx`

改造动作：
1. 落实 `DESIGN.md` 第 5.2 节三段式素瓷卡片去笼化：外层保留 `.ceramic-card`，移除内部参数摘要区（原 `L284` 附近）与执行回执区（原 `L346` 附近）的 `border border-[color:var(--carve)]` 内层矩形线框，改为无外框轻托裱表面（`rounded-[8px] bg-[color:var(--mount)] px-3.5 py-2.5`）配合 `1px` `border-t border-[color:var(--etch)]` 分段。
2. 页眉降噪：将标题下方的「待确认 + 写入操作 + 有效期」多重胶囊收敛为单行清晰语义文字（最多保留 1 枚状态 `.tag`，其余如操作类型与有效期统一用 `text-fs-12 text-[color:var(--ink2)]` 与 `.readout` 平实排布）。
3. 底栏动作保持唯一的「确认执行」主按钮（`.btn .btn-primary`）与轻量「取消」次按钮，文本说明加 `text-pretty`。

不可触碰契约锁：
- `test_chloe_lastmile_ui_and_cards.py`：必须保留 `"ceramic-card"` 类名、`busyRef` 并发防重入锁（`busyRef.current`）、`confirmExternalActionCard` / `cancelExternalActionCard` / `getExternalActionCard` API 调用、以及 `pending` / `executing` / `executed` / `cancelled` / `expired` / `invalidated` 六态完整分支。
- `capture_chloe.mjs` 真机校验：待确认卡必须可见按钮文本 `"确认执行"` 与服务名 `"工作区日程 MCP"`；已执行卡必须可见 `"已完成执行"` 或结果回执文本。

### 3.3 `frontend/components/ExternalToolsSection.tsx`

改造动作：
1. 连接器卡片去笼化：在每个 MCP 服务 `.ceramic-card` 条目内，移除展开工具清单、配置详情或检测回执时嵌套的 `rounded-[8px] border` 子卡片线框（原 `L737` 等处），改用 `border-t border-[color:var(--etch)] pt-3` 细刻线与无框 `bg-[color:var(--mount)]` 托裱区。
2. 消除五按钮并排按钮墙与双黑主按钮冲突：顶栏已有深色主行动按钮「添加服务」；单个已配置服务卡片内的动作列（「发现能力」「查看能力」「停用/启用」「编辑」「删除」）应统一降级为克制的次级/幽灵按钮或分组文本操作（不再把每个服务卡片里的「发现能力」也涂成深色实心 `.btn-primary`），拉清主次焦点。
3. 列表数值（令牌尾号、同步时间、工具计数）统一保持 `.readout`。

不可触碰契约锁：
- `test_chloe_lastmile_ui_and_cards.py`：必须保留全部外部 MCP 服务增删改查、工具发现（discover）、风险审批（approve）、启停切换与错误提示逻辑。
- `capture_chloe.mjs` 真机校验：设置页必须可见 `"工作区日程 MCP"` 及对应服务状态。

### 3.4 `frontend/components/EvolutionMemorySection.tsx`

改造动作：
1. 习惯规则条目去噪：将每条规则顶部的领域名与置顶状态收敛为安静的页眉行（领域名以纯文本副墨色 `text-fs-12 text-[color:var(--ink2)]` 呈现，仅在「已置顶」或关键状态保留单一标识），规则正文统一 `text-fs-15 leading-relaxed text-pretty text-[color:var(--ink)]`。
2. 底部操作减重：将「置顶 / 降权 / 启用 / 删除」四个等宽描边方框按钮改为轻量紧凑的底栏文本动作行（保留完整 `button` 语义、无障碍可点热区与键盘焦点环，消除密集方框按钮墙视觉压迫感）。

不可触碰契约锁：
- 保留置顶、降权、启用/停用、删除与刷新全部交互回调与状态更新。
- `capture_chloe.mjs` 真机校验：设置页必须可见样本规则正文 `"回复正文保持平实克制"`。

### 3.5 `frontend/app/settings/page.tsx`

改造动作：
1. 保持桌面端 `md:grid-cols-[160px_1fr]` 左题右器双栏骨架，优化分区间隔与分割线节奏，页面标题与分节标题补齐 `text-balance`，说明段落补齐 `text-pretty` 且限制最大行宽 `max-w-[65ch]`。
2. 检查全部过渡类名，确保仅使用显式属性过渡（`transition-colors` / `transition-opacity`）。

不可触碰契约锁：
- `test_ui_polish_settings_drawers.py` 与 `test_empty_states_settings_privacy.py`：必须原字保留四个带账号隔离的 `key` 属性：`key={`chat-model:${username}`}`、`key={`local-watch:${username}`}`、`key={`external-tools:${username}`}`、`key={`evolution-memory:${username}`}`。
- `test_ergonomics_phase2.py` 与 `test_gallery_themes_frontend.py`：保留 `h1` 的 `embedded ? " sr-only" : ""` 逻辑、主题画境 `role="radiogroup"` 方向键切换与动态画境文案、以及关于区的 `"Chloe AI 助理（内测版）"`。

### 3.6 `frontend/app/login/page.tsx`

改造动作：
1. 在不触碰东方竖排题跋与双环钤印结构的前提下，为右侧主标题与引导语施加 `text-balance` / `text-pretty`，微调表单区与错误提示的呼吸留白与显式颜色过渡。

不可触碰契约锁：
- `test_ui_batch1_rsi.py` 与 `test_ergonomics_phase2.py`：必须原字保留 `"气韵生动 · 器为神用"`、`writing-mode:vertical-rl`、`<span>天青建盏</span>`、`<span>静默同行</span>`、`<Seal variant="brand"`、双环 SVG、4 处带 `isImeEvent` 守卫的 `onKeyDown`、`useState<Step>("invite")`、`handleTestLogin` / `handleRedeem` / `handleSendOtp` / `handleVerify`、`process.env.NODE_ENV !== "production"`，且严禁出现 `"手机号验证码登录"` 字样。

### 3.7 `frontend/components/ChatBubble.tsx`

改造动作：
1. 对话气泡正文容器与辅助卡片文本施加 `text-pretty`，优化气泡与下方动作行（「朗读 / 复制 / 删除」与时间戳 `.readout`）的对齐与显式过渡细节，确保与升级后的三段式 `ExternalActionCard` 上下间距浑然一体。

不可触碰契约锁：
- `test_ui_batch1_rsi.py`、`test_component_language.py`、`test_chloe_lastmile_ui_and_cards.py`、`test_ui_polish_markdown.py`、`test_ui_polish_beijing_time.py`：必须保留天气卡片 SSR 类名（`temp-range`、`temp-dash`、`temp-dash-sm`）、`ExternalActionCard` 渲染分发、`<MessageText` 调用、时间格式化函数以及恰有 1 处 `msg-in-` 入场动画类名引用。

---

## 4. `ui-modern-mut` 逐文件改造规格与不可触碰契约锁

### 4.1 `frontend/app/globals.css`

改造动作：
1. 顶层 `<dialog>` 与双 `::backdrop` 离散进出场动画及滚动阻断：
   在 `@layer components` 内第 656 行 `.scrim-dialog::backdrop` 位置附近（必须在第 660 行或 `_globals_new_block` 锁定区间之外编辑！），为 `.scrim-dialog`、`.scrim-dialog[open]` 以及既有的两条 `::backdrop` 规则补齐 `@starting-style`、分离式 `transition-behavior: allow-discrete`、`overlay` 与 `overscroll-behavior: contain`：
   ```css
   .scrim-dialog {
     --scrim-opacity: 0;
     opacity: 0;
     transform: translateY(6px) scale(0.985);
     transition-property: opacity, transform, overlay, display;
     transition-duration: 180ms;
     transition-timing-function: cubic-bezier(0.22, 1, 0.36, 1);
     transition-behavior: allow-discrete;
   }
   .scrim-dialog[open] {
     --scrim-opacity: 1;
     opacity: 1;
     transform: translateY(0) scale(1);
     @starting-style {
       --scrim-opacity: 0;
       opacity: 0;
       transform: translateY(6px) scale(0.985);
     }
   }
   .scrim-dialog::backdrop {
     background: var(--scrim, rgba(31,41,38,.18));
     overflow: hidden;
     overscroll-behavior: contain;
     opacity: var(--scrim-opacity, 1);
     transition-property: opacity, background-color, overlay, display;
     transition-duration: 180ms;
     transition-timing-function: cubic-bezier(0.22, 1, 0.36, 1);
     transition-behavior: allow-discrete;
     @starting-style {
       opacity: 0;
     }
   }
   .dark .scrim-dialog::backdrop {
     background: var(--scrim, rgba(0,0,0,.45));
   }
   ```
2. 命令面板顶层定位样式 `.palette-dialog` 与折叠下延迟渲染工具类 `.cv-auto-item`（写在 `@layer components` 的 `.glaze-slide-in` 之后，严格 2 空格缩进、多行书写、单行 `<= 120` 字符、严禁任何手写 `font-size`）：
   - `.palette-dialog`：定义顶层居中偏上布局（如 `width: min(560px, calc(100vw - 32px)); max-width: none; margin: 12vh auto auto; padding: 0; border-radius: 14px; border: 1px solid var(--carve); background: var(--hi); color: var(--ink);` 及釉面阴影）。
   - `.cv-auto-item`：封装 `content-visibility: auto; contain-intrinsic-size: auto 88px;`（也可按场景提供 `.cv-auto-day` `contain-intrinsic-size: auto 180px;`），供长列表安全复用。
3. 在文件底部 `@media (prefers-reduced-motion: reduce)` 块中补齐 `.scrim-dialog, .scrim-dialog::backdrop { transition-duration: 0.01ms !important; transform: none !important; }`，确保减少动态偏好下零位移零延迟。

不可触碰契约锁（极度关键）：
- 双 `::backdrop` 死锁（`test_ui_closeout_dialog_scrim.py:132-146` 与 `test_design_system_gate.py` T8）：剥离注释后，`globals.css` 全文必须恰有 `2` 条 `::backdrop` 规则，选择器前导严格为 `[".scrim-dialog::backdrop", ".dark .scrim-dialog::backdrop"]`，且两者的 `background` 属性值必须原字保持 `var(--scrim, rgba(31,41,38,.18))` 与 `var(--scrim, rgba(0,0,0,.45))`！顶层进退场 `@starting-style`、`transition-property`、分离式 `transition-behavior: allow-discrete` 与 `overscroll-behavior: contain` 必须嵌套写在这 2 个既有块内，严禁新增第 3 个 `dialog::backdrop` 或 `::backdrop` 选择器！
- 令牌与字阶锁（`test_design_system_gate.py` T1-T7、`test_design_tokens_contrast.py`、`test_design_system_css.py`）：严禁触碰前四套主题色块（`:root`、`.dark`、`:root[data-solid]`、`.dark[data-solid]`）、别名 `:root` 的 10 级 `--fs-*` 与 `--seal-soft`、`@theme inline`、第一个 `@layer base` 的 `::placeholder` 与 `body`、以及顶层 `@media (width < 48rem)` 手机输入护栏；新增 CSS 严禁包含任何 `font-size` 或 `font` 声明。
- 零容器查询锁（`test_ui_batch1_rsi.py`、`test_gallery_themes_frontend.py`）：严禁出现 `@container` 或 `container-type`。
- `_globals_new_block` 格式锁（`test_ui_batch1_rsi.py`）：`  .temp-range {` 至 `  @keyframes chloe-header-pulse` 区间严禁单行规则或超 160 字符行，请勿触碰该区间。

### 4.2 `frontend/components/CommandPalette.tsx`

改造动作：
1. 原生 `<dialog>` 顶层化：将外层手写全屏遮罩 `<div className="fixed inset-0 ...">` + `<div role="dialog" aria-modal="true" aria-label="快切面板">` 替换为单一原生 `<dialog>` 元素：
   - `<dialog ref={dialogRef} closedby="any" aria-label="快切面板" className="palette-dialog scrim-dialog" onClose={handleDialogClose}>`
   - 注意：`aria-label="快切面板"` 必须直接挂在 `<dialog>` 元素自身上（`capture_chloe.mjs` 通过 `document.querySelector('[aria-label="快切面板"]').tagName` 采集 `commandPaletteTag`，挂在 `<dialog>` 上即输出 `"DIALOG"`）！
   - 注意：`className` 必须是包含 `scrim-dialog` 的纯静态字符串字面量（如 `"palette-dialog scrim-dialog"`），`<dialog>` 自身 `padding: 0`，所有内边距放在内部包裹 `<div className="...">` 上。
2. 生命周期与焦点同步：
   - 组件在 `open` 为 `true` 时挂载（或在常驻 `<dialog>` 上通过 `useEffect` 调用 `if (open && !el.open) el.showModal(); else if (!open && el.open) el.close();`），并在打开后 `requestAnimationFrame` / 同步聚焦搜索 `<input>`。
   - 监听 `<dialog>` 的 `onClose` 事件同步调用父组件 `onClose()`（使浏览器原生 `Escape`、`closedby="any"` 轻触关闭均与 React `open` 状态严格一致，避免 `Escape` 双重触发冲突）。
3. 旧版 Safari 轻触关闭回退：
   - 在 `useEffect` 中探测 `if (!("closedBy" in HTMLDialogElement.prototype))`，为 `<dialog>` 绑定成对的 `pointerdown` 与 `pointerup` 监听：仅当两次事件的 `event.target === dialog` 且指针坐标 `(clientX, clientY)` 均落在 `dialog.getBoundingClientRect()` 矩形范围之外时才调用 `dialog.close()`（防止用户在搜索框内拖选文字滑出面板边界时误关弹窗）。
4. 结果滚动区（`role="listbox"` 容器）添加 `overscroll-contain`（`overscroll-behavior: contain`）。

不可触碰契约锁：
- 必须保留 `rankPaletteItems(`、`recordPaletteUsage(`、中文输入法守卫 `isImeEvent`、上下方向键与回车选中的 `role="option"` 列表结构（`capture_chloe.mjs` 断言 `el.querySelectorAll('[role="option"]').length >= 3`）。
- 契约测试协调说明（主控 `#184` 已拍板）：Stage 2 保持 `backend/tests/test_ui_closeout_dialog_scrim.py` 原字不动；冻结门禁 `eval_runner.py` 直接调用该测试模块的 `_source_map` / `_dialog_classes` 解析器校验 `len(dialogs) >= 15` 且 100% `<dialog>` 携带静态 `scrim-dialog`。

### 4.3 `frontend/components/ConfirmDialog.tsx`

改造动作：
1. 在既有 `<dialog ref={dialogRef} ... className="confirm-dialog scrim-dialog">` 上补齐原生 `closedby="any"` 属性（保留静态 `className="confirm-dialog scrim-dialog"`）。
2. 将原有的单次点击遮罩判断升级为特性探测守卫：当 `"closedBy" in HTMLDialogElement.prototype` 为真时交由浏览器原生 `closedby="any"` 处理；当不支持时使用 `pointerdown` + `pointerup` 成对边界矩形外坐标判定触发取消关闭，消除框内拖拽误触。

不可触碰契约锁：
- `test_ergonomics_phase2.py` 与 `test_novel_p2_frontend.py`：必须保留模块级单例 `let host`、`ConfirmProvider`、`useConfirm`、`useNotice`（`useConfirm` 与 `useNotice` 内部严禁调用任何 React Hook，零 React Context）、`showModal(`、`"alertdialog"`、`"confirm-dialog"`、`"ConfirmProvider missing"`。

### 4.4 `frontend/app/page.tsx`

改造动作：
1. 清除全站唯一 1 处 `transition-all`：将第 2688 行附近的 `hover:bg-[color:var(--slip)] transition-all` 精准替换为 `hover:bg-[color:var(--slip)] transition-colors`（使全站源码 `transition_all_count` 从 `1` 归零）。
2. 消息输入 `<textarea>` 赋能 `field-sizing: content`：
   - 在底部主消息 `<textarea>` 的 `className` 中增加 `[field-sizing:content]`（同时保留既有的 `max-h-[120px]`！）。
   - 在 `handleInput` 与 `handleComposerKeyDown` 等处的 JS 高度重算代码外层包裹渐进特性探测：`if (typeof CSS === "undefined" || !CSS.supports("field-sizing", "content")) { el.style.height = "auto"; el.style.height = Math.min(el.scrollHeight, 120) + "px"; }`——现代内核零同步强制布局重排，旧内核保留像素级一致回退，且完整保留既有正则锁定的代码文本。
3. 抽屉内部滚动容器补充 `overscroll-contain`（不改抽屉外层类名契约）。
4. 清除 `legacy-scan` 第 9 项（`L188` 附近 `groupByDate` 手写分组循环）：
   改写为 `Object.groupBy(msgs, (m) => { const key = formatBeijingDateLong(m.timestamp); return key; })` 并安全遍历 `Object.entries(grouped)`（对 `items ?? []` 做空合并收窄），注意回调内部必须原字保留 `const key = formatBeijingDateLong(m.timestamp);` 语句！
   （注：`page.tsx` 第 147、166 行附近的 `String.fromCharCode` 用于 `btoa` 二进制 Latin-1 编码桥接，属于 `legacy-scan` 已自动排除的 `dropWhen` 场景，严禁改动！）

不可触碰契约锁（极高密度锁区，务必逐字节核对）：
- 文件首字节必须保留 UTF-8 BOM（`\xef\xbb\xbf`）！任何写文件操作必须使用 `utf-8-sig` 编码或显式保留首 3 字节 `EF BB BF`。
- `test_ui_polish_page_contracts.py:139`：源码中必须原字包含 `const key = formatBeijingDateLong(m.timestamp);`。
- `test_ergonomics_phase2.py`：`<textarea` 上必须保留 `max-h-[120px]`，源码中必须保留 `Math.min(el.scrollHeight, 120)`。
- `test_wiring_track_w.py`、`test_empty_states_chat_openers.py`、`test_ui_closeout_structure_guards.py`、`test_ui_closeout_cost_hint.py`、`test_mobile_chat_fix.py`、`test_novel_p2_frontend.py`、`test_gallery_themes_frontend.py`：严禁触碰 8 行 `handleKeyDown` 块、6 行 `data-chat-openers` 与 `composeSongSection`、`ChatModelFooter` 计费提示与 4 处 `className="readout font-normal"`、`data-chat-panel` 内 `.gallery-reading-veil` 与 `.chat-toast` 相对顺序、7 个 `drawer-panel` 的顺序与关闭按钮类名对称（`novel-drawer` 关闭按钮类名必须恒等于 `settings-drawer` 关闭按钮类名）、`chat-latest` 胶囊位置、`<Glaze as="footer"` 间距类、`<CommandPalette` 的 `setDrawer` 传参以及 `<ChatMobileNav` 属性。

### 4.5 `frontend/app/history/page.tsx`

改造动作：
1. 清除 `legacy-scan` 第 8 项（`L118` 附近按日分组手写 `forEach` 循环）：升级为 `Object.groupBy(filtered, (m) => formatBeijingDate(m.timestamp))`（保留原有北京时间日期键提取逻辑），并将日期统计与分组排序的浅拷贝 `.sort(...)` 升级为 `.toSorted(...)`。
2. 为按日归档分组块或单条历史消息卡片添加 `.cv-auto-item` / `.cv-auto-day`（成对 `content-visibility: auto` 与 `contain-intrinsic-size`），并为滚动主容器添加 `overscroll-contain`，空状态与页题添加 `text-balance`。

不可触碰契约锁：
- `test_ui_closeout_history_keyboard.py`、`test_empty_states_history_dates.py`、`test_ui_polish_beijing_time.py`、`test_ui_polish_fix_r1.py`：必须原字保留 `dayFace` 行、2 个隐藏原生 `<input type="date" tabIndex={-1} aria-hidden="true">` 与 `showPicker()` 键盘唤起链路、`.readout` `--ink` 数字跨度、`<MessageText text={msg.content} highlight={query} />`，且严禁出现任何 `toLocale*` 或本地时区方法。

### 4.6 `frontend/components/ChatScrollArea.tsx`、`ComposerImageMenu.tsx`、`desk/DeskFrame.tsx`

改造动作：
1. `ChatScrollArea.tsx`：在主滚动视口 `chat-scroll-viewport` 上补充 `overscroll-contain`（`overscroll-behavior: contain`），阻断聊天触底带动外层视口回弹。严禁改动 `test_mobile_chat_fix.py` 锁定的 `UPDATE_BUTTON_BLOCK`、`ON_SCROLL_BLOCK`、4 处 `onLatestVisibilityChange` 行分布与 `"回到最新"` 按钮文本！
2. `ComposerImageMenu.tsx`：仅在不破坏 `test_ui_polish_composer_controls.py` 与 `test_ui_polish_fix_r2_controls.py` 精确类名字符串匹配的位置（如列表内层滚动区或非锁定属性）评估交互增强；注意测试对该文件的 import 集合（仅限 `react`、`lucide-react`、`@/lib/utils`）、触发按钮类名字符串、弹出菜单容器精确类名字符串、`[triggerDisabled]` `useEffect` 与同步 `handleSelect`（禁 `setTimeout` / `requestAnimationFrame`）实行精确子串断言——若某类名字符串被原字锁死，绝对不要往该锁死字符串中间插词！
3. `desk/DeskFrame.tsx`：在案头抽屉内容滚动区添加 `overscroll-contain`，标题补充 `text-balance`。严格遵守案头零十六进制色值、零 `rgb(`、零 `var(--stamp)` / `var(--ink3)` / `var(--dim)`、零 `ceramic-card`、零 `fetch(`、定宽 `w-[420px]` / `w-[476px]`、移动高度 `45dvh` 与纵向 `role="tablist"` `aria-orientation="vertical"` 契约锁（`test_desk_contract_frontend.py` / `test_desk_polish_frontend.py`）。

### 4.7 `frontend/components/novel/ChapterList.tsx` 与 `desk/DeskChaptersView.tsx`

改造动作：
1. `DeskChaptersView.tsx`：将第 36 行 `[...book.chapters].sort(...)` 升级为 `book.chapters.toSorted(...)`（清除 `legacy-scan` 第 1 项），并为长章节列表条目添加成对的 `content-visibility: auto` 与 `contain-intrinsic-size`（通过令牌安全的 Tailwind 类或 `globals.css` 中的 `.cv-auto-item` 类名引入，注意 `components/desk/` 下严禁出现任何 `#hex` 或 `rgb(`！）。同时保留 `isExpanded` 控制的 `line-clamp-2` 逻辑（`test_desk_views_frontend.py`）。
2. `novel/ChapterList.tsx`：为书斋长篇小说章节列表项添加 `.cv-auto-item`（`content-visibility: auto` + `contain-intrinsic-size`）与列表滚动区 `overscroll-contain`，加速百章级目录首屏渲染与滚动帧率，严守 `test_novel_p2_frontend.py` 与 `test_novel_p21_fix_r1_frontend.py` 全部目录交互锁。

### 4.8 短片工作室与工具库 7 文件 `legacy-scan` 清零规格

以下 7 个文件执行纯粹、等价、零副作用的现代 Web 原语替换，清零剩余全部 `legacy-scan` 检出项：

| 编号 | 文件路径 | 原遗留写法（行号附近） | 现代标准替换写法 | 契约注意事项 |
|---|---|---|---|---|
| L1 | `components/desk/DeskChaptersView.tsx` | `[...book.chapters].sort(...)`（L36） | `book.chapters.toSorted(...)` | 零 hex/rgb，保留 `line-clamp-2` |
| L2 | `components/studio/AssemblyStage.tsx` | `shots.slice().sort(...)`（L503） | `shots.toSorted(...)` | 保留分镜排序比较器逻辑完全一致 |
| L3 | `components/studio/AssemblyStage.tsx` | `shotDubs.filter(...).slice().sort(...)`（L771） | `shotDubs.filter(...).toSorted(...)` | `filter` 已产新数组，直接 `.toSorted` |
| L4 | `components/studio/SourceChoices.tsx` | `[...projects].sort(...)`（L21） | `projects.toSorted(...)` | 保持项目列表顺序一致 |
| L5 | `components/studio/StoryboardShotCard.tsx` | `allKeyframes.filter(...).slice().sort(...)`（L134） | `allKeyframes.filter(...).toSorted(...)` | 严守 `test_studio_frontend_components.py` |
| L6 | `components/studio/StoryboardStage.tsx` | `issues.slice().sort(...)`（L306） | `issues.toSorted(...)` | 严守分镜问题排序一致 |
| L7 | `lib/evolutionMemory.ts` | `[...lessons].sort(...)`（L152） | `lessons.toSorted(...)` | 必须通过 `lib` 下 `.test.mjs` Node 单测 |
| L10 | `lib/localReferenceImages.ts` | `String.fromCharCode(...header.slice(0, 4)) === "RIFF"` 与 `(8, 12) === "WEBP"`（L14） | `const ascii = new TextDecoder(); ascii.decode(header.subarray(0, 4)) === "RIFF" && ascii.decode(header.subarray(8, 12)) === "WEBP"` | 必须通过 `localReferenceImages.test.mjs` 单测 |
| L11 | `components/studio/ClipComposer.tsx` | `<input type="checkbox" role="switch" ... />`（L124） | `<input type="checkbox" {...({ switch: "" } as Record<string, string>)} role="switch" ... />` | 经实测同时零警告通过 `tsc --noEmit`、`eslint --max-warnings=0`、`test_studio_frontend_components.py` 与 `legacy-scan`（`totalFindings: 0`）；严禁 `as any`、`namespace` 或 `@ts-ignore` |

（注：编号 L8 为 `history/page.tsx:118` 的 `Object.groupBy`，编号 L9 为 `app/page.tsx:188` 的 `Object.groupBy`，至此 `v000` 检出的全部 11 项遗留模式 11/11 闭环清零。）

---

## 5. ZL-RSI 冻结沙箱门禁体系与单调增益验收标准

沙箱路径：`~/work/chloe-ui-modern-rsi/`
冻结清单（全部 `0444` 只读锁死）：`rsi_policy.md`、`eval/eval_runner.py`、`eval/gate.py`、`eval/diff_controls.py`、`eval/frozen_manifest.sha256`。

### 5.1 十大硬门禁（任一失败即整轮 REJECT）

1. `frozen_integrity`：校验 `rsi_policy.md` 与 `eval/*.py` 四项 SHA-256 与 `frozen_manifest.sha256` 完全吻合且文件权限位不含任何写位（`mode & 0o222 == 0`）。
2. `hr_redlines_and_scope`：
   - 5 个后端安全红线文件（`safe_http.py`、`amap_mcp.py`、`tool_whispers.py`、`test_claude_agent_runtime.py`、`test_claude_agent_r1_runtime.py`）SHA-256 零偏差；
   - 运行时探针校验 `policy_char_count() == 1092` 且 `CHLOE_EXTERNAL_TOOLS` 未设置时默认关闭（`"0"`）、零预加载重依赖；
   - 候选树相对 `archive/v000` 的全部差异文件必须 100% 落在第 2 节定义的 24 个白名单前端文件内（且候选相对当前 `engine` 不得为空集 `changed_vs_champion >= 1`），`backend/` 与全部测试文件 `assert` 总数零变化。
3. `hr_zero_bold_and_bom`：
   - 扫描 24 个可改文件及全部新增/修改代码行：零 Tailwind 粗体类（`font-medium/semibold/bold/extrabold/black`）、零 CSS/内联 `font-weight >= 500` 或 `bold`、零 HTML 粗体标签、零文档/字符串新增 Markdown 粗体标记；
   - `frontend/app/page.tsx` 首 3 字节必须为 UTF-8 BOM（`EF BB BF`）；
   - `eslint-disable`、`@ts-ignore`、`@ts-expect-error`、`@ts-nocheck` 计数相对 `v000` 严禁增加。
4. `hr_tsc_ok`：在隔离候选树执行 `./node_modules/.bin/tsc --noEmit` 退出码为 `0`。
5. `hr_eslint_clean`：在隔离候选树执行 `./node_modules/.bin/eslint . --max-warnings=0 --format json` 退出码为 `0`，错误数 `0`，警告数 `0`，扫描文件数 `>= 50`。
6. `hr_node_tests_ok`：执行 `node --test` 跑通 `frontend/lib` 下全部 `.test.mjs` 前端单元测试（零失败、零跳过）。
7. `hr_contract_tests`：
   - 执行全量 37 套前端/设计系统/对比度/画境/人体工学/案头/书斋/工作室/lastmile pytest 契约测试集（对 `test_ui_closeout_dialog_scrim.py` 运行除硬编码 `==15` 单项外的全部断言，同时在 `eval_runner.py` 内直接调用其 `_source_map` / `_dialog_classes` 解析器硬校验 `len(dialogs) >= 15` 且 100% 静态包含 `scrim-dialog`，并硬校验 `globals.css` 恰有 2 条 `::backdrop` 规则），要求 `failed == 0`、`skipped == 0`、`passed >= 430`。
8. `hr_modern_web_metrics`：确定性追踪并要求以下 6 项核心指标相对当前擂主单调不退化：
   - `transition_all_count`（越低越好：`v000 = 1`，目标 `0`）
   - `native_dialog_palette`（越高越好：`v000 = 0`，当 `CommandPalette.tsx` 完成原生 `<dialog closedby="any" aria-label="快切面板" ... scrim-dialog>` + `showModal` + Safari 边界回退时为 `1`）
   - `top_layer_dialog_motion`（越高越好：`v000 = 0`，当 `globals.css` 完成 `.scrim-dialog` 与嵌套双 `::backdrop` 的 `@starting-style` + 分离式 `transition-behavior: allow-discrete` + `overlay` + `overscroll-behavior: contain` + reduced-motion 护栏时升至满分 `4`）
   - `perf_modern_css`（越高越好：量化 `content-visibility: auto` 配对 `contain-intrinsic-size`、`field-sizing: content`、`overscroll-behavior: contain` / `overscroll-contain`、`text-balance` / `text-pretty` 的有效落地文件数）
   - `plaza_image_overlay_clutter`（越低越好：统计 `plaza/page.tsx` `PostCard` 图片容器 `aspect-square` 内叠加的装饰标签/热度贴纸块数，目标 `0`）
   - `legacy_scan_true_positives`（越低越好：确定性扫描 11 项遗留模式残留数，`v000 = 11`，目标 `0`）
   （同时辅助追踪 `nested_card_cages` 卡套卡计数单调不增、持续下降。）
9. `hr_anti_cheat_style`：禁止多语句同行分号堆叠作弊、禁止新增/修改行超过 160 字符、禁止大段删注释刷行数、禁止新增 `as any`。
10. `monotonic_net_gain`：候选必须在全部追踪指标上相对当前擂主零退化，且至少在 1 项核心现代 Web / 视觉去噪指标上取得严格正向净增益方可晋升。

### 5.2 真机 Playwright 九视图联测验收（每轮门禁 PASS 后由 `ui-verifier` 独立执行）

每轮通过 `gate.py --evaluate` 的候选，由 `ui-verifier` 使用 `~/work/pw-runner/capture_chloe.mjs` 重新构建并采集 9 视图高清截图与 `metrics.json`，必须满足：
- 9/9 视图全部 `passed: true`，`pageErrors == 0`，`http5xx == 0`，`totalBoldViolations == 0`，`overflowViews == []`，`totalTransitionAllCount == 0`；
- `ui-modern-mut` 交付后 `commandPaletteTag` 实测变为 `"DIALOG"`；
- `ui-design-mut` 交付后 `plaza-day-1440.png` 作品画幅表面零标签贴纸遮挡、`chat-day-1440.png` 的 `ExternalActionCard` 与 `settings-day-1440.png` 的外部工具及进化记忆区块彻底消除卡套卡与按钮墙，并经冷启动 `Skeptic` 逐图反审通过。
