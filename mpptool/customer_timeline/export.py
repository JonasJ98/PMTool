"""Export der Master Customer Timeline.

* ``export_xlsx``  – Excel im Template-Spaltenlayout (Titel, Feldnamen, Breiten).
* ``export_mspdi`` – MS-Project-XML (MSPDI) auf Basis der Template-.mpp. Jeder Wert
  landet im selben Feld wie im Template (Text18 -> Text18, Flag1 -> Flag1, ...),
  Feld-Aliase = Spaltentitel. In MS Project öffnen und als .mpp speichern bzw. per
  „Daten an aktives Projekt anfügen" in die geöffnete Template-.mpp übernehmen –
  dann zeigt die Tabelle "Eingabe" alles korrekt an.
  (MPXJ kann .mpp lesen, aber nicht schreiben; MSPDI ist das verlustarme Austauschformat.)
"""
from __future__ import annotations

from pathlib import Path

from .fields import COMPUTED_FIELDS, TEMPLATE_PATH, done_status, empty_for_summary
from .merge import MergeResult, mpxj_pkg, percent_complete, read_project

# ------------------------------------------------------------------------- XLSX


def export_xlsx(result: MergeResult, path: str | Path, include_source: bool = True,
                sheet_name: str = "MASTER_customer-timeline") -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter

    path = Path(path)
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]

    cols = result.columns
    extra = [("source file", "_source_file", 28), ("source ID", "_source_id", 10),
             ("source WBS", "_source_wbs", 14)] if include_source else []

    grey = Font(italic=True, size=8, color="808080")
    bold = Font(bold=True)

    thin = Border(bottom=Side(style="thin", color="808080"))

    # Zeile 1: MS-Project-Feldname, Zeile 2: Spaltentitel laut Template
    for i, c in enumerate(cols, start=1):
        ws.cell(1, i, c.field_name).font = grey
        h = ws.cell(2, i, c.title)
        h.font, h.border = bold, thin
        ws.column_dimensions[get_column_letter(i)].width = max(c.width, len(c.title) + 2)
    off = len(cols) + 1  # eine Leerspalte trennt Template- und Herkunftsspalten
    for j, (title, _, width) in enumerate(extra, start=off + 1):
        ws.cell(1, j, "(nicht Template)").font = grey
        h = ws.cell(2, j, title)
        h.font, h.border = bold, thin
        ws.column_dimensions[get_column_letter(j)].width = width
    ws.column_dimensions[get_column_letter(off)].width = 2

    for r, row in enumerate(result.rows, start=3):
        for i, c in enumerate(cols, start=1):
            v = row[c.title]
            if c.data_field.startswith("FLAG"):
                v = "Yes" if v else "No"
            cell = ws.cell(r, i, v)
            if c.data_field in ("START", "FINISH"):
                cell.number_format = "DD.MM.YYYY"
            elif c.data_field == "DURATION":
                cell.number_format = '0.0#" d"'
            elif c.data_field == "NAME":
                cell.alignment = Alignment(indent=max(row["_level"] - 1, 0))
            if row["_summary"]:
                cell.font = bold
            # Farbe NUR in der Spalte task-ID (Feld Vorgangsname)
            if row["_highlight"] and c.data_field == "NAME":
                cell.fill = PatternFill("solid", fgColor="{:02X}{:02X}{:02X}".format(*row["_highlight"]))
        for j, (_, key, _) in enumerate(extra, start=off + 1):
            ws.cell(r, j, row[key])

    last = get_column_letter(len(cols) + (len(extra) + 1 if extra else 0))
    ws.auto_filter.ref = f"A2:{last}{len(result.rows) + 2}"
    ws.freeze_panes = "A3"

    if result.warnings:
        wsw = wb.create_sheet("Hinweise")
        wsw.column_dimensions["A"].width = 120
        for k, w in enumerate(result.warnings, start=1):
            wsw.cell(k, 1, w)

    wb.save(path)
    return path


# ------------------------------------------------------------------------ MSPDI

# Zusätzlich zu den Template-Spalten übernommene Felder (Terminlogik/Fortschritt).
_COPY_FIELDS = ["MILESTONE", "PERCENT_COMPLETE", "ACTUAL_START", "ACTUAL_FINISH",
                "DEADLINE", "CONSTRAINT_TYPE", "CONSTRAINT_DATE", "NOTES", "PRIORITY"]


def export_mspdi(result: MergeResult, path: str | Path, template_path: str | Path | None = None,
                 manual_scheduling: bool = True) -> Path:
    """Master als MSPDI-XML schreiben.

    ``manual_scheduling=True`` (Standard): Vorgänge werden manuell geplant, damit
    Anfang/Ende exakt den Quelldateien entsprechen und MS Project beim Öffnen
    nichts verschiebt. ``False`` übernimmt den Planungsmodus der Quelle.
    """
    m = mpxj_pkg()
    try:
        from org.mpxj.mspdi import MSPDIWriter  # type: ignore
    except ImportError:
        from net.sf.mpxj.mspdi import MSPDIWriter  # type: ignore
    TF = m.TaskField

    from java.lang import Integer  # type: ignore

    def m_int(i):
        return Integer.valueOf(int(i))

    tpl_path = Path(template_path) if template_path else TEMPLATE_PATH
    master = read_project(tpl_path)
    # Beim Lesen einer Datei ist die automatische Unique-ID-Vergabe aus – für neue Objekte einschalten.
    cfg = master.getProjectConfig()
    for setter in ("setAutoTaskUniqueID", "setAutoTaskID", "setAutoResourceUniqueID", "setAutoResourceID",
                   "setAutoAssignmentUniqueID", "setAutoRelationUniqueID", "setAutoWBS", "setAutoOutlineLevel",
                   "setAutoOutlineNumber"):
        if hasattr(cfg, setter):
            getattr(cfg, setter)(setter not in ("setAutoTaskID", "setAutoWBS", "setAutoOutlineLevel"))

    # Platzhaltervorgänge des Templates entfernen (Projektsammelvorgang ID 0 bleibt).
    for t in list(master.getTasks()):
        if t.getID() is not None and int(t.getID()) > 0:
            for a in list(t.getResourceAssignments()):
                a.remove()
            master.removeTask(t)
    for a in list(master.getResourceAssignments()):  # verwaiste Zuordnungen
        if a.getTask() is None:
            a.remove()

    # Feld-Aliase aus der Template-Datenbank; fehlt einer, der Spaltentitel (nur Benutzerfelder).
    cf = master.getCustomFields()
    for c in result.columns:
        if c.data_field.startswith(("TEXT", "FLAG", "NUMBER", "DATE")) and c.data_field[-1].isdigit():
            cf.getOrCreate(TF.valueOf(c.data_field)).setAlias(c.alias or c.title)

    # Projektstart = frühester Anfang aller Vorgänge
    starts = [mt.task.getStart() for mt in result.tasks if mt.task is not None and mt.task.getStart() is not None]
    if starts:
        master.getProjectProperties().setStartDate(min(starts, key=lambda d: str(d)))

    # Zeile 0 = Projektsammelvorgang (Nr. 0, PSP-Code 0) mit task-ID laut Template
    root_mt = next(mt for mt in result.tasks if mt.is_root)
    root = next((t for t in master.getTasks() if t.getID() is not None and int(t.getID()) == 0), None)
    if root is None:
        root = master.addTask()
        root.setID(m_int(0))
    root.setName(root_mt.name)
    root.setWBS("0")
    root.setOutlineLevel(m_int(0))
    title = root_mt.name  # MS Project zeigt den Projekttitel als Namen des Projektsammelvorgangs
    resources: dict[str, object] = {}
    created: dict[int, object] = {}       # master_id -> neuer Task
    by_source: dict[tuple, object] = {}   # (id(project), UniqueID) -> neuer Task

    data_fields = [c.data_field for c in result.columns
                   if c.data_field not in COMPUTED_FIELDS and c.data_field not in ("WBS",)]

    summary_blank = {c.data_field for c in result.columns if empty_for_summary(c)}

    def make_task(mt, parent):
        nt = parent.addTask() if parent is not None else master.addTask()
        nt.setID(m_int(mt.master_id))
        nt.setOutlineLevel(m_int(mt.level))
        nt.setWBS(mt.wbs)
        created[mt.master_id] = nt
        src = mt.task
        if src is None:  # Dateiblock
            nt.setName(mt.source.title)
            return nt
        by_source[(id(mt.source.project), int(src.getUniqueID()))] = nt
        for f in data_fields + _COPY_FIELDS:
            if mt.is_summary and f in summary_blank:  # task status nur bei Einzelaufgaben
                continue
            try:
                v = src.get(TF.valueOf(f))
            except Exception:  # noqa: BLE001
                continue
            if f in summary_blank and v is not None:  # erledigt (100 %): open -> closed
                new = done_status(v, percent_complete(src))
                v = new if new is not None else v
            if v is not None:
                nt.set(TF.valueOf(f), v)
        if not mt.is_summary:
            nt.setTaskMode(m.TaskMode.MANUALLY_SCHEDULED if manual_scheduling else src.getTaskMode())
        for a in src.getResourceAssignments():
            r = a.getResource()
            if r is None or r.getName() is None:
                continue
            name = str(r.getName())
            if name not in resources:
                nr = master.addResource()
                nr.setName(name)
                if r.getGroup() is not None:
                    nr.setGroup(r.getGroup())
                resources[name] = nr
            na = nt.addResourceAssignment(resources[name])
            if a.getUnits() is not None:
                na.setUnits(a.getUnits())
        return nt

    def build(node, parent_task):
        nt = make_task(node, parent_task)
        for c in node.children:
            build(c, nt)

    for mt in result.tasks:
        if mt.level == 1:
            build(mt, root)

    # Verknüpfungen auf die neuen Vorgänge umhängen (nur innerhalb des Masters).
    RelBuilder = getattr(m, "Relation").Builder if hasattr(m.Relation, "Builder") else None
    n_rel = 0
    for mt in result.tasks:
        if mt.task is None:
            continue
        succ = by_source[(id(mt.source.project), int(mt.task.getUniqueID()))]
        for r in mt.task.getPredecessors():
            pred = by_source.get((id(mt.source.project), int(r.getPredecessorTask().getUniqueID())))
            if pred is None:
                continue
            if RelBuilder is not None:
                succ.addPredecessor(RelBuilder().predecessorTask(pred).type(r.getType()).lag(r.getLag()))
            else:
                succ.addPredecessor(pred, r.getType(), r.getLag())
            n_rel += 1

    master.getProjectProperties().setProjectTitle(title)
    props = master.getProjectProperties()
    if hasattr(props, "setShowProjectSummaryTask"):  # Zeile 0 in MS Project einblenden
        props.setShowProjectSummaryTask(True)
    path = Path(path)
    MSPDIWriter().write(master, str(path))
    return path
