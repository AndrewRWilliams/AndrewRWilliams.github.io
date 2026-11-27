#!/usr/bin/env python3
"""Explicit public export from the private Career Inventory; no source files are changed."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Path to career_documents")
    parser.add_argument("--cv", action="store_true", help="Also regenerate the public PDF")
    args = parser.parse_args()
    source = args.source.resolve()
    sys.path.insert(0, str(source / "src"))
    # Run with the Career Documents virtualenv to reuse its validated parser and compiler.
    from career_documents.inventory import load_inventory, validate_inventory
    from career_documents.compiler import compile_profile, merge_nested, format_period
    import yaml

    items = load_inventory(source)
    errors = validate_inventory(items)
    if errors:
        raise ValueError("\n".join(errors))
    selection = json.loads((ROOT / "docs/public-content.json").read_text())
    # Resolve the private record locally without publishing its source identifier.
    stealth_roles = [value for value in items.values()
                     if value.kind == "role" and "cofounder" in value.id and "technical-lead" in value.id]
    if len(stealth_roles) != 1:
        raise ValueError("Expected one private founder role for the public Stealth alias")
    stealth_role_id = stealth_roles[0].id
    def item(item_id):
        if item_id == "role-stealth":
            item_id = stealth_role_id
        value = items[item_id]
        if value.readiness.value != "ready" or value.conflicts:
            raise ValueError(f"{item_id} is not ready or has unresolved conflicts")
        return value
    # Verified public corrections are versioned here; the private inventory is read-only.
    for item_id, overrides in selection.get("publication_overrides", {}).items():
        value = item(item_id)
        if "authors" in overrides:
            value.authors = overrides["authors"]
        if "authorship_annotations" in overrides:
            annotation_type = type(value.authorship_annotations[0])
            value.authorship_annotations = [annotation_type(**a) for a in overrides["authorship_annotations"]]
        for appearance in value.appearances:
            for key, corrected in overrides.get("appearances", {}).get(appearance.id, {}).items():
                if key not in {"date", "url", "status"}:
                    raise ValueError(f"Unsupported appearance override: {key}")
                setattr(appearance, key, corrected)
    papers = []
    for item_id in selection["publications"]:
        value = item(item_id)
        appearances = [
            {"venue": a.venue, "date": a.date, "status": a.status, "type": a.type, "url": a.url}
            for a in value.appearances
            if a.url and a.status in ("published", "accepted", "preprint", "extended abstract")
        ]
        if not appearances:
            raise ValueError(f"{item_id} has no public appearance")
        hide_accepted = selection.get("publication_overrides", {}).get(item_id, {}).get("hide_accepted_label", False)
        for appearance in appearances:
            appearance["display_status"] = "" if appearance["status"] == "published" or (hide_accepted and appearance["status"] == "accepted") else appearance["status"]
        priority = {"journal": 0, "conference": 1, "workshop": 2, "preprint": 3}
        primary = min(appearances, key=lambda a: priority.get(a["type"], 4))
        papers.append({
            "id": value.id, "title": value.title, "authors": value.authors,
            "group": "journals-conferences" if primary["type"] in ("journal", "conference") else "workshops" if primary["type"] == "workshop" else "other",
            "sort_date": max(a["date"] for a in appearances), "url": primary["url"],
            "appearances": appearances,
            "authorship_annotations": [a.model_dump() for a in value.authorship_annotations],
        })
    def dump(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    dump(ROOT / "_data/publications.json", papers)
    by_id = {paper["id"]: paper for paper in papers}
    roles = []
    for role_selection in selection["roles"]:
        options = role_selection if isinstance(role_selection, dict) else {"id": role_selection}
        item_id = options["id"]
        value = item(item_id)
        role = {"id": item_id, "title": options.get("title", value.title),
                "start": value.start, "end": value.end}
        if options.get("description"):
            role["description"] = options["description"]
        roles.append(role)
    dump(ROOT / "_data/career.json", {"roles": roles})
    for order, project in enumerate(selection["projects"]):
        value = item(project["id"])
        fragments = {f.id: f for f in value.fragments}
        body = []
        footnotes = {}
        def footnote_citation(match):
            key = project["slug"] + "-" + match[1]
            footnotes[key] = by_id[selection["citation_ids"][match[1]]]
            return "[^" + key + "]"
        for fragment_id in project["fragments"]:
            fragment = fragments[fragment_id]
            if fragment.readiness.value != "ready":
                raise ValueError(f"{value.id}/{fragment_id} is not ready")
            text = fragment.text
            for original, replacement in project.get("replacements", {}).items():
                text = text.replace(original, replacement)
            body.append(re.sub(r"(?<!!)\[(\d+)\](?!\()", footnote_citation, text))
        if footnotes:
            body.append("\n".join(
                "[^" + key + "]: [" + selection.get("footnote_labels", {}).get(paper["id"], paper["title"]) + "](" + paper["url"] + ")"
                for key, paper in footnotes.items()
            ))
        metadata = {
            "title": project.get("title", value.title), "source_id": value.id, "order": order,
            "publications": project.get("publications", [p for p in value.relationships if p in selection["publications"]]),
        }
        target = ROOT / "_projects" / (project["slug"] + ".md")
        target.parent.mkdir(exist_ok=True)
        target.write_text("---\n" + yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False)
                          + "---\n\n" + "\n\n".join(body) + "\n")
    if args.cv:
        # Compile in an isolated temporary copy. Keep generated files and private inputs
        # out of the website, and preserve all source worktree changes.
        with tempfile.TemporaryDirectory(prefix="public-cv-") as folder:
            stage = Path(folder)
            shutil.copytree(source / "inventory", stage / "inventory")
            shutil.copytree(source / "profiles", stage / "profiles")
            # Replace application-specific citation numbers with named paper links.
            # The mapping follows the original numbered publication selection.
            by_id = {paper["id"]: paper for paper in papers}
            def named_citation(match):
                paper = by_id[selection["citation_ids"][match[1]]]
                return "([" + paper["title"].split(":")[0] + "](" + paper["url"] + "))"
            for path in (stage / "inventory").rglob("*.md"):
                text = path.read_text()
                # Operate on the body only, preserving YAML metadata and provenance.
                pieces = text.split("---", 2)
                if len(pieces) == 3:
                    metadata = yaml.safe_load(pieces[1])
                    public_role = next((r for r in selection["roles"] if isinstance(r, dict)
                                        and item(r["id"]).id == metadata.get("id")), None)
                    if public_role and metadata.get("id") == stealth_role_id:
                        metadata["title"] = public_role.get("title", metadata["title"])
                        metadata["fragments"] = [{"id": "public-summary", "readiness": "ready"}]
                        pieces[2] = "\n## Fragment: public-summary\n\n" + public_role["description"] + "\n"
                    for project in selection["projects"]:
                        if project["id"] == metadata.get("id"):
                            for original, replacement in project.get("replacements", {}).items():
                                pieces[2] = pieces[2].replace(original, replacement)
                    override = selection.get("publication_overrides", {}).get(metadata.get("id"), {})
                    if "authors" in override:
                        metadata["authors"] = override["authors"]
                    if "authorship_annotations" in override:
                        metadata["authorship_annotations"] = override["authorship_annotations"]
                    for appearance in metadata.get("appearances", []):
                        appearance.update(override.get("appearances", {}).get(appearance["id"], {}))
                    pieces[1] = "\n" + yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False)
                    pieces[2] = re.sub(r"\[(\d+)\](?!\()", named_citation, pieces[2])
                    path.write_text("---".join(pieces))
            profile_path = stage / "profiles/academic-cv.yaml"
            profile = yaml.safe_load(profile_path.read_text())
            # Reuse the Google CV's design and bundled fonts, without its content.
            style = yaml.safe_load((source / selection["cv_style_source"]).read_text())
            profile["design"] = merge_nested(profile.get("design", {}), style.get("design", {}))
            if style.get("font_directory"):
                shutil.copytree(source / style["font_directory"], stage / "assets/fonts")
                profile["font_directory"] = "assets/fonts"
            profile["contact_channels"] = ["email", "location"]
            profile["include_references"] = False
            profile["named_months"] = True
            profile["headline"] = profile["headline"].replace("PhD", "Ph.D.")
            # Select one primary appearance per work, matching the research page.
            public_sections = []
            for section in profile["sections"]:
                if section["title"] in ("Research Objective", "Preprints and Forthcoming Work"):
                    continue
                if section["title"] == "Research Interests":
                    section["entries"] = next(s["entries"] for s in style["sections"] if s["title"] == "Research Interests")
                if section["title"].startswith("Publications —"):
                    group = "journals-conferences" if "Journals" in section["title"] else "workshops"
                    selected = sorted((p for p in papers if p["group"] == group),
                                      key=lambda p: (p["sort_date"], p["title"]), reverse=True)
                    section.pop("selector", None)
                    section["entries"] = []
                    for paper in selected:
                        value = item(paper["id"])
                        priority = {"journal": 0, "conference": 1, "workshop": 2, "preprint": 3}
                        appearance = min((a for a in value.appearances if a.url == paper["url"]),
                                         key=lambda a: priority.get(a.type, 4))
                        section["entries"].append({"item": value.id, "appearance": appearance.id})
                if section["title"] == "Research Projects":
                    section.pop("selector", None)
                    section["entries"] = [{"item": p["id"], "fragments": p["fragments"]}
                                          for p in selection["projects"] if p["id"] != "project-forecasting-agents"]
                    # Retain distinct earlier research in the full academic CV.
                    section["entries"] += [{"item": key} for key in ("project-covi", "project-universal-quantum-circuits")]
                if section["title"] == "Other Professional Experience":
                    public_sections.append({"title": "Research Experience", "entries": [
                        {"item": key, "fragments": fragments}
                        for key, fragments in selection["cv_research_roles"].items()]})
                    section.pop("selector", None)
                    section["entries"] = [{"item": value.id,
                                           "adaptation": selection.get("cv_role_adaptations", {}).get(value.id, {}),
                                           **({"fragments": selection["cv_role_fragments"][value.id]}
                                           if value.id in selection.get("cv_role_fragments", {}) else {})} for value in sorted(
                        (v for v in items.values() if v.kind == "role" and v.readiness.value == "ready"
                         and not v.conflicts and "teaching" not in v.tags
                         and v.id not in selection["cv_research_roles"]
                         and v.id not in {item(key).id for key in selection.get("cv_hidden_roles", [])}),
                        key=lambda v: v.start or v.date or "", reverse=True)]
                public_sections.append(section)
            profile["sections"] = public_sections
            # The public CV shares the same explicitly selected scholarly works.
            for path in (stage / "inventory/publications").glob("*.md"):
                data = path.read_text()
                match = re.search(r"^id: (.+)$", data, re.M)
                if match and match[1] not in selection["publications"]:
                    path.write_text(re.sub(r"^readiness: ready$", "readiness: inactive", data, count=1, flags=re.M))
            profile_path.write_text(yaml.safe_dump(profile, allow_unicode=True, sort_keys=False))
            compiled = compile_profile(stage, "academic-cv")
            document = yaml.safe_load(compiled.read_text())
            # Keep the full CV's pagination compact while sharing Google's typography.
            document["design"]["sections"] = {"space_between_regular_entries": "0.65em"}
            document["design"]["section_titles"] = {"space_above": "0.4cm"}
            sections = document["cv"]["sections"]
            for entry in sections["Research Projects"]:
                if entry["name"] == item("project-ai4gcc").title:
                    extension = next(h.split("Ongoing work extends", 1)[1] for h in entry["highlights"] if "Ongoing work extends" in h)
                    original_work = next(f.text for f in item("project-ai4gcc").fragments if f.id == "trade-negotiation-framework")
                    entry["highlights"] = [original_work, "Related ongoing work extends" + extension]
                for index, highlight in enumerate(entry.get("highlights") or []):
                    entry["highlights"][index] = highlight.replace("MSc research", "M.Sc. research")
            for entry in sections["Talks and Lectures"]:
                entry["name"] = entry["name"].replace("CoLM", "COLM")
            for entry in sections["Other Professional Experience"]:
                if entry["name"] == "Volunteer-Effort Coordinator — Canadian Federal Political Nomination Campaign":
                    entry["name"] = "Logistics Coordinator — Canadian Federal Political Nomination Campaign"
                if re.fullmatch(r"(\d{4})–\1", str(entry["date"])):
                    entry["date"] = int(str(entry["date"])[:4])
            for entry in sections["Academic and Administrative Experience"]:
                if re.fullmatch(r"(\d{4})–\1", str(entry["date"])):
                    entry["date"] = int(str(entry["date"])[:4])
            supervision = [e for e in sections["Academic and Administrative Experience"]
                           if e["name"] == "B.Eng. Thesis Advisor — Pierre Bongrand"]
            for entry in supervision:
                entry["name"] = "B.Eng. Thesis Advisor — Maastricht University"
                entry["highlights"] = [h.split("; the student later completed")[0].replace(
                    "Supervised a Maastricht University B.Eng. thesis", "Supervised Pierre Bongrand's B.Eng. thesis") + "."
                    for h in entry["highlights"]]
            sections["Academic and Administrative Experience"] = [e for e in sections["Academic and Administrative Experience"] if e not in supervision]
            sections["Research Supervision"] = supervision
            for entry in sections["Research Experience"]:
                if entry["name"] == "IVADO R2 Research Project":
                    entry["name"] = "Forecasting Agents — IVADO R2 Research Project"
            sections["Professional Experience"] = [e for e in sections["Other Professional Experience"] if "— Stealth" in e["name"]]
            sections["Other Professional Experience"] = [e for e in sections["Other Professional Experience"] if e not in sections["Professional Experience"]]
            for entry in sections["Education"]:
                entry["degree"] = {"PhD": "Ph.D.", "MSc": "M.Sc.", "BSc": "B.Sc."}.get(entry["degree"], entry["degree"])
                if entry["degree"] == "Ph.D.":
                    entry["institution"] = "Université de Montréal / Mila – Québec AI Institute"
            for section in public_sections:
                if section["title"].startswith("Publications —"):
                    for entry, chosen in zip(sections[section["title"]], section["entries"], strict=True):
                        appearance = next(a for a in item(chosen["item"]).appearances if a.id == chosen["appearance"])
                        hide_accepted = selection.get("publication_overrides", {}).get(chosen["item"], {}).get("hide_accepted_label", False)
                        if appearance.status == "accepted" and not hide_accepted:
                            entry["summary"] += " (accepted)"
            # Each body of research appears once, with project and affiliation periods
            # stated separately where their dates differ.
            research_roles = {chosen["item"]: entry for chosen, entry in zip(
                next(s["entries"] for s in public_sections if s["title"] == "Research Experience"),
                sections["Research Experience"], strict=True)}
            projects = {chosen["item"]: entry for chosen, entry in zip(
                next(s["entries"] for s in public_sections if s["title"] == "Research Projects"),
                sections["Research Projects"], strict=True)}
            combined = []
            for role_id, project_id, name, affiliation in (
                ("role-servicenow-visiting-researcher", "project-context-is-key",
                 "Context is Key (CiK) — ServiceNow Research", "Visiting Researcher"),
                ("role-yoshua-bengio-intern", "project-ai4gcc",
                 "AI for Global Climate Cooperation (AI4GCC) — Mila", "Research Intern under Prof. Yoshua Bengio"),
            ):
                role = research_roles[role_id]
                project = projects.pop(project_id)
                project["name"] = name
                project["summary"] = affiliation + ": " + str(role["date"])
                if project_id == "project-context-is-key":
                    outcomes = role["highlights"][0].split("; ", 1)[1]
                    project["highlights"] += [outcomes[0].upper() + outcomes[1:]] + role["highlights"][1:]
                else:
                    contribution = role["highlights"][0].split(" Subsequent work incorporated", 1)[0]
                    contribution = contribution.replace("economic systems and evaluation framework", "economic, trade, and negotiation frameworks")
                    icml = by_id["work-ai-global-climate-cooperation"]["url"]
                    contribution = contribution.rstrip(".") + " ([AI4GCC, ICML 2025](" + icml + "))."
                    project["highlights"] = [contribution] + project["highlights"][1:]
                combined.append((item(project_id).start, project))
            forecasting = research_roles["role-ivado-r2"]
            forecasting["name"] = "Forecasting Agents — IVADO R2"
            forecasting["summary"] = "IVADO R2 research project: " + str(forecasting["date"])
            forecasting["date"] = format_period(item("project-forecasting-agents"), True)
            combined.append((item("project-forecasting-agents").start, forecasting))
            for project_id, entry in projects.items():
                public_project = next((p for p in selection["projects"] if p["id"] == project_id), {})
                entry["name"] = public_project.get("title", entry["name"])
                combined.append((item(project_id).start, entry))
            combined += [(item("role-stealth").start, entry)
                         for entry in sections["Professional Experience"]]
            sections["Research and Professional Experience"] = [entry for _, entry in sorted(
                combined, key=lambda pair: pair[0] or "", reverse=True)]
            document["cv"]["headline"] = sections["Research Interests"][0]
            sections["Funding and Awards"] = sections["Funding and Recognition"]
            sections["Academic Service and Leadership"] = sections["Academic and Administrative Experience"] + sections["Service to the Profession"] + sections["Research Supervision"]
            for entry in sections["Academic Service and Leadership"]:
                if entry["name"] == "Professional Service":
                    entry["highlights"] = [h.replace("Organizer, ICML 2025 New In ML Workshop; reviewer,", "Reviewer,")
                                           for h in entry.get("highlights", [])]
            for name in ("Teaching Experience", "Academic Service and Leadership"):
                additions = selection.get("cv_service_entries", []) + selection.get("cv_course_entries", [])
                sections[name] = [addition["entry"] for addition in additions
                                  if addition["section"] == name] + sections[name]
            service = sections["Academic Service and Leadership"]
            aggregate = next(e for e in service if e["name"] == "Professional Service")
            appointments = [part.strip().rstrip(".") for h in aggregate["highlights"] for part in h.split(";")]
            reviews = [re.sub(r"^reviewer,\s*", "", part, flags=re.I)
                       for part in appointments if part.lower().startswith("reviewer,")]
            leadership = [next(e for e in service if e["name"].startswith("Member —")),
                          next(e for e in service if "New in ML Workshop" in e["name"])]
            symposium = next(p for p in appointments if p.startswith("organizer, AAAI"))
            leadership.append({"name": "Organizer — " + symposium.removeprefix("organizer, ").rsplit(" (", 1)[0], "date": 2023})
            competition = next(e for e in service if e["name"] == "Organizer — AI4GCC Competition")
            proceedings = next(p for p in appointments if p.startswith("organizer, AI4GCC Competition proceedings"))
            competition["highlights"].append(proceedings[0].upper() + proceedings[1:] + ".")
            leadership.append(competition)
            reading_group = next(p for p in appointments if p.startswith("co-organizer, Mila AI"))
            leadership.append({"name": "Co-organizer — " + reading_group.removeprefix("co-organizer, ").rsplit(" (", 1)[0], "date": "2020–2021"})
            mentoring = [e for e in service if e["name"].startswith(("Course Project Supervisor", "B.Eng. Thesis Advisor"))]
            def service_line(entry):
                line = "**" + entry["name"] + "**"
                if entry.get("date") and str(entry["date"]) not in entry["name"]:
                    line += " (" + str(entry["date"]) + ")"
                details = [entry.get("summary", "")] + entry.get("highlights", [])
                return line + "." + (" " + " ".join(p for p in details if p) if any(details) else "")
            sections["Academic Service and Leadership"] = [
                {"name": "Leadership and Organization", "highlights": [service_line(e) for e in leadership]},
                {"name": "Supervision and Mentoring", "highlights": [service_line(e) for e in mentoring]},
                {"name": "Peer Review", **selection.get("cv_peer_review", {"summary": "; ".join(reviews) + "."})},
            ]
            # Provenance belongs in the selection file, not the rendered CV entry.
            for key in ("sources", "notes"):
                sections["Academic Service and Leadership"][-1].pop(key, None)
            sections["Talks"] = sections["Talks and Lectures"]
            sections["Additional Experience"] = sections["Other Professional Experience"]
            sections["Skills and Languages"] = sections["Technical Skills"] + sections["Languages"]
            section_order = ["Education", "Research and Professional Experience",
                             "Publications — Journals and Conferences", "Publications — Symposia and Workshops",
                             "Funding and Awards", "Teaching Experience", "Academic Service and Leadership",
                             "Talks", "Additional Experience", "Skills and Languages"]
            document["cv"]["sections"] = {name: sections[name] for name in section_order if sections.get(name)}
            compiled.write_text(yaml.safe_dump(document, allow_unicode=True, sort_keys=False))
            cv_dir = ROOT / "assets/cv"
            cv_dir.mkdir(parents=True, exist_ok=True)
            pdf = stage / "Andrew_Williams_Academic_CV.pdf"
            rendercv = Path(sys.executable).parent / "rendercv"
            subprocess.run([str(rendercv), "render", str(compiled),
                            "--pdf-path", str(pdf),
                            "--markdown-path", str(stage / "cv.md"),
                            "--typst-path", str(stage / "cv.typ"),
                            "--dont-generate-html", "--dont-generate-png"],
                           cwd=stage, check=True)
            extracted = subprocess.check_output(["pdftotext", str(pdf), "-"], text=True)
            if len(extracted.strip()) < 100:
                raise ValueError("The generated PDF contains insufficient text")
            identity = yaml.safe_load((source / "inventory/identity.md").read_text().split("---", 2)[1])
            private_phone = re.sub(r"\D", "", identity["contacts"].get("phone", ""))
            if private_phone and private_phone in re.sub(r"\D", "", extracted):
                raise ValueError("Private phone number found in public PDF")
            private_brand = stealth_roles[0].title.split(" — ", 1)[-1].split(",", 1)[0]
            if private_brand.lower() in extracted.lower() or re.search(r"\[\d+\]", extracted):
                raise ValueError("Private branding or unresolved numeric citations found in public PDF")
            audit = ROOT / ".preview/cv-audit"
            audit.mkdir(parents=True, exist_ok=True)
            shutil.copy2(compiled, audit / "public-cv.yaml")
            shutil.copy2(stage / "cv.md", audit / "public-cv.md")
            shutil.copy2(pdf, cv_dir / pdf.name)
    print(f"Exported {len(papers)} publications and {len(selection['projects'])} projects.")


if __name__ == "__main__":
    main()
