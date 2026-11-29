"""GUI-Tests (offscreen): Feature-Auswahl und Customer-Timeline-Seite."""
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402

from mpptool.gui import launcher  # noqa: E402
from mpptool.gui.customer_timeline_page import CustomerTimelinePage  # noqa: E402
from test_customer_timeline import _make_project  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_home_lists_features(app):
    win = launcher.LauncherWindow()
    labels = [w.text() for w in win.stack.widget(0).findChildren(QtWidgets.QLabel)]
    assert any("Master Customer Timeline" in t for t in labels)
    assert any("PJM-Review" in t for t in labels)


def test_open_customer_timeline_and_back(app):
    win = launcher.LauncherWindow()
    win.open_feature("customer_timeline")
    page = win.stack.currentWidget()
    assert isinstance(page, CustomerTimelinePage)
    page.back_requested.emit()
    assert win.stack.currentIndex() == 0


def test_open_timeline_embeds_main_window(app, tmp_path):
    from mpptool.gui.main_window import MainWindow
    win = launcher.LauncherWindow(db_path=str(tmp_path / "t.sqlite"))
    win.open_feature("timeline")
    assert win.stack.currentIndex() == 1
    assert win.stack.currentWidget().findChild(MainWindow) is not None
    win.show_home()
    win.open_feature("timeline")  # zweites Öffnen nutzt dieselbe Seite
    assert win.stack.count() == 2


def test_failing_feature_shows_message(app, monkeypatch):
    def broken(parent=None, db_path=None):
        raise RuntimeError("kaputt")
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "critical", lambda *a, **k: shown.append(a[2]))
    win = launcher.LauncherWindow(features=[launcher.Feature("x", "X", "", broken)])
    win.open_feature("x")
    assert shown and "kaputt" in shown[0] and win.stack.currentIndex() == 0


def _wait_until_idle(page, timeout_ms=60000):
    loop = QEventLoop()
    timer = QTimer()
    timer.timeout.connect(lambda: (not page.is_busy()) and loop.quit())
    timer.start(50)
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()


def test_page_runs_merge_and_reports_errors(app, tmp_path, monkeypatch):
    a = _make_project(tmp_path / "PR_1234567_01.xml", "A")
    b = _make_project(tmp_path / "PR_1234567_02.xml", "B")
    page = CustomerTimelinePage()
    page.add_paths([b, a, a])  # doppelt + unsortiert
    assert [p.name for p in page.input_paths()] == ["PR_1234567_01.xml", "PR_1234567_02.xml"]
    assert page.lbl_check.text().startswith("✓")
    page.out_dir.setText(str(tmp_path / "out"))
    page.opt_xlsx.setChecked(True)
    page._start()
    _wait_until_idle(page)
    assert (tmp_path / "out" / "PR_1234567_MASTER_customer-timeline.xlsx").exists()
    assert "Geschrieben" in page.log.toPlainText()

    # projektfremde Datei: Vorabhinweis in der Liste und Fehlermeldung aus dem Lauf
    c = _make_project(tmp_path / "PR_7654321_03.xml", "C")
    page2 = CustomerTimelinePage()
    errors = []
    monkeypatch.setattr(page2, "_failed", lambda t, m, d: errors.append((t, m)))
    page2.add_paths([a, c])
    assert "Unterschiedliche Projektnummern" in page2.lbl_check.text()
    page2.out_dir.setText(str(tmp_path / "out2"))
    page2._start()
    _wait_until_idle(page2)
    assert errors and errors[0][0] == "Projektfremde Datei" and "7654321" in errors[0][1]
