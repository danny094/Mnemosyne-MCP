---
title: Mnemosyne SQLite Runtime
tags: [database, sqlite, docker, backup, restore]
created: 2026-07-30
updated: 2026-08-27
status: verbindliche Zielvorgabe für Version 1
---

# SQLite Runtime

← [Zurück zum README](../../README.md)

Dieses Dokument definiert die Betriebsregeln der geplanten SQLite-Datenbank.
Das logische Datenmodell steht in [Database Schema](DATABASE_SCHEMA.md).

Implementierungsstand: Der P0-S1-Spike setzt die Connection-PRAGMAs,
Schemaversionierung und atomaren Revisions-Write für eine isolierte lokale
Testdatenbank um. Docker, Parallelitäts-Retries, Backup und Restore bleiben
geplant. Der Slice P0-S1-R1 ist unabhängig verifiziert; die übrigen Runtime-
und P0-Gates bleiben offen.

## Ziel

SQLite läuft ausschließlich im Mnemosyne-Docker-Deployment und speichert seine
Dateien in einem persistenten Volume.

Die Datenbankdatei:

- liegt nicht im Container-Image
- wird nicht in Git eingecheckt
- wird nicht über einen normalen Datei-Copy während aktiver Writes gesichert
- enthält keine absichtlich gespeicherten Secrets

## Verbindliche Connection-Einstellungen

Jede Datenbankverbindung aktiviert:

```sql
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA synchronous = FULL;
PRAGMA busy_timeout = 5000;
```

`busy_timeout = 5000` ist der Startwert für P0. Er wird erst nach einem
reproduzierbaren Parallelitäts-Test verändert.

Die Anwendung prüft beim Start, ob die wirksamen Werte den erwarteten
Einstellungen entsprechen. Ein nicht aktiviertes `foreign_keys` ist ein
Startfehler.

## Write-Koordination

SQLite besitzt genau einen gleichzeitigen Writer. Mnemosyne serialisiert
schreibende Transaktionen in der Anwendung.

Für einen Write gilt:

1. Verbindung öffnen und PRAGMAs prüfen.
2. Eingabe, Identität und Projektberechtigung prüfen.
3. `BEGIN IMMEDIATE` starten.
4. `expected_revision_id` und fachliche Invarianten innerhalb der Transaktion
   prüfen.
5. Revision, typisierte Daten, Relationen und Audit Event schreiben.
6. `current_revision_id` aktualisieren.
7. Transaktion committen.

Bei `SQLITE_BUSY`, Constraint-Fehlern oder Anwendungsfehlern wird die gesamte
Transaktion zurückgerollt. Automatische Retries sind auf **maximal 3 Versuche**
begrenzt mit exponentiellem Backoff (50 ms → 100 ms → 200 ms). Nach dem
dritten Fehlversuch wird ein `REVISION_CONFLICT` an den Client zurückgegeben.
Ein Retry darf keine zweite Revision oder doppeltes Audit Event erzeugen.

Eine vor der fachlichen Transaktion abgelehnte Aktion wird in einer getrennten,
minimalen Audit-Transaktion ohne vertrauliche Payload protokolliert.

Schlägt die Audit-Transaktion selbst fehl (z. B. DB-Busy nach allen Retries),
wird der Fehler als kritisches Ereignis im App-Log geschrieben. Der Client
bekommt einen `INTERNAL_ERROR`-Fehlercode. Kein MCP-Erfolg darf ohne
erfolgreiches Audit-Event committed werden.

## Parallelität

P0 muss mindestens beweisen:

- parallele Reads blockieren einen gültigen Write nicht dauerhaft
- zwei Writes mit derselben `expected_revision_id` können nicht beide
  erfolgreich sein
- der Verlierer erhält einen strukturierten Versionskonflikt
- ein Retry erzeugt keine doppelte Revision oder doppeltes Audit Event

Horizontale Mehr-Writer-Skalierung ist kein Ziel von Version 1.

### TOCTOU: Mitgliedschafts-Widerruf

Die Projektberechtigung wird in Schritt 2 (vor `BEGIN IMMEDIATE`) geprüft.
Ein paralleler Widerruf der Mitgliedschaft (`project_memberships.revoked_at`
gesetzt) zwischen Auth-Check und Write-Transaktion ist ein akzeptiertes
Restrisiko in Version 1. Eine erneute Mitgliedschaftsprüfung innerhalb der
Write-Transaktion (z. B. via `SELECT … FOR UPDATE` auf die Membership-Zeile)
bleibt als spätere Härtung vorgemerkt.

## Migrationen

- Jede Schemaänderung besitzt eine nummerierte Migration.
- Die aktuelle Schemaversion wird über `PRAGMA user_version` geführt.
- Migrationen laufen vor Freigabe gegen eine leere Datenbank und eine Kopie des
  vorherigen Schemas.
- Vor einer nicht trivialen Migration wird ein Backup erzeugt.
- Eine fehlgeschlagene Migration darf keinen teilweise migrierten Zustand
  hinterlassen.
- Anwendung und Schema prüfen beim Start ihre unterstützten Versionen.

## Backup

Ein Online-Backup verwendet die SQLite Backup API oder ein nachweislich
äquivalentes konsistentes Verfahren. Ein einfacher Datei-Copy einer aktiven
WAL-Datenbank ist nicht ausreichend.

Zu jedem Backup gehören:

- `backup_id`
- Zeitpunkt
- Projekt beziehungsweise Workspace
- Schemaversion
- Hash
- Speicherort
- Auslöser
- Prüfergebnis

Das Backup-Ziel liegt außerhalb des aktiven Datenbank-Volumes.

## Restore

Ein Backup gilt erst als verwendbar, wenn ein Restore-Test erfolgreich war:

1. Restore in ein getrenntes temporäres Ziel.
2. `PRAGMA integrity_check`.
3. `PRAGMA foreign_key_check`.
4. Schemaversion prüfen.
5. Objektrevisionen und aktuelle Zeiger prüfen.
6. Snapshot-Manifest und Hashes prüfen, soweit vorhanden.
7. einen repräsentativen Read über die Anwendung ausführen.

Der Test verändert nicht die produktive Datenbank.

## Snapshots

Ein Snapshot ist ein fachliches Manifest eines Projektzustands. Er enthält die
aktuellen `revision_id`-Werte und zugehörige Hashes.

Ein Snapshot:

- ersetzt kein Backup
- ersetzt keine Objektrevision
- beweist ohne Restore-Test keine Wiederherstellbarkeit

## Docker-Volume

- Der Container läuft mit festgelegter nicht privilegierter UID/GID.
- Datenbank, WAL- und SHM-Datei besitzen passende restriktive Rechte.
- Das Volume wird beim Container-Neustart nicht neu initialisiert, wenn bereits
  eine gültige Datenbank existiert.
- Initialisierung und Migration sind getrennte, idempotente Schritte.
- Ein fehlendes oder nicht beschreibbares Volume führt zu einem sichtbaren
  Startfehler.

## Integritätsprüfungen

Regelmäßig und nach Restore beziehungsweise Migration:

```sql
PRAGMA integrity_check;
PRAGMA foreign_key_check;
```

Zusätzlich prüft Mnemosyne:

- jeder aktuelle Revisionszeiger gehört zum selben Objekt
- Revisionsnummern sind eindeutig und lückenfrei
- Vorgängerrevisionen gehören zum selben Objekt
- typisierte Revisionsdaten existieren
- Snapshot-Hashes stimmen mit dem Manifest überein

## Verschlüsselung und Secrets

SQLite bietet in der vorgesehenen Standardkonfiguration keine eingebaute
Verschlüsselung der Datenbankdatei.

Version 1 schützt das lokale Volume über Host- und Dateirechte. Secrets,
Zugangstoken und private Schlüssel dürfen nicht als Wissensobjekte gespeichert
werden. Verschlüsselung ruhender Daten benötigt vor Mehrbenutzer- oder
Cloud-Betrieb eine separate Entscheidung.

## Akzeptanznachweise

- Neustart mit erhaltenem Volume
- Parallelitäts- und Versionskonflikttest
- vollständiger Transaktions-Rollback
- Migration von der Vorgängerversion
- Online-Backup
- Restore in getrenntes Ziel
- Integritäts- und Fremdschlüsselprüfung
- Fehler bei unzulässigen Runtime-Einstellungen

## Verhältnis zu anderen Dokumenten

- [Database Architecture](DATABASE_ARCHITECTURE.md) — Datenbankverantwortung
- [Database Schema](DATABASE_SCHEMA.md) — logisches Schema
- [Access Control](../security/ACCESS_CONTROL.md) — Autorisierung vor Writes
