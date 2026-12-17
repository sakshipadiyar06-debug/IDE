import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

BuildStatus = Literal["queued", "running", "succeeded", "failed", "timed_out", "cancelled"]


class BuildArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    artifact_type: Literal["bin", "hex", "elf", "uf2", "mpy"]
    size_bytes: int
    sha256: str
    created_at: datetime


class BuildJobRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    board_name: str | None
    environment: str
    sdk_name: str | None
    sdk_version: str | None
    status: BuildStatus
    error_summary: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    artifacts: list[BuildArtifactRead]


class BuildLogsRead(BaseModel):
    build_id: uuid.UUID
    logs: str
