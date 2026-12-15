"""Offline regression tests for both workbooks and the Prism ZIP contract."""

from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import load_workbook

import build_prism_project as prism


SCRIPTS = Path(__file__).resolve().parent
TEST_ROOT = Path(os.getenv("TEMP") or tempfile.gettempdir()) / "mha_v2_test"
METRICS = {
    "WBC": "WBC (10^9/L)", "NEU": "Neu# (10^9/L)", "LYM": "Lym# (10^9/L)",
    "RBC": "RBC (10^12/L)", "HGB": "HGB (g/L)", "PLT": "PLT (10^9/L)",
}
PRISM_ORDER = ["PLT", "WBC", "NEU", "LYM", "RBC", "HGB"]
POINTS = {"0H": (0, "2030-04-01"), "2H": (2, "2030-04-01"), "24H": (24, "2030-04-02")}
GROUPS = ["PBS", "GroupA", "GroupB", "GroupC"]
# Deliberately interleave groups and start with a different group from the XY layout.
ANIMALS = "20 10 30 40 11 21 31 12 22 13".split()
IDS = ["X", "10", "11", "12", "13", "20", "21", "22", "", "30", "31", "", "", "40", "", "", ""]
HEAD = ["PBS", "", "", "", "GroupA", "", "", "", "GroupB", "", "", "", "GroupC", "", "", ""]
NOTE = "=1+2"
ABSENT = {("20", "24H"): "DEAD", ("11", "2H"): "MISSING_SAMPLE"}


def raw(aid, label, metric):
    if (aid, label, metric) == ("30", "2H", "LYM"):
        return "*****"
    if (aid, label, metric) == ("40", "0H", "HGB"):
        return "0"
    return str(Decimal(int(aid) * 7 + POINTS[label][0] + list(METRICS).index(metric)) / 10)


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows(rows)


def create_inputs(root):
    registry = [["cage", "tag", "animal_id", "group", "notes", "death_date"]]
    for aid in ANIMALS:
        registry.append([aid[0], aid[1], aid, GROUPS[int(aid[0]) - 1],
                         NOTE if aid == "10" else "", "2030-04-02" if aid == "20" else ""])
    write_csv(root / "registry.csv", registry)
    write_csv(root / "dilutions.csv", [
        ["animal_id", "timepoint", "dilution_factor", "metrics", "notes"],
        ["10", "0H", 2, "", "baseline"],
        ["10", "2H", 4, "", NOTE],
        ["21", "24H", 2, "Neu#;PLT", "selected metrics only"],
    ])
    points = []
    for label, (hours, date) in POINTS.items():
        rows = [["Sample", "Date", *METRICS.values()]]
        for aid in reversed(ANIMALS):
            if (aid, label) not in ABSENT:
                rows.append([aid, date, *(raw(aid, label, m) for m in METRICS)])
        if label == "2H":
            rows.append(["2030-01-02", date, *([1] * 6)])  # Suspect Excel conversion, outside registry.
        write_csv(root / f"{label}.csv", rows)
        points.append(dict(label=label, day=hours / 24, collection_date=date, sources=[f"{label}.csv"]))
    config = dict(animal_registry="registry.csv", sample_dilutions="dilutions.csv",
                  sample_id_column="Sample", date_column="Date", baseline_timepoint="0H",
                  group_order=GROUPS, metrics=["WBC", "Neu#", "Lym#", "RBC", "HGB", "PLT"],
                  timepoints=points)
    (root / "config.json").write_text(json.dumps(config), encoding="utf-8")


def expected(aid, label, metric):
    """Compute directly from the fixture, independently of the exported long results."""
    if (aid, label) in ABSENT:
        return None, None, ABSENT[aid, label]
    if raw(aid, label, metric) == "*****":
        return None, None, "NON_NUMERIC"
    factor = 1
    if aid == "10":
        factor = {"0H": 2, "2H": 4, "24H": 1}[label]
    if (aid, label) == ("21", "24H") and metric in ("NEU", "PLT"):
        factor = 2
    value = Decimal(raw(aid, label, metric)) * factor
    base = Decimal(raw(aid, "0H", metric)) * (2 if aid == "10" else 1)
    pct = (value * 100 / base).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if base else None
    status = "OBSERVED" + (f" / {factor}×" if factor != 1 else "")
    return value, pct, status if base else status + " / BASELINE_ZERO"


def matrix(metric, kind="pct_baseline", unit="hours"):
    rows = []
    xs = ("0", "2", "24") if unit == "hours" else ("0", "0.08333333333333333", "1")
    for label, x in zip(POINTS, xs):
        row = [x]
        for aid in IDS[1:]:
            value, pct, _ = expected(aid, label, metric) if aid else (None, None, "")
            if kind == "pct_baseline":
                row.append("" if pct is None else f"{pct:.2f}")
            else:
                row.append("" if value is None else format(value.normalize(), "f"))
        rows.append(row)
    return rows


def cli(root, script, *args, code=0):
    # Isolate openpyxl's temporary worksheet XML as well as the final outputs.
    env = dict(os.environ, TEMP=str(root), TMP=str(root), TMPDIR=str(root),
               MPLCONFIGDIR=str(root / "mpl"), PYTHONUTF8="1")
    result = subprocess.run([sys.executable, "-B", SCRIPTS / script, *args], cwd=root,
                            env=env, capture_output=True, encoding="utf-8")
    if result.returncode != code:
        raise AssertionError(f"{script}: exit {result.returncode}, expected {code}\n"
                             f"{result.stdout}\n{result.stderr}")
    return result


def save_project(path, entries):
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, obj in entries.items():
            archive.writestr(name, json.dumps(obj) if isinstance(obj, dict) else obj)
    return path


def synthetic_project(*, distractor=False):
    """Minimal ZIP fixtures. No code from the project reader/writer builds these sheets."""
    names = ["Other", *reversed(PRISM_ORDER)] if distractor else PRISM_ORDER
    sheets = {"data": [f"d{m}" for m in names], "graphs": [f"g{m}" for m in names]}
    entries = {"document.json": {"sheets": sheets}}
    for m in names:
        x = f"{m}_x"
        y = [f"{m}_{j}" for j in range(4)]
        table = dict(uid=m, format="xy", xDataSet=x, dataSets=y, replicatesCount=4)
        entries[f"data/sheets/d{m}/sheet.json"] = dict(uid=f"d{m}", title=m, table=table)
        entries[f"graphs/g{m}/sheet.json"] = dict(uid=f"g{m}", title=m, inputDataSets=y.copy())
        entries[f"graphs/g{m}/data.bin"] = b"synthetic-style"
        for uid, title in zip([x, *y], ["Time (Hours)", *GROUPS]):
            entries[f"data/sets/{uid}.json"] = dict(uid=uid, title=title)
        rows = [["999"] * 17] if distractor else matrix(m)
        entries[f"data/tables/{m}/data.csv"] = "".join(",".join(row) + "\n" for row in rows)
        entries[f"data/tables/{m}/content.json"] = dict(numberOfRows=len(rows), numberOfColumns=17)
    return entries


class DeliverablesAndPrismTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not TEST_ROOT.exists():
            TEST_ROOT.mkdir(parents=True)
            cls.addClassCleanup(TEST_ROOT.rmdir)
        temp = tempfile.TemporaryDirectory(prefix="deliverables_", dir=TEST_ROOT)
        cls.addClassCleanup(temp.cleanup)
        cls.root = root = Path(temp.name)
        create_inputs(root)
        before = {p: p.read_bytes() for p in root.iterdir()}
        analysis = ("analyze_hematology.py", "--config", "config.json")
        cls.report = json.loads(cli(root, *analysis, "--preflight", code=3).stdout)
        cls.read_only = before == {p: p.read_bytes() for p in root.iterdir()}
        # Deliberately exercise review-only output with a known NON_NUMERIC error.
        cli(root, *analysis, "--output-dir", "analysis", "--strict", code=3)
        result = cli(root, "export_deliverables.py", "--analysis-dir", "analysis", "--output-dir", "out")
        cls.export_warning = result.stderr
        cls.out = root / "out"
        cls.tsv = cls.out / "Prism"

    def test_read_only_preflight_and_strict_qc(self):
        self.assertTrue(self.read_only)
        self.assertEqual(self.report["check_excel_ids"], ["2030-01-02"])
        self.assertEqual(self.report["group_order"], GROUPS)
        self.assertEqual([int(r["dilution_factor"]) for r in self.report["dilutions"]], [2, 4, 2])
        self.assertEqual(self.report["status_counts"],
                         dict(OBSERVED=167, DEAD=6, MISSING_SAMPLE=6, NON_NUMERIC=1))
        errors = [i for i in self.report["issues"] if i["severity"] == "ERROR"]
        self.assertEqual([(i["code"], i["animal_id"], i["timepoint"], i["metric"]) for i in errors],
                         [("NON_NUMERIC", "30", "2H", METRICS["LYM"])])
        manifest = json.loads((self.root / "analysis/run_manifest.json").read_text("utf-8"))
        self.assertEqual(manifest["counts"]["status"], self.report["status_counts"])
        self.assertEqual(manifest["counts"]["long_result_rows"], 180)
        self.assertIn("QC ERROR", self.export_warning)

    def open_book(self, suffix):
        book = load_workbook(self.out / f"CBC_{suffix}.xlsx", data_only=False)
        self.addCleanup(book.close)
        return book

    def check_gold(self, cell, high):
        self.assertEqual(cell.fill.fgColor.rgb[-6:] == "FFF0CC", high, cell.coordinate)
        if high:
            self.assertEqual(cell.fill.patternType, "solid")
            self.assertTrue(cell.font.bold)

    def check_metric_sheets(self, book, long_index=None):
        self.check_gold(book["Dilutions"]["D2"], False)
        self.check_gold(book["Dilutions"]["D3"], True)
        self.assertEqual(book["Dilutions"]["F3"].value, NOTE)
        self.assertEqual(book["Animal Registry"]["F3"].value, NOTE)
        headers = ["Cage", "Tag", "Animal ID", "Group", "Notes", "Death date"]
        headers.extend(f"{label} {field}" for field in ("Absolute", "% of Baseline", "Status")
                       for label in POINTS)
        for metric in METRICS:
            ws = book[metric]
            self.assertEqual([cell.value for cell in ws[1]], headers)
            self.assertEqual(ws.max_row, len(ANIMALS) + 1)
            self.assertEqual(ws["E3"].value, NOTE)
            for i, aid in enumerate(ANIMALS, 2):
                self.assertEqual(ws.cell(i, 3).value, aid)
                for j, label in enumerate(POINTS, 7):
                    with self.subTest(sheet=metric, animal=aid, time=label):
                        value, pct, status = expected(aid, label, metric)
                        high = (aid, label) == ("10", "2H")
                        self.assertEqual(ws.cell(i, j+6).value, status)
                        self.check_gold(ws.cell(i, j+6), high)
                        for cell, number, column in [(ws.cell(i, j), value, "P"),
                                                     (ws.cell(i, j+3), pct, "T")]:
                            self.check_gold(cell, high)
                            if number is None:
                                self.assertIsNone(cell.value)
                            elif long_index is not None:
                                row = long_index[aid, label, METRICS[metric]]
                                self.assertEqual(cell.value, f"='Long Results'!{column}{row}")
                                self.assertEqual(cell.data_type, "f")
                            else:
                                self.assertEqual(cell.data_type, "n")
                                self.assertEqual(Decimal(str(cell.value)), number)
                        self.assertEqual(ws.cell(i, j+3).number_format, "0.00")

    def test_audit_sheet_order_and_long_result_formulas(self):
        book = self.open_book("audit_workbook")
        self.assertEqual(book.sheetnames, [
            "README", "Animal Registry", "Dilutions", "Group Summary", "QC", "Long Results",
            *METRICS, *(f"GraphPad {m}" for m in METRICS),
        ])
        self.assertTrue(book.calculation.fullCalcOnLoad)
        for ws in book:
            for row in ws:
                for cell in row:
                    self.assertNotEqual(cell.data_type, "e", (ws.title, cell.coordinate))
                    if cell.data_type == "f":
                        self.assertNotRegex(cell.value, r"#(REF!|DIV/0!|VALUE!|NAME\?|N/A|NUM!|NULL!)")
        for i, group in enumerate(GROUPS, 2):
            summary = book["Group Summary"]
            self.assertEqual(summary[f"A{i}"].value, group)
            for col in "BC":
                self.assertIn(f"EXACT('Animal Registry'!$E$2:$E$11,A{i})", summary[f"{col}{i}"].value)
        ws = book["Long Results"]
        index = {(ws[f"D{i}"].value, ws[f"H{i}"].value, ws[f"K{i}"].value): i
                 for i in range(2, ws.max_row + 1)}
        self.assertEqual(len(index), 180)
        self.check_metric_sheets(book, index)
        for (aid, label, name), i in index.items():
            with self.subTest(row=i):
                metric = next(m for m in METRICS if METRICS[m] == name)
                value, _, status = expected(aid, label, metric)
                self.assertEqual(ws[f"U{i}"].value, status.split(" / ")[0])
                base = index[aid, "0H", name]
                self.assertEqual(ws[f"S{i}"].value, f'=IF(U{base}="OBSERVED",P{base},"")')
                factor = {("10", "0H"): "=Dilutions!D2", ("10", "2H"): "=Dilutions!D3"}
                if metric in ("NEU", "PLT"):
                    factor["21", "24H"] = "=Dilutions!D4"
                self.assertEqual(ws[f"O{i}"].value, factor.get((aid, label), 1))
                if value is None:
                    self.assertEqual(ws[f"N{i}"].value, "*****" if status == "NON_NUMERIC" else None)
                    for col in "PRT":
                        self.assertIsNone(ws[f"{col}{i}"].value)
                    continue
                self.assertEqual(Decimal(str(ws[f"N{i}"].value)), Decimal(raw(aid, label, metric)))
                self.assertEqual(ws[f"P{i}"].value, f'=IF(COUNT(N{i}:O{i})=2,N{i}*O{i},"")')
                self.assertEqual(ws[f"R{i}"].value, f"=P{i}")
                self.assertEqual(ws[f"T{i}"].value,
                                 f'=IF(AND(U{i}="OBSERVED",COUNT(P{i},S{i})=2,S{i}<>0),'
                                 f'ROUND(P{i}/S{i}*100,2),"")')
                for col in "NOPRTU":
                    self.check_gold(ws[f"{col}{i}"], (aid, label) == ("10", "2H"))

    def test_audit_graphpad_formulas_and_empty_slots(self):
        book = self.open_book("audit_workbook")
        for m in METRICS:
            ws = book[f"GraphPad {m}"]
            self.assertEqual((ws.max_row, ws.max_column), (5, 17))
            self.assertEqual([c.value or "" for c in ws[1]], ["Time (hours)", *HEAD])
            self.assertEqual([c.value or "" for c in ws[2]], IDS)
            for i, (label, (hour, _)) in enumerate(POINTS.items(), 3):
                self.assertEqual(ws.cell(i, 1).value, hour)
                for j, aid in enumerate(IDS[1:], 2):
                    cell = ws.cell(i, j)
                    if not aid or expected(aid, label, m)[1] is None:
                        self.assertIsNone(cell.value, (m, cell.coordinate))
                    else:
                        self.assertEqual(cell.value, f"='{m}'!{'JKL'[i-3]}{ANIMALS.index(aid)+2}")
                        self.check_gold(cell, (aid, label) == ("10", "2H"))

    def test_shimo_exact_numbers_and_literal_notes_without_formulas(self):
        book = self.open_book("shimo_paste_ready")
        self.assertEqual(book.sheetnames, ["Animal Registry", "Dilutions", *METRICS])
        self.assertEqual([(ws.title, c.coordinate) for ws in book for row in ws for c in row
                          if c.data_type in ("f", "e")], [])
        self.check_metric_sheets(book)

    def test_dual_tsv_rectangles_and_zip_contents(self):
        files = {f"{m}_{k}.tsv" for m in METRICS for k in ("absolute", "pct_baseline")}
        files.add("使用说明.txt")
        self.assertEqual({p.name for p in self.tsv.iterdir()}, files)
        with ZipFile(self.out / "Prism_paste_tables.zip") as archive:
            self.assertCountEqual(archive.namelist(), files)
            for name in files:
                self.assertEqual(archive.read(name), (self.tsv / name).read_bytes())
        for m in METRICS:
            for kind in ("absolute", "pct_baseline"):
                with self.subTest(metric=m, kind=kind):
                    path = self.tsv / f"{m}_{kind}.tsv"
                    lines = path.read_text("utf-8-sig").splitlines()
                    self.assertEqual([line.count("\t") for line in lines], [16] * 5)
                    self.assertTrue(all(line.endswith("\t\t\t") for line in lines))
                    self.assertEqual([line.split("\t") for line in lines],
                                     [["Time (hours)", *HEAD], IDS, *matrix(m, kind)])

    def check_dry_run(self, tsv, dest, metrics, kind, unit, *options):
        args = ["--prism-dir", str(tsv), "--dry-run-dir", str(dest), *options]
        with patch.object(prism, "run_prism", side_effect=AssertionError("GUI forbidden")), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(prism.main(args), 0)
        self.assertEqual({p.name for p in dest.iterdir()},
                         {"template.prism", "build.pzc", *(f"{m}.csv" for m in metrics)})
        with ZipFile(dest / "template.prism") as archive:
            doc = json.loads(archive.read("document.json"))
            for section, prefix in [("data", "data/sheets"), ("graphs", "graphs")]:
                titles = [json.loads(archive.read(f"{prefix}/{uid}/sheet.json"))["title"]
                          for uid in doc["sheets"][section]]
                self.assertEqual(titles, metrics)
            self.assertFalse(any("Other" in name for name in archive.namelist()))
            for name in archive.namelist():
                if name.endswith("/data.csv"):
                    self.assertFalse(archive.read(name).strip(b",\r\n"))

        commands = (dest / "build.pzc").read_text("ascii").splitlines()
        self.assertEqual(commands[:2], ['SetPath "."', 'Open "template.prism"'])
        self.assertEqual(commands[-3:], ['Save "result.prism"', "Close", "Exit"])
        saves = [i for i, line in enumerate(commands) if line.startswith("Save ")]
        self.assertEqual(len(saves), 1)
        graphs = [i for i, line in enumerate(commands) if line.startswith("GoTo G ")]
        self.assertEqual([commands[i] for i in graphs], [f"GoTo G {j+1}" for j in range(len(metrics))])
        self.assertLess(commands.index("RecalcAll"), min(graphs))
        self.assertLess(max(graphs), saves[0])
        x = f"Time ({unit.title()})"
        for i, m in enumerate(metrics, 1):
            with (dest / f"{m}.csv").open(encoding="ascii", newline="") as stream:
                self.assertEqual(list(csv.reader(stream)), [[x, *HEAD], *matrix(m, kind, unit)])
            start = commands.index(f"GoTo D {i}")
            self.assertEqual(commands[start+1:start+4],
                             ["ClearTable", f'Import "{m}.csv", 0, 0', f'SetSheetTitle "{m}"'])
            self.assertLess(start, commands.index("RecalcAll"))
            axis = graphs[i-1]
            self.assertEqual(commands[axis+1], f'SetAxisTitle X "{x}"')
            self.assertEqual(commands[axis+3], f'ExportPNG "{m}.png"')

    def test_dry_run_bundled_style_relative_hours(self):
        self.check_dry_run(self.tsv, self.root / "dry", PRISM_ORDER, "pct_baseline", "hours")

    def test_dry_run_filters_unrelated_sheets_and_reorders_absolute_days(self):
        reference = save_project(self.root / "reference.prism", synthetic_project(distractor=True))
        cli(self.root, "export_deliverables.py", "--analysis-dir", "analysis",
            "--output-dir", "days", "--time-unit", "days")
        chosen = ["NEU", "PLT", "WBC"]
        self.check_dry_run(self.root / "days/Prism", self.root / "custom", chosen, "absolute", "days",
                           "--metrics", ",".join(chosen), "--kind", "absolute",
                           "--reference-prism", str(reference))

    def test_verify_populated_project_and_report(self):
        project = save_project(self.root / "filled.prism", synthetic_project())
        path = self.root / "verified.json"
        report = prism.verify_prism_project(project, self.tsv, report_path=path)
        self.assertTrue(report["ok"])
        self.assertEqual(json.loads(path.read_text("utf-8")), report)
        self.assertEqual(report["metrics"], PRISM_ORDER)
        self.assertEqual(report["kind"], "pct_baseline")
        for m in PRISM_ORDER:
            self.assertEqual(report["tables"][m], {
                "rows": 3, "cells_checked": 51, "blank_cells": sum(r.count("") for r in matrix(m)),
                "x": "Time (Hours)", "groups": GROUPS,
            })

    def test_verify_blank_template_allows_unbound_graphs_but_no_data(self):
        report = prism.verify_prism_project(prism.DEFAULT_TEMPLATE, blank=True)
        self.assertTrue(report["ok"])
        self.assertEqual(report["metrics"], PRISM_ORDER)
        self.assertTrue(all(t["rows"] == 0 for t in report["tables"].values()))
        entries = synthetic_project()
        for m in PRISM_ORDER:
            entries[f"graphs/g{m}/sheet.json"]["inputDataSets"] = []
            entries[f"data/tables/{m}/data.csv"] = ("," * 16 + "\n") * 3
        blank = self.root / "blank.prism"
        save_project(blank, entries)
        self.assertTrue(prism.verify_prism_project(blank, self.tsv, blank=True)["ok"])
        entries["data/tables/HGB/data.csv"] += "0" + "," * 16 + "\n"
        save_project(blank, entries)
        with self.assertRaisesRegex(ValueError, "HGB: .*data rows, expected 0"):
            prism.verify_prism_project(blank, blank=True)

    def test_verify_rejects_zero_in_missing_or_padding_cell(self):
        for column in (2, 16):  # Missing animal 11 at 2H, then the last padding column.
            with self.subTest(column=column):
                entries = synthetic_project()
                rows = matrix("WBC")
                self.assertEqual(rows[1][column], "")
                rows[1][column] = "0"
                entries["data/tables/WBC/data.csv"] = "\n".join(",".join(row) for row in rows)
                path = save_project(self.root / "zero.prism", entries)
                report = self.root / "failed.json"
                with self.assertRaisesRegex(ValueError, f"WBC row 2 col {column+1}: got '0', expected ''"):
                    prism.verify_prism_project(path, self.tsv, report_path=report)
                self.assertFalse(json.loads(report.read_text("utf-8"))["ok"])

    def test_verify_rejects_unbound_reordered_and_cross_linked_graphs(self):
        for problem in ("missing", "empty", "reordered", "wrong_table"):
            with self.subTest(problem=problem):
                entries = synthetic_project()
                graph = entries["graphs/gPLT/sheet.json"]
                if problem == "missing":
                    del graph["inputDataSets"]
                elif problem == "empty":
                    graph["inputDataSets"] = []
                elif problem == "reordered":
                    graph["inputDataSets"].reverse()
                else:
                    graph["inputDataSets"] = entries["graphs/gWBC/sheet.json"]["inputDataSets"]
                path = save_project(self.root / "binding.prism", entries)
                with self.assertRaisesRegex(ValueError, "PLT: graph inputDataSets"):
                    prism.verify_prism_project(path, self.tsv)


if __name__ == "__main__":
    unittest.main()
