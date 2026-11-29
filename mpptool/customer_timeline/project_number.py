"""Projektnummer: Erkennung, Konsistenzprüfung der Eingabedateien, Ausgabe-Dateiname.

Quelle der Projektnummer (in dieser Reihenfolge):
1. Dateiname nach Namenskonvention ``PR_<Projektnummer>_...`` (wie Template
   ``PR_xxxxxxx_MASTER_customer-timeline.mpp``)
2. Ersatzweise der häufigste Wert im Feld SAP-Nr. (Text21) der Vorgänge
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

FILENAME_RE = re.compile(r"(?:^|[^A-Za-z0-9])PR_(\d{5,})(?=_|\.|$)", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(r"x{3,}", re.IGNORECASE)
NUMBER_RE = re.compile(r"\d{5,}")


SUFFIX_RE = re.compile(r"PR_\d{5,}_(\d+)(?=[_.]|$)", re.IGNORECASE)


class ProjectNumberError(ValueError):
    """Eingabedateien gehören nicht (eindeutig) zum selben Projekt."""


class FileSuffixError(ValueError):
    """Dateisuffix (-> PSP-Code des Dateiblocks) fehlt oder ist doppelt."""


def file_suffix(path: str | Path) -> int | None:
    """``PR_2618946_05.mpp`` -> 5 (numerisches Suffix = PSP-Code des Dateiblocks)."""
    m = SUFFIX_RE.search(Path(path).name)
    return int(m.group(1)) if m else None


def file_suffixes(sources) -> dict[int, int]:
    """{id(source): Suffix}; Fehler bei fehlendem oder doppeltem Suffix."""
    result, by_suffix, missing = {}, {}, []
    for s in sources:
        n = file_suffix(s.path)
        if n is None:
            missing.append(s.path.name)
            continue
        by_suffix.setdefault(n, []).append(s.path.name)
        result[id(s)] = n
    dups = {n: names for n, names in by_suffix.items() if len(names) > 1}
    if missing or dups:
        lines = [f"  {name}: kein Suffix (erwartet PR_<Projektnummer>_<Nr>.mpp)" for name in missing]
        lines += [f"  PSP-Code {n} mehrfach: {', '.join(names)}" for n, names in sorted(dups.items())]
        raise FileSuffixError("Der PSP-Code je Datei wird aus dem numerischen Dateisuffix gebildet und "
                              "muss eindeutig sein:\n" + "\n".join(lines))
    return result


def number_from_filename(path: str | Path) -> str | None:
    m = FILENAME_RE.search(Path(path).name)
    return m.group(1) if m else None


def number_from_sap_field(project) -> str | None:
    """Häufigste Projektnummer im Feld SAP-Nr. (Text21), z. B. '2618946 ' -> '2618946'."""
    from .merge import mpxj_pkg

    m = mpxj_pkg()
    found = Counter()
    for t in project.getTasks():
        v = t.get(m.TaskField.TEXT21)
        if v is not None:
            n = NUMBER_RE.search(str(v))
            if n:
                found[n.group(0)] += 1
    return found.most_common(1)[0][0] if found else None


def detect(source) -> tuple[str | None, str]:
    """(Projektnummer, Herkunft) für eine ``SourceProject``."""
    nr = number_from_filename(source.path)
    if nr:
        return nr, "Dateiname"
    nr = number_from_sap_field(source.project)
    return (nr, "SAP-Nr. (Text21)") if nr else (None, "nicht erkennbar")


def check_project_numbers(sources) -> tuple[str, list[str]]:
    """Gemeinsame Projektnummer aller Eingabedateien ermitteln.

    Wirft ``ProjectNumberError`` mit allen gelesenen Projektnummern, wenn eine Datei
    keine oder eine abweichende Nummer hat. Liefert (Projektnummer, Hinweise).
    """
    detected = [(s, *detect(s)) for s in sources]
    numbers = Counter(nr for _, nr, _ in detected if nr)
    unknown = [s for s, nr, _ in detected if not nr]

    if len(numbers) != 1 or unknown:
        main = numbers.most_common(1)[0][0] if numbers else None
        lines = []
        for s, nr, origin in detected:
            mark = ""
            if nr is None:
                mark = "   <-- keine Projektnummer erkennbar"
            elif len(numbers) > 1 and nr != main:
                mark = "   <-- projektfremd?"
            lines.append(f"  {s.path.name}: {nr or '–'} ({origin}){mark}")
        found = ", ".join(f"{n} ({c} Datei{'en' if c > 1 else ''})" for n, c in numbers.most_common()) or "keine"
        reason = ("Die Eingabedateien gehören zu unterschiedlichen Projekten."
                  if len(numbers) > 1 else "Für mindestens eine Eingabedatei ist keine Projektnummer erkennbar.")
        raise ProjectNumberError(
            f"{reason}\nGelesene Projektnummern: {found}\n" + "\n".join(lines)
            + "\nBitte nur Dateien desselben Projekts (bzw. dessen Unterprojekte) zusammenführen."
        )

    nr = next(iter(numbers))
    hints = []
    for s, _, origin in detected:  # Plausibilisierung Dateiname <-> SAP-Nr.
        if origin == "Dateiname":
            sap = number_from_sap_field(s.project)
            if sap and sap != nr:
                hints.append(f"{s.path.name}: Projektnummer laut Dateiname {nr}, "
                             f"häufigste SAP-Nr. (Text21) aber {sap}")
    return nr, hints


def output_basename(project_number: str, template_path: str | Path) -> str:
    """'PR_xxxxxxx_MASTER_customer-timeline' -> 'PR_2618946_MASTER_customer-timeline'."""
    stem = Path(template_path).stem
    if not PLACEHOLDER_RE.search(stem):
        return f"PR_{project_number}_MASTER_customer-timeline"
    return PLACEHOLDER_RE.sub(project_number, stem, count=1)
