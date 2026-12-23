"use client";

import { useRef, useState } from "react";
import { ErrorNotice } from "@/components/novel/NovelStates";
import {
  studioAssetUrl, studioErrorMessage, studioModelLabel, studioStatusLabel, type StudioJobStatus,
} from "@/lib/studio";
import {
  FrameQcFieldLabels, storyboardDialogueText, storyboardFrameQcOutput, storyboardJobStatusLabel,
  storyboardLintLevelLabel, storyboardShotSizeLabel, storyboardShotStatusLabel,
  type StoryboardAvailableItem, type StoryboardDialogueLine, type StoryboardKeyframeRequest,
  type StoryboardLint, type StoryboardShot, type StoryboardShotPatch,
} from "@/lib/studio-storyboard";
import { breakdownFieldClass } from "./BreakdownDialog";
import StudioAssetImage from "./StudioAssetImage";

export interface StoryboardShotCardProps {
  shot: StoryboardShot;
  availableItems?: StoryboardAvailableItem[];
  lint?: StoryboardLint[];
  selected: boolean;
  busy?: boolean;
  onToggleSelect: (selected: boolean) => void;
  onPatch: (patch: StoryboardShotPatch) => Promise<void>;
  onSelectKeyframe: (assetId: string) => Promise<void>;
  onQuoteKeyframes: (request: StoryboardKeyframeRequest) => Promise<void>;
  onQuoteFrameQc: () => Promise<void>;
  onQuoteShotRegen: (instruction: string) => Promise<void>;
  onQuoteVideo: () => Promise<void>;
  onCancelJob: (jobId: string) => Promise<void>;
  onRecheckJob: (jobId: string) => Promise<void>;
  onLinkTask: (jobId: string, taskId: string) => Promise<void>;
  onReleaseJob: (jobId: string) => Promise<void>;
}

interface ShotEditDraft {
  beat: string;
  shot_size: string;
  angle: string;
  camera: string;
  action: string;
  first_frame_prompt: string;
  video_prompt: string;
  sound_intent: string;
  edit_duration_s: string;
  gen_duration_s: string;
  asset_ids: string[];
  dialogue: string;
}

function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

function durationText(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value) ? String(value) : "—";
}

function dialogueDraft(shot: StoryboardShot): string {
  const lines = Array.isArray(shot.dialogue_lines) ? shot.dialogue_lines : [];
  if (lines.length > 0) {
    const parts: string[] = [];
    for (const line of lines) {
      if (typeof line === "string") {
        if (line.trim()) parts.push(line.trim());
        continue;
      }
      const item = record(line);
      if (!item) continue;
      const speaker = typeof item.speaker === "string" ? item.speaker.trim() : "";
      const text = typeof item.text === "string" ? item.text.trim() : "";
      if (speaker || text) parts.push(speaker ? `${speaker}：${text}` : text);
    }
    return parts.join("\n");
  }
  return typeof shot.dialogue === "string" ? shot.dialogue : "";
}

function parseDialogueLines(value: string, previous: StoryboardShot["dialogue_lines"]): StoryboardDialogueLine[] {
  const previousLines = Array.isArray(previous) ? previous : [];
  return value.split(/\r?\n/).map(line => line.trim()).filter(Boolean).map((line, index) => {
    const prior = record(previousLines[index]);
    const match = /^([^：:]{1,40})[：:]\s*(.*)$/.exec(line);
    const speaker = match ? match[1].trim() : "";
    const text = match ? match[2].trim() : line;
    return {
      ...(prior ?? {}),
      speaker,
      speaker_item_id: typeof prior?.speaker_item_id === "string" ? prior.speaker_item_id : null,
      text,
      role: prior?.role === "narration" || prior?.role === "dialogue" ? prior.role : "dialogue",
      direction: typeof prior?.direction === "string" ? prior.direction : "",
    };
  });
}

function draftFromShot(shot: StoryboardShot): ShotEditDraft {
  return {
    beat: typeof shot.beat === "string" ? shot.beat : "",
    shot_size: typeof shot.shot_size === "string" ? shot.shot_size : "",
    angle: typeof shot.angle === "string" ? shot.angle : "",
    camera: typeof shot.camera === "string" ? shot.camera : "",
    action: typeof shot.action === "string" ? shot.action : "",
    first_frame_prompt: typeof shot.first_frame_prompt === "string" ? shot.first_frame_prompt : "",
    video_prompt: typeof shot.video_prompt === "string" ? shot.video_prompt : "",
    sound_intent: typeof shot.sound_intent === "string" ? shot.sound_intent : "",
    edit_duration_s: typeof shot.edit_duration_s === "number" ? String(shot.edit_duration_s) : "",
    gen_duration_s: typeof shot.gen_duration_s === "number" ? String(shot.gen_duration_s) : "",
    asset_ids: Array.isArray(shot.asset_ids) ? shot.asset_ids.filter((id): id is string => typeof id === "string") : [],
    dialogue: dialogueDraft(shot),
  };
}

export default function StoryboardShotCard({
  shot, availableItems = [], lint = [], selected, busy = false,
  onToggleSelect, onPatch, onSelectKeyframe, onQuoteKeyframes, onQuoteFrameQc,
  onQuoteShotRegen, onQuoteVideo, onCancelJob, onRecheckJob, onLinkTask, onReleaseJob,
}: StoryboardShotCardProps) {
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [edit, setEdit] = useState<ShotEditDraft | null>(null);
  const [instruction, setInstruction] = useState("");
  const [usePrevKeyframe, setUsePrevKeyframe] = useState(false);
  const [taskId, setTaskId] = useState("");
  const locked = useRef(false);
  const blocked = busy || working;
  const shotNo = Number.isFinite(Number(shot.shot_no)) ? Number(shot.shot_no) : 0;
  const available = Array.isArray(availableItems) ? availableItems : [];
  const assetIds = Array.isArray(shot.asset_ids) ? shot.asset_ids : [];
  const itemNames = assetIds.map(id => available.find(item => item.id === id || item.bible_id === id)?.name || id).filter(Boolean);
  const warnings = (Array.isArray(lint) ? lint : []).filter(item => item && (item.shot_no == null || Number(item.shot_no) === shotNo || shotNo === 0));
  const dialogue = storyboardDialogueText(shot);
  const allKeyframes = Array.isArray(shot.keyframes) ? shot.keyframes.filter(item => item && typeof item === "object") : [];
  const versions = allKeyframes
    .filter(item => !item.archived)
    .slice()
    .sort((left, right) => (left.version_no ?? 0) - (right.version_no ?? 0));
  const keyframeAssetId = shot.keyframe_asset_id || versions[0]?.id || "";
  const selectedKeyframe = versions.find(item => item.id === keyframeAssetId) ?? allKeyframes.find(item => item.id === keyframeAssetId) ?? null;
  const frameQc = shot.frame_qc ?? selectedKeyframe?.meta?.frame_qc ?? null;
  const frameQcOutput = storyboardFrameQcOutput(frameQc);
  const keyframeJob = shot.keyframe_job ?? null;
  const videoJob = shot.video_job ?? null;
  const qcJob = shot.qc_job ?? null;
  const regenJob = shot.regen_job ?? null;

  const run = async (action: () => Promise<void>): Promise<boolean> => {
    if (locked.current || busy) return false;
    locked.current = true;
    setWorking(true);
    setError("");
    try { await action(); return true; }
    catch (cause) { setError(studioErrorMessage(cause)); return false; }
    finally { locked.current = false; setWorking(false); }
  };

  const startEdit = () => {
    setEdit(draftFromShot(shot));
    setError("");
  };

  const saveEdit = async () => {
    if (!edit) return;
    const editText = edit.edit_duration_s.trim();
    const genText = edit.gen_duration_s.trim();
    let editValue: number | undefined;
    let genValue: number | undefined;
    if (editText === "") {
      if (typeof shot.edit_duration_s === "number") { setError("剪辑时长必须大于 0。"); return; }
    } else {
      const parsed = Number(editText);
      if (!Number.isFinite(parsed) || parsed <= 0) { setError("剪辑时长必须大于 0。"); return; }
      editValue = parsed;
    }
    if (genText === "") {
      if (typeof shot.gen_duration_s === "number") { setError("生成时长必须大于 0。"); return; }
    } else {
      const parsed = Number(genText);
      if (!Number.isFinite(parsed) || parsed <= 0) { setError("生成时长必须大于 0。"); return; }
      if (!Number.isInteger(parsed)) { setError("生成时长必须为整数秒。"); return; }
      genValue = parsed;
    }
    const effectiveEdit = editValue ?? (typeof shot.edit_duration_s === "number" ? shot.edit_duration_s : undefined);
    const effectiveGen = genValue ?? (typeof shot.gen_duration_s === "number" ? shot.gen_duration_s : undefined);
    if (typeof effectiveEdit === "number" && typeof effectiveGen === "number" && effectiveGen < effectiveEdit) {
      setError("生成时长必须不小于剪辑时长。");
      return;
    }
    const patchData: StoryboardShotPatch = {
      beat: edit.beat.trim(),
      shot_size: edit.shot_size.trim(),
      angle: edit.angle.trim(),
      camera: edit.camera.trim(),
      action: edit.action.trim(),
      first_frame_prompt: edit.first_frame_prompt.trim(),
      video_prompt: edit.video_prompt.trim(),
      sound_intent: edit.sound_intent.trim(),
      asset_ids: [...edit.asset_ids],
      dialogue_lines: parseDialogueLines(edit.dialogue, shot.dialogue_lines),
    };
    if (editValue !== undefined) patchData.edit_duration_s = editValue;
    if (genValue !== undefined) patchData.gen_duration_s = genValue;
    await run(async () => { await onPatch(patchData); setEdit(null); });
  };

  const submitRegen = async () => {
    const value = instruction.trim();
    if (!value) { setError("请填写修改指令。"); return; }
    await run(async () => { await onQuoteShotRegen(value); });
  };

  const requestKeyframeQuote = async () => {
    const request: StoryboardKeyframeRequest = { shot_id: shot.id, versions: 1 };
    if (usePrevKeyframe) request.use_prev_keyframe = true;
    await run(async () => { await onQuoteKeyframes(request); });
  };

  return <article className="ceramic-card min-w-0 space-y-4 rounded-2xl p-4 [overflow-wrap:anywhere]" aria-label={`第 ${shotNo} 镜分镜卡`}>
    <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
      <label className="flex min-h-10 min-w-0 items-start gap-2">
        <input
          type="checkbox"
          aria-label={`选择第 ${shotNo} 镜`}
          className="mt-1"
          checked={selected}
          disabled={blocked}
          onChange={event => onToggleSelect(event.target.checked)}
        />
        <span className="min-w-0 break-words text-fs-15">第 {shotNo} 镜</span>
      </label>
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <span className="tag">{storyboardShotStatusLabel(shot.status)}</span>
        <span className="readout">剪辑 {durationText(shot.edit_duration_s)} 秒 · 生成 {durationText(shot.gen_duration_s)} 秒</span>
      </div>
    </div>

    {error && <ErrorNotice message={error} />}

    <div className="min-w-0 space-y-1 text-fs-13 leading-[1.9]">
      <p className="min-w-0 break-words">景别：{storyboardShotSizeLabel(shot.shot_size)} · 角度：{shot.angle || "—"} · 机位：{shot.camera || "—"}</p>
      {!!shot.beat && <p className="min-w-0 break-words">节拍：{shot.beat}</p>}
      <p className="min-w-0 break-words">动作：{shot.action || "—"}</p>
      <p className="min-w-0 whitespace-pre-wrap break-words">台词：{dialogue || "—"}</p>
      <p className="min-w-0 break-words">关联 G1 条目：{itemNames.length > 0 ? itemNames.join("、") : "—"}</p>
      {!!(shot.basis && shot.basis.length) && <p className="min-w-0 break-words text-[color:var(--ink2)]">依据：{shot.basis.join("、")}</p>}
      {!!(shot.sensitive && shot.sensitive.length) && <p className="min-w-0 break-words text-[color:var(--ink2)]">敏感标记：{shot.sensitive.join("、")}</p>}
    </div>

    {(shot.first_frame_prompt || shot.video_prompt) && <details className="min-w-0 rounded-xl border border-[color:var(--carve)] p-3 text-fs-13">
      <summary className="min-h-10 cursor-pointer py-1">提示词</summary>
      <div className="min-w-0 space-y-2 pt-2">
        {!!shot.first_frame_prompt && <p className="min-w-0 whitespace-pre-wrap break-words">首帧提示词：{shot.first_frame_prompt}</p>}
        {!!shot.video_prompt && <p className="min-w-0 whitespace-pre-wrap break-words">视频提示词：{shot.video_prompt}</p>}
        {!!shot.sound_intent && <p className="min-w-0 whitespace-pre-wrap break-words">声音意图：{shot.sound_intent}</p>}
      </div>
    </details>}

    {warnings.length > 0 && <ul className="min-w-0 space-y-1 text-fs-13">{warnings.map((warning, index) => <li key={`${warning.rule_id ?? "lint"}-${index}`} className="flex min-w-0 flex-wrap items-center gap-2">
      <span className={`tag ${warning.level === "warn" ? "tag-rec" : ""}`}>{storyboardLintLevelLabel(warning.level)}</span>
      <span className="min-w-0 break-words">{warning.message || warning.rule_id || "检查提示"}</span>
    </li>)}</ul>}

    <div className="min-w-0 space-y-2">
      {edit === null ? <button type="button" className="btn btn-quiet min-h-10" aria-label={`编辑第 ${shotNo} 镜`} disabled={blocked} onClick={startEdit}>编辑</button>
        : <form className="min-w-0 space-y-3" onSubmit={event => { event.preventDefault(); void saveEdit(); }}>
          <div className="grid min-w-0 grid-cols-1 gap-3 @[560px]:grid-cols-2">
            <label htmlFor={`shot-${shot.id}-beat`} className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">节拍</span><input id={`shot-${shot.id}-beat`} value={edit.beat} disabled={blocked} className={breakdownFieldClass} onChange={event => setEdit({ ...edit, beat: event.target.value })} /></label>
            <label htmlFor={`shot-${shot.id}-shot-size`} className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">景别</span><input id={`shot-${shot.id}-shot-size`} value={edit.shot_size} disabled={blocked} className={breakdownFieldClass} onChange={event => setEdit({ ...edit, shot_size: event.target.value })} /></label>
            <label htmlFor={`shot-${shot.id}-angle`} className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">角度</span><input id={`shot-${shot.id}-angle`} value={edit.angle} disabled={blocked} className={breakdownFieldClass} onChange={event => setEdit({ ...edit, angle: event.target.value })} /></label>
            <label htmlFor={`shot-${shot.id}-camera`} className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">机位</span><input id={`shot-${shot.id}-camera`} value={edit.camera} disabled={blocked} className={breakdownFieldClass} onChange={event => setEdit({ ...edit, camera: event.target.value })} /></label>
            <label htmlFor={`shot-${shot.id}-edit-duration`} className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">剪辑时长（秒）</span><input id={`shot-${shot.id}-edit-duration`} type="number" step="0.1" min={0} value={edit.edit_duration_s} disabled={blocked} className={breakdownFieldClass} onChange={event => setEdit({ ...edit, edit_duration_s: event.target.value })} /></label>
            <label htmlFor={`shot-${shot.id}-gen-duration`} className="min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">生成时长（秒）</span><input id={`shot-${shot.id}-gen-duration`} type="number" step="1" min={2} value={edit.gen_duration_s} disabled={blocked} className={breakdownFieldClass} onChange={event => setEdit({ ...edit, gen_duration_s: event.target.value })} /></label>
          </div>
          <label htmlFor={`shot-${shot.id}-action`} className="block min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">动作</span><textarea id={`shot-${shot.id}-action`} rows={2} value={edit.action} disabled={blocked} className={breakdownFieldClass} onChange={event => setEdit({ ...edit, action: event.target.value })} /></label>
          <label htmlFor={`shot-${shot.id}-first-frame`} className="block min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">首帧提示词</span><textarea id={`shot-${shot.id}-first-frame`} rows={3} value={edit.first_frame_prompt} disabled={blocked} className={breakdownFieldClass} onChange={event => setEdit({ ...edit, first_frame_prompt: event.target.value })} /></label>
          <label htmlFor={`shot-${shot.id}-video-prompt`} className="block min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">视频提示词</span><textarea id={`shot-${shot.id}-video-prompt`} rows={3} value={edit.video_prompt} maxLength={2000} disabled={blocked} className={breakdownFieldClass} onChange={event => setEdit({ ...edit, video_prompt: event.target.value })} /></label>
          <label htmlFor={`shot-${shot.id}-sound-intent`} className="block min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">声音意图</span><input id={`shot-${shot.id}-sound-intent`} value={edit.sound_intent} disabled={blocked} className={breakdownFieldClass} onChange={event => setEdit({ ...edit, sound_intent: event.target.value })} /></label>
          <label htmlFor={`shot-${shot.id}-dialogue`} className="block min-w-0 text-fs-13"><span className="mb-1 block text-[color:var(--ink2)]">台词（每行一条，可用「角色：台词」）</span><textarea id={`shot-${shot.id}-dialogue`} rows={2} value={edit.dialogue} disabled={blocked} className={breakdownFieldClass} onChange={event => setEdit({ ...edit, dialogue: event.target.value })} /></label>
          <fieldset className="min-w-0">
            <legend className="mb-1 text-fs-13 text-[color:var(--ink2)]">关联 G1 条目</legend>
            {available.length > 0
              ? <div className="flex min-w-0 flex-wrap gap-x-4 gap-y-2">{available.map(item => <label key={item.id} className="inline-flex min-h-10 items-center gap-2 text-fs-13">
                <input type="checkbox" checked={edit.asset_ids.includes(item.id)} disabled={blocked} onChange={event => setEdit({
                  ...edit,
                  asset_ids: event.target.checked ? [...edit.asset_ids.filter(id => id !== item.id), item.id] : edit.asset_ids.filter(id => id !== item.id),
                })} />
                {item.name || item.id}
              </label>)}</div>
              : <p className="text-fs-13 text-[color:var(--ink2)]">本集没有可选已定妆条目。</p>}
          </fieldset>
          <div className="flex min-w-0 flex-wrap gap-2">
            <button type="button" className="btn btn-primary min-h-10" disabled={blocked} onClick={() => void saveEdit()}>{working ? "保存中…" : "保存修改"}</button>
            <button type="button" className="btn btn-quiet min-h-10" disabled={blocked} onClick={() => { setEdit(null); setError(""); }}>取消</button>
          </div>
        </form>}
    </div>

    <section className="min-w-0 space-y-2 rounded-xl border border-[color:var(--carve)] p-3" aria-label={`第 ${shotNo} 镜关键帧`}>
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <h3 className="text-fs-15">关键帧</h3>
        {keyframeAssetId && <span className="tag">已选定</span>}
        {keyframeJob && <span className="tag">{`关键帧任务：${storyboardJobStatusLabel(keyframeJob.status)}`}</span>}
      </div>
      {keyframeAssetId
        ? <div className="min-w-0 overflow-hidden rounded-[10px]">
          <StudioAssetImage assetId={keyframeAssetId} alt={`第 ${shotNo} 镜关键帧`} loading="lazy" decoding="async" />
        </div>
        : <p className="text-fs-13 text-[color:var(--ink2)]">还没有关键帧。</p>}
      {keyframeJob && keyframeJob.error_message && <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">{keyframeJob.error_message}</p>}
      {keyframeJob && keyframeJob.status === "uncertain" && <div className="min-w-0 space-y-2">
        <p role="status" className="tag tag-rec block whitespace-normal break-words leading-[1.9]">关键帧任务结果不确定，可能已扣费，请先到供应商控制台核对。</p>
        <button type="button" className="btn btn-danger min-h-10 max-w-full whitespace-normal" disabled={blocked} onClick={() => void run(async () => { await onReleaseJob(keyframeJob.id); })}>确认未扣费释放</button>
      </div>}
      {versions.length > 0 && <div className="flex min-w-0 flex-wrap gap-2">
        {versions.map((keyframe, index) => {
          const label = `第 ${typeof keyframe.version_no === "number" ? keyframe.version_no : index + 1} 版`;
          const active = keyframe.id === keyframeAssetId;
          return <button
            key={keyframe.id ?? label}
            type="button"
            className={`btn min-h-10 ${active ? "btn-primary" : "btn-quiet"}`}
            aria-pressed={active}
            disabled={blocked}
            onClick={() => void run(async () => { await onSelectKeyframe(keyframe.id); })}
          >{label}</button>;
        })}
      </div>}
      <div className="flex min-w-0 flex-wrap items-center gap-3">
        {keyframeJob && keyframeJob.status === "queued" && <button type="button" className="btn btn-quiet min-h-10" disabled={blocked} onClick={() => void run(async () => { await onCancelJob(keyframeJob.id); })}>取消</button>}
        <button type="button" className="btn btn-quiet min-h-10" disabled={blocked} onClick={() => void requestKeyframeQuote()}>生成关键帧</button>
        <label htmlFor={`shot-${shot.id}-prev`} className="inline-flex min-h-10 items-center gap-2 text-fs-13">
          <input id={`shot-${shot.id}-prev`} type="checkbox" checked={usePrevKeyframe} disabled={blocked} onChange={event => setUsePrevKeyframe(event.target.checked)} />
          参考上一镜
        </label>
        <button type="button" className="btn btn-quiet min-h-10" disabled={blocked || !keyframeAssetId} onClick={() => void run(async () => { await onQuoteFrameQc(); })}>看图质检</button>
      </div>
      {!keyframeAssetId && <p className="text-fs-13 text-[color:var(--ink2)]">先生成关键帧后才能看图质检。</p>}
      {qcJob && <p className="text-fs-13 text-[color:var(--ink2)]">质检任务：{storyboardJobStatusLabel(qcJob.status)}{qcJob.error_message ? ` · ${qcJob.error_message}` : ""}</p>}
      {qcJob && qcJob.status === "uncertain" && <div className="min-w-0 space-y-2">
        <p role="status" className="tag tag-rec block whitespace-normal break-words leading-[1.9]">看图质检任务结果不确定，可能已扣费，请先核对账单。</p>
        <button type="button" className="btn btn-danger min-h-10 max-w-full whitespace-normal" disabled={blocked} onClick={() => void run(async () => { await onReleaseJob(qcJob.id); })}>确认未扣费释放</button>
      </div>}
      {frameQc && <div className="min-w-0 space-y-2" aria-label="看图质检结果">
        <p className="text-fs-13">看图质检结果{frameQc.model ? `（${frameQc.model}）` : ""}</p>
        <ul className="min-w-0 space-y-1 text-fs-13">{FrameQcFieldLabels.map(({ key, label }) => {
          const entry = frameQcOutput?.[key] ?? null;
          const passed = entry && typeof entry.passed === "boolean" ? entry.passed : null;
          const notes = entry && typeof entry.notes === "string" ? entry.notes.trim() : "";
          return <li key={key} className="flex min-w-0 flex-wrap items-baseline gap-2">
            <span className={`tag ${passed === false ? "tag-rec" : ""}`}>{label} · {passed === true ? "通过" : passed === false ? "未通过" : "待检查"}</span>
            {notes && <span className="min-w-0 break-words text-[color:var(--ink2)]">{notes}</span>}
          </li>;
        })}</ul>
        {Array.isArray(frameQc.warnings) && frameQc.warnings.length > 0 && <ul className="min-w-0 space-y-1 text-fs-13 text-[color:var(--ink2)]">
          {frameQc.warnings.map((warning, index) => <li key={index} className="min-w-0 break-words">{warning}</li>)}
        </ul>}
      </div>}
      {!frameQc && !qcJob && <p className="text-fs-13 text-[color:var(--ink2)]">尚未看图质检，只有你点击「看图质检」并确认报价后才会执行。</p>}
    </section>

    <section className="min-w-0 space-y-2 rounded-xl border border-[color:var(--carve)] p-3" aria-label={`第 ${shotNo} 镜视频`}>
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <h3 className="text-fs-15">视频</h3>
        {videoJob && <span className={`tag ${videoJob.status === "uncertain" ? "tag-rec" : ""}`}>{`视频任务：${studioStatusLabel(videoJob.status as StudioJobStatus)}`}</span>}
        {videoJob && (videoJob.model || videoJob.provider) && <span className="readout break-words">{studioModelLabel(String(videoJob.model || videoJob.provider))}</span>}
      </div>
      {shot.video_asset_id
        ? <video controls preload="metadata" src={studioAssetUrl(shot.video_asset_id)} className="block max-h-[420px] w-full min-w-0 rounded-[10px]" aria-label={`第 ${shotNo} 镜视频预览`} />
        : <p className="text-fs-13 text-[color:var(--ink2)]">还没有视频。</p>}
      {videoJob && videoJob.error_message && <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">{videoJob.error_message}</p>}
      {videoJob && videoJob.status === "uncertain" && <div className="min-w-0 space-y-2">
        <p role="status" className="tag tag-rec block whitespace-normal break-words leading-[1.9]">可能已扣费，请勿直接重试，请先到供应商控制台核对。</p>
        <form className="flex min-w-0 flex-wrap items-end gap-2" onSubmit={event => {
          event.preventDefault();
          const value = taskId.trim();
          if (!value) return;
          void run(async () => { await onLinkTask(videoJob.id, value); setTaskId(""); });
        }}>
          <label htmlFor={`shot-${shot.id}-task-id`} className="min-w-0 flex-1 text-fs-13">
            <span className="mb-1 block text-[color:var(--ink2)]">任务号</span>
            <input id={`shot-${shot.id}-task-id`} value={taskId} maxLength={512} disabled={blocked} placeholder="输入供应商任务号" className={breakdownFieldClass} onChange={event => setTaskId(event.target.value)} />
          </label>
          <button type="button" className="btn btn-quiet min-h-10" disabled={blocked || !taskId.trim()} onClick={() => { const value = taskId.trim(); if (!value) return; void run(async () => { await onLinkTask(videoJob.id, value); setTaskId(""); }); }}>关联任务号</button>
        </form>
        <button type="button" className="btn btn-danger min-h-10 max-w-full whitespace-normal" disabled={blocked} onClick={() => void run(async () => { await onReleaseJob(videoJob.id); })}>确认未扣费释放</button>
      </div>}
      <div className="flex min-w-0 flex-wrap gap-2">
        {videoJob && videoJob.status === "queued" && <button type="button" className="btn btn-quiet min-h-10" disabled={blocked} onClick={() => void run(async () => { await onCancelJob(videoJob.id); })}>取消</button>}
        {videoJob && (videoJob.status === "submitted" || videoJob.status === "running") && <button type="button" className="btn btn-quiet min-h-10" disabled={blocked} onClick={() => void run(async () => { await onRecheckJob(videoJob.id); })}>重新查询</button>}
        <button type="button" className="btn btn-quiet min-h-10" disabled={blocked || !keyframeAssetId} onClick={() => void run(async () => { await onQuoteVideo(); })}>生成视频</button>
      </div>
      {!keyframeAssetId && <p className="text-fs-13 text-[color:var(--ink2)]">先生成关键帧后才能提交视频。</p>}
    </section>

    <section className="min-w-0 space-y-2 rounded-xl border border-[color:var(--carve)] p-3" aria-label={`第 ${shotNo} 镜单镜重拆`}>
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <h3 className="text-fs-15">单镜重拆</h3>
        {regenJob && <span className={`tag ${regenJob.status === "uncertain" ? "tag-rec" : ""}`}>{`重拆任务：${storyboardJobStatusLabel(regenJob.status)}`}</span>}
      </div>
      {regenJob && regenJob.error_message && <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">{regenJob.error_message}</p>}
      {regenJob && regenJob.status === "uncertain" && <div className="min-w-0 space-y-2">
        <p role="status" className="tag tag-rec block whitespace-normal break-words leading-[1.9]">单镜重拆任务结果不确定，未自动重试，请先核对账单。</p>
        <button type="button" className="btn btn-danger min-h-10 max-w-full whitespace-normal" disabled={blocked} onClick={() => void run(async () => { await onReleaseJob(regenJob.id); })}>确认未扣费释放</button>
      </div>}
      <label htmlFor={`shot-${shot.id}-regen`} className="block min-w-0 text-fs-13">
        <span className="mb-1 block text-[color:var(--ink2)]">修改指令</span>
        <textarea
          id={`shot-${shot.id}-regen`}
          rows={2}
          maxLength={1000}
          value={instruction}
          disabled={blocked}
          placeholder="输入修改指令，例如：改成固定机位，动作更克制"
          className={breakdownFieldClass}
          onChange={event => setInstruction(event.target.value)}
        />
      </label>
      <button type="button" className="btn btn-quiet min-h-10" disabled={blocked} onClick={() => void submitRegen()}>单镜重拆</button>
    </section>
  </article>;
}
