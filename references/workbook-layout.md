# 双工作簿交付规范（公式审计版 + 石墨文档纯值直贴版）

先运行 `scripts/analyze_hematology.py` 并解决关键 QC，再使用 `scripts/export_deliverables.py` 生成交付工作簿；不得直接修改分析仪原始 CSV。

## 1. 两套工作簿的定位

| 文件（默认前缀 `CBC`） | 用途 | 公式要求 |
|---|---|---|
| `CBC_audit_workbook.xlsx` | 全流程审计、Excel 内复核与公式重算 | 全部校正值、基线百分比、GraphPad 矩形表与分组汇总均使用动态 Excel 公式 |
| `CBC_shimo_paste_ready.xlsx` | 直接 `Ctrl+A, Ctrl+C` 粘贴至石墨文档、飞书表格等在线表格 | **零公式**（所有数值已物化为精确纯数值，避免跨表引用贴入在线表格出现 `#REF!`） |

## 2. 公式审计主工作簿表序

1. `README`：项目名、生成时间、基线定义、百分比公式、死亡日边界、稀释校正规则、输入文件 SHA-256 摘要与状态图例。
2. `Animal Registry`：导入 `animal_registry_normalized.csv`。
3. `Dilutions`：导入 `sample_dilutions_normalized.csv`；即使为空也保留表头，明确本批是否存在稀释校正。高倍稀释记录（默认 `dilution_factor >= 4`）用浅金黄底纹 `#FFF0CC` + 粗体 `#7A4F01` 高亮。
4. `Group Summary`：使用 `COUNTIF` / `COUNTIFS` / `SUM` 动态统计每组初始动物数、各时间点有效样本数与死亡记录。
5. `QC`：导入 `qc_issues.csv`；按 `Severity` 筛选，同时以底色与文本标明 `ERROR` / `WARNING` / `INFO`。
6. `Long Results`：单行表头、单元格单一数据类型，保留仪器原值、动态引用 `Dilutions` 的倍数、校正值公式、基线公式、`% of Baseline`（或 `delta_pct`）公式、状态及源行溯源。
7. 各指标展示表（短名如 `WBC`、`NEU`、`LYM`、`RBC`、`HGB`、`PLT`）：按初始动物登记顺序展开，横向按时间点成对排列校正值与百分比公式，右侧保留完整 `Sample status` 文本列、死亡日期与备注列。
8. 各指标 `GraphPad <SHORT>` 矩形表：直接公式引用 `Long Results`，保持纯净矩形（第 1 行为组名、第 2 行为动物 ID、第 3 行起为时间点数据），不在数据块内插入说明、空行或汇总公式。

## 3. 石墨文档纯值直贴版表序

1. 各指标展示表（`WBC`、`NEU`、`LYM`、`RBC`、`HGB`、`PLT` 等）：与主工作簿保持完全一致的列布局、双行表头（日期 + 时间点）、分组浅色标记、高倍稀释浅黄粗体高亮与状态底纹/右侧状态文本，但**全部单元格写入精确纯数值与纯文本（0 公式）**；以 `=` 开头的备注按纯文本存储防止被误解析为公式。
2. `Animal Registry`：纯值动物登记与结局表。
3. `Dilutions`：纯值稀释登记与高倍稀释高亮表。

## 4. 样式、公式与状态编码

- **颜色与文本双编码**：
  - 高倍稀释有效读数（默认 `>= 4×`，可通过 `--highlight-dilution-threshold` 调整）：浅金黄底纹 `#FFF0CC` + 粗体 `#7A4F01`；异常状态优先级高于稀释高亮。
  - `DEAD`：灰底 `#E8E8E8`、灰字 `#777777`；
  - `MISSING_SAMPLE` / `MISSING_METRIC`：淡橙底 `#FCE8D5`；
  - `NON_NUMERIC` / `POST_DEATH_DATA` / `DUPLICATE_SAMPLE`：淡红底 `#FBE2E2`。
  - 所有缺失或无效单元格保持**空白**，绝不写 `0`、`NA` 或短横线，且右侧 `Sample status` 列始终保留明确状态文本。
- **百分比公式规范**：
  - 默认 `percent_of_baseline`：`=IF(AND(ISNUMBER(cur),ISNUMBER($Drow),$Drow<>0),ROUND(cur/$Drow*100,2),"")`，数字格式为 `0.00`（绝不套 `%` 百分号格式，否则会放大 100 倍）。
  - `percent_change` 模式：`=IF(AND(ISNUMBER(cur),ISNUMBER($Drow),$Drow<>0),ROUND((cur-$Drow)/$Drow*100,2),"")`，列标题相应写为 `delta_pct_D0`。
- **基线零值与真实零值**：有效绝对零值（`0.00`）原样保留；当基线为 0 时，相对基线百分比留空并在 QC 报告。
- **可读性与打印**：冻结标题行与左侧标识列；列宽与行高留足余量防止 `###` 或中文裁切；设置横向 1 页宽打印适配，便于转 PDF 逐表渲染检查。

## 5. 交付前验证

- 扫描公式主工作簿（及经 LibreOffice / Excel 重算后的缓存值），确保零 `#REF!`、`#DIV/0!`、`#VALUE!`、`#NAME?`、`#N/A`、`#NUM!`；
- 校验石墨纯值直贴版公式单元格数为 `0`，且全部数值与 `results_long.csv` 逐格一致；
- 手算核对至少一个普通比例、一个大于 100 的比例（若有），以及至少一个高倍稀释的 `raw × factor = corrected` 与对应基线百分比；
- 渲染关键页预览，确认无标题截断、数字溢出或分页错位。
