"""Master-.mpp mit echten MS-Project-Unterprojekten (COM-Automatisierung, ADR-004).

Nur Windows mit installiertem MS Project und pywin32. Ablauf:

1. Eingabedateien sichern (Kopie in den Ausgabeordner) – sie werden im nächsten Schritt geändert.
2. Jede Eingabedatei öffnen und die Regeln anwenden (Änderungen aus ``merge.source_changes``):
   task status bei Sammelvorgängen leeren, erledigte Vorgänge (100 %) open -> closed /
   open overdue -> closed overdue, Zelle Vorgangsname (Spalte task-ID) einfärben. Speichern.
3. Template öffnen, als ``PR_<Nr>_MASTER_customer-timeline.mpp`` speichern, Platzhaltervorgang
   entfernen, Zeile 0 (Projektsammelvorgang) = ``MASTER_customer-timeline``.
4. Eingabedateien in Suffix-Reihenfolge als verknüpfte Unterprojekte einfügen
   (``ConsolidateProjects`` mit ``AttachToSources=True``), PSP-Code der eingefügten Zeile = Suffix.
5. Tabelle "Eingabe" anwenden, speichern.

Konstanten laut Microsoft-Doku (Project VBA): PjFileFormat pjMPP = 0; PjSaveType pjDoNotSave = 0.
"""
from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path

PJ_MPP = 0
PJ_DO_NOT_SAVE = 0
PJ_TASK = 0  # PjFieldType für FieldNameToFieldConstant


class MppWriteError(RuntimeError):
    """.mpp konnte nicht über MS Project erzeugt werden."""


def is_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import win32com.client  # noqa: F401
    except ImportError:
        return False
    return True


def backup_inputs(paths, out_dir: Path) -> Path:
    """Eingabedateien vor dem Ändern sichern: <Ausgabe>/Sicherung_Eingabedateien_<Zeitstempel>/."""
    target = Path(out_dir) / f"Sicherung_Eingabedateien_{datetime.now():%Y-%m-%d_%H%M%S}"
    target.mkdir(parents=True, exist_ok=False)
    for p in paths:
        shutil.copy2(p, target / Path(p).name)
    return target


def _rgb(color) -> int:
    r, g, b = color
    return r + g * 256 + b * 65536  # VBA-RGB als Long


def apply_source_changes(app, path: Path, changes) -> list[str]:
    """Regeln in einer Eingabedatei anwenden und speichern. Gibt Hinweise zurück."""
    notes = []
    app.FileOpenEx(str(path), False)
    proj = app.ActiveProject
    try:
        app.OutlineShowAllTasks()
        field_ids: dict[str, int] = {}
        failed_field, failed_color = [], []
        for ch in changes:
            try:
                task = proj.Tasks.UniqueID(ch.unique_id)
            except Exception:  # noqa: BLE001
                task = None
            if task is None:
                failed_field.append(ch.name)
                continue
            if ch.field:
                try:
                    fid = field_ids.setdefault(ch.field, app.FieldNameToFieldConstant(ch.field, PJ_TASK))
                    task.SetField(fid, ch.value or "")
                except Exception:  # noqa: BLE001
                    failed_field.append(ch.name)
            if ch.color:
                try:
                    app.EditGoTo(ID=int(task.ID))
                    app.SelectTaskField(Row=0, Column="Name", RowRelative=True)
                    app.Font32Ex(CellColor=_rgb(ch.color))
                except Exception:  # noqa: BLE001
                    failed_color.append(ch.name)
        if failed_field:
            notes.append(f"{path.name}: task status bei {len(failed_field)} Vorgängen nicht geändert "
                         f"(z. B. {failed_field[:3]})")
        if failed_color:
            notes.append(f"{path.name}: Farbmarkierung bei {len(failed_color)} Vorgängen fehlgeschlagen "
                         f"(Filter/Gruppierung in der Ansicht? z. B. {failed_color[:3]})")
        app.FileSave()
    finally:
        try:
            proj.Activate()
            app.FileCloseEx(PJ_DO_NOT_SAVE)
        except Exception:  # noqa: BLE001
            pass
    return notes


def build_master(app, master_path: Path, template_path: Path, subprojects, root_name: str,
                 table: str = "Eingabe") -> list[str]:
    """Master aus dem Template anlegen und Eingabedateien als verknüpfte Unterprojekte einfügen.

    ``subprojects``: [(Pfad, Suffix)] in Einfügereihenfolge.
    """
    notes = []
    app.FileOpenEx(str(template_path), True)
    app.FileSaveAs(str(master_path), PJ_MPP)
    master = app.ActiveProject
    try:
        app.OptionsViewEx(DisplayProjectSummaryTask=True)
    except Exception:  # noqa: BLE001
        pass
    # Platzhaltervorgänge des Templates entfernen; Zeile 0 = Projektsammelvorgang
    for i in range(master.Tasks.Count, 0, -1):
        t = master.Tasks(i)
        if t is not None:
            t.Delete()
    master.ProjectSummaryTask.Name = root_name
    try:
        master.BuiltinDocumentProperties("Title").Value = root_name
    except Exception:  # noqa: BLE001
        pass

    # Unterprojekte einzeln einfügen (Reihenfolge = Suffix). Eingeklappt eingefügt belegt jedes
    # Unterprojekt genau eine Zeile -> das nächste kommt in Zeile n (erste freie Zeile).
    for n, (path, _suffix) in enumerate(subprojects, start=1):
        app.SelectRow(Row=n, RowRelative=False)
        app.ConsolidateProjects(Filenames=str(path), NewWindow=False, AttachToSources=True,
                                HideSubtasks=True)

    # PSP-Code der eingefügten Zeilen = Dateisuffix
    by_name = {Path(p).name.lower(): s for p, s in subprojects}
    found = 0
    for i in range(1, master.Subprojects.Count + 1):
        sp = master.Subprojects(i)
        suffix = by_name.get(Path(str(sp.Path)).name.lower())
        if suffix is None:
            continue
        found += 1
        summary = sp.InsertedProjectSummary
        if str(summary.WBS) != str(suffix):
            try:
                summary.WBS = str(suffix)
            except Exception:  # noqa: BLE001
                notes.append(f"PSP-Code von '{summary.Name}' ist {summary.WBS}, Suffix {suffix} "
                             "ließ sich nicht setzen (PSP-Code-Maske?)")
    if found != len(subprojects):
        raise MppWriteError(f"Nur {found} von {len(subprojects)} Unterprojekten eingefügt")

    try:
        app.TableApply(table)
    except Exception:  # noqa: BLE001
        notes.append(f"Tabelle '{table}' konnte nicht angewendet werden")
    app.OutlineShowAllTasks()
    app.FileSave()
    return notes


def write_master_with_subprojects(master_path, template_path, subprojects, changes, root_name,
                                  out_dir, visible: bool = False) -> tuple[Path, Path, list[str]]:
    """Kompletter COM-Lauf. Gibt (Master, Sicherungsordner, Hinweise) zurück."""
    if not is_available():
        raise MppWriteError("MS-Project-Automatisierung nicht verfügbar (benötigt Windows, MS Project und pywin32).")
    import pythoncom
    import win32com.client

    master_path, template_path = Path(master_path).resolve(), Path(template_path).resolve()
    inputs = [Path(p).resolve() for p in changes] + [Path(p).resolve() for p, _ in subprojects]
    inputs = list(dict.fromkeys(inputs))
    backup = backup_inputs(inputs, Path(out_dir))
    if master_path.exists():
        master_path.unlink()  # sonst fragt MS Project nach Überschreiben

    pythoncom.CoInitialize()
    app = win32com.client.Dispatch("MSProject.Application")
    was_running = app.Projects.Count > 0 or bool(app.Visible)
    old_alerts = app.DisplayAlerts
    app.DisplayAlerts = False
    if not was_running:
        app.Visible = visible
    notes: list[str] = []
    try:
        for path, file_changes in changes.items():
            notes += apply_source_changes(app, Path(path).resolve(), file_changes)
        notes += build_master(app, master_path, template_path,
                              [(Path(p).resolve(), s) for p, s in subprojects], root_name)
        return master_path, backup, notes
    except MppWriteError:
        raise
    except Exception as exc:  # noqa: BLE001 – COM-Fehler verständlich weiterreichen
        raise MppWriteError(f"MS Project meldet einen Fehler: {exc} – Eingabedateien gesichert in {backup}") from exc
    finally:
        if was_running:  # nur das selbst geöffnete Master-Fenster schließen
            try:
                if str(app.ActiveProject.FullName).lower() == str(master_path).lower():
                    app.FileCloseEx(PJ_DO_NOT_SAVE)
            except Exception:  # noqa: BLE001
                pass
        for _ in range(app.Projects.Count if not was_running else 0):
            try:
                app.FileCloseEx(PJ_DO_NOT_SAVE)
            except Exception:  # noqa: BLE001
                break
        app.DisplayAlerts = old_alerts
        if not was_running:
            try:
                app.Quit(0)
            except Exception:  # noqa: BLE001
                pass
        pythoncom.CoUninitialize()
