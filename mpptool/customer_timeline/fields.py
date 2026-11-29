"""Spalten der Master Customer Timeline – ausschließlich aus der MS-Project-Datenbank des Templates.

Quelle ist die Template-.mpp ``template/PR_xxxxxxx_MASTER_customer-timeline.mpp`` (per
``--template`` austauschbar). Gelesen wird zur Laufzeit aus deren Projektdatenbank:

* Tabelle **"Eingabe"** (Vorgangstabelle): Reihenfolge der Spalten, Feld je Spalte,
  Spaltentitel und Spaltenbreite
* Benutzerfeld-Definitionen (Custom Fields): Alias eines Feldes

Spaltentitel = in der Datenbank gespeicherter Titel der Tabellenspalte; ist keiner
gespeichert, der Feld-Alias aus dem Template; sonst – wie in deutschem MS Project – der
deutsche Feldname (z. B. WBS -> "PSP-Code", ID -> "Nr."). Im Code ist keine Spaltenliste hinterlegt – fehlt die
Template-Datei oder die Tabelle, bricht das Tool mit einer Fehlermeldung ab.

Stand Template 29.11.2026 (nur zur Information, nicht im Code verwendet):
Nr. | PSP-Code | Text18 "machinery group" | Text8 "machine" | Text21 "SAP-Nr." | Text22 "SAP net.nr" |
Vorgangsname "task-ID" | Dauer "duration" | Anfang "start date" | Ende "due date" |
Vorgänger "predecessor" | Nachfolger "successor" | Ressourcennamen "ressources" |
Text4 "task status" | Attribut1 "customer plan" | Text10 "comment"
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

TEMPLATE_PATH = Path(__file__).parent / "template" / "PR_xxxxxxx_MASTER_customer-timeline.mpp"
TEMPLATE_TABLE = "Eingabe"

# Spalten, deren Wert berechnet wird (nicht 1:1 aus einem Feld gelesen).
COMPUTED_FIELDS = {"ID", "PREDECESSORS", "SUCCESSORS", "RESOURCE_NAMES"}

# Reine Anzeige-Spalten der MS-Project-Tabelle ohne Dateninhalt.
UI_ONLY_FIELDS = {"INDICATORS"}

# Anzeigefelder (*_TEXT) -> Datenfeld dahinter (technisch nötig, da MS Project in Tabellen
# die Textdarstellung referenziert, die Werte aber im Datenfeld stehen).
DATA_FIELD = {"DURATION_TEXT": "DURATION", "START_TEXT": "START", "FINISH_TEXT": "FINISH"}


# Deutsche MS-Project-Feldnamen. MS Project speichert für Spalten ohne eigenen Titel KEINEN
# Titel in der Datenbank, sondern zeigt den Feldnamen in der Sprache der Installation an
# (z. B. WBS -> "PSP-Code"). MPXJ kennt nur die englischen Namen, daher diese Zuordnung.
# Nummerierte Felder (Text1..30, Flag1..20 -> Attribut1..20 usw.) werden über _PREFIX_DE gebildet.
FIELD_NAMES_DE = {
    "ID": "Nr.", "UNIQUE_ID": "Einmalige Nr.", "INDICATORS": "Indikatoren", "WBS": "PSP-Code",
    "OUTLINE_NUMBER": "Gliederungsnummer", "NAME": "Vorgangsname", "TASK_MODE": "Vorgangsmodus",
    "DURATION": "Dauer", "DURATION_TEXT": "Dauer", "START": "Anfang", "START_TEXT": "Anfang",
    "FINISH": "Ende", "FINISH_TEXT": "Ende", "PREDECESSORS": "Vorgänger", "SUCCESSORS": "Nachfolger",
    "RESOURCE_NAMES": "Ressourcennamen", "RESOURCE_GROUP": "Ressourcengruppe", "WORK": "Arbeit",
    "NOTES": "Notizen", "PERCENT_COMPLETE": "% Abgeschlossen", "DEADLINE": "Stichtag",
    "MILESTONE": "Meilenstein", "COST": "Kosten",
}
_PREFIX_DE = [("TEXT", "Text"), ("FLAG", "Attribut"), ("NUMBER", "Zahl"), ("DATE", "Datum"),
              ("DURATION", "Dauer"), ("START", "Anfang"), ("FINISH", "Ende"), ("COST", "Kosten"),
              ("OUTLINE_CODE", "Gliederungscode")]


def field_name_de(field: str, fallback: str) -> str:
    """Deutscher MS-Project-Feldname, z. B. TEXT18 -> 'Text18', FLAG1 -> 'Attribut1', WBS -> 'PSP-Code'."""
    if field in FIELD_NAMES_DE:
        return FIELD_NAMES_DE[field]
    for prefix, de in _PREFIX_DE:
        rest = field[len(prefix):]
        if field.startswith(prefix) and rest.isdigit():
            return f"{de}{rest}"
    return fallback


def _own_title(column) -> str | None:
    """Eigener Spaltentitel aus der Template-Datenbank – None, wenn keiner gespeichert ist.

    ``Column.getTitle()`` von MPXJ liefert bei fehlendem Titel den englischen Feldnamen;
    deshalb wird das gespeicherte Feld direkt gelesen.
    """
    try:
        f = column.getClass().getDeclaredField("m_title")
        f.setAccessible(True)
        raw = f.get(column)
        return str(raw) if raw is not None and str(raw).strip() else None
    except Exception:  # noqa: BLE001 – Fallback, falls MPXJ-Interna sich ändern
        t = column.getTitle()
        return str(t) if t is not None and str(t) != str(column.getFieldType().getName()) else None


class TemplateError(ValueError):
    """Template-.mpp fehlt oder enthält die erwartete Tabelle nicht."""


@dataclass(frozen=True)
class Column:
    title: str        # Spaltentitel laut Template-Datenbank
    field: str        # Feld laut Template-Datenbank (MPXJ-Konstante), z. B. "TEXT18", "START_TEXT"
    field_name: str   # MS-Project-Feldname (deutsch), z. B. "Text18", "Anfang", "PSP-Code"
    width: int = 12   # Spaltenbreite laut Template
    alias: str = ""   # Feld-Alias laut Benutzerfeld-Definition im Template (falls vorhanden)

    @property
    def data_field(self) -> str:
        """Feld, aus dem der Wert gelesen bzw. in das er geschrieben wird."""
        return DATA_FIELD.get(self.field, self.field)


def mapping_from_template(project, table_name: str = TEMPLATE_TABLE) -> list[Column]:
    """Spalten 1:1 aus der Projektdatenbank der Template-.mpp übernehmen."""
    aliases = {str(cf.getFieldType().name()): str(cf.getAlias())
               for cf in project.getCustomFields() if cf.getAlias()}
    for table in project.getTables():
        if str(table.getName()) == table_name and not table.getResourceFlag():
            cols = []
            for c in table.getColumns():
                ft = c.getFieldType()
                field = str(ft.name())
                if field in UI_ONLY_FIELDS:
                    continue
                name = field_name_de(field, str(ft.getName()))
                alias = aliases.get(field) or aliases.get(DATA_FIELD.get(field, field), "")
                title = _own_title(c) or alias or name
                cols.append(Column(title, field, name, int(c.getWidth() or 12), alias))
            if not cols:
                raise TemplateError(f"Tabelle '{table_name}' im Template enthält keine Spalten")
            return cols
    raise TemplateError(f"Tabelle '{table_name}' nicht in der Template-Datei gefunden")


def load_template_columns(template_path: str | Path | None = None) -> tuple[list[Column], object]:
    """Spalten + Template-Projekt aus der Template-.mpp laden."""
    from .merge import read_project

    path = Path(template_path) if template_path else TEMPLATE_PATH
    if not path.exists():
        raise TemplateError(f"Template-Datei nicht gefunden: {path}")
    project = read_project(path)
    return mapping_from_template(project), project


DEFAULT_ROOT_NAME = "MASTER_customer-timeline"

# Spalten, die bei Sammelvorgängen immer leer bleiben (Abgleich über den Spaltentitel
# des Templates, unabhängig davon, auf welches Feld die Spalte zeigt).
SUMMARY_EMPTY_TITLES = {"task status"}


def _norm_title(title: str) -> str:
    return re.sub(r"[\s_-]+", " ", (title or "").strip().lower())


# Erledigte Vorgänge (Indikator-Haken = 100 % abgeschlossen): Status von "offen" auf "geschlossen".
DONE_STATUS_MAP = {"open": "closed", "open overdue": "closed overdue"}


def done_status(value, percent_complete) -> str | None:
    """Neuer task status für einen erledigten Vorgang, sonst None (keine Änderung)."""
    if value is None or percent_complete is None or float(percent_complete) < 100:
        return None
    return DONE_STATUS_MAP.get(_norm_title(str(value)))


def ms_field_name(field: str) -> str:
    """MPXJ-Feldname -> MS-Project-Feldname für COM (TEXT4 -> Text4, FLAG1 -> Flag1)."""
    m = re.fullmatch(r"([A-Z_]+?)(\d+)", field)
    if m:
        return m.group(1).replace("_", " ").title().replace(" ", "") + m.group(2)
    return field.replace("_", " ").title().replace(" ", "")


def empty_for_summary(column: "Column") -> bool:
    """True, wenn die Spalte bei Sammelvorgängen leer bleiben muss (z. B. task status)."""
    wanted = {_norm_title(t) for t in SUMMARY_EMPTY_TITLES}
    return _norm_title(column.title) in wanted or _norm_title(column.alias) in wanted


def template_root_name(template_path: str | Path | None = None) -> str:
    """task-ID der Zeile 0 aus der Template-Datenbank: Name des Platzhaltervorgangs (Nr. 1)."""
    from .merge import read_project

    path = Path(template_path) if template_path else TEMPLATE_PATH
    if path.exists():
        project = read_project(path)
        for t in project.getTasks():
            if t.getID() is not None and int(t.getID()) == 1 and t.getName():
                return str(t.getName()).strip()
    return DEFAULT_ROOT_NAME


# Hervorhebung in der Spalte task-ID (Feld Vorgangsname). Ein Vorgang, dessen Name den
# Begriff enthält, wird samt ALLEN Untervorgängen in der jeweiligen Farbe hinterlegt.
# Reihenfolge = Priorität, der nächstgelegene markierte Vorfahr bestimmt die Farbe.
import re as _re

# (Muster im Namen, RGB, Bedingung an einen übergeordneten Vorgang oder None)
HIGHLIGHT_RULES = [
    (_re.compile(r"\b(input|output)\s+milestones?\b", _re.IGNORECASE), (146, 208, 80), None),  # Grün #92D050
    # "Machine Milestones (Input)/(Output)" NUR unterhalb von "Single Machines ..." (Name beginnt damit).
    # Klammerzusatz bewusst ignoriert (Quellen enthalten "(Ouput)").
    (_re.compile(r"\b(machine|maschine|maschinen)\s+milestones?\b", _re.IGNORECASE), (146, 208, 80),
     _re.compile(r"^\s*single\s+machines?\b", _re.IGNORECASE)),
    (_re.compile(r"\bprocess\s+milestones?\b", _re.IGNORECASE), (255, 192, 0), None),        # Ocker #FFC000
]


def highlight_color(task_name, ancestor_names=()):
    """RGB-Tupel, wenn der Name eine Hervorhebungsregel auslöst, sonst None.

    ``ancestor_names``: Namen aller übergeordneten Vorgänge (für Regeln mit Bedingung).
    """
    if not task_name:
        return None
    for pattern, rgb, ancestor in HIGHLIGHT_RULES:
        if pattern.search(str(task_name)):
            if ancestor is None or any(ancestor.search(str(a)) for a in ancestor_names if a):
                return rgb
    return None
