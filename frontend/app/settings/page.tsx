"use client";

import { Suspense, useState, useEffect } from "react";
import { useSearchParams } from "next/navigation";
import Sidebar from "@/components/Sidebar";
import { Trash2, LogOut } from "lucide-react";
import Glaze from "@/components/Glaze";
import InkLandscape from "@/components/InkLandscape";
import { useTheme } from "@/lib/useTheme";
import { THEMES, getThemeDefinition, type ThemeId } from "@/lib/themes";
import { apiFetch, clearAuth, getUsername, setAuth } from "@/lib/auth";
import { useAccountIdentity } from "@/lib/useAccountIdentity";
import ChatModelSection from "@/components/ChatModelSection";
import LocalWatchSection from "@/components/LocalWatchSection";
import ExternalToolsSection from "@/components/ExternalToolsSection";
import EvolutionMemorySection from "@/components/EvolutionMemorySection";
import { useConfirm, useNotice } from "@/components/ConfirmDialog";

import { API_BASE as API } from "@/lib/config";

function SettingsContent() {
  const sp = useSearchParams();
  const embedded = sp?.get("embed") === "1";
  const username = useAccountIdentity();
  const confirm = useConfirm();
  const notice = useNotice();
  const { appearance, setAppearance, dark, theme, setTheme, solid, effectiveSolid, systemSolid, setSolid } = useTheme();
  const activeTheme = getThemeDefinition(theme);
  const appearanceOptions = [
    { value: "system", label: "跟随系统" },
    { value: "day", label: theme === "default" ? "昼　天青" : "昼　浅色" },
    { value: "night", label: theme === "default" ? "夜　建盏" : "夜　深色" },
  ] as const;
  const [allUsers, setAllUsers] = useState<string[]>([]);
  const [cleared, setCleared] = useState(false);
  const [clearError, setClearError] = useState("");
  const [deleteConfirmation, setDeleteConfirmation] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState("");

  useEffect(() => {
    // /users 端点仅在后端 DEV_MODE=1 时开放；prod 直接 404，前端把列表留空即可。
    apiFetch(`${API}/users`).then(r => r.ok ? r.json() : { users: [] }).then(d => setAllUsers(d.users || [])).catch(() => {});
  }, []);

  const switchUser = async (u: string) => {
    if (u === username || process.env.NODE_ENV === "production") return;
    const response = await fetch(`${API}/auth/test-login`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: u }),
    });
    if (!response.ok) return;
    const data = await response.json();
    setAuth(data.username, data.balance ?? 200);
  };

  const clearHistory = async () => {
    if (!username) return;
    if (!(await confirm({
      body: `确定清空「${username}」的所有聊天记录？此操作不可恢复。`,
      confirmLabel: "清空",
      danger: true,
    }))) return;
    // The account can change while the confirmation dialog is open.
    if (getUsername() !== username) return;
    setClearError("");
    try {
      const response = await apiFetch(`${API}/history`, { method: "DELETE" });
      if (!response.ok) {
        setClearError("清空失败，请重试");
        return;
      }
      setCleared(true);
      setTimeout(() => setCleared(false), 3000);
    } catch {
      setClearError("网络错误，请重试");
    }
  };

  const redirectTop = (path: string) => {
    const target = window.top ?? window;
    try {
      target.location.replace(path);
    } catch {
      window.location.replace(path);
    }
  };

  const logout = async () => {
    if (loggingOut) return;
    setLoggingOut(true);
    setLogoutError("");
    try {
      const response = await apiFetch(
        `${API}/auth/logout`,
        { method: "POST" },
        { redirectOnUnauthorized: false },
      );
      if (response.status === 401) {
        // The server has already rejected this session; there is nothing left
        // to revoke, so remove the stale local identity and show login.
        clearAuth();
        redirectTop("/login?reason=logout");
        return;
      }
      if (!response.ok) {
        setLogoutError("退出失败，会话仍可能有效。请重试。");
        return;
      }
      clearAuth();
      redirectTop("/login?reason=logout");
    } catch {
      setLogoutError("网络错误，退出未完成。请重试。");
    } finally {
      setLoggingOut(false);
    }
  };

  const deleteAccount = async () => {
    if (!username || deleteConfirmation !== username || deleting) return;
    if (!(await confirm({
      body: `将永久删除「${username}」的账号、聊天、画像、匹配、帖子、上传文件、自带模型配置与 Key。确定继续？`,
      confirmLabel: "永久删除",
      danger: true,
    }))) return;
    // The account can change while the confirmation dialog is open.
    if (!username || getUsername() !== username || deleteConfirmation !== username || deleting) return;
    setDeleting(true);
    setDeleteError("");
    try {
      const response = await apiFetch(`${API}/account`, {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirmation: deleteConfirmation }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setDeleteError(data.detail || "删除失败，请重试");
        return;
      }
      if (!data.file_cleanup_complete) {
        await notice({ body: "账号数据已删除，但有媒体文件需要管理员继续清理。" });
        if (getUsername() !== username) return;
      }
      clearAuth();
      redirectTop("/login?reason=deleted");
    } catch {
      setDeleteError("网络错误，请重试");
    } finally {
      setDeleting(false);
    }
  };

  const sectionClass = [
    "grid min-w-0 grid-cols-[160px_minmax(0,1fr)] gap-6 border-t border-[color:var(--carve)] py-6",
    "shadow-[inset_0_1px_0_var(--etch)] mobile:grid-cols-1 mobile:gap-3",
  ].join(" ");
  const headingClass = "text-fs-16.5 tracking-[0.14em] text-balance";

  return (
    <div className={`relative flex h-dvh flex-col overflow-hidden ${!embedded ? "mobile:pb-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]" : ""}`}>
      <InkLandscape variant="page" />
      <div className="relative flex min-h-0 flex-1">
        {!embedded && <Sidebar />}
        <main className="flex min-w-0 flex-1 justify-center overflow-x-hidden overflow-y-auto overscroll-contain p-3 mobile:p-3">
          <Glaze
            variant="panel"
            fur
            className="relative z-[1] box-border min-h-full w-full max-w-[712px] self-start rounded-[18px] px-12 pb-10 pt-8 mobile:px-6 mobile:pb-6 mobile:pt-5"
          >
            <header>
              <h1 className={`mt-[18px] text-balance text-fs-30 tracking-[0.24em]${embedded ? " sr-only" : ""}`}>设置</h1>
              <p className="mt-2 max-w-[65ch] text-fs-15 tracking-[0.04em] text-[color:var(--ink2)] text-pretty">
                账号、外观、模型、外部工具、记忆与数据。
              </p>
            </header>

            <section className={`${sectionClass} mt-7`}>
              <h2 className={headingClass}>当前身份</h2>
              <div className="min-w-0 space-y-3">
                <div className="flex flex-wrap gap-2">
                  {(allUsers.length ? allUsers : username ? [username] : []).map(u => {
                    const active = u === username;
                    return (
                      <button
                        key={u}
                        type="button"
                        aria-current={active ? "true" : undefined}
                        onClick={() => switchUser(u)}
                        className={[
                          "inline-flex min-h-9 items-center gap-2 rounded-[8px] border px-3 py-1",
                          "text-fs-15 transition-colors mobile:h-auto mobile:min-h-10",
                          "mobile:max-w-full mobile:break-all mobile:whitespace-normal",
                          active
                            ? "border-[color:var(--rule2)] bg-[color:var(--tile)] text-[color:var(--ink)]"
                            : "border-[color:var(--rule)] bg-transparent text-[color:var(--ink2)] hover:text-[color:var(--ink)]",
                        ].join(" ")}
                      >
                        {active && <span className="card-glaze-dot" aria-hidden="true" />}
                        <span className="tabular-nums">{u}</span>
                      </button>
                    );
                  })}
                  {!username && <span className="text-fs-12 text-[color:var(--ink2)]">正在加载身份…</span>}
                </div>
                <p className="max-w-[65ch] text-fs-13 leading-[1.85] text-[color:var(--ink2)] text-pretty">
                  当前使用服务端 HttpOnly 会话；开发环境仍可切换测试身份。
                </p>
                <button
                  type="button"
                  onClick={logout}
                  disabled={loggingOut}
                  className={[
                    "btn h-9 px-3.5 text-fs-13 mobile:h-auto mobile:min-h-10",
                    "mobile:max-w-full mobile:break-all mobile:whitespace-normal",
                  ].join(" ")}
                >
                  <LogOut size={14} />{loggingOut ? "正在退出…" : "退出登录并撤销现有会话"}
                </button>
                {logoutError && <p role="alert" className="text-fs-12 text-[color:var(--seal)]">{logoutError}</p>}
              </div>
            </section>

            <section className={sectionClass}>
              <h2 className={headingClass}>外观</h2>
              <div className="min-w-0">
                <div role="radiogroup" aria-label="外观" className="inline-grid max-w-full grid-cols-3 overflow-hidden rounded-[8px] border border-[color:var(--rule2)]"
                  onKeyDown={event => {
                    const currentIndex = appearanceOptions.findIndex(option => option.value === appearance);
                    const nextIndex = event.key === "ArrowRight" || event.key === "ArrowDown" ? (currentIndex + 1) % 3
                      : event.key === "ArrowLeft" || event.key === "ArrowUp" ? (currentIndex + 2) % 3
                      : event.key === "Home" ? 0 : event.key === "End" ? 2 : -1;
                    if (nextIndex < 0) return;
                    event.preventDefault();
                    setAppearance(appearanceOptions[nextIndex].value);
                    (event.currentTarget.querySelectorAll<HTMLButtonElement>('button[role="radio"]')[nextIndex])?.focus();
                  }}>
                  {appearanceOptions.map((option, index) => <button key={option.value} type="button" role="radio"
                    aria-checked={appearance === option.value} tabIndex={appearance === option.value ? 0 : -1}
                    onClick={() => setAppearance(option.value)}
                    className={[
                      "min-h-[38px] whitespace-nowrap px-[18px] text-fs-13 tracking-[0.08em]",
                      "outline-offset-[-3px] transition-colors mobile:min-h-10 mobile:px-2 mobile:tracking-normal",
                    ].join(" ")}
                    style={{ borderLeft: index ? "1px solid var(--rule2)" : undefined, background: appearance === option.value ? "var(--chip)" : "transparent", color: appearance === option.value ? "var(--ink)" : "var(--ink2)", boxShadow: appearance === option.value ? "inset 0 1px 0 var(--lip), inset 0 -1px 0 var(--lipdk)" : undefined }}>
                    {option.label}
                  </button>)}
                </div>
                <p className="mt-2.5 max-w-[65ch] text-fs-13 leading-[1.85] text-[color:var(--ink2)] text-pretty">
                  {theme === "default"
                    ? "白天是汝窑的天青，夜里是建盏的黑釉。选择会记在这台设备上。"
                    : `当前画境：${activeTheme.label}（${activeTheme.subtitle}）。选择会记在这台设备上。`}
                </p>
                <div className="mt-3.5 border-t border-[color:var(--carve)] pt-3.5 shadow-[inset_0_1px_0_var(--etch)]">
                  <h3 className="text-fs-13 tracking-[0.08em] text-[color:var(--ink2)]">主题画境</h3>
                  <div role="radiogroup" aria-label="主题画境" className="mt-2.5 grid grid-cols-3 gap-2.5 max-sm:grid-cols-2"
                    onKeyDown={event => {
                      const currentIndex = THEMES.findIndex(item => item.id === theme);
                      const nextIndex = event.key === "ArrowRight" || event.key === "ArrowDown" ? (currentIndex + 1) % THEMES.length
                        : event.key === "ArrowLeft" || event.key === "ArrowUp" ? (currentIndex + THEMES.length - 1) % THEMES.length
                        : event.key === "Home" ? 0 : event.key === "End" ? THEMES.length - 1 : -1;
                      if (nextIndex < 0) return;
                      event.preventDefault();
                      const nextTheme: ThemeId = THEMES[nextIndex].id;
                      setTheme(nextTheme);
                      (event.currentTarget.querySelectorAll<HTMLButtonElement>('button[role="radio"]')[nextIndex])?.focus();
                    }}>
                    {THEMES.map(item => {
                      const selected = theme === item.id;
                      const paper = dark ? item.darkPaper : item.lightPaper;
                      const accent = dark ? item.darkAccent : item.lightAccent;
                      return (
                        <button key={item.id} type="button" role="radio" aria-checked={selected} tabIndex={selected ? 0 : -1}
                          onClick={() => setTheme(item.id)}
                          className={[
                            "min-w-0 w-full overflow-hidden rounded-[10px] border bg-[color:var(--tile)]",
                            "text-left outline-offset-[-3px] transition-colors",
                            selected ? "border-[color:var(--ink)]" : "border-[color:var(--rule2)]",
                          ].join(" ")}>
                          <div className="relative aspect-[16/10] w-full overflow-hidden" aria-hidden="true"
                            style={item.id === "default" ? { background: `linear-gradient(180deg, ${paper} 0%, ${paper} 60%, ${accent} 100%)` } : undefined}>
                            {item.id === "default" ? (
                              <>
                                <span aria-hidden="true" className="absolute inset-x-0 bottom-0 h-[58%]"
                                  style={{ background: accent, opacity: 0.34, clipPath: "polygon(0 72%, 16% 44%, 32% 60%, 50% 26%, 68% 54%, 84% 36%, 100% 58%, 100% 100%, 0 100%)" }} />
                                <span aria-hidden="true" className="absolute inset-x-0 bottom-0 h-[36%]"
                                  style={{ background: accent, opacity: 0.6, clipPath: "polygon(0 64%, 14% 46%, 30% 68%, 48% 40%, 64% 64%, 82% 48%, 100% 70%, 100% 100%, 0 100%)" }} />
                              </>
                            ) : (
                              /* eslint-disable-next-line @next/next/no-img-element */
                              <img src={dark ? item.darkPreview! : item.lightPreview!} alt="" loading="lazy" className="h-full w-full object-cover" />
                            )}
                            {selected && <span aria-hidden="true" className="absolute right-2 top-2 z-[1] h-2 w-2 rounded-full bg-[color:var(--seal)]" />}
                          </div>
                          <div className="flex items-center justify-between gap-2 px-2.5 py-2">
                            <span className="truncate text-fs-12 text-[color:var(--ink)]">{item.label}</span>
                            <span className="flex shrink-0 items-center gap-1">
                              <span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 rounded-full border border-[color:var(--rule2)]"
                                style={{ background: paper }} />
                              <span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 rounded-full border border-[color:var(--rule2)]"
                                style={{ background: accent }} />
                            </span>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                  <p className="mt-2.5 max-w-[65ch] text-fs-12 leading-[1.85] text-[color:var(--ink2)] text-pretty">
                    点选即刻切换配色与背景；开启下方「素瓷」可隐藏壁纸并切回纯色底。
                  </p>
                </div>
                <div className="mt-3.5 border-t border-[color:var(--carve)] pt-3.5 shadow-[inset_0_1px_0_var(--etch)]">
                  <div className="flex items-center justify-between gap-4">
                    <span id="solid-name" className="text-fs-15 tracking-[0.06em]">素瓷（减少透明度）</span>
                    <button type="button" role="switch" aria-checked={effectiveSolid} aria-labelledby="solid-name" aria-describedby="solid-note" disabled={systemSolid}
                      onClick={() => setSolid(!solid)} className="relative flex h-10 w-11 shrink-0 items-center justify-center rounded-[12px] disabled:cursor-default">
                      <span
                        aria-hidden="true"
                        className={[
                          "relative block h-6 w-11 rounded-full border border-[color:var(--rule2)]",
                          "shadow-[inset_0_1px_2px_var(--pool)] transition-colors",
                        ].join(" ")}
                        style={{ background: effectiveSolid ? "var(--btn)" : "transparent" }}
                      >
                        <span className="absolute left-[3px] top-[3px] h-4 w-4 rounded-full transition-transform"
                          style={{ transform: effectiveSolid ? "translateX(20px)" : "translateX(0)", background: effectiveSolid ? "var(--btnink)" : "var(--ink2)" }} />
                      </span>
                    </button>
                  </div>
                  <p id="solid-note" className="mt-1.5 max-w-[65ch] text-fs-13 leading-[1.85] text-[color:var(--ink2)] text-pretty">
                    关掉透明与模糊，界面改用不透明的底色，文字看得更清楚。
                    {systemSolid && "系统已开启减少透明度或增强对比度，素瓷由系统接管。"}
                  </p>
                </div>
              </div>
            </section>

            <ChatModelSection key={`chat-model:${username}`} username={username} sectionClass={sectionClass} headingClass={headingClass} />

            <LocalWatchSection key={`local-watch:${username}`} username={username} sectionClass={sectionClass} headingClass={headingClass} />

            <ExternalToolsSection key={`external-tools:${username}`} username={username} sectionClass={sectionClass} headingClass={headingClass} />

            <EvolutionMemorySection key={`evolution-memory:${username}`} username={username} sectionClass={sectionClass} headingClass={headingClass} />

            <section className={sectionClass}>
              <h2 className={headingClass}>数据管理</h2>
              <div className="min-w-0">
                <button onClick={clearHistory} disabled={!username}
                  className="btn btn-danger min-h-10 max-w-full justify-start px-0 text-fs-13 mobile:h-auto mobile:break-all mobile:whitespace-normal">
                  <Trash2 size={14} />{username ? `清空「${username}」的所有聊天记录` : "正在加载身份…"}
                </button>
                {cleared && <p className="text-fs-12 text-[color:var(--ink)]">已清空</p>}
                {clearError && <p role="alert" className="text-fs-12 text-[color:var(--seal)]">{clearError}</p>}
                <div className="mt-[22px] space-y-2 border-t border-[color:var(--carve)] pt-[18px] shadow-[inset_0_1px_0_var(--etch)]">
                  <p className="text-fs-15 tracking-[0.06em] text-[color:var(--seal)]">永久删除账号</p>
                  <label htmlFor="delete-confirmation" className="block max-w-[65ch] text-fs-13 leading-[1.85] text-[color:var(--ink2)] text-pretty">
                    {username ? <>输入当前用户名 <span className="readout break-all text-[color:var(--ink)]">{username}</span> 确认。此操作不可恢复。</> : "正在加载身份，加载完成后才能删除账号。"}
                  </label>
                  <input id="delete-confirmation" value={deleteConfirmation} onChange={event => setDeleteConfirmation(event.target.value)}
                    placeholder={username || "正在加载身份…"} disabled={!username}
                    className="h-[42px] w-full max-w-[360px] rounded-[8px] border border-[color:var(--rule2)] bg-[color:var(--mount)] px-3 text-fs-16.5 shadow-[inset_0_1px_2px_var(--pool)] outline-none placeholder:text-[color:var(--ink2)] focus:border-[color:var(--ink)]" />
                  <button onClick={deleteAccount} disabled={!username || deleteConfirmation !== username || deleting}
                    className="btn btn-danger min-h-10 max-w-full px-0 mobile:h-auto mobile:whitespace-normal">
                    <Trash2 size={14} />{deleting ? "正在删除…" : "永久删除账号及全部数据"}
                  </button>
                  {deleteError && <p role="alert" className="text-fs-12 text-[color:var(--seal)]">{deleteError}</p>}
                </div>
              </div>
            </section>

            <section className={`${sectionClass} border-b`}>
              <h2 className={headingClass}>关于</h2>
              <div className="max-w-[65ch] space-y-1 text-fs-13 leading-[1.85] text-[color:var(--ink2)] text-pretty">
                <p>Chloe AI 助理（内测版）</p>
                <p>账号数据保存在部署服务器的 SQLite 与 uploads 目录</p>
              </div>
            </section>
          </Glaze>
        </main>
      </div>
    </div>
  );
}

export default function SettingsPage() {
  return (
    <Suspense fallback={null}>
      <SettingsContent />
    </Suspense>
  );
}
