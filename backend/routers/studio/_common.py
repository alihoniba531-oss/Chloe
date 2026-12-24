"""短片工作室路由共用的请求模型、公开字段过滤与错误包装。"""
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator

from studio.gate import PRIVATE_HEADERS


def _public_asset(asset: dict) -> dict:
    return {key: value for key, value in asset.items() if key != "rel_path"}


def _public_job(job: dict) -> dict:
    # 成片只通过素材 ID 访问；供应商签名地址和并发令牌不离开后端。
    return {key: value for key, value in job.items() if key not in {"result_url", "run_token"}}


class ProjectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    aspect: Literal["16:9", "9:16"] = "16:9"

    @field_validator("title")
    @classmethod
    def nonempty_title(cls, value):
        if not value.strip():
            raise ValueError("项目名称不能为空")
        return value.strip()


class NovelProjectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    book_id: str = Field(min_length=1, max_length=100)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    aspect: Literal["16:9", "9:16"] = "16:9"


class ExchangeProjectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exchange_id: str = Field(min_length=1, max_length=100)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    aspect: Literal["16:9", "9:16"] = "16:9"


class SourceSyncBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_no: StrictInt


class TextProjectBody(ProjectBody):
    kind: Literal["upload", "paste"]
    text: str | None = Field(default=None, max_length=2_000_000)


class QuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_frame_asset_id: str = Field(min_length=1, max_length=100)
    prompt: str = Field(min_length=1, max_length=2000)
    provider: Literal["wan", "seedance"] = "wan"
    model: str | None = None
    resolution: str = "480P"
    duration: StrictInt = 5
    audio: StrictBool = True

    @field_validator("prompt")
    @classmethod
    def nonempty_prompt(cls, value):
        if not value.strip():
            raise ValueError("提示词不能为空")
        return value


class LinkTaskBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str = Field(min_length=1, max_length=512)

    @field_validator("task_id")
    @classmethod
    def nonempty_task_id(cls, value):
        if not value.strip():
            raise ValueError("任务编号不能为空")
        return value.strip()


class ReleaseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    not_charged: StrictBool
    note: str | None = Field(default=None, max_length=2000)


class BrainProjectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    brain_provider: Literal["claude", "qwen", "deepseek"] | None = None
    episode_seconds_min: StrictInt | None = Field(default=None, ge=60, le=900)
    episode_seconds_max: StrictInt | None = Field(default=None, ge=60, le=900)


class BreakdownQuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_episodes: StrictInt | None = Field(default=None, ge=1, le=300)
    episode_seconds_min: StrictInt | None = Field(default=None, ge=60, le=900)
    episode_seconds_max: StrictInt | None = Field(default=None, ge=60, le=900)


class BreakdownStartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote_id: str = Field(min_length=1, max_length=100)


class BreakdownRetryQuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["claude", "qwen", "deepseek"]


class SynopsisBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    synopsis: dict


class BibleFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    aliases: list[str] | None = Field(default=None, max_length=100)
    role: str | None = Field(default=None, max_length=2000)
    description: str | None = Field(default=None, max_length=10000)
    appearance: str | None = Field(default=None, max_length=10000)
    needs_author: StrictBool | None = None

    @field_validator("name")
    @classmethod
    def nonempty_name(cls, value):
        if value is not None and not value.strip():
            raise ValueError("名字不能为空")
        return value.strip() if value is not None else value

    @field_validator("aliases")
    @classmethod
    def valid_aliases(cls, value):
        if value is not None and any(not item.strip() or len(item) > 200 for item in value):
            raise ValueError("别名须为 1–200 字")
        return [item.strip() for item in value] if value is not None else value


class BibleCreateBody(BibleFields):
    project_id: str = Field(min_length=1, max_length=100)
    kind: Literal["character", "location", "prop"]
    name: str = Field(min_length=1, max_length=200)


class BibleMergeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keep_id: str = Field(min_length=1, max_length=100)
    merge_ids: list[str] = Field(min_length=1, max_length=100)


class EpisodeFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=500)
    change: str | None = Field(default=None, max_length=10000)
    hook: str | None = Field(default=None, max_length=10000)
    notes: str | None = Field(default=None, max_length=10000)
    target_min: StrictInt | None = Field(default=None, ge=60, le=900)
    target_max: StrictInt | None = Field(default=None, ge=60, le=900)


class EpisodeOperationBody(EpisodeFields):
    expected_revision: StrictInt = Field(ge=0)
    op: Literal["edit", "merge", "split", "move_boundary", "delete", "insert"]
    no: StrictInt | None = Field(default=None, ge=1)
    at_unit: StrictInt | None = Field(default=None, ge=1)
    delta: StrictInt | None = Field(default=None, ge=-1, le=1)
    unit_from: StrictInt | None = Field(default=None, ge=1)
    unit_to: StrictInt | None = Field(default=None, ge=1)
    fields: EpisodeFields | None = None

    @field_validator("delta")
    @classmethod
    def valid_delta(cls, value):
        if value is not None and value not in (-1, 1):
            raise ValueError("边界只能移动 -1 或 +1 场")
        return value


class PlanApproveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: StrictInt = Field(ge=0)


class BrainTrialBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=20000)
    tasks: list[Literal["read_through", "style_proposals", "bible_extract"]] = Field(min_length=1, max_length=3)
    providers: Literal["current", "all"] = "current"


class SceneTagsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene_type: Literal[
        "dialogue", "confrontation", "fight", "chase", "reveal", "monologue", "flashback",
        "ensemble", "montage", "establishing", "twist", "intimacy", "phone-call",
        "process-closeup", "explainer", "scare", "investigation",
    ]
    position: Literal["opening", "body", "ending"] = "body"
    pace: Literal["fast", "mid", "slow"] = "mid"
    emotion: str = Field(default="", max_length=20)
    cast_count: StrictInt = Field(default=1, ge=1, le=6)
    realism: Literal["photoreal", "anime", "3d"] = "photoreal"
    setting: Literal["interior", "exterior", "mixed"] = "interior"
    sensitive: list[Literal["face_closeup", "structure", "material", "giant_offscreen", "ip_risk"]] = Field(
        default_factory=list, max_length=5)

    @field_validator("sensitive")
    @classmethod
    def unique_sensitive(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("敏感标记不能重复")
        return value


class KbTrialQuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene_text: str = Field(min_length=1, max_length=3000)
    tags: SceneTagsBody
    target_seconds: StrictInt = Field(ge=10, le=120)
    video_model: Literal["wan", "seedance"]
    modes: list[Literal["with_kb", "without_kb"]] = Field(
        default_factory=lambda: ["with_kb", "without_kb"], min_length=1, max_length=2)

    @field_validator("scene_text")
    @classmethod
    def nonempty_scene_text(cls, value):
        if not value.strip():
            raise ValueError("试拆原文不能为空")
        return value

    @field_validator("modes")
    @classmethod
    def unique_modes(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("模式不能重复")
        return value


class ReviewProviderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_provider: Literal["claude", "qwen", "deepseek", "off"]


class ExemplarPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["good", "bad"] | None = None
    reason: str | None = Field(default=None, max_length=2000)
    archived: StrictBool | None = None


class CastingSetupBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resolution: Literal["480P", "720P", "1080P"] = "480P"
    video_model: Literal["wan", "seedance"] = "wan"
    language: Literal["zh", "en"] = "zh"


class CastingStartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote_id: str = Field(min_length=1, max_length=100)


class StyleFieldsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(default="", max_length=200)
    visual_style: str = Field(default="", max_length=2000)
    palette: str = Field(default="", max_length=2000)
    camera: str = Field(default="", max_length=2000)
    lighting: str = Field(default="", max_length=2000)
    rationale: str = Field(default="", max_length=2000)


class CastingStyleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    realism: Literal["photoreal", "anime", "3d"]
    proposal_index: StrictInt | None = Field(default=None, ge=0)
    custom: StyleFieldsBody | None = None


class CastingItemPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    locked_features: str | None = Field(default=None, max_length=600)
    extra_prompt: str | None = Field(default=None, max_length=500)
    look: dict[str, str] | None = None
    reference_asset_ids: list[str] | None = Field(default=None, max_length=4)


class CastingApproveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: str = Field(min_length=1, max_length=100)


class VoiceApproveBody(CastingApproveBody):
    baseline: str | None = Field(default=None, max_length=200)


class SheetEntryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str = Field(min_length=1, max_length=100)
    versions: StrictInt = Field(ge=1, le=4)
    extra_prompt: str | None = Field(default=None, max_length=500)
    reference_asset_ids: list[str] | None = Field(default=None, max_length=4)
    derive_from_approved: StrictBool = False


class SheetsQuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[SheetEntryBody] = Field(min_length=1, max_length=30)


class LooksQuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_ids: list[str] = Field(min_length=1, max_length=30)


class VoiceVariantBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    engine: Literal["doubao", "cosyvoice", "edge-tts"]
    voice: str = Field(min_length=1, max_length=100)
    rate: float | str
    pitch: float | str
    fx: str | None = Field(default=None, max_length=100)
    role: Literal["dialogue", "narration"] = "dialogue"
    direction: str | None = Field(default=None, max_length=200)

    @field_validator("pitch", mode="before")
    @classmethod
    def boolean_pitch_is_invalid(cls, value):
        # float|str 会把 true 静默转成 1.0，必须在类型转换前拦下。
        if isinstance(value, bool):
            raise ValueError("音高须为整数")
        return value


class AuditionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=120)
    variants: list[VoiceVariantBody] = Field(min_length=1, max_length=3)

    @field_validator("text")
    @classmethod
    def nonempty_text(cls, value):
        if not value.strip():
            raise ValueError("试听台词不能为空")
        return value.strip()


class StoryboardStartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote_id: str = Field(min_length=1, max_length=100)


class StoryboardPlanQuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tags: SceneTagsBody
    target_seconds: StrictInt | None = Field(default=None, ge=10, le=600)
    video_model: Literal["wan", "seedance"] | None = None
    use_kb: StrictBool = True
    use_review: StrictBool = True


class StoryboardShotRegenQuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruction: str = Field(min_length=1, max_length=1000)
    use_kb: StrictBool = True

    @field_validator("instruction")
    @classmethod
    def nonempty_instruction(cls, value):
        if not value.strip():
            raise ValueError("修改意见不能为空")
        return value.strip()


class StoryboardShotPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    beat: str | None = Field(default=None, max_length=2000)
    shot_size: str | None = Field(default=None, max_length=2000)
    angle: str | None = Field(default=None, max_length=2000)
    camera: str | None = Field(default=None, max_length=2000)
    action: str | None = Field(default=None, max_length=2000)
    first_frame_prompt: str | None = Field(default=None, max_length=8000)
    video_prompt: str | None = Field(default=None, max_length=8000)
    sound_intent: str | None = Field(default=None, max_length=2000)
    edit_duration_s: float | None = Field(default=None, gt=0)
    gen_duration_s: StrictInt | None = Field(default=None, ge=2)
    asset_ids: list[str] | None = None
    dialogue_lines: list[dict] | None = None
    sensitive: list[str] | None = None
    basis: list[str] | None = None
    status: Literal["draft", "keyframe_ready", "video_ready", "approved"] | None = None


class StoryboardKeyframeEntryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shot_id: str = Field(min_length=1, max_length=100)
    versions: StrictInt = Field(ge=1, le=4)
    extra_prompt: str | None = Field(default=None, max_length=500)
    reference_asset_ids: list[str] | None = Field(default=None, max_length=4)
    use_prev_keyframe: StrictBool = False


class StoryboardKeyframesQuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[StoryboardKeyframeEntryBody] = Field(min_length=1, max_length=30)


class StoryboardFrameQcQuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shot_ids: list[str] = Field(min_length=1, max_length=30)


class StoryboardVideosQuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shot_ids: list[str] = Field(min_length=1, max_length=30)
    provider: Literal["wan", "seedance"] | None = None
    resolution: Literal["480P", "720P", "1080P"] | None = None
    audio: StrictBool = True


class StoryboardSelectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: str = Field(min_length=1, max_length=100)


async def _guarded(call, *args, **kwargs):
    """定妆接口的错误一律带私密缓存头，避免代理缓存作者数据。"""
    try:
        return await call(*args, **kwargs)
    except HTTPException as exc:
        raise HTTPException(exc.status_code, exc.detail, headers=PRIVATE_HEADERS) from None


class AssemblyDubbingQuoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shot_ids: list[str] | None = Field(default=None, min_length=1, max_length=30)
    overwrite: StrictBool = False

    @field_validator("shot_ids")
    @classmethod
    def valid_shot_ids(cls, value):
        if value is None:
            return value
        if any(not isinstance(item, str) or not item.strip() or len(item) > 100
               for item in value):
            raise ValueError("镜头 ID 须为 1–100 字的非空字符串")
        if len(value) != len(set(value)):
            raise ValueError("镜头不能重复")
        return value


class AssemblyDubbingSelectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: str | None = Field(default=None, min_length=1, max_length=100)
    line_index: StrictInt = Field(default=0, ge=0)

    @field_validator("asset_id")
    @classmethod
    def nonempty_asset_id(cls, value):
        if value is not None and not value.strip():
            raise ValueError("配音素材 ID 不能为空")
        return value


class AssemblyRenderCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bgm_source: Literal["none", "song", "upload"] = "none"
    bgm_ref_id: str | None = Field(default=None, max_length=200)
    bgm_volume: float = Field(default=0.18, ge=0, le=1)
    subtitle_style: Literal["default", "cinematic", "soft", "none"] = "default"
    resolution: Literal["720P", "1080P"] = "720P"
    transition: Literal["cut", "crossfade"] = "cut"
    transition_s: float = Field(default=0.3, ge=0.05, le=2)
    bgm_loop: StrictBool = True
    include_shot_audio: StrictBool = True
    shot_audio_volume: float = Field(default=1.0, ge=0, le=1)
    include_dubbing: StrictBool = True
    dubbing_volume: float = Field(default=1.0, ge=0, le=1)
    subtitle_overrides: list[dict] | None = Field(default=None, max_length=500)
