# RISC-V Pipelined Processor & FPGA Telemetry SoC

A 32-bit, five-stage RISC-V processor with RV32I/M, selected single-precision RV32F operations, Zbb bit manipulation and CSR-based performance monitoring. The system integrates a Nexys A7-100T FPGA wrapper, bare-metal avionics demo firmware and a Python telemetry dashboard.

**Stack:** Verilog · RISC-V Assembly · C · Python · Vivado · Icarus Verilog · Yosys

## Highlights

- Five-stage pipeline with RAW forwarding, load-use interlocks, multi-cycle stalls and branch misprediction recovery.
- Separate 2 KiB direct-mapped instruction and data caches, with write-through/no-write-allocate data caching and a shared memory arbiter.
- 32-entry branch target buffer (BTB) with runtime prediction bypass for controlled performance comparisons.
- Selectable radix-4 Booth/DSP multiplication, restoring integer division, single-precision floating-point arithmetic and 18 Zbb operations.
- 64-bit performance counters, 64 KiB unified BRAM, memory-mapped I/O and clock-paused UART execution tracing.
- Bare-metal firmware with 57 architectural self-checks, 100 telemetry packets and six profiler latency windows; independent host-side result verification.

## Architecture

```mermaid
flowchart TD
    RAM["64 KiB unified BRAM"]
    BUS["Memory bus arbiter"]
    IC["2 KiB I-cache"]
    DC["2 KiB D-cache"]
    RAM <--> BUS
    BUS <--> IC
    BUS <--> DC
    IC --> IF["IF: Fetch / BTB"]
    IF --> ID["ID: Decode / Register file"]
    ID --> EX["EX: ALU / M / FPU / CSR"]
    EX --> MEM["MEM: Load / Store"]
    MEM --> WB["WB: Writeback"]
    MEM <--> DC
    WB -. Forwarding .-> EX
    EX -. Branch recovery .-> IF
    H["Hazard control"] -. Stall / Flush .-> IF
    H -. Stall / Flush .-> ID
    H -. Stall / Flush .-> EX
    MEM --> IO["MMIO / UART trace transport"]
    IO --> GUI["Python telemetry dashboard"]
```

The processor executes a bare-metal firmware image from BRAM. The FPGA wrapper exposes execution events, performance counters and firmware telemetry through UART; the Python dashboard disassembles trace records and checks results against an independent reference model.

## Performance & verification

Recorded flight-workload simulation results ([validation report](reports/requested_changes/VALIDATION.md)):

| Metric | Prediction bypassed | Prediction enabled |
|---|---:|---:|
| Active processor cycles | 353,185 | 287,423 |
| Retired instructions | 243,649 | 243,649 |
| IPC | 0.689862 | 0.847702 |

**18.62% fewer active cycles** with branch prediction enabled (approximately 1.229× cycle-based speedup).

| Operation | Recorded cycles |
|---|---:|
| REV8 / D-cache hit service | 1 |
| Floating-point multiply | 4 |
| D-cache miss penalty | 9 |
| Floating-point divide | 15 |
| Integer divide | 32 |

Existing reports record 14 RTL regression testbenches, 29 dashboard tests, 2,784 differential FPU vectors and 20,000 randomized packer-equivalence comparisons. See [validation](reports/requested_changes/VALIDATION.md) and [timing optimization](reports/TIMING_OPTIMIZATION.md) for scope and methodology.

These are reported functional simulation results, not physical FPGA measurements. Active-cycle counts exclude UART clock-gating pauses. Timing closure and physical hardware verification of the latest revision remain unverified in the included reports.

## Quick start

Prerequisites: Python 3.10+ with Tk, Icarus Verilog (`iverilog` and `vvp`). Run the following commands from the repository root.

**1. Clone and install dependencies**

```sh
git clone https://github.com/praneethsaibharath/RISCV-CS2202L.git
cd RISCV-CS2202L
python -m pip install -r requirements.txt
```

**2. Run RTL and dashboard regression tests**

```sh
python tools/run_tests.py
```

**3. Reproduce the branch prediction comparison**

```sh
python tools/run_requested_validation.py
```

This runs the board/UART profiler with prediction enabled and bypassed, checks telemetry and prints cycle and IPC comparisons.

**4. Run additional firmware and board verification (optional)**

```sh
python tests/run_modes.py
python tests/verify_transcripts.py
python tools/run_board_tests.py
python tests/verify_board_transcript.py
```

**5. Launch the dashboard**

```sh
python dashboard.py
```

For live operation, connect the Nexys A7 serial port (115200 baud, 8N1). Hold the board reset, select the port, clear the dashboard run and release reset after connecting.

## FPGA and firmware

Target: Digilent Nexys A7-100T (Artix-7, `xc7a100tcsg324-1`). The prebuilt firmware image is included, so rebuilding is optional.

To rebuild with a RISC-V bare-metal GCC toolchain and GNU Make:

```sh
make -B -C firmware
```

To synthesize and route using Vivado:

```sh
vivado -mode batch -source board/build_vivado.tcl -tclargs 50
```

Supported clock settings: 50, 40, 31.25 and 25 MHz. Inspect setup/hold timing and DRC reports before generating a bitstream or programming the board. See the [board guide](board/README.md) for hardware setup and switch controls.

## Repository structure

```text
.
├── rtl/
│   ├── core/          # Processor integration and pipeline
│   ├── stages/        # IF, ID, EX, MEM and WB
│   ├── registers/     # Pipeline registers
│   ├── arith/         # ALU, multiplier, divider and FPU
│   ├── branch/        # Branch target buffer
│   ├── cache/         # L1 caches and memory arbiter
│   ├── hazard/        # Forwarding, stalls and flushes
│   └── csr/           # Performance counters and opcodes
├── board/             # FPGA wrapper, UART, XDC and Vivado Tcl
├── firmware/          # C/assembly firmware and build files
├── tests/             # RTL testbenches and host verification
├── tools/             # Build, simulation and validation scripts
├── docs/              # Architecture and feature documentation
├── reports/           # Existing validation and timing reports
├── dashboard.py       # Python telemetry and verification GUI
├── avionics_demo.mem  # Prebuilt BRAM initialization image
└── requirements.txt   # Python dependencies
```

## Documentation

| Topic | Reference |
|---|---|
| Architecture and design specification | [Master specification](docs/MASTER_SPEC.md) · [Architecture and viva guide (PDF)](docs/Processor_Architecture_Audit_and_Viva_Guide.pdf) · [Core](rtl/core/README.md) |
| Pipeline and hazards | [Stages](rtl/stages/README.md) · [Registers](rtl/registers/README.md) · [Hazards](rtl/hazard/README.md) |
| Memory and prediction | [Caches](rtl/cache/README.md) · [BTB](rtl/branch/README.md) · [CSRs](rtl/csr/README.md) |
| Arithmetic | [ALU/Zbb](docs/features/alu-zbb/README.md) · [RV32M](docs/features/rv32m-muldiv/README.md) · [RV32F](docs/features/rv32f-fpu/README.md) |
| Board and telemetry | [Board](board/README.md) · [Firmware](firmware/README.md) · [UART](docs/features/uart-trace-transport/README.md) · [Dashboard](docs/features/dashboard/README.md) |
| Testing and usage | [Tests](tests/README.md) · [Tools](tools/README.md) · [Demo guide](docs/DEMO_START_HERE.md) · [Quick start](docs/QUICK_START.txt) · [Contributing](CONTRIBUTING.md) |

## Design scope

This is an academic processor and FPGA SoC project, not a fully ISA-compliant or safety-certified avionics platform. Floating-point support includes FADD.S, FSUB.S, FMUL.S, FDIV.S, FCVT.S.W/WU, FMV.W.X, FMV.X.W and FSGNJ variants; full RV32F instruction and rounding-mode coverage is not claimed. The decoder exposes an illegal-instruction indicator, but the processor does not implement a machine-mode trap pipeline.
