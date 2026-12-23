"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { EmptyState, ErrorNotice, LoadingState } from "@/components/novel/NovelStates";
import { ApiError } from "@/lib/agents";
import {
  cancelStudioJob, linkStudioTask, recheckStudioJob, releaseStudioJob, studioErrorMessage, type StudioProject,
} from "@/lib/studio";
import { useAccountRequest } from "@/lib/useAccountIdentity";
import {
  approveStoryboard, getEpisodeStoryboard, getStoryboardOverview, patchStoryboardShot,
  quoteStoryboardFrameQc, quoteStoryboardKeyframes, quoteStoryboardPlan, quoteStoryboardShotRegen,
  quoteStoryboardVideos, selectStoryboardKeyframe, startStoryboardFrameQc, startStoryboardKeyframes,
  startStoryboardPlan, startStoryboardShotRegen, startStoryboardVideos,
  storyboardInflight, storyboardJobStatusLabel, storyboardKeyframeModelLabel, storyboardLintLevelLabel,
  storyboardPaceOptions, storyboardPositionOptions, storyboardProviderLabel, storyboardRealismOptions,
  storyboardResolutionOptions, storyboardReviewStatusLabel, storyboardReviewVerdictLabel,
  storyboardSceneTypeOptions, storyboardSensitiveOptions, storyboardSettingOptions, storyboardStatusLabel,
  storyboardVideoModelLabel, storyboardVideoModelOptions,
  type FrameQc, type StoryboardAvailableItem, type StoryboardDetail, type StoryboardEpisode,
  type StoryboardEpisodeOverview, type StoryboardG1, type StoryboardJob, type StoryboardKeyframe,
  type StoryboardKeyframeMeta, type StoryboardKeyframeRequest, type StoryboardLint, type StoryboardOverview,
  type StoryboardPace, type StoryboardPlanQuoteInput, type StoryboardPosition, type StoryboardQuote,
  type StoryboardQuoteKind, type StoryboardRealism, type StoryboardResolution, type StoryboardReview,
  type StoryboardReviewIssue, type StoryboardSceneType, type StoryboardSensitive, type StoryboardSetting,
  type StoryboardSetup, type StoryboardShot, type StoryboardStoryboard, type StoryboardSummary, type StoryboardTags,
  type StoryboardVideoModel, type StoryboardVideoQuoteInput,
} from "@/lib/studio-storyboard";
import { breakdownFieldClass } from "./BreakdownDialog";
import StoryboardQuoteDialog from "./StoryboardQuoteDialog";
import StoryboardShotCard from "./StoryboardShotCard";

interface ActiveQuote {
  quote: StoryboardQuote;
  kind: StoryboardQuoteKind;
  episodeNo: number | null;
  shotId: string | null;
  storyboardId: string | null;
}

function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

function textOrNull(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const text = value.trim();
  return text ? text : null;
}

function numberOrZero(value: unknown): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function normalizeQuoteKind(value: unknown, fallback: StoryboardQuoteKind): StoryboardQuoteKind {
  if (value === "storyboard_plan" || value === "storyboard_shot_regen" || value === "storyboard_keyframes"
    || value === "storyboard_frame_qc" || value === "storyboard_videos") return value;
  return fallback;
}

function normalizeG1(raw: unknown): StoryboardG1 | null {
  const value = record(raw);
  if (!value) return null;
  const pendingItems = Array.isArray(value.pending_items)
    ? value.pending_items.filter(record).map(item => ({
      id: typeof item.id === "string" ? item.id : undefined,
      name: typeof item.name === "string" ? item.name : undefined,
      kind: typeof item.kind === "string" ? item.kind : undefined,
    }))
    : [];
  const missingVoices = Array.isArray(value.missing_voices)
    ? value.missing_voices.filter(record).map(item => ({
      id: typeof item.id === "string" ? item.id : undefined,
      name: typeof item.name === "string" ? item.name : undefined,
    }))
    : [];
  const items = Array.isArray(value.items)
    ? value.items.filter(record).map(item => ({
      id: typeof item.id === "string" ? item.id : undefined,
      bible_id: typeof item.bible_id === "string" ? item.bible_id : undefined,
      kind: typeof item.kind === "string" ? item.kind : undefined,
      name: typeof item.name === "string" ? item.name : undefined,
      status: typeof item.status === "string" ? item.status : undefined,
      approved_asset_id: typeof item.approved_asset_id === "string" ? item.approved_asset_id : null,
      voice_asset_id: typeof item.voice_asset_id === "string" ? item.voice_asset_id : null,
    }))
    : [];
  return {
    episode_no: typeof value.episode_no === "number" ? value.episode_no : undefined,
    episode_id: typeof value.episode_id === "string" ? value.episode_id : null,
    episode_title: typeof value.episode_title === "string" ? value.episode_title : undefined,
    g0_approved: Boolean(value.g0_approved),
    setup_confirmed: Boolean(value.setup_confirmed),
    style_chosen: Boolean(value.style_chosen),
    keyframe_size: typeof value.keyframe_size === "string" ? value.keyframe_size : undefined,
    ready: Boolean(value.ready),
    total: numberOrZero(value.total),
    approved: numberOrZero(value.approved),
    skipped: numberOrZero(value.skipped),
    pending: numberOrZero(value.pending),
    pending_items: pendingItems,
    missing_voices: missingVoices,
    items,
  };
}

function sanitizeOverview(raw: unknown): StoryboardOverview {
  const value = record(raw);
  if (!value) return { g0_approved: false, setup_confirmed: false, style_chosen: false, episodes: [] };
  const episodes: StoryboardEpisodeOverview[] = [];
  if (Array.isArray(value.episodes)) {
    for (const item of value.episodes) {
      const entry = record(item);
      if (!entry) continue;
      const episodeNo = Number(entry.episode_no);
      if (!Number.isFinite(episodeNo) || episodeNo <= 0) continue;
      const summaryRaw = record(entry.storyboard);
      let summary: StoryboardSummary | null = null;
      if (summaryRaw) {
        summary = {
          id: typeof summaryRaw.id === "string" ? summaryRaw.id : "",
          status: typeof summaryRaw.status === "string" ? summaryRaw.status : "draft",
          shot_count: numberOrZero(summaryRaw.shot_count),
          keyframe_count: numberOrZero(summaryRaw.keyframe_count),
          video_count: numberOrZero(summaryRaw.video_count),
          lint_warn_count: numberOrZero(summaryRaw.lint_warn_count),
          updated_at: typeof summaryRaw.updated_at === "string" ? summaryRaw.updated_at : undefined,
          revision: typeof summaryRaw.revision === "number" ? summaryRaw.revision : undefined,
        };
      }
      episodes.push({
        episode_no: episodeNo,
        title: typeof entry.title === "string" ? entry.title : "",
        est_seconds: typeof entry.est_seconds === "number" && Number.isFinite(entry.est_seconds) ? entry.est_seconds : undefined,
        g1: normalizeG1(entry.g1),
        storyboard: summary,
      });
    }
  }
  return {
    g0_approved: Boolean(value.g0_approved),
    setup_confirmed: Boolean(value.setup_confirmed),
    style_chosen: Boolean(value.style_chosen),
    aspect: typeof value.aspect === "string" ? value.aspect : undefined,
    episodes,
  };
}

function sanitizeJob(raw: unknown): StoryboardJob | null {
  const value = record(raw);
  if (!value) return null;
  return { ...value, id: typeof value.id === "string" ? value.id : "", status: typeof value.status === "string" ? value.status : "" } as StoryboardJob;
}

function sanitizeShot(raw: Record<string, unknown>): StoryboardShot {
  const keyframes: StoryboardKeyframe[] = [];
  if (Array.isArray(raw.keyframes)) {
    for (const item of raw.keyframes) {
      const entry = record(item);
      if (!entry) continue;
      keyframes.push({
        ...entry,
        id: typeof entry.id === "string" ? entry.id : "",
        meta: record(entry.meta) ? entry.meta as StoryboardKeyframeMeta : null,
        archived: entry.archived === true || entry.archived === 1,
      } as StoryboardKeyframe);
    }
  }
  return {
    ...raw,
    id: typeof raw.id === "string" ? raw.id : "",
    storyboard_id: typeof raw.storyboard_id === "string" ? raw.storyboard_id : "",
    shot_no: numberOrZero(raw.shot_no),
    status: typeof raw.status === "string" ? raw.status : "draft",
    asset_ids: Array.isArray(raw.asset_ids) ? raw.asset_ids.filter((value): value is string => typeof value === "string") : [],
    dialogue_lines: Array.isArray(raw.dialogue_lines) ? raw.dialogue_lines as StoryboardShot["dialogue_lines"] : [],
    sensitive: Array.isArray(raw.sensitive) ? raw.sensitive.filter((value): value is string => typeof value === "string") : [],
    basis: Array.isArray(raw.basis) ? raw.basis.filter((value): value is string => typeof value === "string") : [],
    keyframe_asset_id: typeof raw.keyframe_asset_id === "string" && raw.keyframe_asset_id ? raw.keyframe_asset_id : null,
    video_asset_id: typeof raw.video_asset_id === "string" && raw.video_asset_id ? raw.video_asset_id : null,
    keyframes,
    keyframe_job: sanitizeJob(raw.keyframe_job),
    video_job: sanitizeJob(raw.video_job),
    qc_job: sanitizeJob(raw.qc_job),
    regen_job: sanitizeJob(raw.regen_job),
    frame_qc: record(raw.frame_qc) ? raw.frame_qc as unknown as FrameQc : null,
  } as StoryboardShot;
}

function sanitizeStoryboard(raw: unknown): StoryboardStoryboard | null {
  const value = record(raw);
  if (!value) return null;
  const shots = Array.isArray(value.shots) ? value.shots.filter(record).map(sanitizeShot) : [];
  return {
    ...value,
    id: typeof value.id === "string" ? value.id : "",
    status: typeof value.status === "string" ? value.status : "draft",
    template_id: typeof value.template_id === "string" ? value.template_id : null,
    deviations: typeof value.deviations === "string" ? value.deviations : "",
    lint: Array.isArray(value.lint) ? value.lint.filter(record) as unknown as StoryboardLint[] : [],
    review: record(value.review) ? value.review as unknown as StoryboardReview : null,
    tags: record(value.tags) ? value.tags : {},
    shots,
  } as StoryboardStoryboard;
}

function sanitizeDetail(raw: unknown): StoryboardDetail | null {
  const value = record(raw);
  if (!value) return null;
  const episodeRaw = record(value.episode);
  const episode: StoryboardEpisode = {
    no: episodeRaw ? numberOrZero(episodeRaw.no) : 0,
    id: episodeRaw && typeof episodeRaw.id === "string" ? episodeRaw.id : undefined,
    title: episodeRaw && typeof episodeRaw.title === "string" ? episodeRaw.title : "",
    est_seconds: episodeRaw && typeof episodeRaw.est_seconds === "number" ? episodeRaw.est_seconds : undefined,
    source_range: episodeRaw && typeof episodeRaw.source_range === "string" ? episodeRaw.source_range : undefined,
  };
  const availableItems = Array.isArray(value.available_items)
    ? value.available_items.filter(record).map(item => ({
      ...item,
      id: typeof item.id === "string" ? item.id : "",
    })) as unknown as StoryboardAvailableItem[]
    : [];
  return {
    ...value,
    episode,
    g1: normalizeG1(value.g1),
    setup: record(value.setup) ? value.setup as unknown as StoryboardSetup : null,
    aspect: typeof value.aspect === "string" ? value.aspect : undefined,
    keyframe_size: typeof value.keyframe_size === "string" ? value.keyframe_size : undefined,
    review_provider: typeof value.review_provider === "string" ? value.review_provider : undefined,
    brain_provider: typeof value.brain_provider === "string" ? value.brain_provider : undefined,
    available_items: availableItems,
    storyboard: sanitizeStoryboard(value.storyboard),
    active_plan_job: sanitizeJob(value.active_plan_job),
    active_review_job: sanitizeJob(value.active_review_job),
    inflight: Boolean(value.inflight),
  } as StoryboardDetail;
}

function defaultRealism(detail: StoryboardDetail | null): StoryboardRealism {
  const tags = record(detail?.storyboard?.tags);
  const setup = record(detail?.setup);
  const style = record(detail ? (detail as unknown as Record<string, unknown>).style : null);
  const chosenStyle = record(style?.chosen);
  for (const value of [tags?.realism, chosenStyle?.realism, style?.realism, setup?.realism]) {
    if (value === "photoreal" || value === "anime" || value === "3d") return value;
  }
  return "photoreal";
}

function defaultPlanVideoModel(detail: StoryboardDetail | null): StoryboardVideoModel {
  const setup = record(detail?.setup);
  const value = setup?.video_model;
  return value === "wan" || value === "seedance" ? value : "wan";
}

function defaultBatchProvider(detail: StoryboardDetail | null): StoryboardVideoModel {
  const setup = record(detail?.setup);
  for (const value of [detail?.storyboard?.video_model, setup?.video_model]) {
    if (value === "wan" || value === "seedance") return value;
  }
  return "wan";
}

function defaultResolution(detail: StoryboardDetail | null): StoryboardResolution {
  const setup = record(detail?.setup);
  const value = String(setup?.resolution ?? "").toUpperCase();
  return value === "480P" || value === "720P" || value === "1080P" ? value : "480P";
}

function defaultTargetSeconds(detail: StoryboardDetail | null, episode: StoryboardEpisodeOverview | null): number {
  const raw = detail?.episode?.est_seconds ?? episode?.est_seconds;
  const value = typeof raw === "number" && Number.isFinite(raw) ? Math.round(raw) : 30;
  return Math.min(600, Math.max(10, value));
}

function severityRank(severity: string | undefined): number {
  if (severity === "must") return 0;
  if (severity === "should") return 1;
  return 2;
}

function reviewDone(review: StoryboardReview | null | undefined): boolean {
  if (!review) return false;
  if (review.status && review.status !== "succeeded") return false;
  return typeof review.verdict === "string" || typeof review.summary === "string" || Array.isArray(review.issues);
}

function renderReview(review: StoryboardReview | null | undefined) {
  if (!review) return <p className="text-fs-13 leading-relaxed text-[color:var(--ink2)]">本次未开启交叉审核。</p>;
  if (!reviewDone(review)) {
    const bad = review.status === "failed" || review.status === "uncertain" || review.status === "rejected" || review.status === "invalid_output";
    return <div className="min-w-0 space-y-1">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <span className={`tag ${bad ? "tag-rec" : ""}`}>{storyboardReviewStatusLabel(review.status)}</span>
        {review.provider && <span className="readout break-words">{storyboardProviderLabel(review.provider)}{review.model ? ` · ${review.model}` : ""}</span>}
      </div>
      <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">交叉审核没有给出可用结论，不影响已生成的分镜。</p>
    </div>;
  }
  const issues = Array.isArray(review.issues)
    ? review.issues.filter((issue): issue is StoryboardReviewIssue => !!issue && typeof issue === "object")
    : [];
  const sorted = issues.slice().sort((left, right) => severityRank(left.severity) - severityRank(right.severity));
  return <div className="min-w-0 space-y-3">
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      {review.provider && <span className="tag">{storyboardProviderLabel(review.provider)}</span>}
      {review.model && <span className="readout break-words">{review.model}</span>}
      <span className={`tag ${review.verdict === "issues" ? "tag-rec" : ""}`}>{storyboardReviewVerdictLabel(review.verdict)}</span>
    </div>
    {review.summary && <p className="min-w-0 break-words text-fs-13 leading-relaxed">{review.summary}</p>}
    {sorted.length > 0 && <ul className="min-w-0 space-y-3">{sorted.map((issue, index) => <li key={index} className="min-w-0 border-t border-[color:var(--carve)] pt-2 text-fs-13 leading-relaxed">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <span className={`tag ${issue.severity === "must" ? "tag-rec" : ""}`}>{issue.severity === "must" ? "must" : issue.severity === "should" ? "should" : (issue.severity || "问题")}</span>
        {issue.kind && <span className="tag">{issue.kind}</span>}
        {issue.where && <span className="readout break-words">{issue.where}</span>}
      </div>
      {issue.problem && <p className="mt-1 min-w-0 break-words">{issue.problem}</p>}
      {issue.suggestion && <p className="mt-1 min-w-0 break-words text-[color:var(--ink2)]">建议：{issue.suggestion}</p>}
      {issue.source_ref && <p className="mt-1 min-w-0 break-words text-fs-12 text-[color:var(--ink2)]">原文：{issue.source_ref}</p>}
    </li>)}</ul>}
  </div>;
}

function groupLint(lint: StoryboardLint[]): { shotNo: number | null; items: StoryboardLint[] }[] {
  const groups: { shotNo: number | null; items: StoryboardLint[] }[] = [];
  for (const item of lint) {
    const shotNo = typeof item.shot_no === "number" && Number.isFinite(item.shot_no) ? item.shot_no : null;
    const existing = groups.find(group => group.shotNo === shotNo);
    if (existing) existing.items.push(item);
    else groups.push({ shotNo, items: [item] });
  }
  return groups.sort((left, right) => (left.shotNo ?? 0) - (right.shotNo ?? 0));
}

export default function StoryboardStage({
  project, owner, busy: outerBusy = false, onBusyChange, onChanged, onSelectStage,
}: {
  project: StudioProject;
  owner: string;
  busy?: boolean;
  onBusyChange: (busy: boolean) => void;
  onChanged: () => Promise<void>;
  onSelectStage: (index: number) => void;
}) {
  const pid = project.id;
  const [overview, setOverview] = useState<StoryboardOverview | null>(null);
  const [detail, setDetail] = useState<StoryboardDetail | null>(null);
  const [episodeNo, setEpisodeNo] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [readError, setReadError] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [quote, setQuote] = useState<ActiveQuote | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [sceneType, setSceneType] = useState<StoryboardSceneType>("dialogue");
  const [position, setPosition] = useState<StoryboardPosition>("body");
  const [pace, setPace] = useState<StoryboardPace>("mid");
  const [emotion, setEmotion] = useState("");
  const [castCount, setCastCount] = useState(1);
  const [realism, setRealism] = useState<StoryboardRealism | "">("");
  const [setting, setSetting] = useState<StoryboardSetting>("interior");
  const [sensitive, setSensitive] = useState<StoryboardSensitive[]>([]);
  const [targetSeconds, setTargetSeconds] = useState<number | null>(null);
  const [videoModel, setVideoModel] = useState<StoryboardVideoModel | "">("");
  const [useKb, setUseKb] = useState(true);
  const [useReview, setUseReview] = useState(true);
  const [batchProvider, setBatchProvider] = useState<StoryboardVideoModel | "">("");
  const [batchResolution, setBatchResolution] = useState<StoryboardResolution | "">("");
  const [batchAudio, setBatchAudio] = useState(true);
  const locked = useRef(false);
  const reading = useRef(false);
  const currentDetail = useRef<StoryboardDetail | null>(null);
  const episodeRef = useRef<number | null>(null);
  const { beginRequest: beginRead } = useAccountRequest(owner);
  const { beginRequest: beginMutation } = useAccountRequest(owner);

  const applyDetail = useCallback((next: StoryboardDetail | null) => {
    currentDetail.current = next;
    setDetail(next);
  }, []);

  const initialize = useCallback(async () => {
    const request = beginRead();
    if (!request) return;
    reading.current = true;
    setLoading(true);
    setReadError("");
    try {
      // Reading the overview first determines which episode storyboard to open.
      const rawOverview = await getStoryboardOverview(pid, request.signal);
      if (!request.isCurrent()) return;
      const nextOverview = sanitizeOverview(rawOverview);
      setOverview(nextOverview);
      let target = episodeRef.current;
      if (target == null || !nextOverview.episodes.some(episode => episode.episode_no === target)) {
        target = nextOverview.episodes[0]?.episode_no ?? null;
      }
      episodeRef.current = target;
      setEpisodeNo(target);
      if (target != null) {
        const rawDetail = await getEpisodeStoryboard(pid, target, request.signal);
        if (!request.isCurrent()) return;
        applyDetail(sanitizeDetail(rawDetail));
        setSelectedIds([]);
      } else {
        applyDetail(null);
        setSelectedIds([]);
      }
    } catch (cause) {
      if (request.isCurrent()) setReadError(studioErrorMessage(cause));
    } finally {
      reading.current = false;
      if (request.isCurrent()) { setLoading(false); setDetailLoading(false); }
    }
  }, [applyDetail, beginRead, pid]);

  useEffect(() => { void Promise.resolve().then(() => initialize()); }, [initialize]);

  const refresh = useCallback(async (force = false, includeOverview = true) => {
    if (!force && (locked.current || reading.current)) return;
    const target = episodeRef.current;
    const request = beginRead();
    if (!request) return;
    reading.current = true;
    try {
      if (target != null) {
        const rawDetail = await getEpisodeStoryboard(pid, target, request.signal);
        if (!request.isCurrent()) return;
        applyDetail(sanitizeDetail(rawDetail));
        setReadError("");
      }
      if (includeOverview) {
        const rawOverview = await getStoryboardOverview(pid, request.signal);
        if (!request.isCurrent()) return;
        setOverview(sanitizeOverview(rawOverview));
      }
    } catch (cause) {
      if (request.isCurrent()) setReadError(studioErrorMessage(cause));
    } finally {
      reading.current = false;
      if (request.isCurrent()) { setLoading(false); setDetailLoading(false); }
    }
  }, [applyDetail, beginRead, pid]);

  const chooseEpisode = async (target: number) => {
    if (locked.current || (outerBusy && !busy)) return;
    if (target === episodeRef.current && currentDetail.current) return;
    const request = beginRead();
    if (!request) return;
    episodeRef.current = target;
    setEpisodeNo(target);
    setSelectedIds([]);
    setQuote(null);
    setError("");
    setNotice("");
    setTargetSeconds(null);
    applyDetail(null);
    setDetailLoading(true);
    setReadError("");
    try {
      const rawDetail = await getEpisodeStoryboard(pid, target, request.signal);
      if (!request.isCurrent()) return;
      applyDetail(sanitizeDetail(rawDetail));
    } catch (cause) {
      if (request.isCurrent()) setReadError(studioErrorMessage(cause));
    } finally {
      if (request.isCurrent()) setDetailLoading(false);
    }
  };

  useEffect(() => () => onBusyChange(false), [onBusyChange]);

  const runMutation = async (action: (signal: AbortSignal) => Promise<unknown>, message?: string): Promise<void> => {
    if (locked.current || (outerBusy && !busy)) throw new Error("正在处理，请稍候。");
    const request = beginMutation();
    if (!request) throw new Error("当前账号已变更，操作已取消。");
    locked.current = true;
    setBusy(true);
    onBusyChange(true);
    setError("");
    setNotice("");
    try {
      await action(request.signal);
      if (request.isCurrent()) {
        await refresh(true, true);
        await onChanged();
        if (request.isCurrent() && message) setNotice(message);
      }
    } catch (cause) {
      if (request.isCurrent()) {
        if (cause instanceof ApiError && cause.status === 409) await refresh(true, true);
        setError(studioErrorMessage(cause));
      }
      throw cause;
    } finally {
      locked.current = false;
      if (request.isCurrent()) { setBusy(false); onBusyChange(false); }
    }
  };

  const mutate = async (action: (signal: AbortSignal) => Promise<unknown>, message?: string): Promise<void> => {
    if (locked.current || (outerBusy && !busy)) return;
    try { await runMutation(action, message); }
    catch { return; }
  };

  const episodes = overview?.episodes ?? [];
  const activeEpisode = episodes.find(episode => episode.episode_no === episodeNo) ?? null;
  const storyboard = detail?.storyboard ?? null;
  const activePlanJob = detail?.active_plan_job ?? null;
  const activeReviewJob = detail?.active_review_job ?? null;
  const shots = Array.isArray(storyboard?.shots) ? storyboard.shots : [];
  const availableItems = Array.isArray(detail?.available_items) ? detail.available_items : [];
  const lintList = Array.isArray(storyboard?.lint) ? storyboard.lint : [];
  const lintGroups = groupLint(lintList);
  const effectiveSelected = selectedIds.filter(id => shots.some(shot => shot.id === id));
  const allSelected = shots.length > 0 && effectiveSelected.length === shots.length;
  const effectiveRealism = realism || defaultRealism(detail);
  const effectiveVideoModel = videoModel || defaultPlanVideoModel(detail);
  const effectiveTargetSeconds = targetSeconds ?? defaultTargetSeconds(detail, activeEpisode);
  const effectiveBatchProvider = batchProvider || defaultBatchProvider(detail);
  const effectiveBatchResolution = batchResolution || defaultResolution(detail);
  const detailG1 = detail?.g1 ?? null;
  const episodeG1 = activeEpisode?.g1 ?? null;
  const g1 = detailG1 ?? episodeG1;
  const g1NotReady = (!!detailG1 && detailG1.ready !== true) || (!!episodeG1 && episodeG1.ready !== true);
  const gateReasons: string[] = [];
  if (!overview?.g0_approved) gateReasons.push("①拆解分集方案尚未批准");
  if (!overview?.setup_confirmed) gateReasons.push("开工设置尚未确认");
  if (!overview?.style_chosen) gateReasons.push("风格尚未选定");
  if (g1NotReady) gateReasons.push("本集 G1 定妆尚未就绪");
  if (g1NotReady && g1 && g1.total > 0 && g1.approved === 0) gateReasons.push("本集还没有已确认的定妆条目");
  const pendingItems = [
    ...(Array.isArray(detailG1?.pending_items) ? detailG1.pending_items : []),
    ...(Array.isArray(episodeG1?.pending_items) ? episodeG1.pending_items : []),
  ];
  const pendingNames = Array.from(new Set(pendingItems.map(item => (item?.name || item?.id || "").trim()).filter(Boolean)));
  const pendingCount = Math.max(
    typeof detailG1?.pending === "number" ? detailG1.pending : 0,
    typeof episodeG1?.pending === "number" ? episodeG1.pending : 0,
    pendingNames.length,
  );
  const missingVoiceNames = Array.from(new Set([
    ...(Array.isArray(detailG1?.missing_voices) ? detailG1.missing_voices : []),
    ...(Array.isArray(episodeG1?.missing_voices) ? episodeG1.missing_voices : []),
  ].map(item => (item?.name || item?.id || "").trim()).filter(Boolean)));
  const gateReady = !!overview && !!episodeNo
    && overview.g0_approved && overview.setup_confirmed && overview.style_chosen
    && !g1NotReady;
  const disabled = busy || outerBusy;
  const running = storyboardInflight(detail);

  useEffect(() => {
    if (!running) return;
    let stopped = false;
    let pending = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const schedule = () => {
      clearTimeout(timer);
      if (!stopped && !document.hidden && storyboardInflight(currentDetail.current)) timer = setTimeout(tick, 5000);
    };
    const tick = async () => {
      if (stopped || pending || document.hidden || !storyboardInflight(currentDetail.current)) return;
      pending = true;
      try { await refresh(false, false); }
      finally { pending = false; schedule(); }
    };
    const visibility = () => { clearTimeout(timer); if (!document.hidden) void tick(); };
    schedule();
    document.addEventListener("visibilitychange", visibility);
    return () => { stopped = true; clearTimeout(timer); document.removeEventListener("visibilitychange", visibility); };
  }, [refresh, running]);

  const buildTags = (): StoryboardTags => ({
    scene_type: sceneType,
    position,
    pace,
    emotion: Array.from(emotion).slice(0, 20).join("").trim(),
    cast_count: Math.max(1, Math.min(6, Math.round(castCount))),
    realism: effectiveRealism,
    setting,
    sensitive: [...sensitive],
  });

  const validatePlan = (): string => {
    if (episodeNo == null) return "请先选择分集。";
    if (!gateReady) return "前置门禁尚未满足，请先完成②定妆。";
    if (Array.from(emotion).length > 20) return "情绪标签最多 20 字。";
    if (!Number.isFinite(castCount) || castCount < 1 || castCount > 6) return "同框人数为 1–6。";
    if (!Number.isFinite(effectiveTargetSeconds) || effectiveTargetSeconds < 10 || effectiveTargetSeconds > 600) return "目标时长为 10–600 秒。";
    if (!Number.isInteger(effectiveTargetSeconds)) return "目标时长必须为整数秒。";
    return "";
  };

  const requestPlanQuote = async () => {
    if (locked.current || disabled) return;
    const problem = validatePlan();
    if (problem) { setError(problem); return; }
    const targetEpisode = episodeNo;
    if (targetEpisode == null) return;
    const body: StoryboardPlanQuoteInput = {
      tags: buildTags(),
      target_seconds: effectiveTargetSeconds,
      video_model: effectiveVideoModel,
      use_kb: useKb,
      use_review: useReview,
    };
    await mutate(async signal => {
      const value = await quoteStoryboardPlan(pid, targetEpisode, body, signal);
      if (!signal.aborted) {
        setQuote({
          quote: value,
          kind: normalizeQuoteKind(value?.kind, "storyboard_plan"),
          episodeNo: targetEpisode,
          shotId: null,
          storyboardId: currentDetail.current?.storyboard?.id ?? null,
        });
      }
    }, "报价已就绪，请核对后确认。");
  };

  const confirmActiveQuote = async () => {
    const chosen = quote;
    if (!chosen) return;
    const sbId = chosen.storyboardId || currentDetail.current?.storyboard?.id || "";
    const notices: Record<StoryboardQuoteKind, string> = {
      storyboard_plan: "整集拆镜已开始。",
      storyboard_shot_regen: "单镜重拆已开始。",
      storyboard_keyframes: "关键帧生成已开始。",
      storyboard_frame_qc: "看图质检已开始。",
      storyboard_videos: "视频任务已提交。",
    };
    await runMutation(async signal => {
      if (chosen.kind === "storyboard_plan") {
        const targetEpisode = chosen.episodeNo ?? episodeRef.current;
        if (targetEpisode == null) throw new Error("缺少分集编号，请重新报价。");
        await startStoryboardPlan(pid, targetEpisode, chosen.quote.id, signal);
      } else if (chosen.kind === "storyboard_shot_regen") {
        if (!chosen.shotId) throw new Error("缺少镜头编号，请重新报价。");
        await startStoryboardShotRegen(chosen.shotId, chosen.quote.id, signal);
      } else if (chosen.kind === "storyboard_keyframes") {
        if (!sbId) throw new Error("分镜尚未生成。");
        await startStoryboardKeyframes(sbId, chosen.quote.id, signal);
      } else if (chosen.kind === "storyboard_frame_qc") {
        if (!sbId) throw new Error("分镜尚未生成。");
        await startStoryboardFrameQc(sbId, chosen.quote.id, signal);
      } else if (chosen.kind === "storyboard_videos") {
        if (!sbId) throw new Error("分镜尚未生成。");
        await startStoryboardVideos(sbId, chosen.quote.id, signal);
      }
    }, notices[chosen.kind]);
    setQuote(null);
  };

  const handlePatchShot = async (shotId: string, patch: Parameters<typeof patchStoryboardShot>[1]): Promise<void> => {
    await runMutation(signal => patchStoryboardShot(shotId, patch, signal), "镜头已保存。");
  };

  const handleSelectKeyframe = async (shotId: string, assetId: string): Promise<void> => {
    await runMutation(signal => selectStoryboardKeyframe(shotId, assetId, signal), "已切换关键帧版本。");
  };

  const openShotRegenQuote = async (shotId: string, instruction: string): Promise<void> => {
    await runMutation(async signal => {
      const value = await quoteStoryboardShotRegen(shotId, { instruction }, signal);
      if (!signal.aborted) {
        setQuote({
          quote: value,
          kind: normalizeQuoteKind(value?.kind, "storyboard_shot_regen"),
          episodeNo: episodeRef.current,
          shotId,
          storyboardId: currentDetail.current?.storyboard?.id ?? null,
        });
      }
    }, "报价已就绪，请核对后确认。");
  };

  const openShotKeyframeQuote = async (shotId: string, request: StoryboardKeyframeRequest): Promise<void> => {
    await runMutation(async signal => {
      const sbId = currentDetail.current?.storyboard?.id;
      if (!sbId) throw new Error("分镜尚未生成。");
      const value = await quoteStoryboardKeyframes(sbId, [request], signal);
      if (!signal.aborted) {
        setQuote({
          quote: value,
          kind: normalizeQuoteKind(value?.kind, "storyboard_keyframes"),
          episodeNo: episodeRef.current,
          shotId,
          storyboardId: sbId,
        });
      }
    }, "报价已就绪，请核对后确认。");
  };

  const openShotFrameQcQuote = async (shotId: string): Promise<void> => {
    await runMutation(async signal => {
      const sbId = currentDetail.current?.storyboard?.id;
      if (!sbId) throw new Error("分镜尚未生成。");
      const value = await quoteStoryboardFrameQc(sbId, [shotId], signal);
      if (!signal.aborted) {
        setQuote({
          quote: value,
          kind: normalizeQuoteKind(value?.kind, "storyboard_frame_qc"),
          episodeNo: episodeRef.current,
          shotId,
          storyboardId: sbId,
        });
      }
    }, "报价已就绪，请核对后确认。");
  };

  const openShotVideoQuote = async (shotId: string): Promise<void> => {
    await runMutation(async signal => {
      const sbId = currentDetail.current?.storyboard?.id;
      if (!sbId) throw new Error("分镜尚未生成。");
      const body: StoryboardVideoQuoteInput = {
        shot_ids: [shotId],
        provider: effectiveBatchProvider,
        resolution: effectiveBatchResolution,
        audio: batchAudio,
      };
      const value = await quoteStoryboardVideos(sbId, body, signal);
      if (!signal.aborted) {
        setQuote({
          quote: value,
          kind: normalizeQuoteKind(value?.kind, "storyboard_videos"),
          episodeNo: episodeRef.current,
          shotId,
          storyboardId: sbId,
        });
      }
    }, "报价已就绪，请核对后确认。");
  };

  const handleCancelJob = async (jobId: string): Promise<void> => {
    await runMutation(signal => cancelStudioJob(jobId, signal), "任务已取消。");
  };
  const handleRecheckJob = async (jobId: string): Promise<void> => {
    await runMutation(signal => recheckStudioJob(jobId, signal), "已重新查询任务状态。");
  };
  const handleLinkTask = async (jobId: string, taskId: string): Promise<void> => {
    await runMutation(signal => linkStudioTask(jobId, taskId, signal), "任务号已关联。");
  };
  const handleReleaseJob = async (jobId: string): Promise<void> => {
    await runMutation(signal => releaseStudioJob(jobId, signal), "已确认未扣费并释放预留。");
  };

  const requestBatchKeyframes = () => {
    if (locked.current || disabled) return;
    const sbId = currentDetail.current?.storyboard?.id;
    if (!sbId) { setError("分镜尚未生成。"); return; }
    if (effectiveSelected.length === 0) { setError("请先勾选要生成关键帧的镜头。"); return; }
    void mutate(async signal => {
      const items = effectiveSelected.map(shotId => ({ shot_id: shotId, versions: 1 }));
      const value = await quoteStoryboardKeyframes(sbId, items, signal);
      if (!signal.aborted) {
        setQuote({
          quote: value,
          kind: normalizeQuoteKind(value?.kind, "storyboard_keyframes"),
          episodeNo: episodeRef.current,
          shotId: null,
          storyboardId: sbId,
        });
      }
    }, "报价已就绪，请核对后确认。");
  };

  const requestBatchFrameQc = () => {
    if (locked.current || disabled) return;
    const sbId = currentDetail.current?.storyboard?.id;
    if (!sbId) { setError("分镜尚未生成。"); return; }
    if (effectiveSelected.length === 0) { setError("请先勾选要做看图质检的镜头。"); return; }
    void mutate(async signal => {
      const value = await quoteStoryboardFrameQc(sbId, effectiveSelected, signal);
      if (!signal.aborted) {
        setQuote({
          quote: value,
          kind: normalizeQuoteKind(value?.kind, "storyboard_frame_qc"),
          episodeNo: episodeRef.current,
          shotId: null,
          storyboardId: sbId,
        });
      }
    }, "报价已就绪，请核对后确认。");
  };

  const requestBatchVideos = () => {
    if (locked.current || disabled) return;
    const sbId = currentDetail.current?.storyboard?.id;
    if (!sbId) { setError("分镜尚未生成。"); return; }
    if (effectiveSelected.length === 0) { setError("请先勾选要提交视频的镜头。"); return; }
    const body: StoryboardVideoQuoteInput = {
      shot_ids: effectiveSelected,
      provider: effectiveBatchProvider,
      resolution: effectiveBatchResolution,
      audio: batchAudio,
    };
    void mutate(async signal => {
      const value = await quoteStoryboardVideos(sbId, body, signal);
      if (!signal.aborted) {
        setQuote({
          quote: value,
          kind: normalizeQuoteKind(value?.kind, "storyboard_videos"),
          episodeNo: episodeRef.current,
          shotId: null,
          storyboardId: sbId,
        });
      }
    }, "报价已就绪，请核对后确认。");
  };

  const requestApprove = () => {
    if (locked.current || disabled) return;
    const sbId = currentDetail.current?.storyboard?.id;
    if (!sbId) { setError("分镜尚未生成。"); return; }
    void mutate(signal => approveStoryboard(sbId, signal), "分镜已批准。");
  };

  let quoteModel = "";
  if (quote) {
    const quoteMeta = record(quote.quote.meta);
    const quoteRecord = record(quote.quote);
    const providerValue = textOrNull(quote.quote.provider) ?? textOrNull(quoteMeta?.provider);
    const modelValue = textOrNull(quote.quote.model) ?? textOrNull(quoteMeta?.model);
    const labelWithModel = (provider: string, model: string | null) =>
      model ? `${storyboardProviderLabel(provider)} · ${model}` : storyboardProviderLabel(provider);
    const fallbackDirector = detail?.brain_provider ?? project.brain_provider;
    if (quote.kind === "storyboard_keyframes") {
      quoteModel = storyboardKeyframeModelLabel(quote.quote.aspect ?? detail?.aspect, quote.quote.keyframe_size ?? detail?.keyframe_size);
    } else if (quote.kind === "storyboard_videos") {
      const lines = Array.isArray(quote.quote.items) ? quote.quote.items : [];
      const lineResolution = lines.map(line => textOrNull(line?.resolution)).find(Boolean) ?? null;
      const resolution = textOrNull(quoteRecord?.resolution) ?? textOrNull(quoteMeta?.resolution) ?? lineResolution ?? effectiveBatchResolution;
      const provider = providerValue ?? effectiveBatchProvider;
      quoteModel = `${storyboardVideoModelLabel(provider)} · ${resolution}`;
    } else if (quote.kind === "storyboard_frame_qc") {
      const provider = providerValue ?? (detail?.brain_provider === "claude" ? "claude" : "qwen");
      quoteModel = labelWithModel(provider, modelValue);
    } else if (quote.kind === "storyboard_plan") {
      const directorProvider = providerValue ?? textOrNull(fallbackDirector);
      const reviewProvider = textOrNull(quoteMeta?.review_provider);
      if (quoteMeta?.use_review === true && reviewProvider && reviewProvider !== "off") {
        const reviewText = labelWithModel(reviewProvider, textOrNull(quoteMeta?.review_model));
        quoteModel = directorProvider
          ? `导演：${labelWithModel(directorProvider, modelValue)} · 审核：${reviewText}`
          : `审核：${reviewText}`;
      } else {
        quoteModel = directorProvider ? labelWithModel(directorProvider, modelValue) : storyboardProviderLabel(fallbackDirector);
      }
    } else {
      const provider = providerValue ?? textOrNull(fallbackDirector);
      quoteModel = provider ? labelWithModel(provider, modelValue) : storyboardProviderLabel(fallbackDirector);
    }
  }

  return <div className="min-w-0 space-y-5">
    {loading && <LoadingState>正在读取分镜…</LoadingState>}
    {readError && <ErrorNotice message={readError} retry={() => void initialize()} />}
    {error && <ErrorNotice message={error} />}
    {notice && <p role="status" className="text-fs-13 text-[color:var(--ink2)]">{notice}</p>}

    <div className="flex min-w-0 flex-wrap items-center justify-end gap-2">
      <button type="button" className="btn btn-quiet min-h-10" disabled={disabled} onClick={() => onSelectStage(3)}>前往④镜头</button>
    </div>

    {overview && gateReasons.length > 0 && <section className="ceramic-card min-w-0 space-y-2 rounded-2xl p-4 @[640px]:p-5" aria-label="分镜前置门禁">
      <h2 className="text-fs-18 tracking-[.16em]">前置门禁尚未满足</h2>
      <ul className="min-w-0 space-y-1 text-fs-13 leading-[1.9]">{gateReasons.map(reason => <li key={reason} className="min-w-0 break-words">{reason}</li>)}</ul>
      {pendingNames.length > 0 && <p className="min-w-0 break-words text-fs-13">待定妆条目：{pendingNames.join("、")}</p>}
      {pendingCount > 0 && <p className="text-fs-13">待定妆 {pendingCount} 项</p>}
      {missingVoiceNames.length > 0 && <p className="min-w-0 break-words text-fs-13">待定声音：{missingVoiceNames.join("、")}</p>}
      <button type="button" className="btn btn-quiet min-h-10" disabled={disabled} onClick={() => onSelectStage(1)}>前往②定妆</button>
    </section>}

    {!loading && !readError && overview && episodes.length === 0 && <EmptyState>还没有可拆分的分集，请先在①拆解批准分集方案。</EmptyState>}

    {episodes.length > 0 && <section className="min-w-0 space-y-2" aria-label="分集列表">
      <h2 className="text-fs-18 tracking-[.16em]">选择分集</h2>
      <div className="grid min-w-0 grid-cols-1 gap-2 @[760px]:grid-cols-2">
        {episodes.map(episode => {
          const episodeG1 = episode.g1 ?? null;
          const summary = episode.storyboard ?? null;
          const selectedEpisode = episode.episode_no === episodeNo;
          const pending = typeof episodeG1?.pending === "number" ? episodeG1.pending : (Array.isArray(episodeG1?.pending_items) ? episodeG1.pending_items.length : 0);
          const readiness = episodeG1 ? (episodeG1.ready ? "G1 已就绪" : `待定妆 ${pending}`) : "G1 待读取";
          return <button
            key={episode.episode_no}
            type="button"
            aria-pressed={selectedEpisode}
            disabled={disabled}
            className={`ceramic-card min-w-0 space-y-1 rounded-xl p-3 text-left ${selectedEpisode ? "border-[color:var(--ink)]" : ""}`}
            onClick={() => void chooseEpisode(episode.episode_no)}
          >
            <span className="flex min-w-0 flex-wrap items-center justify-between gap-2">
              <span className="min-w-0 break-words text-fs-15">第 {episode.episode_no} 集{episode.title ? ` · ${episode.title}` : ""}</span>
              {summary && <span className="tag">{storyboardStatusLabel(summary.status)}</span>}
            </span>
            <span className="block min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">
              {readiness}{episodeG1 ? ` · 已确认 ${episodeG1.approved}/${episodeG1.total}` : ""}{typeof episode.est_seconds === "number" ? ` · 目标约 ${episode.est_seconds} 秒` : ""}
            </span>
            <span className="block min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">
              {summary
                ? `镜头 ${summary.shot_count} · 关键帧 ${summary.keyframe_count} · 视频 ${summary.video_count} · 告警 ${summary.lint_warn_count}`
                : "尚未生成分镜"}
            </span>
          </button>;
        })}
      </div>
    </section>}

    {(detailLoading || (loading && episodes.length > 0)) && <LoadingState>正在读取分镜…</LoadingState>}
    {!loading && !overview && !readError && <ErrorNotice message="分镜数据尚未就绪，请重新加载。" retry={() => void initialize()} />}

    {!loading && !detailLoading && overview && episodeNo != null && <section className="ceramic-card min-w-0 space-y-4 rounded-2xl p-4 @[640px]:p-5" aria-label="拆镜设置">
      <h2 className="text-fs-18 tracking-[.16em]">整集拆镜设置</h2>
      {!gateReady && <p role="status" className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">前置门禁尚未满足，完成②定妆后才能报价拆镜。</p>}
      <div className="grid min-w-0 grid-cols-1 gap-3 @[720px]:grid-cols-2">
        <label htmlFor="sb-scene-type" className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">场景类型</span><select id="sb-scene-type" aria-label="场景类型" value={sceneType} disabled={disabled} className={`${breakdownFieldClass} min-h-10 py-2`} onChange={event => setSceneType(event.target.value as StoryboardSceneType)}>{storyboardSceneTypeOptions.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}</select></label>
        <label htmlFor="sb-position" className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">位置</span><select id="sb-position" aria-label="位置" value={position} disabled={disabled} className={`${breakdownFieldClass} min-h-10 py-2`} onChange={event => setPosition(event.target.value as StoryboardPosition)}>{storyboardPositionOptions.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}</select></label>
        <label htmlFor="sb-pace" className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">节奏</span><select id="sb-pace" aria-label="节奏" value={pace} disabled={disabled} className={`${breakdownFieldClass} min-h-10 py-2`} onChange={event => setPace(event.target.value as StoryboardPace)}>{storyboardPaceOptions.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}</select></label>
        <label htmlFor="sb-emotion" className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">情绪（最多 20 字）</span><input id="sb-emotion" aria-label="情绪" value={emotion} maxLength={20} disabled={disabled} className={`${breakdownFieldClass} min-h-10 py-2`} onChange={event => setEmotion(Array.from(event.target.value).slice(0, 20).join(""))} /></label>
        <label htmlFor="sb-cast-count" className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">同框人数（1–6）</span><input id="sb-cast-count" aria-label="同框人数" type="number" min={1} max={6} value={castCount} disabled={disabled} className={`${breakdownFieldClass} min-h-10 py-2`} onChange={event => setCastCount(Number(event.target.value))} /></label>
        <label htmlFor="sb-realism" className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">写实度</span><select id="sb-realism" aria-label="写实度" value={effectiveRealism} disabled={disabled} className={`${breakdownFieldClass} min-h-10 py-2`} onChange={event => setRealism(event.target.value as StoryboardRealism)}>{storyboardRealismOptions.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}</select></label>
        <label htmlFor="sb-setting" className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">空间</span><select id="sb-setting" aria-label="空间" value={setting} disabled={disabled} className={`${breakdownFieldClass} min-h-10 py-2`} onChange={event => setSetting(event.target.value as StoryboardSetting)}>{storyboardSettingOptions.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}</select></label>
        <label htmlFor="sb-target-seconds" className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">目标时长（10–600 秒）</span><input id="sb-target-seconds" aria-label="目标时长（10–600 秒）" type="number" min={10} max={600} value={effectiveTargetSeconds} disabled={disabled} className={`${breakdownFieldClass} min-h-10 py-2`} onChange={event => setTargetSeconds(Number(event.target.value))} /></label>
        <label htmlFor="sb-video-model" className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">视频模型</span><select id="sb-video-model" aria-label="视频模型" value={effectiveVideoModel} disabled={disabled} className={`${breakdownFieldClass} min-h-10 py-2`} onChange={event => setVideoModel(event.target.value as StoryboardVideoModel)}>{storyboardVideoModelOptions.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}</select></label>
      </div>
      <fieldset className="min-w-0">
        <legend className="mb-2 text-fs-13 text-[color:var(--ink2)]">敏感镜头</legend>
        <div className="flex min-w-0 flex-wrap gap-x-4 gap-y-2">{storyboardSensitiveOptions.map(option => <label key={option.id} className="inline-flex min-h-10 items-center gap-2 text-fs-13">
          <input type="checkbox" checked={sensitive.includes(option.id)} disabled={disabled} className="h-5 w-5 accent-[color:var(--ink)]" onChange={event => setSensitive(previous => event.target.checked ? [...previous.filter(value => value !== option.id), option.id] : previous.filter(value => value !== option.id))} />
          {option.label}
        </label>)}</div>
      </fieldset>
      <div className="flex min-w-0 flex-wrap gap-x-4 gap-y-2">
        <label htmlFor="sb-use-kb" className="inline-flex min-h-10 items-center gap-2 text-fs-13"><input id="sb-use-kb" type="checkbox" checked={useKb} disabled={disabled} onChange={event => setUseKb(event.target.checked)} />使用导演知识库</label>
        <label htmlFor="sb-use-review" className="inline-flex min-h-10 items-center gap-2 text-fs-13"><input id="sb-use-review" type="checkbox" checked={useReview} disabled={disabled} onChange={event => setUseReview(event.target.checked)} />交叉审核</label>
      </div>
      <div className="flex min-w-0 flex-wrap gap-2">
        <button type="button" className="btn btn-primary min-h-10 max-w-full whitespace-normal" disabled={disabled || !gateReady || episodeNo == null} onClick={() => void requestPlanQuote()}>报价拆镜</button>
      </div>
      <p className="text-fs-12 leading-relaxed text-[color:var(--ink2)]">报价 15 分钟内有效，确认一次后不能重复使用。带知识库与交叉审核的费用一并计入报价。</p>
    </section>}

    {!loading && !detailLoading && detail && !storyboard && <EmptyState>这一集还没有分镜，配置拆镜设置后点击「报价拆镜」生成分镜。</EmptyState>}

    {detail && storyboard && <section className="ceramic-card min-w-0 space-y-4 rounded-2xl p-4 @[640px]:p-5" aria-label="分镜概览">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <h2 className="text-fs-18 tracking-[.16em]">第 {episodeNo ?? detail.episode.no} 集分镜</h2>
        <span className="tag">{storyboardStatusLabel(storyboard.status)}</span>
        {typeof storyboard.revision === "number" && <span className="readout">修订 {storyboard.revision}</span>}
        {running && <span className="tag">任务进行中</span>}
      </div>
      <p className="readout break-words">模板 id：{storyboard.template_id || "无"}</p>
      {storyboard.deviations && <p className="min-w-0 break-words text-fs-13 leading-[1.9]">偏离说明：{storyboard.deviations}</p>}
      {storyboard.status === "failed" && <p role="status" className="min-w-0 break-words text-fs-13">分镜生成失败，已有旧镜头会保留，可调整设置后重新报价拆镜。</p>}
      {activePlanJob && <div className="min-w-0 space-y-2">
        <p className="min-w-0 break-words text-fs-13">拆镜任务：{storyboardJobStatusLabel(activePlanJob.status)}{activePlanJob.error_message ? ` · ${activePlanJob.error_message}` : ""}</p>
        {activePlanJob.status === "uncertain" && <div className="min-w-0 space-y-2">
          <p role="status" className="tag tag-rec block whitespace-normal break-words leading-[1.9]">拆镜任务结果不确定，未自动重试，请先核对账单。</p>
          <button type="button" className="btn btn-danger min-h-10 max-w-full whitespace-normal" disabled={disabled} onClick={() => { void handleReleaseJob(activePlanJob.id).catch(() => undefined); }}>确认未扣费释放</button>
        </div>}
      </div>}
      {activeReviewJob && <div className="min-w-0 space-y-2">
        <p className="min-w-0 break-words text-fs-13">交叉审核任务：{storyboardJobStatusLabel(activeReviewJob.status)}{activeReviewJob.error_message ? ` · ${activeReviewJob.error_message}` : ""}</p>
        {activeReviewJob.status === "uncertain" && <div className="min-w-0 space-y-2">
          <p role="status" className="tag tag-rec block whitespace-normal break-words leading-[1.9]">交叉审核结果不确定，未自动重试，请先核对账单。</p>
          <button type="button" className="btn btn-danger min-h-10 max-w-full whitespace-normal" disabled={disabled} onClick={() => { void handleReleaseJob(activeReviewJob.id).catch(() => undefined); }}>确认未扣费释放</button>
        </div>}
      </div>}
      <div className="min-w-0 space-y-2">
        <h3 className="text-fs-16.5">知识库检查</h3>
        {lintList.length === 0
          ? <p className="text-fs-13 text-[color:var(--ink2)]">没有检查提示。</p>
          : <div className="min-w-0 space-y-2">{lintGroups.map(group => <div key={group.shotNo ?? "all"} className="min-w-0 space-y-1">
            <p className="text-fs-13 text-[color:var(--ink2)]">{group.shotNo != null ? `第 ${group.shotNo} 镜` : "整集"}</p>
            <ul className="min-w-0 space-y-1 text-fs-13">{group.items.map((item, index) => <li key={`${item.rule_id ?? "lint"}-${index}`} className="flex min-w-0 flex-wrap items-center gap-2">
              <span className={`tag ${item.level === "warn" ? "tag-rec" : ""}`}>{storyboardLintLevelLabel(item.level)}</span>
              <span className="min-w-0 break-words">{item.message || item.rule_id || "检查提示"}</span>
            </li>)}</ul>
          </div>)}</div>}
      </div>
      <div className="min-w-0 space-y-2">
        <h3 className="text-fs-16.5">交叉审核</h3>
        {renderReview(storyboard.review ?? null)}
      </div>
    </section>}

    {detail && storyboard && <section className="ceramic-card min-w-0 space-y-3 rounded-2xl p-4 @[640px]:p-5" aria-label="批量操作">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
        <label htmlFor="sb-select-all" className="inline-flex min-h-10 items-center gap-2 text-fs-13">
          <input id="sb-select-all" type="checkbox" aria-label="全选镜头" checked={allSelected} disabled={disabled || shots.length === 0} onChange={event => setSelectedIds(event.target.checked ? shots.map(shot => shot.id) : [])} />
          全选 / 清空
        </label>
        <span className="readout">已选 {effectiveSelected.length} / {shots.length} 镜</span>
      </div>
      <div className="grid min-w-0 grid-cols-1 gap-3 @[720px]:grid-cols-3">
        <label htmlFor="sb-batch-provider" className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">批量视频模型</span><select id="sb-batch-provider" aria-label="批量视频模型" value={effectiveBatchProvider} disabled={disabled} className={`${breakdownFieldClass} min-h-10 py-2`} onChange={event => setBatchProvider(event.target.value as StoryboardVideoModel)}>{storyboardVideoModelOptions.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}</select></label>
        <label htmlFor="sb-batch-resolution" className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">批量分辨率</span><select id="sb-batch-resolution" aria-label="批量分辨率" value={effectiveBatchResolution} disabled={disabled} className={`${breakdownFieldClass} min-h-10 py-2`} onChange={event => setBatchResolution(event.target.value as StoryboardResolution)}>{storyboardResolutionOptions.map(option => <option key={option} value={option}>{option}</option>)}</select></label>
        <label htmlFor="sb-batch-audio" className="inline-flex min-h-10 items-center gap-2 text-fs-13"><input id="sb-batch-audio" aria-label="带音频" type="checkbox" checked={batchAudio} disabled={disabled} onChange={event => setBatchAudio(event.target.checked)} />带音频</label>
      </div>
      <div className="flex min-w-0 flex-wrap gap-2">
        <button type="button" className="btn btn-quiet min-h-10 max-w-full whitespace-normal" disabled={disabled || effectiveSelected.length === 0} onClick={requestBatchKeyframes}>批量生成关键帧</button>
        <button type="button" className="btn btn-quiet min-h-10 max-w-full whitespace-normal" disabled={disabled || effectiveSelected.length === 0} onClick={requestBatchFrameQc}>批量按需看图质检</button>
        <button type="button" className="btn btn-quiet min-h-10 max-w-full whitespace-normal" disabled={disabled || effectiveSelected.length === 0} onClick={requestBatchVideos}>批量提交视频</button>
        <button type="button" className="btn btn-quiet min-h-10 max-w-full whitespace-normal" disabled={disabled || storyboard.status === "approved"} onClick={requestApprove}>批准分镜</button>
      </div>
    </section>}

    {detail && storyboard && (shots.length === 0
      ? <EmptyState>这一集还没有镜头，配置拆镜设置后点击「报价拆镜」生成分镜。</EmptyState>
      : <div className="min-w-0 space-y-4">{shots.map(shot => <StoryboardShotCard
        key={shot.id}
        shot={shot}
        availableItems={availableItems}
        lint={lintList.filter(item => item.shot_no != null && Number(item.shot_no) === Number(shot.shot_no))}
        selected={effectiveSelected.includes(shot.id)}
        busy={disabled}
        onToggleSelect={checked => setSelectedIds(previous => checked ? (previous.includes(shot.id) ? previous : [...previous, shot.id]) : previous.filter(id => id !== shot.id))}
        onPatch={patch => handlePatchShot(shot.id, patch)}
        onSelectKeyframe={assetId => handleSelectKeyframe(shot.id, assetId)}
        onQuoteKeyframes={request => openShotKeyframeQuote(shot.id, request)}
        onQuoteFrameQc={() => openShotFrameQcQuote(shot.id)}
        onQuoteShotRegen={instruction => openShotRegenQuote(shot.id, instruction)}
        onQuoteVideo={() => openShotVideoQuote(shot.id)}
        onCancelJob={handleCancelJob}
        onRecheckJob={handleRecheckJob}
        onLinkTask={handleLinkTask}
        onReleaseJob={handleReleaseJob}
      />)}</div>)}

    {quote && <StoryboardQuoteDialog
      quote={quote.quote}
      model={quoteModel}
      busy={disabled}
      onClose={() => setQuote(null)}
      onConfirm={async () => { await confirmActiveQuote(); }}
    />}
  </div>;
}
