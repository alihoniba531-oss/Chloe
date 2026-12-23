"""导演任务定义；硬约束用于本地校验，创作偏好只产生警告。"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .casting_prompts import CASTING_LOOK_SCHEMA


def _object(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


def _string(*, empty: bool = False) -> dict:
    return {"type": "string", **({} if empty else {"minLength": 1})}


def _array(items: dict, **constraints) -> dict:
    return {"type": "array", "items": items, **constraints}


def _tolerant_number(value):
    """读取数值时长；bool 与非数值视为缺失，数值字符串按数字处理。"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
        if not math.isfinite(number):
            return None
        return int(number) if number.is_integer() else number
    return None


def _shot_duration(shot: dict) -> float:
    for key in ("edit_duration_s", "duration_s"):
        value = _tolerant_number(shot.get(key))
        if value is not None:
            return float(value)
    return 0.0


def _no_warnings(output: dict, inputs: dict) -> list[str]:
    return []


def _style_warnings(output: dict, inputs: dict) -> list[str]:
    return [] if 2 <= len(output["proposals"]) <= 3 else ["风格提案建议为 2–3 个，当前结果已原样保留。"]


def _look_warnings(output: dict, inputs: dict) -> list[str]:
    warnings = []
    for index, entry in enumerate(output.get("looks") or [], 1):
        for key, value in (entry.get("look") or {}).items():
            if isinstance(value, str) and len(value) > 60:
                warnings.append(f"第 {index} 条造型说明的「{key}」超过 60 字。")
    return warnings


def _shot_plan_warnings(output: dict, inputs: dict) -> list[str]:
    warnings = []
    target = inputs.get("target_seconds")
    total = sum(_shot_duration(shot) for shot in output.get("shots") or [] if isinstance(shot, dict))
    if isinstance(target, (int, float)) and target > 0 and (
            total < target * .8 or total > target * 1.2):
        warnings.append(f"分镜时长合计约 {total:.1f} 秒，与目标 {target} 秒偏差超过 20%。")
    if inputs.get("kb_text") and not output.get("template_id"):
        warnings.append("带知识库时建议填写所用模板的卡片 id。")
    return warnings


def _cross_review_warnings(output: dict, inputs: dict) -> list[str]:
    warnings = []
    if output.get("verdict") == "ok" and output.get("issues"):
        warnings.append("审核结论为 ok，但仍列出了问题；结论已原样保留。")
    if len(output.get("issues") or []) > 20:
        warnings.append("审核问题较多，建议优先处理 must 项。")
    return warnings


@dataclass(frozen=True)
class BrainTask:
    name: str
    prompt_template: str
    schema: dict
    soft_checks: Callable[[dict, dict], list[str]]
    max_tokens: int
    effort: str = "low"


READ_THROUGH_SCHEMA = _object({
    **{name: _string() for name in ("logline", "synopsis", "genre", "tone", "theme", "pacing")},
    "adaptation_risks": _array(_string()),
})
STYLE_PROPOSALS_SCHEMA = _object({
    "proposals": _array(_object({name: _string() for name in (
        "name", "visual_style", "palette", "camera", "lighting", "rationale",
    )}), minItems=1, maxItems=5),
})
BIBLE_EXTRACT_SCHEMA = _object({
    "characters": _array(_object({
        "name": _string(), "role": _string(), "description": _string(),
        "appearance_status": {"type": "string", "enum": ["from_text", "needs_author"]},
        "appearance_excerpt": _string(empty=True),
    })),
    "locations": _array(_object({"name": _string(), "description": _string()})),
    "props": _array(_object({"name": _string(), "description": _string()})),
})
FRAME_QC_SCHEMA = _object({name: _object({"passed": {"type": "boolean"}, "notes": _string()})
                           for name in ("structure", "materials", "physics", "realistic_frontal_face")})
_DIALOGUE_LINE_SCHEMA = _object({
    "speaker": _string(),
    "speaker_item_id": {"type": ["string", "null"]},
    "text": _string(),
    "role": {"type": "string", "enum": ["dialogue", "narration"]},
    "direction": _string(empty=True),
})
SHOT_PLAN_SCHEMA = _object({
    "template_id": {"type": ["string", "null"]},
    "deviations": _string(empty=True),
    "shots": _array(_object({
        "no": {"type": "integer", "minimum": 1},
        "beat": _string(),
        "shot_size": _string(),
        "angle": _string(),
        "camera": _string(),
        "action": _string(),
        "first_frame_prompt": _string(),
        "video_prompt": _string(),
        "dialogue": _string(empty=True),
        "sound_intent": _string(empty=True),
        "duration_s": {"type": "number", "exclusiveMinimum": 0, "maximum": 120},
        "sensitive": _array({"type": "string", "enum": [
            "face_closeup", "structure", "material", "giant_offscreen", "ip_risk"]}),
        "basis": _array(_string()),
        # 新增时长拆分与结构化台词字段仅作为可选补充，旧 shot_plan / kb_trial 输出保持合法。
        "edit_duration_s": {"type": "number", "exclusiveMinimum": 0, "maximum": 60},
        "gen_duration_s": {"type": "integer", "minimum": 4, "maximum": 30},
        "asset_ids": _array(_string()),
        "dialogue_lines": _array(_DIALOGUE_LINE_SCHEMA),
    }), minItems=1, maxItems=60),
})
SHOT_PLAN_SCHEMA["properties"]["shots"]["items"]["required"] = [
    "no", "beat", "shot_size", "angle", "camera", "action", "first_frame_prompt",
    "video_prompt", "dialogue", "sound_intent", "duration_s", "sensitive", "basis",
]
EPISODE_SHOT_PLAN_SCHEMA = _object({
    "template_id": {"type": ["string", "null"]},
    "deviations": _string(empty=True),
    "shots": _array(_object({
        "no": {"type": "integer", "minimum": 1},
        "beat": _string(),
        "shot_size": _string(),
        "angle": _string(),
        "camera": _string(),
        "action": _string(),
        "first_frame_prompt": _string(),
        "video_prompt": _string(),
        "dialogue": _string(empty=True),
        "dialogue_lines": _array(_DIALOGUE_LINE_SCHEMA),
        "sound_intent": _string(empty=True),
        "edit_duration_s": {"type": "number", "exclusiveMinimum": 0, "maximum": 60},
        "gen_duration_s": {"type": "integer", "minimum": 4, "maximum": 30},
        "asset_ids": _array(_string()),
        "sensitive": _array({"type": "string", "enum": [
            "face_closeup", "structure", "material", "giant_offscreen", "ip_risk"]}),
        "basis": _array(_string()),
    }), minItems=1, maxItems=60),
})
CROSS_REVIEW_SCHEMA = _object({
    "verdict": {"type": "string", "enum": ["ok", "issues"]},
    "summary": _string(),
    "issues": _array(_object({
        "severity": {"type": "string", "enum": ["must", "should"]},
        "kind": {"type": "string", "enum": ["logic", "fidelity", "storyboard", "continuity"]},
        "where": _string(),
        "source_ref": {"type": ["string", "null"]},
        "problem": _string(),
        "suggestion": _string(),
    }), maxItems=30),
})

TASKS = {
    "read_through": BrainTask("通读结论", "read_through.md", READ_THROUGH_SCHEMA, _no_warnings, 4096),
    "style_proposals": BrainTask("风格提案", "style_proposals.md", STYLE_PROPOSALS_SCHEMA, _style_warnings, 6144),
    "bible_extract": BrainTask("人物、场景、道具表", "bible_extract.md", BIBLE_EXTRACT_SCHEMA, _no_warnings, 12000),
    "frame_qc": BrainTask("看图质检", "frame_qc.md", FRAME_QC_SCHEMA, _no_warnings, 4096),
    "shot_plan": BrainTask("导演拆镜", "shot_plan.md", SHOT_PLAN_SCHEMA, _shot_plan_warnings, 8192),
    "episode_shot_plan": BrainTask("单集分镜", "episode_shot_plan.md", EPISODE_SHOT_PLAN_SCHEMA,
                                   _shot_plan_warnings, 12000),
    "cross_review": BrainTask("交叉审核", "cross_review.md", CROSS_REVIEW_SCHEMA, _cross_review_warnings, 4096),
}
TEXT_TASKS = ("read_through", "style_proposals", "bible_extract")


def get_task(task: str) -> BrainTask:
    try:
        return TASKS[task]
    except (KeyError, TypeError):
        raise ValueError("不支持的导演任务") from None


def task_prompt(task: str) -> str:
    return (Path(__file__).with_name("prompts") / get_task(task).prompt_template).read_text(encoding="utf-8")


def task_hard_errors(task: str, output: dict, inputs: dict) -> list[str]:
    """依赖原文的约束不能只靠 JSON Schema 表达。"""
    errors = []
    if task == "bible_extract":
        source = inputs.get("text", "")
        for index, character in enumerate(output["characters"]):
            excerpt = character["appearance_excerpt"]
            path = f"$.characters[{index}].appearance_excerpt"
            if character["appearance_status"] == "needs_author" and excerpt:
                errors.append(path + " 原文未写外形时必须留空，不得编造")
            elif character["appearance_status"] == "from_text" and (not excerpt.strip() or excerpt not in source):
                errors.append(path + " 必须是原文中非空的逐字外形摘录")
    elif task == 'novel_complete':
        expected = [item['chapter'] for item in inputs.get('chapters', [])]
        actual = [item['chapter'] for item in output['chapters']]
        if sorted(expected) != sorted(actual):
            errors.append('$.chapters 必须逐一包含全部输入章号，不得重复或越界')
    elif task == 'episode_plan':
        units = {item['seq'] for item in inputs.get('units', [])}
        previous = 0
        for index, episode in enumerate(output['episodes']):
            first, last = episode['unit_from'], episode['unit_to']
            if (first > last or first <= previous or not units or first < min(units) or last > max(units)
                    or sum(first <= seq <= last for seq in units) != last - first + 1):
                errors.append(f'$.episodes[{index}] 范围必须有序、非空、互不重叠且位于本段内')
            previous = last
    elif task == 'shot_plan' and inputs.get('kb_text'):
        # 带知识库时必须注明依据，否则无法做带/不带知识库的对照。
        for index, shot in enumerate(output['shots']):
            if not shot['basis']:
                errors.append(f'$.shots[{index}].basis 带知识库时每镜必须至少引用一张卡片 id')
    elif task == 'episode_shot_plan':
        available = inputs.get('available_asset_ids')
        allowed = set(available) if isinstance(available, (list, set, tuple)) else None
        need_basis = bool(inputs.get('kb_text'))
        for index, shot in enumerate(output.get('shots') or []):
            path = f'$.shots[{index}]'
            number = shot.get('no')
            if type(number) is not int or number != index + 1:
                errors.append(f'{path}.no 必须从 1 开始连续编号，应为 {index + 1}')
            gen = _tolerant_number(shot.get('gen_duration_s'))
            edit = _tolerant_number(shot.get('edit_duration_s'))
            if gen is not None and edit is not None and gen < edit:
                errors.append(f'{path}.gen_duration_s 必须大于等于 edit_duration_s')
            if need_basis and not shot.get('basis'):
                errors.append(f'{path}.basis 带知识库时每镜必须至少引用一张卡片 id')
            if allowed is not None:
                for asset_index, asset_id in enumerate(shot.get('asset_ids') or []):
                    if asset_id not in allowed:
                        errors.append(f'{path}.asset_ids[{asset_index}] 必须引用给定的 G1 条目 id')
                for line_index, line in enumerate(shot.get('dialogue_lines') or []):
                    speaker_id = line.get('speaker_item_id') if isinstance(line, dict) else None
                    if speaker_id is not None and speaker_id not in allowed:
                        errors.append(
                            f'{path}.dialogue_lines[{line_index}].speaker_item_id 必须引用给定的 G1 条目 id')
        if inputs.get('single_shot') is True and len(output.get('shots') or []) != 1:
            errors.append('$.shots 单镜重拆时必须只输出 1 个镜头')
    elif task == 'cross_review':
        seen_should = False
        for index, issue in enumerate(output['issues']):
            if issue['severity'] == 'should':
                seen_should = True
            elif seen_should:
                errors.append(f'$.issues[{index}] must 问题必须排在 should 之前')
    return errors


def normalize_shot(shot: dict) -> dict:
    """规范化单镜的剪辑/生成时长、引用条目与结构化台词；不修改入参。"""
    result = dict(shot)
    edit = _tolerant_number(shot.get("edit_duration_s"))
    if edit is None:
        edit = _tolerant_number(shot.get("duration_s"))
    if edit is None:
        edit = 0
    result["edit_duration_s"] = edit
    gen = _tolerant_number(shot.get("gen_duration_s"))
    if gen is None:
        gen = max(4, math.ceil(edit))
    elif isinstance(gen, float) and gen.is_integer():
        gen = int(gen)
    result["gen_duration_s"] = gen
    assets = shot.get("asset_ids")
    result["asset_ids"] = list(assets) if isinstance(assets, (list, tuple)) else []
    lines = shot.get("dialogue_lines")
    if isinstance(lines, (list, tuple)):
        result["dialogue_lines"] = [dict(line) if isinstance(line, dict) else line for line in lines]
    elif lines is None:
        dialogue = shot.get("dialogue")
        if isinstance(dialogue, str) and dialogue.strip():
            result["dialogue_lines"] = [{
                "speaker": "",
                "speaker_item_id": None,
                "text": dialogue.strip(),
                "role": "dialogue",
                "direction": "",
            }]
        else:
            result["dialogue_lines"] = []
    else:
        result["dialogue_lines"] = []
    return result


# WO3c: the four tasks share scene units; timing is a computed soft constraint.
_SCENE = _object({
    'location': _string(empty=True), 'summary': _string(),
    'characters': _array(_string()), 'est_seconds': {'type': 'integer', 'minimum': 1},
    'change': _string(empty=True), 'start_anchor': {'type': 'string', 'minLength': 8, 'maxLength': 30},
})
_ENTITY = _object({'name': _string(), 'description': _string(empty=True),
                   'first_chapter': {'type': 'integer', 'minimum': 1}, 'excerpt': _string(empty=True)})
NOVEL_COMPLETE_SCHEMA = _object({
    'chapters': _array(_object({'chapter': {'type': 'integer', 'minimum': 1},
                               'scenes': _array(_SCENE, minItems=1)}), minItems=1),
    'locations': _array(_ENTITY), 'props': _array(_ENTITY),
    'appearance_fills': _array(_object({'character': _string(), 'excerpt': _string()})),
    'new_characters': _array(_object({'name': _string(), 'role': _string(empty=True),
                                     'first_chapter': {'type': 'integer', 'minimum': 1},
                                     'excerpt': _string(empty=True)})),
})
TEXT_MAP_SCHEMA = _object({
    'summary': _string(), 'scenes': _array(_SCENE, minItems=1),
    'characters': _array(_object({'name': _string(), 'aliases': _array(_string()),
                                'role': _string(empty=True), 'excerpt': _string(empty=True)})),
    'locations': _array(_ENTITY), 'props': _array(_ENTITY),
})
SYNOPSIS_SCHEMA = _object({**{key: _string() for key in ('logline', 'synopsis', 'genre', 'tone')},
                           'themes': _array(_string())})
EPISODE_PLAN_SCHEMA = _object({'episodes': _array(_object({
    'unit_from': {'type': 'integer', 'minimum': 1}, 'unit_to': {'type': 'integer', 'minimum': 1},
    'title': _string(), 'change': _string(empty=True), 'hook': _string(empty=True),
}), minItems=1)})


def _episode_warnings(output, inputs):
    units = {item['seq']: item for item in inputs.get('units', [])}
    covered, warnings = set(), []
    for index, episode in enumerate(output['episodes'], 1):
        seqs = {seq for seq in units if episode['unit_from'] <= seq <= episode['unit_to']}
        covered.update(seqs)
        seconds = sum(units[seq].get('est_seconds') or 0 for seq in seqs if seq in units)
        if seconds < inputs.get('target_min', 180) * .85 or seconds > inputs.get('target_max', 240) * 1.15:
            warnings.append(f'第 {index} 集预估时长超出目标区间 ±15%。')
    if set(units) - covered:
        warnings.append('本段有未纳入分集的单元。')
    return warnings


TASKS.update({
    "casting_look": BrainTask("造型说明", "casting_look.md", CASTING_LOOK_SCHEMA, _look_warnings, 4096),
    'novel_complete': BrainTask('小说补全', 'novel_complete.md', NOVEL_COMPLETE_SCHEMA, _no_warnings, 8192),
    'text_map': BrainTask('逐块通读', 'text_map.md', TEXT_MAP_SCHEMA, _no_warnings, 4096),
    'synopsis': BrainTask('故事梗概', 'synopsis.md', SYNOPSIS_SCHEMA, _no_warnings, 2048),
    'episode_plan': BrainTask('分集方案', 'episode_plan.md', EPISODE_PLAN_SCHEMA, _episode_warnings, 4096),
})
BREAKDOWN_TASKS = ('novel_complete', 'text_map', 'synopsis', 'episode_plan')
