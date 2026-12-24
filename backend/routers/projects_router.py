"""User-scoped project CRUD routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.auth import get_current_user, get_db_dependency, get_owned_project
from backend.core.decoys import seed_decoys_for_project
from backend.models import Project, User
from backend.schemas import ProjectCreate, ProjectOut

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
def list_projects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[ProjectOut]:
    rows = (
        db.query(Project)
        .filter(Project.user_id == current_user.id)
        .order_by(Project.created_at.desc())
        .all()
    )
    return [ProjectOut.model_validate(r) for r in rows]


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    body: ProjectCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> ProjectOut:
    project = Project(
        user_id=current_user.id,
        name=body.name,
        description=body.description,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    seed_decoys_for_project(db, current_user.id, project.id)
    return ProjectOut.model_validate(project)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> ProjectOut:
    project = get_owned_project(db, project_id, current_user.id)
    return ProjectOut.model_validate(project)


@router.delete("/{project_id}")
def delete_project(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> dict[str, str]:
    project = get_owned_project(db, project_id, current_user.id)
    db.delete(project)
    db.commit()
    return {"detail": f"Project '{project.name}' deleted."}
