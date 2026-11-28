# Build, Validation, and Packaging Utilities (`tools/`)

Return to [Root README](../README.md).

## 1. Purpose and Problem Solved

`tools/` groups the automation utilities that convert compiled firmware binaries into Verilog memory images, orchestrate directed RTL, board, and timing simulation suites, validate latest-revision logs, generate randomized ALU audit vectors, run Yosys structural checks, package releases, and render offline simulation preview videos.

## 2. Internal Flow (Step by Step)

1. **Firmware Conversion (`bin_to_mem.py`):** Invoked by [firmware/Makefile](../firmware/Makefile) to pad `firmware/avionics_demo.bin` to `65,536` bytes and emit 16,384 32-bit little-endian hex words to [avionics_demo.mem](../avionics_demo.mem).
2. **Test Vector Generation (`generate_alu_audit.py`):** Deterministically emits 1,920 self-checking stimulus lines (`80` seeded random pairs x `24` ALU/Zbb operations) into [tests/tb_alu_audit.v](../tests/tb_alu_audit.v).
3. **Simulation Orchestration (`run_tests.py`, `run_board_tests.py`, `run_requested_validation.py`, `run_timing_validation.py`):** Compiles Verilog sources with `iverilog -g2012 -Iintegration/modules/csr`, runs `vvp`, writes `.vvp`/`.log` artifacts under `reports/`, and feeds transcripts into `DashboardTest().model()` (`dashboard.py`) and `tests/check_profiles.py`.
4. **Offline Validation & Packaging (`verify_requested_results.py`, `package.py`):** Re-checks generated `reports/requested_changes/` logs against `HostGoldenModel`, or hashes project files into `MANIFEST_SHA256.json` and builds a CRC-checked ZIP archive.

## 3. Key Algorithms & Data Structures

- **Deterministic Seeded Audit Generation (`generate_alu_audit.py`):** Uses `random.Random(42)` and Python arbitrary-precision masking (`(1<<32)-1`, signed 2's-complement conversion) to cover all 18 Zbb instructions plus `add`, `sub`, `sra`, `srai`, `srl`, and `slt`.
- **SHA-256 Release Manifest (`package.py`):** Walks `root.rglob('*')` excluding `__pycache__`, `.vvp`, `.pyc`, `MANIFEST_SHA256.json`, and the target ZIP, records SHA-256 digests, writes the ZIP, and validates archive CRC via `ZipFile.testzip()`.

## 4. Key Files & Script Inventory

| Utility | Responsibility |
|---|---|
| [run_tests.py](run_tests.py) | Compiles & runs 14 directed RTL testbenches, runs `tests/test_dashboard.py`, elaborates `nexys_a7_top`, compiles `reports/firmware.vvp` |
| [run_board_tests.py](run_board_tests.py) | Compiles & runs `tb_board_verbose` (`SW=3032`) and `tb_board_full` (`SW=2032`) |
| [run_requested_validation.py](run_requested_validation.py) | Compiles `tb_board_full`, simulates `0x6032` & `0x6232` (`--reuse` skips rerun), checks 100 packets, 57 checks, 256 `IF PC` trace rows, 6 timing windows, and `SW[9]` IPC gain |
| [verify_requested_results.py](verify_requested_results.py) | Validates 10 `reports/requested_changes/` UART logs through `DashboardTest().model()` |
| [run_timing_validation.py](run_timing_validation.py) | Runs `tb_board_full` concurrently at `SYS_HZ=50000000` and `40000000` via `ThreadPoolExecutor(max_workers=2)` |
| [bin_to_mem.py](bin_to_mem.py) | Converts binary firmware image (`<= 64 KiB`) into 32-bit hex words for `$readmemh` |
| [generate_alu_audit.py](generate_alu_audit.py) | Regenerates [tests/tb_alu_audit.v](../tests/tb_alu_audit.v) (`1,920` vectors) |
| [check_core.ys](check_core.ys) | Yosys `hierarchy -check -top rv32imf_core`, `proc`, `check`, `stat` |
| [check_trace.ys](check_trace.ys) | Yosys `hierarchy -check -top uart_trace_transport`, `proc`, `check`, `stat` |
| [package.py](package.py) | Builds `MANIFEST_SHA256.json` and a release ZIP archive |
| [render_dashboard_preview.py](render_dashboard_preview.py) | Renders 100 frames from `reports/board_full_uart.log` using Pillow + `ffmpeg` |

## 5. Inputs, Outputs & Environment Variables

- **Environment Variables:** `IVERILOG` (default `'iverilog'`), `VVP` (default `'vvp'`), `IVERILOG_BASE` (optional `-B` flag).
- **`bin_to_mem.py`:** `<input.bin>` -> `<output.mem>` (errors if `len(bin) > 65536`).
- **`package.py`:** optional `[output.zip]` (default `../processor_demo_verified.zip`); updates `MANIFEST_SHA256.json`.
- **`run_requested_validation.py`:** optional `--reuse` flag to re-verify existing `reports/requested_changes/board_*_uart.log` without re-simulating.

## 6. Dependencies & Interactions

- All scripts resolve `root = Path(__file__).resolve().parents[1]` and expect execution with repository paths under `integration/`, `board/`, `tests/`, `reports/`, and `dashboard.py`.
- `verify_requested_results.py`, `run_requested_validation.py`, and `run_timing_validation.py` load [tests/test_dashboard.py](../tests/test_dashboard.py) (which imports `dashboard.py` and its Python dependencies).

## 7. Build, Run, and Test Independently

```sh
# Run all 14 directed RTL benches, dashboard unit tests, board elaboration, and firmware compile
python tools/run_tests.py

# Run Nexys A7 top-level UART/clock-gate simulations
python tools/run_board_tests.py

# Validate SW=0x6032 vs 0x6232 profiler board runs and SW[9] IPC comparison
python tools/run_requested_validation.py

# Check runtime-generated requested_changes UART transcripts against HostGoldenModel
python tools/verify_requested_results.py

# Run concurrent 50 MHz and 40 MHz board timing simulations
python tools/run_timing_validation.py
```

Yosys structural checks:
```sh
yosys -s tools/check_core.ys
yosys -s tools/check_trace.ys
```

## 8. Generated Artifact Paths

- All simulation executables (`*.vvp`) and UART/console transcripts (`*.log`) generated by `run_tests.py`, `run_board_tests.py`, `run_requested_validation.py`, and `run_timing_validation.py` are written under `reports/` (gitignored).
- `verify_requested_results.py` expects the 10 transcripts under `reports/requested_changes/` populated by `tests/run_modes.py` and `tb_firmware.v`.

## 9. Design Decisions & Trade-Offs

- **Python runners instead of complex simulation Makefiles:** Keeps Windows and POSIX shell orchestration consistent with built-in subprocess capture and Python host-oracle assertions.

## 10. Known Limitations & Edge Cases

- **`run_tests.py` interpreter coupling:** Invokes `tests/test_dashboard.py` with `sys.executable`, so the active Python environment must have both `iverilog`/`vvp` on `PATH` and `requirements.txt` packages installed.
- **`render_dashboard_preview.py` platform assumptions:** Hardcodes Linux font paths (`/usr/share/fonts/truetype/dejavu/DejaVuSans*.ttf`), requires `reports/board_full_uart.log`, `Pillow`, and `ffmpeg`, and is an offline replay renderer rather than a live Tk capture.
- **`package.py` side effects:** Overwrites `MANIFEST_SHA256.json` in the repo root (gitignored) and writes a ZIP to `root.parent` by default.
