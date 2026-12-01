"""Shared Pydantic request/response schemas for the MCP layer and HTTP layer.

Both server/mcp_server.py and server/api.py import from here so an MCP
client and a web client see identical typed shapes. Enums are imported
from the service modules rather than duplicated.
"""

from __future__ import annotations

from datetime import date as date_type, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

from server.services.ranking import Bucket
from server.services.scorer import CrowdLevel, LightPhase, ShotType
from server.services.travel_styles import TravelStyle


class SolarEventSchema(BaseModel):
    time_utc: datetime = Field(description="Instant in UTC.")
    azimuth_deg: float = Field(description="Compass bearing of the sun: 0=N, 90=E, 180=S, 270=W.")


class TimeWindowSchema(BaseModel):
    start_utc: datetime
    end_utc: datetime


class GoldenHourResponse(BaseModel):
    latitude: float
    longitude: float
    date: date_type
    sunrise: SolarEventSchema
    sunset: SolarEventSchema
    solar_noon: SolarEventSchema
    golden_hour_morning: Optional[TimeWindowSchema] = Field(
        default=None, description="Null if the sun never crosses this boundary on this date (polar day/night)."
    )
    golden_hour_evening: Optional[TimeWindowSchema] = None
    blue_hour_morning: Optional[TimeWindowSchema] = None
    blue_hour_evening: Optional[TimeWindowSchema] = None
    day_length_hours: Optional[float] = None
    polar_day: bool
    polar_night: bool


class WeatherSnapshotSchema(BaseModel):
    cloud_cover_pct: float
    wind_speed_mph: float
    visibility_miles: float
    precipitation_probability_pct: float
    temperature_f: float


class ForecastHourSchema(WeatherSnapshotSchema):
    time_utc: datetime


class ConditionsResponse(BaseModel):
    latitude: float
    longitude: float
    current: WeatherSnapshotSchema
    forecast_24h: list[ForecastHourSchema]


class LocationCandidateSchema(BaseModel):
    name: str
    latitude: float
    longitude: float
    distance_miles: float
    terrain_type: str
    accessibility_notes: str
    permit_required: bool
    permit_notes: Optional[str] = None
    crowd_level: CrowdLevel
    image_url: Optional[str] = None
    image_attribution: Optional[str] = None


class LocationsResponse(BaseModel):
    latitude: float
    longitude: float
    radius_miles: float
    intent: str
    candidates: list[LocationCandidateSchema]


class ScoreBreakdownSchema(BaseModel):
    light: float
    weather: float
    crowd: float
    access: float


class ScoreWindowResponse(BaseModel):
    score: int = Field(ge=0, le=100)
    explanation: str
    light_phase: LightPhase
    breakdown: ScoreBreakdownSchema


class RecommendationItem(BaseModel):
    rank: int
    location_name: str
    latitude: float
    longitude: float
    distance_miles: float
    terrain_type: str
    best_window: TimeWindowSchema
    light_phase: LightPhase
    score: int = Field(ge=0, le=100)
    score_breakdown: ScoreBreakdownSchema
    confidence: Literal["high", "medium", "low"]
    reason_tags: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    conditions_summary: str
    advice: str
    permit_required: bool
    permit_notes: Optional[str] = None
    image_url: Optional[str] = None
    image_attribution: Optional[str] = None
    image_source_url: Optional[str] = Field(
        default=None,
        description="Page with the photo's author and licence (Wikimedia Commons), when known.",
    )
    opening_hours: Optional[str] = Field(
        default=None,
        description="Raw OpenStreetMap opening_hours tag, unverified. Null means the map has no hours, not that the place is always open.",
    )


class ScoreWeightsSchema(BaseModel):
    light: float
    weather: float
    crowd: float
    access: float


class HardConstraintsSchema(BaseModel):
    free_only: bool
    open_now: bool
    wheelchair_required: bool
    max_walk_miles: Optional[float] = Field(default=None, description="Straight-line distance from the start point.")


class RejectedPlaceSchema(BaseModel):
    location_name: str
    distance_miles: float
    reasons: list[str] = Field(min_length=1)


class RankingBucketSchema(BaseModel):
    bucket: Bucket
    recommendation: RecommendationItem


class TravelPlanSchema(BaseModel):
    travel_style: TravelStyle
    weights: ScoreWeightsSchema
    constraints: HardConstraintsSchema
    local_time: Optional[datetime] = Field(
        default=None,
        description="Wall-clock time at the origin used for the open-now check. Null when hours were not checked.",
    )
    buckets: list[RankingBucketSchema] = Field(description="Only buckets the place data supports.")
    rejected: list[RejectedPlaceSchema]
    explanation: str = Field(description="States only the scores, weights and counts in this response.")


class RecommendationResponse(BaseModel):
    latitude: float
    longitude: float
    intent: str
    shot_type: ShotType
    generated_at: datetime
    recommendations: list[RecommendationItem]
    demo_mode: bool = False
    source_note: Optional[str] = None
    travel_plan: Optional[TravelPlanSchema] = Field(default=None, description="Set only when travel_style is requested.")
    timezone: Optional[str] = Field(
        default=None,
        description="IANA time zone of the origin, e.g. Asia/Jakarta. Null when the weather provider did not report one.",
    )
