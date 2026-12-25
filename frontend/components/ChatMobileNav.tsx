"use client";

import { useEffect, useState } from "react";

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
  onSheetOpenChange?: (open: boolean) => void;
  registerSheetClose?: (close: (() => void) | null) => void;
}

type MobileTab = "chat" | "agent" | "create" | "world" | "settings";
type SheetTab = "agent" | "create" | "world" | "settings";

const SHEET_ID = "chat-mobile-nav-sheet";

function itemClassName(active: boolean) {
  return `flex min-h-11 w-full items-center gap-3 rounded-[10px] border px-3 py-2 text-left ${
    active
      ? "border-[color:var(--ink)] bg-[color:var(--slip)]"
      : "border-[color:var(--rule)] hover:bg-[color:var(--slip)]"
  }`;
}

export default function ChatMobileNav({
  onChatClick,
  onAgentClick,
  agentActive,
  onExchangeClick,
  exchangeActive,
  onPlazaClick,
  plazaActive,
  worldTab,
  onSettingsClick,
  settingsActive,
  settingsTab,
  onDeskClick,
  deskActive,
  onNovelClick,
  novelActive,
  onStudioClick,
  studioActive,
  studioAccessAllowed,
  onDiscussClick,
  discussActive,
  discussAccessAllowed,
  onSheetOpenChange,
  registerSheetClose,
}: ChatMobileNavProps) {
  const [sheet, setSheet] = useState<SheetTab | null>(null);
  const sheetOpen = sheet !== null;

  useEffect(() => {
    if (sheet === null) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setSheet(null);
      }
    };
    if (typeof window !== "undefined") window.addEventListener("keydown", onKeyDown);
    if (typeof document !== "undefined") document.addEventListener("keydown", onKeyDown);
    return () => {
      if (typeof window !== "undefined") window.removeEventListener("keydown", onKeyDown);
      if (typeof document !== "undefined") document.removeEventListener("keydown", onKeyDown);
    };
  }, [sheet]);

  useEffect(() => {
    onSheetOpenChange?.(sheetOpen);
  }, [sheetOpen, onSheetOpenChange]);

  useEffect(() => {
    if (!registerSheetClose) return;
    registerSheetClose(() => setSheet(null));
    return () => registerSheetClose(null);
  }, [registerSheetClose]);

  const collapse = () => setSheet(null);

  const selectItem = (action: () => void) => {
    setSheet(null);
    action();
  };

  const handleTabClick = (key: MobileTab) => {
    if (key === "chat") {
      setSheet(null);
      onChatClick();
      return;
    }
    setSheet(current => (current === key ? null : key));
  };

  const anyDrawerOpen = agentActive || exchangeActive || plazaActive || settingsActive
    || deskActive || novelActive || studioActive || discussActive;
  const chatCurrent = sheet === null && !anyDrawerOpen;
  const agentTabActive = agentActive || exchangeActive || sheet === "agent";
  const createTabActive = deskActive || novelActive || studioActive || discussActive || sheet === "create";
  const worldTabActive = plazaActive || sheet === "world";
  const settingsTabActive = settingsActive || sheet === "settings";

  const sheetTitle = sheet === "agent" ? "分身与广场"
    : sheet === "create" ? "创作与案头"
      : sheet === "world" ? "世界与匹配"
        : sheet === "settings" ? "设置与账户"
          : "";

  return (
    <>
      {sheet !== null && (
        <section
          id={SHEET_ID}
          aria-label="快捷导航"
          className="fixed inset-x-0 bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))] z-[69] max-h-[46dvh] overflow-y-auto rounded-t-[16px] border-t border-[color:var(--rim)] bg-[color:var(--glass2)] px-3.5 py-3 shadow-[0_-12px_28px_-18px_var(--drop)] md:hidden"
          style={{ backdropFilter: "var(--bd-strong)", WebkitBackdropFilter: "var(--bd-strong)" }}
        >
          <div className="flex items-center justify-between border-b border-[color:var(--rule)] pb-2">
            <h2 className="text-fs-15 text-[color:var(--ink)]">{sheetTitle}</h2>
            <button
              type="button"
              aria-label="收起快捷导航"
              onClick={collapse}
              className="min-h-10 min-w-10 rounded-full border border-[color:var(--rule)] px-3 text-fs-12 text-[color:var(--ink2)] hover:text-[color:var(--ink)]"
            >
              收起
            </button>
          </div>
          {sheet === "agent" && (
            <div className="mt-2 flex flex-col gap-1.5">
              <button
                type="button"
                aria-controls="agent-drawer"
                aria-current={agentActive ? "true" : undefined}
                onClick={() => selectItem(() => onAgentClick())}
                className={itemClassName(agentActive)}
              >
                <span aria-hidden="true" className={`h-4 w-[2px] shrink-0 rounded-full ${agentActive ? "bg-[color:var(--seal)]" : "bg-transparent"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-fs-15 text-[color:var(--ink)]">我的分身</span>
                  <span className="block text-fs-12 text-[color:var(--ink2)]">查看并调整分身设定与记忆</span>
                </span>
              </button>
              <button
                type="button"
                aria-controls="exchange-drawer"
                aria-current={exchangeActive ? "true" : undefined}
                onClick={() => selectItem(() => onExchangeClick())}
                className={itemClassName(exchangeActive)}
              >
                <span aria-hidden="true" className={`h-4 w-[2px] shrink-0 rounded-full ${exchangeActive ? "bg-[color:var(--seal)]" : "bg-transparent"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-fs-15 text-[color:var(--ink)]">分身广场</span>
                  <span className="block text-fs-12 text-[color:var(--ink2)]">浏览公开分身与交流记录</span>
                </span>
              </button>
            </div>
          )}
          {sheet === "create" && (
            <div className="mt-2 flex flex-col gap-1.5">
              <button
                type="button"
                aria-current={deskActive ? "true" : undefined}
                onClick={() => selectItem(() => onDeskClick())}
                className={itemClassName(deskActive)}
              >
                <span aria-hidden="true" className={`h-4 w-[2px] shrink-0 rounded-full ${deskActive ? "bg-[color:var(--seal)]" : "bg-transparent"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-fs-15 text-[color:var(--ink)]">案头</span>
                  <span className="block text-fs-12 text-[color:var(--ink2)]">并排查看作品进度与分集</span>
                </span>
              </button>
              <button
                type="button"
                aria-controls="novel-drawer"
                aria-current={novelActive ? "true" : undefined}
                onClick={() => selectItem(() => onNovelClick())}
                className={itemClassName(novelActive)}
              >
                <span aria-hidden="true" className={`h-4 w-[2px] shrink-0 rounded-full ${novelActive ? "bg-[color:var(--seal)]" : "bg-transparent"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-fs-15 text-[color:var(--ink)]">书斋</span>
                  <span className="block text-fs-12 text-[color:var(--ink2)]">管理长篇设定、细纲与章节</span>
                </span>
              </button>
              {studioAccessAllowed === true && (
                <button
                  type="button"
                  aria-controls="studio-drawer"
                  aria-current={studioActive ? "true" : undefined}
                  onClick={() => selectItem(() => onStudioClick())}
                  className={itemClassName(studioActive)}
                >
                  <span aria-hidden="true" className={`h-4 w-[2px] shrink-0 rounded-full ${studioActive ? "bg-[color:var(--seal)]" : "bg-transparent"}`} />
                  <span className="min-w-0 flex-1">
                    <span className="block text-fs-15 text-[color:var(--ink)]">工作室</span>
                    <span className="block text-fs-12 text-[color:var(--ink2)]">进入短片拆解、分镜与成片</span>
                  </span>
                </button>
              )}
              {discussAccessAllowed === true && (
                <button
                  type="button"
                  aria-controls="discuss-drawer"
                  aria-current={discussActive ? "true" : undefined}
                  onClick={() => selectItem(() => onDiscussClick())}
                  className={itemClassName(discussActive)}
                >
                  <span aria-hidden="true" className={`h-4 w-[2px] shrink-0 rounded-full ${discussActive ? "bg-[color:var(--seal)]" : "bg-transparent"}`} />
                  <span className="min-w-0 flex-1">
                    <span className="block text-fs-15 text-[color:var(--ink)]">讨论群</span>
                    <span className="block text-fs-12 text-[color:var(--ink2)]">协作推演与任务分工</span>
                  </span>
                </button>
              )}
            </div>
          )}
          {sheet === "world" && (
            <div className="mt-2 flex flex-col gap-1.5">
              <button
                type="button"
                aria-current={plazaActive && worldTab === "plaza" ? "true" : undefined}
                onClick={() => selectItem(() => onPlazaClick("plaza"))}
                className={itemClassName(plazaActive && worldTab === "plaza")}
              >
                <span aria-hidden="true" className={`h-4 w-[2px] shrink-0 rounded-full ${plazaActive && worldTab === "plaza" ? "bg-[color:var(--seal)]" : "bg-transparent"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-fs-15 text-[color:var(--ink)]">热点与帖子</span>
                  <span className="block text-fs-12 text-[color:var(--ink2)]">查看世界动态与话题</span>
                </span>
              </button>
              <button
                type="button"
                aria-current={plazaActive && worldTab === "match" ? "true" : undefined}
                onClick={() => selectItem(() => onPlazaClick("match"))}
                className={itemClassName(plazaActive && worldTab === "match")}
              >
                <span aria-hidden="true" className={`h-4 w-[2px] shrink-0 rounded-full ${plazaActive && worldTab === "match" ? "bg-[color:var(--seal)]" : "bg-transparent"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-fs-15 text-[color:var(--ink)]">匹配</span>
                  <span className="block text-fs-12 text-[color:var(--ink2)]">发现契合的话题与好友</span>
                </span>
              </button>
            </div>
          )}
          {sheet === "settings" && (
            <div className="mt-2 flex flex-col gap-1.5">
              <button
                type="button"
                aria-current={settingsActive && settingsTab === "settings" ? "true" : undefined}
                onClick={() => selectItem(() => onSettingsClick("settings"))}
                className={itemClassName(settingsActive && settingsTab === "settings")}
              >
                <span aria-hidden="true" className={`h-4 w-[2px] shrink-0 rounded-full ${settingsActive && settingsTab === "settings" ? "bg-[color:var(--seal)]" : "bg-transparent"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-fs-15 text-[color:var(--ink)]">设置</span>
                  <span className="block text-fs-12 text-[color:var(--ink2)]">模型偏好、提醒与外观</span>
                </span>
              </button>
              <button
                type="button"
                aria-current={settingsActive && settingsTab === "profile" ? "true" : undefined}
                onClick={() => selectItem(() => onSettingsClick("profile"))}
                className={itemClassName(settingsActive && settingsTab === "profile")}
              >
                <span aria-hidden="true" className={`h-4 w-[2px] shrink-0 rounded-full ${settingsActive && settingsTab === "profile" ? "bg-[color:var(--seal)]" : "bg-transparent"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-fs-15 text-[color:var(--ink)]">账户</span>
                  <span className="block text-fs-12 text-[color:var(--ink2)]">查看资料与账号管理</span>
                </span>
              </button>
            </div>
          )}
        </section>
      )}
      {sheet !== null && (
        <div
          className="fixed inset-0 z-[68] md:hidden"
          aria-hidden="true"
          onClick={collapse}
        />
      )}
      <nav
        aria-label="主导航"
        className="mobile-tabbar fixed inset-x-0 bottom-0 z-[70] flex h-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))] items-start border-t border-[color:var(--carve)] bg-[color:var(--glass2)] pb-[env(safe-area-inset-bottom)] md:hidden"
        style={{ backdropFilter: "var(--bd-strong)", WebkitBackdropFilter: "var(--bd-strong)" }}
      >
        <button
          type="button"
          data-mobile-tab="chat"
          aria-current={chatCurrent ? "page" : undefined}
          onClick={() => handleTabClick("chat")}
          className={`flex h-[var(--tabbar-h)] min-h-11 min-w-0 flex-1 flex-col items-center justify-center gap-1 whitespace-nowrap px-1 text-fs-13 tracking-[.1em] ${
            chatCurrent ? "text-[color:var(--ink)]" : "text-[color:var(--ink2)] hover:text-[color:var(--ink)]"
          }`}
        >
          <span
            aria-hidden="true"
            className={`h-[1.5px] w-4 rounded-full ${chatCurrent ? "bg-[color:var(--seal)]" : "bg-transparent"}`}
          />
          <span>对话</span>
        </button>
        <button
          type="button"
          data-mobile-tab="agent"
          aria-expanded={sheet === "agent"}
          aria-controls={sheet === "agent" ? SHEET_ID : undefined}
          onClick={() => handleTabClick("agent")}
          className={`flex h-[var(--tabbar-h)] min-h-11 min-w-0 flex-1 flex-col items-center justify-center gap-1 whitespace-nowrap px-1 text-fs-13 tracking-[.1em] ${
            agentTabActive ? "text-[color:var(--ink)]" : "text-[color:var(--ink2)] hover:text-[color:var(--ink)]"
          }`}
        >
          <span
            aria-hidden="true"
            className={`h-[1.5px] w-4 rounded-full ${agentTabActive ? "bg-[color:var(--seal)]" : "bg-transparent"}`}
          />
          <span>分身</span>
        </button>
        <button
          type="button"
          data-mobile-tab="create"
          aria-expanded={sheet === "create"}
          aria-controls={sheet === "create" ? SHEET_ID : undefined}
          onClick={() => handleTabClick("create")}
          className={`flex h-[var(--tabbar-h)] min-h-11 min-w-0 flex-1 flex-col items-center justify-center gap-1 whitespace-nowrap px-1 text-fs-13 tracking-[.1em] ${
            createTabActive ? "text-[color:var(--ink)]" : "text-[color:var(--ink2)] hover:text-[color:var(--ink)]"
          }`}
        >
          <span
            aria-hidden="true"
            className={`h-[1.5px] w-4 rounded-full ${createTabActive ? "bg-[color:var(--seal)]" : "bg-transparent"}`}
          />
          <span>创作</span>
        </button>
        <button
          type="button"
          data-mobile-tab="world"
          aria-expanded={sheet === "world"}
          aria-controls={sheet === "world" ? SHEET_ID : undefined}
          onClick={() => handleTabClick("world")}
          className={`flex h-[var(--tabbar-h)] min-h-11 min-w-0 flex-1 flex-col items-center justify-center gap-1 whitespace-nowrap px-1 text-fs-13 tracking-[.1em] ${
            worldTabActive ? "text-[color:var(--ink)]" : "text-[color:var(--ink2)] hover:text-[color:var(--ink)]"
          }`}
        >
          <span
            aria-hidden="true"
            className={`h-[1.5px] w-4 rounded-full ${worldTabActive ? "bg-[color:var(--seal)]" : "bg-transparent"}`}
          />
          <span>世界</span>
        </button>
        <button
          type="button"
          data-mobile-tab="settings"
          aria-expanded={sheet === "settings"}
          aria-controls={sheet === "settings" ? SHEET_ID : undefined}
          onClick={() => handleTabClick("settings")}
          className={`flex h-[var(--tabbar-h)] min-h-11 min-w-0 flex-1 flex-col items-center justify-center gap-1 whitespace-nowrap px-1 text-fs-13 tracking-[.1em] ${
            settingsTabActive ? "text-[color:var(--ink)]" : "text-[color:var(--ink2)] hover:text-[color:var(--ink)]"
          }`}
        >
          <span
            aria-hidden="true"
            className={`h-[1.5px] w-4 rounded-full ${settingsTabActive ? "bg-[color:var(--seal)]" : "bg-transparent"}`}
          />
          <span>设置</span>
        </button>
      </nav>
    </>
  );
}
