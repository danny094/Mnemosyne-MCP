---
title: Mnemosyne Access Control
tags: [security, permissions, roles, mcp]
created: 2026-07-30
updated: 2026-08-07
status: verbindliche Zielvorgabe für Version 1
---

# Access Control

← [Zurück zum README](../../README.md)

Dieses Dokument definiert die minimale Zugriffskontrolle für Version 1.
Mnemosyne benötigt kein umfassendes Enterprise-Rechtesystem, aber jeder
schreibende Zugriff muss einem Akteur, einem Projekt und einer ausdrücklich
erlaubten Capability zugeordnet sein.

## Grundprinzipien

- Default ist `deny`.
- Anonyme Akteure dürfen keine Workspace-Daten verändern.
- Berechtigungen gelten immer innerhalb eines konkreten Projekts.
- Ein Rollenname allein autorisiert keine Aktion; maßgeblich ist die daraus
  abgeleitete Capability.
- Ein MCP-Tool deklariert genau, welche Capability es benötigt.
- Berechtigungen umgehen weder Validierung noch Versionsprüfung.
- Jede erlaubte und abgelehnte MCP-Aktion erzeugt ein Audit Event.
- Auch ein `owner` darf historische Revisionen nicht still verändern.

## Akteure

Ein Akteur ist:

- ein Mensch
- ein AI-Agent
- ein lokaler Systemdienst

Jeder Akteur besitzt eine stabile `actor_id`. Eine Sitzung verweist auf diesen
Akteur. Anzeigenamen oder Modellnamen ersetzen die Identität nicht.

## Rollen

Version 1 verwendet vier projektgebundene Rollen:

### reader

Darf Projektwissen und zulässige historische Revisionen lesen.

### contributor

Darf neue Wissensobjekte anlegen und bestehende Objekte über den regulären
Revisionspfad fortschreiben.

### maintainer

Darf zusätzlich Projektzustand, Relationen, Archive, externe Importe,
Projektionen, Snapshots und Backups verwalten.

### owner

Darf zusätzlich Mitgliedschaften verwalten sowie besonders geschützte
Restore-, Redaction- und Hard-Delete-Verfahren autorisieren.

`owner` bedeutet nicht, dass Datenbank-Constraints oder Auditierung umgangen
werden dürfen.

## Capabilities

| Capability | reader | contributor | maintainer | owner |
|---|:---:|:---:|:---:|:---:|
| `workspace.read` | ja | ja | ja | ja |
| `history.read` | ja | ja | ja | ja |
| `object.create` | nein | ja | ja | ja |
| `object.revise` | nein | ja | ja | ja |
| `relation.manage` | nein | nein | ja | ja |
| `project_state.update` | nein | nein | ja | ja |
| `object.archive` | nein | nein | ja | ja |
| `projection.generate` | nein | nein | ja | ja |
| `git.import` | nein | nein | ja | ja |
| `snapshot.create` | nein | nein | ja | ja |
| `backup.create` | nein | nein | ja | ja |
| `restore.execute` | nein | nein | nein | ja |
| `redaction.execute` | nein | nein | nein | ja |
| `hard_delete.execute` | nein | nein | nein | ja |
| `membership.manage` | nein | nein | nein | ja |

Eine spätere Version darf feinere Rollen ergänzen. Sie darf bestehende
Capabilities nicht still erweitern.

`object.revise` erlaubt keine geschützten Statuswechsel. Archivieren,
Wiederherstellen, Redaction und Hard Delete benötigen ihre jeweils eigene
Capability, auch wenn technisch dasselbe MCP-Tool verwendet würde.

## MCP-Vertrag

Jedes MCP-Tool deklariert:

- erforderliche Capability
- betroffene Projekt-ID
- Read- oder Write-Wirkung
- mögliche Seiteneffekte
- Audit-Event-Typ

Der Server prüft vor dem ersten fachlichen Zugriff:

1. Eingabeformat
2. Identität des Akteurs
3. aktive Projektmitgliedschaft
4. Rolle und erforderliche Capability
5. Projektgrenze aller referenzierten Objekte

Erst danach folgen fachliche Invarianten, Versionsprüfung und Transaktion.

## Projektgrenze

- Ein Objekt gehört über `objects.project_id` zu genau einem Projekt.
  **Ausnahme:** Projektwurzelobjekte (`object_type = project`) besitzen
  `project_id = NULL`. Sie sind das Projekt und gehören sich selbst.
- Eine Relation darf Projektgrenzen nur über einen später ausdrücklich
  definierten Cross-Project-Vertrag überschreiten.
- Version 1 blockiert Cross-Project-Relationen.
- Ein Akteur mit einer Rolle in Projekt A erhält dadurch keinen Zugriff auf
  Projekt B.
- **Discovery-Ausnahme:** `project_list` darf ohne `project_id` aufgerufen
  werden. Das Ergebnis wird server-seitig auf Projekte mit aktiver
  Mitgliedschaft des Akteurs gefiltert. Der zugehörige Audit Event trägt
  `project_id = NULL` und dokumentiert den globalen Discovery-Call.

## Restore, Redaction und Hard Delete

Diese Vorgänge sind kein normaler MCP-Schreibpfad.

Sie benötigen:

- Rolle `owner`
- ausdrückliche Aktion statt generischem Objekt-Update
- Backup- oder Restore-Punkt vor der Änderung, soweit technisch möglich
- Begründung
- vollständiges Audit Event
- nachgelagerte Integritätsprüfung

Redaction oder Hard Delete ist nur für zwingende Sicherheits-, Datenschutz-
oder Rechtsgründe vorgesehen.

## Audit-Anforderungen

Ein Audit Event enthält mindestens:

- `event_id` — UUID
- `actor` — Akteur (FK auf `actors.actor_id`)
- `project_id` — nullable (NULL bei Discovery-Calls)
- `session_id` — optionale AI-Session
- `action` — Tool-Name und Capability im Format `{tool_name}_{result}`
- `target_type` und `target_id` — betroffenes Objekt, Tabelle oder Projekt
- `expected_revision_id` — falls anwendbar
- `result` — `allowed` oder `denied`
- `error_code` — Fehlercode bei `denied`, nullable bei `allowed`
- `created_at` — Zeitpunkt

Audit Events enthalten keine Secrets und keine vollständigen vertraulichen
Payloads.

## Mindesttests

- anonymer Write wird abgelehnt
- `reader` kann nicht schreiben
- `contributor` kann keinen Projektzustand ändern
- `maintainer` kann kein Restore ausführen
- `owner` umgeht keine Versionsprüfung
- Zugriff auf ein fremdes Projekt wird abgelehnt
- abgelehnte Aktion erzeugt ein Audit Event ohne fachlichen Teilzustand
- Capability fehlt am Tool → Default-Block

## Verhältnis zu anderen Dokumenten

- [Architecture](../architecture/Architecture.md) — Systemgrenzen und Schreibpfad
- [Database Schema](../database/DATABASE_SCHEMA.md) — `actors`,
  `project_memberships` und Audit Events
