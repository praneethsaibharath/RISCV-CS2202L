# L1 Caches & Priority Memory Bus Arbiter (`cache/`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

`integration/modules/cache/` implements a 2 KiB direct-mapped L1 Instruction Cache (`icache_controller`), a 2 KiB direct-mapped write-through / no-write-allocate L1 Data Cache (`dcache_controller`), and a deadlock-free priority arbiter (`mem_bus_arbiter`) sharing a single synchronous backing RAM port, plus hardware cache-bypass mode (`SW[13]=0`) enforcing an identical deterministic 9-stall + 1-service-cycle latency contract.

## 2. Internal Flow & Refill Timing

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> REFILL : "load_miss (D) or miss_condition (I)"
    IDLE --> STORE : "cpu_we && bypass_act (D-cache only)"
    REFILL --> IDLE : "refill_cnt == 7 && !refill_bypass (commit tag+valid)"
    REFILL --> BYPASS : "refill_cnt == 7 && refill_bypass"
    STORE --> BYPASS : "refill_cnt == 7 && mem_grant"
    BYPASS --> IDLE : "1 service cycle (stall=0)"
```

Under granted synchronous memory (`mem_grant == 1`), both caches deliver **9 stalled cycles + 1 service cycle = 10 total stage occupancy cycles**:
1. Cycle 0 (`IDLE`, combinational miss): `icache_stall` / `dcache_stall` asserts immediately (stall #1); FSM latches `latched_pc`/`latched_addr` and `refill_bypass <= bypass_act`.
2. Cycles 1–8 (`REFILL`, `refill_cnt = 0..7`): `mem_req` asserts for `refill_cnt = 2..5`, requesting the 4 words `{addr[31:4], 2'b00..11, 2'b00}` from backing RAM; `response_valid` captures each returning word 1 cycle later (`refill_cnt = 3..6`) into distributed RAM banks `data_mem0..3` (if `!refill_bypass`) and into `bypass_word` for the requested word offset.
3. Cycle 9 (service cycle):
   - Cached refill transitions `REFILL -> IDLE` with `just_refilled <= 1`, delivering the word cleanly via combinational hit read (`icache_hit`/`dcache_hit` = 1, stall = 0).
   - Bypass refill/store transitions to `STATE_BYPASS` for 1 cycle (`stall = 0`), driving `bypass_word` on `cpu_rdata` before returning to `IDLE`.
4. Bypass store (`dcache_controller`, `cpu_we && bypass_act`): Immediately invalidates `valid_array[curr_index] <= 0` so cached state cannot go stale, waits in `STATE_STORE` for `refill_cnt = 0..7`, asserts `mem_we` once at `refill_cnt == 7` when `mem_grant` is high, then releases via `STATE_BYPASS`.

## 3. Key Algorithms & Data Structures

- **Cache Geometry (both `icache_controller` and `dcache_controller`):**
  - `128` lines x `4` words/line x `4` bytes/word = `2,048` bytes (`2 KiB`) payload.
  - Address split: `Tag[31:11]` (`21` bits), `Index[10:4]` (`7` bits), `WordOffset[3:2]` (`2` bits), `ByteOffset[1:0]` (`2` bits).
  - Storage: `tag_array[0:127]`, `valid_array[0:127]`, and four `(* ram_style = "distributed" *)` word banks (`data_mem0..3`).
- **D-Cache Write Policy:** Write-through with byte-lane write enables (`cpu_wstrb[3:0]`) on store hits, and No-Write-Allocate (Write-Around) on cached store misses (forwards directly to backing memory with 0 stall if `mem_grant` is high).
- **Bus Arbitration (`mem_bus_arbiter`):** 3-state FSM (`GRANT_IDLE`, `GRANT_DCACHE`, `GRANT_ICACHE`). Gives `dcache_active = dcache_req || dcache_we` strict priority over `icache_req`, and locks the current grant until the active burst/write finishes.

## 4. Key Files & Modules

| File | Module | Role |
|---|---|---|
| [icache_controller.v](icache_controller.v) | `icache_controller` | Read-only 2 KiB I-cache, EX-flush cancellation (`flush_i`), bypass path, hit/miss counters |
| [dcache_controller.v](dcache_controller.v) | `dcache_controller` | Write-through/NWA 2 KiB D-cache, byte-masked store hits, bypass store/load, `refill_progress_o` |
| [mem_bus_arbiter.v](mem_bus_arbiter.v) | `mem_bus_arbiter` | Non-interleaved burst/write bus arbiter prioritizing D-cache over I-cache |

## 5. Inputs and Outputs

- **Cache CPU Side:** `cpu_addr[31:0]`, `cpu_rdata[31:0]`, `icache_stall`/`dcache_stall`, `cache_bypass_i`, `hit_accept_i`; D-cache adds `cpu_wdata[31:0]`, `cpu_wstrb[3:0]`, `cpu_we`, `cpu_re`, `refill_progress_o[3:0]`.
- **Cache Memory Side:** `mem_req`, `mem_addr[31:0]`, `mem_rdata[31:0]`, `mem_grant`; D-cache adds `mem_we`, `mem_wdata[31:0]`, `mem_wstrb[3:0]`.
- **Counters & Status:** `cache_hit`, `cache_miss`, `miss_pulse_o`, `hit_count[31:0]`, `miss_count[31:0]`, `counter_reset_i`.

## 6. Dependencies & Interactions

- Instantiated in `pipeline_5stage` (`u_icache`, `u_dcache`, `u_bus_arbiter`).
- `icache_controller` receives `flush_i = btb_mispredict` so wrong-path refills cancel cleanly without committing partial lines.
- `dcache_controller` is bypassed automatically by `pipeline_5stage` for MMIO addresses (`0x80000000`–`0x8000000F`).

## 7. Build, Run, and Test Independently

```sh
iverilog -g2012 -s tb_cache_latency -o reports/tb_cache_latency.vvp integration/modules/cache/dcache_controller.v integration/modules/cache/icache_controller.v tests/tb_cache_latency.v && vvp reports/tb_cache_latency.vvp
iverilog -g2012 -s tb_cache_bypass_store -o reports/tb_cache_bypass_store.vvp integration/modules/cache/dcache_controller.v tests/tb_cache_bypass_store.v && vvp reports/tb_cache_bypass_store.vvp
iverilog -g2012 -s tb_cache_toggle -o reports/tb_cache_toggle.vvp integration/modules/cache/dcache_controller.v tests/tb_cache_toggle.v && vvp reports/tb_cache_toggle.vvp
```

## 8. Concrete Test Evidence

- **`tb_cache_latency`:** Verifies both I-cache and D-cache across all 4 word offsets (`0..3`) in cached and bypass modes: exactly `9` stalls + `1` service cycle per cold/bypass access, accumulating `36` stalls across 4 independent accesses.
- **`tb_cache_bypass_store`:** Verifies bypass store takes `9` stall cycles, issues `1` backing memory write, and subsequent bypass load stalls `9` cycles and reads back the written word.
- **`tb_cache_toggle`:** Verifies a bypass store invalidates a stale cached line and toggling `cache_bypass_i` mid-refill preserves the latched `refill_bypass` mode.

## 9. Design Decisions & Trade-Offs

- **Synchronous data-bank writes outside asynchronous reset:** Payload arrays (`data_mem0..3`) intentionally omit `negedge reset_n` loops so synthesis can infer distributed LUT RAMs rather than thousands of flip-flops, relying on `valid_array` reset to discard uninitialized entries.
- **Latching `refill_bypass` at `IDLE` entry:** Prevents mid-refill switch transitions on `SW[13]` from corrupting in-flight burst state.
- **`hit_accept_i` qualification:** Ensures `hit_count` counts accepted transactions rather than double-counting stalled cycles when another unit (e.g., `math_busy` or `dcache_stall`) holds the pipeline.

## 10. Known Limitations & Edge Cases

- Simultaneous I-cache and D-cache refills add bus-arbitration wait cycles on top of the 9-cycle base refill penalty while `mem_grant` is low.
- Direct-mapped geometry suffers conflict misses whenever two hot addresses map to the same `addr[10:4]` index (demonstrated deliberately in firmware `CACHE_CONFLICT_DATA` and Mode `0xA032` using `2048`-byte alignment).
- `icache_controller` and `dcache_controller` duplicate their FSM/burst scaffolding rather than sharing a parameterized module; changes to refill timing must be applied to both files.
