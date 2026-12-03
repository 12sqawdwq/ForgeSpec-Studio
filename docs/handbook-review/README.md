# Review Brief: Mechanical CAD Standards Preparation

## Tables on the 243 flagged PDF pages (#41)

[Garbled-page index](garbled-pages.csv) maps the [original scan](https://ampcode.com/threads/T-01a227a6-0acf-7329-a715-c4aebc532ba0#message-M-0356xs0g6qy5aCqX8S9PWj) to 154 printed table numbers. The four volumes contribute 81, 52, 83 and 27 distinct one-based PDF pages respectively. Volume 2 was not part of this scan. Ranges are inclusive and contain only flagged pages, not the whole extent of a table. A page can finish one table and start another (volume 1, p. 189, for example). Read landscape pages rotated clockwise; for an unnumbered continuation follow the table back to its caption in the [sixth-edition volumes](https://github.com/GEQfa/handbook-of-mechanical-design).

None of the suite's explicitly requested `db[].table` numbers occur in this index. Five curated library sources **do** cite flagged pages. The checks below compare the page images to the existing [page transcriptions](../../geometry/forgespec_geo/data/handbook/ocr/) and [runtime library](../../geometry/forgespec_geo/data/library/). They cover the named cells, not every cell on the page. No new numerical transcription was needed for these cases.

| Volume / PDF page | Printed table | Cells checked against the page image |
|---|---|---|
| 1 / 1269 | 3-1-79 | Channel 10: h 100, b 48, d 5.3, t 8.5, r 8.5, r₁ 4.2 mm; mass 10.007 kg/m. `steel-sections.csv` lists b before h. |
| 3 / 757 | 13-1-26 | 16 mm screw, DF fixed end: d 12, M12×1, d₁ 10, L₁ 44, L₂ 14, L 82 mm. L₁ is 54 for TFT and 64 for QFC; these are not interchangeable. |
| 3 / 808 | 14-1-9 | A groove, not SPA: b_d 11, h_a min 2.75, h_f min 8.7, e 15, d_d min 75 mm. The groove is 34° through 118 mm, then 38°. |
| 3 / 820–823 | 14-1-19 | At 1450 rpm and ratio 1: SPZ/63 = 0.93, SPA/90 = 2.02, SPB/140 = 5.19, SPC/224 = 13.22 kW. The speed columns differ between pages; match the speed heading rather than the column index. |
| 4 / 595 | 18-1-31 | Y2-132M-4 B3: A 216, B 178, C 89, D 38, E 80, F 10, G 33, H 132, K 12, AB 270, L 510 mm. Adjacent frame 132S has B 140 and L 470 mm. |

Other entries are a caption index, not validated runtime data. For instance, 13-2-5 on volume 3 p. 793 describes friction-wheel drives, not a belt rating. Do not fill missing values from the index or treat catalogue dimensions as interchangeable with a fixed-input design.

## Which tables should a calculation or assembly use?

[Table-use triage](l4-l5-triage.csv) indexes the sixth edition by printed table number and one-based PDF page. `cohort` preserves the original L4, L5 or unassigned priority selection; it is not a verdict on use. Join on `table` to [tables.csv](tables.csv) for the raw file or [unassigned.csv](unassigned.csv) for the priority decision.

| Primary use | L4 | L5 | Priority | Total |
|---|---:|---:|---:|---:|
| Calculation coefficient | 714 | 26 | 31 | 771 |
| Geometric rule | 171 | 17 | 43 | 231 |
| Assembly scheme source | 28 | 37 | 43 | 108 |
| Process / technical requirement | 33 | 21 | 43 | 97 |
| Out of scope | 104 | 17 | 369 | 490 |
| **Total** | **1,050** | **118** | **529** | **1,697** |

For M14, start with the named calculation: the coefficient class includes formulas, allowable values and worked checks. Use geometric rules for shape, fit and clearance. For M15, scheme sources describe arrangements; process rows describe how to install, adjust or inspect them. Out of scope means no calculation or assembly use in this index: vendor product dimensions belong in a catalogue, while chemical bath recipes and control circuits are not mechanical assembly rules. Check units, conditions and individual values against the cited page before using them. These classifications do not validate extracted data.

The L4 count includes 1,048 extracted tables and two failed extractions. In the [sixth-edition volumes](https://github.com/GEQfa/handbook-of-mechanical-design), volume 1 PDF p. 1832 (printed 4-180) discusses the mechanism; p. 1833 (4-181) has the landscape table **4-3-1**, with linkage diagrams and stroke, displacement and speed calculations. Volume 3 PDF p. 800 (13-74) references **13-2-5** inside a worked example. The table itself starts on p. 793 (13-67), comparing four friction-wheel drives; p. 794 (13-68) repeats the drive headings and continues with shaft loads and strength. Page 795 starts table 13-2-6. Both rows remain `failed`: locating a printed table does not create a usable extraction.

## Source repair update

The tables below preserve the first editorial snapshot. For current counts use [summary.json](summary.json) and [issues.csv](issues.csv). A subsequent deterministic repair scanned all five volumes for exact table-number captions for 43 files with empty segments. Forty files were re-extracted at unique caption candidates; three ambiguous matches were retained unchanged. Files with empty segments fell from 43 to 7. See [source-repairs.csv](source-repairs.csv) for original and candidate pages. Unique caption matching is not source approval: isolated cross-references can still look like captions, and titles and standard citations require independent review after relocation.

The normalizer now retains every row of an all-text block in `unaligned` when its header boundary is unknown, instead of treating the entire block as column names. This intentionally increases review flags. Candidate normalized rows now total 49,052; no new model call was made. The remaining 2043 vendor/other candidates and prose/figure coverage remain unfinished.

Second repair pass: caption detection now requires the 8.8 pt caption size (table numbers cited inside cells print at 7.8 pt) and rejects running-text references such as "表2-2-46给出了…". When the inventory page holds only a reference, the extractor searches the next six pages and then accepts a unique caption anywhere in the volume. All 6046 tables, including the vendor and other candidates under `vendor/` and `other/`, were re-extracted; 6041 succeeded and 5 are listed as `extraction_failed` in [issues.csv](issues.csv) because their caption is missing or ambiguous. Their previously saved files were removed because they came from wrong pages. [relocations.csv](relocations.csv) lists the 31 L1–L5 tables whose start page changed and the 30 whose row count changed. [unassigned.csv](unassigned.csv) marks 529 vendor/other candidates as `priority` (they cite a standard or look like standard data) for layer review.

## Scope

This brief reviews a mechanical CAD standards preparation project organised across five layers:

- **L1** — dimensions, tolerances, materials
- **L2** — standard-part selection
- **L3** — custom-part manufacturability
- **L4** — connections and transmissions
- **L5** — assembly schemes and checks

The subject of this review is *candidate data extracted from source tables*. It is not yet a verified standards base. Automated classification of each table into L1–L5 is provisional and may be wrong. All statistics below describe extraction output, not standards conformance. The dataset is documented in [summary.json](summary.json); row-level tables are in [tables.csv](tables.csv); data quality defects are tracked in [issues.csv](issues.csv); citation candidates are in [standard-references.csv](standard-references.csv).

Out of scope for this review: storage format choice and runtime integration design. These are explicitly deferred and no decision is made here. This call edits **summaries only**; it does not modify all source rows.

## Five-Layer Responsibility Table

| Layer | Subject | Responsibility in this project | Primary evidence |
|---|---|---|---|
| L1 | Dimensions, tolerances, materials | Cover size/limit tables, tolerance classes, material grades and conditions; drive the most volume and the most layout risk. | [tables.csv](tables.csv), [issues.csv](issues.csv) |
| L2 | Standard-part selection | Map selection criteria (size, load class, series) to catalogue entries; lower volume, high semantic precision. | [tables.csv](tables.csv) |
| L3 | Custom-part manufacturability | Capture process and feasibility rules specific to bespoke parts; thinnest row yield, needs rule extraction from prose. | [issues.csv](issues.csv) |
| L4 | Connections / transmissions | Threaded, welded, keyed, geared connections; largest number of tables after L1, highest count with no normalised rows. | [tables.csv](tables.csv) |
| L5 | Assembly schemes / checks | Assembly-level schemes and acceptance checks; smallest layer, so errors are proportionally cheapest to fix early. | [tables.csv](tables.csv) |

## Exact Statistics

### Detected tables and assigned layers

- **6046** numbered tables detected in total.
- **4003** tables assigned to L1–L5 (66.2% of detected); **2043** remain unassigned (33.8%).

### Per-layer tables and normalised rows

| Layer | Tables | Normalised rows |
|---|---:|---:|
| L1 | 2093 | 35,771 |
| L2 | 343 | 4,938 |
| L3 | 399 | 1,524 |
| L4 | 1050 | 6,059 |
| L5 | 118 | 351 |
| **Total** | **4003** | **48,643** |

### Per-layer issue counts (as extracted)

| Issue | L1 | L2 | L3 | L4 | L5 |
|---|---:|---:|---:|---:|---:|
| no_normalized_rows | 496 | 130 | 180 | 546 | 58 |
| unaligned_cells | 386 | 38 | 31 | 99 | 12 |
| text_only_requires_layout_review | 292 | 52 | 121 | 233 | 27 |
| unnamed_columns | 395 | 84 | 36 | 103 | 11 |
| empty_segment | 13 | 4 | 12 | 13 | 1 |
| extraction_note | 0 | 1 | 0 | 0 | 0 |

These are counts of affected tables, not counts of cells or segments. Categories overlap. `no_normalized_rows` means at least one detected table block has no normalized rows; other blocks in the same file may contain rows. `unaligned_cells` means at least one row could not be split; `unnamed_columns` means at least one inferred column label is empty. `empty_segment` means at least one segment contains neither detected tables nor text. `extraction_note` preserves an extractor warning. Text-only files require source layout review.

## Quality Issues

1. **Unassigned tables may hide standards.** 2043 detected tables are not in L1–L5. The "other" and "vendor" assignment buckets can conceal standards-relevant material. Whole-book coverage cannot be claimed until these are reviewed.

2. **Blocks without normalized rows.** 1410 files contain at least one detected table block without normalized rows. Another 725 files have no detected table blocks and retain text instead. Neither condition proves that the source lacks data. Header detection can incorrectly consume prose rules as headers.

3. **Charts, figures and prose rules were not systematically extracted.** Tolerances, selection guidance and manufacturability rules often live in prose and diagrams, not tables. Coverage based on table extraction alone understates the standard.

4. **Citation ≠ dependency.** A shared reference in [standard-references.csv](standard-references.csv) means two records cite the same source document; it does not mean the records are validated against it or that one depends on another. Citations must not be treated as a validated dependency graph.

5. **Historical page-based counting was wrong.** An earlier method counted eight tables by page position. That count is unreliable; it must not be reused or cited as coverage evidence. Use table-level counts only.

6. **No validity check exists.** Automated checks in the curated JSON datasets (six in total) confirm structure, not that a standard is current, superseded or withdrawn. Statutory or contractual status of any standard is unconfirmed.

7. **Cells and columns need layout review.** 566 files have unaligned rows and 629 have unnamed columns. These are affected-file counts, not individual cell counts. Downstream consumers must not assume header meaning. The 43 empty-segment flags likewise count affected files.

## Ordered Work Packages with Acceptance Criteria

Work packages are ordered so that triage and trust diagnostics precede any consolidation.

**WP1 — Triage unassigned tables.**
Acceptance: every unassigned table is either moved into L1–L5, explicitly classified as out-of-scope, or flagged for manual review; no table left in a generic "other" bucket without a recorded decision.

**WP2 — Define and apply issue-class definitions.**
Acceptance: each issue class in [issues.csv](issues.csv) has a written definition, an owner and an example; counts reconcile with the current extraction.

**WP3 — Review text-only and no-row tables.**
Acceptance: each table with `no_normalized_rows` or `text_only_requires_layout_review` is examined and marked as (a) genuinely tabular and extractable, (b) prose/diagram to handle separately, or (c) out of scope; totals recorded per layer.

**WP4 — Repair layout defects.**
Acceptance: `unnamed_columns`, `unaligned_cells` and `empty_segment` instances are resolved or annotated with a layout note; repaired rows re-checked against the source table image/page.

**WP5 — Extend capture to charts, figures and prose rules.**
Acceptance: a documented procedure exists for non-tabular content; a sample per layer has been captured and reviewed; the known gap is stated in [summary.json](summary.json).

**WP6 — Establish citation review.**
Acceptance: every entry in [standard-references.csv](standard-references.csv) carries source, version, and review status; shared citations are labelled as shared citations only, not as validated dependencies.

**WP7 — Define the record schema fields.**
Acceptance: for every record category, the required fields are enumerated: version/source, units, applicability, input, output, rule conditions, exceptions, severity, evidence and review status, each marked required or "as applicable." No field values are populated in this step.

**WP8 — Review records against source.**
Acceptance: a sampled set of rows per layer is verified field-by-field against the source; discrepancies logged in [issues.csv](issues.csv); no record marked verified without recorded evidence.

**WP9 — Produce coverage statement.**
Acceptance: [summary.json](summary.json) states detected vs assigned vs reviewed counts per layer, names the unassigned and prose gaps, and makes no whole-book coverage claim.

## Pre-Integration Checklist

Before any integration work is proposed:

- [ ] All 2043 unassigned tables triaged (WP1).
- [ ] Issue-class definitions agreed and counts reconciled (WP2).
- [ ] Text-only and no-row tables classified (WP3).
- [ ] Layout repairs applied and re-checked (WP4).
- [ ] Non-tabular content procedure agreed and gap stated (WP5).
- [ ] Every citation in [standard-references.csv](standard-references.csv) carries version, source and review status (WP6).
- [ ] Record schema fields defined per category (WP7).
- [ ] Sampled rows verified against source with evidence recorded (WP8).
- [ ] Coverage statement published, with the page-based historical count excluded and the eight-table error not repeated (WP9).
- [ ] Storage/format and runtime integration decisions explicitly recorded as deferred — not decided in this review.

## Limits of This Review

This brief edits summary text only. It does not alter source rows in [tables.csv](tables.csv) or [issues.csv](issues.csv), does not verify any standard clause, and does not choose between JSON and a database. No values or standard clauses have been invented. Automated classification remains provisional, current standard validity is unestablished, and this project is **not** ready for production or engineering review.
