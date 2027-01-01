"use client";

import { useCallback, useEffect, useState } from "react";
import { useAccountRequest } from "@/lib/useAccountIdentity";
import { useConfirm } from "@/components/ConfirmDialog";
import { formatBeijingDateTime } from "@/lib/beijingTime";
import {
  applyPatchedLesson,
  deleteEvolutionLesson,
  evolutionDomainLabel,
  evolutionErrorMessage,
  evolutionStatusInfo,
  fetchEvolutionLessons,
  formatEvolutionTimestampMs,
  isEvolutionConflictError,
  updateEvolutionLesson,
  type EvolutionBadgeTone,
  type EvolutionLesson,
  type EvolutionLessonAction,
} from "@/lib/evolutionMemory";

const noteClass = "max-w-[65ch] text-fs-13 leading-[1.85] text-[color:var(--ink2)] text-pretty";

const EXTRA_DOMAIN_LABELS: Record<string, string> = {
  writing: "写作",
  workflow: "流程",
  style: "风格",
  tone: "语气",
  format: "排版",
  coding: "编程",
  code: "代码",
  chat: "对话",
  planning: "规划",
  summary: "摘要",
  research: "调研",
  calendar: "日程",
  schedule: "日程",
  communication: "沟通",
  translation: "翻译",
  reading: "阅读",
  memory: "记忆",
  tools: "工具",
  safety: "安全",
  productivity: "效率",
};

function displayDomainLabel(domain: string): string {
  const key = (domain || "").trim().toLowerCase();
  if (key && EXTRA_DOMAIN_LABELS[key]) return EXTRA_DOMAIN_LABELS[key];
  return evolutionDomainLabel(domain);
}

function statusToneClass(tone: EvolutionBadgeTone): string {
  if (tone === "danger") return "text-[color:var(--seal)]";
  if (tone === "amber") return "text-[color:var(--ink)]";
  return "text-[color:var(--ink2)]";
}

function formatUpdatedAt(raw: number | string | undefined): string {
  const ms = formatEvolutionTimestampMs(raw);
  if (ms === null) return "";
  return formatBeijingDateTime(new Date(ms), false);
}

export default function EvolutionMemorySection({
  username,
  sectionClass,
  headingClass,
}: {
  username: string;
  sectionClass: string;
  headingClass: string;
}) {
  const [lessons, setLessons] = useState<EvolutionLesson[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const { beginRequest: beginRead } = useAccountRequest(username);
  const { beginRequest: beginMutation } = useAccountRequest(username);
  const confirm = useConfirm();

  const refresh = useCallback(
    async (preserveError = false) => {
      const request = beginRead();
      if (!request) {
        setLoading(false);
        return;
      }
      try {
        const data = await fetchEvolutionLessons(request.signal);
        if (!request.isCurrent()) return;
        setLessons(data.lessons);
        if (!preserveError) setError("");
      } catch (cause) {
        if (!request.isCurrent()) return;
        setError(evolutionErrorMessage(cause, "无法加载进化记忆，请稍后重试"));
      } finally {
        if (request.isCurrent()) setLoading(false);
      }
    },
    [beginRead],
  );

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (cancelled) return;
      setLessons([]);
      setLoading(true);
      setBusyId(null);
      setError("");
      setSuccess("");
      void refresh();
    });
    return () => {
      cancelled = true;
    };
  }, [refresh, username]);

  const disabled = loading || busyId !== null || !username;

  const handleAction = async (lesson: EvolutionLesson, action: EvolutionLessonAction) => {
    if (disabled) return;
    const request = beginMutation();
    if (!request) return;
    setBusyId(`${lesson.id}:${action}`);
    setError("");
    setSuccess("");
    try {
      const res = await updateEvolutionLesson(lesson.id, action, request.signal);
      if (!request.isCurrent()) return;
      if (res.lesson) {
        setLessons(prev => applyPatchedLesson(prev, res.lesson));
      } else {
        await refresh();
      }
      const label =
        action === "pin" ? "已置顶该条规则" : action === "demote" ? "已降权该条规则" : "已启用该条规则";
      setSuccess(label);
    } catch (cause) {
      if (!request.isCurrent()) return;
      setError(evolutionErrorMessage(cause));
      if (isEvolutionConflictError(cause)) {
        await refresh(true);
      }
    } finally {
      if (request.isCurrent()) setBusyId(null);
    }
  };

  const handleDelete = async (lesson: EvolutionLesson) => {
    if (disabled) return;
    const accepted = await confirm({
      body: `确定删除规则「${lesson.rule}」？删除后分身将不再参考该条习惯。`,
      confirmLabel: "删除",
      danger: true,
    });
    if (!accepted || disabled) return;
    const request = beginMutation();
    if (!request) return;
    setBusyId(`${lesson.id}:delete`);
    setError("");
    setSuccess("");
    try {
      const res = await deleteEvolutionLesson(lesson.id, request.signal);
      if (!request.isCurrent()) return;
      if (Array.isArray(res.lessons)) {
        setLessons(res.lessons);
      } else {
        setLessons(prev => prev.filter(item => item.id !== lesson.id));
      }
      setSuccess("已删除该条规则");
    } catch (cause) {
      if (!request.isCurrent()) return;
      setError(evolutionErrorMessage(cause));
      if (isEvolutionConflictError(cause)) {
        await refresh(true);
      }
    } finally {
      if (request.isCurrent()) setBusyId(null);
    }
  };

  return (
    <section className={sectionClass} aria-label="进化记忆">
      <h2 className={headingClass}>进化记忆</h2>
      <div className="min-w-0 space-y-4">
        <p className={noteClass}>
          保存你在对话中明确偏好或纠正过的使用习惯，仅对当前账号生效。你可以随时置顶、降权、重新启用或删除。
        </p>

        {loading && <p role="status" className={noteClass}>正在加载进化记忆…</p>}
        {error && (
          <p role="alert" className="text-fs-13 leading-[1.7] text-[color:var(--seal)]">
            {error}
          </p>
        )}
        {success && (
          <p role="status" className={noteClass}>
            {success}
          </p>
        )}

        {!loading && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="readout text-fs-12 text-[color:var(--ink2)]">
                共 {lessons.length} 条习惯规则
              </span>
              <button
                type="button"
                className="btn btn-quiet h-8 px-2 text-fs-12 mobile:min-h-10 disabled:opacity-50"
                disabled={disabled}
                onClick={() => void refresh()}
              >
                刷新
              </button>
            </div>

            {lessons.length === 0 ? (
              <div className="ceramic-card px-4 py-3 text-fs-13 leading-[1.85] text-[color:var(--ink2)] text-pretty">
                当前还没有沉淀出长期习惯规则。你在聊天中的偏好确认或纠正会自动整理到这里。
              </div>
            ) : (
              <ul className="border-t border-[color:var(--rule)]" aria-label="进化记忆规则列表">
                {lessons.map(lesson => {
                  const statusInfo = evolutionStatusInfo(lesson);
                  const updatedStr = formatUpdatedAt(lesson.updated_at);
                  const isActive = lesson.status === "active";
                  const isDemoted = lesson.status === "demoted";

                  return (
                    <li
                      key={lesson.id}
                      className="space-y-2 border-b border-[color:var(--rule)] py-4"
                    >
                      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 text-fs-12 text-[color:var(--ink2)]">
                        <span className="inline-flex items-center gap-1.5">
                          <span>{displayDomainLabel(lesson.domain)}</span>
                          <span aria-hidden="true">·</span>
                          <span className={statusToneClass(statusInfo.tone)}>
                            {statusInfo.label}
                          </span>
                        </span>
                        {updatedStr && (
                          <span className="readout text-fs-12 text-[color:var(--ink2)]">
                            {updatedStr}
                          </span>
                        )}
                      </div>

                      <p className="break-words text-fs-15 leading-[1.7] text-[color:var(--ink)] text-pretty">
                        {lesson.rule}
                      </p>

                      <div className="flex flex-wrap items-center gap-x-1 gap-y-1 pt-0.5">
                        <button
                          type="button"
                          className="btn btn-quiet h-8 px-2 first:pl-0 text-fs-12 mobile:min-h-10 disabled:opacity-45"
                          disabled={disabled || statusInfo.isPinned}
                          onClick={() => void handleAction(lesson, "pin")}
                        >
                          {busyId === `${lesson.id}:pin` ? "置顶中…" : "置顶"}
                        </button>
                        <button
                          type="button"
                          className="btn btn-quiet h-8 px-2 text-fs-12 mobile:min-h-10 disabled:opacity-45"
                          disabled={disabled || isDemoted}
                          onClick={() => void handleAction(lesson, "demote")}
                        >
                          {busyId === `${lesson.id}:demote` ? "降权中…" : "降权"}
                        </button>
                        <button
                          type="button"
                          className="btn btn-quiet h-8 px-2 text-fs-12 mobile:min-h-10 disabled:opacity-45"
                          disabled={disabled || isActive}
                          onClick={() => void handleAction(lesson, "activate")}
                        >
                          {busyId === `${lesson.id}:activate` ? "启用中…" : "启用"}
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger h-8 px-2 text-fs-12 mobile:min-h-10 disabled:opacity-45"
                          disabled={disabled}
                          onClick={() => void handleDelete(lesson)}
                        >
                          {busyId === `${lesson.id}:delete` ? "删除中…" : "删除"}
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </>
        )}
      </div>
    </section>
  );
}
