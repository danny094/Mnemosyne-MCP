# DATABASE_SCHEMA.md

Version: 0.4

Status: Logisches Zielschema; P0-Kernteil in Umsetzung, Gesamtschema noch nicht implementiert

← [Zurück zum README](../../README.md)

---

Betriebsparameter: siehe [SQLite Runtime](SQLITE_RUNTIME.md).

Berechtigungsmodell: siehe [Access Control](../security/ACCESS_CONTROL.md).

---

## Implementierungsstand

Die Migration
`src/mnemosyne/migrations/0001_workspace_foundation.sql` implementiert als
ersten P0-Slice ausschließlich `actors`, `objects`, `object_revisions`,
`projects` und `audit_events`. Dieser Teil ist als P0-S1-R1 unabhängig
verifiziert. Alle weiteren Tabellen und das Gesamtschema bleiben Zielvorgabe.

---

# Übersicht

Die Datenbank besteht aus folgenden Modulen:

* Core
* Knowledge
* Projects
* Git Mirror
* Memory
* Relations
* Backups
* System

Das Schema trennt dauerhaft identifizierbare Wissensobjekte von ihren
unveränderlichen Revisionen.

---

# Identitäts- und Versionsmodell

## Grundregel

Ein Wissensobjekt besitzt genau eine dauerhafte `object_id`.

Jeder konkrete historische Zustand dieses Objekts besitzt:

* eine global eindeutige `revision_id`
* dieselbe `object_id`
* eine fortlaufende `revision_number`
* optional die `previous_revision_id` des direkten Vorgängers

Beispiel:

```text
object_id = decision-41

revision 1
revision_id = rev-a

revision 2
revision_id = rev-b
previous_revision_id = rev-a

revision 3
revision_id = rev-c
previous_revision_id = rev-b
```

`revision_id` ist der Primärschlüssel einer Revision. Die Kombination aus
`object_id` und `revision_number` ist zusätzlich eindeutig.

## Tabellenkategorien

Nicht jede Tabelle erhält dieselben allgemeinen Felder.

* `objects` enthält die dauerhafte Identität und den aktuellen Revisionszeiger.
* `object_revisions` enthält die gemeinsamen unveränderlichen
  Revisionsmetadaten.
* Typisierte Wissenstabellen enthalten die fachlichen Daten einer Revision und
  verwenden `revision_id` als Primär- und Fremdschlüssel.
* Git-Spiegel, Backups, Snapshots, Sessions und Audit Events verwenden eigene
  stabile Schlüssel entsprechend ihrer Verantwortung.

## Schreibregel

Eine fachliche Änderung wird in einer Transaktion ausgeführt.
Die Prüfungen teilen sich in transaktionsunabhängige Vorprüfungen und
zustandsabhängige Prüfungen innerhalb derselben Transaktion:

1. Verbindung öffnen und PRAGMAs prüfen.
2. Eingabe, Identität und Projektberechtigung prüfen (vor Transaktion).
3. `BEGIN IMMEDIATE` starten.
4. `expected_revision_id` gegen `objects.current_revision_id` prüfen
   (innerhalb der Transaktion, gegen Race Conditions).
5. Neue Zeile in `object_revisions` einfügen.
6. Typisierte Revisionsdaten einfügen.
7. Erforderliche Relationen und Audit Event einfügen.
8. `objects.current_revision_id` atomar auf die neue Revision setzen.
9. Transaktion committen.

Stimmt `expected_revision_id` nicht mit `current_revision_id` überein, wird der
Write als Versionskonflikt abgelehnt. Es findet kein automatisches Überschreiben
oder Zusammenführen statt.

Beim Anlegen eines neuen Objekts ist `expected_revision_id` leer und
`revision_number` beginnt bei 1.

---

# Core-Tabellen

## objects

Dauerhafte Identität aller versionierten Wissensobjekte.

Felder:

* `object_id` — UUID, Primärschlüssel
* `project_id` — optionale Referenz auf das Projektobjekt
* `object_type` — Typ der zugehörigen Fachtabelle
* `created_at`
* `created_by`
* `current_revision_id` — aktuelle Revision desselben Objekts

Regeln:

* `object_id` wird nie wiederverwendet.
* `object_type` ändert sich nicht still.
* `project_id` ist nullable ausschließlich für Projektwurzelobjekte
  (`object_type = project`). Alle anderen Objekte besitzen ein
  `project_id`, das auf ein existierendes Projektwurzelobjekt verweist.
* Ein Projektwurzelobjekt ist definiert durch: `object_type = project`
  UND `project_id IS NULL`. DB-Constraint stellt dies sicher.
* `current_revision_id` darf beim Anlegen innerhalb derselben Transaktion kurz
  leer sein.
* Nach erfolgreichem Abschluss verweist `current_revision_id` immer auf eine
  Revision mit derselben `object_id`.

## object_revisions

Gemeinsame Metadaten jedes historischen Zustands.

Felder:

* `revision_id` — UUID, Primärschlüssel
* `object_id` — Fremdschlüssel auf `objects.object_id`
* `revision_number` — positive, pro Objekt fortlaufende Ganzzahl
* `previous_revision_id` — nullable, direkte Vorgängerrevision desselben Objekts
* `status`
* `created_at`
* `created_by`
* `source_type`
* `source_ref`
* `confidence`
* `content_hash`
* `visibility`

Fehlende `parent_object_id`: strukturelle Hierarchie wird ausschließlich über
die `relations`-Tabelle abgebildet (`relation_type = parent_of`). Eine zweite
Relationsautorität ist nicht zulässig.

Constraints:

* `UNIQUE(object_id, revision_number)`
* `UNIQUE(object_id, revision_id)`
* `CHECK(revision_number >= 1)`
* Revision 1 besitzt keine `previous_revision_id`.
* Revision n > 1 verweist auf die zuvor aktuelle Revision desselben Objekts.
* `content_hash` wird aus einer kanonischen Darstellung der
  Revisionsmetadaten und typisierten Nutzdaten gebildet.

---

# Typisierte Wissenstabellen

Jede der folgenden Tabellen erweitert genau eine `object_revisions`-Zeile.
`revision_id` ist jeweils Primärschlüssel und Fremdschlüssel auf
`object_revisions.revision_id`.

Die Projektzuordnung wird nicht in jeder Fachtabelle wiederholt. Sie wird über
`objects.project_id` bestimmt.

## projects

Versionierte Projektmetadaten.

Felder:

* `revision_id`
* `name`
* `description`
* `active`

Das Projekt selbst ist ein Objekt mit `object_type = project`. Bei einem
Projektobjekt ist `objects.project_id` leer. Projektbezogene Objekte verweisen
mit `objects.project_id` auf dessen `object_id`.

## project_state

Einzige Autorität für den aktuellen operativen Zustand eines Projekts.

Felder:

* `revision_id`
* `current_task_object_id`
* `current_goal_object_id`
* `current_sprint_object_id`
* `current_branch`

Jedes Projekt besitzt genau ein `project_state`-Objekt. Memory- und
Markdown-Ansichten lesen diese Revision und speichern keine zweite Kopie dieser
Zeiger.

## tasks

Projektaufgaben.

Felder:

* `revision_id`
* `title`
* `description`
* `priority`
* `task_status`
* `assigned_ai`
* `due_at`
* `completed_at`

## decisions

Architektur- und Projektentscheidungen.

Felder:

* `revision_id`
* `title`
* `description`
* `reason`
* `decision_status`
* `supersedes_object_id`

Confidence, Herkunft und Ersteller liegen in `object_revisions`.

## facts

Gesicherte Informationen.

Felder:

* `revision_id`
* `statement`

## ideas

Noch nicht bestätigte Ideen.

Felder:

* `revision_id`
* `title`
* `description`

## hypotheses

Vermutungen, die nicht als Fakten behandelt werden.

Felder:

* `revision_id`
* `statement`
* `validation_status`

## questions

Offene oder beantwortete Fragen.

Felder:

* `revision_id`
* `question`
* `answer`
* `answered_by_object_id`

## notes

Freie Projektnotizen.

Felder:

* `revision_id`
* `title`
* `content`

## classes

Versionierter Codeindex für Klassen.

Felder:

* `revision_id`
* `class_name`
* `file_path`
* `namespace`
* `methods`
* `description`

## api

Versionierte API-Übersicht.

Felder:

* `revision_id`
* `name`
* `description`
* `contract`

## bugs

Versionierte Fehlerverwaltung.

Felder:

* `revision_id`
* `title`
* `description`
* `severity`
* `bug_status`

## tests

Versionierte Testbeschreibung und Zuordnung.

Felder:

* `revision_id`
* `name`
* `test_type`
* `file_path`
* `description`

## documentation

Versionierte Dokumentationsobjekte.

Felder:

* `revision_id`
* `title`
* `path`
* `content`
* `documentation_type`

## memory

Versionierte Einträge des persistenten Projektgedächtnisses.

Mögliche Arten:

* Recent Changes
* Known Problems
* Recommendations
* Session Summary

Felder:

* `revision_id`
* `memory_type`
* `title`
* `content`

Ein Memory-Eintrag ist eine gezielte Zusammenfassung oder ein Wissensobjekt,
kein vollständiger Chatverlauf.

## ai_notes

Versionierte AI-Notizen.

Mögliche Typen:

* Finding
* Summary
* Recommendation
* Hypothesis
* Observation

Felder:

* `revision_id`
* `note_type`
* `summary`

AI-Notizen sind nicht automatisch Fakten. Gespeichert werden strukturierte
Zusammenfassungen und Ergebnisse, keine vollständigen internen
Gedankengänge.

---

# Git-Mirror-Tabellen

Mnemosyne spiegelt Git und GitHub. Externe Identitäten bleiben erhalten.

## repositories

Felder:

* `repository_id` — UUID, Primärschlüssel
* `project_id`
* `provider`
* `external_repository_id`
* `url`
* `default_branch`
* `created_at`
* `updated_at`

`UNIQUE(provider, external_repository_id)`

## commits

Commits sind über Repository und Commit-Hash eindeutig.

Felder:

* `commit_id` — UUID, Primärschlüssel
* `repository_id`
* `commit_hash`
* `branch`
* `author`
* `committed_at`
* `message`
* `external_commit_id`

`UNIQUE(repository_id, commit_hash)`

## commit_files

Dateien eines Commits.

Felder:

* `commit_file_id`
* `commit_id`
* `file_path`
* `change_type`
* `content_hash`

## issues

GitHub-Issues mit stabiler externer Identität.

## pull_requests

GitHub-Pull-Requests mit stabiler externer Identität.

---

# Relations

## relations

Beziehungen zwischen Wissensobjekten oder konkreten Revisionen.

Felder:

* `relation_id` — UUID, Primärschlüssel
* `from_object_id`
* `to_object_id`
* `from_revision_id` — nullable
* `to_revision_id` — nullable
* `relation_type`
* `confidence`
* `created_at`
* `created_by`
* `status`
* `supersedes_relation_id` — nullable

Regeln:

* Objektbeziehungen verwenden `from_object_id` und `to_object_id`.
* Revisionsgenaue Belege ergänzen `from_revision_id` und/oder
  `to_revision_id`.
* Eine angegebene Revision muss zum jeweiligen Objekt gehören.
* Bestehende Relationen werden nicht still umgedeutet. Eine Änderung erzeugt
  eine neue Relation und kann auf den Vorgänger verweisen.

---

# Betriebs- und Systemtabellen

## actors

Identitäten von Menschen, Agenten und Systemdiensten.

Felder:

* `actor_id`
* `actor_type`
* `display_name`
* `external_subject`
* `active`
* `created_at`

Anonyme Akteure dürfen in Version 1 keine Workspace-Daten verändern.

## project_memberships

Projektgebundene Rollenzuweisung.

Felder:

* `membership_id`
* `project_id`
* `actor_id`
* `role`
* `created_at`
* `created_by`
* `revoked_at`

Erlaubte Rollen in Version 1:

* `reader`
* `contributor`
* `maintainer`
* `owner`

Ein partieller Unique-Index auf `(project_id, actor_id)` gilt für aktive
Mitgliedschaften mit `revoked_at IS NULL`.

## ai_sessions

Informationen über vergangene KI-Sitzungen.

Felder:

* `session_id`
* `project_id`
* `model`
* `started_at`
* `ended_at`
* `token_usage`
* `summary`

## backups

Workspace-Backups.

Felder:

* `backup_id`
* `project_id`
* `created_at`
* `trigger`
* `content_hash`
* `storage_location`
* `description`
* `restore_verified_at`

## snapshots

Vollständige, nachvollziehbare Projektstände.

Felder:

* `snapshot_id`
* `project_id`
* `created_at`
* `database_hash`
* `workspace_hash`
* `commit_hash`
* `manifest`

Das Snapshot-Manifest enthält die zu diesem Stand aktuellen `revision_id`-Werte.

## audit_events

Append-only Audit-Event-Log aller MCP-Aktionen.

Felder:

* `event_id`
* `project_id`
* `session_id`
* `actor`
* `action`
* `target_type`
* `target_id`
* `expected_revision_id` — nullable
* `result`
* `error_code` — nullable
* `created_at`

Audit Events werden nicht aktualisiert oder gelöscht. Sie dienen Audit und
Betrieb, nicht der Rekonstruktion des fachlichen Zustands. Mnemosyne verwendet
in Version 1 kein Event Sourcing.

---

# Indizes

Mindestens vorgesehen:

* `objects(project_id, object_type)`
* `objects(current_revision_id)`
* partieller Unique-Index auf `objects(project_id)` für
  `object_type = project_state`
* `object_revisions(object_id, revision_number)`
* `object_revisions(content_hash)`
* `object_revisions(status)`
* `object_revisions(created_at)`
* `relations(from_object_id, relation_type)`
* `relations(to_object_id, relation_type)`
* `commits(repository_id, commit_hash)`
* `audit_events(project_id, created_at)`
* `project_memberships(project_id, actor_id)`

Weitere Indizes werden anhand realer Abfragen ergänzt, nicht vorsorglich ohne
Query-Nachweis.

---

# Fremdschlüssel

Zentrale Fremdschlüssel:

* `object_revisions.object_id` → `objects.object_id`
* `objects.current_revision_id` → `object_revisions.revision_id`
* `object_revisions.previous_revision_id` →
  `object_revisions.revision_id`
* typisierte Tabellen `revision_id` → `object_revisions.revision_id`
* `objects.project_id` → Projekt-`objects.object_id`
* Relations-Objektfelder → `objects.object_id`
* Relations-Revisionsfelder → `object_revisions.revision_id`
* Git-Mirror-Tabellen → jeweilige Repository- oder Commit-Identität
* `project_memberships.actor_id` → `actors.actor_id`

Die Anwendung und Datenbank-Constraints müssen zusätzlich sicherstellen, dass
`current_revision_id`, `previous_revision_id` und revisionsgenaue Relationen
zum angegebenen `object_id` gehören.

Für `project_state` muss der partielle Unique-Index sicherstellen, dass pro
Projekt höchstens ein solches Objekt existiert. Referenzen auf aktuelle
Aufgabe, Ziel und Sprint müssen zum selben Projekt gehören.

---

# Versionierung

Fachliche Inhalte einer vorhandenen Revision werden nicht aktualisiert.

Eine Änderung erzeugt:

* neue `revision_id`
* gleiche `object_id`
* `revision_number + 1`
* `previous_revision_id = bisherige current_revision_id`
* neuen `content_hash`
* atomare Aktualisierung von `objects.current_revision_id`

Der einzige regulär veränderliche Teil der Objektidentität ist der
`current_revision_id`-Zeiger. Historische Revisionen und ihre typisierten
Nutzdaten bleiben unverändert.

Ein Snapshot ist kein Ersatz für eine Objekt-Revision.

---

# Löschregeln

Physisches Löschen ist im normalen Anwendungs- und MCP-Pfad deaktiviert.

Archivieren oder logisches Löschen erzeugt eine neue Revision mit:

* `status = archived`

oder

* `status = deleted`

Die vorherigen Revisionen bleiben nachvollziehbar.

Erreichbare Statuswerte in den frühen Phasen (P0 bis P3): `active`, `draft`,
`archived`. Der Wert `deleted` ist reserviert und in P0–P3 nicht über
normale MCP-Tools erreichbar. `object_archive` setzt `archived`; für
`deleted` wird ein eigenes `object_delete`-Tool mit getrennter Capability
später eingeführt.

---

# Kontrollierte Werte

Jeder kontrollierte Wert hat eine kanonische Quelle, erlaubte Werte und eine
DB-Durchsetzung. Erweiterungen erfordern eine Schema-Migration und
Aktualisierung dieses Dokuments.

## Statuswerte (`object_revisions.status`)

- `active` — Objekt ist im normalen Lese- und Schreibpfad
- `draft` — Revision ist vorläufig, noch nicht final
- `archived` — logisch archiviert; von `object_list` ausgeschlossen, über
  `object_get`/`object_history` auffindbar
- `deleted` — logisch gelöscht (reserviert, in P0–P3 nicht erreichbar)

DB: `CHECK(status IN ('active', 'draft', 'archived', 'deleted'))`

## `source_type`

- `ai` — von einem AI-Agenten erstellt oder bestätigt
- `human` — von einem menschlichen Akteur erstellt oder bestätigt
- `system` — automatisierter Systemdienst (Import, Cron, Projektion)
- `import` — aus externer Quelle importiert (Git-Spiegel, Markdown-Import)

Der Server erzwingt `source_type` basierend auf `actor_type`:
`human` → darf nur `human` setzen; `ai_agent` → nur `ai`;
`system_service` → `system` oder `import`.

DB: `CHECK(source_type IN ('ai', 'human', 'system', 'import'))`

## `confidence`

- `low` — ungeprüfte AI-Vermutung oder erste Schätzung
- `medium` — plausibel, teilweise belegt
- `high` — durch Quelle, Test oder menschliche Prüfung bestätigt

DB: `CHECK(confidence IN ('low', 'medium', 'high'))`

## `visibility`

- `private` — nur für den Ersteller und owner sichtbar
- `project` — für alle Projektmitglieder sichtbar (Default)
- `public` — projektübergreifend sichtbar (erst nach Cross-Project-Vertrag
  nutzbar)

DB: `CHECK(visibility IN ('private', 'project', 'public'))`

## `actor_type`

- `human` — menschlicher Akteur
- `ai_agent` — KI-Agent oder LLM-gestützter Client
- `system_service` — automatisierter Systemdienst

DB: `CHECK(actor_type IN ('human', 'ai_agent', 'system_service'))`

## `object_type`

Kanonische Liste. Projekt und `project_state` sind nicht über den generischen
Objekt-Create-Pfad anlegbar. Die Datenbank erzwingt die Zuordnung über
Fremdschlüssel auf die jeweilige Fachtabelle.

## `relation_type`

Kontrolliertes Vokabular:
`depends_on`, `resolves`, `implements`, `relates_to`, `supersedes`, `became`,
`parent_of`

## Rollen

`reader`, `contributor`, `maintainer`, `owner` (siehe
[Access Control](../security/ACCESS_CONTROL.md)).

## Capabilities

Siehe [Access Control](../security/ACCESS_CONTROL.md) Capability-Matrix.

## Audit-Ergebnis (`audit_events.result`)

- `allowed` — Aktion erfolgreich autorisiert und ausgeführt
- `denied` — Aktion abgelehnt

DB: `CHECK(result IN ('allowed', 'denied'))`

## Fehlercodes

Transport- und Anwendungsfehlercodes sind keine Datenbankwerte. Die
Anwendungsschicht bildet Constraint- und Fachfehler auf strukturierte Fehler
ab.

## Erweiterungsregel

Jeder neue Wert benötigt:
1. Schema-Migration mit DB-Constraint-Update
2. Aktualisierung dieser kanonischen Werteliste
3. Aktualisierung des MCP Tool-Contracts (falls MCP-Tool betroffen)
4. Audit-Nachweis, dass kein bestehender Wert still umgedeutet wird

---

# Zukunft

Geplant:

* Embeddings
* Vektorsuche
* Mehrbenutzer
* Workspace Sharing
* Cloud Sync
* validierter Markdown-Import mit Vorschau
