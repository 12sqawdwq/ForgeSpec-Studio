# Evaluation sets

- `catalog.jsonl`: single-part acceptance catalog (standard and custom parts).
- `handbook-suite.jsonl`: 82 3D modelling cases covering all 23 parts of the Machinery Design Handbook (6th ed.), at three levels: part, subassembly and assembly. Each case has:
  - `prompt` and `style`: the brief sent to the harness (same fields as `harness/eval/*.json`);
  - `part`: handbook part number (篇);
  - `db`: search terms that must find the handbook tables the case takes its values from; `table` pins one expected table number;
  - `expect`: values and checks the built model must satisfy;
  - `support`: whether today's part families can build it (`supported`, `partial`, `missing`).

Database tier, no model and no API key: `cd geometry && uv run pytest tests/test_handbook_suite.py`.

End to end through the harness: `cd harness && node eval/run.mjs ../eval/handbook-suite.jsonl out.json` (`ONLY=id1,id2` selects cases). The run uses the configured model API.

Standard values in `expect` were written from the published standards, independently of the extraction, so a wrong lookup fails the case.
