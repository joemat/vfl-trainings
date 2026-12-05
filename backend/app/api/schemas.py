import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr


class RegisterIn(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str


class SessionOut(BaseModel):
    user: UserOut
    csrf_token: str


class GarminConnectIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: SecretStr = Field(min_length=1, max_length=256)


class MfaIn(BaseModel):
    code: str = Field(min_length=4, max_length=12, pattern=r"^[A-Za-z0-9]+$")


class DeleteAccountIn(BaseModel):
    password: SecretStr = Field(min_length=1, max_length=128)


class ConnectionOut(BaseModel):
    status: Literal["disconnected", "connected", "mfa_pending", "error"]
    connected_at: datetime | None = None
    last_synced_at: datetime | None = None
    error_code: str | None = None
    message: str | None = None


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    status: str
    error_code: str | None
    message: str | None
    activities_found: int
    activities_imported: int
    activities_skipped: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    source: str
    external_id: str
    activity_type: str
    start_time: datetime
    duration_s: float
    distance_m: float
    import_status: str


class ActivityRef(BaseModel):
    id: uuid.UUID
    source: str
    activity_type: str
    start_time: datetime
    duration_s: float
    distance_m: float


class EffortOut(BaseModel):
    distance_m: int
    label: str
    duration_s: float
    pace_s_per_km: float
    start_offset_m: float
    activity: ActivityRef


class EffortSlot(BaseModel):
    distance_m: int
    label: str
    effort: EffortOut | None


class PeriodOut(BaseModel):
    key: str
    label: str
    start: datetime
    end: datetime


class BestEffortsOut(BaseModel):
    period: PeriodOut
    time_definition: str
    results: list[EffortSlot]


class ActivityDetailOut(ActivityOut):
    efforts: list[dict[str, float | int]]


class ActivityListOut(BaseModel):
    total: int
    items: list[ActivityOut]
