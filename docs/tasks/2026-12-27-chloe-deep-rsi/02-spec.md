# Chloe Deep RSI v3 集成规范（02-spec）

日期：`2026-12-27`  
基线：`origin/main @ 7d77016`  
目标分支：`feat/chloe-deep-rsi-v3`  
上游冠军：`champion/v002`（附 #171 独立红队核验无回归的 4 项 `r3-synth` 防御加固补丁）

## 1. 产品目标

1. **Track A（前端人体工学与习惯流）**
   - `CommandPalette` 升级为离线汉字拼音（含多音字 DP）/首字母/别名/受控 ASCII 模糊（OSA，不对中文模糊）/7 天半衰期 Frecency 排序与情境下一步建议（最多 3 条，默认拒绝权限、危机/镜子/禁用工具静默）。
   - 修复从 `CommandPalette` 选中已打开抽屉时误 toggle 关闭的问题，改为幂等打开目标抽屉。
   - 多步 `ArrowUp`/`ArrowDown` 提示词历史召回 + 草稿保存往返（`stepPromptHistory` 完整保留 `...state`）。
   - 统一 IME 保护（顶层与 `nativeEvent` 的 `isComposing`、`Number(keyCode)===229`、`Number(which)===229`）与 `repeat`/`shiftKey`/`disabled`/`canSubmit:false` 门控，默认普通 Enter 保持提交语义。
   - 首字前中止、异常与流结束时通过 `reconcileReplyBubbles` 清理空壳/流式标记与同非空 `id` 重复助手气泡（兼容蛇形/驼峰卡片、多模态空数组、`error:{}`）。
   - 移动端顶栏草莓徽章加 `whitespace-nowrap shrink-0`，避免 `180 草莓` 拆行。
   - `< 1200px` 下 `openNovelAt` / `openStudioAt` 与案头 `deskOpen` 互斥收起。
   - `DeskFrame` 抽屉内面板宽对齐 `420px`（与 `desk.ts` `deskPanelWidth(768..1199)` 一致；因冻结测试 `test_desk_views_frontend.py:731` 锁定外层 `w-[476px]` 字面量，外层保留 `w-[476px] flex justify-end pointer-events-none`，内面板与竖向 tab 设为 `pointer-events-auto` 并以 `w-[420px]` 实际渲染，点击左侧留白仍直达 scrim 关闭）。
   - `1280px` 紧凑宽度下案头顶部工作区导航 chip 单行不孤行、不截断（紧凑内边距 + 横向轻滚动兜底）。
   - 按需在输入区上方极克制展示情境下一步轻提示（零加粗，仅在非危机/非加载且存在近期工具动作时出现）。

2. **Track B（后端轻记忆、指代消解与红线加固）**
   - 新增 `backend/services/habit_memory.py`（零 DB 迁移）：复用 `services.text_sanitizer` 与 `safety.assess_crisis` / `utils.traditional_chinese.normalize_traditional`；前置单趟剥离 Hangul/Braille 填充符与变体选择符；无上限线性 `_BOLD_RE` 在截断前清洗；防 `repl=""`/`" "` 多层嵌套穿透；严格 `owner`/`user_id` 隔离提取非瞬时、非敏感、非否定城市习惯；`build_habit_guidance` `<= 240` 字且排除 `city`、危机/镜子/`forbid_tools` 静默、英文禁词非字母数字边界、零加粗、零 AI 套话；提供隐式/繁体/插空/英文危机兜底（含 `非遗书画` 等无害词前置掩蔽）及通用天气城市严格校验。
   - 新增 `backend/services/context_resolver.py`：提供 `resolve_coreference`（短城市切换、重叠修复、`「...」` 引号引导词、对比/量词/项目歧义反问、不可信标签剥离与 `owner` 隔离）与 `prioritize_workspace_pulse`（5 工作区焦点加权与严格 `max_chars` 预算）。
   - 最小安全接线：
     - `backend/services/unified_intent.py`：带题材修饰的新建小说识别（严格保留 `requires_confirmation_card=True` 与否定排除）、天气 `city` 通用严格校验（绝不从习惯/历史猜城、不误伤冷门合法城市）、隐式危机兜底。
     - `backend/services/domestic_agent.py`：**将 `tool_whispers.whisper_for_tool` 移至 `if name not in client_names:` 校验之后**；非危机/非镜子/非 `forbid_tools` 回合在 `_agent_messages` 中容错追加精炼 `habit_guidance`。
     - `backend/services/claude_agent.py`：**仅在 `CHLOE_CLAUDE_UNIFIED_TOOLS == "1"` 且非危机/非镜子/`forbid` 时**在 `_agent_messages` 中追加 `habit_guidance`（默认关闭时逐字节保持原行为）。

## 2. 变更白名单

### 新增文件
- `frontend/lib/habitFlow.ts`
- `backend/services/habit_memory.py`
- `backend/services/context_resolver.py`
- `backend/tests/test_deep_rsi_intelligence.py`
- `backend/tests/test_deep_rsi_habit_ergo.py`
- `docs/tasks/2026-12-27-chloe-deep-rsi/02-spec.md`
- `docs/tasks/2026-12-27-chloe-deep-rsi/03-rsi-report.md`
- `docs/tasks/2026-12-27-chloe-deep-rsi/04-review.md`（独立复核后落盘）

### 修改文件
- `frontend/lib/ergo.ts`
- `frontend/components/CommandPalette.tsx`
- `frontend/components/desk/DeskFrame.tsx`
- `frontend/app/page.tsx`（保留文件头 UTF-8 BOM `\xef\xbb\xbf`）
- `backend/services/unified_intent.py`
- `backend/services/domestic_agent.py`
- `backend/services/claude_agent.py`

## 3. 绝对红线与冻结文件（零改动）

- 冻结：`backend/services/agent_intent_policy.py`
- 冻结：`backend/services/tool_whispers.py`（含 `SLOW_TOOL_WHISPERS` 20 键常量）
- 冻结：**所有既有 `backend/tests/*.py`**
- 冻结：数据库 schema/迁移、第三方依赖及 lockfile
- 禁止：全前端任何加粗样式（`font-medium`/`font-semibold`/`font-bold`/`font-weight>=500`/`<b>`/`<strong>`）
- 禁止：移除 `frontend/app/page.tsx` 开头 UTF-8 BOM `\xef\xbb\xbf`
- 禁止：在 `<Glaze>` / `data-chat-panel` 加 `container-type` / `@container`；在 `data-chat-panel` 内插自闭合 `<div />`
- 禁止：破坏 5 个保活 iframe 契约或劫持 `Cmd/Ctrl+N/W/T/R`
- 禁止：从习惯记忆或历史猜填天气城市；违背 default-deny 或确认卡 fail-closed
- 禁止：复制第二套非受信文本清洗核或将任何 holdout 原文写入仓库/测试/文档

## 4. 验收命令

1. `git status --porcelain`（确认零改冻结文件与 `main` 未动）
2. `head -c 3 frontend/app/page.tsx | xxd`（必为 `efbb bf`）
3. 全 `frontend/`（排除 `node_modules`/`.next`）零加粗扫描：`hits=0`
4. `cd backend && .venv/bin/python -m compileall -q .`
5. `cd backend && .venv/bin/python -m pytest -n auto --dist worksteal -q`
6. 隔离副本 `/tmp/chloe-deep-rsi-isolated`（排除 `.git` 与 `frontend/node_modules`）单跑 `tests/test_deep_rsi_intelligence.py tests/test_deep_rsi_habit_ergo.py` 全绿
7. `cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38 && npm run build`
