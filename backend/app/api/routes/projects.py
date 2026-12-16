import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_principal
from app.database import get_db
from app.models import Board, Project, User
from app.schemas.projects import ProjectCreate, ProjectRead
from app.services.authentication import Principal

router = APIRouter(prefix="/projects", tags=["projects"])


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
    db.commit()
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
