"""Einstiegspunkt der Desktop-Anwendung: Startfenster mit Feature-Auswahl."""
from __future__ import annotations

import sys


def run(db_path: str | None = None, feature: str | None = None) -> int:
    """GUI starten. ``feature`` (z. B. ``"timeline"``, ``"customer-timeline"``) öffnet direkt ein Feature."""
    from PySide6.QtWidgets import QApplication

    from .launcher import LauncherWindow

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("MPP-Auswertungstool")
    win = LauncherWindow(db_path=db_path)
    if feature:
        win.open_feature(feature.replace("-", "_"))
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
