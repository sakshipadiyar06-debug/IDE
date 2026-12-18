import re
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_principal
from app.database import get_db
from app.models import Board, SdkBoardCompatibility, SdkRegistry
from app.schemas.catalog import BoardRead, Environment, SdkRead
from app.services.authentication import Principal

router = APIRouter(tags=["SDK and board catalog"])
PINNED_IMAGE = re.compile(r"^[A-Za-z0-9./:_-]+@sha256:[a-fA-F0-9]{64}$")


def _profile_rows(sdk: SdkRegistry, board_keys: set[str] | None = None) -> list[dict[str, Any]]:
    environment = sdk.build_profiles.get("environment")
    if not environment:
        return []
    profiles = sdk.build_profiles.get("profiles", [])
    if not isinstance(profiles, list):
        return []
    return [
        profile for profile in profiles
        if isinstance(profile, dict)
        and (board_keys is None or profile.get("board_key") in board_keys)
    ]


def _sdk_read(sdk: SdkRegistry, board_keys: set[str] | None = None) -> SdkRead:
    image_is_pinned = bool(sdk.toolchain_image and PINNED_IMAGE.fullmatch(sdk.toolchain_image))
    profiles = [
        {
            "key": entry["key"],
            "board_key": entry["board_key"],
            "label": entry.get("label", entry["key"]),
            "settings": entry.get("settings", {}),
            "build_ready": image_is_pinned,
        }
        for entry in _profile_rows(sdk, board_keys)
    ]
    return SdkRead(
        id=sdk.id,
        name=sdk.name,
        version=sdk.version,
        framework=sdk.framework,
        toolchain=sdk.toolchain,
        compiler_version=sdk.compiler_version,
        toolchain_location=sdk.toolchain_location,
        required_dependencies=list(sdk.required_dependencies or []),
        output_artifacts=list(sdk.output_artifacts or []),
        build_profiles=profiles,
        build_ready=image_is_pinned and bool(profiles),
    )


@router.get("/boards", response_model=list[BoardRead])
def list_boards(
    environment: Environment | None = Query(default=None),
    db: Session = Depends(get_db),
    _: Principal = Depends(get_current_principal),
) -> list[BoardRead]:
    boards = db.scalars(select(Board).where(Board.is_active.is_(True)).order_by(Board.vendor, Board.name)).all()
    if environment is None:
        return [BoardRead.model_validate(board) for board in boards]
    sdks = db.scalars(select(SdkRegistry).where(SdkRegistry.is_active.is_(True))).all()
    compatible: set[uuid.UUID] = set()
    for sdk in sdks:
        if sdk.build_profiles.get("environment") != environment:
            continue
        compatible.update(db.scalars(select(SdkBoardCompatibility.board_id).where(SdkBoardCompatibility.sdk_id == sdk.id)).all())
    return [
        BoardRead.model_validate(board)
        for board in boards
        if board.id in compatible and environment in board.metadata_json.get("supported_environments", [])
    ]


@router.get("/sdks", response_model=list[SdkRead])
def list_sdks(
    environment: Environment | None = Query(default=None),
    board_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    _: Principal = Depends(get_current_principal),
) -> list[SdkRead]:
    board = db.get(Board, board_id) if board_id else None
    if board_id and (board is None or not board.is_active):
        raise HTTPException(status_code=404, detail="Board not found")
    sdks = db.scalars(select(SdkRegistry).where(SdkRegistry.is_active.is_(True)).order_by(SdkRegistry.name, SdkRegistry.version)).all()
    results: list[SdkRead] = []
    for sdk in sdks:
        if environment and sdk.build_profiles.get("environment") != environment:
            continue
        board_ids = set(db.scalars(select(SdkBoardCompatibility.board_id).where(SdkBoardCompatibility.sdk_id == sdk.id)).all())
        if board is not None and board.id not in board_ids:
            continue
        compatible_boards = db.scalars(select(Board).where(Board.id.in_(board_ids), Board.is_active.is_(True))).all() if board_ids else []
        board_keys = {item.key for item in compatible_boards}
        if board is not None:
            board_keys.intersection_update({board.key})
        entry = _sdk_read(sdk, board_keys)
        if entry.build_profiles:
            results.append(entry)
    return results


@router.get("/boards/{board_id}", response_model=BoardRead)
def get_board(
    board_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: Principal = Depends(get_current_principal),
) -> BoardRead:
    board = db.get(Board, board_id)
    if board is None or not board.is_active:
        raise HTTPException(status_code=404, detail="Board not found")
    return BoardRead.model_validate(board)


@router.get("/sdks/{sdk_id}", response_model=SdkRead)
def get_sdk(
    sdk_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: Principal = Depends(get_current_principal),
) -> SdkRead:
    sdk = db.get(SdkRegistry, sdk_id)
    if sdk is None or not sdk.is_active:
        raise HTTPException(status_code=404, detail="SDK not found")
    board_ids = set(db.scalars(select(SdkBoardCompatibility.board_id).where(SdkBoardCompatibility.sdk_id == sdk.id)).all())
    compatible_boards = db.scalars(select(Board).where(Board.id.in_(board_ids), Board.is_active.is_(True))).all() if board_ids else []
    board_keys = {item.key for item in compatible_boards}
    return _sdk_read(sdk, board_keys)
