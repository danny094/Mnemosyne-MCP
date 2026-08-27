"""Atomic project revision write path for the P0 foundation spike."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Callable
from uuid import uuid4


ACTOR_SOURCE_TYPES = {
    "human": frozenset({"human"}),
    "ai_agent": frozenset({"ai"}),
    "system_service": frozenset({"system", "import"}),
}
CONFIDENCE_VALUES = frozenset({"low", "medium", "high"})
VISIBILITY_VALUES = frozenset({"private", "project", "public"})


class RevisionConflict(RuntimeError):
    """Raised when the caller's expected revision is no longer current."""


class ObjectNotFound(RuntimeError):
    """Raised when the requested project object does not exist."""


class ActorNotAllowed(RuntimeError):
    """Raised when the write actor is missing or inactive."""


@dataclass(frozen=True)
class ProjectRevision:
    object_id: str
    revision_id: str
    revision_number: int
    previous_revision_id: str | None
    name: str
    description: str | None
    active: bool
    content_hash: str


class ProjectRevisionService:
    """Persist project revisions through one transaction-owned write path.

    This is an internal P0 application service. Authentication, project
    membership and MCP error projection remain outside this savepoint.
    """

    def __init__(
        self,
        connection: sqlite3.Connection,
        *,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._connection = connection
        self._id_factory = id_factory or (lambda: str(uuid4()))
        self._clock = clock or (lambda: datetime.now(UTC))

    def create_project(
        self,
        *,
        actor_id: str,
        name: str,
        description: str | None = None,
        source_type: str,
        source_ref: str | None = None,
        confidence: str = "high",
        visibility: str = "project",
    ) -> ProjectRevision:
        clean_name = _required_text(name, "name")
        clean_actor_id = _required_text(actor_id, "actor_id")
        self._validate_revision_input(
            actor_id=clean_actor_id,
            source_type=source_type,
            confidence=confidence,
            visibility=visibility,
        )

        object_id = self._id_factory()
        revision_id = self._id_factory()
        created_at = _timestamp(self._clock())
        content_hash = _project_content_hash(
            object_id=object_id,
            revision_id=revision_id,
            revision_number=1,
            previous_revision_id=None,
            status="active",
            created_at=created_at,
            created_by=clean_actor_id,
            source_type=source_type,
            source_ref=source_ref,
            confidence=confidence,
            visibility=visibility,
            name=clean_name,
            description=description,
            active=True,
        )

        self._connection.execute("BEGIN IMMEDIATE")
        try:
            self._connection.execute(
                """
                INSERT INTO objects (
                    object_id, project_id, object_type, created_at, created_by,
                    current_revision_id
                ) VALUES (?, NULL, 'project', ?, ?, ?)
                """,
                (object_id, created_at, clean_actor_id, revision_id),
            )
            self._insert_revision(
                revision_id=revision_id,
                object_id=object_id,
                revision_number=1,
                previous_revision_id=None,
                created_at=created_at,
                created_by=clean_actor_id,
                source_type=source_type,
                source_ref=source_ref,
                confidence=confidence,
                content_hash=content_hash,
                visibility=visibility,
            )
            self._connection.execute(
                "INSERT INTO projects (revision_id, name, description, active) "
                "VALUES (?, ?, ?, 1)",
                (revision_id, clean_name, description),
            )
            self._insert_audit_event(
                actor_id=clean_actor_id,
                project_id=object_id,
                action="project_create_allowed",
                target_id=object_id,
                expected_revision_id=None,
                created_at=created_at,
            )
            self._connection.commit()
        except BaseException:
            self._connection.rollback()
            raise

        return ProjectRevision(
            object_id=object_id,
            revision_id=revision_id,
            revision_number=1,
            previous_revision_id=None,
            name=clean_name,
            description=description,
            active=True,
            content_hash=content_hash,
        )

    def revise_project(
        self,
        *,
        actor_id: str,
        object_id: str,
        expected_revision_id: str,
        name: str,
        description: str | None,
        active: bool,
        source_type: str,
        source_ref: str | None = None,
        confidence: str = "high",
        visibility: str = "project",
    ) -> ProjectRevision:
        clean_name = _required_text(name, "name")
        clean_actor_id = _required_text(actor_id, "actor_id")
        clean_object_id = _required_text(object_id, "object_id")
        clean_expected_revision_id = _required_text(
            expected_revision_id, "expected_revision_id"
        )
        if not isinstance(active, bool):
            raise ValueError("active must be a boolean")
        self._validate_revision_input(
            actor_id=clean_actor_id,
            source_type=source_type,
            confidence=confidence,
            visibility=visibility,
        )

        self._connection.execute("BEGIN IMMEDIATE")
        try:
            current = self._connection.execute(
                """
                SELECT o.current_revision_id, r.revision_number
                FROM objects AS o
                JOIN object_revisions AS r
                  ON r.revision_id = o.current_revision_id
                 AND r.object_id = o.object_id
                WHERE o.object_id = ? AND o.object_type = 'project'
                """,
                (clean_object_id,),
            ).fetchone()
            if current is None:
                raise ObjectNotFound(clean_object_id)
            if current["current_revision_id"] != clean_expected_revision_id:
                raise RevisionConflict(
                    f"expected {clean_expected_revision_id}, observed "
                    f"{current['current_revision_id']}"
                )

            revision_id = self._id_factory()
            revision_number = int(current["revision_number"]) + 1
            created_at = _timestamp(self._clock())
            content_hash = _project_content_hash(
                object_id=clean_object_id,
                revision_id=revision_id,
                revision_number=revision_number,
                previous_revision_id=clean_expected_revision_id,
                status="active",
                created_at=created_at,
                created_by=clean_actor_id,
                source_type=source_type,
                source_ref=source_ref,
                confidence=confidence,
                visibility=visibility,
                name=clean_name,
                description=description,
                active=active,
            )
            self._insert_revision(
                revision_id=revision_id,
                object_id=clean_object_id,
                revision_number=revision_number,
                previous_revision_id=clean_expected_revision_id,
                created_at=created_at,
                created_by=clean_actor_id,
                source_type=source_type,
                source_ref=source_ref,
                confidence=confidence,
                content_hash=content_hash,
                visibility=visibility,
            )
            self._connection.execute(
                "INSERT INTO projects (revision_id, name, description, active) "
                "VALUES (?, ?, ?, ?)",
                (revision_id, clean_name, description, int(active)),
            )
            self._insert_audit_event(
                actor_id=clean_actor_id,
                project_id=clean_object_id,
                action="project_revise_allowed",
                target_id=clean_object_id,
                expected_revision_id=clean_expected_revision_id,
                created_at=created_at,
            )
            self._connection.execute(
                "UPDATE objects SET current_revision_id = ? WHERE object_id = ?",
                (revision_id, clean_object_id),
            )
            self._connection.commit()
        except BaseException:
            self._connection.rollback()
            raise

        return ProjectRevision(
            object_id=clean_object_id,
            revision_id=revision_id,
            revision_number=revision_number,
            previous_revision_id=clean_expected_revision_id,
            name=clean_name,
            description=description,
            active=active,
            content_hash=content_hash,
        )

    def _validate_revision_input(
        self,
        *,
        actor_id: str,
        source_type: str,
        confidence: str,
        visibility: str,
    ) -> None:
        _controlled_value(confidence, "confidence", CONFIDENCE_VALUES)
        _controlled_value(visibility, "visibility", VISIBILITY_VALUES)
        actor = self._connection.execute(
            "SELECT actor_type, active FROM actors WHERE actor_id = ?", (actor_id,)
        ).fetchone()
        if actor is None or actor["active"] != 1:
            raise ActorNotAllowed(actor_id)
        if source_type not in ACTOR_SOURCE_TYPES[actor["actor_type"]]:
            raise ValueError(
                f"source_type {source_type!r} is not allowed for actor_type "
                f"{actor['actor_type']!r}"
            )

    def _insert_revision(
        self,
        *,
        revision_id: str,
        object_id: str,
        revision_number: int,
        previous_revision_id: str | None,
        created_at: str,
        created_by: str,
        source_type: str,
        source_ref: str | None,
        confidence: str,
        content_hash: str,
        visibility: str,
    ) -> None:
        self._connection.execute(
            """
            INSERT INTO object_revisions (
                revision_id, object_id, revision_number, previous_revision_id,
                status, created_at, created_by, source_type, source_ref,
                confidence, content_hash, visibility
            ) VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                revision_id,
                object_id,
                revision_number,
                previous_revision_id,
                created_at,
                created_by,
                source_type,
                source_ref,
                confidence,
                content_hash,
                visibility,
            ),
        )

    def _insert_audit_event(
        self,
        *,
        actor_id: str,
        project_id: str,
        action: str,
        target_id: str,
        expected_revision_id: str | None,
        created_at: str,
    ) -> None:
        self._connection.execute(
            """
            INSERT INTO audit_events (
                event_id, project_id, session_id, actor, action, target_type,
                target_id, expected_revision_id, result, error_code, created_at
            ) VALUES (?, ?, NULL, ?, ?, 'project', ?, ?, 'allowed', NULL, ?)
            """,
            (
                self._id_factory(),
                project_id,
                actor_id,
                action,
                target_id,
                expected_revision_id,
                created_at,
            ),
        )


def _required_text(value: str, field: str) -> str:
    clean_value = value.strip()
    if not clean_value:
        raise ValueError(f"{field} must not be empty")
    return clean_value


def _controlled_value(value: str, field: str, allowed: frozenset[str]) -> str:
    if value not in allowed:
        raise ValueError(f"{field} must be one of {sorted(allowed)}")
    return value


def _timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("clock must return a timezone-aware datetime")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _project_content_hash(**content: object) -> str:
    canonical = json.dumps(
        content,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
