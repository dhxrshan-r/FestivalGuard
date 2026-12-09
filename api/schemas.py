"""Pydantic request and response schemas for the FestivalGuard AI FastAPI backend."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8, max_length=128)


class CameraPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    source_type: str = Field(
        default="Sample Video",
        description="Sample Video | Local Webcam | RTSP / IP Camera URL | Uploaded Video",
    )
    source_ref: Optional[str] = Field(default=None, max_length=2048)
    enabled: bool = True


class CameraUpdatePayload(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    source_type: Optional[str] = None
    source_ref: Optional[str] = Field(default=None, max_length=2048)
    enabled: Optional[bool] = None


class BootstrapAdminRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)


class CreateUserRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    role: str


class StartMonitoringRequest(BaseModel):
    source_type: str = Field(..., description="Sample Video | Local Webcam | RTSP / IP Camera URL")
    sample_name: Optional[str] = None
    webcam_index: int = 0
    rtsp_url: Optional[str] = None


class ZonePayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    x1: float = Field(..., ge=0.0, le=1.0)
    y1: float = Field(..., ge=0.0, le=1.0)
    x2: float = Field(..., ge=0.0, le=1.0)
    y2: float = Field(..., ge=0.0, le=1.0)
    area_sqm: Optional[float] = Field(default=25.0, ge=0.0, le=100000.0)
    is_pathway: bool = False
    enabled: bool = True
    color: str = "#3B82F6"
    # M3 additions (all optional/backward compatible with rectangular zones)
    zone_type: str = Field(
        default="general",
        description="entry_gate | exit_gate | walkway | stage_front | "
        "emergency_route | restricted | general",
    )
    polygon: Optional[List[List[float]]] = Field(
        default=None,
        description="Optional normalized [[x,y],...] polygon (>=3 points). "
        "When present it overrides the rectangle for membership tests.",
    )
    expected_direction_deg: Optional[float] = Field(default=None, ge=0.0, le=360.0)
    max_people: Optional[int] = Field(default=None, ge=0)


class AssignIncidentRequest(BaseModel):
    assigned_to: str = Field(..., min_length=1, max_length=80)


class ResolveIncidentRequest(BaseModel):
    resolution_notes: str = Field(default="", max_length=500)


class IncidentStatusRequest(BaseModel):
    status: str = Field(
        ...,
        description="Acknowledged | Assigned | In Progress | Resolved | Closed | Dismissed",
    )
    assigned_to: Optional[str] = Field(default=None, max_length=80)
    notes: str = Field(default="", max_length=1000)


class DismissIncidentRequest(BaseModel):
    reason: str = Field(default="", max_length=1000)


class SeekRequest(BaseModel):
    seconds: float = Field(..., ge=0.0)


class PlaybackOptionsRequest(BaseModel):
    loop: Optional[bool] = None
    speed: Optional[float] = Field(default=None, ge=0.25, le=4.0)
