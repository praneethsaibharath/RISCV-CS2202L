# Development & Build Notes

Technical guidelines for modifying processor RTL, FPGA board files, bare-metal firmware, and verification scripts in this repository.

## Repository Conventions

1. **Formatting conventions ([.editorconfig](.editorconfig)):** `4`-space indentation for Verilog, Python, C, and assembly; tabs in `firmware/Makefile`; `2`-space indentation for Markdown, Tcl, and XDC; UTF-8 with LF line endings.
2. **Core, CSR, and firmware coherence:**
   - Processor RTL resides in [integration/modules/](integration/modules/).
   - Shared opcode and CSR constants live in [integration/modules/csr/opcode.vh](integration/modules/csr/opcode.vh); verify actual CSR decode mappings in [csr_perf_counters.v](integration/modules/csr/csr_perf_counters.v) rather than relying solely on header comments.
   - Any change to [firmware/avionics_demo.c](firmware/avionics_demo.c), [firmware/start.S](firmware/start.S), or [firmware/link.ld](firmware/link.ld) requires rebuilding [avionics_demo.mem](avionics_demo.mem) (`make -B -C firmware`) before running simulations or Vivado builds.
3. **Hardware timing checks:**
   - Separate functional RTL simulation and Yosys structural checks from Vivado post-route timing reports and physical FPGA runs.
   - After RTL modifications, re-run Vivado synthesis and routing (`vivado -mode batch -source board/build_vivado.tcl -tclargs 40`) and check `timing_summary.rpt` and `drc.rpt` before generating a bitstream.

## Verification Commands

Run the simulation and host test suites from the repository root:

```sh
# 1. Headless Python parser & golden-model tests
python tests/test_dashboard.py

# 2. Directed RTL regressions, dashboard tests, and board elaboration
python tools/run_tests.py

# 3. Full Nexys A7 board UART/clock-gate testbenches
python tools/run_board_tests.py
python tests/verify_board_transcript.py

# 4. Multi-mode firmware simulations and strict host verification
REPORT_PREFIX=reports/requested_changes python tests/run_modes.py vvp 2032 2232 6032 6232
python tests/check_profiles.py reports/requested_changes/uart_6032.log
```

## Artifacts Excluded from Git

Keep generated Vivado projects (`build/`), compiled simulation executables (`*.vvp`), runtime logs/traces/patches (`reports/*.log`, `reports/*.trace`, `reports/*.patch`), and machine-specific paths out of version control.
