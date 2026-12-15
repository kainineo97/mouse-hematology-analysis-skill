---
name: mouse-hematology-analysis
description: 按初始登记表整理小鼠等实验动物的纵向血常规（CBC）CSV，预检异常，校正稀释与基线，导出可审计 Excel、石墨纯值表及 GraphPad Prism XY 表。需要本机 Prism 自动成图、空白样式模板或工程回读核验时也适用。
metadata:
  version: "2.0.0"
---

# 小鼠血常规纵向分析 · v2.0.0

从原始记录追溯到每只动物的数值、状态及图中位置。全程保留原件，工作副本和输出放在技能目录外。仅做实验数据整理，不作临床解释、生存分析或缺失值插补。参考图片、工作簿和历史工程只用来核对数据或样式。

```mermaid
flowchart TD
    A["Phase 0 · 只读预检登记表、稀释记录与原始 CSV"] --> B{"编号、时间、倍数和异常已确认？"}
    B -->|否| C["列出冲突，核实原始记录并更正工作副本"]
    C --> A
    B -->|是| D["Phase 1 · 校正读数和基线，生成结果与 QC"]
    D --> E{"严格分析通过？"}
    E -->|否| C
    E -->|是| F["导出公式主表、石墨纯值版、两套 TSV 和 ZIP"]
    F --> G{"用户审核 1 · 数值和组序通过？"}
    G -->|退回| C
    G -->|通过且只需表格| H["交付表格与核对记录"]
    G -->|通过且需要成图| I["Phase 2 · 选择模板，在本机 Prism 导入并逐图刷新"]
    I --> J["保存工程，逐格回读 ZIP 并检查 PNG"]
    J --> K{"数值、空位、绑定和预览均通过？"}
    K -->|否| L["定位输入或模板差异，修正后重跑"]
    L -->|数据变化| A
    L -->|仅模板变化| I
    K -->|是| M{"用户审核 2 · 工程和图形通过？"}
    M -->|退回| L
    M -->|通过| N["交付工程、预览和核验报告"]
```

下列命令从技能根目录运行，`../cbc-study` 代表独立项目目录。三道确认均由执行者落实，脚本不会弹窗代替审核。只交付表格时，在审核 1 通过后结束。

## 准备项目

先读 [输入与输出契约](references/input-output-contract.md)。已有配置就沿用。缺少模板时，可在新目录初始化，填好登记表、采样日期、时间映射与源文件路径后开始只读预检。

```bash
python -B scripts/init_project.py ../cbc-study --project-name cbc-study --timepoints "0H,2H,24H" --metrics "WBC,Neu#,Lym#,RBC,HGB,PLT"
```

初始化器只从 `D数字` 推断 `day`，默认以第一个标签为基线。小时实验需显式填入以**天**为单位的 `day`。上述三点分别填 `0`、`0.08333333333333333`、`1`，并确认 `baseline_timepoint` 为 `0H`。未提供可解析的 `day` 时，按采集日相对基线的整日差取值，同日两次采样会重合。

## Phase 0 · 只读预检与异常确认

1. 核对初始登记表 `animal_registry.csv`。笼号、耳标和编号按文本处理，默认 `animal_id = cage + tag`，耳标范围 0–5。若使用独立 ID，确认 `animal_id_mode=registry` 和逐只编号。不得根据仪器样本集合反推分组或死亡。
2. **防止 Excel 误转日期。** 用文本导入方式把编号列指定为文本，核对前导零、连字符、日期样式及科学计数法。只有 XLSX 时只读查看原值和单元格格式，核准后另存 CSV 工作副本。引擎直接读取 CSV。`check_excel_ids` 仅提示部分日期形编号，列表为空也要核对原始导出。日期序列号或变形的 ID 不能靠猜测还原。
3. 每个时间点明确标签、采集日和 `sources`，同一文件只分配一次。核对 `sample_id_column`、`date_column`、排除项和带单位的指标表头。死亡默认从死亡当日算起（`death_date_inclusive=true`）。同日先采样后死亡时先确认边界，日期规则不能区分同日不同时刻。
4. 按 [稀释规则](references/dilution-correction.md) 确认有无稀释。无稀释时保留空表头。有稀释时，每只动物每个时间点最多一条记录，填写直接乘数 `dilution_factor >= 1`。`metrics` 留空表示全部所选指标，部分校正时逐项列出。不从 `1:1`、体积或读数推算倍数。
5. 确认组序。`--group-order "PBS,GroupA,GroupB,GroupC"` 仅是四组合成示例，使用时预检和正式分析传入同一顺序。优先级为命令行、配置 `group_order`、登记表首次出现顺序。所有组须恰好各出现一次，组内动物始终按登记顺序。

```bash
python -B scripts/analyze_hematology.py --list-metrics ../cbc-study/raw/0H.csv ../cbc-study/raw/2H.csv ../cbc-study/raw/24H.csv
python -B scripts/analyze_hematology.py --config ../cbc-study/analysis_config.json --preflight
```

`--list-metrics` 单独使用。`--preflight` 只向标准输出打印 JSON，禁止同时指定 `--output-dir` 或 `--overwrite`。核对 `timepoints`、`group_order`、`check_excel_ids`、`dilutions`、`status_counts` 及 `issues`。

**确认门禁**　按动物 ID、时间点、指标、源文件及行号列出异常。区分 `DEAD`、`MISSING_SAMPLE` 和 `MISSING_METRIC`。重复样本、死亡后仍有读数、`*****` 等非数值和基线不可用均须追溯。输入错误返回 2，预检发现 QC ERROR 返回 3。先核实冲突，更正可追溯的工作副本并重检。即使返回 0，也须确认可疑编号、稀释倍数、死亡边界及未解决的警告。缺少依据时暂停并向用户列出具体待确认项。

## Phase 1 · 核心分析与双 Excel 交付

```bash
python -B scripts/analyze_hematology.py --config ../cbc-study/analysis_config.json --output-dir ../cbc-study/analysis --strict
```

- 检查 `qc_issues.csv`、`results_long.csv` 和 `run_manifest.json`。长表行数应为初始动物数 × 时间点数 × 指标数。以 `source_values.csv`、源记录号和输入哈希追溯。优先使用新输出目录，`--overwrite` 仅用于明确要覆盖引擎已知产物的重跑。
- `--strict` 遇到 ERROR 会先写出审计文件再返回 3。导出器仍可生成复核用工作簿并发出警告，此时停止正式交付和成图。确认 WARNING，说明 INFO 中的表外样本及稀释登记。
- 先算 `corrected_value = raw_value × dilution_factor`，基线也先校正。默认 `percent_of_baseline` 用校正后当前值 ÷ 校正后基线 × 100，字段名为 `pct_D0`。仅当用户要求相对变化率时用 `percent_change`，即两者之差 ÷ 校正后基线 × 100，字段为 `delta_pct_D0`。百分数四舍五入到两位。无效观测留空，零基线只使相对值留空，有效绝对零值保留。

```bash
python -B scripts/export_deliverables.py --analysis-dir ../cbc-study/analysis --output-dir ../cbc-study/delivery --time-unit hours --highlight-dilution-threshold 4 --prefix CBC
```

安装 `openpyxl` 后按 [双工作簿规范](references/workbook-layout.md) 和 [XY 布局](references/graphpad-prism-layout.md) 检查交付目录。

| 产物 | 核对重点 |
|---|---|
| `CBC_audit_workbook.xlsx` | 从 `Dilutions`、`Long Results` 追到指标页及 `GraphPad` 页。重算后检查公式错误，核对组别计数和固定子列。 |
| `CBC_shimo_paste_ready.xlsx` | 石墨文档纯值直贴，零公式。逐格对照有效值、空位和状态，以 `=` 开头的备注保持文本。 |
| `Prism/`、`Prism_paste_tables.zip` | 每指标 `absolute` 和 `pct_baseline` 两套 TSV。变化率模式将后者换为 `delta_pct`。核对两行表头、X 值和末尾空列。 |

`--time-unit` 可选 `hours`（默认）或 `days`。默认 ≥ 4× 的有效观测用 `#FFF0CC` 底色加粗，异常状态优先。`--prefix` 只改工作簿文件名前缀。

### ⏸️ 用户审核 1

提交 QC 摘要、有效组序、基线与时间单位、双表和 TSV/ZIP。手算普通比例、超过 100 的比例（若有），并复核一次高倍校正和一次基线校正（若有）。请用户确认数据、组序和绘图口径。**通过后才进入 Phase 2**。若更正数据，回到预检并重新导出整套结果。

## Phase 2 · 本机 GraphPad Prism 10/11 成图与核验

先读 [Prism 自动化协议](references/prism-automation.md)。从 `delivery/Prism` 读取同一口径的 TSV。内置模板匹配 `PLT,WBC,NEU,LYM,RBC,HGB`，其他指标需提供标题匹配的 `--reference-prism FILE`。`--metrics` 使用逗号分隔的短标题，顺序就是工程中的顺序。`--kind` 可选 `pct_baseline`、`delta_pct` 或 `absolute`。

先离线演练，检查 `template.prism`、ASCII CSV 表头、组序、导入顺序和 `build.pzc`。这一步不生成已填充工程。

```bash
python -B scripts/build_prism_project.py --prism-dir ../cbc-study/delivery/Prism --kind pct_baseline --dry-run-dir ../cbc-study/dry
```

实际运行需要 Windows 和本机 Prism 10/11。核准 ASCII 组名，保存并关闭已有 Prism 窗口。脚本含 `Exit`，不要默认启用 `--allow-running-prism`。可用 `--prism-exe PATH` 或 `PRISM_EXE` 指定程序。没有运行条件时交付表格、演练结果并说明尚未成图。

```bash
python -B scripts/build_prism_project.py --prism-dir ../cbc-study/delivery/Prism --kind pct_baseline --output-dir ../cbc-study/plots --output-prism ../cbc-study/plots/CBC.prism
python -B scripts/build_prism_project.py --verify-only ../cbc-study/plots/CBC.prism --prism-dir ../cbc-study/delivery/Prism --kind pct_baseline --output-dir ../cbc-study/recheck
```

正式运行逐图刷新、导出高清 PNG 预览并保存工程。脚本重新打开工程 ZIP，按 TSV 核对表名、组序、重复宽度、图表绑定及全部数值和空位。核验成功、单图非空后才复制工程与预览。另行复验时沿用相同的 `--metrics` 和 `--kind`。任一差异均须定位并重跑，不能手填 0 或跳过绑定检查。

### ⏸️ 用户审核 2

交付 `CBC.prism`、`prism_verification.json`、`Prism_previews/` 内的逐指标 PNG 和可选 `overview.png`（需 Pillow）。报告每表检查的行数、单元格数和空位数。请用户复核图例、组序、坐标轴、计量单位、连线、缺失位置和预览清晰度。只有报告 `ok=true` 且用户审核通过才标记成图完成。
