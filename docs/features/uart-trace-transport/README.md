# Lossless Hardware UART Trace Transport & Transmitter (`uart-trace-transport`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

`uart_trace_transport` ([board/uart_trace_transport.v](../../../board/uart_trace_transport.v)) and `uart_tx` ([board/uart_tx.v](../../../board/uart_tx.v)) solve two verification problems over a single 115200-baud UART wire without dropping cycles or garbling output:
1. **Lossless active-cycle capture:** Serializing a 271-byte ASCII trace line at 115200 baud takes ~23.5 ms (> 1 million core cycles at 50 MHz). By asserting `core_hold` (connected to `BUFGCE`), `uart_trace_transport` freezes the entire core and RAM clock until transmission completes.
2. **Line-atomic arbitration:** Firmware `CHECK`/`CSV`/`RUN_STATS`/`PROFILE`/`DEMO_COMPLETE` bytes written to MMIO `0x80000004` are buffered per line (`line_buffer[0:127]`) and serialized atomically so hardware trace frames can never interleave mid-line inside a software record.

## 2. Internal Flow (Step by Step)

1. **Active-Cycle Capture (`core_tick && !core_hold`):**
   - Advances a 10-digit packed BCD cycle counter (`cycle_bcd`, resetting when `cycle_i == 32'hffffffff`).
   - If `software_write && !software_busy`, stores `software_byte` into `line_buffer[line_length[6:0]]`; sets `line_pending <= 1` when `software_byte == 8'h0A` (`\n`) or `line_length == 127`. Also latches `quiet <= 1` when software writes a 14-byte line starting with `"DEMO"` (`DEMO_COMPLETE`).
   - Evaluates `capture = !quiet && (verbose || fp_commit || cycle_i < TRACE_WINDOW_CYCLES)`:
     - `TRACE_WINDOW_CYCLES = 256`: captures every active cycle `0..255`.
     - `fp_commit`: captures retired floating-point instructions (`valid_i && inst_i[6:0] == 7'h53`) beyond cycle 255 (which `dashboard.py` filters for cache-counter/SW/LED/IFPC metadata updates).
     - `verbose` (`SW[12]=1`): captures every active cycle until `DEMO_COMPLETE`.
   - When `capture` fires, latches all snapshot fields (`saved_bcd`, `saved_pc` [WB PC], `saved_inst` [WB inst], `saved_wb`, `saved_rd`, `saved_valid`, `saved_write`, `saved_events`, `saved_refill`, `saved_switches`, `saved_leds`, `saved_ifpc`, `saved_ihit/imiss/dhit/dmiss`) and classifies `saved_reason` (`0..7`).
2. **Arbitration & Serialization (`clk` domain):**
   - While `!active`, if `trace_pending || line_pending`, starts a frame giving `trace_pending` priority (`trace_frame <= trace_pending`).
   - Asserts `core_hold = active || trace_pending || line_pending` to pause `core_clk`.
   - Streams either `trace_char(char_index)` (`271` bytes) or `line_buffer[char_index]` byte-by-byte through `uart_tx` (`1` start bit, `8` LSB-first data bits, `1` stop bit, `DIVISOR = (CLOCK_HZ + 57600)/115200`).

## 3. Trace Frame Format & Cause Priority

Each hardware trace line is **271 bytes** (`PREFIX_LENGTH = 213`, `REASON_LENGTH = 57`, plus `\n`):

```text
[CC=CCCCCCCCCC] PC: 0xPPPPPPPP | INST: 0xIIIIIIII | WB: BDD <= 0xWWWWWWWW [WE=E] [VALID=V] | EVENT: FFFF | DREFILL: RR | SW=SSSS LED=LLLL IFPC=QQQQQQQQ I_HIT=AAAAAAAA I_MISS=BBBBBBBB D_HIT=DDDDDDDD D_MISS=EEEEEEEE <57-char reason>
```

Priority order for the 57-character reason tag (`uart_trace_transport.v` lines 119–126):
1. `events_i[13] && events_i[15]` -> `D-CACHE MISS / BYPASS WAIT` (requires aggregate `stall` bit `15` so non-stalling cached store misses do not misreport as waits)
2. `events_i[12]` -> `I-CACHE MISS REFILL`
3. `events_i[14]` -> `LOAD-USE DATA HAZARD STALL`
4. `events_i[10]` -> `FPU MULTI-CYCLE WAIT`
5. `events_i[9] && events_i[15]` -> `INTEGER MUL/DIV WAIT`
6. `events_i[11]` -> `BTB MISPREDICTION FLUSH`
7. `!valid_i` -> `[PIPELINE BUBBLE]`
8. Else -> `[RUN]`

## 4. Key Files & Symbols

- [board/uart_trace_transport.v](../../../board/uart_trace_transport.v): Module `uart_trace_transport` (`trace_char`, `hex_digit`, `small_decimal`).
- [board/uart_tx.v](../../../board/uart_tx.v): Module `uart_tx` (`CLOCK_HZ`, `BAUD = 115200`).

## 5. Inputs and Outputs

- **Parameters (`uart_trace_transport`):** `CLOCK_HZ = 50000000`, `HYBRID_EVENT_LIMIT = 64`, `TRACE_WINDOW_CYCLES = 256`.
- **Snapshot Inputs:** `core_tick`, `verbose`, `cycle_i[31:0]`, `pc_i[31:0]`, `inst_i[31:0]`, `wb_i[31:0]`, `if_pc_i[31:0]`, `ihit_i/imiss_i/dhit_i/dmiss_i[31:0]`, `switches_i/leds_i[15:0]`, `rd_i[5:0]`, `valid_i`, `write_i`, `events_i[15:0]`, `refill_i[3:0]`.
- **Software MMIO Inputs:** `software_write`, `software_byte[7:0]`.
- **Outputs:** `core_hold`, `software_busy`, `tx_busy`, `tx`.

## 6. Dependencies & Interactions

- `uart_trace_transport` instantiates `uart_tx`.
- Wired inside `nexys_a7_top` on ungated `clock50` (`UART_DIV_CLOCK`), where `core_tick = run_clock`, `core_hold` drives `!trace_hold` in `run_clock`, and `software_busy` feeds MMIO `0x80000004` bit `[31]`.

## 7. Build, Run, and Test Independently

```sh
iverilog -g2012 -s tb_uart -o reports/tb_uart.vvp board/uart_tx.v tests/tb_uart.v && vvp reports/tb_uart.vvp
iverilog -g2012 -s tb_trace_transport -o reports/tb_trace_transport.vvp board/uart_tx.v board/uart_trace_transport.v tests/tb_trace_transport.v && vvp reports/tb_trace_transport.vvp
```

## 8. Concrete Test Evidence

- **`tb_uart` (`tests/tb_uart.v`):** Transmits `0xA5` at `50 MHz` (`DIVISOR = 434` ticks/bit), verifying start bit, 8 LSB-first data bits, and stop bit.
- **`tb_trace_transport` (`tests/tb_trace_transport.v`):** Drives 8 simultaneous snapshot/reason cases (`0xA000`, `0x9400` overlapping I-miss + FPU, `0xC000`, `0x8400`, `0x8200`, `0x0800`, `0x0000`, `0x2000` non-stalling store miss) interleaved with `"CSV,AB\n"`, verifying `8` intact 271-byte traces + `1` uncorrupted CSV line.

## 9. Design Decisions & Trade-Offs

- **ASCII ROM string patching in `trace_char` instead of hardware printf:** Deterministic combinational function with zero BRAM bloat (`line_buffer` is a synchronous-write 128-byte array without asynchronous reset).
- **256-cycle default window (`TRACE_WINDOW_CYCLES=256`):** Captures complete boot/startup behavior in ~6 seconds of UART time while keeping verbose `SW[12]=1` available when every cycle is needed.

## 10. Known Limitations & Edge Cases

- `line_buffer` is 128 bytes (`line_length == 127` forces flush); any firmware line longer than 128 bytes is split across two frames.
- `saved_rd` prints as 2 decimal digits (`x00`..`x31`, `f00`..`f31`); memory store addresses/data are not included in trace records.
- `HYBRID_EVENT_LIMIT` / `hybrid_events` register still increments on `!verbose && key_event` (lines 113), though `capture` uses `cycle_i < TRACE_WINDOW_CYCLES` and `fp_commit` rather than `hybrid_events`.
