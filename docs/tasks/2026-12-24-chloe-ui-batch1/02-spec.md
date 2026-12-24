# Phase 2 · Chloe UI Batch 1 落地规格书（02-spec.md）

> **任务分级**：L3 产品/架构级 UI 改造（用户已于 `2026-12-24 13:05 EST` / 北京时间 `2026-12-25 02:05 CST` 确认批准）。
> **工作分支 / 目录**：`/Users/yangjing/Desktop/ai-workspace/Chloe/.worktrees/chloe-ui-batch1`（分支 `feat/chloe-ui-batch1`，基线 `7283af3`）。
> **设计依据**：`/Users/yangjing/Desktop/ai-workspace/chloe-ui-rsi/candidates/r2-b/` + 匿名终审 6 项收尾清单（`r2-skeptic-review.md`）+ 融合 `r2-a` 登录页平远三层山水。

---

## 1. 产品目标与已锁定的产品决定

目标：将 Chloe UI 自进化定稿方向（天青 · 建盏 · 克制 · 使用层面的天人合一）落地到真实 Next.js 16 + React 19 + Tailwind v4 生产前端（Batch 1：主对话桌面/移动、伴随案头与 5-Tab 非中断移动导航、7 类对话内意图卡片、登录页、水墨山水背景）。

**用户已拍板的两项决定（严格遵守）：**
1. **输入栏左侧控件**：保留现有真实 `<ComposerImageMenu>`（「图片」弹出 `发图给 Chloe 看 / 生成图片 / 改一张图`）与真实 `<VoiceButton>`（轻点转文字 + 长按说话），双端输入栏保持极简 3 控件（图片 / 语音 / 发送），**不得**删除 `<VoiceButton>` 或破坏现有 5 套输入控件测试。
2. **登录页登录方式**：保留现有内测**邀请码**登录与仅 dev 可见的测试登录入口；后端 `/auth/send-otp` 与 `/auth/verify-otp` 在生产环境刻意返回 `404`，**不得**新增「手机号验证码登录」按钮入口。

---

## 2. 现状事实（派单前已在 `HEAD 7283af3` 实测）

- 基线前端契约测试（37 个文件）：`589 passed, 0 failed, 0 skipped`。
- `frontend`: `npx tsc --noEmit` 0 error；`npm run lint` 0 error（25 条历史 warning）。
- Batch 1 现有 `font-medium` 违规共 19 处（另 `ChatBubble.tsx:166` 含 `<b>` 标签）：
  - `frontend/app/page.tsx`: 第 232, 2570, 2614, 2907, 2936, 2956, 2990, 3032, 3063 行
  - `frontend/components/Sidebar.tsx`: 第 135, 153 行
  - `frontend/components/ConversationPicker.tsx`: 第 49 行
  - `frontend/components/ChatBubble.tsx`: 第 152, 166 (`<b className="font-medium">天气</b>`), 211 行
  - `frontend/components/GeneratedImage.tsx`: 第 163, 177 行
  - `frontend/components/NovelDraftCard.tsx`: 第 53, 62 行
- `frontend/app/page.tsx` **开头是 UTF-8 BOM (`EF BB BF`)**，且尚未 import `useTheme`。
- `frontend/app/page.tsx` 当前恰好有 4 处 `className="readout font-normal"`（第 441 行 1 处、第 467 行 2 处、第 2661 行 1 处）；`test_ui_closeout_cost_hint.py` 锁死恰好 4 处。
- `frontend/app/globals.css` 共 605 行；四套主题块、`@theme inline`、别名 `:root`、`--seal-soft`、手机输入框护栏、`::placeholder`、`body`、`.scrim-dialog::backdrop` 受 `test_design_system_gate.py` 与 `test_design_tokens_contrast.py` 严锁。
- 全仓（除 `frontend/components/ui/`）当前真实 JSX `<dialog` 数量受 `test_ui_closeout_dialog_scrim.py` 锁死为 **15**。
- `frontend/components/Sidebar.tsx` 被 14 个独立子页（Batch 2 范围）复用，且被 `test_studio_frontend_navigation.py`、`test_discuss_frontend_navigation.py`、`test_novel_p2_frontend.py`、`test_studio_wo3_polish_frontend.py` 严锁结构。

---

## 3. 白名单与红线约束

### 3.1 文件白名单（只许改动/新增以下文件；白名单外一字不动）

**允许修改（14 个）：**
1. `frontend/app/globals.css`
2. `frontend/app/page.tsx`
3. `frontend/app/login/page.tsx`
4. `frontend/components/InkLandscape.tsx`
5. `frontend/components/Sidebar.tsx`
6. `frontend/components/ConversationPicker.tsx`
7. `frontend/components/ChatBubble.tsx`
8. `frontend/components/GeneratedImage.tsx`
9. `frontend/components/NovelDraftCard.tsx`
10. `frontend/components/SongProjectCard.tsx`
11. `frontend/components/DiscussTaskCard.tsx`
12. `frontend/components/DiscussNoteCard.tsx`
13. `frontend/components/desk/DeskDock.tsx`
14. `frontend/components/desk/DeskFrame.tsx`

**允许新增（3 个）：**
1. `frontend/lib/useStrawberryBalance.ts`
2. `frontend/components/ChatMobileNav.tsx`
3. `backend/tests/test_ui_batch1_rsi.py`

**禁止修改（0 个基线测试改动）：**
- 严禁修改 `backend/tests/` 下任何既有文件（37 个基线测试文件、589 条用例一字不动）。
- 严禁修改 `frontend/components/NovelFeedbackCard.tsx`（已零粗体且有严格 HTML 契约）。
- 严禁修改 `frontend/components/ComposerImageMenu.tsx`、`frontend/components/VoiceButton.tsx`、`frontend/components/ChatScrollArea.tsx`、`frontend/components/Seal.tsx`、`frontend/components/Signal.tsx`、`frontend/components/Glaze.tsx`。
- 严禁修改 `backend/` 业务代码、数据库、依赖文件或 `package.json`/`package-lock.json`。
- 严禁使用 `git commit`、`git push`、`git stash` 或切换分支。

### 3.2 全局设计系统与安全红线

- **零粗体铁律**：所有改动/新增的前端文件严禁出现 `font-medium`、`font-semibold`、`font-bold`、`font-extrabold`、`font-black`、`fontWeight`（>=500）、`font-weight`（>=500）、`<b>`、`<strong>`（仅保留 `globals.css` 既有的 `b, strong { font-weight: 400; }` 与 `.readout b { font-weight:400; }` 重置规则）。
- **字阶门禁 (`F1–F10`)**：Tailwind 字号只许用 `text-fs-11` / `12` / `13` / `15` / `16.5` / `18` / `22` / `30` / `46` / `76`；CSS `font-size` 只许用 `var(--fs-11|12|13|15|16-5|18|22|30|46|76)` / `inherit` / `max(var(--fs-16-5), 1em)`。禁用 `text-xs/sm/base/lg`、`text-[14px]`、行内数值 `fontSize`。
- **颜色门禁 (`K1–K6`, `R2–R4`)**：
  - Tailwind 颜色类只许 `[color:var(--token)]`（如 `text-[color:var(--ink2)]`、`bg-[color:var(--seal)]`），禁用 `text-[var(--x)]`、`text-(--x)` 与 shadcn 语义色。
  - `R2`：严禁用 `--ink3` 当文字色（一律用 `--ink2`）。
  - `R3`：`var(--stamp)` 全仓**只许**出现在 `globals.css` 的 `--seal-soft` 定义与 `Seal.tsx` 的 `fill="var(--stamp)"` 两处！任何新增方点/圆点/徽标一律用 `var(--ink2)` 或 `var(--seal)`。
  - `R4`：文字色不得带透明度后缀（禁用 `text-[color:var(--ink)]/60`）。
- **令牌层 (`T1–T8`)**：严禁改动 `globals.css` 中 `:root`（前两块）、`.dark`（首块）、`:root[data-solid]`、`.dark[data-solid]`、`@theme inline`、`--seal-soft`、手机输入框护栏、`::placeholder`、`body`、`.scrim-dialog::backdrop`。
- **dialog 计数锁**：`ChatMobileNav.tsx` 与所有新增 JSX 严禁使用 `<dialog` 标签（用 `<section>` 或 `<div>`）。
- **CSS 可读性卫生**：严禁单行压缩 CSS；新增规则正常多行缩进书写，单行不得超过 160 字符。
- **停下来报告的原则**：只有影响「实现什么」（规格矛盾、锁冲突、无法满足约束）才停下来；只影响「怎么实现」的自行决定并在变更总结写明理由；任何情况不回滚已完成的工作。**你实测到的事实优先于规格的断言，不符就停下来说明。**

---

## 4. 任务清单（按文件逐项、自包含）

### 4.1 `frontend/app/globals.css`
保留全部现有规则（含四套主题块、`@theme inline`、`@layer base`、移动端 `.drawer-panel` / `.chat-conversation-modal`、`T5_RULE`、`.composer-inner` 网格、`.scrim-dialog::backdrop`、未分层的 `@media (prefers-reduced-motion:reduce)`）原样不动；做以下精雕与新增（全部多行可读格式、单行 `<= 160` 字符、新增 `font-size` 仅用 `var(--fs-*)`）：
1. `.ceramic-card` 的 `border-radius` 由 `10px` 改为 `12px`。
2. 在 `@layer components` 内新增：
   - 对称温度区间：
     ```css
     .temp-range {
       display: inline-flex;
       align-items: center;
       font-variant-numeric: tabular-nums;
       line-height: 1.1;
       white-space: nowrap;
     }
     .temp-deg {
       display: inline-block;
       width: 0.32em;
       overflow: visible;
     }
     .temp-dash {
       display: inline-block;
       width: 0.42em;
       height: 1.2px;
       background: var(--ink2);
       margin: 0 0.2em;
       transform: translateY(0.02em);
       flex-shrink: 0;
     }
     .temp-dash-sm {
       width: 0.44em;
       height: 1px;
       margin: 0 0.16em;
     }
     ```
   - 统一低调方点眉饰（严禁用 `var(--stamp)`！）：
     ```css
     .card-glaze-dot {
       display: inline-block;
       width: 6px;
       height: 6px;
       border-radius: 2px;
       background: var(--ink2);
       flex-shrink: 0;
     }
     .card-glaze-dot-seal {
       background: var(--seal);
     }
     ```
   - 桌面右缘悬浮案头微签 `.desk-edge`（`38×152px`，含 `::before` 悬浮提示 `"分身 · 广场 · 世界 · 书斋 · 工作室 · 讨论群 · 设置"`，用 `var(--glass2)` / `var(--rim)` / `var(--ink2)` / `var(--fs-12)` / `backdrop-filter: var(--bd)`，焦点与悬停时显示提示）。
   - 轻提示 `.chat-toast`（桌面 `position: absolute; bottom: calc(var(--composer-height) + 76px); left: 50%; transform: translateX(-50%);`，置于 `data-chat-panel` 内以读取动态 `--composer-height`，避让 148–168px+ 真实输入栏与 `chat-latest` 按钮；移动 `@media (width < 48rem)` 下改为 `position: fixed; top: calc(56px + env(safe-area-inset-top)); bottom: auto;`；`font-size: var(--fs-12);`、`background: var(--glass2);`、`border: 1px solid var(--rule2);`、`color: var(--ink);`、`z-index: 65;`、`pointer-events: none;`）。
   - 桌面右缘 `.desk-edge` 设为 `right: 12px;`，与右侧滚动条槽留白分离。
   - 顶栏 `<Signal>` 区域：**禁止**在 `<Glaze as="header">` 或 `data-chat-panel` 上加 `@container`（避免 `contain: layout` 建 backdrop root 截断毛玻璃采样）；中间容器改为 `cn("flex min-w-0 items-center gap-2.5 overflow-hidden max-[980px]:hidden", deskOpen && "max-[1360px]:hidden")`，`<Signal>` 加 `min-w-0 flex-1`，状态字加 `shrink-0`，避免 `DeskDock` 展开时「待命」覆盖「朗读」。
   - 手机顶栏右边距由 `max-md:px-1.5` 调为 `max-md:pl-1.5 max-md:pr-2.5`。
   - 引用脉冲 `.composer-cited`（给 `<Glaze as="footer">` 加 1px `var(--ink)` 内边框过渡）。
   - 移动端顶栏激活微脉 `.chat-header-live::after`（`content: ""; position: absolute; left: 12px; right: 12px; bottom: 0; height: 1.5px; background: var(--seal); animation: chloe-header-pulse 2.2s ease-in-out infinite;` 配 `@keyframes chloe-header-pulse { 0%, 100% { opacity: 0.35; } 50% { opacity: 0.95; } }`）。注意已有全局 `@media (prefers-reduced-motion:reduce)` 会把所有 animation 设为 `none !important`。
   - 聊天区读距微调（保持 `--chat-message-mask`、`var(--composer-height)`、`var(--tabbar-h)` 与 `env(safe-area-inset-*)` 机制完整）：
     - 桌面 `.chat-message-layer`: `--chat-content-top: 76px;`, `--chat-content-bottom: calc(var(--composer-height) + 56px);`, `--chat-message-mask` 顶部淡出收紧为 `transparent 0, transparent 48px, #000 74px`（顶栏 12–64px、内容起于 76px，既避免滚过文字透在顶栏下，也不压暗首行）。
     - 移动 `@media (width < 48rem)` `.chat-message-layer`: `--chat-content-top: calc(64px + env(safe-area-inset-top));`, `--chat-message-mask` 顶部淡出收紧为 `transparent 0, transparent calc(42px + env(safe-area-inset-top)), #000 calc(62px + env(safe-area-inset-top))`（顶栏 0–48px、内容起于 64px，避免滚过文字透在印章下）。

> **实测修订记录（2026-12-24 真实截图验收后）**：真实 Next.js 输入栏高 148–168px（+18px 底距），原 `bottom: 108px` 会压在输入框正中；`DeskDock` 展开时原 `max-[980px]:hidden` 按视口而非聊天列宽度计算，且 `<Signal>` 缺 `min-w-0 flex-1` 导致「待命」压住「朗读」；桌面滚动条紧贴 `.desk-edge`；顶栏遮罩过低导致滚动文字微透在顶栏/印章下方；手机右上草莓余额贴边。已按以上实测数据修订规格与对应 `test_ui_batch1_rsi.py` 断言。

### 4.2 `frontend/components/InkLandscape.tsx`
- 保留导出签名 `export default function InkLandscape({variant="page"}: {variant?:"chat"|"chat-mobile"|"page"|"login"|"world"})`。
- **所有主山水 `<svg>` 补齐响应式 `preserveAspectRatio` 与自适应宽高**：
  - `chat` 两枚山水 `<svg>`：`preserveAspectRatio="xMidYMax slice"`，样式 `width: 100%; height: 100%; left: 0; bottom: 0;`（去掉 `margin-left: -720px` 写死居中偏移，保持渐变/蒙版/宣纸噪点层，夜·建盏可略微增强 `--m1`/`--m2`/`--m3` 轮廓存在感但不硬切边）。
  - `mobile` 顶山 `<svg>`：`preserveAspectRatio="xMidYMin slice"`、`width: 100%`（去掉固定窄宽截断，保留渐隐 `<mask>` 与 `<linearGradient>` 柔和羽化）；底山 `<svg>`：`preserveAspectRatio="xMidYMax slice"`、`width: 100%`。
  - `page` 与 `world` 主山水 `<svg>`：`preserveAspectRatio="xMidYMax slice"`，宽 `100%`、高 `100%`（避免超宽屏裁切）。
  - **升级 `login` 山水为 `r2-a` 三层水平平远山水 + 柔和晨雾**（参考 `/Users/yangjing/Desktop/ai-workspace/chloe-ui-rsi/candidates/r2-a/screens/login-desktop.html`）：
    - 使用 `<svg viewBox="0 0 1440 900" preserveAspectRatio="xMidYMax slice" style="position:absolute;inset:0;width:100%;height:100%;opacity:0.94">`，含 `hillFar` (`--m1` → `--paper`)、`hillMid` (`--m2` → `--water`)、`hillNear` (`--m3` → `--water`) 三层平远曲线 + 两个 `radialGradient` 晨雾椭圆（`--mist`），保留原有宣纸颗粒 (`yql-grain`) 与织纹层；零硬编码色值（只用 CSS 变量）。
- 注意：不要往 `InkLandscape.tsx` 写死 `font-size` 或 `var(--stamp)`。

### 4.3 `frontend/app/login/page.tsx`
- 保留全部真实业务逻辑与状态：`handleTestLogin`（仍受 `process.env.NODE_ENV !== "production"` 控制）、`handleRedeem`、`handleSendOtp`、`handleVerify`、`step` 默认 `"invite"`。**绝不新增**切换到 `phone`/`otp` 的按钮。
- 升级视觉为 `r2-b` 入室仪式布局：
  - `<main className="relative flex min-h-dvh items-center overflow-x-hidden max-md:py-9 max-md:pb-[calc(36px+env(safe-area-inset-bottom))]">`
  - `<InkLandscape variant="login" />`
  - 内容容器：`<div className="relative z-[1] mx-auto flex w-full max-w-[1360px] items-center justify-between gap-10 px-[88px] pl-[148px] max-md:justify-center max-md:px-6">`
  - 左侧列：`<section className="w-[440px] max-w-full">`
    - 顶行徽标：`<div className="flex items-center gap-3.5">` 含 `<Seal variant="brand" size={48} />` + 双环 SVG（`width="34" height="34" viewBox="0 0 36 36" aria-hidden="true"`，两个 `<circle>` `stroke="var(--ink)" strokeWidth="1.3"`）+ `<div className="flex flex-col gap-0.5 text-fs-12 tracking-[0.16em] text-[color:var(--ink2)]"><span>天青建盏</span><span>静默同行</span></div>`。
    - `<h1 className="mt-8 text-fs-76 font-light leading-none tracking-[0.01em] max-md:mt-6 max-md:text-fs-46">Chloe</h1>`
    - `<p className="mt-[18px] text-fs-22 leading-[1.6] tracking-[0.16em] text-[color:var(--ink2)] max-md:text-fs-18">每个人自己的分身。</p>`
    - `<Signal mode="idle" className="my-3.5 h-[22px]" />`
    - `<Glaze variant="panel" fur className="relative z-[2] w-full rounded-[18px] px-8 py-7 max-md:px-5 max-md:py-6">` 包裹现有表单内容（保持 `invite` / `phone` / `otp` 分支、输入、报错、按钮与底部提示文案；将原 `mt-6` 的 dev 测试入口放在 `Glaze` 下方）。
  - 右侧竖排题款（仅桌面可见）：
    `<aside aria-hidden="true" className="hidden pb-[60px] text-fs-15 leading-[2.4] tracking-[0.42em] text-[color:var(--ink2)] [writing-mode:vertical-rl] md:block">气韵生动 · 器为神用</aside>`
- 严禁出现 `<b>`、`<strong>`、`font-medium/semibold/bold`；遵守 `F1–F10` / `K1–K6` / `R2–R4`。

### 4.4 `frontend/lib/useStrawberryBalance.ts`（新增）
- `"use client";`
- 导出 `export function useStrawberryBalance(): number | null`：
  - 复用 `getUsername`, `updateBalance`, `apiFetch` from `@/lib/auth` 与 `API_BASE as API` from `@/lib/config`。
  - 行为与 `Sidebar.tsx` 一致：拉取 `${API}/strawberry`，仅当 `typeof data?.balance === "number"` 且组件未卸载、请求未被替代时更新 state 并调用 `updateBalance(data.balance)`；未登录（`!getUsername()`）时设 `null`；每 `60000` ms 轮询；监听 `storage` 与 `chloe-user-changed`；卸载清理定时器、监听与 `cancelled` 标志。

### 4.5 `frontend/components/Sidebar.tsx` & `frontend/components/ConversationPicker.tsx`
- `Sidebar.tsx`：**仅删除第 135 行与第 153 行的 `font-medium`**，保留其他每一个字符原样不动（保证 14 个独立子页与 4 个 Sidebar 导航测试 0 回归）。
- `ConversationPicker.tsx`：**仅删除第 49 行的 `font-medium`**（`<h2 className="text-fs-18 tracking-[.18em] text-[color:var(--ink)]">对话</h2>`），保留其他所有文案、时区函数与按钮结构不动。

### 4.6 `frontend/components/ChatMobileNav.tsx`（新增）
- `"use client";`
- 仅用于主页 `/` 移动端（`md:hidden`）；**严禁使用 `<dialog` 标签**（甚至注释里也别出现 `<dialog`）。
- 导出 Props 与默认组件 `ChatMobileNav`：
  ```ts
  export interface ChatMobileNavProps {
    onChatClick: () => void;
    onAgentClick: () => void;
    agentActive: boolean;
    onExchangeClick: () => void;
    exchangeActive: boolean;
    onPlazaClick: (tab: "plaza" | "match") => void;
    plazaActive: boolean;
    worldTab: "plaza" | "match";
    onSettingsClick: (tab: "settings" | "profile") => void;
    settingsActive: boolean;
    settingsTab: "settings" | "profile";
    onDeskClick: () => void;
    deskActive: boolean;
    onNovelClick: () => void;
    novelActive: boolean;
    onStudioClick: () => void;
    studioActive: boolean;
    studioAccessAllowed: boolean;
    onDiscussClick: () => void;
    discussActive: boolean;
    discussAccessAllowed: boolean;
  }
  ```
- 底部 5 个等宽 Tab（`<nav aria-label="主导航" className="mobile-tabbar fixed inset-x-0 bottom-0 z-[70] flex h-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))] items-start border-t border-[color:var(--carve)] bg-[color:var(--glass2)] pb-[env(safe-area-inset-bottom)] md:hidden">`，使用 `backdropFilter: "var(--bd-strong)"` / `WebkitBackdropFilter: "var(--bd-strong)"`）：
  1. `对话`（`data-mobile-tab="chat"`）：关闭浮层并调 `onChatClick()`；无抽屉且无浮层时 `aria-current="page"`。
  2. `分身`（`data-mobile-tab="agent"`）：展开/折叠浮层，标题 `分身与广场`，项：「我的分身」（描述 `查看并调整分身设定与记忆`，调 `onAgentClick()`，`aria-controls="agent-drawer"`）、「分身广场」（描述 `浏览公开分身与交流记录`，调 `onExchangeClick()`，`aria-controls="exchange-drawer"`）。
  3. `创作`（`data-mobile-tab="create"`）：展开/折叠浮层，标题 `创作与案头`，项：
     - 「案头」（描述 `并排查看作品进度与分集`，调 `onDeskClick()`）
     - 「书斋」（描述 `管理长篇设定、细纲与章节`，调 `onNovelClick()`，`aria-controls="novel-drawer"`）
     - 仅当 `studioAccessAllowed === true` 时渲染「工作室」（描述 `进入短片拆解、分镜与成片`，调 `onStudioClick()`，`aria-controls="studio-drawer"`）
     - 仅当 `discussAccessAllowed === true` 时渲染「讨论群」（描述 `协作推演与任务分工`，调 `onDiscussClick()`，`aria-controls="discuss-drawer"`）
  4. `世界`（`data-mobile-tab="world"`）：展开/折叠浮层，标题 `世界与匹配`，项：「热点与帖子」（描述 `查看世界动态与话题`，调 `onPlazaClick("plaza")`）、「匹配」（描述 `发现契合的话题与好友`，调 `onPlazaClick("match")`）。
  5. `设置`（`data-mobile-tab="settings"`）：展开/折叠浮层，标题 `设置与账户`，项：「设置」（描述 `模型偏好、提醒与外观`，调 `onSettingsClick("settings")`）、「账户」（描述 `查看资料与账号管理`，调 `onSettingsClick("profile")`）。
- 浮层渲染为 `<section aria-label="快捷导航" className="fixed inset-x-0 bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))] z-[69] max-h-[46dvh] overflow-y-auto rounded-t-[16px] border-t border-[color:var(--rim)] bg-[color:var(--glass2)] px-3.5 py-3 shadow-[0_-12px_28px_-18px_var(--drop)] md:hidden">`（带 `backdropFilter: "var(--bd-strong)"`）：
  - 顶部标题行含标题文本与「收起」按钮（`aria-label="收起快捷导航"`，`min-h-10 min-w-10`）。
  - 再次点击已打开的同一 Tab 会折叠浮层；选择任一项后自动折叠浮层并调用回调；监听 `keydown` `Escape` 折叠浮层。
  - **严禁**任何内部英文模块名（如 `novels`、`studio`、`discuss`）出现在面向用户的文案中。
  - 每个按钮 `min-h-11`（>=44px），文字色仅 `--ink` / `--ink2`，零粗体。

### 4.7 7 类对话内意图卡片精雕
1. **`frontend/components/ChatBubble.tsx`**：
   - 删除 3 处 `font-medium`（第 152, 166, 211 行），第 166 行 `<b className="font-medium">天气</b>` 改为 `<span>天气</span>`（严禁保留 `<b>`）。
   - 短片工作室卡、天气卡、网页/联网搜索卡的眉题左侧均加入 `<span className="card-glaze-dot" aria-hidden="true" />`；天气卡地名用 `<span className="tag">{w.location}</span>`。
   - **天气卡对称温度区间（直接在 `ChatCard` 内部 JSX 实现，不要拆到外部顶层函数，因为 `test_claude_agent_frontend.py` 的 `render_card` 只提取 `weatherDayLabel` / `weatherCondition` / `weatherTemperature` / `ChatCard` 四个函数体！）：**
     - 保留 `weatherTemperature(forecast)` 返回 `${forecast.low}°~${forecast.high}°`。
     - 主温度（`first`）与后续 3 天温度（`f`）：当 `temperature` 非空时输出：
       ```tsx
       <span
         className="temp-range readout"
         style={{ fontSize: "var(--fs-30)", color: "var(--ink)" }}
         aria-label={`${first.low} 至 ${first.high} 摄氏度`}
       >
         <span className="sr-only">{temperature}</span>
         <span aria-hidden="true" className="inline-flex items-center">
           <span>{first.low}<span className="temp-deg">°</span></span>
           <span className="temp-dash" />
           <span>{first.high}<span className="temp-deg">°</span></span>
         </span>
       </span>
       ```
       （后续 3 天不设 `fontSize: "var(--fs-30)"` 并用 `temp-dash temp-dash-sm`）。如此既实现绝对居中对称排版与无障碍朗读，又 100% 兼容 `test_claude_agent_frontend.py` 的 `"18°~25°"` 断言！
   - 保持 `onOpenNovel` / `onOpenDiscuss` 双处透传、`web_sources` 精确分支条件、文字气泡 `{/* 文字气泡` 显隐表达式、`<MessageText>`、朗读/复制/删除行、`msg-in-left`/`msg-in-right` 不变。
2. **`frontend/components/GeneratedImage.tsx`**：删除第 163、177 行 `font-medium`（`editSelected` 改用 `border-[color:var(--ink)] text-[color:var(--ink)]`）；其余不变。
3. **`frontend/components/NovelDraftCard.tsx`**：删除第 53、62 行 `font-medium`；页眉改 flex 布局并在标题前加 `<span className="card-glaze-dot" aria-hidden="true" />`，右侧加轻 `<span className="tag">已建书</span>` / `<span className="tag">待确认</span>`；**必须完整保留** `test_novel_chat_create_frontend.py` 锁定的全部文本和类名：`正在读取草稿…`、`书斋草稿 · 《`、`去书斋建书`、`已建书《`、`草稿已不存在`、`/novels/new?embed=1&draft=`、`.slice(0, 80)`、`ceramic-card w-[340px] max-w-full`、`btn btn-primary min-h-10`。
4. **`frontend/components/SongProjectCard.tsx`**：仅在 `SongCardShell` 页眉标题 `<span className="min-w-0 break-words text-fs-15 text-[color:var(--ink)]">` 左侧增加 `<span className="card-glaze-dot" aria-hidden="true" />`（用 flex 容器包裹）；必须保持 `<span className="tag shrink-0 text-fs-12">AI 生成</span>` 全文件唯一且在 `SongCardShell` 内。
5. **`frontend/components/DiscussTaskCard.tsx`**：仅在两个 ready 分支的页眉 `border-b px-4 py-3 text-fs-15` 前加 `<span className="card-glaze-dot" aria-hidden="true" />`（用 flex `items-center gap-2` 包裹）；**必须完整保留** `test_discuss_chat_card_components.py` 锁定的全部文本、`suggestionText` 四行表达式、`w-[340px]`、`/discuss/` 跳转表达式与 `onOpenDiscuss` 守卫。
6. **`frontend/components/DiscussNoteCard.tsx`**：仅在页眉 `<p className="text-fs-15">` 左侧加 `<span className="card-glaze-dot" aria-hidden="true" />`（flex `items-center gap-2` 包裹）；**必须完整保留** `send()` 函数、`catch` 块、`view.sent_at !== null`、`w-[420px]` 等全部锁定文本。

### 4.8 `frontend/components/desk/DeskDock.tsx` & `frontend/components/desk/DeskFrame.tsx`
- 两个组件的 Props 类型均新增**可选**字段：`workspaceNav?: ReactNode;`。
- `DeskDock` 原样透传 `workspaceNav={workspaceNav}` 给 `<DeskFrame>`。
- `DeskFrame` 仅当 `workspaceNav && mode !== "sheet"` 时，在 `headerClass` 区块上方渲染 `<div className="shrink-0 border-b border-[color:var(--rule)] px-4 py-2">{workspaceNav}</div>`（`workspaceNav` 未传时渲染结果与改前完全一致！）。
- 严守 `test_desk_contract_frontend.py`：`frontend/components/desk/*.tsx` 严禁出现 `font-medium/semibold/bold`、`fontWeight`、`font-weight`、`#hex`、`rgb(`、`rgba(`、`var(--stamp)`、`var(--ink3)`、`var(--dim)`、`<iframe`、`fetch(`、`ceramic-card`！不改 `sheetStyle` 中的 `94px` 公式、`verticalTabs`/`horizontalTabs`、`data-stage`、`deskStageByKey`。

### 4.9 `frontend/app/page.tsx`（**必须保留开头 UTF-8 BOM `\xef\xbb\xbf`！**）
- **绝对不许改动以下锁定区**：
  1. `ChatStreamEvent` 接口、`handleSend` SSE 流、`// 旅行规划卡：` 至 `if (data.done)`（SHA-256 锁）、`catch (err)` 至 `finally`（SHA-256 锁）。
  2. `startChatOpener`、`startDrawOpener`、`startPhotoOpener`、`handleKeyDown`、`composeSongSection`、`data-chat-openers` 精确 6 行 JSX 块（含按钮和空格）。
  3. `ChatModelFooter` 完整定义与调用（保留 `balance={strawberryBalance}` 和内部 3 处 `className="readout font-normal"`）。
  4. `<ComposerImageMenu ... />`、`<VoiceButton ... />`、两枚 `type="file"` 隐藏输入、模式退出条。
  5. `openNovelAt`、`openStudioAt`、`openDiscussAt`、`closeNovel`/`closeStudio`/`closeDiscuss` 的 `postMessage` 监听。
  6. `createLocalWatchPoller`、`createStudioNoticePoller`、本机/工作室提醒横幅、`checkStudioAccess(request.signal)`（恰好 1 次）、`checkDiscussAccess(request.signal)` 与 `const discussAllowed = discussAccess.owner === username && discussAccess.allowed;`。
  7. 7 个右侧抽屉 `id="agent-drawer"` .. `id="discuss-drawer"` 顺序、`drawer-panel` 恰好出现 7 次、`discuss-drawer` 宽度 `"calc((100vw - var(--rail-w) - 12px) * 2 / 3)"`、iframe 保活与 `Escape` 处理。
  8. `<ChatScrollArea renderLatestButton={false} onLatestVisibilityChange={setShowLatestPill}>` 与其后紧接的 `chat-latest` 按钮精确类名和位置。
  9. `<Glaze as="footer" variant="slab" ref={composerRef}` 保留 `rounded-[14px] px-[18px] pb-3 pt-3 ... max-md:pt-2 max-md:pb-1.5` 与 `composer-inner` 的 `max-md:py-1.5`。
- **精确升级点**：
  1. 顶部新增 import：`useTheme` from `@/lib/useTheme`、`useStrawberryBalance` from `@/lib/useStrawberryBalance`、`ChatMobileNav` from `@/components/ChatMobileNav`（可保留 `Sidebar` import 或删除无用 import，注意不要留 eslint unused-vars 警告）。
  2. 替换 `const [strawberryBalance, setStrawberryBalance] = useState<number | null>(null);` 为 `const strawberryBalance = useStrawberryBalance();`；解构 `const { dark, toggleTheme } = useTheme();`。
  3. 新增轻提示与引用脉冲状态：
     - `const [toastMessage, setToastMessage] = useState<string | null>(null);` + `toastTimerRef` + `showToast(msg)`（`2200ms` 自动清空，卸载清理）。
     - `const [composerCited, setComposerCited] = useState(false);` + `citedTimerRef`（卸载清理）。
     - 在 `askFromDesk` 中加入 `setComposerCited(true)`（`900ms` 后复位）与 `showToast("已引用至输入栏")`。
  4. **清零全部 9 处 `font-medium`**（第 232, 2570, 2614, 2907, 2936, 2956, 2990, 3032, 3063 行）。
  5. **撤除主页常驻左栏**：删除 `chat-left-material`、删除桌面常驻 `<Sidebar ... />`、删除常驻 `<ConversationPicker ... glazed={false} className="... max-lg:hidden" />`。
  6. **全宽度按需 `ConversationPicker` 滑出抽屉**：
     - 移除 `conversationPickerOpen` `useEffect` 中的 `mobileBreakpoint` 自动关闭逻辑（保留 `Escape` 与焦点陷阱，让桌面端和移动端都可按需开合）。
     - 移除 `conversationPickerOpen` 遮罩和弹窗上的 `lg:hidden`；桌面定位 `left-3 top-3 bottom-3`（遮罩 `left-0`），移动端保留 `max-md:left-0 max-md:top-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]`。
     - 同步将 `showHistory` 抽屉桌面定位改为 `left-3 top-3 bottom-3`（遮罩 `left-0`），7 个右侧抽屉遮罩改为 `left-0`。
  7. **桌面右缘悬浮 `案头 ‹` 微签（`desk-edge`）**：
     - 放在 `data-chat-panel` 内、**`<Glaze as="header">` 之前**！确保 `aria-controls="desk-panel"` 全文件仅出现 1 次，位于 `aria-label="案头"` 按钮上，且出现在 `aria-label="朗读"` 之前（`test_desk_contract_frontend.py` 强制校验！）。
     - 样式：`className={cn("desk-edge glaze glaze-slab max-md:hidden", (deskOpen || anyDrawerOpen) && "hidden")}`，内部 `<button type="button" onClick={() => setDeskOpenPersisted(!deskOpen)} aria-label="案头" aria-pressed={deskOpen} aria-controls="desk-panel" className="flex h-full w-full flex-col items-center justify-center gap-1.5 text-fs-13 text-[color:var(--ink2)] hover:text-[color:var(--ink)]">`（含 `<span className="h-[5px] w-[5px] rounded-full bg-[color:var(--seal)]" aria-hidden="true" />`、`<span>案</span>`、`<span>头</span>`、`<span aria-hidden="true" className="text-fs-12 leading-none">‹</span>`）。注意：此处是 `<aside>` 内的 `<button>`，不是 `glaze-layer` 复杂透镜，直接写简洁类名即可，确保 `backdropFilter: "var(--bd-strong)"` 或 `<Glaze as="aside" variant="slab">` 干净美观。
  8. **静默 52px 桌面 / 48px 移动顶栏**：
     - `<Glaze as="header" variant="strip" className={cn("chat-header absolute left-3 right-3 top-3 z-[2] grid h-[52px] grid-cols-[auto_minmax(60px,1fr)_auto] items-center gap-4 rounded-[14px] px-4 max-md:inset-x-0 max-md:top-0 max-md:flex max-md:h-[calc(48px+env(safe-area-inset-top))] max-md:items-center max-md:justify-between max-md:gap-1 max-md:rounded-none max-md:px-1.5 max-md:pt-[env(safe-area-inset-top)] max-md:pb-0", (voiceOn || handsFree) && "chat-header-live")}>`
     - 左：`flex min-w-0 items-center gap-2 max-md:gap-1`
       - 双环 Chloe SVG（`24×24`, `max-md:hidden`, `stroke="var(--ink)"`）
       - 对话按钮（`ref={conversationListButtonRef}`, `aria-label="对话列表"`, `aria-expanded={conversationPickerOpen}`, `aria-controls={conversationPickerOpen ? "conversation-picker-dialog" : undefined}`）：桌面显示文字 `对话`，移动显示 `<PanelLeft size={18} />`
       - 细竖线（`h-3.5 w-px bg-[color:var(--rule2)] max-md:hidden`）
       - 分身按钮（`type="button"`, `onClick={() => toggleDrawer("agent")}`, `aria-label="打开分身管理"`）：含 `<Seal variant="agent" avatar={agent?.avatar_emoji} size={28} className="max-md:w-[26px] max-md:h-[26px]" />` 与 `<span className="truncate text-fs-18 max-md:text-fs-16.5">{agent?.display_name || "我的分身"}</span>`（注意：去掉 `font-medium`！）
     - 中（`flex min-w-0 items-center gap-2.5 max-[980px]:hidden`）：
       - `<Signal mode={signalMode} className="h-[26px]" />`
       - 状态字 `<span className={cn("whitespace-nowrap text-fs-12", signalMode === "idle" ? "text-[color:var(--ink2)]" : "text-[color:var(--seal)]")}>{signalMode === "listening" ? "正在听" : signalMode === "speaking" ? "正在说" : "待命"}</span>`
     - 右（`flex shrink-0 items-center gap-1.5 max-md:gap-0.5`）：
       - `朗读` 按钮（`aria-label="朗读"`, `aria-pressed={voiceOn}`, 切换时调用 `showToast(voiceOn ? "已关闭朗读" : "已开启朗读")`）
       - `免提` 按钮（`aria-label="免提"`, `aria-pressed={handsFree}`, 切换时调用 `showToast(handsFree ? "已退出免提" : "已进入免提")`）
       - `夜/昼` 主题按钮（`type="button"`, `aria-label={dark ? "切换浅色" : "切换深色"}`, `title={dark ? "切换浅色" : "切换深色"}`, `onClick={() => { toggleTheme(); showToast(dark ? "已切换至昼 · 天青" : "已切换至夜 · 建盏"); }}`，内含 `<span className="theme-day">夜</span><span className="theme-night">昼</span>`）
       - 草莓余额胶囊（**全顶栏唯一 1 处** `<span className="readout font-normal">`，桌面横向、移动紧凑双行，`title="平台模型每条消息消耗 10 颗；自带模型聊天不扣"`，保证全文件 `className="readout font-normal"` 恰好出现 4 次！）。
  9. **聊天流与输入栏宽度对齐 `680px`**：
     - 消息容器由 `mx-auto flex w-full max-w-[760px] flex-col gap-7` 改为 `mx-auto flex w-full max-w-[680px] flex-col gap-[22px]`（注意：不要改动 `data-chat-openers` 内部 6 行！）。
     - `<Glaze as="footer" variant="slab" ref={composerRef}` 宽由 `w-[min(760px,calc(100%-48px))]` 改为 `w-[min(680px,calc(100%-48px))]`，并加 `composerCited && "composer-cited"`；内层 `<div data-chat-composer className="mx-auto max-w-[680px]">`。保留 `rounded-[14px] px-[18px] pb-3 pt-3 ... max-md:pt-2 max-md:pb-1.5`！
  10. **桌面 `DeskDock` 顶置模块切换带 + `<ChatMobileNav />` 挂载**：
      - 构建 `desktopWorkspaceNav` JSX（`flex flex-wrap items-center gap-1.5`），依次为：`分身` (`agent-drawer`)、`广场` (`exchange-drawer`)、`世界` (`plaza-drawer`)、`书斋` (`novel-drawer`)、条件 `studioAllowed &&` `工作室` (`studio-drawer`)、条件 `discussAllowed &&` `讨论群` (`discuss-drawer`)、`设置` (`settings-drawer`)；每枚使用 `chip` 类、`aria-controls`、`aria-expanded`，点击调用对应 `toggleDrawer`。传入 `<DeskDock ... workspaceNav={desktopWorkspaceNav} />`！
      - 挂载 `<ChatMobileNav ... />`（放在 `chat-shell` 末尾、`md:hidden`），精确包含 `onDiscussClick={() => { if (discussAllowed) toggleDrawer("discuss"); }}`、`discussActive={discussOpen}`、`discussAccessAllowed={discussAllowed}`、`studioAccessAllowed={studioAllowed}` 等全部 props（同时满足 `test_discuss_frontend_navigation.py` 与 `test_studio_wo3_polish_frontend.py` 对 `page.tsx` 的精确字面量锁定！）。
      - 挂载轻提示：`{toastMessage && <div className="chat-toast" role="status" aria-live="polite">{toastMessage}</div>}`。
  11. **检查 `page.tsx` 里 `test_ui_closeout_dialog_scrim.py` / `test_ui_polish_page_contracts.py` / `test_mobile_chat_fix.py`**：
      - 如果原 `<Sidebar>` 上有 `onNovelClick` / `onStudioClick` / `studioAccessAllowed` / `onDiscussClick` / `discussActive` / `discussAccessAllowed`，请确保它们在 `<ChatMobileNav>` 上逐字保留：
        - `onDiscussClick={() => { if (discussAllowed) toggleDrawer("discuss"); }}`
        - `discussActive={discussOpen}`
        - `discussAccessAllowed={discussAllowed}`
        - `studioAccessAllowed={studioAllowed}`
        - `onStudioClick={() => { if (studioAllowed) toggleDrawer("studio"); }}`
      - 检查 `ScrollText` 图标若无用可移除 import（避免 eslint warning）。
      - 确保未破坏任何既有 `eslint` 规则（0 error，warnings `<= 25`）。
      - **写入 `frontend/app/page.tsx` 后立即验证前 3 个字节是 `EF BB BF`！**

### 4.10 `backend/tests/test_ui_batch1_rsi.py`（新增）
全离线、不读仓库外文件、不读 git 历史；Node/SSR 用例先用 `require_node_dependencies()` 探测 `frontend/node_modules`（缺失则优雅 `pytest.skip`，参考 `test_novel_chat_create_frontend.py`）。至少包含：
1. Batch 1 全部 16 个前端源码文件零粗体检查（`font-medium|semibold|bold|extrabold|black`、`fontWeight`、`<(b|strong)\b`），附坏副本自检。
2. `globals.css` 可读性与关键规则检查：新增段无 `> 160` 字符的压缩单行，包含 `.chat-toast`（桌面 `bottom: 108px`）、`.temp-range`、`.desk-edge`、`@media (prefers-reduced-motion:reduce)`、`.card-glaze-dot`（不含 `var(--stamp)`），附坏副本自检。
3. `InkLandscape.tsx` 所有主 `<svg>` 均带 `preserveAspectRatio`，且 `login` 含三层水平平远山水 `hillFar` / `hillMid` / `hillNear`，附坏副本自检。
4. `login/page.tsx` 含竖排题款 `气韵生动 · 器为神用`、双行题签 `天青建盏`/`静默同行`、无「手机号验证码登录」按钮、零粗体，附坏副本自检。
5. `ChatBubble.tsx` 天气卡 Node SSR 检查：同时含 `.temp-range`、`.temp-dash`、`aria-label="18 至 25 摄氏度"` 与 `18°~25°`，无 `<b>`，附坏副本自检。
6. `ChatMobileNav.tsx` Node SSR 与静态检查：恰有 5 个底栏 Tab（`对话`、`分身`、`创作`、`世界`、`设置`），无 `<dialog`，无英文内部 ID 泄露（`(novels)`/`(studio)`/`(discuss)`）；模拟展开 `创作` 浮层（或验证源码与分支函数）证明 `studioAccessAllowed=false`/`discussAccessAllowed=false` 时不渲染工作室/讨论群，`true` 时均渲染可达，附坏副本自检。
7. `page.tsx` 契约检查：开头为 UTF-8 BOM `\xef\xbb\xbf`、不再含 `chat-left-material`、含 `desk-edge` 且唯一 `aria-controls="desk-panel"`、挂载 `<ChatMobileNav`、使用 `useStrawberryBalance()`、`DeskDock` 传入 `workspaceNav={desktopWorkspaceNav}`，附坏副本自检。

---

## 5. 并行工作流与拆分硬规矩（`dsh` 必读）

**用工作流（`workflow` 工具）并行**：在脚本里用 `parallel()` 同时运行以下 3 个文件完全不重叠的 agent；待 3 个都完成后，再运行第 4 个 agent 收尾 `page.tsx` 与 `test_ui_batch1_rsi.py`。

- **Agent 1（样式与入室）**：`frontend/app/globals.css`、`frontend/components/InkLandscape.tsx`、`frontend/app/login/page.tsx`
- **Agent 2（7 类卡片精雕）**：`frontend/components/ChatBubble.tsx`、`frontend/components/GeneratedImage.tsx`、`frontend/components/NovelDraftCard.tsx`、`frontend/components/SongProjectCard.tsx`、`frontend/components/DiscussTaskCard.tsx`、`frontend/components/DiscussNoteCard.tsx`
- **Agent 3（导航与案头）**：`frontend/lib/useStrawberryBalance.ts`、`frontend/components/ChatMobileNav.tsx`、`frontend/components/Sidebar.tsx`、`frontend/components/ConversationPicker.tsx`、`frontend/components/desk/DeskDock.tsx`、`frontend/components/desk/DeskFrame.tsx`
- **Agent 4（主页集成与新测试，在 Agent 1/2/3 完成后执行）**：`frontend/app/page.tsx`、`backend/tests/test_ui_batch1_rsi.py`

**硬规矩**：
1. 每个 agent 的任务说明必须自包含（子代理看不到主代理对话），并写明**不得调用 `subagent` / `subagent_fork` / `workflow`**。
2. 每个 agent 只许写自己归属清单内的文件，严禁跨界写文件，严禁修改任何既有测试文件。
3. 主代理只做拆分、派发、汇总、白名单核对、轻量局部测试与报告；不要跳过验证。
4. 完成后输出变更总结五项：① 拆分表（如实列出全部派出过的代理）；② 修改/新增了哪些文件；③ 实现了哪些功能与任务清单逐项对应；④ 实际运行了哪些校验命令及结果；⑤ 未完成或需人工确认的地方。

---

## 6. 验收标准（由主控在沙箱外执行）

1. `git status --porcelain` 仅含白名单内的 14 个修改文件 + 3 个新增文件 + `docs/tasks/2026-12-24-chloe-ui-batch1/02-spec.md`。
2. `backend/tests/` 下 0 个既有测试文件被修改；`frontend/app/page.tsx` 前 3 字节为 `EF BB BF`。
3. 37 个既有前端契约测试 + `tests/test_ui_batch1_rsi.py` 在沙箱外运行 **0 failed, 0 skipped**（通过数 `>= 589 + 新增用例数`）。
4. 在排除 `node_modules` 的 rsync 副本中跑 `tests/test_ui_batch1_rsi.py`，纯静态用例全过、Node 用例优雅 skip（0 failed）。
5. `frontend/` 下 `npx tsc --noEmit` 0 error、`npm run lint` 0 error（warnings `<= 25`）、`npm run build` exit 0。
6. 真实 Next.js + Headless Chrome CDP 拍摄昼/夜桌面（1440 / 960）、展开 `DeskDock`、手机（390）、手机「创作」浮层、登录页昼/夜、空对话开场态；所有可见文字 `fontWeight <= 400`、`W` 与 `W-17` 零横向溢出、0 console error。
7. 4 处 L3 变异测试（插入 `font-medium`、破坏对称温区/无障碍标签、撤掉 `studioAccessAllowed` 门禁、将 `.chat-toast` 改回 `bottom: 24px`）全部被 `test_ui_batch1_rsi.py` 拦截变红。
