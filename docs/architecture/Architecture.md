# Architecture

← [Zurück zum README](../../README.md)

## Ziel

Mnemosyne ist ein persistenter AI-Workspace.

Der Workspace trennt dauerhaftes Projektwissen vom temporären Chatkontext eines Sprachmodells.

Ein KI-Modell besitzt nur ein kurzfristiges Arbeitsgedächtnis.
Mnemosyne stellt das langfristige Projektgedächtnis bereit.

---

# Grundprinzip

```text
               Human
                  │
                  ▼
          AI Model (LLM)
                  │
                  ▼
        Mnemosyne MCP Server
                  │
                  │
                  ▼
      Validation & Authorization
                  │
                  ▼
          Application Services
                  │
                  ▼
        SQLite Workspace Database
             │             │
             ▼             ▼
      Markdown Views   Audit Events

Git / GitHub ──validated import──► Mnemosyne
```

Das Sprachmodell speichert keine dauerhaften Projektinformationen.

Alle wichtigen Informationen werden im Workspace verwaltet.

---

# Verantwortung

## LLM

Verantwortlich für:

* Analyse
* Planung
* Programmierung
* Kommunikation
* Problemlösung

Nicht verantwortlich für:

* langfristiges Memory
* Versionsverwaltung
* Wissensorganisation

---

## Mnemosyne

Verantwortlich für:

* Projektgedächtnis
* Wissensobjekte
* Versionierung
* Beziehungen
* Projektstatus
* Kontextbereitstellung

Mnemosyne setzt die festgelegten Autoritäts-, Projekt- und Speicherregeln um.

---

## GitHub

Verantwortlich für:

* Quellcode
* Commits
* Branches
* Pull Requests
* Issues

GitHub ist keine Wissensdatenbank.

Git und GitHub bleiben die externe Autorität für ihre eigenen Commits,
Branches, Issues und Pull Requests. Mnemosyne speichert davon einen
nachvollziehbaren Spiegel.

---

## SQLite Database

Verantwortlich für:

* persistente Speicherung

Beispielsweise:

* Entscheidungen
* Hypothesen
* Bugs
* Notizen
* Klassen
* APIs
* Tests

SQLite ist die kanonische Laufzeitquelle für interne Mnemosyne-Workspace-Daten.
Sie ersetzt weder normative Governance-Dokumente noch die externe Autorität von
Git und GitHub.

---

# Wissensmodell

Mnemosyne speichert keine Chats.

Mnemosyne speichert Wissensobjekte.

Beispiele:

* Fact
* Decision
* Idea
* Hypothesis
* Question
* Bug
* Task
* Test
* Architecture
* Documentation

Jedes Objekt besitzt:

* dauerhafte `object_id`
* Typ
* Zeiger auf die aktuelle `revision_id`
* Beziehungen

Jede unveränderliche Revision besitzt:

* eindeutige `revision_id`
* fortlaufende `revision_number`
* optionale `previous_revision_id`
* Quelle
* Zeitstempel
* Vertrauenswert

---

# AI Workflow

Bei jeder neuen Sitzung:

1. README lesen
2. GOLDEN_RULES lesen
3. `project_state` laden
4. daraus die aktuelle Aufgabe laden
5. Nur benötigte Informationen abrufen
6. Aufgabe bearbeiten
7. Workspace aktualisieren

---

# Kontextstrategie

Kontext wird niemals vollständig geladen.

Die KI ruft Informationen gezielt über MCP ab.

Beispiel:

```
README

↓

Project State

↓

Current Task

↓

Architecture

↓

Decision #52

↓

Inventory Module

↓

Bearbeitung
```

Dadurch bleiben Tokenverbrauch und Kontextgröße klein.

---

# Projektzustand

Jedes Projekt besitzt genau ein versioniertes `project_state`-Objekt.

Dieses enthält:

* aktuelle Aufgabe
* aktuelles Ziel
* aktuellen Sprint
* aktuellen Branch

Andere Memory-Ansichten lesen diesen Zustand und speichern keine zweite Kopie
von `current_task` oder `current_goal`.

---

# Schreibpfad

Ein LLM schreibt nie direkt in SQLite.

```text
MCP Tool
↓
Eingabevalidierung
↓
Authentisierung und Projektberechtigung
↓
fachliche Invarianten
↓
expected_revision_id prüfen
↓
Datenbank-Constraints und atomare Transaktion
↓
Audit Event
```

Deterministische Regeln blockieren ungültige Writes. Eine semantische
Widerspruchserkennung darf Findings erzeugen, aber nicht ohne festgelegte
Regel selbstständig Fakten verwerfen oder umklassifizieren.

---

# Markdown-Projektionen

In Version 1 gilt ausschließlich:

```text
SQLite → Markdown
```

Markdown-Dateien sind schreibgeschützte, reproduzierbare Ansichten. Ein späterer
Markdown-Import benötigt einen eigenen Vertrag mit Vorschau, Validierung und
menschlicher Bestätigung.

---

# Audit Events

Jede MCP-Aktion erzeugt ein append-only Audit Event. Audit Events dienen der
Nachvollziehbarkeit und Betriebsprüfung.

Sie sind kein Event-Sourcing-System und keine zweite Quelle zur Rekonstruktion
des fachlichen Zustands. Dafür bleiben Objektrevisionen und Snapshots
zuständig.

---

# Speicherprinzip

Fachliche Inhalte bestehender Revisionen werden niemals überschrieben.

Stattdessen:

* neue unveränderliche Revision
* gleiche `object_id`
* neue `revision_id`
* erhöhte `revision_number`
* Verweis auf `previous_revision_id`
* neue Entscheidung
* Änderungsverlauf

`object_id` bezeichnet das Wissensobjekt dauerhaft. `revision_id` bezeichnet
einen konkreten historischen Zustand. Das Objekt darf lediglich seinen
aktuellen Revisionszeiger atomar auf die neue Revision umstellen.

Alle Zustände bleiben dadurch nachvollziehbar.

---

# Trennung von Wissen

Mnemosyne unterscheidet strikt zwischen:

* Fakten
* Vermutungen
* Ideen
* Entscheidungen
* Fragen

Hypothesen werden niemals als Fakten gespeichert.

---

# Projektgedächtnis

Der Workspace stellt den vollständigen Projektzustand bereit.

Dieser umfasst beispielsweise:

* Architektur
* Dokumentation
* Entscheidungen
* Projektstatus
* Aufgaben
* Bugs
* Tests
* Roadmap
* Klassen
* APIs
* AI-Notizen

AI-Notizen enthalten strukturierte Ergebnisse wie Findings, Empfehlungen,
Zusammenfassungen, Beobachtungen und Hypothesen. Vollständige interne
Gedankengänge werden nicht als Projektwissen gespeichert.

Der Projektzustand ist unabhängig vom verwendeten KI-Modell.

---

# Leitprinzipien

* Der Workspace erinnert.

* Die KI denkt.

* Der Mensch entscheidet.

* Keine Information ohne Ursprung.

* Keine Entscheidung ohne Geschichte.

* Keine Vermutung ohne Kennzeichnung.

* Keine Änderung ohne Begründung.

* Kein dauerhaftes Wissen im Chat.
