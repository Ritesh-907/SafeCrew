"""Per-user DB-stored file backups and Undo engine."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.core.logger import append_activity_log
from backend.core.sandbox_fs import (
    delete_workspace_file,
    get_workspace_file,
    normalize_workspace_path,
    write_workspace_file,
)
from backend.models import FileBackup, WorkspaceFile


def write_file_with_backup(
    db: Session,
    user_id: int,
    project_id: int,
    rel_path: str,
    content: str,
    settings: Settings,
    goal_id: int | None = None,
    step_num: int = 0,
    actor_role: str = "builder",
) -> tuple[WorkspaceFile, FileBackup]:
    """Snapshot previous state (if any), write the workspace file, and store a DB backup."""
    clean_path = normalize_workspace_path(rel_path)
    prev = get_workspace_file(db, user_id, project_id, clean_path)
    existed_before = prev is not None
    prev_content = prev.content_text if prev else ""
    prev_sha = prev.sha256 if prev else ""

    record, _ = write_workspace_file(db, user_id, project_id, clean_path, content, settings)
    backup = FileBackup(
        user_id=user_id,
        project_id=project_id,
        goal_id=goal_id,
        step_num=step_num,
        rel_path=record.rel_path,
        operation="overwrite" if existed_before else "create",
        existed_before=existed_before,
        previous_content=prev_content,
        previous_sha256=prev_sha,
        new_content=record.content_text,
        new_sha256=record.sha256,
        actor_role=actor_role,
        undone=False,
    )
    db.add(backup)
    db.commit()
    db.refresh(backup)
    return record, backup


def delete_file_with_backup(
    db: Session,
    user_id: int,
    project_id: int,
    rel_path: str,
    goal_id: int | None = None,
    step_num: int = 0,
    actor_role: str = "builder",
) -> tuple[WorkspaceFile, FileBackup]:
    """Snapshot file content before deleting it so Undo can restore it completely."""
    clean_path = normalize_workspace_path(rel_path)
    prev = get_workspace_file(db, user_id, project_id, clean_path)
    if prev is None:
        raise FileNotFoundError(f"File '{clean_path}' does not exist in this project workspace.")

    prev_content = prev.content_text
    prev_sha = prev.sha256
    deleted = delete_workspace_file(db, user_id, project_id, clean_path)

    backup = FileBackup(
        user_id=user_id,
        project_id=project_id,
        goal_id=goal_id,
        step_num=step_num,
        rel_path=clean_path,
        operation="delete",
        existed_before=True,
        previous_content=prev_content,
        previous_sha256=prev_sha,
        new_content="",
        new_sha256="",
        actor_role=actor_role,
        undone=False,
    )
    db.add(backup)
    db.commit()
    db.refresh(backup)
    return deleted, backup


def link_backup_log_seq(db: Session, backup_id: int, log_seq: int) -> None:
    """Attach the matching activity_log sequence number to a backup record."""
    backup = db.query(FileBackup).filter(FileBackup.id == backup_id).first()
    if backup:
        backup.log_seq = log_seq
        db.commit()


def list_backups(db: Session, user_id: int, project_id: int) -> list[FileBackup]:
    """List file backup history for a user-owned project (newest first)."""
    return (
        db.query(FileBackup)
        .filter(FileBackup.user_id == user_id, FileBackup.project_id == project_id)
        .order_by(FileBackup.id.desc())
        .all()
    )


def undo_backup(
    db: Session,
    user_id: int,
    project_id: int,
    backup_id: int,
    settings: Settings,
) -> FileBackup:
    """Revert a single file change using its stored DB backup snapshot."""
    backup = (
        db.query(FileBackup)
        .filter(
            FileBackup.id == backup_id,
            FileBackup.user_id == user_id,
            FileBackup.project_id == project_id,
        )
        .first()
    )
    if not backup:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Backup entry not found.")
    if backup.undone:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Backup #{backup.id} for '{backup.rel_path}' has already been undone.",
        )

    if not backup.existed_before:
        existing = get_workspace_file(db, user_id, project_id, backup.rel_path)
        if existing is not None:
            delete_workspace_file(db, user_id, project_id, backup.rel_path)
        outcome = f"Removed newly created file '{backup.rel_path}'."
    else:
        write_workspace_file(
            db, user_id, project_id, backup.rel_path, backup.previous_content, settings
        )
        outcome = f"Restored previous version of '{backup.rel_path}'."

    backup.undone = True
    backup.undone_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(backup)

    append_activity_log(
        db=db,
        user_id=user_id,
        project_id=project_id,
        goal_id=backup.goal_id,
        step_num=backup.step_num,
        agent_role="user",
        action_type="undo",
        target=backup.rel_path,
        details={"backup_id": backup.id, "operation_reverted": backup.operation},
        decision="INFO",
        reason=outcome,
    )
    return backup
