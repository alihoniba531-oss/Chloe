"use client";

import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import { EmptyState, ErrorNotice, LoadingState } from "@/components/novel/NovelStates";
import { ApiError } from "@/lib/agents";
import { studioAssetUrl, studioErrorMessage, type StudioProject } from "@/lib/studio";
import { approveStoryboard, storyboardJobStatusLabel, storyboardStatusLabel } from "@/lib/studio-storyboard";
import { useAccountRequest } from "@/lib/useAccountIdentity";
import {
  assemblyBgmSourceLabel, assemblyDownloadUrl, assemblyErrorCodeLabel, assemblyInflight, assemblyResolutionLabel,
  assemblyStatusLabel, assemblySubtitleStyleLabel, assemblySubtitleUrl, assemblyTransitionLabel,
  cancelAssemblyRender, createAssemblyRender, formatAssemblyDate,
  getAssemblyOverview, getEpisodeAssembly, listAssemblyBgmSongs, quoteAssemblyDubbing,
  selectShotDubbing, startAssemblyDubbing, uploadAssemblyBgm,
  type AssemblyBgmAsset, type AssemblyBgmSong, type AssemblyBgmSource, type AssemblyDetail,
  type AssemblyDialogueLine, type AssemblyDubAsset, type AssemblyDubJob, type AssemblyDubbingQuote,
  type AssemblyDubbingQuoteInput, type AssemblyEpisodeOverview, type AssemblyOverview,
  type AssemblyRender, type AssemblyRenderCreateInput, type AssemblyRenderParams, type AssemblyRenderStatus,
  type AssemblyResolution, type AssemblyShot, type AssemblyStoryboard, type AssemblySubtitleStyle,
  type AssemblyTransition,
} from "@/lib/studio-assembly";
import { breakdownFieldClass } from "./BreakdownDialog";
import AssemblyQuoteDialog from "./AssemblyQuoteDialog";
import StudioAssetAudio from "./StudioAssetAudio";

function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

function numberOrZero(value: unknown): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function clampPercent(value: unknown, fallback: number): number {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return fallback;
  return Math.max(0, Math.min(100, Math.round(parsed)));
}

function normalizeDub(raw: unknown): AssemblyDubAsset | null {
  const value = record(raw);
  if (!value) return null;
  const id = typeof value.id === "string" ? value.id : "";
  if (!id) return null;
  return {
    ...value,
    id,
    version_no: numberOrZero(value.version_no) || 1,
    line_index: Number.isFinite(Number(value.line_index)) ? Number(value.line_index) : 0,
    selected: value.selected === true || value.selected === 1 || record(value.meta)?.selected === true,
    meta: record(value.meta),
  } as AssemblyDubAsset;
}

function normalizeJob(raw: unknown): AssemblyDubJob | null {
  const value = record(raw);
  if (!value) return null;
  return {
    ...value,
    id: typeof value.id === "string" ? value.id : "",
    status: typeof value.status === "string" ? value.status : "",
    params: record(value.params),
  } as AssemblyDubJob;
}

function normalizeDialogueLine(raw: unknown): AssemblyDialogueLine | null {
  if (typeof raw === "string") return { text: raw };
  const value = record(raw);
  if (!value) return null;
  return { ...(value as AssemblyDialogueLine), text: typeof value.text === "string" ? value.text : "" };
}

function normalizeShot(raw: unknown): AssemblyShot | null {
  const value = record(raw);
  if (!value) return null;
  const id = typeof value.id === "string" ? value.id : "";
  if (!id) return null;
  const dialogueLines = Array.isArray(value.dialogue_lines)
    ? value.dialogue_lines.map(normalizeDialogueLine).filter((line): line is AssemblyDialogueLine => !!line)
    : [];
  const dubs = Array.isArray(value.dubs)
    ? value.dubs.map(normalizeDub).filter((dub): dub is AssemblyDubAsset => !!dub)
    : [];
  const dubJobs = Array.isArray(value.dub_jobs)
    ? value.dub_jobs.map(normalizeJob).filter((job): job is AssemblyDubJob => !!job)
    : [];
  return {
    ...value,
    id,
    storyboard_id: typeof value.storyboard_id === "string" ? value.storyboard_id : "",
    shot_no: numberOrZero(value.shot_no),
    edit_duration_s: Number.isFinite(Number(value.edit_duration_s)) ? Number(value.edit_duration_s) : null,
    dialogue_lines: dialogueLines,
    dubs,
    dub_jobs: dubJobs,
    status: typeof value.status === "string" ? value.status : "draft",
    video_asset_id: typeof value.video_asset_id === "string" && value.video_asset_id ? value.video_asset_id : null,
  } as AssemblyShot;
}

function normalizeRender(raw: unknown): AssemblyRender | null {
  const value = record(raw);
  if (!value) return null;
  const id = typeof value.id === "string" ? value.id : "";
  if (!id) return null;
  return {
    ...value,
    id,
    status: (typeof value.status === "string" ? value.status : "failed") as AssemblyRenderStatus,
    bgm_source: (typeof value.bgm_source === "string" ? value.bgm_source : "none") as AssemblyBgmSource | null,
    subtitle_style: (typeof value.subtitle_style === "string" ? value.subtitle_style : "default") as AssemblySubtitleStyle | null,
    params: record(value.params) ? value.params as AssemblyRenderParams : null,
  } as AssemblyRender;
}

function normalizeOverview(raw: unknown): AssemblyOverview {
  const value = record(raw);
  if (!value) return { episodes: [] };
  const episodes: AssemblyEpisodeOverview[] = [];
  if (Array.isArray(value.episodes)) {
    for (const item of value.episodes) {
      const entry = record(item);
      if (!entry) continue;
      const episodeNo = Number(entry.episode_no);
      if (!Number.isFinite(episodeNo) || episodeNo <= 0) continue;
      episodes.push({
        ...entry,
        episode_no: episodeNo,
        title: typeof entry.title === "string" ? entry.title : "",
        est_seconds: Number.isFinite(Number(entry.est_seconds)) ? Number(entry.est_seconds) : undefined,
        storyboard_id: typeof entry.storyboard_id === "string" ? entry.storyboard_id : null,
        storyboard_status: typeof entry.storyboard_status === "string" ? entry.storyboard_status : null,
        shot_count: numberOrZero(entry.shot_count),
        video_count: numberOrZero(entry.video_count),
        approved: Boolean(entry.approved),
        dub_line_count: numberOrZero(entry.dub_line_count),
        dubbed_count: numberOrZero(entry.dubbed_count),
        render_count: numberOrZero(entry.render_count),
        latest_render: normalizeRender(entry.latest_render),
      } as AssemblyEpisodeOverview);
    }
  }
  return { ...value, aspect: typeof value.aspect === "string" ? value.aspect : undefined, episodes } as AssemblyOverview;
}

function normalizeDetail(raw: unknown): AssemblyDetail | null {
  const value = record(raw);
  if (!value) return null;
  const episodeRaw = record(value.episode);
  const storyboardRaw = record(value.storyboard);
  let storyboard: AssemblyStoryboard | null = null;
  if (storyboardRaw) {
    const shots = Array.isArray(storyboardRaw.shots)
      ? storyboardRaw.shots.map(normalizeShot).filter((shot): shot is AssemblyShot => !!shot)
      : [];
    storyboard = {
      ...storyboardRaw,
      id: typeof storyboardRaw.id === "string" ? storyboardRaw.id : "",
      status: typeof storyboardRaw.status === "string" ? storyboardRaw.status : "draft",
      shots,
    } as AssemblyStoryboard;
  }
  const renders = Array.isArray(value.renders)
    ? value.renders.map(normalizeRender).filter((render): render is AssemblyRender => !!render)
    : [];
  const activeRaw = value.active_render ? normalizeRender(value.active_render) : null;
  if (activeRaw && typeof record(value.active_render)?.status !== "string") activeRaw.status = "queued";
  const missingVoices = Array.isArray(value.missing_voice_characters)
    ? value.missing_voice_characters.filter(record).map(item => ({
      ...item,
      id: typeof item.id === "string" ? item.id : String(item.id ?? ""),
      name: typeof item.name === "string" ? item.name : "",
    }))
    : [];
  return {
    ...value,
    episode: {
      no: episodeRaw ? numberOrZero(episodeRaw.no) : 0,
      id: episodeRaw && typeof episodeRaw.id === "string" ? episodeRaw.id : undefined,
      title: episodeRaw && typeof episodeRaw.title === "string" ? episodeRaw.title : "",
      est_seconds: episodeRaw && Number.isFinite(Number(episodeRaw.est_seconds)) ? Number(episodeRaw.est_seconds) : undefined,
    },
    aspect: typeof value.aspect === "string" ? value.aspect : undefined,
    setup: record(value.setup),
    storyboard,
    ready_to_render: Boolean(value.ready_to_render),
    all_videos_ready: Boolean(value.all_videos_ready),
    missing_video_shots: Array.isArray(value.missing_video_shots)
      ? value.missing_video_shots.map(item => Number(item)).filter(item => Number.isFinite(item))
      : [],
    missing_voice_characters: missingVoices,
    uploaded_bgms: Array.isArray(value.uploaded_bgms)
      ? value.uploaded_bgms.filter(record).filter(item => typeof item.id === "string" && item.id) as unknown as AssemblyBgmAsset[]
      : [],
    renders,
    active_render: activeRaw,
    inflight: Boolean(value.inflight),
  } as AssemblyDetail;
}

function normalizeSongs(raw: unknown): AssemblyBgmSong[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter(record).map(item => ({
    ...item,
    id: typeof item.id === "string" ? item.id : "",
    title: typeof item.title === "string" ? item.title : "",
    duration_s: Number.isFinite(Number(item.duration_s)) ? Number(item.duration_s) : null,
  })).filter(item => item.id) as AssemblyBgmSong[];
}

function jobParams(job: AssemblyDubJob): Record<string, unknown> | null {
  if (record(job.params)) return record(job.params);
  if (typeof job.params_json === "string") {
    try { return record(JSON.parse(job.params_json)); } catch { return null; }
  }
  return record(job.params_json);
}

function jobLineIndex(job: AssemblyDubJob): number | null {
  const direct = job.line_index;
  if (typeof direct === "number" && Number.isFinite(direct)) return direct;
  const value = jobParams(job)?.line_index;
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() && Number.isFinite(Number(value))) return Number(value);
  return null;
}

function dubSelected(dub: AssemblyDubAsset): boolean {
  return dub.selected === true || (dub.selected as unknown) === 1 || record(dub.meta)?.selected === true;
}

function durationSuffix(value: unknown): string {
  const seconds = Number(value);
  if (!Number.isFinite(seconds) || seconds <= 0) return "";
  return `（约 ${Math.round(seconds)} 秒）`;
}

function bgmAssetName(asset: AssemblyBgmAsset): string {
  const meta = record(asset.meta);
  const filename = typeof meta?.filename === "string" && meta.filename.trim()
    ? meta.filename.trim()
    : typeof asset.filename === "string" && asset.filename.trim()
      ? asset.filename.trim()
      : "";
  if (filename) return filename;
  return `本地配乐 ${String(asset.id || "").slice(0, 8)}`;
}

function renderDubJobs(jobs: AssemblyDubJob[], keyPrefix: string) {
  if (jobs.length === 0) return null;
  return <ul className="min-w-0 space-y-1 text-fs-13">
    {jobs.map((job, index) => {
      const bad = job.status === "failed" || job.status === "rejected" || job.status === "uncertain" || job.status === "filtered";
      const detail = job.error_message || assemblyErrorCodeLabel(job.error_code);
      return <li key={`${job.id || keyPrefix}-${index}`} className="min-w-0 space-y-1">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className={`tag ${bad ? "tag-rec" : ""}`}>{storyboardJobStatusLabel(job.status)}</span>
          <span className="readout">角色配音任务</span>
          {typeof job.speaker === "string" && job.speaker.trim() ? <span className="min-w-0 break-words">{job.speaker.trim()}</span> : null}
        </div>
        {detail && <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">{detail}</p>}
      </li>;
    })}
  </ul>;
}

export default function AssemblyStage({
  project, owner, busy: outerBusy = false, onBusyChange, onChanged, onSelectStage,
}: {
  project: StudioProject;
  owner: string;
  busy?: boolean;
  onBusyChange?: (busy: boolean) => void;
  onChanged?: () => Promise<void>;
  onSelectStage?: (index: number) => void;
}) {
  const pid = project.id;
  const [overview, setOverview] = useState<AssemblyOverview | null>(null);
  const [detail, setDetail] = useState<AssemblyDetail | null>(null);
  const [episodeNo, setEpisodeNo] = useState<number | null>(null);
  const [songs, setSongs] = useState<AssemblyBgmSong[]>([]);
  const [uploadedExtra, setUploadedExtra] = useState<AssemblyBgmAsset[]>([]);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [readError, setReadError] = useState("");
  const [songsError, setSongsError] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [localBusy, setLocalBusy] = useState(false);
  const [quote, setQuote] = useState<AssemblyDubbingQuote | null>(null);
  const [bgmSource, setBgmSource] = useState<AssemblyBgmSource>("none");
  const [bgmRefId, setBgmRefId] = useState("");
  const [bgmVolume, setBgmVolume] = useState(18);
  const [bgmLoop, setBgmLoop] = useState(true);
  const [subtitleStyle, setSubtitleStyle] = useState<AssemblySubtitleStyle>("default");
  const [transition, setTransition] = useState<AssemblyTransition>("cut");
  const [resolution, setResolution] = useState<AssemblyResolution>("720P");
  const [includeShotAudio, setIncludeShotAudio] = useState(true);
  const [shotVolume, setShotVolume] = useState(100);
  const [includeDubbing, setIncludeDubbing] = useState(true);
  const [dubVolume, setDubVolume] = useState(100);
  const [overwriteDubbing, setOverwriteDubbing] = useState(false);
  const [selectedRenderId, setSelectedRenderId] = useState<string | null>(null);
  const locked = useRef(false);
  const reading = useRef(0);
  const readVersion = useRef(0);
  const currentDetail = useRef<AssemblyDetail | null>(null);
  const episodeRef = useRef<number | null>(null);
  const localBusyRef = useRef(false);
  const outerBusyRef = useRef(outerBusy);
  const onBusyChangeRef = useRef(onBusyChange);
  const onChangedRef = useRef(onChanged);
  const onSelectStageRef = useRef(onSelectStage);
  useEffect(() => { outerBusyRef.current = outerBusy; }, [outerBusy]);
  useEffect(() => { onBusyChangeRef.current = onBusyChange; }, [onBusyChange]);
  useEffect(() => { onChangedRef.current = onChanged; }, [onChanged]);
  useEffect(() => { onSelectStageRef.current = onSelectStage; }, [onSelectStage]);
  const { beginRequest: beginRead } = useAccountRequest(owner);
  const { beginRequest: beginMutation } = useAccountRequest(owner);

  const applyDetail = useCallback((next: AssemblyDetail | null) => {
    currentDetail.current = next;
    setDetail(next);
  }, []);

  const initialize = useCallback(async () => {
    const request = beginRead();
    if (!request) return;
    const version = ++readVersion.current;
    reading.current = version;
    setLoading(true);
    setReadError("");
    try {
      const songsTask = listAssemblyBgmSongs(pid, request.signal).then(
        rawSongs => {
          if (!request.isCurrent()) return;
          setSongs(normalizeSongs(rawSongs));
          setSongsError("");
        },
        cause => {
          if (request.isCurrent()) setSongsError(studioErrorMessage(cause));
        },
      );
      const rawOverview = await getAssemblyOverview(pid, request.signal);
      if (!request.isCurrent()) { await songsTask; return; }
      await songsTask;
      if (!request.isCurrent()) return;
      const nextOverview = normalizeOverview(rawOverview);
      setOverview(nextOverview);
      let target = episodeRef.current;
      if (target == null || !nextOverview.episodes.some(episode => episode.episode_no === target)) {
        target = nextOverview.episodes[0]?.episode_no ?? null;
      }
      episodeRef.current = target;
      setEpisodeNo(target);
      setSelectedRenderId(null);
      if (target != null) {
        const rawDetail = await getEpisodeAssembly(pid, target, request.signal);
        if (!request.isCurrent()) return;
        applyDetail(normalizeDetail(rawDetail));
      } else {
        applyDetail(null);
      }
    } catch (cause) {
      if (request.isCurrent()) setReadError(studioErrorMessage(cause));
    } finally {
      if (reading.current === version) reading.current = 0;
      if (request.isCurrent()) { setLoading(false); setDetailLoading(false); }
    }
  }, [applyDetail, beginRead, pid]);

  useEffect(() => { void Promise.resolve().then(() => initialize()); }, [initialize]);

  const refresh = useCallback(async (force = false, includeOverview = true) => {
    if (!force && (locked.current || reading.current)) return;
    const target = episodeRef.current;
    const request = beginRead();
    if (!request) return;
    const version = ++readVersion.current;
    reading.current = version;
    try {
      if (target != null) {
        const rawDetail = await getEpisodeAssembly(pid, target, request.signal);
        if (!request.isCurrent()) return;
        applyDetail(normalizeDetail(rawDetail));
        setReadError("");
      }
      if (includeOverview) {
        const rawOverview = await getAssemblyOverview(pid, request.signal);
        if (!request.isCurrent()) return;
        setOverview(normalizeOverview(rawOverview));
      }
    } catch (cause) {
      if (request.isCurrent()) setReadError(studioErrorMessage(cause));
    } finally {
      if (reading.current === version) reading.current = 0;
      if (request.isCurrent()) { setLoading(false); setDetailLoading(false); }
    }
  }, [applyDetail, beginRead, pid]);

  const loadSongs = useCallback(async () => {
    const request = beginRead();
    if (!request) return;
    const version = ++readVersion.current;
    reading.current = version;
    try {
      const rawSongs = await listAssemblyBgmSongs(pid, request.signal);
      if (!request.isCurrent()) return;
      setSongs(normalizeSongs(rawSongs));
      setSongsError("");
    } catch (cause) {
      if (request.isCurrent()) setSongsError(studioErrorMessage(cause));
    } finally {
      if (reading.current === version) reading.current = 0;
    }
  }, [beginRead, pid]);

  const chooseEpisode = async (target: number) => {
    if (locked.current || localBusyRef.current || outerBusyRef.current) return;
    if (target === episodeRef.current && currentDetail.current) return;
    const request = beginRead();
    if (!request) return;
    const version = ++readVersion.current;
    reading.current = version;
    episodeRef.current = target;
    setEpisodeNo(target);
    setSelectedRenderId(null);
    setQuote(null);
    setError("");
    setNotice("");
    applyDetail(null);
    setDetailLoading(true);
    setReadError("");
    try {
      const rawDetail = await getEpisodeAssembly(pid, target, request.signal);
      if (!request.isCurrent()) return;
      applyDetail(normalizeDetail(rawDetail));
    } catch (cause) {
      if (request.isCurrent()) setReadError(studioErrorMessage(cause));
    } finally {
      if (reading.current === version) reading.current = 0;
      if (request.isCurrent()) setDetailLoading(false);
    }
  };

  useEffect(() => () => { onBusyChangeRef.current?.(false); }, []);

  const runMutation = async (
    action: (signal: AbortSignal, isCurrent: () => boolean) => Promise<unknown>,
    message?: string,
  ): Promise<boolean> => {
    if (locked.current || (outerBusyRef.current && !localBusyRef.current)) throw new Error("正在处理，请稍候。");
    const request = beginMutation();
    if (!request) throw new Error("当前账号已变更，操作已取消。");
    locked.current = true;
    localBusyRef.current = true;
    setLocalBusy(true);
    onBusyChangeRef.current?.(true);
    setError("");
    setNotice("");
    try {
      await action(request.signal, request.isCurrent);
      if (!request.isCurrent()) return false;
      await refresh(true, true);
      if (!request.isCurrent()) return false;
      await onChangedRef.current?.();
      if (!request.isCurrent()) return false;
      if (message) setNotice(message);
      return true;
    } catch (cause) {
      if (request.isCurrent()) {
        if (cause instanceof ApiError && cause.status === 409) await refresh(true, true);
        if (request.isCurrent()) setError(studioErrorMessage(cause));
      }
      throw cause;
    } finally {
      locked.current = false;
      localBusyRef.current = false;
      if (request.isCurrent()) {
        setLocalBusy(false);
        onBusyChangeRef.current?.(false);
      }
    }
  };

  const mutate = async (
    action: (signal: AbortSignal, isCurrent: () => boolean) => Promise<unknown>,
    message?: string,
  ): Promise<void> => {
    if (locked.current || localBusyRef.current || outerBusyRef.current) return;
    try { await runMutation(action, message); }
    catch { return; }
  };

  const goToStage = (index: number) => {
    onSelectStageRef.current?.(index);
  };

  const episodes = overview?.episodes ?? [];
  const storyboard = detail?.storyboard ?? null;
  const shots = storyboard && Array.isArray(storyboard.shots) ? storyboard.shots : [];
  const sortedShots = shots.slice().sort((left, right) => numberOrZero(left.shot_no) - numberOrZero(right.shot_no));
  const missingVideoShots = Array.isArray(detail?.missing_video_shots) ? detail.missing_video_shots : [];
  const missingVoices = Array.isArray(detail?.missing_voice_characters) ? detail.missing_voice_characters : [];
  const missingVoiceNames = Array.from(new Set(
    missingVoices.map(item => (item?.name || item?.id || "").trim()).filter(Boolean),
  ));
  const hasDialogue = shots.some(shot => (Array.isArray(shot.dialogue_lines) ? shot.dialogue_lines : []).some(line => {
    const text = typeof line === "string" ? line : line?.text;
    return typeof text === "string" && text.trim().length > 0;
  }));
  const uploadedBgms: AssemblyBgmAsset[] = [];
  const seenUploadIds = new Set<string>();
  for (const item of [...(Array.isArray(detail?.uploaded_bgms) ? detail.uploaded_bgms : []), ...uploadedExtra]) {
    if (!item || typeof item.id !== "string" || !item.id || seenUploadIds.has(item.id)) continue;
    seenUploadIds.add(item.id);
    uploadedBgms.push(item);
  }
  const renders = Array.isArray(detail?.renders) ? detail.renders : [];
  const isActiveStatus = (status: string | null | undefined) => status === "queued" || status === "running";
  const activeRender = (detail?.active_render && (isActiveStatus(detail.active_render.status) || !detail.active_render.status))
    ? detail.active_render
    : renders.find(render => isActiveStatus(render.status)) ?? null;
  const succeededRenders = renders.filter(render => render.status === "succeeded");
  const chosenRender = selectedRenderId
    ? succeededRenders.find(render => render.id === selectedRenderId) ?? null
    : null;
  const preview = chosenRender ?? succeededRenders[0] ?? null;
  const warnings = preview && preview.params && Array.isArray(preview.params.warnings)
    ? preview.params.warnings.filter((item): item is string => typeof item === "string" && item.trim().length > 0)
    : [];
  const disabled = localBusy || outerBusy;
  const bgmMissingRef = bgmSource !== "none" && !bgmRefId;
  let bgmProblem = "";
  if (bgmSource === "song" && !bgmRefId) {
    bgmProblem = songs.length === 0
      ? "还没有可用的写歌工坊歌曲，请改用本地上传或选择无配乐。"
      : "请选择一首写歌工坊歌曲。";
  } else if (bgmSource === "upload" && !bgmRefId) {
    bgmProblem = uploadedBgms.length === 0
      ? "还没有已上传配乐，请上传本地音频或选择无配乐。"
      : "请选择一首已上传配乐。";
  }
  const renderDisabled = disabled || !detail?.ready_to_render || !storyboard || Boolean(activeRender) || bgmMissingRef;
  const running = assemblyInflight(detail);

  useEffect(() => {
    if (!running) return;
    let stopped = false;
    let pending = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const schedule = () => {
      clearTimeout(timer);
      if (!stopped && !document.hidden && assemblyInflight(currentDetail.current)) timer = setTimeout(tick, 5000);
    };
    const tick = async () => {
      if (stopped || pending || document.hidden) return;
      if (!assemblyInflight(currentDetail.current)) return;
      if (locked.current || localBusyRef.current || outerBusyRef.current) { schedule(); return; }
      pending = true;
      try { await refresh(false, false); }
      finally { pending = false; schedule(); }
    };
    const visibility = () => { clearTimeout(timer); if (!document.hidden) void tick(); };
    schedule();
    document.addEventListener("visibilitychange", visibility);
    return () => { stopped = true; clearTimeout(timer); document.removeEventListener("visibilitychange", visibility); };
  }, [refresh, running]);

  const changeBgmSource = (next: AssemblyBgmSource) => {
    setBgmSource(next);
    if (next === "none") { setBgmRefId(""); return; }
    if (next === "song") {
      setBgmRefId(previous => songs.some(song => song.id === previous) ? previous : "");
      return;
    }
    setBgmRefId(previous => uploadedBgms.some(asset => asset.id === previous) ? previous : "");
  };

  const handleUploadBgm = (file: File | undefined) => {
    if (!file || locked.current || localBusyRef.current || outerBusyRef.current) return;
    void mutate(async (signal, isCurrent) => {
      const asset = await uploadAssemblyBgm(pid, file, signal);
      if (!isCurrent()) return;
      const uploadedId = asset && typeof asset.id === "string" ? asset.id : "";
      if (uploadedId) {
        setUploadedExtra(previous => previous.some(item => item.id === uploadedId) ? previous : [asset, ...previous]);
        setBgmSource("upload");
        setBgmRefId(uploadedId);
      }
      const nextSongs = await listAssemblyBgmSongs(pid, signal);
      if (!isCurrent()) return;
      setSongs(normalizeSongs(nextSongs));
      setSongsError("");
    }, "本地配乐已上传并选中。");
  };

  const handleSelectDubbing = (shotId: string, assetId: string | null, lineIndex: number) => {
    if (locked.current || localBusyRef.current || outerBusyRef.current) return;
    void mutate(
      signal => selectShotDubbing(shotId, assetId, lineIndex, signal),
      assetId == null ? "已静音跳过该句配音。" : "已切换配音版本。",
    );
  };

  const requestDubbingQuote = () => {
    if (locked.current || localBusyRef.current || outerBusyRef.current) return;
    const sb = currentDetail.current?.storyboard;
    if (!sb) { setError("分镜尚未生成，无法报价角色配音。"); return; }
    if (!hasDialogue) { setError("这一集没有台词，无需报价角色配音。"); return; }
    if (missingVoices.length > 0) { setError("请先前往「②定妆」为缺少声线的角色配置声线。"); return; }
    const body: AssemblyDubbingQuoteInput = { shot_ids: null, overwrite: overwriteDubbing };
    void mutate(async (signal, isCurrent) => {
      const value = await quoteAssemblyDubbing(sb.id, body, signal);
      if (!isCurrent()) return;
      setQuote(value);
    }, "配音报价已就绪，请核对后确认。");
  };

  const confirmDubbingQuote = async (): Promise<void> => {
    const chosen = quote;
    if (!chosen) return;
    const sb = currentDetail.current?.storyboard;
    if (!sb) throw new Error("分镜尚未生成。");
    const completed = await runMutation(async (signal, isCurrent) => {
      await startAssemblyDubbing(sb.id, chosen.id, signal);
      if (!isCurrent()) return;
    }, "角色配音任务已提交。");
    if (completed) setQuote(null);
  };

  const requestApprove = () => {
    if (locked.current || localBusyRef.current || outerBusyRef.current) return;
    const sb = currentDetail.current?.storyboard;
    if (!sb) { setError("分镜尚未生成。"); return; }
    void mutate(signal => approveStoryboard(sb.id, signal), "分镜已批准，可以免费合成成片了。");
  };

  const cancelRender = () => {
    if (locked.current || localBusyRef.current || outerBusyRef.current) return;
    const target = activeRender;
    if (!target) return;
    void mutate(signal => cancelAssemblyRender(target.id, signal), "已请求取消合成。");
  };

  const submitRender = () => {
    if (locked.current || localBusyRef.current || outerBusyRef.current) return;
    const current = currentDetail.current;
    const sb = current?.storyboard;
    if (!sb) { setError("分镜尚未生成，无法合成成片。"); return; }
    if (!current?.ready_to_render) { setError("请先批准分镜并补齐镜头视频。"); return; }
    if (activeRender) { setError("本集已有渲染任务正在进行，请等待完成或先取消。"); return; }
    if (bgmMissingRef) { setError(bgmProblem || "请先选择配乐或改为无配乐。"); return; }
    const input: AssemblyRenderCreateInput = {
      bgm_source: bgmSource,
      bgm_ref_id: bgmSource === "none" ? null : (bgmRefId || null),
      bgm_volume: bgmVolume / 100,
      subtitle_style: subtitleStyle,
      resolution,
      transition,
      transition_s: 0.3,
      bgm_loop: bgmLoop,
      include_shot_audio: includeShotAudio,
      shot_audio_volume: shotVolume / 100,
      include_dubbing: includeDubbing,
      dubbing_volume: dubVolume / 100,
      subtitle_overrides: null,
    };
    void mutate(signal => createAssemblyRender(sb.id, input, signal), "已开始免费合成成片，请稍候查看进度。");
  };

  const allVideosReady = Boolean(detail?.all_videos_ready);
  const readyToRender = Boolean(detail?.ready_to_render);

  return <div className="min-w-0 space-y-5">
    {loading && <LoadingState>正在读取成片信息…</LoadingState>}
    {readError && <ErrorNotice message={readError} retry={() => void initialize()} />}
    {songsError && <ErrorNotice message={songsError} retry={() => void loadSongs()} />}
    {error && <ErrorNotice message={error} />}
    {notice && <p role="status" aria-live="polite" className="text-fs-13 text-[color:var(--ink2)]">{notice}</p>}

    {!loading && !readError && overview && episodes.length === 0 && <EmptyState>还没有可合成的分集，请先在「①拆解」完成并批准分集方案。</EmptyState>}

    {episodes.length > 0 && <section className="min-w-0 space-y-2" aria-label="分集列表">
      <h2 className="text-fs-18 tracking-[.16em]">选择分集</h2>
      <div className="grid min-w-0 grid-cols-1 gap-2 @[760px]:grid-cols-2">
        {episodes.map(episode => {
          const selectedEpisode = episode.episode_no === episodeNo;
          const statusText = episode.storyboard_status ? storyboardStatusLabel(episode.storyboard_status) : "未生成分镜";
          const latest = episode.latest_render ?? null;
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
              <span className="tag">{statusText}</span>
            </span>
            <span className="block min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">视频就绪 {episode.video_count}/{episode.shot_count}</span>
            <span className="block min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">配音 {episode.dubbed_count}/{episode.dub_line_count} · 渲染 {episode.render_count}</span>
            {latest && <span className="block min-w-0 break-words text-fs-12 text-[color:var(--ink2)]">最近渲染：{assemblyStatusLabel(latest.status)}</span>}
          </button>;
        })}
      </div>
    </section>}

    {(detailLoading || (loading && episodes.length > 0)) && <LoadingState>正在读取本集成片…</LoadingState>}
    {!loading && !overview && !readError && <ErrorNotice message="成片数据尚未就绪，请重新加载。" retry={() => void initialize()} />}

    {!loading && !detailLoading && detail && <>
      {!storyboard && <section className="ceramic-card min-w-0 space-y-3 rounded-2xl p-4 @[640px]:p-5" aria-label="成片前置门禁">
        <h2 className="text-fs-18 tracking-[.16em]">先完成分镜才能合成</h2>
        <p className="min-w-0 break-words text-fs-13 leading-[1.9]">这一集还没有分镜，请先到「③分镜」生成并批准分镜，再回来合成成片。</p>
        <button type="button" className="btn btn-quiet min-h-10" disabled={disabled} onClick={() => goToStage(2)}>前往 ③分镜</button>
      </section>}

      {storyboard && (!allVideosReady || missingVideoShots.length > 0) && <section className="ceramic-card min-w-0 space-y-3 rounded-2xl p-4 @[640px]:p-5" aria-label="成片前置门禁">
        <h2 className="text-fs-18 tracking-[.16em]">镜头视频尚未齐备</h2>
        {missingVideoShots.length > 0
          ? <p className="min-w-0 break-words text-fs-13 leading-[1.9]">缺少视频的镜头：{missingVideoShots.map(no => `第 ${no} 镜`).join("、")}。请先到「③分镜」补齐镜头视频。</p>
          : <p className="min-w-0 break-words text-fs-13 leading-[1.9]">本集还没有可用的镜头视频，请先到「③分镜」生成镜头视频。</p>}
        <button type="button" className="btn btn-quiet min-h-10" disabled={disabled} onClick={() => goToStage(2)}>前往 ③分镜</button>
      </section>}

      {storyboard && allVideosReady && missingVideoShots.length === 0 && !readyToRender && <section className="ceramic-card min-w-0 space-y-3 rounded-2xl p-4 @[640px]:p-5" aria-label="成片前置门禁">
        <h2 className="text-fs-18 tracking-[.16em]">分镜尚未批准</h2>
        <p className="min-w-0 break-words text-fs-13 leading-[1.9]">镜头视频已齐备，请先批准本集分镜，批准后即可免费合成成片。</p>
        <div className="flex min-w-0 flex-wrap gap-2">
          <button type="button" className="btn btn-primary min-h-10" disabled={disabled} onClick={requestApprove}>批准分镜</button>
          <button type="button" className="btn btn-quiet min-h-10" disabled={disabled} onClick={() => goToStage(2)}>前往 ③分镜</button>
        </div>
      </section>}

      {activeRender && <section className="ceramic-card min-w-0 space-y-2 rounded-2xl p-4 @[640px]:p-5" aria-label="在途渲染">
        <p role="status" className="min-w-0 break-words text-fs-15">本集正在合成：{assemblyStatusLabel(activeRender.status)}。可等待完成，或取消本次合成。</p>
        <button type="button" className="btn btn-danger min-h-10 max-w-full whitespace-normal" disabled={disabled} onClick={cancelRender}>取消合成</button>
      </section>}

      {storyboard && sortedShots.length > 0 && <section className="ceramic-card min-w-0 space-y-3 rounded-2xl p-4 @[640px]:p-5" aria-label="镜头时间线">
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
          <h2 className="text-fs-18 tracking-[.16em]">镜头时间线</h2>
          <span className="readout">共 {sortedShots.length} 镜</span>
        </div>
        <div className="min-w-0 space-y-3">
          {sortedShots.map(shot => {
            const lines = Array.isArray(shot.dialogue_lines) ? shot.dialogue_lines : [];
            const shotDubs = Array.isArray(shot.dubs) ? shot.dubs : [];
            const shotJobs = Array.isArray(shot.dub_jobs) ? shot.dub_jobs : [];
            const otherJobs = shotJobs.filter(job => {
              const lineIndex = jobLineIndex(job);
              return lineIndex == null || lineIndex < 0 || lineIndex >= lines.length;
            });
            return <div key={shot.id} className="ceramic-card min-w-0 space-y-3 rounded-xl p-3">
              <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
                <span className="min-w-0 break-words text-fs-15">第 {shot.shot_no} 镜</span>
                <span className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="readout">剪辑时长 {typeof shot.edit_duration_s === "number" && Number.isFinite(shot.edit_duration_s) ? `${shot.edit_duration_s} 秒` : "—"}</span>
                  {shot.video_asset_id ? <span className="tag">视频已关联</span> : <span className="tag tag-rec">缺少视频</span>}
                </span>
              </div>
              {lines.length === 0 && <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">本镜无台词，可直接使用视频原声。</p>}
              {lines.length > 0 && <ul className="min-w-0 space-y-3">
                {lines.map((line, lineIndex) => {
                  const speaker = typeof line.speaker === "string" ? line.speaker.trim() : "";
                  const text = typeof line.text === "string" ? line.text.trim() : "";
                  const lineDubs = shotDubs
                    .filter(dub => numberOrZero(dub.line_index) === lineIndex)
                    .slice()
                    .sort((left, right) => numberOrZero(left.version_no) - numberOrZero(right.version_no));
                  const selectedDub = lineDubs.find(dubSelected) ?? null;
                  const lineJobs = shotJobs.filter(job => jobLineIndex(job) === lineIndex);
                  return <li key={`${shot.id}-line-${lineIndex}`} className="min-w-0 space-y-2 border-t border-[color:var(--carve)] pt-2 text-fs-13">
                    <div className="flex min-w-0 flex-wrap items-baseline gap-2">
                      <span className="text-fs-12 text-[color:var(--ink2)]">第 {lineIndex + 1} 句</span>
                      {speaker && <span className="tag">{speaker}</span>}
                      <span className="min-w-0 break-words">{text || "（空台词）"}</span>
                    </div>
                    {lineDubs.length > 0 && <div className="flex min-w-0 flex-wrap items-center gap-2">
                      {lineDubs.map(dub => <button
                        key={dub.id}
                        type="button"
                        aria-pressed={dubSelected(dub)}
                        disabled={disabled}
                        className={`btn btn-quiet min-h-10 ${dubSelected(dub) ? "border-[color:var(--ink)]" : ""}`}
                        onClick={() => handleSelectDubbing(shot.id, dub.id, lineIndex)}
                      >第 {numberOrZero(dub.version_no) || 1} 版</button>)}
                      <button type="button" className="btn btn-quiet min-h-10" disabled={disabled} onClick={() => handleSelectDubbing(shot.id, null, lineIndex)}>静音跳过</button>
                    </div>}
                    {lineDubs.length === 0 && <p className="min-w-0 break-words text-fs-12 text-[color:var(--ink2)]">本句暂无配音版本，可直接使用视频原声。</p>}
                    {selectedDub && <StudioAssetAudio
                      assetId={selectedDub.id}
                      label={`第 ${numberOrZero(selectedDub.version_no) || 1} 版配音 · ${selectedDub.speaker || speaker || "角色"}`}
                    />}
                    {!selectedDub && lineDubs.length > 0 && <p className="min-w-0 break-words text-fs-12 text-[color:var(--ink2)]">当前为静音跳过，成片不会混入本句配音。</p>}
                    {renderDubJobs(lineJobs, `${shot.id}-line-${lineIndex}`)}
                  </li>;
                })}
              </ul>}
              {renderDubJobs(otherJobs, `${shot.id}-other`)}
            </div>;
          })}
        </div>
      </section>}

      <section className="ceramic-card min-w-0 space-y-3 rounded-2xl p-4 @[640px]:p-5" aria-label="可选角色配音">
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
          <h2 className="text-fs-18 tracking-[.16em]">可选角色配音（付费，可跳过）</h2>
          {detail.inflight && !activeRender && <span className="tag">配音任务进行中</span>}
        </div>
        <p className="min-w-0 break-words text-fs-13 leading-[1.9] text-[color:var(--ink2)]">可直接使用视频原声或无台词时跳过，不花钱。只有需要角色配音时才报价生成。</p>
        {missingVoiceNames.length > 0 && <div className="min-w-0 space-y-2">
          <p className="min-w-0 break-words text-fs-13">以下角色尚未在「②定妆」配置声线：{missingVoiceNames.join("、")}</p>
          <button type="button" className="btn btn-quiet min-h-10" disabled={disabled} onClick={() => goToStage(1)}>前往 ②定妆</button>
        </div>}
        {!storyboard && <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">生成并批准分镜后才能报价角色配音。</p>}
        {storyboard && !hasDialogue && <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">这一集没有台词，可直接使用视频原声，无需生成配音。</p>}
        <label className="inline-flex min-h-10 items-center gap-2 text-fs-13">
          <input
            id="重新生成已有配音"
            aria-label="重新生成已有配音"
            type="checkbox"
            checked={overwriteDubbing}
            disabled={disabled}
            className="h-5 w-5 accent-[color:var(--ink)]"
            onChange={event => setOverwriteDubbing(event.target.checked)}
          />
          重新生成已有配音
        </label>
        <div className="flex min-w-0 flex-wrap gap-2">
          <button
            type="button"
            className="btn btn-primary min-h-10 max-w-full whitespace-normal"
            disabled={disabled || !storyboard || !hasDialogue || missingVoices.length > 0}
            onClick={requestDubbingQuote}
          >报价生成配音</button>
        </div>
        <p className="text-fs-12 leading-relaxed text-[color:var(--ink2)]">报价 15 分钟内有效，确认一次后不能重复使用。</p>
      </section>

      <section className="ceramic-card min-w-0 space-y-4 rounded-2xl p-4 @[640px]:p-5" aria-label="合成设置">
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
          <h2 className="text-fs-18 tracking-[.16em]">合成设置</h2>
          <span className="tag">本地合成免费 ¥0.00</span>
        </div>
        <p className="min-w-0 break-words text-fs-13 leading-[1.9] text-[color:var(--ink2)]">本地 ffmpeg 合成不扣额度，始终 ¥0.00。</p>

        <div className="min-w-0 space-y-3 border-t border-[color:var(--carve)] pt-3">
          <h3 className="text-fs-16.5">配乐</h3>
          <div className="grid min-w-0 grid-cols-1 gap-3 @[720px]:grid-cols-2">
            <label className="min-w-0 text-fs-13">
              <span className="mb-1 block text-[color:var(--ink2)]">配乐模式</span>
              <select
                id="BGM 模式"
                aria-label="BGM 模式"
                value={bgmSource}
                disabled={disabled}
                className={`${breakdownFieldClass} min-h-10 py-2`}
                onChange={event => changeBgmSource(event.target.value as AssemblyBgmSource)}
              >
                <option value="none">无配乐</option>
                <option value="song">写歌工坊</option>
                <option value="upload">本地上传</option>
              </select>
            </label>
            {bgmSource === "song" && <label className="min-w-0 text-fs-13">
              <span className="mb-1 block text-[color:var(--ink2)]">写歌工坊歌曲</span>
              <select
                id="BGM 歌曲"
                aria-label="BGM 歌曲"
                value={bgmRefId}
                disabled={disabled}
                className={`${breakdownFieldClass} min-h-10 py-2`}
                onChange={event => setBgmRefId(event.target.value)}
              >
                <option value="">请选择歌曲</option>
                {songs.map(song => <option key={song.id} value={song.id}>{song.title || "未命名歌曲"}{durationSuffix(song.duration_s)}</option>)}
              </select>
            </label>}
            {bgmSource === "upload" && <div className="min-w-0 space-y-2">
              <label className="block min-w-0 text-fs-13">
                <span className="mb-1 block text-[color:var(--ink2)]">上传本地配乐（≤ 50MB）</span>
                <input
                  id="上传本地配乐"
                  aria-label="上传本地配乐"
                  type="file"
                  accept="audio/*,.mp3,.wav,.m4a,.ogg,.flac"
                  disabled={disabled}
                  className="block min-w-0 max-w-full text-fs-13"
                  onChange={(event: ChangeEvent<HTMLInputElement>) => {
                    const files = event.target.files;
                    handleUploadBgm(files && files.length > 0 ? files[0] : undefined);
                  }}
                />
              </label>
              <label className="block min-w-0 text-fs-13">
                <span className="mb-1 block text-[color:var(--ink2)]">已上传配乐</span>
                <select
                  id="已上传配乐"
                  aria-label="已上传配乐"
                  value={bgmRefId}
                  disabled={disabled}
                  className={`${breakdownFieldClass} min-h-10 py-2`}
                  onChange={event => setBgmRefId(event.target.value)}
                >
                  <option value="">请选择已上传配乐</option>
                  {uploadedBgms.map(asset => <option key={asset.id} value={asset.id}>{bgmAssetName(asset)}{durationSuffix(asset.duration_s)}</option>)}
                </select>
              </label>
            </div>}
          </div>
          {bgmSource === "song" && songs.length === 0 && <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">还没有写歌工坊歌曲，可先在写歌工坊生成歌曲，或改用本地上传或选择无配乐。</p>}
          {bgmSource === "upload" && uploadedBgms.length === 0 && <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">还没有已上传配乐，请选择本地音频上传（支持 MP3、WAV、M4A、OGG、FLAC，≤ 50MB）。</p>}
          {bgmProblem && <p role="status" className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">{bgmProblem}</p>}
          <div className="grid min-w-0 grid-cols-1 gap-3 @[720px]:grid-cols-2">
            <label className="min-w-0 text-fs-13">
              <span className="mb-1 block text-[color:var(--ink2)]">BGM 音量 {bgmVolume}%</span>
              <input
                id="BGM 音量"
                aria-label="BGM 音量"
                type="range"
                min={0}
                max={100}
                step={1}
                value={bgmVolume}
                disabled={disabled}
                className="block w-full accent-[color:var(--ink)]"
                onChange={event => setBgmVolume(clampPercent(event.target.value, bgmVolume))}
              />
            </label>
            <label className="inline-flex min-h-10 items-center gap-2 self-end text-fs-13">
              <input
                id="循环配乐"
                aria-label="循环配乐"
                type="checkbox"
                checked={bgmLoop}
                disabled={disabled}
                className="h-5 w-5 accent-[color:var(--ink)]"
                onChange={event => setBgmLoop(event.target.checked)}
              />
              循环播放配乐
            </label>
          </div>
        </div>

        <div className="min-w-0 space-y-3 border-t border-[color:var(--carve)] pt-3">
          <h3 className="text-fs-16.5">字幕、转场与清晰度</h3>
          <div className="grid min-w-0 grid-cols-1 gap-3 @[720px]:grid-cols-3">
            <label className="min-w-0 text-fs-13">
              <span className="mb-1 block text-[color:var(--ink2)]">字幕样式</span>
              <select
                id="字幕样式"
                aria-label="字幕样式"
                value={subtitleStyle}
                disabled={disabled}
                className={`${breakdownFieldClass} min-h-10 py-2`}
                onChange={event => setSubtitleStyle(event.target.value as AssemblySubtitleStyle)}
              >
                <option value="default">{assemblySubtitleStyleLabel("default")}</option>
                <option value="cinematic">{assemblySubtitleStyleLabel("cinematic")}</option>
                <option value="soft">{assemblySubtitleStyleLabel("soft")}</option>
                <option value="none">{assemblySubtitleStyleLabel("none")}</option>
              </select>
            </label>
            <label className="min-w-0 text-fs-13">
              <span className="mb-1 block text-[color:var(--ink2)]">转场</span>
              <select
                id="转场"
                aria-label="转场"
                value={transition}
                disabled={disabled}
                className={`${breakdownFieldClass} min-h-10 py-2`}
                onChange={event => setTransition(event.target.value as AssemblyTransition)}
              >
                <option value="cut">{assemblyTransitionLabel("cut")}</option>
                <option value="crossfade">{assemblyTransitionLabel("crossfade")}</option>
              </select>
            </label>
            <label className="min-w-0 text-fs-13">
              <span className="mb-1 block text-[color:var(--ink2)]">清晰度</span>
              <select
                id="清晰度"
                aria-label="清晰度"
                value={resolution}
                disabled={disabled}
                className={`${breakdownFieldClass} min-h-10 py-2`}
                onChange={event => setResolution(event.target.value as AssemblyResolution)}
              >
                <option value="720P">720P</option>
                <option value="1080P">1080P</option>
              </select>
            </label>
          </div>
          <p className="text-fs-12 leading-relaxed text-[color:var(--ink2)]">转场叠化时长固定为 0.3 秒，仅在多镜头时生效。</p>
        </div>

        <div className="min-w-0 space-y-3 border-t border-[color:var(--carve)] pt-3">
          <h3 className="text-fs-16.5">音频混音</h3>
          <div className="grid min-w-0 grid-cols-1 gap-3 @[720px]:grid-cols-2">
            <div className="min-w-0 space-y-2">
              <label className="inline-flex min-h-10 items-center gap-2 text-fs-13">
                <input
                  id="视频原声"
                  aria-label="视频原声"
                  type="checkbox"
                  checked={includeShotAudio}
                  disabled={disabled}
                  className="h-5 w-5 accent-[color:var(--ink)]"
                  onChange={event => setIncludeShotAudio(event.target.checked)}
                />
                包含视频原声
              </label>
              <label className="min-w-0 text-fs-13">
                <span className="mb-1 block text-[color:var(--ink2)]">视频原声音量 {shotVolume}%</span>
                <input
                  id="视频原声音量"
                  aria-label="视频原声音量"
                  type="range"
                  min={0}
                  max={100}
                  step={1}
                  value={shotVolume}
                  disabled={disabled}
                  className="block w-full accent-[color:var(--ink)]"
                  onChange={event => setShotVolume(clampPercent(event.target.value, shotVolume))}
                />
              </label>
            </div>
            <div className="min-w-0 space-y-2">
              <label className="inline-flex min-h-10 items-center gap-2 text-fs-13">
                <input
                  id="角色配音"
                  aria-label="角色配音"
                  type="checkbox"
                  checked={includeDubbing}
                  disabled={disabled}
                  className="h-5 w-5 accent-[color:var(--ink)]"
                  onChange={event => setIncludeDubbing(event.target.checked)}
                />
                包含角色配音
              </label>
              <label className="min-w-0 text-fs-13">
                <span className="mb-1 block text-[color:var(--ink2)]">角色配音音量 {dubVolume}%</span>
                <input
                  id="角色配音音量"
                  aria-label="角色配音音量"
                  type="range"
                  min={0}
                  max={100}
                  step={1}
                  value={dubVolume}
                  disabled={disabled}
                  className="block w-full accent-[color:var(--ink)]"
                  onChange={event => setDubVolume(clampPercent(event.target.value, dubVolume))}
                />
              </label>
            </div>
          </div>
        </div>

        <div className="flex min-w-0 flex-wrap items-center gap-3 border-t border-[color:var(--carve)] pt-3">
          <button
            type="button"
            className="btn btn-primary min-h-10 max-w-full whitespace-normal"
            disabled={renderDisabled}
            onClick={submitRender}
          >免费合成成片（¥0.00）</button>
          <span className="readout">免费合成 ¥0.00</span>
        </div>
        {bgmProblem && bgmMissingRef && <p role="status" className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">{bgmProblem}</p>}
        {!readyToRender && <p role="status" className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">满足前置门禁后才能合成成片。</p>}
      </section>

      <section className="ceramic-card min-w-0 space-y-4 rounded-2xl p-4 @[640px]:p-5" aria-label="成片预览与下载">
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
          <h2 className="text-fs-18 tracking-[.16em]">成片预览与下载</h2>
          {preview && <span className="tag">{assemblyStatusLabel(preview.status)}</span>}
        </div>
        {preview ? <>
          <video
            controls
            preload="metadata"
            src={preview.video_asset_id ? studioAssetUrl(preview.video_asset_id) : ""}
            aria-label="成片预览"
            className="block w-full rounded-xl"
          >
            {preview.subtitle_style !== "none" && <track
              kind="subtitles"
              srcLang="zh"
              label="中文字幕"
              src={assemblySubtitleUrl(preview.id, "vtt")}
              default={true}
            />}
          </video>
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <a href={assemblyDownloadUrl(preview.id)} download className="btn btn-primary min-h-10 inline-flex items-center">下载 MP4 成片</a>
            {preview.subtitle_style !== "none" && <a href={assemblySubtitleUrl(preview.id, "srt")} download className="btn btn-quiet min-h-10 inline-flex items-center">下载 SRT 字幕</a>}
          </div>
          <p className="readout min-w-0 break-words">配乐：{assemblyBgmSourceLabel(preview.bgm_source)} · 字幕：{assemblySubtitleStyleLabel(preview.subtitle_style)} · 清晰度：{assemblyResolutionLabel(preview.params?.resolution)} · 转场：{assemblyTransitionLabel(preview.params?.transition)}</p>
          {preview.params?.effective_subtitle_style && preview.params.effective_subtitle_style !== preview.subtitle_style && <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">实际输出字幕：{assemblySubtitleStyleLabel(preview.params.effective_subtitle_style)}</p>}
          {warnings.length > 0 && <div className="min-w-0 space-y-1">
            <h3 className="text-fs-16.5">合成提示</h3>
            <ul className="min-w-0 space-y-1 text-fs-13 leading-relaxed text-[color:var(--ink2)]">
              {warnings.map((warning, index) => <li key={`${index}-${warning}`} className="min-w-0 break-words">{warning}</li>)}
            </ul>
          </div>}
        </> : <EmptyState>还没有可预览的成功成片。完成一次免费合成后，可在这里在线预览并下载 MP4 与字幕。</EmptyState>}
      </section>

      {renders.length > 0 && <section className="ceramic-card min-w-0 space-y-3 rounded-2xl p-4 @[640px]:p-5" aria-label="渲染历史">
        <h2 className="text-fs-18 tracking-[.16em]">渲染历史</h2>
        <ul className="min-w-0 space-y-2">
          {renders.map((render, index) => {
            const isSucceeded = render.status === "succeeded";
            const active = preview?.id === render.id;
            const params = render.params;
            const summary = `配乐：${assemblyBgmSourceLabel(render.bgm_source)} · 字幕：${assemblySubtitleStyleLabel(render.subtitle_style)} · 清晰度：${assemblyResolutionLabel(params?.resolution)} · 转场：${assemblyTransitionLabel(params?.transition)}`;
            const timeText = formatAssemblyDate(render.created_at || render.finished_at || "");
            const codeText = assemblyErrorCodeLabel(render.error_code);
            const errorText = [codeText, render.error_message || ""].filter(part => typeof part === "string" && part.trim()).join("；");
            const failureText = render.status === "failed" ? (errorText || "合成失败，请稍后重试。") : errorText;
            return <li key={render.id || index} className="min-w-0">
              <button
                type="button"
                aria-pressed={active}
                disabled={!isSucceeded}
                className={`ceramic-card w-full min-w-0 space-y-1 rounded-xl p-3 text-left ${active ? "border-[color:var(--ink)]" : ""}`}
                onClick={() => { if (isSucceeded) setSelectedRenderId(render.id); }}
              >
                <span className="flex min-w-0 flex-wrap items-center justify-between gap-2">
                  <span className="min-w-0 break-words text-fs-15">第 {index + 1} 版 · {assemblyStatusLabel(render.status)}</span>
                  {timeText && <span className="readout min-w-0 break-words">{timeText}</span>}
                </span>
                <span className="block min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">{summary}</span>
                {typeof render.duration_s === "number" && Number.isFinite(render.duration_s) && <span className="block readout">时长 {render.duration_s.toFixed(1)} 秒</span>}
                {failureText && <span className="block min-w-0 break-words text-fs-13">{failureText}</span>}
              </button>
            </li>;
          })}
        </ul>
      </section>}
    </>}

    {quote && <AssemblyQuoteDialog
      quote={quote}
      busy={disabled}
      onClose={() => setQuote(null)}
      onConfirm={confirmDubbingQuote}
    />}
  </div>;
}
