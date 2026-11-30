# Handbook coverage

Detected numbered tables in the Machinery Design Handbook (6th ed.), provisionally sorted into library layers. The per-table list with page, title, cited standards and layer is `geometry/tools/handbook/inventory.csv`, built by `inventory.py`; layers were proposed by `classify.py` from each table's title, section and first lines and are open for review.

Scope: automatically detected numbered tables and provisional layer assignments. Whole-book coverage is not verified. Vendor/other candidates still require review; figures and prose rules are not systematically captured. See [review inventory](handbook-review/tables.csv), [quality flags](handbook-review/issues.csv), and [unassigned candidates](handbook-review/unassigned.csv).

Two tiers. Raw (tier 1, `raw.py`, no model): the table as printed, cell by cell, under `geometry/forgespec_geo/data/handbook/<layer>/`. Library (tier 2, `specs.py`): named and checked columns under `geometry/forgespec_geo/data/library/`, the only tier the system reads.

Detected tables: 6046; model-labelled standard-based candidates: 2322 (unverified). L1 extraction statuses: 1825 with detected table grids, 267 text-only, 1 extraction errors. These statuses do not establish completeness or numerical correctness.

Cells read `raw files / candidate tables`. Historical page-based library counts were removed because they matched unrelated tables on the same page. Six curated library files exist; this is not an engineering approval count.

| Part | L1 | L2 | L3 | L4 | L5 | vendor | other |
|---|---|---|---|---|---|---|---|
| 第1篇   一般设计资料 | 116 / 116 | 7 / 7 | 162 / 162 | 13 / 13 | 28 / 28 |  | 197 / 197 |
| 第2篇  机械制图、极限与配合、形状和位置公差及表面结构 | 89 / 89 | 6 / 6 | 19 / 19 | 8 / 8 |  |  | 28 / 28 |
| 第3篇  常用机械工程材料 | 316 / 316 | 2 / 2 | 2 / 2 |  |  | 1 / 1 | 56 / 56 |
| 第4篇  机构 | 2 / 2 |  | 2 / 2 | 89 / 90 |  | 3 / 3 | 11 / 11 |
| 第5篇  机械产品结构设计 | 32 / 32 |  | 40 / 40 | 3 / 3 | 1 / 1 |  | 13 / 13 |
| 第6篇  连接与紧固 | 207 / 207 | 17 / 17 | 6 / 6 | 44 / 44 | 4 / 4 | 43 / 43 | 12 / 12 |
| 第7篇  轴及其连接 | 90 / 90 | 28 / 28 | 19 / 19 | 83 / 83 | 2 / 2 | 135 / 135 | 16 / 16 |
| 第8篇  轴承 | 127 / 127 | 17 / 17 | 9 / 9 | 87 / 87 | 11 / 11 | 26 / 27 | 21 / 22 |
| 第9篇  起重运输机械零部件 | 166 / 166 | 10 / 10 | 2 / 2 | 26 / 26 |  | 19 / 19 | 2 / 2 |
| 第10篇  操作件、小五金及管件 | 152 / 152 | 4 / 4 |  |  |  |  | 5 / 5 |
| 第11篇  润滑与密封 | 171 / 171 | 36 / 36 | 13 / 13 | 30 / 30 | 1 / 1 | 68 / 68 | 31 / 31 |
| 第12篇  弹簧 | 43 / 43 |  | 26 / 26 | 112 / 112 | 6 / 6 | 1 / 1 | 2 / 2 |
| 第13篇  螺旋传动、摩擦轮传动 | 11 / 11 | 3 / 3 |  | 21 / 22 |  | 13 / 13 | 6 / 6 |
| 第14篇  带、 链传动 | 54 / 54 | 2 / 2 | 5 / 5 | 40 / 40 | 13 / 13 | 2 / 2 | 2 / 2 |
| 第15篇  齿轮传动 | 155 / 155 | 3 / 3 | 35 / 35 | 253 / 253 | 3 / 3 | 7 / 7 | 44 / 44 |
| 第16篇  多点啮合柔性传动 |  |  |  | 12 / 12 |  | 12 / 12 | 2 / 2 |
| 第17篇  减速器、变速器 | 80 / 81 | 126 / 126 | 6 / 6 | 19 / 19 | 10 / 10 | 58 / 58 | 5 / 5 |
| 第18篇  常用电机 电器用电动（液）推杆与升降机 | 80 / 80 | 13 / 13 | 1 / 1 | 2 / 2 |  | 124 / 124 | 12 / 12 |
| 第19篇  机械振动的控制及利用 | 14 / 14 | 2 / 2 | 2 / 2 | 53 / 53 |  | 12 / 12 | 38 / 38 |
| 第20篇  机架设计 | 1 / 1 | 2 / 2 | 35 / 35 | 39 / 39 |  |  | 10 / 10 |
| 第21篇  液压传动 | 164 / 164 | 25 / 25 | 15 / 15 | 46 / 46 | 21 / 21 | 424 / 424 | 70 / 70 |
| 第22篇  液压控制 | 5 / 5 | 6 / 6 |  | 41 / 41 | 3 / 3 | 161 / 161 | 121 / 121 |
| 第23篇  气压传动 | 17 / 17 | 34 / 34 |  | 27 / 27 | 15 / 15 | 93 / 93 | 135 / 135 |
| **Total** | **2092 / 2093** | **343 / 343** | **399 / 399** | **1048 / 1050** | **118 / 118** | **1202 / 1203** | **839 / 840** |
