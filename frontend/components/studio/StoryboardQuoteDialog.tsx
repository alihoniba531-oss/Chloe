"use client";

import { useEffect, useState } from "react";
import {
  formatStoryboardMoney, storyboardKeyframeModelLabel, storyboardQuoteKindLabel,
  storyboardQuoteLineCurrency, storyboardQuoteLineLabel, storyboardQuoteTotalText,
  type StoryboardQuote, type StoryboardQuoteKind,
} from "@/lib/studio-storyboard";
import BreakdownDialog from "./BreakdownDialog";
import { quoteRemainingSeconds } from "./QuoteDialog";

const confirmLabels: Record<StoryboardQuoteKind, string> = {
  storyboard_plan: "确认拆镜",
  storyboard_shot_regen: "确认重拆",
  storyboard_keyframes: "确认生成关键帧",
  storyboard_frame_qc: "确认看图质检",
  storyboard_videos: "确认提交视频",
};

const kindHints: Record<StoryboardQuoteKind, string> = {
  storyboard_plan: "整集拆镜费用按导演模型与可选交叉审核一并预留，报价 15 分钟内有效，确认后只在当前集还没有在途拆镜任务时自动开始。",
  storyboard_shot_regen: "只重拆这一镜并保留原镜号；确认后会清空该镜过期的关键帧与视频引用，旧素材文件仍会保留。",
  storyboard_keyframes: "关键帧按项目画幅生成，不会自动触发看图质检；看图质检需要另行报价确认。",
  storyboard_frame_qc: "按需看图质检只对已有关键帧的镜头执行，不会自动触发；结果会写入对应关键帧资产。",
  storyboard_videos: "批量提交视频任务后由调度器负责轮询与下载，下载完成会自动回写镜头视频。",
};

function normalizeKind(kind: StoryboardQuoteKind | string): StoryboardQuoteKind {
  if (kind === "storyboard_plan" || kind === "storyboard_shot_regen" || kind === "storyboard_keyframes"
    || kind === "storyboard_frame_qc" || kind === "storyboard_videos") return kind;
  return "storyboard_plan";
}

export default function StoryboardQuoteDialog({ quote, model, busy = false, onConfirm, onClose }: {
  quote: StoryboardQuote; model?: string; busy?: boolean; onConfirm: () => Promise<void>; onClose: () => void;
}) {
  const [remaining, setRemaining] = useState(() => quoteRemainingSeconds(quote.expires_at));
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let cancelled = false;
    const update = () => {
      if (cancelled) return;
      const seconds = quoteRemainingSeconds(quote.expires_at);
      setRemaining(seconds);
      if (seconds > 0) timer = setTimeout(update, 1000);
    };
    timer = setTimeout(update, 1000);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [quote.expires_at]);
  const kind = normalizeKind(quote.kind);
  const keyframes = kind === "storyboard_keyframes";
  const computedModelText = storyboardKeyframeModelLabel(quote.aspect, quote.keyframe_size);
  const modelText = keyframes
    ? (quote.aspect || quote.keyframe_size
      ? computedModelText
      : (model && model.includes("Seedream 5.5") ? model : computedModelText))
    : (model ?? "");
  const items = Array.isArray(quote.items) ? quote.items : [];
  const expired = remaining <= 0;
  const currencyHint = quote.currency === "mixed"
    ? "人民币与美元分开计价，不合并折算。"
    : "";
  const kindLabel = storyboardQuoteKindLabel(kind);
  return <BreakdownDialog
    title={`确认${kindLabel}报价`}
    confirmLabel={confirmLabels[kind]}
    busy={busy}
    disabled={expired}
    onClose={onClose}
    onConfirm={async () => {
      if (quoteRemainingSeconds(quote.expires_at) <= 0) throw new Error("报价已过期，请重新报价。");
      await onConfirm();
    }}
  >
    <p>报价类型：{kindLabel}</p>
    {modelText && <p>模型：{modelText}</p>}
    {keyframes && <p className="text-fs-13 text-[color:var(--ink2)]">关键帧按项目画幅输出 PNG，不会自动触发看图质检。</p>}
    <ul className="min-w-0 space-y-2">{items.map((line, index) => <li key={line.item_id ?? line.shot_id ?? index} className="ceramic-card flex min-w-0 flex-wrap items-center justify-between gap-2 p-3">
      <span className="min-w-0 break-words">{line.name}{typeof line.shot_no === "number" && !String(line.name || "").includes(String(line.shot_no)) ? `（第 ${line.shot_no} 镜）` : ""}</span>
      <span className="readout min-w-0 break-words" title={formatStoryboardMoney(Number(line.est) || 0, storyboardQuoteLineCurrency(line, quote))}>{storyboardQuoteLineLabel(line, quote)}</span>
    </li>)}</ul>
    <p>合计 <span className="readout">{storyboardQuoteTotalText(quote)}</span></p>
    {currencyHint && <p className="text-fs-13 text-[color:var(--ink2)]">{currencyHint}</p>}
    <p className="text-fs-13 leading-relaxed text-[color:var(--ink2)]">{kindHints[kind]}</p>
    <p role="status">{remaining > 0 ? `报价剩余有效时间 ${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}` : "报价已过期，请取消后重新报价"}</p>
  </BreakdownDialog>;
}
