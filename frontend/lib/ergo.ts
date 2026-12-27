export interface DraftStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

export const DRAFT_MAX_CHARS = 6000;

/**
 * 按账号+会话隔离暂存未发送草稿，防串键、限长 6000 字、全异常容错。
 */
export function draftKey(username: string, conversationId: string): string {
  if (
    typeof username !== "string" ||
    typeof conversationId !== "string" ||
    !username.trim() ||
    !conversationId.trim()
  ) {
    return "";
  }
  return `chloe.draft.v1:${encodeURIComponent(username)}:${encodeURIComponent(conversationId)}`;
}

export function saveDraft(
  storage: DraftStorage | null | undefined,
  username: string,
  conversationId: string,
  text: string,
): boolean {
  const key = draftKey(username, conversationId);
  if (!storage || !key) return false;
  try {
    const safeText = typeof text === "string" ? text : "";
    if (!safeText || safeText.trim().length === 0) {
      storage.removeItem(key);
      return false;
    }
    const bounded =
      safeText.length > DRAFT_MAX_CHARS
        ? safeText.slice(0, DRAFT_MAX_CHARS)
        : safeText;
    storage.setItem(key, bounded);
    return true;
  } catch {
    return false;
  }
}

export function loadDraft(
  storage: DraftStorage | null | undefined,
  username: string,
  conversationId: string,
): string {
  const key = draftKey(username, conversationId);
  if (!storage || !key) return "";
  try {
    const value = storage.getItem(key);
    return typeof value === "string" ? value : "";
  } catch {
    return "";
  }
}

export function clearDraft(
  storage: DraftStorage | null | undefined,
  username: string,
  conversationId: string,
): void {
  const key = draftKey(username, conversationId);
  if (!storage || !key) return;
  try {
    storage.removeItem(key);
  } catch {
    // 吞掉配额或禁用存储异常
  }
}

export interface KeyEventNativeLike {
  isComposing?: boolean;
  keyCode?: number | string;
  which?: number | string;
  shiftKey?: boolean;
  metaKey?: boolean;
  ctrlKey?: boolean;
  repeat?: boolean;
}

export interface KeyEventLike {
  key: string;
  shiftKey?: boolean;
  metaKey?: boolean;
  ctrlKey?: boolean;
  altKey?: boolean;
  repeat?: boolean;
  isComposing?: boolean;
  keyCode?: number | string;
  which?: number | string;
  nativeEvent?: KeyEventNativeLike | null;
}

export interface ComposerEnterContext {
  disabled?: boolean;
  canSubmit?: boolean;
  isSubmitting?: boolean;
  isSending?: boolean;
  requireModEnter?: boolean;
}

export interface ComposerEnterDecision {
  action: "submit" | "newline" | "ignore";
  reason: string;
}

export type ComposingState = boolean | { current: boolean } | null | undefined;

export interface ShortcutContext {
  paletteOpen: boolean;
  mobileSheetOpen: boolean;
  pickerOrHistoryOpen?: boolean;
  activeDrawer: string | null;
  deskOpen: boolean;
  deskMode: "dock" | "drawer" | "sheet";
  isLoading: boolean;
  inputEmpty: boolean;
  hasLastUserPrompt: boolean;
}

export type ShortcutAction =
  | "open_palette"
  | "close_palette"
  | "toggle_desk"
  | "recall_last_prompt"
  | "close_mobile_sheet"
  | "close_overlay"
  | "close_drawer"
  | "close_desk"
  | "abort_stream"
  | null;

export function isImeEvent(e: KeyEventLike, isComposingRef: ComposingState): boolean {
  if (typeof isComposingRef === "boolean") {
    if (isComposingRef) return true;
  } else if (isComposingRef?.current === true) {
    return true;
  }
  if (!e || typeof e !== "object") return false;
  if (e.isComposing === true) return true;
  if (Number(e.keyCode) === 229 || Number(e.which) === 229) return true;
  const nativeEvent = e.nativeEvent;
  if (nativeEvent && typeof nativeEvent === "object") {
    if (nativeEvent.isComposing === true) return true;
    if (Number(nativeEvent.keyCode) === 229 || Number(nativeEvent.which) === 229) return true;
  }
  return false;
}

export function resolveComposerEnter(
  e: KeyEventLike,
  isComposingRef: ComposingState,
  context: ComposerEnterContext = {},
): ComposerEnterDecision {
  if (!e || e.key !== "Enter") {
    return { action: "ignore", reason: "not_enter" };
  }
  if (isImeEvent(e, isComposingRef)) {
    return { action: "ignore", reason: "ime" };
  }
  const ne = e.nativeEvent && typeof e.nativeEvent === "object" ? e.nativeEvent : null;
  if (e.repeat === true || ne?.repeat === true) {
    return { action: "ignore", reason: "repeat" };
  }
  if (e.shiftKey === true || ne?.shiftKey === true) {
    return { action: "newline", reason: "shift_enter" };
  }
  const ctx = context && typeof context === "object" ? context : {};
  if (
    ctx.disabled === true ||
    ctx.canSubmit === false ||
    ctx.isSubmitting === true ||
    ctx.isSending === true
  ) {
    return { action: "ignore", reason: "disabled" };
  }
  const hasMod =
    e.metaKey === true ||
    e.ctrlKey === true ||
    ne?.metaKey === true ||
    ne?.ctrlKey === true;
  if (ctx.requireModEnter === true && !hasMod) {
    return { action: "newline", reason: "require_mod_enter" };
  }
  return { action: "submit", reason: "enter" };
}

/**
 * 四个输入表面统一拦截 IME、Shift+Enter、连按 repeat 与禁用态。
 */
export function shouldSubmitOnEnter(
  e: KeyEventLike,
  isComposingRef: ComposingState,
  _surface?: string,
  context?: ComposerEnterContext,
): boolean {
  void _surface;
  return resolveComposerEnter(e, isComposingRef, context).action === "submit";
}

/**
 * 克制全局快捷键；严禁劫持浏览器保留键（Cmd/Ctrl + N/W/T/R）。
 */
export function resolveGlobalShortcut(
  e: KeyEventLike,
  ctx: ShortcutContext,
): ShortcutAction {
  if (!e || isImeEvent(e, false)) return null;
  const key = typeof e.key === "string" ? e.key : "";
  const lower = key.toLowerCase();
  const mod = Boolean(e.metaKey || e.ctrlKey);

  if (mod && (lower === "n" || lower === "w" || lower === "t" || lower === "r")) {
    return null;
  }
  if (mod && !e.shiftKey && !e.altKey && lower === "k") {
    return ctx.paletteOpen ? "close_palette" : "open_palette";
  }
  if (mod && !e.shiftKey && !e.altKey && lower === "j") {
    return "toggle_desk";
  }
  if (
    key === "ArrowUp" &&
    !mod &&
    !e.shiftKey &&
    !e.altKey &&
    ctx.inputEmpty &&
    ctx.hasLastUserPrompt &&
    !ctx.paletteOpen
  ) {
    return "recall_last_prompt";
  }
  if (key === "Escape") {
    if (ctx.paletteOpen) return "close_palette";
    if (ctx.mobileSheetOpen) return "close_mobile_sheet";
    if (ctx.pickerOrHistoryOpen) return "close_overlay";
    if (ctx.activeDrawer) return "close_drawer";
    if (ctx.deskOpen && ctx.deskMode !== "dock") return "close_desk";
    if (ctx.isLoading) return "abort_stream";
    return null;
  }
  return null;
}

export interface PollEnv {
  docHidden: boolean;
  iframeVisible: boolean;
  nowMs: number;
}

export interface VisibilityTransitionResult {
  shouldCatchUp: boolean;
  keepAliveMounted: boolean;
}

export interface PollGovernor {
  shouldTick(env: PollEnv): boolean;
  onVisibilityChange(prev: PollEnv, next: PollEnv): VisibilityTransitionResult;
}

export const EMBED_VISIBILITY_EVENT = "chloe:embed-visibility";

/**
 * 隐藏态与不可见保活 iframe 静默节流；从隐藏切回可见时按 minCatchupGapMs
 * 防抖触发单次补拉，始终保持保活 iframe 挂载。
 */
export function createPollGovernor(
  intervalMs: number,
  minCatchupGapMs = 1500,
): PollGovernor {
  void intervalMs;
  const gap = Math.max(0, minCatchupGapMs);
  let lastCatchupMs: number | null = null;
  const isVisible = (env: PollEnv): boolean => !env.docHidden && env.iframeVisible;

  return {
    shouldTick(env: PollEnv): boolean {
      return isVisible(env);
    },
    onVisibilityChange(prev: PollEnv, next: PollEnv): VisibilityTransitionResult {
      const becameVisible = !isVisible(prev) && isVisible(next);
      if (becameVisible && (lastCatchupMs === null || next.nowMs - lastCatchupMs >= gap)) {
        lastCatchupMs = next.nowMs;
        return {
          shouldCatchUp: true,
          keepAliveMounted: true,
        };
      }
      return {
        shouldCatchUp: false,
        keepAliveMounted: true,
      };
    },
  };
}

export function postEmbedVisibility(iframe: HTMLIFrameElement | null, visible: boolean): void {
  try {
    iframe?.contentWindow?.postMessage(
      { type: EMBED_VISIBILITY_EVENT, visible },
      window.location.origin,
    );
  } catch {
    // 跨源或窗口不可用时静默略过
  }
}
