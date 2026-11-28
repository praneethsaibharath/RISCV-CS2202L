# RV32F Single-Precision IEEE-754 FPU (`rv32f-fpu`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

`fpu_single_core` ([integration/modules/arith/fpu_single_core.v](../../../integration/modules/arith/fpu_single_core.v)) executes multi-cycle IEEE-754 single-precision floating-point arithmetic (`FADD.S`, `FSUB.S`, `FMUL.S`, `FDIV.S`) with subnormal handling, special-value generation (`±0`, `±Inf`, canonical `0x7FC00000` QNaN), exception flag reporting (`NV`, `DZ`, `OF`, `UF`, `NX`), and deterministic cycle latencies required by the avionics EMA filter and diagnostic checks.

## 2. Internal Flow & Exact Cycle Latencies

Three-state FSM (`S_IDLE`, `S_CALC`, `S_DONE`):
- **`FMUL.S` — 4 cycles (`1` `S_IDLE` + `2` `S_CALC` + `1` `S_DONE`):**
  - `S_IDLE`: extracts signs/exponents/mantissas (including subnormal normalization offset `effective_a/b`), computes `fmul_raw_exp = effective_a + effective_b - 127`.
  - `S_CALC` (`count = 1 -> 0`): `24 x 24` mantissa multiply (`fmul_prod`), then packs and rounds via `pack_rne`.
- **`FADD.S` / `FSUB.S` — 5 cycles (`1` `S_IDLE` + `3` `S_CALC` + `1` `S_DONE`):**
  - `S_IDLE`: compares operand magnitudes, aligns smaller significand into 28 bits (`m_small_aligned` with sticky bit), latches `fadd_eff_sub`.
  - `S_CALC` (`count = 2 -> 1 -> 0`): (1) 29-bit add/subtract; (2) carry-out or `clz27` normalization (including subnormal clamping); (3) `round_inc` RNE/rounding & pack into `fadd_final_res`.
- **`FDIV.S` — 15 cycles (`1` `S_IDLE` + `13` `S_CALC` + `1` `S_DONE`):**
  - `S_IDLE`: pre-normalizes subnormal operands via `clz24`, aligns `fdiv_rem`, latches `fdiv_div0`/`fdiv_nan`/`fdiv_zero_res`.
  - `S_CALC` (`count = 12 -> 0`, 13 cycles): executes **2 bits of restoring division per cycle** (`26` quotient bits total: hidden `1`, `23` fraction bits, `G`, `R`), then packs via `pack_rne`.
- **`S_DONE`:** Asserts `fpu_done = 1`, drops `fpu_busy = 0`, drives `fpu_result` and 5-bit `flags_o`, and returns to `S_IDLE`.

## 3. Key Algorithms & Data Structures

- **Timing-Optimized `pack_rne` (Logarithmic MSB Search):**
  - Replaced a 64-step serial priority loop (`for k=63..0`) that previously caused setup timing failures (`WNS -3.722 ns` at 50 MHz on `fmul_final_res`) with a **6-level binary search** (`32, 16, 8, 4, 2, 1` bit probes) to find `top`, bounded 13-bit signed exponent arithmetic, a shift/mask reduction for sticky bits, and a 25-bit RNE rounding incrementer (`g && (sticky || rounded[0])`).
  - Proven bit-identical to the original 64-bit reference packer over 20,000 randomized inputs by `tb_pack_equivalence`.
- **Exception Flag Generation (`flags_o[4:0]` = `{NV, DZ, OF, UF, NX}`):**
  - `saved_nv`: signaling NaNs (`!op[22]`), `0/0`, `Inf/Inf`, `0*Inf`, `Inf - Inf`.
  - `saved_dz`: `FDIV` by zero with finite nonzero dividend.
  - `{OF, UF, NX}` (`arithmetic_flags`): gated by `saved_finite_nonzero` so special values (`0`, `Inf`, `NaN`) never emit spurious overflow/underflow/inexact flags.

## 4. Key Files & Symbols

- [integration/modules/arith/fpu_single_core.v](../../../integration/modules/arith/fpu_single_core.v): Module `fpu_single_core`, functions `round_inc`, `pack_rne`, `clz24`, `clz27`.
- [integration/modules/stages/execute_stage.v](../../../integration/modules/stages/execute_stage.v): Combinational `int_to_float` (`FCVT.S.W[U]`), `FMV.W.X`, `FMV.X.W`, `FSGNJ*`, and `frm_i` selection (`alu_op_i == 7 ? frm_i : alu_op_i`).

## 5. Inputs and Outputs

- **Inputs:** `clk`, `reset_n`, `is_fpu`, `funct7[6:0]`, `funct3[2:0]`, `op_a[31:0]`, `op_b[31:0]`.
- **Outputs:** `fpu_result[31:0]`, `fpu_busy`, `fpu_done`, `flags_o[4:0]`.

## 6. Dependencies & Interactions

- Includes `opcode.vh`.
- Instantiated in `execute_stage` (`u_fpu`); `fpu_busy` interlocks `hazard_unit`; `flags_o` flows to `csr_perf_counters` (`fflags`/`fcsr`) and board LEDs `[7:3]` / trace `EVENT[7:3]`.

## 7. Build, Run, and Test Independently

```sh
iverilog -g2012 -Iintegration/modules/csr -s tb_fpu_edges -o reports/tb_fpu_edges.vvp integration/modules/arith/fpu_single_core.v tests/tb_fpu_edges.v && vvp reports/tb_fpu_edges.vvp
iverilog -g2012 -Iintegration/modules/csr -s tb_fpu_vectors -o reports/tb_fpu_vectors.vvp integration/modules/arith/fpu_single_core.v tests/tb_fpu_vectors.v && vvp reports/tb_fpu_vectors.vvp
iverilog -g2012 -Iintegration/modules/csr -s tb_pack_equivalence -o reports/tb_pack_equivalence.vvp integration/modules/arith/fpu_single_core.v tests/tb_pack_equivalence.v && vvp reports/tb_pack_equivalence.vvp
```

## 8. Test Coverage & Profiler Windows

- **`tb_fpu_edges`:** Exercises 12 directed IEEE-754 result and exception flag checks (`POS_INF` flags `0x08`, `NAN_DIV/SUB/MUL` flags `0x10`, `TIE_EVEN`/`TIE_ODD` flags `0x01`, `SUBNORMAL_EXACT` flags `0x00`, `SUBNORMAL_INEXACT` flags `0x03`, `OVERFLOW` flags `0x05`).
- **`tb_fpu_vectors`:** Compares all 4 multi-cycle ops against 2,784 NumPy `float32` differential vectors (14 edge combinations + 500 random pairs per op).
- **`tb_pack_equivalence`:** Checks 20,000 random magnitude/scale/sign/sticky comparisons of `pack_rne` against `pack_reference`.
- **Profiler Windows:** Mode `0x6032` measures `FMUL_WINDOW` (`4` cycles) and `FDIV_WINDOW` (`15` cycles).

## 9. Design Decisions & Trade-Offs

- **Iterative 2-bits/cycle `FDIV` + multi-cycle `FADD`/`FMUL` FSM:** Uses minimal LUT/DSP area (`1` shared `24x24` multiplier in `FMUL`, simple shift-subtractor in `FDIV`) instead of a deeply pipelined or single-cycle FPU that would fail FPGA timing and inflate LUT count.

## 10. Known Limitations & Edge Cases

- **Rounding mode scope:** `FMUL.S` and `FDIV.S` compute `round_inc(saved_frm, ...)` into `fmul_final_e`/`fdiv_frac_final`, then overwrite `fmul_final_res`/`fdiv_final_res` with `pack_rne(...)` (which hardcodes **RNE** rounding regardless of `frm`). Only `FADD.S`/`FSUB.S` uses `round_inc` directly.
- **`FADD.S` exact cancellation (`+0.0`):** When `fadd_sum == 0` on exact subtraction (e.g., `-x + x`), `fadd_final_res <= 32'h0000_0000` (`+0.0`); `-0.0 + -0.0` yields `-0.0` (`0x8000_0000`) via `sp_valid_c`.
- **Unsupported RV32F instructions:** `FSQRT.S`, `FMIN.S`/`FMAX.S`, `FMADD.S`/`FMSUB.S`, `FCVT.W[U].S`, `FEQ.S`/`FLT.S`/`FLE.S`, and `FCLASS.S` are not implemented.
- **Dead scratch logic in `fpu_single_core.v`:** Lines 380–406 (`fmul_round_up`/`fmul_final_e`) and 451–467 (`fdiv_round_up`/`fdiv_final_exp`) remain in `S_CALC` alongside `pack_rne`, which supplies the actual registered result.
