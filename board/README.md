# Nexys A7-100T SoC Wrapper & Board I/O (`board/`)

Return to [Root README](../README.md).

## 1. Purpose and Problem Solved

`board/` wraps the bare-metal `rv32imf_core` processor for deployment and RTL verification on the **Digilent Nexys A7-100T** (`xc7a100tcsg324-1`) FPGA board. It provides MMCM clock generation across 4 selectable frequencies, glitch-free `BUFGCE` clock gating for UART backpressure and 10 Hz slow-stepping, 64 KiB unified block RAM initialization, MMIO peripheral decoding, 20 ms LED pulse stretching, 8-digit 7-segment display scanning, pin/clock XDC constraints, and a batch Vivado build script.

## 2. Internal Flow (Step by Step)

1. **Clocking & Reset (`nexys_a7_top.v`):**
   - `CLK100MHZ` (`100 MHz`, `E3`) feeds `MMCME2_BASE` under `SYNTHESIS` (or a behavioral clock divider in simulation) to produce `clock50` at `SYSTEM_CLOCK_HZ` (`50`, `40`, `31.25`, or `25 MHz`).
   - `async_reset = CPU_RESETN && locked` passes through a 2-stage `ASYNC_REG` reset synchronizer (`rst_pipe`) to yield `reset_n`.
   - `SW[15:0]` passes through a 2-stage `ASYNC_REG` synchronizer (`sw_meta`, `sw_sync`).
2. **Whole-Core Clock Gating (`BUFGCE`):**
   - `run_clock = !reset_n || (!complete && !trace_hold && (!sw_sync[11] || step_count == 0))` drives `BUFGCE` (`core_clk`) in synthesis (or a negedge-latched gate in simulation).
   - Both `rv32imf_core` and the `16,384 x 32-bit` block RAM (`ram`) clock off `core_clk`, so `trace_hold` (UART trace serialization), `complete` (`LED[0]`), and `sw_sync[11]` (`10 Hz` slow mode, `step_count == SYSTEM_CLOCK_HZ/10 - 1`) freeze processor and memory state cleanly while UART and display keep running on ungated `clock50`.
3. **MMIO Decode (`0x80000000`–`0x8000000F`):**
   - `0x80000000` (`mmaddr[3:2] == 0`, Read): `{16'b0, sw_sync}`
   - `0x80000004` (`mmaddr[3:2] == 1`, R/W): Read returns `{software_busy, 31'b0}`; write (`mmreq && mmwe && mmstrb[0]`) sends `mmdata[7:0]` to `uart_trace_transport`.
   - `0x80000008` (`mmaddr[3:2] == 2`, Write): Latches `override_data <= mmdata`.
   - `0x8000000C` (`mmaddr[3:2] == 3`, Write): Latches `complete <= mmdata[0]` (lights `LED[0]` and halts `core_clk`).
4. **Display & LED Stretching (`nexys_a7_io_controller.v`):**
   - Clocked on ungated `clock50` with `CLOCK_HZ = SYSTEM_CLOCK_HZ` so 7-segment multiplexing (`190..760 Hz` scan over `refresh_counter[16:14]`) continues uninterrupted during UART pauses and after completion.
   - 14 single-cycle/transient core events (`raw_events[13:0]`) reload 21-bit stretch counters to `CLOCK_HZ / 50` (`20 ms` visible hold) driving `LED[15:2]`; `LED[1]` tracks `uart_tx_active`, and `LED[0]` tracks `demo_complete`.
   - `SW[10]` selects `override_data` vs live `IF PC` (`pc_if`) on the 8 hex digits; `DP` lights on digit `0` for `retire_event` and digit `7` for `pipeline_stall`.

## 3. Key Data Structures & Interfaces

- **Unified Block RAM:** `(* ram_style="block" *) reg [31:0] ram[0:16383]` (`64 KiB`), preloaded at synthesis/elaboration via `$readmemh(MEM_FILE, ram)` (`avionics_demo.mem`), supporting byte write strobes `strb[3:0]`.
- **16-bit Trace Event Map (`trace_events` in `nexys_a7_top.v`):**
  `[15] stall`, `[14] loaduse`, `[13] dcache_miss`, `[12] icache_miss`, `[11] btb_mispredict`, `[10] fpu_busy`, `[9] divbusy|mul_active`, `[8] retire && wbwe && rd!=0`, `[7] fp_NV`, `[6] fp_DZ|int_divzero`, `[5:3] fp_OF/UF/NX`, `[2] zbb_active`, `[1] uart_busy`, `[0] complete`.
- **LED Mapping (`LED[15:0]`):** Matches `raw_events[13:0]` on `LED[15:2]` (from `LED[15] = pipeline_stall` down to `LED[2] = zbb_active`), `LED[1] = uart_tx_active`, `LED[0] = demo_complete`.

## 4. Key Files & Roles

| File | Role |
|---|---|
| [nexys_a7_top.v](nexys_a7_top.v) | Top-level FPGA wrapper (`nexys_a7_top`), MMCM, `BUFGCE`, 64 KiB RAM, MMIO, core + transport + display wiring |
| [nexys_a7_io_controller.v](nexys_a7_io_controller.v) | 8-digit active-low 7-segment mux and 14-channel 20 ms LED pulse stretcher |
| [nexys_a7.xdc](nexys_a7.xdc) | Active constraints: `CLK100MHZ` (`E3`), `SW[15:0]` (`SW[8..9]` `LVCMOS18`), `LED[15:0]`, `CA..CG/DP/AN`, `CPU_RESETN` (`C12`), `UART_TXD_IN` (`D4`) |
| [Nexys-A7-100T-Master.xdc](Nexys-A7-100T-Master.xdc) | Unmodified Digilent reference master constraints file |
| [build_vivado.tcl](build_vivado.tcl) | Batch Vivado Tcl script (`synth_1`, `route_design`, timing/utilization/DRC/CDC reports, slack check) |
| [uart_trace_transport.v](uart_trace_transport.v), [uart_tx.v](uart_tx.v) | Documented separately in [docs/features/uart-trace-transport/README.md](../docs/features/uart-trace-transport/README.md) |

## 5. Inputs and Outputs

`nexys_a7_top`:
- **Parameters:** `MEM_WORDS = 16384`, `MEM_FILE = "avionics_demo.mem"`, `SYSTEM_CLOCK_HZ = 50000000`, `UART_DIV_CLOCK = SYSTEM_CLOCK_HZ`.
- **Ports:** `CLK100MHZ` (in), `CPU_RESETN` (in, active-low), `SW[15:0]` (in), `LED[15:0]` (out), `AN[7:0]` (out), `CA..CG`, `DP` (out), `UART_TXD_IN` (out — FPGA TX line wired to Nexys A7 USB-UART RX pin `D4`).

## 6. Dependencies & Interactions

- Instantiates `rv32imf_core` ([integration/modules/core/rv32imf_core.v](../integration/modules/core/rv32imf_core.v)), `uart_trace_transport`, and `nexys_a7_io_controller`.
- Reads [avionics_demo.mem](../avionics_demo.mem) from the project root (`build_vivado.tcl` `cd`s to project root and adds `avionics_demo.mem` as a Memory Initialization File).

## 7. Build, Run, and Test Independently

- **Display controller unit test:**
  ```sh
  iverilog -g2012 -s tb_display -o reports/tb_display.vvp board/nexys_a7_io_controller.v tests/tb_display.v && vvp reports/tb_display.vvp
  ```
- **Board wrapper elaboration & full UART/clock-gate RTL simulation:**
  ```sh
  python tools/run_board_tests.py
  python tools/run_timing_validation.py
  ```
- **Vivado synthesis & routing *(unverified on latest RTL in this session)*:**
  ```sh
  vivado -mode batch -source board/build_vivado.tcl -tclargs 50
  # or 40 / 31.25 / 25
  vivado -mode batch -source board/build_vivado.tcl -tclargs 40
  ```

## 8. Concrete Evidence

- `tb_display`: verifies all 8 7-segment hex digits, active-low anodes, and 14-bit LED pulse-stretch hold.
- `tb_board_verbose` & `tb_board_full`: verify `nexys_a7_top` end-to-end with `core_clk` gating, `uart_trace_transport`, `100` CSV packets, `57` self-checks, `256` trace rows, `DEMO_COMPLETE`, and `LED[0]` assertion.
- Note from [README.md](../README.md) & [VIVA_AUDIT_REVISION.md](../reports/VIVA_AUDIT_REVISION.md): `nexys_a7.xdc` line 53 corrects the UART output pin to `D4` (`uart_rxd_out`), and the latest RTL requires a fresh Vivado run before bitstream generation.

## 9. Design Decisions & Trade-Offs

- **Moving display logic to ungated `clock50`:** Previous revisions ran display logic on `100 MHz` (`sys_clk_pin`), creating 289 negative setup-slack CDC endpoints (`WNS -3.450 ns`) from `pll_clock50`; moving display to `clock50` keeps it synchronous with `uart_trace_transport` while preserving display refresh when `core_clk` is gated.
- **Automated timing gate in `build_vivado.tcl`:** Script halts with an error if any setup or hold path has negative slack (`slack_lesser_than 0`) and never auto-generates a bitstream on failing timing.

## 10. Known Limitations & Edge Cases

- **No physical FPGA test in this environment:** Vivado implementation, routed timing closure on the post-audit RTL, and physical USB-UART / LED / 7-segment hardware tests remain unverified.
- **No `UART_RX` path:** Only FPGA-to-host transmission (`UART_TXD_IN` on `D4`) is wired; switches and `CPU_RESETN` are the sole board inputs.
- **Port naming:** Top-level output port `UART_TXD_IN` follows Digilent's host-centric master XDC pin name (`D4`, `uart_rxd_out` schematic net) despite carrying FPGA-to-PC TX output.
