# Chloe 画廊意境多主题同步 — L3 落地规格书（02-spec.md）

> **任务分级**：L3 产品/架构级主题与视觉改造（用户已于 `2026-12-24 14:03 EST` / 北京时间 `2026-12-25 03:03 CST` 确认批准）。
> **工作分支 / 目录**：`/Users/yangjing/Desktop/ai-workspace/Chloe/.worktrees/chloe-gallery-themes`（分支 `feat/chloe-gallery-themes`，基线 `c662689`）。
> **来源**：Antigravity `gallery-moods` v2.0.0 插件（8 套深浅双模式画境主题 + 16 张高清 WebP 壁纸 + 羽化阅读轻纱）。

---

## 1. 产品目标与用户已拍板的三项决定

1. **9 套主题清单（默认保留原版）**：保留 Chloe 现有「天青 · 建盏」（`default`）为默认主题，`globals.css` 原 4 套令牌块与水墨山水 SVG **一字不动**；新增全部 8 套画廊意境主题（均支持昼 / 夜 / 素瓷自动适配），共 9 套可切换。
2. **完整同步呈现**：配色令牌 + 高清 WebP 壁纸 + 聊天阅读栏羽化轻纱完整接入；开启「素瓷（减少透明度）」或系统开启减少透明度 / 增强对比度时，自动隐藏壁纸与轻纱、切换为 100% 不透明纯底以保可读性。
3. **入口克制**：切换入口仅放在 **「设置 → 外观」**（新增 9 格「主题画境」缩略图选择器）；主页顶栏保持克制，仅保留原有昼/夜快捷切换。

---

## 2. 现状事实（派单前已在 `HEAD c662689` 实测）

- **16 张高清 WebP 壁纸已预置完成**，位于 `frontend/public/themes/`（合计 `1064.5 KB`，全部通过 `RIFF....WEBP` 文件头校验，单张 `28.7–130.5 KB`）：
  `song-mountain`, `kyoto-moss`, `tokyo-rain`, `kanagawa`, `aman-light`, `bordeaux-midnight`, `iceland-sand`, `mojave-dusk`（各含 `-light.webp` 与 `-dark.webp`）。
- **已验证 32 套令牌矩阵**：`docs/tasks/2026-12-24-chloe-gallery-themes/gallery-tokens-reference.css` 存放了全部 8 套 × 4 态（昼 / 夜 / 昼素瓷 / 夜素瓷）的精确 CSS 变量块（已按 `test_design_tokens_contrast.py` 同口径算法验证全部 WCAG 2.x 门槛：`--ink >= 4.5`、`--ink2 >= 4.5`、`--seal >= 4.5` 含 `seal-soft@*`、`--ink3 >= 3.0`、`--btnink/--btn >= 4.5`、`--glyph/--stamp >= 4.5`；单行最大长度 84 字符）。
- **既有契约锁点（严禁破坏）**：
  - `backend/tests/test_design_system_gate.py`：`F1–F10`（禁止任意字号与 CSS 非 `var(--fs-*)` 的 `font-size`/`font`）、`K1–K6`（禁 shadcn 语义色、禁遗留变量名、Tailwind 颜色仅用 `[color:var(--token)]`）、`R2`（禁 `--ink3` 当文字色）、`R3`（`var(--stamp)` 全仓**只许**出现在 `globals.css` `--seal-soft` 定义与 `Seal.tsx` `fill="var(--stamp)"`）、`R4`（文字色禁带透明度后缀）、`T1–T8`（`globals.css` 令牌层）。
  - `backend/tests/test_design_tokens_contrast.py`：严锁 `globals.css` 现有 4 个主题块。
  - `backend/tests/test_ui_batch1_rsi.py`：
    - `frontend/app/page.tsx` **前 3 字节必须是 UTF-8 BOM (`efbbbf`)**；
    - `div_element_end()` 对 `data-chat-panel` 内 `<div` / `</div>` 做配对，因此阅读轻纱**必须使用 `<span aria-hidden="true" className="gallery-reading-veil" />`**（不要用 `<div`）；
    - `InkLandscape.tsx` 的 `art` 对象内容被逐项断言，**一字不动**；
    - `page.tsx` 和所有 CSS 严禁出现 `container-type` / `@container`；
    - 零粗体铁律（无 `font-medium/semibold/bold/extrabold/black`、`font-[\d+]`、`fontWeight >= 500`、`font-weight >= 500`、`<b>`、`<strong>`）；
    - `page.tsx` 含 `className="readout font-normal"` 恰好 4 次、`drawer-panel` 恰好 7 次、`aria-controls="desk-panel"` 恰好 1 次、`className="chat-toast"` 位于 `data-chat-panel` 内。
  - `backend/tests/test_ui_polish_settings_drawers.py`：`settings/page.tsx` 的 `<h1>` 必须保留 `设置` 与 `embedded ? " sr-only" : ""` 条件，`ChatModelSection` 与 `LocalWatchSection` 保持带前缀的 `key`。
  - `backend/tests/test_component_language.py`：`layout.tsx` `<body` 内保持 `<LensDefs />` → `<ConfirmProvider>` → `<PwaRegister />` 顺序；`settings/page.tsx` 保留 `Chloe AI 助理（内测版）` 等全部现有弹窗与文案。
  - `frontend/app/settings/page.tsx` 第 154、165 行现有两处历史 `font-medium`，本任务顺手清除以严格满足界面零粗体铁律。
  - 全仓 `frontend/app/page.tsx` 中现有 `<InkLandscape variant="chat" />` 在第 2537 行，`data-chat-panel` 在第 2608 行，昼/夜按钮在第 2678–2684 行，`<div className="chat-message-layer ...">` 在第 2693 行。

---

## 3. 文件白名单与红线

### 3.1 允许新增 / 修改的精确范围

**已预置（严禁删除或改名，16 个）：**
- `frontend/public/themes/{song-mountain,kyoto-moss,tokyo-rain,kanagawa,aman-light,bordeaux-midnight,iceland-sand,mojave-dusk}-{light,dark}.webp`

**允许新增（3 个）：**
1. `frontend/lib/themes.ts`
2. `frontend/app/gallery-themes.css`
3. `backend/tests/test_gallery_themes_frontend.py`

**允许修改（6 个）：**
1. `frontend/app/layout.tsx`
2. `frontend/lib/useTheme.ts`
3. `frontend/components/InkLandscape.tsx`
4. `frontend/app/page.tsx`（**严保 UTF-8 BOM `efbbbf`！**）
5. `frontend/app/settings/page.tsx`
6. `frontend/proxy.ts`（**实测修订 `2026-12-24`**：生产环境 `next start` 未登录访问 `/themes/mojave-dusk-dark.webp` 返回 `307 /login`，导致登录页壁纸空白；仅在 `config.matcher` 负向前瞻中把 `|textures|` 改为 `|textures|themes/|`，带末尾斜杠仅放行 `/themes/` 静态壁纸目录，严禁改动 `PUBLIC_PATHS = ["/login"]` 或任何鉴权分支。）

### 3.2 绝对禁止
- 严禁修改 `frontend/app/globals.css`、`frontend/components/Seal.tsx`、`frontend/components/Glaze.tsx` 或任何既有 `backend/tests/*.py`。
- 严禁修改 `package.json`、`package-lock.json`、任何后端业务代码、`.env` 或数据库。
- 严禁使用 `git commit`、`git push`、`git stash` 或切换分支。
- **停下来报告原则**：只有影响「实现什么」（规格矛盾、锁冲突）才停下来说明；只影响「怎么实现」的自行决定并写明理由；任何情况不回滚已完成工作。**你实测到的事实优先于规格断言。**

---

## 4. 逐文件实现任务清单

### 4.1 `frontend/lib/themes.ts`（新增）
- 导出：
  - `export const THEME_STORAGE_KEY = "chloe-theme";`
  - `export type ThemeId = "default" | "song-mountain" | "kyoto-moss" | "tokyo-rain" | "kanagawa" | "aman-light" | "bordeaux-midnight" | "iceland-sand" | "mojave-dusk";`
  - `export interface ThemeDefinition { id: ThemeId; label: string; subtitle: string; lightPaper: string; darkPaper: string; lightAccent: string; darkAccent: string; lightPreview: string | null; darkPreview: string | null; }`
  - `export const THEMES: readonly ThemeDefinition[]`（严格按以下 9 项顺序）：
    1. `default` / `天青 · 建盏` / `汝窑天青与建盏黑釉` / `#E8EEEA` / `#161412` / `#93AFA4` / `#7A6650` / `null` / `null`
    2. `song-mountain` / `松烟 · 宋山` / `北宋留白水墨远山` / `#F5F2EC` / `#121110` / `#74582A` / `#C8AE7E` / `/themes/song-mountain-light.webp` / `/themes/song-mountain-dark.webp`
    3. `kyoto-moss` / `京都 · 苔庭` / `雨后苔石与竹影素墙` / `#F2F5F4` / `#101518` / `#2D6460` / `#85B4AE` / `/themes/kyoto-moss-light.webp` / `/themes/kyoto-moss-dark.webp`
    4. `tokyo-rain` / `雨夜东京 · 画境` / `雨滴窗景散景与晨雾` / `#F2F5F9` / `#0E131B` / `#1E5F8E` / `#5CB8E6` / `/themes/tokyo-rain-light.webp` / `/themes/tokyo-rain-dark.webp`
    5. `kanagawa` / `神奈川 · 墨浪` / `水墨浮世绘巨浪群青` / `#F2ECBC` / `#1F1F28` / `#4D699B` / `#7E9CD8` / `/themes/kanagawa-light.webp` / `/themes/kanagawa-dark.webp`
    6. `aman-light` / `安缦 · 光影` / `玄武岩与洞石建筑光影` / `#F4F3F0` / `#111112` / `#2B2A28` / `#CFCBC2` / `/themes/aman-light-light.webp` / `/themes/aman-light-dark.webp`
    7. `bordeaux-midnight` / `红酒 · 午夜` / `巴黎微水泥与奥斯曼晨光` / `#F7F3F2` / `#141013` / `#7A2E43` / `#D28E9C` / `/themes/bordeaux-midnight-light.webp` / `/themes/bordeaux-midnight-dark.webp`
    8. `iceland-sand` / `冰岛 · 黑沙` / `玄武岩黑沙滩与北极雪原` / `#F1F5F8` / `#0E1216` / `#245B73` / `#8EC5D6` / `/themes/iceland-sand-light.webp` / `/themes/iceland-sand-dark.webp`
    9. `mojave-dusk` / `落日 · 莫哈韦` / `沙丘余晖与晨光杏象牙` / `#F7F1E8` / `#15110E` / `#9A4D24` / `#DF9F6B` / `/themes/mojave-dusk-light.webp` / `/themes/mojave-dusk-dark.webp`
  - `export function parseThemeId(raw: string | null | undefined): ThemeId`（不在合法 9 项内一律回退 `"default"`）
  - `export function getThemeDefinition(id: ThemeId): ThemeDefinition`（回退 `THEMES[0]`）
  - `export const GALLERY_THEME_IDS: readonly Exclude<ThemeId, "default">[]`（8 个非默认 ID）
- 不要在 `themes.ts` 中写任何 React / DOM 依赖，确保纯 Node 测试可直接 import。

### 4.2 `frontend/app/gallery-themes.css`（新增）
- **原样纳入** `docs/tasks/2026-12-24-chloe-gallery-themes/gallery-tokens-reference.css` 中的全部 32 个主题令牌块（一字不差，保证 WCAG AA 与 `--stamp` / `--seal` / `--ink2` / `--ink3` 校准值 100% 精确）。
- 在 32 个块之后追加画廊壁纸与阅读轻纱图层规则（多行缩进、每行 `<= 160` 字符、严禁 `font-size` / `font:` / `var(--stamp)` / `container-type` / `@container` / 遗留变量名）：
  ```css
  .gallery-backdrop,
  .gallery-reading-veil {
    display: none;
  }

  :root[data-theme] .ink-landscape {
    display: none;
  }

  :root[data-theme] .gallery-backdrop {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 0;
    pointer-events: none;
    background-image: var(--gallery-bg);
    background-size: cover;
    background-position: center;
    background-repeat: no-repeat;
  }

  :root[data-theme] .gallery-backdrop-hero {
    opacity: var(--gallery-opacity-hero);
  }

  :root[data-theme] .gallery-backdrop-chat {
    opacity: var(--gallery-opacity-chat);
  }

  :root[data-theme] .gallery-reading-veil {
    display: block;
    position: absolute;
    top: 0;
    bottom: 0;
    left: 50%;
    transform: translateX(-50%);
    width: min(776px, 100%);
    z-index: 0;
    pointer-events: none;
    background: linear-gradient(
      90deg,
      transparent 0%,
      var(--gallery-veil) 8%,
      var(--gallery-veil) 92%,
      transparent 100%
    );
  }

  :root[data-theme][data-solid] .gallery-backdrop,
  :root[data-theme][data-solid] .gallery-reading-veil {
    display: none;
  }
  ```
- 注意：不要在 `gallery-themes.css` 里加任何 `@media` 压缩块，保持文件清爽可读。

### 4.3 `frontend/app/layout.tsx`（修改）
- 在 `import "./globals.css";` 后紧跟 `import "./gallery-themes.css";`。
- 升级 `<head>` 内联首屏防闪屏脚本 `sync()`：
  - 内置 8 个画廊主题的 `--paper` 映射对象 `THEME_COLORS`（与 `frontend/lib/themes.ts` 精确一致）：
    - `song-mountain`: `{ light: '#F5F2EC', dark: '#121110' }`
    - `kyoto-moss`: `{ light: '#F2F5F4', dark: '#101518' }`
    - `tokyo-rain`: `{ light: '#F2F5F9', dark: '#0E131B' }`
    - `kanagawa`: `{ light: '#F2ECBC', dark: '#1F1F28' }`
    - `aman-light`: `{ light: '#F4F3F0', dark: '#111112' }`
    - `bordeaux-midnight`: `{ light: '#F7F3F2', dark: '#141013' }`
    - `iceland-sand`: `{ light: '#F1F5F8', dark: '#0E1216' }`
    - `mojave-dusk`: `{ light: '#F7F1E8', dark: '#15110E' }`
  - 读取 `chloe-theme`（默认 `'default'`），仅当 `THEME_COLORS[theme]` 存在时设 `root.dataset.theme = theme`，否则 `delete root.dataset.theme`（防止脏值残留）。注意做条件写入避免 MutationObserver 死循环（`if (root.dataset.theme !== theme) ...` / `if (root.hasAttribute('data-theme')) root.removeAttribute('data-theme')`）。
  - 同步 `meta[name="theme-color"]`：`var pair = THEME_COLORS[theme]; var colorHex = pair ? (dark ? pair.dark : pair.light) : (dark ? '#161412' : '#E8EEEA');`。
  - `MutationObserver` 的 `attributeFilter` 扩展为 `['class','data-solid','data-theme']`。
  - `storage` 监听扩展为含 `event.key === 'chloe-theme'`。
- **严禁**改动 `<body>` 内 `<LensDefs />` → `<ConfirmProvider>` → `<PwaRegister />` 顺序；**严禁**改动 `embed=1` 壳脚本。

### 4.4 `frontend/lib/useTheme.ts`（修改）
- 引入 `{ THEME_STORAGE_KEY, parseThemeId, type ThemeId } from "@/lib/themes"`。
- `snapshot()` 返回值末尾追加 `|${parseThemeId(root.dataset.theme)}`（SSR fallback 为 `"system|false|false|false|false|default"`）。
- `subscribe()` 中 `MutationObserver` 的 `attributeFilter` 扩展含 `"data-theme"`。
- `persist(key, value)`：
  - 写入 `localStorage.setItem(key, value)`（包裹 `try/catch`）；
  - 当 `key === THEME_STORAGE_KEY` 时：先 `const valid = parseThemeId(value);` 若 `valid === "default"` 则 `delete root.dataset.theme`，否则 `root.dataset.theme = valid`；
  - 派发 `window.dispatchEvent(new Event("chloe-theme-change"));`；
  - **跨 iframe 实时同步**：若 `window.top && window.top !== window`，在 `try/catch` 内也向 `window.top.dispatchEvent(new Event("chloe-theme-change"))` 派发（且如果设置 iframe 改的是 `chloe-appearance` / `chloe-solid` / `chloe-theme`，主窗口读取同一个同源 `localStorage` 会即时重算并刷新，同时主窗口 `sync()` 也会触发其它内嵌 iframe 的 `storage` / 同源同步）。
- 导出 `setTheme = (next: ThemeId) => persist(THEME_STORAGE_KEY, parseThemeId(next))`，并在返回对象中增加 `theme: parseThemeId(theme), setTheme`。完全保持原有所有导出字段（`appearance, setAppearance, dark, solid, effectiveSolid, systemSolid, setSolid, toggleTheme`）与 `Appearance` 类型不变。

### 4.5 `frontend/components/InkLandscape.tsx`（修改）
- **严禁改动 `art` 对象内的任何字符！**
- 仅修改 `InkLandscape` 函数返回 JSX：
  - `variant === "chat"` 时，在原有两枚 `.ink-landscape` 之外追加 `<div aria-hidden="true" className="gallery-backdrop gallery-backdrop-chat" />`；
  - `variant === "chat-mobile"` 时，追加 `<div aria-hidden="true" className="gallery-backdrop gallery-backdrop-chat" />`；
  - 其余（`"login" | "page" | "world"`）追加 `<div aria-hidden="true" className="gallery-backdrop gallery-backdrop-hero" />`。
- 注意：默认主题下 `.gallery-backdrop` 是 `display: none`，浏览器**不会**发起任何 `.webp` 图片请求！

### 4.6 `frontend/app/page.tsx`（修改 — **严保开头 UTF-8 BOM `efbbbf`！**）
- 仅做以下 3 处精确小改：
  1. 在 `import { useTheme } from "@/lib/useTheme";` 旁新增 `import { getThemeDefinition } from "@/lib/themes";`；将 `const { dark, toggleTheme } = useTheme();` 改为 `const { dark, toggleTheme, theme } = useTheme();`。
  2. 在 `data-chat-panel` 内部、`<div className="chat-message-layer ...">` 紧邻上方插入一行：
     `<span aria-hidden="true" className="gallery-reading-veil" />`
     （**绝不能用 `<div`！** 否则影响 `div_element_end` 或嵌套结构）。
  3. 顶栏昼/夜按钮 `onClick` 轻提示改为：
     ```tsx
     onClick={() => {
       toggleTheme();
       if (theme === "default") {
         showToast(dark ? "已切换至昼 · 天青" : "已切换至夜 · 建盏");
       } else {
         const name = getThemeDefinition(theme).label;
         showToast(dark ? `已切换至浅色 · ${name}` : `已切换至深色 · ${name}`);
       }
     }}
     ```
- 写入后立即验证前 3 字节为 `efbbbf`！严禁触碰任何既有锁区或引入任何粗体类。

### 4.7 `frontend/app/settings/page.tsx`（修改）
- 引入 `{ THEMES, getThemeDefinition, type ThemeId } from "@/lib/themes"`。
- 从 `useTheme()` 解构 `{ appearance, setAppearance, dark, theme, setTheme, solid, effectiveSolid, systemSolid, setSolid }`。
- **清除全页两处历史 `font-medium`**：`headingClass` 去掉 `font-medium`；`<h1>` 去掉 `font-medium`（保留 `embedded ? " sr-only" : ""` 与 `设置` 标题）。确保 `settings/page.tsx` 零粗体。
- 保留 `role="radiogroup" aria-label="外观"` 与三段式按钮及键盘导航：`theme === "default"` 时文案为 `跟随系统 / 昼　天青 / 夜　建盏` 与 `白天是汝窑的天青，夜里是建盏的黑釉。选择会记在这台设备上。`；画廊主题下为 `跟随系统 / 昼　浅色 / 夜　深色` 与 `当前画境：${activeTheme.label}（${activeTheme.subtitle}）。选择会记在这台设备上。`（`activeTheme = getThemeDefinition(theme)`）。
- 在 `外观` 三段式与 `素瓷（减少透明度）` 之间新增 **「主题画境」** 区块：
  - 小标题 `主题画境`（`text-fs-13 tracking-[0.08em] text-[color:var(--ink2)]`，零粗体）；
  - `<div role="radiogroup" aria-label="主题画境" className="grid grid-cols-3 gap-2.5 max-sm:grid-cols-2" onKeyDown={...}>`（支持 `ArrowRight/ArrowDown`、`ArrowLeft/ArrowUp`、`Home`、`End` 切换并移焦）；
  - 9 枚 `<button type="button" role="radio" aria-checked={selected} tabIndex={selected ? 0 : -1} onClick={() => setTheme(item.id)}>` 卡片（边框选中态 `border-[color:var(--ink)]`，未选中态 `border-[color:var(--rule2)]`，底色 `var(--tile)`，圆角 `10px`，`overflow-hidden`）：
    - 缩略图区 `relative aspect-[16/10] w-full overflow-hidden`：
      - `item.id === "default"`：用内联渐变绘制天青/建盏双层远山色块（零硬编码图片请求，按 `dark` 展示对应 `paper`/`accent`）；
      - 其余 8 张画廊主题：`<img src={dark ? item.darkPreview! : item.lightPreview!} alt="" loading="lazy" className="h-full w-full object-cover" />`；
      - 选中态在右上角放一枚极小低调圆点（`h-2 w-2 rounded-full bg-[color:var(--seal)]`）作为确认指示（禁用 `var(--stamp)`）。
    - 底部信息区（`flex items-center justify-between gap-2 px-2.5 py-2`）：
      - 单行主题名 `<span className="truncate text-fs-12 text-[color:var(--ink)]">{item.label}</span>`；
      - 双色标圆点（`item.lightPaper`/`item.darkPaper` 与 `item.lightAccent`/`item.darkAccent`，`h-2.5 w-2.5 rounded-full border border-[color:var(--rule2)]`）。
  - 下方说明 `点选即刻切换配色与背景；开启下方「素瓷」可隐藏壁纸并切回纯色底。`（`text-fs-12 text-[color:var(--ink2)]`）。
- 严格遵守 `F1–F10` / `K1–K6` / `R2–R4`：字号仅用 `text-fs-*`、颜色仅用 `[color:var(--token)]`、禁用 `var(--stamp)`、禁用 `--ink3` 文字色、禁用文字透明度后缀、禁用 `font-medium/semibold/bold`。

### 4.8 `backend/tests/test_gallery_themes_frontend.py`（新增）
全离线、不读仓库外文件、不读 git 历史，包含：
1. **16 张 WebP 资产校验**：逐一存在、前 12 字节 `RIFF....WEBP`、单张 `<= 256 KiB`（附坏副本自检）。
2. **32 套令牌矩阵 WCAG 2.x 对比度校验**：解析 `frontend/app/gallery-themes.css` 全部 8 套 × 4 态（`day`, `night`, `day-solid`, `night-solid`），按与 `test_design_tokens_contrast.py` 完全相同的层叠、`over()`、`luminance()`、`contrast()` 算法校验 `--ink >= 4.5`、`--ink2 >= 4.5`、`--seal >= 4.5`（含 `seal-soft@*`）、`--ink3 >= 3.0`、`--btnink/--btn >= 4.5`、`--glyph/--stamp >= 4.5`；附坏副本自检（调暗 `song-mountain` 深色 `--ink2` 必须变红）。
3. **`gallery-themes.css` 卫生门禁**：零 `font-size`/`font:`、零 `var(--stamp)`、零 `container-type` / `@container`、零遗留变量名、零粗体、零超 160 字符行；含 `:root[data-theme] .ink-landscape { display: none; }`、`:root[data-theme][data-solid] .gallery-backdrop` 与 `.gallery-reading-veil` 隐藏规则；附多行 `container-type: inline-size;` 与删除素瓷隐藏规则两个坏副本自检。
4. **注册表与接入契约**：
   - `frontend/lib/themes.ts` 导出 9 套 `THEMES`、`parseThemeId`、`getThemeDefinition`，若 Node/TS 可用则实跑 `parseThemeId("bogus") === "default"` 与 8 个画廊 ID 回环（缺失 `node_modules` 时优雅 `pytest.skip`）；
   - `frontend/app/layout.tsx` 引入 `./gallery-themes.css`、监听 `chloe-theme` 与 `data-theme`、同步 `theme-color`；
   - `frontend/lib/useTheme.ts` 导出 `theme`/`setTheme`、向 `window.top` 派发 `chloe-theme-change`；
   - `frontend/components/InkLandscape.tsx` 追加 `gallery-backdrop-chat` 与 `gallery-backdrop-hero` 且未改 `art` 关键标识；
   - `frontend/app/page.tsx` 前 3 字节为 `efbbbf`、在 `data-chat-panel` 内且位于 `chat-message-layer` 前渲染 `<span aria-hidden="true" className="gallery-reading-veil" />`（不含 `<div`）；
   - `frontend/app/settings/page.tsx` 零粗体、含 `aria-label="主题画境"`、`role="radiogroup"` 与 `setTheme(`、且不破坏既有 `h1` 契约；
   - `frontend/proxy.ts` 的 `config.matcher` 负向前瞻包含 `|textures|themes/|`, 且 `PUBLIC_PATHS` 仍精确为 `["/login"]`（附移除 `themes/` 与扩大 `PUBLIC_PATHS` 的坏副本自检）。

---

## 5. 并行工作流拆分硬规矩（`dsh` 必读）

**用工作流（`workflow` 工具）并行**：在脚本里用 `parallel()` 同时运行 3 个文件完全不重叠的 agent；待 3 个都完成后，再运行 Agent 4 编写新测试。

- **Agent 1（注册表与样式）**：`frontend/lib/themes.ts`、`frontend/app/gallery-themes.css`
- **Agent 2（布局、Hook 与背景）**：`frontend/app/layout.tsx`、`frontend/lib/useTheme.ts`、`frontend/components/InkLandscape.tsx`
- **Agent 3（主页轻纱与设置页画境选择器）**：`frontend/app/page.tsx`、`frontend/app/settings/page.tsx`
- **Agent 4（待 Agent 1–3 完成后执行）**：`backend/tests/test_gallery_themes_frontend.py`

**硬规矩**：
1. 每个 agent 的任务说明必须自包含（子代理看不到主代理对话），并写明**不得调用 `subagent` / `subagent_fork` / `workflow`**。
2. 每个 agent 只许写自己归属清单内的文件，严禁跨界写文件，严禁触碰 `globals.css`、任何既有测试或 `frontend/public/themes/*.webp`。
3. 完成后输出变更总结五项：① 拆分表（如实列出全部派出过的代理）；② 修改/新增文件清单；③ 与任务清单逐项对应；④ 实际运行的校验命令与输出；⑤ 未完成或需人工确认项。

---

## 6. 验收标准（由主控在沙箱外执行）

1. `git status --porcelain=v1` 严格匹配白名单（5 个修改 + 3 个新代码/测试 + 16 张 `.webp` + 任务文档目录），`globals.css` 与所有既有 `backend/tests/*.py` 0 改动，`page.tsx` 前 3 字节为 `efbbbf`。
2. 61 个既有前端契约测试 + `tests/test_gallery_themes_frontend.py` 在沙箱外 **0 failed, 0 skipped**；排除 `node_modules` 的 rsync 副本跑 `tests/test_gallery_themes_frontend.py` **0 failed**。
3. 4 处 L3 变异测试（调暗 `song-mountain` 深色 `--ink2`、注入多行 `container-type: inline-size;`、删除素瓷模式隐藏 `.gallery-backdrop`、`settings/page.tsx` 插入 `font-medium`）全部变红击杀。
4. `frontend/` 下 `npx tsc --noEmit` 0 error、`npm run lint` 0 error（warnings `<= 25`）、APFS 克隆 Turbopack `npm run build` exit 0。
5. 真实 Next.js + Headless Chrome CDP 拍摄 10 张截图（含设置页昼/夜 9 格选择器、松烟·宋山昼/夜/素瓷、京都·苔庭深色、雨夜东京深色+展开 `DeskDock`、落日·莫哈韦登录页、红酒·午夜手机、默认天青·建盏回归）：`deterministic: true`、`consoleErrors: []`、`pageErrors: []`、`heavyCount: 0`、零横向溢出、默认主题 0 个 `/themes/*.webp` 网络请求、画廊主题按需仅加载单张 `.webp`（HTTP 200）、素瓷态 `.gallery-backdrop` `display === "none"`、设置 iframe 切换即时同步主窗口。
