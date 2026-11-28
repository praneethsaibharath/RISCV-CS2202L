# CSR Performance Counters & Opcode Definitions (`csr/`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

`integration/modules/csr/` centralizes RISC-V instruction/control encodings (`opcode.vh`) and implements passive 64-bit hardware performance monitoring counters, floating-point status/rounding CSRs, and writeback/hit telemetry CSRs (`csr_perf_counters`).

## 2. Internal Flow & CSR Register Map

1. **Counter Updates (`posedge clk`):**
   - `cycle_cnt` increments unconditionally every `core_clk` cycle.
   - `instret_cnt`, `stall_cnt`, `branch_cnt`, `mispredict_cnt`, `icache_miss_cnt`, and `dcache_miss_cnt` increment on their single-cycle enable inputs (`inst_retired`, `stall_cycle`, `branch_exec`, `branch_mispredict`, `icache_miss`, `dcache_miss`).
   - `last_wb` captures `wb_data_i` whenever `wb_commit_i` (`wb_valid && wb_reg_write && wb_dest_reg != 0 && !stall_ext`) is asserted.
2. **Floating-Point CSRs (`0x001`–`0x003`):**
   - `accrued_flags` (`fflags[4:0]` = `{NV, DZ, OF, UF, NX}`) continuously ORs incoming `fp_flags_i` from `fpu_single_core`.
   - `csr_write_i` supports `CSRRW/CSRRS/CSRRC` and immediate variants `CSRRWI/CSRRSI/CSRRCI` (`csr_funct3_i[1:0]` = `1` replace, `2` set, `3` clear) on `0x001` (`fflags`), `0x002` (`frm`), and `0x003` (`fcsr = {frm, fflags}`).
3. **Combinational Read Mux (`csr_addr`):**

| CSR Address | Name / Alias | Width / Content in `csr_perf_counters.v` | Access |
|---|---|---|---|
| `0x001` | `fflags` | `{27'b0, accrued_flags[4:0]}` | R/W |
| `0x002` | `frm` | `{29'b0, frm_o[2:0]}` | R/W |
| `0x003` | `fcsr` | `{24'b0, frm_o[2:0], accrued_flags[4:0]}` | R/W |
| `0xC00` / `0xC80` | `cycle` / `cycleh` | `cycle_cnt[31:0]` / `[63:32]` | R/O |
| `0xC01` / `0xC81` | `time` / `timeh` | Mirrors `cycle_cnt[31:0]` / `[63:32]` | R/O |
| `0xC02` / `0xC82` | `instret` / `instreth` | `instret_cnt[31:0]` / `[63:32]` | R/O |
| `0xC03` / `0xC83` | `hpmcounter3` / `3h` | **`dcache_miss_cnt`** `[31:0]` / `[63:32]` | R/O |
| `0xC04` / `0xC84` | `hpmcounter4` / `4h` | **`icache_miss_cnt`** `[31:0]` / `[63:32]` | R/O |
| `0xC05` / `0xC85` | `hpmcounter5` / `5h` | **`stall_cnt`** `[31:0]` / `[63:32]` | R/O |
| `0xC06` / `0xC86` | `hpmcounter6` / `6h` | **`mispredict_cnt`** `[31:0]` / `[63:32]` | R/O |
| `0xC07` / `0xC87` | `hpmcounter7` / `7h` | **`branch_cnt`** `[31:0]` / `[63:32]` | R/O |
| `0xC08` | `last_wb` (custom) | Latest committed writeback value `last_wb` | R/O |
| `0xC09` | `dhits` (custom) | `dhits_i[31:0]` from `dcache_controller` | R/O |
| `0xC0A` | `ihits` (custom) | `ihits_i[31:0]` from `icache_controller` | R/O |

> **Important comment discrepancy:** Comments in [opcode.vh](opcode.vh) lines 131–135 mislabel `CSR_HPMCOUNTER3..7` (e.g., listing `0xC03` as stall cycles). The actual RTL in [csr_perf_counters.v](csr_perf_counters.v) (lines 143–152), firmware [avionics_demo.c](../../../firmware/avionics_demo.c), and [tb_integrated_core.v](../../testbench/tb_integrated_core.v) all use the mapping in the table above (`0xC03` = D-misses, `0xC04` = I-misses, `0xC05` = stalls, `0xC06` = mispredicts, `0xC07` = branches).

## 3. Key Algorithms & Data Structures

- **Zero-wait combinational CSR read in EX:** `csr_rdata` feeds directly into `execute_stage`'s result mux without introducing an extra pipeline stage.
- **Sticky FP exception accumulation:** On the same clock edge as an explicit `csrw fflags` or `fcsr` write, `accrued_flags <= writable_new[4:0] | fp_flags_i` ensures hardware exceptions from a retiring FPU cycle are never lost.

## 4. Key Files & Symbols

| File | Contents | Role |
|---|---|---|
| [csr_perf_counters.v](csr_perf_counters.v) | `csr_perf_counters` | 64-bit counter registers, FP status/rounding CSRs, combinational CSR read mux |
| [opcode.vh](opcode.vh) | Bit-slice macros & `localparam` constants | Shared opcodes, `FUNCT7_*`, `IMM12_*`, branch/load/store/ALU `funct3`, `FWD_*`, `CSR_*` |

## 5. Inputs and Outputs

- **Inputs:** `clk`, `reset_n`, `wb_data_i[31:0]`, `wb_commit_i`, `ihits_i[31:0]`, `dhits_i[31:0]`, `fp_flags_i[4:0]`, `csr_write_i`, `csr_funct3_i[2:0]`, `csr_operand_i[31:0]`, event triggers (`stall_cycle`, `inst_retired`, `branch_exec`, `branch_mispredict`, `icache_miss`, `dcache_miss`), `csr_addr[11:0]`.
- **Outputs:** `frm_o[2:0]`, `csr_rdata[31:0]`, 64-bit `cycle/instret/stall/branch/mispredict_count_o`.

## 6. Dependencies & Interactions

- `opcode.vh` is included via `` `include "opcode.vh" `` (requiring `-Iintegration/modules/csr` in `iverilog` / `yosys` / Vivado `include_dirs`) by `pipeline_5stage`, `decode_stage`, `execute_stage`, `memory_stage`, `writeback_stage`, `if_id_reg`, `hazard_unit`, `alu_zbb`, `divider_unit`, `fpu_single_core`, and `csr_perf_counters`.

## 7. Build, Run, and Test Independently

Tested via `tb_integrated_core` (reads `cycle`, `instret`, `0xC05`, `0xC07`) and `avionics_demo.c` startup self-checks (`FCSR_RESET`, `*_FLAGS`, `CSR_CYCLE_ACTIVE`, `CSR_INSTRET_ACTIVE`, `CSR_STALL_ACTIVE`, `ICACHE_HIT_OBSERVED`, `DCACHE_HIT_OBSERVED`, `ICACHE_MISS_OBSERVED`, `BTB_MISPREDICT_OBSERVED`).

## 8. Concrete Code Example

In `firmware/avionics_demo.c` lines 76–83:
`check_fp` executes `csrwi fflags, 0`, runs `fadd.s`/`fsub.s`/`fmul.s`/`fdiv.s`, and reads `csrr actual_flags, fflags` (`0x001`) to verify bit-exact accrued exception flags (`POS_INF_FLAGS=8`, `NAN_DIV_FLAGS=16`, `TIE_EVEN_FLAGS=1`, `SUBNORMAL_INEXACT_FLAGS=3`, `OVERFLOW_FLAGS=5`).

## 9. Design Decisions & Trade-Offs

- **Clocked on `core_clk` in `nexys_a7_top`:** Counter values pause cleanly whenever `uart_trace_transport` asserts `core_hold` or `SW[11]` slows the clock, so `cycle` and `instret` reflect active execution cycles rather than UART baud pauses.

## 10. Known Limitations & Edge Cases

- `csr_perf_counters.v` uses `cycle_cnt` inside `if (branch_exec)` etc. without gating by `!stall_ext`; `pipeline_5stage.v` qualifies `csr_write_i` and `inst_retired` with `!stall_ext`, whereas `branch_exec`/`branch_mispredict` are gated by `!stall_id_ex` (not `!stall_ext`). In board builds `stall_ext` is tied to `1'b0`.
- Although `frm_o` (`0x002`/`0x003`) is writable and passed to `execute_stage` for `FRM_DYN` (`funct3 == 3'b111`), `fpu_single_core`'s `pack_rne` path for `FMUL.S` and `FDIV.S` always rounds RNE.
- Unimplemented CSR addresses read `32'h0000_0000` instead of raising an illegal-instruction trap.
