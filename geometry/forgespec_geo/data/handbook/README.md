# Handbook raw tables / 手册原始表

Every table of the Machinery Design Handbook (6th ed.) that `tools/handbook/inventory.csv` puts in a layer, saved as printed. One JSON file per table, named by its table number (`L1/6-1-180.json` is 表 6-1-180). No model is involved: `tools/handbook/raw.py` reads the PDF text layer and `tools/handbook/normalize.py` splits the rows.

《机械设计手册》第六版中每张归入某一层的表，按印刷原样保存，一表一个 JSON 文件，文件名就是表号。全程不经过模型：`raw.py` 读 PDF 文字层，`normalize.py` 拆行。

Tables the inventory did not place in L1–L5 are kept as well, so no candidate standard is dropped: `vendor/` holds manufacturer catalogue tables and `other/` holds explanatory or unclassified tables. Both still need a layer decision; `docs/handbook-review/unassigned.csv` marks the ones that cite a standard or look like standard data as `priority`.

未归入 L1–L5 的表同样保存，避免漏掉可能的标准：`vendor/` 为厂家样本表，`other/` 为说明性或未分类表，二者都待重新判定层级；`docs/handbook-review/unassigned.csv` 中引用标准或疑似标准数据的标为 `priority`。

These files are tier 1. The system does not read them; it reads only `../library/`, where a table gets named columns, units and checks (tier 2, `tools/handbook/specs.py`).

这里是第一级原始数据，系统不直接读取。系统只读 `../library/`（第二级：列名、单位、校验都确定后的表）。

## Fields / 字段

| Field | Meaning / 含义 |
|---|---|
| `description`, `source_note` | What the table is and where it comes from, zh and en / 内容和来源说明 |
| `table`, `title`, `standards` | Table number, title, standards the handbook cites / 表号、表题、手册注明的标准 |
| `source` | Volume, pages (continuations included), part, chapter, section / 卷、页（含续表）、篇章节 |
| `status` | `ruled`: read cell by cell; `text_only`: printed without rules, kept as text lines / 有表格线逐格读取，或无表格线只存文字 |
| `segments[].tables[].rows` | Cells as printed; values stacked in one cell are a list / 原样单元格，同格多值为列表 |
| `normalized.columns` | Header rows joined top to bottom / 多行表头自上而下拼成的列名 |
| `normalized.rows` | One value per column. Stacked cells are split into rows; a single value repeats; a deviation pair is written `upper/lower`; an empty cell is null (merged cells are not filled down) / 拆好的数据行；偏差写作“上/下”；空格为 null |
| `normalized.unaligned` | Rows whose stacks could not be split safely, kept whole / 无法可靠拆分的行，原样保留 |

Regenerate with `uv run --no-project --with pymupdf python tools/handbook/raw.py --pdf-dir <pdfs>` then `python tools/handbook/normalize.py`, both from `geometry/`.
