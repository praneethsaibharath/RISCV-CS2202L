# Pipeline Boundary Registers (`registers/`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

`integration/modules/registers/` implements the four synchronous inter-stage pipeline registers (`if_id_reg`, `id_ex_reg`, `ex_mem_reg`, `mem_wb_reg`), providing clean reset, wrong-path/bubble flush, stall-hold semantics, and writeback operand snooping across multi-cycle stalls.

## 2. Internal Flow

Every pipeline register obeys the same synchronous priority hierarchy on `posedge clk` (with asynchronous active-low `negedge reset_n`):
1. **`!reset_n`**: Clears `valid_o <= 0`, clears control enables (`reg_write_o`, `mem_read_o`, `mem_write_o`, etc.), and injects `NOP` (`32'h0000_0013`) in `if_id_reg`.
2. **`flush`**: Injects a pipeline bubble (`valid_o <= 0`, inactive controls, zeroed `rd_o`/`rs*_o`).
3. **`!stall`**: Latches inputs from the upstream stage into the downstream outputs.
4. **`stall`**: Holds current state—and in `id_ex_reg`, updates `rdata1_o`/`rdata2_o` if WB commits a matching register!

## 3. Key Mechanism: Held-EX Writeback Snooping (`id_ex_reg`)

When an instruction in `EX` stalls (e.g., due to `dcache_stall` or multi-cycle `fpu_busy`/`div_busy`), an older producer in `WB` may finish and retire before `EX` releases. Because `MEM/WB` forwarding from `hazard_unit` is only valid for the single cycle that the producer sits in `WB`, `id_ex_reg` includes:
```verilog
end else begin
    // Preserve a WB bypass when EX is held beyond the WB lifetime.
    if(snoop_we && snoop_rd!=0 && snoop_rd==rs1_o) rdata1_o<=snoop_data;
    if(snoop_we && snoop_rd!=0 && snoop_rd==rs2_o) rdata2_o<=snoop_data;
end
```
Driven by `.snoop_we(wb_valid && wb_reg_write)`, `.snoop_rd(wb_dest_reg)`, `.snoop_data(wb_data)` in `pipeline_5stage.v`, this prevents a stalled `EX` instruction from losing a bypassed `MEM/WB` operand.

## 4. Key Files & Modules

| File | Module | Widths / Special Behavior |
|---|---|---|
| [if_id_reg.v](if_id_reg.v) | `if_id_reg` | Latches `valid`, `pc`, `pc_plus4`, `instruction` (resets/flushes to `NOP`), and `pred_hit/taken/target` |
| [id_ex_reg.v](id_ex_reg.v) | `id_ex_reg` | Latches decoded control signals, 6-bit `rs1/rs2/rd`, `rdata1/2`, `imm`, `csr_addr`, `use_dsp`, `funct7`, BTB metadata, plus `snoop_*` WB capture during stall |
| [ex_mem_reg.v](ex_mem_reg.v) | `ex_mem_reg` | Latches `valid`, `pc`, `pc_plus4`, `alu_result`, `mem_wdata`, 6-bit `rd`, `funct3`, `mem_read/write/to_reg`, `reg_write` |
| [mem_wb_reg.v](mem_wb_reg.v) | `mem_wb_reg` | Latches `valid`, `pc`, `alu_result`, `mem_rdata`, 6-bit `rd`, `funct3`, `mem_to_reg`, `reg_write` |

## 5. Inputs and Outputs

All four modules share:
- Control: `clk`, `reset_n`, `stall`, `flush`, `valid_i`, `valid_o`.
- 6-bit Register IDs (`[5:0]`): `rs1_i/o`, `rs2_i/o`, `rd_i/o` (carrying `{fp_bank, reg_num}`).
- `id_ex_reg` adds `snoop_we`, `snoop_rd[5:0]`, `snoop_data[31:0]`.

## 6. Dependencies & Interactions

- `if_id_reg.v` includes `../csr/opcode.vh` for `NOP` (`32'h0000_0013`).
- `hazard_unit` controls `stall_*` and `flush_*` (gated by `stall_ext` in `pipeline_5stage.v`, where `mem_wb_reg.stall` is driven directly by `stall_ext` and `mem_wb_reg.flush` by `flush_mem_wb`).

## 7. Build, Run, and Test Independently

Verified as part of `pipeline_5stage` in `tb_integrated_core` and `tb_firmware` (`python tools/run_tests.py`). Notice `tb_integrated_core` specifically exercises `LW`/`FLW` followed by dependent consumers and multi-cycle math stalls.

## 8. Concrete Code Detail (`flush` vs `stall` Precedence)

In `id_ex_reg.v` lines 118–186, `else if (flush)` is evaluated **before** `else if (!stall)` and `else`. Therefore, whenever `hazard_unit` asserts `flush_id_ex` (such as on a load-use interlock while `stall_id_ex == 0`), the bubble injection wins cleanly without latching stale ID outputs.

## 9. Design Decisions & Trade-Offs

- **Bubble zeroing (`reg_write_o <= 0`, `mem_write_o <= 0`, `mem_read_o <= 0`) on flush:** Prevents squashed instructions from generating spurious cache misses, MMIO writes, or hazard-forwarding matches.
- **Snoop-on-stall in `id_ex_reg` instead of stalling WB:** Allows older memory/ALU instructions in `MEM`/`WB` to drain smoothly while `EX` holds on a multi-cycle FPU/divider wait.

## 10. Known Limitations & Edge Cases

- In `id_ex_reg.v`, `ex_mem_reg.v`, and `mem_wb_reg.v`, reset/flush assignments write `rs1_o <= 5'h0`, `rs2_o <= 5'h0`, `rd_o <= 5'h0` (5-bit literal zero-extended to 6 bits `6'h00`, i.e., `x0`), which behaves correctly across Verilog compilers.
- Because `id_ex_reg` snoops `wb_data` directly into `rdata1_o`/`rdata2_o` on stall, `forward_a/b` must not simultaneously apply a stale `FWD_WB` once the producer leaves `WB` (which holds automatically because `mem_wb_reg` advances or clears on `flush_mem_wb`).
