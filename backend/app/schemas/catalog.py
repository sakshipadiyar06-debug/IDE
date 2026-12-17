import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Environment = Literal["arduino", "platformio", "esp_idf", "stm32", "micropython", "pico"]


class BoardRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key: str
    vendor: str
    name: str
    mcu: str
    metadata_json: dict[str, Any]


class BuildProfileOption(BaseModel):
    key: str
    board_key: str
    label: str
    settings: dict[str, Any]
    build_ready: bool


class SdkRead(BaseModel):
    id: uuid.UUID
    name: str
    version: str
    framework: str
    toolchain: str
    compiler_version: str | None
    toolchain_location: str | None
    required_dependencies: list[str]
    output_artifacts: list[str]
    build_profiles: list[BuildProfileOption]
    build_ready: bool


class ProjectBuildProfileUpdate(BaseModel):
    board_id: uuid.UUID
    sdk_id: uuid.UUID
    profile_key: str = Field(min_length=1, max_length=128)


class ProjectBuildProfileRead(BaseModel):
    project_id: uuid.UUID
    board: BoardRead | None
    sdk: SdkRead | None
    profile: BuildProfileOption | None
    configuration: dict[str, Any] = Field(default_factory=dict)
