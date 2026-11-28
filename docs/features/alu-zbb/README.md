# RV32I ALU + Zbb Bit-Manipulation Extension (`alu_zbb`)

Return to [Root README](../../../README.md).

## 1. Purpose and Problem Solved

`alu_zbb` ([integration/modules/arith/alu_zbb.v](../../../integration/modules/arith/alu_zbb.v)) combines the base RV32I integer ALU and all 18 implemented RV32 Zbb bit-manipulation operations into a single-cycle combinational execution unit (`0` stall cycles), eliminating multi-cycle software loops for endian conversion, bit counting, clamping, sign/zero extension, and rotations.

## 2. Internal Flow & Instruction Multiplexing

Purely combinational `always @(*)` block switched on `alu_op_i` (`funct3`), `immediate_sel_i`, `arithsubtype_i` (`inst[30]`), `funct7_i` (`inst[31:25]`), and `imm_i[11:0]`:
- `ADD`: `SUB` when `arithsubtype_i && !immediate_sel_i`, else `ADD` / `ADDI`.
- `SLL`: `CLZ` (`0x600`), `CTZ` (`0x601`), `CPOP` (`0x602`), `SEXT.B` (`0x604`), `SEXT.H` (`0x605`) when `immediate_sel_i`; `ROL` (`funct7_i == 7'h30`) when `!immediate_sel_i`; else `SLL`/`SLLI`.
- `SLT` / `SLTU`: Signed and unsigned 33-bit borrow checks (`sub_signed[32]`, `sub_unsigned[32]`).
- `XOR`: `XNOR` (`7'h20`), `MIN` (`7'h05`), `ZEXT.H` (`7'h04`) on R-type; else `XOR`/`XORI`.
- `SR`: `REV8` (`0x698`) and `ORC.B` (`0x287`) when `immediate_sel_i`; `ROR`/`RORI` (`funct7_i == 7'h30`); `MINU` (`7'h05`, R-type); else `SRA`/`SRAI` (`arithmetic_shift_result`) or `SRL`/`SRLI`.
- `OR`: `ORN` (`7'h20`), `MAX` (`7'h05`) on R-type; else `OR`/`ORI`.
- `AND`: `ANDN` (`7'h20`), `MAXU` (`7'h05`) on R-type; else `AND`/`ANDI`.

## 3. Key Algorithms & Data Structures

- **64-bit Funnel Rotator (`ROL`/`ROR`/`RORI`):** Concatenates `{alu_in1, alu_in1}` and shifts by `alu_in2[4:0]` (`64-bit << shamt` taking `[63:32]` for `ROL`; `64-bit >> shamt` taking `[31:0]` for `ROR`/`RORI`).
- **Pre-Resolved Signed Arithmetic Shift (`SRA`/`SRAI`):**
  ```verilog
  wire [31:0] arithmetic_shift_result = $signed(alu_in1) >>> alu_in2[4:0];
  ```
  Evaluating `$signed(alu_in1) >>> alu_in2[4:0]` into a dedicated wire avoids Verilog mixed-signedness ternary degradation where `arithsubtype_i ? ($signed(...) >>> ...) : (unsigned >> ...)` coerces the signed arm to an unsigned logical right shift (`0`-fill instead of sign-fill).
- **Parallel Bit-Counting Functions (`CLZ`, `CTZ`, `CPOP`):** Combinational `for` loops over 32 bits (`count_leading_zeros`, `count_trailing_zeros` returning `32` for `0`; `count_ones` summing all 32 bits).
- **Constant-Time Byte Operations (`REV8`, `ORC.B`):** Byte-lane wiring for `REV8` and byte-wise OR-reduction (`|alu_in1[...]` -> `8'hFF : 8'h00`) for `ORC.B`.

## 4. Key Files & Symbols

- [integration/modules/arith/alu_zbb.v](../../../integration/modules/arith/alu_zbb.v): Module `alu_zbb` (`count_leading_zeros`, `count_trailing_zeros`, `count_ones`).
- [integration/modules/csr/opcode.vh](../../../integration/modules/csr/opcode.vh): `FUNCT7_ZBB_*` and `IMM12_*` constants.

## 5. Inputs and Outputs

- **Inputs:** `alu_in1[31:0]`, `alu_in2[31:0]`, `imm_i[31:0]`, `alu_op_i[2:0]`, `arithsubtype_i`, `immediate_sel_i`, `funct7_i[6:0]`.
- **Output:** `alu_result_o[31:0]`.

## 6. Dependencies & Interactions

- Includes `opcode.vh`.
- Instantiated in `execute_stage` (`u_alu_zbb`), where `alu_in2 = immediate_sel_i ? imm_i : forwarded_rdata2`.

## 7. Build, Run, and Test Independently

```sh
python tools/generate_alu_audit.py
iverilog -g2012 -Iintegration/modules/csr -s tb_alu_audit -o reports/tb_alu_audit.vvp integration/modules/arith/alu_zbb.v tests/tb_alu_audit.v
vvp reports/tb_alu_audit.vvp
```
Also covered by `tb_integer_edges`, `tb_integrated_core`, and `tb_zbb_observer`.

## 8. Test Coverage & Firmware Usage

- **1,920-Case Randomized Audit (`tb_alu_audit`):** Tests all 18 implemented Zbb instructions plus `add`, `sub`, `sra`, `srai`, `srl`, and `slt` across `80` deterministic seeded random operand pairs each (`1,920` cases total).
- **Avionics Firmware Profiler:** `avionics_demo.c` exercises `rev8` (endian conversion), `max` (negative-clamp), and `cpop` (parity bit count) on every packet, and isolates single-cycle `rev8` execution under `REV8_WINDOW` in profiler mode (`0x6032`).

## 9. Design Decisions & Trade-Offs

- **Single-cycle combinational Zbb in EX vs. dedicated multi-cycle bitmanip unit:** Eliminates stall logic for Zbb instructions, at the cost of deeper combinational LUT paths (specifically the 32-bit `CPOP` adder tree and `CLZ`/`CTZ` priority chains) inside the EX stage timing budget.

## 10. Known Limitations & Edge Cases

- `alu_zbb` assumes `decode_stage` checks `rs2 == 0` for `ZEXT.H` (`pipeline_5stage.v`'s `zbb_active_o` enforces `ex_instruction_trace[24:20] == 0`, while `alu_zbb.v` matches `funct7_i == FUNCT7_ZBB_PACK` without checking `alu_in2` zero).
- Only the RV32 Zbb subset listed above is implemented; `Zba`/`Zbc`/`Zbs` extensions are not present.
