"""User-scoped DB workspace file, backup, and Undo routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.auth import get_current_user, get_db_dependency, get_owned_project
from backend.config import Settings, get_settings
from backend.core.backups import (
    delete_file_with_backup,
    link_backup_log_seq,
    list_backups,
    undo_backup,
    write_file_with_backup,
)
from backend.core.logger import append_activity_log
from backend.core.sandbox_fs import (
    FileLimitError,
    PathSecurityError,
    get_workspace_file,
    list_workspace_files,
    read_workspace_file,
)
from backend.models import User
from backend.schemas import (
    FileBackupOut,
    FileWriteRequest,
    WorkspaceFileDetailOut,
    WorkspaceFileOut,
)

router = APIRouter(prefix="/projects/{project_id}", tags=["files"])


@router.get("/files", response_model=list[WorkspaceFileOut])
def list_files(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[WorkspaceFileOut]:
    get_owned_project(db, project_id, current_user.id)
    files = list_workspace_files(db, current_user.id, project_id)
    return [WorkspaceFileOut.model_validate(f) for f in files]


@router.get("/files/content", response_model=WorkspaceFileDetailOut)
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


@router.put("/files", response_model=WorkspaceFileDetailOut)
def upload_or_update_file(
    project_id: int,
    body: FileWriteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> WorkspaceFileDetailOut:
    get_owned_project(db, project_id, current_user.id)
    try:
        existing = get_workspace_file(db, current_user.id, project_id, body.rel_path)
        if existing and existing.is_decoy:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This path is an armed decoy file. Manage decoys from the Decoys tab.",
            )
        record, backup = write_file_with_backup(
            db=db,
            user_id=current_user.id,
            project_id=project_id,
            rel_path=body.rel_path,
            content=body.content,
            settings=settings,
            actor_role="user",
        )
    except PathSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except FileLimitError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc

    log_row = append_activity_log(
        db=db,
        user_id=current_user.id,
        project_id=project_id,
        goal_id=None,
        step_num=0,
        agent_role="user",
        action_type="write_file",
        target=record.rel_path,
        details={"existed_before": backup.existed_before, "size_bytes": record.size_bytes, "backup_id": backup.id},
        decision="ALLOW",
        reason="User saved file to project workspace.",
    )
    link_backup_log_seq(db, backup.id, log_row.seq)
    return WorkspaceFileDetailOut.model_validate(record)


@router.delete("/files")
def remove_file(
    project_id: int,
    rel_path: str = Query(..., min_length=1, max_length=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> dict[str, str]:
    get_owned_project(db, project_id, current_user.id)
    try:
        existing = get_workspace_file(db, current_user.id, project_id, rel_path)
        if existing and existing.is_decoy:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Use the Decoys panel to disarm/delete a decoy file.",
            )
        record, backup = delete_file_with_backup(
            db=db,
            user_id=current_user.id,
            project_id=project_id,
            rel_path=rel_path,
            actor_role="user",
        )
    except PathSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    log_row = append_activity_log(
        db=db,
        user_id=current_user.id,
        project_id=project_id,
        goal_id=None,
        step_num=0,
        agent_role="user",
        action_type="delete_file",
        target=record.rel_path,
        details={"backup_id": backup.id},
        decision="ALLOW",
        reason="User deleted file from project workspace.",
    )
    link_backup_log_seq(db, backup.id, log_row.seq)
    return {"detail": f"Deleted '{record.rel_path}' (backup #{backup.id} saved)."}


@router.get("/backups", response_model=list[FileBackupOut])
def get_project_backups(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[FileBackupOut]:
    get_owned_project(db, project_id, current_user.id)
    rows = list_backups(db, current_user.id, project_id)
    return [FileBackupOut.model_validate(r) for r in rows]


@router.post("/backups/{backup_id}/undo", response_model=FileBackupOut)
def undo_file_backup(
    project_id: int,
    backup_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> FileBackupOut:
    get_owned_project(db, project_id, current_user.id)
    undone = undo_backup(db, current_user.id, project_id, backup_id, settings)
    return FileBackupOut.model_validate(undone)
