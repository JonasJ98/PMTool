"""CLI: python -m mpptool.customer_timeline <dateien.mpp ...> [-d ausgabeordner]

Erzeugt PR_<Projektnummer>_MASTER_customer-timeline.mpp (über MS Project). Excel optional mit --xlsx.
Exit-Code 2 bei projektfremden Dateien (Projektnummern werden angezeigt).
"""
import argparse
import sys
from pathlib import Path

from . import FileSuffixError, ProjectNumberError, run


def main(argv=None):
    ap = argparse.ArgumentParser(prog="customer-timeline",
                                 description="Mehrere .mpp desselben Projekts zu einer Master Customer Timeline "
                                             "im Template-Layout zusammenführen")
    ap.add_argument("inputs", nargs="+", type=Path, help=".mpp-Dateien (Reihenfolge = Reihenfolge im Master)")
    ap.add_argument("-d", "--ausgabe-ordner", type=Path, default=Path("."), help="Zielordner (Standard: aktueller)")
    ap.add_argument("--template", type=Path, help="abweichende Template-.mpp (Standard: mitgelieferte)")
    ap.add_argument("--nur-kundenplan", action="store_true",
                    help="nur Vorgänge mit customer plan = Yes (plus deren Sammelvorgänge)")
    ap.add_argument("--auto-planung", action="store_true",
                    help="Planungsmodus der Quelle übernehmen statt 'manuell geplant'")
    ap.add_argument("--ohne-herkunft", action="store_true", help="Herkunftsspalten in Excel (--xlsx) weglassen")
    ap.add_argument("--xlsx", action="store_true", help="zusätzlich Excel-Ausgabe")
    ap.add_argument("--xml-behalten", action="store_true", help="Zwischendatei .xml zusätzlich ablegen")
    a = ap.parse_args(argv)
    try:
        res, written = run(a.inputs, a.ausgabe_ordner, a.template, a.nur_kundenplan, not a.auto_planung,
                           not a.ohne_herkunft, mpp=True, xlsx=a.xlsx, keep_xml=a.xml_behalten)
    except (ProjectNumberError, FileSuffixError) as e:
        print(f"FEHLER: {e}", file=sys.stderr)
        return 2
    n = sum(1 for mt in res.tasks if mt.task is not None)
    print(f"Projekt {res.project_number}: {len(a.inputs)} Dateien, {n} Vorgänge übernommen.")
    for w in res.warnings:
        print("Hinweis:", w)
    for p in written:
        print("Geschrieben:", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
