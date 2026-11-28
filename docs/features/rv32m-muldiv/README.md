# RV32M Hardware Multiplier & Restoring Divider (`rv32m-muldiv`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

This subsystem implements the complete **RV32M** integer multiplication and division instruction set (`mul`, `mulh`, `mulhsu`, `mulhu`, `div`, `divu`, `rem`, `remu`), providing a selectable 1-cycle multiplier architecture (Artix-7 DSP48E1 vs. Radix-4 Booth) and a deterministic 32-cycle restoring divider with RISC-V specification corner-case handling.

## 2. Internal Flow (Step by Step)

### Multiplier (`multiplier_unit`)
1. Decodes operand signedness from `funct3`:
   - `signed_a = (funct3 != 3'b011)` (`0` only for `MULHU`)
   - `signed_b = (funct3 != 3'b010 && funct3 != 3'b011)` (`0` for `MULHSU` and `MULHU`)
2. Feeds both `multiplier_dsp` and `booth_radix4_multiplier` combinationally (`mul_busy = 0`, 1-cycle EX latency).
3. `use_dsp_sel` (`1` in `nexys_a7_top`) selects `product_dsp` vs `product_booth`; `funct3` selects `product[31:0]` (`MUL`) or `product[63:32]` (`MULH*`).

### Divider (`divider_unit`)
1. **Corner-Case Bypass (`S_IDLE`, 1 cycle):** Detects `is_div_by_zero = (op_b == 0)` and signed overflow `is_overflow = is_signed_op && (op_a == 32'h8000_0000) && (op_b == 32'hFFFF_FFFF)`. Asserts `div_done = 1`, `div_busy = 0`, returning `-1`/`op_a` (div-by-zero) or `0x8000_0000`/`0` (overflow) without entering `S_CALC`.
2. **Standard Division (`S_IDLE -> S_CALC`, 32 cycles):**
   - Evaluates iteration 1 combinationally on `{abs_a, abs_b}` in `S_IDLE`, latches `rem_quot`, `divisor = abs_b`, `neg_quot`, `neg_rem`, `count <= 5'd30`, and enters `S_CALC`.
   - Each `S_CALC` clock performs 1 restoring shift-subtract step over `count = 30..1` and finishes on iteration 32 when `count == 0`, restoring two's-complement signs on `adj_quot`/`adj_rem` and dropping `div_busy` (`div_done = 1`).

## 3. Key Algorithms & Data Structures

- **Unified 33x33 Signed Extension (`multiplier_dsp`):** Extends each 32-bit input to 33 bits (`{op[31], op}` when signed, `{1'b0, op}` when unsigned) and multiplies with `(* use_dsp = "yes" *)`, mapping cleanly onto Artix-7 `25x18` DSP48E1 slices (`<= 4` DSPs).
- **Modified Radix-4 Booth (`booth_radix4_multiplier`):** Sign/zero-extends operands to 34 bits, augments `y` with `y[-1] = 0` (`y_aug[34:0]`), recodes 17 overlapping 3-bit windows (`{-2, -1, 0, +1, +2}`), and sums the 17 shifted 68-bit partial products `pp[0:16]`.
- **Restoring Radix-2 Division (`divider_unit`):** Uses a single 64-bit shift-remainder register `rem_quot` (`[63:32]` remainder, `[31:0]` quotient) rather than separate registers.

## 4. Key Files & Modules

| File | Module | Role |
|---|---|---|
| [multiplier_unit.v](../../../integration/modules/arith/multiplier_unit.v) | `multiplier_unit` | Signedness decode, `use_dsp_sel` mux, upper/lower 32-bit select |
| [multiplier_dsp.v](../../../integration/modules/arith/multiplier_dsp.v) | `multiplier_dsp` | 33x33 signed multiplier with `(* use_dsp = "yes" *)` |
| [booth_radix4_multiplier.v](../../../integration/modules/arith/booth_radix4_multiplier.v) | `booth_radix4_multiplier` | Pure-RTL 17-slice Radix-4 Booth multiplier |
| [divider_unit.v](../../../integration/modules/arith/divider_unit.v) | `divider_unit` | 32-cycle restoring divider + 1-cycle RISC-V corner-case bypass |

## 5. Inputs and Outputs

- **`multiplier_unit`:** `clk`, `reset_n`, `is_mul`, `use_dsp_sel`, `funct3[2:0]`, `op_a[31:0]`, `op_b[31:0]` -> `mul_result[31:0]`, `mul_busy` (`0`).
- **`divider_unit`:** `clk`, `reset_n`, `is_div`, `funct3[2:0]`, `op_a[31:0]`, `op_b[31:0]` -> `div_result[31:0]`, `div_busy`, `div_done`.

## 6. Dependencies & Interactions

- `divider_unit.v` includes `opcode.vh` (`F3_DIV`, `F3_REM`).
- Both are instantiated in `execute_stage`. `div_busy` feeds `hazard_unit` to stall `IF`, `IF/ID`, and `ID/EX` and flush `EX/MEM` during multi-cycle division; `pipeline_5stage` exports `int_divzero_o` and `mul_active_o` to the board LEDs/trace event mask.

## 7. Build, Run, and Test Independently

```sh
iverilog -g2012 -Iintegration/modules/csr -s tb_integer_edges -o reports/tb_integer_edges.vvp integration/modules/arith/*.v tests/tb_integer_edges.v
vvp reports/tb_integer_edges.vvp
```

## 8. Test Coverage & Profiler Window

- **`tb_integer_edges` (`tests/tb_integer_edges.v`):** Exercises 9 multiplier/divider corner checks (`DIV_ZERO`, `DIVU_ZERO`, `REM_ZERO`, `REMU_ZERO`, `DIV_OVERFLOW`, `REM_OVERFLOW`, `MULHU`, `MULH`, `MULHSU`) alongside ALU/Zbb edge cases.
- **Firmware Profiler Window:** Mode `0x6032` measures `DIV_WINDOW` (`32` cycles for standard division `12345678 / 13`).

## 9. Design Decisions & Trade-Offs

- **Runtime `use_dsp_sel` instantiating both multipliers in parallel:** Allows evaluating DSP vs. Booth RTL inside one synthesis image, at the area/timing cost of keeping both `multiplier_dsp` and `booth_radix4_multiplier` synthesized whenever `use_dsp_i` is dynamic (though constant `1'b1` in `nexys_a7_top` lets Vivado prune `booth_radix4_multiplier`).
- **Combinational 1st iteration in `divider_unit` `S_IDLE`:** Fits the full 32-bit restoring division into `32` clock cycles (`1` `S_IDLE` edge + `31` `S_CALC` edges) instead of `33`.

## 10. Known Limitations & Edge Cases

- When `is_corner_case` (`op_b == 0` or `INT_MIN / -1`) is true, `div_busy` stays `0` (`div_done = 1`), retiring in `1` cycle while `int_divzero_o` pulses if `forwarded_rdata2 == 0`.
- `divider_unit` does not support early termination on small dividends: all non-corner divisions execute for exactly `32` cycles.
