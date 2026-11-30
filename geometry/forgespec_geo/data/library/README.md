# Standards library / 标准库

One JSON file per standard, grouped by layer. The files are the reviewed source of truth; `library.sqlite` next to them is compiled from them on first use and is not in git.

每个标准一个 JSON 文件，按层分目录。JSON 是经过审核的数据源；同目录下的 `library.sqlite` 由它们自动编译生成，不进 git。

| Folder | Layer / 层 | Holds / 内容 |
|---|---|---|
| `L1/` | Standard data / 标准数据 | Dimensions, tolerances, materials / 尺寸、公差、材料 |
| `L2/` | Standard-part rules / 标准件规则 | Selection and pairing / 选型与配套 |
| `L3/` | Custom-part rules / 非标件规则 | Manufacturability / 工艺可行性 |
| `L4/` | Connection patterns / 连接模式 | Bolted, keyed, gear mesh... / 螺栓、键、啮合等 |
| `L5/` | Assembly schemes and checks / 装配方案与判定 | Templates and conflict checks / 方案模板与冲突判定 |

## Reading a file / 怎么读一个文件

Example: `L1/gb-t-276.json` (deep groove ball bearings / 深沟球轴承).

| Field / 字段 | Meaning / 含义 |
|---|---|
| `description` | What the file holds and what the system uses it for, in zh and en / 本文件内容和用途 |
| `source_note` | Where the values come from, in zh and en / 数据来源说明 |
| `id`, `year`, `iso` | Standard number, edition year as cited by the source (null when the source gives none), ISO counterpart / 标准号、年份（来源未注明则为空）、对应 ISO |
| `title`, `title_zh` | Standard title / 标准名称 |
| `key` | The column rows are looked up by, such as `designation` = bearing code `6206` / 查表主键 |
| `columns` | Every column name with its meaning and unit / 每列的含义和单位 |
| `source` | Handbook volume, pages and table / 手册卷、页、表 |
| `status`, `issues` | `checked` when every row passed the extraction checks; otherwise `unverified` with the reasons / 校验状态和未通过原因 |
| `rows` | The data. A row with `"status": "unverified"` failed a check and is never used / 数据行；标了 unverified 的行系统不使用 |

So the row `{"designation": "6206", "d": 30.0, "D": 62.0, "B": 16.0, ...}` reads: bearing 6206 has bore 30 mm, outside diameter 62 mm, width 16 mm.

例如 `{"designation": "6206", "d": 30.0, "D": 62.0, "B": 16.0, ...}` 表示：6206 轴承内径 30 mm、外径 62 mm、宽 16 mm。

## Updating / 更新

L1 files are generated from the Machinery Design Handbook, 6th ed., which is not in the repository: `uv run --no-project --with pymupdf python tools/handbook/extract.py --pdf-dir <pdfs>` from `geometry/`. Each table's pages, columns and checks are in `tools/handbook/specs.py`; edit the spec and regenerate rather than editing the JSON by hand. `python -m forgespec_geo.library stats` lists every standard with its row counts.

L1 文件由《机械设计手册》第六版自动提取生成（手册 PDF 不在仓库里）。每张表的页码、列和校验规则在 `tools/handbook/specs.py`；要改数据请改 spec 后重新生成，不要手改 JSON。
