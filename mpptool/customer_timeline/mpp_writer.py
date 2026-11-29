"""MSPDI-XML -> .mpp über MS Project (COM-Automatisierung, nur Windows mit installiertem MS Project).

MPXJ kann .mpp lesen, aber nicht schreiben. Deshalb öffnet dieser Schritt die erzeugte
XML in MS Project, speichert sie als .mpp und kopiert Tabelle(n) und Ansicht(en) aus der
Template-.mpp per Organizer hinein – damit sieht die Ausgabe aus wie das Template
(Tabelle "Eingabe" mit Spaltentiteln und Feldern).

Konstanten laut Microsoft-Doku (Project VBA):
    PjOrganizer: pjViews = 0, pjTables = 1
    PjFileFormat: pjMPP = 0
"""
from __future__ import annotations

import sys
from pathlib import Path

PJ_VIEWS = 0
PJ_TABLES = 1
PJ_MPP = 0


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


def _find_project(app, path: Path):
    target = str(path.resolve()).lower()
    for i in range(1, app.Projects.Count + 1):
        p = app.Projects(i)
        if str(p.FullName).lower() == target:
            return p
    return None


def xml_to_mpp(xml_path: str | Path, mpp_path: str | Path, template_path: str | Path,
               tables=("Eingabe",), views=("Gantt-Diagramm",), apply_view="Gantt-Diagramm",
               apply_table="Eingabe", visible: bool = False, wbs: dict[int, str] | None = None,
               highlight: dict[tuple, list[int]] | None = None) -> Path:
    """XML in MS Project öffnen, als .mpp speichern, Tabellen/Ansichten aus dem Template übernehmen.

    ``wbs``: {Nr.: PSP-Code}. Wird nach dem Öffnen explizit gesetzt, damit MS Project die
    PSP-Codes nicht nach Gliederungsposition neu nummeriert (Dateiblock = Dateisuffix).
    ``highlight``: {RGB: [Nr.]} – Zelle Vorgangsname (Spalte task-ID) in dieser Farbe hinterlegen
    (Input/Output Milestones grün, Process Milestones ocker, jeweils inkl. Untervorgänge).
    """
    if not is_available():
        raise MppWriteError("MS-Project-Automatisierung nicht verfügbar (benötigt Windows, MS Project und pywin32).")
    import pythoncom
    import win32com.client

    xml_path, mpp_path, template_path = (Path(p).resolve() for p in (xml_path, mpp_path, template_path))
    if mpp_path.exists():
        mpp_path.unlink()  # sonst fragt MS Project nach Überschreiben

    pythoncom.CoInitialize()
    app = win32com.client.Dispatch("MSProject.Application")
    was_running = app.Projects.Count > 0 or bool(app.Visible)
    old_alerts = app.DisplayAlerts
    app.DisplayAlerts = False
    if not was_running:
        app.Visible = visible
    opened = []
    try:
        # 1) Template schreibgeschützt öffnen (Quelle für Organizer)
        tpl = _find_project(app, template_path)
        if tpl is None:
            app.FileOpenEx(str(template_path), True)
            tpl = app.ActiveProject
            opened.append(tpl)
        tpl_name = str(tpl.Name)

        # 2) XML öffnen und sofort als .mpp speichern (Ziel für Organizer)
        app.FileOpenEx(str(xml_path))
        master = app.ActiveProject
        opened.append(master)
        # Zeile 0 (Projektsammelvorgang) einblenden und PSP-Codes explizit setzen
        try:
            app.OptionsViewEx(DisplayProjectSummaryTask=True)
        except Exception:  # noqa: BLE001
            pass
        if wbs:
            failed = []
            for i in range(1, master.Tasks.Count + 1):
                t = master.Tasks(i)
                if t is None or int(t.ID) not in wbs:
                    continue
                if str(t.WBS) != wbs[int(t.ID)]:
                    try:
                        t.WBS = wbs[int(t.ID)]
                    except Exception:  # noqa: BLE001
                        failed.append(int(t.ID))
            if failed:
                raise MppWriteError(f"PSP-Code konnte für {len(failed)} Vorgänge nicht gesetzt werden "
                                    f"(Nr. {failed[:10]} …) – PSP-Code-Maske im Template prüfen")
        app.FileSaveAs(str(mpp_path), PJ_MPP)
        master_name = str(app.ActiveProject.Name)

        # 3) Tabellen und Ansichten aus dem Template übernehmen
        for t in tables:
            if not app.OrganizerMoveItem(PJ_TABLES, tpl_name, master_name, t, True):
                raise MppWriteError(f"Tabelle '{t}' konnte nicht aus dem Template übernommen werden")
        for v in views:
            app.OrganizerMoveItem(PJ_VIEWS, tpl_name, master_name, v, True)

        # 4) Ansicht/Tabelle aktivieren und speichern
        master.Activate()
        if apply_view:
            app.ViewApply(apply_view)
        if apply_table:
            app.TableApply(apply_table)

        # 5) Markierungen: Zelle Vorgangsname (Spalte task-ID) farbig hinterlegen
        if highlight:
            app.OutlineShowAllTasks()
            failed = []
            for (r, g, b), ids in highlight.items():
                cell_color = r + g * 256 + b * 65536  # VBA-RGB als Long
                for tid in ids:
                    try:
                        app.EditGoTo(ID=int(tid))
                        app.SelectTaskField(Row=0, Column="Name", RowRelative=True)
                        app.Font32Ex(CellColor=cell_color)
                    except Exception:  # noqa: BLE001
                        failed.append(int(tid))
            if failed:
                raise MppWriteError(f"Farbmarkierung für Nr. {failed[:10]} fehlgeschlagen")
        app.FileSave()
        return mpp_path
    except MppWriteError:
        raise
    except Exception as exc:  # noqa: BLE001 – COM-Fehler verständlich weiterreichen
        raise MppWriteError(f"MS Project meldet einen Fehler: {exc}") from exc
    finally:
        for p in reversed(opened):
            try:
                p.Activate()
                app.FileCloseEx(0)  # pjDoNotSave – gespeichert wurde oben explizit
            except Exception:  # noqa: BLE001
                pass
        app.DisplayAlerts = old_alerts
        if not was_running:
            try:
                app.Quit(0)
            except Exception:  # noqa: BLE001
                pass
        pythoncom.CoUninitialize()
