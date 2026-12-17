import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config import get_settings


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=get_settings().max_project_name_length)
    description: str | None = Field(default=None, max_length=4000)
    environment: Literal["arduino", "platformio", "esp_idf", "stm32", "micropython", "pico"] = "platformio"
    language: str = Field(default="cpp", min_length=1, max_length=40)
    board_id: uuid.UUID | None = None
    template: Literal["blank", "starter"] = "starter"


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=get_settings().max_project_name_length)
    description: str | None = Field(default=None, max_length=4000)


class ProjectDuplicate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=get_settings().max_project_name_length)


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    environment: str
    language: str
    board_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
