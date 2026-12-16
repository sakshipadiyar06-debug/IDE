import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSON_VALUE = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class User(Timestamped, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True, index=True)
    projects: Mapped[list["Project"]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class Board(Timestamped, Base):
    __tablename__ = "boards"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    vendor: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    mcu: Mapped[str] = mapped_column(String(120), nullable=False)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON_VALUE, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    projects: Mapped[list["Project"]] = relationship(back_populates="board")
    sdk_compatibility: Mapped[list["SdkBoardCompatibility"]] = relationship(back_populates="board", cascade="all, delete-orphan")


class SdkRegistry(Timestamped, Base):
    __tablename__ = "sdk_registry"
    __table_args__ = (UniqueConstraint("name", "version", "framework", name="uq_sdk_version_framework"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    framework: Mapped[str] = mapped_column(String(100), nullable=False)
    toolchain: Mapped[str] = mapped_column(String(120), nullable=False)
    compiler_version: Mapped[str | None] = mapped_column(String(80))
    toolchain_image: Mapped[str | None] = mapped_column(String(255))
    toolchain_location: Mapped[str | None] = mapped_column(String(512))
    required_dependencies: Mapped[list] = mapped_column(JSON_VALUE, default=list, nullable=False)
    build_commands: Mapped[list] = mapped_column(JSON_VALUE, default=list, nullable=False)
    output_artifacts: Mapped[list] = mapped_column(JSON_VALUE, default=list, nullable=False)
    build_profiles: Mapped[dict] = mapped_column(JSON_VALUE, default=dict, nullable=False)
    manifest: Mapped[dict] = mapped_column(JSON_VALUE, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    project_mappings: Mapped[list["ProjectSdkMapping"]] = relationship(back_populates="sdk")
    board_compatibility: Mapped[list["SdkBoardCompatibility"]] = relationship(back_populates="sdk", cascade="all, delete-orphan")


class SdkBoardCompatibility(Base):
    __tablename__ = "sdk_board_compatibility"

    sdk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sdk_registry.id", ondelete="CASCADE"), primary_key=True)
    board_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("boards.id", ondelete="CASCADE"), primary_key=True)
    sdk: Mapped[SdkRegistry] = relationship(back_populates="board_compatibility")
    board: Mapped[Board] = relationship(back_populates="sdk_compatibility")


class Project(Timestamped, Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("environment in ('arduino', 'platformio', 'esp_idf', 'stm32', 'micropython', 'pico')", name="ck_project_environment"),
        Index("ix_projects_owner_updated", "owner_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    environment: Mapped[str] = mapped_column(String(24), default="platformio", nullable=False)
    language: Mapped[str] = mapped_column(String(40), default="cpp", nullable=False)
    board_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("boards.id", ondelete="SET NULL"))
    owner: Mapped[User] = relationship(back_populates="projects")
    board: Mapped[Board | None] = relationship(back_populates="projects")
    files: Mapped[list["ProjectFile"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    sdk_mappings: Mapped[list["ProjectSdkMapping"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    dependencies: Mapped[list["ProjectDependency"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    versions: Mapped[list["ProjectVersion"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    build_jobs: Mapped[list["BuildJob"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class ProjectFile(Timestamped, Base):
    __tablename__ = "project_files"
    __table_args__ = (
        UniqueConstraint("project_id", "path", name="uq_project_file_path"),
        Index("ix_project_files_project_parent", "project_id", "parent_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("project_files.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_directory: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    object_key: Mapped[str | None] = mapped_column(String(1024))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64))
    project: Mapped[Project] = relationship(back_populates="files")
    parent: Mapped["ProjectFile | None"] = relationship(remote_side="ProjectFile.id")


class ProjectSdkMapping(Timestamped, Base):
    __tablename__ = "project_sdk_mapping"
    __table_args__ = (
        UniqueConstraint("project_id", "sdk_id", name="uq_project_sdk"),
        Index(
            "uq_project_default_sdk",
            "project_id",
            unique=True,
            postgresql_where=text("is_default IS TRUE"),
            sqlite_where=text("is_default = 1"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    sdk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sdk_registry.id", ondelete="RESTRICT"), nullable=False)
    configuration: Mapped[dict] = mapped_column(JSON_VALUE, default=dict, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    selected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    project: Mapped[Project] = relationship(back_populates="sdk_mappings")
    sdk: Mapped[SdkRegistry] = relationship(back_populates="project_mappings")


class ProjectDependency(Timestamped, Base):
    __tablename__ = "project_dependencies"
    __table_args__ = (UniqueConstraint("project_id", "package_name", name="uq_project_package"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    package_name: Mapped[str] = mapped_column(String(255), nullable=False)
    version_constraint: Mapped[str] = mapped_column(String(120), nullable=False)
    source: Mapped[str | None] = mapped_column(String(1024))
    manifest: Mapped[dict] = mapped_column(JSON_VALUE, default=dict, nullable=False)
    project: Mapped[Project] = relationship(back_populates="dependencies")


class BuildJob(Base):
    __tablename__ = "build_jobs"
    __table_args__ = (
        CheckConstraint("status in ('queued', 'running', 'succeeded', 'failed', 'timed_out', 'cancelled')", name="ck_build_job_status"),
        Index("ix_build_jobs_project_created", "project_id", "created_at"),
        Index("ix_build_jobs_status_created", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="queued", nullable=False)
    toolchain_snapshot: Mapped[dict] = mapped_column(JSON_VALUE, default=dict, nullable=False)
    queue_task_id: Mapped[str | None] = mapped_column(String(255))
    log_object_key: Mapped[str | None] = mapped_column(String(1024))
    error_summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    project: Mapped[Project] = relationship(back_populates="build_jobs")
    artifacts: Mapped[list["BuildArtifact"]] = relationship(back_populates="build", cascade="all, delete-orphan")


class BuildArtifact(Base):
    __tablename__ = "build_artifacts"
    __table_args__ = (
        CheckConstraint("artifact_type in ('bin', 'hex', 'elf', 'uf2', 'mpy')", name="ck_build_artifact_type"),
        Index("ix_build_artifacts_build_created", "build_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    build_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("build_jobs.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    artifact_type: Mapped[str] = mapped_column(String(16), nullable=False)
    object_key: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    build: Mapped[BuildJob] = relationship(back_populates="artifacts")


class ProjectVersion(Base):
    __tablename__ = "project_versions"
    __table_args__ = (Index("ix_project_versions_project_created", "project_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    label: Mapped[str | None] = mapped_column(String(160))
    manifest_object_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_manifest: Mapped[dict] = mapped_column(JSON_VALUE, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    project: Mapped[Project] = relationship(back_populates="versions")
