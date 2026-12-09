"""Pydantic request and response schemas for the FestivalGuard AI FastAPI backend."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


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


class AssignIncidentRequest(BaseModel):
    assigned_to: str = Field(..., min_length=1, max_length=80)


class ResolveIncidentRequest(BaseModel):
    resolution_notes: str = Field(default="", max_length=500)


class SeekRequest(BaseModel):
    seconds: float = Field(..., ge=0.0)


class PlaybackOptionsRequest(BaseModel):
    loop: Optional[bool] = None
    speed: Optional[float] = Field(default=None, ge=0.25, le=4.0)
