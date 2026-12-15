#!/usr/bin/env python3
"""Render the bilingual README workflow without opening a GUI."""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Circle, FancyBboxPatch, Polygon, Rectangle


DEFAULT = Path(__file__).resolve().parents[1] / "docs" / "workflow.png"
NAVY, TEXT, MUTED, PAPER = "#142E42", "#243F51", "#496373", "#EFF4F6"
TEAL, BLUE, INDIGO = "#007B72", "#195F99", "#545399"

# Each step has a concise heading, followed by its inputs, action or decision.
PHASES = [
    (TEAL, "数据预检与确认", "Preflight",
     [
        ("只读核对原始记录", "Review inputs in read-only mode",
         "仪器 CSV / XLSX、分组与死亡记录\n稀释登记、采样时间与基线",
         "CSV / XLSX, groups and death dates\nDilution log, timepoints and baseline"),
        ("逐项检查异常", "Flag discrepancies",
         "Excel 日期误转、死亡后样本、缺样\n非数值 ***** 和高倍稀释",
         "Excel date coercion, post-death rows,\nmissing samples, ***** and high dilution"),
        ("列出待确认项", "List unresolved records",
         "按动物 ID、时间点和指标定位\n核实死亡边界与直接校正倍数",
         "Trace animal ID, timepoint and metric.\nConfirm death cutoffs and multipliers."),
     ], "人工确认", "缺漏不猜补", "Confirm inputs", "Never impute"),
    (BLUE, "核心分析与双表导出", "Analyze and export",
     [
        ("analyze_hematology.py", "analyze_hematology.py",
         "纯标准库计算原始值 × 稀释倍数\n再按校正后基线计算 % of Baseline",
         "Standard library only. Apply multipliers\nbefore calculating % of Baseline."),
        ("export_deliverables.py", "export_deliverables.py",
         "可审计公式主工作簿\n石墨纯值直贴版，保留状态与底色",
         "Auditable formulas and a values-only\nShimo copy with matching status colors"),
        ("Prism TSV / ZIP", "Prism TSV / ZIP",
         "导出绝对值与百分比两套矩形表\n固定动物子列，缺失位置留空",
         "Absolute and relative XY tables.\nKeep replicates fixed and gaps empty."),
     ], "用户审核 1", "核对 QC、组序与数值", "Review 1", "QC, groups and values"),
    (INDIGO, "本机 Prism 成图与核验", "Plot and verify locally",
     [
        ("build_prism_project.py", "build_prism_project.py",
         "按表名筛选内置或历史模板\n使用 ASCII 临时目录执行 .pzc",
         "Select template sheets by title.\nRun .pzc in an ASCII staging folder."),
        ("GraphPad Prism 10 / 11", "GraphPad Prism 10 / 11",
         "导入 CSV，逐图刷新后保存 .prism\n每指标一张 PNG，六指标示例附总览",
         "Import CSV, refresh graphs, save .prism.\nSix example PNGs plus an overview."),
        ("ZIP 内逐格回读", "Read back the project ZIP",
         "核对表名、列标题与图表绑定\n100% 比对 TSV 数值和空位",
         "Check titles and graph bindings.\nCompare every value and gap to TSV."),
     ], "用户审核 2", "查看核验报告与成图", "Review 2", "Report and figures"),
]


def render(output):
    installed = {f.name for f in font_manager.fontManager.ttflist}
    choices = ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Noto Sans CJK JP",
               "Source Han Sans SC", "PingFang SC", "WenQuanYi Zen Hei")
    family = next((f for f in choices if f in installed), "DejaVu Sans")
    zh = family != "DejaVu Sans"
    fig = plt.figure(figsize=(16, 9), dpi=220, facecolor=PAPER)
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, 1600), ylim=(900, 0))
    ax.axis("off")
    labels = []

    def box(x, y, w, h, color, radius=14):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={radius}",
                                    facecolor=color, edgecolor="none"))

    def label(x, y, string, size, color=TEXT, bold=False, align="left", limit=None):
        obj = ax.text(x, y, string, color=color, fontsize=size, ha=align, va="center",
                      weight="bold" if bold else "normal", fontfamily=family, linespacing=1.5)
        labels.append((obj, limit))

    def arrow(x, y, color):
        ax.plot([x-12, x+7], [y, y], color=color, linewidth=1.8)
        ax.add_patch(Polygon([(x+12, y), (x+2, y-6), (x+2, y+6)], fc=color))

    label(52, 50, "小鼠血常规纵向分析" if zh else "Longitudinal mouse hematology", 28, NAVY, True)
    label(54, 102, "从仪器读数到可追溯的工作簿与图表" if zh else
          "From analyzer exports to traceable workbooks and graphs", 15, MUTED)
    label(1546, 54, "MOUSE CBC     /     WORKFLOW     2.0", 13, TEAL, True, "right")
    label(1546, 102, "确认输入后分析，审核数据后成图" if zh else
          "Confirm inputs before analysis and review data before plotting", 14, MUTED, align="right")

    for i, (color, cn, en, steps, gate, detail, gate_en, detail_en) in enumerate(PHASES):
        x = 50 + i * 514
        box(x, 147, 472, 554, "white", 18)
        box(x+23, 171, 54, 42, color, 10)
        label(x+50, 191, f"0{i}", 15, "white", True, "center")
        label(x+93, 191, cn if zh else en, 17, NAVY, True, limit=368)
        ax.plot([x+24, x+448], [233, 233], lw=1, color="#DFE8EE")
        ax.plot([x+31, x+31], [270, 516], lw=1.3, color="#D2DEE6")
        for j, (head, head_en, body, body_en) in enumerate(steps):
            y = 269 + j*122
            ax.add_patch(Circle((x+31, y), 6.5, color=color, zorder=3))
            label(x+54, y, head if zh else head_en, 15, color, True, limit=410)
            label(x+54, y+54, body if zh else body_en, 13.6 if zh else 12.5, TEXT, limit=407)
        box(x+16, 615, 440, 69, "#FFF1D7", 11)
        for dx in (35, 44):
            ax.add_patch(Rectangle((x+dx, 641), 5, 17, color="#87520D"))
        label(x+63, 649, gate if zh else gate_en, 14, "#75440B", True)
        label(x+439, 649, detail if zh else detail_en, 12.8, "#75440B", align="right")
        if i < 2:
            arrow(x+493, 193, MUTED)

    box(50, 727, 1500, 127, NAVY, 16)
    label(79, 759, "快速命令" if zh else "Command sequence", 14, "#84DCD3", True)
    label(1516, 759, "发现差异就回到原始记录，修正后重跑并复核" if zh else
          "Resolve discrepancies at the source, then rerun and review.", 13, "#DBE9F2", align="right")
    commands = ["init_project.py", "analyze_hematology.py", "export_deliverables.py", "build_prism_project.py"]
    for x, name in zip([80, 382, 785, 1184], commands):
        label(x, 811, name, 14.5, "white", True)
    for x in (324, 725, 1126):
        arrow(x, 811, "#84DCD3")

    # Check actual font extents, including fallback fonts, before writing the image.
    fig.canvas.draw()
    bounds = []
    for obj, width in labels:
        rect = obj.get_window_extent().transformed(ax.transData.inverted())
        if width and rect.width > width:
            obj.set_fontsize(obj.get_fontsize() * width / rect.width)
            rect = obj.get_window_extent().transformed(ax.transData.inverted())
        if any(rect.overlaps(other) for other in bounds):
            raise ValueError(f"Overlapping workflow label with {family}: {obj.get_text()}")
        bounds.append(rect)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=220)
    plt.close(fig)
    print(f"Rendered {output} with {family}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT)
    render(parser.parse_args().output)
