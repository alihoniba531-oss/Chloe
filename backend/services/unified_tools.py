"""统一内部只读工具：短片工作室项目查看与本机观察聊天查看。

两个工具都只读、只返回当前账号数据，结果经 tool_envelope 隔离为不可信数据；
异常经 tool_envelope.sanitize_tool_error 转译为克制自然中文，不回显内部技术信息。
"""
from __future__ import annotations

import math
import os

from services import text_sanitizer, tool_envelope


_JOB_STATUS_LABELS = {
    "queued": "排队中",
    "submitting": "提交中",
    "submitted": "已提交",
    "running": "进行中",
    "succeeded": "成功",
    "downloaded": "已下载",
    "rejected": "已拒绝",
    "uncertain": "待核对",
    "failed": "失败",
    "filtered": "已过滤",
    "expired": "已过期",
    "cancelled": "已取消",
    "released": "已释放",
}
_JOB_STATUS_ORDER = tuple(_JOB_STATUS_LABELS)
_JOB_KIND_LABELS = {
    "i2v": "视频生成",
    "brain": "导演拆解",
    "image": "定妆出图",
    "tts": "声线试听",
    "voice": "配音",
    "render": "成片渲染",
    "video": "成片渲染",
    "audio": "音频处理",
}
_BREAKDOWN_STATUS_LABELS = {
    "draft": "草稿",
    "running": "进行中",
    "partial": "部分完成",
    "done": "已完成",
    "cancelled": "已取消",
}
_STORYBOARD_STATUS_LABELS = {
    "draft": "草稿",
    "generating": "生成中",
    "ready": "已就绪",
    "approved": "已通过",
    "failed": "失败",
}
_SHOT_STATUS_LABELS = {
    "draft": "草稿",
    "keyframe_ready": "关键帧就绪",
    "video_ready": "视频就绪",
    "approved": "已通过",
}


def _money(value) -> float:
    if isinstance(value, bool):
        return 0.0
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(amount) or amount < 0:
        return 0.0
    return amount


def _as_int(value, default: int = 0) -> int:
    if type(value) is int:
        return value
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _owned(record, username: str) -> bool:
    if not isinstance(record, dict):
        return False
    for key in ("owner", "username"):
        if key in record and record.get(key) is not None and record.get(key) != username:
            return False
    return True


def is_watch_rule_enabled(rule: dict) -> bool:
    if not isinstance(rule, dict):
        return False
    val = rule.get("enabled", True)
    return val is True or (type(val) is int and val == 1)


def lookup_rule_capture_state(states: dict, rule_id):
    if not (isinstance(rule_id, (int, str)) and not isinstance(rule_id, bool)):
        return None
    if not isinstance(states, dict):
        return None
    if rule_id in states:
        return states.get(rule_id)
    str_id = str(rule_id)
    if str_id in states:
        return states.get(str_id)
    return None


def _studio_projects_text(projects) -> str:
    """与 domestic_agent._studio_projects_text 相同的摘要格式。"""
    lines = []
    for project in projects or []:
        if not isinstance(project, dict):
            continue
        title = str(project.get("title") or "未命名")[:60]
        project_id = str(project.get("id") or "")
        aspect = str(project.get("aspect") or project.get("aspect_ratio") or "")
        updated = str(project.get("updated_at") or "")
        parts = [f"《{title}》"]
        if project_id:
            parts.append(f"id={project_id}")
        if aspect:
            parts.append(f"画幅 {aspect}")
        if updated:
            parts.append(f"更新于 {updated}")
        lines.append(" · ".join(parts))
        if len(lines) >= 30:
            break
    return "\n".join(lines) if lines else "你还没有短片工作室项目。"


async def format_studio_projects_result(projects) -> str:
    text = _studio_projects_text(projects)
    return tool_envelope.wrap_tool_output("list_studio_projects", text, untrusted=True)


def _match_projects(projects: list[dict], query: str) -> list[dict]:
    raw = query.strip()
    if not raw:
        return []
    by_id = [item for item in projects if str(item.get("id") or "").strip() == raw]
    if by_id:
        return by_id[:1]
    title_query = raw
    if len(title_query) >= 2 and title_query.startswith("《") and title_query.endswith("》"):
        title_query = title_query[1:-1].strip()
    if not title_query:
        return []
    folded = title_query.casefold()
    exact = [
        item for item in projects
        if str(item.get("title") or "").strip().casefold() == folded
    ]
    if exact:
        return exact
    return [
        item for item in projects
        if folded in str(item.get("title") or "").strip().casefold()
    ]


def _multiple_candidates_body(candidates: list[dict]) -> str:
    lines = ["找到多个可能的短片项目，请主人指明是哪一个："]
    for item in candidates[:10]:
        title = text_sanitizer.scrub_untrusted_text(
            str(item.get("title") or "未命名")[:60]
        ).strip()
        pid = text_sanitizer.scrub_untrusted_text(str(item.get("id") or "").strip()).strip()
        suffix = f"（id={pid}）" if pid else ""
        lines.append(f"- 《{title}》{suffix}")
    if len(candidates) > 10:
        lines.append(f"……另有 {len(candidates) - 10} 个项目未列出。")
    return "\n".join(lines)


def _row_value(row, key, index):
    if isinstance(row, dict):
        return row.get(key)
    try:
        return row[key]
    except (TypeError, IndexError, KeyError):
        try:
            return row[index]
        except (TypeError, IndexError):
            return None


async def _direct_job_stats(studio_store, username: str, project_id: str):
    sql = (
        "SELECT status, COUNT(*) AS n, "
        "COALESCE(SUM(CAST(COALESCE(actual_cny, reserved_cny, '0') AS REAL)),0) AS spend "
        "FROM studio_jobs WHERE owner=? AND project_id=? GROUP BY status"
    )
    recent_sql = (
        "SELECT id, kind, status, created_at, updated_at, actual_cny, reserved_cny "
        "FROM studio_jobs WHERE owner=? AND project_id=? "
        "ORDER BY COALESCE(updated_at, created_at) DESC, id DESC LIMIT 5"
    )
    async with studio_store.connection() as db:
        async with db.execute(sql, (username, project_id)) as cursor:
            aggregate = await cursor.fetchall()
        async with db.execute(recent_sql, (username, project_id)) as cursor:
            recent = await cursor.fetchall()
    return aggregate, recent


def _stats_from_jobs(jobs, username: str) -> dict:
    counts: dict[str, int] = {}
    spends: dict[str, float] = {}
    recent: list[dict] = []
    for job in jobs or []:
        if not isinstance(job, dict) or not _owned(job, username):
            continue
        status = job.get("status")
        if not isinstance(status, str) or not status:
            status = "unknown"
        counts[status] = counts.get(status, 0) + 1
        amount = job.get("actual_cny")
        if amount is None:
            amount = job.get("reserved_cny")
        spends[status] = spends.get(status, 0.0) + _money(amount)
        if len(recent) < 5:
            recent.append(job)
    return {
        "counts": counts,
        "spends": spends,
        "recent": recent,
        "total_count": sum(counts.values()),
        "total_spend": sum(spends.values()),
        "failed_count": counts.get("failed", 0),
    }


async def _job_stats(studio_store, username: str, project_id: str) -> dict:
    try:
        aggregate, recent_rows = await _direct_job_stats(studio_store, username, project_id)
        counts: dict[str, int] = {}
        spends: dict[str, float] = {}
        for row in aggregate or []:
            status = _row_value(row, "status", 0)
            if not isinstance(status, str) or not status:
                status = "unknown"
            count = _as_int(_row_value(row, "n", 1), 0)
            spend = _money(_row_value(row, "spend", 2))
            if count:
                counts[status] = counts.get(status, 0) + count
                spends[status] = spends.get(status, 0.0) + spend
        recent: list[dict] = []
        for row in recent_rows or []:
            recent.append({
                "id": _row_value(row, "id", 0),
                "kind": _row_value(row, "kind", 1),
                "status": _row_value(row, "status", 2),
                "created_at": _row_value(row, "created_at", 3),
                "updated_at": _row_value(row, "updated_at", 4),
                "actual_cny": _row_value(row, "actual_cny", 5),
                "reserved_cny": _row_value(row, "reserved_cny", 6),
            })
        return {
            "counts": counts,
            "spends": spends,
            "recent": recent,
            "total_count": sum(counts.values()),
            "total_spend": sum(spends.values()),
            "failed_count": counts.get("failed", 0),
        }
    except Exception:
        jobs = await studio_store.list_jobs(project_id, username)
        if not isinstance(jobs, list):
            jobs = []
        return _stats_from_jobs(jobs, username)


def _ordered_statuses(counts: dict[str, int]) -> list[str]:
    ordered = [status for status in _JOB_STATUS_ORDER if status in counts]
    ordered.extend(sorted(status for status in counts if status not in _JOB_STATUS_LABELS))
    return ordered


def _status_counts_text(counts: dict[str, int]) -> str:
    if not counts:
        return "暂无任务"
    return "、".join(
        f"{_JOB_STATUS_LABELS.get(status, '其他')} {counts[status]}"
        for status in _ordered_statuses(counts)
        if counts[status]
    )


def _status_spend_text(spends: dict[str, float]) -> str:
    if not spends:
        return "暂无"
    return "、".join(
        f"{_JOB_STATUS_LABELS.get(status, '其他')} ¥{_money(spends[status]):.2f}"
        for status in _ordered_statuses(spends)
        if spends[status] > 0 or status in ("failed",)
    )


def _project_stage(project: dict, breakdown: dict | None) -> tuple[str, str]:
    plan_revision = _as_int(project.get("plan_revision"), 0)
    approved = project.get("plan_approved_revision")
    approved = approved if type(approved) is int else None
    snapshot_no = _as_int(project.get("snapshot_no"), 0)
    setup_confirmed = bool(project.get("setup_confirmed_at"))
    pending: list[str] = []
    if plan_revision > 0 and (approved is None or plan_revision > approved):
        approved_text = "未确认" if approved is None else str(approved)
        pending.append(
            f"分集计划待确认（第 {plan_revision} 版，当前已确认：{approved_text}）"
        )
    elif plan_revision > 0 and approved == plan_revision and not setup_confirmed:
        pending.append("开工设定与定妆待确认")
    if not snapshot_no:
        stage = "等待保存来源快照"
    elif breakdown is None:
        stage = "等待快照拆解"
    elif breakdown.get("status") in {"running", "partial"}:
        stage = "快照拆解进行中"
    elif pending and pending[0].startswith("分集计划"):
        stage = "分集计划待确认"
    elif pending:
        stage = "开工设定与定妆待确认"
    else:
        stage = "分镜与制作推进中"
    return stage, "；".join(pending) if pending else "暂无"


def _breakdown_text(breakdown: dict | None) -> str:
    if not breakdown:
        return "暂无拆解"
    status = breakdown.get("status")
    label = _BREAKDOWN_STATUS_LABELS.get(status, "未知状态") if isinstance(status, str) else "未知状态"
    units = breakdown.get("units_count")
    if type(units) is not int:
        units = breakdown.get("unit_count")
    units = _as_int(units, 0)
    parts = [label, f"单元 {units} 个"]
    if breakdown.get("outdated"):
        parts.append("快照已有更新，拆解可能过期")
    return " · ".join(parts)


def _storyboard_counts_text(storyboards: list[dict]) -> str:
    if not storyboards:
        return "暂无分镜"
    counts: dict[str, int] = {}
    for row in storyboards:
        status = row.get("status")
        key = status if isinstance(status, str) and status else "unknown"
        counts[key] = counts.get(key, 0) + 1
    order = list(_STORYBOARD_STATUS_LABELS)
    order.extend(sorted(status for status in counts if status not in _STORYBOARD_STATUS_LABELS))
    parts = [
        f"{_STORYBOARD_STATUS_LABELS.get(status, '其他')} {counts[status]}"
        for status in order if counts.get(status)
    ]
    return f"共 {len(storyboards)} 个（" + "、".join(parts) + "）"


def _time_text(value) -> str:
    return str(value or "").strip()[:40]


def _job_summary(recent: list[dict]) -> str:
    lines = []
    for job in recent or []:
        if not isinstance(job, dict):
            continue
        kind = job.get("kind")
        kind_label = _JOB_KIND_LABELS.get(kind, "其他任务") if isinstance(kind, str) else "其他任务"
        status = job.get("status")
        status_label = _JOB_STATUS_LABELS.get(status, "其他") if isinstance(status, str) else "其他"
        amount = job.get("actual_cny")
        if amount is None:
            amount = job.get("reserved_cny")
        when = _time_text(job.get("updated_at") or job.get("created_at"))
        line = f"{when} · {kind_label} · {status_label} · ¥{_money(amount):.2f}" if when else (
            f"{kind_label} · {status_label} · ¥{_money(amount):.2f}"
        )
        lines.append(f"- {line}")
    return "\n".join(lines)


async def _storyboard_shot_summary(row: dict, username: str, storyboard_store, shots_cache: dict) -> str:
    storyboard_id = row.get("id")
    shots = None
    if isinstance(storyboard_id, str) and storyboard_id:
        if storyboard_id in shots_cache:
            shots = shots_cache[storyboard_id]
        else:
            try:
                candidate = await storyboard_store.list_shots(storyboard_id, username)
            except Exception:
                candidate = None
            if isinstance(candidate, list):
                shots = [
                    shot for shot in candidate
                    if isinstance(shot, dict) and _owned(shot, username)
                ]
            else:
                shots = None
            shots_cache[storyboard_id] = shots
    if shots is None:
        if isinstance(row.get("shots"), list):
            shots = [shot for shot in row["shots"] if isinstance(shot, dict)]
        elif type(row.get("shot_count")) is int:
            return f"镜头 {row['shot_count']} 个"
    if shots is None:
        return ""
    counts: dict[str, int] = {}
    for shot in shots:
        status = shot.get("status")
        if isinstance(status, str) and status:
            counts[status] = counts.get(status, 0) + 1
    if not counts:
        return f"镜头 {len(shots)} 个"
    parts = [
        f"{_SHOT_STATUS_LABELS.get(status, '其他')} {count}"
        for status, count in sorted(counts.items())
    ]
    return f"镜头 {len(shots)} 个（" + "、".join(parts) + "）"


async def _build_studio_body(project: dict, breakdown: dict | None, storyboards: list[dict],
                             stats: dict | None, detail: str, username: str,
                             storyboard_store) -> str:
    title = str(project.get("title") or "未命名")[:60]
    project_id = str(project.get("id") or "")
    aspect = str(project.get("aspect") or project.get("aspect_ratio") or "")
    updated = _time_text(project.get("updated_at"))
    if detail == "storyboard":
        lines = [f"短片项目《{title}》分镜进展（id={project_id}）"]
        if not storyboards:
            lines.append("暂无分镜。")
            return "\n".join(lines)
        lines.append(f"分镜：{_storyboard_counts_text(storyboards)}")
        shots_cache: dict = {}
        for index, row in enumerate(storyboards[:30]):
            episode_no = row.get("episode_no")
            if type(episode_no) is not int:
                episode_no = index + 1
            status = row.get("status")
            status_label = (
                _STORYBOARD_STATUS_LABELS.get(status, "其他") if isinstance(status, str) else "其他"
            )
            parts = [f"第 {episode_no} 集", status_label]
            shot_text = await _storyboard_shot_summary(row, username, storyboard_store, shots_cache)
            if shot_text:
                parts.append(shot_text)
            updated_at = _time_text(row.get("updated_at"))
            if updated_at:
                parts.append(f"更新于 {updated_at}")
            lines.append("- " + " · ".join(parts))
        if len(storyboards) > 30:
            lines.append(f"……另有 {len(storyboards) - 30} 个分镜未列出。")
        return "\n".join(lines)

    stats = stats or {"counts": {}, "spends": {}, "recent": [], "total_count": 0,
                      "total_spend": 0.0, "failed_count": 0}
    counts = stats["counts"]
    total_count = stats["total_count"]
    total_spend = stats["total_spend"]
    failed_count = stats["failed_count"]

    if detail == "jobs":
        lines = [
            f"短片项目《{title}》任务进展（id={project_id}）",
            f"任务总数：{total_count} 个",
            f"状态分布：{_status_counts_text(counts)}",
            f"失败任务：{failed_count} 个",
            f"花费：¥{total_spend:.2f}",
        ]
        spend_text = _status_spend_text(stats["spends"])
        if spend_text != "暂无":
            lines.append(f"按状态花费：{spend_text}")
        if stats["recent"]:
            lines.append("最近任务：")
            lines.append(_job_summary(stats["recent"]))
        else:
            lines.append("最近任务：暂无")
        return "\n".join(lines)

    if detail == "cost":
        lines = [
            f"短片项目《{title}》花费汇总（id={project_id}）",
            f"总花费：¥{total_spend:.2f}",
            f"任务总数：{total_count} 个",
        ]
        if not counts:
            lines.append("按状态汇总：暂无任务")
        else:
            lines.append("按状态汇总：")
            for status in _ordered_statuses(counts):
                spend = _money(stats["spends"].get(status, 0.0))
                lines.append(
                    f"- {_JOB_STATUS_LABELS.get(status, '其他')}：{counts[status]} 个 · ¥{spend:.2f}"
                )
        return "\n".join(lines)

    stage, pending = _project_stage(project, breakdown)
    snapshot_no = _as_int(project.get("snapshot_no"), 0)
    if not snapshot_no and breakdown:
        snapshot_no = _as_int(breakdown.get("snapshot_no"), 0)
    lines = [
        f"《{title}》",
        f"项目 id：{project_id}",
        f"画幅：{aspect or '未知'}" + (f" · 更新于 {updated}" if updated else ""),
        f"当前阶段：{stage}",
        f"待确认关卡：{pending}",
        f"快照：第 {snapshot_no} 版" if snapshot_no else "快照：尚未保存快照",
        f"拆解：{_breakdown_text(breakdown)}",
        f"分镜：{_storyboard_counts_text(storyboards)}",
        f"任务：共 {total_count} 个（{_status_counts_text(counts)}）",
        f"失败任务：{failed_count} 个",
        f"花费：¥{total_spend:.2f}",
    ]
    return "\n".join(lines)


async def execute_read_studio_project(username: str, auth_method: str | None,
                                      args: dict) -> tuple[str, bool]:
    from studio import breakdown as studio_breakdown
    from studio import gate as studio_gate
    from studio import store as studio_store
    from studio import storyboard_store

    if not studio_gate.allow_studio(username, auth_method):
        return "你没有短片工作室的使用权限。", True
    data = args if isinstance(args, dict) else {}
    project_query = data.get("project")
    if not isinstance(project_query, str) or not project_query.strip():
        return "想看哪个短片项目？请告诉我项目标题或 id。", True
    project_query = project_query.strip()
    detail_value = data.get("detail")
    detail = detail_value.strip().lower() if isinstance(detail_value, str) else "summary"
    if detail not in {"summary", "storyboard", "jobs", "cost"}:
        detail = "summary"

    try:
        projects = await studio_store.list_projects(username)
        if not isinstance(projects, list):
            projects = []
        owned = [item for item in projects if _owned(item, username)]
        candidates = _match_projects(owned, project_query)
        if not candidates:
            return "暂时没找到你要看的短片项目，可以先让我列一下项目列表。", True
        if len(candidates) > 1:
            return _multiple_candidates_body(candidates), True
        matched = candidates[0]
        pid = str(matched.get("id") or "").strip()
        if not pid:
            return "暂时没找到你要看的短片项目，可以先让我列一下项目列表。", True

        project = await studio_store.get_project(pid, username)
        if not isinstance(project, dict):
            project = matched
        elif not _owned(project, username):
            return "暂时没找到你要看的短片项目，可以先让我列一下项目列表。", True

        breakdown = None
        try:
            candidate_breakdown = await studio_breakdown.get_current(pid, username)
            if isinstance(candidate_breakdown, dict):
                breakdown = candidate_breakdown
        except Exception:
            breakdown = None

        storyboards: list[dict] = []
        if detail in {"summary", "storyboard"}:
            try:
                rows = await storyboard_store.list_storyboards(pid, username, breakdown_id=None)
                if isinstance(rows, list):
                    storyboards = [
                        row for row in rows if isinstance(row, dict) and _owned(row, username)
                    ]
            except Exception:
                storyboards = []

        stats = None
        if detail in {"summary", "jobs", "cost"}:
            stats = await _job_stats(studio_store, username, pid)

        body = await _build_studio_body(
            project, breakdown, storyboards, stats, detail, username, storyboard_store
        )
        return tool_envelope.wrap_tool_output("read_studio_project", body, untrusted=True), False
    except Exception as exc:
        return tool_envelope.sanitize_tool_error("read_studio_project", str(exc)), True


def _truncate(text: str, max_len: int) -> str:
    value = str(text or "")
    if len(value) <= max_len:
        return value
    return value[:max_len] + "…"


def _single_line(text: str) -> str:
    return " ".join(str(text or "").split())


async def execute_read_local_watch(username: str, args: dict) -> tuple[str, bool]:
    if os.getenv("CHLOE_LOCAL_WATCH", "1") == "0" or os.getenv("CHLOE_LOCAL_WATCH_CHAT", "1") == "0":
        return "本机观察聊天查看暂时未开启。", True
    data = args if isinstance(args, dict) else {}
    raw_limit = data.get("limit")
    limit = max(1, min(10, raw_limit)) if type(raw_limit) is int else 5
    raw_include = data.get("include_rules")
    include_rules = raw_include if type(raw_include) is bool else True

    try:
        import database
        from routers import local_watch as local_watch_router

        rules_raw = await database.list_watch_rules(username)
        rules = [
            rule for rule in (rules_raw if isinstance(rules_raw, list) else [])
            if isinstance(rule, dict) and _owned(rule, username)
        ]
        enabled_rules = [
            rule for rule in rules
            if is_watch_rule_enabled(rule)
        ]
        enabled_ids = [
            rule.get("id") for rule in enabled_rules
            if isinstance(rule.get("id"), (int, str)) and not isinstance(rule.get("id"), bool)
        ]
        try:
            states = await local_watch_router.rule_capture_states(username, enabled_ids)
        except Exception:
            states = {}
        if not isinstance(states, dict):
            states = {}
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
            alerts_raw = await old_fn(username, after=0)
            is_desc = False
        elif callable(new_fn):
            alerts_raw = await new_fn(username, limit=50)
            is_desc = True
        else:
            alerts_raw = await old_fn(username, after=0)
            is_desc = False
        alerts = [
            alert for alert in (alerts_raw if isinstance(alerts_raw, list) else [])
            if isinstance(alert, dict) and _owned(alert, username)
        ]

        issue_count = 0
        rule_notes: dict = {}
        for rule in rules:
            rule_id = rule.get("id")
            if not is_watch_rule_enabled(rule):
                rule_notes[rule_id] = ("disabled", "已停用")
                continue
            state = lookup_rule_capture_state(states, rule_id)
            message = ""
            if isinstance(state, dict):
                ok = state.get("ok") is True
                neutral = state.get("neutral") is True
                raw_message = state.get("message")
                if isinstance(raw_message, str) and raw_message.strip():
                    message = raw_message.strip()
                if ok:
                    rule_notes[rule_id] = ("ok", message or "监控中")
                elif neutral:
                    rule_notes[rule_id] = ("neutral", message or "等待首次截图")
                else:
                    issue_count += 1
                    rule_notes[rule_id] = (
                        "issue",
                        f"采集异常：{message}" if message else "采集异常",
                    )
            else:
                issue_count += 1
                rule_notes[rule_id] = ("issue", "采集异常：尚未上报采集状态")

        lines = [
            "本机观察摘要",
            f"启用规则：{len(enabled_rules)} 条" + (
                f"（共 {len(rules)} 条规则）" if len(rules) != len(enabled_rules) else ""
            ),
            f"提醒：{len(alerts)} 条",
            f"采集异常：{issue_count} 条",
        ]
        if include_rules:
            lines.append("规则：")
            if not rules:
                lines.append("- 暂无规则")
            else:
                for rule in rules[:20]:
                    name = _truncate(_single_line(rule.get("name") or "未命名规则"), 40)
                    note = rule_notes.get(rule.get("id"), ("", "状态未知"))[1]
                    lines.append(f"- {name}：{note}")
                if len(rules) > 20:
                    lines.append(f"……另有 {len(rules) - 20} 条规则未列出。")

        if is_desc:
            selected_alerts = alerts[:limit]
        else:
            selected_alerts = list(reversed(alerts[-limit:])) if alerts else []
        if not selected_alerts:
            lines.append("暂无告警。")
        else:
            lines.append(f"最近告警（最新在前，显示 {len(selected_alerts)} 条）：")
            for index, alert in enumerate(selected_alerts, 1):
                rule_name = _truncate(_single_line(alert.get("rule_name") or "已删除规则"), 60)
                created_at = _single_line(alert.get("created_at") or "")
                summary = _truncate(_single_line(alert.get("summary") or ""), 200)
                content = _truncate(str(alert.get("content") or "").strip(), 300)
                header = f"{index}. 规则：{rule_name}"
                if created_at:
                    header += f" · 时间：{created_at}"
                lines.append(header)
                if summary:
                    lines.append(f"   摘要：{summary}")
                if content:
                    lines.append(f"   正文：{content}")

        body = "\n".join(lines)
        return tool_envelope.wrap_tool_output("read_local_watch", body, untrusted=True), False
    except Exception as exc:
        return tool_envelope.sanitize_tool_error("read_local_watch", str(exc)), True
