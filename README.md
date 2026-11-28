# RISC-V RV32IMF + Zbb Pipelined Processor & Nexys A7 Telemetry SoC

A 5-stage pipelined RISC-V processor implementing **RV32IMF + Zicsr + Zbb**, complete with L1 instruction and data caches, branch target prediction, hardware performance counters, a Digilent **Nexys A7-100T** FPGA wrapper with clock-paused UART trace streaming, bare-metal avionics self-test firmware, and a Python telemetry and verification dashboard.

## Features

### Core Pipeline (5 Stages)
| Stage | Module | Description |
|---|---|---|
| **IF** | `fetch_stage.v` | PC next-address priority logic, 32-entry BTB query, `SW[9]` prediction bypass |
| **ID** | `decode_stage.v` | Instruction decoder, immediate generator, unified 6-bit banked register file (`x0..x31`, `f0..f31`) |
| **EX** | `execute_stage.v` | Forwarding muxes, branch/jump comparator, ALU+Zbb, RV32M, RV32F, and CSR reads |
| **MEM** | `memory_stage.v` | Store alignment/byte-strobe generation (`SB`/`SH`/`SW`), MMIO decode, L1 D-cache |
| **WB** | `writeback_stage.v` | Subword load sign/zero extension (`LB`/`LH`/`LW`/`LBU`/`LHU`), result mux, WB forwarding |

### Extensions & Microarchitecture
- **M-Extension (`integration/modules/arith/`):**
  - `multiplier_unit.v` — 1-cycle `MUL`, `MULH`, `MULHSU`, `MULHU` with runtime selection (`use_dsp_i`) between `multiplier_dsp.v` (Artix-7 DSP48E1) and `booth_radix4_multiplier.v` (Radix-4 Booth).
  - `divider_unit.v` — 32-cycle restoring `DIV`, `DIVU`, `REM`, `REMU` with 1-cycle bypass for divide-by-zero and signed overflow (`INT_MIN / -1`).
- **Bit Manipulation Extension (`alu_zbb.v`):**
  - Single-cycle RV32I ALU plus 18 Zbb instructions (`andn`, `orn`, `xnor`, `clz`, `ctz`, `cpop`, `min`, `minu`, `max`, `maxu`, `sext.b`, `sext.h`, `zext.h`, `rol`, `ror`, `rori`, `orc.b`, `rev8`).
- **Floating-Point Unit (`fpu_single_core.v` & `execute_stage.v`):**
  - Multi-cycle IEEE-754 single-precision `fadd.s`/`fsub.s` (5 cycles), `fmul.s` (4 cycles), and `fdiv.s` (15 cycles) with RNE rounding (`pack_rne`) and `NV`/`DZ`/`OF`/`UF`/`NX` flags, plus 1-cycle `fcvt.s.w`, `fcvt.s.wu`, `fmv.w.x`, `fmv.x.w`, and `fsgnj*`.
- **Caches & Bus Arbiter (`integration/modules/cache/`):**
  - 2 KiB direct-mapped L1 I-cache (`icache_controller.v`) and write-through / no-write-allocate L1 D-cache (`dcache_controller.v`) behind a D-priority `mem_bus_arbiter.v`, with runtime bypass (`SW[13]=0`) enforcing a deterministic 9-stall + 1-service-cycle latency.
- **Branch Prediction (`btb_branch_pred.v`):**
  - 32-entry direct-mapped BTB in IF with EX-stage resolution and `SW[9]` prediction bypass (`bp_bypass_i`) keeping EX recovery and training active for cycle/IPC comparisons.
- **Hazard Handling & Performance CSRs (`hazard_unit.v`, `id_ex_reg.v`, `csr_perf_counters.v`):**
  - `EX/MEM` and `MEM/WB` RAW forwarding across 6-bit register IDs, 1-cycle load-use interlock, multi-cycle math/cache stalls, held-EX WB snooping, misprediction flushes, and 64-bit hardware performance/FP CSRs (`0x001`–`0x003`, `0xC00`–`0xC0A`).

### FPGA SoC, Firmware & Host Dashboard
- **Nexys A7 SoC (`board/`):** `MMCME2_BASE` (`50`/`40`/`31.25`/`25` MHz), glitch-free `BUFGCE` `core_clk` gating, 64 KiB unified BRAM (`avionics_demo.mem`), 8-digit 7-segment display (`IF PC` or MMIO override), 20 ms pulse-stretched event LEDs, and lossless clock-paused 115200 8N1 UART trace transport (`uart_trace_transport.v`).
- **Bare-Metal Firmware (`firmware/`):** Runs 57 startup architectural self-checks (`CHECK`), 100 telemetry packets (`CSV`) across 4 switch modes (`0x2032`, `0x6032`, `0xA032`, `0xE001`–`0xE00B`), and 6 `.balign 16` profiler latency windows (`PROFILE`).
- **Verification Dashboard (`dashboard.py`):** CustomTkinter/Matplotlib serial monitor featuring a bit-exact `HostGoldenModel` reference, RV32IMF+Zbb disassembler, live trace view (`CC 0..255`), cache/IPC gauges, and `SW[9]` prediction ON vs. BYPASS comparisons.

## Repository Structure

```text
.
├── avionics_demo.mem                 # 64 KiB little-endian hex BRAM initialization image
├── dashboard.py                      # Host UART telemetry visualizer & golden-model verifier
├── requirements.txt                  # Python dependencies (customtkinter, pyserial, matplotlib)
├── CONTRIBUTING.md                   # Development conventions, firmware rebuild, and test notes
│
├── integration/
│   ├── modules/                      # Synthesizable RV32IMF+Zbb processor RTL
│   │   ├── core/                     # rv32imf_core wrapper & 5-stage pipeline_5stage
│   │   ├── stages/                   # fetch, decode (+regfile), execute, memory, writeback
│   │   ├── registers/                # if_id_reg, id_ex_reg (WB snoop), ex_mem_reg, mem_wb_reg
│   │   ├── hazard/                   # Forwarding, load-use/math/cache interlocks, flushes
│   │   ├── branch/                   # 32-entry BTB predictor
│   │   ├── cache/                    # 2 KiB L1 I-cache, L1 D-cache, mem_bus_arbiter
│   │   ├── arith/                    # alu_zbb, DSP/Booth multipliers, divider, FPU
│   │   └── csr/                      # csr_perf_counters and opcode.vh definitions
│   └── testbench/                    # Full-core integration testbench (tb_integrated_core.v)
│
├── board/                            # Digilent Nexys A7-100T SoC top, I/O, UART, XDC, Vivado Tcl
│   ├── nexys_a7_top.v
│   ├── nexys_a7_io_controller.v
│   ├── uart_trace_transport.v
│   ├── uart_tx.v
│   ├── nexys_a7.xdc
│   ├── Nexys-A7-100T-Master.xdc
│   └── build_vivado.tcl
│
├── firmware/                         # Bare-metal RISC-V workload (startup, linker, C, Makefile)
│   ├── avionics_demo.c
│   ├── start.S
│   ├── link.ld
│   └── Makefile
│
├── tests/                            # Directed RTL/board testbenches, FPU vectors, Python verifiers
├── tools/                            # Simulation runners, Yosys checks, ALU generator, packager
├── docs/                             # Architecture guides, specifications, and feature documentation
│   └── features/                     # Deep module docs (ALU+Zbb, RV32M, RV32F, UART, dashboard)
└── reports/                          # Design review notes (simulation .vvp/.log files generated here)
```

## Pipeline Architecture

```text
               ┌───────────────┐         ┌───────────────┐
               │   L1 I-Cache  │         │    32-Entry   │
               │   (2 KiB)     │         │      BTB      │
               └───────┬───────┘         └───────┬───────┘
                       ▼                         ▼
  ┌───────┐    ┌────────────┐    ┌────────────┐    ┌──────────┐    ┌───────────┐
  │  IF   │───▶│     ID     │───▶│     EX     │───▶│   MEM    │───▶│    WB     │
  │ Fetch │    │Decode+RegF │    │ALU/Zbb/M/  │    │ D-Cache  │    │ Writeback │
  │       │    │ (x0-x31,   │    │ FPU / CSR  │    │  / MMIO  │    │           │
  │       │    │  f0-f31)   │    │            │    │  (2 KiB) │    │           │
  └───────┘    └────────────┘    └────────────┘    └──────────┘    └───────────┘
      ▲              │                  │                │               │
      │              ▼                  ▼                ▼               │
      │        ┌───────────┐      ┌───────────┐    ┌───────────┐         │
      │        │Hazard Unit│─────▶│Forwarding │    │  Memory   │         │
      │        │Stall/Flush│      │  Muxes    │    │Bus Arbiter│         │
      │        └───────────┘      └───────────┘    └─────┬─────┘         │
      │                                 │                ▼               ▼
      │                                 │         [64 KiB BRAM]   [WB Snoop / Feed]
      └──────────────[Branch Mispredict Redirect & BTB Update]───────────┘
```

## Subsystem & Feature Documentation

| Subsystem / Feature | Summary | Documentation |
|---|---|---|
| Processor Core Top | `rv32imf_core` and `pipeline_5stage` interconnect & trace snooping | [integration/modules/core/README.md](integration/modules/core/README.md) |
| Pipeline Stages | Fetch, decode/regfile, execute mux, store alignment, load extension | [integration/modules/stages/README.md](integration/modules/stages/README.md) |
| Pipeline Registers | Stall/flush boundary registers and held-EX WB snooping | [integration/modules/registers/README.md](integration/modules/registers/README.md) |
| Hazard & Forwarding Unit | RAW forwarding, load-use/math/cache interlocks, flush hierarchy | [integration/modules/hazard/README.md](integration/modules/hazard/README.md) |
| Branch Target Buffer | 32-entry BTB in IF with EX resolution and `SW[9]` bypass | [integration/modules/branch/README.md](integration/modules/branch/README.md) |
| L1 Caches & Arbiter | 2 KiB I/D-caches (9-stall bypass contract) and D-priority arbiter | [integration/modules/cache/README.md](integration/modules/cache/README.md) |
| CSR & Opcode Map | 64-bit performance/cache/branch CSRs, `fflags`/`frm`/`fcsr`, encodings | [integration/modules/csr/README.md](integration/modules/csr/README.md) |
| RV32I ALU + Zbb | Combinational base integer ALU and 18 single-cycle Zbb ops | [docs/features/alu-zbb/README.md](docs/features/alu-zbb/README.md) |
| RV32M Mul & Div | Runtime-selectable DSP/Booth multiplier and 32-cycle restoring divider | [docs/features/rv32m-muldiv/README.md](docs/features/rv32m-muldiv/README.md) |
| RV32F Single-Precision FPU | Multi-cycle IEEE-754 FPU (`pack_rne`, flags) and EX FP glue ops | [docs/features/rv32f-fpu/README.md](docs/features/rv32f-fpu/README.md) |
| Nexys A7 SoC Wrapper | MMCM clocks, `BUFGCE` gating, 64 KiB BRAM, MMIO, 7-seg/LEDs, XDC, Tcl | [board/README.md](board/README.md) |
| UART Trace Transport | Line-atomic clock-paused 115200 8N1 cycle snapshot & firmware UART | [docs/features/uart-trace-transport/README.md](docs/features/uart-trace-transport/README.md) |
| Bare-Metal Firmware | Startup code, linker script, 57 checks, EMA workload, 6 profiler windows | [firmware/README.md](firmware/README.md) |
| Verification Dashboard | Python GUI console, `HostGoldenModel`, disassembly, `SW[9]` comparison | [docs/features/dashboard/README.md](docs/features/dashboard/README.md) |
| Testbenches & Verifiers | 18 RTL/board benches, 2,784 FPU vectors, Python transcript checkers | [tests/README.md](tests/README.md) |
| Build & Runner Scripts | Simulation orchestration, vector generators, Yosys checks, packager | [tools/README.md](tools/README.md) |

Additional project references in `docs/`:
- [Processor Architecture Audit & Viva Guide](docs/Processor_Architecture_Audit_and_Viva_Guide.md) ([PDF](docs/Processor_Architecture_Audit_and_Viva_Guide.pdf))
- [Demo Start Guide](docs/DEMO_START_HERE.md), [Requested Changes](docs/REQUESTED_CHANGES.md), [Quick Start](docs/QUICK_START.txt), and [Master Specification](docs/MASTER_SPEC.md)

## Target Hardware

- **FPGA Board**: Digilent Nexys A7-100T (Xilinx Artix-7 `xc7a100tcsg324-1`)
- **Tool**: AMD/Xilinx Vivado (uses `board/nexys_a7.xdc`, pin `D4` `UART_TXD_IN`)

## Getting Started

### Prerequisites
- **AMD/Xilinx Vivado**: Synthesis, implementation, timing closure review, and FPGA programming.
- **Python 3.10+** with Tk (`tkinter`) and [requirements.txt](requirements.txt) (`customtkinter`, `pyserial`, `matplotlib`).
- **Icarus Verilog (`iverilog`, `vvp`)**: RTL and board/UART simulation.
- **RISC-V Bare-Metal GCC & GNU Make** *(optional, prebuilt `avionics_demo.mem` included)*: `riscv64-unknown-elf-gcc` (or `riscv32-unknown-elf-gcc` via `CROSS=`) supporting `-march=rv32imf_zicsr_zbb -mabi=ilp32f`.

### Quick Start

1. **Install Python dependencies**:
   ```sh
   python -m pip install -r requirements.txt
   ```

2. **Run simulation & host verification suites**:
   ```sh
   python tests/test_dashboard.py
   python tools/run_tests.py
   python tools/run_board_tests.py
   python tests/verify_board_transcript.py
   python tests/run_modes.py vvp 2032 2232 6032 6232
   ```

3. **Rebuild firmware** *(optional)*:
   ```sh
   make -B -C firmware
   ```

4. **Synthesize & implement in Vivado** (`build_vivado.tcl` creates `build/vivado_<freq>mhz/avionics.xpr`, routes design, and enforces zero negative slack before manual bitstream generation):
   ```sh
   vivado -mode batch -source board/build_vivado.tcl -tclargs 50
   # Supported clock frequencies (MHz): 50, 40, 31.25, 25
   vivado -mode batch -source board/build_vivado.tcl -tclargs 40
   ```

5. **Launch the live dashboard**:
   ```sh
   python dashboard.py
   ```
   Select the Nexys A7 COM port (`115200` baud, `8N1`), hold physical `CPU_RESETN`, click **Reset / Clear Run**, and release reset once connected.

## Switch Controls (`SW[15:0]`) & Configuration

| Switch(es) | Value / Setting | Function |
|---|---|---|
| `SW[15:14]` | `00` (`0x2032`) | **Mode 0 — Flight EMA:** 100-packet `rev8`, clamp, `cpop`, and FPU EMA (`alpha = SW[7:0]/255`) |
| `SW[15:14]` | `01` (`0x6032`) | **Mode 1 — Profiler:** Captures 6 isolated latency windows (`REV8`, D-hit/miss, `FMUL`, `FDIV`, `DIV`) |
| `SW[15:14]` | `10` (`0xA032`) | **Mode 2 — Stress:** Conflicting 2 KiB direct-mapped D-cache accesses alongside EMA |
| `SW[15:14]` | `11` (`0xE001`–`0xE00B`) | **Mode 3 — Diagnostic:** Exercises IEEE-754 (`±Inf`, `NaN`, `-0.0`, RNE), `RV32M`, and `Zbb` edge vectors |
| `SW[13]` | `1` / `0` | `1` = caches enabled; `0` = L1 I/D-caches bypassed (9 stall + 1 service cycle per access) |
| `SW[12]` | `1` / `0` | `1` = verbose trace (every active cycle over UART); `0` = cycles `0..255` + FP snapshots |
| `SW[11]` | `1` / `0` | `1` = 10 Hz slow-stepped core clock; `0` = full core clock |
| `SW[10]` | `1` / `0` | `1` = 7-segment display shows firmware `MMIO_SEG7_OVRD`; `0` = live `IF PC` |
| `SW[9]` | `1` / `0` | `1` = bypass BTB prediction (`PC+4`, EX recovery/training active); `0` = BTB prediction enabled |
| `SW[8]` | — | Reserved |
| `SW[7:0]` | `0x00`–`0xFF` | Flight EMA weight `alpha = seed / 255.0` or Diagnostic vector selector |

**Build / Runner Variables:** `SYSTEM_CLOCK_HZ` (`build_vivado.tcl -tclargs <50|40|31.25|25>`), `CROSS` (`firmware/Makefile`), `IVERILOG`/`VVP`/`IVERILOG_BASE` (`tools/run_*.py`), `REPORT_PREFIX` (`tests/run_modes.py`).

## Design Notes & Scope

- **Active-cycle counters under UART backpressure:** `uart_trace_transport` pauses `core_clk` via `BUFGCE` while serializing trace frames, so `cycle` and `instret` CSRs measure active core execution cycles only.
- **Scoped RV32F instruction & rounding support:** Implements `fadd.s`, `fsub.s`, `fmul.s`, `fdiv.s`, `fcvt.s.w[u]`, `fmv.w.x`, `fmv.x.w`, and `fsgnj*`. `FMUL.S` and `FDIV.S` use `pack_rne` (RNE rounding); `fsqrt.s`, `fmadd.s`, `fcvt.w.s`, and `feq.s`/`flt.s`/`fle.s` raise `illegal_inst_o`.
- **No machine trap pipeline:** `decode_stage` flags `illegal_inst_o` and `csr_perf_counters` exposes counters (`0xC00`–`0xC0A`) plus FP CSRs (`0x001`–`0x003`), without `mtvec`/`mepc`/`mcause` trap handling.

## Development Notes

See [CONTRIBUTING.md](CONTRIBUTING.md) for formatting conventions, RTL/firmware build coherence, and test commands.
