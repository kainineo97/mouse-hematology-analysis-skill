# GraphPad Prism 粘贴表规范

当需要可直接复制到 GraphPad Prism（或供 `scripts/build_prism_project.py` 自动导入）的 XY 数据表时使用本规范。每个指标输出独立表格，不混合不同指标。

## 1. 文件集与时间单位

- 核心引擎 `scripts/analyze_hematology.py` 为每个指标输出 `graphpad_<metric>.tsv`（相对基线百分比，X 列默认为 `Time (days)`）。
- 交付导出器 `scripts/export_deliverables.py` 在 `Prism/` 目录（及 `Prism_paste_tables.zip`）中为每个指标同时输出两套矩形 TSV 与 `使用说明.txt`：
  - `<SHORT>_absolute.tsv`：经稀释校正后的绝对值；
  - `<SHORT>_pct_baseline.tsv`（默认 `percent_of_baseline` 模式）或 `<SHORT>_delta_pct.tsv`（`percent_change` 模式）：相对基线百分比。
- 通过 `--time-unit hours`（默认）或 `--time-unit days` 控制 X 列标题与刻度：
  - `hours` 模式：首列标题 `Time (hours)`，由配置中的 `day × 24` 换算并清理浮点尾数（如 `0, 0.5, 2, 6, 12, 24, 48, 120`）；
  - `days` 模式：首列标题 `Time (days)`，直接使用配置中的 `day`。
  - 注意：多时间点在同一天采样（如 `0H / 0.5H / 2H / 6H / 12H`）时，`analysis_config.json` 中必须显式填写精确的以天为单位的 `day`（如 `0.5/24 = 0.020833333333333332`），避免按日期相减导致同日多个时间点折叠为同一个 X 值。

## 2. 矩形表结构

- 第一列是数值型 X 时间列；每个实验组是一个 Y 数据集，从左到右严格按本次运行的有效 `group_order` 排列（优先级：命令行 `--group-order` > 配置 `group_order` > 初始登记表首次出现顺序）。不得按字母自动重排，也不得复用其他实验的组序。
- 动物为组内并排重复子列，按初始登记表顺序固定位置；同一动物在所有时间点保持同一子列，便于重复测量追踪。
- 所有组使用相同的重复子列宽（取最大组初始动物数）；较小分组尾部补空列，严禁 `rstrip` 裁剪行尾空列。
- 第 1 行在每个组块首列写组名、其余子列留空；第 2 行写 `X` 与动物 ID；第 3 行起按配置顺序每个时间点占一行。

示意（`hours` 模式，2 组不等宽，最大组宽 2）：

```text
Time (hours)	PBS		GroupA	
X	10	11	20	
0	100.00	100.00	100.00	
2	95.24	65.38	177.14	
24	119.05		84.62	
```

## 3. 数值与空白规则

- 所有百分比均在完成稀释校正（`corrected = raw × dilution_factor`，含基线校正）后计算，并按 `ROUND_HALF_UP` 保留两位小数（句点小数点）。
- 默认 `percent_of_baseline` 口径下，有效基线显示 `100.00`；`percent_change` 口径下显示 `0.00`。
- `DEAD`、`MISSING_SAMPLE`、`MISSING_METRIC`、`NON_NUMERIC`、`DUPLICATE_SAMPLE`、`POST_DEATH_DATA`、基线缺失及基线为 0（仅相对表）的位置保持**空白**，绝不写 `0`、`NA`、短横线或插补值。
- 有效仪器读数为 `0` 时，在 `absolute` 表中如实保留 `0.00`。

## 4. 手动粘贴与自动导入

- **手动粘贴**：在 Prism 新建 XY 表，选择 `Enter replicate values in side-by-side subcolumns`，将重复子列数设为最大组动物数；核对前两行组名与动物编号后，从第 3 行数据区首列 X 开始粘贴，保留全部空位。
- **自动导入本机 Prism 10/11**：可直接将 `Prism/` 目录交给 `scripts/build_prism_project.py` 自动构建 `.prism` 工程与 PNG 预览，详见 [Prism 自动化协议](prism-automation.md)。
