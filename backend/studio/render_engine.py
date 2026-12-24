"""本地成片合成引擎：ffmpeg 管线、时间轴、字幕条与 SRT/VTT 纯函数。

所有 ffmpeg 调用都通过 ``_spawn`` 启动（无 shell），并带有超时与取消事件 kill；
ffprobe 校验统一复用 ``studio.storage.probe_video`` / ``probe_audio``。
"""
from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
import inspect
import json
import math
from pathlib import Path
import re
import shutil

from . import storage


RESOLUTIONS = {
    "16:9": {"720P": (1280, 720), "1080P": (1920, 1080)},
    "9:16": {"720P": (720, 1280), "1080P": (1080, 1920)},
}
SUBTITLE_STYLES = ("default", "cinematic", "soft", "none")
TRANSITIONS = ("cut", "crossfade")
CJK_FONT_CANDIDATES = (
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
)

FONT_MISSING_WARNING = "当前运行环境未找到中文字体，已降级为软字幕轨并保留 SRT/VTT 下载"
_TIMESTAMP_RE = re.compile(r"(\d{2}:\d{2}:\d{2}),(\d{3})")


class RenderError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class RenderCancelledError(RenderError):
    def __init__(self, message: str = "本地合成已取消"):
        super().__init__("cancelled", message)


@dataclass
class RenderClip:
    shot_no: int
    video_path: Path
    edit_duration_s: float
    dub_paths: list[Path] = field(default_factory=list)
    dialogue_lines: list[dict] = field(default_factory=list)


@dataclass
class RenderResult:
    video_path: Path
    duration_s: float
    width: int
    height: int
    fps: float
    has_audio: bool
    srt_text: str
    vtt_text: str
    effective_subtitle_style: str
    warnings: list[str]


def _clip_value(clip, key: str, default=None):
    if isinstance(clip, dict):
        return clip.get(key, default)
    return getattr(clip, key, default)


def _finite_number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def compute_timeline(clips, *, transition: str = "cut", transition_s: float = 0.3) -> list[dict]:
    """按剪辑时长计算每镜时间轴；crossfade 精确扣减相邻重叠，过短退化硬切。"""
    if transition not in TRANSITIONS:
        raise RenderError("invalid_transition", "转场仅支持 cut 或 crossfade")
    clip_list = list(clips or [])
    if not clip_list:
        return []
    shot_nos: list[int] = []
    durations: list[float] = []
    for clip in clip_list:
        raw_duration = _clip_value(clip, "edit_duration_s", None)
        duration = _finite_number(raw_duration)
        if duration is None or duration <= 0:
            raise RenderError("invalid_clip", "镜头剪辑时长无效")
        shot_no = _clip_value(clip, "shot_no", 0)
        shot_nos.append(shot_no if isinstance(shot_no, int) and not isinstance(shot_no, bool)
                        else len(shot_nos) + 1)
        durations.append(duration)

    eff_fade = 0.0
    if transition == "crossfade" and len(clip_list) >= 2:
        raw_s = _finite_number(transition_s)
        if raw_s is None:
            raise RenderError("invalid_transition", "转场时长无效")
        eff_fade = min(max(raw_s, 0.0), min(durations) / 3.0)
        if eff_fade < 0.05:
            eff_fade = 0.0

    timeline: list[dict] = []
    if eff_fade >= 0.05:
        count = len(clip_list)
        for index, (shot_no, duration) in enumerate(zip(shot_nos, durations)):
            if index == 0:
                start_s = 0.0
                end_s = duration
            else:
                start_s = max(0.0, timeline[-1]["end_s"] - eff_fade)
                end_s = start_s + duration
            timeline.append({
                "shot_no": shot_no,
                "start_s": float(start_s),
                "end_s": float(end_s),
                "duration_s": float(duration),
                "fade_out_s": float(eff_fade if index < count - 1 else 0.0),
            })
        return timeline

    cursor = 0.0
    for shot_no, duration in zip(shot_nos, durations):
        start_s = cursor
        end_s = start_s + duration
        timeline.append({
            "shot_no": shot_no,
            "start_s": float(start_s),
            "end_s": float(end_s),
            "duration_s": float(duration),
            "fade_out_s": 0.0,
        })
        cursor = end_s
    return timeline


def _normalize_override_cues(overrides: list) -> list[dict]:
    cues: list[dict] = []
    for item in overrides:
        if not isinstance(item, dict):
            continue
        start_s = _finite_number(item.get("start_s"))
        end_s = _finite_number(item.get("end_s"))
        if start_s is None or end_s is None:
            continue
        if start_s < 0 or end_s <= start_s:
            continue
        raw_text = item.get("text")
        if not isinstance(raw_text, str):
            continue
        text = raw_text.strip()
        if not text:
            continue
        raw_speaker = item.get("speaker")
        speaker = raw_speaker.strip() if isinstance(raw_speaker, str) else ""
        cues.append({"start_s": float(start_s), "end_s": float(end_s),
                     "text": text, "speaker": speaker})
    cues.sort(key=lambda cue: (cue["start_s"], cue["end_s"]))
    return [
        {"index": index, "start_s": cue["start_s"], "end_s": cue["end_s"],
         "text": cue["text"], "speaker": cue["speaker"]}
        for index, cue in enumerate(cues, 1)
    ]


def build_subtitle_cues(shots, timeline, overrides=None) -> list[dict]:
    """生成字幕 cue：优先规范化 overrides，否则按镜头台词字符比例分配。"""
    if isinstance(overrides, list) and overrides:
        return _normalize_override_cues(overrides)
    shot_list = list(shots or [])
    shot_map: dict = {}
    for index, shot in enumerate(shot_list):
        if not isinstance(shot, dict):
            continue
        shot_no = shot.get("shot_no")
        key = shot_no if shot_no is not None else index
        if key not in shot_map:
            shot_map[key] = shot
    timeline_items = list(timeline or [])
    cues: list[dict] = []
    for position, entry in enumerate(timeline_items):
        if not isinstance(entry, dict):
            continue
        shot_no = entry.get("shot_no")
        shot = shot_map.get(shot_no)
        if shot is None and position < len(shot_list) and isinstance(shot_list[position], dict):
            shot = shot_list[position]
        if shot is None:
            continue
        raw_start = _finite_number(entry.get("start_s"))
        raw_end = _finite_number(entry.get("end_s"))
        if raw_start is None or raw_end is None:
            continue
        seg_start = max(0.0, raw_start)
        seg_end = max(seg_start, raw_end)
        lines = shot.get("dialogue_lines")
        if not isinstance(lines, list):
            raw_lines = shot.get("dialogue_lines_json")
            if isinstance(raw_lines, str):
                try:
                    lines = json.loads(raw_lines or "[]")
                except (TypeError, ValueError):
                    lines = []
            else:
                lines = []
        if not isinstance(lines, list):
            lines = []
        parsed_lines: list[tuple[str, str]] = []
        for line in lines:
            if not isinstance(line, dict):
                continue
            raw_text = line.get("text")
            if not isinstance(raw_text, str):
                continue
            text = raw_text.strip()
            if not text:
                continue
            raw_speaker = line.get("speaker")
            speaker = raw_speaker.strip() if isinstance(raw_speaker, str) else ""
            parsed_lines.append((text, speaker))
        if not parsed_lines:
            continue
        inner_start = seg_start + 0.05
        inner_end = seg_end - 0.05
        if inner_end < inner_start:
            middle = (seg_start + seg_end) / 2.0
            inner_start = middle
            inner_end = middle
        inner_start = max(seg_start, min(inner_start, seg_end))
        inner_end = max(inner_start, min(inner_end, seg_end))
        span = max(0.0, inner_end - inner_start)
        lengths = [max(1, len(text)) for text, _speaker in parsed_lines]
        total_chars = sum(lengths)
        consumed = 0
        for (text, speaker), length in zip(parsed_lines, lengths):
            start_s = inner_start + span * (consumed / total_chars)
            consumed += length
            end_s = inner_start + span * (consumed / total_chars)
            start_s = max(seg_start, min(max(0.0, start_s), seg_end))
            end_s = max(start_s, min(max(0.0, end_s), seg_end))
            cues.append({"start_s": float(start_s), "end_s": float(end_s),
                         "text": text, "speaker": speaker})
    cues.sort(key=lambda cue: (cue["start_s"], cue["end_s"]))
    return [
        {"index": index, "start_s": cue["start_s"], "end_s": cue["end_s"],
         "text": cue["text"], "speaker": cue["speaker"]}
        for index, cue in enumerate(cues, 1)
    ]


def _format_timestamp(seconds, separator: str = ",") -> str:
    number = _finite_number(seconds)
    if number is None:
        number = 0.0
    total_ms = max(0, int(round(number * 1000)))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def _cue_blocks(cues, separator: str) -> list[str]:
    blocks: list[str] = []
    for position, cue in enumerate(cues or [], 1):
        if not isinstance(cue, dict):
            continue
        index = cue.get("index")
        if isinstance(index, bool) or not isinstance(index, int) or index < 1:
            index = position
        raw_text = cue.get("text")
        text = raw_text if isinstance(raw_text, str) else ("" if raw_text is None else str(raw_text))
        start_s = _format_timestamp(cue.get("start_s", 0), separator)
        end_s = _format_timestamp(cue.get("end_s", 0), separator)
        blocks.append(f"{index}\n{start_s} --> {end_s}\n{text}")
    return blocks


def format_srt(cues) -> str:
    blocks = _cue_blocks(cues, ",")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def format_vtt(cues) -> str:
    blocks = _cue_blocks(cues, ".")
    if not blocks:
        return "WEBVTT\n\n"
    return "WEBVTT\n\n" + "\n\n".join(blocks) + "\n"


def srt_to_vtt(srt_text: str) -> str:
    if not isinstance(srt_text, str) or not srt_text.strip():
        return "WEBVTT\n\n"
    text = srt_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    stripped = text.lstrip("\n")
    if stripped.startswith("WEBVTT"):
        lines = stripped.split("\n")
        body = "\n".join(lines[1:]).lstrip("\n")
    else:
        body = stripped
    body = _TIMESTAMP_RE.sub(r"\1.\2", body).strip("\n").rstrip()
    if not body:
        return "WEBVTT\n\n"
    return "WEBVTT\n\n" + body + "\n"


def _text_width(draw, text: str, font) -> float:
    try:
        return float(draw.textlength(text, font=font))
    except Exception:
        try:
            return float(font.getlength(text))
        except Exception:
            box = font.getbbox(text)
            return float(box[2] - box[0])


def _wrap_two_lines(draw, text: str, font, max_width: float) -> list[str]:
    normalized = " ".join(str(text or "").split()).strip()
    if not normalized:
        return [""]

    def fits(candidate: str) -> bool:
        return _text_width(draw, candidate, font) <= max_width

    if fits(normalized):
        return [normalized]
    first = ""
    consumed = 0
    for index, char in enumerate(normalized, 1):
        candidate = normalized[:index]
        if fits(candidate):
            first = candidate
            consumed = index
        else:
            break
    if not first:
        first = normalized[:1]
        consumed = 1
    first = first.rstrip()
    remaining = normalized[consumed:].lstrip()
    if not remaining:
        return [first]
    if fits(remaining):
        return [first, remaining]
    ellipsis = "…"
    second = ""
    for index in range(1, len(remaining)):
        candidate = remaining[:index].rstrip() + ellipsis
        if fits(candidate):
            second = candidate
        else:
            break
    if not second:
        second = ellipsis
    return [first, second]


def render_subtitle_strip_png(text: str, *, width: int, height: int, style: str,
                              font_path: Path, out_path: Path) -> Path:
    """用 Pillow 生成透明底字幕条 PNG（宽度固定，高度动态，底部透明安全区）。"""
    from PIL import Image, ImageDraw, ImageFont

    width = int(width)
    height = int(height)
    if width <= 0 or height <= 0:
        raise ValueError("字幕条尺寸无效")
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    bottom_safe = min(int(height * 0.06), max(0, height - 1))
    max_content_height = max(1, height - bottom_safe)
    font_size = max(12, int(round(width * 0.032)))
    font_size = min(font_size, max(8, int(max_content_height * 0.22)))
    try:
        font = ImageFont.truetype(str(font_path), font_size)
    except (OSError, ValueError):
        font = ImageFont.load_default()
    probe = Image.new("RGBA", (1, 1))
    probe_draw = ImageDraw.Draw(probe)
    max_text_width = width * 0.86
    lines = _wrap_two_lines(probe_draw, text, font, max_text_width)
    line_widths = [_text_width(probe_draw, line, font) for line in lines]
    max_line_width = max(line_widths) if line_widths else 0.0
    probe.close()

    line_height = max(1, int(round(font_size * 1.28)))
    pad_y = max(6, int(round(font_size * 0.32)))
    content_height = min(max_content_height,
                         max(1, line_height * len(lines) + pad_y * 2))
    total_height = min(height, content_height + bottom_safe)
    if total_height < 1:
        total_height = 1
    content_bottom = max(1, total_height - bottom_safe)
    if content_bottom > total_height:
        content_bottom = total_height
    image = Image.new("RGBA", (width, total_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    pad_x = max(12, int(round(font_size * 0.55)))
    bar_width = min(width, int(math.ceil(max_line_width + pad_x * 2)))
    bar_x0 = max(0, (width - bar_width) // 2)
    bar_x1 = min(width - 1, bar_x0 + bar_width - 1)
    if style == "cinematic":
        shadow_offset = max(1, int(round(font_size / 18)))
        for line_index, line in enumerate(lines):
            center_y = content_bottom / 2.0 + (line_index - (len(lines) - 1) / 2.0) * line_height
            draw.text((width // 2 + shadow_offset, int(round(center_y)) + shadow_offset),
                      line, font=font, fill=(0, 0, 0, 170), anchor="mm")
        for line_index, line in enumerate(lines):
            center_y = content_bottom / 2.0 + (line_index - (len(lines) - 1) / 2.0) * line_height
            draw.text((width // 2, int(round(center_y))), line, font=font,
                      fill=(255, 255, 255, 255), anchor="mm")
    else:
        radius = max(0, min(24, content_bottom // 4, max(0, (bar_x1 - bar_x0) // 2)))
        if bar_x1 >= bar_x0 and content_bottom >= 1:
            if radius > 0:
                draw.rounded_rectangle((bar_x0, 0, bar_x1, content_bottom - 1),
                                       radius=radius, fill=(0, 0, 0, 155))
            else:
                draw.rectangle((bar_x0, 0, bar_x1, content_bottom - 1),
                               fill=(0, 0, 0, 155))
        stroke_width = max(1, int(round(font_size / 24.0)))
        for line_index, line in enumerate(lines):
            center_y = content_bottom / 2.0 + (line_index - (len(lines) - 1) / 2.0) * line_height
            draw.text((width // 2, int(round(center_y))), line, font=font,
                      fill=(255, 255, 255, 255), anchor="mm",
                      stroke_width=stroke_width, stroke_fill=(0, 0, 0, 210))
    image.save(out, format="PNG")
    image.close()
    if not out.is_file() or out.stat().st_size <= 0:
        raise RenderError("subtitle_render_failed", "字幕条图片生成失败")
    return out


async def _spawn(args: list[str]) -> asyncio.subprocess.Process:
    return await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )


def _find_cjk_font() -> Path | None:
    for candidate in CJK_FONT_CANDIDATES:
        try:
            path = Path(candidate)
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def _ffmpeg_args(*args: str) -> list[str]:
    return ["ffmpeg", "-nostdin", "-hide_banner", "-y", *args]


def _number(value: float) -> str:
    return f"{float(value):.6f}"


def _safe_tail(stderr_text: str, limit: int = 600) -> str:
    cleaned = (stderr_text or "").replace("\x00", "").strip()
    if not cleaned:
        return ""
    lines = [line for line in cleaned.splitlines() if line.strip()]
    tail = " | ".join(lines[-8:])
    if len(tail) > limit:
        tail = tail[-limit:]
    return tail


async def _kill_process(proc) -> None:
    try:
        result = proc.kill()
        if inspect.isawaitable(result):
            await result
    except ProcessLookupError:
        pass
    except Exception:
        pass
    try:
        result = proc.wait()
        if inspect.isawaitable(result):
            await result
    except Exception:
        pass


async def _run_ffmpeg(args: list[str], cancel_event: asyncio.Event | None = None,
                      timeout_s: float = 300.0) -> str:
    if cancel_event is not None and cancel_event.is_set():
        raise RenderCancelledError()
    try:
        proc = await _spawn(args)
    except FileNotFoundError:
        raise RenderError("ffmpeg_unavailable", "未安装 ffmpeg，无法本地合成") from None
    except OSError as exc:
        raise RenderError("ffmpeg_failed", f"无法启动 ffmpeg：{type(exc).__name__}") from None
    communicate = asyncio.ensure_future(proc.communicate())
    cancel_task = asyncio.ensure_future(cancel_event.wait()) if cancel_event is not None else None
    try:
        loop = asyncio.get_running_loop()
        try:
            limit = float(timeout_s)
        except (TypeError, ValueError):
            limit = 300.0
        if not math.isfinite(limit):
            limit = 300.0
        limit = max(0.0, limit)
        deadline = loop.time() + limit
        while True:
            if cancel_event is not None and cancel_event.is_set():
                await _kill_process(proc)
                raise RenderCancelledError()
            remaining = deadline - loop.time()
            if remaining <= 0:
                await _kill_process(proc)
                raise RenderError("render_timeout", "本地合成超时，请稍后重试")
            waiters = [communicate]
            if cancel_task is not None:
                waiters.append(cancel_task)
            done, _pending = await asyncio.wait(
                waiters, timeout=min(0.05, remaining), return_when=asyncio.FIRST_COMPLETED)
            if communicate in done:
                if cancel_event is not None and cancel_event.is_set():
                    await _kill_process(proc)
                    raise RenderCancelledError()
                try:
                    _stdout, stderr = communicate.result()
                except Exception as exc:
                    raise RenderError("ffmpeg_failed", f"ffmpeg 输出读取失败：{type(exc).__name__}") from None
                if isinstance(stderr, bytes):
                    text = stderr.decode("utf-8", errors="replace")
                elif stderr is None:
                    text = ""
                else:
                    text = str(stderr)
                returncode = getattr(proc, "returncode", None)
                if returncode != 0:
                    tail = _safe_tail(text)
                    raise RenderError(
                        "ffmpeg_failed",
                        f"ffmpeg 执行失败（退出码 {returncode}）：{tail or '无错误输出'}")
                return text
            if cancel_task is not None and cancel_task in done:
                if cancel_event is not None and cancel_event.is_set():
                    await _kill_process(proc)
                    raise RenderCancelledError()
    except asyncio.CancelledError:
        await _kill_process(proc)
        raise
    finally:
        if cancel_task is not None and not cancel_task.done():
            cancel_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await cancel_task
        if not communicate.done():
            communicate.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await communicate


def _parse_loudnorm(stderr_text: str) -> dict | None:
    for blob in reversed(re.findall(r"\{[^{}]*\}", stderr_text or "")):
        if "input_i" not in blob:
            continue
        try:
            data = json.loads(blob)
        except (TypeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        try:
            values = {key: float(data[key]) for key in
                      ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}
        except (KeyError, TypeError, ValueError):
            return None
        if not math.isfinite(values["input_i"]):
            return None
        if not all(math.isfinite(value) for value in values.values()):
            return None
        return values
    return None


async def _normalize_clip(source: Path, target: Path, *, width: int, height: int,
                          fps: float, cut_dur: float, use_audio: bool,
                          audio_volume: float, cancel_event, timeout_s: float) -> None:
    video_chain = (
        f"[0:v:0]scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
        f"setsar=1,fps={_number(fps)},format=yuv420p,"
        f"setpts=PTS-STARTPTS,trim=duration={_number(cut_dur)},setpts=PTS-STARTPTS[v]"
    )
    if use_audio:
        audio_chain = (
            f"[0:a:0]aresample=48000,"
            f"aformat=sample_rates=48000:channel_layouts=stereo,"
            f"asetpts=PTS-STARTPTS,volume={_number(audio_volume)},"
            f"atrim=0:{_number(cut_dur)},asetpts=PTS-STARTPTS,"
            f"apad=whole_dur={_number(cut_dur)}[a]"
        )
    else:
        audio_chain = (
            f"anullsrc=r=48000:cl=stereo,atrim=0:{_number(cut_dur)},"
            f"asetpts=PTS-STARTPTS,apad=whole_dur={_number(cut_dur)}[a]"
        )
    args = _ffmpeg_args(
        "-v", "error",
        "-i", str(Path(source).resolve()),
        "-filter_complex", f"{video_chain};{audio_chain}",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-r", _number(fps),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", _number(cut_dur),
        str(Path(target).resolve()),
    )
    await _run_ffmpeg(args, cancel_event=cancel_event, timeout_s=timeout_s)


async def _concat_base(normalized: list[Path], timeline: list[dict], *,
                       eff_fade: float, target: Path, total_dur: float, fps: float,
                       cancel_event, timeout_s: float) -> None:
    args = _ffmpeg_args("-v", "error")
    for path in normalized:
        args += ["-i", str(Path(path).resolve())]
    count = len(normalized)
    if eff_fade >= 0.05 and count >= 2:
        parts: list[str] = []
        video_label = "0:v:0"
        audio_label = "0:a:0"
        for index in range(1, count):
            next_video = f"vx{index}"
            next_audio = f"ax{index}"
            offset = timeline[index]["start_s"]
            parts.append(
                f"[{video_label}][{index}:v:0]xfade=transition=fade:"
                f"duration={_number(eff_fade)}:offset={_number(offset)}[{next_video}]")
            parts.append(
                f"[{audio_label}][{index}:a:0]acrossfade=d={_number(eff_fade)}[{next_audio}]")
            video_label = next_video
            audio_label = next_audio
        graph = ";".join(parts)
        video_out = f"[{video_label}]"
        audio_out = f"[{audio_label}]"
    else:
        pairs = "".join(f"[{index}:v:0][{index}:a:0]" for index in range(count))
        graph = f"{pairs}concat=n={count}:v=1:a=1[vcat][acat]"
        video_out = "[vcat]"
        audio_out = "[acat]"
    args += [
        "-filter_complex", graph,
        "-map", video_out, "-map", audio_out,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-r", _number(fps),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", _number(total_dur),
        str(Path(target).resolve()),
    ]
    await _run_ffmpeg(args, cancel_event=cancel_event, timeout_s=timeout_s)


async def _mix_audio(base_video: Path, *, dubs: list[dict], bgm_file: Path | None,
                     bgm_loop: bool, bgm_volume: float, total_dur: float,
                     dubbing_volume: float, target: Path,
                     cancel_event, timeout_s: float) -> None:
    args = _ffmpeg_args("-v", "error", "-i", str(Path(base_video).resolve()))
    for entry in dubs:
        args += ["-i", str(Path(entry["path"]).resolve())]
    bgm_index = None
    if bgm_file is not None:
        bgm_index = 1 + len(dubs)
        if bgm_loop:
            args += ["-stream_loop", "-1"]
        args += ["-i", str(Path(bgm_file).resolve())]

    total = _number(total_dur)
    chains: list[str] = []
    labels: list[str] = []
    chains.append(
        f"[0:a:0]aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo,"
        f"asetpts=PTS-STARTPTS,apad=whole_dur={total},atrim=0:{total},"
        f"asetpts=PTS-STARTPTS[base]")
    labels.append("[base]")
    for offset, entry in enumerate(dubs, 1):
        delay_ms = max(0, int(round(float(entry["start_s"]) * 1000)))
        label = f"dub{offset}"
        chains.append(
            f"[{offset}:a:0]aresample=48000,"
            f"aformat=sample_rates=48000:channel_layouts=stereo,"
            f"asetpts=PTS-STARTPTS,volume={_number(dubbing_volume)},"
            f"adelay={delay_ms}|{delay_ms}[{label}]")
        labels.append(f"[{label}]")
    if bgm_index is not None:
        fade = min(1.0, total_dur / 4.0) if total_dur > 0 else 0.0
        fade_out_start = max(0.0, total_dur - fade)
        chain = (
            f"[{bgm_index}:a:0]aresample=48000,"
            f"aformat=sample_rates=48000:channel_layouts=stereo,"
            f"atrim=0:{total},asetpts=PTS-STARTPTS,volume={_number(bgm_volume)}")
        if fade > 0:
            chain += (f",afade=t=in:st=0:d={_number(fade)}"
                      f",afade=t=out:st={_number(fade_out_start)}:d={_number(fade)}")
        chain += "[bgm]"
        chains.append(chain)
        labels.append("[bgm]")
    chains.append(
        f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:"
        f"dropout_transition=0:normalize=0[aout]")
    graph = ";".join(chains)
    args += [
        "-filter_complex", graph,
        "-map", "[aout]", "-vn",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        "-t", total,
        str(Path(target).resolve()),
    ]
    await _run_ffmpeg(args, cancel_event=cancel_event, timeout_s=timeout_s)


async def _loudnorm_audio(source: Path, target: Path, *, cancel_event,
                          timeout_s: float) -> Path:
    first_graph = "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json"
    first = _ffmpeg_args(
        "-i", str(Path(source).resolve()),
        "-af", first_graph,
        "-f", "null", "-",
    )
    stderr = await _run_ffmpeg(first, cancel_event=cancel_event, timeout_s=timeout_s)
    measured = _parse_loudnorm(stderr)
    if measured is None:
        return source
    second_graph = (
        "loudnorm=I=-16:TP=-1.5:LRA=11:linear=true"
        f":measured_I={_number(measured['input_i'])}"
        f":measured_TP={_number(measured['input_tp'])}"
        f":measured_LRA={_number(measured['input_lra'])}"
        f":measured_thresh={_number(measured['input_thresh'])}"
        f":offset={_number(measured['target_offset'])},aresample=48000"
    )
    second = _ffmpeg_args(
        "-v", "error",
        "-i", str(Path(source).resolve()),
        "-af", second_graph,
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
        str(Path(target).resolve()),
    )
    await _run_ffmpeg(second, cancel_event=cancel_event, timeout_s=timeout_s)
    return target if Path(target).is_file() and Path(target).stat().st_size > 0 else source


async def _burn_subtitles(video_input: Path, cues: list[dict], *, style: str,
                          font_path: Path, width: int, height: int, fps: float,
                          total_dur: float, work: Path, cancel_event,
                          timeout_s: float) -> Path:
    rendered: list[tuple[Path, dict]] = []
    for index, cue in enumerate(cues):
        png_path = work / f"subtitle_{index:04d}.png"
        await asyncio.to_thread(
            render_subtitle_strip_png, cue["text"],
            width=width, height=height, style=style,
            font_path=font_path, out_path=png_path)
        rendered.append((png_path, cue))
    if not rendered:
        return video_input
    batch_size = 15 if len(rendered) > 25 else len(rendered)
    current = Path(video_input)
    for batch_index, start in enumerate(range(0, len(rendered), batch_size)):
        batch = rendered[start:start + batch_size]
        target = work / f"video_burn_{batch_index}.mp4"
        args = _ffmpeg_args("-v", "error", "-i", str(current.resolve()))
        for png_path, _cue in batch:
            args += ["-i", str(png_path.resolve())]
        parts: list[str] = []
        video_label = "0:v:0"
        for offset, (_png_path, cue) in enumerate(batch, 1):
            output_label = f"v{offset}"
            start_s = float(cue["start_s"])
            end_s = float(cue["end_s"])
            parts.append(
                f"[{video_label}][{offset}:v:0]"
                f"overlay=x=0:y=H-h:enable='between(t,{_number(start_s)},{_number(end_s)})'"
                f"[{output_label}]")
            video_label = output_label
        parts.append(f"[{video_label}]format=yuv420p[vout]")
        args += [
            "-filter_complex", ";".join(parts),
            "-map", "[vout]", "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-pix_fmt", "yuv420p", "-r", _number(fps),
            "-t", _number(total_dur),
            str(target.resolve()),
        ]
        await _run_ffmpeg(args, cancel_event=cancel_event, timeout_s=timeout_s)
        current = target
    return current


async def _finalize_video(video_input: Path, audio_input: Path, *, srt_path: Path | None,
                          attach_subtitles: bool, target: Path, total_dur: float,
                          cancel_event, timeout_s: float) -> None:
    args = _ffmpeg_args(
        "-v", "error",
        "-i", str(Path(video_input).resolve()),
        "-i", str(Path(audio_input).resolve()),
    )
    if attach_subtitles and srt_path is not None:
        args += ["-i", str(Path(srt_path).resolve())]
    args += ["-map", "0:v:0", "-map", "1:a:0"]
    if attach_subtitles and srt_path is not None:
        args += ["-map", "2:s:0"]
    args += [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
    ]
    if attach_subtitles and srt_path is not None:
        args += ["-c:s", "mov_text", "-metadata:s:s:0", "language=zho"]
    args += [
        "-movflags", "+faststart",
        "-t", _number(total_dur),
        str(Path(target).resolve()),
    ]
    await _run_ffmpeg(args, cancel_event=cancel_event, timeout_s=timeout_s)


async def render_episode(*, clips, aspect: str = "16:9", resolution: str = "720P",
                         fps: float = 24, transition: str = "cut",
                         transition_s: float = 0.3,
                         include_shot_audio: bool = True,
                         shot_audio_volume: float = 1.0,
                         include_dubbing: bool = True,
                         dubbing_volume: float = 1.0,
                         bgm_path: Path | None = None,
                         bgm_volume: float = 0.18,
                         bgm_loop: bool = True,
                         subtitle_style: str = "default",
                         subtitle_cues=None,
                         work_dir: Path,
                         cancel_event: asyncio.Event | None = None,
                         timeout_s: float = 300.0) -> RenderResult:
    clip_list = list(clips or [])
    if not clip_list:
        raise RenderError("invalid_clips", "至少需要一个镜头片段")
    if aspect not in RESOLUTIONS:
        raise RenderError("invalid_aspect", "画幅仅支持 16:9 或 9:16")
    if resolution not in RESOLUTIONS[aspect]:
        raise RenderError("invalid_resolution", "清晰度仅支持 720P 或 1080P")
    if transition not in TRANSITIONS:
        raise RenderError("invalid_transition", "转场仅支持 cut 或 crossfade")
    if subtitle_style not in SUBTITLE_STYLES:
        raise RenderError("invalid_subtitle_style", "字幕样式无效")
    fps_value = _finite_number(fps)
    if fps_value is None or fps_value <= 0:
        raise RenderError("invalid_fps", "帧率必须为正数")
    transition_seconds = _finite_number(transition_s)
    if transition_seconds is None or transition_seconds < 0:
        raise RenderError("invalid_transition", "转场时长无效")
    bgm_gain = _finite_number(bgm_volume)
    if bgm_gain is None or bgm_gain < 0 or bgm_gain > 1.0:
        raise RenderError("invalid_volume", "配乐音量必须在 0 到 1 之间")
    shot_gain = _finite_number(shot_audio_volume)
    if shot_gain is None or shot_gain < 0 or shot_gain > 2.0:
        raise RenderError("invalid_volume", "视频原声音量无效")
    dub_gain = _finite_number(dubbing_volume)
    if dub_gain is None or dub_gain < 0 or dub_gain > 2.0:
        raise RenderError("invalid_volume", "配音音量无效")
    if shutil.which("ffmpeg") is None:
        raise RenderError("ffmpeg_unavailable", "未安装 ffmpeg，无法本地合成")

    width, height = RESOLUTIONS[aspect][resolution]
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    work = work.resolve()
    if cancel_event is not None and cancel_event.is_set():
        raise RenderCancelledError()
    warnings: list[str] = []
    effective_clips: list[RenderClip] = []
    probes: list[dict] = []
    for index, clip in enumerate(clip_list):
        shot_no = _clip_value(clip, "shot_no", index + 1)
        if not isinstance(shot_no, int) or isinstance(shot_no, bool):
            shot_no = index + 1
        raw_path = _clip_value(clip, "video_path", None)
        if raw_path is None:
            raise RenderError("source_unavailable", f"第 {shot_no} 镜缺少视频文件")
        source_path = Path(raw_path)
        if not source_path.is_file():
            raise RenderError("source_unavailable", f"第 {shot_no} 镜视频文件不存在")
        try:
            metadata = storage.probe_video(source_path)
        except storage.DownloadError as exc:
            if exc.code == "ffprobe_unavailable":
                raise RenderError("ffmpeg_unavailable", "未安装 ffmpeg/ffprobe，无法本地合成") from None
            raise RenderError("source_invalid", f"第 {shot_no} 镜视频无法通过媒体校验") from None
        actual_dur = _finite_number(metadata.get("duration_s"))
        if actual_dur is None or actual_dur <= 0:
            raise RenderError("source_invalid", f"第 {shot_no} 镜视频时长无效")
        edit_value = _finite_number(_clip_value(clip, "edit_duration_s", None))
        if edit_value is None or edit_value <= 0:
            raise RenderError("invalid_clip", f"第 {shot_no} 镜剪辑时长无效")
        cut_dur = min(edit_value, actual_dur)
        if actual_dur + 0.1 < edit_value:
            warnings.append(
                f"第 {shot_no} 镜实际时长 {actual_dur:.2f}s 短于剪辑时长 {edit_value:.2f}s，已按实际时长裁切")
        clips_raw = _clip_value(clip, "dialogue_lines", None)
        if not isinstance(clips_raw, list):
            clips_raw = []
        effective_clips.append(RenderClip(
            shot_no=shot_no,
            video_path=source_path,
            edit_duration_s=cut_dur,
            dub_paths=list(_clip_value(clip, "dub_paths", None) or []),
            dialogue_lines=clips_raw,
        ))
        probes.append({**metadata, "actual_duration_s": actual_dur})

    timeline = compute_timeline(
        effective_clips, transition=transition, transition_s=transition_seconds)
    total_dur = max(float(entry["end_s"]) for entry in timeline)
    if not math.isfinite(total_dur) or total_dur <= 0:
        raise RenderError("invalid_clip", "时间轴总时长无效")
    eff_fade = float(timeline[0]["fade_out_s"]) if len(timeline) > 1 else 0.0
    if transition != "crossfade":
        eff_fade = 0.0

    bgm_file: Path | None = None
    if bgm_path is not None:
        candidate = Path(bgm_path)
        if not candidate.is_file():
            raise RenderError("bgm_unavailable", "配乐文件不存在")
        bgm_file = candidate.resolve()

    subtitle_cues_list: list[dict] = []
    if subtitle_style != "none":
        shots_for_cues = [
            {"shot_no": clip.shot_no, "dialogue_lines": clip.dialogue_lines}
            for clip in effective_clips
        ]
        subtitle_cues_list = build_subtitle_cues(
            shots_for_cues, timeline, overrides=subtitle_cues)
    if subtitle_style != "none" and subtitle_cues_list:
        srt_text = format_srt(subtitle_cues_list)
        vtt_text = format_vtt(subtitle_cues_list)
    else:
        srt_text = ""
        vtt_text = ""
    effective_style = subtitle_style

    normalized_paths: list[Path] = []
    for index, (clip, probe) in enumerate(zip(effective_clips, probes)):
        target = work / f"clip_{index:02d}.mp4"
        use_audio = bool(include_shot_audio) and bool(probe.get("has_audio"))
        await _normalize_clip(
            clip.video_path, target, width=width, height=height,
            fps=fps_value, cut_dur=float(clip.edit_duration_s),
            use_audio=use_audio, audio_volume=shot_gain,
            cancel_event=cancel_event, timeout_s=float(timeout_s))
        normalized_paths.append(target)
    if cancel_event is not None and cancel_event.is_set():
        raise RenderCancelledError()

    base_path = work / "base.mp4"
    await _concat_base(
        normalized_paths, timeline, eff_fade=eff_fade, target=base_path,
        total_dur=total_dur, fps=fps_value,
        cancel_event=cancel_event, timeout_s=float(timeout_s))

    valid_dubs: list[dict] = []
    if include_dubbing:
        for clip, entry in zip(effective_clips, timeline):
            for dub_path in clip.dub_paths or []:
                if dub_path is None:
                    continue
                candidate = Path(dub_path)
                try:
                    if not candidate.is_file():
                        continue
                    dub_meta = storage.probe_audio(candidate)
                except (storage.DownloadError, OSError, ValueError, TypeError):
                    continue
                dur = _finite_number(dub_meta.get("duration_s"))
                if dur is None:
                    continue
                if dur > float(entry["duration_s"]) + 0.25:
                    warnings.append(
                        f"第 {clip.shot_no} 镜配音时长 {dur:.2f}s 超过镜头时长，已完整保留混入")
                valid_dubs.append({
                    "path": candidate.resolve(),
                    "start_s": float(entry["start_s"]),
                    "duration_s": dur,
                })
    has_nonsilent = (
        (bool(include_shot_audio) and any(bool(probe.get("has_audio")) for probe in probes))
        or bool(valid_dubs)
        or bgm_file is not None
    )
    mixed_path = work / "audio_mixed.wav"
    await _mix_audio(
        base_path, dubs=valid_dubs, bgm_file=bgm_file, bgm_loop=bool(bgm_loop),
        bgm_volume=bgm_gain, total_dur=total_dur, dubbing_volume=dub_gain,
        target=mixed_path, cancel_event=cancel_event, timeout_s=float(timeout_s))
    audio_final_path = mixed_path
    if has_nonsilent:
        audio_final_path = await _loudnorm_audio(
            mixed_path, work / "audio_final.wav",
            cancel_event=cancel_event, timeout_s=float(timeout_s))
    if cancel_event is not None and cancel_event.is_set():
        raise RenderCancelledError()

    srt_path: Path | None = None
    if srt_text:
        srt_path = work / "sub.srt"
        srt_path.write_text(srt_text, encoding="utf-8")
        (work / "sub.vtt").write_text(vtt_text, encoding="utf-8")

    video_input = base_path
    if subtitle_style in ("default", "cinematic"):
        font_path = _find_cjk_font()
        if font_path is None:
            effective_style = "soft"
            warnings.append(FONT_MISSING_WARNING)
        elif subtitle_cues_list:
            effective_style = subtitle_style
            video_input = await _burn_subtitles(
                base_path, subtitle_cues_list, style=effective_style,
                font_path=font_path, width=width, height=height, fps=fps_value,
                total_dur=total_dur, work=work,
                cancel_event=cancel_event, timeout_s=float(timeout_s))
        else:
            effective_style = subtitle_style
    elif subtitle_style == "soft":
        effective_style = "soft"
    if subtitle_style == "none":
        effective_style = "none"

    final_path = work / "final.mp4"
    await _finalize_video(
        video_input, audio_final_path, srt_path=srt_path,
        attach_subtitles=bool(srt_text) and subtitle_style != "none",
        target=final_path, total_dur=total_dur,
        cancel_event=cancel_event, timeout_s=float(timeout_s))
    try:
        final_meta = storage.probe_video(final_path)
    except storage.DownloadError as exc:
        if exc.code == "ffprobe_unavailable":
            raise RenderError("ffmpeg_unavailable", "未安装 ffmpeg/ffprobe，无法本地合成") from None
        raise RenderError("render_failed", "成片文件无法通过媒体校验") from None
    final_fps = _finite_number(final_meta.get("fps"))
    return RenderResult(
        video_path=final_path,
        duration_s=float(final_meta["duration_s"]),
        width=int(final_meta["width"]),
        height=int(final_meta["height"]),
        fps=float(final_fps if final_fps is not None else fps_value),
        has_audio=bool(final_meta.get("has_audio")),
        srt_text=srt_text,
        vtt_text=vtt_text,
        effective_subtitle_style=effective_style,
        warnings=warnings,
    )
