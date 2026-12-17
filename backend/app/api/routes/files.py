import hashlib
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_principal
from app.config import get_settings
from app.database import get_db
from app.models import Project, ProjectFile
from app.schemas.files import (
    ProjectFileContent,
    ProjectFileCreate,
    ProjectFileRead,
    ProjectFileRename,
    ProjectFileUpdate,
)
from app.services.authentication import Principal
from app.storage.object_store import ObjectNotFound, ObjectStorageError, get_object_storage

router = APIRouter(prefix="/projects/{project_id}/files", tags=["project files"])
logger = logging.getLogger(__name__)


def _owned_project(db: Session, project_id: uuid.UUID, principal: Principal) -> Project:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.owner_id == principal.id))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _safe_path(raw_path: str) -> str:
    if not raw_path or "\\" in raw_path or raw_path.startswith("/") or raw_path.endswith("/"):
        raise HTTPException(status_code=422, detail="Use a relative POSIX path without empty segments")
    parts = raw_path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise HTTPException(status_code=422, detail="Path traversal and empty path segments are not allowed")
    if any(any(ord(char) < 32 or ord(char) == 127 for char in part) for part in parts):
        raise HTTPException(status_code=422, detail="Control characters are not allowed in paths")
    if len(raw_path.encode("utf-8")) > 1024 or any(len(part.encode("utf-8")) > 255 for part in parts):
        raise HTTPException(status_code=422, detail="Path is too long")
    return raw_path


def _find_by_path(db: Session, project_id: uuid.UUID, path: str) -> ProjectFile | None:
    return db.scalar(select(ProjectFile).where(ProjectFile.project_id == project_id, ProjectFile.path == path))


def _ensure_parent_directories(db: Session, project_id: uuid.UUID, path: str) -> uuid.UUID | None:
    parent_id: uuid.UUID | None = None
    parent_path = ""
    for segment in path.split("/")[:-1]:
        parent_path = f"{parent_path}/{segment}".strip("/")
        parent = _find_by_path(db, project_id, parent_path)
        if parent is not None and not parent.is_directory:
            raise HTTPException(status_code=409, detail=f"A file already uses the parent path '{parent_path}'")
        if parent is None:
            parent = ProjectFile(
                project_id=project_id,
                parent_id=parent_id,
                path=parent_path,
                name=segment,
                is_directory=True,
                size_bytes=0,
            )
            db.add(parent)
            db.flush()
        parent_id = parent.id
    return parent_id


def _ensure_directory_path(db: Session, project_id: uuid.UUID, path: str) -> uuid.UUID | None:
    if not path:
        return None
    parent_id: uuid.UUID | None = None
    parent_path = ""
    for segment in path.split("/"):
        parent_path = f"{parent_path}/{segment}".strip("/")
        directory = _find_by_path(db, project_id, parent_path)
        if directory is not None and not directory.is_directory:
            raise HTTPException(status_code=409, detail=f"A file already uses the parent path '{parent_path}'")
        if directory is None:
            directory = ProjectFile(
                project_id=project_id,
                parent_id=parent_id,
                path=parent_path,
                name=segment,
                is_directory=True,
                size_bytes=0,
            )
            db.add(directory)
            db.flush()
        parent_id = directory.id
    return parent_id


def _check_size(content: str) -> bytes:
    encoded = content.encode("utf-8")
    if len(encoded) > get_settings().max_project_file_bytes:
        raise HTTPException(status_code=413, detail="File exceeds the project file size limit")
    return encoded


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _etag(sha256: str | None) -> str | None:
    return f'"{sha256}"' if sha256 else None


def _as_read(file: ProjectFile) -> ProjectFileRead:
    return ProjectFileRead.model_validate(file)


def _delete_best_effort(storage, object_key: str | None) -> None:
    if not object_key:
        return
    try:
        storage.delete(object_key)
    except ObjectStorageError:
        logger.warning("Could not remove unreferenced project file object")


@router.get("", response_model=list[ProjectFileRead])
def list_project_files(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> list[ProjectFileRead]:
    _owned_project(db, project_id, principal)
    records = db.scalars(
        select(ProjectFile).where(ProjectFile.project_id == project_id).order_by(ProjectFile.path.asc())
    ).all()
    return [_as_read(record) for record in records]


@router.post("", response_model=ProjectFileRead, status_code=status.HTTP_201_CREATED)
def create_project_file(
    project_id: uuid.UUID,
    payload: ProjectFileCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> ProjectFileRead:
    project = _owned_project(db, project_id, principal)
    path = _safe_path(payload.path)
    if _find_by_path(db, project_id, path):
        raise HTTPException(status_code=409, detail="A file or folder already exists at this path")
    content = b"" if payload.is_directory else _check_size(payload.content)
    storage = None
    new_object_key: str | None = None
    try:
        storage = get_object_storage()
        parent_id = _ensure_parent_directories(db, project_id, path)
        count = db.scalar(select(func.count()).select_from(ProjectFile).where(ProjectFile.project_id == project_id)) or 0
        if count >= get_settings().max_project_files:
            raise HTTPException(status_code=413, detail="Project file limit reached")
        file_id = uuid.uuid4()
        sha256 = None
        if not payload.is_directory:
            new_object_key = f"{project_id}/{file_id}"
            storage.put(new_object_key, content)
            sha256 = _sha256(content)
        record = ProjectFile(
            id=file_id,
            project_id=project_id,
            parent_id=parent_id,
            path=path,
            name=path.rsplit("/", 1)[-1],
            is_directory=payload.is_directory,
            object_key=new_object_key,
            size_bytes=len(content),
            sha256=sha256,
        )
        db.add(record)
        project.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(record)
        return _as_read(record)
    except HTTPException:
        db.rollback()
        if storage is not None:
            _delete_best_effort(storage, new_object_key)
        raise
    except ObjectStorageError as exc:
        db.rollback()
        if storage is not None:
            _delete_best_effort(storage, new_object_key)
        raise HTTPException(status_code=502, detail="Project file storage is unavailable") from exc
    except IntegrityError as exc:
        db.rollback()
        if storage is not None:
            _delete_best_effort(storage, new_object_key)
        raise HTTPException(status_code=409, detail="A file or folder already exists at this path") from exc
    except Exception:
        db.rollback()
        if storage is not None:
            _delete_best_effort(storage, new_object_key)
        raise


@router.get("/{file_id}", response_model=ProjectFileContent)
def read_project_file(
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    response: Response,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> ProjectFileContent:
    _owned_project(db, project_id, principal)
    record = db.scalar(
        select(ProjectFile).where(
            ProjectFile.id == file_id,
            ProjectFile.project_id == project_id,
            ProjectFile.is_directory.is_(False),
        )
    )
    if record is None or not record.object_key:
        raise HTTPException(status_code=404, detail="Project file not found")
    try:
        content = get_object_storage().get(record.object_key).decode("utf-8")
    except ObjectNotFound as exc:
        raise HTTPException(status_code=404, detail="Project file content not found") from exc
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=415, detail="Only UTF-8 text files can be opened in the editor") from exc
    except ObjectStorageError as exc:
        raise HTTPException(status_code=502, detail="Project file storage is unavailable") from exc
    if record.sha256:
        response.headers["ETag"] = _etag(record.sha256) or ""
    return ProjectFileContent(**_as_read(record).model_dump(), content=content)


@router.put("/{file_id}", response_model=ProjectFileContent)
def update_project_file(
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    payload: ProjectFileUpdate,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> ProjectFileContent:
    project = _owned_project(db, project_id, principal)
    if not if_match or if_match == "*":
        raise HTTPException(status_code=428, detail="If-Match with the latest file revision is required")
    expected_revision = if_match.strip().removeprefix("W/").strip('"')
    record = db.scalar(
        select(ProjectFile).where(
            ProjectFile.id == file_id,
            ProjectFile.project_id == project_id,
            ProjectFile.is_directory.is_(False),
        )
    )
    if record is None or not record.object_key:
        raise HTTPException(status_code=404, detail="Project file not found")
    if record.sha256 != expected_revision:
        raise HTTPException(status_code=412, detail="File changed since it was loaded; reload before saving")

    content = _check_size(payload.content)
    next_sha = _sha256(content)
    old_object_key = record.object_key
    new_object_key = f"{project_id}/{uuid.uuid4()}"
    storage = None
    try:
        storage = get_object_storage()
        storage.put(new_object_key, content)
        changed = db.execute(
            update(ProjectFile)
            .where(
                ProjectFile.id == file_id,
                ProjectFile.project_id == project_id,
                ProjectFile.sha256 == expected_revision,
            )
            .values(
                object_key=new_object_key,
                size_bytes=len(content),
                sha256=next_sha,
                updated_at=datetime.now(timezone.utc),
            )
        )
        if changed.rowcount != 1:
            db.rollback()
            _delete_best_effort(storage, new_object_key)
            raise HTTPException(status_code=412, detail="File changed since it was loaded; reload before saving")
        project.updated_at = datetime.now(timezone.utc)
        db.commit()
        record = db.get(ProjectFile, file_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Project file not found")
        try:
            storage.delete(old_object_key)
        except ObjectStorageError:
            logger.warning("Orphaned previous project file revision for file_id=%s", file_id)
        response.headers["ETag"] = _etag(next_sha) or ""
        return ProjectFileContent(**_as_read(record).model_dump(), content=payload.content)
    except HTTPException:
        db.rollback()
        raise
    except ObjectStorageError as exc:
        db.rollback()
        if storage is not None:
            _delete_best_effort(storage, new_object_key)
        raise HTTPException(status_code=502, detail="Project file storage is unavailable") from exc
    except Exception:
        db.rollback()
        if storage is not None:
            _delete_best_effort(storage, new_object_key)
        raise


@router.patch("/{file_id}", response_model=ProjectFileRead)
def rename_project_file(
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    payload: ProjectFileRename,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> ProjectFileRead:
    project = _owned_project(db, project_id, principal)
    target = db.scalar(
        select(ProjectFile).where(ProjectFile.id == file_id, ProjectFile.project_id == project_id)
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Project file or folder not found")
    new_path = _safe_path(payload.path)
    old_path = target.path
    if new_path == old_path:
        return _as_read(target)
    descendants = db.scalars(select(ProjectFile).where(ProjectFile.project_id == project_id)).all()
    moving = [item for item in descendants if item.path == old_path or (target.is_directory and item.path.startswith(f"{old_path}/"))]
    moving_ids = {item.id for item in moving}
    if target.is_directory and new_path.startswith(f"{old_path}/"):
        raise HTTPException(status_code=409, detail="A folder cannot be moved inside itself")
    new_paths = {
        item.id: new_path + item.path[len(old_path):]
        for item in moving
    }
    existing = {item.path: item for item in descendants if item.id not in moving_ids}
    if any(path in existing for path in new_paths.values()):
        raise HTTPException(status_code=409, detail="A file or folder already exists at the new path")
    new_parent_path = new_path.rsplit("/", 1)[0] if "/" in new_path else ""
    try:
        _ensure_directory_path(db, project_id, new_parent_path)
        count = db.scalar(select(func.count()).select_from(ProjectFile).where(ProjectFile.project_id == project_id)) or 0
        if count > get_settings().max_project_files:
            raise HTTPException(status_code=413, detail="Project file limit reached")
        current_entries = db.scalars(select(ProjectFile).where(ProjectFile.project_id == project_id)).all()
        existing = {item.path: item for item in current_entries if item.id not in moving_ids}
        by_new_path = {new_paths[item.id]: item for item in moving}
        by_new_path.update(existing)
        for item in sorted(moving, key=lambda entry: entry.path.count("/")):
            updated_path = new_paths[item.id]
            parent_path = updated_path.rsplit("/", 1)[0] if "/" in updated_path else ""
            parent_item = by_new_path.get(parent_path) if parent_path else None
            if parent_path and (parent_item is None or not parent_item.is_directory):
                raise HTTPException(status_code=409, detail="The destination parent is not a folder")
            item.path = updated_path
            item.name = updated_path.rsplit("/", 1)[-1]
            item.parent_id = parent_item.id if parent_item else None
        project.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(target)
        return _as_read(target)
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A file or folder already exists at the new path") from exc
    except Exception:
        db.rollback()
        raise


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project_file(
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> Response:
    project = _owned_project(db, project_id, principal)
    target = db.scalar(
        select(ProjectFile).where(ProjectFile.id == file_id, ProjectFile.project_id == project_id)
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Project file or folder not found")
    old_path = target.path
    entries = db.scalars(select(ProjectFile).where(ProjectFile.project_id == project_id)).all()
    removed = [item for item in entries if item.path == old_path or (target.is_directory and item.path.startswith(f"{old_path}/"))]
    object_keys = [item.object_key for item in removed if item.object_key]
    for item in removed:
        db.delete(item)
    project.updated_at = datetime.now(timezone.utc)
    db.commit()
    try:
        storage = get_object_storage()
    except ObjectStorageError:
        logger.warning("Could not initialize project file storage for object cleanup")
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    for key in object_keys:
        try:
            storage.delete(key)
        except ObjectStorageError:
            logger.warning("Orphaned project file object after delete for project_id=%s", project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
