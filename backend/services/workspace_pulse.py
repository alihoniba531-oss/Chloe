"""Lightweight, read-only workspace awareness injected into chat prompts."""
from __future__ import annotations

import asyncio
import math
import os

from services.text_sanitizer import clean_pulse_field
from services.unified_tools import is_watch_rule_enabled, lookup_rule_capture_state


MAX_PULSE_CHARS = 450
_HEADER = "【工作区背景】"


def _parse_timeout_env(raw: str | None) -> float | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        parsed = float(text)
    except (ValueError, TypeError, OverflowError):
        return None
    if not math.isfinite(parsed) or parsed <= 0:
        return None
    return parsed


PULSE_COLLECTOR_TIMEOUT_SECONDS = (
    _parse_timeout_env(os.getenv("CHLOE_WORKSPACE_PULSE_TIMEOUT")) or 1.2
)


def _collector_timeout_seconds() -> float:
    env_timeout = _parse_timeout_env(os.getenv("CHLOE_WORKSPACE_PULSE_TIMEOUT"))
    if env_timeout is not None:
        return env_timeout
    val = PULSE_COLLECTOR_TIMEOUT_SECONDS
    if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val) and val > 0:
        return float(val)
    return 1.2


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _set_pulse_snapshot(state, payload) -> None:
    if state is None:
        return
    try:
        if isinstance(state, dict):
            state["_workspace_pulse_snapshot"] = payload
        else:
            setattr(state, "_workspace_pulse_snapshot", payload)
    except Exception:
        pass


def _parse_number(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = float(text)
        except (ValueError, TypeError, OverflowError):
            return None
        if not math.isfinite(parsed):
            return None
        return parsed
    return None


def _clamp_int(value, default=0):
    parsed = _parse_number(value)
    if parsed is None:
        return default
    if parsed < 0:
        return 0
    try:
        return int(parsed)
    except (ValueError, OverflowError):
        return default


def _clamp_money(value):
    parsed = _parse_number(value)
    if parsed is None:
        return None
    return 0 if parsed < 0 else parsed


def _format_number(value):
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _perp_true(permissions, key):
    return isinstance(permissions, dict) and permissions.get(key) is True


def _block_owner_ok(block, user):
    if not isinstance(block, dict):
        return False
    found = False
    for key in ("owner", "username"):
        if key in block:
            found = True
            if block.get(key) != user:
                return False
    return found


def _entry_owner_ok(entry, user):
    if not isinstance(entry, dict):
        return False
    for key in ("owner", "username", "owner_username"):
        if key in entry and entry.get(key) != user:
            return False
    return True


def _first_list(block, keys):
    for key in keys:
        value = block.get(key)
        if isinstance(value, list):
            return value
    return None


def _compose(head, details):
    if not details:
        return head
    return head + "，" + "，".join(details)


def _render_novel(block, user):
    if not _block_owner_ok(block, user):
        return []
    raw = _first_list(block, ("books", "items", "novels"))
    if raw is None:
        return []
    lines = []
    for item in raw:
        if not _entry_owner_ok(item, user):
            continue
        title = clean_pulse_field(item.get("title"), 40, "未命名")
        head = f"书斋：「{title}」"
        details = []
        raw_status = item.get("status")
        status = ""
        if raw_status not in (None, ""):
            status = clean_pulse_field(raw_status, 30)
        done_raw = item.get("chapters_done")
        max_raw = item.get("max_chapters")
        done = _clamp_int(done_raw, 0) if done_raw is not None else 0
        max_chapters = _clamp_int(max_raw, 0) if max_raw is not None else 0
        if max_chapters > 0:
            details.append(f"已写 {done}/{max_chapters} 章")
        elif done_raw is not None:
            details.append(f"已写 {done} 章")
        if status:
            details.append(f"状态 {status}")
        awaiting_plan = bool(item.get("awaiting_plan")) or raw_status == "awaiting_plan"
        awaiting_review = (
            bool(item.get("awaiting_review")) or raw_status == "awaiting_review"
        )
        if awaiting_plan:
            details.append("等待确认细纲")
        if awaiting_review:
            details.append("等待确认新章")
        updated = item.get("updated_at")
        if isinstance(updated, str) and updated.strip():
            cleaned_updated = clean_pulse_field(updated, 24)
            if cleaned_updated:
                details.append(f"更新于 {cleaned_updated}")
        lines.append(_compose(head, details))
        if len(lines) >= 2:
            break
    return lines


def _render_studio(block, user):
    if not _block_owner_ok(block, user):
        return []
    raw = _first_list(block, ("projects", "items"))
    entries = []
    if raw is not None:
        entries = [item for item in raw if _entry_owner_ok(item, user)]
    failed = None
    if "failed_jobs" in block:
        failed = _clamp_int(block.get("failed_jobs"), 0)
    spent = None
    if "spent_cny" in block:
        spent = _clamp_money(block.get("spent_cny"))
    entry_failed_present = any("failed_jobs" in item for item in entries)
    entry_spent_present = any("spent_cny" in item for item in entries)
    if failed is None and entry_failed_present:
        failed = sum(_clamp_int(item.get("failed_jobs"), 0) for item in entries)
    if spent is None and entry_spent_present:
        spent = sum(_clamp_money(item.get("spent_cny")) or 0 for item in entries)
    lines = []
    for index, item in enumerate(entries[:2]):
        title = clean_pulse_field(item.get("title"), 40, "未命名")
        head = f"短片工作室：「{title}」"
        details = []
        aspect = item.get("aspect")
        if aspect in (None, ""):
            aspect = item.get("aspect_ratio")
        if aspect not in (None, ""):
            cleaned_aspect = clean_pulse_field(aspect, 20)
            if cleaned_aspect:
                details.append(f"画幅 {cleaned_aspect}")
        updated = item.get("updated_at")
        if updated in (None, ""):
            updated = item.get("updated")
        if isinstance(updated, str) and updated.strip():
            cleaned_updated = clean_pulse_field(updated, 24)
            if cleaned_updated:
                details.append(f"更新于 {cleaned_updated}")
        if index == 0:
            if failed is not None:
                details.append(f"失败任务 {failed}")
            if spent is not None:
                details.append(f"花费 {_format_number(spent)} 元")
        lines.append(_compose(head, details))
    if not entries:
        if (failed is not None and failed > 0) or (spent is not None and spent > 0):
            details = []
            if failed is not None:
                details.append(f"失败任务 {failed}")
            if spent is not None:
                details.append(f"花费 {_format_number(spent)} 元")
            lines.append("短片工作室：" + "，".join(details))
    return lines


def _render_discuss(block, user):
    if not _block_owner_ok(block, user):
        return []
    raw = _first_list(block, ("groups", "items"))
    if raw is None:
        return []
    lines = []
    for item in raw:
        if not _entry_owner_ok(item, user):
            continue
        title = clean_pulse_field(item.get("title"), 40, "未命名")
        head = f"讨论群：「{title}」"
        details = []
        round_raw = item.get("round")
        max_raw = item.get("max_rounds")
        round_value = _clamp_int(round_raw, 0) if round_raw is not None else None
        max_rounds = _clamp_int(max_raw, 0) if max_raw is not None else 0
        if round_value is not None and max_rounds > 0:
            details.append(f"第 {round_value}/{max_rounds} 轮")
        elif round_value is not None:
            details.append(f"第 {round_value} 轮")
        output_raw = item.get("output_version")
        if output_raw is not None:
            details.append(f"成果第 {_clamp_int(output_raw, 0)} 版")
        raw_status = item.get("status")
        status = ""
        if raw_status not in (None, ""):
            status = clean_pulse_field(raw_status, 30)
        if status:
            details.append(f"状态 {status}")
        if "unread_done" in item:
            unread_done = item.get("unread_done") is True
        else:
            unread_done = raw_status == "done"
        if unread_done:
            details.append("待查看成果")
        lines.append(_compose(head, details))
        if len(lines) >= 2:
            break
    return lines


def _render_song(block, user):
    if not isinstance(block, dict):
        return []
    matched_owner = False
    for key in ("owner", "username"):
        if key in block:
            matched_owner = True
            if block.get(key) != user:
                return []
    project = block.get("project")
    proj = project if isinstance(project, dict) else None
    if proj is not None:
        for key in ("owner", "username", "owner_username"):
            if key in proj:
                matched_owner = True
                if proj.get(key) != user:
                    return []
    if not matched_owner:
        return []

    def pick(*keys):
        for key in keys:
            if proj is not None and key in proj:
                return proj.get(key)
            if key in block:
                return block.get(key)
        return None

    title_raw = pick("title")
    revision_raw = pick("lyrics_revision", "revision")
    errors_raw = pick("errors")
    warnings_raw = pick("warnings")
    check = pick("check")
    status_raw = pick("status")
    if all(
        value is None
        for value in (
            title_raw,
            revision_raw,
            errors_raw,
            warnings_raw,
            check,
            status_raw,
        )
    ):
        return []
    if errors_raw is None and isinstance(check, dict):
        check_errors = check.get("errors")
        if isinstance(check_errors, (list, tuple)):
            errors_raw = len(check_errors)
        elif check_errors is not None:
            errors_raw = check_errors
    if warnings_raw is None and isinstance(check, dict):
        check_warnings = check.get("warnings")
        if isinstance(check_warnings, (list, tuple)):
            warnings_raw = len(check_warnings)
        elif check_warnings is not None:
            warnings_raw = check_warnings
    errors = _clamp_int(errors_raw, 0) if errors_raw is not None else 0
    warnings = _clamp_int(warnings_raw, 0) if warnings_raw is not None else 0
    revision = _clamp_int(revision_raw, 0) if revision_raw is not None else 0
    title = clean_pulse_field(title_raw, 40, "未命名")
    if isinstance(status_raw, str) and status_raw.strip():
        status = clean_pulse_field(status_raw, 30)
    else:
        status = ""
    status_text = status or "还没有生成记录"
    line = (
        f"写歌：「{title}」 第 {revision} 稿，"
        f"自检 问题 {errors} 个，提醒 {warnings} 条，最近生成 {status_text}"
    )
    return [line]


def _render_local_watch(block, user):
    if not _block_owner_ok(block, user):
        return []
    active = None
    if "active_rules" in block:
        active = _clamp_int(block.get("active_rules"), 0)
    if active is None and isinstance(block.get("rules"), list):
        count = 0
        for rule in block["rules"]:
            if not _entry_owner_ok(rule, user):
                continue
            if is_watch_rule_enabled(rule):
                count += 1
        active = count
    unread = None
    if "unread_alerts" in block:
        raw_unread = block.get("unread_alerts")
        if isinstance(raw_unread, list):
            unread = sum(
                1
                for alert in raw_unread
                if _entry_owner_ok(alert, user)
                and str(alert.get("summary") or "").strip()
            )
        else:
            unread = _clamp_int(raw_unread, 0)
    if unread is None and isinstance(block.get("alerts"), list):
        unread = sum(
            1
            for alert in block["alerts"]
            if _entry_owner_ok(alert, user)
            and str(alert.get("summary") or "").strip()
        )
    capture = None
    if "capture_issues" in block:
        raw_capture = block.get("capture_issues")
        if isinstance(raw_capture, list):
            capture = sum(1 for item in raw_capture if _entry_owner_ok(item, user))
        else:
            capture = _clamp_int(raw_capture, 0)
    summary_raw = ""
    latest = block.get("latest_alert")
    if isinstance(latest, dict):
        if _entry_owner_ok(latest, user):
            candidate = latest.get("summary")
            if not isinstance(candidate, str):
                candidate = latest.get("text")
            if isinstance(candidate, str):
                summary_raw = candidate
    elif isinstance(latest, str):
        summary_raw = latest
    if not summary_raw:
        for key in ("latest_summary", "latest_alert_summary"):
            candidate = block.get(key)
            if isinstance(candidate, str) and candidate.strip():
                summary_raw = candidate
                break
    if not summary_raw and isinstance(block.get("alerts"), list):
        for alert in reversed(block["alerts"]):
            if not _entry_owner_ok(alert, user):
                continue
            candidate = alert.get("summary")
            if isinstance(candidate, str) and candidate.strip():
                summary_raw = candidate
                break
    summary = clean_pulse_field(summary_raw, 120) if summary_raw else ""
    active_value = active or 0
    unread_value = unread or 0
    capture_value = capture or 0
    if not (
        active_value > 0
        or unread_value > 0
        or capture_value > 0
        or summary
    ):
        return []
    lines = []
    if active is not None or unread is not None or capture is not None:
        lines.append(
            f"本机观察：启用规则 {active_value} 条，未读提醒 {unread_value} 条，"
            f"采集异常 {capture_value} 条"
        )
    if summary:
        lines.append(f"最近告警：{summary}")
    return lines[:2]


def build_workspace_pulse(
    snapshot,
    *,
    current_user,
    mode="friend",
    crisis=False,
    forbid_tools=False,
    permissions=None,
) -> str:
    if crisis or mode != "friend" or forbid_tools:
        return ""
    if not isinstance(current_user, str) or not current_user.strip():
        return ""
    if not isinstance(snapshot, dict):
        return ""
    if not isinstance(permissions, dict):
        return ""
    groups = []
    if _perp_true(permissions, "novel"):
        groups.append(_render_novel(snapshot.get("novel"), current_user))
    if _perp_true(permissions, "studio"):
        groups.append(_render_studio(snapshot.get("studio"), current_user))
    if _perp_true(permissions, "discuss_read"):
        groups.append(_render_discuss(snapshot.get("discuss"), current_user))
    if _perp_true(permissions, "song"):
        groups.append(_render_song(snapshot.get("song"), current_user))
    if _perp_true(permissions, "local_watch"):
        groups.append(_render_local_watch(snapshot.get("local_watch"), current_user))
    lines = [line for group in groups for line in group]
    if not lines:
        return ""
    full = _HEADER + "\n" + "\n".join(lines)
    if len(full) <= MAX_PULSE_CHARS:
        return full
    reduced = [group[0] for group in groups if group]
    compact = _HEADER + "\n" + "\n".join(reduced)
    if len(compact) <= MAX_PULSE_CHARS:
        return compact
    result = _HEADER
    for line in reduced:
        candidate = result + "\n" + line
        if len(candidate) <= MAX_PULSE_CHARS:
            result = candidate
            continue
        remaining = MAX_PULSE_CHARS - len(result) - 1
        if remaining > 0:
            result = result + "\n" + line[:remaining]
        break
    return result


async def _collect_novel(user: str) -> dict:
    try:
        import intent_router

        if intent_router.novel_intents_enabled(user, False):
            from novel import service as novel_service

            books = await novel_service.list_books(user)
            if isinstance(books, list):
                valid = [book for book in books if _entry_owner_ok(book, user)]
                ordered = sorted(
                    valid,
                    key=lambda book: str(book.get("updated_at") or ""),
                    reverse=True,
                )
                entries = []
                for book in ordered[:1]:
                    status = book.get("status")
                    entries.append(
                        {
                            "owner": user,
                            "title": book.get("title"),
                            "status": status,
                            "chapters_done": book.get("chapters_done"),
                            "max_chapters": book.get("max_chapters"),
                            "updated_at": book.get("updated_at"),
                            "awaiting_plan": bool(
                                status == "awaiting_plan"
                                or book.get("awaiting_plan")
                            ),
                            "awaiting_review": bool(
                                status == "awaiting_review"
                                or book.get("awaiting_review")
                            ),
                        }
                    )
                return {
                    "snapshot": {"owner": user, "books": entries},
                    "permission": "novel",
                }
    except Exception:
        return {}
    return {}


async def _collect_studio(user: str, auth_method, state) -> dict:
    try:
        from studio import gate as studio_gate

        if studio_gate.allow_studio(user, auth_method):
            from studio import store as studio_store

            projects = await studio_store.list_projects(user)
            if isinstance(projects, list):
                valid = [
                    project
                    for project in projects
                    if _entry_owner_ok(project, user)
                ]
                cache_payload = {"owner": user, "projects": valid}
                try:
                    setattr(state, "_workspace_pulse_studio_projects", cache_payload)
                except Exception:
                    if isinstance(state, dict):
                        try:
                            state["_workspace_pulse_studio_projects"] = cache_payload
                        except Exception:
                            pass
                ordered = sorted(
                    valid,
                    key=lambda project: str(project.get("updated_at") or ""),
                    reverse=True,
                )
                entries = []
                for project in ordered[:2]:
                    aspect = project.get("aspect")
                    if aspect is None:
                        aspect = project.get("aspect_ratio")
                    entries.append(
                        {
                            "owner": user,
                            "title": project.get("title"),
                            "aspect": aspect,
                            "updated_at": project.get("updated_at"),
                        }
                    )
                return {
                    "snapshot": {"owner": user, "projects": entries},
                    "permission": "studio",
                }
    except Exception:
        return {}
    return {}


async def _collect_discuss(user: str) -> dict:
    try:
        from discuss import config as discuss_config

        if discuss_config.chat_enabled(user, False):
            from discuss import service as discuss_service

            groups = await discuss_service.list_groups(user)
            if isinstance(groups, list):
                valid = [group for group in groups if _entry_owner_ok(group, user)]
                ordered = sorted(
                    valid,
                    key=lambda group: str(group.get("updated_at") or ""),
                    reverse=True,
                )
                entries = []
                for group in ordered[:2]:
                    status = group.get("status")
                    entries.append(
                        {
                            "owner": user,
                            "title": group.get("title"),
                            "status": status,
                            "round": group.get("round"),
                            "max_rounds": group.get("max_rounds"),
                            "output_version": group.get("output_version"),
                            "unread_done": status == "done",
                        }
                    )
                return {
                    "snapshot": {"owner": user, "groups": entries},
                    "permission": "discuss_read",
                }
    except Exception:
        return {}
    return {}


async def _collect_song(ctx, state, user: str, include_song: bool) -> dict:
    try:
        if include_song:
            from services import claude_agent as claude

            if claude._song_turn_enabled(ctx, state):
                from song import store as song_store

                conversation_id = _get(ctx, "conversation_id", None)
                project = None
                if conversation_id is not None:
                    project = await song_store.get_latest_project_for_conversation(
                        user, conversation_id
                    )
                if isinstance(project, dict):
                    owner_value = project.get("owner_username")
                    if owner_value is None or owner_value == user:
                        project_id = project.get("id")
                        lyrics = (
                            await song_store.get_lyrics(project_id)
                            if project_id
                            else None
                        )
                        check = (
                            lyrics.get("check")
                            if isinstance(lyrics, dict)
                            else {}
                        )
                        if not isinstance(check, dict):
                            check = {}
                        errors_raw = check.get("errors")
                        warnings_raw = check.get("warnings")
                        if isinstance(errors_raw, (list, tuple)):
                            errors = len(errors_raw)
                        elif errors_raw is None:
                            errors = 0
                        else:
                            errors = _clamp_int(errors_raw, 0)
                        if isinstance(warnings_raw, (list, tuple)):
                            warnings = len(warnings_raw)
                        elif warnings_raw is None:
                            warnings = 0
                        else:
                            warnings = _clamp_int(warnings_raw, 0)
                        versions = (
                            await song_store.list_versions(project_id, limit=1)
                            if project_id
                            else []
                        )
                        status = None
                        if isinstance(versions, list) and versions:
                            latest_version = versions[0]
                            if isinstance(latest_version, dict):
                                status = latest_version.get("status")
                        revision = project.get("lyrics_revision")
                        if revision is None and isinstance(lyrics, dict):
                            revision = lyrics.get("revision")
                        if revision is None:
                            revision = project.get("revision")
                        if revision is None:
                            revision = 0
                        entry = {
                            "owner": user,
                            "title": project.get("title"),
                            "revision": revision,
                            "errors": errors,
                            "warnings": warnings,
                            "status": status,
                        }
                        return {
                            "snapshot": {"owner": user, "project": entry},
                            "permission": "song",
                        }
    except Exception:
        return {}
    return {}


async def _collect_local_watch(user: str) -> dict:
    try:
        if (
            os.getenv("CHLOE_LOCAL_WATCH", "1") != "0"
            and os.getenv("CHLOE_LOCAL_WATCH_CHAT", "1") != "0"
        ):
            import database
            from routers import local_watch as local_watch_router

            rules = await database.list_watch_rules(user)
            if not isinstance(rules, list):
                rules = []
            valid_rules = [rule for rule in rules if _entry_owner_ok(rule, user)]
            enabled_rules = [
                rule for rule in valid_rules if is_watch_rule_enabled(rule)
            ]
            enabled_ids = [
                rule.get("id")
                for rule in enabled_rules
                if isinstance(rule.get("id"), (int, str))
                and not isinstance(rule.get("id"), bool)
            ]
            states = await local_watch_router.rule_capture_states(
                user, enabled_ids
            )
            if not isinstance(states, dict):
                states = {}
            capture_issues = 0
            for rule in enabled_rules:
                rule_id = rule.get("id")
                state_value = lookup_rule_capture_state(states, rule_id)
                if not isinstance(state_value, dict):
                    capture_issues += 1
                    continue
                ok = state_value.get("ok") is True
                neutral = state_value.get("neutral") is True
                if not ok and not neutral:
                    capture_issues += 1
            active_rules = len(enabled_rules)

            new_fn = getattr(database, "list_latest_watch_alerts_with_content", None)
            old_fn = getattr(database, "list_watch_alerts_with_content", None)
            default_new = getattr(database, "_DEFAULT_LIST_LATEST_WATCH_ALERTS", None)
            default_old = getattr(database, "_DEFAULT_LIST_WATCH_ALERTS", None)
            if (
                callable(old_fn)
                and default_old is not None
                and old_fn is not default_old
                and new_fn is default_new
            ):
                alerts = await old_fn(user, after=0)
                is_desc = False
            elif callable(new_fn):
                alerts = await new_fn(user, limit=50)
                is_desc = True
            else:
                alerts = await old_fn(user, after=0)
                is_desc = False
            if not isinstance(alerts, list):
                alerts = []
            valid_alerts = [
                alert for alert in alerts if _entry_owner_ok(alert, user)
            ]
            recent_alerts = valid_alerts[:50] if is_desc else valid_alerts[-50:]
            unread_alerts = 0
            latest_summary = ""
            for alert in recent_alerts:
                summary = alert.get("summary") if isinstance(alert, dict) else None
                if isinstance(summary, str) and summary.strip():
                    unread_alerts += 1
                    if is_desc:
                        if not latest_summary:
                            latest_summary = summary
                    else:
                        latest_summary = summary
            return {
                "snapshot": {
                    "owner": user,
                    "active_rules": active_rules,
                    "unread_alerts": unread_alerts,
                    "capture_issues": capture_issues,
                    "latest_alert": {
                        "owner": user,
                        "summary": latest_summary,
                    },
                },
                "permission": "local_watch",
            }
    except Exception:
        return {}
    return {}


async def _run_collector_with_timeout(collector_fn, timeout: float) -> dict:
    try:
        result = await asyncio.wait_for(collector_fn(), timeout=timeout)
        return result if isinstance(result, dict) else {}
    except (TimeoutError, asyncio.TimeoutError):
        return {}
    except Exception:
        return {}


async def collect_workspace_pulse(
    ctx,
    state,
    *,
    mode="friend",
    forbid_tools=False,
    include_song=True,
) -> str:
    if mode != "friend" or forbid_tools:
        _set_pulse_snapshot(state, None)
        return ""
    user = _get(ctx, "user", None)
    if not isinstance(user, str) or not user.strip():
        _set_pulse_snapshot(state, None)
        return ""
    crisis = bool(_get(state, "crisis", False))
    crisis_level = _get(state, "crisis_level", None)
    if crisis or crisis_level is not None:
        _set_pulse_snapshot(state, None)
        return ""
    trace = _get(state, "trace", None)
    if isinstance(trace, dict):
        if trace.get("agent_forbid_reason"):
            _set_pulse_snapshot(state, None)
            return ""
    else:
        try:
            reason = getattr(trace, "agent_forbid_reason", None)
        except Exception:
            reason = None
        if reason:
            _set_pulse_snapshot(state, None)
            return ""

    auth_method = _get(ctx, "auth_method", None)
    timeout = _collector_timeout_seconds()
    results = await asyncio.gather(
        _run_collector_with_timeout(lambda: _collect_novel(user), timeout),
        _run_collector_with_timeout(
            lambda: _collect_studio(user, auth_method, state), timeout
        ),
        _run_collector_with_timeout(lambda: _collect_discuss(user), timeout),
        _run_collector_with_timeout(
            lambda: _collect_song(ctx, state, user, include_song), timeout
        ),
        _run_collector_with_timeout(lambda: _collect_local_watch(user), timeout),
        return_exceptions=True,
    )

    snapshot = {}
    permissions = {}
    for domain_key, perm_key, res in zip(
        ("novel", "studio", "discuss", "song", "local_watch"),
        ("novel", "studio", "discuss_read", "song", "local_watch"),
        results,
    ):
        if isinstance(res, BaseException):
            if not isinstance(res, Exception):
                raise res
            continue
        if not isinstance(res, dict) or not res:
            continue
        block = res.get("snapshot")
        if isinstance(block, dict):
            snapshot[domain_key] = block
            permissions[res.get("permission") or perm_key] = True

    if not snapshot:
        _set_pulse_snapshot(state, None)
        return ""
    _set_pulse_snapshot(
        state,
        {
            "owner": user,
            "snapshot": snapshot,
            "permissions": permissions,
        },
    )
    query = _get(ctx, "message", None) or _get(ctx, "user_content", None) or ""
    if not isinstance(query, str):
        query = str(query)
    active_workspace = _get(ctx, "active_workspace", None) or _get(state, "active_workspace", None)
    try:
        from services import context_resolver

        result = context_resolver.prioritize_workspace_pulse(
            snapshot,
            current_user=user,
            query=query,
            active_workspace=active_workspace,
            mode=mode,
            crisis=False,
            forbid_tools=False,
            permissions=permissions,
            max_chars=MAX_PULSE_CHARS,
        )
        if not isinstance(result, str):
            result = ""
        if len(result) > MAX_PULSE_CHARS:
            result = result[:MAX_PULSE_CHARS]
        return result
    except Exception:
        return build_workspace_pulse(
            snapshot,
            current_user=user,
            mode=mode,
            crisis=False,
            forbid_tools=False,
            permissions=permissions,
        )
