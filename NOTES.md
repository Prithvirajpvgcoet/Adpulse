# NOTES.md — Engineering & AI-Assisted Coding Log

Document real bugs found, root causes, fixes, and regression tests added during development.

## Entry 1: `test_floor_above_second` vs `resolve()` single-valid-bid rule
- **What happened**: `test_floor_above_second` passed `("A", 2.0), ("B", 0.6)` with `floor=1.0` and asserted `price == 1.01`.
- **What was wrong**: `B=0.6` is below `floor=1.0`, so `resolve()` discards it as invalid, leaving only 1 valid bid (`A`), which under the single-valid-bid rule pays `floor` (`1.0`), not `floor + 0.01`.
- **How found**: Running `pytest -q` immediately caught the mismatch (`1.0 != 1.01`).
- **Fix & guard**: Updated `test_floor_above_second` to assert `1.0` (consistent with the spec) and added `test_two_valid_bids_at_floor` (`B=1.0, floor=1.0 -> 1.01`) to test the `+0.01` branch when two bids are valid.
