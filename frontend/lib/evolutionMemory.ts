export type EvolutionLessonStatus = "active" | "tentative" | "demoted";
export type EvolutionLessonAction = "pin" | "demote" | "activate";
export type EvolutionBadgeTone = "neutral" | "amber" | "danger";

export interface EvolutionLesson {
  id: string;
  owner?: string;
  domain: string;
  kind?: string;
  rule: string;
  status: EvolutionLessonStatus | string;
  pinned?: boolean;
  explicit_positive?: boolean;
  hits?: number;
  failures?: number;
  updated_at?: number | string;
  source_key?: string;
  slot?: string;
}

export interface EvolutionStateResponse {
  username: string;
  revision: number;
  lessons: EvolutionLesson[];
}

export interface EvolutionPatchResponse {
  status: string;
  lesson: EvolutionLesson;
  revision: number;
}

export interface EvolutionDeleteResponse {
  status: string;
  deleted_id: string;
  revision: number;
  lessons: EvolutionLesson[];
}

export type EvolutionFetcher = (
  path: string,
  init?: RequestInit,
) => Promise<Response>;

export class EvolutionMemoryError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(message: string, status: number, detail = "") {
    super(message);
    this.name = "EvolutionMemoryError";
    this.status = status;
    this.detail = detail;
  }
}

export function isEvolutionConflictError(error: unknown): boolean {
  if (error instanceof EvolutionMemoryError) return error.status === 409;
  if (typeof error === "object" && error !== null && "status" in error) {
    return (error as { status?: unknown }).status === 409;
  }
  return false;
}

export function evolutionErrorMessage(
  cause: unknown,
  fallback = "操作失败，请稍后重试",
): string {
  if (isEvolutionConflictError(cause)) {
    return "规则状态已在别处变更，已自动刷新最新列表，请确认后再试。";
  }
  if (cause instanceof EvolutionMemoryError) {
    if (cause.status === 404) return "该条规则已不存在，列表将自动更新。";
    return cause.message || fallback;
  }
  if (cause instanceof Error && cause.name === "AbortError") {
    return "请求已取消";
  }
  return "网络错误，请稍后重试";
}

const DOMAIN_LABELS: Record<string, string> = {
  general: "通用偏好",
  weather: "查天气",
  hot_topics: "查热榜",
  novel: "查看小说",
  studio: "查看工作室项目",
  discuss: "查看讨论群",
  song: "写歌",
  route: "查路线",
  travel: "规划旅行",
  image: "生图",
  web_search: "搜索",
  fetch_card: "打开网页卡片",
  local_watch: "查看本地监控",
  external: "外部工具",
  external_tools: "外部工具",
};

export function evolutionDomainLabel(domain: string): string {
  const key = (domain || "").trim().toLowerCase();
  if (!key) return "通用偏好";
  return DOMAIN_LABELS[key] ?? domain.trim();
}

export function evolutionStatusInfo(
  lesson: Pick<EvolutionLesson, "status" | "pinned">,
): {
  label: string;
  tone: EvolutionBadgeTone;
  isPinned: boolean;
} {
  const status = (lesson.status || "").trim().toLowerCase();
  const isPinned = Boolean(lesson.pinned) && status === "active";
  if (isPinned) {
    return { label: "已置顶", tone: "amber", isPinned: true };
  }
  if (status === "active") {
    return { label: "已启用", tone: "neutral", isPinned: false };
  }
  if (status === "tentative") {
    return { label: "观察中", tone: "amber", isPinned: false };
  }
  if (status === "demoted") {
    return { label: "已降权", tone: "danger", isPinned: false };
  }
  return { label: "待定", tone: "neutral", isPinned: false };
}

export function formatEvolutionTimestampMs(raw: number | string | undefined): number | null {
  if (typeof raw === "number" && Number.isFinite(raw) && raw > 0) {
    return raw < 1e12 ? raw * 1000 : raw;
  }
  if (typeof raw === "string" && raw.trim()) {
    const asNumber = Number(raw);
    if (Number.isFinite(asNumber) && asNumber > 0) {
      return asNumber < 1e12 ? asNumber * 1000 : asNumber;
    }
    const parsed = Date.parse(raw);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

const STATUS_ORDER: Record<string, number> = {
  active: 2,
  tentative: 1,
  demoted: 0,
};

export function sortEvolutionLessons(lessons: readonly EvolutionLesson[]): EvolutionLesson[] {
  return [...lessons].sort((a, b) => {
    const aPinned = Boolean(a.pinned) && a.status === "active" ? 1 : 0;
    const bPinned = Boolean(b.pinned) && b.status === "active" ? 1 : 0;
    if (aPinned !== bPinned) return bPinned - aPinned;
    const aRank = STATUS_ORDER[(a.status || "").toLowerCase()] ?? -1;
    const bRank = STATUS_ORDER[(b.status || "").toLowerCase()] ?? -1;
    if (aRank !== bRank) return bRank - aRank;
    const aTs = formatEvolutionTimestampMs(a.updated_at) ?? 0;
    const bTs = formatEvolutionTimestampMs(b.updated_at) ?? 0;
    if (aTs !== bTs) return bTs - aTs;
    return (a.id || "").localeCompare(b.id || "");
  });
}

export function applyPatchedLesson(
  lessons: readonly EvolutionLesson[],
  updated: EvolutionLesson,
): EvolutionLesson[] {
  let replaced = false;
  const next = lessons.map(item => {
    if (item.id === updated.id) {
      replaced = true;
      return updated;
    }
    return item;
  });
  return sortEvolutionLessons(replaced ? next : [...next, updated]);
}

async function defaultEvolutionFetch(path: string, init?: RequestInit): Promise<Response> {
  const [{ apiFetch }, { API_BASE }] = await Promise.all([
    import("@/lib/auth"),
    import("@/lib/config"),
  ]);
  return apiFetch(`${API_BASE}${path}`, { ...init, cache: "no-store" });
}

async function evolutionRequest<T>(
  path: string,
  init: RequestInit = {},
  fetcher?: EvolutionFetcher,
): Promise<T> {
  const doFetch = fetcher ?? defaultEvolutionFetch;
  const response = await doFetch(path, init);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : "";
    const message = detail || (response.status === 409 ? "状态已变更，请刷新后重试" : "操作失败，请稍后重试");
    throw new EvolutionMemoryError(message, response.status, detail);
  }
  return data as T;
}

export async function fetchEvolutionLessons(
  signal?: AbortSignal,
  fetcher?: EvolutionFetcher,
): Promise<EvolutionStateResponse> {
  const data = await evolutionRequest<EvolutionStateResponse>(
    "/me/evolution",
    { signal },
    fetcher,
  );
  return {
    username: typeof data?.username === "string" ? data.username : "",
    revision: typeof data?.revision === "number" ? data.revision : 0,
    lessons: Array.isArray(data?.lessons) ? sortEvolutionLessons(data.lessons) : [],
  };
}

export async function updateEvolutionLesson(
  lessonId: string,
  action: EvolutionLessonAction,
  signal?: AbortSignal,
  fetcher?: EvolutionFetcher,
): Promise<EvolutionPatchResponse> {
  return evolutionRequest<EvolutionPatchResponse>(
    `/me/evolution/lessons/${encodeURIComponent(lessonId)}`,
    {
      method: "PATCH",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    },
    fetcher,
  );
}

export async function deleteEvolutionLesson(
  lessonId: string,
  signal?: AbortSignal,
  fetcher?: EvolutionFetcher,
): Promise<EvolutionDeleteResponse> {
  const data = await evolutionRequest<EvolutionDeleteResponse>(
    `/me/evolution/lessons/${encodeURIComponent(lessonId)}`,
    { method: "DELETE", signal },
    fetcher,
  );
  return {
    ...data,
    lessons: Array.isArray(data?.lessons) ? sortEvolutionLessons(data.lessons) : [],
  };
}
