"""Phase 2 人体工学综合离线测试。

纯离线：只读仓库内文件，不读 git 历史、不访问网络/socket。
Node/TS 用例在启动 node 前探测 frontend/node_modules/typescript 与 node，
缺失时 skip；附缺依赖跳过自检证明不会启动 node。
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
ERGOS = FRONTEND / "lib/ergo.ts"
DESK = FRONTEND / "lib/desk.ts"
GLOBALS = FRONTEND / "app/globals.css"
PAGE = FRONTEND / "app/page.tsx"
LOGIN = FRONTEND / "app/login/page.tsx"
MATCH = FRONTEND / "app/match/page.tsx"
VOICE_BUTTON = FRONTEND / "components/VoiceButton.tsx"
DESK_FRAME = FRONTEND / "components/desk/DeskFrame.tsx"
MOBILE_NAV = FRONTEND / "components/ChatMobileNav.tsx"
SIDEBAR = FRONTEND / "components/Sidebar.tsx"
LOCAL_WATCH = FRONTEND / "components/LocalWatchSection.tsx"
BALANCE_HOOK = FRONTEND / "lib/useStrawberryBalance.ts"
HOT_HOOK = FRONTEND / "lib/useHotTopics.ts"
BACKEND = ROOT / "backend"
DOMESTIC_AGENT = BACKEND / "services/domestic_agent.py"
CLAUDE_AGENT = BACKEND / "services/claude_agent.py"
TOOL_WHISPERS = BACKEND / "services/tool_whispers.py"

BOM = b"\xef\xbb\xbf"

DEPENDENCIES = {
    "typescript": "typescript/lib/typescript.js",
}

READOUT_FILES = (
    FRONTEND / "app/history/page.tsx",
    FRONTEND / "components/AgentExchangeWorkspace.tsx",
    FRONTEND / "components/AgentMemoryPanel.tsx",
    FRONTEND / "components/MyAgentWorkspace.tsx",
    FRONTEND / "components/studio/CastingItems.tsx",
    FRONTEND / "components/studio/CastingQuoteDialog.tsx",
    FRONTEND / "components/studio/SetupCard.tsx",
)

POLLING_FILES = (
    MATCH,
    LOCAL_WATCH,
    BALANCE_HOOK,
    HOT_HOOK,
    SIDEBAR,
    PAGE,
)

EXPECTED_TOOL_NAMES = (
    "web_search",
    "fetch_card",
    "draft_novel",
    "draft_novel_feedback",
    "list_novels",
    "read_novel",
    "list_studio_projects",
    "draft_discuss_task",
    "draft_discuss_note",
    "list_discuss_groups",
    "get_weather",
    "get_hot_topics",
    "plan_travel",
    "plan_route",
    "novel_draft",
    "novel_write",
    "studio_breakdown",
    "studio_cast",
    "memory_recall",
    "weather",
)


def require_node_dependencies():
    missing = [
        name
        for name, entry in DEPENDENCIES.items()
        if not (ROOT / "frontend/node_modules" / entry).is_file()
    ]
    if missing:
        pytest.skip("frontend dependencies unavailable: " + ", ".join(missing))
    if not shutil.which("node"):
        pytest.skip("node is unavailable")


@pytest.mark.parametrize("missing", [*DEPENDENCIES, "node"])
def test_node_tests_skip_before_node_when_any_dependency_is_missing(
    monkeypatch, tmp_path, missing
):
    for name, entry in DEPENDENCIES.items():
        path = tmp_path / "frontend/node_modules" / entry
        path.parent.mkdir(parents=True, exist_ok=True)
        if name != missing:
            path.write_text("", encoding="utf-8")
    monkeypatch.setitem(globals(), "ROOT", tmp_path)
    if missing == "node":
        monkeypatch.setattr(shutil, "which", lambda command: None)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: pytest.fail("Node must not start without dependencies"),
    )
    expected = (
        "node is unavailable"
        if missing == "node"
        else "frontend dependencies unavailable: " + missing
    )
    with pytest.raises(pytest.skip.Exception, match=re.escape(expected)):
        require_node_dependencies()
    with pytest.raises(pytest.skip.Exception, match=re.escape(expected)):
        run_ts(DESK, "process.stdout.write('{}')")


NODE_LOADER = """
const fs = require('fs');
const ts = require('typescript');
const source = fs.readFileSync(process.argv[1], 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText;
const moduleObject = { exports: {} };
function localRequire(name) { throw new Error('unexpected runtime import: ' + name); }
new Function('exports', 'require', 'module', compiled)(moduleObject.exports, localRequire, moduleObject);
const mod = moduleObject.exports;
"""


def run_ts(module_path, script, payload=None):
    require_node_dependencies()
    assert module_path.is_file(), f"missing TS module: {module_path}"
    source = (
        NODE_LOADER
        + "\nconst payload = "
        + json.dumps(payload if payload is not None else {}, ensure_ascii=False)
        + ";\n"
        + script
    )
    result = subprocess.run(
        ["node", "-e", source, str(module_path)],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        pytest.fail("node runner failed:\n" + result.stderr)
    return json.loads(result.stdout)


def read_source(path, *, strip_bom=False):
    assert path.is_file(), f"missing source file: {path}"
    encoding = "utf-8-sig" if strip_bom else "utf-8"
    return path.read_text(encoding=encoding)


def balanced_block(source, marker, start=0):
    begin = source.index(marker, start)
    opening = source.index("{", begin)
    depth = 0
    for index in range(opening, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[begin : index + 1]
    raise AssertionError(f"Unclosed block after {marker!r}")


def jsx_attribute_expressions(source, attribute):
    results = []
    pattern = re.compile(re.escape(attribute) + r"\s*=\s*\{")
    for match in pattern.finditer(source):
        start = match.end() - 1
        depth = 0
        quote = None
        index = start
        while index < len(source):
            char = source[index]
            if quote:
                if char == "\\":
                    index += 2
                    continue
                if char == quote:
                    quote = None
            elif char in "\"'`":
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    results.append(source[start : index + 1])
                    break
            index += 1
        else:
            raise AssertionError(f"Unclosed JSX attribute {attribute}")
    return results


# ───────────────────────── 1. 全站零加粗 + readout + BOM ─────────────────────────

BOLD_CLASS = re.compile(r"\bfont-(?:medium|semibold|bold|extrabold|black)\b")
ARBITRARY_WEIGHT = re.compile(r"\bfont-\[\d+\]")
FONT_WEIGHT_JS = re.compile(r"\bfontWeight\s*[:=]\s*([^,;}\n]+)")
FONT_WEIGHT_CSS = re.compile(r"\bfont-weight\s*:\s*([^;}\n]+)", re.I)
BOLD_TAG = re.compile(r"</?(?:b|strong)(?=\s|/?>)")


def _is_heavy_weight(raw_value):
    value = raw_value.strip().strip("\"'`")
    if value.lower() in {"bold", "bolder"}:
        return True
    number = re.match(r"^(\d+)", value)
    return bool(number) and int(number.group(1)) >= 500


def scan_bold(source):
    hits = []
    for match in BOLD_CLASS.finditer(source):
        hits.append(f"bold class {match.group(0)!r}")
    for match in ARBITRARY_WEIGHT.finditer(source):
        hits.append(f"arbitrary numeric font weight {match.group(0)!r}")
    for match in FONT_WEIGHT_JS.finditer(source):
        if _is_heavy_weight(match.group(1)):
            hits.append(f"heavy fontWeight {match.group(0).strip()!r}")
    for match in FONT_WEIGHT_CSS.finditer(source):
        if _is_heavy_weight(match.group(1)):
            hits.append(f"heavy font-weight {match.group(0).strip()!r}")
    for match in BOLD_TAG.finditer(source):
        hits.append(f"bold tag {match.group(0)!r}")
    return hits


def check_zero_bold(source, label):
    hits = scan_bold(source)
    assert not hits, f"{label} contains forbidden bold styling: {hits}"


def test_all_frontend_sources_have_zero_bold_styling():
    files = []
    for path in FRONTEND.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix not in {".tsx", ".ts", ".css"}:
            continue
        if any(part in {"node_modules", ".next"} for part in path.parts):
            continue
        files.append(path)
    assert len(files) > 50, f"expected a full frontend scan, found {len(files)} files"
    for path in sorted(files):
        check_zero_bold(read_source(path), path.relative_to(ROOT).as_posix())

    css = read_source(GLOBALS)
    assert "b, strong { font-weight: 400; }" in css
    assert ".readout b { font-weight:400; color:var(--ink); }" in css
    assert scan_bold(css) == []


def test_zero_bold_scanner_selfcheck_rejects_mutations():
    page = read_source(PAGE, strip_bom=True)
    check_zero_bold(page, "page.tsx")
    bad_copies = [
        page + '\n<span className="font-medium">bad</span>\n',
        page + "\n<b>bad</b>\n",
        page + "\n<strong>bad</strong>\n",
        page + "\n<div style={{ fontWeight: 600 }} />\n",
        page + "\n<div style={{ fontWeight: 'bold' }} />\n",
    ]
    for bad in bad_copies:
        with pytest.raises(AssertionError):
            check_zero_bold(bad, "bad-copy")

    css = read_source(GLOBALS)
    bad_css = css.replace("b, strong { font-weight: 400; }", "b, strong { font-weight: 600; }", 1)
    assert bad_css != css
    with pytest.raises(AssertionError):
        check_zero_bold(bad_css, "bad-css")
    for bad_rule in (
        ".x { font-weight: 600; }",
        ".x { font-weight: bold; }",
        ".x { font-weight: 500; }",
    ):
        with pytest.raises(AssertionError):
            check_zero_bold(bad_rule, "bad-css-rule")


READOUT_INK = re.compile(r"readout[^>]*>.{0,240}?text-\[color:var\(--ink\)\]", re.S)
NAKED_READOUT_SPAN = re.compile(
    r'<span className="readout[^"]*">\s*<span'
    r"(?![^>]*(?:text-\[color:var\(--ink\)\]|sr-only))[^>]*>"
)


def test_readout_spans_keep_ink_contrast_in_migrated_files():
    for path in READOUT_FILES:
        source = read_source(path)
        label = path.relative_to(ROOT).as_posix()
        assert READOUT_INK.search(source), f"{label} lost --ink span inside .readout"
        assert not NAKED_READOUT_SPAN.search(source), (
            f"{label} replaced .readout b with a naked span that fades to --ink2"
        )


def test_page_keeps_utf8_bom():
    raw = PAGE.read_bytes()
    assert bytes(raw[:3]) == BOM, "page.tsx must start with UTF-8 BOM EF BB BF"
    raw[3:].decode("utf-8")


# ───────────────────────── 2. Node/TS 直跑 ergo.ts / desk.ts ─────────────────────────


def test_ergo_draft_store_isolated_truncates_and_tolerates_storage_errors():
    result = run_ts(
        ERGOS,
        """
function makeStorage() {
  const map = new Map();
  const calls = [];
  return {
    map,
    calls,
    api: {
      getItem(key) { calls.push(["get", key]); return map.has(key) ? map.get(key) : null; },
      setItem(key, value) { calls.push(["set", key, value]); map.set(key, value); },
      removeItem(key) { calls.push(["remove", key]); map.delete(key); },
    },
  };
}

const storage = makeStorage();
const save1 = mod.saveDraft(storage.api, "alice", "conv1", "hello");
const load1 = mod.loadDraft(storage.api, "alice", "conv1");
const crossUser = mod.loadDraft(storage.api, "bob", "conv1");
const crossConv = mod.loadDraft(storage.api, "alice", "conv2");

const emptySaved = mod.saveDraft(storage.api, "alice", "conv1", "");
const afterEmpty = mod.loadDraft(storage.api, "alice", "conv1");
const whitespaceSaved = mod.saveDraft(storage.api, "alice", "conv1", "   \\n\\t ");
const afterWhitespace = mod.loadDraft(storage.api, "alice", "conv1");

const longText = "x".repeat(6005);
const longSaved = mod.saveDraft(storage.api, "alice", "long", longText);
const loadedLong = mod.loadDraft(storage.api, "alice", "long");

const cleared = mod.saveDraft(storage.api, "alice", "conv3", "draft");
mod.clearDraft(storage.api, "alice", "conv3");
const afterClear = mod.loadDraft(storage.api, "alice", "conv3");

const throwing = {
  getItem() { throw new Error("blocked"); },
  setItem() { throw new Error("quota"); },
  removeItem() { throw new Error("blocked"); },
};
const throwSave = mod.saveDraft(throwing, "alice", "conv1", "text");
const throwLoad = mod.loadDraft(throwing, "alice", "conv1");
let throwClear = "ok";
try { mod.clearDraft(throwing, "alice", "conv1"); } catch (error) { throwClear = String(error); }

const emptyStorage = makeStorage();
const emptyKeySave = mod.saveDraft(emptyStorage.api, "", "conv1", "text");
const emptyConvSave = mod.saveDraft(emptyStorage.api, "alice", "", "text");
const emptyKeyLoad = mod.loadDraft(emptyStorage.api, "", "conv1");
const emptyKeyClear = (() => { try { mod.clearDraft(emptyStorage.api, "alice", ""); return "ok"; } catch (error) { return String(error); } })();

process.stdout.write(JSON.stringify({
  maxChars: mod.DRAFT_MAX_CHARS,
  keys: {
    normal: mod.draftKey("alice", "conv1"),
    spaced: mod.draftKey("alice", "conv 1"),
    special: mod.draftKey("a:b", "c/d"),
    userChanged: mod.draftKey("bob", "conv1"),
    convChanged: mod.draftKey("alice", "conv2"),
    emptyUser: mod.draftKey("", "conv1"),
    emptyConv: mod.draftKey("alice", ""),
  },
  save1, load1, crossUser, crossConv,
  emptySaved, afterEmpty, whitespaceSaved, afterWhitespace,
  longSaved, longLen: loadedLong.length, longExact: loadedLong === "x".repeat(6000),
  cleared, afterClear,
  throwSave, throwLoad, throwClear,
  nullSave: mod.saveDraft(null, "alice", "conv1", "text"),
  undefinedSave: mod.saveDraft(undefined, "alice", "conv1", "text"),
  nullLoad: mod.loadDraft(null, "alice", "conv1"),
  undefinedLoad: mod.loadDraft(undefined, "alice", "conv1"),
  nullClear: (() => { try { mod.clearDraft(null, "alice", "conv1"); return "ok"; } catch (error) { return String(error); } })(),
  emptyKeySave, emptyConvSave, emptyKeyLoad, emptyKeyClear,
  emptyKeyCalls: emptyStorage.calls.length,
}));
""",
    )
    assert result["maxChars"] == 6000
    assert result["keys"]["normal"] == "chloe.draft.v1:alice:conv1"
    assert result["keys"]["spaced"] == "chloe.draft.v1:alice:conv%201"
    assert result["keys"]["special"] == "chloe.draft.v1:a%3Ab:c%2Fd"
    assert result["keys"]["userChanged"] != result["keys"]["normal"]
    assert result["keys"]["convChanged"] != result["keys"]["normal"]
    assert result["keys"]["emptyUser"] == ""
    assert result["keys"]["emptyConv"] == ""
    assert result["save1"] is True
    assert result["load1"] == "hello"
    assert result["crossUser"] == ""
    assert result["crossConv"] == ""
    assert result["emptySaved"] is False
    assert result["afterEmpty"] == ""
    assert result["whitespaceSaved"] is False
    assert result["afterWhitespace"] == ""
    assert result["longSaved"] is True
    assert result["longLen"] == 6000
    assert result["longExact"] is True
    assert result["cleared"] is True
    assert result["afterClear"] == ""
    assert result["throwSave"] is False
    assert result["throwLoad"] == ""
    assert result["throwClear"] == "ok"
    assert result["nullSave"] is False
    assert result["undefinedSave"] is False
    assert result["nullLoad"] == ""
    assert result["undefinedLoad"] == ""
    assert result["nullClear"] == "ok"
    assert result["emptyKeySave"] is False
    assert result["emptyConvSave"] is False
    assert result["emptyKeyLoad"] == ""
    assert result["emptyKeyClear"] == "ok"
    assert result["emptyKeyCalls"] == 0


def test_ergo_shortcuts_ime_palette_desk_recall_layers_and_browser_keys():
    result = run_ts(
        ERGOS,
        """
const base = {
  paletteOpen: false,
  mobileSheetOpen: false,
  pickerOrHistoryOpen: false,
  activeDrawer: null,
  deskOpen: false,
  deskMode: "dock",
  isLoading: false,
  inputEmpty: true,
  hasLastUserPrompt: false,
};
const ctx = overrides => Object.assign({}, base, overrides || {});
const run = (event, overrides) => mod.resolveGlobalShortcut(event, ctx(overrides));

const forbidden = [];
for (const modName of ["meta", "ctrl", "both"]) {
  for (const key of ["n", "N", "w", "W", "t", "T", "r", "R"]) {
    for (const shiftKey of [false, true]) {
      for (const altKey of [false, true]) {
        forbidden.push(run({
          key,
          metaKey: modName === "meta" || modName === "both",
          ctrlKey: modName === "ctrl" || modName === "both",
          shiftKey,
          altKey,
        }, { paletteOpen: true, deskOpen: true, isLoading: true, activeDrawer: "plaza" }));
      }
    }
  }
}

const allOpen = {
  paletteOpen: true,
  mobileSheetOpen: true,
  pickerOrHistoryOpen: true,
  activeDrawer: "plaza",
  deskOpen: true,
  deskMode: "drawer",
  isLoading: true,
};

process.stdout.write(JSON.stringify({
  isComposingTrue: mod.isImeEvent({ key: "Enter", isComposing: true }, false),
  keyCode229: mod.isImeEvent({ key: "Enter", keyCode: 229 }, false),
  refTrue: mod.isImeEvent({ key: "Enter" }, { current: true }),
  refFalseNormal: mod.isImeEvent({ key: "Enter" }, { current: false }),
  refBoolTrue: mod.isImeEvent({ key: "Enter" }, true),
  submitNormal: mod.shouldSubmitOnEnter({ key: "Enter" }, false),
  submitShift: mod.shouldSubmitOnEnter({ key: "Enter", shiftKey: true }, false),
  submitRepeat: mod.shouldSubmitOnEnter({ key: "Enter", repeat: true }, false),
  submitComposing: mod.shouldSubmitOnEnter({ key: "Enter", isComposing: true }, false),
  submit229: mod.shouldSubmitOnEnter({ key: "Enter", keyCode: 229 }, false),
  submitRef: mod.shouldSubmitOnEnter({ key: "Enter" }, { current: true }),
  submitOther: mod.shouldSubmitOnEnter({ key: "a" }, false),
  surfaces: ["chat", "peer", "match", "login"].map(surface => ({
    surface,
    normal: mod.shouldSubmitOnEnter({ key: "Enter" }, false, surface),
    ime: mod.shouldSubmitOnEnter({ key: "Enter", isComposing: true }, false, surface),
    ref: mod.shouldSubmitOnEnter({ key: "Enter" }, { current: true }, surface),
    repeat: mod.shouldSubmitOnEnter({ key: "Enter", repeat: true }, false, surface),
    shifted: mod.shouldSubmitOnEnter({ key: "Enter", shiftKey: true }, false, surface),
    keyCode229: mod.shouldSubmitOnEnter({ key: "Enter", keyCode: 229 }, false, surface),
  })),
  metaKOpen: run({ key: "k", metaKey: true }),
  metaKClose: run({ key: "k", metaKey: true }, { paletteOpen: true }),
  ctrlKOpen: run({ key: "k", ctrlKey: true }),
  metaUpperK: run({ key: "K", metaKey: true }),
  metaShiftK: run({ key: "k", metaKey: true, shiftKey: true }),
  metaAltK: run({ key: "k", metaKey: true, altKey: true }),
  metaJ: run({ key: "j", metaKey: true }),
  ctrlJ: run({ key: "j", ctrlKey: true }),
  metaUpperJ: run({ key: "J", metaKey: true }),
  metaShiftJ: run({ key: "j", metaKey: true, shiftKey: true }),
  metaAltJ: run({ key: "j", metaKey: true, altKey: true }),
  recall: run({ key: "ArrowUp" }, { inputEmpty: true, hasLastUserPrompt: true }),
  recallNotEmpty: run({ key: "ArrowUp" }, { inputEmpty: false, hasLastUserPrompt: true }),
  recallNoPrompt: run({ key: "ArrowUp" }, { inputEmpty: true, hasLastUserPrompt: false }),
  recallPalette: run({ key: "ArrowUp" }, { inputEmpty: true, hasLastUserPrompt: true, paletteOpen: true }),
  recallMeta: run({ key: "ArrowUp", metaKey: true }, { inputEmpty: true, hasLastUserPrompt: true }),
  recallCtrl: run({ key: "ArrowUp", ctrlKey: true }, { inputEmpty: true, hasLastUserPrompt: true }),
  recallShift: run({ key: "ArrowUp", shiftKey: true }, { inputEmpty: true, hasLastUserPrompt: true }),
  recallAlt: run({ key: "ArrowUp", altKey: true }, { inputEmpty: true, hasLastUserPrompt: true }),
  escPalette: run({ key: "Escape" }, allOpen),
  escMobileSheet: run({ key: "Escape" }, Object.assign({}, allOpen, { paletteOpen: false })),
  escOverlay: run({ key: "Escape" }, Object.assign({}, allOpen, { paletteOpen: false, mobileSheetOpen: false })),
  escDrawer: run({ key: "Escape" }, Object.assign({}, allOpen, { paletteOpen: false, mobileSheetOpen: false, pickerOrHistoryOpen: false })),
  escDeskDrawer: run({ key: "Escape" }, { deskOpen: true, deskMode: "drawer", isLoading: true }),
  escDeskSheet: run({ key: "Escape" }, { deskOpen: true, deskMode: "sheet", isLoading: true }),
  escDeskDockAborts: run({ key: "Escape" }, { deskOpen: true, deskMode: "dock", isLoading: true }),
  escDeskDockIdle: run({ key: "Escape" }, { deskOpen: true, deskMode: "dock", isLoading: false }),
  escAbort: run({ key: "Escape" }, { isLoading: true }),
  escNone: run({ key: "Escape" }),
  imeGlobal: run({ key: "k", metaKey: true, isComposing: true }),
  ime229Global: run({ key: "k", metaKey: true, keyCode: 229 }),
  imeEscape: run({ key: "Escape", isComposing: true }, { isLoading: true }),
  plainN: run({ key: "n" }),
  unknownKey: run({ key: "x" }),
  forbidden,
}));
""",
    )
    assert result["isComposingTrue"] is True
    assert result["keyCode229"] is True
    assert result["refTrue"] is True
    assert result["refFalseNormal"] is False
    assert result["refBoolTrue"] is True
    assert result["submitNormal"] is True
    assert result["submitShift"] is False
    assert result["submitRepeat"] is False
    assert result["submitComposing"] is False
    assert result["submit229"] is False
    assert result["submitRef"] is False
    assert result["submitOther"] is False
    for surface in result["surfaces"]:
        assert surface["normal"] is True, surface
        assert surface["ime"] is False, surface
        assert surface["ref"] is False, surface
        assert surface["repeat"] is False, surface
        assert surface["shifted"] is False, surface
        assert surface["keyCode229"] is False, surface

    assert result["metaKOpen"] == "open_palette"
    assert result["metaKClose"] == "close_palette"
    assert result["ctrlKOpen"] == "open_palette"
    assert result["metaUpperK"] == "open_palette"
    assert result["metaShiftK"] is None
    assert result["metaAltK"] is None
    assert result["metaJ"] == "toggle_desk"
    assert result["ctrlJ"] == "toggle_desk"
    assert result["metaUpperJ"] == "toggle_desk"
    assert result["metaShiftJ"] is None
    assert result["metaAltJ"] is None

    assert result["recall"] == "recall_last_prompt"
    assert result["recallNotEmpty"] is None
    assert result["recallNoPrompt"] is None
    assert result["recallPalette"] is None
    assert result["recallMeta"] is None
    assert result["recallCtrl"] is None
    assert result["recallShift"] is None
    assert result["recallAlt"] is None

    assert result["escPalette"] == "close_palette"
    assert result["escMobileSheet"] == "close_mobile_sheet"
    assert result["escOverlay"] == "close_overlay"
    assert result["escDrawer"] == "close_drawer"
    assert result["escDeskDrawer"] == "close_desk"
    assert result["escDeskSheet"] == "close_desk"
    assert result["escDeskDockAborts"] == "abort_stream"
    assert result["escDeskDockIdle"] is None
    assert result["escAbort"] == "abort_stream"
    assert result["escNone"] is None
    assert result["imeGlobal"] is None
    assert result["ime229Global"] is None
    assert result["imeEscape"] is None
    assert result["plainN"] is None
    assert result["unknownKey"] is None
    assert all(item is None for item in result["forbidden"])


def test_ergo_poll_governor_hidden_pause_jitter_and_keep_alive():
    result = run_ts(
        ERGOS,
        """
const env = (docHidden, iframeVisible, nowMs) => ({ docHidden, iframeVisible, nowMs });
const visible = nowMs => env(false, true, nowMs);
const hidden = nowMs => env(true, true, nowMs);
const iframeHidden = nowMs => env(false, false, nowMs);

const gov = mod.createPollGovernor(10000, 1500);
const shouldTick = [
  gov.shouldTick(visible(1000)),
  gov.shouldTick(hidden(1000)),
  gov.shouldTick(iframeHidden(1000)),
  gov.shouldTick(env(true, false, 1000)),
];
const sequence = [];
sequence.push(gov.onVisibilityChange(visible(1000), hidden(1100)));       // visible -> hidden
sequence.push(gov.onVisibilityChange(hidden(1100), visible(1200)));       // hidden -> visible, first catch-up
sequence.push(gov.onVisibilityChange(visible(1200), hidden(1300)));
sequence.push(gov.onVisibilityChange(hidden(1300), visible(2200)));       // 1000ms < 1500ms, suppress
sequence.push(gov.onVisibilityChange(visible(2200), hidden(2300)));
sequence.push(gov.onVisibilityChange(hidden(2300), visible(3800)));       // 2600ms >= 1500ms, allow
sequence.push(gov.onVisibilityChange(visible(3800), visible(3900)));      // not hidden -> visible
sequence.push(gov.onVisibilityChange(hidden(4000), hidden(4100)));        // not hidden -> visible
sequence.push(gov.onVisibilityChange(visible(4100), iframeHidden(4200)));
sequence.push(gov.onVisibilityChange(iframeHidden(4200), visible(4800))); // iframe re-shown, 1000ms < 1500ms suppress
sequence.push(gov.onVisibilityChange(iframeHidden(4900), visible(6500))); // 1600ms >= 1500ms allow

const iframeGov = mod.createPollGovernor(5000);
const firstVisible = iframeGov.onVisibilityChange(hidden(100), visible(200));
const iframeHiddenTransition = iframeGov.onVisibilityChange(visible(200), iframeHidden(300));

const customGov = mod.createPollGovernor(1000, 3000);
const custom = [];
custom.push(customGov.onVisibilityChange(hidden(100), visible(1000)));
custom.push(customGov.onVisibilityChange(visible(1000), hidden(2000)));
custom.push(customGov.onVisibilityChange(hidden(2000), visible(3500)));
custom.push(customGov.onVisibilityChange(visible(3500), hidden(4000)));
custom.push(customGov.onVisibilityChange(hidden(4000), visible(4500)));

process.stdout.write(JSON.stringify({
  eventName: mod.EMBED_VISIBILITY_EVENT,
  shouldTick,
  sequence,
  firstVisible,
  iframeHiddenTransition,
  custom,
  allKeepAlive: sequence.every(item => item.keepAliveMounted === true),
}));
""",
    )
    assert result["eventName"] == "chloe:embed-visibility"
    assert result["shouldTick"] == [True, False, False, False]
    sequence = result["sequence"]
    assert [item["shouldCatchUp"] for item in sequence] == [
        False,
        True,
        False,
        False,
        False,
        True,
        False,
        False,
        False,
        False,
        True,
    ]
    assert result["allKeepAlive"] is True
    assert result["firstVisible"] == {"shouldCatchUp": True, "keepAliveMounted": True}
    assert result["iframeHiddenTransition"] == {
        "shouldCatchUp": False,
        "keepAliveMounted": True,
    }
    assert [item["shouldCatchUp"] for item in result["custom"]] == [
        True,
        False,
        False,
        False,
        True,
    ]
    assert all(item["keepAliveMounted"] is True for item in result["custom"])


def test_desk_phase2_breakpoints_panel_width_scrim_and_escape():
    result = run_ts(
        DESK,
        """
const widths = [1440, 1280, 1200, 1199, 768, 767, NaN];
const panelWidths = [1440, 1439, 1200, 1199, 768, 767, 400, NaN];
process.stdout.write(JSON.stringify({
  modes: widths.map(width => mod.deskMode(width)),
  autoOpens: [767, 768, 1199, 1200, 1440].map(width => mod.deskAutoOpens(width)),
  panelWidths: panelWidths.map(width => mod.deskPanelWidth(width)),
  scrims: [1200, 1199, 767].map(width => mod.deskNeedsScrim(width)),
  scrimExtra: [1440, 768, NaN].map(width => mod.deskNeedsScrim(width)),
  escapes: [1200, 1199, 767].map(width => mod.deskDismissOnEscape(width)),
  escapeExtra: [1440, 768, NaN].map(width => mod.deskDismissOnEscape(width)),
}));
""",
    )
    assert result["modes"] == [
        "dock",
        "dock",
        "dock",
        "drawer",
        "drawer",
        "sheet",
        "sheet",
    ]
    assert result["autoOpens"] == [False, True, True, True, True]
    assert result["panelWidths"] == [448, 396, 396, 420, 420, 420, 360, 420]
    assert result["scrims"] == [False, True, False]
    assert result["scrimExtra"] == [False, True, False]
    assert result["escapes"] == [False, True, True]
    assert result["escapeExtra"] == [False, True, True]


# ───────────────────────── 3. tool_whispers 单测 ─────────────────────────


def test_tool_whispers_cover_all_real_tools_and_aliases():
    from services import tool_whispers

    assert len(EXPECTED_TOOL_NAMES) == 20
    assert set(tool_whispers.SLOW_TOOL_WHISPERS) == set(EXPECTED_TOOL_NAMES)
    assert tool_whispers.WHISPER_MIN_INTERVAL_MS == 1200
    for name in EXPECTED_TOOL_NAMES:
        message = tool_whispers.SLOW_TOOL_WHISPERS[name]
        assert isinstance(message, str) and message
        assert 4 <= len(message) <= 24, (name, message, len(message))
        assert "!" not in message and "！" not in message, (name, message)
        assert tool_whispers.whisper_for_tool(name) == {
            "status": name,
            "message": message,
            "source": "tool",
        }


def test_tool_whispers_unknown_generate_image_and_invalid_inputs():
    from services import tool_whispers

    for name in ("generate_image", "unknown_tool", "", None, 123, ["web_search"]):
        assert tool_whispers.whisper_for_tool(name) is None
    assert tool_whispers.whisper_for_tool("generate_image", {"now_ms": 0}) is None

    for invalid_state in ([], "state", 7, object()):
        result = tool_whispers.whisper_for_tool("web_search", invalid_state)
        assert result is None or (
            isinstance(result, dict) and result.get("status") == "web_search"
        )
    # 非法 now_ms / seen_tools / min_interval_ms 不应抛异常。
    weird = {"now_ms": True, "seen_tools": 123}
    assert tool_whispers.whisper_for_tool("web_search", weird) is not None
    assert tool_whispers.whisper_for_tool("fetch_card", {"now_ms": 0}, min_interval_ms="bad") is not None


def test_tool_whispers_dedupes_seen_tools_in_turn():
    from services import tool_whispers

    state = {"now_ms": 0}
    first = tool_whispers.whisper_for_tool("web_search", state)
    assert first is not None and first["status"] == "web_search"
    assert isinstance(state["seen_tools"], set)
    assert "web_search" in state["seen_tools"]
    assert state["last_whisper_ms"] == 0
    assert tool_whispers.whisper_for_tool("web_search", state) is None

    for seen in ({"web_search"}, ["web_search"], ("web_search",)):
        value = {"now_ms": 0, "seen_tools": seen}
        assert tool_whispers.whisper_for_tool("web_search", value) is None

    list_state = {"now_ms": 0, "seen_tools": ["web_search"]}
    assert tool_whispers.whisper_for_tool("web_search", list_state) is None
    allowed = tool_whispers.whisper_for_tool("fetch_card", list_state)
    assert allowed is not None and allowed["status"] == "fetch_card"
    assert "fetch_card" in list_state["seen_tools"]

    tuple_state = {"now_ms": 0, "seen_tools": ("web_search",)}
    assert tool_whispers.whisper_for_tool("web_search", tuple_state) is None
    assert tool_whispers.whisper_for_tool("plan_route", tuple_state) is not None
    assert "plan_route" in tuple_state["seen_tools"]


def test_tool_whispers_throttle_does_not_pollute_seen_tools():
    from services import tool_whispers

    state = {"now_ms": 1000}
    ev_a = tool_whispers.whisper_for_tool("web_search", state)
    assert ev_a == {
        "status": "web_search",
        "message": tool_whispers.SLOW_TOOL_WHISPERS["web_search"],
        "source": "tool",
    }
    assert state["last_whisper_ms"] == 1000
    assert "web_search" in state["seen_tools"]

    state["now_ms"] = 1500
    assert tool_whispers.whisper_for_tool("fetch_card", state) is None
    assert "fetch_card" not in state["seen_tools"]
    assert state["last_whisper_ms"] == 1000

    state["now_ms"] = 2200
    ev_b = tool_whispers.whisper_for_tool("fetch_card", state)
    assert ev_b is not None and ev_b["status"] == "fetch_card"
    assert "fetch_card" in state["seen_tools"]
    assert state["last_whisper_ms"] == 2200

    state["now_ms"] = 5000
    assert tool_whispers.whisper_for_tool("web_search", state) is None


def test_tool_whispers_custom_interval_and_monotonic_fallback(monkeypatch):
    from services import tool_whispers

    state = {"now_ms": 1000}
    assert tool_whispers.whisper_for_tool("get_weather", state) is not None
    state["now_ms"] = 1500
    assert tool_whispers.whisper_for_tool("plan_route", state) is None
    assert "plan_route" not in state["seen_tools"]
    ev = tool_whispers.whisper_for_tool("plan_route", state, min_interval_ms=400)
    assert ev is not None and ev["status"] == "plan_route"
    assert state["last_whisper_ms"] == 1500
    state["now_ms"] = 2000
    assert tool_whispers.whisper_for_tool("get_hot_topics", state, min_interval_ms=800) is None
    assert "get_hot_topics" not in state["seen_tools"]
    state["now_ms"] = 2400
    assert tool_whispers.whisper_for_tool("get_hot_topics", state, min_interval_ms=800) is not None

    monotonic_state = {}
    monkeypatch.setattr(tool_whispers.time, "monotonic", lambda: 12.5)
    ev = tool_whispers.whisper_for_tool("weather", monotonic_state)
    assert ev is not None and ev["status"] == "weather"
    assert monotonic_state["last_whisper_ms"] == 12500.0
    assert "weather" in monotonic_state["seen_tools"]
    monkeypatch.setattr(tool_whispers.time, "monotonic", lambda: 13.0)
    assert tool_whispers.whisper_for_tool("memory_recall", monotonic_state) is None
    assert "memory_recall" not in monotonic_state["seen_tools"]
    monkeypatch.setattr(tool_whispers.time, "monotonic", lambda: 14.0)
    ev2 = tool_whispers.whisper_for_tool("memory_recall", monotonic_state)
    assert ev2 is not None and ev2["status"] == "memory_recall"
    assert monotonic_state["last_whisper_ms"] == 14000.0

    bool_state = {"now_ms": True}
    ev_bool = tool_whispers.whisper_for_tool("get_weather", bool_state)
    assert ev_bool is not None
    assert isinstance(bool_state["last_whisper_ms"], (int, float))
    assert not isinstance(bool_state["last_whisper_ms"], bool)

    stateless = tool_whispers.whisper_for_tool("web_search")
    assert stateless is not None
    assert tool_whispers.whisper_for_tool("web_search") is not None


# ───────────────────────── 4. 源码契约 ─────────────────────────


def test_page_stop_generation_voice_bargein_and_textarea_height():
    raw = PAGE.read_bytes()
    assert bytes(raw[:3]) == BOM
    page = read_source(PAGE, strip_bom=True)

    stop_marker = page.index('aria-label="停止生成"')
    button_start = page.rfind("<button", 0, stop_marker)
    button_end = page.index(">", stop_marker)
    stop_button = page[button_start : button_end + 1]
    assert "onClick={handleStopGeneration}" in stop_button
    assert "handleStopGeneration" in page
    stop_handler = balanced_block(page, "const handleStopGeneration = useCallback(")
    assert "chatAbortRef.current" in stop_handler
    assert ".abort()" in stop_handler
    assert "clearTtsQueue" in stop_handler

    assert "bargeInRef.current()" in page
    assert page.count("bargeInRef.current()") >= 2
    barge_in = balanced_block(page, "const bargeIn = useCallback(")
    assert "handleStopGeneration" in barge_in
    assert "clearTtsQueue" in barge_in
    assert "ttsPlayingRef" in barge_in and "ttsQueueRef" in barge_in

    voice_start = page.index("<VoiceButton")
    voice_end = page.index("/>", voice_start)
    voice_block = page[voice_start:voice_end]
    disabled_match = re.search(r"disabled=\{([^}]*)\}", voice_block)
    assert disabled_match, "VoiceButton must keep a disabled prop"
    assert "isLoading" not in disabled_match.group(1)
    assert "conversationLoading" in disabled_match.group(1)
    assert "currentConversation" in disabled_match.group(1)

    voice_source = read_source(VOICE_BUTTON)
    assert "disabled={disabled}" in voice_source
    assert "isLoading" not in voice_source
    check_zero_bold(voice_source, "VoiceButton.tsx")

    assert "max-h-[120px]" in page
    assert "max-h-[80px]" not in page
    textarea_start = page.index("<textarea")
    textarea_end = page.index("/>", textarea_start)
    assert "max-h-[120px]" in page[textarea_start:textarea_end]
    assert "Math.min(el.scrollHeight, 120)" in page


def test_ime_protection_on_four_surfaces():
    page = read_source(PAGE, strip_bom=True)
    handle_key_down = balanced_block(page, "const handleKeyDown = (e: React.KeyboardEvent)")
    assert "isComposingRef" in handle_key_down
    peer_key_down = balanced_block(page, "const handlePeerKeyDown = (e: React.KeyboardEvent)")
    assert "isImeEvent" in peer_key_down
    assert "shouldSubmitOnEnter" in peer_key_down

    match = read_source(MATCH)
    assert re.search(r"isImeEvent\s*\(", match), "match page must use isImeEvent"
    assert 'if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); handleSend(); }' not in match

    login = read_source(LOGIN)
    assert "isImeEvent" in login
    expressions = jsx_attribute_expressions(login, "onKeyDown")
    assert len(expressions) == 4, f"expected 4 login Enter handlers, got {len(expressions)}"
    for expression in expressions:
        assert "isImeEvent" in expression, f"login handler missing IME guard: {expression}"
    for handler in ("handleRedeem", "handleSendOtp", "handleVerify", "handleTestLogin"):
        assert any(handler in expression for expression in expressions), handler


def test_desk_frame_scrim_modal_and_mobile_nav_aria_controls():
    frame = read_source(DESK_FRAME)
    scrim_marker = frame.index("bg-[color:var(--scrim)]")
    scrim_start = frame.rfind("<div", 0, scrim_marker)
    scrim_end = frame.index("/>", scrim_marker) + 2
    scrim = frame[scrim_start:scrim_end]
    assert "fixed inset-0" in scrim
    assert "z-[49]" in scrim
    assert "bg-[color:var(--scrim)]" in scrim
    assert 'aria-hidden="true"' in scrim
    assert "onClick={onClose}" in scrim
    assert re.search(r'role\s*=\s*\{[^}]*"dialog"[^}]*\}', frame)
    assert re.search(r'aria-modal\s*=\s*\{[^}]*"true"[^}]*\}', frame)
    assert 'mode === "drawer"' in frame
    assert "Escape" in frame

    nav = read_source(MOBILE_NAV)
    assert "aria-controls={SHEET_ID}" not in nav
    conditional = re.findall(
        r'aria-controls=\{sheet === "(?:agent|create|world|settings)" \? SHEET_ID : undefined\}',
        nav,
    )
    assert len(conditional) == 4
    assert "z-[68]" in nav
    assert "fixed inset-0 z-[68]" in nav


def _has_same_origin_message_guard(source):
    origin_guard = re.search(
        r"origin\s*[!=]==\s*(?:window\.)?location\.origin", source
    ) or re.search(
        r"(?:window\.)?location\.origin\s*[!=]==\s*[A-Za-z_$][\w$]*\.origin", source
    )
    message_listener = re.search(
        r"addEventListener\(\s*[\"']message[\"']", source
    ) or re.search(r"onmessage\s*=", source)
    return bool(origin_guard and message_listener)


def test_polling_visibility_protocol_in_six_files_and_page_broadcast():
    for path in POLLING_FILES:
        source = read_source(path)
        label = path.relative_to(ROOT).as_posix()
        assert (
            "EMBED_VISIBILITY_EVENT" in source or "chloe:embed-visibility" in source
        ), f"{label} missing embed visibility event"
        assert "createPollGovernor" in source, f"{label} missing poll governor"
        assert "visibilitychange" in source, f"{label} missing visibilitychange"
        assert _has_same_origin_message_guard(source), (
            f"{label} missing same-origin message visibility guard"
        )

    page = read_source(PAGE, strip_bom=True)
    for ref_name in (
        "plazaFrameRef",
        "settingsFrameRef",
        "novelFrameRef",
        "studioFrameRef",
        "discussFrameRef",
    ):
        assert f"postEmbedVisibility({ref_name}.current" in page, ref_name
        assert f"ref={{{ref_name}}}" in page, ref_name
    assert page.count("postEmbedVisibility(") >= 5

    toast_at = page.index('className="chat-toast"')
    panel_marker = page.index("data-chat-panel")
    panel_start = page.rfind("<div", 0, panel_marker)
    assert panel_start != -1
    panel_tag_end = page.index(">", panel_start)
    panel_tag = page[panel_start : panel_tag_end + 1]
    assert 'className="relative flex-1 min-w-0"' in panel_tag
    assert "z-[1]" not in panel_tag
    depth = 0
    panel_end = None
    for match in re.finditer(r"<div\b|</div>", page[panel_start:]):
        if match.group(0) == "</div>":
            depth -= 1
            if depth == 0:
                panel_end = panel_start + match.end()
                break
        else:
            depth += 1
    assert panel_end is not None
    assert panel_start < toast_at < panel_end, ".chat-toast must stay inside data-chat-panel"


def test_backend_agents_wire_tool_whispers_into_tool_branches():
    dispatcher = ROOT / "backend" / "services" / "agent_tool_dispatch.py"
    dispatch_src = read_source(dispatcher)
    assert "from services import tool_whispers" in dispatch_src
    assert "whisper_state: dict = field(default_factory=dict)" in dispatch_src
    assert "tool_whispers.whisper_for_tool(name, whisper_state)" in dispatch_src
    assert "yield chat._sse(ev)" in dispatch_src
    assert 'name != "generate_image"' in dispatch_src
    for path in (DOMESTIC_AGENT, CLAUDE_AGENT):
        source = read_source(path)
        label = path.relative_to(ROOT).as_posix()
        assert "from services import tool_whispers" in source, label
        assert "agent_tool_dispatch" in source, label
        assert "whisper_state=turn_state.whisper_state" in source, label
    assert TOOL_WHISPERS.is_file()
