import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProjectFileCreate(BaseModel):
    path: str = Field(min_length=1, max_length=1024)
    is_directory: bool = False
    content: str = Field(default="", max_length=10_485_760)


class ProjectFileRename(BaseModel):
    path: str = Field(min_length=1, max_length=1024)


class ProjectFileUpdate(BaseModel):
    content: str = Field(max_length=10_485_760)


class ProjectFileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    path: str
    name: str
    is_directory: bool
    size_bytes: int
    sha256: str | None
    created_at: datetime
    updated_at: datetime


class ProjectFileContent(ProjectFileRead):
    content: str
