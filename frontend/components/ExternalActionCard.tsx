"use client";

import { useEffect, useRef, useState } from "react";
import { formatBeijingDateTime } from "@/lib/beijingTime";
import {
  cancelExternalActionCard,
  confirmExternalActionCard,
  externalActionCardStatusInfo,
  externalActionConflictHint,
  externalToolRiskBadge,
  externalToolsErrorMessage,
  getExternalActionCard,
  isActionCardExpired,
  isExternalToolsConflictError,
  isExternalToolsUnavailableError,
  stripToolEnvelopeForDisplay,
  type BadgeTone,
  type ExternalActionField,
} from "@/lib/externalTools";

export interface ExternalActionCardInput {
  subtype?: string;
  card_id?: string;
  source?: string;
  title?: string;
  namespaced_name?: string;
  risk_level?: string;
  risk_label?: string;
  fields?: ExternalActionField[];
  omitted_fields_count?: number;
  warnings?: string[];
  status?: string;
  result_text?: string;
  expires_at?: string;
  created_at?: string;
  updated_at?: string;
}

export interface ExternalActionCardProps {
  card: ExternalActionCardInput;
}

function statusTextClass(tone: BadgeTone): string {
  if (tone === "danger") return "text-[color:var(--seal)]";
  if (tone === "amber") return "text-[color:var(--ink)]";
  return "text-[color:var(--ink2)]";
}

function formatExpiry(expiresAt: string | undefined): string {
  if (!expiresAt) return "";
  const normalized = /[zZ]$|[+-]\d\d:\d\d$/.test(expiresAt)
    ? expiresAt
    : `${expiresAt.replace(" ", "T")}Z`;
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? "" : formatBeijingDateTime(date, true);
}

const RESULT_PREVIEW_LIMIT = 240;

export default function ExternalActionCard({ card }: ExternalActionCardProps) {
  const incomingCardId = (card.card_id || "").trim();
  const [override, setOverride] = useState<{
    cardId: string;
    patch: Partial<ExternalActionCardInput>;
  } | null>(null);
  const [busyAction, setBusyAction] = useState<"confirm" | "cancel" | "refresh" | null>(null);
  const [actionError, setActionError] = useState("");
  const [resultExpanded, setResultExpanded] = useState(false);
  const busyRef = useRef(false);
  const actionControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      actionControllerRef.current?.abort();
    };
  }, []);

  const activePatch = override && override.cardId === incomingCardId ? override.patch : null;
  const view: ExternalActionCardInput = activePatch
    ? {
        ...card,
        ...activePatch,
        fields: activePatch.fields?.length ? activePatch.fields : card.fields,
        warnings: activePatch.warnings?.length ? activePatch.warnings : card.warnings,
      }
    : card;

  const cardId = (view.card_id || "").trim();
  const rawStatus = view.status || "pending";

  useEffect(() => {
    if (!cardId || rawStatus !== "pending") return;
    const controller = new AbortController();
    getExternalActionCard(cardId, controller.signal)
      .then(fresh => {
        if (controller.signal.aborted) return;
        setOverride(prev => ({
          cardId,
          patch: {
            ...(prev && prev.cardId === cardId ? prev.patch : {}),
            ...fresh,
            card_id: fresh.card_id || cardId,
          },
        }));
      })
      .catch(() => {
        // Keep initial snapshot silently if sync fails or feature is disabled.
      });
    return () => controller.abort();
  }, [cardId, rawStatus]);

  const expired = isActionCardExpired({ status: rawStatus, expires_at: view.expires_at });
  const effectiveStatus = expired && rawStatus === "pending" ? "expired" : rawStatus;
  const statusInfo = externalActionCardStatusInfo(effectiveStatus);
  const riskBadge = externalToolRiskBadge(view.risk_level || "confirm_write");
  const riskText = view.risk_label || riskBadge.label;
  const titleText = view.title || view.source || view.namespaced_name || "外部操作确认";
  const fields = Array.isArray(view.fields) ? view.fields : [];
  const omittedCount = typeof view.omitted_fields_count === "number" ? view.omitted_fields_count : 0;
  const warnings = Array.isArray(view.warnings) ? view.warnings.filter(Boolean) : [];
  const expiryText = formatExpiry(view.expires_at);
  const cleanResult = stripToolEnvelopeForDisplay(view.result_text || "");
  const isLongResult = cleanResult.length > RESULT_PREVIEW_LIMIT;
  const shownResult = isLongResult && !resultExpanded
    ? `${cleanResult.slice(0, RESULT_PREVIEW_LIMIT)}……`
    : cleanResult;

  const mergeOverride = (targetCardId: string, patch: Partial<ExternalActionCardInput>) => {
    setOverride(prev => ({
      cardId: targetCardId,
      patch: {
        ...(prev && prev.cardId === targetCardId ? prev.patch : {}),
        ...patch,
      },
    }));
  };

  const syncLiveCard = async (signal: AbortSignal) => {
    if (!cardId) return;
    try {
      const fresh = await getExternalActionCard(cardId, signal);
      if (signal.aborted) return;
      mergeOverride(cardId, { ...fresh, card_id: fresh.card_id || cardId });
    } catch {
      // Best-effort refresh after conflict.
    }
  };

  const handleRefresh = async () => {
    if (!cardId || busyRef.current) return;
    busyRef.current = true;
    setBusyAction("refresh");
    setActionError("");
    const controller = new AbortController();
    actionControllerRef.current = controller;
    try {
      const fresh = await getExternalActionCard(cardId, controller.signal);
      if (controller.signal.aborted) return;
      mergeOverride(cardId, { ...fresh, card_id: fresh.card_id || cardId });
    } catch (cause) {
      if (controller.signal.aborted) return;
      if (isExternalToolsUnavailableError(cause)) {
        setActionError("外部工具服务当前未开启，无法刷新操作卡状态。");
      } else {
        setActionError(externalToolsErrorMessage(cause, "暂时无法刷新状态，请稍后再试"));
      }
    } finally {
      busyRef.current = false;
      if (!controller.signal.aborted) setBusyAction(null);
    }
  };

  const handleConfirm = async () => {
    if (!cardId || busyRef.current || !statusInfo.actionable) return;
    busyRef.current = true;
    setBusyAction("confirm");
    setActionError("");
    const controller = new AbortController();
    actionControllerRef.current = controller;
    try {
      const result = await confirmExternalActionCard(cardId, controller.signal);
      if (controller.signal.aborted) return;
      mergeOverride(cardId, {
        status: result.status || "executed",
        result_text: result.result_text ?? view.result_text ?? "",
      });
    } catch (cause) {
      if (controller.signal.aborted) return;
      if (isExternalToolsConflictError(cause)) {
        const detail = cause instanceof Error ? cause.message : "";
        setActionError(externalActionConflictHint(detail));
        await syncLiveCard(controller.signal);
      } else {
        setActionError(externalToolsErrorMessage(cause, "执行确认失败，请稍后重试"));
      }
    } finally {
      busyRef.current = false;
      if (!controller.signal.aborted) setBusyAction(null);
    }
  };

  const handleCancel = async () => {
    if (!cardId || busyRef.current || !statusInfo.actionable) return;
    busyRef.current = true;
    setBusyAction("cancel");
    setActionError("");
    const controller = new AbortController();
    actionControllerRef.current = controller;
    try {
      const result = await cancelExternalActionCard(cardId, controller.signal);
      if (controller.signal.aborted) return;
      mergeOverride(cardId, {
        status: result.status || "cancelled",
      });
    } catch (cause) {
      if (controller.signal.aborted) return;
      if (isExternalToolsConflictError(cause)) {
        const detail = cause instanceof Error ? cause.message : "";
        setActionError(externalActionConflictHint(detail));
        await syncLiveCard(controller.signal);
      } else {
        setActionError(externalToolsErrorMessage(cause, "取消操作失败，请稍后重试"));
      }
    } finally {
      busyRef.current = false;
      if (!controller.signal.aborted) setBusyAction(null);
    }
  };

  const hasFieldsSection = fields.length > 0 || omittedCount > 0;
  const dotClass =
    statusInfo.tone === "danger"
      ? "card-glaze-dot card-glaze-dot-seal"
      : "card-glaze-dot";

  return (
    <div className="ceramic-card w-[380px] max-w-full overflow-hidden">
      <div className="space-y-1.5 px-4 py-3.5">
        <div className="flex items-baseline justify-between gap-3">
          <p className="min-w-0 flex-1 break-words text-fs-15 leading-[1.5] text-[color:var(--ink)] text-balance">
            {titleText}
          </p>
          {cardId && (
            <button
              type="button"
              className="btn btn-quiet h-auto min-h-7 shrink-0 px-1.5 py-0.5 text-fs-12 leading-[1.5] mobile:-my-2 disabled:opacity-50"
              disabled={busyAction !== null}
              onClick={() => void handleRefresh()}
            >
              {busyAction === "refresh" ? "刷新中…" : "刷新"}
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-fs-12 leading-[1.5] text-[color:var(--ink2)]">
          <span className={dotClass} aria-hidden="true" />
          <span className={statusTextClass(statusInfo.tone)}>{statusInfo.label}</span>
          <span aria-hidden="true">·</span>
          <span className={riskBadge.tone === "danger" ? "text-[color:var(--seal)]" : undefined}>
            {riskText}
          </span>
          {expiryText && (
            <>
              <span aria-hidden="true">·</span>
              <span className="readout text-fs-12 text-[color:var(--ink2)]">
                有效期至 {expiryText}
              </span>
            </>
          )}
        </div>
      </div>

      {warnings.length > 0 && (
        <div className="space-y-1 border-t border-[color:var(--rule)] px-4 py-2.5 text-fs-12 leading-[1.7] text-[color:var(--seal)] text-pretty">
          {warnings.map((warning, index) => (
            <p key={index} className="break-words">
              {warning}
            </p>
          ))}
        </div>
      )}

      {hasFieldsSection && (
        <div className="space-y-2 border-y border-[color:var(--rule)] bg-[color:var(--mount)] px-4 py-3">
          {fields.length > 0 && (
            <dl className="space-y-1.5">
              {fields.map((field, index) => (
                <div
                  key={`${field.key}-${index}`}
                  className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 text-fs-12 leading-[1.6]"
                >
                  <dt className="shrink-0 text-[color:var(--ink2)]">{field.key}</dt>
                  <dd className="min-w-0 break-words text-right tabular-nums text-[color:var(--ink)]">
                    {field.value}
                  </dd>
                </div>
              ))}
            </dl>
          )}
          {omittedCount > 0 && (
            <p className="text-fs-12 text-[color:var(--ink2)]">
              另有 {omittedCount} 项参数未展开。
            </p>
          )}
        </div>
      )}

      <div
        className={`space-y-2.5 px-4 py-3.5 ${hasFieldsSection ? "" : "border-t border-[color:var(--rule)]"}`}
      >
        {statusInfo.actionable && cardId ? (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="btn btn-primary min-h-10 px-4 text-fs-13 disabled:opacity-50"
              disabled={busyAction !== null}
              onClick={() => void handleConfirm()}
            >
              {busyAction === "confirm" ? "正在执行…" : "确认执行"}
            </button>
            <button
              type="button"
              className="btn btn-quiet min-h-10 px-3 text-fs-13 disabled:opacity-50"
              disabled={busyAction !== null}
              onClick={() => void handleCancel()}
            >
              {busyAction === "cancel" ? "正在取消…" : "取消"}
            </button>
          </div>
        ) : statusInfo.actionable && !cardId ? (
          <p className="text-fs-12 leading-[1.65] text-[color:var(--ink2)] text-pretty">
            请刷新当前会话以同步确认卡编号后再操作。
          </p>
        ) : (
          <p className="text-fs-12 leading-[1.65] text-[color:var(--ink2)] text-pretty">
            {effectiveStatus === "executed"
              ? "该外部操作已完成执行。"
              : effectiveStatus === "cancelled"
                ? "已取消该外部操作，未向外部服务发起写入。"
                : effectiveStatus === "expired"
                  ? "该确认卡已过期，未执行任何操作。"
                  : effectiveStatus === "invalidated"
                    ? "外部服务配置或能力定义已变更，该确认卡已失效。"
                    : effectiveStatus === "executing"
                      ? "正在执行外部操作，可稍后点击右上角刷新查看结果。"
                      : "该外部操作未能完成，请查看下方说明。"}
          </p>
        )}

        {shownResult && (
          <div className="space-y-1.5 rounded-[8px] bg-[color:var(--mount)] px-3.5 py-2.5">
            <p className="text-fs-12 text-[color:var(--ink2)]">执行结果摘要</p>
            <p className="whitespace-pre-wrap break-words text-fs-12 leading-[1.7] text-[color:var(--ink)] text-pretty">
              {shownResult}
            </p>
            {isLongResult && (
              <button
                type="button"
                className="btn btn-quiet h-7 px-0 text-fs-12"
                onClick={() => setResultExpanded(prev => !prev)}
              >
                {resultExpanded ? "收起结果" : "展开全部"}
              </button>
            )}
          </div>
        )}

        {actionError && (
          <p
            role="alert"
            className="break-words text-fs-12 leading-[1.7] text-[color:var(--seal)] text-pretty"
          >
            {actionError}
          </p>
        )}
      </div>
    </div>
  );
}
