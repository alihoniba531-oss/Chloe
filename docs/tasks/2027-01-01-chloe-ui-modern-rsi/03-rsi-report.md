# Chloe UI 审美与现代 Web 深度进化报告（ZL-RSI + Swarm）

日期：2027-01-01（美东 EST / 北京 CST）
基线提交：`704c62a2e9ffd8ee1af8639800867926baad2af6`
分支：`feat/chloe-ui-modern-rsi`
晋升冠军：`v001`（来源：`candidates/r2-synth`，冻结沙箱 `~/work/chloe-ui-modern-rsi/`）
关联规范：[DESIGN.md](../../../DESIGN.md) | [01-baseline.md](./01-baseline.md) | [02-spec.md](./02-spec.md) | [05-stitch-showcase.md](./05-stitch-showcase.md)

## 1. 目标与核心方法

本次进化结合 `/gemini-frontend-design`（器物审美去噪、宋韵克制与产品九大工作台融合）与 `/modern-web-guidance`（原生顶层模态、离散过渡、延迟渲染、现代 JS 原语与跨内核渐进回退），在云端工作站 `google-tokyo-cloud` 上以钟吕 RSI 严格隔离闭环推进：

- 主思考 / 架构 / 独立反审 / 冷启动终审模型：`gemini-4-carbon-high`
- 审美变异 / 现代 Web 变异 / 真机验证与变异测试模型：`gemini-4-neon-xhigh`
- 隔离冻结门禁：4 项冻结脚本与策略（`eval/frozen_manifest.sha256` 校验，对抗正控 `diff_controls.py` `15/15` 全捕获）。
- 5 项后端零触碰红线（与 `89806e5` 字节级零差异）：`backend/utils/safe_http.py`、`backend/tools/amap_mcp.py`、`backend/services/tool_whispers.py`、`backend/tests/test_claude_agent_runtime.py`、`backend/tests/test_claude_agent_r1_runtime.py`。

## 2. 迭代轨迹（v000 -> r1-synth -> r2-synth / v001）

| 阶段 | 门禁结果 | 净增益 | 审美评分 | 现代 Web 评分 | 缺陷分级 | 决议 |
| --- | --- | --- | --- | --- | --- | --- |
| v000 基线 | PASS | 0 | - | - | - | 锁定基线（436 契约全绿） |
| r1-synth（Round 1） | PASS（122.87s） | +45 | 86/100 | 78/100 | P0: 0, P1: 1, P2: 5 | REJECT，不晋升 |
| r2-synth（Round 2） | PASS（121.23s） | +45 | 94/100 | 95/100 | P0: 0, P1: 0, P2: 3 | APPROVE，晋升为 v001 |

### Round 1 拦截实录（冷启动 uim-skeptic-r1）

Round 1 虽通过全部 10 项机械门禁，但独立反审官在真实 Playwright Chromium 中复现了关键 P1 回归：

- P1-1（原生 `<dialog>` 异步 `close` 事件竞态）：`CommandPalette.tsx` 与 `ConfirmDialog.tsx` 的 `onClose` 未校验 `dialogRef.current?.open`，且 `ConfirmDialog.tsx` 缺少已开启队列项追踪；在 React StrictMode（`next dev` 默认开启）的 `showModal -> close -> showModal` 同步周期或连续队列 `confirm() -> notice()` 微任务衔接下，上一个弹窗迟到的异步 `close` 宏任务会静默关闭正处于打开态的新弹窗并返回 `false`。

### Round 2 修复与晋升（冷启动 uim-skeptic-r2）

Round 2 在 6 个文件上做外科手术式修复（24 个白名单文件零重叠、零越界），并同步消除 5 项高价值审美瑕疵：

1. `CommandPalette.tsx`：`handleDialogClose` 首行守卫 `dialogRef.current?.open || unmountingRef.current || closedRef.current`；补齐 `onCancel` 输入法组字守卫（`isImeEvent`）；为激活项增加左侧 2px 墨色竖线指示。
2. `ConfirmDialog.tsx`：新增 `openedItemRef` 追踪实际 `showModal()` 的队列项，将 `onClose` 收紧为 `!dialogRef.current?.open && activeRef.current && openedItemRef.current === activeRef.current`，彻底封死全部三条异步竞态路径（经 React 19 StrictMode Chromium 对抗脚本实证：对照组 `r1-synth` 100% 复现失败，候选 `r2-synth` 100% 通过）。
3. `ClipComposer.tsx`：原生 `switch` 复选框改为 `h-5 min-w-5 w-auto`，消除 Safari 横向胶囊挤压。
4. `plaza/page.tsx`：`PostCard` 底部文字托裱区改用不透明实底 `bg-[color:var(--hi)]` + 细刻线，根除背后星盘黑点穿刺浅灰文字，并对齐同行卡片底缘。
5. `settings/page.tsx`：收敛顶部「当前身份」芯片为温润釉点细线轻风格，并将退出会话按钮高度收齐至 36px，拉齐整页轻重秩序。
6. `login/page.tsx`：移除左上朱印旁重复的小双环，化为右侧竖排题跋「气韵生动 · 器为神用」下方 20px 淡墨双环落款。

## 3. 核心指标前后对照（v000 -> v001）

| 指标 | v000 基线 | v001 冠军 | 变化 |
| --- | --- | --- | --- |
| legacy-scan 真实旧写法命中 | 11 | 0 | -11（清零） |
| transition-all 命中 | 1 | 0 | -1（清零） |
| 原生 `<dialog>` 总数（含 scrim-dialog） | 15 | 16 | +1（CommandPalette 顶层化） |
| top-layer dialog 动效指标 | 0 | 4 | +4 |
| perf_modern_css 指标 | 0 | 21 | +21 |
| plaza 图面叠层杂讯计数 | 3 | 1（尾部分词误报，图面实测 0） | -2 |
| nested_card_cages 计数 | 6 | 1（正当表单输入框边框） | -5 |
| 全站加粗命中（font-weight >= 500 / MD 加粗） | 0 | 0 | 严守 |
| eslint errors / warnings（179 文件） | 0 / 0 | 0 / 0 | 严守 |
| Node 单元测试 | 13/13 | 13/13 | 严守 |
| 冻结门禁契约 pytest | 436 passed | 436 passed | 严守 |
| Stage 2 净增益总分 | 0 | +45 | 单调递增 |
| `::backdrop` 规则数（globals.css） | 2 | 2 | 严守契约 |
| 抑制注释总数 | 6 | 6 | 零新增 |
| `frontend/app/page.tsx` UTF-8 BOM | EF BB BF | EF BB BF | 严守 |

注：`eval_runner.py` 中残余的 `plaza_image_overlay_clutter: 1` 系 `PostCard` 底栏类名微调导致字符串分段把下方说明行计入所致，真机截图与 DOM 核验画幅内部叠层为 0；`nested_card_cages: 1` 唯一命中为 `ExternalToolsSection.tsx` 表单输入框自身的 `rounded-[8px] border`，属正当控件边框，不做刷分式扭曲。

## 4. 24 文件变更清单

设计域（7 文件）：
- `frontend/app/login/page.tsx`
- `frontend/app/plaza/page.tsx`
- `frontend/app/settings/page.tsx`
- `frontend/components/ChatBubble.tsx`
- `frontend/components/EvolutionMemorySection.tsx`
- `frontend/components/ExternalActionCard.tsx`
- `frontend/components/ExternalToolsSection.tsx`

现代 Web 域（17 文件）：
- `frontend/app/globals.css`
- `frontend/app/history/page.tsx`
- `frontend/app/page.tsx`
- `frontend/components/ChatScrollArea.tsx`
- `frontend/components/CommandPalette.tsx`
- `frontend/components/ComposerImageMenu.tsx`
- `frontend/components/ConfirmDialog.tsx`
- `frontend/components/desk/DeskChaptersView.tsx`
- `frontend/components/desk/DeskFrame.tsx`
- `frontend/components/novel/ChapterList.tsx`
- `frontend/components/studio/AssemblyStage.tsx`
- `frontend/components/studio/ClipComposer.tsx`
- `frontend/components/studio/SourceChoices.tsx`
- `frontend/components/studio/StoryboardShotCard.tsx`
- `frontend/components/studio/StoryboardStage.tsx`
- `frontend/lib/evolutionMemory.ts`
- `frontend/lib/localReferenceImages.ts`

Stage 3 配套测试与契约更新：
- 更新 `backend/tests/test_ui_closeout_dialog_scrim.py`：`expected_count=15` -> `expected_count=16`
- 新增 `backend/tests/test_chloe_ui_modern_rsi.py`：零粗体、零 `transition-all`、原生弹窗竞态守卫、顶层离散动画、BOM、`field-sizing`、`Object.groupBy`、`switch`、广场实底托裱、`TextDecoder`、`content-visibility` 与 `DESIGN.md` 完整性契约（含正向对抗自检）。

## 5. 真机验证与诚实记录的后续微调项（P2 / 范围外）

真机 9 视图 Playwright 截图对比（基线 `ui-rsi-v000` -> 终版 `ui-modern-final`）全部通过（9/9 PASS，0 `pageErr`，0 `http5xx`，0 粗体，0 横向溢出，`paletteTag=DIALOG`，Escape 与背板点击 `(12,12)` 均精确归还焦点至聊天输入框）。

为保持与双绿灯晋升快照 `v001` 完全一致、避免低收益改动引入回归，以下微瑕诚实留档供后续按需打磨：

1. P2-1（`frontend/components/CommandPalette.tsx`）：列表项超过 `max-h-[52vh]`（例如累积超过 15 项）时，键盘 `ArrowDown` / `ArrowUp` 切换 `activeIndex` 尚未联动 `scrollIntoView({ block: "nearest" })`。
2. P2-2（`frontend/components/CommandPalette.tsx`）：选中项在 `rounded-[8px]` 按钮上直接使用 `border-l-2`，左侧 2px 墨线两端随圆角轻微内弯，后续可改用内嵌伪元素竖条实现平直书签线。
3. P2-3（`frontend/app/plaza/page.tsx`）：热点话题展开层与发布照片弹窗仍保留既有 `<div>` 弹层结构，未在本轮迁入原生 `<dialog>`。
4. 范围外观察（`frontend/components/LocalWatchSection.tsx`）：设置页本机监控命令行 `~/.chloe/watcher.token` 在窄容器内存在单词中段断行，且区块内沿用传统描边「刷新」按钮；该文件不在本轮 24 文件白名单内，留待后续单步收敛。
