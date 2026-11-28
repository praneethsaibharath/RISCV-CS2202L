# Bare-Metal Avionics Telemetry & Self-Test Firmware (`firmware/`)

Return to [Root README](../README.md).

## 1. Purpose and Problem Solved

`firmware/` contains the standalone bare-metal RISC-V workload (`RV32IMF + Zicsr + Zbb`, `ilp32f` ABI) executed by `rv32imf_core` from the 64 KiB block RAM image [avionics_demo.mem](../avionics_demo.mem). It validates processor correctness at every reset via 57 hardware self-checks, exercises Zbb and IEEE-754 FPU arithmetic over 100 deterministic sensor-like packets across 4 live switch modes, and measures isolated micro-architectural cycle latencies.

## 2. Internal Flow (Step by Step)

1. **Startup ([start.S](start.S), [link.ld](link.ld)):**
   - Placed at `0x0000_0000` (`.text.start`), initializes `gp` (`__global_pointer$`) and `sp` (`__stack_top = 0x00010000`), zeroes `.bss`, and calls `main()`.
2. **Architectural Self-Test (`architectural_selftest()` in [avionics_demo.c](avionics_demo.c)):**
   - Runs before packet 0 in every mode, emitting **57 `CHECK,<name>,<actual>,<expected>`** lines covering:
     - `FCSR_RESET` (`fcsr == 0`)
     - Pipeline hazards (`LW_ADD_INTERLOCK`, `LW_SW_INTERLOCK`, `FLW_FMUL_F0` on writable `f0`)
     - RV32M (`MUL`, `MULH`, `MULHSU`, `MULHU`, `DIV_ZERO`, `DIVU_ZERO`, `REM_ZERO`, `REMU_ZERO`, `DIV_OVERFLOW`, `REM_OVERFLOW`)
     - Zbb (`REV8`, `CPOP_ZERO`, `CPOP_ONES`, `CLZ_ZERO`, `CTZ_ZERO`, `MAX_SIGNED`, `MAX_UNSIGNED`)
     - IEEE-754 FPU results & `fflags` (`POS_INF`, `NEG_INF`, `NAN_DIV`, `NAN_SUB`, `NAN_MUL`, `NEG_ZERO`, `TIE_EVEN`, `TIE_ODD`, `SUBNORMAL_EXACT`, `SUBNORMAL_INEXACT`, `SUBNORMAL_ADD`, `OVERFLOW` — 24 checks)
     - Caches, BTB & CSRs (`CACHE_SPATIAL_DATA`, `CACHE_SPATIAL_MISSES` = `1` cached / `4` bypassed, `CACHE_CONFLICT_DATA`, `LOOP_100_EXIT`, `BTB_MISPREDICT_OBSERVED`, `ICACHE_HIT_OBSERVED`, `DCACHE_HIT_OBSERVED`, `ICACHE_MISS_OBSERVED`, `CSR_CYCLE_ACTIVE`, `CSR_INSTRET_ACTIVE`, `CSR_STALL_ACTIVE`, `SELFTEST_FAILURES`)
3. **100-Packet Workload Loop (`iter = 0..99`):**
   - Polls `MMIO_SWITCHES` (`0x80000000`) on each iteration (flagging `run_config_changed = 1` if switches differ from `sw_initial`).
   - **Mode `3` (`SW[15:14] == 2'b11`):** Executes diagnostic corner-case vectors (`0x01`..`0x0B`), computes `ZBB_CPOP`, passes bit pattern directly into `ema_filtered`.
   - **Modes `0`/`1`/`2`:** Reads Big-Endian packet from `telemetry_network_buffer[iter]`, runs `ZBB_REV8`, clamps signed `< 0` via `ZBB_MAX`, computes `ZBB_CPOP`, updates EMA (`ema = alpha*x + (1-alpha)*ema` with `alpha = seed/255.0f`), and computes `hw_divu(iter + 100, 7)`.
   - **Mode `2` (`0xA032`):** Runs 16 conflicting stores/loads alternating across 2048-byte aligned indices (`thrash[0]` and `thrash[512]`) and XORs into `int_div_out`.
   - **Mode `1` (`0x6032`):** Once per run (`!profile_done`), measures 6 `.balign 16` assembly windows subtracting back-to-back `csrr cycle` baseline overhead (`csr_overhead`).
   - Updates `MMIO_SEG7_OVRD` (`0x80000008`), reads CSRs (`cycle`, `instret`, `0xC03` D-misses, `0xC05` stalls, `0xC08` `last_wb`), and sends an 11-field hex `CSV` line via `MMIO_UART_TX` (`0x80000004`).
4. **End-of-Run Reporting:**
   - Samples `total_cycles` / `total_instret`, emits `RUN_STATS,<sw_initial>,<cycles>,<instret>,<changed>`, emits the 6 buffered `PROFILE` lines (if Mode `1` ran), prints `DEMO_COMPLETE\n`, waits for UART idle, and writes `MMIO_STATUS_LED = 1`.

## 3. Key Algorithms & Compiler Constraints

- **`-ffp-contract=off` and `-fno-fast-math` ([Makefile](Makefile)):** Prevents GCC from fusing `fp_mul` + `fp_add` into unimplemented `FMADD.S` instructions or reordering IEEE-754 NaN/signed-zero arithmetic.
- **`.balign 16` Profiler Windows (`avionics_demo.c` lines 329–342):** Aligns each measurement block to a 16-byte I-cache line boundary so I-cache misses do not skew `REV8`, D-cache hit/miss, `FMUL.S`, `FDIV.S`, and `DIV` cycle counts.

## 4. Key Files

| File | Role |
|---|---|
| [start.S](start.S) | Bare-metal `_start`: sets `gp`, `sp`, zeroes `.bss`, jumps to `main` |
| [link.ld](link.ld) | Linker script: 64 KiB `RAM` at `0x0`, stack at `0x10000`, `>= 4 KiB` stack guard assertion |
| [avionics_demo.c](avionics_demo.c) | 57 self-tests, 4-mode workload, MMIO UART driver, 6-window latency profiler |
| [Makefile](Makefile) | Builds `.elf`, `.bin`, `.dis`, and root `../avionics_demo.mem` |
| `avionics_demo.{elf,bin,dis}` | Prebuilt binary artifacts matching current source (retained for environments without RISC-V GCC) |

## 5. Inputs and Outputs

- **MMIO Inputs:** `0x80000000` (`SW[15:0]`), `0x80000004[31]` (`uart_tx_busy`).
- **UART Outputs:** `CHECK,...`, `CSV,...` (11 8-hex-digit fields), `RUN_STATS,...`, `PROFILE,...`, `DEMO_COMPLETE`.
- **MMIO Outputs:** `0x80000004[7:0]` (UART byte), `0x80000008` (7-seg override), `0x8000000C` (`LED[0]`).

## 6. Dependencies & Interactions

- Uses [tools/bin_to_mem.py](../tools/bin_to_mem.py) to convert `avionics_demo.bin` into little-endian 32-bit hex words padded to 64 KiB in [avionics_demo.mem](../avionics_demo.mem).
- Output protocol is parsed and checked by [dashboard.py](../dashboard.py), [tests/run_modes.py](../tests/run_modes.py), and [tests/tb_firmware.v](../tests/tb_firmware.v).

## 7. Build, Run, and Test

- **Rebuild firmware:**
  ```sh
  make -B -C firmware
  # Optional prefix override:
  make -B -C firmware CROSS=riscv32-unknown-elf-
  ```
- **Simulate `avionics_demo.mem` in profiler mode (`0x6032`) and check profiler records:**
  ```sh
  python tools/run_tests.py
  vvp reports/firmware.vvp +SW=6032 +LOG=reports/uart_6032.log
  python tests/check_profiles.py reports/uart_6032.log
  ```

## 8. UART Record Protocol

In profiler mode (`0x6032`), `avionics_demo.c` emits records in strict sequence:
- **57 `CHECK,<name>,<actual>,<declared>` lines** concluding with `CHECK,SELFTEST_FAILURES,00000000,00000000`
- **100 `CSV` packets** (`00000000`..`00000063`), each with 11 fixed-width 8-hex-digit fields
- **`RUN_STATS,<sw_initial>,<cycles>,<instret>,<changed>`**
- **6 `PROFILE,<window>,<cycles>` records:** `REV8_WINDOW` (`1`), `DCACHE_MISS_PENALTY` (`9`), `DCACHE_HIT_SERVICE` (`1`), `FMUL_WINDOW` (`4`), `FDIV_WINDOW` (`15`), `DIV_WINDOW` (`32`)
- **`DEMO_COMPLETE`**

## 9. Design Decisions & Trade-Offs

- **Freestanding polling UART without `printf`:** Keeps the entire ELF/binary compact (`5,040` bytes `.bin`) so code, `.rodata`, `.data`, `.bss`, and 4 KiB+ stack fit easily inside 64 KiB BRAM.
- **No floating-point `DIV` on `0` in Flight Mode:** Uses `alpha = seed / 255.0f` and tests divide-by-zero cleanly inside Diagnostic Mode `0xE001..0xE003` and startup self-tests.

## 10. Known Limitations & Edge Cases

- `avionics_demo.mem` must be regenerated and Vivado re-run whenever `avionics_demo.c` or `start.S` changes.
- Rebuilding requires a RISC-V GCC toolchain with `-march=rv32imf_zicsr_zbb -mabi=ilp32f` support (`-ffp-contract=off`); changing optimization level from `-O1` could emit unsupported RV32F instructions if not checked via `avionics_demo.dis`.
- Changing switches mid-run marks `RUN_STATS` `changed = 1`, which causes `dashboard.py` to exclude that run from `SW[9]` A/B comparison history.
