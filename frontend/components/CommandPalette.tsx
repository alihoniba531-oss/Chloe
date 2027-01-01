"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { isImeEvent } from "@/lib/ergo";
import {
  loadPaletteFrecency,
  rankPaletteItems,
  recordPaletteUsage,
  type NextStepHint,
  type PaletteItemInput,
} from "@/lib/habitFlow";

export type CommandPaletteDrawer =
  | "agent"
  | "exchange"
  | "plaza"
  | "novel"
  | "studio"
  | "discuss"
  | "settings";

export interface CommandPaletteConversation {
  id: string;
  title?: string | null;
}

export interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  onNewChat: () => void;
  onToggleDesk: () => void;
  deskOpen: boolean;
  conversations: readonly CommandPaletteConversation[];
  currentConversationId?: string;
  onSelectConversation: (id: string) => void;
  onOpenDrawer: (name: CommandPaletteDrawer) => void;
  studioAllowed: boolean;
  discussAllowed: boolean;
  username?: string;
  nextStepHints?: readonly NextStepHint[];
  onRunHint?: (command: string) => void;
}

type PaletteActionItem = PaletteItemInput & {
  run: () => void;
  recordUsage?: boolean;
};

function readStorage(): Storage | null {
  try {
    return typeof window !== "undefined" ? window.localStorage : null;
  } catch {
    return null;
  }
}

export default function CommandPalette(props: CommandPaletteProps) {
  if (!props.open) return null;
  return <CommandPaletteDialog {...props} />;
}

function CommandPaletteDialog({
  onClose,
  onNewChat,
  onToggleDesk,
  deskOpen,
  conversations = [],
  currentConversationId,
  onSelectConversation,
  onOpenDrawer,
  studioAllowed = false,
  discussAllowed = false,
  username = "",
  nextStepHints = [],
  onRunHint,
}: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [frecency, setFrecency] = useState(() => loadPaletteFrecency(readStorage(), username));
  const [openedAt] = useState(() => Date.now());
  const dialogRef = useRef<HTMLDialogElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const closedRef = useRef(false);
  const executedRef = useRef(false);
  const unmountingRef = useRef(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const isComposingRef = useRef(false);

  const restoreOpenerFocus = useCallback(() => {
    const opener = openerRef.current;
    openerRef.current = null;
    if (opener?.isConnected && opener !== document.activeElement) {
      opener.focus();
    }
  }, []);

  const handleDialogClose = useCallback(() => {
    if (dialogRef.current?.open || unmountingRef.current || closedRef.current) return;
    closedRef.current = true;
    if (!executedRef.current) restoreOpenerFocus();
    onClose();
  }, [onClose, restoreOpenerFocus]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    unmountingRef.current = false;
    closedRef.current = false;
    if (!dialog.open) {
      if (openerRef.current === null && document.activeElement instanceof HTMLElement) {
        openerRef.current = document.activeElement;
      }
      dialog.showModal();
    }
    inputRef.current?.focus();
    return () => {
      unmountingRef.current = true;
      if (dialog.open) dialog.close();
      if (!executedRef.current) restoreOpenerFocus();
    };
  }, [restoreOpenerFocus]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog || "closedBy" in HTMLDialogElement.prototype) return;
    const isOutside = (event: PointerEvent) => {
      if (event.target !== dialog) return false;
      const rect = dialog.getBoundingClientRect();
      return (
        event.clientX < rect.left ||
        event.clientX > rect.right ||
        event.clientY < rect.top ||
        event.clientY > rect.bottom
      );
    };
    let pointerDownOutside = false;
    const onPointerDown = (event: PointerEvent) => {
      pointerDownOutside = isOutside(event);
    };
    const onPointerUp = (event: PointerEvent) => {
      const shouldClose = pointerDownOutside && isOutside(event);
      pointerDownOutside = false;
      if (shouldClose && dialog.open) dialog.close();
    };
    const onPointerCancel = () => {
      pointerDownOutside = false;
    };
    dialog.addEventListener("pointerdown", onPointerDown);
    dialog.addEventListener("pointerup", onPointerUp);
    dialog.addEventListener("pointercancel", onPointerCancel);
    return () => {
      dialog.removeEventListener("pointerdown", onPointerDown);
      dialog.removeEventListener("pointerup", onPointerUp);
      dialog.removeEventListener("pointercancel", onPointerCancel);
    };
  }, []);

  const items = useMemo<PaletteActionItem[]>(() => {
    const drawerItem = (
      key: string,
      label: string,
      description: string,
      name: CommandPaletteDrawer,
      aliases: readonly string[],
    ): PaletteActionItem => ({
      key,
      label,
      description,
      aliases,
      kind: "drawer",
      allowed: true,
      recordUsage: true,
      run: () => onOpenDrawer(name),
    });

    const hintItems: PaletteActionItem[] = onRunHint
      ? nextStepHints.slice(0, 3).map((hint) => ({
          key: `hint:${hint.id}`,
          label: hint.label,
          description: hint.reason || "情境下一步",
          aliases: ["建议", "下一步", hint.command],
          kind: "hint",
          allowed: true,
          recordUsage: true,
          run: () => onRunHint(hint.command),
        }))
      : [];

    return [
      ...hintItems,
      {
        key: "new-chat",
        label: "新对话",
        description: "开始一段新的对话",
        aliases: ["new", "chat", "新建", "新聊天"],
        kind: "command",
        allowed: true,
        recordUsage: true,
        run: () => onNewChat(),
      },
      {
        key: "toggle-desk",
        label: deskOpen ? "收起案头" : "打开案头",
        description: `案头当前：${deskOpen ? "已打开" : "已关闭"}`,
        aliases: ["desk", "workbench", "案头", "工作台"],
        kind: "command",
        allowed: true,
        recordUsage: true,
        run: () => onToggleDesk(),
      },
      ...conversations.slice(0, 6).map((conversation, index): PaletteActionItem => ({
        key: `conversation-${conversation.id}`,
        label: conversation.title?.trim() || "未命名对话",
        description: conversation.id === currentConversationId ? "当前对话" : `最近会话 ${index + 1}`,
        aliases: ["会话", "对话"],
        kind: "conversation",
        allowed: true,
        recordUsage: false,
        run: () => onSelectConversation(conversation.id),
      })),
      drawerItem("drawer-agent", "分身", "打开分身抽屉", "agent", ["agent", "avatar", "分身"]),
      drawerItem("drawer-exchange", "广场", "打开广场抽屉", "exchange", ["exchange", "square", "广场"]),
      drawerItem("drawer-plaza", "世界", "打开世界抽屉", "plaza", ["world", "plaza", "match", "世界"]),
      drawerItem("drawer-novel", "书斋", "打开书斋抽屉", "novel", ["novel", "book", "书斋", "小说"]),
      ...(studioAllowed
        ? [drawerItem("drawer-studio", "工作室", "打开工作室抽屉", "studio", ["studio", "film", "video", "工作室", "短片"])]
        : []),
      ...(discussAllowed
        ? [drawerItem("drawer-discuss", "讨论群", "打开讨论群抽屉", "discuss", ["discuss", "group", "讨论群", "群聊"])]
        : []),
      drawerItem("drawer-settings", "设置", "打开设置抽屉", "settings", ["settings", "config", "设置", "配置"]),
    ];
  }, [
    conversations,
    currentConversationId,
    deskOpen,
    discussAllowed,
    nextStepHints,
    onNewChat,
    onOpenDrawer,
    onRunHint,
    onSelectConversation,
    onToggleDesk,
    studioAllowed,
  ]);

  const itemMap = useMemo(() => {
    const map = new Map<string, PaletteActionItem>();
    for (const item of items) map.set(item.key, item);
    return map;
  }, [items]);

  const ranked = useMemo(() => {
    const trimmed = query.trim();
    const hintRows = !trimmed
      ? items.filter((item) => item.kind === "hint")
      : [];
    const regularPool = !trimmed
      ? items.filter((item) => item.kind !== "hint")
      : items;
    const rankedRegular = rankPaletteItems(regularPool, trimmed, frecency, openedAt);
    const hintRanked = hintRows.map((item) => ({
      key: item.key,
      score: 0,
      label: item.label,
      description: item.description ?? "",
      kind: "hint",
    }));
    return [...hintRanked, ...rankedRegular];
  }, [frecency, items, openedAt, query]);

  const boundedIndex = ranked.length ? Math.min(activeIndex, ranked.length - 1) : 0;

  const executeItem = (key: string | undefined) => {
    if (!key) return;
    const item = itemMap.get(key);
    if (!item) return;
    if (item.recordUsage) {
      const next = recordPaletteUsage(readStorage(), username, item.key);
      setFrecency(next);
    }
    executedRef.current = true;
    closedRef.current = true;
    if (dialogRef.current?.open) dialogRef.current.close();
    onClose();
    item.run();
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLDialogElement>) => {
    if (event.key === "Escape") {
      if (isImeEvent(event, isComposingRef.current)) return;
      event.preventDefault();
      event.stopPropagation();
      if (dialogRef.current?.open) dialogRef.current.close();
      else handleDialogClose();
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (!ranked.length) return;
      setActiveIndex((boundedIndex + 1) % ranked.length);
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      if (!ranked.length) return;
      setActiveIndex((boundedIndex - 1 + ranked.length) % ranked.length);
      return;
    }
    if (event.key === "Enter") {
      if (isImeEvent(event, isComposingRef.current)) return;
      event.preventDefault();
      executeItem(ranked[boundedIndex]?.key ?? ranked[0]?.key);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      closedby="any"
      aria-label="快切面板"
      className="palette-dialog scrim-dialog"
      onCancel={(event) => {
        if (isImeEvent({ key: "Escape" }, isComposingRef.current)) event.preventDefault();
      }}
      onClose={handleDialogClose}
      onKeyDown={handleKeyDown}
    >
      <div className="bg-[color:var(--paper)] text-[color:var(--ink)]">
        <div className="border-b border-[color:var(--carve)] px-4 py-3">
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setActiveIndex(0);
            }}
            onCompositionStart={() => { isComposingRef.current = true; }}
            onCompositionEnd={() => { isComposingRef.current = false; }}
            placeholder="输入命令、拼音或搜索对话…"
            aria-label="搜索命令"
            className="w-full bg-transparent text-fs-15 text-[color:var(--ink)] outline-none placeholder:text-[color:var(--ink2)]"
          />
        </div>
        <div role="listbox" aria-label="快切选项" className="max-h-[52vh] overflow-y-auto overscroll-contain p-1.5">
          {ranked.length === 0 ? (
            <p className="px-3 py-4 text-fs-12 text-[color:var(--ink2)]">没有匹配的命令</p>
          ) : ranked.map((entry, index) => {
            const active = index === boundedIndex;
            const prevKind = index > 0 ? ranked[index - 1]?.kind : null;
            const showHintHeader = index === 0 && entry.kind === "hint" && !query.trim();
            const showCmdHeader = prevKind === "hint" && entry.kind !== "hint" && !query.trim();
            return (
              <div key={entry.key}>
                {showHintHeader && (
                  <p className="px-3 pb-1 pt-1.5 text-fs-11 text-[color:var(--ink2)]">情境下一步</p>
                )}
                {showCmdHeader && (
                  <p className="mt-1 border-t border-[color:var(--rule)] px-3 pb-1 pt-2 text-fs-11 text-[color:var(--ink2)]">全部命令</p>
                )}
                <button
                  type="button"
                  role="option"
                  aria-selected={active}
                  onMouseEnter={() => setActiveIndex(index)}
                  onClick={() => executeItem(entry.key)}
                  className={`flex min-h-11 w-full flex-col items-start gap-0.5 rounded-[8px] border-l-2 px-3 py-2 text-left transition-colors ${
                    active
                      ? "border-l-[color:var(--ink)] bg-[color:var(--hi)] text-[color:var(--ink)]"
                      : "border-l-transparent text-[color:var(--ink2)] hover:bg-[color:var(--hi)]"
                  }`}
                >
                  <span className="block text-fs-15 text-[color:var(--ink)]">{entry.label}</span>
                  <span className="block text-fs-12 text-[color:var(--ink2)]">{entry.description}</span>
                </button>
              </div>
            );
          })}
        </div>
        <div
          className="flex items-center justify-between border-t border-[color:var(--carve)] px-4 py-2 text-fs-11 text-[color:var(--ink2)]"
        >
          <span>↑↓ 选择 · Enter 打开</span>
          <span>Esc 关闭</span>
        </div>
      </div>
    </dialog>
  );
}
