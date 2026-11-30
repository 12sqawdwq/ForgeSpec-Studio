# Handbook coverage

Every numbered table in the Machinery Design Handbook (6th ed.), sorted into library layers. The per-table list with page, title, cited standards and layer is `geometry/tools/handbook/inventory.csv`, built by `inventory.py`; layers were proposed by `classify.py` from each table's title, section and first lines and are open for review.

Scope (2026-11-30): every standard-based table is collected; vendor catalogues are listed but not extracted. Layers are done in order, L1 first.

Two tiers. Raw (tier 1, `raw.py`, no model): the table as printed, cell by cell, under `geometry/forgespec_geo/data/handbook/<layer>/`. Library (tier 2, `specs.py`): named and checked columns under `geometry/forgespec_geo/data/library/`, the only tier the system reads.

Tables: 6046; standard-based: 2322. L1 raw: 1801 ruled tables, 292 saved as text (printed without rules), 0 failed.

L1 normalized (`normalize.py`, no model): 2539 ruled table blocks split into 35771 data rows with column labels; 997 stacked rows could not be split safely and are kept whole; 1415 of the 1801 ruled tables split with nothing left over.

Cells read `library / raw / tables`.

| Part | L1 | L2 | L3 | L4 | L5 | vendor | other |
|---|---|---|---|---|---|---|---|
| 第1篇   一般设计资料 | 0 / 116 / 116 | 0 / 0 / 7 | 0 / 0 / 162 | 0 / 0 / 13 | 0 / 0 / 28 |  | 0 / 0 / 197 |
| 第2篇  机械制图、极限与配合、形状和位置公差及表面结构 | 2 / 89 / 89 | 0 / 0 / 6 | 0 / 0 / 19 | 0 / 0 / 8 |  |  | 0 / 0 / 28 |
| 第3篇  常用机械工程材料 | 0 / 316 / 316 | 0 / 0 / 2 | 0 / 0 / 2 |  |  | 0 / 0 / 1 | 0 / 0 / 56 |
| 第4篇  机构 | 0 / 2 / 2 |  | 0 / 0 / 2 | 0 / 0 / 90 |  | 0 / 0 / 3 | 0 / 0 / 11 |
| 第5篇  机械产品结构设计 | 0 / 32 / 32 |  | 0 / 0 / 40 | 0 / 0 / 3 | 0 / 0 / 1 |  | 0 / 0 / 13 |
| 第6篇  连接与紧固 | 4 / 207 / 207 | 0 / 0 / 17 | 0 / 0 / 6 | 0 / 0 / 44 | 0 / 0 / 4 | 0 / 0 / 43 | 0 / 0 / 12 |
| 第7篇  轴及其连接 | 0 / 90 / 90 | 0 / 0 / 28 | 0 / 0 / 19 | 0 / 0 / 83 | 0 / 0 / 2 | 0 / 0 / 135 | 0 / 0 / 16 |
| 第8篇  轴承 | 1 / 127 / 127 | 0 / 0 / 17 | 0 / 0 / 9 | 0 / 0 / 87 | 0 / 0 / 11 | 0 / 0 / 27 | 0 / 0 / 22 |
| 第9篇  起重运输机械零部件 | 0 / 166 / 166 | 0 / 0 / 10 | 0 / 0 / 2 | 0 / 0 / 26 |  | 0 / 0 / 19 | 0 / 0 / 2 |
| 第10篇  操作件、小五金及管件 | 0 / 152 / 152 | 0 / 0 / 4 |  |  |  |  | 0 / 0 / 5 |
| 第11篇  润滑与密封 | 0 / 171 / 171 | 0 / 0 / 36 | 0 / 0 / 13 | 0 / 0 / 30 | 0 / 0 / 1 | 0 / 0 / 68 | 0 / 0 / 31 |
| 第12篇  弹簧 | 0 / 43 / 43 |  | 0 / 0 / 26 | 0 / 0 / 112 | 0 / 0 / 6 | 0 / 0 / 1 | 0 / 0 / 2 |
| 第13篇  螺旋传动、摩擦轮传动 | 0 / 11 / 11 | 0 / 0 / 3 |  | 0 / 0 / 22 |  | 0 / 0 / 13 | 0 / 0 / 6 |
| 第14篇  带、 链传动 | 0 / 54 / 54 | 0 / 0 / 2 | 0 / 0 / 5 | 0 / 0 / 40 | 0 / 0 / 13 | 0 / 0 / 2 | 0 / 0 / 2 |
| 第15篇  齿轮传动 | 1 / 155 / 155 | 0 / 0 / 3 | 0 / 0 / 35 | 0 / 0 / 253 | 0 / 0 / 3 | 0 / 0 / 7 | 0 / 0 / 44 |
| 第16篇  多点啮合柔性传动 |  |  |  | 0 / 0 / 12 |  | 0 / 0 / 12 | 0 / 0 / 2 |
| 第17篇  减速器、变速器 | 0 / 81 / 81 | 0 / 0 / 126 | 0 / 0 / 6 | 0 / 0 / 19 | 0 / 0 / 10 | 0 / 0 / 58 | 0 / 0 / 5 |
| 第18篇  常用电机 电器用电动（液）推杆与升降机 | 0 / 80 / 80 | 0 / 0 / 13 | 0 / 0 / 1 | 0 / 0 / 2 |  | 0 / 0 / 124 | 0 / 0 / 12 |
| 第19篇  机械振动的控制及利用 | 0 / 14 / 14 | 0 / 0 / 2 | 0 / 0 / 2 | 0 / 0 / 53 |  | 0 / 0 / 12 | 0 / 0 / 38 |
| 第20篇  机架设计 | 0 / 1 / 1 | 0 / 0 / 2 | 0 / 0 / 35 | 0 / 0 / 39 |  |  | 0 / 0 / 10 |
| 第21篇  液压传动 | 0 / 164 / 164 | 0 / 0 / 25 | 0 / 0 / 15 | 0 / 0 / 46 | 0 / 0 / 21 | 0 / 0 / 424 | 0 / 0 / 70 |
| 第22篇  液压控制 | 0 / 5 / 5 | 0 / 0 / 6 |  | 0 / 0 / 41 | 0 / 0 / 3 | 0 / 0 / 161 | 0 / 0 / 121 |
| 第23篇  气压传动 | 0 / 17 / 17 | 0 / 0 / 34 |  | 0 / 0 / 27 | 0 / 0 / 15 | 0 / 0 / 93 | 0 / 0 / 135 |
| **Total** | **8 / 2093 / 2093** | **0 / 0 / 343** | **0 / 0 / 399** | **0 / 0 / 1050** | **0 / 0 / 118** | **0 / 0 / 1203** | **0 / 0 / 840** |
