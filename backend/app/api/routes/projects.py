import hashlib
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_principal
from app.config import get_settings
from app.database import get_db
from app.models import Board, Project, ProjectDependency, ProjectFile, ProjectSdkMapping, ProjectVersion, SdkBoardCompatibility, SdkRegistry, User
from app.schemas.projects import ProjectCreate, ProjectDuplicate, ProjectRead, ProjectUpdate
from app.services.authentication import Principal
from app.services.project_templates import seed_project_template
from app.storage.object_store import ObjectStorageError, get_object_storage

router = APIRouter(prefix="/projects", tags=["projects"])
logger = logging.getLogger(__name__)


def _ensure_user(db: Session, principal: Principal) -> User:
    user = db.get(User, principal.id)
    if user is None:
        user = User(id=principal.id, email=principal.email)
        db.add(user)
        db.flush()
    elif principal.email and user.email != principal.email:
        user.email = principal.email
    return user


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> Project:
    _ensure_user(db, principal)
    if payload.board_id is not None:
        board = db.get(Board, payload.board_id)
        if board is None or not board.is_active:
            db.rollback()
            raise HTTPException(status_code=422, detail="Unsupported board")
        if payload.environment not in board.metadata_json.get("supported_environments", []):
            db.rollback()
            raise HTTPException(status_code=422, detail="This board does not support the project's environment")
        compatible_sdk_ids = db.scalars(
            select(SdkBoardCompatibility.sdk_id).where(SdkBoardCompatibility.board_id == board.id)
        ).all()
        compatible_sdks = db.scalars(
            select(SdkRegistry).where(SdkRegistry.id.in_(compatible_sdk_ids), SdkRegistry.is_active.is_(True))
        ).all() if compatible_sdk_ids else []
        if not any(sdk.build_profiles.get("environment") == payload.environment for sdk in compatible_sdks):
            db.rollback()
            raise HTTPException(status_code=422, detail="No active SDK profile supports this board and environment")
    project = Project(
        owner_id=principal.id,
        name=payload.name.strip(),
        description=payload.description,
        environment=payload.environment,
        language=payload.language,
        board_id=payload.board_id,
    )
    if not project.name:
        db.rollback()
        raise HTTPException(status_code=422, detail="Project name cannot be blank")
    db.add(project)
    try:
        db.flush()
        if payload.template == "starter":
            storage = get_object_storage()
            seed_project_template(db, project, payload.template, storage)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ObjectStorageError as exc:
        db.rollback()
        raise HTTPException(status_code=502, detail="Project file storage is unavailable") from exc
    except Exception:
        db.rollback()
        raise
    db.refresh(project)
    return project


@router.get("", response_model=list[ProjectRead])
def list_projects(
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> list[Project]:
    return list(
        db.scalars(
            select(Project)
            .where(Project.owner_id == principal.id)
            .order_by(Project.updated_at.desc())
        ).all()
    )


def _owned_project(db: Session, project_id: uuid.UUID, principal: Principal) -> Project:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.owner_id == principal.id))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.put("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> Project:
    project = _owned_project(db, project_id, principal)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Provide a project name or description to update")
    if "name" in changes:
        name = (changes["name"] or "").strip()
        if not name:
            raise HTTPException(status_code=422, detail="Project name cannot be blank")
        project.name = name
    if "description" in changes:
        project.description = changes["description"]
    project.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(project)
    return project


@router.post("/{project_id}/duplicate", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def duplicate_project(
    project_id: uuid.UUID,
    payload: ProjectDuplicate | None = None,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> Project:
    source = _owned_project(db, project_id, principal)
    files = db.scalars(select(ProjectFile).where(ProjectFile.project_id == source.id).order_by(ProjectFile.path)).all()
    if len(files) > get_settings().max_project_files:
        raise HTTPException(status_code=409, detail="Project exceeds the configured file limit and cannot be duplicated")
    new_name = (payload.name if payload else None) or f"Copy of {source.name}"
    new_name = new_name.strip()
    if not new_name:
        raise HTTPException(status_code=422, detail="Project name cannot be blank")
    new_name = new_name[:get_settings().max_project_name_length]
    new_project = Project(
        owner_id=principal.id,
        name=new_name,
        description=source.description,
        environment=source.environment,
        language=source.language,
        board_id=source.board_id,
    )
    try:
        storage = get_object_storage()
    except ObjectStorageError as exc:
        raise HTTPException(status_code=502, detail="Project file storage is unavailable") from exc
    created_object_keys: list[str] = []
    try:
        db.add(new_project)
        db.flush()
        parent_by_path: dict[str, uuid.UUID] = {}
        for item in files:
            parent_path = item.path.rsplit("/", 1)[0] if "/" in item.path else ""
            parent_id = parent_by_path.get(parent_path) if parent_path else None
            new_file_id = uuid.uuid4()
            object_key = None
            content_size = 0
            if not item.is_directory:
                if not item.object_key:
                    raise HTTPException(status_code=409, detail=f"Source file '{item.path}' has no stored content")
                content = storage.get(item.object_key)
                if len(content) != item.size_bytes or (item.sha256 and hashlib.sha256(content).hexdigest() != item.sha256):
                    raise HTTPException(status_code=409, detail=f"Stored source file '{item.path}' failed its revision check")
                object_key = f"{new_project.id}/{new_file_id}"
                storage.put(object_key, content)
                created_object_keys.append(object_key)
                content_size = len(content)
            copied = ProjectFile(
                id=new_file_id,
                project_id=new_project.id,
                parent_id=parent_id,
                path=item.path,
                name=item.name,
                is_directory=item.is_directory,
                object_key=object_key,
                size_bytes=content_size,
                sha256=item.sha256 if object_key else None,
            )
            db.add(copied)
            if copied.is_directory:
                parent_by_path[copied.path] = copied.id

        mapping = db.scalar(select(ProjectSdkMapping).where(
            ProjectSdkMapping.project_id == source.id,
            ProjectSdkMapping.is_default.is_(True),
        ))
        if mapping:
            db.add(ProjectSdkMapping(
                project_id=new_project.id,
                sdk_id=mapping.sdk_id,
                configuration=dict(mapping.configuration or {}),
                is_default=True,
                selected_at=datetime.now(timezone.utc),
            ))
        for dependency in db.scalars(select(ProjectDependency).where(ProjectDependency.project_id == source.id)).all():
            db.add(ProjectDependency(
                project_id=new_project.id,
                package_name=dependency.package_name,
                version_constraint=dependency.version_constraint,
                source=dependency.source,
                manifest=dict(dependency.manifest or {}),
            ))
        db.commit()
        db.refresh(new_project)
        return new_project
    except HTTPException:
        db.rollback()
        for key in created_object_keys:
            try:
                storage.delete(key)
            except ObjectStorageError:
                logger.warning("Could not clean up a rejected duplicated source object")
        raise
    except ObjectStorageError as exc:
        db.rollback()
        for key in created_object_keys:
            try:
                storage.delete(key)
            except ObjectStorageError:
                logger.warning("Could not clean up a duplicated source object")
        raise HTTPException(status_code=502, detail="Project file storage is unavailable") from exc
    except IntegrityError as exc:
        db.rollback()
        for key in created_object_keys:
            try:
                storage.delete(key)
            except ObjectStorageError:
                logger.warning("Could not clean up a duplicated source object")
        raise HTTPException(status_code=409, detail="The project could not be duplicated") from exc
    except Exception:
        db.rollback()
        for key in created_object_keys:
            try:
                storage.delete(key)
            except ObjectStorageError:
                logger.warning("Could not clean up a duplicated source object")
        raise


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> Response:
    project = _owned_project(db, project_id, principal)
    object_keys: list[str] = [
        item.object_key for item in db.scalars(select(ProjectFile).where(ProjectFile.project_id == project.id)).all()
        if item.object_key
    ]
    object_keys.extend(
        job.log_object_key for job in project.build_jobs if job.log_object_key
    )
    object_keys.extend(
        (job.toolchain_snapshot or {}).get("source_archive_key")
        for job in project.build_jobs
        if (job.toolchain_snapshot or {}).get("source_archive_key")
    )
    object_keys.extend(
        artifact.object_key for job in project.build_jobs for artifact in job.artifacts if artifact.object_key
    )
    object_keys.extend(
        version.manifest_object_key for version in db.scalars(select(ProjectVersion).where(ProjectVersion.project_id == project.id)).all()
        if version.manifest_object_key
    )
    db.delete(project)
    db.commit()
    try:
        storage = get_object_storage()
    except ObjectStorageError:
        logger.warning("Project deleted, but storage was unavailable for object cleanup")
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    for key in object_keys:
        try:
            storage.delete(key)
        except ObjectStorageError:
            logger.warning("Orphaned project object after delete for project_id=%s", project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == principal.id)
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project
