"use client";

import { cn } from "@/lib/utils";
import { Volume2, Globe, LoaderCircle, RotateCcw, ArrowUpRight } from "lucide-react";
import { memo, useState, useEffect, useRef, useMemo } from "react";
import GeneratedImage from "@/components/GeneratedImage";
import SongProjectCard from "@/components/SongProjectCard";
import NovelDraftCard from "@/components/NovelDraftCard";
import NovelFeedbackCard from "@/components/NovelFeedbackCard";
import DiscussTaskCard from "@/components/DiscussTaskCard";
import DiscussNoteCard from "@/components/DiscussNoteCard";
import ExternalActionCard from "@/components/ExternalActionCard";
import { generatedImagePath, referenceImagePath, storedReferenceImagePaths, isLocalReferenceDataUrl, type ReferenceImageInput } from "@/lib/generatedImages";
import { API_BASE as API } from "@/lib/config";
import { openExternal, toSafeExternalUrl } from "@/lib/open";
import MessageText from "@/components/MessageText";
import { formatBeijingTime } from "@/lib/beijingTime";
import { stripMessageMarkdown } from "@/lib/messageMarkdown";
import { computeTypewriterStep } from "@/lib/streamFluency";

// 打字机：基于浮点 carry 与自适应速率平滑显示流式文本；历史静止气泡绝不运行 rAF。
function useTypewriter(target: string, enabled: boolean, isStreaming: boolean, cps = 45) {
  const [shown, setShown] = useState(target);
  const shownRef = useRef(target);
  const targetRef = useRef(target);
  const isStreamingRef = useRef(isStreaming);
  const cpsRef = useRef(cps);
  const carryRef = useRef(0);
  const rafRef = useRef<number | null>(null);
  const lastTimeRef = useRef<number | null>(null);

  useEffect(() => {
    targetRef.current = target;
    isStreamingRef.current = isStreaming;
    cpsRef.current = cps;

    const stopRaf = () => {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
      lastTimeRef.current = null;
    };

    // 非打字机模式、或已结束流式（!isStreaming）：立刻停表清零 carry，零拖尾直达全文
    if (!enabled || !isStreaming) {
      stopRaf();
      carryRef.current = 0;
      return;
    }

    // 流式中但已追平：停表等待下一块增量到来
    if (shownRef.current === target) {
      stopRaf();
      carryRef.current = 0;
      return;
    }

    // 已有 rAF 在跑则复用，保持平滑帧间隔
    if (rafRef.current !== null) return;

    const tick = (now: number) => {
      rafRef.current = null;
      const dt = lastTimeRef.current === null ? 16 : Math.min(Math.max(0, now - lastTimeRef.current), 250);
      lastTimeRef.current = now;

      const cur = shownRef.current;
      const tgt = targetRef.current;
      const streaming = isStreamingRef.current;

      if (cur === tgt) {
        carryRef.current = 0;
        lastTimeRef.current = null;
        return;
      }

      // 前缀失配（如 replace_text / 卡片替换）直接同步并清零 carry
      if (!tgt.startsWith(cur)) {
        const clamped = computeTypewriterStep(cur.length, tgt.length, dt, {
          baseCps: cpsRef.current,
          streamDone: true,
          carry: carryRef.current,
        });
        carryRef.current = clamped.carry;
        const synced = tgt.slice(0, clamped.nextLen);
        shownRef.current = synced;
        setShown(synced);
        lastTimeRef.current = null;
        return;
      }

      const { nextLen, carry } = computeTypewriterStep(cur.length, tgt.length, dt, {
        baseCps: cpsRef.current,
        streamDone: !streaming,
        carry: carryRef.current,
      });
      carryRef.current = carry;
      const nextText = tgt.slice(0, nextLen);
      if (nextText !== cur) {
        shownRef.current = nextText;
        setShown(nextText);
      }

      if (nextLen < tgt.length && isStreamingRef.current) {
        rafRef.current = requestAnimationFrame(tick);
      } else {
        carryRef.current = 0;
        lastTimeRef.current = null;
      }
    };

    lastTimeRef.current = performance.now();
    rafRef.current = requestAnimationFrame(tick);
  }, [enabled, target, isStreaming, cps]);

  useEffect(() => {
    return () => {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
      lastTimeRef.current = null;
    };
  }, []);

  if (!enabled || !isStreaming) return target;
  return target.startsWith(shown) ? shown : target;
}

export interface WeatherForecastDay {
  date: string;
  day: string;
  dayWeather: string;
  nightWeather: string;
  high: string;
  low: string;
  dayWind: string;
  nightWind: string;
}

export interface WeatherData {
  location: string;
  forecast: WeatherForecastDay[];
}

function weatherDayLabel(forecast: WeatherForecastDay, now = new Date()) {
  const beijingTime = now.getTime() + 8 * 60 * 60 * 1000;
  const today = new Date(beijingTime).toISOString().slice(0, 10);
  const tomorrow = new Date(beijingTime + 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
  return forecast.date === today ? "今天" : forecast.date === tomorrow ? "明天" : forecast.day;
}

function weatherCondition(forecast: WeatherForecastDay) {
  return forecast.dayWeather === forecast.nightWeather
    ? forecast.dayWeather
    : [forecast.dayWeather, forecast.nightWeather].filter(Boolean).join("转");
}

function weatherTemperature(forecast: WeatherForecastDay) {
  return forecast.low.trim() && forecast.high.trim()
    && Number.isFinite(Number(forecast.low)) && Number.isFinite(Number(forecast.high))
    ? `${forecast.low}°~${forecast.high}°` : "";
}

export interface CardData {
  source: string;
  points: string[];
  url?: string;
  error?: boolean | string;
  subtype?: string;  // "weather" = 天气卡片专用渲染
  project_id?: string;  // "song_project" = 写歌项目卡片
  draft_id?: string;  // "novel_draft" = 书斋草稿卡片
  feedback_id?: string;  // "novel_feedback" = 修改意见卡
  task_id?: string;  // "discuss_task" = 讨论群任务卡
  note_id?: string;  // "discuss_note" = 讨论群意见卡
  card_id?: string;  // "external_action" = 外部操作确认卡
  title?: string;
  namespaced_name?: string;
  risk_level?: string;
  risk_label?: string;
  fields?: { key: string; value: string }[];
  omitted_fields_count?: number;
  warnings?: string[];
  status?: string;
  result_text?: string;
  expires_at?: string;
  weather?: WeatherData;
  items?: { title: string; url?: string }[];
  sources?: { title: string; url: string; site_name?: string; index?: number }[];
}

interface ChatCardProps {
  card: CardData;
  onCompose?: (text: string) => void;
  onOpenNovel?: (path: string) => void;
  onOpenDiscuss?: (path: string) => void;
  songCardCompact?: (projectId: string) => boolean;
}

export function ChatCard(props: ChatCardProps) {
  const { card, onCompose, onOpenNovel, onOpenDiscuss, songCardCompact } = props;
  if (card.subtype === "novel_draft") {
    if (!card.draft_id) return null;
    return <NovelDraftCard draftId={card.draft_id} onOpenNovel={onOpenNovel} />;
  }
  if (card.subtype === "novel_feedback") {
    if (!card.feedback_id) return null;
    return <NovelFeedbackCard feedbackId={card.feedback_id} onOpenNovel={onOpenNovel} />;
  }
  if (card.subtype === "discuss_task") {
    if (!card.task_id) return null;
    return <DiscussTaskCard taskId={card.task_id} onOpenDiscuss={onOpenDiscuss} />;
  }
  if (card.subtype === "discuss_note") {
    if (!card.note_id) return null;
    return <DiscussNoteCard noteId={card.note_id} onOpenDiscuss={onOpenDiscuss} />;
  }
  if (card.subtype === "external_action") {
    return <ExternalActionCard key={card.card_id || "pending"} card={card} />;
  }
  if (card.subtype === "song_project") {
    const projectId = card.project_id;
    if (!projectId) return null;
    if (songCardCompact?.(projectId)) {
      const firstPoint = typeof card.points?.[0] === "string" ? card.points[0] : "";
      const title = firstPoint.match(/《([^》]+)》/)?.[1]?.trim();
      return (
        <p className="ceramic-card w-full max-w-[600px] break-words px-4 py-3 text-fs-12 text-[color:var(--ink2)] text-pretty">
        {title ? `写歌《${title}》已更新，见下方最新卡片` : "写歌已更新，见下方最新卡片"}
        </p>
      );
    }
    return <SongProjectCard projectId={projectId} onCompose={onCompose} />;
  }
  if (card.subtype === "studio_project") {
    if (card.error) return <p role="alert" className="ceramic-card max-w-full break-words p-4 text-fs-13 text-[color:var(--seal)]">{typeof card.error === "string" ? card.error : card.points.join("\n") || "工作室项目建立失败。"}</p>;
    const safeUrl = typeof card.url === "string" && card.url.startsWith("/studio/") && card.url.length > 8 && !/[^A-Za-z0-9/_-]/.test(card.url) ? card.url : null;
    return <div className="ceramic-card w-[340px] max-w-full overflow-hidden">
      <div className="flex items-center gap-2 border-b px-4 py-3 text-fs-15" style={{ borderColor: "var(--carve)" }}>
        <span className="card-glaze-dot" aria-hidden="true" />
        <span>{card.source || "短片工作室"}</span>
      </div>
      <ul className="space-y-2 px-4 py-3 text-fs-15">
        {card.points.map((point, index) => (
          <li key={index} className="break-words text-pretty">{point}</li>
        ))}
      </ul>
      {safeUrl && <div className="px-4 pb-4"><a href={safeUrl} className="btn btn-primary min-h-10">打开工作室</a></div>}
    </div>;
  }
  return <>
    {/* 天气卡片（weather subtype） */}
    {card.subtype === "weather" && card.weather && card.weather.forecast.length > 0 && (() => {
      const w = card.weather;
      const first = w.forecast[0];
      const temperature = weatherTemperature(first);
      return (
        <div className="ceramic-card w-[320px] max-w-full overflow-hidden">
          <div className="flex items-center justify-between border-b px-3.5 py-2 text-fs-12" style={{ borderColor: "var(--carve)" }}>
            <span className="flex items-center gap-2">
              <span className="card-glaze-dot" aria-hidden="true" />
              <span>天气</span>
            </span>
            <span className="tag">{w.location}</span>
          </div>
          <div className="flex items-center gap-3.5 px-3.5 py-3">
            {temperature && (
              <span
                className="temp-range readout"
                style={{ fontSize: "var(--fs-30)", color: "var(--ink)" }}
                aria-label={`${first.low} 至 ${first.high} 摄氏度`}
              >
                <span className="sr-only">{temperature}</span>
                <span aria-hidden="true" className="inline-flex items-center">
                  <span>{first.low}<span className="temp-deg">°</span></span>
                  <span className="temp-dash" />
                  <span>{first.high}<span className="temp-deg">°</span></span>
                </span>
              </span>
            )}
            <div>
              <div className="text-fs-12 text-[color:var(--ink2)]">{weatherDayLabel(first)}</div>
              <div>{weatherCondition(first)}</div>
              {first.dayWind && <div className="text-fs-12 text-[color:var(--ink2)]">{first.dayWind}</div>}
            </div>
          </div>
          {w.forecast.length > 1 && <div className="grid grid-cols-3 border-t" style={{ borderColor: "var(--carve)" }}>
            {w.forecast.slice(1, 4).map((f, i) => {
              const temp = weatherTemperature(f);
              return (
                <div key={i} className="flex flex-col gap-0.5 px-3.5 py-2 text-fs-12 text-[color:var(--ink2)]" style={{ borderLeft: i > 0 ? "1px solid var(--carve)" : undefined }}>
                  <span>{weatherDayLabel(f)}</span>
                  <span>{weatherCondition(f)}</span>
                  {temp && (
                    <span
                      className="temp-range readout"
                      style={{ color: "var(--ink)" }}
                      aria-label={`${f.low} 至 ${f.high} 摄氏度`}
                    >
                      <span className="sr-only">{temp}</span>
                      <span aria-hidden="true" className="inline-flex items-center">
                        <span>{f.low}<span className="temp-deg">°</span></span>
                        <span className="temp-dash temp-dash-sm" />
                        <span>{f.high}<span className="temp-deg">°</span></span>
                      </span>
                    </span>
                  )}
                </div>
              );
            })}
          </div>}
        </div>
      );
    })()}

    {/* 网页卡片（fetch_card / web_search 通用） */}
    {card.subtype !== "weather" && ((card.points && card.points.length > 0) || card.subtype === "web_sources") && (() => {
      const cardData = card;
      const safeSources = (cardData.sources ?? []).flatMap((source) => {
        const url = toSafeExternalUrl(source.url);
        if (!url) return [];
        const hostname = new URL(url).hostname;
        const title = typeof source.title === "string" ? source.title.trim() : "";
        const siteName = (typeof source.site_name === "string" ? source.site_name.trim() : "") || hostname;
        const label = title || siteName;
        return [{ url, label, siteName }];
      }).slice(0, 5);
      return (
        <div
          className={cn(
            "ceramic-card w-[340px] max-w-full",
            "overflow-hidden"
          )}
        >
          <div className="flex items-center gap-1.5 border-b px-4 pb-2 pt-3" style={{ borderColor: "var(--carve)" }}>
            <span className="card-glaze-dot" aria-hidden="true" />
            <Globe size={12} style={{ color: "var(--ink)" }} />
            <span className="text-fs-11 text-[color:var(--ink2)]">
              {cardData.subtype === "web_sources" ? "联网搜索" : cardData.source || "网页"}
            </span>
            {cardData.subtype !== "web_sources" && safeSources.length === 0 && cardData.url && (
              <span className="text-fs-11 text-[color:var(--ink2)] truncate flex-1 ml-1">
                {cardData.url.replace(/^https?:\/\//, "").slice(0, 40)}
              </span>
            )}
          </div>
          {cardData.subtype !== "web_sources" && <ul className="px-4 py-3 space-y-1.5">
            {cardData.points.map((point, i) => (
              <li key={i} className="flex gap-2 text-fs-15 leading-relaxed text-[color:var(--ink)] text-pretty">
                <span className="mt-1 shrink-0" style={{ color: "var(--ink)" }}>•</span>
                <span className="max-md:min-w-0 max-md:break-words">{point}</span>
              </li>
            ))}
          </ul>}
          {safeSources.length > 0 && (
            <div className="border-t px-4 py-3" style={{ borderColor: "var(--carve)" }}>
              {cardData.subtype !== "web_sources" && <div className="mb-1.5 text-fs-11 text-[color:var(--ink2)]">来源</div>}
              <div className="space-y-1">
                {safeSources.map(({ url, label, siteName }, i) => (
                  <button key={`${i}:${url}`} type="button"
                    onClick={() => void openExternal(url)}
                    aria-label={`打开来源：${label}`}
                    className={cn(
                      "flex w-full items-start gap-1.5 py-1 text-left text-fs-12 text-[color:var(--ink2)]",
                      "transition-colors hover:text-[color:var(--ink)] hover:underline max-md:min-h-10",
                    )}>
                    <ArrowUpRight size={12} className="mt-0.5 shrink-0" aria-hidden="true" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate">{label}</span>
                      {siteName !== label && <span className="block truncate text-fs-11 text-[color:var(--ink2)]">{siteName}</span>}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      );
    })()}
  </>;
}

export type ImageAspectRatio = "1:1" | "16:9" | "9:16";
export type ImageModelId = "qwen-image-3.0" | "seedream-5.0-flash";

export interface ImageGenerationRetry {
  prompt: string;
  aspectRatio?: ImageAspectRatio;
  imageModel?: ImageModelId;
  referenceImages?: ReferenceImageInput[];
  conversationId: string;
  owner: string;
}

export interface Message {
  id: string;
  dbId?: number;
  role: "user" | "assistant";
  content: string;
  timestamp: Date;
  isTyping?: boolean;
  isDivider?: boolean;
  imageUrl?: string;
  referenceImageUrls?: string[];
  localReferenceImageUrls?: string[];
  generatedImage?: { width: number; height: number; model: string };
  generationStatus?: string;
  replyModelLabel?: string; // 仅记录本次 SSE 标注，不写入历史或浏览器存储。
  imageGenerationRetry?: ImageGenerationRetry;
  cards?: CardData[];  // 智能体工具按交付顺序追加，不替换文字或旧卡片。
  cardData?: CardData;  // 网页卡片(fetch_card 意图)——非空时整条消息渲染为卡片
  pendingTtsText?: string;  // 搜索类回复待询问播报的文本；非空时气泡下方出现 [帮我读]/[不用] 按钮
}

interface ChatBubbleProps {
  message: Message;
  agentName?: string;
  onDelete?: (id: string, dbId?: number) => void;
  onSpeak?: (id: string, text: string) => void;
  onStopSpeak?: () => void;
  speaking?: boolean;
  speakDisabled?: boolean;
  onConfirmTts?: (id: string, text: string) => void;
  onDeclineTts?: (id: string) => void;
  onRetryImage?: (request: ImageGenerationRetry) => void;
  imageRetryDisabled?: boolean;
  onEditImage?: (imageUrl: string) => void;
  selectedReferenceImagePaths?: string[];
  onCompose?: (text: string) => void;
  onOpenNovel?: (path: string) => void;
  onOpenDiscuss?: (path: string) => void;
  songCardCompact?: (projectId: string) => boolean;
}

function collectExternalActionCardKeys(message: Message): string[] {
  const keys: string[] = [];
  for (const card of [message.cardData, ...(message.cards ?? [])]) {
    if (card?.subtype === "external_action") {
      keys.push(`${card.card_id ?? ""}:${card.status ?? ""}:${card.result_text ?? ""}`);
    }
  }
  return keys;
}

function collectSongProjectIds(message: Message): string[] {
  const ids = new Set<string>();
  for (const card of [message.cardData, ...(message.cards ?? [])]) {
    if (card?.subtype === "song_project" && card.project_id) {
      ids.add(card.project_id);
    }
  }
  return [...ids];
}

function hasCardSubtype(message: Message, subtypes: readonly string[]): boolean {
  return [message.cardData, ...(message.cards ?? [])].some(
    card => typeof card?.subtype === "string" && subtypes.includes(card.subtype),
  );
}

function areChatBubblePropsEqual(prev: ChatBubbleProps, next: ChatBubbleProps): boolean {
  if (!Object.is(prev.message, next.message)) return false;
  const msg = next.message;
  if (msg.isDivider) return true;
  const isAssistant = msg.role !== "user";
  if (!msg.isTyping && !Object.is(prev.onDelete, next.onDelete)) return false;
  if (
    isAssistant
    && (
      !Object.is(prev.agentName, next.agentName)
      || !Object.is(prev.speaking, next.speaking)
      || !Object.is(prev.speakDisabled, next.speakDisabled)
      || !Object.is(prev.onSpeak, next.onSpeak)
      || !Object.is(prev.onStopSpeak, next.onStopSpeak)
    )
  ) {
    return false;
  }
  if (
    isAssistant
    && msg.pendingTtsText
    && (!Object.is(prev.onConfirmTts, next.onConfirmTts) || !Object.is(prev.onDeclineTts, next.onDeclineTts))
  ) {
    return false;
  }
  const hasImageActions = (isAssistant && Boolean(msg.imageUrl)) || Boolean(msg.imageGenerationRetry);
  if (
    hasImageActions
    && (
      !Object.is(prev.imageRetryDisabled, next.imageRetryDisabled)
      || !Object.is(prev.onRetryImage, next.onRetryImage)
      || !Object.is(prev.onEditImage, next.onEditImage)
      || !Object.is(prev.selectedReferenceImagePaths, next.selectedReferenceImagePaths)
    )
  ) {
    return false;
  }
  if (
    (msg.cardData || (msg.cards && msg.cards.length > 0))
    && !Object.is(prev.onCompose, next.onCompose)
  ) {
    return false;
  }
  if (
    (hasCardSubtype(prev.message, ["novel_draft", "novel_feedback"])
      || hasCardSubtype(next.message, ["novel_draft", "novel_feedback"]))
    && !Object.is(prev.onOpenNovel, next.onOpenNovel)
  ) {
    return false;
  }
  if (
    (hasCardSubtype(prev.message, ["discuss_task", "discuss_note"])
      || hasCardSubtype(next.message, ["discuss_task", "discuss_note"]))
    && !Object.is(prev.onOpenDiscuss, next.onOpenDiscuss)
  ) {
    return false;
  }
  const prevExtKeys = collectExternalActionCardKeys(prev.message);
  const nextExtKeys = collectExternalActionCardKeys(next.message);
  if (prevExtKeys.length !== nextExtKeys.length || prevExtKeys.some((key, index) => key !== nextExtKeys[index])) {
    return false;
  }
  const prevIds = collectSongProjectIds(prev.message);
  const nextIds = collectSongProjectIds(next.message);
  if (prevIds.length !== nextIds.length || prevIds.some((id, index) => id !== nextIds[index])) {
    return false;
  }
  if (prevIds.length === 0) return true;
  return prevIds.every((id) => Boolean(prev.songCardCompact?.(id)) === Boolean(next.songCardCompact?.(id)));
}

function ChatBubble({ message, agentName = "Chloe", onDelete, onSpeak, onStopSpeak, speaking = false, speakDisabled = false, onConfirmTts, onDeclineTts, onRetryImage, imageRetryDisabled, onEditImage, selectedReferenceImagePaths = [], onOpenDiscuss, onCompose, onOpenNovel, songCardCompact }: ChatBubbleProps) {
  const isUser = message.role === "user";
  const referenceUrls = useMemo(() => {
    if (!isUser) return [];
    if (message.referenceImageUrls?.length) return message.referenceImageUrls.flatMap(url => {
      const path = referenceImagePath(url);
      if (path) return [`${API}${path}`];
      return message.localReferenceImageUrls?.includes(url) && isLocalReferenceDataUrl(url) ? [url] : [];
    }).slice(0, 3);
    return storedReferenceImagePaths(undefined, message.imageUrl).map(path => `${API}${path}`);
  }, [isUser, message.referenceImageUrls, message.localReferenceImageUrls, message.imageUrl]);
  const imagePath = generatedImagePath(message.imageUrl);
  const selectedReferenceIndex = imagePath ? selectedReferenceImagePaths.indexOf(imagePath) + 1 : 0;
  const referenceLimitReached = selectedReferenceImagePaths.length >= 3;
  const editDisabled = imageRetryDisabled || selectedReferenceIndex > 0 || referenceLimitReached;
  const editLabel = selectedReferenceIndex ? `已选为图${selectedReferenceIndex}` : selectedReferenceImagePaths.length ? "加入参考" : "以此图修改";
  const editDisabledReason = selectedReferenceIndex ? `已选为图${selectedReferenceIndex}，可在输入区移除或调整顺序`
    : referenceLimitReached ? "最多选择3张参考图，请先在输入区移除一张" : undefined;
  const [copyStatus, setCopyStatus] = useState<"idle" | "copied" | "failed">("idle");
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const copyMountedRef = useRef(true);

  // AI 消息走打字机，用户消息和分隔线直出
  const shownContent = useTypewriter(message.content, !message.isDivider && !isUser, Boolean(message.isTyping));
  const stillTyping = !isUser && shownContent !== message.content;
  const timeStr = useMemo(
    () => formatBeijingTime(message.timestamp),
    [message.timestamp],
  );

  useEffect(() => {
    copyMountedRef.current = true;
    return () => {
      copyMountedRef.current = false;
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
    };
  }, []);

  const hasTextContent = message.content.trim().length > 0 && message.content !== "[发了一张图片]";
  const copyButtonLabel = copyStatus === "copied" ? "已复制" : copyStatus === "failed" ? "复制失败" : "复制";

  const handleCopy = async () => {
    if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
    let nextStatus: "copied" | "failed" = "failed";
    try {
      if (!navigator.clipboard) throw new Error("clipboard unavailable");
      await navigator.clipboard.writeText(isUser ? message.content : stripMessageMarkdown(message.content));
      nextStatus = "copied";
    } catch {
      nextStatus = "failed";
    }
    if (!copyMountedRef.current) return;
    setCopyStatus(nextStatus);
    copyTimerRef.current = setTimeout(() => setCopyStatus("idle"), 1500);
  };

  // 分隔线渲染
  if (message.isDivider) {
    return (
      <div className="flex items-center gap-[18px] py-2">
        <div className="flex-1 h-px bg-[color:var(--rule)]" />
        <span className="shrink-0 text-fs-12 tracking-[0.32em] text-[color:var(--ink2)]">{message.content}</span>
        <div className="flex-1 h-px bg-[color:var(--rule)]" />
      </div>
    );
  }

  return (
    <div
      className={cn(
        "group flex min-w-0 items-start",
        !message.id.startsWith("db-") && (isUser ? "msg-in-right" : "msg-in-left"),
        isUser ? "ml-auto max-w-[72%] justify-end max-md:max-w-[82%]" : "w-full max-w-[600px] max-md:max-w-full"
      )}
    >
      <div className={cn("flex min-w-0 flex-col gap-2.5", isUser ? "items-end" : "w-full")}>
        {!isUser && <div className="flex items-center gap-2 text-fs-13 tracking-[0.1em] text-[color:var(--ink2)]" title={`${agentName}（AI 分身）`}>
          {agentName}
          {message.replyModelLabel && <>
            <span aria-hidden="true" className="h-3 border-l border-[color:var(--rule2)]" />
            <span title={message.replyModelLabel}>由你的模型回复</span>
          </>}
        </div>}

        {/* 图片（如果有） */}
        {message.imageUrl && !isUser && <GeneratedImage key={message.imageUrl} imageUrl={message.imageUrl} width={message.generatedImage?.width} height={message.generatedImage?.height} model={message.generatedImage?.model}
          onEdit={onEditImage && imagePath ? () => onEditImage(message.imageUrl!) : undefined} editDisabled={editDisabled}
          editLabel={editLabel} editDisabledReason={editDisabledReason} editSelected={selectedReferenceIndex > 0} />}
        {referenceUrls.length > 0 && <div className="flex max-w-full flex-wrap justify-end gap-2" aria-label="本次修改的参考图片">
          {referenceUrls.map((url, index) => <GeneratedImage key={`${index}:${referenceImagePath(url) || "local"}`} imageUrl={url} variant="reference" referenceIndex={index + 1}
            localPreview={message.localReferenceImageUrls?.includes(url)} />)}
        </div>}
        {message.imageUrl && isUser && referenceUrls.length === 0 && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={message.imageUrl}
            alt="图片"
            className={cn(
              "max-h-[260px] max-w-[260px] cursor-pointer rounded-[10px] object-cover",
              "transition-opacity hover:opacity-95 max-md:max-w-full",
            )}
            onClick={() => window.open(message.imageUrl, "_blank", "noopener,noreferrer")}
          />
        )}

        {message.generationStatus && (
          <div
            role="status"
            className="ceramic-card flex items-center gap-2 px-4 py-3 text-fs-13 text-[color:var(--ink2)] text-pretty"
          >
            <LoaderCircle size={16} className="shrink-0 animate-spin" />
            {message.generationStatus}
          </div>
        )}

        {/* 文字气泡（如果有内容或正在打字，且不是卡片） */}
        {(message.content || (message.isTyping && !message.generationStatus)) && message.content !== "[发了一张图片]" && (
          <div
            className={cn(
              "break-words text-pretty",
              isUser
                ? "bubble-user max-w-full whitespace-pre-wrap"
                : "bubble-ai w-full max-w-[600px] max-md:max-w-full",
              isUser && (message.isTyping || stillTyping) && "typing-cursor",
            )}
          >
            {isUser ? message.content : <MessageText text={shownContent || (message.isTyping ? "" : "…")} typing={!!(message.isTyping || stillTyping)} caret={!!(message.isTyping || stillTyping)} />}
          </div>
        )}

        {message.cardData && <ChatCard card={message.cardData} onCompose={onCompose} onOpenNovel={onOpenNovel} songCardCompact={songCardCompact} onOpenDiscuss={onOpenDiscuss} />}
        {message.cards?.map((card, index) => <ChatCard key={index} card={card} onCompose={onCompose} onOpenNovel={onOpenNovel} songCardCompact={songCardCompact} onOpenDiscuss={onOpenDiscuss} />)}

        {message.imageGenerationRetry && onRetryImage && <button type="button"
          disabled={imageRetryDisabled}
          title={imageRetryDisabled ? "请等待当前操作完成，并移除待发送的图片后重试" : message.imageGenerationRetry.referenceImages?.length ? "使用原参考图顺序和修改要求，以当前选择的模型重新修改" : "使用相同的描述和比例，以当前选择的模型重新生成"}
          onClick={() => onRetryImage(message.imageGenerationRetry!)}
          className="btn h-8 self-start px-3 text-fs-12 max-md:min-h-10">
          <RotateCcw size={12} />{message.imageGenerationRetry.referenceImages?.length ? "重新修改" : "重新生成"}
        </button>}

        {/* 搜索类回复：询问是否播报 */}
        {!isUser && message.pendingTtsText && (
          <div className="flex gap-2 mt-1">
            <button
              onClick={() => onConfirmTts?.(message.id, message.pendingTtsText!)}
              className="btn btn-quiet h-8 px-2.5 text-fs-12 max-md:min-h-10"
            >
              <Volume2 size={11} />
              <span>帮我读</span>
            </button>
            <button
              onClick={() => onDeclineTts?.(message.id)}
              className="btn btn-quiet h-8 px-2.5 text-fs-12 max-md:min-h-10"
            >
              不用
            </button>
          </div>
        )}

        {/* Meta row */}
        <div className="flex min-h-8 items-center gap-2.5 pt-0.5 text-fs-12 text-[color:var(--ink2)] max-md:min-h-10">
          <span className="readout text-fs-12 text-[color:var(--ink2)]">{timeStr}</span>
          {!isUser && onSpeak && !message.isTyping && hasTextContent && (
            <button
              type="button"
              onClick={() => speaking ? onStopSpeak?.() : onSpeak(message.id, message.content)}
              disabled={speakDisabled}
              className="btn btn-quiet h-7 px-1.5 text-fs-12"
            >
              {speaking ? "停止" : "朗读"}
            </button>
          )}
          {!message.isTyping && hasTextContent && (
            <button
              type="button"
              onClick={() => void handleCopy()}
              className="btn btn-quiet h-7 px-1.5 text-fs-12"
            >
              {copyButtonLabel}
            </button>
          )}
          {onDelete && !message.isTyping && (
            <button
              type="button"
              onClick={() => onDelete(message.id, message.dbId)}
              className="btn btn-quiet h-7 px-1.5 text-fs-12 transition-colors hover:text-[color:var(--seal)]"
            >
              {"删除"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export default memo(ChatBubble, areChatBubblePropsEqual);
