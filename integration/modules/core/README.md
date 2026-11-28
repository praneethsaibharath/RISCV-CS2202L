# Processor Core Integration (`core/`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

`integration/modules/core/` connects the five pipeline stages, four pipeline boundary registers, hazard/forwarding unit, branch target buffer, L1 instruction and data caches, memory bus arbiter, execution units, and hardware performance counters into a single synthesizable RV32IMF + Zicsr + Zbb processor core (`rv32imf_core` wrapping `pipeline_5stage`).

## 2. Internal Flow (Step by Step)

```mermaid
flowchart LR
    IF["fetch_stage + btb_branch_pred<br/>+ icache_controller"] --> IFID["if_id_reg"]
    IFID --> ID["decode_stage<br/>(6-bit banked regfile)"]
    ID --> IDEX["id_ex_reg<br/>(WB snoop on stall)"]
    IDEX --> EX["execute_stage +<br/>csr_perf_counters"]
    EX --> EXMEM["ex_mem_reg"]
    EXMEM --> MEM["memory_stage +<br/>MMIO decode / dcache_controller"]
    MEM --> MEMWB["mem_wb_reg"]
    MEMWB --> WB["writeback_stage"]
    IF <--> ARB["mem_bus_arbiter"]
    MEM <--> ARB
```

1. **IF:** `fetch_stage` drives `icache_cpu_addr` (`if_pc`) into `u_icache` (`icache_controller`). On reset or `icache_stall`, `if_valid = reset_n && !icache_stall` inserts a bubble when the I-cache is refilling unless `IF/ID` is stalled.
2. **ID:** `decode_stage` decodes `id_instruction` into control signals, 6-bit register specifiers (`{fp_flag, reg[4:0]}`), and reads the unified 63-entry register bank with WB-to-ID bypass.
3. **EX:** `id_ex_reg` latches decoded state plus `use_dsp_i` and BTB prediction metadata. `execute_stage` computes ALU/Zbb, multiply, divide, FPU, branch resolution (`btb_mispredict`), and CSR read/write operands (`u_csr_perf`).
4. **MEM:** `memory_stage` formats store data/strobes. `pipeline_5stage` decodes `mmio_select = (dmem_stage_addr[31:4] == 28'h8000000)` (`0x80000000`–`0x8000000F`). Non-MMIO accesses go to `u_dcache`, which arbitrates with `u_icache` through `u_bus_arbiter`.
5. **WB:** `mem_wb_reg` captures `mmio_select ? mmio_rdata : dcache_cpu_rdata` alongside `alu_result`. `writeback_stage` extends subword loads and drives `wb_reg_write`, `wb_dest_reg`, and `wb_data` back to `decode_stage`, `id_ex_reg` snoop logic, `execute_stage` forwarding, and `u_csr_perf`.

## 3. Key Algorithms & Data Structures

- **External freeze qualification (`stall_ext`):** `pipeline_5stage` gates `stall_if`, `stall_if_id`, `stall_id_ex`, `stall_ex_mem`, `mem_wb_reg.stall`, `hit_accept_i` on both caches, MMIO requests (`mmio_req`), CSR writes (`csr_write_i`), instruction retirement (`retire_o`), and `zbb_active_o`/`int_divzero_o`/`mul_active_o` with `!stall_ext`.
- **Pipeline-aligned instruction trace snooping:** Because `if_id_reg` through `mem_wb_reg` only pass decoded control/operand fields (not the raw 32-bit instruction word past ID), `pipeline_5stage` maintains a parallel 3-stage shift register (`ex_instruction_trace`, `mem_instruction_trace`, `wb_instruction_trace`) clocked with the exact same `flush_id_ex`/`stall_id_ex`, `flush_ex_mem`/`stall_ex_mem`, and `flush_mem_wb`/`stall_ext` controls.
- **Zbb active observer (`zbb_active_o`):** Decodes `ex_instruction_trace` strictly against supported R-type (`7'h33`: `ANDN/ORN/XNOR`, `MIN/MINU/MAX/MAXU`, `ROL/ROR`, `ZEXT.H` with `rs2==0`) and I-type (`7'h13`: `CLZ/CTZ/CPOP/SEXTB/SEXTH`, `REV8/ORCB/RORI`) encodings so unrelated immediates (such as `ADDI imm=0x600`) cannot trigger false `zbb_active_o` pulses.

## 4. Key Files & Modules

| File | Module | Responsibility |
|---|---|---|
| [rv32imf_core.v](rv32imf_core.v) | `rv32imf_core` | Top-level wrapper preserving the `u_pipeline` instance hierarchy (`tb_firmware.v` reaches into `dut.u_pipeline.*`) |
| [pipeline_5stage.v](pipeline_5stage.v) | `pipeline_5stage` | Instantiates all stages, registers, hazard unit, caches, arbiter, CSR counters, MMIO routing, and trace observers |

## 5. Inputs and Outputs

`rv32imf_core` (`parameter RESET_PC = 32'h0000_0000`) exposes:
- **Clock/Control:** `clk`, `reset_n`, `stall_ext`, `use_dsp_i`, `icache_bypass_i`, `bp_bypass_i`, `dcache_bypass_i`.
- **Backing Unified Memory:** `main_mem_req`, `main_mem_addr[31:0]`, `main_mem_we`, `main_mem_wdata[31:0]`, `main_mem_wstrb[3:0]`, `main_mem_rdata[31:0]`.
- **MMIO Master (`0x80000000`–`0x8000000F`):** `mmio_req`, `mmio_we`, `mmio_addr[31:0]`, `mmio_wdata[31:0]`, `mmio_wstrb[3:0]`, `mmio_rdata[31:0]`.
- **Observability & CSR Outputs:** `pc_if/id/ex/mem/wb`, `wb_reg_write`, `wb_dest_reg[5:0]`, `wb_data[31:0]`, `wb_instruction_o[31:0]`, `retire_o`, `hazard_stall`, `load_use_o`, `btb_pred_hit/taken/mispredict`, `icache_hit/miss`, `dcache_hit/miss`, `ihit_o`, `imiss_o`, `dhit_o`, `dmiss_o`, `dcache_refill_o[3:0]`, `div_busy`, `fpu_busy`, `mul_active_o`, `int_divzero_o`, `fp_flags_o[4:0]`, `zbb_active_o`, and 64-bit `cycle/instret/stall/branch/mispredict_count_o`.

## 6. Module Dependencies

Instantiates `fetch_stage`, `decode_stage`, `execute_stage`, `memory_stage`, `writeback_stage`, `if_id_reg`, `id_ex_reg`, `ex_mem_reg`, `mem_wb_reg`, `hazard_unit`, `icache_controller`, `dcache_controller`, `mem_bus_arbiter`, and `csr_perf_counters`, and includes `../csr/opcode.vh`.

## 7. Build, Run, and Test Independently

Compile and run the full-core integration testbench (from repo root):
```sh
iverilog -g2012 -Iintegration/modules/csr -s tb_integrated_core -o reports/tb_integrated_core.vvp integration/modules/*/*.v integration/testbench/memory_model.v integration/testbench/tb_integrated_core.v
(cd integration/testbench && vvp ../../reports/tb_integrated_core.vvp)
```
Also covered by `tb_zbb_observer` and `tb_firmware` via `python tools/run_tests.py`.

## 8. Integration Program Coverage

`tb_integrated_core` executes [integration_prog.S](../../testbench/integration_prog.S) against [memory_model.v](../../testbench/memory_model.v) and checks 19 register/CSR writeback assertions spanning integer ALU, RV32M (`mul`/`div`), Zbb (`clz`/`cpop`/`max`/`min`/`andn`), IEEE-754 FPU (`fadd.s`/`fmul.s`, `rd=x44..x48` for `f12..f16`), D-cache `sw`/`lw`, BTB taken-branch prediction, and hardware CSR counters (`cycle`, `instret`, `hpmcounter5`, `hpmcounter7`).

## 9. Design Decisions & Trade-Offs

- **Direct-mapped caches behind a single RAM arbiter** keep BRAM/LUT utilization small on Artix-7 (`xc7a100tcsg324-1`) and match a single-port synchronous BRAM (`nexys_a7_top.ram`), at the cost of mutual refill/store contention via `mem_bus_arbiter`.
- **Single-cycle MMIO ahead of D-cache** guarantees peripheral reads/writes (`0x8000000x`) are never cached or stalled by D-cache refills.

## 10. Known Limitations & Edge Cases

- `tb_firmware.v` references hierarchical signals inside `u_pipeline` (`dut.u_pipeline.dcache_stall`, `dut.u_pipeline.u_dcache.state`, `dut.u_pipeline.ex_redirect_pc`); renaming `u_pipeline` or internal wires will break `tb_firmware.v`.
- `load_use_o` is exported directly from `id_valid && ex_valid && ex_mem_read && ex_rd != 0 && ...` (`pipeline_5stage.v` lines 577–578) without checking `div_busy`/`fpu_busy`, matching `hazard_unit`'s `load_use_hazard` condition (`ex_rd != 0`).
- `ex_instruction_trace` / `wb_instruction_trace` capture instruction words solely for external observation (`zbb_active_o` and `wb_instruction_o`); execution control comes from `decode_stage` outputs.
