# DATABASE_ARCHITECTURE.md

# Mnemosyne Database Architecture

Version: 0.3

← [Zurück zum README](../../README.md)

---

# Ziel

Die Datenbank ist die kanonische Laufzeitquelle für interne
Mnemosyne-Workspace-Daten.

Sie speichert **nicht Chats**, sondern den vollständigen Wissens- und Projektzustand.

Generierte Markdown-Dateien dienen als menschenlesbare Ansichten. Normative
Governance-Dokumente bleiben Spezifikationen. Git und GitHub bleiben die
externe Autorität für ihre eigenen Daten; Mnemosyne speichert davon einen
Spiegel.

---

# Designprinzipien

* SQLite ist die kanonische Laufzeitquelle für interne Workspace-Daten.
* Markdown-Dateien werden in Version 1 ausschließlich aus SQL erzeugt.
* Jedes Wissensobjekt besitzt eine dauerhafte `object_id`.
* Jeder konkrete Zustand besitzt eine eindeutige `revision_id`.
* Keine Information wird still überschrieben.
* Jede Änderung ist nachvollziehbar.
* Jede Information besitzt eine Herkunft.
* Jede Information besitzt einen Zeitstempel.
* Jede Revision besitzt eine fortlaufende `revision_number`.

---

# Architektur

```text
Mnemosyne
│
├── Core
├── Knowledge
├── Projects
├── Git Mirror
├── Memory
├── Relations
├── Backups
└── System
```

---

# Core

Der Core trennt die dauerhafte Identität eines Wissensobjekts von seinen
unveränderlichen historischen Zuständen.

Ein Objekt besitzt:

* `object_id` als dauerhafte UUID
* Typ
* Projektzuordnung
* aktuelle `revision_id`
* Erstellungszeitpunkt

Eine Revision besitzt:

* `revision_id` als eindeutige UUID
* zugehörige `object_id`
* fortlaufende `revision_number`
* optionale `previous_revision_id`
* Status
* Ersteller
* Zeitstempel
* Herkunft
* Confidence
* Hash
* Parent
* Visibility

Beispiel:

```text
Object

object_id

type

current_revision_id

↓

Object Revision

revision_id

object_id

revision_number

previous_revision_id

created

created_by

status

hash

parent
```

`revision_id` ist global eindeutig. Zusätzlich ist die Kombination aus
`object_id` und `revision_number` eindeutig.

---

# Knowledge

Hier befindet sich das eigentliche Projektwissen.

Objekttypen:

* Fact
* Decision
* Idea
* Hypothesis
* Question
* Observation
* Lesson Learned
* Research

Beispiel:

Decision

* Titel
* Beschreibung
* Grund
* Status
* Confidence
* `revision_id`
* `revision_number`
* Supersedes

---

# Projects

Projektverwaltung.

Enthält:

* Projekte
* Roadmaps
* Sprints
* Milestones
* Aufgaben
* Dokumentationen
* Notizen

Der aktuelle Projektzustand wird ebenfalls hier verwaltet.

Jedes Projekt besitzt dafür genau ein versioniertes `project_state`-Objekt mit:

* aktueller Aufgabe
* aktuellem Ziel
* aktuellem Sprint
* aktuellem Branch

Memory-Ansichten leiten diese Werte daraus ab und speichern keine zweite Kopie.

---

# Git Mirror

Mnemosyne ersetzt Git nicht.

Mnemosyne spiegelt Git.

Gespeichert werden:

* Repository
* Branches
* Commits
* Commit History
* Commit Files
* Tags
* Releases
* Issues
* Pull Requests

Beispiel:

Commit

* Hash
* Branch
* Author
* Date
* Message
* GitHub ID
* Files Changed

---

# Memory

Das persistente Projektgedächtnis.

Stellt als abgeleiteten Kontext bereit:

* aktuelle Aufgabe und aktuelles Ziel aus `project_state`
* relevanten Projektstatus

Speichert als eigene Wissensobjekte beispielsweise:

* offene Fragen
* AI Notes
* Findings
* Empfehlungen
* bekannte Probleme
* Zusammenfassungen

Memory ersetzt den temporären Chatkontext nicht vollständig, sondern stellt den
dauerhaften, kuratierten Projektkontext bereit.

AI Notes speichern strukturierte Ergebnisse, keine vollständigen internen
Gedankengänge.

---

# Relations

Alle Wissensobjekte können miteinander verbunden werden.

Relationen besitzen:

* Quelle
* Ziel
* Relationstyp

Beispiele:

Decision
→ implements
→ Commit

Bug
→ fixed_by
→ Commit

Task
→ depends_on
→ Decision

Issue
→ relates_to
→ Architecture

Idea
→ became
→ Decision

Dadurch entsteht ein Wissensgraph innerhalb der SQL-Datenbank.

---

# Backups

Das Workspace-Memory darf niemals zerstört werden.

Jede Änderung kann automatisch einen Snapshot erzeugen.

Gespeichert werden:

* Backup ID
* Projekt
* Zeitpunkt
* Auslöser
* Hash
* Speicherort
* Beschreibung

Snapshots ermöglichen Rollbacks.

---

# Snapshot System

Snapshots speichern den kompletten Zustand eines Projektes.

Ein Snapshot enthält beispielsweise:

* Datenbankhash
* Memoryhash
* Workspacehash
* Commithash
* aktuelle `revision_id` aller enthaltenen Objekte
* README Version
* Architecture Version

Dadurch kann jederzeit ein früherer Zustand wiederhergestellt werden.

---

# Versionierung

Fachliche Inhalte bestehender Revisionen werden niemals überschrieben.

Neue Erkenntnisse erzeugen eine neue unveränderliche Revision unter derselben
`object_id`.

Beispiel:

Decision 41

`object_id = decision-41`

`revision_number = 1`

`revision_id = rev-a`

↓

`revision_number = 2`

`revision_id = rev-b`

`previous_revision_id = rev-a`

↓

`revision_number = 3`

`revision_id = rev-c`

`previous_revision_id = rev-b`

Die Historie bleibt vollständig erhalten.

Das Feld `current_revision_id` am Objekt ist ein atomarer Zeiger auf den
aktuellen Zustand. Seine Aktualisierung verändert keine historische Revision.

Jeder Schreibvorgang muss die erwartete aktuelle Revision als
`expected_revision_id` mitsenden. Stimmt sie nicht mehr mit
`current_revision_id` überein, wird der Vorgang als Versionskonflikt abgelehnt.
Dadurch können parallele KI-Agenten keine neuere Änderung still überschreiben.

---

# Hash-System

Jedes Objekt besitzt einen Hash.

Der Hash dient zur:

* Integritätsprüfung
* Änderungsverfolgung
* Snapshot-Erstellung
* Synchronisierung

---

# Markdown-Projektionen

Markdown-Dateien sind Ansichten der Datenbank.

Beispiele:

README.md

architecture.md

project_state.md

current_task.md

Golden_Rules.md

Für Version 1 gilt ausschließlich:

```text
SQLite → Markdown
```

Die Projektionen sind deterministisch und reproduzierbar. Sie enthalten
Quellversion und Erstellungszeitpunkt.

Ein direkter Pfad Markdown → SQL existiert in Version 1 nicht. Ein späterer
Import benötigt einen separaten Vertrag mit Vorschau, Validierung,
Konfliktprüfung und menschlicher Bestätigung.

---

# Validierung und Autorisierung

Ein LLM oder MCP-Client schreibt nicht direkt in SQLite.

Der verbindliche Schreibpfad lautet:

1. Eingabeformat validieren
2. Akteur authentisieren
3. Projektberechtigung prüfen
4. fachliche Invarianten prüfen
5. `expected_revision_id` prüfen
6. Datenbank-Constraints innerhalb einer Transaktion anwenden
7. Audit Event schreiben

Semantische Widerspruchserkennung erzeugt Findings. Sie darf nicht ohne
explizite Regel Fakten löschen oder Wissensarten ändern.

---

# Audit Events

Alle MCP-Aktionen werden append-only protokolliert.

Audit Events enthalten Akteur, Projekt, Aktion, Ziel, erwartete Revision,
Ergebnis und Zeitpunkt. Sie dienen der Nachvollziehbarkeit.

Mnemosyne verwendet in Version 1 kein Event Sourcing. Der fachliche Zustand
wird aus `objects`, `object_revisions`, typisierten Revisionsdaten und
Relationen gelesen. Audit Events sind keine zweite Zustandsautorität.

---

# Aktiver und archivierter Kontext

Der aktive Workspace lädt standardmäßig nur aktuelle, nicht archivierte
Objekte. Archivierte und logisch gelöschte Objekte bleiben historisch
auffindbar, werden aber nicht automatisch in den AI-Kontext aufgenommen.

Snapshots ersetzen keine Objektrevisionen. Abgeleitete Daten wie Embeddings
oder generierte Markdown-Dateien dürfen gelöscht und aus der Datenbank neu
erzeugt werden.

---

# AI Workflow

Standardablauf:

1. README lesen
2. GOLDEN_RULES lesen
3. Project State lesen
4. Relevante Informationen abrufen
5. Aufgabe bearbeiten
6. Änderungen dokumentieren
7. validierten, autorisierten Datenbank-Write ausführen
8. Markdown-Projektionen aktualisieren
9. Snapshot erzeugen (optional)

---

# Langfristiges Ziel

Mnemosyne speichert nicht nur Dateien.

Mnemosyne speichert den dokumentierten Entscheidungs- und Arbeitsverlauf eines
Projektes.

Git speichert Code.

GitHub speichert Zusammenarbeit.

Mnemosyne speichert Wissen.

Dadurch kann jedes kompatible KI-Modell den aktuellen Projektzustand übernehmen und unmittelbar weiterarbeiten, ohne dass Wissen durch Chat-Kompression oder Modellwechsel verloren geht.

---

# Leitsatz

> Git versioniert Code.

> Mnemosyne versioniert Wissen.

Die Datenbank ist das langfristige Gedächtnis des Projektes.

Alle anderen Komponenten sind lediglich Schnittstellen zu diesem Gedächtnis.
