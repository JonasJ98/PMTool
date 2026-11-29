"""Startfenster des MPP-Auswertungstools: Auswahl zwischen den Features.

    python -m mpptool.main gui                         # Startfenster mit Auswahl
    python -m mpptool.main gui --feature customer-timeline   # direkt in ein Feature

Neue Features werden nur in ``FEATURES`` eingetragen (Titel, Beschreibung, Fabrik für die Seite).
Jede Seite ist ein QWidget; hat sie ein Signal ``back_requested``, führt es zurück zur Auswahl.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

APP_TITLE = "MPP-Auswertungstool"

def make_timeline_page(parent=None, db_path: str | None = None) -> QWidget:
    """Bestehende Timeline-Oberfläche (PJM-Review) als Seite einbetten."""
    from .main_window import MainWindow
    page = MainWindow(db_path=db_path)
    page.setWindowFlags(Qt.Widget)  # QMainWindow als eingebettetes Widget (Menüleiste bleibt)
    return page


def make_customer_timeline_page(parent=None, db_path: str | None = None) -> QWidget:
    from .customer_timeline_page import CustomerTimelinePage
    return CustomerTimelinePage(parent)


@dataclass(frozen=True)
class Feature:
    key: str
    title: str
    description: str
    factory: Callable[..., QWidget]


FEATURES = [
    Feature("timeline", "Master Timeline / PJM-Review",
            "Wöchentliche Auswertung: Snapshots importieren, mit Vorwochen vergleichen, "
            "PJM-Review als PowerPoint oder PDF exportieren.", make_timeline_page),
    Feature("customer_timeline", "Master Customer Timeline",
            "Mehrere .mpp-Dateien eines Projekts zu PR_<Projektnummer>_MASTER_customer-timeline.mpp "
            "zusammenführen – Spalten und Layout aus dem Template.", make_customer_timeline_page),
]


class _FeatureCard(QFrame):
    def __init__(self, feature: Feature, on_open):
        super().__init__()
        self.setFrameShape(QFrame.StyledPanel)
        self.setObjectName("card")
        self.setStyleSheet("#card { border: 1px solid palette(mid); border-radius: 8px; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        title = QLabel(f"<h3>{feature.title}</h3>")
        desc = QLabel(feature.description)
        desc.setWordWrap(True)
        btn = QPushButton("Öffnen")
        btn.setMinimumHeight(32)
        btn.clicked.connect(lambda: on_open(feature.key))
        lay.addWidget(title)
        lay.addWidget(desc)
        lay.addStretch(1)
        lay.addSpacing(12)
        lay.addWidget(btn)


class LauncherWindow(QMainWindow):
    """Hauptfenster: Seite 0 = Feature-Auswahl, weitere Seiten werden beim ersten Öffnen erzeugt."""

    def __init__(self, features=FEATURES, db_path: str | None = None):
        super().__init__()
        self.db_path = db_path
        self.setWindowTitle(APP_TITLE)
        self.resize(1100, 760)
        self.features = {f.key: f for f in features}
        self.pages: dict[str, QWidget] = {}
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.stack.addWidget(self._build_home(features))

    def _build_home(self, features) -> QWidget:
        home = QWidget()
        lay = QVBoxLayout(home)
        lay.setContentsMargins(40, 32, 40, 32)
        lay.addWidget(QLabel(f"<h1>{APP_TITLE}</h1>"))
        lay.addWidget(QLabel("Was möchtest du tun?"))
        cards = QHBoxLayout()
        cards.setSpacing(24)
        for f in features:
            cards.addWidget(_FeatureCard(f, self.open_feature))
        lay.addLayout(cards)
        lay.addStretch()
        return home

    def open_feature(self, key: str):
        feature = self.features[key]
        page = self.pages.get(key)
        if page is None:
            try:
                page = feature.factory(self, db_path=self.db_path)
            except Exception as exc:  # noqa: BLE001
                QMessageBox.critical(self, feature.title, f"Konnte nicht geöffnet werden:\n{exc}")
                return
            if hasattr(page, "back_requested"):
                page.back_requested.connect(self.show_home)
            else:  # z. B. bestehende Timeline-Oberfläche: Rückweg über eine Leiste darüber
                page = self._with_back_bar(page)
            self.pages[key] = page
            self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)
        self.setWindowTitle(f"{APP_TITLE} – {feature.title}")

    def _with_back_bar(self, page: QWidget) -> QWidget:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 8, 8, 0)
        back = QPushButton("← Feature-Auswahl")
        back.clicked.connect(self.show_home)
        bar.addWidget(back)
        bar.addStretch()
        lay.addLayout(bar)
        lay.addWidget(page, stretch=1)
        return wrap

    def show_home(self):
        self.stack.setCurrentIndex(0)
        self.setWindowTitle(APP_TITLE)

    def closeEvent(self, event):
        busy = any(getattr(p, "is_busy", lambda: False)() for p in self.pages.values())
        if busy and QMessageBox.question(self, APP_TITLE, "Ein Lauf ist noch aktiv. Trotzdem beenden?") \
                != QMessageBox.Yes:
            event.ignore()
            return
        # eingebettete Fenster (z. B. Timeline-Oberfläche) sauber schließen: Worker abwarten, Store schließen
        for page in self.pages.values():
            for inner in page.findChildren(QMainWindow) + ([page] if isinstance(page, QMainWindow) else []):
                inner.close()
        super().closeEvent(event)


def main(argv=None) -> int:
    from .app import run
    return run()


if __name__ == "__main__":
    sys.exit(main())
