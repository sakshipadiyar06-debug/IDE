import hashlib
import io
import logging
import uuid
import zipfile
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_principal
from app.compiler.adapters.common import AdapterError
from app.config import get_settings
from app.database import get_db
from app.models import BuildArtifact, BuildJob, Project, ProjectFile, ProjectSdkMapping, SdkRegistry
from app.schemas.builds import BuildArtifactRead, BuildJobRead, BuildLogsRead, FlashManifestRead
from app.services.authentication import Principal
from app.services.flash_manifest import build_flash_manifest
from app.services.project_build import create_project_build_plan
from app.storage.object_store import ObjectNotFound, ObjectStorageError, get_object_storage

project_router = APIRouter(prefix="/projects/{project_id}/builds", tags=["builds"])
build_router = APIRouter(tags=["builds"])
logger = logging.getLogger(__name__)


def _owned_project(db: Session, project_id: uuid.UUID, principal: Principal) -> Project:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.owner_id == principal.id))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _serialize_plan(plan) -> dict:
    return {
        "environment": plan.environment,
        "profile_key": plan.profile_key,
        "toolchain_image": plan.toolchain_image,
        "preparation_commands": [list(command) for command in plan.preparation_commands],
        "compile_commands": [list(command) for command in plan.compile_commands],
        "environment_variables": [list(item) for item in plan.environment_variables],
        "approved_dependencies": list(plan.approved_dependencies),
        "artifact_globs": list(plan.artifact_globs),
        "artifact_types": list(plan.artifact_types),
        "deployment_required": plan.deployment_required,
    }


def _build_read(db: Session, job: BuildJob, project: Project) -> BuildJobRead:
    snapshot = job.toolchain_snapshot or {}
    return BuildJobRead(
        id=job.id,
        project_id=project.id,
        project_name=project.name,
        board_name=snapshot.get("board_name"),
        environment=project.environment,
        sdk_name=snapshot.get("sdk_name"),
        sdk_version=snapshot.get("sdk_version"),
        status=job.status,
        error_summary=job.error_summary,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        artifacts=[BuildArtifactRead.model_validate(item) for item in db.scalars(
            select(BuildArtifact).where(BuildArtifact.build_id == job.id).order_by(BuildArtifact.created_at)
        ).all()],
    )


@project_router.post("", response_model=BuildJobRead, status_code=status.HTTP_202_ACCEPTED)
def submit_build(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> BuildJobRead:
    project = _owned_project(db, project_id, principal)
    files = db.scalars(
        select(ProjectFile).where(ProjectFile.project_id == project.id).order_by(ProjectFile.path)
    ).all()
    source_files = [item for item in files if not item.is_directory]
    total_bytes = sum(item.size_bytes for item in source_files)
    limit = get_settings().max_build_source_bytes
    if total_bytes > limit:
        raise HTTPException(status_code=413, detail=f"Project source exceeds the build snapshot limit ({limit} bytes)")
    if not source_files:
        raise HTTPException(status_code=422, detail="Add project source files before building")

    try:
        plan = create_project_build_plan(db, project, {item.path for item in source_files})
    except AdapterError as exc:
        message = str(exc)
        code = status.HTTP_409_CONFLICT if "pinned by immutable SHA-256 digest" in message else status.HTTP_422_UNPROCESSABLE_ENTITY
        raise HTTPException(status_code=code, detail=message) from exc
    if plan.deployment_required and not plan.compile_commands:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This MicroPython profile is configured for board file upload; local flashing is not implemented yet.",
        )

    mapping = db.scalar(select(ProjectSdkMapping).where(
        ProjectSdkMapping.project_id == project.id,
        ProjectSdkMapping.is_default.is_(True),
    ))
    sdk = db.get(SdkRegistry, mapping.sdk_id) if mapping else None
    if sdk is None:
        raise HTTPException(status_code=409, detail="Select an active SDK build profile before building")

    try:
        storage = get_object_storage()
    except ObjectStorageError as exc:
        raise HTTPException(status_code=502, detail="Project file storage is unavailable") from exc
    archive_buffer = io.BytesIO()
    try:
        with zipfile.ZipFile(archive_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for item in source_files:
                if not item.object_key:
                    raise HTTPException(status_code=409, detail=f"Source file '{item.path}' has no stored content")
                content = storage.get(item.object_key)
                if len(content) != item.size_bytes or (item.sha256 and hashlib.sha256(content).hexdigest() != item.sha256):
                    raise HTTPException(status_code=409, detail=f"Stored source file '{item.path}' failed its revision check")
                archive.writestr(item.path, content)
        archive_bytes = archive_buffer.getvalue()
    except ObjectNotFound as exc:
        raise HTTPException(status_code=409, detail="A source file is missing from project storage") from exc
    except ObjectStorageError as exc:
        raise HTTPException(status_code=502, detail="Project file storage is unavailable") from exc

    build_id = uuid.uuid4()
    source_archive_key = f"{project.id}/{build_id}"
    snapshot = {
        **_serialize_plan(plan),
        "source_archive_key": source_archive_key,
        "source_file_count": len(source_files),
        "source_size_bytes": total_bytes,
        "project_name": project.name,
        "board_name": project.board.name if project.board else None,
        "sdk_name": sdk.name,
        "sdk_version": sdk.version,
    }
    job = BuildJob(
        id=build_id,
        project_id=project.id,
        requested_by=principal.id,
        status="queued",
        toolchain_snapshot=snapshot,
    )
    try:
        storage.put(source_archive_key, archive_bytes)
        db.add(job)
        project.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(job)
        return _build_read(db, job, project)
    except ObjectStorageError as exc:
        db.rollback()
        raise HTTPException(status_code=502, detail="Could not store the build source snapshot") from exc
    except Exception:
        db.rollback()
        try:
            storage.delete(source_archive_key)
        except ObjectStorageError:
            logger.warning("Could not clean up a rejected build source snapshot")
        raise


@project_router.get("", response_model=list[BuildJobRead])
def list_project_builds(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> list[BuildJobRead]:
    project = _owned_project(db, project_id, principal)
    jobs = db.scalars(
        select(BuildJob).where(BuildJob.project_id == project.id).order_by(BuildJob.created_at.desc()).limit(50)
    ).all()
    return [_build_read(db, job, project) for job in jobs]


@build_router.get("/builds/{build_id}", response_model=BuildJobRead)
def get_build(
    build_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> BuildJobRead:
    job = db.scalar(
        select(BuildJob).join(Project).where(BuildJob.id == build_id, Project.owner_id == principal.id)
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Build not found")
    project = db.get(Project, job.project_id)
    return _build_read(db, job, project)


@build_router.get("/builds/{build_id}/logs", response_model=BuildLogsRead)
def get_build_logs(
    build_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> BuildLogsRead:
    job = db.scalar(
        select(BuildJob).join(Project).where(BuildJob.id == build_id, Project.owner_id == principal.id)
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Build not found")
    if not job.log_object_key:
        return BuildLogsRead(build_id=job.id, logs="Build logs are not available yet.")
    try:
        raw_logs = get_object_storage().get(job.log_object_key)
    except ObjectNotFound as exc:
        raise HTTPException(status_code=404, detail="Build logs not found") from exc
    except ObjectStorageError as exc:
        raise HTTPException(status_code=502, detail="Build log storage is unavailable") from exc
    max_bytes = 1_000_000
    text_logs = raw_logs[-max_bytes:].decode("utf-8", errors="replace")
    return BuildLogsRead(build_id=job.id, logs=text_logs)


@build_router.get("/artifacts/{artifact_id}/download")
def download_artifact(
    artifact_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> Response:
    artifact = db.scalar(
        select(BuildArtifact)
        .join(BuildJob, BuildArtifact.build_id == BuildJob.id)
        .join(Project, BuildJob.project_id == Project.id)
        .where(BuildArtifact.id == artifact_id, Project.owner_id == principal.id)
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    try:
        content = get_object_storage().get(artifact.object_key)
    except ObjectNotFound as exc:
        raise HTTPException(status_code=404, detail="Artifact file not found") from exc
    except ObjectStorageError as exc:
        raise HTTPException(status_code=502, detail="Artifact storage is unavailable") from exc
    if len(content) != artifact.size_bytes or hashlib.sha256(content).hexdigest() != artifact.sha256:
        raise HTTPException(status_code=502, detail="Artifact integrity check failed")
    filename = quote(artifact.name, safe="")
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@build_router.post("/builds/{build_id}/cancel", response_model=BuildJobRead)
def cancel_build(
    build_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> BuildJobRead:
    job = db.scalar(
        select(BuildJob).join(Project).where(BuildJob.id == build_id, Project.owner_id == principal.id)
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Build not found")
    if job.status != "queued":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only queued builds can be cancelled directly (current status: {job.status})",
        )
    source_key = (job.toolchain_snapshot or {}).get("source_archive_key")
    job.status = "cancelled"
    job.error_summary = "Cancelled by user before compilation started"
    job.finished_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    if isinstance(source_key, str):
        try:
            get_object_storage().delete(source_key)
        except ObjectStorageError:
            logger.warning("Could not delete cancelled build source snapshot for build_id=%s", build_id)
    project = db.get(Project, job.project_id)
    return _build_read(db, job, project)


@build_router.get("/builds/{build_id}/flash-manifest", response_model=FlashManifestRead)
def get_flash_manifest(
    build_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> FlashManifestRead:
    job = db.scalar(
        select(BuildJob).join(Project).where(BuildJob.id == build_id, Project.owner_id == principal.id)
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Build not found")
    if job.status != "succeeded":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Flash manifest requires a succeeded build (current status: {job.status})",
        )
    project = db.get(Project, job.project_id)
    artifacts = list(db.scalars(
        select(BuildArtifact).where(BuildArtifact.build_id == job.id).order_by(BuildArtifact.created_at)
    ).all())
    manifest = build_flash_manifest(job, project, artifacts)
    return FlashManifestRead.model_validate(manifest)
