# Mnemosyne MCP

Mnemosyne ist ein modellunabhängiger, persistenter Projekt-Workspace für
KI-Agenten. Das Projekt befindet sich in **Early Development**. Der derzeit
implementierte P0-Slice belegt einen begrenzten SQLite-Revisionskern; ein
produktiver MCP-Server ist noch nicht freigegeben.

## Dokumentation

- [Architektur](docs/architecture/Architecture.md)
- [Datenbankarchitektur](docs/database/DATABASE_ARCHITECTURE.md)
- [Datenbankschema](docs/database/DATABASE_SCHEMA.md)
- [SQLite-Laufzeit](docs/database/SQLITE_RUNTIME.md)
- [Zugriffskontrolle](docs/security/ACCESS_CONTROL.md)

Interne Governance, Implementierungspläne, Auditunterlagen und die private
Veröffentlichungsautomation sind nicht Bestandteil des öffentlichen
Produktrepositories.

## Lokale Verifikation

```bash
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
```

## Lizenz

Mnemosyne MCP ist unter der **GNU Affero General Public License Version 3.0
only** (`AGPL-3.0-only`) lizenziert. Der vollständige, unveränderte Lizenztext
steht in [LICENSE](LICENSE).

Die AGPL enthält in Abschnitt 13 zusätzliche Pflichten für modifizierte
Versionen, die über ein Netzwerk genutzt werden. Eine verständliche Übersicht
bietet das [GNU-Projekt](https://www.gnu.org/licenses/why-affero-gpl.html).
