"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useAccountRequest } from "@/lib/useAccountIdentity";
import { useConfirm } from "@/components/ConfirmDialog";
import { formatBeijingDateTime } from "@/lib/beijingTime";
import {
  approveExternalTool,
  createExternalServer,
  deleteExternalServer,
  discoverExternalServerTools,
  externalAuthTypeLabel,
  externalServerStatusInfo,
  externalToolRiskBadge,
  externalToolStatusInfo,
  externalToolsErrorMessage,
  isExternalToolsUnavailableError,
  listExternalServerTools,
  listExternalServers,
  updateExternalServer,
  validateAuthHeaderName,
  validateExternalMcpUrl,
  type BadgeTone,
  type ExternalAuthType,
  type ExternalDiscoverResult,
  type ExternalMcpServer,
  type ExternalMcpTool,
} from "@/lib/externalTools";

const inputClass = [
  "h-[42px] w-full rounded-[8px] border border-[color:var(--rule2)] bg-[color:var(--mount)] px-3",
  "text-fs-15 shadow-[inset_0_1px_2px_var(--pool)] outline-none placeholder:text-[color:var(--ink2)]",
  "transition-colors focus:border-[color:var(--ink)] disabled:opacity-50",
].join(" ");
const noteClass = "max-w-[65ch] text-fs-13 leading-[1.85] text-[color:var(--ink2)] text-pretty";
const buttonClass = "btn min-h-10 px-3 text-fs-13 disabled:opacity-50";

const AUTH_OPTIONS: readonly { value: ExternalAuthType; label: string }[] = [
  { value: "none", label: "无需鉴权" },
  { value: "bearer", label: "Bearer 令牌" },
  { value: "api_key_header", label: "自定义请求头" },
];

function statusToneClass(tone: BadgeTone): string {
  if (tone === "danger") return "text-[color:var(--seal)]";
  if (tone === "amber") return "text-[color:var(--ink)]";
  return "text-[color:var(--ink2)]";
}

function formatIsoTime(value: string | null | undefined): string {
  if (!value) return "";
  const normalized = /[zZ]$|[+-]\d\d:\d\d$/.test(value) ? value : `${value.replace(" ", "T")}Z`;
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? "" : formatBeijingDateTime(date, true);
}

export default function ExternalToolsSection({
  username,
  sectionClass,
  headingClass,
}: {
  username: string;
  sectionClass: string;
  headingClass: string;
}) {
  const [servers, setServers] = useState<ExternalMcpServer[]>([]);
  const [toolsByServer, setToolsByServer] = useState<Record<string, ExternalMcpTool[]>>({});
  const [expandedServers, setExpandedServers] = useState<Record<string, boolean>>({});
  const [loadingTools, setLoadingTools] = useState<Record<string, boolean>>({});
  const [discoverNotices, setDiscoverNotices] = useState<Record<string, ExternalDiscoverResult>>({});
  const [available, setAvailable] = useState(true);
  const [loading, setLoading] = useState(true);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [formOpen, setFormOpen] = useState(false);
  const [editingServer, setEditingServer] = useState<ExternalMcpServer | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [endpointUrl, setEndpointUrl] = useState("");
  const [authType, setAuthType] = useState<ExternalAuthType>("none");
  const [authHeaderName, setAuthHeaderName] = useState("");
  const credentialInputRef = useRef<HTMLInputElement>(null);

  const { beginRequest: beginRead } = useAccountRequest(username);
  const { beginRequest: beginMutation } = useAccountRequest(username);
  const confirm = useConfirm();

  const clearCredentialInput = useCallback(() => {
    if (credentialInputRef.current) credentialInputRef.current.value = "";
  }, []);

  useEffect(() => {
    return () => {
      clearCredentialInput();
    };
  }, [clearCredentialInput]);

  const refreshServers = useCallback(async () => {
    const request = beginRead();
    if (!request) {
      setLoading(false);
      return;
    }
    try {
      const nextServers = await listExternalServers(request.signal);
      if (!request.isCurrent()) return;
      setServers(nextServers);
      setAvailable(true);
    } catch (cause) {
      if (!request.isCurrent()) return;
      if (isExternalToolsUnavailableError(cause)) {
        setAvailable(false);
        setServers([]);
        setError("");
      } else {
        setError(externalToolsErrorMessage(cause, "无法加载外部工具列表，请稍后重试"));
      }
    } finally {
      if (request.isCurrent()) setLoading(false);
    }
  }, [beginRead]);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (cancelled) return;
      setServers([]);
      setToolsByServer({});
      setExpandedServers({});
      setLoadingTools({});
      setDiscoverNotices({});
      setAvailable(true);
      setLoading(true);
      setBusyKey(null);
      setError("");
      setSuccess("");
      setFormOpen(false);
      setEditingServer(null);
      setDisplayName("");
      setEndpointUrl("");
      setAuthType("none");
      setAuthHeaderName("");
      clearCredentialInput();
      void refreshServers();
    });
    return () => {
      cancelled = true;
    };
  }, [clearCredentialInput, refreshServers, username]);

  const busy = busyKey !== null;
  const disabled = loading || busy || !username || !available;

  const openCreateForm = () => {
    setEditingServer(null);
    setDisplayName("");
    setEndpointUrl("");
    setAuthType("none");
    setAuthHeaderName("");
    clearCredentialInput();
    setError("");
    setSuccess("");
    setFormOpen(true);
  };

  const openEditForm = (server: ExternalMcpServer) => {
    setEditingServer(server);
    setDisplayName(server.display_name);
    setEndpointUrl(server.endpoint_url);
    setAuthType(server.auth_type);
    setAuthHeaderName(server.auth_header_name ?? "");
    clearCredentialInput();
    setError("");
    setSuccess("");
    setFormOpen(true);
  };

  const closeForm = () => {
    setFormOpen(false);
    setEditingServer(null);
    clearCredentialInput();
  };

  const handleSaveServer = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (disabled) return;
    setError("");
    setSuccess("");

    const cleanName = displayName.trim();
    if (!cleanName || cleanName.length > 64) {
      setError("请填写 1 至 64 字的服务名称");
      return;
    }
    const urlCheck = validateExternalMcpUrl(endpointUrl);
    if (!urlCheck.ok) {
      setError(urlCheck.error);
      return;
    }
    let normalizedHeader: string | null = null;
    if (authType === "api_key_header") {
      const hdrCheck = validateAuthHeaderName(authHeaderName);
      if (!hdrCheck.ok) {
        setError(hdrCheck.error);
        return;
      }
      normalizedHeader = hdrCheck.normalized;
    }

    const rawCredential = (credentialInputRef.current?.value ?? "").trim();
    if (!editingServer) {
      if (authType !== "none" && !rawCredential) {
        setError("当前鉴权方式需要填写访问密钥");
        return;
      }
    } else {
      const urlOrAuthChanged =
        urlCheck.normalized !== editingServer.endpoint_url ||
        authType !== editingServer.auth_type ||
        (normalizedHeader ?? null) !== (editingServer.auth_header_name ?? null);
      if (authType !== "none" && !rawCredential && (urlOrAuthChanged || !editingServer.has_credential || editingServer.status === "needs_reentry")) {
        setError("更改服务地址或鉴权方式，或密钥已失效时，须重新填写访问密钥");
        return;
      }
    }

    const request = beginMutation();
    if (!request) return;
    setBusyKey("save-server");
    try {
      if (!editingServer) {
        const created = await createExternalServer(
          {
            display_name: cleanName,
            endpoint_url: urlCheck.normalized,
            auth_type: authType,
            auth_header_name: normalizedHeader,
            credential: authType === "none" ? null : rawCredential,
          },
          request.signal,
        );
        if (!request.isCurrent()) return;
        setServers(prev => [...prev, created]);
        setSuccess(`已添加「${created.display_name}」，可点击「发现能力」同步可用工具。`);
      } else {
        const updated = await updateExternalServer(
          editingServer.id,
          {
            display_name: cleanName,
            endpoint_url: urlCheck.normalized,
            auth_type: authType,
            auth_header_name: normalizedHeader,
            ...(authType !== "none" && rawCredential ? { credential: rawCredential } : {}),
          },
          request.signal,
        );
        if (!request.isCurrent()) return;
        setServers(prev => prev.map(item => (item.id === updated.id ? updated : item)));
        setSuccess(`已保存「${updated.display_name}」的连接配置。`);
      }
      clearCredentialInput();
      setFormOpen(false);
      setEditingServer(null);
    } catch (cause) {
      if (!request.isCurrent()) return;
      if (isExternalToolsUnavailableError(cause)) {
        setAvailable(false);
        setError("");
      } else {
        setError(externalToolsErrorMessage(cause));
      }
    } finally {
      if (request.isCurrent()) setBusyKey(null);
    }
  };

  const handleToggleServer = async (server: ExternalMcpServer) => {
    if (disabled) return;
    const request = beginMutation();
    if (!request) return;
    setBusyKey(`toggle:${server.id}`);
    setError("");
    setSuccess("");
    try {
      const updated = await updateExternalServer(
        server.id,
        { enabled: !server.enabled },
        request.signal,
      );
      if (!request.isCurrent()) return;
      setServers(prev => prev.map(item => (item.id === updated.id ? updated : item)));
      setSuccess(updated.enabled ? `已启用「${updated.display_name}」` : `已停用「${updated.display_name}」`);
    } catch (cause) {
      if (!request.isCurrent()) return;
      setError(externalToolsErrorMessage(cause));
    } finally {
      if (request.isCurrent()) setBusyKey(null);
    }
  };

  const handleDeleteServer = async (server: ExternalMcpServer) => {
    if (disabled) return;
    const accepted = await confirm({
      body: `确定删除外部服务「${server.display_name}」？已保存的密钥与已同步的工具列表也会一并清除，待确认操作卡将失效。`,
      confirmLabel: "删除",
      danger: true,
    });
    if (!accepted || disabled) return;
    const request = beginMutation();
    if (!request) return;
    setBusyKey(`delete:${server.id}`);
    setError("");
    setSuccess("");
    try {
      await deleteExternalServer(server.id, request.signal);
      if (!request.isCurrent()) return;
      setServers(prev => prev.filter(item => item.id !== server.id));
      setToolsByServer(prev => {
        const next = { ...prev };
        delete next[server.id];
        return next;
      });
      setExpandedServers(prev => {
        const next = { ...prev };
        delete next[server.id];
        return next;
      });
      setDiscoverNotices(prev => {
        const next = { ...prev };
        delete next[server.id];
        return next;
      });
      if (editingServer?.id === server.id) closeForm();
      setSuccess(`已删除「${server.display_name}」`);
    } catch (cause) {
      if (!request.isCurrent()) return;
      setError(externalToolsErrorMessage(cause));
    } finally {
      if (request.isCurrent()) setBusyKey(null);
    }
  };

  const handleToggleToolsPanel = async (server: ExternalMcpServer) => {
    if (!username || !available) return;
    const isExpanded = Boolean(expandedServers[server.id]);
    if (isExpanded) {
      setExpandedServers(prev => ({ ...prev, [server.id]: false }));
      return;
    }
    setExpandedServers(prev => ({ ...prev, [server.id]: true }));
    if (toolsByServer[server.id]) return;

    const request = beginRead();
    if (!request) return;
    setLoadingTools(prev => ({ ...prev, [server.id]: true }));
    try {
      const tools = await listExternalServerTools(server.id, request.signal);
      if (!request.isCurrent()) return;
      setToolsByServer(prev => ({ ...prev, [server.id]: tools }));
    } catch (cause) {
      if (!request.isCurrent()) return;
      if (isExternalToolsUnavailableError(cause)) {
        setAvailable(false);
        setError("");
      } else {
        setError(externalToolsErrorMessage(cause, "暂时无法读取该服务的能力列表"));
      }
    } finally {
      if (request.isCurrent()) {
        setLoadingTools(prev => ({ ...prev, [server.id]: false }));
      }
    }
  };

  const handleDiscover = async (server: ExternalMcpServer) => {
    if (disabled) return;
    const request = beginMutation();
    if (!request) return;
    setBusyKey(`discover:${server.id}`);
    setError("");
    setSuccess("");
    try {
      const result = await discoverExternalServerTools(server.id, request.signal);
      if (!request.isCurrent()) return;
      setToolsByServer(prev => ({ ...prev, [server.id]: result.tools }));
      setExpandedServers(prev => ({ ...prev, [server.id]: true }));
      setDiscoverNotices(prev => ({ ...prev, [server.id]: result }));
      const nextServers = await listExternalServers(request.signal).catch(() => null);
      if (!request.isCurrent()) return;
      if (nextServers) setServers(nextServers);
      setSuccess(`已完成「${server.display_name}」能力发现，共同步 ${result.tools.length} 项能力。`);
    } catch (cause) {
      if (!request.isCurrent()) return;
      setError(externalToolsErrorMessage(cause, "发现能力失败，请检查服务地址与鉴权设置"));
    } finally {
      if (request.isCurrent()) setBusyKey(null);
    }
  };

  const handleApproveTool = async (server: ExternalMcpServer, tool: ExternalMcpTool) => {
    if (disabled) return;
    const nextEnable = tool.status !== "active";
    const request = beginMutation();
    if (!request) return;
    setBusyKey(`tool:${server.id}:${tool.raw_name}`);
    setError("");
    setSuccess("");
    try {
      const updated = await approveExternalTool(server.id, tool.raw_name, nextEnable, request.signal);
      if (!request.isCurrent()) return;
      setToolsByServer(prev => ({
        ...prev,
        [server.id]: (prev[server.id] ?? []).map(item => (item.id === updated.id ? updated : item)),
      }));
      setSuccess(
        nextEnable
          ? `已审批开启「${updated.title || updated.raw_name}」`
          : `已关闭「${updated.title || updated.raw_name}」`,
      );
    } catch (cause) {
      if (!request.isCurrent()) return;
      setError(externalToolsErrorMessage(cause, "更新能力审批状态失败"));
    } finally {
      if (request.isCurrent()) setBusyKey(null);
    }
  };

  return (
    <section className={sectionClass} aria-label="外部工具">
      <h2 className={headingClass}>外部工具</h2>
      <div className="min-w-0 space-y-4">
        <p className={noteClass}>
          连接你自己的公网 HTTPS MCP 服务。新发现的能力默认关闭，须逐项审阅风险并审批后才可供分身调用；涉及写入或修改的操作仍会在聊天中弹出确认卡。
        </p>

        {loading && <p role="status" className={noteClass}>正在加载外部工具服务…</p>}

        {!loading && !available && (
          <div
            role="status"
            className="ceramic-card px-4 py-3 text-fs-13 leading-[1.85] text-[color:var(--ink2)] text-pretty"
          >
            外部工具服务暂未开启。如需接入自定义 MCP 工具，请联系管理员在运行环境中开启该功能。
          </div>
        )}

        {error && (
          <p role="alert" className="text-fs-13 leading-[1.7] text-[color:var(--seal)]">
            {error}
          </p>
        )}
        {success && (
          <p role="status" className={noteClass}>
            {success}
          </p>
        )}

        {!loading && available && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="readout text-fs-12 text-[color:var(--ink2)]">
                已配置 {servers.length} 个服务
              </span>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  className="btn btn-quiet h-9 px-2.5 text-fs-13 mobile:min-h-10 disabled:opacity-50"
                  disabled={disabled}
                  onClick={() => void refreshServers()}
                >
                  刷新
                </button>
                <button
                  type="button"
                  className={
                    formOpen
                      ? "btn min-h-10 px-3.5 text-fs-13 disabled:opacity-50"
                      : "btn btn-primary min-h-10 px-3.5 text-fs-13 disabled:opacity-50"
                  }
                  disabled={disabled}
                  onClick={openCreateForm}
                >
                  添加服务
                </button>
              </div>
            </div>

            {formOpen && (
              <form
                onSubmit={event => void handleSaveServer(event)}
                className="ceramic-card space-y-3 p-4"
                aria-label={editingServer ? "编辑外部工具服务" : "添加外部工具服务"}
              >
                <div className="flex items-center justify-between gap-2 border-b border-[color:var(--carve)] pb-2.5 shadow-[inset_0_-1px_0_var(--etch)]">
                  <span className="text-fs-15">
                    {editingServer ? `编辑「${editingServer.display_name}」` : "添加公网 HTTPS MCP 服务"}
                  </span>
                </div>

                <label className="block space-y-1 text-fs-13">
                  <span>服务名称</span>
                  <input
                    className={inputClass}
                    value={displayName}
                    maxLength={64}
                    required
                    disabled={disabled}
                    placeholder="例如：Notion 笔记、日历助手"
                    onChange={event => setDisplayName(event.target.value)}
                  />
                </label>

                <label className="block space-y-1 text-fs-13">
                  <span>服务地址（仅支持公网 HTTPS 443 端口）</span>
                  <input
                    className={inputClass}
                    type="url"
                    value={endpointUrl}
                    maxLength={512}
                    required
                    disabled={disabled}
                    placeholder="https://mcp.example.com/mcp"
                    onChange={event => setEndpointUrl(event.target.value)}
                  />
                </label>

                <div className="space-y-1.5">
                  <span className="block text-fs-13">鉴权方式</span>
                  <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="鉴权方式">
                    {AUTH_OPTIONS.map(option => {
                      const active = authType === option.value;
                      return (
                        <button
                          key={option.value}
                          type="button"
                          role="radio"
                          aria-checked={active}
                          disabled={disabled}
                          onClick={() => setAuthType(option.value)}
                          className={`chip ${active ? "chip-on" : ""}`}
                        >
                          {option.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {authType === "api_key_header" && (
                  <label className="block space-y-1 text-fs-13">
                    <span>自定义请求头名称</span>
                    <input
                      className={inputClass}
                      value={authHeaderName}
                      maxLength={64}
                      required
                      disabled={disabled}
                      placeholder="X-API-Key"
                      onChange={event => setAuthHeaderName(event.target.value)}
                    />
                  </label>
                )}

                {authType !== "none" && (
                  <label className="block space-y-1 text-fs-13">
                    <span>访问密钥（加密保存，不回显明文）</span>
                    <input
                      ref={credentialInputRef}
                      className={inputClass}
                      type="password"
                      autoComplete="new-password"
                      spellCheck={false}
                      disabled={disabled}
                      placeholder={
                        editingServer?.has_credential
                          ? "留空保持原密钥不变"
                          : "填写访问令牌或密钥"
                      }
                    />
                    {editingServer?.has_credential && (
                      <span className="block text-fs-12 text-[color:var(--ink2)]">
                        已保存密钥{editingServer.cred_last4 ? `（尾号 ${editingServer.cred_last4}）` : ""}；更改地址或鉴权方式后须重新填写。
                      </span>
                    )}
                  </label>
                )}

                <div className="flex flex-wrap gap-2 pt-1">
                  <button
                    type="submit"
                    className="btn btn-primary min-h-10 px-4 text-fs-13 disabled:opacity-50"
                    disabled={disabled}
                  >
                    {busyKey === "save-server" ? "正在保存…" : "保存配置"}
                  </button>
                  <button
                    type="button"
                    className={buttonClass}
                    disabled={busy}
                    onClick={closeForm}
                  >
                    取消
                  </button>
                </div>
              </form>
            )}

            {servers.length === 0 && !formOpen ? (
              <div className="ceramic-card px-4 py-3 text-fs-13 leading-[1.85] text-[color:var(--ink2)] text-pretty">
                尚未添加外部 MCP 服务。点击「添加服务」配置公网 HTTPS 地址，随后可发现能力并按需审批。
              </div>
            ) : (
              <ul className="space-y-3" aria-label="外部工具服务列表">
                {servers.map(server => {
                  const statusInfo = externalServerStatusInfo(server.status);
                  const isExpanded = Boolean(expandedServers[server.id]);
                  const tools = toolsByServer[server.id];
                  const isToolsLoading = Boolean(loadingTools[server.id]);
                  const discoverNotice = discoverNotices[server.id];
                  const lastSync = formatIsoTime(server.last_sync_at);
                  const circuitUntil = formatIsoTime(server.circuit_open_until);
                  const dotClass =
                    statusInfo.tone === "danger"
                      ? "card-glaze-dot card-glaze-dot-seal"
                      : "card-glaze-dot";

                  return (
                    <li key={server.id} className="ceramic-card space-y-3 p-4">
                      <div className="space-y-1.5">
                        <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                          <div className="flex min-w-0 items-center gap-2">
                            <span className={dotClass} aria-hidden="true" />
                            <span className="min-w-0 break-all text-fs-15 text-[color:var(--ink)]">
                              {server.display_name}
                            </span>
                          </div>
                          <span className={`shrink-0 text-fs-12 ${statusToneClass(statusInfo.tone)}`}>
                            {statusInfo.label}
                            {!server.enabled ? " · 已关闭" : ""}
                          </span>
                        </div>
                        <p className="break-all text-fs-12 text-[color:var(--ink2)]">
                          {server.endpoint_url}
                        </p>
                        <p className="text-fs-12 text-[color:var(--ink2)]">
                          {externalAuthTypeLabel(server.auth_type, server.auth_header_name)}
                          {server.has_credential && server.cred_last4 && (
                            <>
                              {" · 尾号 "}
                              <span className="readout">{server.cred_last4}</span>
                            </>
                          )}
                          {lastSync && (
                            <>
                              {" · 最近同步 "}
                              <span className="readout">{lastSync}</span>
                            </>
                          )}
                        </p>
                        {statusInfo.circuitOpen && (
                          <p
                            role="status"
                            className="text-fs-12 leading-[1.7] text-[color:var(--seal)] text-pretty"
                          >
                            该服务连续请求失败，当前处于熔断冷却中
                            {circuitUntil ? `（预计恢复：${circuitUntil}）` : ""}。
                          </p>
                        )}
                        {statusInfo.needsReentry && (
                          <p
                            role="status"
                            className="text-fs-12 leading-[1.7] text-[color:var(--seal)] text-pretty"
                          >
                            原有访问密钥已不可用，请点击「编辑」重新填写密钥。
                          </p>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-t border-[color:var(--rule)] pt-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            className="btn h-8 px-3 text-fs-12 mobile:min-h-10 disabled:opacity-50"
                            disabled={disabled}
                            onClick={() => void handleDiscover(server)}
                          >
                            {busyKey === `discover:${server.id}` ? "正在发现…" : "发现能力"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-quiet h-8 px-2 text-fs-12 mobile:min-h-10 disabled:opacity-50"
                            disabled={loading || !username || !available}
                            onClick={() => void handleToggleToolsPanel(server)}
                          >
                            {isExpanded ? "收起能力" : "查看能力"}
                          </button>
                        </div>
                        <div className="flex flex-wrap items-center gap-1">
                          <button
                            type="button"
                            className="btn btn-quiet h-8 px-2 text-fs-12 mobile:min-h-10 disabled:opacity-50"
                            disabled={disabled}
                            onClick={() => void handleToggleServer(server)}
                          >
                            {server.enabled ? "停用" : "启用"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-quiet h-8 px-2 text-fs-12 mobile:min-h-10 disabled:opacity-50"
                            disabled={disabled}
                            onClick={() => openEditForm(server)}
                          >
                            编辑
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger h-8 px-2 text-fs-12 mobile:min-h-10 disabled:opacity-50"
                            disabled={disabled}
                            onClick={() => void handleDeleteServer(server)}
                          >
                            删除
                          </button>
                        </div>
                      </div>

                      {isExpanded && (
                        <div className="space-y-3 border-t border-[color:var(--rule)] pt-3">
                          {discoverNotice &&
                            (discoverNotice.rug_pulled.length > 0 ||
                              discoverNotice.poison_detected ||
                              discoverNotice.warnings.length > 0) && (
                              <div
                                className={[
                                  "space-y-1 rounded-[8px] bg-[color:var(--mount)] px-3.5 py-2.5",
                                  "text-fs-12 leading-[1.7] text-[color:var(--seal)] text-pretty",
                                ].join(" ")}
                              >
                                {discoverNotice.rug_pulled.length > 0 && (
                                  <p>
                                    检测到 {discoverNotice.rug_pulled.length} 项能力定义发生变更，已自动隔离暂停使用，请审阅后再决定是否重新开启。
                                  </p>
                                )}
                                {discoverNotice.poison_detected && (
                                  <p>检测到疑似指令注入内容，相关能力已被安全隔离。</p>
                                )}
                                {discoverNotice.warnings.map((warning, idx) => (
                                  <p key={idx}>{warning}</p>
                                ))}
                              </div>
                            )}

                          {isToolsLoading ? (
                            <p className={noteClass}>正在读取能力列表…</p>
                          ) : !tools || tools.length === 0 ? (
                            <p className={noteClass}>
                              尚未同步到任何能力，请点击「发现能力」从服务端拉取清单。
                            </p>
                          ) : (
                            <ul
                              className="rounded-[8px] bg-[color:var(--mount)] px-3.5"
                              aria-label={`${server.display_name} 能力列表`}
                            >
                              {tools.map(tool => {
                                const risk = externalToolRiskBadge(tool.risk_level);
                                const tStatus = externalToolStatusInfo(tool.status);
                                const isActive = tool.status === "active";
                                const isToolBusy = busyKey === `tool:${server.id}:${tool.raw_name}`;
                                const toggleDisabled =
                                  disabled || !server.enabled || risk.forbidden || !tStatus.canApprove;
                                const actionLabel = isToolBusy
                                  ? "处理中…"
                                  : isActive
                                    ? "关闭"
                                    : tool.status === "quarantined_rug_pull"
                                      ? "审阅并开启"
                                      : "审批开启";

                                return (
                                  <li
                                    key={tool.id}
                                    className="space-y-1.5 border-t border-[color:var(--rule)] py-3 first:border-t-0"
                                  >
                                    <div className="flex flex-wrap items-start justify-between gap-2">
                                      <div className="min-w-0 flex-1 space-y-0.5">
                                        <p className="break-all text-fs-13 text-[color:var(--ink)]">
                                          {tool.title || tool.raw_name}
                                        </p>
                                        <p className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-fs-12 text-[color:var(--ink2)]">
                                          <span className={statusToneClass(risk.tone)}>
                                            {risk.label}
                                          </span>
                                          <span aria-hidden="true">·</span>
                                          <span className={statusToneClass(tStatus.tone)}>
                                            {tStatus.label}
                                          </span>
                                          <span aria-hidden="true">·</span>
                                          <span className="readout break-all text-fs-11 text-[color:var(--ink2)]">
                                            {tool.raw_name}
                                          </span>
                                        </p>
                                      </div>

                                      <button
                                        type="button"
                                        className="btn h-8 shrink-0 px-3 text-fs-12 mobile:min-h-10 disabled:opacity-50"
                                        disabled={toggleDisabled}
                                        onClick={() => void handleApproveTool(server, tool)}
                                      >
                                        {actionLabel}
                                      </button>
                                    </div>

                                    {tool.description && (
                                      <p className="break-words text-fs-12 leading-[1.7] text-[color:var(--ink2)] text-pretty">
                                        {tool.description}
                                      </p>
                                    )}

                                    {tool.status === "quarantined_rug_pull" && (
                                      <p className="text-fs-12 leading-[1.7] text-[color:var(--seal)] text-pretty">
                                        该能力描述或参数已变更，已自动隔离；核对安全后可重新审批开启。
                                      </p>
                                    )}
                                    {(tool.status === "quarantined_poison" || risk.forbidden) && (
                                      <p className="text-fs-12 leading-[1.7] text-[color:var(--seal)] text-pretty">
                                        该能力涉及高敏感权限或疑似安全风险，已禁止开启。
                                      </p>
                                    )}
                                  </li>
                                );
                              })}
                            </ul>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </>
        )}
      </div>
    </section>
  );
}
