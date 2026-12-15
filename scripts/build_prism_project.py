#!/usr/bin/env python3
"""Prepare, run and independently verify GraphPad Prism 10/11 XY projects."""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

DEFAULT_TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "cbc_6metrics_style_template.prism"
DEFAULT_METRICS = ("PLT", "WBC", "NEU", "LYM", "RBC", "HGB")
X_TITLES = {"Time (hours)": "Time (Hours)", "Time (days)": "Time (Days)"}
KINDS = ("pct_baseline", "delta_pct", "absolute")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def metric_list(names):
    if isinstance(names, str):
        names = [name.strip() for name in names.split(",")]
    names = list(names)
    require(names and len({name.casefold() for name in names}) == len(names),
            "Select a nonempty list of unique metric titles")
    for name in names:
        require(re.fullmatch(r"[A-Za-z0-9_-]+", name) and
                not re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM\d|LPT\d)", name),
                f"Unsafe metric name for PZC/CSV: {name!r}")
    return names


def decimal_cell(text):
    if text == "":
        return None
    try:
        number = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"Expected decimal or empty field, found {text!r}") from exc
    require(number.is_finite(), f"Nonfinite measurement {text!r}")
    return number


@dataclass
class Table:
    header: list[str]
    ids: list[str]
    rows: list[list[str]]
    groups: list[str]
    width: int


def read_tsv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    require(len(rows) >= 3 and len(rows[0]) > 1 and all(len(r) == len(rows[0]) for r in rows),
            f"{path.name}: keep both headers and all trailing replicate columns")
    header, ids, *values = rows
    require(header[0] in X_TITLES and ids[0] == "X", f"{path.name}: invalid X header")
    header[0] = X_TITLES[header[0]]
    groups = [g for g in header[1:] if g]
    require(groups and len(set(groups)) == len(groups), f"{path.name}: missing or duplicate group")
    width, remainder = divmod(len(header)-1, len(groups))
    require(not remainder and header[1::width] == groups, f"{path.name}: unequal group widths")
    animals = [a for a in ids[1:] if a]
    require(len(animals) == len(set(animals)), f"{path.name}: duplicate animal ID")
    for start in range(1, len(ids), width):
        sub = ids[start:start+width]
        require(sub[0] and sub == sorted(sub, key=lambda a: not a),
                f"{path.name}: animal IDs must precede empty padding")
    for i, row in enumerate(values, 3):
        require(row[0], f"{path.name}: missing X at row {i}")
        for j, value in enumerate(row):
            require(ids[j] or not value, f"{path.name}: occupied padding at row {i}, col {j+1}")
            decimal_cell(value)
    return Table(header, ids, values, groups, width)


def load_tables(folder, metrics=None, kind=None):
    folder = Path(folder)
    require(folder.is_dir(), f"Missing Prism TSV directory: {folder}")
    if not kind:
        found = [k for k in KINDS[:2] if any(folder.glob(f"*_{k}.tsv"))]
        require(len(found) == 1, "Expected one relative TSV series. Specify --kind explicitly.")
        kind = found[0]
    suffix = f"_{kind}.tsv"
    if metrics is None:
        names = {p.name[:-len(suffix)] for p in folder.glob(f"*{suffix}")}
        metrics = [m for m in DEFAULT_METRICS if m in names] + sorted(names - set(DEFAULT_METRICS))
    tables = {}
    signature = None
    for metric in metric_list(metrics):
        table = read_tsv(folder / (metric + suffix))
        layout = table.header, table.ids, [decimal_cell(row[0]) for row in table.rows]
        require(signature is None or layout == signature, f"{metric}: inconsistent groups, IDs or X")
        signature = layout
        tables[metric] = table
    return tables, kind


def read_json(archive, path):
    return json.loads(archive.read(path).decode("utf-8-sig"))


def put_json(archive, path, value):
    archive.writestr(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def title(obj):
    value = obj.get("title", "")
    if isinstance(value, dict):
        return value.get("string", value.get("text", ""))
    return value


def sheet_path(section, uid):
    require(isinstance(uid, str) and re.fullmatch(r"[\w-]+", uid), "Invalid sheet identifier")
    root = "data/sheets" if section == "data" else section
    return f"{root}/{uid}/sheet.json"


def data_path(uid):
    require(isinstance(uid, str) and re.fullmatch(r"[\w-]+", uid), "Invalid data set identifier")
    return f"data/sets/{uid}.json"


def table_path(uid):
    require(isinstance(uid, str) and re.fullmatch(r"[\w-]+", uid), "Invalid table identifier")
    return f"data/tables/{uid}/"


def load_sheet(archive, section, uid):
    sheet = read_json(archive, sheet_path(section, uid))
    require(sheet.get("uid", uid) == uid, f"Wrong sheet uid in {section}/{uid}")
    return sheet


def select_sheets(archive, doc, section, metrics):
    selected = {}
    for uid in doc["sheets"][section]:
        sheet = load_sheet(archive, section, uid)
        name = title(sheet)
        if name in metrics:
            require(name not in selected, f"More than one {section} sheet titled {name}")
            selected[name] = uid
    missing = [m for m in metrics if m not in selected]
    require(not missing, f"Reference lacks matching {section} sheet(s): {', '.join(missing)}. "
                         "Supply --reference-prism with one XY table and graph per selected title.")
    return [selected[m] for m in metrics]


def sanitize_document(doc, sheets, titles):
    # Retain format compatibility and style. Drop histories, unrelated sheets and file references.
    keep = ("@class", "$id", "formatVersion", "minFormatVersion", "minPrismVersion",
            "compatibility", "customColors", "uid")
    clean = {k: doc[k] for k in keep if k in doc}
    for key in ("createdBy", "modifiedBy"):
        if key in doc:
            clean[key] = {k: doc[key][k] for k in ("name", "version", "platform") if k in doc[key]}
            clean[key]["user"] = "template"
    for key in ("creationDate", "modificationDate"):
        if key in doc:
            clean[key] = datetime.fromtimestamp(0, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    clean["sheets"] = sheets
    clean["sheetAttributesMap"] = {uid: {"title": name} for uid, name in titles.items()}
    selected = {"data": sheets["data"][0], "graph": sheets["graphs"][0]}
    if sheets.get("info"):
        selected["info"] = sheets["info"][0]
    clean["uiSettings"] = {"currentSheetType": "Graph", "viewMode": "sheet",
                           "currentSheets": selected, "nextDataSheetNumber": len(sheets["data"])+1}
    return clean


def empty_dataset(source, uid, label, width=None):
    clean = {k: source[k] for k in ("@class", "$id", "fenID", "format", "attributes") if k in source}
    clean.update(uid=uid, title=label)
    replicates = source.get("replicates") or [r["replicate"] for r in source.get("replicate ranges", [])]
    rep = deepcopy(replicates[0]) if replicates else {"@class": "DriverReplicate", "valueType": "real"}
    rep = {k: v for k, v in rep.items() if k in ("@class", "valueType", "commonAttributes",
                                                "maxWidth", "decimalsLength", "significantDigitsCount")}
    rep.update(firstRow=-1, lastRow=-1)
    if width is None:
        clean["replicates"] = [rep]
    else:
        clean["format"] = "y_replicates"
        clean["replicates"] = [rep] * width
    return clean


def blank_data_sheet(src, dest, sheet, layout, next_fen):
    """Keep original set IDs where possible so Prism can reuse the style bindings."""
    table = sheet["table"]
    require(table.get("format", "xy") == "xy" and table.get("xDataSet") and table.get("dataSets"),
            f"{title(sheet)}: expected an XY table")
    old = table["dataSets"]
    width = layout.width if layout else table.get("replicatesCount", 1)
    groups = layout.groups if layout else [f"Group {n+1}" for n in range(len(old))]
    x_title = layout.header[0] if layout else X_TITLES["Time (hours)"]
    x = table["xDataSet"]
    put_json(dest, data_path(x), empty_dataset(read_json(src, data_path(x)), x, x_title))
    ids = []
    for i, label in enumerate(groups):
        source = read_json(src, data_path(old[min(i, len(old)-1)]))
        uid = old[i] if i < len(old) else str(uuid.uuid4()).upper()
        if i >= len(old):
            source["fenID"] = next(next_fen)
        put_json(dest, data_path(uid), empty_dataset(source, uid, label, width))
        ids.append(uid)
    table.update(dataSets=ids, replicatesCount=width, dataFormat="y_replicates")
    prefix = table_path(table["uid"])
    metadata = prefix + "content.json"
    content = read_json(src, metadata) if metadata in src.namelist() else {"version": 1}
    columns = 1 + len(groups)*width
    original = src.read(prefix + "data.csv")
    # A blank Prism table can contain allocated but empty CSV rows.
    rows = max(1, len(layout.rows) if layout else 1)
    if original and not original.strip(b",\r\n") and content.get("numberOfColumns") == columns:
        blank = original
        rows = len(blank.splitlines())
        if prefix + "data.dt" in src.namelist():
            dest.writestr(prefix + "data.dt", src.read(prefix + "data.dt"))
    else:
        blank = (b"," * (columns-1) + b"\n") * rows
    dest.writestr(prefix + "data.csv", blank)
    storage = {k: v for k, v in content.items() if k in ("$id", "version")}
    storage.update(numberOfRows=rows, numberOfColumns=columns)
    put_json(dest, metadata, storage)
    for key in ("selectionRange", "notes", "notesText", "links", "rowTitles", "subColumnTitles"):
        sheet.pop(key, None)
    for key in ("links", "rowTitles", "subColumnTitles", "import", "sourceFile"):
        table.pop(key, None)


def export_blank_template(reference, target, metrics, tables=None):
    from itertools import count

    source, target = Path(reference), Path(target)
    require(target.resolve() not in (source.resolve(), DEFAULT_TEMPLATE.resolve()),
            "Cannot overwrite the reference or bundled template")
    metrics = metric_list(metrics)
    with ZipFile(source) as src:
        doc = read_json(src, "document.json")
        sheets = {s: select_sheets(src, doc, s, metrics) for s in ("data", "graphs")}
        sheets["info"] = doc["sheets"].get("info", [])[:1]
        titles = {}
        fen_ids = [read_json(src, p).get("fenID", 0) for p in src.namelist()
                   if p.startswith("data/sets/") and p.endswith(".json")]
        next_fen = count(max(fen_ids, default=0) + 1)
        target.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(target, "w", ZIP_DEFLATED) as dest:
            for section in ("data", "graphs"):
                for metric, uid in zip(metrics, sheets[section]):
                    sheet = load_sheet(src, section, uid)
                    sheet["title"] = titles[uid] = metric
                    if section == "data":
                        blank_data_sheet(src, dest, sheet, tables[metric] if tables else None, next_fen)
                    else:
                        sheet.pop("inputDataSets", None)
                        path = f"graphs/{uid}/data.bin"
                        dest.writestr(path, src.read(path))
                    put_json(dest, sheet_path(section, uid), sheet)
            for uid in sheets["info"]:
                info = load_sheet(src, "info", uid)
                info = {k: info[k] for k in ("@class", "$id", "uid", "fenID", "uiState") if k in info}
                titles[uid] = "Project info"
                info.update(title=titles[uid], experimentDate="", notesText="", constants=[])
                put_json(dest, sheet_path("info", uid), info)
            if "misc/used_fonts.bin" in src.namelist():
                dest.writestr("misc/used_fonts.bin", src.read("misc/used_fonts.bin"))
            put_json(dest, "document.json", sanitize_document(doc, sheets, titles))


def compare_matrix(metric, raw, expected):
    actual = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    while actual and not any(actual[-1]):
        actual.pop()
    require(len(actual) == len(expected),
            f"{metric}: {len(actual)} data rows, expected {len(expected)} (stale or missing rows)")
    checked = empty = 0
    for i, (row, reference) in enumerate(zip(actual, expected), 1):
        require(len(row) == len(reference),
                f"{metric} row {i}: got {len(row)} columns, expected {len(reference)}")
        for j, (a, b) in enumerate(zip(row, reference), 1):
            require(decimal_cell(a) == decimal_cell(b),
                    f"{metric} row {i} col {j}: got {a!r}, expected {b!r}")
            checked += 1
            empty += b == ""
    return {"rows": len(actual), "cells_checked": checked, "blank_cells": empty}


def verify_prism_project(project, prism_dir=None, metrics=None, *, kind=None, blank=False,
                         report_path=None):
    """Reopen the ZIP and source TSVs independently. Reject the first discrepancy."""
    report = {"ok": False, "blank_template": blank, "tables": {}}
    try:
        tables = {}
        if prism_dir is not None:
            tables, kind = load_tables(prism_dir, metrics, kind)
            metrics = list(tables)
        require(blank or tables, "Verification of a populated project requires --prism-dir")
        metrics = metric_list(metrics if metrics is not None else DEFAULT_METRICS)
        report.update(metrics=metrics, kind=kind)
        with ZipFile(project) as src:
            files = src.namelist()
            require(len(set(files)) == len(files), "Duplicate ZIP entries")
            doc = read_json(src, "document.json")
            sheets = doc["sheets"]
            for section in ("data", "graphs"):
                ids = sheets[section]
                prefix = "data/sheets/" if section == "data" else "graphs/"
                actual = {p for p in files if p.startswith(prefix) and p.endswith("/sheet.json")}
                require(len(ids) == len(set(ids)) == len(metrics)
                        and actual == {sheet_path(section, u) for u in ids},
                        f"Wrong number of {section} sheets or unlisted sheet")
            csv_files = set()
            used_sets = set()
            for i, metric in enumerate(metrics):
                data = load_sheet(src, "data", sheets["data"][i])
                graph = load_sheet(src, "graphs", sheets["graphs"][i])
                require(title(data) == title(graph) == metric,
                        f"Expected data and graph title {metric} at position {i+1}")
                t = data["table"]
                y = t["dataSets"]
                binding = graph.get("inputDataSets", [])
                require((blank and binding == []) or (binding and binding == y),
                        f"{metric}: graph inputDataSets do not match table.dataSets in order")
                ids = [t["xDataSet"], *y]
                require(y and len(set(ids)) == len(ids) and not used_sets.intersection(ids),
                        f"{metric}: missing or reused data sets")
                used_sets.update(ids)
                labels = []
                for uid in ids:
                    dataset = read_json(src, data_path(uid))
                    require(dataset.get("uid", uid) == uid, f"{metric}: invalid data set uid")
                    labels.append(title(dataset))
                require(labels[0] in X_TITLES.values() and all(labels[1:]) and
                        len(set(labels[1:])) == len(y), f"{metric}: invalid X/Y titles")
                if tables:
                    ref = tables[metric]
                    require(labels == [ref.header[0], *ref.groups], f"{metric}: X/Y titles differ from TSV")
                    require(t.get("replicatesCount", 1) == ref.width,
                            f"{metric}: replicate width differs from TSV")
                filename = table_path(t["uid"]) + "data.csv"
                require(filename not in csv_files, f"{metric}: shared data.csv")
                csv_files.add(filename)
                result = compare_matrix(metric, src.read(filename), [] if blank else tables[metric].rows)
                report["tables"][metric] = dict(result, x=labels[0], groups=labels[1:])
            require(csv_files == {p for p in files if p.startswith("data/tables/") and p.endswith("/data.csv")},
                    "Unlisted data.csv in project")
        report["ok"] = True
        return report
    except (ValueError, KeyError, IndexError, TypeError, OSError, BadZipFile, csv.Error) as exc:
        report["error"] = str(exc)
        raise ValueError(f"Prism verification failed: {exc}") from exc
    finally:
        if report_path:
            path = Path(report_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def find_prism_exe(explicit=None):
    requested = explicit or os.getenv("PRISM_EXE")
    if requested:
        exe = Path(requested).expanduser()
        require(exe.is_file(), f"Prism executable not found: {exe}")
        return exe.resolve()
    roots = [Path(os.environ[key]) for key in ("ProgramFiles", "ProgramFiles(x86)") if key in os.environ]
    # Include non-system drives with a custom "Program File" installation.
    if os.name == "nt":
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for index in range(26):
            if mask & (1 << index):
                drive = Path(chr(65 + index) + ":\\")
                if ctypes.windll.kernel32.GetDriveTypeW(str(drive)) == 3:
                    roots.extend([drive / "Program File", drive / "Program Files"])
    for root in dict.fromkeys(roots):
        for directory in [*sorted((root / "GraphPad").glob("Prism*"), reverse=True), root]:
            for filename in ("prism_en.exe", "prism.exe"):
                exe = directory / filename
                if exe.is_file():
                    return exe
    raise ValueError("GraphPad Prism not found. Set PRISM_EXE or pass --prism-exe PATH.")


def guard_prism(allow_running):
    if allow_running:
        return
    tasks = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, check=True)
    names = [r[0] for r in csv.reader(io.StringIO(tasks.stdout.decode("ascii", "replace"))) if r]
    require(any(n.lower().endswith(".exe") for n in names), "Cannot check running Prism processes")
    require(not any(re.fullmatch(r"prism.*\.exe", n, re.I) for n in names),
            "Prism is already running. Save and close it first. The script calls Exit. "
            "Use --allow-running-prism only if you accept that risk.")


def ascii_stage(directory):
    path = str(directory.resolve())
    if os.name == "nt" and (not path.isascii() or re.search(r"[\s%]", path)):
        import ctypes
        buffer = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetShortPathNameW(path, buffer, len(buffer))
        if 0 < size < len(buffer):
            path = buffer.value
    require(path.isascii() and not re.search(r"[\s%]", path),
            "Set TEMP and TMP to a writable ASCII path without spaces or % before launching Prism.")
    return Path(path)


def prepare_run(directory, reference, tables, kind, *, dry=False):
    directory.mkdir(parents=True, exist_ok=True)
    for metric, table in tables.items():
        require(all(s.isascii() and not re.search(r"[\x00-\x1F]", s) for s in table.header),
                f"{metric}: Prism import requires ASCII group titles. Confirm ASCII aliases first.")
    export_blank_template(reference, directory / "template.prism", list(tables), tables)
    commands = [f'SetPath "{"." if dry else directory}"', 'Open "template.prism"']
    for i, (metric, table) in enumerate(tables.items(), 1):
        with (directory / f"{metric}.csv").open("w", encoding="ascii", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(table.header)
            writer.writerows(table.rows)
        commands.extend([f"GoTo D {i}", "ClearTable", f'Import "{metric}.csv", 0, 0',
                         f'SetSheetTitle "{metric}"'])
    commands.append("RecalcAll")
    units = {"pct_baseline": "%% of Baseline", "delta_pct": "%% Change", "absolute": "Corrected"}
    for i, (metric, table) in enumerate(tables.items(), 1):
        commands += [f"GoTo G {i}", f'SetAxisTitle X "{table.header[0]}"',
                     f'SetAxisTitle Y "{metric} ({units[kind]})"', f'ExportPNG "{metric}.png"']
    commands += ['Save "result.prism"', "Close", "Exit"]
    script = directory / "build.pzc"
    script.write_text("\n".join(commands) + "\n", encoding="ascii", newline="\r\n")
    return script


def make_overview(paths, target):
    try:
        from PIL import Image
    except ImportError:
        print("Skipping overview.png. Install optional Pillow: python -m pip install Pillow",
              file=sys.stderr)
        return
    cols = min(3, len(paths))
    rows = (len(paths)+cols-1) // cols
    canvas = Image.new("RGB", (cols*720, rows*540), "white")
    for i, path in enumerate(paths):
        with Image.open(path) as image:
            image.thumbnail((696, 516))
            tile = image.convert("RGBA")
            canvas.paste(tile, (i % cols * 720 + (720-tile.width)//2,
                                i // cols * 540 + (540-tile.height)//2), tile)
    canvas.save(target)


def run_prism(args, tables, kind, output, project):
    require(os.name == "nt", "Prism automation requires Windows. Offline modes work on other platforms.")
    exe = find_prism_exe(args.prism_exe)
    require(project.resolve() not in (DEFAULT_TEMPLATE.resolve(), args.reference_prism.resolve()),
            "Choose a new output project, separate from the template")
    with tempfile.TemporaryDirectory(prefix="mha_", dir=os.getenv("TEMP")) as temp:
        stage = ascii_stage(Path(temp))
        script = prepare_run(stage, args.reference_prism, tables, kind)
        guard_prism(args.allow_running_prism)
        subprocess.run([str(exe), "@" + str(script)], cwd=stage, check=True)
        result = stage / "result.prism"
        verify_prism_project(result, args.prism_dir, list(tables), kind=kind,
                             report_path=output / "prism_verification.json")
        images = [stage / f"{m}.png" for m in tables]
        for image in images:
            require(image.is_file() and image.stat().st_size, f"Missing preview: {image.name}")
        previews = output / "Prism_previews"
        previews.mkdir(parents=True, exist_ok=True)
        project.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(result, project)
        for image in images:
            shutil.copyfile(image, previews / image.name)
        make_overview(images, previews / "overview.png")
    print(f"Verified project: {project}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prism-dir", type=Path, help="Prism/ directory exported by export_deliverables.py")
    parser.add_argument("--output-dir", type=Path, help="default: parent of Prism/ or verified file")
    parser.add_argument("--output-prism", type=Path, help="default: OUTPUT_DIR/CBC.prism")
    parser.add_argument("--reference-prism", type=Path, default=DEFAULT_TEMPLATE)
    parser.add_argument("--metrics", help="ordered, comma-separated short titles")
    parser.add_argument("--kind", choices=KINDS, help="default: detect the relative series")
    parser.add_argument("--prism-exe", type=Path)
    parser.add_argument("--allow-running-prism", action="store_true")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run-dir", type=Path, help="prepare files only, no GUI")
    modes.add_argument("--export-blank-template", type=Path, help="write an empty style template, no GUI")
    modes.add_argument("--verify-only", type=Path, metavar="PROJECT", help="re-read an existing project, no GUI")
    parser.add_argument("--blank-template", action="store_true",
                        help="with --verify-only, require zero numeric rows and allow empty bindings")
    args = parser.parse_args(argv)
    try:
        if args.verify_only:
            output = args.output_dir or args.verify_only.parent
            verify_prism_project(args.verify_only, args.prism_dir, args.metrics, kind=args.kind,
                                 blank=args.blank_template, report_path=output / "prism_verification.json")
            print(f"Verified: {args.verify_only}")
            return 0
        require(not args.blank_template, "--blank-template requires --verify-only")
        if args.export_blank_template:
            metrics = args.metrics
            if not metrics and args.prism_dir:
                metrics = list(load_tables(args.prism_dir, kind=args.kind)[0])
            metrics = metric_list(metrics if metrics is not None else DEFAULT_METRICS)
            export_blank_template(args.reference_prism, args.export_blank_template, metrics)
            verify_prism_project(args.export_blank_template, metrics=metrics, blank=True)
            print(f"Blank template: {args.export_blank_template}")
            return 0
        require(args.prism_dir, "--prism-dir is required for import")
        tables, kind = load_tables(args.prism_dir, args.metrics, args.kind)
        if args.dry_run_dir:
            script = prepare_run(args.dry_run_dir, args.reference_prism, tables, kind, dry=True)
            verify_prism_project(script.parent / "template.prism", args.prism_dir,
                                 list(tables), kind=kind, blank=True)
            print(f"Dry run only: {script}")
            return 0
        output = args.output_dir or (args.output_prism.parent if args.output_prism else args.prism_dir.parent)
        run_prism(args, tables, kind, output, args.output_prism or output / "CBC.prism")
        return 0
    except (ValueError, OSError, KeyError, TypeError, BadZipFile, csv.Error, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
