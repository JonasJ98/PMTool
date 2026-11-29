"""Master Customer Timeline – mehrere .mpp zu einer Master-Timeline im Template-Layout (ADR-002)."""
from pathlib import Path

from .export import export_mspdi, export_xlsx
from .fields import (Column, TEMPLATE_PATH, TemplateError, load_template_columns, mapping_from_template,
                     template_root_name)
from .merge import MergeResult, merge, read_projects, source_changes, subproject_order
from .mpp_writer import MppWriteError, write_master_with_subprojects
from .mpp_writer import is_available as mpp_writer_available
from .project_number import FileSuffixError, ProjectNumberError, check_project_numbers, output_basename


def run(inputs, out_dir=".", template=None, only_customer_plan=False, manual_scheduling=True,
        include_source=True, mpp=True, xlsx=False, keep_xml=False) -> tuple[MergeResult, list[Path]]:
    """Komplette Pipeline.

    1. Spalten (Feldname + Spaltentitel) aus der Template-.mpp lesen
    2. Eingabedateien lesen und Projektnummern prüfen (``ProjectNumberError`` bei projektfremder Datei)
    3. Zusammenführen
    4. Ausgabe ``PR_<Projektnummer>_MASTER_customer-timeline.mpp`` über MS Project: Eingabedateien
       werden gesichert, die Regeln IN den Eingabedateien angewendet und diese als verknüpfte
       Unterprojekte eingefügt (ADR-004). ``.xlsx`` optional.
       Ohne MS Project entsteht stattdessen eine ``.xml`` mit Kopie als Block (Hinweis in ``warnings``).
    """
    template = Path(template) if template else TEMPLATE_PATH
    columns, _ = load_template_columns(template)
    sources = read_projects(inputs)
    project_number, hints = check_project_numbers(sources)

    result = merge(sources, columns, only_customer_plan=only_customer_plan,
                   root_name=template_root_name(template))
    result.project_number = project_number
    result.warnings = hints + result.warnings

    base = output_basename(project_number, template)
    if only_customer_plan:
        base += "_nur-Kundenplan"
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []

    if mpp:
        mpp_path, xml_target = out_dir / f"{base}.mpp", out_dir / f"{base}.xml"
        if mpp_writer_available():
            changes = source_changes(result)
            subprojects, nested = subproject_order(sources)
            for name, parent in nested:
                result.warnings.append(f"{name} ist bereits Unterprojekt von {parent} – wird nicht zusätzlich "
                                       "oben eingefügt (keine Doppelung)")
            try:
                master, backup, notes = write_master_with_subprojects(
                    mpp_path, template, subprojects, changes, template_root_name(template), out_dir)
            except MppWriteError as exc:
                export_mspdi(result, xml_target, template_path=template, manual_scheduling=manual_scheduling)
                written.append(xml_target)
                result.warnings.append(f"{exc} – stattdessen {xml_target.name} (Kopie als Block) geschrieben.")
            else:
                written.append(master)
                n = sum(len(v) for v in changes.values())
                result.warnings.append(f"Eingabedateien als Unterprojekte verknüpft; {n} Änderungen in den "
                                       f"Eingabedateien gespeichert. Sicherung: {backup}")
                result.warnings += notes
                if keep_xml:
                    export_mspdi(result, xml_target, template_path=template, manual_scheduling=manual_scheduling)
                    written.append(xml_target)
        else:
            export_mspdi(result, xml_target, template_path=template, manual_scheduling=manual_scheduling)
            written.append(xml_target)
            result.warnings.append(f"MS Project nicht verfügbar – {xml_target.name} statt {mpp_path.name} "
                                   "geschrieben (Kopie als Block, keine Unterprojekte; in MS Project öffnen "
                                   "und als .mpp speichern).")
    if xlsx:
        written.append(export_xlsx(result, out_dir / f"{base}.xlsx", include_source=include_source))
    return result, written


__all__ = ["Column", "FileSuffixError", "TemplateError", "template_root_name", "TEMPLATE_PATH", "MergeResult", "MppWriteError", "ProjectNumberError",
           "check_project_numbers", "export_mspdi", "export_xlsx", "load_template_columns",
           "mapping_from_template", "merge", "output_basename", "read_projects", "run", "source_changes", "write_master_with_subprojects"]
