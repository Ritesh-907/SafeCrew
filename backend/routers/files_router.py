"""User-scoped DB workspace file routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.auth import get_current_user, get_db_dependency, get_owned_project
from backend.config import Settings, get_settings
from backend.core.logger import append_activity_log
from backend.core.sandbox_fs import (
    FileLimitError,
    PathSecurityError,
    delete_workspace_file,
    list_workspace_files,
    read_workspace_file,
    write_workspace_file,
)
from backend.models import User
from backend.schemas import FileWriteRequest, WorkspaceFileDetailOut, WorkspaceFileOut

router = APIRouter(prefix="/projects/{project_id}/files", tags=["files"])


@router.get("", response_model=list[WorkspaceFileOut])
def list_files(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[WorkspaceFileOut]:
    get_owned_project(db, project_id, current_user.id)
    files = list_workspace_files(db, current_user.id, project_id)
    return [WorkspaceFileOut.model_validate(f) for f in files]


@router.get("/content", response_model=WorkspaceFileDetailOut)
def get_file_content(
    project_id: int,
    rel_path: str = Query(..., min_length=1, max_length=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> WorkspaceFileDetailOut:
    get_owned_project(db, project_id, current_user.id)
    try:
        record = read_workspace_file(db, current_user.id, project_id, rel_path)
    except PathSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return WorkspaceFileDetailOut.model_validate(record)


@router.put("", response_model=WorkspaceFileDetailOut)
def upload_or_update_file(
    project_id: int,
    body: FileWriteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> WorkspaceFileDetailOut:
    get_owned_project(db, project_id, current_user.id)
    try:
        record, existed = write_workspace_file(
            db, current_user.id, project_id, body.rel_path, body.content, settings
        )
    except PathSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except FileLimitError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc

    append_activity_log(
        db=db,
        user_id=current_user.id,
        project_id=project_id,
        goal_id=None,
        step_num=0,
        agent_role="user",
        action_type="write_file",
        target=record.rel_path,
        details={"existed_before": existed, "size_bytes": record.size_bytes},
        decision="ALLOW",
        reason="User saved file to project workspace.",
    )
    return WorkspaceFileDetailOut.model_validate(record)


@router.delete("")
def remove_file(
    project_id: int,
    rel_path: str = Query(..., min_length=1, max_length=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> dict[str, str]:
    get_owned_project(db, project_id, current_user.id)
    try:
        record = delete_workspace_file(db, current_user.id, project_id, rel_path)
    except PathSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    append_activity_log(
        db=db,
        user_id=current_user.id,
        project_id=project_id,
        goal_id=None,
        step_num=0,
        agent_role="user",
        action_type="delete_file",
        target=record.rel_path,
        details={},
        decision="ALLOW",
        reason="User deleted file from project workspace.",
    )
    return {"detail": f"Deleted '{record.rel_path}'."}
