import re
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_principal
from app.database import get_db
from app.models import Board, Project, ProjectSdkMapping, SdkBoardCompatibility, SdkRegistry
from app.schemas.catalog import (
    BuildProfileOption,
    ProjectBuildProfileRead,
    ProjectBuildProfileUpdate,
    SdkRead,
)
from app.services.authentication import Principal

router = APIRouter(prefix="/projects/{project_id}/sdk", tags=["project build profile"])
PINNED_IMAGE = re.compile(r"^[A-Za-z0-9./:_-]+@sha256:[a-fA-F0-9]{64}$")


def _owned_project(db: Session, project_id: uuid.UUID, principal: Principal) -> Project:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.owner_id == principal.id))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _read_profile(db: Session, project: Project) -> ProjectBuildProfileRead:
    board = db.get(Board, project.board_id) if project.board_id else None
    mapping = db.scalar(
        select(ProjectSdkMapping).where(
            ProjectSdkMapping.project_id == project.id,
            ProjectSdkMapping.is_default.is_(True),
        )
    )
    if mapping is None:
        return ProjectBuildProfileRead(
            project_id=project.id,
            board=board,
            sdk=None,
            profile=None,
            configuration={},
        )
    sdk = db.get(SdkRegistry, mapping.sdk_id)
    if sdk is None or board is None:
        return ProjectBuildProfileRead(
            project_id=project.id,
            board=board,
            sdk=None,
            profile=None,
            configuration=mapping.configuration or {},
        )
    profiles = sdk.build_profiles.get("profiles", [])
    selected_key = (mapping.configuration or {}).get("profile_key")
    selected = next(
        (
            profile for profile in profiles
            if isinstance(profile, dict)
            and profile.get("key") == selected_key
            and profile.get("board_key") == board.key
        ),
        None,
    )
    image_is_pinned = bool(sdk.toolchain_image and PINNED_IMAGE.fullmatch(sdk.toolchain_image))
    sdk_read = SdkRead.model_validate(
        {
            "id": sdk.id,
            "name": sdk.name,
            "version": sdk.version,
            "framework": sdk.framework,
            "toolchain": sdk.toolchain,
            "compiler_version": sdk.compiler_version,
            "toolchain_location": sdk.toolchain_location,
            "required_dependencies": list(sdk.required_dependencies or []),
            "output_artifacts": list(sdk.output_artifacts or []),
            "build_profiles": [
                {
                    "key": profile["key"],
                    "board_key": profile["board_key"],
                    "label": profile.get("label", profile["key"]),
                    "settings": profile.get("settings", {}),
                    "build_ready": image_is_pinned,
                }
                for profile in profiles
                if isinstance(profile, dict) and profile.get("board_key") == board.key
            ],
            "build_ready": image_is_pinned,
        }
    )
    profile_read = None
    if selected:
        profile_read = BuildProfileOption(
            key=selected["key"],
            board_key=selected["board_key"],
            label=selected.get("label", selected["key"]),
            settings=selected.get("settings", {}),
            build_ready=image_is_pinned,
        )
    return ProjectBuildProfileRead(
        project_id=project.id,
        board=board,
        sdk=sdk_read,
        profile=profile_read,
        configuration=mapping.configuration or {},
    )


@router.get("", response_model=ProjectBuildProfileRead)
def get_project_build_profile(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> ProjectBuildProfileRead:
    project = _owned_project(db, project_id, principal)
    return _read_profile(db, project)


@router.put("", response_model=ProjectBuildProfileRead)
def set_project_build_profile(
    project_id: uuid.UUID,
    payload: ProjectBuildProfileUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> ProjectBuildProfileRead:
    project = _owned_project(db, project_id, principal)
    board = db.get(Board, payload.board_id)
    if board is None or not board.is_active:
        raise HTTPException(status_code=422, detail="Unsupported board")
    if project.environment not in board.metadata_json.get("supported_environments", []):
        raise HTTPException(status_code=422, detail="This board does not support the project's environment")
    sdk = db.get(SdkRegistry, payload.sdk_id)
    if sdk is None or not sdk.is_active:
        raise HTTPException(status_code=422, detail="Unsupported SDK version")
    if sdk.build_profiles.get("environment") != project.environment:
        raise HTTPException(status_code=422, detail="SDK framework does not match the project's environment")
    compatible = db.scalar(
        select(SdkBoardCompatibility).where(
            SdkBoardCompatibility.sdk_id == sdk.id,
            SdkBoardCompatibility.board_id == board.id,
        )
    )
    if compatible is None:
        raise HTTPException(status_code=422, detail="The selected SDK version does not support this board")
    profiles = sdk.build_profiles.get("profiles", [])
    selected = next(
        (
            profile for profile in profiles
            if isinstance(profile, dict)
            and profile.get("key") == payload.profile_key
            and profile.get("board_key") == board.key
        ),
        None,
    )
    if selected is None:
        raise HTTPException(status_code=422, detail="The selected build profile is not registered for this board")

    try:
        db.execute(
            update(ProjectSdkMapping)
            .where(ProjectSdkMapping.project_id == project.id)
            .values(is_default=False)
        )
        mapping = db.scalar(
            select(ProjectSdkMapping).where(
                ProjectSdkMapping.project_id == project.id,
                ProjectSdkMapping.sdk_id == sdk.id,
            )
        )
        if mapping is None:
            mapping = ProjectSdkMapping(
                project_id=project.id,
                sdk_id=sdk.id,
                configuration={"profile_key": payload.profile_key},
                is_default=True,
                selected_at=datetime.now(timezone.utc),
            )
            db.add(mapping)
        else:
            mapping.configuration = {"profile_key": payload.profile_key}
            mapping.is_default = True
            mapping.selected_at = datetime.now(timezone.utc)
        project.board = board
        project.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(project)
        return _read_profile(db, project)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Project build profile changed concurrently") from exc
