export type ExternalAuthType = "none" | "bearer" | "api_key_header";

export type ExternalServerStatus =
  | "pending"
  | "active"
  | "degraded"
  | "circuit_open"
  | "needs_reentry"
  | "disabled";

export type ExternalToolRiskLevel =
  | "read_only"
  | "confirm_write"
  | "confirm_destructive"
  | "forbidden";

export type ExternalToolStatus =
  | "active"
  | "quarantined_rug_pull"
  | "quarantined_poison"
  | "disabled"
  | "removed";

export type ExternalActionCardStatus =
  | "pending"
  | "executing"
  | "executed"
  | "cancelled"
  | "expired"
  | "invalidated"
  | "failed";

export type BadgeTone = "neutral" | "amber" | "danger";

export interface ExternalMcpServer {
  id: string;
  display_name: string;
  slug: string;
  endpoint_url: string;
  auth_type: ExternalAuthType;
  auth_header_name: string | null;
  has_credential: boolean;
  cred_last4: string;
  enabled: boolean;
  status: ExternalServerStatus | string;
  protocol_version: string | null;
  server_info_clean: string;
  consecutive_failures: number;
  circuit_open_until: string | null;
  last_sync_at: string | null;
  last_error_code: string | null;
  created_at: string;
  updated_at: string;
}

export interface ExternalMcpTool {
  id: string;
  server_id: string;
  raw_name: string;
  namespaced_name: string;
  title: string;
  description: string;
  inputSchema: Record<string, unknown>;
  annotations: Record<string, unknown>;
  fingerprint: string;
  approved_fingerprint: string | null;
  risk_level: ExternalToolRiskLevel | string;
  risk_reasons: string[];
  poison_findings: string[];
  status: ExternalToolStatus | string;
  last_seen_at: string;
}

export interface ExternalDiscoverResult {
  tools: ExternalMcpTool[];
  rejected: unknown[];
  rug_pulled: string[];
  poison_detected: boolean;
  warnings: string[];
}

export interface ExternalActionField {
  key: string;
  value: string;
}

export interface ExternalActionCardData {
  type?: string;
  subtype: "external_action";
  card_id: string;
  conversation_id?: string;
  source?: string;
  title?: string;
  namespaced_name?: string;
  risk_level?: ExternalToolRiskLevel | string;
  risk_label?: string;
  fields?: ExternalActionField[];
  omitted_fields_count?: number;
  warnings?: string[];
  status: ExternalActionCardStatus | string;
  result_text?: string;
  expires_at?: string;
  created_at?: string;
  updated_at?: string;
  error?: boolean | string;
  points?: string[];
}

export interface ExternalServerCreatePayload {
  display_name: string;
  endpoint_url: string;
  auth_type: ExternalAuthType;
  auth_header_name?: string | null;
  credential?: string | null;
}

export interface ExternalServerUpdatePayload {
  display_name?: string;
  endpoint_url?: string;
  auth_type?: ExternalAuthType;
  auth_header_name?: string | null;
  credential?: string | null;
  enabled?: boolean;
}

export interface ExternalCardActionResult {
  status: ExternalActionCardStatus | string;
  result_text?: string;
}

export type ExternalToolsFetcher = (
  path: string,
  init?: RequestInit,
  options?: { redirectOnUnauthorized?: boolean },
) => Promise<Response>;

export class ExternalToolsError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(message: string, status: number, detail = "") {
    super(message);
    this.name = "ExternalToolsError";
    this.status = status;
    this.detail = detail;
  }
}

export function isExternalToolsUnavailableError(error: unknown): boolean {
  if (error instanceof ExternalToolsError) return error.status === 404;
  if (typeof error === "object" && error !== null && "status" in error) {
    return (error as { status?: unknown }).status === 404;
  }
  return false;
}

export function isExternalToolsConflictError(error: unknown): boolean {
  if (error instanceof ExternalToolsError) return error.status === 409;
  if (typeof error === "object" && error !== null && "status" in error) {
    return (error as { status?: unknown }).status === 409;
  }
  return false;
}

export function externalToolsErrorMessage(
  cause: unknown,
  fallback = "操作未完成，请稍后重试",
): string {
  if (cause instanceof ExternalToolsError) {
    if (cause.status === 404) return "外部工具服务暂未开启";
    return cause.message || fallback;
  }
  if (cause instanceof Error && cause.name === "AbortError") {
    return "请求已取消";
  }
  return "网络错误，请稍后重试";
}

export function externalActionConflictHint(detail: string): string {
  const text = (detail || "").trim();
  const low = text.toLowerCase();
  const hasChinese = /[\u4e00-\u9fff]/.test(text);
  if (low.includes("rug_pull") || text.includes("已变更") || text.includes("暂停执行")) {
    return hasChinese ? text : "对方能力说明或范围已变更，已暂停执行，请到设置页重新审阅后再试。";
  }
  if (low.includes("expired") || text.includes("已过期")) {
    return hasChinese ? text : "该操作卡已过期，如需执行请重新发起。";
  }
  if (low.includes("replay") || text.includes("已处理") || text.includes("不能重复")) {
    return hasChinese ? text : "该操作卡已处理，不能重复执行。";
  }
  if (text.includes("凭据") || text.includes("密钥")) {
    return text;
  }
  return hasChinese ? text : "该操作卡状态已变化，已为你刷新最新状态。";
}

const FORBIDDEN_HEADER_NAMES = new Set([
  "host",
  "authorization",
  "proxy-authorization",
  "cookie",
  "connection",
  "keep-alive",
  "transfer-encoding",
  "te",
  "upgrade",
  "content-length",
  "content-type",
  "accept",
  "origin",
  "referer",
  "user-agent",
  "mcp-session-id",
]);

const HEADER_NAME_RE = /^[A-Za-z][A-Za-z0-9-]{0,63}$/;
const NUMERIC_PART_RE = /^(?:0[xX][0-9a-fA-F]+|0[0-7]*|[0-9]+)$/;
const PRIVATE_HOST_SUFFIXES = [".local", ".internal", ".localhost", ".lan", ".home", ".arpa"];

function isIpOrLocalHostname(hostname: string): boolean {
  const host = hostname.trim().toLowerCase().replace(/\.+$/, "");
  if (!host) return true;
  if (host === "localhost" || host.startsWith("[") || host.includes(":")) return true;
  if (PRIVATE_HOST_SUFFIXES.some(suffix => host.endsWith(suffix))) return true;
  if (!host.includes(".")) return true;
  const parts = host.split(".");
  if (parts.some(part => !part)) return true;
  if (parts.every(part => NUMERIC_PART_RE.test(part))) return true;
  return false;
}

export function validateExternalMcpUrl(rawUrl: string): {
  ok: boolean;
  normalized: string;
  error: string;
} {
  const trimmed = (rawUrl || "").trim();
  if (!trimmed) {
    return { ok: false, normalized: "", error: "请填写服务地址" };
  }
  if (trimmed.length > 512) {
    return { ok: false, normalized: "", error: "服务地址长度不能超过 512 个字符" };
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return { ok: false, normalized: "", error: "请填写有效的 HTTPS 服务地址" };
  }
  if (parsed.protocol !== "https:") {
    return { ok: false, normalized: "", error: "服务地址须使用 https:// 协议" };
  }
  if (parsed.username || parsed.password) {
    return { ok: false, normalized: "", error: "服务地址不能包含账号或密码" };
  }
  if (parsed.port && parsed.port !== "443") {
    return { ok: false, normalized: "", error: "仅支持默认 443 端口的 HTTPS 地址" };
  }
  if (parsed.search || parsed.hash) {
    return { ok: false, normalized: "", error: "服务地址不能包含查询参数或锚点" };
  }
  if (isIpOrLocalHostname(parsed.hostname)) {
    return {
      ok: false,
      normalized: "",
      error: "请填写可公网访问的域名，不支持本机、内网或纯 IP 地址",
    };
  }
  const rawPath = parsed.pathname || "/";
  if (rawPath.split("/").some(seg => seg === "..") || trimmed.includes("/../") || trimmed.endsWith("/..")) {
    return { ok: false, normalized: "", error: "服务路径不能包含上级目录跳转" };
  }
  const host = parsed.hostname.toLowerCase();
  const normalized = `https://${host}${rawPath}`;
  return { ok: true, normalized, error: "" };
}

export function validateAuthHeaderName(rawName: string): {
  ok: boolean;
  normalized: string;
  error: string;
} {
  const trimmed = (rawName || "").trim();
  if (!trimmed) {
    return { ok: false, normalized: "", error: "请填写自定义鉴权请求头名称，例如 X-API-Key" };
  }
  if (!HEADER_NAME_RE.test(trimmed)) {
    return { ok: false, normalized: "", error: "请求头名称仅支持英文字母开头及字母、数字、连字符" };
  }
  const low = trimmed.toLowerCase();
  if (FORBIDDEN_HEADER_NAMES.has(low) || low.startsWith("x-forwarded-")) {
    return { ok: false, normalized: "", error: "该请求头名称受系统保留，请改用其他自定义头" };
  }
  return { ok: true, normalized: trimmed, error: "" };
}

export function externalAuthTypeLabel(
  authType: string,
  headerName?: string | null,
): string {
  if (authType === "bearer") return "Bearer 令牌";
  if (authType === "api_key_header") {
    return headerName ? `自定义头（${headerName}）` : "自定义请求头";
  }
  return "无需鉴权";
}

export function externalServerStatusInfo(status: string): {
  label: string;
  tone: BadgeTone;
  circuitOpen: boolean;
  needsReentry: boolean;
} {
  switch (status) {
    case "active":
      return { label: "正常", tone: "neutral", circuitOpen: false, needsReentry: false };
    case "pending":
      return { label: "待发现能力", tone: "neutral", circuitOpen: false, needsReentry: false };
    case "degraded":
      return { label: "能力有变更", tone: "amber", circuitOpen: false, needsReentry: false };
    case "circuit_open":
      return { label: "熔断冷却中", tone: "danger", circuitOpen: true, needsReentry: false };
    case "needs_reentry":
      return { label: "需重填密钥", tone: "danger", circuitOpen: false, needsReentry: true };
    case "disabled":
      return { label: "已停用", tone: "neutral", circuitOpen: false, needsReentry: false };
    default:
      return { label: "状态未知", tone: "neutral", circuitOpen: false, needsReentry: false };
  }
}

export function externalToolRiskBadge(riskLevel: string): {
  label: string;
  tone: BadgeTone;
  forbidden: boolean;
} {
  switch (riskLevel) {
    case "read_only":
      return { label: "只读", tone: "neutral", forbidden: false };
    case "confirm_write":
      return { label: "需确认", tone: "amber", forbidden: false };
    case "confirm_destructive":
      return { label: "高危需确认", tone: "danger", forbidden: false };
    case "forbidden":
      return { label: "已禁止", tone: "danger", forbidden: true };
    default:
      return { label: "需确认", tone: "amber", forbidden: false };
  }
}

export function externalToolStatusInfo(status: string): {
  label: string;
  tone: BadgeTone;
  quarantined: boolean;
  canApprove: boolean;
} {
  switch (status) {
    case "active":
      return { label: "已启用", tone: "neutral", quarantined: false, canApprove: true };
    case "disabled":
      return { label: "未开启", tone: "neutral", quarantined: false, canApprove: true };
    case "quarantined_rug_pull":
      return { label: "能力变更已隔离", tone: "danger", quarantined: true, canApprove: true };
    case "quarantined_poison":
      return { label: "疑似注入已隔离", tone: "danger", quarantined: true, canApprove: false };
    case "removed":
      return { label: "服务端已移除", tone: "neutral", quarantined: false, canApprove: false };
    default:
      return { label: "未开启", tone: "neutral", quarantined: false, canApprove: false };
  }
}

export function externalActionCardStatusInfo(status: string): {
  label: string;
  tone: BadgeTone;
  actionable: boolean;
} {
  switch (status) {
    case "pending":
      return { label: "待确认", tone: "amber", actionable: true };
    case "executing":
      return { label: "执行中", tone: "amber", actionable: false };
    case "executed":
      return { label: "已执行", tone: "neutral", actionable: false };
    case "cancelled":
      return { label: "已取消", tone: "neutral", actionable: false };
    case "expired":
      return { label: "已过期", tone: "neutral", actionable: false };
    case "invalidated":
      return { label: "已失效", tone: "danger", actionable: false };
    case "failed":
      return { label: "执行失败", tone: "danger", actionable: false };
    default:
      return { label: "已结束", tone: "neutral", actionable: false };
  }
}

export function isActionCardExpired(
  card: Pick<ExternalActionCardData, "status" | "expires_at">,
  nowMs: number = Date.now(),
): boolean {
  if (card.status === "expired") return true;
  if (card.status !== "pending" || !card.expires_at) return false;
  const ts = Date.parse(card.expires_at);
  return Number.isFinite(ts) && ts <= nowMs;
}

const DOUBLE_ASTERISK = String.fromCharCode(42, 42);
const DOUBLE_UNDERSCORE = String.fromCharCode(95, 95);
const BOLD_HTML_RE = new RegExp("</?(?:b|str" + "ong)\\b[^>]*>", "gi");

export function stripToolEnvelopeForDisplay(resultText: string): string {
  const raw = (resultText || "").trim();
  if (!raw) return "";
  const lines = raw.split(/\r?\n/);
  const filtered = lines.filter(line => {
    const t = line.trim();
    if (t.startsWith("【工具数据开始：") && t.endsWith("】")) return false;
    if (t.startsWith("【工具数据结束：") && t.endsWith("】")) return false;
    return true;
  });
  let text = filtered.join("\n").trim();
  for (let i = 0; i < 4; i += 1) {
    const next = text
      .replace(BOLD_HTML_RE, "")
      .split(DOUBLE_ASTERISK).join("")
      .split(DOUBLE_UNDERSCORE).join("");
    if (next === text) break;
    text = next;
  }
  return text.trim();
}

export interface AttachableCard {
  subtype?: string;
  card_id?: string;
}

export interface AttachableMessage {
  role: "user" | "assistant";
  timestamp: Date;
  cardData?: AttachableCard;
  cards?: AttachableCard[];
}

export function attachExternalCardsToMessages<T extends AttachableMessage>(
  messages: T[],
  externalCards: ExternalActionCardData[],
): T[] {
  if (!Array.isArray(messages) || messages.length === 0) return messages;
  if (!Array.isArray(externalCards) || externalCards.length === 0) return messages;

  const existingIds = new Set<string>();
  for (const msg of messages) {
    if (msg.cardData?.card_id) existingIds.add(msg.cardData.card_id);
    for (const card of msg.cards ?? []) {
      if (card?.card_id) existingIds.add(card.card_id);
    }
  }

  const pendingCards = externalCards.filter(card => {
    if (!card || card.subtype !== "external_action" || !card.card_id) return false;
    if (existingIds.has(card.card_id)) return false;
    existingIds.add(card.card_id);
    return true;
  });
  if (pendingCards.length === 0) return messages;

  const assistantIndices: number[] = [];
  for (let i = 0; i < messages.length; i += 1) {
    if (messages[i].role === "assistant") assistantIndices.push(i);
  }
  if (assistantIndices.length === 0) return messages;

  const lastAssistantIdx = assistantIndices[assistantIndices.length - 1];
  const additions = new Map<number, ExternalActionCardData[]>();

  for (const card of pendingCards) {
    let targetIdx = lastAssistantIdx;
    const cardTime = card.created_at ? Date.parse(card.created_at) : NaN;
    if (Number.isFinite(cardTime)) {
      const matched = assistantIndices.find(idx => {
        const msgTime = messages[idx].timestamp instanceof Date
          ? messages[idx].timestamp.getTime()
          : NaN;
        return Number.isFinite(msgTime) && msgTime >= cardTime - 5_000 && msgTime <= cardTime + 300_000;
      });
      if (matched !== undefined) targetIdx = matched;
    }
    const bucket = additions.get(targetIdx);
    const normalizedCard: ExternalActionCardData = {
      ...card,
      subtype: "external_action",
      source: card.source || card.title || "外部操作",
      points: Array.isArray(card.points) ? card.points : [],
    };
    if (bucket) bucket.push(normalizedCard);
    else additions.set(targetIdx, [normalizedCard]);
  }

  return messages.map((msg, idx) => {
    const extra = additions.get(idx);
    if (!extra || extra.length === 0) return msg;
    return {
      ...msg,
      cards: [...(msg.cards ?? []), ...extra],
    } as T;
  });
}

async function defaultExternalToolsFetch(
  path: string,
  init?: RequestInit,
  options?: { redirectOnUnauthorized?: boolean },
): Promise<Response> {
  const [{ apiFetch }, { API_BASE }] = await Promise.all([
    import("@/lib/auth"),
    import("@/lib/config"),
  ]);
  return apiFetch(`${API_BASE}/external-tools${path}`, { ...init, cache: "no-store" }, options);
}

async function externalToolsRequest<T>(
  path: string,
  init: RequestInit = {},
  options: {
    fetcher?: ExternalToolsFetcher;
    redirectOnUnauthorized?: boolean;
  } = {},
): Promise<T> {
  const doFetch = options.fetcher ?? defaultExternalToolsFetch;
  const response = await doFetch(path, init, {
    redirectOnUnauthorized: options.redirectOnUnauthorized,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : "";
    const message = response.status === 404
      ? detail || "外部工具服务暂未开启"
      : detail || "外部工具请求失败，请稍后重试";
    throw new ExternalToolsError(message, response.status, detail);
  }
  return data as T;
}

export async function listExternalServers(
  signal?: AbortSignal,
  fetcher?: ExternalToolsFetcher,
): Promise<ExternalMcpServer[]> {
  const data = await externalToolsRequest<{ servers?: ExternalMcpServer[] }>(
    "/servers",
    { signal },
    { fetcher },
  );
  return Array.isArray(data?.servers) ? data.servers : [];
}

export async function createExternalServer(
  payload: ExternalServerCreatePayload,
  signal?: AbortSignal,
  fetcher?: ExternalToolsFetcher,
): Promise<ExternalMcpServer> {
  const data = await externalToolsRequest<{ server: ExternalMcpServer }>(
    "/servers",
    {
      method: "POST",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    { fetcher },
  );
  return data.server;
}

export async function updateExternalServer(
  serverId: string,
  payload: ExternalServerUpdatePayload,
  signal?: AbortSignal,
  fetcher?: ExternalToolsFetcher,
): Promise<ExternalMcpServer> {
  const data = await externalToolsRequest<{ server: ExternalMcpServer }>(
    `/servers/${encodeURIComponent(serverId)}`,
    {
      method: "PATCH",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    { fetcher },
  );
  return data.server;
}

export async function deleteExternalServer(
  serverId: string,
  signal?: AbortSignal,
  fetcher?: ExternalToolsFetcher,
): Promise<boolean> {
  const data = await externalToolsRequest<{ deleted?: boolean }>(
    `/servers/${encodeURIComponent(serverId)}`,
    { method: "DELETE", signal },
    { fetcher },
  );
  return Boolean(data?.deleted);
}

export async function listExternalServerTools(
  serverId: string,
  signal?: AbortSignal,
  fetcher?: ExternalToolsFetcher,
): Promise<ExternalMcpTool[]> {
  const data = await externalToolsRequest<{ tools?: ExternalMcpTool[] }>(
    `/servers/${encodeURIComponent(serverId)}/tools`,
    { signal },
    { fetcher },
  );
  return Array.isArray(data?.tools) ? data.tools : [];
}

export async function discoverExternalServerTools(
  serverId: string,
  signal?: AbortSignal,
  fetcher?: ExternalToolsFetcher,
): Promise<ExternalDiscoverResult> {
  const data = await externalToolsRequest<ExternalDiscoverResult>(
    `/servers/${encodeURIComponent(serverId)}/discover`,
    { method: "POST", signal },
    { fetcher },
  );
  return {
    tools: Array.isArray(data?.tools) ? data.tools : [],
    rejected: Array.isArray(data?.rejected) ? data.rejected : [],
    rug_pulled: Array.isArray(data?.rug_pulled) ? data.rug_pulled : [],
    poison_detected: Boolean(data?.poison_detected),
    warnings: Array.isArray(data?.warnings) ? data.warnings : [],
  };
}

export async function approveExternalTool(
  serverId: string,
  toolName: string,
  enable: boolean,
  signal?: AbortSignal,
  fetcher?: ExternalToolsFetcher,
): Promise<ExternalMcpTool> {
  const data = await externalToolsRequest<{ tool: ExternalMcpTool }>(
    `/servers/${encodeURIComponent(serverId)}/tools/${encodeURIComponent(toolName)}/approve`,
    {
      method: "POST",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enable }),
    },
    { fetcher },
  );
  return data.tool;
}

export async function listConversationActionCards(
  conversationId: string,
  signal?: AbortSignal,
  fetcher?: ExternalToolsFetcher,
): Promise<ExternalActionCardData[]> {
  const data = await externalToolsRequest<{ cards?: ExternalActionCardData[] }>(
    `/conversations/${encodeURIComponent(conversationId)}/cards`,
    { signal },
    { fetcher, redirectOnUnauthorized: false },
  );
  return Array.isArray(data?.cards) ? data.cards : [];
}

export async function getExternalActionCard(
  cardId: string,
  signal?: AbortSignal,
  fetcher?: ExternalToolsFetcher,
): Promise<ExternalActionCardData> {
  const data = await externalToolsRequest<{ card: ExternalActionCardData }>(
    `/cards/${encodeURIComponent(cardId)}`,
    { signal },
    { fetcher },
  );
  return data.card;
}

export async function confirmExternalActionCard(
  cardId: string,
  signal?: AbortSignal,
  fetcher?: ExternalToolsFetcher,
): Promise<ExternalCardActionResult> {
  return externalToolsRequest<ExternalCardActionResult>(
    `/cards/${encodeURIComponent(cardId)}/confirm`,
    { method: "POST", signal },
    { fetcher },
  );
}

export async function cancelExternalActionCard(
  cardId: string,
  signal?: AbortSignal,
  fetcher?: ExternalToolsFetcher,
): Promise<ExternalCardActionResult> {
  return externalToolsRequest<ExternalCardActionResult>(
    `/cards/${encodeURIComponent(cardId)}/cancel`,
    { method: "POST", signal },
    { fetcher },
  );
}
