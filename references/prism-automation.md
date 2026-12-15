# GraphPad Prism 10/11 自动化与回读核验协议

本规范用于将第 1 阶段产出的 `Prism/*.tsv` 通过本机 Windows 版 GraphPad Prism 10/11（`.pzc` 脚本）自动生成 `.prism` 工程文件、导出各指标高清 PNG 预览图与总览图，并对生成工程做 ZIP 级逐格回读核验。

## 1. `.prism` 工程内部结构

GraphPad Prism 10/11 的 `.prism` 文件本质上是 ZIP 压缩包，核心成员如下：

| 内部路径 | 作用 |
|---|---|
| `document.json` | 工程全局元数据、导航器页签顺序（`sheets.data`、`sheets.graphs`、`sheets.info`）、`sheetAttributesMap` 与 `uiSettings.currentSheets` |
| `data/sheets/<uid>/sheet.json` | DataSheet 标题、XY 表格格式（`replicatesCount`、`xDataSet`、`dataSets`、关联 `table.uid`） |
| `data/tables/<table_uid>/data.csv` | 表格实际数值与空位矩阵（Prism 可能保留尾部全空分配行） |
| `data/sets/<set_uid>.json` | X 列及各 Y 数据集的列标题（如 `Time (Hours)`、`PBS`、`GroupA` 等）与显示格式 |
| `graphs/<uid>/sheet.json` | GraphSheet 标题与所绑定的 `inputDataSets` 列表 |
| `graphs/<uid>/data.bin` | 图形样式二进制数据（组别配色、符号形状、线宽、误差棒、图例、坐标轴风格） |
| `info/<uid>/sheet.json` | 项目信息表（Experiment Date、Notes 等） |

## 2. 模板策略与表名筛选

`scripts/build_prism_project.py` 支持两种样式来源：

1. **内置脱敏空白样式模板**（默认）：`assets/cbc_6metrics_style_template.prism`，预设 `PLT, WBC, NEU, LYM, RBC, HGB` 六张 XY 数据表与六张对应折线图，数据区完全为空且已清除实验日期与用户名，但完整保留四组配色、图标形状、线宽与坐标轴版式。
2. **自定义历史参考工程**：通过 `--reference-prism <file.prism>` 指定历史 `.prism` 工程；脚本按 `--metrics` 列表读取 `sheet.json` 中的 `title` 动态筛选目标表与对应图，自动剥离无关工作表及其关联的 `tables`/`sets`/`sheetAttributesMap` 条目，不硬编码任何 UUID。

## 3. 四项实战避坑规范

以下四项规则已固化在 `scripts/build_prism_project.py` 中，任何人工修改或二次开发均不得破坏：

1. **`Import "<file>.csv", 0, 0` 必须包含第 1 行列标题**：
   - Prism 脚本的 `row=0` 对应表格列标题行，而非第 1 行数据。若导入无表头 CSV，首行数据会覆盖 `Time (Hours)` 与各组组名导致图例错乱并丢失基线点。
   - 导入 CSV 必须为无 BOM ASCII 文件，第 1 行写 `Time (Hours)`（或 `Time (Days)`）及各组组名与重复子列空位，第 2 行起写各时间点数据，随后紧接 `SetSheetTitle "<metric>"` 锁定表名。
2. **在纯 ASCII 无空格临时目录执行 `.pzc`**：
   - Prism 的 `SetPath` / `Open` / `Save` 在含空格或非 ASCII 中文路径下容易失败。脚本一律在系统临时目录下的纯 ASCII 无空格暂存目录中生成 `template.prism`、`<metric>.csv` 与 `build.pzc`，执行成功并核验通过后再复制到用户目标目录。
3. **必须在 `Save` 之前执行 `GoTo G i` 刷新全部图表**：
   - 在 Prism 11 中，若在 `Import` 后直接 `Save` 而不先访问每张 Graph，未激活图形的 `graphs/<uid>/sheet.json` 中 `inputDataSets` 可能滞留为旧数据集 UUID。
   - 正确命令顺序固定为：`RecalcAll` → 依次 `GoTo G 1..N`（同时 `ExportPNG`）→ `Save` → `Close` → `Exit`。
4. **空白模板脱敏与空表绑定规则**：
   - 使用 `--export-blank-template` 生成共享模板时，必须清空所有 `data.csv` 数值行，并清洗 `document.json` 的用户信息/日期及 `info/*/sheet.json` 的实验日期。
   - 当表格为空时，Prism 会省略或置空 `graph.inputDataSets`；因此 `--verify-only --blank-template` 允许 `inputDataSets` 为空，但严格要求 `data.csv` 非空数据行数为 0 且 `graphs/<uid>/data.bin` 非空；导入新数据后，Prism 会自动重新绑定并保留全部原有配色与图标。

## 4. 安全防护与命令行用法

- **防止误关用户窗口**：脚本末尾包含 `Exit`。默认运行前检测本机是否已有运行中的 `prism*.exe` 进程，发现时中止并提示用户先保存关闭，仅在确认安全时才可显式传入 `--allow-running-prism`。
- **可执行文件定位**：优先使用 `--prism-exe`，其次读取环境变量 `PRISM_EXE`，否则探测常见 Windows Prism 安装路径。

```bash
# 1. 离线演练（不启动 Prism GUI，检查模板剥离、CSV 表头与 .pzc 命令顺序）
python -B scripts/build_prism_project.py \
  --prism-dir ../cbc-study/delivery/Prism \
  --kind pct_baseline \
  --dry-run-dir ../cbc-study/dry

# 2. 调用本机 Prism 10/11 正式生成工程与 PNG 预览，并自动执行逐格核验
python -B scripts/build_prism_project.py \
  --prism-dir ../cbc-study/delivery/Prism \
  --kind pct_baseline \
  --output-dir ../cbc-study/plots \
  --output-prism ../cbc-study/plots/CBC.prism

# 3. 独立复验已有 .prism 工程（不启动 Prism GUI）
python -B scripts/build_prism_project.py \
  --verify-only ../cbc-study/plots/CBC.prism \
  --prism-dir ../cbc-study/delivery/Prism \
  --kind pct_baseline \
  --output-dir ../cbc-study/recheck
```

## 5. 独立回读核验清单

`verify_prism_project` 在复制正式产物前及 `--verify-only` 模式下逐项检查并写入 `prism_verification.json`：

- 导航器恰好包含目标数量的 DataSheet、GraphSheet 与 1 张 InfoSheet，顺序与 `--metrics` 完全一致，且无残留无关文件或悬空引用；
- 每张 DataSheet 的 `replicatesCount`、X 列标题与 Y 数据集组名顺序与源 TSV 100% 匹配；
- 非空白工程中每张 Graph 的 `inputDataSets` 精准指向对应 DataSheet 的 `dataSets`，且 `data.bin` 非空；
- 读回每张表 `data/tables/<uid>/data.csv`（忽略纯空尾行），按 `Decimal` 逐格核对全部数值与空位，绝不允许将缺失/死亡/填充空位写入 `0`；
- 校验全部单指标 PNG 预览及可选 `overview.png` 为非空白有效 PNG。
