# RV32IMF + Zbb Five-Stage RISC-V Processor & Nexys A7 Avionics Telemetry SoC

A single-issue, in-order, 5-stage pipelined **RV32IMF + Zicsr + Zbb** processor implemented in Verilog, integrated with a Digilent Nexys A7-100T FPGA wrapper, lossless clock-paused UART hardware tracing, bare-metal avionics EMA/self-test firmware, and a Python host verification dashboard. It solves end-to-end hardware/software co-verification by streaming live pipeline snapshots, hardware performance CSRs, and deterministic floating-point/bit-manipulation telemetry over a single 115200-baud UART link and checking every packet independently on the host.

> **Verification status:** All 14 directed/integration RTL testbenches, 29 headless dashboard tests, board wrapper elaboration, and multi-mode firmware simulations pass under Icarus Verilog (`12.0` in WSL) and Python (`3.12.11`). Physical Nexys A7 FPGA bitstream generation, board timing signoff on the latest RTL, and bare-metal firmware recompilation (`riscv64-unknown-elf-gcc` not installed locally) remain **unverified** in this environment.

---

## Key Features

- **5-Stage In-Order Pipeline (`IF -> ID -> EX -> MEM -> WB`):** Full `EX/MEM` and `MEM/WB` RAW forwarding, WB-to-ID bypass, held-EX WB snooping (`id_ex_reg`), 1-cycle load-use interlock, multi-cycle math interlocks, and misprediction flushes.
- **Unified 6-Bit Register Banking:** `decode_stage` indexes `regs[1:63]` (`0..31` = `x0..x31`, `32..63` = `f0..f31`), hardwiring only `x0` to zero while keeping `f0` writable.
- **RV32M Hardware Multiplier & Divider:** 1-cycle `mul/mulh/mulhsu/mulhu` selectable at runtime (`use_dsp_i`) between Artix-7 DSP48E1 inference (`multiplier_dsp`) and Radix-4 Booth (`booth_radix4_multiplier`), plus a 32-cycle restoring `divider_unit` with 1-cycle corner-case bypass (divide-by-zero and `INT_MIN / -1`).
- **RV32F Single-Precision FPU (Implemented Subset):** Multi-cycle IEEE-754 `fadd.s`/`fsub.s` (5 cycles), `fmul.s` (4 cycles), and `fdiv.s` (15 cycles) with RNE rounding and `NV/DZ/OF/UF/NX` exception flags, plus 1-cycle `fcvt.s.w`, `fcvt.s.wu`, `fmv.w.x`, `fmv.x.w`, and `fsgnj*` in `execute_stage`.
- **RV32Zbb Bit Manipulation:** Single-cycle execution of 18 Zbb instructions (`andn`, `orn`, `xnor`, `clz`, `ctz`, `cpop`, `min`, `minu`, `max`, `maxu`, `sext.b`, `sext.h`, `zext.h`, `rol`, `ror`, `rori`, `orc.b`, `rev8`) inside `alu_zbb`.
- **2 KiB Direct-Mapped L1 Caches & Priority Bus Arbiter:** Separate 128-line x 4-word L1 I-cache and write-through / no-write-allocate L1 D-cache with deterministic 9-stall + 1-service-cycle miss/bypass latency and strict D-cache priority arbitration (`mem_bus_arbiter`).
- **32-Entry BTB & Runtime Prediction Bypass:** Direct-mapped Branch Target Buffer in `fetch_stage` with `SW[9]` prediction bypass (`bp_bypass_i`) that keeps EX recovery and BTB training active for cycle/IPC A/B comparisons.
- **64-Bit Performance CSRs & FP Status:** Hardware counters (`cycle`, `instret`, D-cache/I-cache misses, stalls, mispredicts, branches, hit counters, `last_wb`) and writable `fflags`/`frm`/`fcsr` in `csr_perf_counters`.
- **Lossless UART Trace Transport & Nexys A7 I/O:** Line-atomic `uart_trace_transport` pauses `core_clk` via `BUFGCE` (`core_hold`) during serialization so `[CC=...]` cycle snapshots (CC `0..255`, FP commits, or verbose `SW[12]=1`) never corrupt buffered software `CHECK`/`CSV`/`RUN_STATS`/`PROFILE` lines; ungated `nexys_a7_io_controller` drives the 8-digit 7-segment display and 20 ms pulse-stretched LEDs.
- **Self-Checking Firmware & Python Verification Dashboard:** `avionics_demo.c` runs 57 startup `CHECK` vectors, 100 telemetry `CSV` packets across 4 switch modes (`0x2032`, `0x6032`, `0xA032`, `0xE001..0xE00B`), and 6 isolated `PROFILE` latency windows, verified bit-for-bit by `dashboard.py`.

---

## Architecture Overview

```mermaid
flowchart LR
    subgraph Board["board/nexys_a7_top.v (Ungated clock50 + Gated core_clk)"]
        MMCM["MMCME2_BASE<br/>100MHz -> 50/40/31.25/25MHz"]
        BRAM["64 KiB Unified RAM<br/>(avionics_demo.mem)"]
        MMIO["MMIO Decode<br/>0x80000000..0C"]
        IO["nexys_a7_io_controller<br/>7-Seg + Stretched LEDs"]
        TRACE["uart_trace_transport + uart_tx<br/>115200 8N1 (pauses core_clk)"]
    end

    subgraph Core["rv32imf_core -> pipeline_5stage"]
        IF["IF: fetch_stage +<br/>btb_branch_pred (32x) +<br/>icache_controller (2 KiB)"]
        ID["ID: decode_stage +<br/>6-bit Banked RegFile"]
        EX["EX: execute_stage<br/>alu_zbb | multiplier_unit |<br/>divider_unit | fpu_single_core |<br/>csr_perf_counters"]
        MEM["MEM: memory_stage +<br/>dcache_controller (2 KiB)"]
        WB["WB: writeback_stage"]
        HAZ["hazard_unit<br/>Forwarding + Interlocks + Flushes"]
        ARB["mem_bus_arbiter<br/>(D-Cache Priority)"]
    end

    Host["dashboard.py<br/>PySerial + HostGoldenModel + Tk/Matplotlib"]

    MMCM --> Core & IO & TRACE
    IF --> ID --> EX --> MEM --> WB
    HAZ --> IF & ID & EX & MEM & WB
    IF <--> ARB
    MEM <--> ARB
    ARB <--> BRAM
    MEM <--> MMIO
    MMIO --> TRACE
    Core -- "PC, WB, stalls, flags, cache counters" --> TRACE & IO
    TRACE -- "UART_TXD_IN (Pin D4)" --> Host
```

### Repository Structure

```text
.
├── avionics_demo.mem                 # 64 KiB little-endian hex RAM image preloaded by $readmemh
├── CONTRIBUTING.md                   # Workflow and verification expectations for contributors
├── dashboard.py                      # Python GUI telemetry visualizer and bit-exact host verifier
├── requirements.txt                  # Python runtime dependencies (customtkinter, pyserial, matplotlib)
├── board/                            # Nexys A7-100T SoC wrapper, LED/7-seg I/O, UART, XDC, Vivado Tcl
├── docs/                             # Architecture audit guide, specs, demos, and per-feature READMEs
│   └── features/                     # Deep module docs for shared-directory features (ALU/Zbb, RV32M, FPU, UART, dashboard)
├── firmware/                         # Bare-metal startup assembly, linker script, C workload, and Makefile
├── integration/
│   ├── modules/                      # Synthesizable processor RTL organized by subsystem
│   │   ├── arith/                    # ALU+Zbb, DSP/Booth multipliers, divider, single-precision FPU
│   │   ├── branch/                   # 32-entry direct-mapped Branch Target Buffer
│   │   ├── cache/                    # Direct-mapped 2 KiB I-cache, D-cache, and D-priority bus arbiter
│   │   ├── core/                     # Top wrapper (rv32imf_core) and 5-stage integration (pipeline_5stage)
│   │   ├── csr/                      # Performance CSRs, FP status/rounding CSRs, and opcode.vh definitions
│   │   ├── hazard/                   # RAW forwarding, load-use/math/cache interlocks, flush control
│   │   ├── registers/                # IF/ID, ID/EX (with WB snoop), EX/MEM, and MEM/WB pipeline registers
│   │   └── stages/                   # Combinational/registered logic for IF, ID, EX, MEM, WB stages
│   └── testbench/                    # Integrated core self-checking testbench, RAM model, and assembly test
├── reports/                          # Curated markdown engineering reviews, patches, summary logs, and 1 sample trace
├── tests/                            # 17 directed RTL/board testbenches, FPU differential vectors, Python verifiers
└── tools/                            # Test runners, Vivado/Yosys helpers, ALU audit generator, ZIP packager
```

---

## Features Index

| Feature / Subsystem | One-Line Description | Documentation |
|---|---|---|
| Processor Core Top | Top-level `rv32imf_core` wrapper and `pipeline_5stage` interconnect & trace snooping | [integration/modules/core/README.md](integration/modules/core/README.md) |
| Pipeline Stages | Fetch, decode/regfile, execute mux, store-formatting memory, and load-extending writeback stages | [integration/modules/stages/README.md](integration/modules/stages/README.md) |
| Pipeline Registers | Synchronous stall/flush boundary registers plus held-EX writeback snooping (`id_ex_reg`) | [integration/modules/registers/README.md](integration/modules/registers/README.md) |
| Hazard & Forwarding Unit | `EX/MEM` and `MEM/WB` RAW forwarding, load-use interlocks, and priority stall/flush logic | [integration/modules/hazard/README.md](integration/modules/hazard/README.md) |
| Branch Target Buffer | 32-entry direct-mapped BTB in IF with EX resolution and `SW[9]` prediction bypass | [integration/modules/branch/README.md](integration/modules/branch/README.md) |
| L1 Caches & Bus Arbiter | 2 KiB I-cache, write-through/NWA D-cache (9-stall contract), and D-priority burst arbiter | [integration/modules/cache/README.md](integration/modules/cache/README.md) |
| CSR & Opcode Map | 64-bit cycle/instret/cache/branch counters, `fflags`/`frm`/`fcsr`, and `opcode.vh` encodings | [integration/modules/csr/README.md](integration/modules/csr/README.md) |
| RV32I ALU + Zbb | 1-cycle base integer ALU combined with all 18 implemented Zbb bit-manipulation operations | [docs/features/alu-zbb/README.md](docs/features/alu-zbb/README.md) |
| RV32M Mul & Div | Runtime-selectable DSP48E1 / Radix-4 Booth multiplier and 32-cycle restoring divider | [docs/features/rv32m-muldiv/README.md](docs/features/rv32m-muldiv/README.md) |
| RV32F Single-Precision FPU | Multi-cycle IEEE-754 `fadd.s`/`fsub.s`/`fmul.s`/`fdiv.s` with `pack_rne` and flags | [docs/features/rv32f-fpu/README.md](docs/features/rv32f-fpu/README.md) |
| Nexys A7 SoC & Board I/O | `MMCME2_BASE`, `BUFGCE` clock gating, 64 KiB RAM, MMIO, 7-seg, LEDs, XDC, and Vivado Tcl | [board/README.md](board/README.md) |
| UART Trace Transport | Clock-paused line-atomic 115200 8N1 hardware cycle snapshot and buffered firmware UART | [docs/features/uart-trace-transport/README.md](docs/features/uart-trace-transport/README.md) |
| Bare-Metal Avionics Firmware | Startup assembly, linker layout, 57 self-checks, EMA workload, and 6 profiler windows | [firmware/README.md](firmware/README.md) |
| Python Verification Dashboard | Tkinter/Matplotlib UART console with `HostGoldenModel`, disassembly, and SW9 comparison | [docs/features/dashboard/README.md](docs/features/dashboard/README.md) |
| Verification Suite | 18 RTL/board testbenches, 2,784 differential FPU vectors, and strict transcript verifiers | [tests/README.md](tests/README.md) |
| Utilities & Runners | Regression runners, ALU vector generator, `bin_to_mem.py`, Yosys checks, packager, preview | [tools/README.md](tools/README.md) |

Additional project references in `docs/`:
- [Processor Architecture Audit & Viva Guide](docs/Processor_Architecture_Audit_and_Viva_Guide.md) ([PDF](docs/Processor_Architecture_Audit_and_Viva_Guide.pdf)) — deep architectural reference and viva handbook.
- [Demo Start Guide](docs/DEMO_START_HERE.md) & [Requested Changes Notes](docs/REQUESTED_CHANGES.md) — bounded 256-cycle trace window, profiler ordering, `IF PC` terminal column, and `SW[9]` branch-prediction bypass comparison.
- [Quick Start](docs/QUICK_START.txt) & [Master Specification](docs/MASTER_SPEC.md) — original requirements prompt and plain-text quick start.

---

## Tech Stack & Prerequisites

- **Python 3.10+** (verified on Python `3.12.11`) with Tk support (`tkinter`) and [requirements.txt](requirements.txt):
  - `customtkinter>=5.2,<7`
  - `pyserial>=3.5,<4`
  - `matplotlib>=3.7,<4`
  - Optional: `numpy` (only to regenerate `tests/fp_vectors.mem` via `tests/generate_fp_vectors.py`), `Pillow` + `ffmpeg` (only for `tools/render_dashboard_preview.py`).
- **Icarus Verilog (`iverilog`, `vvp`):** Used for all RTL and board/UART simulations (`12.0` verified in WSL `Ubuntu-24.04`).
- **RISC-V Bare-Metal GCC & GNU Make (optional):** `riscv64-unknown-elf-gcc` (or `riscv32-unknown-elf-gcc` via `CROSS=`) supporting `-march=rv32imf_zicsr_zbb -mabi=ilp32f` *(not installed locally; prebuilt `avionics_demo.mem` and `firmware/avionics_demo.{elf,bin,dis}` are included)*.
- **AMD/Xilinx Vivado (for FPGA implementation):** Targeting Digilent Nexys A7-100T (`xc7a100tcsg324-1`).
- **Yosys (optional):** Structural synthesis checks (`tools/check_core.ys`, `tools/check_trace.ys`; *not installed locally*).

---

## Setup, Build, Run, and Test

Run commands from the repository root.

### 1. Install Python Dependencies
```sh
python -m pip install -r requirements.txt
```

### 2. Run Automated Tests & RTL Simulations
Run all commands from the repository root (`tests/test_dashboard.py` and the transcript verifiers run in the Python environment with `requirements.txt` installed; RTL compilation/simulation runs in an environment with `iverilog`/`vvp`, verified here in WSL `Ubuntu-24.04`):

```sh
# Headless Python parser & golden-model tests (29 tests)
python tests/test_dashboard.py

# Transcript & profiler verifiers against stored/simulated UART logs
python tests/verify_transcripts.py reports/final
python tests/check_profiles.py reports/requested_changes/uart_6032.log
python tools/verify_requested_results.py

# Board-level UART & clock-gating simulation (generates reports/board_full_uart.log)
python tools/run_board_tests.py
python tests/verify_board_transcript.py
```

When `iverilog`/`vvp` and `requirements.txt` share the same Python environment *(unified environment not configured on this host — verified individually via WSL `iverilog 12.0` + Windows Python `3.12.11`)*:
```sh
python tools/run_tests.py
python tests/run_modes.py vvp 2032 2232 6032 6232
```

### 3. Rebuild Firmware *(unverified locally — RISC-V GCC not installed)*
```sh
make -C firmware
# Or specify another bare-metal toolchain prefix:
make -B -C firmware CROSS=riscv32-unknown-elf-
```

### 4. Synthesize & Implement for Nexys A7-100T *(unverified on latest revision)*
```sh
vivado -mode batch -source board/build_vivado.tcl -tclargs 50
# Fallback frequencies supported by board/build_vivado.tcl: 40, 31.25, or 25 MHz
vivado -mode batch -source board/build_vivado.tcl -tclargs 40
```
`board/build_vivado.tcl` creates `build/vivado_<freq>mhz/avionics.xpr`, runs `synth_1` and `impl_1` through `route_design`, writes timing/utilization/DRC/CDC reports under `build/reports_<freq>mhz/`, errors if negative setup or hold slack remains, and leaves bitstream generation to manual Vivado GUI review.

### 5. Launch the Live Telemetry Dashboard
```sh
python dashboard.py
```
Select the Nexys A7 serial COM port (`115200` baud, `8N1`), hold physical `CPU_RESETN`, click **Reset / Clear Run**, and release reset once connected.

---

## Configuration & Controls

### Hardware Slide Switches (`SW[15:0]`)

| Switch(es) | Value / Setting | Function |
|---|---|---|
| `SW[15:14]` | `00` (`0x2032`) | **Mode 0 — Flight EMA:** 100-packet endian swap, clamp, `cpop`, and FPU EMA (`alpha = SW[7:0]/255`) |
| `SW[15:14]` | `01` (`0x6032`) | **Mode 1 — Profiler:** Measures 6 isolated latency windows on the first profiler packet, emitted after packet 99 |
| `SW[15:14]` | `10` (`0xA032`) | **Mode 2 — Stress:** Nested loops + conflicting 2 KiB direct-mapped D-cache accesses alongside EMA |
| `SW[15:14]` | `11` (`0xE001`..`0xE00B`) | **Mode 3 — Diagnostic:** Injects IEEE-754 (`±Inf`, `NaN`, `-0.0`, RNE tie), `RV32M` div-by-zero/overflow, and `Zbb` edge vectors |
| `SW[13]` | `1` / `0` | `1` = I-cache & D-cache enabled; `0` = both caches bypassed (9 stall + 1 service cycle per access) |
| `SW[12]` | `1` / `0` | `1` = verbose trace (every active core cycle over UART); `0` = bounded cycles `0..255` + FP snapshots |
| `SW[11]` | `1` / `0` | `1` = core/RAM clock throttled to 10 Hz (`SYSTEM_CLOCK_HZ / 10`); `0` = full core clock |
| `SW[10]` | `1` / `0` | `1` = 7-segment display shows `MMIO_SEG7_OVRD`; `0` = shows live `IF PC` (`pc_if`) |
| `SW[9]` | `1` / `0` | `1` = branch prediction bypass (sequential `PC+4`, EX recovery & BTB training remain active); `0` = BTB prediction on |
| `SW[8]` | — | Reserved |
| `SW[7:0]` | `0x00`..`0xFF` | Flight EMA filter weight `alpha = seed / 255.0` or Diagnostic vector selector (`0x01`..`0x0B`) |

### Build & Runner Parameters / Environment Variables
- `SYSTEM_CLOCK_HZ` (`board/nexys_a7_top.v`, configured via `board/build_vivado.tcl -tclargs <50|40|31.25|25>`): Default `50000000` Hz.
- `CROSS` (`firmware/Makefile`): Toolchain prefix, default `riscv64-unknown-elf-`.
- `IVERILOG`, `VVP`, `IVERILOG_BASE` (`tools/run_*.py`): Override `iverilog`/`vvp` executables or library base path.
- `REPORT_PREFIX` (`tests/run_modes.py`): Output folder for mode transcripts, default `reports`.

---

## Executed Examples & Real Outputs

### Integrated Core RTL Simulation (`tb_integrated_core`)
Executed via `iverilog` + `vvp` in WSL (`Ubuntu-24.04`):
```text
[PASS] ADDI x1, 10    : x1 = 0x0000000a (Expected 0x0000000a)
[PASS] ADDI x2, 20    : x2 = 0x00000014 (Expected 0x00000014)
[PASS] ADD x3, x1, x2 : x3 = 0x0000001e (Expected 0x0000001e)
[PASS] MUL x4 (10*20) : x4 = 0x000000c8 (Expected 0x000000c8)
[PASS] DIV x5 (200/10): x5 = 0x00000014 (Expected 0x00000014)
[PASS] DIV x6 (10 / 0): x6 = 0xffffffff (Expected 0xffffffff)
[PASS] Zbb CLZ x7     : x7 = 0x0000001c (Expected 0x0000001c)
[PASS] Zbb CPOP x8    : x8 = 0x00000002 (Expected 0x00000002)
[PASS] Zbb MAX x9     : x9 = 0x00000014 (Expected 0x00000014)
[PASS] Zbb MIN x10    : x10 = 0x0000000a (Expected 0x0000000a)
[PASS] Zbb ANDN x11   : x11 = 0x0000000a (Expected 0x0000000a)
[PASS] FADD.S 1.5+2.5 : x45 = 0x40800000 (Expected 0x40800000)
[PASS] FMUL.S 4.0*2.0 : x46 = 0x41000000 (Expected 0x41000000)
[PASS] D-Cache SW/LW  : x18 = 0x000000c8 (Expected 0x000000c8)
[PASS] BTB Taken Br   : x26 = 0x00000001 (Expected 0x00000001)
[PASS] CSR_CYCLE: Read 118 cycles (Monotonically active)
[PASS] CSR_INSTRET: Read 21 retired instructions
[PASS] CSR_HPMCOUNTER5: Read 99 stall cycles (Accurately captured math stalls)
[PASS] CSR_HPMCOUNTER7: Read 1 branch executions
*** ALL 19 INTEGRATION TESTS PASSED SUCCESSFULLY! ***
```

### Firmware UART Stream (`reports/requested_changes/uart_6032.log`)
Sample records produced by `tb_firmware` at `SW=0x6032` and validated by `tools/verify_requested_results.py`:
```text
CHECK,FCSR_RESET,00000000,00000000
...
CHECK,SELFTEST_FAILURES,00000000,00000000
CSV,00000000,00006032,3FE00000,3FE00000,00000009,0000000E,0000F67D,0000C77E,00000ECF,0000232A,0000C77E
...
CSV,00000063,00006032,3FB00000,40078D54,00000009,0000001C,00045CD8,0003B179,00000EE9,00006692,0003B179
RUN_STATS,00006032,0004653A,0003B8D9,00000000
PROFILE,REV8_WINDOW,00000001
PROFILE,DCACHE_MISS_PENALTY,00000009
PROFILE,DCACHE_HIT_SERVICE,00000001
PROFILE,FMUL_WINDOW,00000004
PROFILE,FDIV_WINDOW,0000000F
PROFILE,DIV_WINDOW,00000020
DEMO_COMPLETE
```

### Headless Dashboard Suite (`python tests/test_dashboard.py`)
```text
.............................
----------------------------------------------------------------------
Ran 29 tests in 0.004s

OK
```

---

## Design Decisions & Known Limitations

- **Clock gating for lossless UART tracing:** `uart_trace_transport` asserts `core_hold` on `BUFGCE` while serializing trace frames. Consequently, hardware `cycle` and `instret` CSRs measure active core cycles only and exclude UART transport pauses.
- **Scoped RV32F & rounding support:** `fpu_single_core` executes `fadd.s`, `fsub.s`, `fmul.s`, and `fdiv.s`; `execute_stage` implements `fcvt.s.w`, `fcvt.s.wu`, `fmv.w.x`, `fmv.x.w`, `fsgnj.s`, `fsgnjn.s`, and `fsgnjx.s`. `FMUL.S` and `FDIV.S` invoke `pack_rne`, which forces RNE rounding regardless of `frm`, and RV32F instructions such as `fsqrt.s`, `fmadd.s`, `fcvt.w.s`, and `feq.s`/`flt.s`/`fle.s` are not implemented (`illegal_inst_o = 1`, with no trap handler).
- **No hardware trap/exception handler:** `decode_stage` flags `illegal_inst_o`, and `csr_perf_counters` exposes counters (`0xC00`–`0xC0A`) plus `fflags`/`frm`/`fcsr` (`0x001`–`0x003`), but there is no `mtvec`/`mepc`/`mcause` trap pipeline.
- **No physical FPGA hardware validation in this environment:** Vivado synthesis, routing, timing closure on the post-audit RTL, and live Nexys A7 USB-UART execution have not been run in this session.
- **Single-channel UART bandwidth:** At 115200 baud (~11,520 B/s), enabling full verbose mode (`SW[12]=1`) over an entire 288k-cycle firmware run takes hours; normal demonstrations use the default 256-cycle boot window (`TRACE_WINDOW_CYCLES=256`).

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines on modifying RTL, rebuilding firmware, running the simulation and host verification suites, and documenting hardware vs. simulation evidence.
