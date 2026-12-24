import { apiJson } from "@/lib/agents";
import { API_BASE } from "@/lib/config";

export type AssemblySubtitleStyle = "default" | "cinematic" | "soft" | "none";
export type AssemblyRenderStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";
export type AssemblyBgmSource = "none" | "song" | "upload";
export type AssemblyTransition = "cut" | "crossfade";
export type AssemblyResolution = "720P" | "1080P";

export interface AssemblyDialogueLine {
  speaker?: string;
  speaker_item_id?: string | null;
  text?: string;
  role?: string;
  direction?: string;
  [key: string]: unknown;
}

export interface AssemblyDubAsset {
  id: string;
  version_no: number;
  line_index: number;
  speaker?: string | null;
  text?: string | null;
  duration_s?: number | null;
  selected?: boolean;
  created_at?: string;
  role?: string;
  meta?: Record<string, unknown> | null;
  [key: string]: unknown;
}

export interface AssemblyDubJob {
  id: string;
  status: string;
  kind?: string;
  task?: string | null;
  shot_id?: string | null;
  line_index?: number | null;
  speaker?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  result_asset_id?: string | null;
  params?: Record<string, unknown> | null;
  params_json?: string | Record<string, unknown> | null;
  created_at?: string;
  updated_at?: string;
  [key: string]: unknown;
}

export interface AssemblyShot {
  id: string;
  storyboard_id: string;
  shot_no: number;
  edit_duration_s?: number | null;
  dialogue_lines: AssemblyDialogueLine[];
  video_asset_id?: string | null;
  status: string;
  dubs: AssemblyDubAsset[];
  dub_jobs: AssemblyDubJob[];
  [key: string]: unknown;
}

export interface AssemblyStoryboard {
  id: string;
  status: string;
  episode_no?: number;
  aspect?: string;
  tags?: Record<string, unknown> | null;
  shots: AssemblyShot[];
  [key: string]: unknown;
}

export interface AssemblyEpisode {
  no: number;
  id?: string;
  title?: string;
  est_seconds?: number;
  [key: string]: unknown;
}

export interface AssemblyBgmSong {
  id: string;
  project_id?: string;
  title: string;
  duration_s?: number | null;
  created_at?: string;
  [key: string]: unknown;
}

export interface AssemblyBgmAsset {
  id: string;
  project_id?: string;
  kind?: string;
  source?: string;
  role?: string;
  duration_s?: number | null;
  bytes?: number | null;
  has_audio?: number | boolean | null;
  meta?: Record<string, unknown> | null;
  created_at?: string;
  filename?: string | null;
  [key: string]: unknown;
}

export interface AssemblyRenderParams {
  warnings?: string[];
  effective_subtitle_style?: string;
  resolution?: string;
  transition?: string;
  transition_s?: number;
  bgm_loop?: boolean;
  include_shot_audio?: boolean;
  shot_audio_volume?: number;
  include_dubbing?: boolean;
  dubbing_volume?: number;
  subtitle_overrides?: unknown;
  stats_recorded?: boolean;
  subtitle_rel_path?: string;
  [key: string]: unknown;
}

export interface AssemblyRender {
  id: string;
  storyboard_id?: string;
  project_id?: string;
  owner?: string;
  episode_no?: number;
  status: AssemblyRenderStatus;
  bgm_source: AssemblyBgmSource | null;
  bgm_ref_id?: string | null;
  bgm_volume?: number | null;
  subtitle_style: AssemblySubtitleStyle | null;
  subtitle_asset_id?: string | null;
  video_asset_id?: string | null;
  duration_s?: number | null;
  error_code?: string | null;
  error_message?: string | null;
  params?: AssemblyRenderParams | null;
  created_at?: string;
  updated_at?: string;
  finished_at?: string | null;
  [key: string]: unknown;
}

export interface AssemblyMissingVoiceCharacter {
  id: string;
  name?: string;
  [key: string]: unknown;
}

export interface AssemblyEpisodeOverview {
  episode_no: number;
  title: string;
  est_seconds?: number;
  storyboard_id?: string | null;
  storyboard_status?: string | null;
  shot_count: number;
  video_count: number;
  approved: boolean;
  dub_line_count: number;
  dubbed_count: number;
  render_count: number;
  latest_render?: AssemblyRender | null;
  [key: string]: unknown;
}

export interface AssemblyOverview {
  aspect?: string;
  episodes: AssemblyEpisodeOverview[];
  [key: string]: unknown;
}

export interface AssemblyDetail {
  episode: AssemblyEpisode;
  aspect?: string;
  setup?: Record<string, unknown> | null;
  storyboard: AssemblyStoryboard | null;
  ready_to_render: boolean;
  all_videos_ready: boolean;
  missing_video_shots: number[];
  missing_voice_characters: AssemblyMissingVoiceCharacter[];
  uploaded_bgms: AssemblyBgmAsset[];
  renders: AssemblyRender[];
  active_render: AssemblyRender | null;
  inflight: boolean;
  [key: string]: unknown;
}

export interface AssemblyDubbingQuoteItem {
  shot_id: string;
  shot_no?: number | null;
  line_index: number;
  speaker?: string | null;
  text: string;
  engine?: string | null;
  est: number;
  currency: string;
  [key: string]: unknown;
}

export interface AssemblyDubbingQuote {
  id: string;
  kind: "assembly_dubbing";
  items: AssemblyDubbingQuoteItem[];
  total: number;
  currency: "CNY";
  expires_at: string;
  [key: string]: unknown;
}

export interface AssemblyDubbingQuoteInput {
  shot_ids: string[] | null;
  overwrite: boolean;
}

export interface AssemblyDubbingSelectInput {
  asset_id: string | null;
  line_index: number;
}

export interface AssemblyRenderCreateInput {
  bgm_source: AssemblyBgmSource;
  bgm_ref_id: string | null;
  bgm_volume: number;
  subtitle_style: AssemblySubtitleStyle;
  resolution: AssemblyResolution;
  transition: AssemblyTransition;
  transition_s: number;
  bgm_loop: boolean;
  include_shot_audio: boolean;
  shot_audio_volume: number;
  include_dubbing: boolean;
  dubbing_volume: number;
  subtitle_overrides?: unknown[] | null;
}

const root = `${API_BASE}/studio`;
const projectPath = (id: string) => `${root}/projects/${encodeURIComponent(id)}`;
const storyboardPath = (id: string) => `${root}/storyboards/${encodeURIComponent(id)}`;
const shotPath = (id: string) => `${root}/shots/${encodeURIComponent(id)}`;
const renderPath = (id: string) => `${root}/renders/${encodeURIComponent(id)}`;
const jsonPost = (body: unknown, signal?: AbortSignal): RequestInit => ({
  method: "POST",
  signal,
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

export const getAssemblyOverview = (pid: string, signal?: AbortSignal) =>
  apiJson<AssemblyOverview>(`${projectPath(pid)}/assembly`, { signal, cache: "no-store" });

export const getEpisodeAssembly = (pid: string, episodeNo: number, signal?: AbortSignal) =>
  apiJson<AssemblyDetail>(`${projectPath(pid)}/episodes/${encodeURIComponent(String(episodeNo))}/assembly`, { signal, cache: "no-store" });

export const quoteAssemblyDubbing = (storyboardId: string, body: AssemblyDubbingQuoteInput, signal?: AbortSignal) =>
  apiJson<AssemblyDubbingQuote>(`${storyboardPath(storyboardId)}/dubbing/quote`, jsonPost(body, signal));

export const startAssemblyDubbing = (storyboardId: string, quoteId: string, signal?: AbortSignal) =>
  apiJson<AssemblyDetail>(`${storyboardPath(storyboardId)}/dubbing/start`, jsonPost({ quote_id: quoteId }, signal));

export const selectShotDubbing = (shotId: string, assetId: string | null, lineIndex = 0, signal?: AbortSignal) =>
  apiJson<AssemblyDubAsset[]>(`${shotPath(shotId)}/dubbing/select`, jsonPost({ asset_id: assetId ?? null, line_index: lineIndex }, signal));

export const listAssemblyBgmSongs = (pid: string, signal?: AbortSignal) =>
  apiJson<AssemblyBgmSong[]>(`${projectPath(pid)}/bgm/songs`, { signal, cache: "no-store" });

export async function uploadAssemblyBgm(pid: string, file: File, signal?: AbortSignal): Promise<AssemblyBgmAsset> {
  const body = new FormData();
  body.append("file", file);
  return apiJson<AssemblyBgmAsset>(`${projectPath(pid)}/bgm/upload`, { method: "POST", body, signal });
}

export const createAssemblyRender = (storyboardId: string, input: AssemblyRenderCreateInput, signal?: AbortSignal) =>
  apiJson<AssemblyRender>(`${storyboardPath(storyboardId)}/renders`, jsonPost(input, signal));

export const getAssemblyRender = (renderId: string, signal?: AbortSignal) =>
  apiJson<AssemblyRender>(`${renderPath(renderId)}`, { signal, cache: "no-store" });

export const cancelAssemblyRender = (renderId: string, signal?: AbortSignal) =>
  apiJson<AssemblyRender>(`${renderPath(renderId)}/cancel`, jsonPost(undefined, signal));

export const assemblyDownloadUrl = (renderId: string) => `${renderPath(renderId)}/download`;

export function assemblySubtitleUrl(renderId: string, format: "srt" | "vtt" = "srt"): string {
  return `${renderPath(renderId)}/subtitle?format=${encodeURIComponent(format)}`;
}

export function assemblyStatusLabel(status: string | null | undefined): string {
  const labels: Record<string, string> = {
    queued: "排队中",
    running: "合成中",
    succeeded: "已完成",
    failed: "合成失败",
    cancelled: "已取消",
  };
  return labels[status ?? ""] ?? (status || "未知状态");
}

export function assemblySubtitleStyleLabel(style: string | null | undefined): string {
  const labels: Record<string, string> = {
    default: "默认硬字幕",
    cinematic: "电影极简硬字幕",
    soft: "软字幕",
    none: "无字幕",
  };
  return labels[style ?? ""] ?? (style || "默认硬字幕");
}

export function assemblyBgmSourceLabel(source: string | null | undefined): string {
  const labels: Record<string, string> = {
    none: "无配乐",
    song: "写歌工坊",
    upload: "本地上传",
  };
  return labels[source ?? ""] ?? (source || "无配乐");
}

export function assemblyTransitionLabel(transition: string | null | undefined): string {
  const labels: Record<string, string> = {
    cut: "硬切",
    crossfade: "叠化",
  };
  return labels[transition ?? ""] ?? (transition || "硬切");
}

export function assemblyResolutionLabel(resolution: string | null | undefined): string {
  const normalized = String(resolution ?? "").toUpperCase();
  if (normalized === "720P" || normalized === "1080P") return normalized;
  return normalized || "720P";
}

export function assemblyErrorCodeLabel(code: string | null | undefined): string {
  if (!code) return "";
  const labels: Record<string, string> = {
    restart_interrupted: "服务重启导致本地合成中断，可重新免费合成",
    render_timeout: "本地合成超时，请调低清晰度或缩短成片后重试",
    ffmpeg_failed: "本地 ffmpeg 合成失败，请检查素材后重试",
    render_cancelled: "合成已取消",
    cancelled: "合成已取消",
    render_failed: "本地合成失败，请稍后重试",
    ffmpeg_missing: "当前运行环境未找到 ffmpeg，暂时无法本地合成",
    invalid_input: "合成参数或素材无效，请检查后重试",
  };
  return labels[code] ?? code;
}

export function formatAssemblyMoney(amount: number): string {
  const value = Number(amount);
  return `¥${(Number.isFinite(value) ? value : 0).toFixed(4)}`;
}

export function formatAssemblyDate(value: string | null | undefined): string {
  if (!value) return "";
  const normalized = /[zZ]$|[+-]\d\d:\d\d$/.test(value) ? value : `${value.replace(" ", "T")}Z`;
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { hour12: false });
}

export function assemblyInflight(detail: AssemblyDetail | null | undefined): boolean {
  if (!detail) return false;
  if (detail.inflight) return true;
  const active = detail.active_render;
  if (active && (active.status === "queued" || active.status === "running")) return true;
  return Array.isArray(detail.renders)
    && detail.renders.some(render => render && (render.status === "queued" || render.status === "running"));
}
