"use client";

import { useEffect, useRef, useState } from "react";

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
}

type PaletteItem = {
  key: string;
  label: string;
  description: string;
  run: () => void;
};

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
}: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  const drawerItem = (key: string, label: string, description: string, name: CommandPaletteDrawer): PaletteItem => ({
    key,
    label,
    description,
    run: () => onOpenDrawer(name),
  });

  const items: PaletteItem[] = [
    {
      key: "new-chat",
      label: "新对话",
      description: "开始一段新的对话",
      run: () => onNewChat(),
    },
    {
      key: "toggle-desk",
      label: deskOpen ? "收起案头" : "打开案头",
      description: `案头当前：${deskOpen ? "已打开" : "已关闭"}`,
      run: () => onToggleDesk(),
    },
    ...conversations.slice(0, 6).map((conversation, index): PaletteItem => ({
      key: `conversation-${conversation.id}`,
      label: conversation.title?.trim() || "未命名对话",
      description: conversation.id === currentConversationId ? "当前对话" : `最近会话 ${index + 1}`,
      run: () => onSelectConversation(conversation.id),
    })),
    drawerItem("drawer-agent", "分身", "打开分身抽屉", "agent"),
    drawerItem("drawer-exchange", "广场", "打开广场抽屉", "exchange"),
    drawerItem("drawer-plaza", "世界", "打开世界抽屉", "plaza"),
    drawerItem("drawer-novel", "书斋", "打开书斋抽屉", "novel"),
    ...(studioAllowed ? [drawerItem("drawer-studio", "工作室", "打开工作室抽屉", "studio")] : []),
    ...(discussAllowed ? [drawerItem("drawer-discuss", "讨论群", "打开讨论群抽屉", "discuss")] : []),
    drawerItem("drawer-settings", "设置", "打开设置抽屉", "settings"),
  ];

  const normalized = query.trim().toLowerCase();
  const filtered = normalized
    ? items.filter(item =>
        item.label.toLowerCase().includes(normalized) || item.description.toLowerCase().includes(normalized))
    : items;
  const boundedIndex = filtered.length ? Math.min(activeIndex, filtered.length - 1) : 0;

  const executeItem = (item: PaletteItem | undefined) => {
    if (!item) return;
    onClose();
    item.run();
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      onClose();
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (!filtered.length) return;
      setActiveIndex((boundedIndex + 1) % filtered.length);
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      if (!filtered.length) return;
      setActiveIndex((boundedIndex - 1 + filtered.length) % filtered.length);
      return;
    }
    if (event.key === "Enter") {
      if (event.nativeEvent?.isComposing || event.nativeEvent?.keyCode === 229) return;
      event.preventDefault();
      executeItem(filtered[boundedIndex] ?? filtered[0]);
    }
  };

  return (
    <div
      className="fixed inset-0 z-[80] flex items-start justify-center bg-[color:var(--scrim)] px-4 pt-[12vh]"
      onClick={onClose}
    >
      <div
        role="dialog" aria-modal="true" aria-label="快切面板"
        className="w-full max-w-[560px] overflow-hidden rounded-[14px] border border-[color:var(--rule)] bg-[color:var(--paper)] text-[color:var(--ink)] shadow-[0_18px_48px_var(--scrim)]"
        onClick={event => event.stopPropagation()}
        onKeyDown={handleKeyDown}
      >
        <div className="border-b border-[color:var(--rule)] px-4 py-3">
          <input
            ref={inputRef}
            value={query}
            onChange={event => {
              setQuery(event.target.value);
              setActiveIndex(0);
            }}
            placeholder="输入命令或搜索对话…"
            aria-label="搜索命令"
            className="w-full bg-transparent text-fs-15 text-[color:var(--ink)] outline-none placeholder:text-[color:var(--ink2)]"
          />
        </div>
        <div role="listbox" aria-label="快切选项" className="max-h-[52vh] overflow-y-auto p-1.5">
          {filtered.length === 0 ? (
            <p className="px-3 py-4 text-fs-12 text-[color:var(--ink2)]">没有匹配的命令</p>
          ) : filtered.map((item, index) => {
            const active = index === boundedIndex;
            return (
              <button
                key={item.key}
                type="button"
                role="option"
                aria-selected={active}
                onMouseEnter={() => setActiveIndex(index)}
                onClick={() => executeItem(item)}
                className={`flex min-h-11 w-full flex-col items-start gap-0.5 rounded-[8px] px-3 py-2 text-left ${
                  active
                    ? "bg-[color:var(--hi)] text-[color:var(--ink)]"
                    : "text-[color:var(--ink2)] hover:bg-[color:var(--hi)]"
                }`}
              >
                <span className="block text-fs-15 text-[color:var(--ink)]">{item.label}</span>
                <span className="block text-fs-12 text-[color:var(--ink2)]">{item.description}</span>
              </button>
            );
          })}
        </div>
        <div className="flex items-center justify-between border-t border-[color:var(--rule)] px-4 py-2 text-fs-11 text-[color:var(--ink2)]">
          <span>↑↓ 选择 · Enter 打开</span>
          <span>Esc 关闭</span>
        </div>
      </div>
    </div>
  );
}
