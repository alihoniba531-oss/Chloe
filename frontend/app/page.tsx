"use client";

import { useState, useRef, useEffect, useCallback, useMemo } from "react";
import Glaze from "@/components/Glaze";
import InkLandscape from "@/components/InkLandscape";
import Seal from "@/components/Seal";
import ChatMobileNav from "@/components/ChatMobileNav";
import ChatBubble, { type Message, type CardData, type WeatherForecastDay, type ImageAspectRatio, type ImageModelId, type ImageGenerationRetry } from "@/components/ChatBubble";
import { useConfirm, useNotice } from "@/components/ConfirmDialog";
import GeneratedImage from "@/components/GeneratedImage";
import ConversationPicker from "@/components/ConversationPicker";
import ChatScrollArea, { type ChatScrollHandle } from "@/components/ChatScrollArea";
import Signal from "@/components/Signal";
import MyAgentWorkspace from "@/components/MyAgentWorkspace";
import AgentExchangeWorkspace from "@/components/AgentExchangeWorkspace";
import DeskDock from "@/components/desk/DeskDock";
import CommandPalette from "@/components/CommandPalette";
import { useConversations } from "@/lib/useConversations";
import { useStrawberryBalance } from "@/lib/useStrawberryBalance";
import { useTheme } from "@/lib/useTheme";
import { getThemeDefinition } from "@/lib/themes";
import { formatChineseDate } from "@/lib/chineseDate";
import { formatBeijingDateLong, formatBeijingDateTime, beijingDateKey } from "@/lib/beijingTime";
import { DEFAULT_IMAGE_MODEL, FALLBACK_IMAGE_MODELS } from "@/lib/imageModels";
import ComposerImageMenu from "@/components/ComposerImageMenu";
import VoiceButton from "@/components/VoiceButton";
import {
  Volume2, VolumeX, ChevronDown, ChevronRight,
  Trash2, X, Clock, Sparkles, PencilLine, ArrowLeft, ArrowRight, PanelLeft, AudioLines, ArrowDown,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch, getUsername as readStoredUsername } from "@/lib/auth";
import { requestTtsTicket, type TtsBackoff } from "@/lib/ttsTicket";
import { generatedImagePath, referenceImagePath, referencePreviewUrl, isLocalReferenceDataUrl, type ReferenceImageInput } from "@/lib/generatedImages";
import { readLocalReferenceImage, MAX_REFERENCE_FILE_BYTES, REFERENCE_FILE_TYPES } from "@/lib/localReferenceImages";
import { useAccountRequest } from "@/lib/useAccountIdentity";
import { CHAT_MODEL_REV_KEY, CLAUDE_EFFORTS, CHAT_MODEL_EFFORT_LABELS, CHAT_MODEL_EFFORT_TITLES, chatModelErrorMessage, getChatModel, modelDisplayName, setChatModelEnabled, setChatModelOptions, publishChatModelRevision, parseReplyModel, type ChatModelEffort, type ChatModelSettings } from "@/lib/chatModel";
import { createLocalWatchPoller, appendLocalWatchMessages, localWatchNotificationsEnabled, type LocalWatchAlert } from "@/lib/localWatch";
import { deskAutoOpens, deskMode, deskSubjectFromCard, readDeskPrefs, updateDeskPrefs, type DeskSubject } from "@/lib/desk";
import { clearDraft, createPollGovernor, draftKey, EMBED_VISIBILITY_EVENT, isImeEvent, loadDraft, postEmbedVisibility, resolveGlobalShortcut, saveDraft, shouldSubmitOnEnter } from "@/lib/ergo";
import { getNextStepHints, reconcileReplyBubbles, stepPromptHistory } from "@/lib/habitFlow";
import { stripMessageMarkdown } from "@/lib/messageMarkdown";
import { createTextCoalescer } from "@/lib/streamFluency";
import { splitTtsChunks } from "@/lib/ttsChunks";
import { checkStudioAccess, createStudioNoticePoller, mergeStudioNotices, type StudioNotice } from "@/lib/studio";
import { checkDiscussAccess } from "@/lib/discuss";

import { API_BASE as API, WS_BASE } from "@/lib/config";

// ── interfaces (kept but peer chat is not rendered in UI) ──

interface PeerMessage {
  id?: number;
  sender: string;
  content: string;
  created_at: string;
}

interface PeerRoom {
  peer: string;
  room_id: string;
}

interface PendingMatch {
  id: number;
  peer_username: string;
  interest_topic: string;
  reason: string;
  type: string;
  tags: string[];
  created_at: string;
  peer_greeting?: string | null;
}

interface ChatStreamEvent {
  reply_model?: unknown;
  type?: "reference_images";
  crisis?: boolean;
  reference_image_paths?: string[];
  tool?: unknown;
  text?: string;
  speak?: boolean;
  replace_text?: boolean;
  card?: CardData;
  append?: boolean;
  error?: string;
  done?: boolean;
  status?: "generating_image" | "editing_image" | "image_failed";
  source?: string;
  message?: string;
  generated_image?: { image_path: string; model: string; width: number; height: number; reference_image_paths?: string[]; reference_image_path?: string };
}

function lastSongCardMessageIds(messages: Message[]): Map<string, string> {
  const lastByProject = new Map<string, string>();
  for (const message of messages) {
    const cards = message.cardData ? [...(message.cards ?? []), message.cardData] : message.cards ?? [];
    for (const card of cards) {
      if (card.subtype === "song_project" && card.project_id) {
        lastByProject.set(card.project_id, message.id);
      }
    }
  }
  return lastByProject;
}

interface ImageReferenceSelection {
  images: { id: string; source: ReferenceImageInput }[];
  owner: string;
  conversationId: string;
}
const EMPTY_REFERENCE_IMAGES: ImageReferenceSelection["images"] = [];

const IMAGE_MODEL_STORAGE_KEY = "chloe_image_model";

interface PreparedTtsAudio {
  text: string;
  slot: TtsAudioSlot;
  audio: HTMLAudioElement;
  session: number;
  ready: Promise<boolean>;
  controller: AbortController;
  listeners: AbortController | null;
  cancelled: boolean;
  waitingUntil: number | null;
  ticketExpiresAt: number | null;
}

interface TtsAudioSlot {
  audio: HTMLAudioElement;
  owner: PreparedTtsAudio | null;
  unlocked: boolean;
  primeAttempt: object | null;
}

// 以后端 expires_in 为准，剩余不足 15 秒视为不够用，留出开始播放和首个
// Range 请求的余量；按 150 秒有效期，正常流程不会触发。
const TTS_TICKET_MIN_REMAINING_MS = 15_000;

function isTicketStale(prepared: PreparedTtsAudio): boolean {
  return prepared.ticketExpiresAt !== null
    && prepared.ticketExpiresAt - Date.now() < TTS_TICKET_MIN_REMAINING_MS;
}

let silentTtsWavUri: string | null = null;
function getSilentTtsWavUri(): string {
  if (silentTtsWavUri) return silentTtsWavUri;
  // 40 ms of 8 kHz, unsigned 8-bit mono PCM silence.
  const samples = 320;
  const wav = new Uint8Array(44 + samples);
  const view = new DataView(wav.buffer);
  const label = (offset: number, value: string) => {
    for (let i = 0; i < value.length; i++) wav[offset + i] = value.charCodeAt(i);
  };
  label(0, "RIFF");
  view.setUint32(4, 36 + samples, true);
  label(8, "WAVE");
  label(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, 8000, true);
  view.setUint32(28, 8000, true);
  view.setUint16(32, 1, true);
  view.setUint16(34, 8, true);
  label(36, "data");
  view.setUint32(40, samples, true);
  wav.fill(128, 44);
  silentTtsWavUri = `data:audio/wav;base64,${btoa(String.fromCharCode(...wav))}`;
  return silentTtsWavUri;
}

function imageAspectRatioFromPrompt(prompt: string): ImageAspectRatio {
  // Match backend intent_router.image_aspect_ratio so retries preserve natural-language ratios.
  if (/9\s*[:：]\s*16|竖[版屏幅]/.test(prompt)) return "9:16";
  if (/16\s*[:：]\s*9|横[版屏幅]/.test(prompt)) return "16:9";
  return "1:1";
}

// ── Mini cloud card for match popups ──

function MiniCloudCard({
  match,
  pos,
  onAccept,
  onSkip,
  onExpire,
}: {
  match: PendingMatch;
  pos: { x: number; y: number };
  onAccept: (m: PendingMatch) => void;
  onSkip: (id: number) => void;
  onExpire: (id: number) => void;
}) {
  const [visible, setVisible] = useState(false);
  const [leaving, setLeaving] = useState(false);

  useEffect(() => {
    const t1 = setTimeout(() => setVisible(true), 50);
    const t2 = setTimeout(() => setLeaving(true), 25000);
    const t3 = setTimeout(() => onExpire(match.id), 27000);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
      clearTimeout(t3);
    };
  }, [match.id, onExpire]);

  return (
    <div
      className="ceramic-card w-64 px-4 py-3"
      style={{
        position: "absolute",
        left: `${pos.x}%`,
        top: `${pos.y}%`,
        zIndex: 20,
        opacity: leaving ? 0 : visible ? 1 : 0,
        transform: leaving
          ? "translateY(-20px) scale(0.95)"
          : visible
            ? "translateY(0) scale(1)"
            : "translateY(-16px) scale(0.96)",
        transition: "opacity 1s ease, transform 1.2s cubic-bezier(0.16,1,0.3,1)",
      }}
    >
      <div className="flex items-start gap-2">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[6px] bg-[color:var(--slip)]">
          <Sparkles size={13} style={{ color: "var(--ink)" }} />
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-1.5 mb-0.5">
            <span className="text-fs-12 text-[color:var(--ink2)]">神秘好友</span>
            <span className="tag tag-amber">
              {match.type}
            </span>
          </div>
          {match.interest_topic && (
            <p className="text-fs-11 text-[color:var(--ink2)] mb-1">
              因为聊到{" "}
              <span className="text-[color:var(--ink2)]">「{match.interest_topic}」</span>
            </p>
          )}
          <p className="text-fs-11 text-[color:var(--ink2)] leading-snug line-clamp-2">
            {match.reason}
          </p>
          {match.peer_greeting && (
            <p className="text-fs-11 text-[color:var(--ink2)] mt-1.5 bg-[color:var(--slip)]/60 rounded-lg px-2 py-1">
              「{match.peer_greeting}」
            </p>
          )}
        </div>
      </div>
      <div className="flex gap-1.5 mt-2.5 justify-end">
        <button
          onClick={() => onSkip(match.id)}
          className="text-fs-11 px-2.5 py-1 rounded-full text-[color:var(--ink2)] hover:bg-[color:var(--slip)] transition-colors"
        >
          算了
        </button>
        <button
          onClick={() => onAccept(match)}
          className="text-fs-11 px-2.5 py-1 rounded-full bg-[color:var(--btn)] text-[color:var(--btnink)] hover:opacity-90 transition-opacity"
        >
          认识下
        </button>
      </div>
    </div>
  );
}

// ── demo messages & helpers ──

const DEMO_MESSAGES: Message[] = [
  { id: "1", role: "assistant", content: "嘿，今天怎么样？", timestamp: new Date("2025-05-07T10:00:00") },
  { id: "2", role: "user", content: "还行，就是有点累", timestamp: new Date("2025-05-07T10:01:00") },
  { id: "3", role: "assistant", content: "累是什么感觉的累？身体还是脑子？", timestamp: new Date("2025-05-07T10:02:00") },
  { id: "4", role: "user", content: "脑子累，想太多了", timestamp: new Date("2025-05-08T09:15:00") },
  { id: "5", role: "assistant", content: "想太多的时候，最近脑子里转的是什么？", timestamp: new Date("2025-05-08T09:16:00") },
  { id: "6", role: "user", content: "工作的事，感觉方向不对但又不知道怎么调", timestamp: new Date("2025-05-08T09:18:00") },
  { id: "7", role: "assistant", content: "妈的，这种感觉最难受了。说说看，哪里让你觉得不对？", timestamp: new Date("2025-05-09T20:30:00") },
  { id: "8", role: "user", content: "就是每天做的事好像和自己想要的越来越远", timestamp: new Date("2025-05-09T20:32:00") },
];

function drawerStyle(open: boolean): React.CSSProperties {
  return {
    visibility: open ? "visible" : "hidden",
    boxShadow: open ? "-12px 0 32px var(--drop)" : "none",
    transform: open ? "translateX(0)" : "translateX(105%)",
    transition: `transform 360ms cubic-bezier(.22,.61,.36,1), visibility 0s linear ${open ? "0s" : "360ms"}`,
  };
}

function groupByDate(msgs: Message[]) {
  const groups: Record<string, Message[]> = {};
  msgs.forEach((m) => {
    const key = formatBeijingDateLong(m.timestamp);
    if (!groups[key]) groups[key] = [];
    groups[key].push(m);
  });
  // Sort groups by the actual timestamp of the first message in each group
  return Object.entries(groups).sort(
    (a, b) => b[1][0].timestamp.getTime() - a[1][0].timestamp.getTime(),
  );
}

// ── weather helpers ──
function weatherForecastCondition(forecast: WeatherForecastDay) {
  return forecast.dayWeather === forecast.nightWeather
    ? forecast.dayWeather
    : [forecast.dayWeather, forecast.nightWeather].filter(Boolean).join("转");
}

const costHintSeenKey = (username: string) => `chloe_cost_hint_seen:${encodeURIComponent(username)}`;
/** 该账号在本浏览器首次进聊天时返回 true 并记下；浏览器存储不可用时按首次处理。 */
function markCostHintSeen(username: string): boolean {
  try {
    const key = costHintSeenKey(username);
    if (localStorage.getItem(key) === "1") return false;
    localStorage.setItem(key, "1");
    return true;
  } catch { return true; }
}

// ── main page ──

function ChatModelFooter({ username, settingsOpen, chatMode, loading, balance }: {
  username: string; settingsOpen: boolean; chatMode: boolean; loading: boolean; balance: number | null;
}) {
  const [settings, setSettings] = useState<ChatModelSettings | null>(null);
  const [busy, setBusy] = useState<"toggle" | "effort" | null>(null);
  const [error, setError] = useState("");
  const { beginRequest } = useAccountRequest(username);
  const { beginRequest: beginMutation } = useAccountRequest(username);
  const revision = useRef(0);
  const errorOwner = useRef<"refresh" | "operation" | null>(null);
  const effortGroup = useRef<HTMLDivElement>(null);
  const [firstVisit, setFirstVisit] = useState(false);
  const firstVisitDecided = useRef<boolean | null>(null);
  useEffect(() => {
    if (!username) return;
    if (firstVisitDecided.current === null) firstVisitDecided.current = markCostHintSeen(username);
    setFirstVisit(firstVisitDecided.current);
  }, [username]);
  const refresh = useCallback(() => {
    const request = beginRequest();
    if (!request) return;
    const readRevision = revision.current;
    getChatModel(request.signal).then(value => {
      if (!request.isCurrent() || readRevision !== revision.current) return;
      setSettings(value);
      if (errorOwner.current === "refresh") {
        errorOwner.current = null;
        setError("");
      }
    }).catch(cause => {
      if (request.isCurrent() && readRevision === revision.current && errorOwner.current !== "operation") {
        errorOwner.current = "refresh";
        setError(chatModelErrorMessage(cause));
      }
    });
  }, [beginRequest]);
  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key === CHAT_MODEL_REV_KEY) refresh();
    };
    const onVisible = () => {
      if (document.visibilityState === "visible") refresh();
    };
    if (!settingsOpen) refresh();
    window.addEventListener("storage", onStorage);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.removeEventListener("storage", onStorage);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [refresh, settingsOpen]);

  const toggle = async () => {
    if (!settings?.config || busy || loading) return;
    const request = beginMutation();
    if (!request) return;
    errorOwner.current = null;
    revision.current += 1;
    setBusy("toggle"); setError("");
    try {
      const config = await setChatModelEnabled(!settings.config.enabled, request.signal);
      if (!request.isCurrent()) return;
      revision.current += 1;
      setSettings(previous => previous ? { ...previous, config } : previous);
      publishChatModelRevision();
    } catch (cause) {
      if (request.isCurrent()) {
        errorOwner.current = "operation";
        setError(chatModelErrorMessage(cause));
      }
    } finally {
      if (request.isCurrent()) setBusy(null);
    }
  };

  const changeEffort = async (effort: ChatModelEffort) => {
    const current = settings?.config;
    if (!chatMode || !current?.enabled || current.provider !== "anthropic" || current.status !== "ok"
      || current.effort === effort || !settings?.available || busy || loading) return;
    const request = beginMutation();
    if (!request) return;
    errorOwner.current = null;
    revision.current += 1;
    setBusy("effort"); setError("");
    try {
      const config = await setChatModelOptions({ effort }, request.signal);
      if (!request.isCurrent()) return;
      revision.current += 1;
      setSettings(previous => previous ? { ...previous, config } : previous);
      publishChatModelRevision();
    } catch (cause) {
      if (request.isCurrent()) {
        errorOwner.current = "operation";
        setError(chatModelErrorMessage(cause));
      }
    } finally {
      if (request.isCurrent()) setBusy(null);
    }
  };

  const config = settings?.config;
  const provider = settings?.providers.find(item => item.id === config?.provider);
  useEffect(() => {
    const group = effortGroup.current;
    if (!busy && !loading && group?.contains(document.activeElement)) {
      group.querySelector<HTMLButtonElement>('button[role="radio"][aria-checked="true"]')?.focus();
    }
  }, [busy, loading, config?.effort]);
  const lowBalance = balance !== null && balance < 30;
  const showCost = firstVisit || lowBalance;
  const hasContent = (chatMode && !!config) || showCost || (chatMode && !!error);
  const label = config?.enabled
        ? `${modelDisplayName(config.model)} · 不扣草莓`
        : "平台模型 · 每条 10 颗草莓";
  const labelTitle = config?.enabled
        ? `聊天：${provider?.name ?? config.provider} · ${config.model}（自带 Key，不扣草莓）`
        : "平台模型 · 每条 10 颗草莓";
  return <div className={cn("mt-2 flex min-w-0 items-center justify-between gap-3 border-t border-[color:var(--carve)] pt-2 text-fs-12 text-[color:var(--ink2)] shadow-[inset_0_1px_0_var(--etch)] xl:flex-nowrap max-md:mt-1 max-md:pt-1 max-md:text-fs-11", !hasContent && "max-md:hidden")}>
    <span className="shrink-0 max-md:hidden">Enter 发送，Shift + Enter 换行</span>
    <div className="flex min-w-0 flex-col items-end gap-1 max-md:w-full max-md:items-start xl:flex-1">
    {chatMode && config ? <div className="flex min-w-0 max-w-full items-center justify-end gap-x-2 gap-y-1 max-md:w-full max-md:justify-start xl:w-full xl:flex-nowrap">
      {config.enabled
        ? <span className="min-w-0 truncate" title={labelTitle}>{modelDisplayName(config.model)}<span className="max-md:hidden"> · 不扣草莓</span></span>
        : showCost && <span className={cn("min-w-0 truncate", lowBalance && "text-[color:var(--seal)]")} title={labelTitle}>{label}{lowBalance && <>，还剩 <span className="readout font-normal">{balance}</span> 颗</>}</span>}
      {config.enabled && config.provider === "anthropic" && config.status === "ok" && <div ref={effortGroup} role="radiogroup" aria-label="思考强度"
        className="flex shrink-0 items-center gap-1"
        onKeyDown={event => {
          if (busy || loading || !settings.available) return;
          const index = CLAUDE_EFFORTS.indexOf(config.effort);
          const nextIndex = event.key === "ArrowRight" ? (index + 1) % CLAUDE_EFFORTS.length
            : event.key === "ArrowLeft" ? (index + CLAUDE_EFFORTS.length - 1) % CLAUDE_EFFORTS.length : -1;
          if (nextIndex < 0) return;
          event.preventDefault();
          void changeEffort(CLAUDE_EFFORTS[nextIndex]);
          event.currentTarget.querySelectorAll<HTMLButtonElement>('button[role="radio"]')[nextIndex]?.focus();
        }}>
        <span aria-hidden="true">思考</span>
        {CLAUDE_EFFORTS.map(effort => <button key={effort} type="button" role="radio" aria-checked={config.effort === effort}
          tabIndex={config.effort === effort ? 0 : -1} title={CHAT_MODEL_EFFORT_TITLES[effort]} aria-disabled={busy !== null || loading || !settings.available}
          onClick={() => void changeEffort(effort)}
          className="btn btn-quiet h-7 shrink-0 px-2 text-fs-12 aria-checked:bg-[color:var(--btn)] aria-checked:text-[color:var(--btnink)] aria-checked:hover:bg-[color:var(--btn)] aria-checked:hover:text-[color:var(--btnink)] aria-disabled:opacity-50 aria-disabled:cursor-default max-md:min-h-10">
          {CHAT_MODEL_EFFORT_LABELS[effort]}
        </button>)}
      </div>}
      <button type="button" disabled={busy !== null || loading || (!config.enabled && (config.status !== "ok" || !settings.available))}
        title={!config.enabled && config.status !== "ok" ? "请在设置中重新填写 Key" : undefined}
        onClick={() => void toggle()} className="btn btn-quiet h-7 shrink-0 px-2 text-fs-12 max-md:min-h-10">
        {busy === "toggle" ? "正在切换…" : config.enabled ? "改用平台" : "改用我的模型"}
      </button>
    </div> : showCost && <span className={cn(lowBalance && "text-[color:var(--seal)]")}>每条消息消耗 <span className="readout font-normal">10</span> 颗草莓{lowBalance && <>，还剩 <span className="readout font-normal">{balance}</span> 颗</>}</span>}
    {chatMode && error && <div className="flex items-center gap-2 text-[color:var(--seal)]">
      <span role="alert">{error}</span>
      {!settings && <button type="button" disabled={busy !== null || loading} onClick={refresh}
        className="btn btn-quiet h-7 shrink-0 px-2 text-fs-12 max-md:min-h-10">重试</button>}
    </div>}
    </div>
  </div>;
}

export default function ChatPage() {
  const confirm = useConfirm();
  const notice = useNotice();
  const { dark, toggleTheme, theme } = useTheme();
  // ---- core chat state ----
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  // 右侧面板互斥，分身管理也在当前聊天页内打开。
  type DrawerName = "agent" | "exchange" | "plaza" | "settings" | "discuss" | "studio" | "novel" | null;
  const [drawer, setDrawer] = useState<DrawerName>(null);
  const [deskOpen, setDeskOpen] = useState(false);
  const [deskFocus, setDeskFocus] = useState<{ subject: DeskSubject; nonce: number } | null>(null);
  const [worldTab, setWorldTab] = useState<"plaza" | "match">("plaza");
  const [settingsTab, setSettingsTab] = useState<"settings" | "profile">("settings");
  const [conversationPickerOpen, setConversationPickerOpen] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [mobileSheetOpen, setMobileSheetOpen] = useState(false);
  const mobileSheetCloseRef = useRef<(() => void) | null>(null);
  const registerMobileSheetClose = useCallback((close: (() => void) | null) => {
    mobileSheetCloseRef.current = close;
  }, []);
  const strawberryBalance = useStrawberryBalance();
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [turnMeta, setTurnMeta] = useState<{ convId: string; lastTool: string; crisis: boolean }>({ convId: "", lastTool: "", crisis: false });
  const promptHistoryRef = useRef<{ cursor: number; savedDraft: string }>({ cursor: -1, savedDraft: "" });
  const activeReplyIdRef = useRef<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  const showToast = useCallback((message: string) => {
    setToastMessage(message);
    if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => {
      setToastMessage(null);
      toastTimerRef.current = null;
    }, 2200);
  }, []);
  const [composerCited, setComposerCited] = useState(false);
  const citedTimerRef = useRef<number | null>(null);
  useEffect(() => () => {
    if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
    if (citedTimerRef.current !== null) window.clearTimeout(citedTimerRef.current);
  }, []);
  const conversationListButtonRef = useRef<HTMLButtonElement>(null);
  const conversationDialogRef = useRef<HTMLDivElement>(null);
  const restoreConversationFocusRef = useRef(true);
  const historyCloseButtonRef = useRef<HTMLButtonElement>(null);
  const restoreHistoryFocusRef = useRef(false);
  const closeMobilePanelsFromNavigation = useCallback(() => {
    restoreConversationFocusRef.current = false;
    restoreHistoryFocusRef.current = false;
    setConversationPickerOpen(false);
    if (window.matchMedia("(width < 1024px)").matches) setShowHistory(false);
  }, []);
  const toggleDrawer = (name: Exclude<DrawerName, null>) => {
    closeMobilePanelsFromNavigation();
    if (drawer !== name && typeof window !== "undefined" && window.matchMedia("(width < 1200px)").matches) {
      setDeskOpen(false);
    }
    setDrawer((d) => (d === name ? null : name));
  };
  const focusVisibleDrawerTrigger = useCallback((id: string) => {
    Array.from(document.querySelectorAll<HTMLButtonElement>(`button[aria-controls="${id}"]`))
      .find(button => button.getClientRects().length > 0)?.focus();
  }, []);
  const agentOpen     = drawer === "agent";
  const agentPanelRef = useRef<HTMLElement>(null);
  const exchangeOpen = drawer === "exchange";
  const exchangePanelRef = useRef<HTMLElement>(null);
  useEffect(() => {
    if (agentOpen) agentPanelRef.current?.focus();
    if (exchangeOpen) exchangePanelRef.current?.focus();
  }, [agentOpen, exchangeOpen]);
  const plazaOpen     = drawer === "plaza";
  const settingsOpen  = drawer === "settings";
  const plazaFrameRef = useRef<HTMLIFrameElement>(null);
  const settingsFrameRef = useRef<HTMLIFrameElement>(null);
  const novelOpen = drawer === "novel";
  const [novelFrameSrc, setNovelFrameSrc] = useState("/novels?embed=1");
  const novelFrameRef = useRef<HTMLIFrameElement>(null);
  const novelPanelRef = useRef<HTMLElement>(null);
  const openNovelAt = useMemo(() => {
    const openNovelAt = (path: string) => {
      if (!/^\/novels\/new\?embed=1&draft=[0-9a-f-]{36}$/.test(path)
      && !/^\/novels\/[0-9a-f-]{36}\?embed=1$/.test(path)) return;
      if (typeof window !== "undefined" && window.matchMedia("(width < 1200px)").matches) {
        setDeskOpen(false);
      }
      setNovelFrameSrc(path);
      setDrawer("novel");
    };
    return openNovelAt;
  }, []);
  const openStudioAt = (projectId: string | null) => {
    if (!studioAllowed) return;
    if (typeof window !== "undefined" && window.matchMedia("(width < 1200px)").matches) {
      setDeskOpen(false);
    }
    setDrawer("studio");
    if (projectId && /^[A-Za-z0-9_-]{1,64}$/.test(projectId)) {
      studioFrameRef.current?.contentWindow?.location.replace(`/studio/${projectId}?embed=1`);
    }
  };
  const studioOpen = drawer === "studio";
  const studioFrameRef = useRef<HTMLIFrameElement>(null);
  const studioPanelRef = useRef<HTMLElement>(null);
  const discussOpen = drawer === "discuss";
  const discussFrameRef = useRef<HTMLIFrameElement>(null);
  const discussPanelRef = useRef<HTMLElement>(null);
  useEffect(() => {
    if (novelOpen) novelPanelRef.current?.focus();
    if (studioOpen) studioPanelRef.current?.focus();
    if (discussOpen) discussPanelRef.current?.focus();
  }, [novelOpen, studioOpen, discussOpen]);
  // 保活 iframe 可见性协议：chloe:embed-visibility（与子页面互认）
  useEffect(() => {
    postEmbedVisibility(plazaFrameRef.current, drawer === "plaza");
    postEmbedVisibility(settingsFrameRef.current, drawer === "settings");
    postEmbedVisibility(novelFrameRef.current, drawer === "novel");
    postEmbedVisibility(studioFrameRef.current, drawer === "studio");
    postEmbedVisibility(discussFrameRef.current, drawer === "discuss");
  }, [drawer, worldTab, settingsTab]);
  useEffect(() => {
    const openNovelSettings = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.source !== novelFrameRef.current?.contentWindow) return;
      if (event.data?.type === "chloe-novel-open-settings") {
        setSettingsTab("settings");
        setDrawer("settings");
      } else if (event.data?.type === "chloe-novel-close") {
        setDrawer(current => current === "novel" ? null : current);
        Array.from(document.querySelectorAll<HTMLButtonElement>('button[aria-controls="novel-drawer"]'))
          .find(button => button.getClientRects().length > 0)?.focus();
      }
    };
    window.addEventListener("message", openNovelSettings);
    return () => window.removeEventListener("message", openNovelSettings);
  }, []);
  useEffect(() => {
    const closeStudio = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.source !== studioFrameRef.current?.contentWindow) return;
      if (event.data?.type !== "chloe-studio-close") return;
      setDrawer(current => current === "studio" ? null : current);
      Array.from(document.querySelectorAll<HTMLButtonElement>('button[aria-controls="studio-drawer"]'))
        .find(button => button.getClientRects().length > 0)?.focus();
    };
    window.addEventListener("message", closeStudio);
    return () => window.removeEventListener("message", closeStudio);
  }, []);
  useEffect(() => {
    const closeDiscuss = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.source !== discussFrameRef.current?.contentWindow) return;
      if (event.data?.type !== "chloe-discuss-close") return;
      setDrawer(current => current === "discuss" ? null : current);
      focusVisibleDrawerTrigger("discuss-drawer");
    };
    window.addEventListener("message", closeDiscuss);
    return () => window.removeEventListener("message", closeDiscuss);
  }, [focusVisibleDrawerTrigger]);
  const anyDrawerOpen = drawer !== null;
  useEffect(() => {
    if (!conversationPickerOpen) return;
    const dialog = conversationDialogRef.current;
    const trigger = conversationListButtonRef.current;
    if (!dialog) return;
    (dialog.querySelector<HTMLElement>('button:not([disabled])') ?? dialog).focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setConversationPickerOpen(false);
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>('button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'))
        .filter(element => element.getClientRects().length > 0);
      if (!focusable.length) { event.preventDefault(); dialog.focus(); return; }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      if (restoreConversationFocusRef.current) trigger?.focus();
    };
  }, [conversationPickerOpen]);
  useEffect(() => {
    if (!showHistory || !restoreHistoryFocusRef.current) return;
    const trigger = conversationListButtonRef.current;
    historyCloseButtonRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || !window.matchMedia("(width < 1024px)").matches) return;
      event.preventDefault();
      setShowHistory(false);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      if (restoreHistoryFocusRef.current && window.matchMedia("(width < 1024px)").matches) {
        trigger?.focus();
      }
      restoreHistoryFocusRef.current = false;
    };
  }, [showHistory]);
  const [username, setUsername] = useState("");
  const [hydrated, setHydrated] = useState(false);
  const setDeskOpenPersisted = useCallback((open: boolean) => {
    setDeskOpen(open);
    if (open && typeof window !== "undefined" && window.matchMedia("(width < 1200px)").matches) {
      setDrawer(null);
    }
    if (!username) return;
    try { updateDeskPrefs(window.localStorage, username, { open }); } catch { /* 记忆失败不影响使用 */ }
  }, [username]);
  const closeDrawer = useCallback(() => {
    setDrawer(null);
    closeMobilePanelsFromNavigation();
    if (typeof window !== "undefined" && window.matchMedia("(width < 768px)").matches) {
      setDeskOpenPersisted(false);
    }
  }, [closeMobilePanelsFromNavigation, setDeskOpenPersisted]);
  useEffect(() => {
    if (!hydrated || !username) return;
    const frame = window.requestAnimationFrame(() => {
      try { setDeskOpen(readDeskPrefs(window.localStorage, username).open); } catch { /* 记忆失败按关闭处理 */ }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [hydrated, username]);
  const [localWatchInbox, setLocalWatchInbox] = useState<{ owner: string; alerts: LocalWatchAlert[] }>({ owner: "", alerts: [] });
  const [studioInbox, setStudioInbox] = useState<{ owner: string; notices: StudioNotice[] }>({ owner: "", notices: [] });
  const [studioAccess, setStudioAccess] = useState({ owner: "", allowed: false });
  const studioAllowed = studioAccess.owner === username && studioAccess.allowed;
  const { beginRequest: beginStudioAccessRequest } = useAccountRequest(username);
  useEffect(() => {
    if (!hydrated) return;
    const request = beginStudioAccessRequest();
    if (!request) return;
    void checkStudioAccess(request.signal).then(allowed => {
      if (!request.isCurrent()) return;
      setStudioAccess({ owner: username, allowed });
      if (!allowed) setDrawer(current => current === "studio" ? null : current);
    }).catch(() => {
      if (!request.isCurrent()) return;
      setStudioAccess({ owner: username, allowed: false });
      setDrawer(current => current === "studio" ? null : current);
    });
  }, [hydrated, username, beginStudioAccessRequest]);
  const [discussAccess, setDiscussAccess] = useState({ owner: "", allowed: false });
  const discussAllowed = discussAccess.owner === username && discussAccess.allowed;
  const { beginRequest: beginDiscussAccessRequest } = useAccountRequest(username);
  useEffect(() => {
    if (!hydrated) return;
    const request = beginDiscussAccessRequest();
    if (!request) return;
    void checkDiscussAccess(request.signal).then(allowed => {
      if (!request.isCurrent()) return;
      setDiscussAccess({ owner: username, allowed });
      if (!allowed) setDrawer(current => current === "discuss" ? null : current);
    }).catch(() => {
      if (!request.isCurrent()) return;
      setDiscussAccess({ owner: username, allowed: false });
      setDrawer(current => current === "discuss" ? null : current);
    });
  }, [hydrated, username, beginDiscussAccessRequest]);
  const openDiscussAt = useMemo(() => {
    const openDiscussAt = (path: string) => {
      if (!discussAllowed) return;
      if (!/^\/discuss\/new\?embed=1&task=[0-9a-f-]{36}$/.test(path)
        && !/^\/discuss\/[0-9a-f]{32}\?embed=1$/.test(path)) return;
      setDrawer("discuss");
      discussFrameRef.current?.contentWindow?.location.replace(path);
    };
    return openDiscussAt;
  }, [discussAllowed]);
  const {
    agent, conversations, current: currentConversation, messages, setMessages,
    loading: conversationLoading, error: conversationError, reload: reloadConversations,
    hasMoreMessages, updateAgent,
    createConversation, selectConversation, deleteConversation, refreshList, getSelectionVersion,
  } = useConversations(username, hydrated && !!username);
  const [allUsers, setAllUsers] = useState<string[]>([]);
  const [voiceOn, setVoiceOn] = useState(false);
  const [handsFree, setHandsFree] = useState(false);
  const [recording, setRecording] = useState(false);
  const [inlineRecording, setInlineRecording] = useState(false);
  const [micNotice, setMicNotice] = useState<string | null>(null);
  const [voiceText, setVoiceText] = useState("");
  const [pendingImage, setPendingImage] = useState<string | null>(null);
  const [imageMode, setImageMode] = useState(false);
  const [preferredImageModel, setPreferredImageModel] = useState<ImageModelId>(DEFAULT_IMAGE_MODEL);
  const [imageModels, setImageModels] = useState(FALLBACK_IMAGE_MODELS);
  // Availability changes only the current selection, preserving the user's preference.
  const imageModel = imageModels.find(model => model.id === preferredImageModel)?.available
    ? preferredImageModel : DEFAULT_IMAGE_MODEL;
  const [referenceImages, setReferenceImages] = useState<ImageReferenceSelection | null>(null);
  const [aspectRatio, setAspectRatio] = useState<ImageAspectRatio>("1:1");
  const [isReadingImage, setIsReadingImage] = useState(false);
  const [isReadingReferences, setIsReadingReferences] = useState(false);
  const [referenceUploadError, setReferenceUploadError] = useState("");
  const [ttsWaitUntil, setTtsWaitUntil] = useState<number | null>(null);
  const [ttsWaitNow, setTtsWaitNow] = useState(0);
  const [speakingMessageId, setSpeakingMessageId] = useState<string | null>(null);
  const imageReaderRef = useRef<FileReader | null>(null);
  const referenceReadControllerRef = useRef<AbortController | null>(null);
  const chatScrollRef = useRef<ChatScrollHandle>(null);
  const composerRef = useRef<HTMLElement>(null);
  const [composerHeight, setComposerHeight] = useState(172);
  const [showLatestPill, setShowLatestPill] = useState(false);
  const peerWasNearBottomRef = useRef(true);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const focusChatInput = useCallback(() => {
    // Check the current DOM state: the stream may have started before the panel opened.
    if (agentPanelRef.current?.getAttribute("aria-hidden") !== "false" && exchangePanelRef.current?.getAttribute("aria-hidden") !== "false") {
      textareaRef.current?.focus();
    }
  }, []);
  const composeSongSection = useCallback((text: string) => {
    setInput(text);
    requestAnimationFrame(() => textareaRef.current?.focus());
  }, []);
  const askFromDesk = useCallback((prefix: string) => {
    setInput(current => current.trim() ? `${prefix}${current}` : prefix);
    setComposerCited(true);
    if (citedTimerRef.current !== null) window.clearTimeout(citedTimerRef.current);
    citedTimerRef.current = window.setTimeout(() => {
      setComposerCited(false);
      citedTimerRef.current = null;
    }, 900);
    showToast("已引用至输入栏");
    requestAnimationFrame(() => textareaRef.current?.focus());
  }, [showToast]);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const referenceFileInputRef = useRef<HTMLInputElement>(null);
  const isComposingRef = useRef(false);
  const handleSendRef = useRef<(text?: string, imageRetry?: ImageGenerationRetry) => Promise<void>>(async () => {});
  const handleSelectReferenceImageRef = useRef<(imageUrl: string) => void>(() => {});
  const handsFreeRef = useRef(false);
  const handsFreeRecRef = useRef<{ recorder: MediaRecorder | null; discard: boolean } | null>(null);
  const asrSessionRef = useRef(0);
  const ttsAudioPoolRef = useRef<TtsAudioSlot[] | null>(null);
  const ttsCurrentRef = useRef<PreparedTtsAudio | null>(null);
  const ttsPreloadRef = useRef<PreparedTtsAudio | null>(null);  // 预取下一句音频，消除句间空隙
  const ttsQueueRef = useRef<string[]>([]);
  const ttsPlayingRef = useRef(false);
  const [ttsPlaybackBlocked, setTtsPlaybackBlocked] = useState(false);
  const ttsBackoffRef = useRef<TtsBackoff>({ until: 0 });
  const playNextInQueueRef = useRef<() => void>(() => {});
  const ttsSessionRef = useRef(0);
  const ttsStoppedSessionRef = useRef<number | null>(null);
  const streamDoneRef = useRef(true);
  const synthRef = useRef<SpeechSynthesis | null>(null);
  const nlsWsRef = useRef<WebSocket | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const chatAbortRef = useRef<AbortController | null>(null);
  const bargeInRef = useRef<() => void>(() => {});
  const draftKeyRef = useRef("");
  const draftRestoreRef = useRef(false);

  useEffect(() => {
    if (ttsWaitUntil === null) return;
    const timer = window.setInterval(() => setTtsWaitNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [ttsWaitUntil]);

  // ---- peer chat state (not rendered in UI) ----
  const [peerRooms, setPeerRooms] = useState<PeerRoom[]>([]);
  const [activePeer, setActivePeer] = useState<PeerRoom | null>(null);
  const [pendingMatches, setPendingMatches] = useState<PendingMatch[]>([]);
  const [cardPositions, setCardPositions] = useState<Record<number, { x: number; y: number }>>({});
  const [peerMessages, setPeerMessages] = useState<PeerMessage[]>([]);
  const [peerInput, setPeerInput] = useState("");
  const [peerConnected, setPeerConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const peerBottomRef = useRef<HTMLDivElement>(null);

  // ---- user identity / settings ----
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [myGender, setMyGender] = useState<"male" | "female" | null>(null);
  const [matchPref, setMatchPref] = useState<"male" | "female" | "both">("both");
  const userMenuRef = useRef<HTMLDivElement>(null);
  // ── effects ──

  useEffect(() => {
    const el = composerRef.current;
    if (!el) return;
    const update = () => setComposerHeight(Math.ceil(el.getBoundingClientRect().height));
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Keep the account label in sync with same-origin settings and other tabs.
  useEffect(() => {
    const hydrate = () => {
      setUsername(readStoredUsername());
      setHydrated(true);
    };
    const onStorage = (event: StorageEvent) => {
      if (!event.key || event.key === "chloe_user") hydrate();
    };
    hydrate();
    window.addEventListener("storage", onStorage);
    window.addEventListener("chloe-user-changed", hydrate);
    return () => {
      window.removeEventListener("storage", onStorage);
      window.removeEventListener("chloe-user-changed", hydrate);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (cancelled) return;
      let storedModel: ImageModelId = DEFAULT_IMAGE_MODEL;
      try {
        const stored = localStorage.getItem(IMAGE_MODEL_STORAGE_KEY);
        const option = FALLBACK_IMAGE_MODELS.find(model => model.id === stored);
        if (option) storedModel = option.id;
      } catch {
        // Keep the default when browser storage is unavailable.
      }
      setPreferredImageModel(storedModel);
    });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!hydrated || !username) return;
    let cancelled = false;
    apiFetch(`${API}/image-models`)
      .then(async response => {
        if (!response.ok) throw new Error("Image models unavailable");
        const data = await response.json() as { models?: { id?: unknown; label?: unknown; available?: unknown }[] };
        if (!Array.isArray(data.models)) throw new Error("Invalid image models");
        const options = data.models;
        return FALLBACK_IMAGE_MODELS.map(option => {
          const model = options.find(candidate => candidate && candidate.id === option.id);
          if (!model || typeof model.available !== "boolean" || typeof model.label !== "string") {
            throw new Error("Invalid image model");
          }
          return { ...option, label: model.label, available: model.available };
        });
      })
      .then(models => {
        if (cancelled) return;
        setImageModels(models);
      })
      .catch(() => {
        if (!cancelled) setImageModels(FALLBACK_IMAGE_MODELS);
      });
    return () => { cancelled = true; };
  }, [hydrated, username]);

  // Load all users
  useEffect(() => {
    // /users 仅 DEV_MODE 开放；prod 返 404，安静忽略
    apiFetch(`${API}/users`)
      .then((r) => r.ok ? r.json() : { users: [] })
      .then((d) => setAllUsers(d.users || []))
      .catch(() => {});
  }, []);

  // Load user settings
  useEffect(() => {
    if (!hydrated || !username) return;
    apiFetch(`${API}/user/settings`)
      .then((r) => r.json())
      .then((d) => {
        const s = d.settings || {};
        setMyGender(s.gender === "male" || s.gender === "female" ? s.gender : null);
        setMatchPref(
          ["male", "female", "both"].includes(s.match_pref) ? s.match_pref : "both",
        );
      })
      .catch(() => {});
  }, [username, hydrated]);

  // Close user menu on outside click
  useEffect(() => {
    if (!userMenuOpen) return;
    const onClick = (e: MouseEvent) => {
      if (userMenuRef.current && !userMenuRef.current.contains(e.target as Node)) {
        setUserMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", onClick);
    return () => window.removeEventListener("mousedown", onClick);
  }, [userMenuOpen]);

  // Load peer rooms
  const loadPeerRooms = useCallback(() => {
    apiFetch(`${API}/peer/rooms`)
      .then((r) => r.json())
      .then((d) => setPeerRooms(d.rooms || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!hydrated || !username) return;
    loadPeerRooms();
  }, [loadPeerRooms, hydrated, username]);

  // Init TTS
  useEffect(() => {
    synthRef.current = window.speechSynthesis;
  }, []);

  // Global mouseup: stop recording if mouse released outside the button
  useEffect(() => {
    if (!recording) return;
    const up = () => {
      asrSessionRef.current += 1;
      setRecording(false);
    };
    window.addEventListener("mouseup", up);
    window.addEventListener("touchend", up);
    return () => {
      window.removeEventListener("mouseup", up);
      window.removeEventListener("touchend", up);
    };
  }, [recording]);

  // HTTP-based voice recognition (one-shot)
  const mediaRecorderRef2 = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);

  const startNlsAsr = useCallback(async () => {
    const sessionId = ++asrSessionRef.current;
    const selectionVersion = getSelectionVersion();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (asrSessionRef.current !== sessionId) {
        stream.getTracks().forEach(t => t.stop());
        return;
      }
      const mr = new MediaRecorder(stream, { mimeType: 'audio/webm;codecs=opus' });
      mediaRecorderRef2.current = mr;
      audioChunksRef.current = [];
      mr.ondataavailable = (e) => { if (e.data.size > 0) audioChunksRef.current.push(e.data); };
      mr.onstop = async () => {
        stream.getTracks().forEach(t => t.stop());
        if (selectionVersion !== getSelectionVersion()) return;
        const blob = new Blob(audioChunksRef.current, { type: 'audio/webm' });
        if (blob.size < 100) { setVoiceText(""); return; }
        setVoiceText("识别中…");
        try {
          // Convert blob to base64
          const buf = await blob.arrayBuffer();
          const bytes = new Uint8Array(buf);
          let b64 = "";
          for (let i = 0; i < bytes.length; i++) b64 += String.fromCharCode(bytes[i]);
          const base64 = btoa(b64);
          const res = await apiFetch(`${API}/asr/recognize`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ audio: base64, format: "opus", sample_rate: 16000 }),
          });
          const data = await res.json();
          if (selectionVersion !== getSelectionVersion()) return;
          if (data.text) { setVoiceText(""); handleSendRef.current(data.text); }
          else { setVoiceText(data.error || "未识别到语音"); setTimeout(() => setVoiceText(""), 2000); }
        } catch {
          if (selectionVersion !== getSelectionVersion()) return;
          setVoiceText("识别失败"); setTimeout(() => setVoiceText(""), 2000);
        }
      };
      mr.start();
    } catch {
      if (asrSessionRef.current !== sessionId) return;
      setVoiceText("麦克风未授权");
      setTimeout(() => {
        if (asrSessionRef.current !== sessionId) return;
        asrSessionRef.current += 1;
        setRecording(false);
      }, 1000);
    }
  }, [getSelectionVersion]);

  const stopNlsAsr = useCallback(() => {
    asrSessionRef.current += 1;
    const mr = mediaRecorderRef2.current;
    if (mr && mr.state === 'recording') mr.stop();
  }, []);

  // Toggle recording (voice panel)
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (recording) { setVoiceText(""); bargeInRef.current(); startNlsAsr(); }
    else { stopNlsAsr(); }
  }, [recording, startNlsAsr, stopNlsAsr]);

  // 轻点录音：再点一下停止，识别后直接发送（不填进输入框）
  const inlineMrRef = useRef<MediaRecorder | null>(null);
  const inlineChunksRef = useRef<Blob[]>([]);
  const toggleInlineVoice = useCallback(async () => {
    const selectionVersion = getSelectionVersion();
    if (inlineRecording) {
      // Stop recording
      const mr = inlineMrRef.current;
      if (mr && mr.state === 'recording') mr.stop();
      setInlineRecording(false);
    } else {
      // Start recording
      bargeInRef.current();
      let stream: MediaStream | null = null;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        setMicNotice(null);
        if (selectionVersion !== getSelectionVersion()) {
          stream.getTracks().forEach(track => track.stop());
          return;
        }
        const mr = new MediaRecorder(stream, { mimeType: 'audio/webm;codecs=opus' });
        inlineMrRef.current = mr;
        inlineChunksRef.current = [];
        mr.ondataavailable = (e) => { if (e.data.size > 0) inlineChunksRef.current.push(e.data); };
        mr.onstop = async () => {
          stream?.getTracks().forEach(t => t.stop());
          if (selectionVersion !== getSelectionVersion()) return;
          const blob = new Blob(inlineChunksRef.current, { type: 'audio/webm' });
          if (blob.size < 100) return;
          try {
            const buf = await blob.arrayBuffer();
            const bytes = new Uint8Array(buf);
            let b64 = ""; for (let i = 0; i < bytes.length; i++) b64 += String.fromCharCode(bytes[i]);
            const res = await apiFetch(`${API}/asr/recognize`, {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ audio: btoa(b64), format: "opus", sample_rate: 16000 }),
            });
            const data = await res.json();
            if (selectionVersion !== getSelectionVersion()) return;
            if (res.status === 429 && "retry_after" in data) {
              setMicNotice(data.error);
              return;
            }
            if (data.text) handleSendRef.current(data.text);
          } catch (_) {}
        };
        mr.start();
        setInlineRecording(true);
      } catch (e) {
        stream?.getTracks().forEach(track => track.stop());
        const errorName = (e as { name?: string } | null)?.name;
        setMicNotice(errorName === "NotAllowedError" || errorName === "SecurityError"
          ? "没有麦克风权限，请在浏览器里允许使用麦克风"
          : "麦克风用不了");
      }
    }
  }, [inlineRecording, getSelectionVersion]);

  // ── 免提模式：朗读完自动录音，静音 1.5s 自动停 + 自动发 ──
  const startHandsFreeRecording = useCallback(async () => {
    if (!handsFreeRef.current || handsFreeRecRef.current) return;
    const selectionVersion = getSelectionVersion();
    const rec: { recorder: MediaRecorder | null; discard: boolean } = { recorder: null, discard: false };
    handsFreeRecRef.current = rec;
    let stream: MediaStream | null = null;
    let audioCtx: AudioContext | null = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      setMicNotice(null);
      if (rec.discard || selectionVersion !== getSelectionVersion() || !handsFreeRef.current) {
        stream.getTracks().forEach(track => track.stop());
        if (handsFreeRecRef.current === rec) handsFreeRecRef.current = null;
        return;
      }
      const mr = new MediaRecorder(stream, { mimeType: 'audio/webm;codecs=opus' });
      rec.recorder = mr;
      const chunks: Blob[] = [];
      mr.ondataavailable = (e) => { if (e.data.size > 0) chunks.push(e.data); };

      audioCtx = new AudioContext();
      const source = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 2048;
      source.connect(analyser);
      const buf = new Uint8Array(analyser.fftSize);
      const SILENCE_THRESHOLD = 0.015;
      const SILENCE_MS = 1500;
      const MAX_MS = 30000;
      let hasSpoken = false;
      let silenceSince = 0;
      const startedAt = Date.now();

      const tick = () => {
        if (mr.state !== 'recording') return;
        analyser.getByteTimeDomainData(buf);
        let sumSq = 0;
        for (let i = 0; i < buf.length; i++) {
          const v = (buf[i] - 128) / 128;
          sumSq += v * v;
        }
        const rms = Math.sqrt(sumSq / buf.length);
        const now = Date.now();
        if (rms > SILENCE_THRESHOLD) {
          hasSpoken = true;
          silenceSince = 0;
        } else if (hasSpoken && silenceSince === 0) {
          silenceSince = now;
        }
        if (hasSpoken && silenceSince && now - silenceSince > SILENCE_MS) { mr.stop(); return; }
        if (now - startedAt > MAX_MS) { mr.stop(); return; }
        if (!handsFreeRef.current) { mr.stop(); return; }
        requestAnimationFrame(tick);
      };

      mr.onstop = async () => {
        if (handsFreeRecRef.current === rec) handsFreeRecRef.current = null;
        stream?.getTracks().forEach(t => t.stop());
        audioCtx?.close().catch(() => {});
        if (rec.discard || selectionVersion !== getSelectionVersion() || !handsFreeRef.current) return;
        if (!hasSpoken) return;
        const blob = new Blob(chunks, { type: 'audio/webm' });
        if (blob.size < 100) return;
        try {
          const ab = await blob.arrayBuffer();
          const bytes = new Uint8Array(ab);
          let b64 = ""; for (let i = 0; i < bytes.length; i++) b64 += String.fromCharCode(bytes[i]);
          const res = await apiFetch(`${API}/asr/recognize`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ audio: btoa(b64), format: "opus", sample_rate: 16000 }),
          });
          const data = await res.json();
          if (selectionVersion !== getSelectionVersion() || !handsFreeRef.current) return;
          if (res.status === 429 && "retry_after" in data) {
            setHandsFree(false);
            setMicNotice(data.error.replace(/。$/, "") + "，免提已关闭");
            return;
          }
          if (data.text) handleSendRef.current(data.text);
        } catch (_) {}
      };

      mr.start();
      requestAnimationFrame(tick);
    } catch (e) {
      stream?.getTracks().forEach(track => track.stop());
      audioCtx?.close().catch(() => {});
      if (handsFreeRecRef.current === rec) handsFreeRecRef.current = null;
      setHandsFree(false);
      const errorName = (e as { name?: string } | null)?.name;
      setMicNotice((errorName === "NotAllowedError" || errorName === "SecurityError"
        ? "没有麦克风权限，请在浏览器里允许使用麦克风"
        : "麦克风用不了") + "，免提已关闭");
      if (errorName === "NotAllowedError" || errorName === "SecurityError" || errorName === "NotFoundError") {
        console.warn('[handsfree] mic error', e);
      } else {
        console.error('[handsfree] mic error', e);
      }
    }
  }, [getSelectionVersion]);

  const stopHandsFreeRecording = useCallback(({ discard }: { discard: boolean }) => {
    const rec = handsFreeRecRef.current;
    if (!rec) return;
    if (discard) rec.discard = true;
    if (!rec.recorder) {
      if (discard && handsFreeRecRef.current === rec) handsFreeRecRef.current = null;
      return;
    }
    if (rec.recorder.state === 'recording') {
      rec.recorder.stop();
      if (discard && handsFreeRecRef.current === rec) handsFreeRecRef.current = null;
    }
  }, []);

  // ── 流式 TTS 队列：按句送合成、顺序播放，**预取下一句消除句间空隙** ──
  // 私聊原文仅进入 POST 请求体；<audio> 用一次性票据保留流式播放。
  const getTtsAudioPool = useCallback((): TtsAudioSlot[] => {
    if (!ttsAudioPoolRef.current) {
      // The only audio creation site: one pool of two elements for this component's lifetime.
      ttsAudioPoolRef.current = Array.from({ length: 2 }, () => {
        const audio = document.createElement("audio");
        audio.preload = "auto";
        return { audio, owner: null, unlocked: false, primeAttempt: null };
      });
    }
    return ttsAudioPoolRef.current;
  }, []);

  const primeTtsAudio = useCallback(() => {
    const silentSrc = getSilentTtsWavUri();
    for (const slot of getTtsAudioPool()) {
      if (slot.owner || slot.unlocked || slot.primeAttempt) continue;
      const attempt = {};
      slot.primeAttempt = attempt;
      slot.audio.src = silentSrc;
      const finish = (error?: unknown) => {
        if (slot.primeAttempt !== attempt) return;
        if (!error || !(typeof error === "object" && error !== null && "name" in error && error.name === "NotAllowedError")) {
          slot.unlocked = true;
        }
        slot.primeAttempt = null;
        if (!slot.owner && slot.audio.getAttribute("src") === silentSrc) {
          slot.audio.pause();
          slot.audio.removeAttribute("src");
          slot.audio.load();
        }
      };
      try {
        // This call must happen synchronously in the gesture, before any ticket request.
        Promise.resolve(slot.audio.play()).then(() => finish(), finish);
      } catch (error) {
        finish(error);
      }
    }
  }, [getTtsAudioPool]);

  const releaseTtsAudio = useCallback((prepared: PreparedTtsAudio) => {
    prepared.cancelled = true;
    prepared.controller.abort();
    prepared.listeners?.abort();
    prepared.listeners = null;
    const { slot } = prepared;
    if (slot.owner !== prepared) return;
    slot.owner = null;
    slot.audio.pause();
    slot.audio.removeAttribute("src");
    slot.audio.load();
  }, []);

  const mkTtsAudio = useCallback((text: string): PreparedTtsAudio | null => {
    const slot = getTtsAudioPool().find(candidate => !candidate.owner);
    if (!slot) return null;
    // A real sentence takes over a priming element only after silencing and clearing it.
    slot.audio.pause();
    slot.audio.removeAttribute("src");
    slot.audio.load();
    const controller = new AbortController();
    const session = ttsSessionRef.current;
    const prepared: PreparedTtsAudio = {
      text, slot, audio: slot.audio, session, ready: Promise.resolve(false),
      controller, listeners: null, cancelled: false, waitingUntil: null, ticketExpiresAt: null,
    };
    slot.owner = prepared;
    const canUse = () => slot.owner === prepared && !prepared.cancelled
      && !controller.signal.aborted && session === ttsSessionRef.current;
    prepared.ready = (async () => {
      try {
        const ticket = await requestTtsTicket({
          text: text.slice(0, 300),
          signal: controller.signal,
          backoff: ttsBackoffRef.current,
          isStale: () => !canUse(),
          onWait: until => {
            prepared.waitingUntil = until;
            if (ttsCurrentRef.current === prepared) {
              setTtsWaitNow(Date.now());
              setTtsWaitUntil(until);
            }
          },
          onWaitEnd: () => {
            prepared.waitingUntil = null;
            if (ttsCurrentRef.current === prepared) setTtsWaitUntil(null);
          },
        });
        if (!canUse() || !ticket) return false;
        slot.audio.src = `${API}/tts/stream?ticket=${encodeURIComponent(ticket.ticket)}`;
        prepared.ticketExpiresAt = Date.now() + ticket.expiresInMs;
        if (!canUse()) return false;
        slot.audio.load();
        return true;
      } catch {
        return false;
      }
    })();
    return prepared;
  }, [getTtsAudioPool]);

  // 当前句正在播时，把队头那句的音频提前 fetch 好，下一句结束时立刻接上
  const tryPrefetch = useCallback(() => {
    if (!ttsPlayingRef.current) return;
    if (ttsPreloadRef.current) return;
    const next = ttsQueueRef.current[0];
    if (!next) return;
    const prepared = mkTtsAudio(next);
    if (!prepared) return;
    ttsQueueRef.current.shift();
    ttsPreloadRef.current = prepared;
  }, [mkTtsAudio]);

  const finishCurrentTts = useCallback((prepared: PreparedTtsAudio) => {
    if (ttsCurrentRef.current !== prepared || prepared.slot.owner !== prepared || prepared.cancelled) return;
    ttsCurrentRef.current = null;
    ttsPlayingRef.current = false;
    setTtsPlaybackBlocked(false);
    setTtsWaitUntil(null);
    releaseTtsAudio(prepared);
    playNextInQueueRef.current();
  }, [releaseTtsAudio]);

  const playPreparedTts = useCallback((prepared: PreparedTtsAudio) => {
    if (ttsCurrentRef.current !== prepared || prepared.slot.owner !== prepared || prepared.cancelled) return;
    if (prepared.controller.signal.aborted || prepared.session !== ttsSessionRef.current) {
      finishCurrentTts(prepared);
      return;
    }
    if (!prepared.listeners) {
      // The ticket src is already installed; these listeners belong only to this sentence.
      const listeners = new AbortController();
      prepared.listeners = listeners;
      prepared.audio.addEventListener("ended", () => finishCurrentTts(prepared), { signal: listeners.signal });
      prepared.audio.addEventListener("error", () => finishCurrentTts(prepared), { signal: listeners.signal });
    }
    let playback: Promise<void>;
    try {
      playback = prepared.audio.play();
    } catch (error) {
      playback = Promise.reject(error);
    }
    void playback.then(() => {
      if (ttsCurrentRef.current === prepared && prepared.slot.owner === prepared && !prepared.cancelled) {
        prepared.slot.unlocked = true;
      }
    }).catch(error => {
      if (ttsCurrentRef.current !== prepared || prepared.slot.owner !== prepared || prepared.cancelled) return;
      if (error && typeof error === "object" && "name" in error && error.name === "NotAllowedError"
        && prepared.session === ttsSessionRef.current) {
        setTtsPlaybackBlocked(true);
      } else {
        finishCurrentTts(prepared);
      }
    });
  }, [finishCurrentTts]);

  const playNextInQueue = useCallback(() => {
    if (ttsPlayingRef.current) return;

    // 优先用已预取的，否则现 fetch
    let prepared = ttsPreloadRef.current;
    ttsPreloadRef.current = null;
    if (prepared && isTicketStale(prepared)) {
      releaseTtsAudio(prepared);
      ttsQueueRef.current.unshift(prepared.text);
      prepared = null;
    }
    if (!prepared) {
      const next = ttsQueueRef.current[0];
      if (!next) {
        setSpeakingMessageId(null);
        if (streamDoneRef.current && handsFreeRef.current) {
          startHandsFreeRecording();
        }
        return;
      }
      prepared = mkTtsAudio(next);
      if (!prepared) return;
      ttsQueueRef.current.shift();
    }

    ttsPlayingRef.current = true;
    ttsCurrentRef.current = prepared;
    if (prepared.waitingUntil !== null) setTtsWaitNow(Date.now());
    setTtsWaitUntil(prepared.waitingUntil);
    // 立刻把"再下一句"也预取，与当前播放重叠
    tryPrefetch();
    prepared.ready.then(ready => {
      if (ttsCurrentRef.current !== prepared || prepared.slot.owner !== prepared || prepared.cancelled) return;
      if (!ready) { finishCurrentTts(prepared); return; }
      playPreparedTts(prepared);
    }).catch(() => finishCurrentTts(prepared));
  }, [startHandsFreeRecording, mkTtsAudio, tryPrefetch, finishCurrentTts, playPreparedTts, releaseTtsAudio]);

  useEffect(() => {
    playNextInQueueRef.current = playNextInQueue;
  }, [playNextInQueue]);

  // ── TTS 文本归一化：日期/时间/数字范围转成可读的中文 ──
  // CosyVoice 默认会把 "4.3" 念成"四点三"（小数），把 "780–2380" 念成"七百八十—两千三百八十"
  // 拼读出来的句子不像人话。在送 TTS 前把这些模式改写成口播友好的写法。
  // 屏幕上的文字保持原样（"4.3–4.5"看着像日期就够了），只改语音那一路。
  const normalizeForTTS = useCallback((text: string): string => {
    let s = text;
    // 日期范围 "M.D–M.D" 改为 "M月D日到M月D日"
    // 月份/日期 alternation 必须长串在前（JS 正则不是 longest-match，先匹配先决定），
    // 否则 "5.15" 会被吃成 "5月1日" + 残留 "5"
    s = s.replace(
      /(1[0-2]|[1-9])\.(3[01]|[12]\d|[1-9])\s*[–—~\-]\s*(1[0-2]|[1-9])\.(3[01]|[12]\d|[1-9])/g,
      "$1月$2日到$3月$4日",
    );
    // 单个 "M.D" 极容易和小数 (3.14 / 版本号 / 4.5 分钟) 撞，删除该规则
    // 范围形式 "M.D–M.D" 因为有 "–" 锚定，是唯一安全的日期模式
    // 时间范围 "HH:MM–HH:MM" 改为 "HH点MM分到HH点MM分"
    s = s.replace(
      /(\d{1,2}):(\d{2})\s*[–—~\-]\s*(\d{1,2}):(\d{2})/g,
      "$1点$2分到$3点$4分",
    );
    // 单个时间 "HH:MM" 改为 "HH点MM分"
    s = s.replace(/(\d{1,2}):(\d{2})(?!\d)/g, "$1点$2分");
    // 纯数字范围 "780–2380" 改为 "780到2380"（仅 unicode 长划线，避开 "-1" 之类）
    s = s.replace(/(\d+(?:\.\d+)?)\s*[–—~]\s*(\d+(?:\.\d+)?)/g, "$1到$2");
    // 剥掉打勾/项目符号/箭头/markdown 标记——CosyVoice 会念出 "白色重复选中标记" 这种 Unicode 名字
    // 打勾、叉号、箭头、项目符号以及 **加粗** 标记，全部当作没出现
    s = s.replace(/[✅✓☑❌✖✗✘❎✨✳✴⚠⚫]/g, "");
    s = s.replace(/[\u2192←↑↓⇒⇐⇑⇓➡]/g, "，");
    s = s.replace(/[•▪▫◆◇★☆●○■□·]/g, "");
    s = s.replace(/\*\*(.+?)\*\*/g, "$1").replace(/\*(.+?)\*/g, "$1");
    s = s.replace(/`([^`]+)`/g, "$1");
    // 兜底：剥掉其他 BMP 外的 emoji 区段（杂项符号、表情、交通、补充符号等）
    s = s.replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu, "");
    // 连续空白与多余逗号收敛
    s = s.replace(/，{2,}/g, "，").replace(/\s{2,}/g, " ").trim();
    return s;
  }, []);

  const enqueueSpeech = useCallback((text: string, sessionId: number) => {
    if (!voiceOn) return;
    if (sessionId !== ttsSessionRef.current) return;
    if (ttsStoppedSessionRef.current === sessionId) return;
    const t = normalizeForTTS(text.trim());
    if (!t) return;
    ttsQueueRef.current.push(t);
    if (ttsPlayingRef.current) {
      tryPrefetch();  // 与当前播放重叠 fetch
    } else {
      playNextInQueue();
    }
  }, [voiceOn, playNextInQueue, tryPrefetch, normalizeForTTS]);

  const clearTtsQueue = useCallback(() => {
    ttsQueueRef.current = [];
    const current = ttsCurrentRef.current;
    const preload = ttsPreloadRef.current;
    ttsCurrentRef.current = null;
    ttsPreloadRef.current = null;
    ttsPlayingRef.current = false;
    setTtsPlaybackBlocked(false);
    setTtsWaitUntil(null);
    if (current) releaseTtsAudio(current);
    if (preload) releaseTtsAudio(preload);
    // A click that clears the queue may have just primed an otherwise idle slot: stop the silent
    // audio but keep primeAttempt so finish() still classifies the resulting AbortError as unlocked (spec 3.2).
    for (const slot of ttsAudioPoolRef.current ? getTtsAudioPool() : []) {
      if (slot.owner || !slot.primeAttempt) continue;
      slot.audio.pause();
      slot.audio.removeAttribute("src");
      slot.audio.load();
    }
    setSpeakingMessageId(null);
  }, [releaseTtsAudio, getTtsAudioPool]);

  // 用户显式停止（不听了 / 关朗读）：同一条流式回复的后续分句不再入队；
  // 若打断的是正在进行的朗读且流已结束、免提开着，补一次开麦，免提循环不能因此停住。
  const stopTtsByUser = useCallback(() => {
    const wasPlaying = ttsPlayingRef.current;
    ttsStoppedSessionRef.current = ttsSessionRef.current;
    clearTtsQueue();
    if (wasPlaying && streamDoneRef.current && handsFreeRef.current) startHandsFreeRecording();
  }, [clearTtsQueue, startHandsFreeRecording]);

  const resumeBlockedTts = useCallback(() => {
    const current = ttsCurrentRef.current;
    if (!current || !ttsPlaybackBlocked) return;
    const preload = ttsPreloadRef.current;
    if (preload && !preload.slot.unlocked) {
      ttsPreloadRef.current = null;
      ttsQueueRef.current.unshift(preload.text);
      releaseTtsAudio(preload);
    }
    if (isTicketStale(current)) {
      ttsCurrentRef.current = null;
      ttsPlayingRef.current = false;
      const remainingPreload = ttsPreloadRef.current;
      if (remainingPreload) {
        ttsPreloadRef.current = null;
        ttsQueueRef.current.unshift(remainingPreload.text);
        releaseTtsAudio(remainingPreload);
      }
      ttsQueueRef.current.unshift(current.text);
      releaseTtsAudio(current);
      primeTtsAudio();
      setTtsPlaybackBlocked(false);
      playNextInQueue();
      return;
    }
    primeTtsAudio();
    // Replay this ticket directly in the same gesture; do not fetch or load it again.
    playPreparedTts(current);
    setTtsPlaybackBlocked(false);
    tryPrefetch();
  }, [ttsPlaybackBlocked, releaseTtsAudio, primeTtsAudio, playPreparedTts, tryPrefetch, playNextInQueue]);

  useEffect(() => {
    const onGesture = () => {
      if (voiceOn && ttsAudioPoolRef.current?.some(slot => !slot.owner && !slot.unlocked && !slot.primeAttempt)) {
        primeTtsAudio();
      }
    };
    document.addEventListener("click", onGesture, true);
    document.addEventListener("keydown", onGesture, true);
    document.addEventListener("touchend", onGesture, true);
    return () => {
      document.removeEventListener("click", onGesture, true);
      document.removeEventListener("keydown", onGesture, true);
      document.removeEventListener("touchend", onGesture, true);
    };
  }, [voiceOn, primeTtsAudio]);

  // keep handsFreeRef in sync with state for closures that capture once
  useEffect(() => { handsFreeRef.current = handsFree; }, [handsFree]);

  // A changed account or page unmount must not leave an old stream/voice session active.
  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (cancelled) return;
      setIsLoading(false);
      setInput("");
      setPendingImage(null);
      setImageMode(false);
      setReferenceImages(null);
      setAspectRatio("1:1");
      setIsReadingImage(false);
      setIsReadingReferences(false);
      setReferenceUploadError("");
      setHandsFree(false);
      setRecording(false);
      setInlineRecording(false);
    });
    return () => {
      cancelled = true;
      chatAbortRef.current?.abort();
      chatAbortRef.current = null;
      imageReaderRef.current?.abort();
      imageReaderRef.current = null;
      referenceReadControllerRef.current?.abort();
      referenceReadControllerRef.current = null;
      asrSessionRef.current += 1;
      handsFreeRef.current = false;
      clearTtsQueue();
      for (const recorder of [mediaRecorderRef2.current, inlineMrRef.current]) {
        if (recorder?.state === "recording") recorder.stop();
      }
    };
  }, [username, clearTtsQueue]);

  useEffect(() => {
    if (!hydrated || !username) return;
    const conversationId = currentConversation?.id ?? "";
    const key = draftKey(username, conversationId);
    if (!key) {
      draftKeyRef.current = "";
      return;
    }
    if (draftKeyRef.current === key) return;
    draftKeyRef.current = key;
    let stored = "";
    try { stored = loadDraft(window.localStorage, username, conversationId); } catch { stored = ""; }
    draftRestoreRef.current = true;
    setInput(stored);
    window.requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (!el) return;
      el.style.height = "auto";
      el.style.height = Math.min(el.scrollHeight, 120) + "px";
    });
  }, [hydrated, username, currentConversation?.id]);

  useEffect(() => {
    if (!hydrated || !username) return;
    if (draftRestoreRef.current) {
      draftRestoreRef.current = false;
      return;
    }
    if (!input) return;
    const conversationId = currentConversation?.id ?? "";
    const key = draftKey(username, conversationId);
    if (!key || key !== draftKeyRef.current) return;
    try { saveDraft(window.localStorage, username, conversationId, input); } catch { /* 存储异常不影响输入 */ }
  }, [input, hydrated, username, currentConversation?.id]);

  useEffect(() => {
    const container = peerBottomRef.current?.parentElement;
    if (!container) return;
    const onScroll = () => {
      const dist = container.scrollHeight - container.scrollTop - container.clientHeight;
      peerWasNearBottomRef.current = dist < 100;
    };
    onScroll();
    container.addEventListener("scroll", onScroll, { passive: true });
    return () => container.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    if (peerWasNearBottomRef.current) {
      peerBottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [peerMessages]);

  // ── callbacks / handlers ──

  const saveUserSettings = useCallback(
    (gender: "male" | "female" | null, pref: "male" | "female" | "both") => {
      apiFetch(`${API}/user/settings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gender, match_pref: pref }),
      }).catch(() => {});
    },
    [],
  );

  const removeCard = useCallback((id: number) => {
    setPendingMatches((prev) => prev.filter((p) => p.id !== id));
    setCardPositions((prev) => {
      const n = { ...prev };
      delete n[id];
      return n;
    });
  }, []);

  const handleCardExpire = useCallback(
    (id: number) => {
      apiFetch(`${API}/match/pending/${id}/seen`, { method: "POST" }).catch(() => {});
      removeCard(id);
    },
    [removeCard],
  );

  const handleAcceptCard = useCallback(
    async (match: PendingMatch) => {
      apiFetch(`${API}/match/pending/${match.id}/seen`, { method: "POST" }).catch(() => {});
      try {
        await apiFetch(`${API}/match/response`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            peer: match.peer_username,
            response: "accept",
          }),
        });
        loadPeerRooms();
      } catch {
        // ignore
      }
      removeCard(match.id);
    },
    [loadPeerRooms, removeCard],
  );

  const handleSkipCard = useCallback(
    (id: number) => {
      apiFetch(`${API}/match/pending/${id}/seen`, { method: "POST" }).catch(() => {});
      removeCard(id);
    },
    [removeCard],
  );

  // ── chat actions ──

  const handleDeleteMessage = useCallback(async (id: string, dbId?: number) => {
    if (!(await confirm({ body: "删除这条消息？此操作不可恢复。", confirmLabel: "删除", danger: true }))) return;
    setMessages((prev) => prev.filter((m) => m.id !== id));
    if (dbId) {
      await apiFetch(`${API}/message/${dbId}`, { method: "DELETE" }).catch(() => {});
    }
  }, [confirm, setMessages]);

  // 搜索类回复："帮我读" — 把搁置的 tip 文本送进 TTS 队列开始播放
  // 用户显式点击就是想听；即使朗读关闭也自动开启并播放（绕开 enqueueSpeech 的 voiceOn 守卫）
  const handleConfirmTts = useCallback((id: string, text: string) => {
    stopHandsFreeRecording({ discard: true });
    clearTtsQueue();
    primeTtsAudio();
    if (!voiceOn) {
      ttsStoppedSessionRef.current = null;
      setVoiceOn(true);
    }
    ttsSessionRef.current += 1;
    if (!chatAbortRef.current) streamDoneRef.current = true;
    const t = normalizeForTTS(text.trim());
    if (t) {
      ttsQueueRef.current.push(t);
      playNextInQueue();
    }
    setMessages((prev) => prev.map((m) => (m.id === id ? { ...m, pendingTtsText: undefined } : m)));
  }, [normalizeForTTS, playNextInQueue, voiceOn, setMessages, primeTtsAudio, clearTtsQueue, stopHandsFreeRecording]);

  // 搜索类回复："不用" — 直接清掉 pending 文本
  const handleDeclineTts = useCallback((id: string) => {
    setMessages((prev) => prev.map((m) => (m.id === id ? { ...m, pendingTtsText: undefined } : m)));
  }, [setMessages]);

  // 消息行"朗读" — 只读这一条，不打开后续回复的自动朗读。
  const handleSpeakMessage = useCallback((id: string, text: string) => {
    stopHandsFreeRecording({ discard: true });
    clearTtsQueue();
    primeTtsAudio();
    ttsStoppedSessionRef.current = null;
    ttsSessionRef.current += 1;
    if (!chatAbortRef.current) streamDoneRef.current = true;
    const chunks = splitTtsChunks(stripMessageMarkdown(text)).map(normalizeForTTS).filter(Boolean);
    if (!chunks.length) return;
    ttsQueueRef.current.push(...chunks);
    setSpeakingMessageId(id);
    playNextInQueue();
  }, [stopHandsFreeRecording, clearTtsQueue, primeTtsAudio, normalizeForTTS, playNextInQueue]);

  const handleClearChat = async () => {
    if (!(await confirm({ body: "清空当前聊天界面？（历史记录仍保留）", confirmLabel: "清空", danger: false }))) return;
    setMessages([]);
  };

  const conversationLocked = isLoading || recording || inlineRecording || handsFree;
  const pendingLocalWatchAlerts = localWatchInbox.owner === username ? localWatchInbox.alerts : [];
  const localWatchNotices = pendingLocalWatchAlerts.filter((alert, index, alerts) =>
    alerts.findIndex(item => item.conversation_id === alert.conversation_id) === index);
  const pendingStudioNotices = studioInbox.owner === username ? studioInbox.notices : [];
  const studioNotices = pendingStudioNotices.filter((notice, index, notices) =>
    notice.conversation_id !== currentConversation?.id
      && notices.findIndex(item => item.conversation_id === notice.conversation_id) === index);

  useEffect(() => {
    if (!hydrated || !username) return;
    let mounted = true;
    let iframeVisible = true;
    const governor = typeof createPollGovernor !== "undefined"
      ? createPollGovernor(10_000, 1500)
      : (() => {
          let lastCatchup = null as number | null;
          const isVisible = (env: { docHidden: boolean; iframeVisible: boolean }) => !env.docHidden && env.iframeVisible;
          return {
            shouldTick: (env: { docHidden: boolean; iframeVisible: boolean }) => isVisible(env),
            onVisibilityChange: (
              prev: { docHidden: boolean; iframeVisible: boolean; nowMs: number },
              next: { docHidden: boolean; iframeVisible: boolean; nowMs: number },
            ) => {
              const becameVisible = !isVisible(prev) && isVisible(next);
              if (becameVisible && (lastCatchup === null || next.nowMs - lastCatchup >= 1500)) {
                lastCatchup = next.nowMs;
                return { shouldCatchUp: true, keepAliveMounted: true };
              }
              return { shouldCatchUp: false, keepAliveMounted: true };
            },
          };
        })();
    const currentEnv = () => ({
      docHidden: document.hidden,
      iframeVisible,
      nowMs: Date.now(),
    });
    let previousEnv = currentEnv();
    const poller = createLocalWatchPoller({
      isVisible: () => mounted && readStoredUsername() === username && document.visibilityState === "visible" && iframeVisible,
      fetchPage: async (after, signal) => {
        const response = await apiFetch(`${API}/local-watch/alerts?after=${after}`, { signal, cache: "no-store" });
        return { status: response.status, alerts: response.ok ? await response.json() as LocalWatchAlert[] : [] };
      },
      onAlerts: alerts => {
        if (!mounted || readStoredUsername() !== username) return;
        // Keep alerts while a reply or a conversation load is in progress.
        // Their cursor can advance without losing delivery to the current list.
        setLocalWatchInbox(previous => {
          const existing = previous.owner === username ? previous.alerts : [];
          return { owner: username, alerts: [...existing, ...alerts.filter(alert => !existing.some(item => item.id === alert.id))] };
        });
        void refreshList();
        if (localWatchNotificationsEnabled(username) && "Notification" in window && Notification.permission === "granted") {
          for (const alert of alerts) {
            try {
              const notification = new Notification("Chloe · 本机提醒", { body: alert.summary, tag: `chloe-local-watch-${alert.id}` });
              notification.onclick = () => { window.focus(); notification.close(); };
            } catch { /* The saved chat alert remains available if notifications are unsupported. */ }
          }
        }
      },
    });
    const applyVisibility = () => {
      const next = currentEnv();
      const transition = governor.onVisibilityChange(previousEnv, next);
      previousEnv = next;
      if (!governor.shouldTick(next)) {
        poller.pause();
        return;
      }
      if (transition.shouldCatchUp) void poller.tick();
    };
    const onVisibility = () => {
      applyVisibility();
    };
    const onEmbedVisibility = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.data?.type !== (typeof EMBED_VISIBILITY_EVENT !== "undefined" ? EMBED_VISIBILITY_EVENT : "chloe:embed-visibility")) return;
      if (typeof event.data.visible !== "boolean") return;
      iframeVisible = event.data.visible;
      applyVisibility();
    };
    if (governor.shouldTick(currentEnv())) void poller.tick();
    else poller.pause();
    const timer = window.setInterval(() => {
      const next = currentEnv();
      if (!governor.shouldTick(next)) {
        poller.pause();
        return;
      }
      void poller.tick();
    }, 10_000);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("message", onEmbedVisibility);
    return () => {
      mounted = false;
      poller.dispose();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("message", onEmbedVisibility);
    };
  }, [hydrated, username, refreshList]);

  useEffect(() => {
    const conversationId = currentConversation?.id;
    if (!conversationId || conversationLocked || conversationLoading || localWatchInbox.owner !== username) return;
    const alerts = localWatchInbox.alerts.filter(alert => alert.conversation_id === conversationId);
    if (!alerts.length) return;
    const selectionVersion = getSelectionVersion();
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (cancelled || chatAbortRef.current || readStoredUsername() !== username || selectionVersion !== getSelectionVersion()) return;
      setMessages(previous => appendLocalWatchMessages(previous, alerts, conversationId, false));
      setLocalWatchInbox(previous => previous.owner === username
        ? { ...previous, alerts: previous.alerts.filter(alert => !alerts.some(item => item.id === alert.id)) } : previous);
    });
    return () => { cancelled = true; };
  }, [localWatchInbox, currentConversation?.id, conversationLocked, conversationLoading, username, getSelectionVersion, setMessages]);
  useEffect(() => {
    if (!hydrated || !username || !studioAllowed) return;
    let mounted = true;
    let iframeVisible = true;
    const governor = typeof createPollGovernor !== "undefined"
      ? createPollGovernor(10_000, 1500)
      : (() => {
          let lastCatchup = null as number | null;
          const isVisible = (env: { docHidden: boolean; iframeVisible: boolean }) => !env.docHidden && env.iframeVisible;
          return {
            shouldTick: (env: { docHidden: boolean; iframeVisible: boolean }) => isVisible(env),
            onVisibilityChange: (
              prev: { docHidden: boolean; iframeVisible: boolean; nowMs: number },
              next: { docHidden: boolean; iframeVisible: boolean; nowMs: number },
            ) => {
              const becameVisible = !isVisible(prev) && isVisible(next);
              if (becameVisible && (lastCatchup === null || next.nowMs - lastCatchup >= 1500)) {
                lastCatchup = next.nowMs;
                return { shouldCatchUp: true, keepAliveMounted: true };
              }
              return { shouldCatchUp: false, keepAliveMounted: true };
            },
          };
        })();
    const currentEnv = () => ({
      docHidden: document.hidden,
      iframeVisible,
      nowMs: Date.now(),
    });
    let previousEnv = currentEnv();
    const poller = createStudioNoticePoller({
      isVisible: () => mounted && readStoredUsername() === username && document.visibilityState === "visible" && iframeVisible,
      fetchPage: async (after, signal) => {
        const response = await apiFetch(`${API}/studio/notices?after=${after}`, { signal, cache: "no-store" });
        return { status: response.status, notices: response.ok ? await response.json() as StudioNotice[] : [] };
      },
      onNotices: notices => {
        if (!mounted || readStoredUsername() !== username) return;
        setStudioInbox(previous => {
          const existing = previous.owner === username ? previous.notices : [];
          return { owner: username, notices: [...existing, ...notices.filter(notice => !existing.some(item => item.id === notice.id))] };
        });
        void refreshList();
        if (localWatchNotificationsEnabled(username) && "Notification" in window && Notification.permission === "granted") {
          for (const notice of notices) {
            try {
              const notification = new Notification("Chloe · 工作室提醒", { body: notice.summary, tag: `chloe-studio-${notice.id}` });
              notification.onclick = () => { window.focus(); notification.close(); };
            } catch { /* The saved chat notice remains available without system notifications. */ }
          }
        }
      },
    });
    const applyVisibility = () => {
      const next = currentEnv();
      const transition = governor.onVisibilityChange(previousEnv, next);
      previousEnv = next;
      if (!governor.shouldTick(next)) {
        poller.pause();
        return;
      }
      if (transition.shouldCatchUp) void poller.tick();
    };
    const onVisibility = () => {
      applyVisibility();
    };
    const onEmbedVisibility = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.data?.type !== (typeof EMBED_VISIBILITY_EVENT !== "undefined" ? EMBED_VISIBILITY_EVENT : "chloe:embed-visibility")) return;
      if (typeof event.data.visible !== "boolean") return;
      iframeVisible = event.data.visible;
      applyVisibility();
    };
    if (governor.shouldTick(currentEnv())) void poller.tick();
    else poller.pause();
    const timer = window.setInterval(() => {
      const next = currentEnv();
      if (!governor.shouldTick(next)) {
        poller.pause();
        return;
      }
      void poller.tick();
    }, 10_000);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("message", onEmbedVisibility);
    return () => {
      mounted = false;
      poller.dispose();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("message", onEmbedVisibility);
    };
  }, [hydrated, username, refreshList, studioAllowed]);

  useEffect(() => {
    const conversationId = currentConversation?.id;
    if (!conversationId || conversationLocked || conversationLoading || studioInbox.owner !== username) return;
    const notices = studioInbox.notices.filter(notice => notice.conversation_id === conversationId);
    if (!notices.length) return;
    const selectionVersion = getSelectionVersion();
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (cancelled || chatAbortRef.current || readStoredUsername() !== username || selectionVersion !== getSelectionVersion()) return;
      setMessages(previous => mergeStudioNotices(previous, notices, conversationId));
      setStudioInbox(previous => previous.owner === username
        ? { ...previous, notices: previous.notices.filter(notice => !notices.some(item => item.id === notice.id)) } : previous);
    });
    return () => { cancelled = true; };
  }, [studioInbox, currentConversation?.id, conversationLocked, conversationLoading, username, getSelectionVersion, setMessages]);
  const selectedReferenceImages = useMemo(() => (
    referenceImages?.owner === username && referenceImages.conversationId === currentConversation?.id
      ? referenceImages.images : EMPTY_REFERENCE_IMAGES
  ), [referenceImages, username, currentConversation?.id]);
  const selectedReferenceImagePaths = useMemo(() => selectedReferenceImages.map(image => image.source.image_path ?? `local:${image.id}`), [selectedReferenceImages]);
  const hasReferenceImages = selectedReferenceImages.length > 0;

  const resetConversationPresentation = () => {
    clearTtsQueue();
    asrSessionRef.current += 1;
    setInput("");
    setPendingImage(null);
    imageReaderRef.current?.abort();
    imageReaderRef.current = null;
    setIsReadingImage(false);
    referenceReadControllerRef.current?.abort();
    referenceReadControllerRef.current = null;
    setIsReadingReferences(false);
    setReferenceUploadError("");
    setImageMode(false);
    setReferenceImages(null);
    setAspectRatio("1:1");
    setVoiceText("");
    setCollapsed({});
  };

  const handleNewChat = async () => {
    if (conversationLocked || conversationLoading) return;
    resetConversationPresentation();
    await createConversation();
    focusChatInput();
  };

  const startChatOpener = () => {
    if (conversationLocked || conversationLoading || !currentConversation || imageMode || hasReferenceImages || !!input.trim()) return;
    composeSongSection("聊聊今天");
  };
  const startDrawOpener = () => {
    if (pendingImage || isReadingImage || isReadingReferences || conversationLocked || conversationLoading || !currentConversation || imageMode || hasReferenceImages) return;
    setImageMode(true);
    requestAnimationFrame(() => textareaRef.current?.focus());
  };
  const startPhotoOpener = () => {
    if (imageMode || hasReferenceImages || isReadingImage || isReadingReferences || isLoading || conversationLoading || !currentConversation) return;
    fileInputRef.current?.click();
  };

  const handleSelectConversation = async (id: string) => {
    if (conversationLocked || conversationLoading || id === currentConversation?.id) return;
    resetConversationPresentation();
    await selectConversation(id);
  };

  const handleDeleteConversation = async (id: string) => {
    if (conversationLocked || conversationLoading) return;
    if (!(await confirm({ body: "删除这段对话及其中的消息？其他对话和分身设定会保留。此操作不可恢复。", confirmLabel: "删除", danger: true }))) return;
    if (conversationLocked || conversationLoading) return;
    resetConversationPresentation();
    await deleteConversation(id);
  };

  const handleSelectReferenceImageNative = useCallback((imageUrl: string) => {
    if (conversationLocked || chatAbortRef.current || conversationLoading || !currentConversation || pendingImage || isReadingImage || referenceReadControllerRef.current) return;
    const imagePath = generatedImagePath(imageUrl);
    if (!imagePath || !messages.some(message => message.role === "assistant" && generatedImagePath(message.imageUrl) === imagePath)) return;
    setReferenceImages(previous => {
      const selected = previous?.owner === username && previous.conversationId === currentConversation.id ? previous.images : [];
      if (selected.some(image => image.source.image_path === imagePath) || selected.length >= 3) return previous;
      return { images: [...selected, { id: imagePath, source: { image_path: imagePath } }], owner: username, conversationId: currentConversation.id };
    });
    setReferenceUploadError("");
    setImageMode(false);
    // The image preview may have just closed its native modal dialog.
    requestAnimationFrame(focusChatInput);
  }, [conversationLocked, conversationLoading, currentConversation, pendingImage, isReadingImage, messages, username, focusChatInput]);
  const handleSelectReferenceImage = useCallback((imageUrl: string) => {
    handleSelectReferenceImageRef.current(imageUrl);
  }, []);
  useEffect(() => {
    handleSelectReferenceImageRef.current = handleSelectReferenceImageNative;
  }, [handleSelectReferenceImageNative]);

  const clearReferenceImages = () => {
    if (conversationLocked || conversationLoading || isReadingReferences) return;
    setReferenceImages(null);
    setReferenceUploadError("");
    requestAnimationFrame(focusChatInput);
  };

  const removeReferenceImage = (id: string) => {
    if (conversationLocked || conversationLoading || isReadingReferences) return;
    setReferenceImages(previous => {
      if (!previous || previous.owner !== username || previous.conversationId !== currentConversation?.id) return previous;
      const images = previous.images.filter(image => image.id !== id);
      return images.length ? { ...previous, images } : null;
    });
    setReferenceUploadError("");
    requestAnimationFrame(focusChatInput);
  };

  const moveReferenceImage = (id: string, direction: -1 | 1) => {
    if (conversationLocked || conversationLoading || isReadingReferences) return;
    setReferenceImages(previous => {
      if (!previous || previous.owner !== username || previous.conversationId !== currentConversation?.id) return previous;
      const from = previous.images.findIndex(image => image.id === id);
      const to = from + direction;
      if (from < 0 || to < 0 || to >= previous.images.length) return previous;
      const images = [...previous.images];
      [images[from], images[to]] = [images[to], images[from]];
      return { ...previous, images };
    });
  };

  const handleSend = async (textOverride?: string, imageRetry?: ImageGenerationRetry) => {
    const text = (textOverride ?? input).trim();
    if (!username || (!text && !pendingImage) || isLoading || chatAbortRef.current || conversationLoading || !currentConversation || isReadingImage || referenceReadControllerRef.current) return;
    if (imageRetry && pendingImage) return;
    if (imageRetry && (imageRetry.owner !== username || imageRetry.conversationId !== currentConversation.id)) return;
    const requestConversationId = currentConversation.id;
    const sentImage = pendingImage;
    let requestReferenceImages = imageRetry ? imageRetry.referenceImages ?? [] : selectedReferenceImages.map(image => ({ ...image.source }));
    if (requestReferenceImages.length && (sentImage || requestReferenceImages.length > 3
      || requestReferenceImages.some(image => image.image_path
        ? image.image_base64 !== undefined || referenceImagePath(image.image_path) !== image.image_path
        : !image.image_base64 || !isLocalReferenceDataUrl(image.image_base64)))) return;
    if (textOverride === undefined) {
      try { clearDraft(window.localStorage, username, currentConversation.id); } catch { /* 存储异常不影响发送 */ }
    }
    const requestMode = requestReferenceImages.length ? "image_edit" : (imageRetry || imageMode) && !sentImage ? "image" : "chat";
    const requestImageModel = imageModel;
    const requestAspectRatio = imageRetry ? imageRetry.aspectRatio
      : requestMode === "image_edit" ? undefined
      : requestMode === "image" ? aspectRatio : imageAspectRatioFromPrompt(text);
    const pendingImageStatus = requestMode === "image_edit" ? requestReferenceImages.some(image => image.image_base64) ? "正在上传参考图…" : "正在修改图片…"
      : requestMode === "image" ? "正在生成图片…" : undefined;
    const selectionVersion = getSelectionVersion();
    const chatController = new AbortController();
    chatAbortRef.current = chatController;
    const isCurrentStream = () => !chatController.signal.aborted
      && chatAbortRef.current === chatController && selectionVersion === getSelectionVersion()
      && readStoredUsername() === username;

    const userMsg: Message = {
      id: Date.now().toString(),
      role: "user",
      content: text || "[发了一张图片]",
      timestamp: new Date(),
      imageUrl: requestReferenceImages.length ? referencePreviewUrl(requestReferenceImages[0]) : sentImage || undefined,
      referenceImageUrls: requestReferenceImages.length ? requestReferenceImages.map(referencePreviewUrl) : undefined,
      localReferenceImageUrls: requestReferenceImages.flatMap(image => image.image_base64 ? [image.image_base64] : []),
    };
    const typingMsg: Message = {
      id: "typing",
      role: "assistant",
      content: "",
      timestamp: new Date(),
      isTyping: true,
      generationStatus: pendingImageStatus,
    };

    chatScrollRef.current?.scrollToLatest();
    setMessages((prev) => [...prev, userMsg, typingMsg]);
    // Retrying a generation or sending voice text must preserve the user's draft.
    if (textOverride === undefined) {
      setInput("");
      promptHistoryRef.current = { cursor: -1, savedDraft: "" };
    }
    if (sentImage) setPendingImage(null);
    if (requestReferenceImages.length && !imageRetry) setReferenceImages(null);
    setReferenceUploadError("");
    setIsLoading(true);
    if (textOverride === undefined && textareaRef.current) textareaRef.current.style.height = "auto";

    // ── 流式 TTS：新一轮先清队列并创建 session，再按句切（首句激进、碰逗号也切）──
    stopHandsFreeRecording({ discard: true });
    clearTtsQueue();
    ttsSessionRef.current += 1;
    const mySession = ttsSessionRef.current;
    streamDoneRef.current = false;
    let ttsBuf = "";
    let firstFlushDone = false;
    const flushSentences = () => {
      // 首句更激进：碰逗号也切；后续只在句末（。！？）切，保留韵律
      const re = firstFlushDone ? /[。！？\n.!?；;]/ : /[。！？\n.!?；;，,]/;
      // 数字间的 . : 不是句号 / 时间间隔，是日期 / 时间分隔符，不能在这里切句
      // 例: "4.3–4.5" 不能从 "4." 切开，会让 TTS 念成 "4   3"
      const isRealBoundary = (i: number): boolean => {
        const ch = ttsBuf[i];
        if (!re.test(ch)) return false;
        if (ch === "." || ch === "．") {
          const prev = ttsBuf[i - 1] || "";
          const next = ttsBuf[i + 1] || "";
          if (/\d/.test(prev) && /\d/.test(next)) return false;
        }
        return true;
      };
      // 单段 TTS 上限：CosyVoice 后端截 300，留余量
      const MAX_CHUNK = 250;
      while (true) {
        // 在前 MAX_CHUNK 个字符内，从后往前找最后一个标点；超出范围就在 MAX_CHUNK 处强切
        const scanUpTo = Math.min(ttsBuf.length, MAX_CHUNK);
        let lastIdx = -1;
        for (let i = scanUpTo - 1; i >= 0; i--) {
          if (isRealBoundary(i)) { lastIdx = i; break; }
        }
        if (lastIdx < 0 && ttsBuf.length > MAX_CHUNK) lastIdx = MAX_CHUNK - 1;
        if (lastIdx < 0) return;
        // 首次切要求至少 4 字符，避免"嗯，"这种没意义小段
        const minChars = firstFlushDone ? 1 : 4;
        if (lastIdx + 1 < minChars) return;
        const chunk = ttsBuf.slice(0, lastIdx + 1).trim();
        ttsBuf = ttsBuf.slice(lastIdx + 1);
        if (!chunk) return;
        enqueueSpeech(chunk, mySession);
        firstFlushDone = true;
        if (ttsBuf.length === 0) return;
      }
    };

    let reply = "";
    const replyId = `${Date.now()}-reply`;
    activeReplyIdRef.current = replyId;
    let generatingImage = requestMode !== "chat";
    let imageGenerationFromTool = false;
    let editingImage = requestMode === "image_edit";
    let generatedImageReceived = false;
    let responseComplete = false;
    try {
      const res = await apiFetch(`${API}/chat`, {
        method: "POST",
        signal: chatController.signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          conversation_id: currentConversation.id,
          message: text,
          image_base64: sentImage || undefined,
          mode: requestMode,
          image_model: requestImageModel,
          aspect_ratio: requestMode !== "chat" ? requestAspectRatio : undefined,
          reference_images: requestReferenceImages.length ? requestReferenceImages : undefined,
        }),
      });
      if (!isCurrentStream()) return;

      if (!res.ok) {
        const raw = await res.text();
        let errorMessage = `请求失败 (${res.status})`;
        const dataLine = raw.split(/\r?\n/).find((line) => line.startsWith("data:"));
        const payload = (dataLine ? dataLine.slice(5) : raw).trim();
        if (payload) {
          try {
            const data = JSON.parse(payload) as { error?: unknown; detail?: unknown };
            if (typeof data.error === "string") errorMessage = data.error;
            else if (typeof data.detail === "string") errorMessage = data.detail;
            else if (Array.isArray(data.detail)) errorMessage = requestMode === "image_edit"
              ? "参考图参数校验失败。请确认图片为 PNG、JPEG 或 WebP，每张不超过5MB，最多3张。"
              : "请求参数校验失败，请检查内容后重新发送。";
          } catch {
            // Do not expose a raw validation payload: it can contain image data.
          }
        }
        throw new Error(errorMessage);
      }
      if (!res.body) throw new Error("服务器未返回响应内容");

      const reader = res.body.getReader();
      const decoder = new TextDecoder();

      // Replace typing placeholder with an empty assistant bubble
      setMessages((prev) =>
        prev
          .filter((m) => m.id !== "typing")
          .concat({
            id: replyId,
            role: "assistant",
            content: "",
            timestamp: new Date(),
            isTyping: true,
            generationStatus: pendingImageStatus,
          }),
      );

      // SSE 按完整事件解析：事件之间用 \n\n 分隔，单个事件可能跨多次 reader.read()
      const textCoalescer = createTextCoalescer();
      const flushCoalescedText = () => {
        if (!textCoalescer.hasPending()) return;
        textCoalescer.flush();
        const snapshot = reply;
        setMessages((prev) =>
          prev.map((m) => (m.id === replyId ? { ...m, content: snapshot, generationStatus: undefined } : m)),
        );
      };
      let sseBuffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (!isCurrentStream()) { await reader.cancel(); return; }
        if (value) sseBuffer += decoder.decode(value, { stream: true });
        if (done) sseBuffer += decoder.decode();
        const events = sseBuffer.split(/\r?\n\r?\n/);
        sseBuffer = done ? "" : events.pop() || ""; // 流结束时也处理未带空行的最后一个事件
        for (const ev of events) {
          const line = ev.split(/\r?\n/).find((l) => l.startsWith("data:"));
          if (!line) continue;
          let data: ChatStreamEvent;
          try {
            data = JSON.parse(line.slice(5).trimStart());
          } catch {
            continue; // 损坏的事件跳过，不要让一条坏事件拖死整个流
          }
          if (
            data.crisis === true
            || Boolean(data.reply_model)
            || Boolean(data.tool)
            || data.type === "reference_images"
            || Boolean(data.status)
            || (data.source === "tool" && typeof data.message === "string")
            || Boolean(data.generated_image)
            || data.replace_text === true
          ) {
            flushCoalescedText();
          }
          if (data.crisis === true) {
            generatingImage = false;
            editingImage = false;
            setTurnMeta({ convId: requestConversationId, lastTool: "", crisis: true });
            setMessages((prev) => prev.map((m) => m.id === replyId
              ? { ...m, generationStatus: undefined, imageGenerationRetry: undefined } : m));
          }
          const replyModel = parseReplyModel(data.reply_model);
          if (replyModel) {
            setMessages(previous => previous.map(message => message.id === replyId
              ? { ...message, replyModelLabel: replyModel.label } : message));
          }
          if (data.tool) {
            // Keep focus in the avatar form while a background reply continues.
            setTimeout(focusChatInput, 100);
          }
          if (data.type === "reference_images") {
            const paths = data.reference_image_paths;
            if (!Array.isArray(paths) || paths.length !== requestReferenceImages.length || !paths.length || paths.length > 3
              || paths.some(path => typeof path !== "string" || referenceImagePath(path) !== path)) {
              throw new Error("参考图保存结果无效，请重试。");
            }
            // Persisted references replace local data in both this user message
            // and any earlier retry button used to initiate the current attempt.
            requestReferenceImages = paths.map(image_path => ({ image_path }));
            const normalizedReferences = requestReferenceImages;
            setMessages(previous => previous.map(message => {
              if (message.id === userMsg.id) return {
                ...message, imageUrl: `${API}${paths[0]}`,
                referenceImageUrls: paths.map(path => `${API}${path}`), localReferenceImageUrls: undefined,
              };
              if (imageRetry && message.imageGenerationRetry === imageRetry) return {
                ...message, imageGenerationRetry: { ...imageRetry, referenceImages: normalizedReferences },
              };
              return message;
            }));
          }
          if (data.status === "generating_image" || data.status === "editing_image") {
            generatingImage = true;
            imageGenerationFromTool = imageGenerationFromTool || data.source === "tool";
            editingImage = data.status === "editing_image";
            setMessages((prev) => prev.map((m) => m.id === replyId
              ? { ...m, generationStatus: data.message || (editingImage ? "正在修改图片…" : "正在生成图片…") } : m));
          }
          if (data.status === "image_failed") {
            generatingImage = false;
            editingImage = false;
            setMessages((prev) => prev.map((m) => m.id === replyId
              ? { ...m, generationStatus: undefined } : m));
          }
          if (
            data.source === "tool" &&
            typeof data.message === "string" &&
            data.status !== "generating_image" &&
            data.status !== "editing_image" &&
            data.status !== "image_failed" &&
            !generatingImage &&
            !editingImage
          ) {
            const whisper = data.message;
            if (typeof data.status === "string" && data.status) {
              const toolStatus = data.status;
              setTurnMeta((prev) => ({ convId: requestConversationId, lastTool: toolStatus, crisis: prev.convId === requestConversationId ? prev.crisis : false }));
            }
            setMessages((prev) => prev.map((m) => m.id === replyId
              ? { ...m, generationStatus: whisper } : m));
          }
          if (data.generated_image) {
            const generated = data.generated_image;
            // Generated assets must be served by our authenticated uploads endpoint.
            if (!generatedImagePath(generated.image_path)) {
              throw new Error("生成图片的地址无效，请重试。");
            }
            generatingImage = true;
            generatedImageReceived = true;
            setMessages((prev) => prev.map((m) => m.id === replyId ? {
              ...m, imageUrl: `${API}${generated.image_path}`, generationStatus: undefined,
              generatedImage: { width: generated.width, height: generated.height, model: generated.model },
            } : m));
          }
          if (data.replace_text === true) {
            clearTtsQueue();
            ttsBuf = "";
            reply = "";
            setMessages((prev) =>
              prev.map((m) => (m.id === replyId ? { ...m, content: "", generationStatus: "正在重新整理回复…" } : m)),
            );
          }
          if (data.text) {
            reply += data.text;
            if (data.speak !== false) {
              ttsBuf += data.text;
              flushSentences();
            }
            if (typeof textCoalescer !== "undefined") {
              textCoalescer.append(data.text);
            } else {
              setMessages((prev) =>
                prev.map((m) => (m.id === replyId ? { ...m, content: reply, generationStatus: undefined } : m)),
              );
            }
          }
          if (data.error) {
            if (typeof flushCoalescedText === "function") flushCoalescedText();
            await reader.cancel();
            throw new Error(data.error);
          }
          const streamedCard = data.card;
          if (streamedCard) {
            if (typeof flushCoalescedText === "function") flushCoalescedText();
            const subject = deskSubjectFromCard(streamedCard);
            if (subject) {
              setDeskFocus({ subject, nonce: Date.now() });
              if (deskAutoOpens(window.innerWidth)) setDeskOpenPersisted(true);
            }
          }
          if (data.card && data.append === true) {
            const card: CardData = {
              source: data.card.source || "网页",
              points: data.card.points || [],
              url: data.card.url,
              error: data.card.error,
              subtype: data.card.subtype,
              project_id: data.card.project_id,
              draft_id: data.card.draft_id,
              feedback_id: data.card.feedback_id,
              task_id: data.card.task_id,
              note_id: data.card.note_id,
              weather: data.card.weather,
              items: data.card.items,
              sources: data.card.sources,
            };
            setMessages((prev) => prev.map((m) => m.id === replyId
              ? { ...m, cards: [...(m.cards ?? []), card] } : m));
          }
          if (data.card && data.append !== true) {
            const card: CardData = {
              source: data.card.source || "网页",
              points: data.card.points || [],
              url: data.card.url,
              error: data.card.error,
              subtype: data.card.subtype,
              project_id: data.card.project_id,
              draft_id: data.card.draft_id,
              feedback_id: data.card.feedback_id,
              task_id: data.card.task_id,
              note_id: data.card.note_id,
              weather: data.card.weather,
              items: data.card.items,
              sources: data.card.sources,
            };
            // 旅行规划卡：后端紧跟着会发完整口播 text，气泡不用 "搜到了" 占位覆盖
            const tip = card.subtype === "travel_plan"
              ? ""
              : card.subtype === "weather" && card.weather && card.weather.forecast.length > 0
              ? (() => {
                  const w = card.weather;
                  const today = w.forecast[0];
                  const tomorrow = w.forecast[1];
                  let msg = `${w.location}今天${weatherForecastCondition(today)}`;
                  if (today.low.trim() && today.high.trim()
                    && Number.isFinite(Number(today.low)) && Number.isFinite(Number(today.high))) {
                    msg += `，${today.low}~${today.high}°`;
                  }
                  msg += "。";
                  if (tomorrow) msg += `明天${weatherForecastCondition(tomorrow)}。`;
                  const conditions = w.forecast.slice(0, 2).flatMap(f => [f.dayWeather, f.nightWeather]);
                  if (conditions.some(condition => condition.includes("雨"))) msg += "记得带伞。";
                  if (conditions.some(condition => condition.includes("雪"))) msg += "注意保暖、路滑。";
                  if (conditions.some(condition => condition.includes("雷"))) msg += "雷雨天尽量待在室内。";
                  return msg;
                })()
              : card.error
              ? card.points[0] || "这次没查到可靠的结果"
              : "搜到了，详情在下面的卡片里";
            // 卡片回复替换流式文本 — 清掉旧队列；TTS 不自动播，挂 pendingTtsText 等用户点"帮我读"
            clearTtsQueue();
            ttsBuf = "";
            reply = tip;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === replyId
                  ? { ...m, content: tip, cardData: card, pendingTtsText: tip || undefined }
                  : m,
              ),
            );
          }
          if (data.done) {
            if (typeof flushCoalescedText === "function") flushCoalescedText();
            responseComplete = true;
            streamDoneRef.current = true;
            break;
          }
        }
        flushCoalescedText();
        // Drain to EOF after done so the server can finish saved-response accounting.
        if (done) break;
      }
      if (generatingImage && !generatedImageReceived && !(imageGenerationFromTool && responseComplete)) throw new Error(editingImage ? "图片修改未完成，请重试。" : "图片生成未完成，请重试。");
      if (!responseComplete && !generatedImageReceived) throw new Error("连接已中断，请重新发送消息。");
      focusChatInput();
    } catch (err) {
      if (!isCurrentStream()) return;
      const errMsg = err instanceof Error ? err.message : String(err);
      ttsBuf = "";
      clearTtsQueue();
      const failure: Partial<Message> = {
        content: `${reply ? `${reply}\n\n` : ""}错误：${errMsg}`,
        generationStatus: undefined,
        isTyping: false,
        imageGenerationRetry: generatingImage && !generatedImageReceived && !imageGenerationFromTool ? {
          prompt: text, aspectRatio: requestAspectRatio, imageModel: requestImageModel,
          referenceImages: requestReferenceImages.length ? requestReferenceImages.map(image => ({ ...image })) : undefined,
          owner: username, conversationId: currentConversation.id,
        } : undefined,
      };
      setMessages((prev) => {
        const retained = prev.filter((m) => m.id !== "typing");
        return retained.some(m => m.id === replyId)
          ? retained.map(m => m.id === replyId ? { ...m, ...failure } : m)
          : [...retained, { id: replyId, role: "assistant", content: "", timestamp: new Date(), ...failure }];
      });
    } finally {
      // Only the request that still owns this slot may clear its loading state.
      if (chatAbortRef.current === chatController) {
        streamDoneRef.current = true;
        if (isCurrentStream()) {
          if (ttsBuf.trim()) enqueueSpeech(ttsBuf, mySession);
          if (!ttsPlayingRef.current) playNextInQueue();
          setMessages(prev => reconcileReplyBubbles(prev, { type: "finalize", replyId, keepError: true }));
          void refreshList();
        }
        if (activeReplyIdRef.current === replyId) activeReplyIdRef.current = null;
        setIsLoading(false);
        chatAbortRef.current = null;
      }
    }
  };
  const handleRetryImage = useCallback((request: ImageGenerationRetry) => { void handleSendRef.current(request.prompt, request); }, []);
  useEffect(() => {
    handleSendRef.current = handleSend;
  }, [handleSend]);

  const handleStopGeneration = useCallback(() => {
    const controller = chatAbortRef.current;
    if (!controller) return;
    controller.abort();
    chatAbortRef.current = null;
    streamDoneRef.current = true;
    clearTtsQueue();
    stopHandsFreeRecording({ discard: true });
    const abortedReplyId = activeReplyIdRef.current ?? undefined;
    activeReplyIdRef.current = null;
    setIsLoading(false);
    setMessages(prev => reconcileReplyBubbles(prev, { type: "abort", replyId: abortedReplyId }));
  }, [clearTtsQueue, stopHandsFreeRecording, setMessages]);

  const bargeIn = useCallback(() => {
    if (chatAbortRef.current) handleStopGeneration();
    if (ttsPlayingRef.current || ttsQueueRef.current.length > 0) clearTtsQueue();
  }, [clearTtsQueue, handleStopGeneration]);
  useEffect(() => {
    bargeInRef.current = bargeIn;
  }, [bargeIn]);

  const userPromptHistory = useMemo(
    () => messages
      .filter((message) => message.role === "user" && typeof message.content === "string")
      .map((message) => message.content),
    [messages],
  );
  const lastUserPrompt = useMemo(() => {
    for (let index = userPromptHistory.length - 1; index >= 0; index -= 1) {
      const content = userPromptHistory[index].trim();
      if (content && content !== "[发了一张图片]") return userPromptHistory[index];
    }
    return "";
  }, [userPromptHistory]);
  const currentConversationId = currentConversation?.id ?? "";
  const lastToolUsed = turnMeta.convId === currentConversationId ? turnMeta.lastTool : "";
  const turnCrisisActive = turnMeta.convId === currentConversationId ? turnMeta.crisis : false;
  const nextStepHints = useMemo(() => {
    if (!lastToolUsed || turnCrisisActive) return [];
    return getNextStepHints({
      mode: "friend",
      crisis: turnCrisisActive,
      permissions: {
        novel: true,
        novel_feedback: true,
        studio: studioAllowed,
        song: true,
        discuss_read: discussAllowed,
        discuss_cards: discussAllowed,
        local_watch: localWatchNotificationsEnabled(username),
      },
      lastTool: lastToolUsed,
      unreadWatchCount: pendingLocalWatchAlerts.length,
    });
  }, [discussAllowed, lastToolUsed, pendingLocalWatchAlerts.length, studioAllowed, turnCrisisActive, username]);
  const handleRunHint = useCallback((command: string) => {
    setInput(command);
    promptHistoryRef.current = { cursor: -1, savedDraft: "" };
    try { saveDraft(window.localStorage, username, currentConversationId, command); } catch { /* 存储异常不影响输入 */ }
    requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (!el) return;
      el.focus();
      el.style.height = "auto";
      el.style.height = Math.min(el.scrollHeight, 120) + "px";
    });
  }, [currentConversationId, username]);
  useEffect(() => {
    promptHistoryRef.current = { cursor: -1, savedDraft: "" };
  }, [currentConversationId]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented) return;
      if (event.key === "Escape" && document.querySelector("dialog[open]")) return;
      const action = resolveGlobalShortcut(event, {
        paletteOpen,
        mobileSheetOpen,
        pickerOrHistoryOpen: conversationPickerOpen || showHistory,
        activeDrawer: drawer,
        deskOpen,
        deskMode: deskMode(window.innerWidth),
        isLoading,
        inputEmpty: input.trim() === "",
        hasLastUserPrompt: !!lastUserPrompt,
      });
      if (!action) return;
      if (action === "open_palette") {
        event.preventDefault();
        setPaletteOpen(true);
      } else if (action === "close_palette") {
        event.preventDefault();
        setPaletteOpen(false);
      } else if (action === "toggle_desk") {
        event.preventDefault();
        setDeskOpenPersisted(!deskOpen);
      } else if (action === "recall_last_prompt") {
        event.preventDefault();
        const stepped = stepPromptHistory({
          input,
          history: userPromptHistory,
          cursor: promptHistoryRef.current.cursor,
          savedDraft: promptHistoryRef.current.savedDraft,
          allowDraftRoundtrip: true,
        }, "up");
        if (!stepped.changed) return;
        promptHistoryRef.current = { cursor: stepped.cursor, savedDraft: stepped.savedDraft };
        setInput(stepped.input);
        requestAnimationFrame(() => {
          const el = textareaRef.current;
          if (!el) return;
          el.style.height = "auto";
          el.style.height = Math.min(el.scrollHeight, 120) + "px";
        });
      } else if (action === "close_mobile_sheet") {
        event.preventDefault();
        mobileSheetCloseRef.current?.();
      } else if (action === "close_overlay") {
        event.preventDefault();
        if (conversationPickerOpen) setConversationPickerOpen(false);
        else if (showHistory) setShowHistory(false);
      } else if (action === "close_drawer") {
        event.preventDefault();
        closeDrawer();
      } else if (action === "close_desk") {
        event.preventDefault();
        setDeskOpenPersisted(false);
      } else if (action === "abort_stream") {
        event.preventDefault();
        handleStopGeneration();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [paletteOpen, mobileSheetOpen, conversationPickerOpen, showHistory, drawer, deskOpen, isLoading, input, lastUserPrompt, userPromptHistory, closeDrawer, setDeskOpenPersisted, handleStopGeneration]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key !== "Enter" || e.shiftKey) return;
    // Use ref for IME composing state — more reliable than e.nativeEvent.isComposing
    if (isComposingRef.current) return;
    e.preventDefault();
    if (e.repeat) return;
    handleSend();
  };

  const handleComposerKeyDown = (e: React.KeyboardEvent) => {
    if (isImeEvent(e, isComposingRef.current)) return;
    if (
      !e.metaKey && !e.ctrlKey && !e.altKey && !e.shiftKey && !paletteOpen &&
      (e.key === "ArrowUp" || e.key === "ArrowDown")
    ) {
      const target = e.currentTarget as HTMLTextAreaElement;
      const browsing = promptHistoryRef.current.cursor !== -1;
      const atStart = target.selectionStart === 0 && target.selectionEnd === 0;
      const canStepUp = e.key === "ArrowUp" && (browsing || input.trim() === "" || atStart);
      const canStepDown = e.key === "ArrowDown" && browsing;
      if (canStepUp || canStepDown) {
        const stepped = stepPromptHistory({
          input,
          history: userPromptHistory,
          cursor: promptHistoryRef.current.cursor,
          savedDraft: promptHistoryRef.current.savedDraft,
          allowDraftRoundtrip: true,
        }, e.key === "ArrowUp" ? "up" : "down");
        if (stepped.changed) {
          e.preventDefault();
          promptHistoryRef.current = { cursor: stepped.cursor, savedDraft: stepped.savedDraft };
          setInput(stepped.input);
          requestAnimationFrame(() => {
            const el = textareaRef.current;
            if (!el) return;
            el.style.height = "auto";
            el.style.height = Math.min(el.scrollHeight, 120) + "px";
          });
          return;
        }
      }
    }
    if (!shouldSubmitOnEnter(e, isComposingRef.current, "chat", { disabled: conversationLoading || !currentConversation })) {
      return;
    }
    handleKeyDown(e);
  };

  const handleInput = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    promptHistoryRef.current = { cursor: -1, savedDraft: "" };
    setInput(e.target.value);
    try { saveDraft(window.localStorage, username, currentConversation?.id ?? "", e.target.value); } catch { /* 存储异常不影响输入 */ }
    const el = e.target;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 120) + "px";
  };

  const handlePickImage = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!username || !file || imageMode || hasReferenceImages || referenceReadControllerRef.current || isLoading || conversationLoading || !currentConversation) return;
    if (!file.type.startsWith("image/")) {
      await notice({ body: "只能上传图片" });
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      await notice({ body: "图片不能超过 5MB" });
      return;
    }
    const reader = new FileReader();
    imageReaderRef.current?.abort();
    imageReaderRef.current = reader;
    const selectionVersion = getSelectionVersion();
    setIsReadingImage(true);
    reader.onloadend = () => {
      if (imageReaderRef.current !== reader) return;
      imageReaderRef.current = null;
      setIsReadingImage(false);
      if (selectionVersion !== getSelectionVersion() || readStoredUsername() !== username) return;
      if (typeof reader.result === "string") setPendingImage(reader.result);
    };
    reader.readAsDataURL(file);
  };

  const handlePickReferenceImages = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (!username || !files.length || conversationLocked || chatAbortRef.current || conversationLoading || !currentConversation
      || pendingImage || isReadingImage || referenceReadControllerRef.current) return;
    const remaining = 3 - selectedReferenceImages.length;
    if (files.length > remaining) {
      setReferenceUploadError(`最多共3张参考图，当前还可添加${remaining}张，请重新选择。`);
      return;
    }
    if (files.some(file => !REFERENCE_FILE_TYPES.includes(file.type))) {
      setReferenceUploadError("参考图仅支持 PNG、JPEG、WebP 格式。");
      return;
    }
    if (files.some(file => !file.size || file.size > MAX_REFERENCE_FILE_BYTES)) {
      setReferenceUploadError("每张参考图需大于 0 字节且不超过 5MB。");
      return;
    }
    const controller = new AbortController();
    referenceReadControllerRef.current = controller;
    const selectionVersion = getSelectionVersion();
    const conversationId = currentConversation.id;
    const isCurrentRead = () => referenceReadControllerRef.current === controller && !controller.signal.aborted
      && selectionVersion === getSelectionVersion() && readStoredUsername() === username;
    setIsReadingReferences(true);
    setReferenceUploadError("");
    try {
      const dataUrls = await Promise.all(files.map(file => readLocalReferenceImage(file, controller.signal)));
      if (!isCurrentRead()) return;
      const uniqueUrls = [...new Set(dataUrls)].filter(url => !selectedReferenceImages.some(image => image.source.image_base64 === url));
      if (!uniqueUrls.length) {
        setReferenceUploadError("这些图片已加入参考，请选择其他图片。");
        return;
      }
      const additions = uniqueUrls.map(image_base64 => ({ id: crypto.randomUUID(), source: { image_base64 } }));
      setReferenceImages(previous => {
        const selected = previous?.owner === username && previous.conversationId === conversationId ? previous.images : [];
        return { images: [...selected, ...additions].slice(0, 3), owner: username, conversationId };
      });
      setImageMode(false);
      requestAnimationFrame(focusChatInput);
    } catch (error) {
      if (!isCurrentRead()) return;
      controller.abort();
      setReferenceUploadError(error instanceof Error ? error.message : "参考图读取失败，请重新选择。");
    } finally {
      if (referenceReadControllerRef.current === controller) {
        referenceReadControllerRef.current = null;
        setIsReadingReferences(false);
      }
    }
  };

  // ── WebSocket peer chat (not rendered in UI) ──

  const openPeerChat = useCallback(
    (room: PeerRoom) => {
      if (!username) return;
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
      setActivePeer(room);
      setPeerMessages([]);
      setPeerConnected(false);

      // WebSocket 握手自动携带同源 HttpOnly Cookie；开发构建可用 dev_user。
      const devAuth = process.env.NODE_ENV !== "production"
        ? `?dev_user=${encodeURIComponent(readStoredUsername())}`
        : "";
      const ws = new WebSocket(`${WS_BASE}/ws/peer/${room.room_id}${devAuth}`);
      wsRef.current = ws;

      ws.onopen = () => setPeerConnected(true);
      ws.onclose = () => setPeerConnected(false);
      ws.onerror = () => setPeerConnected(false);
      ws.onmessage = (e) => {
        const data = JSON.parse(e.data);
        if (data.type === "history") {
          setPeerMessages(data.messages || []);
        } else if (data.type === "message") {
          setPeerMessages((prev) => [...prev, data]);
        }
      };
    },
    [username],
  );

  const sendPeerMessage = () => {
    const text = peerInput.trim();
    if (!text || !wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
    wsRef.current.send(JSON.stringify({ content: text }));
    setPeerInput("");
  };

  const handlePeerKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey && isImeEvent(e, isComposingRef.current)) return;
    if (shouldSubmitOnEnter(e, isComposingRef.current, "peer")) {
      e.preventDefault();
      sendPeerMessage();
    }
  };

  const signalMode = recording || inlineRecording ? "listening" : isLoading ? "speaking" : "idle";
  const conversationPickerProps = {
    conversations,
    selectedId: currentConversation?.id,
    loading: conversationLoading,
    locked: conversationLocked,
    canCreate: !!agent,
    error: conversationError,
    onSelect: (id: string) => { setConversationPickerOpen(false); void handleSelectConversation(id); },
    onCreate: () => { setConversationPickerOpen(false); void handleNewChat(); },
    onDelete: (id: string) => { void handleDeleteConversation(id); },
    onRetry: () => { if (!conversationLocked) { resetConversationPresentation(); void reloadConversations(); } },
    onHistory: () => {
      if (conversationPickerOpen && window.matchMedia("(width < 1024px)").matches) {
        restoreConversationFocusRef.current = false;
        restoreHistoryFocusRef.current = true;
        setConversationPickerOpen(false);
        setShowHistory(true);
        return;
      }
      setConversationPickerOpen(false);
      setShowHistory(value => !value);
    },
    onFullHistory: () => { if (!username) return; setConversationPickerOpen(false); window.open(`/history?user=${encodeURIComponent(username)}`, "_blank", "noopener,noreferrer"); },
  };

  // ── render ──

  const lastSongCardMessageId = useMemo(() => lastSongCardMessageIds(messages), [messages]);

  const imageModelGroup = (
    <div role="group" aria-label="图片模型" className="image-model-segments flex items-center gap-1 max-md:w-full"><span className="hidden shrink-0 text-fs-12 text-[color:var(--ink2)] max-md:inline">模型</span>
      {imageModels.map(model => <button key={model.id} type="button" aria-pressed={imageModel === model.id} disabled={isLoading || !model.available}
        title={model.available ? model.label : "管理员尚未配置此模型"} onClick={() => {
          setPreferredImageModel(model.id);
          try {
            localStorage.setItem(IMAGE_MODEL_STORAGE_KEY, model.id);
          } catch {
            // The preference still works in memory when storage is unavailable.
          }
        }}
        className={cn("chip h-6 px-2 max-md:h-10", imageModel === model.id && "chip-on")}>
        {model.shortLabel}
      </button>)}
    </div>
  );

  const desktopWorkspaceNav = (
    <div className="flex flex-nowrap items-center gap-1 whitespace-nowrap [&>button]:shrink-0 [&>button]:whitespace-nowrap [&>button]:px-2 [&>button]:text-fs-12">
      <button type="button" className={cn("chip", agentOpen && "chip-on")} aria-controls="agent-drawer" aria-expanded={agentOpen} onClick={() => toggleDrawer("agent")}>分身</button>
      <button type="button" className={cn("chip", exchangeOpen && "chip-on")} aria-controls="exchange-drawer" aria-expanded={exchangeOpen} onClick={() => toggleDrawer("exchange")}>广场</button>
      <button type="button" className={cn("chip", plazaOpen && "chip-on")} aria-controls="plaza-drawer" aria-expanded={plazaOpen} onClick={() => toggleDrawer("plaza")}>世界</button>
      <button type="button" className={cn("chip", novelOpen && "chip-on")} aria-controls="novel-drawer" aria-expanded={novelOpen} onClick={() => toggleDrawer("novel")}>书斋</button>
      {studioAllowed && (
        <button type="button" className={cn("chip", studioOpen && "chip-on")} aria-controls="studio-drawer" aria-expanded={studioOpen} onClick={() => { if (studioAllowed) toggleDrawer("studio"); }}>工作室</button>
      )}
      {discussAllowed && (
        <button type="button" className={cn("chip", discussOpen && "chip-on")} aria-controls="discuss-drawer" aria-expanded={discussOpen} onClick={() => { if (discussAllowed) toggleDrawer("discuss"); }}>讨论群</button>
      )}
      <button type="button" className={cn("chip", settingsOpen && "chip-on")} aria-controls="settings-drawer" aria-expanded={settingsOpen} onClick={() => toggleDrawer("settings")}>设置</button>
    </div>
  );

  return (
    <div className="chat-shell relative flex flex-col h-dvh overflow-clip">
      <InkLandscape variant="chat" />
      <div className="flex flex-1 min-h-0 relative">
        {/* ── history slide-out drawer ── */}
        {showHistory && (
        <Glaze variant="panel"
          className="absolute left-3 top-3 bottom-3 w-64 z-50 flex flex-col glaze-slide-in max-md:left-0 max-md:top-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))] max-md:w-[min(85vw,320px)] max-md:rounded-none max-md:pt-[env(safe-area-inset-top)]"
          style={{ borderRight: "1px solid var(--rule)", boxShadow: "8px 0 32px var(--drop)" }}
        >
          <>
              <div className="flex items-center justify-between px-4 py-3 border-b border-[color:var(--rule)]">
                <div className="flex items-center gap-1.5">
                  <Clock size={12} className="text-[color:var(--ink2)]" />
                  <span className="text-fs-12 text-[color:var(--ink2)] tracking-wide">当前对话记录</span>
                </div>
                <div className="flex items-center gap-2">
                  <button disabled={!currentConversation || conversationLocked || conversationLoading} onClick={() => currentConversation && handleDeleteConversation(currentConversation.id)} className="flex items-center gap-1 text-fs-11 text-[color:var(--ink2)] hover:text-[color:var(--seal)] transition-colors disabled:opacity-40" title="删除当前对话">
                    <Trash2 size={11} />删除
                  </button>
                  <button ref={historyCloseButtonRef} onClick={() => setShowHistory(false)} aria-label="关闭当前对话记录" className="text-[color:var(--ink2)] hover:text-[color:var(--ink)] max-md:grid max-md:h-10 max-md:w-10 max-md:place-items-center">
                    <X size={14} />
                  </button>
                </div>
              </div>
              <div className="flex-1 overflow-y-auto py-3 px-3">
                {hasMoreMessages && <p className="px-2 pb-3 text-fs-11 text-[color:var(--ink2)]">当前显示最近 500 条消息，完整记录可在历史页查看。</p>}
                <div className="space-y-1">
                  {groupByDate(messages).map(([date, msgs]) => {
                    const isOpen = !collapsed[date];
                    return (
                      <div key={date}>
                        <button onClick={() => setCollapsed((prev) => ({ ...prev, [date]: !prev[date] }))} className="w-full flex items-center gap-2 px-2 py-2 rounded-xl hover:bg-[color:var(--slip)] transition-all text-left">
                          {isOpen ? <ChevronDown size={13} className="text-[color:var(--ink2)] shrink-0" /> : <ChevronRight size={13} className="text-[color:var(--ink2)] shrink-0" />}
                          <span className="text-fs-11 text-[color:var(--ink2)] truncate">{date}</span>
                          <span className="text-fs-11 text-[color:var(--ink2)] ml-auto shrink-0">{msgs.length} 条</span>
                        </button>
                        {isOpen && (
                          <div className="ml-5 border-l border-[color:var(--rule)] pl-3 pb-2 space-y-2.5 mt-1">
                            {msgs.map((msg, idx2) => (
                              <div key={`${msg.id}-${idx2}`} className="flex flex-col gap-0.5">
                                <div className="flex items-center gap-1.5">
                                  <span className="text-fs-11 text-[color:var(--ink2)]">{msg.role === "assistant" ? agent?.display_name || "我的分身" : "我"}</span>
                                  <span className="text-fs-11 text-[color:var(--ink2)]">{formatBeijingDateTime(msg.timestamp)}</span>
                                </div>
                                <p className="text-fs-11 text-[color:var(--ink2)] leading-relaxed line-clamp-2">{msg.content}</p>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
          </>
        </Glaze>
        )}

        {/* ── subtle backdrop behind drawer (does NOT cover sidebar) */}
        {showHistory && (
          <div className="absolute left-0 top-0 bottom-0 right-0 z-40 bg-[color:var(--scrim)] transition-opacity max-md:left-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]" onClick={() => setShowHistory(false)} />
        )}

        <div className="flex flex-1 min-w-0 min-h-0">
          {conversationPickerOpen && <>
            <div className="fixed left-0 right-0 top-0 bottom-0 z-[61] bg-[color:var(--scrim)] max-md:left-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]" onClick={() => setConversationPickerOpen(false)} aria-hidden="true" />
            <div id="conversation-picker-dialog" ref={conversationDialogRef} role="dialog" aria-modal="true" aria-label="对话列表" tabIndex={-1}
              className="chat-conversation-modal fixed left-3 top-3 bottom-3 z-[62] w-[min(85vw,320px)] glaze-slide-in outline-none max-md:left-0 max-md:top-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))] max-md:rounded-none max-md:pt-[env(safe-area-inset-top)]">
              <ConversationPicker {...conversationPickerProps} />
            </div>
          </>}

          <div className="relative flex-1 min-w-0" data-chat-panel style={{ "--composer-height": `${composerHeight}px` } as React.CSSProperties}>
            <aside className={cn("desk-edge glaze glaze-slab max-md:hidden", (deskOpen || anyDrawerOpen) && "hidden")} style={{ background: "var(--glass2)", backdropFilter: "var(--bd-strong)", WebkitBackdropFilter: "var(--bd-strong)" }}>
              <button type="button" onClick={() => setDeskOpenPersisted(!deskOpen)} aria-label="案头" aria-pressed={deskOpen} aria-controls="desk-panel" className="flex h-full w-full flex-col items-center justify-center gap-1.5 text-fs-13 text-[color:var(--ink2)] hover:text-[color:var(--ink)]">
                <span className="h-[5px] w-[5px] rounded-full bg-[color:var(--seal)]" aria-hidden="true" />
                <span>案</span>
                <span>头</span>
                <span aria-hidden="true" className="text-fs-12 leading-none">‹</span>
              </button>
            </aside>
            <Glaze as="header" variant="strip"
              className={cn("chat-header absolute left-3 right-3 top-3 z-[2] grid h-[52px] grid-cols-[auto_minmax(60px,1fr)_auto] items-center gap-4 rounded-[14px] px-4 max-md:inset-x-0 max-md:top-0 max-md:flex max-md:h-[calc(48px+env(safe-area-inset-top))] max-md:items-center max-md:justify-between max-md:gap-1 max-md:rounded-none max-md:pl-1.5 max-md:pr-2.5 max-md:pt-[env(safe-area-inset-top)] max-md:pb-0", (voiceOn || handsFree) && "chat-header-live")}
            >
              <div className="flex min-w-0 items-center gap-2 max-md:gap-1">
                <svg width="24" height="24" viewBox="0 0 36 36" aria-hidden="true" className="shrink-0 max-md:hidden">
                  <circle cx="14" cy="18" r="8" fill="none" stroke="var(--ink)" strokeWidth="1.3" />
                  <circle cx="22" cy="18" r="8" fill="none" stroke="var(--ink)" strokeWidth="1.3" />
                </svg>
                <button ref={conversationListButtonRef} type="button" aria-label="对话列表" aria-expanded={conversationPickerOpen} aria-controls={conversationPickerOpen ? "conversation-picker-dialog" : undefined}
                  onClick={() => { restoreConversationFocusRef.current = true; setConversationPickerOpen(true); }} className="btn btn-quiet h-10 shrink-0 gap-1.5 px-2 text-fs-12 max-md:w-10 max-md:justify-center max-md:px-0">
                  <PanelLeft size={18} className="md:hidden" /><span className="max-md:hidden">对话</span>
                </button>
                <span aria-hidden="true" className="h-3.5 w-px bg-[color:var(--rule2)] max-md:hidden" />
                <button type="button" onClick={() => toggleDrawer("agent")} aria-label="打开分身管理"
                  className="flex min-w-0 items-center gap-2 rounded-[10px] px-1 py-1 text-left">
                  <Seal variant="agent" avatar={agent?.avatar_emoji} size={28} className="max-md:w-[26px] max-md:h-[26px]" />
                  <span className="truncate text-fs-18 max-md:text-fs-16.5">{agent?.display_name || "我的分身"}</span>
                </button>
              </div>
              <div className={cn("flex min-w-0 items-center gap-2.5 overflow-hidden max-[980px]:hidden", deskOpen && "max-[1360px]:hidden")}>
                <Signal mode={signalMode} className="h-[26px] min-w-0 flex-1" />
                <span className={cn("shrink-0 whitespace-nowrap text-fs-12", signalMode === "idle" ? "text-[color:var(--ink2)]" : "text-[color:var(--seal)]")}>{signalMode === "listening" ? "正在听" : signalMode === "speaking" ? "正在说" : "待命"}</span>
              </div>
              <div className="flex shrink-0 items-center gap-1.5 max-md:gap-0.5" style={{ justifySelf: "end" }}>
                <button type="button" className={cn("chip max-md:h-10 max-md:w-10 max-md:justify-center max-md:px-0", voiceOn && "chip-on")}
                  onClick={() => {
                    if (voiceOn) {
                      stopTtsByUser();
                      setVoiceOn(false);
                      showToast("已关闭朗读");
                    } else {
                      ttsStoppedSessionRef.current = null;
                      primeTtsAudio();
                      setVoiceOn(true);
                      showToast("已开启朗读");
                    }
                  }} aria-label="朗读" aria-pressed={voiceOn}>
                  {voiceOn ? <Volume2 size={13} /> : <VolumeX size={13} />}<span className="max-md:hidden">朗读</span>
                </button>
                <button
                  type="button"
                  className={cn("chip max-md:h-10 max-md:w-10 max-md:justify-center max-md:px-0", handsFree && "chip-on")}
                  onClick={() => {
                    const next = !handsFree;
                    setHandsFree(next);
                    if (next) {
                      setMicNotice(null);
                      if (!voiceOn) ttsStoppedSessionRef.current = null;
                      primeTtsAudio();
                      setVoiceOn(true);
                    }
                    showToast(handsFree ? "已退出免提" : "已进入免提");
                  }}
                  disabled={conversationLoading || !currentConversation}
                  aria-label="免提"
                  aria-pressed={handsFree}
                  title="免提：分身说完自动开麦，你停顿 1.5 秒后自动发"
                >
                  <AudioLines size={13} className="md:hidden" /><span className="max-md:hidden">免提</span>
                </button>
                <button type="button"
                  className="chip max-md:h-10 max-md:w-10 max-md:justify-center max-md:px-0"
                  aria-label={dark ? "切换浅色" : "切换深色"}
                  title={dark ? "切换浅色" : "切换深色"}
                  onClick={() => {
                    toggleTheme();
                    if (theme === "default") {
                      showToast(dark ? "已切换至昼 · 天青" : "已切换至夜 · 建盏");
                    } else {
                      const name = getThemeDefinition(theme).label;
                      showToast(dark ? `已切换至浅色 · ${name}` : `已切换至深色 · ${name}`);
                    }
                  }}
                >
                  <span className="theme-day">夜</span><span className="theme-night">昼</span>
                </button>
                <span className="flex shrink-0 items-center gap-1 whitespace-nowrap text-fs-12 text-[color:var(--ink2)] max-md:gap-0.5 max-md:leading-none" title="平台模型每条消息消耗 10 颗；自带模型聊天不扣">
                  <span className="readout font-normal" style={{ color: strawberryBalance !== null && strawberryBalance < 30 ? "var(--seal)" : "var(--ink)" }}>
                    {strawberryBalance === null ? "…" : strawberryBalance}
                  </span>
                  <span className="shrink-0 whitespace-nowrap text-fs-11 text-[color:var(--ink2)] max-md:text-fs-11">草莓</span>
                </span>
              </div>
            </Glaze>
            <span aria-hidden="true" className="gallery-reading-veil" />
            <div className="chat-message-layer absolute inset-0 flex flex-col [mask-image:var(--chat-message-mask)]">
              <ChatScrollArea ref={chatScrollRef} resetKey={`${username}:${currentConversation?.id ?? "loading"}`} renderLatestButton={false}
                onLatestVisibilityChange={setShowLatestPill}>
                <div className="mx-auto flex w-full max-w-[680px] flex-col gap-[22px]">
                  {localWatchNotices.length > 0 && <div role="status" className="flex flex-wrap gap-2">
                    {localWatchNotices.map(alert => <button key={alert.conversation_id} type="button"
                      className="chip min-h-10 max-w-full whitespace-normal text-left text-fs-12 disabled:opacity-50"
                      disabled={conversationLocked || conversationLoading}
                      onClick={() => {
                        if (chatAbortRef.current || conversationLocked || conversationLoading) return;
                        if (alert.conversation_id === currentConversation?.id) {
                          setMessages(previous => appendLocalWatchMessages(previous, pendingLocalWatchAlerts, alert.conversation_id, false));
                          setLocalWatchInbox(previous => ({ ...previous, alerts: previous.alerts.filter(item => item.conversation_id !== alert.conversation_id) }));
                          return;
                        }
                        void handleSelectConversation(alert.conversation_id);
                      }}>有新的本机提醒 · {conversations.find(item => item.id === alert.conversation_id)?.title || alert.rule_name}</button>)}
                  </div>}
                  {studioNotices.length > 0 && <div role="status" className="flex flex-wrap gap-2">
                    {studioNotices.map(notice => <button key={notice.conversation_id} type="button"
                      className="chip min-h-10 max-w-full whitespace-normal text-left text-fs-12 disabled:opacity-50"
                      disabled={conversationLocked || conversationLoading}
                      onClick={() => {
                        if (chatAbortRef.current || conversationLocked || conversationLoading) return;
                        void handleSelectConversation(notice.conversation_id);
                      }}>有新的工作室提醒 · {notice.project_title}</button>)}
                  </div>}
                  {hasMoreMessages && <p className="text-fs-12 text-[color:var(--ink2)] text-center">当前显示最近 500 条消息；更早记录可在历史页查看。</p>}
                  {messages.length === 0 && (conversationLoading || conversationError || !currentConversation ? (
                    <p className="text-fs-12 text-[color:var(--ink2)] text-center pt-8" role="status">{conversationLoading ? "正在加载对话…" : conversationError ? "对话加载失败，请在对话列表里重试。" : "在对话列表里点「新建」，开始和自己的分身交流。"}</p>
                  ) : (
                    <div data-chat-openers className="flex flex-col items-center gap-4 pt-8 text-center max-md:pt-4">
                      <p className="text-fs-15 leading-[1.85] text-[color:var(--ink2)]" role="status">{`和 ${agent?.display_name || "你的分身"} 开始新的交流。`}</p>
                      <div role="group" aria-label="开场" className="flex flex-wrap justify-center gap-2">
                        <button type="button" className="chip min-h-10" disabled={conversationLocked || conversationLoading || !currentConversation || imageMode || hasReferenceImages || !!input.trim()} onClick={startChatOpener}>聊聊今天</button>
                        <button type="button" className="chip min-h-10" disabled={!!pendingImage || isReadingImage || isReadingReferences || conversationLocked || conversationLoading || !currentConversation || imageMode || hasReferenceImages} onClick={startDrawOpener}>帮我画一张…</button>
                        <button type="button" className="chip min-h-10" disabled={imageMode || hasReferenceImages || isReadingImage || isReadingReferences || isLoading || conversationLoading || !currentConversation} onClick={startPhotoOpener}>看看我拍的这张图</button>
                      </div>
                    </div>
                  ))}
                  {messages.map((msg, index) => (
                    <div key={`${username}-${currentConversation?.id}-${msg.id}`}>
                    {(index === 0 || beijingDateKey(msg.timestamp) !== beijingDateKey(messages[index - 1].timestamp)) && <div className="mb-7 flex items-center gap-[18px] text-fs-12 tracking-[.32em] text-[color:var(--ink2)]"><span className="h-px flex-1 bg-[color:var(--rule)]" />{formatChineseDate(msg.timestamp)}<span className="h-px flex-1 bg-[color:var(--rule)]" /></div>}
                    <ChatBubble key={`${username}-${currentConversation?.id}-${msg.id}`} message={msg} agentName={agent?.display_name} onDelete={isLoading ? undefined : handleDeleteMessage} onConfirmTts={handleConfirmTts} onDeclineTts={handleDeclineTts}
                      onSpeak={handleSpeakMessage} onStopSpeak={stopTtsByUser} speaking={speakingMessageId === msg.id} speakDisabled={isLoading}
                      onRetryImage={handleRetryImage} onEditImage={handleSelectReferenceImage}
                      selectedReferenceImagePaths={selectedReferenceImagePaths}
                      onCompose={composeSongSection}
                      onOpenNovel={openNovelAt}
                      onOpenDiscuss={openDiscussAt}
                      songCardCompact={projectId => lastSongCardMessageId.get(projectId) !== msg.id}
                      imageRetryDisabled={conversationLocked || conversationLoading || !currentConversation || !!pendingImage || isReadingImage || isReadingReferences} />
                    </div>
                  ))}
                </div>
              </ChatScrollArea>
            </div>
            {showLatestPill && <button type="button" onClick={() => chatScrollRef.current?.scrollToLatest()}
              className="chat-latest chip absolute left-1/2 z-[1] h-8 -translate-x-1/2 gap-1.5 px-3 text-fs-12 bg-[color:var(--mount)] shadow-[0_1px_2px_var(--drop)] bottom-[calc(var(--composer-height)+34px)] max-md:bottom-[calc(var(--composer-height)+var(--tabbar-h)+env(safe-area-inset-bottom)+12px)]">
              <ArrowDown size={12} />回到最新
            </button>}
            <Glaze as="footer" variant="slab" ref={composerRef} className={cn("chat-composer absolute bottom-[18px] left-1/2 z-[2] w-[min(680px,calc(100%-48px))] -translate-x-1/2 rounded-[14px] px-[18px] pb-3 pt-3 max-md:inset-x-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))] max-md:w-full max-md:translate-x-0 max-md:rounded-t-[18px] max-md:rounded-b-none max-md:px-2.5 max-md:pb-1.5 max-md:pt-2", composerCited && "composer-cited")}>
              <div data-chat-composer className="mx-auto max-w-[680px]">
                <div role="status" aria-live="polite">
                  {ttsPlaybackBlocked && <div className="mb-2 flex min-w-0 items-center gap-1 text-fs-12">
                    <span className="min-w-0 flex-1 text-[color:var(--ink2)]">浏览器拦下了自动朗读</span>
                    <button type="button" onClick={resumeBlockedTts} className="btn btn-quiet h-7 shrink-0 px-2.5 text-fs-12 max-md:h-9">
                      <Volume2 size={13} />点此播放
                    </button>
                    <button type="button" onClick={stopTtsByUser} className="btn btn-quiet h-7 shrink-0 px-2.5 text-fs-12 max-md:h-9">不听了</button>
                  </div>}
                  {ttsWaitUntil !== null && <div className="mb-2 flex min-w-0 items-center gap-1 text-fs-12">
                    <span className="min-w-0 flex-1 text-[color:var(--ink2)]">
                      <span aria-hidden="true">朗读限速中，{Math.max(1, Math.ceil((ttsWaitUntil - ttsWaitNow) / 1000))} 秒后接着读</span>
                      <span className="sr-only">朗读限速中，稍后自动接着读</span>
                    </span>
                    <button type="button" onClick={stopTtsByUser} className="btn btn-quiet h-7 shrink-0 px-2.5 text-fs-12 max-md:h-9">不听了</button>
                  </div>}
                  {micNotice && <div className="mb-2 flex min-w-0 items-center gap-1 text-fs-12">
                    <span className="min-w-0 flex-1 text-[color:var(--ink2)]">{micNotice}</span>
                    <button type="button" onClick={() => setMicNotice(null)} className="btn btn-quiet h-7 shrink-0 px-2.5 text-fs-12 max-md:h-9">知道了</button>
                  </div>}
                  {!isLoading && !turnCrisisActive && nextStepHints.length > 0 && (
                    <div className="mb-2 flex flex-wrap items-center gap-1.5" aria-label="下一步建议">
                      {nextStepHints.map((hint) => (
                        <button
                          key={hint.id}
                          type="button"
                          onClick={() => handleRunHint(hint.command)}
                          title={hint.reason}
                          className="chip h-7 max-w-full truncate px-2.5 text-fs-11 text-[color:var(--ink2)] hover:text-[color:var(--ink)] max-md:h-8"
                        >
                          {hint.label}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                {referenceUploadError && <p role="alert" className="mb-2 text-fs-12 text-[color:var(--seal)]">{referenceUploadError}</p>}
                {hasReferenceImages && <div className="mb-2 rounded-[10px] bg-[color:var(--slip)]/50 p-2">
                  <div className="flex max-h-[144px] items-start gap-2 overflow-auto pb-1" aria-label="已选参考图，按编号顺序发送">
                    {selectedReferenceImages.map((image, index) => <div key={`${username}:${currentConversation?.id}:${image.id}`} className="w-[120px] shrink-0">
                      <GeneratedImage imageUrl={referencePreviewUrl(image.source)} variant="reference" referenceIndex={index + 1} compact localPreview={!!image.source.image_base64} />
                      <div className="mt-1 flex items-center justify-between gap-1 px-1 text-[color:var(--ink2)] max-md:gap-0 max-md:px-0">
                        <button type="button" aria-label={`将图${index + 1}前移`} title="前移" disabled={conversationLocked || conversationLoading || isReadingReferences || index === 0}
                          onClick={() => moveReferenceImage(image.id, -1)} className="rounded p-1 hover:bg-[color:var(--slip)] hover:text-[color:var(--ink)] disabled:opacity-30 max-md:grid max-md:h-10 max-md:w-10 max-md:place-items-center max-md:p-0"><ArrowLeft size={12} /></button>
                        <button type="button" aria-label={`将图${index + 1}后移`} title="后移" disabled={conversationLocked || conversationLoading || isReadingReferences || index === selectedReferenceImages.length - 1}
                          onClick={() => moveReferenceImage(image.id, 1)} className="rounded p-1 hover:bg-[color:var(--slip)] hover:text-[color:var(--ink)] disabled:opacity-30 max-md:grid max-md:h-10 max-md:w-10 max-md:place-items-center max-md:p-0"><ArrowRight size={12} /></button>
                        <button type="button" aria-label={`移除参考图${index + 1}`} title="移除这张参考图" disabled={conversationLocked || conversationLoading || isReadingReferences}
                          onClick={() => removeReferenceImage(image.id)} className="ml-auto rounded p-1 hover:bg-[color:var(--seal)]/10 hover:text-[color:var(--seal)] disabled:opacity-30 max-md:grid max-md:h-10 max-md:w-10 max-md:place-items-center max-md:p-0"><X size={12} /></button>
                      </div>
                    </div>)}
                  </div>
                  <p className="mt-1 text-fs-11 leading-relaxed text-[color:var(--ink2)]">
                    {selectedReferenceImagePaths.length === 3 ? "已选满3张。例：用图1的人物、图2的场景、图3的色调。"
                      : selectedReferenceImagePaths.length === 2 ? "例：用图1的人物、图2的场景。还可加入1张参考图。"
                      : "输入修改要求，也可上传本地图片或加入已生成图片，最多3张。"}
                  </p>
                </div>}
                <div className={cn("composer-inner flex flex-col max-md:grid gap-2 rounded-lg px-0 py-0 max-md:bg-[color:var(--tile)] max-md:px-3 max-md:py-1.5", (imageMode || hasReferenceImages) && "composer-with-model")}>
                  <div className="composer-text flex items-end gap-2">
                    {pendingImage && (
                      <div className="flex items-start gap-1.5">
                        <img src={pendingImage} alt="待发送" className="rounded-xl max-h-20 max-w-[120px] object-cover border border-[color:var(--rule)]" />
                        <button type="button" aria-label="移除待发送图片" onClick={() => setPendingImage(null)} className="ml-0.5 h-8 w-8 shrink-0 rounded-full bg-[color:var(--paper)] border border-[color:var(--rule)] flex items-center justify-center hover:bg-[color:var(--seal)] hover:text-[color:var(--btnink)] transition-colors max-md:h-10 max-md:w-10">
                          <X size={10} />
                        </button>
                      </div>
                    )}
                    <textarea ref={textareaRef} value={input} onChange={handleInput} onKeyDown={handleComposerKeyDown}
                      disabled={conversationLoading || !currentConversation}
                      onCompositionStart={() => { isComposingRef.current = true; }}
                      onCompositionEnd={() => { isComposingRef.current = false; }}
                      placeholder={hasReferenceImages ? "描述修改要求，可用图1、图2、图3指定各图用途…" : imageMode ? "描述想生成的画面、风格和细节…" : pendingImage ? "说点什么…（可选）" : "说点什么…"} rows={1}
                      className="min-w-0 flex-1 resize-none bg-transparent text-fs-16.5 text-[color:var(--ink)] placeholder:text-[color:var(--ink2)] outline-none py-1 leading-relaxed max-h-[120px] max-md:text-fs-16.5"
                    />
                  </div>
                  <div className="composer-toolbar flex max-md:contents flex-wrap items-center justify-between gap-2">
                    <div className="composer-mode-tools flex max-md:contents flex-wrap items-center gap-2">
                    <div className="composer-tools flex flex-wrap items-center gap-2 text-fs-11">
                      <ComposerImageMenu
                        active={imageMode || hasReferenceImages}
                        items={[
                          {
                            key: "see",
                            label: "发图给 Chloe 看",
                            description: "Chloe 看图后回答",
                            disabled: imageMode || hasReferenceImages || isReadingImage || isReadingReferences || isLoading || conversationLoading || !currentConversation,
                            title: hasReferenceImages ? "取消参考后可发送看图聊天附件" : imageMode ? "返回聊天后可发送看图聊天附件" : "发送看图聊天附件",
                            onSelect: () => fileInputRef.current?.click(),
                          },
                          {
                            key: "generate",
                            label: "生成图片",
                            description: "用文字描述画一张新图",
                            disabled: !!pendingImage || isReadingImage || isReadingReferences || conversationLocked || conversationLoading || !currentConversation || imageMode || hasReferenceImages,
                            title: pendingImage || isReadingImage ? "请先移除待发送图片，再切换到生成图片" : "用文字描述生成一张图片",
                            onSelect: () => setImageMode(true),
                          },
                          {
                            key: "edit",
                            label: "改一张图",
                            description: "上传 1–3 张参考图，再说明怎么改",
                            disabled: conversationLocked || conversationLoading || !currentConversation || !!pendingImage || isReadingImage || isReadingReferences || selectedReferenceImages.length >= 3,
                            title: pendingImage ? "请先移除普通待发送图片" : selectedReferenceImages.length >= 3 ? "最多3张参考图，请先移除一张" : "选择 PNG、JPEG 或 WebP；每张不超过5MB，发送修改要求时才上传",
                            onSelect: () => referenceFileInputRef.current?.click(),
                          },
                        ]}
                      />
                      <input ref={referenceFileInputRef} type="file" multiple accept="image/png,image/jpeg,image/webp" onChange={handlePickReferenceImages} className="hidden" />
                      {isReadingReferences && <span role="status" className="text-[color:var(--ink2)]">正在读取并检查参考图…</span>}
                      {hasReferenceImages ? <>
                        <span className="chip chip-on"><PencilLine size={12} />修改图片</span>
                        <span role="status" className="text-[color:var(--ink)]">参考图 {selectedReferenceImagePaths.length}/3</span>
                        <span className="text-[color:var(--ink2)]">尺寸跟随图1</span>
                      </> : imageMode ? <>
                        <span className="chip chip-on">生成图片</span>
                        <div role="group" aria-label="图片比例" className="flex items-center gap-1">
                          {(["1:1", "16:9", "9:16"] as const).map(ratio => <button key={ratio} type="button" aria-pressed={aspectRatio === ratio} disabled={isLoading}
                            onClick={() => setAspectRatio(ratio)} className={cn("chip h-6 px-2 max-md:h-10", aspectRatio === ratio && "chip-on")}>
                            {ratio}
                          </button>)}
                        </div>
                      </> : <>
                        {pendingImage && <span className="text-[color:var(--ink2)]">先移除待发送图片，即可切换生成模式</span>}
                        {isReadingImage && <span role="status" className="text-[color:var(--ink2)]">正在读取图片…</span>}
                      </>}
                    </div>
                    {(imageMode || hasReferenceImages) && imageModelGroup}
                    {hasReferenceImages ? (
                      <button type="button" disabled={conversationLocked || conversationLoading || isReadingReferences} onClick={clearReferenceImages} className="composer-mode-exit ml-auto flex items-center gap-1 text-fs-11 text-[color:var(--ink2)] hover:text-[color:var(--ink)] disabled:opacity-40 max-md:min-h-10"><X size={11} />全部取消</button>
                    ) : imageMode && (
                      <button type="button" disabled={isLoading} onClick={() => setImageMode(false)} className="composer-mode-exit ml-auto flex items-center gap-1 text-fs-11 text-[color:var(--ink2)] hover:text-[color:var(--ink)] disabled:opacity-40 max-md:min-h-10"><X size={11} />返回聊天</button>
                    )}
                    </div>
                    <div className="composer-actions flex items-center gap-0.5 ml-auto shrink-0">
                    <input ref={fileInputRef} type="file" accept="image/*" onChange={handlePickImage} className="hidden" />
                    <VoiceButton
                      disabled={conversationLoading || !currentConversation}
                      dictating={inlineRecording}
                      holding={recording}
                      onTap={toggleInlineVoice}
                      onHoldStart={() => setRecording(true)}
                      onHoldEnd={() => { asrSessionRef.current += 1; setRecording(false); }}
                    />
                    {isLoading ? (
                      <button type="button" onClick={handleStopGeneration} aria-label="停止生成" className="btn btn-quiet h-9 px-4 tracking-[.2em] max-md:h-10">停止</button>
                    ) : (
                      <button onClick={() => handleSend()} aria-label={hasReferenceImages ? "修改图片" : imageMode ? "生成图片" : "发送消息"} disabled={isLoading || isReadingImage || isReadingReferences || conversationLoading || !currentConversation || (!input.trim() && !pendingImage)}
                        className="btn btn-primary h-9 px-4 tracking-[.2em] max-md:h-10"
                      >{hasReferenceImages ? "修改" : imageMode ? "生成" : "发送"}</button>
                    )}
                    </div>
                  </div>
                </div>
                {voiceText && <p className="mt-2 text-fs-12 text-[color:var(--ink2)]">{voiceText}</p>}
                <ChatModelFooter key={username} username={username} settingsOpen={settingsOpen} chatMode={!imageMode && !hasReferenceImages} loading={isLoading} balance={strawberryBalance} />
              </div>
            </Glaze>
            {toastMessage && <div className="chat-toast" role="status" aria-live="polite">{toastMessage}</div>}
          </div>
          <DeskDock
            owner={username}
            open={deskOpen}
            onOpenChange={setDeskOpenPersisted}
            studioAllowed={studioAllowed}
            composerHeight={composerHeight}
            focus={deskFocus}
            onAsk={askFromDesk}
            onOpenNovel={openNovelAt}
            onOpenNovelShelf={() => setDrawer("novel")}
            onOpenStudio={openStudioAt}
            onOpenSettings={() => { setSettingsTab("settings"); setDrawer("settings"); }}
            workspaceNav={desktopWorkspaceNav}
          />
        </div>
      </div>

      {/* 分身直接复用管理组件，点击即时展开，不依赖整页路由切换。 */}
      <Glaze as="section" variant="panel"
        id="agent-drawer"
        ref={agentPanelRef}
        aria-label="分身管理"
        aria-hidden={!agentOpen}
        inert={!agentOpen}
        tabIndex={-1}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            closeDrawer();
            focusVisibleDrawerTrigger("agent-drawer");
          }
        }}
        className="fixed top-3 bottom-3 right-3 z-[55] flex flex-col outline-none max-md:left-0 max-md:top-0 max-md:right-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]! max-md:w-screen! max-md:rounded-none max-md:pt-[env(safe-area-inset-top)] drawer-panel"
        style={{
          width: "min(960px, calc(100vw - var(--rail-w) - 12px))",
          borderLeft: "1px solid var(--rule)",
          ...drawerStyle(agentOpen),
        }}
      >
        <div className="flex shrink-0 items-center justify-between border-b px-4 py-2" style={{ borderColor: "var(--rule)" }}>
          <span className="text-fs-12 text-[color:var(--ink2)]">分身</span>
          <button type="button" onClick={closeDrawer} aria-label="收起分身面板" className="flex h-8 w-8 items-center justify-center rounded text-[color:var(--ink2)] hover:bg-[color:var(--slip)] hover:text-[color:var(--ink)] max-md:h-10 max-md:w-10">
            <X size={14} />
          </button>
        </div>
        {agentOpen && <MyAgentWorkspace embedded onSaved={updateAgent} />}
      </Glaze>

      <Glaze as="section" variant="panel"
        id="exchange-drawer"
        ref={exchangePanelRef}
        aria-label="分身广场"
        aria-hidden={!exchangeOpen}
        inert={!exchangeOpen}
        tabIndex={-1}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            closeDrawer();
            focusVisibleDrawerTrigger("exchange-drawer");
          }
        }}
        className="fixed top-3 bottom-3 right-3 z-[55] flex flex-col outline-none max-md:left-0 max-md:top-0 max-md:right-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]! max-md:w-screen! max-md:rounded-none max-md:pt-[env(safe-area-inset-top)] drawer-panel"
        style={{
          width: "min(960px, calc(100vw - var(--rail-w) - 12px))",
          borderLeft: "1px solid var(--rule)",
          ...drawerStyle(exchangeOpen),
        }}
      >
        <div className="flex shrink-0 items-center justify-between border-b px-4 py-2" style={{ borderColor: "var(--rule)" }}>
          <span className="text-fs-12 text-[color:var(--ink2)]">分身广场</span>
          <button type="button" onClick={closeDrawer} aria-label="收起分身广场" className="flex h-8 w-8 items-center justify-center rounded text-[color:var(--ink2)] hover:bg-[color:var(--slip)] hover:text-[color:var(--ink)] max-md:h-10 max-md:w-10"><X size={14} /></button>
        </div>
        {exchangeOpen && <AgentExchangeWorkspace embedded onOpenMyAgent={() => setDrawer("agent")} />}
      </Glaze>

      {/* 世界抽屉 — 从右侧滑出，覆盖 2/3 聊天区；不卸载 iframe，重开秒回原状态 */}
      <Glaze variant="panel"
        id="plaza-drawer"
        lens={false}
        backdrop={false}
        className="fixed top-3 bottom-3 right-3 z-[55] flex flex-col overflow-hidden max-md:left-0 max-md:top-0 max-md:right-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]! max-md:w-screen! max-md:rounded-none max-md:pt-[env(safe-area-inset-top)] drawer-panel"
        style={{
          width: "calc((100vw - var(--rail-w) - 12px) * 2 / 3)",
          borderLeft: "1px solid var(--rule)",
          ...drawerStyle(plazaOpen),
          willChange: "transform",
        }}
      >
        <div className="flex shrink-0 items-center justify-between border-b px-4 py-2" style={{ background: "var(--hi)", borderColor: "var(--rule)" }}>
          <span className="text-fs-12 text-[color:var(--ink2)]">世界</span>
          <div className="flex items-center gap-1 max-md:[&>button]:min-h-10">
            <button type="button" onClick={() => setWorldTab("plaza")} className={cn("chip", worldTab === "plaza" && "chip-on")}>热点与帖子</button>
            <button type="button" onClick={() => setWorldTab("match")} className={cn("chip", worldTab === "match" && "chip-on")}>匹配</button>
            <button
              onClick={closeDrawer}
              className="h-8 w-8 flex items-center justify-center rounded text-[color:var(--ink2)] hover:bg-[color:var(--slip)] hover:text-[color:var(--ink)] max-md:h-10 max-md:w-10"
              title="收起" aria-label="收起"
            >
              <X size={14} />
            </button>
          </div>
        </div>
        {username ? (
          <iframe ref={plazaFrameRef} src={worldTab === "plaza" ? "/plaza?embed=1" : "/match?embed=1"} onLoad={() => postEmbedVisibility(plazaFrameRef.current, drawer === "plaza")} className="flex-1 w-full border-0" />
        ) : (
          <div role="status" className="flex-1 p-5 text-fs-13 text-[color:var(--ink2)]">正在加载身份…</div>
        )}
      </Glaze>

      {/* 设置抽屉 — 「我的」作为账户标签并入设置。 */}
      <Glaze variant="panel"
        id="settings-drawer"
        lens={false}
        backdrop={false}
        className="fixed top-3 bottom-3 right-3 z-[55] flex flex-col overflow-hidden max-md:left-0 max-md:top-0 max-md:right-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]! max-md:w-screen! max-md:rounded-none max-md:pt-[env(safe-area-inset-top)] drawer-panel"
        style={{
          width: "calc((100vw - var(--rail-w) - 12px) * 2 / 3)",
          borderLeft: "1px solid var(--rule)",
          ...drawerStyle(settingsOpen),
          willChange: "transform",
        }}
      >
        <div className="flex shrink-0 items-center justify-between border-b px-4 py-2" style={{ background: "var(--hi)", borderColor: "var(--rule)" }}>
          <span className="text-fs-12 text-[color:var(--ink2)]">设置</span>
          <div className="flex items-center gap-1 max-md:[&>button]:min-h-10">
            <button type="button" onClick={() => setSettingsTab("settings")} className={cn("chip", settingsTab === "settings" && "chip-on")}>设置</button>
            <button type="button" onClick={() => setSettingsTab("profile")} className={cn("chip", settingsTab === "profile" && "chip-on")}>账户</button>
            <button
              onClick={closeDrawer}
              className="h-8 w-8 flex items-center justify-center rounded text-[color:var(--ink2)] hover:bg-[color:var(--slip)] hover:text-[color:var(--ink)] max-md:h-10 max-md:w-10"
              title="收起" aria-label="收起"
            >
              <X size={14} />
            </button>
          </div>
        </div>
        {username ? (
          <iframe ref={settingsFrameRef} src={settingsTab === "settings" ? "/settings?embed=1" : "/profile?embed=1"} onLoad={() => postEmbedVisibility(settingsFrameRef.current, drawer === "settings")} className="flex-1 w-full border-0" />
        ) : (
          <div role="status" className="flex-1 p-5 text-fs-13 text-[color:var(--ink2)]">正在加载身份…</div>
        )}
      </Glaze>

      {/* 书斋抽屉与设置使用相同外壳；关闭后保留 iframe 中的页面状态。 */}
      <Glaze variant="panel"
        id="novel-drawer"
        ref={novelPanelRef}
        tabIndex={-1}
        aria-label="书斋"
        aria-hidden={!novelOpen}
        inert={!novelOpen}
        onKeyDown={event => {
          if (event.key === "Escape") { closeDrawer(); focusVisibleDrawerTrigger("novel-drawer"); }
        }}
        lens={false}
        backdrop={false}
        className="fixed top-3 bottom-3 right-3 z-[55] flex flex-col overflow-hidden outline-none max-md:left-0 max-md:top-0 max-md:right-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]! max-md:w-screen! max-md:rounded-none max-md:pt-[env(safe-area-inset-top)] drawer-panel"
        style={{
          width: "calc((100vw - var(--rail-w) - 12px) * 2 / 3)",
          borderLeft: "1px solid var(--rule)",
          ...drawerStyle(novelOpen),
          willChange: "transform",
        }}
      >
        <div className="flex shrink-0 items-center justify-between border-b px-4 py-2" style={{ background: "var(--hi)", borderColor: "var(--rule)" }}>
          <span className="text-fs-12 text-[color:var(--ink2)]">书斋</span>
          <button type="button" onClick={() => { closeDrawer(); focusVisibleDrawerTrigger("novel-drawer"); }}
            className="h-8 w-8 flex items-center justify-center rounded text-[color:var(--ink2)] hover:bg-[color:var(--slip)] hover:text-[color:var(--ink)] max-md:h-10 max-md:w-10"
            title="收起书斋" aria-label="收起书斋"><X size={14} /></button>
        </div>
        {username ? <iframe ref={novelFrameRef} title="书斋工作区" src={novelFrameSrc} onLoad={() => postEmbedVisibility(novelFrameRef.current, drawer === "novel")} className="min-h-0 w-full flex-1 border-0" />
          : <div role="status" className="flex-1 p-5 text-fs-13 text-[color:var(--ink2)]">正在加载身份…</div>}
      </Glaze>

      {/* 工作室仅在当前账号通过访问检查后挂载，关闭后保留工作区状态。 */}
      <Glaze variant="panel"
        id="studio-drawer"
        ref={studioPanelRef}
        tabIndex={-1}
        aria-label="工作室"
        aria-hidden={!studioOpen}
        inert={!studioOpen}
        onKeyDown={event => {
          if (event.key === "Escape") { closeDrawer(); focusVisibleDrawerTrigger("studio-drawer"); }
        }}
        lens={false}
        backdrop={false}
        className="fixed top-3 bottom-3 right-3 z-[55] flex flex-col overflow-hidden outline-none max-md:left-0 max-md:top-0 max-md:right-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]! max-md:w-screen! max-md:rounded-none max-md:pt-[env(safe-area-inset-top)] drawer-panel"
        style={{
          width: "calc((100vw - var(--rail-w) - 12px) * 2 / 3)",
          borderLeft: "1px solid var(--rule)",
          ...drawerStyle(studioOpen),
          willChange: "transform",
        }}
      >
        <div className="flex shrink-0 items-center justify-between border-b px-4 py-2" style={{ background: "var(--hi)", borderColor: "var(--rule)" }}>
          <span className="text-fs-12 tracking-[.24em] text-[color:var(--ink2)]">工作室</span>
          <button type="button" onClick={() => { closeDrawer(); focusVisibleDrawerTrigger("studio-drawer"); }}
            className="flex h-10 w-10 items-center justify-center rounded text-[color:var(--ink2)] hover:bg-[color:var(--slip)] hover:text-[color:var(--ink)]"
            title="收起工作室" aria-label="收起工作室"><X size={14} /></button>
        </div>
        {studioAllowed ? <iframe key={username} ref={studioFrameRef} title="短片工作室工作区" src="/studio?embed=1" onLoad={() => postEmbedVisibility(studioFrameRef.current, drawer === "studio")} className="min-h-0 w-full flex-1 border-0" />
          : <div role="status" className="flex-1 p-5 text-fs-13 text-[color:var(--ink2)]">暂未开放</div>}
      </Glaze>

      {/* 讨论群仅在当前账号通过访问检查后挂载，关闭后保留工作区状态。 */}
      <Glaze variant="panel"
        id="discuss-drawer"
        ref={discussPanelRef}
        tabIndex={-1}
        aria-label="讨论群"
        aria-hidden={!discussOpen}
        inert={!discussOpen}
        onKeyDown={event => {
          if (event.key === "Escape") { closeDrawer(); focusVisibleDrawerTrigger("discuss-drawer"); }
        }}
        lens={false}
        backdrop={false}
        className="fixed top-3 bottom-3 right-3 z-[55] flex flex-col overflow-hidden outline-none max-md:left-0 max-md:top-0 max-md:right-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]! max-md:w-screen! max-md:rounded-none max-md:pt-[env(safe-area-inset-top)] drawer-panel"
        style={{
          width: "calc((100vw - var(--rail-w) - 12px) * 2 / 3)",
          borderLeft: "1px solid var(--rule)",
          ...drawerStyle(discussOpen),
          willChange: "transform",
        }}
      >
        <div className="flex shrink-0 items-center justify-between border-b px-4 py-2" style={{ background: "var(--hi)", borderColor: "var(--rule)" }}>
          <span className="text-fs-12 tracking-[.24em] text-[color:var(--ink2)]">讨论群</span>
          <button type="button" onClick={() => { closeDrawer(); focusVisibleDrawerTrigger("discuss-drawer"); }}
            className="flex h-10 w-10 items-center justify-center rounded text-[color:var(--ink2)] hover:bg-[color:var(--slip)] hover:text-[color:var(--ink)]"
            title="收起讨论群" aria-label="收起讨论群"><X size={14} /></button>
        </div>
        {discussAllowed ? <iframe key={username} ref={discussFrameRef} title="讨论群工作区" src="/discuss?embed=1" onLoad={() => postEmbedVisibility(discussFrameRef.current, drawer === "discuss")} className="min-h-0 w-full flex-1 border-0" />
          : <div role="status" className="flex-1 p-5 text-fs-13 text-[color:var(--ink2)]">暂未开放</div>}
      </Glaze>

      {/* 抽屉外部点击关闭 — 任一右侧抽屉打开时铺一层透明背板，盖在抽屉之下、聊天区之上。
          z-50 < 抽屉 z-55；遮罩铺满全宽，抽屉关闭即可回到对话。 */}
      {anyDrawerOpen && (
        <div
          className="fixed left-0 top-0 right-0 bottom-0 z-50 bg-[color:var(--scrim)] max-md:left-0 max-md:bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))]"
          onClick={closeDrawer}
          aria-hidden
        />
      )}

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onNewChat={() => { setPaletteOpen(false); void handleNewChat(); }}
        onToggleDesk={() => { setPaletteOpen(false); setDeskOpenPersisted(!deskOpen); }}
        deskOpen={deskOpen}
        conversations={conversations}
        currentConversationId={currentConversation?.id}
        onSelectConversation={(id) => { setPaletteOpen(false); void handleSelectConversation(id); }}
        onOpenDrawer={(name) => {
          setPaletteOpen(false);
          if (name === "studio" && !studioAllowed) return;
          if (name === "discuss" && !discussAllowed) return;
          if (name === "plaza") setWorldTab("plaza");
          if (name === "settings") setSettingsTab("settings");
          closeMobilePanelsFromNavigation();
          if (drawer !== name && typeof window !== "undefined" && window.matchMedia("(width < 1200px)").matches) {
            setDeskOpen(false);
          }
          setDrawer(name);
        }}
        studioAllowed={studioAllowed}
        discussAllowed={discussAllowed}
        username={username}
        nextStepHints={nextStepHints}
        onRunHint={handleRunHint}
      />

      <ChatMobileNav
        onChatClick={closeDrawer}
        onAgentClick={() => toggleDrawer("agent")}
        agentActive={agentOpen}
        onExchangeClick={() => toggleDrawer("exchange")}
        exchangeActive={exchangeOpen}
        onPlazaClick={(tab) => { setWorldTab(tab); toggleDrawer("plaza"); }}
        plazaActive={plazaOpen}
        worldTab={worldTab}
        onSettingsClick={(tab) => { setSettingsTab(tab); toggleDrawer("settings"); }}
        settingsActive={settingsOpen}
        settingsTab={settingsTab}
        onDeskClick={() => setDeskOpenPersisted(true)}
        deskActive={deskOpen}
        onNovelClick={() => toggleDrawer("novel")}
        novelActive={novelOpen}
        onStudioClick={() => { if (studioAllowed) toggleDrawer("studio"); }}
        studioActive={studioOpen}
        studioAccessAllowed={studioAllowed}
        onDiscussClick={() => { if (discussAllowed) toggleDrawer("discuss"); }}
        discussActive={discussOpen}
        discussAccessAllowed={discussAllowed}
        onSheetOpenChange={setMobileSheetOpen}
        registerSheetClose={registerMobileSheetClose}
      />

    </div>
  );
}
