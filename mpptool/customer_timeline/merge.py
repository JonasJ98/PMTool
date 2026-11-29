"""Mehrere .mpp-Dateien zu einer Master Customer Timeline zusammenführen.

Eigenständige Funktion (ADR-002): keine Abhängigkeit zu Snapshot-Store,
Statuslogik oder PJM-Review-Report.

Aufbau des Masters:
    <Datei 1: Projekttitel>            (Sammelvorgang je Quelldatei, Ebene 1)
        <Gliederung der Datei 1 ...>   (Ebenen um 1 eingerückt)
    <Datei 2: Projekttitel>
        ...
IDs werden im Master neu und fortlaufend vergeben; Vorgänger/Nachfolger werden
auf diese IDs umgeschlüsselt (Vorgangsnamen sind in den Quelldateien nicht
eindeutig und taugen daher nicht als Schlüssel).
"""
from __future__ import annotations

import datetime as _dt
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .fields import Column, done_status, empty_for_summary, highlight_color

REL_SHORT = {"FINISH_START": "FS", "START_START": "SS", "FINISH_FINISH": "FF", "START_FINISH": "SF"}


# --------------------------------------------------------------------------- JVM


def ensure_jvm():
    """MPXJ-JVM starten, falls noch nicht geschehen.

    Nutzt den Start aus ``mpptool.reader`` (inkl. portabler JRE neben der .exe, siehe build.ps1),
    damit beide Features dieselbe JVM teilen.
    """
    from mpptool.reader import _ensure_jvm
    _ensure_jvm()


def mpxj_pkg():
    """MPXJ-Paket laden – unterstützt org.mpxj (>= 14) und net.sf.mpxj."""
    ensure_jvm()
    try:
        import org.mpxj as m  # type: ignore
    except ImportError:
        import net.sf.mpxj as m  # type: ignore
    return m


def read_project(path: str | Path):
    ensure_jvm()
    try:
        from org.mpxj.reader import UniversalProjectReader  # type: ignore
    except ImportError:
        from net.sf.mpxj.reader import UniversalProjectReader  # type: ignore
    project = UniversalProjectReader().read(str(path))
    if project is None:
        raise ValueError(f"Datei konnte nicht gelesen werden: {path}")
    return project


# ----------------------------------------------------------------------- Modelle


@dataclass
class SourceProject:
    path: Path
    project: object  # MPXJ ProjectFile

    @property
    def title(self) -> str:
        t = self.project.getProjectProperties().getProjectTitle()
        return str(t).strip() if t is not None and str(t).strip() else self.path.stem


@dataclass
class MasterTask:
    master_id: int
    level: int                    # Gliederungsebene im Master (0 = Zeile 0, 1 = Dateiblock)
    source: SourceProject | None  # None nur bei Zeile 0
    task: object | None           # MPXJ-Task der Quelldatei; None = Zeile 0 bzw. Dateiblock
    wbs: str = ""                 # PSP-Code im Master
    is_summary: bool = False
    children: list["MasterTask"] = field(default_factory=list)
    name: str = ""                # nur Zeile 0: task-ID laut Template
    highlight: tuple | None = None  # RGB der Markierung in Spalte task-ID (inkl. vererbt)

    @property
    def is_root(self) -> bool:
        return self.level == 0


@dataclass
class MergeResult:
    columns: list[Column]
    tasks: list[MasterTask]       # in Gliederungsreihenfolge
    rows: list[dict]              # Spaltentitel -> Wert (+ "_..."-Metadaten)
    warnings: list[str] = field(default_factory=list)
    project_number: str | None = None


# ---------------------------------------------------------------------- Einlesen


def _subproject_name(task) -> str | None:
    f = task.getSubprojectFile()
    if not f:
        return None
    return str(f).replace("\\", "/").rsplit("/", 1)[-1].lower()


def _input_names(paths) -> set[str]:
    """Dateinamen der Eingaben – auch ohne Upload-Präfix (z. B. 'c770bc1d-PR_…')."""
    names = set()
    for p in paths:
        n = Path(p).name.lower()
        names.add(n)
        if "-" in n:
            names.add(n.split("-", 1)[1])
    return names


def is_duplicate_subproject(task, input_names: set[str]) -> bool:
    """Platzhalter einer Unterdatei, die selbst als Eingabedatei vorliegt -> überspringen."""
    name = _subproject_name(task)
    return name is not None and name in input_names


def read_projects(paths: list[str | Path]) -> list[SourceProject]:
    """Dateien einlesen. Eingefügte Unterdateien werden nur aufgelöst, wenn sie NICHT
    selbst unter den Eingabedateien sind – sonst stünden ihre Vorgänge doppelt im Master."""
    paths = [Path(p) for p in paths]
    names = _input_names(paths)
    result = []
    for p in paths:
        project = read_project(p)
        for t in list(project.getTasks()):
            if t.getSubprojectFile() and not is_duplicate_subproject(t, names):
                try:  # nur erreichbare Unterdateien lassen sich auflösen
                    t.expandSubproject()
                except Exception:  # noqa: BLE001
                    pass
        result.append(SourceProject(p, project))
    return result


def _top_tasks(project):
    """Oberste Vorgänge ohne Projektsammelvorgang (ID 0)."""
    out = []
    for t in project.getChildTasks():
        if t.getID() is not None and int(t.getID()) == 0:
            out.extend(t.getChildTasks())
        else:
            out.append(t)
    return out


def _is_flagged(task) -> bool:
    return bool(task.getFlag(1))


def _subtree_has_flag(task) -> bool:
    return _is_flagged(task) or any(_subtree_has_flag(c) for c in task.getChildTasks())


# ------------------------------------------------------------- Struktur aufbauen


def build_structure(sources: list[SourceProject], only_customer_plan: bool = False,
                    root_name: str = "MASTER_customer-timeline") -> list[MasterTask]:
    """Masterstruktur erzeugen.

    * Zeile 0 (Nr. 0, PSP-Code 0, task-ID ``root_name``) wird immer angelegt.
    * Je Datei ein Block, PSP-Code = numerisches Suffix des Dateinamens
      (``PR_2618946_05.mpp`` -> ``5``), darunter die Gliederung der Datei (``5.1``, ``5.1.2`` ...).
    * Blöcke in Reihenfolge der Suffixe; Nr. fortlaufend ab 1.
    """
    from .project_number import file_suffixes

    suffixes = file_suffixes(sources)  # wirft FileSuffixError bei fehlendem/doppeltem Suffix
    ordered_sources = sorted(sources, key=lambda s: suffixes[id(s)])
    input_names = _input_names([s.path for s in sources])

    root = MasterTask(0, 0, None, None, wbs="0", is_summary=True, name=root_name)
    ordered: list[MasterTask] = [root]
    next_id = 1

    def add(mt: MasterTask):
        nonlocal next_id
        ordered.append(mt)
        next_id += 1

    for src in ordered_sources:
        block = MasterTask(next_id, 1, src, None, wbs=str(suffixes[id(src)]), is_summary=True)
        root.children.append(block)
        add(block)

        def walk(tasks, parent: MasterTask, ancestors=()):
            n = 0
            for t in tasks:
                if bool(t.getExternalTask()) or is_duplicate_subproject(t, input_names):
                    continue
                if only_customer_plan and not _subtree_has_flag(t):
                    continue
                n += 1
                children = list(t.getChildTasks())
                mt = MasterTask(next_id, parent.level + 1, src, t,
                                wbs=f"{parent.wbs}.{n}", is_summary=len(children) > 0,
                                highlight=highlight_color(t.getName(), ancestors) or parent.highlight)
                parent.children.append(mt)
                add(mt)
                walk(children, mt, ancestors + (str(t.getName() or ""),))

        walk(_top_tasks(src.project), block)
    return ordered


# ------------------------------------------------------------- Wertkonvertierung


def _to_py_datetime(v):
    if v is None:
        return None
    try:
        return _dt.datetime.fromisoformat(str(v))  # LocalDateTime -> "2025-05-07T08:00"
    except ValueError:
        return None


def _days(duration, project):
    m = mpxj_pkg()
    if duration is None:
        return None
    d = duration.convertUnits(m.TimeUnit.DAYS, project.getProjectProperties())
    return round(float(d.getDuration()), 2)


def _relation_text(rel, other_id: int, project) -> str:
    """MS-Project-Schreibweise: ``12`` (EA ohne Lag) bzw. ``12SS+2d``."""
    short = REL_SHORT.get(str(rel.getType().name()), "FS")
    lag = _days(rel.getLag(), project) or 0
    lag_txt = f"{lag:+g}d" if lag else ""
    return f"{other_id}" if (short == "FS" and not lag_txt) else f"{other_id}{short}{lag_txt}"


def _resource_names(task) -> str:
    names = []
    for a in task.getResourceAssignments():
        r = a.getResource()
        if r is not None and r.getName() is not None:
            names.append(str(r.getName()))
    return ";".join(names)  # wie MS Project: Semikolon ohne Leerzeichen


def _summary_dates(mt: MasterTask):
    """Start/Ende/Dauer eines Dateiblocks aus seinen Vorgängen ableiten."""
    starts, finishes = [], []

    def walk(node):
        for c in node.children:
            if c.task is not None:
                s, f = _to_py_datetime(c.task.getStart()), _to_py_datetime(c.task.getFinish())
                if s:
                    starts.append(s)
                if f:
                    finishes.append(f)
            walk(c)

    walk(mt)
    return (min(starts) if starts else None), (max(finishes) if finishes else None)


def cell_value(mt: MasterTask, col: Column, id_map: dict):
    """Wert einer Template-Spalte für einen Mastervorgang."""
    m = mpxj_pkg()
    f = col.data_field
    t, project = mt.task, (mt.source.project if mt.source is not None else None)

    if f == "ID":
        return mt.master_id
    if f == "WBS":
        return mt.wbs
    if mt.is_summary and empty_for_summary(col):  # task status nur bei Einzelaufgaben
        return None

    if t is None:  # Zeile 0 bzw. Dateiblock-Sammelvorgang
        if f == "NAME":
            return mt.name if mt.is_root else mt.source.title
        if f == "START":
            return _summary_dates(mt)[0]
        if f == "FINISH":
            return _summary_dates(mt)[1]
        if f.startswith("FLAG"):
            return False
        return None

    if f in ("PREDECESSORS", "SUCCESSORS"):
        rels = t.getPredecessors() if f == "PREDECESSORS" else t.getSuccessors()
        parts = []
        for r in rels:
            other = r.getPredecessorTask() if f == "PREDECESSORS" else r.getSuccessorTask()
            new_id = id_map.get((id(project), int(other.getUniqueID()))) if other is not None else None
            if new_id is not None:  # Verknüpfung auf herausgefilterten Vorgang entfällt
                parts.append(_relation_text(r, new_id, project))
        return ";".join(parts)
    if f == "RESOURCE_NAMES":
        return _resource_names(t)
    if f == "DURATION":
        return _days(t.getDuration(), project)
    if f == "NAME":
        return str(t.getName()) if t.getName() is not None else ""

    v = t.get(m.TaskField.valueOf(f))
    if empty_for_summary(col):  # task status: erledigt (100 %) -> open wird closed
        v = done_status(v, percent_complete(t)) or v
    if f.startswith("FLAG"):
        return bool(v) if v is not None else False
    if v is None:
        return None
    if f in ("START", "FINISH", "DEADLINE", "ACTUAL_START", "ACTUAL_FINISH") \
            or f.startswith(("DATE", "START", "FINISH", "BASELINE_START", "BASELINE_FINISH")):
        return _to_py_datetime(v)
    return str(v)


def percent_complete(task) -> float | None:
    pc = task.getPercentageComplete()
    return float(pc.doubleValue()) if pc is not None else None


@dataclass
class SourceChange:
    """Änderung an einem Vorgang einer Eingabedatei (für echte Unterprojekte, ADR-004)."""
    unique_id: int
    task_id: int | None
    name: str
    field: str | None = None      # MS-Project-Feldname, z. B. "Text4"
    value: str | None = None      # neuer Wert ("" = leeren)
    old_value: str | None = None
    color: tuple | None = None    # RGB für Zelle Vorgangsname (Spalte task-ID)


def subproject_order(sources: list[SourceProject]):
    """Einfügereihenfolge der Unterprojekte: [(Pfad, Suffix)] sortiert nach Dateisuffix.

    Dateien, die bereits als Unterprojekt in einer anderen Eingabedatei stecken, werden nicht
    zusätzlich eingefügt (sonst doppelt). Zweiter Rückgabewert: [(Datei, enthaltende Datei)].
    """
    from .project_number import file_suffixes
    suffixes = file_suffixes(sources)
    names = _input_names([s.path for s in sources])
    nested = []
    for src in sources:
        for t in src.project.getTasks():
            if t.getSubprojectFile() and is_duplicate_subproject(t, names):
                nested.append((_subproject_name(t), src.path.name))
    nested_names = {n for n, _ in nested}
    order = sorted((s for s in sources if s.path.name.lower() not in nested_names),
                   key=lambda s: suffixes[id(s)])
    return [(s.path, suffixes[id(s)]) for s in order], nested


def source_changes(result: "MergeResult") -> dict[Path, list[SourceChange]]:
    """Was in den Eingabedateien geändert werden muss, damit der Master (mit verknüpften
    Unterprojekten) die Regeln erfüllt: task status leeren/schließen, Farbmarkierung."""
    from .fields import ms_field_name
    status_cols = [c for c in result.columns if empty_for_summary(c)]
    m = mpxj_pkg()
    out: dict[Path, list[SourceChange]] = {}
    for mt in result.tasks:
        t = mt.task
        if t is None:
            continue
        ch = SourceChange(int(t.getUniqueID()), int(t.getID()) if t.getID() is not None else None,
                          str(t.getName() or ""), color=mt.highlight)
        for col in status_cols:
            raw = t.get(m.TaskField.valueOf(col.data_field))
            raw = str(raw) if raw is not None else None
            new = "" if mt.is_summary else (done_status(raw, percent_complete(t)) or raw)
            if (new or "") != (raw or ""):
                ch.field, ch.value, ch.old_value = ms_field_name(col.data_field), new, raw
        if ch.field or ch.color:
            out.setdefault(mt.source.path, []).append(ch)
    return out


# ------------------------------------------------------------------ Zusammenführen


def merge(sources: list[SourceProject], columns: list[Column] | None = None,
          only_customer_plan: bool = False, root_name: str | None = None) -> MergeResult:
    if columns is None:  # Spalten immer aus der Template-Datenbank
        from .fields import load_template_columns
        columns = load_template_columns()[0]
    columns = list(columns)
    if root_name is None:
        from .fields import template_root_name
        root_name = template_root_name()
    tasks = build_structure(sources, only_customer_plan, root_name)
    id_map = {(id(mt.source.project), int(mt.task.getUniqueID())): mt.master_id
              for mt in tasks if mt.task is not None}

    rows = []
    for mt in tasks:
        row = {c.title: cell_value(mt, c, id_map) for c in columns}
        row["_level"] = mt.level
        row["_summary"] = mt.is_summary
        row["_file_block"] = mt.task is None
        row["_root"] = mt.is_root
        row["_highlight"] = mt.highlight
        row["_source_file"] = mt.source.path.name if mt.source is not None else None
        row["_source_id"] = int(mt.task.getID()) if mt.task is not None and mt.task.getID() is not None else None
        row["_source_wbs"] = str(mt.task.getWBS()) if mt.task is not None and mt.task.getWBS() else None
        rows.append(row)

    warnings = []
    for src in sources:
        n = sum(1 for mt in tasks if mt.source is src and mt.task is not None)
        if n == 0:
            warnings.append(f"{src.path.name}: keine Vorgänge übernommen")
        names = _input_names([s.path for s in sources])
        for t in src.project.getTasks():
            if not t.getSubprojectFile():
                continue
            if is_duplicate_subproject(t, names):
                warnings.append(f"{src.path.name}: Unterdatei '{_subproject_name(t)}' ist selbst Eingabedatei "
                                f"– Platzhalter '{t.getName()}' übersprungen (keine Doppelung)")
            elif t.getChildTasks().size() == 0:
                warnings.append(f"{src.path.name}: Unterdatei '{t.getSubprojectFile()}' nicht erreichbar – "
                                "nur Platzhaltervorgang übernommen")
    names = Counter(r[c.title] for r in rows for c in columns if c.data_field == "NAME" and not r["_summary"])
    dups = sum(1 for n in names.values() if n > 1)
    if dups:
        warnings.append(f"{dups} Vorgangsnamen kommen mehrfach vor (unkritisch: Verknüpfung erfolgt über ID)")
    return MergeResult(columns, tasks, rows, warnings)
