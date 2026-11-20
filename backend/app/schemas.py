"""API 요청·응답 형식 (F3017). 레이드 판정 요청과 응답만 정의한다."""

from pydantic import BaseModel, ConfigDict, Field


class EpisodeIn(BaseModel):
    season: int | None = None
    number: int | None = None
    name: str | None = None
    runtime: int | None = None  # 분. 없거나 0 이하이면 판정에서 제외되고 excluded 에 남는다


class JudgeRequest(BaseModel):
    episodes: list[EpisodeIn] = Field(default_factory=list, max_length=500)
    area: str = Field(min_length=1, max_length=100)
    lat: float | None = Field(default=None, ge=-90, le=90, description="도시를 이미 골랐다면 좌표를 보내 지오코딩(Photon) 호출을 건너뛴다")
    lon: float | None = Field(default=None, ge=-180, le=180)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$", description="시작 시각의 현지 날짜")
    start: str | None = Field(
        default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$",
        description="현지 시작 시각 HH:MM. 없으면 date 낮 12시 이후 첫 일출까지 늦어도 몇 시에 시작해야 하는지만 역산한다")


class RaidIn(JudgeRequest):
    """Raid 저장·수정 요청. 판정에 쓰는 값에 제목과 작품 id 가 더해지고, 시작 시각은 필수다."""
    model_config = ConfigDict(str_strip_whitespace=True)  # 공백뿐인 제목은 빈 제목으로 거른다

    title: str = Field(min_length=1, max_length=200)
    show_id: int | None = None
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class Place(BaseModel):
    resolved_name: str | None
    tz: str
    lat: float
    lon: float


class JudgeResponse(BaseModel):
    verdict: str | None = Field(description="SUCCESS | CAUTION | FAILED, start 가 없으면 null")
    place: Place
    start_provided: bool
    total_runtime_min: int
    episode_count: int
    excluded: list[dict]
    timeline: list[dict]
    caution_min: int
    start_at: str | None
    finish_at: str | None
    sunrise_at: str
    latest_start_at: str
    safe_start_at: str
    time_to_sunrise_min: int | None
    buffer_min: int | None
    warnings: list[str]
    sources: list[str]


class RaidOut(BaseModel):
    id: int
    title: str
    show_id: int | None
    area: str
    lat: float | None
    lon: float | None
    tz: str
    date: str
    start: str
    episodes: list[dict]
    analysis: JudgeResponse = Field(description="저장(또는 마지막 수정) 시점의 판정 스냅샷")
    created_at: str
    updated_at: str
    overlaps: list[dict] = Field(default_factory=list, description="저장·수정 직후, 시간이 겹치는 다른 Raid (저장은 막지 않는다)")
    overlap_ids: list[int] = Field(default_factory=list, description="목록 조회 시, 겹치는 다른 Raid 의 id")
