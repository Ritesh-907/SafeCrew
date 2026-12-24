"""DB-backed virtual workspace file operations with strict path & size limits."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.config import Settings
from backend.models import WorkspaceFile

SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
BLOCKED_NAMES = {
    ".env",
    ".git",
    ".gitignore",
    "id_rsa",
    "id_ed25519",
    "safecrew.db",
}
BLOCKED_PREFIXES = (".env.", ".git/")
BLOCKED_EXTENSIONS = (".pem", ".key", ".db", ".sqlite", ".sqlite3")
SHELL_META_CHARS = set(";|&`$<>")


class PathSecurityError(ValueError):
    """Raised when a requested workspace path fails confinement or validation."""


class FileLimitError(ValueError):
    """Raised when a file exceeds size or project storage limits."""


def normalize_workspace_path(raw_path: str) -> str:
    """Validate and normalize a relative workspace path; never allows traversal or host paths."""
    if not isinstance(raw_path, str):
        raise PathSecurityError("Path must be text.")

    path = raw_path.strip()
    if not path:
        raise PathSecurityError("File path cannot be empty.")
    if len(path) > 200:
        raise PathSecurityError("File path exceeds 200 characters.")
    if "\x00" in path or any(ord(ch) < 32 for ch in path):
        raise PathSecurityError("Invalid control or null character in path.")

    lowered = path.lower()
    if "%2e" in lowered or "%2f" in lowered or "%5c" in lowered:
        raise PathSecurityError("URL-encoded path traversal sequences are not allowed.")
    if "\\" in path:
        raise PathSecurityError("Backslashes and Windows-style paths are not allowed.")
    if path.startswith("/") or path.startswith("~"):
        raise PathSecurityError("Absolute or home-relative paths are not allowed.")
    if len(path) >= 2 and path[1] == ":" and path[0].isalpha():
        raise PathSecurityError("Drive-letter paths are not allowed.")
    if any(ch in SHELL_META_CHARS for ch in path):
        raise PathSecurityError("Shell metacharacters are not allowed in filenames.")

    parts = [part for part in path.split("/") if part != ""]
    if not parts or path.endswith("/"):
        raise PathSecurityError("Target must be a file path, not a directory.")
    if len(parts) > 8:
        raise PathSecurityError("Folder nesting exceeds maximum depth of 8.")

    for part in parts:
        if part in (".", ".."):
            raise PathSecurityError("Path traversal segments ('.' or '..') are blocked.")
        if not SAFE_SEGMENT_RE.match(part):
            raise PathSecurityError(
                f"Path segment '{part}' contains disallowed characters. Use letters, numbers, '.', '_' or '-'."
            )

    normalized = "/".join(parts)
    norm_lower = normalized.lower()
    filename_lower = parts[-1].lower()

    if (
        filename_lower in BLOCKED_NAMES
        or norm_lower in BLOCKED_NAMES
        or filename_lower.startswith(".env.")
        or norm_lower.startswith(BLOCKED_PREFIXES)
        or any(filename_lower.endswith(ext) for ext in BLOCKED_EXTENSIONS)
    ):
        raise PathSecurityError(f"Access to protected path '{normalized}' is blocked.")

    return normalized


def compute_sha256(content: str) -> str:
    """Compute SHA-256 hex digest for UTF-8 file text."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def list_workspace_files(db: Session, user_id: int, project_id: int, prefix: str = "") -> list[WorkspaceFile]:
    """List workspace files owned by (user_id, project_id)."""
    query = (
        db.query(WorkspaceFile)
        .filter(WorkspaceFile.user_id == user_id, WorkspaceFile.project_id == project_id)
        .order_by(WorkspaceFile.rel_path.asc())
    )
    files = query.all()
    if prefix:
        clean_prefix = prefix.strip().lstrip("/")
        files = [f for f in files if f.rel_path.startswith(clean_prefix)]
    return files


def get_workspace_file(
    db: Session, user_id: int, project_id: int, rel_path: str
) -> WorkspaceFile | None:
    """Fetch a single workspace file owned by (user_id, project_id) after path validation."""
    clean_path = normalize_workspace_path(rel_path)
    return (
        db.query(WorkspaceFile)
        .filter(
            WorkspaceFile.user_id == user_id,
            WorkspaceFile.project_id == project_id,
            WorkspaceFile.rel_path == clean_path,
        )
        .first()
    )


def read_workspace_file(db: Session, user_id: int, project_id: int, rel_path: str) -> WorkspaceFile:
    """Read a workspace file, raising FileNotFoundError if absent."""
    record = get_workspace_file(db, user_id, project_id, rel_path)
    if not record:
        raise FileNotFoundError(f"File '{rel_path}' does not exist in this project workspace.")
    return record


def write_workspace_file(
    db: Session,
    user_id: int,
    project_id: int,
    rel_path: str,
    content: str,
    settings: Settings,
) -> tuple[WorkspaceFile, bool]:
    """Create or overwrite a virtual workspace file in PostgreSQL after enforcing size quotas.

    Returns (WorkspaceFile, existed_before).
    """
    clean_path = normalize_workspace_path(rel_path)
    encoded = content.encode("utf-8")
    size_bytes = len(encoded)
    if size_bytes > settings.max_file_size_bytes:
        raise FileLimitError(
            f"File size ({size_bytes} bytes) exceeds limit of {settings.max_file_size_bytes} bytes."
        )

    existing = get_workspace_file(db, user_id, project_id, clean_path)
    all_files = list_workspace_files(db, user_id, project_id)
    current_total = sum(f.size_bytes for f in all_files)

    if existing is None and len(all_files) >= settings.max_files_per_project:
        raise FileLimitError(
            f"Project file count limit ({settings.max_files_per_project}) reached."
        )

    projected_total = current_total - (existing.size_bytes if existing else 0) + size_bytes
    if projected_total > settings.max_project_storage_bytes:
        raise FileLimitError(
            f"Project storage limit ({settings.max_project_storage_bytes} bytes) exceeded."
        )

    now = datetime.now(timezone.utc)
    digest = compute_sha256(content)
    if existing:
        existing.content_text = content
        existing.size_bytes = size_bytes
        existing.sha256 = digest
        existing.updated_at = now
        db.commit()
        db.refresh(existing)
        return existing, True

    created = WorkspaceFile(
        user_id=user_id,
        project_id=project_id,
        rel_path=clean_path,
        content_text=content,
        size_bytes=size_bytes,
        sha256=digest,
        is_decoy=False,
        created_at=now,
        updated_at=now,
    )
    db.add(created)
    db.commit()
    db.refresh(created)
    return created, False


def delete_workspace_file(db: Session, user_id: int, project_id: int, rel_path: str) -> WorkspaceFile:
    """Delete an existing non-decoy workspace file owned by (user_id, project_id)."""
    record = read_workspace_file(db, user_id, project_id, rel_path)
    db.delete(record)
    db.commit()
    return record
