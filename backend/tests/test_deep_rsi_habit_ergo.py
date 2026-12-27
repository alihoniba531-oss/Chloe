"""独立离线测试：Deep RSI v3 前端习惯流、人体工学与静态契约。

零依赖 git 历史、外网或仓库外文件。
Node/TS 运行用例在启动 node 前探测 frontend/node_modules/typescript 与 node，缺失时 skip。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
HABIT_FLOW = FRONTEND / "lib/habitFlow.ts"
ERGO = FRONTEND / "lib/ergo.ts"
PALETTE = FRONTEND / "components/CommandPalette.tsx"
DESK_FRAME = FRONTEND / "components/desk/DeskFrame.tsx"
PAGE = FRONTEND / "app/page.tsx"

BOM = b"\xef\xbb\xbf"
TS_ENTRY = FRONTEND / "node_modules/typescript/lib/typescript.js"

BOLD_PATTERNS = (
    ("font-medium", re.compile(r"\bfont-medium\b")),
    ("font-semibold", re.compile(r"\bfont-semibold\b")),
    ("font-bold", re.compile(r"\bfont-bold\b")),
    ("font-weight>=500", re.compile(r"font-weight\s*:\s*(?:[5-9]\d\d|bold|bolder)\b", re.I)),
    ("html-b-strong", re.compile(r"<\s*(?:b|strong)(?=\s|>|/)", re.I)),
)


def _require_node():
    if not TS_ENTRY.is_file():
        pytest.skip("frontend typescript dependency unavailable")
    if not shutil.which("node"):
        pytest.skip("node is unavailable")


def _run_ts(ts_path: Path, body: str) -> dict:
    _require_node()
    script = f"""
const fs = require("fs");
const vm = require("vm");
const ts = require({json.dumps(str(TS_ENTRY))});
const src = fs.readFileSync({json.dumps(str(ts_path))}, "utf8");
const out = ts.transpileModule(src, {{
  compilerOptions: {{
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
    esModuleInterop: true,
    strict: false,
  }},
}}).outputText;
const modExports = {{}};
const modObj = {{ exports: modExports }};
const ctx = vm.createContext({{
  module: modObj,
  exports: modExports,
  require,
  console,
  Date,
  Math,
  Map,
  Set,
  WeakMap,
  Object,
  Array,
  String,
  Number,
  Boolean,
  JSON,
  encodeURIComponent,
  decodeURIComponent,
}});
vm.runInContext(out, ctx, {{ filename: {json.dumps(str(ts_path))} }});
const mod = modObj.exports;
{body}
"""
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    return json.loads(proc.stdout)


def test_habit_flow_palette_pinyin_polyphonic_fuzzy_and_frecency():
    result = _run_ts(
        HABIT_FLOW,
        """
const items = [
  { key: "drawer-studio", label: "工作室", description: "短片项目", aliases: ["studio", "film"], allowed: true },
  { key: "drawer-novel", label: "书斋", description: "小说写作", aliases: ["novel", "book"], allowed: true },
  { key: "drawer-discuss", label: "讨论群", description: "群聊", aliases: ["discuss"], allowed: true },
  { key: "drawer-settings", label: "设置", description: "系统配置", aliases: ["settings"], allowed: true },
  { key: "hidden", label: "隐藏项", description: "无权限", allowed: false },
  { key: "poly", label: "音乐调节", description: "多音字测试", allowed: true },
];
const now = 1_700_000_000_000;
const freq = {
  "drawer-novel": { count: 10, lastUsedMs: now },
  "drawer-studio": { count: 2, lastUsedMs: now - 30 * 24 * 60 * 60 * 1000 },
};
const storeMap = new Map();
const mem = {
  getItem: (k) => storeMap.has(k) ? storeMap.get(k) : null,
  setItem: (k, v) => { storeMap.set(k, v); },
};
mod.recordPaletteUsage(mem, "alice", "drawer-studio", now);
mod.recordPaletteUsage(mem, "alice", "conversation-secret-123", now);
const loadedAlice = mod.loadPaletteFrecency(mem, "alice");
const loadedBob = mod.loadPaletteFrecency(mem, "bob");
process.stdout.write(JSON.stringify({
  pinyin: mod.rankPaletteItems(items, "gongzuoshi", {}, now).map(i => i.key),
  initials: mod.rankPaletteItems(items, "sz", {}, now).map(i => i.key),
  aliasFuzzy: mod.rankPaletteItems(items, "stuido", {}, now).map(i => i.key),
  chineseNoFuzzy: mod.rankPaletteItems(items, "工斋", {}, now).map(i => i.key),
  poly1: mod.rankPaletteItems(items, "yinyuetiaojie", {}, now).map(i => i.key),
  poly2: mod.rankPaletteItems(items, "yinyuediaojie", {}, now).map(i => i.key),
  emptyRanked: mod.rankPaletteItems(items, "", freq, now).map(i => i.key),
  hiddenExcluded: mod.rankPaletteItems(items, "隐藏", {}, now).length,
  loadedAlice,
  loadedBob,
}));
""",
    )
    assert result["pinyin"][0] == "drawer-studio"
    assert "drawer-novel" in result["initials"] or "drawer-settings" in result["initials"]
    assert result["aliasFuzzy"][0] == "drawer-studio"
    assert result["chineseNoFuzzy"] == []
    assert "poly" in result["poly1"]
    assert "poly" in result["poly2"]
    assert result["emptyRanked"][0] == "drawer-novel"
    assert result["hiddenExcluded"] == 0
    assert "drawer-studio" in result["loadedAlice"]
    assert "conversation-secret-123" not in result["loadedAlice"]
    assert result["loadedBob"] == {}


def test_habit_flow_hints_history_and_bubbles():
    result = _run_ts(
        HABIT_FLOW,
        """
const hintsPerm = mod.getNextStepHints({
  mode: "friend",
  crisis: false,
  permissions: { novel: true, novel_feedback: true, studio: false, song: true },
  lastTool: "novel_write",
  activeNovelTitle: "<b>星海</b>",
  activeStudioProject: "无权限项目",
});
const hintsCrisis = mod.getNextStepHints({
  mode: "friend", crisis: true, permissions: { novel: true }, lastTool: "novel_write",
});
const hintsMirror = mod.getNextStepHints({
  mode: "mirror", permissions: { novel: true }, lastTool: "novel_write",
});
const hintsDenied = mod.getNextStepHints({
  mode: "friend", permissions: null, lastTool: "novel_write", activeNovelTitle: "星海",
});

const frozenInit = Object.freeze({
  input: "草稿未发",
  history: Object.freeze(["第一条", " ", "[发了一张图片]", "第二条", "第二条", "第三条"]),
  cursor: -1,
  savedDraft: "",
  allowDraftRoundtrip: true,
  custom: "keep-me",
});
const s1 = mod.stepPromptHistory(frozenInit, "up");
const s2 = mod.stepPromptHistory(s1, "up");
const s3 = mod.stepPromptHistory(s2, "up");
const d1 = mod.stepPromptHistory(s3, "down");
const d2 = mod.stepPromptHistory(d1, "down");
const d3 = mod.stepPromptHistory(d2, "down");

const rawMsgs = [
  { id: "u1", role: "user", content: "hi" },
  { id: " r1 ", role: "assistant", content: "", isTyping: true, status: "typing", generationStatus: "思考中" },
  { id: "r1", role: "assistant", content: "旧", isStreaming: true },
  { id: "r1", role: "assistant", content: "新", isStreaming: true, status: "typing" },
  { id: "empty-mm", role: "assistant", content: [{ type: "text", text: "   " }], error: {} },
  { id: "   ", role: "assistant", content: "", blocks: [{ type: "text", text: "  " }] },
  { id: "keep-tool", role: "assistant", content: "", toolCalls: [{ name: "get_weather" }] },
  { id: "keep-err", role: "assistant", content: "", error: { message: "boom" } },
];
const reconciled = mod.reconcileReplyBubbles(rawMsgs, { type: "error", replyId: "r1", keepError: true });
process.stdout.write(JSON.stringify({
  hintsPerm, hintsCrisis, hintsMirror, hintsDenied,
  steps: [s1, s2, s3, d1, d2, d3].map(s => ({ input: s.input, cursor: s.cursor, custom: s.custom, allow: s.allowDraftRoundtrip })),
  reconciled,
  origStillTyping: rawMsgs[1].isTyping,
}));
""",
    )
    assert 1 <= len(result["hintsPerm"]) <= 3
    assert all("<b" not in json.dumps(h, ensure_ascii=False).lower() for h in result["hintsPerm"])
    assert all("无权限项目" not in h["label"] for h in result["hintsPerm"])
    assert result["hintsCrisis"] == []
    assert result["hintsMirror"] == []
    assert result["hintsDenied"] == []
    assert [s["input"] for s in result["steps"]] == ["第三条", "第二条", "第一条", "第二条", "第三条", "草稿未发"]
    assert all(s["custom"] == "keep-me" and s["allow"] is True for s in result["steps"])
    ids = [m["id"] for m in result["reconciled"]]
    assert ids == ["u1", "r1", "keep-tool", "keep-err"]
    r1 = next(m for m in result["reconciled"] if m["id"] == "r1")
    assert r1["content"] == "新"
    assert r1["isTyping"] is False and r1["isStreaming"] is False
    assert "status" not in r1 and "generationStatus" not in r1
    assert result["origStillTyping"] is True


def test_ergo_ime_and_composer_enter_three_states():
    result = _run_ts(
        ERGO,
        """
process.stdout.write(JSON.stringify({
  nativeComposing: mod.isImeEvent({ key: "Enter", nativeEvent: { isComposing: true } }, false),
  keyCodeStr229: mod.isImeEvent({ key: "Enter", keyCode: "229" }, false),
  nativeWhichStr229: mod.isImeEvent({ key: "Enter", nativeEvent: { which: "229" } }, false),
  plainEnter: mod.resolveComposerEnter({ key: "Enter" }, false),
  shiftEnter: mod.resolveComposerEnter({ key: "Enter", shiftKey: true }, false),
  nativeShift: mod.resolveComposerEnter({ key: "Enter", nativeEvent: { shiftKey: true } }, false),
  nativeRepeat: mod.resolveComposerEnter({ key: "Enter", nativeEvent: { repeat: true } }, false),
  imeBeatsShift: mod.resolveComposerEnter({ key: "Enter", shiftKey: true, nativeEvent: { isComposing: true } }, false),
  disabledCtx: mod.resolveComposerEnter({ key: "Enter" }, false, { disabled: true }),
  cantSubmitCtx: mod.resolveComposerEnter({ key: "Enter" }, false, { canSubmit: false }),
  shouldPlain: mod.shouldSubmitOnEnter({ key: "Enter" }, false),
  shouldDisabled: mod.shouldSubmitOnEnter({ key: "Enter" }, false, "chat", { disabled: true }),
}));
""",
    )
    assert result["nativeComposing"] is True
    assert result["keyCodeStr229"] is True
    assert result["nativeWhichStr229"] is True
    assert result["plainEnter"]["action"] == "submit"
    assert result["shiftEnter"]["action"] == "newline"
    assert result["nativeShift"]["action"] == "newline"
    assert result["nativeRepeat"]["action"] == "ignore"
    assert result["imeBeatsShift"]["action"] == "ignore"
    assert result["disabledCtx"]["action"] == "ignore"
    assert result["cantSubmitCtx"]["action"] == "ignore"
    assert result["shouldPlain"] is True
    assert result["shouldDisabled"] is False


def test_frontend_static_contracts_bom_zero_bold_and_ergonomics():
    raw_page = PAGE.read_bytes()
    assert raw_page.startswith(BOM), "page.tsx must retain UTF-8 BOM"
    page = raw_page.decode("utf-8-sig")
    palette = PALETTE.read_text(encoding="utf-8")
    frame = DESK_FRAME.read_text(encoding="utf-8")
    habit_flow = HABIT_FLOW.read_text(encoding="utf-8")

    # Zero bold across newly added and touched frontend files
    for label, text in (
        ("habitFlow.ts", habit_flow),
        ("CommandPalette.tsx", palette),
        ("DeskFrame.tsx", frame),
        ("page.tsx", page),
    ):
        for pat_name, pat in BOLD_PATTERNS:
            hits = pat.findall(text)
            assert not hits, f"{label} hit forbidden bold pattern {pat_name}: {hits}"

    # Mobile strawberry badge stays on one line
    assert "max-md:flex-col max-md:items-end max-md:gap-0 max-md:leading-none" not in page
    idx_sb = page.index("strawberryBalance === null")
    badge_region = page[max(0, idx_sb - 320): idx_sb + 260]
    assert "whitespace-nowrap" in badge_region and "shrink-0" in badge_region

    # DeskFrame drawer inner width aligned to 420px & nav chip overflow guard
    assert 'mode === "drawer"' in frame
    assert "w-[420px]" in frame
    assert "overflow-x-auto" in frame

    # CommandPalette wired to rankPaletteItems + recordPaletteUsage + open not toggle
    assert "rankPaletteItems(" in palette
    assert "recordPaletteUsage(" in palette
    palette_call = page[page.index("<CommandPalette"): page.index("<ChatMobileNav")]
    assert "toggleDrawer(" not in palette_call
    assert "setDrawer(name)" in palette_call

    # openNovelAt & openStudioAt close deskOpen under 1200px
    open_novel = page[page.index("const openNovelAt"): page.index("const openStudioAt")]
    open_studio = page[page.index("const openStudioAt"): page.index("const studioOpen")]
    assert "setDeskOpen(false)" in open_novel and "1200px" in open_novel
    assert "setDeskOpen(false)" in open_studio and "1200px" in open_studio


def test_reconcile_reply_bubbles_preserves_chloe_message_card_and_image_payloads():
    result = _run_ts(
        HABIT_FLOW,
        """
const msgs = [
  { id: "u1", role: "user", content: "帮我规划北京三日游" },
  { id: "travel", role: "assistant", content: "", isTyping: true, generationStatus: "规划中", cardData: { subtype: "travel_plan", source: "行程", points: ["Day 1 故宫"] } },
  { id: "genimg", role: "assistant", content: "", isTyping: true, generatedImage: { width: 1024, height: 1024, model: "seedream" } },
  { id: "retryimg", role: "assistant", content: "", isTyping: true, imageGenerationRetry: { prompt: "sunset lake" } },
  { id: "empty-cards", role: "assistant", content: "", isTyping: true, cardData: {}, generatedImage: {}, imageGenerationRetry: {} },
];
const afterFinalize = mod.reconcileReplyBubbles(msgs, { type: "finalize", replyId: "travel", keepError: true });
const afterAbort = mod.reconcileReplyBubbles(msgs, { type: "abort", replyId: "travel" });
process.stdout.write(JSON.stringify({
  finalizeIds: afterFinalize.map(m => m.id),
  abortIds: afterAbort.map(m => m.id),
  travelFinal: afterFinalize.find(m => m.id === "travel"),
  travelAbort: afterAbort.find(m => m.id === "travel"),
  origStillTyping: msgs[1].isTyping,
}));
""",
    )
    expected = ["u1", "travel", "genimg", "retryimg"]
    assert result["finalizeIds"] == expected
    assert result["abortIds"] == expected
    assert result["travelFinal"]["isTyping"] is False
    assert "generationStatus" not in result["travelFinal"]
    assert result["travelAbort"]["isTyping"] is False
    assert "generationStatus" not in result["travelAbort"]
    assert result["origStillTyping"] is True
