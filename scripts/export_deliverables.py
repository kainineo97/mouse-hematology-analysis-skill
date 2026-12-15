#!/usr/bin/env python3
"""Export matching audit, paste-ready and Prism views of a completed CBC run."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from analyze_hematology import decimal_to_string, metric_name_and_unit, parse_decimal

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as col, quote_sheetname
    from openpyxl.worksheet.page import PageMargins
except ImportError as exc:
    raise SystemExit("Excel export requires openpyxl. Install with: python -m pip install openpyxl") from exc


INPUTS = {
    "Animal Registry": "animal_registry_normalized.csv",
    "Dilutions": "sample_dilutions_normalized.csv",
    "Group Summary": "group_summary.csv",
    "QC": "qc_issues.csv",
    "Long Results": "results_long.csv",
}
COLORS = {
    "DEAD": "E8E8E8", "MISSING_SAMPLE": "FCE8D5", "MISSING_METRIC": "FCE8D5",
    "NON_NUMERIC": "FBE2E2", "POST_DEATH_DATA": "FBE2E2", "DUPLICATE_SAMPLE": "FBE2E2",
}
GOLD = "FFF0CC"
FIXED = ("cage", "tag", "animal_id", "group", "notes", "death_date")
MODES = {
    "percent_of_baseline": ("pct_D0", "% of Baseline", "pct_baseline"),
    "percent_change": ("delta_pct_D0", "delta_pct_D0", "delta_pct"),
}


def metric_names(metrics):
    """Reserve space for 'GraphPad ' and disambiguate aliases after sanitizing."""
    used = {"README", "QC", "DILUTIONS", "HISTORY", "CON", "AUX", "PRN", "NUL"}
    names = {}
    for item in metrics:
        display = item["display_name"]
        name, _ = metric_name_and_unit(display)
        name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
        name = re.sub("[^A-Z0-9_-]+", "_", name.upper().replace("#", "").replace("%", "_PCT"))
        stem = name.strip("_-") or "METRIC"
        candidate = stem[:22]
        i = 1
        while candidate in used or re.fullmatch(r"(COM|LPT)[1-9]", candidate):
            i += 1
            suffix = f"_{i}"
            candidate = stem[:22 - len(suffix)] + suffix
        used.add(candidate)
        names[display] = candidate
    return names


def x_values(points, baseline, unit):
    dates = {p["label"]: date.fromisoformat(p["collection_date"]) for p in points}
    for p in points:
        day = parse_decimal(p["day"])
        if day is None:
            day = Decimal((dates[p["label"]] - dates[baseline]).days)
        # Recurring fractions of a day (e.g. 1/12) arrive through JSON floats.
        yield decimal_to_string(Decimal(format(day * 24, ".12g")) if unit == "hours" else day)


class Analysis:
    def __init__(self, directory, unit, threshold):
        self.manifest = m = json.loads((directory / "run_manifest.json").read_text("utf-8-sig"))
        self.threshold = threshold
        self.fields, self.rows = {}, {}
        for sheet, filename in INPUTS.items():
            with (directory / filename).open(encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                self.fields[sheet] = reader.fieldnames
                self.rows[sheet] = list(reader)
        self.registry = self.rows["Animal Registry"]
        self.results = self.rows["Long Results"]
        self.metrics = metric_names(m["metrics"])
        self.base = m["baseline_timepoint"]
        self.labels = [p["label"] for p in m["timepoints"]]
        self.x_title = f"Time ({unit})"
        self.xs = list(x_values(m["timepoints"], self.base, unit))
        self.pct, self.pct_title, self.suffix = MODES[m["percent_mode"]]
        self.groups = {g: [] for g in m["group_order"]}
        for animal in self.registry:
            self.groups[animal["group"]].append(animal["animal_id"])
        if (list(self.groups) != [r["group"] for r in self.rows["Group Summary"]]
                or not self.groups or not all(self.groups.values())):
            raise ValueError("group_order does not match registry and group_summary.csv")
        self.width = max(map(len, self.groups.values()))
        self.head = [self.x_title]
        self.ids = ["X"]
        for group, members in self.groups.items():
            self.head.extend([group] + [""] * (self.width - 1))
            self.ids.extend(members + [""] * (self.width - len(members)))
        self.index = {(r["animal_id"], r["metric"], r["timepoint"]): i
                      for i, r in enumerate(self.results, 2)}
        self.dilutions = {(r["animal_id"], r["timepoint"]): i
                          for i, r in enumerate(self.rows["Dilutions"], 2)}
        self.validate()

    def validate(self):
        counts = self.manifest["counts"]
        expected = len(self.registry) * len(self.metrics) * len(self.labels)
        if (not expected or len(self.index) != expected or len(self.results) != expected
                or len(self.registry) != len({a["animal_id"] for a in self.registry})
                or len(self.rows["Dilutions"]) != counts["dilution_records"]
                or counts["long_result_rows"] != expected or self.base not in self.labels
                or Counter(r["status"] for r in self.results) != counts["status"]
                or Counter(r["severity"] for r in self.rows["QC"]) != counts["qc_severity"]):
            raise ValueError("Incomplete or inconsistent analysis. Check run_manifest.json and CSV files.")
        for animal in self.registry:
            aid = animal["animal_id"]
            for metric in self.metrics:
                base = self.record(aid, metric, self.base)
                b = self.number(base, "corrected_value")
                for label in self.labels:
                    r = self.record(aid, metric, label)
                    current = self.number(r, "corrected_value")
                    raw = parse_decimal(r["raw_value"])
                    factor = parse_decimal(r["dilution_factor"])
                    if (r["group"] != animal["group"] or r["status"] not in (*COLORS, "OBSERVED")
                            or factor is None or factor < 1 or
                            (r["status"] == "OBSERVED" and (raw is None or raw * factor != current))):
                        raise ValueError(f"Inconsistent result for {aid}, {metric}, {label}")
                    pct = None
                    if current is not None and b:
                        numerator = current if self.pct == "pct_D0" else current - b
                        pct = (numerator / b * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    if parse_decimal(r[self.pct]) != pct or parse_decimal(r["baseline_value"]) != b:
                        raise ValueError(f"Inconsistent baseline for {aid}, {metric}, {label}")

    def record(self, aid, metric, label):
        return self.results[self.index[aid, metric, label] - 2]

    @staticmethod
    def number(record, field):
        if record["status"] == "OBSERVED":
            return parse_decimal(record[field])
        return None

    def color(self, record):
        if record.get("status") in COLORS:
            return COLORS[record["status"]]
        if Decimal(record["dilution_factor"]) >= self.threshold:
            return GOLD
        return None

    def matrix(self, metric, field):
        yield self.head
        yield self.ids
        for label, x in zip(self.labels, self.xs):
            yield [x] + [
                self.record(aid, metric, label)[field]
                if aid and self.record(aid, metric, label)["status"] == "OBSERVED" else ""
                for aid in self.ids[1:]
            ]


def export_tsv(data, output):
    folder = output / "Prism"
    folder.mkdir(exist_ok=True)
    files = {}
    for metric, short in data.metrics.items():
        for suffix, field in [("absolute", "corrected_value"), (data.suffix, data.pct)]:
            files[f"{short}_{suffix}.tsv"] = (metric, field)
    stale = {p.name for p in folder.glob("*.tsv")} - files.keys()
    if stale:
        raise ValueError("Unrelated TSV files in Prism/. Choose a new output directory.")
    guide = folder / "使用说明.txt"
    guide.write_text(
        "GraphPad Prism XY  |  Paste tables\n"
        f"X = {data.x_title}，基线 = {data.base}，组序 = {' → '.join(data.groups)}。\n"
        f"每组 {data.width} 个并排重复子列。第一行为组名，第二行为固定动物 ID。\n"
        "在 XY 表中选择 side-by-side replicates，从第三行 X 列起粘贴数值区。保留尾部空列。\n"
        "absolute 为原始值 × 稀释倍数。死亡、缺失、重复和无效数据留空，不能补 0。\n"
        f"{data.suffix} 为 {data.pct_title}，计算式为 {data.manifest['formula']}。"
        "基线缺失或为零时只留空百分比。\n" +
        "".join(f"{name} = {metric}\n" for metric, name in data.metrics.items()),
        encoding="utf-8-sig",
    )
    with ZipFile(output / "Prism_paste_tables.zip", "w", ZIP_DEFLATED) as archive:
        archive.write(guide, guide.name)
        for filename, (metric, field) in files.items():
            path = folder / filename
            with path.open("w", newline="", encoding="utf-8-sig") as handle:
                csv.writer(handle, delimiter="\t").writerows(data.matrix(metric, field))
            archive.write(path, filename)


def write(ws, row, column, value, *, formula=False, header=False, fill=None, fmt=None):
    cell = ws.cell(row, column)
    cell.value = None if value == "" else value
    if isinstance(cell.value, str) and not formula:
        # Literal IDs, notes, raw strings and group names can start with '=' or '#'.
        cell.data_type = "s"
    if header:
        fill = fill or "213C50"
    ink = "FFFFFF" if header else "7A4F01" if fill == GOLD else "1D3546"
    cell.font = Font(name="Microsoft YaHei", size=10, color=ink, bold=header or fill == GOLD)
    if fill or row % 2 == 0:
        cell.fill = PatternFill("solid", fgColor=fill or "F3F7FA")
    numeric = formula or isinstance(value, (Decimal, int, date))
    cell.alignment = Alignment(horizontal="center" if header else "right" if numeric else "left",
                               vertical="center", wrap_text=not numeric)
    if fmt:
        cell.number_format = fmt
    return cell


def finish(ws, freeze, headers=1, filtered=True):
    ws.freeze_panes = freeze
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.page_margins = PageMargins(left=.25, right=.25, top=.25, bottom=.25, header=.1, footer=.1)
    ws.print_title_rows = f"1:{headers}"
    if filtered:
        ws.auto_filter.ref = ws.dimensions
    heights = [0] + [28 if n <= headers else 20 for n in range(1, ws.max_row + 1)]
    for j, column in enumerate(ws.columns, 1):
        lengths = [len(str(c.value).encode("utf-8")) if c.data_type == "s" and c.value else 0
                   for c in column]
        width = min(76, max(15, max(lengths) + 5))
        ws.column_dimensions[col(j)].width = width
        for i, size in enumerate(lengths, 1):
            if size > width - 4:
                heights[i] = min(400, max(heights[i], (size // (width - 4) + 1) * 18))
    for i in range(1, len(heights)):
        ws.row_dimensions[i].height = heights[i]


def typed(field, value):
    if value and field in ("death_date", "collection_date"):
        return date.fromisoformat(value)
    if field in ("raw_value", "dilution_factor", "day", "registry_row", "source_row"):
        number = parse_decimal(value)
        if number is not None:
            return number
    return value


def write_readme(ws, data):
    m = data.manifest
    items = [
        ("CBC | 审计工作簿", m["project_name"] or "Longitudinal CBC"),
        ("分析时间 UTC", m["generated_utc"]),
        ("基线 / X", f"{data.base} / {data.x_title}"),
        ("校正绝对值", "原始值 × 直接稀释倍数。稀释登记共 %d 条。" % len(data.dilutions)),
        (data.pct_title, m["formula"] + "  (0.00)"),
        ("死亡当日", "按死亡后处理" if m["death_date_inclusive"] else "按死亡前处理"),
        ("分组顺序", " → ".join(data.groups)),
        ("QC", f"{m['counts']['qc_severity']}  请逐条确认，异常未解决前暂停成图。"),
        ("使用", "Long Results 保留原始记录。仅有效观测进入展示页，GraphPad 页显示百分比。"),
        ("复核", "只筛选，不单独排序。源数据如有更正，请重新分析并导出两个版本。"),
        ("高倍稀释", f"倍数 ≥ {data.threshold}，异常状态色优先。"),
        ("DEAD", "达到死亡边界且无测量"),
        ("MISSING_SAMPLE", "缺少样本"),
        ("MISSING_METRIC", "样本存在，指标缺失"),
        ("NON_NUMERIC", "读数非数值"),
        ("POST_DEATH_DATA", "死亡后仍有测量"),
        ("DUPLICATE_SAMPLE", "同一动物同一时间点有多个样本"),
        *[(short, name) for name, short in data.metrics.items()],
        *[(Path(f["path"]).name, f["sha256"]) for f in m["input_files"]],
    ]
    for i, (key, value) in enumerate(items, 1):
        fill = GOLD if key == "高倍稀释" else COLORS.get(key)
        write(ws, i, 1, key, header=i == 1, fill=fill)
        write(ws, i, 2, value, header=i == 1)
    finish(ws, "B2", filtered=False)


def write_source(ws, data):
    sheet = ws.title
    fields = data.fields[sheet]
    for j, field in enumerate(fields, 1):
        write(ws, 1, j, field, header=True)
    for i, r in enumerate(data.rows[sheet], 2):
        for j, field in enumerate(fields, 1):
            value = typed(field, r[field])
            fill = None
            if sheet == "Dilutions" and field == "dilution_factor":
                fill = data.color(r)
            elif sheet == "QC" and field in ("severity", "code"):
                fill = {"ERROR": "FBE2E2", "WARNING": "FCE8D5"}.get(r["severity"])
            elif sheet == "Long Results" and field in (
                "raw_value", "dilution_factor", "corrected_value", "value", data.pct, "status"
            ):
                fill = GOLD if field == "dilution_factor" and value >= data.threshold else data.color(r)
            write(ws, i, j, value, fill=fill)

        if sheet == "Group Summary":
            last = len(data.registry) + 1
            # Exact text comparison also handles wildcard characters and case-sensitive names.
            same = f"--EXACT('Animal Registry'!$E$2:$E${last},A{i})"
            ws[f"B{i}"] = f"=SUMPRODUCT({same})"
            ws[f"C{i}"] = f'=SUMPRODUCT({same},--(\'Animal Registry\'!$G$2:$G${last}<>""))'
        if sheet == "Long Results":
            # v1.4 columns N:U = raw, factor, corrected, notes, value, baseline, pct, status.
            base = data.index[r["animal_id"], r["metric"], data.base]
            dilution = data.dilutions.get((r["animal_id"], r["timepoint"]))
            if dilution and r["metric"] in data.rows["Dilutions"][dilution-2]["metrics"].split(";"):
                ws[f"O{i}"] = f"=Dilutions!D{dilution}"
            if parse_decimal(r["raw_value"]) is not None:
                ws[f"P{i}"] = f'=IF(COUNT(N{i}:O{i})=2,N{i}*O{i},"")'
                ws[f"R{i}"] = f"=P{i}"
            if data.results[base - 2]["status"] == "OBSERVED":
                ws[f"S{i}"] = f'=IF(U{base}="OBSERVED",P{base},"")'
            if r["status"] == "OBSERVED":
                numerator = f"P{i}" if data.pct == "pct_D0" else f"(P{i}-S{i})"
                ws[f"T{i}"] = (
                    f'=IF(AND(U{i}="OBSERVED",COUNT(P{i},S{i})=2,S{i}<>0),'
                    f'ROUND({numerator}/S{i}*100,2),"")'
                )
                ws[f"T{i}"].number_format = "0.00"
    finish(ws, "E2" if sheet == "Long Results" else "B2")


def write_metric(ws, data, metric, audit):
    labels = data.labels
    n = len(labels)
    titles = ["Cage", "Tag", "Animal ID", "Group", "Notes", "Death date"]
    for title in ("Absolute", data.pct_title, "Status"):
        titles.extend(f"{label} {title}" for label in labels)
    for j, title in enumerate(titles, 1):
        write(ws, 1, j, title, header=True, fill="146D70" if 6+n < j <= 6+2*n else None)
    for i, animal in enumerate(data.registry, 2):
        aid = animal["animal_id"]
        for j, field in enumerate(FIXED, 1):
            write(ws, i, j, typed(field, animal[field]))
        for j, label in enumerate(labels, 7):
            row = data.index[aid, metric, label]
            record = data.results[row - 2]
            fill = data.color(record)
            for column, field, source in [(j, "corrected_value", "P"), (j+n, data.pct, "T")]:
                number = data.number(record, field)
                formula = audit and number is not None
                value = f"='Long Results'!{source}{row}" if formula else number
                write(ws, i, column, value, formula=formula, fill=fill,
                      fmt="0.00" if field == data.pct else None)
            status = record["status"]
            if record["dilution_factor"] != "1":
                status += " / " + record["dilution_factor"] + "×"
            for flag in record["qc_flags"].split(";"):
                if flag.startswith("BASELINE_"):
                    status += " / " + flag
            write(ws, i, j+2*n, status, fill=fill)
    finish(ws, "G2")


def write_graphpad(ws, data, metric, short):
    positions = {animal["animal_id"]: i for i, animal in enumerate(data.registry, 2)}
    for j, (group, aid) in enumerate(zip(data.head, data.ids), 1):
        write(ws, 1, j, group, header=True)
        write(ws, 2, j, aid, header=True, fill="146D70")
    for j in range(2, len(data.ids)+1, data.width):
        if data.width > 1:
            ws.merge_cells(start_row=1, end_row=1, start_column=j, end_column=j+data.width-1)
    for i, (label, x) in enumerate(zip(data.labels, data.xs), 3):
        write(ws, i, 1, Decimal(x))
        pct_column = col(7 + len(data.labels) + i - 3)
        for j, aid in enumerate(data.ids[1:], 2):
            if not aid:
                write(ws, i, j, None)
                continue
            r = data.record(aid, metric, label)
            valid = data.number(r, data.pct) is not None
            value = f"={quote_sheetname(short)}!{pct_column}{positions[aid]}" if valid else None
            write(ws, i, j, value, formula=valid, fill=data.color(r), fmt="0.00")
    finish(ws, "B3", headers=2, filtered=False)


def workbook(data, path, audit):
    book = Workbook()
    book.remove(book.active)
    book.calculation.fullCalcOnLoad = True
    book.calculation.calcMode = "autoNoTable"
    if audit:
        write_readme(book.create_sheet("README"), data)
    for title in INPUTS:
        if audit or title in ("Animal Registry", "Dilutions"):
            write_source(book.create_sheet(title), data)
    for metric, short in data.metrics.items():
        write_metric(book.create_sheet(short), data, metric, audit)
    if audit:
        for metric, short in data.metrics.items():
            write_graphpad(book.create_sheet(f"GraphPad {short}"), data, metric, short)
    book.save(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--time-unit", choices=("hours", "days"), default="hours")
    parser.add_argument("--highlight-dilution-threshold", type=float, default=4.0)
    parser.add_argument("--prefix", default="CBC")
    args = parser.parse_args(argv)
    threshold = Decimal(str(args.highlight_dilution_threshold))
    if not threshold.is_finite() or threshold <= 0:
        parser.error("dilution threshold must be positive and finite")
    if not args.prefix.strip() or re.search(r'[\\/:*?"<>|\x00-\x1f]', args.prefix):
        parser.error("--prefix must be a filename prefix without path separators")
    try:
        data = Analysis(args.analysis_dir, args.time_unit, threshold)
        if data.manifest["counts"]["qc_severity"].get("ERROR"):
            print("QC ERROR present. For review only. Resolve before plotting.", file=sys.stderr)
        output = args.output_dir
        output.mkdir(parents=True, exist_ok=True)
        export_tsv(data, output)
        workbook(data, output / f"{args.prefix}_audit_workbook.xlsx", True)
        workbook(data, output / f"{args.prefix}_shimo_paste_ready.xlsx", False)
    except (OSError, ValueError, KeyError, ArithmeticError, csv.Error) as exc:
        parser.error(f"Cannot export analysis: {exc}")
    print(f"Exported {len(data.metrics)} metrics to {output} ({data.pct_title}, {data.x_title})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
