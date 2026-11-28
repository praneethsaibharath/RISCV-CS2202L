# Hazard Detection & Data Forwarding Unit (`hazard/`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

`hazard_unit` ([hazard_unit.v](hazard_unit.v)) eliminates data, structural (multi-cycle/cache), and control hazards in the 5-stage pipeline without deadlocks, corrupting in-flight multi-cycle arithmetic, or allowing integer/floating-point register-alias false forwarding (`x10` vs `f10`).

## 2. Internal Flow & Stall/Flush Priority Hierarchy

```mermaid
flowchart TD
    D["dcache_stall"] -->|"Highest Priority"| S_ALL["Stall IF, IF/ID, ID/EX, EX/MEM<br/>Flush MEM/WB"]
    M["math_busy = div_busy || fpu_busy"] -->|"Second"| S_FRONT["Stall IF, IF/ID, ID/EX<br/>Flush EX/MEM"]
    L["load_use_hazard"] -->|"Third"| S_DECODE["Stall IF, IF/ID<br/>Flush ID/EX"]
    B["mispredict"] -->|"Control Recovery"| F_WRONG["Flush IF/ID & ID/EX<br/>(gated by !math_busy && !dcache_stall)"]
    I["icache_stall && !mispredict"] -->|"Lowest"| S_IF["Stall IF only"]
```

Combinational stall and flush equations (`hazard_unit.v` lines 108–118):
- `stall_if = dcache_stall || math_busy || load_use_hazard || (icache_stall && !mispredict)`
- `stall_if_id = dcache_stall || math_busy || load_use_hazard`
- `stall_id_ex = dcache_stall || math_busy`
- `stall_ex_mem = dcache_stall`
- `flush_if_id = mispredict && !math_busy && !dcache_stall`
- `flush_id_ex = (load_use_hazard || mispredict) && !math_busy && !dcache_stall`
- `flush_ex_mem = math_busy && !dcache_stall`
- `flush_mem_wb = dcache_stall`

## 3. Key Algorithms & Data Structures

- **0-Cycle RAW Data Forwarding (`forward_a`, `forward_b`):**
  - Compares 6-bit register specifiers (`ex_mem_rd == ex_rs1/2`, `mem_wb_rd == ex_rs1/2`) while ignoring `rd == 5'd0` (`6'd0` = `x0`, leaving `f0` = `6'd32` eligible!).
  - Prioritizes `FWD_MEM` (`2'b10`, `EX/MEM` stage) over `FWD_WB` (`2'b01`, `MEM/WB` stage), defaulting to `FWD_NONE` (`2'b00`) so the youngest producer always wins.
- **1-Cycle Load-Use Interlock (`load_use_hazard`):**
  - Triggers when `id_ex_mem_read && (id_ex_rd != 5'd0) && ((id_rs1_used && (id_ex_rd == id_rs1)) || (id_rs2_used && (id_ex_rd == id_rs2)))`.
  - Freezes `PC` and `IF/ID` while injecting a bubble into `ID/EX`, allowing the load to advance to `MEM` and forward via `MEM/WB` on the next cycle.
- **Misprediction during I-Cache Stall:** `stall_if` explicitly drops `icache_stall` when `mispredict` is asserted (`icache_stall && !mispredict`), letting `fetch_stage` redirect `pc_o` to `ex_redirect_pc` immediately while `icache_controller` receives `flush_i = btb_mispredict`.

## 4. Key Files & Symbols

- [hazard_unit.v](hazard_unit.v): Module `hazard_unit`.

## 5. Inputs and Outputs

- **Register Specifiers (6-bit):** `id_rs1/2`, `id_rs1/2_used`, `id_ex_rd`, `id_ex_mem_read`, `ex_rs1/2`, `ex_mem_rd`, `ex_mem_reg_write`, `mem_wb_rd`, `mem_wb_reg_write`.
- **Execution/Cache/Branch Status:** `div_busy`, `fpu_busy`, `icache_stall`, `dcache_stall`, `mispredict`.
- **Outputs:** `forward_a[1:0]`, `forward_b[1:0]`, `stall_if`, `stall_if_id`, `stall_id_ex`, `stall_ex_mem`, `flush_if_id`, `flush_id_ex`, `flush_ex_mem`, `flush_mem_wb`.

## 6. Dependencies & Interactions

- Includes `../csr/opcode.vh` for `FWD_NONE` (`2'b00`), `FWD_WB` (`2'b01`), `FWD_MEM` (`2'b10`).
- Purely combinational; wired directly inside `pipeline_5stage` to all four pipeline registers, `fetch_stage`, and `execute_stage`.

## 7. Build, Run, and Test Independently

Tested through `tb_integrated_core` and the 57 bare-metal checks in `avionics_demo.c` (`LW_ADD_INTERLOCK`, `LW_SW_INTERLOCK`, `FLW_FMUL_F0`):
```sh
iverilog -g2012 -Iintegration/modules/csr -s tb_integrated_core -o reports/tb_integrated_core.vvp integration/modules/*/*.v integration/testbench/memory_model.v integration/testbench/tb_integrated_core.v
(cd integration/testbench && vvp ../../reports/tb_integrated_core.vvp)
```

## 8. Concrete Execution Example (`avionics_demo.c` Self-Checks)

In `firmware/avionics_demo.c` lines 94–99:
- `LW_ADD_INTERLOCK` (`lw t0,0(ptr)` -> `add val,t0,t0`): verified returning `14` (`7 + 7`) via 1-cycle load-use interlock + `MEM/WB` forwarding.
- `FLW_FMUL_F0` (`flw ft0,8(ptr)` -> `fmul.s ft1,ft0,ft0,rne`): verified across 6-bit FP IDs (`ft0` = `32` (`6'b100000`), not suppressed by `rd != 0`) returning `0x3F800000` (`1.0f`).

## 9. Design Decisions & Trade-Offs

- **Priority-ordered gating of flushes by `!math_busy && !dcache_stall`:** Guarantees that a branch or load-use condition cannot flush or overwrite registers while a multi-cycle FPU/divider operation or D-cache refill is active in `EX`/`MEM`.
- **Downstream bubble on `math_busy` (`flush_ex_mem = math_busy && !dcache_stall`):** Keeps the multi-cycle instruction in `EX` from retiring duplicate results into `MEM` while `EX` calculates.

## 10. Known Limitations & Edge Cases

- `id_ex_mem_read` asserts for both integer/FP loads; `ex_mem_reg_write` assumes `EX/MEM` already holds the producer's final value (true for everything except loads, which are caught one cycle earlier by `load_use_hazard`).
- External pause `stall_ext` is applied in `pipeline_5stage.v` on top of `hazard_unit`'s outputs rather than inside `hazard_unit.v`.
