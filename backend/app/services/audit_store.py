"""Tiny JSON-file store so GET /api/audits/{id} works and history survives restarts."""
from __future__ import annotations

import logging
import re
from pathlib import Path

from app.models.schemas import AuditResponse

logger = logging.getLogger(__name__)
_ID_RE = re.compile(r"^[0-9a-f]{32}$")  # also prevents path traversal via the id


class AuditStore:
    def __init__(self, directory: Path):
        self._dir = directory

    def save(self, audit: AuditResponse) -> None:
        """Best effort: a storage problem must never lose or fail a finished audit."""
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            (self._dir / f"{audit.audit_id}.json").write_text(audit.model_dump_json(indent=2), encoding="utf-8")
        except OSError:
            logger.exception("Could not save audit %s", audit.audit_id)

    def get(self, audit_id: str) -> AuditResponse | None:
        if not _ID_RE.match(audit_id):
            return None
        path = self._dir / f"{audit_id}.json"
        try:
            return AuditResponse.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
