# Fuzz Testing for GBAtoPy Disassembler

This directory contains fuzz targets for testing the GBA disassembler.

## Setup

Install cargo-fuzz:

```bash
cargo install cargo-fuzz
```

## Smoke Test

The `smoke_test` target generates random 4-byte sequences and attempts to decode
them as ARM instructions. This verifies the disassembler doesn't panic on
arbitrary input.

### Run with specific number of iterations:

```bash
cd crates/gbatopy-disasm
cargo fuzz run smoke_test -- -runs=1000
```

### Run indefinitely (until Ctrl+C):

```bash
cargo fuzz run smoke_test
```

### Run with memory error detection:

```bash
cargo fuzz run smoke_test -- -detect_undefined=1
```

## What It Tests

- ARM instruction decoding with arbitrary bit patterns
- No panics or crashes on invalid input
- Valid opcode strings are always produced
- Address calculations remain within bounds

## Expected Behavior

The fuzzer should run without panicking. If the disassembler encounters
an edge case it can't handle, it should return an "UNKNOWN" or "UNDEFINED"
opcode rather than crashing.

If a panic occurs, cargo-fuzz will save the crashing input in the corpus
directory for analysis.
