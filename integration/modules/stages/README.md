# Pipeline Stages (`stages/`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

`integration/modules/stages/` implements the five functional stages of the in-order processor (`fetch_stage`, `decode_stage`, `execute_stage`, `memory_stage`, `writeback_stage`), separating instruction fetch/prediction, instruction decode & banked register access, multi-unit execution, store byte-strobe formatting, and subword load extension.

## 2. Internal Flow

1. **`fetch_stage` (IF):** Queries `btb_branch_pred` with `pc_o` and sends `icache_fetch_addr = pc_o` to the I-cache. Selects `pc_next` with strict priority:
   1. `ex_mispredict` -> `ex_redirect_pc` (updates `pc_o` even if `stall_if` is asserted)
   2. `!bp_bypass_i && btb_pred_hit && btb_pred_taken` -> `btb_pred_target`
   3. Otherwise -> `pc_o + 4`
2. **`decode_stage` (ID):** Extracts `opcode`, `funct3`, `funct7`, `rs1`, `rs2`, `rd`, sign-extended immediates, and 6-bit register identifiers (`{fp_flag, reg[4:0]}`). Reads `regs[1:63]` combinationally with WB-to-ID bypass; writes synchronously on `posedge clk`.
3. **`execute_stage` (EX):** Applies `forward_a_i` / `forward_b_i` muxes (`FWD_MEM`, `FWD_WB`, or register read), computes branch comparisons and jump targets, evaluates `mispredict_o` and `btb_update_*`, and multiplexes results across CSR reads, RV32M multiplier/divider, RV32F FPU / single-cycle FP ops, `LUI`, `AUIPC`, `JAL/JALR` link (`pc+4`), memory effective address (`rs1+imm`), and `alu_zbb`.
4. **`memory_stage` (MEM):** Passes effective address `alu_result_i` as `dmem_addr_o`, and formats `SB`/`SH`/`SW` write data replication and 4-bit byte strobes `dmem_wstrb_o`.
5. **`writeback_stage` (WB):** Sign- or zero-extends `LB`, `LH`, `LW`, `LBU`, `LHU` using `byte_offset_i = alu_result[1:0]` and muxes `mem_to_reg_i ? formatted_load_data : alu_result_i`.

## 3. Key Algorithms & Data Structures

- **6-bit Banked Register Space (`decode_stage.v`):** Bit `5` distinguishes floating-point registers (`1` -> `f0..f31`, IDs `32..63`) from integer registers (`0` -> `x0..x31`, IDs `0..31`).
  - `fp_rs1` is true for `OP_FP` except `FCVT.S.W[U]` (`7'b1101000`) and `FMV.W.X` (`7'b1111000`).
  - `fp_rs2` is true for `STORE_FP` (`FSW`) and `OP_FP` except `FCVT.S.W[U]` and `FMV.W.X`.
  - `fp_rd` is true for `LOAD_FP` (`FLW`) and `OP_FP` except `FMV.X.W` (`7'b1110000`), `FCVT.W[U].S` (`7'b1100000`), and FP compares (`7'b1010000`).
  - Only `wb_dest_reg_i != 5'd0`? Note: in Verilog, comparing 6-bit `wb_dest_reg_i != 5'd0` zero-extends `5'd0` to `6'd0`, so **`x0` (`6'd0`) is hardwired to zero while `f0` (`6'd32`) is writable!**
- **Single-cycle integer-to-float conversion (`int_to_float` in `execute_stage.v`):** Handles `FCVT.S.W` (`imm_i[0]=0`) and `FCVT.S.WU` (`imm_i[0]=1`) combinationally using MSB scan, magnitude normalization, and RNE rounding.
- **Single-cycle FP move & sign injection (`execute_stage.v`):** `FMV.W.X` (`7'b1111000`) and `FMV.X.W` (`7'b1110000`) pass `alu_in1`; `FSGNJ.S` (`000`), `FSGNJN.S` (`001`), and `FSGNJX.S` (`010`) under `7'b0010000` combine `alu_in1[30:0]` with `forwarded_rdata2[31]`.

## 4. Key Files & Modules

| File | Module | Role |
|---|---|---|
| [fetch_stage.v](fetch_stage.v) | `fetch_stage` | PC register, prioritized next-PC mux, `btb_branch_pred` instantiation, `bp_bypass_i` masking |
| [decode_stage.v](decode_stage.v) | `decode_stage` | Instruction decoder, immediate generator, 63-word banked register file, `id_rs1/2_used_o` |
| [execute_stage.v](execute_stage.v) | `execute_stage` | Forwarding muxes, branch/jump comparator & target calc, ALU/M/FPU/CSR integration |
| [memory_stage.v](memory_stage.v) | `memory_stage` | `SB`/`SH`/`SW` alignment replication and `dmem_wstrb_o` generation |
| [writeback_stage.v](writeback_stage.v) | `writeback_stage` | `LB`/`LH`/`LW`/`LBU`/`LHU` byte/halfword extraction and final result mux |

## 5. Inputs and Outputs

- **Inputs/Outputs follow pipeline boundaries:** `fetch_stage` connects to `icache_controller` and `if_id_reg`; `decode_stage` receives `instruction_i`/`pc_i` and WB writeback ports (`wb_reg_write_i`, `wb_dest_reg_i[5:0]`, `wb_data_i`); `execute_stage` consumes `id_ex_reg` outputs, `forward_a/b_i[1:0]`, `ex_mem_data_i`, `mem_wb_data_i`, `csr_rdata_i`, and `frm_i[2:0]`; `memory_stage` outputs `dmem_addr_o`, `dmem_wdata_o`, `dmem_wstrb_o[3:0]`, `dmem_we_o`, `dmem_re_o`; `writeback_stage` outputs `wb_reg_write_o`, `wb_dest_reg_o[5:0]`, `wb_data_o`.

## 6. Dependencies & Interactions

- All stages except `fetch_stage` include `../csr/opcode.vh`.
- `fetch_stage` directly instantiates `btb_branch_pred` (`../branch/btb_branch_pred.v`).
- `execute_stage` directly instantiates `alu_zbb`, `multiplier_unit`, `divider_unit`, and `fpu_single_core` (`../arith/*.v`).

## 7. Build, Run, and Test Independently

- **Branch prediction & bypass unit test (`fetch_stage`):**
  ```sh
  iverilog -g2012 -Iintegration/modules/csr -s tb_bp_bypass -o reports/tb_bp_bypass.vvp integration/modules/stages/fetch_stage.v integration/modules/branch/btb_branch_pred.v tests/tb_bp_bypass.v
  vvp reports/tb_bp_bypass.vvp
  ```
- **All stages together:** Tested via `tb_integrated_core` and `tb_firmware` (`python tools/run_tests.py`).

## 8. Concrete Code Example (`bp_bypass_i` in `fetch_stage.v`)

In `fetch_stage.v` lines 67–87:
- When `bp_bypass_i` (`SW[9]`) is `1`, `pred_hit_o` and `pred_taken_o` are forced to `0` and `pred_target_o` becomes `pc_plus4_o`, while `pc_next` falls through to `pc_plus4_o` unless `ex_mispredict` redirects PC. Meanwhile `u_btb` continues receiving `btb_update_*` from `execute_stage`.

## 9. Design Decisions & Trade-Offs

- **Unified 6-bit register array (`regs[1:63]`) with single write port:** Simplifies forwarding/hazard comparison logic (one 6-bit equality test prevents `x10`/`f10` aliasing) because single-issue execution commits at most one destination per cycle.
- **Combinational `int_to_float` and `FMV`/`FSGNJ` in `execute_stage`:** Avoids multi-cycle FSM latency for simple compiler-emitted RV32F glue instructions.

## 10. Known Limitations & Edge Cases

- **Unimplemented `OP_FP` opcodes:** Only `FUNCT7_FADD`, `FUNCT7_FSUB`, `FUNCT7_FMUL`, `FUNCT7_FDIV`, `7'b1101000` (`FCVT.S.W[U]`), `7'b1111000` (`FMV.W.X`), `7'b1110000` (`FMV.X.W`), and `7'b0010000` (`FSGNJ*`) are decoded in `decode_stage.v`; other `OP_FP` encodings (`FSQRT.S`, `FMIN/FMAX.S`, `FCVT.W.S`, `FEQ/FLT/FLE.S`, `FCLASS.S`) assert `illegal_inst_o = 1`, which is not connected to a trap handler (`reg_write_o` stays `0`).
- **`OP_FP` `id_rs2_used_o` check:** Line 187 sets `id_rs2_used_o` false for `7'b1101000`, `7'b1111000`, and `7'b1110000`, avoiding spurious RS2 hazard stalls on unary FP/conversion/move instructions.
- **`SYSTEM` CSR write-register suppression:** `decode_stage` always sets `reg_write_o = 1` for `SYSTEM`; instructions targeting `rd = x0` (like `csrwi fflags, 0`) suppress register writes because `wb_dest_reg_i == 0` is ignored on writeback.
