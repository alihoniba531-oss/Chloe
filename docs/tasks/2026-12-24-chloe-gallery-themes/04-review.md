# Chloe 画廊意境多主题同步 — 全新上下文独立复核报告（04-review.md）

> **复核时间**：`2026-12-24 14:27:41 EST`（美东）/ `2026-12-25 03:27:41 CST`（北京时间）
> **任务分级**：L3 产品/架构级主题与视觉改造
> **基线提交**：`c662689`（`feat(ui): land Chloe UI Batch 1 Tianqing/Jianzhan redesign`）
> **复核副本**：`/Users/yangjing/.gemini/antigravity/brain/288936bf-2d8c-468d-9bb9-94940a811069/scratch/review-chloe-gallery-themes`
> **依据**：仅基于落盘规格书 `02-spec.md`、完整 diff `.review/changes.patch`、复核副本源码/资产、独立实跑命令与 `theme-shots/01–10.png` 真实截图（执行者两份报告仅作线索核查，不作为直接证据）。

---

## 1. 复核结论

**`VERDICT: APPROVE`**

本次改造严格遵守白名单、零粗体、设计系统令牌、毛玻璃安全与 `proxy.ts` 最小放行原则；6 个修改文件、3 个新增代码/测试文件与 16 张 WebP 壁纸全部核验通过；独立复跑 8 个核心契约测试（`74 passed`）、54 个前端/UI/设计测试（`880 passed`）、4 个附加关联测试（`37 passed`）、无 `node_modules` rsync 副本（`15 passed, 1 skipped`）、`tsc --noEmit`（0 error）、`eslint`（0 error, 25 warnings 基线）；12 项独立变异实验击杀 10 项（覆盖规格要求的全部 4 处及以上核心变异，另有 2 项属测试加固建议）；全部 10 张真实 Next.js + Headless Chrome CDP 截图逐张审看通过，无阻塞合并缺陷。

> **口径提示**：执行者首轮报告称「56 个 `test_ui_*` / `test_design*` / `*frontend*.py` 文件（含新测试）→ `901 passed`」；独立复核在复核副本中实际匹配到 `54` 个文件（`880 passed`，加上未包含在上述通配符内的 `test_component_language.py` 等核心测试共覆盖全部契约，见下表）。此外，本复核环境未重跑 Turbopack `npm run build` 与在线 CDP 重拍，已验证静态产物与既有落盘 10 张截图。

---

## 2. 验收标准与核验清单逐条核验

| # | 核验项 | 结果 | 证据（命令 / 文件行号 / 退出码） |
| --- | --- | --- | --- |
| 1 | `git status --porcelain=v1 -uall` 严格匹配白名单 | 通过 | 仅 6 个修改文件（`frontend/app/layout.tsx`、`frontend/app/page.tsx`、`frontend/app/settings/page.tsx`、`frontend/components/InkLandscape.tsx`、`frontend/lib/useTheme.ts`、`frontend/proxy.ts`）、3 个新增代码/测试文件（`frontend/lib/themes.ts`、`frontend/app/gallery-themes.css`、`backend/tests/test_gallery_themes_frontend.py`）、16 张 `frontend/public/themes/*.webp`、2 份任务文档（`02-spec.md`、`gallery-tokens-reference.css`）。 |
| 2 | 禁改文件零改动与空白检查 | 通过 | `git diff c662689 -- frontend/app/globals.css frontend/components/Seal.tsx frontend/components/Glaze.tsx frontend/package.json frontend/package-lock.json backend/tests/` 输出为空；`git diff --check` 退出码 `0` 无输出；`InkLandscape.tsx` diff 仅改动第 375–384 行返回 JSX，`art` 对象零改动。 |
| 3 | `frontend/app/page.tsx` UTF-8 BOM 与阅读轻纱结构 | 通过 | `head -c 3 frontend/app/page.tsx \| xxd -p` → `efbbbf`；第 2702 行 `<span aria-hidden="true" className="gallery-reading-veil" />` 为自闭合 `<span>`（非 `<div`），位于 `data-chat-panel` 内（开闭标签净深度 `1`，偏移 `116364 < 123214 < 123267`），紧邻 `chat-message-layer` 之前。 |
| 4 | `proxy.ts` 安全审查（最小放行面） | 通过 | [proxy.ts](file:///Users/yangjing/.gemini/antigravity/brain/288936bf-2d8c-468d-9bb9-94940a811069/scratch/review-chloe-gallery-themes/frontend/proxy.ts#L3) 仍精确为 `const PUBLIC_PATHS = ["/login"];`；[proxy.ts](file:///Users/yangjing/.gemini/antigravity/brain/288936bf-2d8c-468d-9bb9-94940a811069/scratch/review-chloe-gallery-themes/frontend/proxy.ts#L40) 仅将 `\|textures\|` 改为 `\|textures\|themes/\|`。`find frontend/app -maxdepth 3 -type d` 确认不存在任何 `/themes` 应用路由。正则边界测试：`/themes/mojave-dusk-dark.webp` 与 `/themes/` 跳过代理；`/themes`、`/themes-admin`、`/themesfoo`、`/themesfoo/bar`、`/foo/themes/bar`、`/`、`/settings` 均仍走代理鉴权。说明：原始正则对未归一化字符串 `/themes/../settings` 命中 `themes/`（与既有 `api`/`icons`/`textures`/`uploads`/`fonts` 同类，生产由 Next.js 在路由/代理前执行 URL 路径归一化）。 |
| 5 | 零粗体、设计系统与毛玻璃安全扫描 | 通过 | 独立 Python 正则扫描全部 7 个新增/修改前端文件（`themes.ts`、`gallery-themes.css`、`layout.tsx`、`useTheme.ts`、`InkLandscape.tsx`、`page.tsx`、`settings/page.tsx`），全部 `CLEAN`：零 `font-medium/semibold/bold/extrabold/black`、零 `font-[\d+]`、零 `fontWeight >= 500`、零 `font-weight >= 500`、零 `<b>`/`<strong>`、零 `var(--stamp)`、零 `container-type`/`@container`、零 `--ink3` 文字色、零文字透明度后缀。`settings/page.tsx` 第 157、167 行两处历史 `font-medium` 已清除。 |
| 6 | `gallery-themes.css` 前缀一致性、行宽与 32 块 WCAG 2.x AA | 通过 | 前 `1567` 行与 `gallery-tokens-reference.css` `diff -u` 逐字节完全一致（`EXACT_PREFIX_MATCH`）；总长 `1621` 行，最长行 `84` 字符（`<= 160`），零 `font-size`/`font:`、零遗留变量。32 个令牌块全过 WCAG 2.x AA，最小余量：`--ink` `7.26`（`>= 4.5`，`kanagawa/day` on `slip`）、`--ink2` `4.81`（`>= 4.5`，`kanagawa/day` on `slip`）、`--seal` `4.72`（`>= 4.5`，`kanagawa/night-solid` on `seal-soft@glass2`）、`--ink3` `3.21`（`>= 3.0`，`kanagawa/day` on `slip`）、`--btnink/--btn` `4.90`（`>= 4.5`，`kanagawa/day` on `--btn`）、`--glyph/--stamp` `4.72`（`>= 4.5`，`bordeaux-midnight/night` on `--stamp`）。 |
| 7 | 16 张 WebP 资产与三处色值对齐 | 通过 | 16 张 `.webp` 均通过 `RIFF....WEBP` 校验，合计 `1064.5 KB`，单张 `28.7–130.5 KB`（`<= 256 KiB`），`bad=[]`。8 个画廊主题的 `lightPaper`/`darkPaper` 在 `themes.ts`、`layout.tsx` `THEME_COLORS` 与 `gallery-themes.css` `--paper` 三处逐项一致（`paper_match=True`）。 |
| 8 | `layout.tsx` 首屏防闪屏与 `useTheme.ts` 跨 iframe 同步安全审查 | 通过 | [layout.tsx](file:///Users/yangjing/.gemini/antigravity/brain/288936bf-2d8c-468d-9bb9-94940a811069/scratch/review-chloe-gallery-themes/frontend/app/layout.tsx#L54) 用 `Object.prototype.hasOwnProperty.call(THEME_COLORS, theme)` 防脏值/原型键注入（如 `__proto__`）；所有写入均为条件变更且 `root.style.colorScheme` 不在 `attributeFilter: ['class','data-solid','data-theme']` 内，无 `MutationObserver` 死循环；`<body>` 顺序 `<LensDefs />` → `<ConfirmProvider>` → `<PwaRegister />` 未动。[useTheme.ts](file:///Users/yangjing/.gemini/antigravity/brain/288936bf-2d8c-468d-9bb9-94940a811069/scratch/review-chloe-gallery-themes/frontend/lib/useTheme.ts#L11) 对 `root.dataset.theme` 与 `persist()` 均经 `parseThemeId` 白名单收敛，防 `\|` 分隔符污染；`subscribe()` 返回清理函数执行 `observer.disconnect()` 与媒体查询 `removeEventListener`/`removeListener`，无监听泄漏；跨 iframe `window.top.dispatchEvent(new Event("chloe-theme-change"))` 已用 `try/catch` 包裹。 |
| 9 | 核心契约测试（8 文件） | 通过 | `pytest -v -p no:cacheprovider tests/test_gallery_themes_frontend.py tests/test_design_system_cn.py tests/test_design_system_css.py tests/test_design_system_gate.py tests/test_design_tokens_contrast.py tests/test_component_language.py tests/test_ui_batch1_rsi.py tests/test_ui_polish_settings_drawers.py` → **`74 passed in 4.77s`**，退出码 `0`（`0 failed, 0 skipped`）。 |
| 10 | 附加关联测试（4 文件） | 通过 | `tests/test_empty_states_chat_openers.py`、`tests/test_mobile_chat_fix.py`、`tests/test_novel_p2_r1.py`、`tests/test_phase_a_foundation.py` → **`37 passed, 46 warnings in 4.61s`**（均为 Python 3.14 下 slowapi 既有 `DeprecationWarning`），退出码 `0`。 |
| 11 | 全量 `test_ui_*.py` / `test_design*.py` / `*frontend*.py`（54 文件） | 通过 | `pytest -n auto -q -p no:cacheprovider tests/test_ui_*.py tests/test_design*.py tests/*frontend*.py` → **`880 passed in 40.75s`**，退出码 `0`（`0 failed, 0 skipped`）。 |
| 12 | 排除 `frontend/node_modules` 的 rsync 临时副本 | 通过 | `tests/test_gallery_themes_frontend.py` → **`15 passed, 1 skipped in 0.08s`**，退出码 `0`；仅 `test_themes_registry_runtime_behavior` 按预期优雅 skip。 |
| 13 | TypeScript 与 ESLint | 通过 | `npx tsc --noEmit` 退出码 `0`（无输出）；`npm run lint` 退出码 `0`（`0 errors, 25 warnings`，警告全位于未改动的 `page.tsx` 既有行及 `plaza/page.tsx:603`，新增/修改区域零新增警告）。 |

### 独立变异实验（`/tmp` 临时副本，测完自动 `trap rm -rf` 删除）

| 编号 | 变异内容 | 目标测试 | 结果 |
| --- | --- | --- | --- |
| M1 | `gallery-themes.css` 中 `song-mountain` 深色 `--ink2: #ABA69F;` → `#181818;` | `test_gallery_theme_token_matrix_contrast` | **KILLED**（`rc=1`） |
| M2 | `gallery-themes.css` 中 `kyoto-moss` `night-solid` `--seal` → `#202020` | `test_gallery_theme_token_matrix_contrast` | **KILLED**（`rc=1`） |
| M3 | `gallery-themes.css` 末尾注入多行 `container-type:\n  inline-size;` | `test_gallery_themes_css_hygiene` | **KILLED**（`rc=1`） |
| M4 | 仅从素瓷隐藏规则中删除 `:root[data-theme][data-solid] .gallery-backdrop,` | `test_gallery_themes_css_hygiene` | **KILLED**（`rc=1`） |
| M5 | `proxy.ts` 移除 `themes/\|` | `test_proxy_allows_gallery_theme_assets_without_weakening_auth` | **KILLED**（`rc=1`） |
| M6 | `proxy.ts` 扩大 `PUBLIC_PATHS` 加入 `"/themes"` | `test_proxy_allows_gallery_theme_assets_without_weakening_auth` | **KILLED**（`rc=1`） |
| M7 | `settings/page.tsx` 的 `headingClass` 重新插入 `font-medium` | `test_settings_gallery_theme_contract` | **KILLED**（`rc=1`） |
| M8 | **加固探针**：在素瓷隐藏规则**之后**追加 `:root[data-theme][data-solid] .gallery-backdrop { display: block; }` | `test_gallery_themes_css_hygiene` | **SURVIVED**（`rc=0`，见可优化项 #1） |
| M9 | **加固探针**：将 `proxy.ts` 中 `\|themes/\|` 改为无尾斜杠 `\|themes\|` | `test_proxy_allows_gallery_theme_assets_without_weakening_auth` | **KILLED**（`rc=1`） |
| M10 | **加固探针**：将 `proxy()` 函数体内 `if (!token && !isPublic)` 改为 `if (false && !token && !isPublic)` | `test_proxy_allows_gallery_theme_assets_without_weakening_auth` | **SURVIVED**（`rc=0`，见可优化项 #2） |
| M11 | **加固探针**：在 `settings/page.tsx` 注入 `style={{ fontWeight: 600 }}` | `test_settings_gallery_theme_contract` | **KILLED**（`rc=1`） |
| M12 | **加固探针**：在 `gallery-themes.css` 注入 `font-size: 14px;` | `test_gallery_themes_css_hygiene` | **KILLED**（`rc=1`） |

---

## 3. 10 张真实截图逐张审查表

截图目录：`/Users/yangjing/.gemini/antigravity/brain/288936bf-2d8c-468d-9bb9-94940a811069/theme-shots/`（全部以 `MediaResolution=high` 逐张审看）

| # | 文件名 | 场景与主题 | 克制与画境还原 | 零粗体与对比度 | 特殊项核查与观察 | 结论 |
| --- | --- | --- | --- | --- | --- | --- |
| 01 | `01-settings-gallery-day-1440.png` | 设置页昼 · 松烟·宋山 | 宣纸水墨远山克制淡雅，9 格缩略图排版匀称；右上极小红点指示选中态，无视觉噪音。 | 标题、小节、卡片名、按钮全常规字重，靠字号与灰阶分层，对比清晰。 | `appearance` 三段式显示 `昼 浅色` 与动态画境说明；双色标圆点清晰；`雨夜东京 · 画境` 单行放下略紧凑（可优化项 #3）。 | 通过 |
| 02 | `02-settings-gallery-night-1440.png` | 设置页夜 · 京都·苔庭 | 暗调雨后苔石竹影衬托半透暗玻璃面板，画境氛围还原准确。 | 全部常规字重；白墨文字与珊瑚红 `--seal` 选中圆点辨识度充足。 | 9 张预览自动切换为深色版（含天青·建盏内联暗色远山）；`夜 深色` 文案与说明同步正确。 | 通过 |
| 03 | `03-chat-song-mountain-dark-1440.png` | 聊天页夜 · 松烟·宋山 | 暗山峰壑分布在左右视野边缘，中间留出安静阅读通道，气质克制。 | 无粗体；米金 `--btn` 配深墨字对比极佳，正文与时间戳清晰可读。 | 阅读轻纱边缘羽化自然无硬缝；右侧折叠 `案头` 贴边条稳妥；卡片描边精致。 | 通过 |
| 04 | `04-chat-song-mountain-light-1440.png` | 聊天页昼 · 松烟·宋山 | 温润北宋留白水墨底，宣纸感自然，无过多元素抢戏。 | 无粗体；深茶褐色按钮配浅字清晰，正文与 `22:04` 清晰。 | 顶部滚动遮罩下首行文字半截截断与默认 `10` 一致，属既有 `--chat-message-mask` 行为，非本次回归。 | 通过 |
| 05 | `05-chat-kyoto-moss-dark-1440.png` | 聊天页夜 · 京都·苔庭 | 苔绿与竹影克制沉静，与深青玉按钮色阶融洽统一。 | 无粗体；高明度灰白正文落于柔和暗轻纱上，对比充裕无淹没。 | 卡片与底部输入框半透暗玻璃边界干净，无重影或脏边。 | 通过 |
| 06 | `06-chat-tokyo-rain-dark-1440.png` | 聊天页夜 · 雨夜东京 + 展开 `DeskDock` | 雨滴窗景散景叠暗玻璃 `DeskDock`（《山居记》）层次分明，氛围出众。 | 无粗体；天蓝按钮、`定稿` 红框与当前 `章回` 红线辨识清晰。 | 左侧聊天区收缩后阅读轻纱依然居中于 `data-chat-panel`，零挤压、零溢出。 | 通过 |
| 07 | `07-chat-song-mountain-solid-dark-1440.png` | 聊天页夜 · 松烟·宋山（素瓷态） | 壁纸与轻纱完全撤除，呈现 100% 不透明纯黑釉微织纹底。 | 无粗体；高对比纯底阅读，卡片与输入框完全不透明无模糊。 | 素瓷纯净度达标，证明 `:root[data-theme][data-solid]` 隐藏规则生效。 | 通过 |
| 08 | `08-login-mojave-dusk-dark-1440.png` | 登录页夜 · 落日·莫哈韦 | 未登录状态高清沙丘暮光壁纸完整呈现，构图开阔大气。 | 无粗体；陶土色 `进入` 按钮配深字对比鲜明，`Chloe` 字标清晰。 | 直接证实 `proxy.ts` 排除 `themes/` 生效。印章旁既有文案「天青建盏 静默同行」为历史静态标语（可优化项 #4）。 | 通过 |
| 09 | `09-mobile-bordeaux-light-390.png` | 手机端 390px 昼 · 红酒·午夜 | 浅色巴黎微水泥线脚温和克制，卡片留白与圆角舒展。 | 无粗体；酒红按钮配白字清晰，正文层级干净。 | 底部 5 Tab（对话 / 分身 / 创作 / 世界 / 设置）排布匀称无溢出；顶栏 `180 草莓` 双行折行属既有移动端布局，非本次回归。 | 通过 |
| 10 | `10-chat-default-day-1440.png` | 聊天页昼 · 默认天青·建盏（回归） | 完整保留原始汝窑天青水墨远山与宣纸肌理，无画廊壁纸干扰。 | 无粗体；墨色按钮与正文还原基线状态。 | 与既定默认基线一致，确认零回归。 | 通过 |

---

## 4. 必须修复项

**无。**（未发现阻塞合并的功能、安全、对比度、零粗体或视觉缺陷。）

---

## 5. 可优化项（不阻塞合并）

1. **测试加固 — 素瓷隐藏规则层叠顺序（`backend/tests/test_gallery_themes_frontend.py`）**：`_selector_has_display()` 只要找到任意一条匹配选择器含 `display: none` 即返回 `True`，因此若有人在文件末尾追加 `:root[data-theme][data-solid] .gallery-backdrop { display: block; }`（变异 `M8`）会逃逸。后续可改为取**最后一条**匹配规则的 `display` 值判断（同时考虑 `!important`）。
2. **测试加固 — `proxy()` 鉴权分支守卫（`backend/tests/test_gallery_themes_frontend.py`）**：`_check_proxy_gallery_theme_assets()` 严格锁住了 `PUBLIC_PATHS = ["/login"]` 与 `|textures|themes/|`（`M5`、`M6`、`M9` 均击杀），但未校验函数体内 `if (!token && !isPublic)` 鉴权判断（`M10` 逃逸）。后续如需要防误改，可补一条轻量静态守卫断言。
3. **窄屏文案留白（`frontend/app/settings/page.tsx`）**：`雨夜东京 · 画境` 在桌面 1440px 三列卡片内单行略紧凑，在 390px 手机两列（`max-sm:grid-cols-2`）下受 `truncate` 影响可能出现省略号。后续可考虑简化显示名或调整双色标圆点位置（当前完全符合规格 verbatim 标签要求，不阻塞）。
4. **登录页静态副标（`frontend/app/login/page.tsx`，不在本任务白名单）**：切换画廊主题后（如 `08` 落日·莫哈韦），登录页印章旁仍显示固定「天青建盏 静默同行」。后续可按需随主题动态展示或中性化。
5. **维护性提示**：`frontend/app/layout.tsx` 内联脚本 `THEME_COLORS` 与 `frontend/lib/themes.ts` 重复维护 8 组 `#RRGGBB`（目前已由 `test_layout_gallery_theme_integration` 锁定一致，风险受控）。另外若浏览器禁用 `localStorage` 且写入抛错，设置 iframe 的 `window.top` 同步会静默停留在默认态（与既有 `chloe-appearance` / `chloe-solid` 一致，属合理降级）。

---

## 6. 给执行者的二次修改指令

**无需返工。** 本次 `VERDICT: APPROVE`，可由主控向用户汇报并按既定流程拍板集成。
