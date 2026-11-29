"""Oberfläche für die Master Customer Timeline (E-02).

Eigenständige Seite neben dem Timeline-Tool (ADR-002): Eingabedateien wählen, optional Template
und Ausgabeordner ändern, Optionen setzen, Master erstellen. Die Verarbeitung läuft in einem
Hintergrund-Thread, damit die Oberfläche beim JVM-Start und beim MS-Project-Schritt bedienbar bleibt.
"""
from __future__ import annotations

import subprocess
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout,
                               QWidget)

from mpptool.customer_timeline.fields import TEMPLATE_PATH
from mpptool.customer_timeline.project_number import file_suffix, number_from_filename

MPP_FILTER = "MS-Project-Dateien (*.mpp *.xml);;Alle Dateien (*)"


class _Worker(QObject):
    """Führt ``customer_timeline.run`` im Hintergrund aus."""

    finished = Signal(object, list)     # MergeResult, geschriebene Dateien
    failed = Signal(str, str, str)      # Titel, Meldung, Details
    log = Signal(str)

    def __init__(self, kwargs: dict):
        super().__init__()
        self.kwargs = kwargs

    def run(self):
        # Import erst hier: startet die JVM nicht schon beim Öffnen des Tools.
        from mpptool.customer_timeline import (FileSuffixError, ProjectNumberError, TemplateError,
                                               run)
        try:
            self.log.emit("Lese Template und Eingabedateien …")
            result, written = run(**self.kwargs)
        except ProjectNumberError as exc:
            self.failed.emit("Projektfremde Datei", str(exc), "")
        except FileSuffixError as exc:
            self.failed.emit("Dateinamen prüfen", str(exc), "")
        except TemplateError as exc:
            self.failed.emit("Template ungültig", str(exc), "")
        except Exception as exc:  # noqa: BLE001 – alles Unerwartete mit Details anzeigen
            self.failed.emit("Fehler beim Erstellen", str(exc), traceback.format_exc())
        else:
            self.finished.emit(result, written)


class CustomerTimelinePage(QWidget):
    """Seite „Master Customer Timeline“. ``back_requested`` führt zurück zur Feature-Auswahl."""

    back_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread: QThread | None = None
        self._worker: _Worker | None = None
        self._written: list[Path] = []
        self._build_ui()
        self._refresh()

    # ------------------------------------------------------------------ Aufbau
    def _build_ui(self):
        root = QVBoxLayout(self)

        head = QHBoxLayout()
        self.btn_back = QPushButton("← Feature-Auswahl")
        self.btn_back.clicked.connect(self.back_requested.emit)
        title = QLabel("<h2>Master Customer Timeline</h2>")
        head.addWidget(self.btn_back)
        head.addSpacing(12)
        head.addWidget(title)
        head.addStretch()
        root.addLayout(head)
        root.addWidget(QLabel(
            "Fasst mehrere .mpp-Dateien eines Projekts zu "
            "<b>PR_&lt;Projektnummer&gt;_MASTER_customer-timeline.mpp</b> zusammen "
            "(Spalten und Layout aus dem Template)."))

        # 1. Eingabedateien
        box_in = QGroupBox("1. Eingabedateien (PR_<Projektnummer>_<Suffix>.mpp)")
        lay_in = QVBoxLayout(box_in)
        self.files = QListWidget()
        self.files.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.files.setAcceptDrops(True)
        self.files.dragEnterEvent = self._drag_enter
        self.files.dragMoveEvent = self._drag_enter
        self.files.dropEvent = self._drop
        lay_in.addWidget(self.files)
        row = QHBoxLayout()
        self.btn_add = QPushButton("Dateien hinzufügen …")
        self.btn_remove = QPushButton("Entfernen")
        self.btn_clear = QPushButton("Liste leeren")
        self.btn_add.clicked.connect(self._add_files)
        self.btn_remove.clicked.connect(self._remove_selected)
        self.btn_clear.clicked.connect(self._clear)
        for b in (self.btn_add, self.btn_remove, self.btn_clear):
            row.addWidget(b)
        row.addStretch()
        self.lbl_check = QLabel()
        row.addWidget(self.lbl_check)
        lay_in.addLayout(row)
        note = QLabel("ℹ Die Dateien werden als <b>verknüpfte Unterprojekte</b> eingefügt. Die Regeln "
                      "(task status, Farben) werden dazu <b>in den Eingabedateien gespeichert</b>; vorher "
                      "legt das Tool eine Sicherung im Ausgabeordner an.")
        note.setWordWrap(True)
        lay_in.addWidget(note)
        root.addWidget(box_in, stretch=2)

        # 2. Ausgabe und Template
        box_out = QGroupBox("2. Ausgabe")
        form = QFormLayout(box_out)
        self.out_dir = QLineEdit()
        self.out_dir.setPlaceholderText("Ordner der ersten Eingabedatei")
        form.addRow("Ausgabeordner:", self._with_browse(self.out_dir, self._pick_out_dir))
        self.template = QLineEdit()
        self.template.setPlaceholderText(f"Standard: {TEMPLATE_PATH.name}")
        form.addRow("Template (optional):", self._with_browse(self.template, self._pick_template))
        root.addWidget(box_out)

        # 3. Optionen
        box_opt = QGroupBox("3. Optionen")
        lay_opt = QVBoxLayout(box_opt)
        self.opt_customer = QCheckBox("Nur Vorgänge mit customer plan = Ja")
        self.opt_xlsx = QCheckBox("Zusätzlich Excel-Datei erstellen")
        self.opt_source = QCheckBox("Excel: Herkunftsspalten (Datei, Nr., PSP) anhängen")
        self.opt_source.setChecked(True)
        self.opt_xml = QCheckBox("MSPDI-XML zusätzlich behalten")
        self.opt_auto = QCheckBox("Planungsmodus der Quelle übernehmen (Standard: manuell geplant)")
        self.opt_xlsx.toggled.connect(self.opt_source.setEnabled)
        self.opt_source.setEnabled(False)
        for w in (self.opt_customer, self.opt_xlsx, self.opt_source, self.opt_xml, self.opt_auto):
            lay_opt.addWidget(w)
        root.addWidget(box_opt)

        # Start + Fortschritt
        run_row = QHBoxLayout()
        self.btn_run = QPushButton("Master erstellen")
        self.btn_run.setMinimumHeight(36)
        self.btn_run.clicked.connect(self._start)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        self.btn_open = QPushButton("Ausgabeordner öffnen")
        self.btn_open.setEnabled(False)
        self.btn_open.clicked.connect(self._open_out_dir)
        run_row.addWidget(self.btn_run)
        run_row.addWidget(self.progress, stretch=1)
        run_row.addWidget(self.btn_open)
        root.addLayout(run_row)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("Protokoll")
        root.addWidget(self.log, stretch=1)

    def _with_browse(self, edit: QLineEdit, slot) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        btn = QPushButton("…")
        btn.setFixedWidth(32)
        btn.clicked.connect(slot)
        lay.addWidget(edit)
        lay.addWidget(btn)
        return w

    # ------------------------------------------------------------------ Dateiliste
    def input_paths(self) -> list[Path]:
        return [Path(self.files.item(i).data(Qt.UserRole)) for i in range(self.files.count())]

    def add_paths(self, paths):
        known = {str(p) for p in self.input_paths()}
        for p in map(Path, paths):
            if str(p) in known or p.suffix.lower() not in (".mpp", ".xml"):
                continue
            known.add(str(p))
            item = QListWidgetItem()
            item.setData(Qt.UserRole, str(p))
            self.files.addItem(item)
        self._sort_and_label()
        self._refresh()

    def _sort_and_label(self):
        paths = sorted(self.input_paths(), key=lambda p: (file_suffix(p) is None, file_suffix(p) or 0, p.name))
        self.files.clear()
        for p in paths:
            nr, suf = number_from_filename(p), file_suffix(p)
            info = f"Projekt {nr or '?'} · PSP-Code {suf if suf is not None else '?'}"
            item = QListWidgetItem(f"{p.name}    ({info})")
            item.setData(Qt.UserRole, str(p))
            item.setToolTip(str(p))
            self.files.addItem(item)

    def _add_files(self):
        start = str(self.input_paths()[0].parent) if self.input_paths() else ""
        paths, _ = QFileDialog.getOpenFileNames(self, "Eingabedateien wählen", start, MPP_FILTER)
        if paths:
            self.add_paths(paths)

    def _remove_selected(self):
        for item in self.files.selectedItems():
            self.files.takeItem(self.files.row(item))
        self._refresh()

    def _clear(self):
        self.files.clear()
        self._refresh()

    def _drag_enter(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def _drop(self, event):
        self.add_paths(u.toLocalFile() for u in event.mimeData().urls())
        event.acceptProposedAction()

    def _refresh(self):
        """Vorabprüfung im Dateinamen; die verbindliche Prüfung (inkl. SAP-Nr.) macht ``run``."""
        paths = self.input_paths()
        numbers = {number_from_filename(p) for p in paths}
        suffixes = [file_suffix(p) for p in paths]
        if not paths:
            msg, ok = "Noch keine Dateien gewählt", False
        elif len(numbers - {None}) > 1:
            msg, ok = "⚠ Unterschiedliche Projektnummern: " + ", ".join(sorted(numbers - {None})), False
        elif None in suffixes or len(set(suffixes)) != len(suffixes):
            msg, ok = "⚠ Suffix fehlt oder ist doppelt", False
        else:
            nr = next(iter(numbers - {None}), "?")
            msg, ok = f"✓ {len(paths)} Dateien, Projekt {nr}", True
        self.lbl_check.setText(msg)
        self.lbl_check.setStyleSheet("" if ok else "color: #b45309;")
        busy = self._thread is not None
        self.btn_run.setEnabled(bool(paths) and not busy)
        for w in (self.btn_add, self.btn_remove, self.btn_clear, self.btn_back):
            w.setEnabled(not busy)

    # ------------------------------------------------------------------ Auswahl-Dialoge
    def _pick_out_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Ausgabeordner wählen", self.out_dir.text())
        if d:
            self.out_dir.setText(d)

    def _pick_template(self):
        f, _ = QFileDialog.getOpenFileName(self, "Template wählen", str(TEMPLATE_PATH.parent),
                                           "MS-Project-Dateien (*.mpp)")
        if f:
            self.template.setText(f)

    def _target_dir(self) -> Path:
        if self.out_dir.text().strip():
            return Path(self.out_dir.text().strip())
        return self.input_paths()[0].parent

    def _open_out_dir(self):
        d = self._target_dir()
        if sys.platform == "win32" and self._written:
            subprocess.Popen(["explorer", "/select,", str(self._written[0])])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    # ------------------------------------------------------------------ Ausführen
    def _start(self):
        kwargs = dict(
            inputs=self.input_paths(),
            out_dir=self._target_dir(),
            template=self.template.text().strip() or None,
            only_customer_plan=self.opt_customer.isChecked(),
            manual_scheduling=not self.opt_auto.isChecked(),
            include_source=self.opt_source.isChecked(),
            xlsx=self.opt_xlsx.isChecked(),
            keep_xml=self.opt_xml.isChecked(),
        )
        self.log.clear()
        self._written = []
        self.btn_open.setEnabled(False)
        self.progress.setVisible(True)

        self._thread = QThread(self)
        self._worker = _Worker(kwargs)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.log.connect(self.log.appendPlainText)
        self._worker.finished.connect(self._done)
        self._worker.failed.connect(self._failed)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._cleanup)
        self._refresh()
        self._thread.start()

    def _done(self, result, written):
        self._written = [Path(p) for p in written]
        blocks = sum(1 for mt in result.tasks if mt.level == 1)
        tasks = sum(1 for mt in result.tasks if mt.task is not None)
        self.log.appendPlainText(f"Projekt {result.project_number}: {blocks} Dateien, {tasks} Vorgänge übernommen.")
        for w in result.warnings:
            self.log.appendPlainText(f"Hinweis: {w}")
        for p in self._written:
            self.log.appendPlainText(f"Geschrieben: {p}")
        self.btn_open.setEnabled(bool(self._written))

    def _failed(self, title, message, details):
        self.log.appendPlainText(f"{title}: {message}")
        box = QMessageBox(QMessageBox.Critical, title, message, parent=self)
        if details:
            box.setDetailedText(details)
        box.exec()

    def _cleanup(self):
        self.progress.setVisible(False)
        self._worker.deleteLater()
        self._thread.deleteLater()
        self._worker, self._thread = None, None
        self._refresh()

    def is_busy(self) -> bool:
        return self._thread is not None
