"use client";

import { useEffect, useState } from "react";
import { formatAssemblyMoney, type AssemblyDubbingQuote } from "@/lib/studio-assembly";
import BreakdownDialog from "./BreakdownDialog";
import { quoteRemainingSeconds } from "./QuoteDialog";

const engineLabels: Record<string, string> = {
  doubao: "豆包语音",
  cosyvoice: "CosyVoice",
  "edge-tts": "edge-tts",
};

function engineText(engine: string | null | undefined): string {
  const raw = typeof engine === "string" ? engine.trim() : "";
  if (!raw) return "—";
  const label = engineLabels[raw];
  return label && label !== raw ? `${raw}（${label}）` : raw;
}

function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

export default function AssemblyQuoteDialog({ quote, busy = false, onConfirm, onClose }: {
  quote: AssemblyDubbingQuote;
  busy?: boolean;
  onConfirm: () => Promise<void>;
  onClose: () => void;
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

  const items = Array.isArray(quote.items) ? quote.items : [];
  const total = typeof quote.total === "number" && Number.isFinite(quote.total)
    ? quote.total
    : items.reduce((sum, item) => sum + (Number(item.est) || 0), 0);
  const expired = remaining <= 0;

  return <BreakdownDialog
    title="确认角色配音报价"
    confirmLabel="确认生成配音"
    busy={busy}
    disabled={expired}
    onClose={onClose}
    onConfirm={async () => {
      if (quoteRemainingSeconds(quote.expires_at) <= 0) throw new Error("报价已过期，请重新报价。");
      await onConfirm();
    }}
  >
    <p>配音类型：角色配音（按句计费）</p>
    <ul className="min-w-0 space-y-2">
      {items.map((line, index) => {
        const meta = record(line);
        const shotNo = meta?.shot_no ?? line.shot_no;
        const shotLabel = shotNo != null && String(shotNo).trim() !== "" ? `第 ${String(shotNo)} 镜` : "镜头";
        const lineIndex = Number.isFinite(Number(line.line_index)) ? Number(line.line_index) : index;
        const speaker = typeof line.speaker === "string" && line.speaker.trim() ? line.speaker.trim() : "未指定";
        const text = typeof line.text === "string" && line.text.trim() ? line.text.trim() : "（空台词）";
        const est = Number(line.est);
        return <li key={`${line.shot_id ?? "shot"}-${line.line_index ?? index}-${index}`} className="ceramic-card min-w-0 space-y-1 p-3">
          <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
            <span className="min-w-0 break-words text-fs-15">{shotLabel} · 第 {lineIndex + 1} 句</span>
            <span className="readout min-w-0 break-words">预估 {formatAssemblyMoney(Number.isFinite(est) ? est : 0)}</span>
          </div>
          <p className="min-w-0 break-words text-fs-13">角色：{speaker}</p>
          <p className="min-w-0 break-words text-fs-13">台词：{text}</p>
          <p className="min-w-0 break-words text-fs-13 text-[color:var(--ink2)]">引擎：{engineText(line.engine)}</p>
        </li>;
      })}
    </ul>
    <p>预估总价 <span className="readout">{formatAssemblyMoney(total)}</span></p>
    <p className="text-fs-13 leading-relaxed text-[color:var(--ink2)]">报价 15 分钟内有效，确认后只会提交一次，不会自动重试。</p>
    <p role="status" aria-live="polite">{remaining > 0 ? `报价剩余有效时间 ${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}` : "报价已过期，请取消后重新报价"}</p>
  </BreakdownDialog>;
}
