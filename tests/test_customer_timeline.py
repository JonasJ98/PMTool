"""Tests Master Customer Timeline (E-02) – synthetische MSPDI-Dateien, keine Kundendaten nötig.

Optional gegen echte Dateien: Umgebungsvariable CT_REAL_DIR auf einen Ordner mit .mpp setzen.
"""
import os
from pathlib import Path

import pytest
from openpyxl import load_workbook

from mpptool.customer_timeline import (FileSuffixError, ProjectNumberError, check_project_numbers, load_template_columns, merge,
                                      output_basename, read_projects, run)
from mpptool.customer_timeline.mpp_writer import is_available as mpp_writer_available
from mpptool.customer_timeline.fields import TemplateError
from mpptool.customer_timeline.merge import mpxj_pkg, read_project


def m_num(v):
    from java.lang import Double
    return Double(float(v))


def _make_project(path: Path, prefix: str, subproject_file: str | None = None):
    m = mpxj_pkg()
    from org.mpxj.mspdi import MSPDIWriter
    from java.time import LocalDateTime

    p = m.ProjectFile()
    p.getProjectProperties().setProjectTitle(f"Plan {prefix}")
    summ = p.addTask()
    summ.setName(f"{prefix} Milestones")
    summ.set(m.TaskField.TEXT4, "in progress")  # Sammelvorgang mit Status in der Quelle
    tasks = []
    for i in range(3):
        t = summ.addTask()
        t.setName("Kick-Off" if i == 0 else f"{prefix}-Task {i}")  # doppelter Name über Dateien
        t.setStart(LocalDateTime.of(2025, 1, 6 + i, 8, 0))
        t.setFinish(LocalDateTime.of(2025, 1, 6 + i, 17, 0))
        t.setDuration(m.Duration.getInstance(1, m.TimeUnit.DAYS))
        t.set(m.TaskField.TEXT18, "MultiUSE")
        t.set(m.TaskField.TEXT8, f"Machine-{prefix}")
        t.set(m.TaskField.TEXT21, "2618946")
        t.set(m.TaskField.TEXT22, f"40{i}")
        t.set(m.TaskField.TEXT4, ["closed", "open", "open overdue"][i])
        t.setPercentageComplete(m_num(100 if i == 1 else 0))  # Task 1: erledigt, aber noch "open"
        t.set(m.TaskField.FLAG1, i == 0)
        t.set(m.TaskField.TEXT10, f"comment {prefix}{i}")
        tasks.append(t)
    tasks[1].addPredecessor(m.Relation.Builder().predecessorTask(tasks[0]).type(m.RelationType.FINISH_START))
    tasks[2].addPredecessor(m.Relation.Builder().predecessorTask(tasks[1]).type(m.RelationType.START_START)
                            .lag(m.Duration.getInstance(2, m.TimeUnit.DAYS)))
    r = p.addResource()
    r.setName(f"RES_{prefix}")
    tasks[0].addResourceAssignment(r)
    if subproject_file:
        sp = p.addTask()
        sp.setName("Placeholder subproject")
        sp.setSubprojectFile(subproject_file)
    MSPDIWriter().write(p, str(path))
    return path


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    d = tmp_path_factory.mktemp("ct")
    b = _make_project(d / "PR_1234567_02.xml", "B")
    a = _make_project(d / "PR_1234567_01.xml", "A", subproject_file=r"\\server\share\PR_1234567_02.xml")
    return [a, b]


def test_template_columns_exact():
    cols, _ = load_template_columns()
    # Erwartung = Inhalt der Tabelle "Eingabe" in der Template-.mpp (Stand 29.11.2026)
    assert [c.title for c in cols] == [
        "Nr.", "PSP-Code", "machinery group", "machine", "SAP-Nr.", "SAP net.nr", "task-ID", "duration",
        "start date", "due date", "predecessor", "successor", "ressources", "task status",
        "customer plan", "comment"]
    assert [(c.title, c.field_name) for c in cols][2:7] == [
        ("machinery group", "Text18"), ("machine", "Text8"), ("SAP-Nr.", "Text21"),
        ("SAP net.nr", "Text22"), ("task-ID", "Vorgangsname")]
    assert ("task status", "Text4") in [(c.title, c.field_name) for c in cols]
    assert ("customer plan", "Attribut1") in [(c.title, c.field_name) for c in cols]
    assert ("comment", "Text10") in [(c.title, c.field_name) for c in cols]


def test_merge_ids_relations_and_subproject_dedupe(files):
    cols, _ = load_template_columns()
    res = merge(read_projects(files), cols)
    rows = res.rows
    # Zeile 0 + 2 Dateiblöcke + je 1 Sammelvorgang + 3 Vorgänge; Unterdatei-Platzhalter (= Eingabe B) übersprungen
    assert len(rows) == 1 + 2 * (1 + 1 + 3)
    assert [r["Nr."] for r in rows] == list(range(0, len(rows)))
    assert rows[0]["task-ID"] == "MASTER_customer-timeline" and rows[0]["PSP-Code"] == "0"
    assert any("keine Doppelung" in w for w in res.warnings)
    by_name = {r["task-ID"]: r for r in rows}
    t1, t2 = by_name["A-Task 1"], by_name["A-Task 2"]
    kickoff_a = next(r for r in rows if r["task-ID"] == "Kick-Off" and r["_source_file"] == "PR_1234567_01.xml")
    assert t1["predecessor"] == str(kickoff_a["Nr."])
    assert t2["predecessor"] == f"{t1['Nr.']}SS+2d"
    assert t1["machinery group"] == "MultiUSE" and t1["machine"] == "Machine-A"
    assert t1["SAP-Nr."] == "2618946" and t1["SAP net.nr"] == "401"
    assert t1["task status"] == "closed" and kickoff_a["customer plan"] is True  # 100 % -> closed
    assert t1["comment"] == "comment A1" and kickoff_a["ressources"] == "RES_A"
    assert rows[1]["PSP-Code"] == "1" and t1["PSP-Code"] == "1.1.2"


def test_wbs_follows_file_suffix_and_errors(tmp_path):
    f5 = _make_project(tmp_path / "PR_1234567_05.xml", "E")
    f1 = _make_project(tmp_path / "PR_1234567_01.xml", "F")
    res = merge(read_projects([f5, f1]))  # Reihenfolge der Eingabe egal -> sortiert nach Suffix
    blocks = [r for r in res.rows if r["_file_block"] and not r["_root"]]
    assert [b["PSP-Code"] for b in blocks] == ["1", "5"]
    assert any(r["PSP-Code"] == "5.1.3" for r in res.rows)
    dup = _make_project(tmp_path / "x" / "PR_1234567_05.xml", "G") if (tmp_path / "x").mkdir() is None else None
    with pytest.raises(FileSuffixError):
        merge(read_projects([f5, dup]))
    nosuffix = _make_project(tmp_path / "PR_1234567.xml", "H")
    with pytest.raises(FileSuffixError):
        merge(read_projects([f5, nosuffix]))


def test_highlight_rules():
    from mpptool.customer_timeline.fields import highlight_color
    green, ochre = (146, 208, 80), (255, 192, 0)
    assert highlight_color("Input Milestones") == green
    assert highlight_color("Output Milestones RAD Isolatoren") == green
    assert highlight_color("Optima Process Milestones") == ochre
    sm = ("Single Machines (Basic Eng. --> MS5-Ready for Comm.)", "MUF - MultiUse Filler")
    assert highlight_color("Machine Milestones (Input)", sm) == green
    assert highlight_color("Machine Milestones (Ouput)", sm) == green  # Tippfehler in Quelldatei
    assert highlight_color("Maschine Milestones (Output)", sm) == green
    # nur bei Single Machines
    assert highlight_color("Machine Milestones (Input)") is None
    assert highlight_color("Machine Milestones (Input)", ("Commissioning Single Machines",)) is None
    assert highlight_color("Milestones Overview") is None and highlight_color("Customer Milestones") is None


def test_highlight_inherited_by_subtasks(tmp_path):
    m = mpxj_pkg()
    from org.mpxj.mspdi import MSPDIWriter
    p = m.ProjectFile()
    s = p.addTask(); s.setName("Optima Process Milestones")
    c = s.addTask(); c.setName("Unterpunkt"); cc = c.addTask(); cc.setName("Unter-Unterpunkt")
    o = p.addTask(); o.setName("Sonstiges")
    f = tmp_path / "PR_1234567_01.xml"; MSPDIWriter().write(p, str(f))
    rows = {r["task-ID"]: r["_highlight"] for r in merge(read_projects([f])).rows}
    assert rows["Optima Process Milestones"] == rows["Unterpunkt"] == rows["Unter-Unterpunkt"] == (255, 192, 0)
    assert rows["Sonstiges"] is None


def test_only_customer_plan(files):
    res = merge(read_projects(files), only_customer_plan=True)
    leaf = [r for r in res.rows if not r["_summary"] and not r["_file_block"]]
    assert leaf and all(r["customer plan"] for r in leaf)


def test_exports_roundtrip(files, tmp_path):
    res, written = run(files, tmp_path)
    assert not any(p.suffix == '.xlsx' for p in written)  # Standard: nur .mpp
    res, written = run(files, tmp_path, xlsx=True)
    xlsx, xml = tmp_path / "PR_1234567_MASTER_customer-timeline.xlsx", tmp_path / "PR_1234567_MASTER_customer-timeline.xml"
    # ohne MS Project (Linux/CI): .xml statt .mpp + Hinweis; mit MS Project: .mpp
    if mpp_writer_available():
        assert tmp_path / "PR_1234567_MASTER_customer-timeline.mpp" in written
        res, written = run(files, tmp_path, xlsx=True, keep_xml=True)
    assert {xlsx, xml} <= set(written) and res.project_number == "1234567"
    ws = load_workbook(xlsx).active
    cols, _ = load_template_columns()
    assert [ws.cell(1, i + 1).value for i in range(len(cols))] == [c.field_name for c in cols]
    assert [ws.cell(2, i + 1).value for i in range(len(cols))] == [c.title for c in cols]
    # Gefärbt werden ausschließlich Zellen der Spalte task-ID
    name_col = next(i for i, c in enumerate(cols, start=1) if c.data_field == "NAME")
    for row in ws.iter_rows():
        for cell in row:
            if cell.fill is not None and cell.fill.fill_type:
                assert cell.column == name_col

    m = mpxj_pkg()
    master = read_project(xml)
    tasks = [t for t in master.getTasks() if t.getID() is not None and int(t.getID()) > 0]
    assert len(tasks) == len(res.rows) - 1  # ohne Zeile 0
    root = next(t for t in master.getTasks() if t.getID() is not None and int(t.getID()) == 0)
    assert str(root.getName()) == "MASTER_customer-timeline" and str(root.getWBS()) == "0"
    assert [str(t.getWBS()) for t in tasks if t.getOutlineLevel() == 1] == ["1", "2"]
    aliases = {str(c.getFieldType()): str(c.getAlias()) for c in master.getCustomFields() if c.getAlias()}
    assert aliases["Text18"] == "machinery group" and aliases["Flag1"] == "customer plan"
    t = next(t for t in tasks if str(t.getName()) == "A-Task 2")
    assert str(t.get(m.TaskField.TEXT8)) == "Machine-A"
    preds = [str(r.getPredecessorTask().getName()) for r in t.getPredecessors()]
    assert preds == ["A-Task 1"]


def test_template_without_table_raises(files):
    # MSPDI-Dateien enthalten keine Tabellendefinitionen -> kein stilles Ausweichen auf feste Spalten
    with pytest.raises(TemplateError):
        load_template_columns(files[0])
    with pytest.raises(TemplateError):
        load_template_columns("gibt_es_nicht.mpp")


def test_output_name_from_template():
    assert output_basename("2618946", "PR_xxxxxxx_MASTER_customer-timeline.mpp") == "PR_2618946_MASTER_customer-timeline"


def test_foreign_project_raises_with_numbers(files, tmp_path):
    foreign = _make_project(tmp_path / "PR_7654321_01.xml", "C")
    with pytest.raises(ProjectNumberError) as e:
        check_project_numbers(read_projects(files + [foreign]))
    msg = str(e.value)
    assert "1234567" in msg and "7654321" in msg and "PR_7654321_01.xml" in msg and "projektfremd" in msg


def test_number_from_sap_field_when_filename_has_none(tmp_path):
    f = _make_project(tmp_path / "Planung_ohne_Nummer.xml", "D")
    nr, hints = check_project_numbers(read_projects([f]))
    assert nr == "2618946"


@pytest.mark.skipif(not os.environ.get("CT_REAL_DIR"), reason="CT_REAL_DIR nicht gesetzt")
def test_real_files_fields_identical():
    files = sorted(Path(os.environ["CT_REAL_DIR"]).glob("*.mpp"))
    res = merge(read_projects(files), load_template_columns()[0])
    assert sum(1 for mt in res.tasks if mt.task is not None) > 0


def test_summary_tasks_have_no_task_status(files, tmp_path):
    """task status nur bei Einzelaufgaben; Sammelvorgänge (auch Zeile 0, Dateiblöcke) bleiben leer."""
    cols, _ = load_template_columns()
    status = next(c for c in cols if c.title == "task status")
    res, _ = run(files, tmp_path, xlsx=True, keep_xml=True)
    summaries = [r for r in res.rows if r["_summary"]]
    leaves = [r for r in res.rows if not r["_summary"]]
    assert summaries and all(r[status.title] in (None, "") for r in summaries)
    assert any(r[status.title] for r in leaves)  # Einzelaufgaben behalten ihren Status

    m = mpxj_pkg()
    master = read_project(tmp_path / "PR_1234567_MASTER_customer-timeline.xml")
    for t in master.getTasks():
        if t.getID() is None:
            continue
        v = t.get(m.TaskField.TEXT4)
        if t.hasChildTasks() or int(t.getID()) == 0:
            assert v is None or str(v) == "", f"Sammelvorgang {t.getWBS()} hat task status {v}"

    ws = load_workbook(tmp_path / "PR_1234567_MASTER_customer-timeline.xlsx").active
    col = [c.title for c in cols].index("task status") + 1
    name_col = next(i for i, c in enumerate(cols, start=1) if c.data_field == "NAME")
    assert ws.cell(3, col).value in (None, "")  # Zeile 0
    names = {r[cols[name_col - 1].title]: r for r in res.rows}
    assert names["A Milestones"]["_summary"] and names["A Milestones"][status.title] in (None, "")


def test_done_status_rule():
    from mpptool.customer_timeline.fields import done_status
    assert done_status("open", 100) == "closed"
    assert done_status("Open Overdue", 100.0) == "closed overdue"
    assert done_status("open", 99) is None and done_status("open revised", 100) is None
    assert done_status("closed", 100) is None and done_status(None, 100) is None


def test_status_closed_when_complete_and_source_changes(files):
    from mpptool.customer_timeline.merge import source_changes, subproject_order
    cols, _ = load_template_columns()
    srcs = read_projects(files)
    res = merge(srcs, cols)
    by_name = {r["task-ID"]: r for r in res.rows}
    assert by_name["A-Task 1"]["task status"] == "closed"          # 100 % + open
    assert by_name["A-Task 2"]["task status"] == "open overdue"    # 0 % bleibt
    assert by_name["A Milestones"]["task status"] in (None, "")
    ch = {p.name: {c.name: c for c in v} for p, v in source_changes(res).items()}
    a = ch["PR_1234567_01.xml"]
    assert (a["A-Task 1"].field, a["A-Task 1"].old_value, a["A-Task 1"].value) == ("Text4", "open", "closed")
    assert a["A Milestones"].value == "" and a["A Milestones"].old_value == "in progress"
    assert "A-Task 2" not in a                                     # nichts zu ändern
    order, nested = subproject_order(srcs)
    # _02 steckt als Unterprojekt in _01 -> nicht zusätzlich oben einfügen
    assert [p.name for p, _ in order] == ["PR_1234567_01.xml"] and nested == [("pr_1234567_02.xml", "PR_1234567_01.xml")]


def test_master_with_subprojects_com_flow(tmp_path, monkeypatch):
    """COM-Ablauf gegen ein Fake-MS-Project: Sicherung, Änderungen je Datei, Unterprojekte, PSP = Suffix."""
    from mpptool.customer_timeline import mpp_writer
    from mpptool.customer_timeline.merge import SourceChange
    calls = []

    class Task:
        def __init__(self, uid, tid=1, name="t", wbs="1"):
            self.UniqueID, self.ID, self.Name, self.WBS, self.fields = uid, tid, name, wbs, {}
        def SetField(self, fid, v): self.fields[fid] = v; calls.append(("SetField", self.UniqueID, fid, v))
        def Delete(self): calls.append(("Delete", self.Name))

    class Tasks:
        def __init__(self, items): self.items = items
        @property
        def Count(self): return len(self.items)
        def __call__(self, i): return self.items[i - 1]
        def UniqueID(self, uid): return next(t for t in self.items if t.UniqueID == uid)

    class Sub:
        def __init__(self, path, n): self.Path, self.InsertedProjectSummary = str(path), Task(0, name=Path(path).stem, wbs=str(n))

    class Subs:
        def __init__(self): self.items = []
        @property
        def Count(self): return len(self.items)
        def __call__(self, i): return self.items[i - 1]

    class Proj:
        def __init__(self, full): self.FullName, self.Tasks, self.Subprojects = full, Tasks([Task(7, 3, "x"), Task(1, 1, "ph")]), Subs()
        ProjectSummaryTask = Task(0)
        def Activate(self): pass

    class App:
        DisplayAlerts, Visible = True, False
        def __init__(self): self.Projects, self.ActiveProject = Tasks([]), None
        def FileOpenEx(self, name, ro=False): self.ActiveProject = Proj(name); calls.append(("open", Path(name).name, ro))
        def FileSaveAs(self, name, fmt): self.ActiveProject.FullName = name; calls.append(("saveas", Path(name).name))
        def FileSave(self): calls.append(("save", Path(self.ActiveProject.FullName).name))
        def FileCloseEx(self, s): calls.append(("close",))
        def FieldNameToFieldConstant(self, name, t): return {"Text4": 188743734}[name]
        def SelectRow(self, Row, RowRelative): calls.append(("row", Row))
        def ConsolidateProjects(self, Filenames, NewWindow, AttachToSources, HideSubtasks):
            assert NewWindow is False and AttachToSources is True
            subs = self.ActiveProject.Subprojects
            subs.items.append(Sub(Filenames, subs.Count + 1))
            calls.append(("insert", Path(Filenames).name))
        def __getattr__(self, name):  # übrige Befehle (EditGoTo, Font32Ex, …) protokollieren
            return lambda *a, **k: calls.append((name, k))

    app = App()
    import types, sys
    fake_win32 = types.SimpleNamespace(client=types.SimpleNamespace(Dispatch=lambda n: app))
    monkeypatch.setitem(sys.modules, "win32com", fake_win32)
    monkeypatch.setitem(sys.modules, "win32com.client", fake_win32.client)
    monkeypatch.setitem(sys.modules, "pythoncom", types.SimpleNamespace(CoInitialize=lambda: None, CoUninitialize=lambda: None))
    monkeypatch.setattr(mpp_writer, "is_available", lambda: True)

    f1, f5 = tmp_path / "PR_1_01.mpp", tmp_path / "PR_1_05.mpp"
    f1.write_bytes(b"a"); f5.write_bytes(b"b")
    changes = {f1: [SourceChange(7, 3, "x", field="Text4", value="closed", old_value="open", color=(146, 208, 80))]}
    master, backup, notes = mpp_writer.write_master_with_subprojects(
        tmp_path / "out" / "PR_1_MASTER.mpp", tmp_path / "tpl.mpp", [(f1, 1), (f5, 5)], changes,
        "MASTER_customer-timeline", tmp_path / "out")
    assert sorted(p.name for p in backup.iterdir()) == ["PR_1_01.mpp", "PR_1_05.mpp"]
    assert ("SetField", 7, 188743734, "closed") in calls
    assert any(c[0] == "Font32Ex" and c[1] == {"CellColor": 146 + 208 * 256 + 80 * 65536} for c in calls)
    assert [c[1] for c in calls if c[0] == "insert"] == ["PR_1_01.mpp", "PR_1_05.mpp"]
    assert [c[1] for c in calls if c[0] == "row"] == [1, 2]
    # Quelle zuerst geändert und gespeichert, dann Master
    order = [c for c in calls if c[0] in ("open", "save", "insert")]
    assert order[0] == ("open", "PR_1_01.mpp", False) and order[1] == ("save", "PR_1_01.mpp")
    assert not notes or all("PSP" not in n for n in notes)
