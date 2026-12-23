import { apiJson } from "@/lib/agents";
import { API_BASE } from "@/lib/config";

export type StoryboardVideoModel = "wan" | "seedance";
export type StoryboardResolution = "480P" | "720P" | "1080P";
export type StoryboardAspect = "16:9" | "9:16";
export type StoryboardCurrency = "CNY" | "USD";

export type StoryboardSceneType =
  | "dialogue" | "establishing" | "confrontation" | "fight" | "chase" | "reveal" | "monologue"
  | "flashback" | "ensemble" | "montage" | "twist" | "intimacy" | "phone-call" | "process-closeup"
  | "explainer" | "scare" | "investigation";
export type StoryboardPositionCardType = "opening-hook" | "cliffhanger";
export type StoryboardPosition = "opening" | "body" | "ending";
export type StoryboardPace = "fast" | "mid" | "slow";
export type StoryboardRealism = "photoreal" | "anime" | "3d";
export type StoryboardSetting = "interior" | "exterior" | "mixed";
export type StoryboardSensitive = "face_closeup" | "structure" | "material" | "giant_offscreen" | "ip_risk";
export type StoryboardQuoteKind = "storyboard_plan" | "storyboard_shot_regen" | "storyboard_keyframes" | "storyboard_frame_qc" | "storyboard_videos";

export interface StoryboardTags {
  scene_type: StoryboardSceneType;
  position: StoryboardPosition;
  pace: StoryboardPace;
  emotion: string;
  cast_count: number;
  realism: StoryboardRealism;
  setting: StoryboardSetting;
  sensitive: StoryboardSensitive[];
}

export interface StoryboardPendingItem { id?: string; name?: string; kind?: string }
export interface StoryboardG1Item {
  id?: string; bible_id?: string; kind?: string; name?: string; status?: string;
  approved_asset_id?: string | null; voice_asset_id?: string | null;
}
export interface StoryboardG1 {
  episode_no?: number;
  episode_id?: string | null;
  episode_title?: string;
  g0_approved?: boolean;
  setup_confirmed?: boolean;
  style_chosen?: boolean;
  keyframe_size?: string;
  ready: boolean;
  total: number;
  approved: number;
  skipped?: number;
  pending?: number;
  pending_items?: StoryboardPendingItem[];
  missing_voices?: StoryboardPendingItem[];
  items?: StoryboardG1Item[];
}

export interface StoryboardSummary {
  id: string;
  status: string;
  shot_count: number;
  keyframe_count: number;
  video_count: number;
  lint_warn_count: number;
  updated_at?: string;
  revision?: number;
}

export interface StoryboardEpisodeOverview {
  episode_no: number;
  title?: string;
  est_seconds?: number;
  g1?: StoryboardG1 | null;
  storyboard?: StoryboardSummary | null;
}

export interface StoryboardOverview {
  g0_approved: boolean;
  setup_confirmed: boolean;
  style_chosen: boolean;
  aspect?: string;
  episodes: StoryboardEpisodeOverview[];
}

export interface FrameQcCheck { passed?: boolean; notes?: string }
export interface FrameQcOutput {
  structure?: FrameQcCheck | null;
  materials?: FrameQcCheck | null;
  physics?: FrameQcCheck | null;
  realistic_frontal_face?: FrameQcCheck | null;
}
export interface FrameQc {
  job_id?: string | null;
  model?: string | null;
  output?: FrameQcOutput | null;
  warnings?: string[];
  checked_at?: string | null;
}

export interface StoryboardKeyframeMeta {
  prompt?: string;
  frame_qc?: FrameQc | null;
  [key: string]: unknown;
}
export interface StoryboardKeyframe {
  id: string;
  version_no?: number;
  created_at?: string;
  archived?: boolean | number;
  width?: number | null;
  height?: number | null;
  meta?: StoryboardKeyframeMeta | null;
}

export interface StoryboardJob {
  id: string;
  kind?: string;
  task?: string | null;
  status: string;
  provider?: string | null;
  model?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  result_asset_id?: string | null;
  task_id?: string | null;
  needs_recheck?: number | boolean | null;
  created_at?: string;
  updated_at?: string;
  [key: string]: unknown;
}

export interface StoryboardLint {
  shot_no?: number | null;
  rule_id?: string;
  level?: "warn" | "info" | string;
  message?: string;
}

export interface StoryboardReviewIssue {
  severity?: "must" | "should" | string;
  kind?: string;
  where?: string;
  source_ref?: string | null;
  problem?: string;
  suggestion?: string;
}

export interface StoryboardReview {
  provider?: string;
  model?: string;
  status?: string;
  verdict?: string | null;
  summary?: string | null;
  issues?: StoryboardReviewIssue[];
}

export interface StoryboardDialogueLine {
  speaker?: string;
  speaker_item_id?: string | null;
  text?: string;
  role?: string;
  direction?: string;
  [key: string]: unknown;
}

export interface StoryboardShot {
  id: string;
  storyboard_id: string;
  project_id?: string;
  owner?: string;
  shot_no: number;
  beat?: string;
  shot_size?: string;
  angle?: string;
  camera?: string;
  action?: string;
  first_frame_prompt?: string;
  video_prompt?: string;
  sound_intent?: string;
  edit_duration_s?: number;
  gen_duration_s?: number;
  asset_ids?: string[];
  dialogue_lines?: Array<StoryboardDialogueLine | string>;
  dialogue?: string;
  sensitive?: string[];
  basis?: string[];
  keyframe_asset_id?: string | null;
  keyframe_job_id?: string | null;
  video_asset_id?: string | null;
  video_job_id?: string | null;
  status: string;
  created_at?: string;
  updated_at?: string;
  keyframes?: StoryboardKeyframe[];
  keyframe_job?: StoryboardJob | null;
  video_job?: StoryboardJob | null;
  qc_job?: StoryboardJob | null;
  regen_job?: StoryboardJob | null;
  frame_qc?: FrameQc | null;
}

export interface StoryboardStoryboard {
  id: string;
  project_id?: string;
  owner?: string;
  breakdown_id?: string | null;
  episode_id?: string | null;
  episode_no?: number;
  status: string;
  template_id?: string | null;
  deviations?: string;
  video_model?: StoryboardVideoModel | string;
  aspect?: StoryboardAspect | string;
  tags?: StoryboardTags | Record<string, unknown>;
  lint?: StoryboardLint[];
  review?: StoryboardReview | null;
  brain_job_id?: string | null;
  revision?: number;
  created_at?: string;
  updated_at?: string;
  shots: StoryboardShot[];
}

export interface StoryboardSetup {
  aspect?: string;
  resolution?: StoryboardResolution | string;
  video_model?: StoryboardVideoModel | string;
  language?: string;
  sheet_size?: string;
  confirmed_at?: string;
}

export interface StoryboardEpisode {
  no: number;
  id?: string;
  title?: string;
  est_seconds?: number;
  source_range?: string;
}

export interface StoryboardAvailableItem {
  id: string;
  bible_id?: string;
  kind?: string;
  name?: string;
  approved_asset_id?: string | null;
  voice_asset_id?: string | null;
  locked_features?: string;
}

export interface StoryboardDetail {
  episode: StoryboardEpisode;
  g1?: StoryboardG1 | null;
  setup?: StoryboardSetup | null;
  aspect?: string;
  keyframe_size?: string;
  review_provider?: string;
  brain_provider?: string;
  available_items?: StoryboardAvailableItem[];
  storyboard?: StoryboardStoryboard | null;
  active_plan_job?: StoryboardJob | null;
  active_review_job?: StoryboardJob | null;
  inflight?: boolean;
}

export interface StoryboardQuoteLine {
  item_id?: string | null;
  name: string;
  versions?: number;
  unit?: number;
  est: number;
  currency?: StoryboardCurrency;
  shot_id?: string | null;
  shot_no?: number | null;
  [key: string]: unknown;
}

export interface StoryboardQuote {
  id: string;
  kind: StoryboardQuoteKind;
  items: StoryboardQuoteLine[];
  total: number | null;
  currency: StoryboardCurrency | "mixed";
  totals?: { CNY: number; USD: number };
  expires_at: string;
  aspect?: string | null;
  keyframe_size?: string | null;
  provider?: string | null;
  model?: string | null;
  meta?: Record<string, unknown>;
}

export interface StoryboardShotPatch {
  beat?: string;
  shot_size?: string;
  angle?: string;
  camera?: string;
  action?: string;
  first_frame_prompt?: string;
  video_prompt?: string;
  sound_intent?: string;
  edit_duration_s?: number;
  gen_duration_s?: number;
  asset_ids?: string[];
  dialogue_lines?: StoryboardDialogueLine[];
  sensitive?: string[];
  basis?: string[];
  status?: string;
}

export interface StoryboardKeyframeRequest {
  shot_id: string;
  versions: number;
  extra_prompt?: string;
  reference_asset_ids?: string[];
  use_prev_keyframe?: boolean;
}

export interface StoryboardPlanQuoteInput {
  tags: StoryboardTags;
  target_seconds?: number | null;
  video_model?: StoryboardVideoModel | null;
  use_kb?: boolean;
  use_review?: boolean;
}

export interface StoryboardVideoQuoteInput {
  shot_ids: string[];
  provider?: StoryboardVideoModel | null;
  resolution?: StoryboardResolution | null;
  audio?: boolean;
}

const root = `${API_BASE}/studio`;
const projectPath = (id: string) => `${root}/projects/${encodeURIComponent(id)}`;
const episodePath = (pid: string, episodeNo: number | string) =>
  `${projectPath(pid)}/episodes/${encodeURIComponent(String(episodeNo))}/storyboard`;
const shotPath = (id: string) => `${root}/shots/${encodeURIComponent(id)}`;
const storyboardPath = (id: string) => `${root}/storyboards/${encodeURIComponent(id)}`;
const post = (body: unknown, signal?: AbortSignal): RequestInit => ({
  method: "POST", signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});
const patch = (body: unknown, signal?: AbortSignal): RequestInit => ({
  ...post(body, signal), method: "PATCH",
});

export const getStoryboardOverview = (pid: string, signal?: AbortSignal) =>
  apiJson<StoryboardOverview>(`${projectPath(pid)}/storyboards`, { signal, cache: "no-store" });

export const getEpisodeStoryboard = (pid: string, episodeNo: number, signal?: AbortSignal) =>
  apiJson<StoryboardDetail>(episodePath(pid, episodeNo), { signal, cache: "no-store" });

export const quoteStoryboardPlan = (pid: string, episodeNo: number, body: StoryboardPlanQuoteInput, signal?: AbortSignal) =>
  apiJson<StoryboardQuote>(`${episodePath(pid, episodeNo)}/quote`, post(body, signal));

export const startStoryboardPlan = (pid: string, episodeNo: number, quoteId: string, signal?: AbortSignal) =>
  apiJson<StoryboardDetail>(`${episodePath(pid, episodeNo)}/start`, post({ quote_id: quoteId }, signal));

export const patchStoryboardShot = (shotId: string, fields: StoryboardShotPatch, signal?: AbortSignal) =>
  apiJson<{ shot?: StoryboardShot; lint?: StoryboardLint[] }>(shotPath(shotId), patch(fields, signal));

export const quoteStoryboardShotRegen = (shotId: string, body: { instruction: string; use_kb?: boolean }, signal?: AbortSignal) =>
  apiJson<StoryboardQuote>(`${shotPath(shotId)}/regenerate/quote`, post(body, signal));

export const startStoryboardShotRegen = (shotId: string, quoteId: string, signal?: AbortSignal) =>
  apiJson<StoryboardDetail | Record<string, unknown>>(`${shotPath(shotId)}/regenerate/start`, post({ quote_id: quoteId }, signal));

export const selectStoryboardKeyframe = (shotId: string, assetId: string, signal?: AbortSignal) =>
  apiJson<StoryboardShot>(`${shotPath(shotId)}/keyframe/select`, post({ asset_id: assetId }, signal));

export const quoteStoryboardKeyframes = (storyboardId: string, items: StoryboardKeyframeRequest[], signal?: AbortSignal) =>
  apiJson<StoryboardQuote>(`${storyboardPath(storyboardId)}/keyframes/quote`, post({ items }, signal));

export const startStoryboardKeyframes = (storyboardId: string, quoteId: string, signal?: AbortSignal) =>
  apiJson<StoryboardDetail>(`${storyboardPath(storyboardId)}/keyframes/start`, post({ quote_id: quoteId }, signal));

export const quoteStoryboardFrameQc = (storyboardId: string, shotIds: string[], signal?: AbortSignal) =>
  apiJson<StoryboardQuote>(`${storyboardPath(storyboardId)}/frame-qc/quote`, post({ shot_ids: shotIds }, signal));

export const startStoryboardFrameQc = (storyboardId: string, quoteId: string, signal?: AbortSignal) =>
  apiJson<StoryboardDetail>(`${storyboardPath(storyboardId)}/frame-qc/start`, post({ quote_id: quoteId }, signal));

export const quoteStoryboardVideos = (storyboardId: string, body: StoryboardVideoQuoteInput, signal?: AbortSignal) =>
  apiJson<StoryboardQuote>(`${storyboardPath(storyboardId)}/videos/quote`, post(body, signal));

export const startStoryboardVideos = (storyboardId: string, quoteId: string, signal?: AbortSignal) =>
  apiJson<StoryboardDetail>(`${storyboardPath(storyboardId)}/videos/start`, post({ quote_id: quoteId }, signal));

export const approveStoryboard = (storyboardId: string, signal?: AbortSignal) =>
  apiJson<StoryboardDetail>(`${storyboardPath(storyboardId)}/approve`, { method: "POST", signal });

export function storyboardInflight(detail: StoryboardDetail | null): boolean {
  return !!detail?.inflight;
}

export const formatStoryboardMoney = (amount: number, currency: StoryboardCurrency) => {
  const value = Number(amount);
  return `${currency === "CNY" ? "¥" : "$"}${(Number.isFinite(value) ? value : 0).toFixed(4)}`;
};

export const storyboardQuoteLineCurrency = (line: StoryboardQuoteLine, quote: StoryboardQuote): StoryboardCurrency => {
  if (line.currency === "CNY" || line.currency === "USD") return line.currency;
  return quote.currency === "USD" ? "USD" : "CNY";
};

export const storyboardQuoteLineLabel = (line: StoryboardQuoteLine, quote: StoryboardQuote): string => {
  const currency = storyboardQuoteLineCurrency(line, quote);
  const est = formatStoryboardMoney(line.est, currency);
  if (typeof line.versions === "number" && typeof line.unit === "number") {
    return `${line.versions} 版 × ${formatStoryboardMoney(line.unit, currency)} = ${est}`;
  }
  if (typeof line.versions === "number") return `${line.versions} 版 · ${est}`;
  return est;
};

export function storyboardQuoteTotalText(quote: StoryboardQuote): string {
  if (quote.currency === "mixed") {
    const totals = quote.totals;
    if (totals) {
      const parts = (["CNY", "USD"] as const)
        .filter(currency => Number(totals[currency]) > 0)
        .map(currency => formatStoryboardMoney(totals[currency], currency));
      if (parts.length > 0) return parts.join(" + ");
    }
    const sums = { CNY: 0, USD: 0 };
    for (const line of Array.isArray(quote.items) ? quote.items : []) {
      const currency = storyboardQuoteLineCurrency(line, quote);
      sums[currency] += Number(line.est) || 0;
    }
    const parts = (["CNY", "USD"] as const)
      .filter(currency => sums[currency] > 0)
      .map(currency => formatStoryboardMoney(sums[currency], currency));
    return parts.length > 0 ? parts.join(" + ") : formatStoryboardMoney(0, "CNY");
  }
  const total = quote.total ?? quote.totals?.[quote.currency];
  return formatStoryboardMoney(total ?? 0, quote.currency);
}

export const storyboardSceneTypeOptions: { id: StoryboardSceneType; label: string }[] = [
  { id: "dialogue", label: "对话（两人静态）" },
  { id: "establishing", label: "环境建立 / 定场" },
  { id: "confrontation", label: "争执对峙" },
  { id: "fight", label: "打斗" },
  { id: "chase", label: "追逐" },
  { id: "reveal", label: "悬疑揭示" },
  { id: "monologue", label: "情感独白 / 内心戏" },
  { id: "flashback", label: "回忆闪回" },
  { id: "ensemble", label: "群戏" },
  { id: "montage", label: "过场蒙太奇" },
  { id: "twist", label: "反转" },
  { id: "intimacy", label: "告白 / 亲密" },
  { id: "phone-call", label: "电话 / 远程对话" },
  { id: "process-closeup", label: "工艺操作 / 动作特写" },
  { id: "explainer", label: "讲解科普（竖屏）" },
  { id: "scare", label: "惊吓 / 恐怖" },
  { id: "investigation", label: "调查 / 搜索" },
];
export const storyboardPositionCardOptions: { id: StoryboardPositionCardType; label: string; selectable: boolean }[] = [
  { id: "opening-hook", label: "开场钩子", selectable: false },
  { id: "cliffhanger", label: "结尾悬念", selectable: false },
];
export const storyboardPositionCards = storyboardPositionCardOptions;
export const storyboardPositionSceneTypes: StoryboardPositionCardType[] = ["opening-hook", "cliffhanger"];
export const storyboardContentSceneTypes: StoryboardSceneType[] = storyboardSceneTypeOptions.map(option => option.id);

export const storyboardPositionOptions: { id: StoryboardPosition; label: string }[] = [
  { id: "body", label: "片中（默认）" },
  { id: "opening", label: "开场钩子" },
  { id: "ending", label: "结尾悬念" },
];
export const storyboardPaceOptions: { id: StoryboardPace; label: string }[] = [
  { id: "fast", label: "快" },
  { id: "mid", label: "中" },
  { id: "slow", label: "慢" },
];
export const storyboardRealismOptions: { id: StoryboardRealism; label: string }[] = [
  { id: "photoreal", label: "写实" },
  { id: "anime", label: "动漫" },
  { id: "3d", label: "3D" },
];
export const storyboardSettingOptions: { id: StoryboardSetting; label: string }[] = [
  { id: "interior", label: "室内" },
  { id: "exterior", label: "室外" },
  { id: "mixed", label: "室内外混合" },
];
export const storyboardSensitiveOptions: { id: StoryboardSensitive; label: string }[] = [
  { id: "face_closeup", label: "近脸" },
  { id: "structure", label: "结构" },
  { id: "material", label: "材质" },
  { id: "giant_offscreen", label: "画外巨物" },
  { id: "ip_risk", label: "IP 风险" },
];
export const storyboardVideoModelOptions: { id: StoryboardVideoModel; label: string }[] = [
  { id: "wan", label: "万相" },
  { id: "seedance", label: "Seedance" },
];
export const storyboardResolutionOptions: StoryboardResolution[] = ["480P", "720P", "1080P"];

const findOptionLabel = <T extends string>(options: { id: T; label: string }[], value: string | null | undefined, fallback = "—") =>
  options.find(option => option.id === value)?.label ?? (value || fallback);

export const storyboardSceneTypeLabel = (value: string | null | undefined) => {
  const sceneType = storyboardSceneTypeOptions.find(option => option.id === value);
  if (sceneType) return sceneType.label;
  const positionCard = storyboardPositionCardOptions.find(option => option.id === value);
  if (positionCard) return positionCard.label;
  return value || "—";
};
export const storyboardPositionLabel = (value: string | null | undefined) => findOptionLabel(storyboardPositionOptions, value);
export const storyboardPaceLabel = (value: string | null | undefined) => findOptionLabel(storyboardPaceOptions, value);
export const storyboardRealismLabel = (value: string | null | undefined) => findOptionLabel(storyboardRealismOptions, value);
export const storyboardSettingLabel = (value: string | null | undefined) => findOptionLabel(storyboardSettingOptions, value);
export const storyboardSensitiveLabel = (value: string | null | undefined) => findOptionLabel(storyboardSensitiveOptions, value);
export const storyboardVideoModelLabel = (value: string | null | undefined) => findOptionLabel(storyboardVideoModelOptions, value, "万相");
export const storyboardResolutionLabel = (value: string | null | undefined) => {
  const normalized = String(value ?? "").toUpperCase();
  return (storyboardResolutionOptions as string[]).includes(normalized) ? normalized : (normalized || "480P");
};

export const storyboardStatusLabel = (status: string | null | undefined) => ({
  draft: "草稿", generating: "生成中", ready: "已生成", approved: "已批准", failed: "生成失败",
} as Record<string, string>)[status ?? ""] ?? (status || "未知状态");
export const storyboardShotStatusLabel = (status: string | null | undefined) => ({
  draft: "草稿", keyframe_ready: "关键帧就绪", video_ready: "视频就绪", approved: "已批准",
} as Record<string, string>)[status ?? ""] ?? (status || "未知状态");
export const storyboardQuoteKindLabel = (kind: StoryboardQuoteKind | string) => ({
  storyboard_plan: "整集拆镜",
  storyboard_shot_regen: "单镜重拆",
  storyboard_keyframes: "关键帧生成",
  storyboard_frame_qc: "看图质检",
  storyboard_videos: "视频提交",
} as Record<string, string>)[kind] ?? (kind || "分镜报价");
export const storyboardJobStatusLabel = (status: string | null | undefined) => ({
  queued: "排队中", submitting: "提交中", submitted: "已提交", running: "进行中", succeeded: "已完成", downloaded: "已完成",
  rejected: "被拒绝（未扣费）", uncertain: "结果不确定", failed: "失败", filtered: "被内容审核拦截（未扣费）",
  cancelled: "已取消", released: "已释放（确认未扣费）", expired: "结果已过期",
} as Record<string, string>)[status ?? ""] ?? (status || "未知状态");
export const storyboardLintLevelLabel = (level: string | null | undefined) => ({
  warn: "告警", info: "提示",
} as Record<string, string>)[level ?? ""] ?? (level || "提示");
export const storyboardShotSizeLabel = (value: string | null | undefined) => {
  const text = typeof value === "string" ? value.trim() : "";
  if (!text) return "—";
  const aliases: Record<string, string> = {
    ews: "大远景", ls: "远景", fs: "全景", mfs: "中远景", ms: "中景", mcu: "中近景",
    cu: "近景", ecu: "大特写", closeup: "特写", "close-up": "特写", "extreme-long-shot": "大远景",
    "long-shot": "远景", "full-shot": "全景", "medium-shot": "中景", "medium-close-up": "中近景",
  };
  return aliases[text.toLowerCase()] ?? text;
};
export const storyboardProviderLabel = (provider: string | null | undefined) => ({
  claude: "Claude", qwen: "千问", deepseek: "DeepSeek", off: "关闭",
} as Record<string, string>)[provider ?? ""] ?? (provider || "—");
export const storyboardReviewStatusLabel = (status: string | null | undefined) => ({
  queued: "审核排队中", running: "审核中", succeeded: "审核已完成", failed: "审核失败",
  uncertain: "审核结果不确定", rejected: "审核被拒绝", invalid_output: "审核输出不合格",
} as Record<string, string>)[status ?? ""] ?? (status || "审核状态未知");
export const storyboardReviewVerdictLabel = (verdict: string | null | undefined) => ({
  ok: "通过", issues: "有问题",
} as Record<string, string>)[verdict ?? ""] ?? (verdict || "—");

export function storyboardKeyframeSizeLabel(aspect?: string | null, keyframeSize?: string | null): "2560×1440" | "1440×2560" {
  const normalizedAspect = typeof aspect === "string" ? aspect.replace("：", ":").trim() : "";
  if (normalizedAspect === "9:16") return "1440×2560";
  if (normalizedAspect === "16:9") return "2560×1440";
  const normalizedSize = typeof keyframeSize === "string" ? keyframeSize.toLowerCase().replace(/×/g, "x").trim() : "";
  if (normalizedSize === "1440x2560") return "1440×2560";
  if (normalizedSize === "2560x1440") return "2560×1440";
  return "2560×1440";
}
export const storyboardKeyframeModelLabel = (aspect?: string | null, keyframeSize?: string | null) =>
  `Seedream 5.5 · ${storyboardKeyframeSizeLabel(aspect, keyframeSize)}`;

export function storyboardDialogueText(shot: Pick<StoryboardShot, "dialogue_lines" | "dialogue"> | null | undefined): string {
  if (!shot) return "";
  const parts: string[] = [];
  const lines = Array.isArray(shot.dialogue_lines) ? shot.dialogue_lines : [];
  for (const line of lines) {
    if (typeof line === "string") {
      if (line.trim()) parts.push(line.trim());
      continue;
    }
    if (!line || typeof line !== "object") continue;
    const speaker = typeof line.speaker === "string" ? line.speaker.trim() : "";
    const text = typeof line.text === "string" ? line.text.trim() : "";
    const direction = typeof line.direction === "string" ? line.direction.trim() : "";
    if (speaker || text) parts.push(`${speaker ? `${speaker}：` : ""}${text}${direction ? `（${direction}）` : ""}`);
  }
  if (parts.length === 0 && typeof shot.dialogue === "string" && shot.dialogue.trim()) parts.push(shot.dialogue.trim());
  return parts.join("\n");
}

export const FrameQcFieldLabels: { key: keyof FrameQcOutput; label: string }[] = [
  { key: "structure", label: "结构" },
  { key: "materials", label: "材质" },
  { key: "physics", label: "物理" },
  { key: "realistic_frontal_face", label: "写实正脸" },
];

export function storyboardFrameQcOutput(qc: FrameQc | null | undefined): FrameQcOutput | null {
  if (!qc || typeof qc !== "object") return null;
  const record = qc as unknown as Record<string, unknown>;
  if (record.output && typeof record.output === "object") return record.output as FrameQcOutput;
  const direct: FrameQcOutput = {};
  let found = false;
  for (const { key } of FrameQcFieldLabels) {
    const value = record[key as string];
    if (value && typeof value === "object") { (direct as Record<string, unknown>)[key as string] = value; found = true; }
  }
  return found ? direct : null;
}
