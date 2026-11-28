# Python Telemetry & Verification Dashboard (`dashboard.py`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

[dashboard.py](../../../dashboard.py) is the host-side serial monitor, live telemetry visualizer, and independent architectural verifier for the Nexys A7 UART stream. Rather than trusting expected values printed by the firmware, it independently computes expected startup self-test words, raw sensor inputs, RV32M/Zbb integer results, and 32-bit IEEE-754 EMA outputs, while decoding hardware trace snapshots (`IF PC` + `WB instruction`) and tracking `SW[9]` branch-prediction A/B comparisons.

## 2. Internal Flow (Step by Step)

1. **Serial Reader Thread (`_start_serial_thread`):** Opens `self.port_name` (`DEFAULT_PORT = "COM3"`, `BAUD_RATE = 115200`), reads available bytes, tags each line with `input_generation` (discarding stale buffered serial lines after **Reset / Clear Run** or port switch), and pushes `("LINE", ...)` tuples into a bounded `queue.Queue(maxsize=20000)`.
2. **GUI Queue Polling (`_process_queue`, every 25 ms, up to 40 messages/frame):** Routes each incoming line into `_handle_uart_line(line)`:
   - **`CHECK,<name>,<actual>,<declared>`:** Validates 8-hex-digit format, rejects unknown or duplicate check names, checks `actual == declared` AND `actual in SELFTEST_EXPECTED[name]`.
   - **`CSV,<11 hex fields>`:** Enforces strict sequential packet indices `0..99`, resolves packet-zero cache self-test consistency (`SW[13]`), computes `HostGoldenModel.step(iter, sw, raw_hex)`, `expected_input_bits(iter)`, and `expected_integer_result(iter, sw)`, increments `self.failures` on any mismatch, updates Matplotlib raw/filtered curves, updates gauges (`IPC`, `stalls`, cached `I/D-cache hit %`), and appends permanent `[FPU #..]` + `[ZBB #..]` proof rows.
   - **`[CC=...] ...` Trace & Metadata:** Parses `SW`, `LED`, `IFPC`, `I_HIT`, `I_MISS`, `D_HIT`, `D_MISS` to drive the 16-bit SW/LED mirrors and cache-hit gauges; renders consecutive `CC 0..255` trace rows displaying `IF PC`, disassembled `WB instruction` (`disassemble()`), and active stall/flush flags, flagging any cycle gap (`self.trace_gap = True`). Rows with `cc >= 256` trigger `_finish_trace_window()` and are hidden.
   - **`PROFILE,<name>,<cycles>` & `RUN_STATS,<sw>,<cycles>,<instret>,<changed>`:** Verifies profiler windows against `{REV8_WINDOW:1, DCACHE_MISS_PENALTY:9, DCACHE_HIT_SERVICE:1, FMUL_WINDOW:4, FDIV_WINDOW:15, DIV_WINDOW:32}` when `SW[15:13] == 3'b011` (`0x6000` mask), and stores `run_stats`.
   - **`DEMO_COMPLETE`:** Displays final profiler summary, computes `SW[9]` ON-vs-BYPASS comparison (`bp_runs`) for complete passing runs with unchanged switches, and turns status green (`#1B5E20`) only if all `100` packets, all `57` unique checks, `0` failures, and non-synthetic source are verified.

## 3. Key Classes, Functions & Data Structures

| Symbol | Role |
|---|---|
| `disassemble(word)` | Decodes RV32I, RV32M, implemented RV32F (`fadd.s`/`fsub.s`/`fmul.s`/`fdiv.s`/`fcvt.s.w[u]`/`fmv.*`/`fsgnj*`), Zbb, and `SYSTEM` CSR instructions from raw 32-bit words |
| `SELFTEST_EXPECTED` | Host-owned dictionary of all 57 expected startup self-test values (resolves cache expectations `(1,4)`/`(0,1)` at packet `0` from `SW[13]`) |
| `HostGoldenModel` | Exact IEEE-754 single-precision (`struct.pack("!f", ...)`) EMA state machine, diagnostic fault oracle (`0x01`..`0x0B`), and `zbb_cpop` calculator |
| `CircularGauge` | CustomTkinter/Tk `Canvas` 240-degree arc gauge widget (shows `"N/A"` until telemetry/metadata arrives) |
| `RISCVTelemetryDashboard` | Main `ctk.CTk` application window (`1680x960`), terminal retention cap (`MAX_LOG_LINES = 10000`, trimming `199` lines on overflow), log exporter (`_save_log`) |

## 4. Key Files

- [dashboard.py](../../../dashboard.py)
- [requirements.txt](../../../requirements.txt) (`customtkinter>=5.2,<7`, `pyserial>=3.5,<4`, `matplotlib>=3.7,<4`)

## 5. Inputs and Outputs

- **Inputs:** `115200` 8N1 ASCII serial stream (`CHECK`, `CSV`, `RUN_STATS`, `PROFILE`, `DEMO_COMPLETE`, `[CC=...]`) on selected COM port.
- **Outputs:** Interactive GUI plots/gauges/mirrors/log console and user-saved `.txt` logs (`Save log` button).

## 6. Dependencies & Interactions

- Imported directly by [tests/test_dashboard.py](../../../tests/test_dashboard.py), [tests/run_modes.py](../../../tests/run_modes.py), [tests/verify_transcripts.py](../../../tests/verify_transcripts.py), [tests/verify_board_transcript.py](../../../tests/verify_board_transcript.py), [tools/run_requested_validation.py](../../../tools/run_requested_validation.py), [tools/verify_requested_results.py](../../../tools/verify_requested_results.py), and [tools/run_timing_validation.py](../../../tools/run_timing_validation.py).

## 7. Build, Run, and Test Independently

- **Headless unit test suite (29 tests, verified passing):**
  ```sh
  python tests/test_dashboard.py
  ```
- **Run GUI application:**
  ```sh
  python dashboard.py
  ```

## 8. Concrete Test Evidence (`tests/test_dashboard.py`)

`test_dashboard.py` tests exact/mismatched/duplicate/malformed packets, missing checks, forged sender `expected` fields, `HostGoldenModel` mode transitions (`Flight -> Diagnostic -> Flight`), `IF PC` vs `WB instruction` formatting, 256-cycle trace contiguity & missing-cycle gap detection, profiler ordering & validation, `SW[9]` comparison pairing, and exclusion of mid-run switch-changed runs (`Ran 29 tests in 0.004s`, `OK`).

## 9. Design Decisions & Trade-Offs

- **Synthetic preview methods kept unmounted from toolbar:** `_start_demo_sim` exists in code (and always tags status amber `#805500` `"SYNTHETIC — NOT HARDWARE VERIFICATION"`), while `btn_sim_flight` and `btn_sim_fault` are intentionally not `.pack()`ed onto `ctrl_frame` during live hardware demos.
- **Terminal line cap (`10000`) + bounded `CC 0..255` trace display:** Prevents Tkinter text-widget slowdown while keeping all 57 checks, 256 boot trace rows, and 200 packet proof rows visible in one session.

## 10. Known Limitations & Edge Cases

- **Headless GUI testing only:** `tests/test_dashboard.py` stubs Tk/Matplotlib widgets (`Widget` class) to verify parser, oracle, and comparison logic; live desktop window rendering and physical COM-port I/O are not exercised by CI/automated tests.
- **Oversized serial lines (`> 16384` bytes without `\n`):** Discarded with `[ERROR] Oversized serial line discarded`.
- **Single-process comparison history (`bp_runs`):** `SW[9]` ON-vs-BYPASS pairing persists across **Reset / Clear Run** within the same `dashboard.py` process and clears when the app restarts.
