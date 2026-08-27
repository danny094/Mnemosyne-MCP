CREATE TABLE actors (
    actor_id TEXT PRIMARY KEY,
    actor_type TEXT NOT NULL
        CHECK (actor_type IN ('human', 'ai_agent', 'system_service')),
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    external_subject TEXT,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE objects (
    object_id TEXT PRIMARY KEY,
    project_id TEXT,
    object_type TEXT NOT NULL CHECK (object_type = 'project'),
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL REFERENCES actors(actor_id) ON DELETE RESTRICT,
    current_revision_id TEXT NOT NULL,
    CHECK (object_type != 'project' OR project_id IS NULL),
    FOREIGN KEY (project_id) REFERENCES objects(object_id) ON DELETE RESTRICT,
    FOREIGN KEY (object_id, current_revision_id)
        REFERENCES object_revisions(object_id, revision_id)
        DEFERRABLE INITIALLY DEFERRED
) STRICT;

CREATE TABLE object_revisions (
    revision_id TEXT PRIMARY KEY,
    object_id TEXT NOT NULL REFERENCES objects(object_id) ON DELETE RESTRICT,
    revision_number INTEGER NOT NULL CHECK (revision_number >= 1),
    previous_revision_id TEXT,
    status TEXT NOT NULL
        CHECK (status IN ('active', 'draft', 'archived', 'deleted')),
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL REFERENCES actors(actor_id) ON DELETE RESTRICT,
    source_type TEXT NOT NULL
        CHECK (source_type IN ('ai', 'human', 'system', 'import')),
    source_ref TEXT,
    confidence TEXT NOT NULL
        CHECK (confidence IN ('low', 'medium', 'high')),
    content_hash TEXT NOT NULL
        CHECK (length(content_hash) = 64 AND content_hash NOT GLOB '*[^0-9a-f]*'),
    visibility TEXT NOT NULL DEFAULT 'project'
        CHECK (visibility IN ('private', 'project', 'public')),
    UNIQUE (object_id, revision_number),
    UNIQUE (object_id, revision_id),
    CHECK (
        (revision_number = 1 AND previous_revision_id IS NULL)
        OR (revision_number > 1 AND previous_revision_id IS NOT NULL)
    ),
    FOREIGN KEY (object_id, previous_revision_id)
        REFERENCES object_revisions(object_id, revision_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE projects (
    revision_id TEXT PRIMARY KEY
        REFERENCES object_revisions(revision_id) ON DELETE RESTRICT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    description TEXT,
    active INTEGER NOT NULL CHECK (active IN (0, 1))
) STRICT;

CREATE TABLE audit_events (
    event_id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES objects(object_id) ON DELETE RESTRICT,
    session_id TEXT,
    actor TEXT NOT NULL REFERENCES actors(actor_id) ON DELETE RESTRICT,
    action TEXT NOT NULL CHECK (length(trim(action)) > 0),
    target_type TEXT NOT NULL CHECK (length(trim(target_type)) > 0),
    target_id TEXT,
    expected_revision_id TEXT,
    result TEXT NOT NULL CHECK (result IN ('allowed', 'denied')),
    error_code TEXT,
    created_at TEXT NOT NULL,
    CHECK (
        (result = 'allowed' AND error_code IS NULL)
        OR (result = 'denied' AND error_code IS NOT NULL)
    )
) STRICT;

CREATE INDEX objects_project_type_idx ON objects(project_id, object_type);
CREATE INDEX objects_current_revision_idx ON objects(current_revision_id);
CREATE INDEX object_revisions_object_number_idx
    ON object_revisions(object_id, revision_number);
CREATE INDEX object_revisions_content_hash_idx ON object_revisions(content_hash);
CREATE INDEX object_revisions_status_idx ON object_revisions(status);
CREATE INDEX object_revisions_created_at_idx ON object_revisions(created_at);
CREATE INDEX audit_events_project_created_at_idx
    ON audit_events(project_id, created_at);

CREATE TRIGGER object_revisions_require_current_predecessor
BEFORE INSERT ON object_revisions
WHEN NEW.revision_number > 1
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1
        FROM objects
        WHERE object_id = NEW.object_id
          AND current_revision_id = NEW.previous_revision_id
    ) THEN RAISE(ABORT, 'previous revision is not current') END;
END;

CREATE TRIGGER objects_identity_immutable
BEFORE UPDATE ON objects
WHEN NEW.object_id IS NOT OLD.object_id
  OR NEW.project_id IS NOT OLD.project_id
  OR NEW.object_type IS NOT OLD.object_type
  OR NEW.created_at IS NOT OLD.created_at
  OR NEW.created_by IS NOT OLD.created_by
BEGIN
    SELECT RAISE(ABORT, 'object identity is immutable');
END;

CREATE TRIGGER objects_current_revision_advances
BEFORE UPDATE OF current_revision_id ON objects
WHEN NEW.current_revision_id IS NOT OLD.current_revision_id
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1
        FROM object_revisions AS next_revision
        JOIN object_revisions AS previous_revision
          ON previous_revision.revision_id = OLD.current_revision_id
         AND previous_revision.object_id = OLD.object_id
        WHERE next_revision.revision_id = NEW.current_revision_id
          AND next_revision.object_id = OLD.object_id
          AND next_revision.previous_revision_id = OLD.current_revision_id
          AND next_revision.revision_number = previous_revision.revision_number + 1
    ) THEN RAISE(ABORT, 'current revision must advance by one') END;
END;

CREATE TRIGGER objects_cannot_be_deleted
BEFORE DELETE ON objects
BEGIN
    SELECT RAISE(ABORT, 'objects cannot be deleted');
END;

CREATE TRIGGER object_revisions_immutable_update
BEFORE UPDATE ON object_revisions
BEGIN
    SELECT RAISE(ABORT, 'object revisions are immutable');
END;

CREATE TRIGGER object_revisions_immutable_delete
BEFORE DELETE ON object_revisions
BEGIN
    SELECT RAISE(ABORT, 'object revisions cannot be deleted');
END;

CREATE TRIGGER projects_immutable_update
BEFORE UPDATE ON projects
BEGIN
    SELECT RAISE(ABORT, 'typed revision data is immutable');
END;

CREATE TRIGGER projects_immutable_delete
BEFORE DELETE ON projects
BEGIN
    SELECT RAISE(ABORT, 'typed revision data cannot be deleted');
END;

CREATE TRIGGER audit_events_append_only_update
BEFORE UPDATE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit events are append-only');
END;

CREATE TRIGGER audit_events_append_only_delete
BEFORE DELETE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit events are append-only');
END;
