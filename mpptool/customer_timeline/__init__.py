"""Master Customer Timeline – mehrere .mpp zu einer Master-Timeline im Template-Layout (ADR-002)."""
import tempfile
from pathlib import Path

from .export import export_mspdi, export_xlsx
from .fields import (Column, TEMPLATE_PATH, TemplateError, load_template_columns, mapping_from_template,
                     template_root_name)
from .merge import MergeResult, merge, read_projects
from .mpp_writer import MppWriteError, xml_to_mpp
from .mpp_writer import is_available as mpp_writer_available
from .project_number import FileSuffixError, ProjectNumberError, check_project_numbers, output_basename


def run(inputs, out_dir=".", template=None, only_customer_plan=False, manual_scheduling=True,
        include_source=True, mpp=True, xlsx=False, keep_xml=False) -> tuple[MergeResult, list[Path]]:
    """Komplette Pipeline.

    1. Spalten (Feldname + Spaltentitel) aus der Template-.mpp lesen
    2. Eingabedateien lesen und Projektnummern prüfen (``ProjectNumberError`` bei projektfremder Datei)
    3. Zusammenführen
    4. Ausgabe ``PR_<Projektnummer>_MASTER_customer-timeline.mpp`` (über MS Project); ``.xlsx`` optional.
       Ohne MS Project auf dem Rechner bleibt stattdessen die ``.xml`` liegen (Hinweis in ``warnings``).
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

    id_title = next((c.title for c in columns if c.data_field == "ID"), None)
    if mpp:
        mpp_path, xml_target = out_dir / f"{base}.mpp", out_dir / f"{base}.xml"
        if mpp_writer_available():
            with tempfile.TemporaryDirectory() as tmp:
                xml_tmp = Path(tmp) / f"{base}.xml"
                export_mspdi(result, xml_tmp, template_path=template, manual_scheduling=manual_scheduling)
                wbs = {mt.master_id: mt.wbs for mt in result.tasks}
                highlight = {}  # RGB -> [Nr.]
                for r in result.rows:
                    if r["_highlight"] and id_title:
                        highlight.setdefault(r["_highlight"], []).append(r[id_title])
                try:
                    written.append(xml_to_mpp(xml_tmp, mpp_path, template, wbs=wbs, highlight=highlight))
                except MppWriteError as exc:
                    xml_target.write_bytes(xml_tmp.read_bytes())
                    written.append(xml_target)
                    result.warnings.append(f"{exc} – stattdessen {xml_target.name} geschrieben "
                                           "(in MS Project öffnen und als .mpp speichern).")
                else:
                    if keep_xml:
                        xml_target.write_bytes(xml_tmp.read_bytes())
                        written.append(xml_target)
        else:
            export_mspdi(result, xml_target, template_path=template, manual_scheduling=manual_scheduling)
            written.append(xml_target)
            result.warnings.append(f"MS Project nicht verfügbar – {xml_target.name} statt {mpp_path.name} "
                                   "geschrieben (in MS Project öffnen und als .mpp speichern).")
    if xlsx:
        written.append(export_xlsx(result, out_dir / f"{base}.xlsx", include_source=include_source))
    return result, written


__all__ = ["Column", "FileSuffixError", "TemplateError", "template_root_name", "TEMPLATE_PATH", "MergeResult", "MppWriteError", "ProjectNumberError",
           "check_project_numbers", "export_mspdi", "export_xlsx", "load_template_columns",
           "mapping_from_template", "merge", "output_basename", "read_projects", "run", "xml_to_mpp"]
