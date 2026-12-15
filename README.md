# Mouse Hematology Analysis Skill (`v2.0.0`)

面向小鼠及其他实验动物纵向血常规（CBC）数据的端到端分析技能与工具包。支持从原始仪器导出（CSV / XLSX）只读预检、PBS 稀释倍数校正、死亡/缺样/非数值状态区分，到一键产出**可审计公式 Excel 主工作簿**、**石墨文档纯值直贴版**、**GraphPad Prism 双套 XY TSV/ZIP**，并可直接调用本机 Windows **GraphPad Prism 10/11** 自动生成统一配色的 `.prism` 工程文件、高清图表预览与 ZIP 逐格回读核验报告。

> 本工具仅用于实验数据整理与自动化制表/成图，不提供临床诊断解释、生存统计检验或缺失值插补。原始仪器文件全程只读，绝不将空白或死亡缺失补为 `0`。

![小鼠血常规纵向分析工作流程图](docs/workflow.png)

---

## 一、工作流程图与人机协同闭环

完整流程内置**三道人工确认/审核门禁**（预检确认门禁、审核 1 确认表格数值、审核 2 确认 Prism 成图），缺漏与冲突一律先向用户确认，不自行猜补。

```mermaid
flowchart TD
    A["Phase 0 · 只读预检登记表、稀释记录与原始 CSV/XLSX"] --> B{"编号、时间、倍数和异常已确认？"}
    B -->|否| C["列出冲突与缺漏，核实原始记录并修正工作副本"]
    C --> A
    B -->|是| D["Phase 1 · analyze_hematology.py 校正稀释与基线并生成 QC"]
    D --> E{"严格模式通过？"}
    E -->|否| C
    E -->|是| F["export_deliverables.py 导出公式主表、石墨纯值版与 Prism TSV/ZIP"]
    F --> G{"⏸️ 用户审核 1 · 数值、4× 标记与组序通过？"}
    G -->|退回修正| C
    G -->|仅需表格交付| H["交付双工作簿、Prism TSV/ZIP 与核验记录"]
    G -->|通过并自动成图| I["Phase 2 · build_prism_project.py 调用本机 Prism 导入并逐图刷新"]
    I --> J["保存 .prism 工程、导出 PNG 预览并逐格回读 ZIP 核验"]
    J --> K{"数值、空位、图表绑定与预览全通过？"}
    K -->|否| L["定位数据或模板差异并修正重跑"]
    L -->|数据变更| A
    L -->|仅模板调整| I
    K -->|是| M{"⏸️ 用户审核 2 · 配色、图标与坐标轴通过？"}
    M -->|退回调整| L
    M -->|通过| N["交付 .prism 工程、高清预览图与 prism_verification.json"]
```

---

## 二、v2.0.0 核心能力与升级亮点

- **Phase 0 只读预检（`--preflight`）**：在不写任何输出前先完成内存级匹配与 QC 扫描，自动识别潜在的 Excel 日期误转编号、死亡边界冲突、重复样本、缺样与 `*****` 非数值读数。
- **纯标准库核心引擎（100% 向后兼容 v1.4.0）**：`analyze_hematology.py` 与 `init_project.py` 零第三方依赖，支持 UTF-8 / UTF-8 BOM / GB18030，严格按 `corrected = raw × dilution_factor` 先校正（含基线）再算 `% of Baseline`（或 `percent_change`），支持命令行/配置自定义 GraphPad `group_order`。
- **双 Excel + 双 Prism TSV 一键交付（`export_deliverables.py`）**：
  - **可审计公式主工作簿**（`CBC_audit_workbook.xlsx`）：含 `README`、`Animal Registry`、`Dilutions`、`Group Summary`、`QC`、`Long Results`、逐指标展示表与逐指标 `GraphPad <metric>` 矩形表，动态公式零报错；高倍稀释样本（默认 `>= 4×`）以浅金黄粗体 `#FFF0CC` 醒目标记。
  - **石墨文档纯值直贴版**（`CBC_shimo_paste_ready.xlsx`）：与主表版式、配色、高倍稀释高亮和状态色块完全一致，但**全部单元格物化为纯数值（0 公式）**，整表 `Ctrl+A, Ctrl+C` 粘贴至石墨文档/飞书表格不报 `#REF!`。
  - **GraphPad Prism 粘贴包**（`Prism/` 与 `Prism_paste_tables.zip`）：每指标同时导出稀释校正绝对值（`*_absolute.tsv`）与相对基线百分比（`*_pct_baseline.tsv` 或 `*_delta_pct.tsv`），支持 `--time-unit hours|days`，保留固定动物子列与所有空位。
- **本机 GraphPad Prism 10/11 自动化成图与回读核验（`build_prism_project.py`）**：
  - 内置已脱敏的 6 指标纯空白样式模板（`assets/cbc_6metrics_style_template.prism`，`PLT/WBC/NEU/LYM/RBC/HGB`），也支持通过 `--reference-prism` 复用任意历史 `.prism` 工程配色与图标（按表名动态筛选，自动剥离无关工作表）。
  - 在纯 ASCII 无空格临时目录执行 `.pzc` 脚本，规避中文/空格路径坑；采用带表头 CSV 导入并在 `Save` 前逐图 `GoTo G` 刷新全部 `inputDataSets` 绑定；内置进程防误杀保护、离线 `--dry-run-dir` 演练与 ZIP 级逐格回读核验。

---

## 三、安装与依赖

### 1. 运行环境

| 功能模块 | 依赖要求 |
|---|---|
| 核心分析引擎（`init_project.py`、`analyze_hematology.py`） | Python 3.10+（仅标准库，**无第三方依赖**） |
| 双工作簿与 Prism 打包导出（`export_deliverables.py`） | `openpyxl` |
| 本机 GraphPad 自动成图（`build_prism_project.py`） | Windows + GraphPad Prism 10/11（可选 `Pillow` 合成总览拼图、`psutil` 检测运行进程） |
| 重新渲染工作流程图（`render_workflow_diagram.py`） | `matplotlib` |

可选依赖一次安装：

```bash
pip install openpyxl Pillow matplotlib psutil
```

### 2. 一键安装为 AI Agent Skill（支持 Codex / Antigravity / Claude Code）

克隆仓库后运行安装脚本，会自动探测本机已存在的 `~/.codex/skills`、`~/.gemini/config/skills`、`~/.agents/skills`、`~/.claude/skills` 并将完整 Skill（含 `SKILL.md`、`scripts/`、`references/`、`assets/`、`examples/`）同步安装为 `mouse-hematology-analysis`：

**Windows PowerShell：**

```powershell
git clone https://github.com/kainineo97/mouse-hematology-analysis-skill.git
cd mouse-hematology-analysis-skill
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_skill.ps1
# 指定单个安装目录示例：
# powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_skill.ps1 -TargetDir "$HOME\.gemini\config\skills"
```

**macOS / Linux：**

```bash
git clone https://github.com/kainineo97/mouse-hematology-analysis-skill.git
cd mouse-hematology-analysis-skill
sh scripts/install_skill.sh
# 指定单个安装目录示例：
# sh scripts/install_skill.sh --target-dir "$HOME/.codex/skills"
```

安装完成后，在对话中直接调用 `$mouse-hematology-analysis`（或要求按小鼠血常规纵向分析技能处理新批次数据）即可按标准四阶段闭环推进。

---

## 四、快速上手（端到端四步命令）

以下命令均在技能根目录运行，`../cbc-study` 表示放在仓库外部的独立实验项目目录：

### Step 0 · 初始化模板并只读预检

```bash
# 生成空白登记表、稀释表和配置文件（不会覆盖已有文件）
python -B scripts/init_project.py ../cbc-study \
  --project-name cbc-study \
  --timepoints "0H,2H,24H" \
  --metrics "WBC,Neu#,Lym#,RBC,HGB,PLT"

# 查看原始导出文件中的可用指标列名
python -B scripts/analyze_hematology.py \
  --list-metrics ../cbc-study/raw/0H.csv ../cbc-study/raw/2H.csv ../cbc-study/raw/24H.csv

# 填好登记表、时间点 day（以天为单位）与稀释倍数后，先做只读预检（不写文件）
python -B scripts/analyze_hematology.py \
  --config ../cbc-study/analysis_config.json \
  --group-order "PBS,GroupA,GroupB,GroupC" \
  --preflight
```

> 核对预检 JSON 中的 `check_excel_ids`、`dilutions`、`status_counts` 与 `issues`，确认所有异常与稀释口径后再继续。

### Step 1 · 运行核心分析并导出双 Excel 与 Prism TSV/ZIP（⏸️ 用户审核 1）

```bash
# 核心计算与严格 QC 审计
python -B scripts/analyze_hematology.py \
  --config ../cbc-study/analysis_config.json \
  --output-dir ../cbc-study/analysis \
  --group-order "PBS,GroupA,GroupB,GroupC" \
  --strict

# 一键导出：公式审计主表 + 石墨纯值直贴版 + 双套 Prism TSV & ZIP
python -B scripts/export_deliverables.py \
  --analysis-dir ../cbc-study/analysis \
  --output-dir ../cbc-study/delivery \
  --time-unit hours \
  --highlight-dilution-threshold 4 \
  --prefix CBC
```

### Step 2 · 调用本机 GraphPad Prism 10/11 自动成图与回读核验（⏸️ 用户审核 2）

```bash
# （推荐）先离线干跑，检查模板剥离、ASCII CSV 表头与 .pzc 命令顺序
python -B scripts/build_prism_project.py \
  --prism-dir ../cbc-study/delivery/Prism \
  --kind pct_baseline \
  --dry-run-dir ../cbc-study/dry

# 保存关闭本机已打开的 Prism 后，正式生成 .prism 工程、单图 PNG、总览图与逐格核验报告
python -B scripts/build_prism_project.py \
  --prism-dir ../cbc-study/delivery/Prism \
  --kind pct_baseline \
  --output-dir ../cbc-study/plots \
  --output-prism ../cbc-study/plots/CBC.prism
# 若需沿用历史批次 .prism 配色样式，可追加：--reference-prism path/to/previous.prism

# 随时对已有 .prism 工程执行离线逐格复验（不启动 Prism）
python -B scripts/build_prism_project.py \
  --verify-only ../cbc-study/plots/CBC.prism \
  --prism-dir ../cbc-study/delivery/Prism \
  --kind pct_baseline \
  --output-dir ../cbc-study/recheck
```

### 运行内置合成示例

```bash
python -B scripts/analyze_hematology.py \
  --config examples/minimal/analysis_config.json \
  --output-dir /tmp/cbc_minimal_out \
  --strict
```

---

## 五、仓库目录结构

```text
mouse-hematology-analysis-skill/
├── README.md                                  # 项目说明与端到端使用文档
├── SKILL.md                                   # AI Agent 技能入口与四阶段 SOP（含 Mermaid 流程图）
├── LICENSE                                    # MIT 协议
├── agents/
│   └── openai.yaml                            # 技能元数据与默认提示
├── assets/
│   └── cbc_6metrics_style_template.prism      # 已脱敏 6 指标空白 GraphPad Prism 样式模板
├── docs/
│   └── workflow.png                           # 高清工作流程图
├── scripts/
│   ├── init_project.py                        # 项目模板初始化器（纯标准库）
│   ├── analyze_hematology.py                  # 核心纵向血常规分析与预检引擎（纯标准库）
│   ├── export_deliverables.py                 # 公式审计主表 + 石墨纯值直贴版 + Prism TSV/ZIP 导出器
│   ├── build_prism_project.py                 # 本机 GraphPad Prism 10/11 自动化构建与 ZIP 逐格核验器
│   ├── render_workflow_diagram.py             # 高清工作流程图渲染脚本
│   ├── install_skill.ps1                      # Windows 跨代理一键安装脚本
│   ├── install_skill.sh                       # macOS / Linux 跨代理一键安装脚本
│   ├── test_analyze_hematology.py             # 核心引擎回归测试（6 项）
│   └── test_deliverables_and_prism.py         # 双表导出、Prism 干跑与校验器正反例回归测试（11 项）
├── references/
│   ├── input-output-contract.md               # 输入、状态机与输出契约
│   ├── dilution-correction.md                 # PBS 稀释倍数校正规范
│   ├── workbook-layout.md                     # 双工作簿交付与高倍稀释高亮规范
│   ├── graphpad-prism-layout.md               # Prism XY 双套 TSV 与时间单位规范
│   └── prism-automation.md                    # Prism 10/11 .pzc 自动化与回读核验协议
└── examples/
    └── minimal/                               # 全合成最小示例项目
```

---

## 六、测试与质量验证

从仓库根目录运行全套回归测试（全部使用全合成数据，自动写入系统临时目录并清理）：

```bash
python -B -m unittest discover -s scripts -p "test_*.py" -v
```

测试套件共覆盖 17 项用例：
- `test_analyze_hematology.py`（6 项）：GB18030 读取、纵横匹配、稀释比例校验、状态机、自定义 `group_order`、单时间点 Prism 补齐与防覆盖初始化；
- `test_deliverables_and_prism.py`（11 项）：只读 `--preflight`、双工作簿公式与石墨纯值零公式核验、4× 高亮与 `=` 开头文本安全、双套 TSV/ZIP 矩形校验、Prism 离线干跑与无关表剥离、`.pzc` 中 `GoTo G` 位于 `Save` 之前、以及 `verify_prism_project` 对空位补零/空白模板残留旧值/图表断绑的正反例拦截。

---

## 七、数据隐私与发布约定

- **严禁将真实实验原始数据、动物实验记录、本机绝对路径或分析输出提交到仓库**。
- `examples/minimal/` 中全部数据为合成测试数据；`assets/cbc_6metrics_style_template.prism` 为已清空全部数值并脱敏日期与用户名的纯样式模板。

## License

本项目采用 [MIT License](LICENSE) 开源。
