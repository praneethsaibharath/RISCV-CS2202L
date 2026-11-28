# Arithmetic & Execution Units (`arith/`)

Return to [Root README](../../../README.md).

`integration/modules/arith/` houses three distinct execution subsystems sharing one directory. Each has its own dedicated architectural README under [docs/features/](../../../docs/features/):

| Subsystem | Source File(s) | Documentation |
|---|---|---|
| RV32I ALU + Zbb Bit Manipulation | [alu_zbb.v](alu_zbb.v) | [docs/features/alu-zbb/README.md](../../../docs/features/alu-zbb/README.md) |
| RV32M Multiplier (DSP48E1 / Radix-4 Booth) & Restoring Divider | [multiplier_unit.v](multiplier_unit.v), [multiplier_dsp.v](multiplier_dsp.v), [booth_radix4_multiplier.v](booth_radix4_multiplier.v), [divider_unit.v](divider_unit.v) | [docs/features/rv32m-muldiv/README.md](../../../docs/features/rv32m-muldiv/README.md) |
| RV32F Single-Precision IEEE-754 FPU | [fpu_single_core.v](fpu_single_core.v) | [docs/features/rv32f-fpu/README.md](../../../docs/features/rv32f-fpu/README.md) |
