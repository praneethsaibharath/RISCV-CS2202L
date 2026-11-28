# Contributing

Thank you for contributing to this RV32IMF + Zbb RISC-V processor and Nexys A7 SoC repository. Please keep all documentation, firmware images, RTL modules, and verification logs strictly synchronized and backed by real executed evidence.

## Development Workflow

1. **Follow formatting conventions** defined in [.editorconfig](.editorconfig) (`4`-space indentation for Verilog, Python, C, and assembly; tabs in `firmware/Makefile`; `2`-space indentation for Markdown, Tcl, and XDC; UTF-8 with LF line endings).
2. **Keep core and board interfaces coherent:**
   - Top-level processor RTL resides in [integration/modules/](integration/modules/).
   - Shared opcode/CSR constants live in [integration/modules/csr/opcode.vh](integration/modules/csr/opcode.vh); verify actual CSR decode behavior in [csr_perf_counters.v](integration/modules/csr/csr_perf_counters.v) rather than relying solely on header comments.
   - Any change to [firmware/avionics_demo.c](firmware/avionics_demo.c), [firmware/start.S](firmware/start.S), or [firmware/link.ld](firmware/link.ld) requires rebuilding [avionics_demo.mem](avionics_demo.mem) (`make -B -C firmware`) before running simulations or Vivado builds.
3. **Never fabricate test results or hardware signoff:**
   - Distinguish clearly between RTL simulation (`iverilog`/`vvp`), Yosys structural checks, Vivado post-route timing reports, and physical FPGA hardware measurements.
   - If you change RTL, re-run Vivado synthesis/implementation (`vivado -mode batch -source board/build_vivado.tcl -tclargs 40`) and inspect `timing_summary.rpt` and `drc.rpt` before generating a bitstream.

## Required Pre-Commit Checks

Before submitting changes, run the applicable verification suites from the repository root:

```sh
# 1. Directed RTL regressions, dashboard tests, and board elaboration
python tools/run_tests.py

# 2. Headless Python parser & golden-model tests (if running separately from WSL)
python tests/test_dashboard.py

# 3. Full Nexys A7 board UART/clock-gate testbenches
python tools/run_board_tests.py

# 4. Multi-mode firmware simulations and strict host verification
REPORT_PREFIX=reports/requested_changes python tests/run_modes.py vvp 2032 2232 6032 6232
python tests/check_profiles.py reports/requested_changes/uart_6032.log
```

Do not commit generated Vivado projects (`build/`), simulation binaries (`*.vvp`), large UART trace dumps (`*.trace` outside curated exceptions), or logs containing local filesystem paths or machine hostnames.
