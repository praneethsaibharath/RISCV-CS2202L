# Branch Target Buffer & Prediction Bypass (`branch/`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

`btb_branch_pred` ([btb_branch_pred.v](btb_branch_pred.v)) provides single-cycle speculative target prediction for taken branches and jumps in the Instruction Fetch (`IF`) stage, eliminating the 2-cycle control-hazard penalty on predictable loops and unconditional jumps, while supporting runtime prediction bypass (`SW[9]`) for cycle/IPC benchmarking.

## 2. Internal Flow (Step by Step)

1. **IF Query (Combinational):**
   - `fetch_index = fetch_pc[6:2]` (5 bits, 32 entries) and `fetch_tag = fetch_pc[31:7]` (25 bits).
   - `btb_hit = valid_array[fetch_index] && (tag_array[fetch_index] == fetch_tag)`.
   - Outputs `pred_hit = btb_hit`, `pred_taken = btb_hit`, and `pred_target = btb_hit ? target_array[fetch_index] : (fetch_pc + 32'd4)`.
2. **Prediction Bypass in `fetch_stage` (`bp_bypass_i` / `SW[9]`):**
   - When `bp_bypass_i == 1`, [fetch_stage.v](../stages/fetch_stage.v) suppresses `pred_hit_o` and `pred_taken_o` to `0`, forces `pred_target_o = pc_plus4_o`, and fetches sequentially (`pc + 4`) until `EX` resolves a branch/jump.
3. **EX Resolution & Synchronous Update (`posedge clk`):**
   - On reset (`!reset_n`), all 32 entries clear `valid_array`, `tag_array`, and `target_array` to `0`.
   - When `update_en` is asserted (from `execute_stage` for `branch_i || jal_i || jalr_i`, qualified in `pipeline_5stage` by `ex_valid && !stall_id_ex && !stall_ext`):
     - If `update_taken == 1`: allocates/updates `valid_array[update_index] <= 1`, `tag_array[update_index] <= update_tag`, and `target_array[update_index] <= update_target`.
     - If `update_taken == 0`: invalidates `valid_array[update_index] <= 0`.

## 3. Key Algorithms & Data Structures

- **32-Entry Direct-Mapped Table (`1,856` logical state bits):**
  - `valid_array [0:31]` (`32 x 1` bit)
  - `tag_array [0:31]` (`32 x 25` bits)
  - `target_array [0:31]` (`32 x 32` bits)
- **Implicit 1-bit Always-Taken Policy on Hit:** Presence of a valid matching tag implies `pred_taken = 1`; an untaken resolution immediately invalidates the slot so subsequent iterations fall through to `PC + 4`.
- **Misprediction Check (`execute_stage.v`):** `mispredict_o` triggers whenever `(branch_or_jump_taken_o != pred_taken_i)` OR `(branch_or_jump_taken_o && (target_pc_o != pred_target_i))` (detecting indirect `JALR` target changes as well as direction mismatches).

## 4. Key Files & Symbols

| File | Symbol | Role |
|---|---|---|
| [btb_branch_pred.v](btb_branch_pred.v) | `btb_branch_pred` | 32-entry direct-mapped BTB lookup and EX-stage update |
| [fetch_stage.v](../stages/fetch_stage.v) | `u_btb`, `bp_bypass_i` | Instantiates `btb_branch_pred`, applies `bp_bypass_i` and `stall_if` masking |

## 5. Inputs and Outputs

- **Parameters:** `ENTRIES = 32`, `TAG_WIDTH = 25`.
- **Query Inputs/Outputs:** `fetch_pc[31:0]` -> `pred_hit`, `pred_taken`, `pred_target[31:0]`.
- **Update Inputs:** `clk`, `reset_n`, `update_en`, `update_pc[31:0]`, `update_target[31:0]`, `update_taken`.

## 6. Dependencies & Interactions

- Instantiated inside `fetch_stage` (`u_btb`).
- `pipeline_5stage` connects `ex_valid && ex_btb_update_en && !stall_id_ex && !stall_ext` to `btb_update_en` and drives `ex_mispredict` (`btb_mispredict`) to `fetch_stage`, `icache_controller.flush_i`, `hazard_unit.mispredict`, and `csr_perf_counters.branch_mispredict`.

## 7. Build, Run, and Test Independently

```sh
iverilog -g2012 -Iintegration/modules/csr -s tb_bp_bypass -o reports/tb_bp_bypass.vvp integration/modules/stages/fetch_stage.v integration/modules/branch/btb_branch_pred.v tests/tb_bp_bypass.v
vvp reports/tb_bp_bypass.vvp
```
Full firmware prediction ON vs. BYPASS simulations:
```sh
python tools/run_requested_validation.py
```

## 8. Concrete Measurements & Examples

- **`tb_bp_bypass` (`tests/tb_bp_bypass.v`):** Verifies BTB training (`pc=0x0 -> target=0x40`), `bp_bypass_i=1` sequential `PC+4` behavior with zero leaked prediction metadata, stalled `ex_mispredict` recovery, and clean re-enable.
- **Measured Simulation Comparison ([VALIDATION.md](../../../reports/requested_changes/VALIDATION.md)):**
  - Flight (`0x2032` ON vs `0x2232` BYPASS): `287,423` cycles (IPC `0.847702`) vs `353,185` cycles (IPC `0.689862`).
  - Profiler board/UART (`0x6032` ON vs `0x6232` BYPASS): `288,068` cycles vs `353,830` cycles (`+65,762` extra cycles when bypassed).

## 9. Design Decisions & Trade-Offs

- **Direct-mapped 32 entries with combinational read:** Gives zero-bubble IF-stage target redirects without BRAM read latency, at the risk of index aliasing when two hot branches share `PC[6:2]` (which is deliberately stressed in Mode 2 `0xA032`).
- **Keep BTB training enabled during `bp_bypass_i`:** Simplifies fetch bypass (`fetch_stage` only gates query outputs) while ensuring BTB recovery and branch counters stay consistent; resetting the board gives cold baseline state for A/B runs.

## 10. Known Limitations & Edge Cases

- No 2-bit saturating hysteresis counter: a single not-taken outcome evicts the BTB entry, so alternating branches mispredict more often than with a bimodal predictor.
- `stall_if` in `fetch_stage.v` masks `pred_hit_o` and `pred_taken_o` during IF stalls to avoid false speculative metadata propagation on stalled cycles.
