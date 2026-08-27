from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from mnemosyne.database import connect_database, migrate_database
from mnemosyne.project_revisions import ProjectRevisionService, RevisionConflict


class WorkspaceFoundationTest(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        database_path = Path(self._temporary_directory.name) / "mnemosyne.sqlite3"
        self.connection = connect_database(database_path)
        migrate_database(self.connection)
        self.connection.execute(
            """
            INSERT INTO actors (
                actor_id, actor_type, display_name, external_subject, active,
                created_at
            ) VALUES ('actor-human-1', 'human', 'Test Human', NULL, 1,
                      '2026-08-23T12:00:00Z')
            """
        )
        self._ids = iter(
            [
                "project-1",
                "revision-1",
                "event-1",
                "revision-2",
                "event-2",
                "revision-3",
                "event-3",
            ]
        )
        self.service = ProjectRevisionService(
            self.connection,
            id_factory=lambda: next(self._ids),
            clock=lambda: datetime(2026, 8, 23, 12, 30, tzinfo=UTC),
        )

    def tearDown(self) -> None:
        self.connection.close()
        self._temporary_directory.cleanup()

    def test_migration_is_repeatable_and_runtime_settings_are_active(self) -> None:
        migrate_database(self.connection)

        self.assertEqual(1, self.connection.execute("PRAGMA user_version").fetchone()[0])
        self.assertEqual(1, self.connection.execute("PRAGMA foreign_keys").fetchone()[0])
        self.assertEqual("wal", self.connection.execute("PRAGMA journal_mode").fetchone()[0])
        self.assertEqual(2, self.connection.execute("PRAGMA synchronous").fetchone()[0])
        self.assertEqual(5000, self.connection.execute("PRAGMA busy_timeout").fetchone()[0])
        self.assertEqual("ok", self.connection.execute("PRAGMA integrity_check").fetchone()[0])
        self.assertEqual([], self.connection.execute("PRAGMA foreign_key_check").fetchall())

    def test_create_project_commits_identity_revision_typed_data_and_audit(self) -> None:
        revision = self._create_project()

        current = self.connection.execute(
            "SELECT object_id, project_id, object_type, current_revision_id FROM objects"
        ).fetchone()
        audit = self.connection.execute(
            "SELECT project_id, actor, action, result FROM audit_events"
        ).fetchone()

        self.assertEqual("project-1", revision.object_id)
        self.assertEqual("revision-1", revision.revision_id)
        self.assertEqual(64, len(revision.content_hash))
        self.assertEqual(
            ("project-1", None, "project", "revision-1"), tuple(current)
        )
        self.assertEqual(
            ("project-1", "actor-human-1", "project_create_allowed", "allowed"),
            tuple(audit),
        )

    def test_project_hash_and_persisted_provenance_match_canonical_fixture(self) -> None:
        revision = self._create_project()

        stored_revision = self.connection.execute(
            """
            SELECT revision_id, object_id, revision_number, previous_revision_id,
                   status, created_at, created_by, source_type, source_ref,
                   confidence, content_hash, visibility
            FROM object_revisions
            WHERE revision_id = 'revision-1'
            """
        ).fetchone()
        stored_project = self.connection.execute(
            """
            SELECT revision_id, name, description, active
            FROM projects
            WHERE revision_id = 'revision-1'
            """
        ).fetchone()
        canonical_fixture = {
            "active": True,
            "confidence": "high",
            "created_at": "2026-08-23T12:30:00Z",
            "created_by": "actor-human-1",
            "description": "Persistent AI workspace",
            "name": "Mnemosyne",
            "object_id": "project-1",
            "previous_revision_id": None,
            "revision_id": "revision-1",
            "revision_number": 1,
            "source_ref": "P0 foundation",
            "source_type": "human",
            "status": "active",
            "visibility": "project",
        }
        expected_hash = hashlib.sha256(
            json.dumps(
                canonical_fixture,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

        self.assertEqual(
            (
                "revision-1",
                "project-1",
                1,
                None,
                "active",
                "2026-08-23T12:30:00Z",
                "actor-human-1",
                "human",
                "P0 foundation",
                "high",
                expected_hash,
                "project",
            ),
            tuple(stored_revision),
        )
        self.assertEqual(
            (
                "revision-1",
                "Mnemosyne",
                "Persistent AI workspace",
                1,
            ),
            tuple(stored_project),
        )
        self.assertEqual(expected_hash, revision.content_hash)

    def test_revise_project_preserves_history_and_advances_pointer(self) -> None:
        first = self._create_project()
        second = self.service.revise_project(
            actor_id="actor-human-1",
            object_id=first.object_id,
            expected_revision_id=first.revision_id,
            name="Mnemosyne MCP",
            description="Second revision",
            active=True,
            source_type="human",
            source_ref="P0 test",
        )

        revisions = self.connection.execute(
            """
            SELECT revision_id, revision_number, previous_revision_id
            FROM object_revisions
            ORDER BY revision_number
            """
        ).fetchall()
        current_revision_id = self.connection.execute(
            "SELECT current_revision_id FROM objects WHERE object_id = 'project-1'"
        ).fetchone()[0]

        self.assertEqual(
            [("revision-1", 1, None), ("revision-2", 2, "revision-1")],
            [tuple(row) for row in revisions],
        )
        self.assertEqual("revision-2", current_revision_id)
        self.assertNotEqual(first.content_hash, second.content_hash)
        self.assertEqual(2, self._count("audit_events"))

    def test_stale_expected_revision_rejects_write_without_partial_state(self) -> None:
        first = self._create_project()

        with self.assertRaises(RevisionConflict):
            self.service.revise_project(
                actor_id="actor-human-1",
                object_id=first.object_id,
                expected_revision_id="revision-stale",
                name="Must not persist",
                description=None,
                active=True,
                source_type="human",
            )

        self.assertEqual(1, self._count("object_revisions"))
        self.assertEqual(1, self._count("projects"))
        self.assertEqual(1, self._count("audit_events"))
        self.assertEqual(
            "revision-1",
            self.connection.execute(
                "SELECT current_revision_id FROM objects WHERE object_id = 'project-1'"
            ).fetchone()[0],
        )

    def test_audit_failure_rolls_back_revision_typed_data_and_pointer(self) -> None:
        first = self._create_project()

        with patch.object(
            self.service, "_insert_audit_event", side_effect=RuntimeError("audit failed")
        ):
            with self.assertRaisesRegex(RuntimeError, "audit failed"):
                self.service.revise_project(
                    actor_id="actor-human-1",
                    object_id=first.object_id,
                    expected_revision_id=first.revision_id,
                    name="Must roll back",
                    description=None,
                    active=True,
                    source_type="human",
                )

        self.assertEqual(1, self._count("object_revisions"))
        self.assertEqual(1, self._count("projects"))
        self.assertEqual(1, self._count("audit_events"))
        self.assertEqual(
            "revision-1",
            self.connection.execute(
                "SELECT current_revision_id FROM objects WHERE object_id = 'project-1'"
            ).fetchone()[0],
        )

    def test_revision_and_typed_data_are_immutable(self) -> None:
        self._create_project()

        with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
            self.connection.execute(
                "UPDATE object_revisions SET status = 'draft' "
                "WHERE revision_id = 'revision-1'"
            )
        with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
            self.connection.execute(
                "UPDATE projects SET name = 'Overwritten' "
                "WHERE revision_id = 'revision-1'"
            )

    def test_delete_and_audit_append_only_guards_preserve_all_rows(self) -> None:
        self._create_project()
        original_audit = tuple(
            self.connection.execute(
                """
                SELECT event_id, project_id, actor, action, result
                FROM audit_events
                WHERE event_id = 'event-1'
                """
            ).fetchone()
        )

        guarded_statements = (
            ("DELETE FROM objects WHERE object_id = 'project-1'", "cannot be deleted"),
            (
                "DELETE FROM object_revisions WHERE revision_id = 'revision-1'",
                "cannot be deleted",
            ),
            (
                "DELETE FROM projects WHERE revision_id = 'revision-1'",
                "cannot be deleted",
            ),
            (
                "UPDATE audit_events SET action = 'overwritten' "
                "WHERE event_id = 'event-1'",
                "append-only",
            ),
            (
                "DELETE FROM audit_events WHERE event_id = 'event-1'",
                "append-only",
            ),
        )
        for statement, message in guarded_statements:
            with self.subTest(statement=statement):
                with self.assertRaisesRegex(sqlite3.IntegrityError, message):
                    self.connection.execute(statement)

                self.assertEqual(1, self._count("objects"))
                self.assertEqual(1, self._count("object_revisions"))
                self.assertEqual(1, self._count("projects"))
                self.assertEqual(1, self._count("audit_events"))
                self.assertEqual(
                    "revision-1",
                    self.connection.execute(
                        "SELECT current_revision_id FROM objects "
                        "WHERE object_id = 'project-1'"
                    ).fetchone()[0],
                )
                self.assertEqual(
                    original_audit,
                    tuple(
                        self.connection.execute(
                            """
                            SELECT event_id, project_id, actor, action, result
                            FROM audit_events
                            WHERE event_id = 'event-1'
                            """
                        ).fetchone()
                    ),
                )
    def test_current_pointer_cannot_move_backwards(self) -> None:
        first = self._create_project()
        self.service.revise_project(
            actor_id="actor-human-1",
            object_id=first.object_id,
            expected_revision_id=first.revision_id,
            name="Mnemosyne MCP",
            description=None,
            active=True,
            source_type="human",
        )

        with self.assertRaisesRegex(sqlite3.IntegrityError, "advance by one"):
            self.connection.execute(
                "UPDATE objects SET current_revision_id = 'revision-1' "
                "WHERE object_id = 'project-1'"
            )

        self.assertEqual(
            "revision-2",
            self.connection.execute(
                "SELECT current_revision_id FROM objects WHERE object_id = 'project-1'"
            ).fetchone()[0],
        )

    def test_database_rejects_revision_for_a_different_current_object(self) -> None:
        self._create_project()

        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                """
                INSERT INTO objects (
                    object_id, project_id, object_type, created_at, created_by,
                    current_revision_id
                ) VALUES (
                    'project-2', NULL, 'project', '2026-08-23T12:30:00Z',
                    'actor-human-1', 'revision-1'
                )
                """
            )

    def test_actor_source_mismatch_is_rejected_before_any_write(self) -> None:
        with self.assertRaisesRegex(ValueError, "not allowed for actor_type"):
            self.service.create_project(
                actor_id="actor-human-1",
                name="Must not persist",
                source_type="ai",
            )

        self.assertEqual(0, self._count("objects"))
        self.assertEqual(0, self._count("object_revisions"))
        self.assertEqual(0, self._count("audit_events"))

    def _create_project(self):
        return self.service.create_project(
            actor_id="actor-human-1",
            name="Mnemosyne",
            description="Persistent AI workspace",
            source_type="human",
            source_ref="P0 foundation",
        )

    def _count(self, table: str) -> int:
        return int(self.connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
