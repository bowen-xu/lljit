> **Language**: **English** · [简体中文](README.zh-CN.md)

# lljit

`lljit` is an experimental Python package exposing LLVM ORC LLJIT through a narrow native `extern "C"` ABI and Python `ctypes` wrappers, built primarily as the JIT and native IR backend for the [Cy programming language](https://github.com/bowen-xu/cy-lang).

## Features

- Narrow native `extern "C"` ABI over LLVM ORC LLJIT
- Python facade (`lljit.LLJIT`, `lljit.Library`, and unwind-safe `EntryFunction` wrappers)
- ORC-shaped namespace (`lljit.orc`) and native LLVM IR producer APIs
- Runtime helper APIs for attaching host symbols and exception handling support
- Object inspection utilities for symbols, sections, relocations, and unwind-section metadata

Implementation status and architecture notes are maintained in [`docs/implementation-status.md`](docs/implementation-status.md) and [`docs/cy-lang-integration.md`](docs/cy-lang-integration.md).

## Prerequisites

- Python `>= 3.10`
- CMake and a C++17 compiler
- LLVM installation with CMake package files (`LLVMConfig.cmake`)

CMake discovers LLVM through standard `find_package(LLVM)`. If LLVM is not on the default search path, pass `LLVM_DIR`:

```bash
export LLVM_DIR=/path/to/llvm/lib/cmake/llvm
```

## Installation

Editable or standard PEP 517 install:

```bash
pip install -e . --no-build-isolation
```

Or build and install a wheel:

```bash
python -m pip wheel . --no-build-isolation -w dist
python -m pip install dist/lljit-*.whl
```

Smoke-test the installation:

```bash
python -c "from lljit.verify import verify_smoke; print(verify_smoke().format())"
python examples/jit_add.py
```

Expected output from `examples/jit_add.py`:

```text
add_i64(40, 2) = 42
```

## Quick Example

```python
import ctypes
import lljit

ir = """
define i64 @add_i64(i64 %a, i64 %b) {
entry:
  %sum = add i64 %a, %b
  ret i64 %sum
}
"""

with lljit.LLJIT() as jit:
    lib = jit.create_library("math")
    lib.add_ir(ir)
    add_i64 = lib.function("add_i64", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])
    assert add_i64(40, 2) == 42
```

For entrypoints that may throw/unwind, use `EntryFunction` instead of invoking through a raw `ctypes` frame:

```python
with lljit.LLJIT() as jit:
    jit.add_ir("math", ir)
    entry = jit.entry_function("add_i64", lljit.EntrySignature.i64_i64_i64())
    assert entry.call_or_raise(40, 2) == 42
```

## Running Tests

```bash
PYTHONPATH=src python -m pytest -q tests
```

## Documentation

- [Cy Integration Design](docs/cy-lang-integration.md)
- [Development Guide](docs/development.md)
- [Implementation Status](docs/implementation-status.md)
- [LLVM 22 API Coverage](docs/api-coverage-llvm-22.md)
- [C++ Coding Standard](docs/contributing/cpp-coding-standard.md) · [ctypes Coding Standard](docs/contributing/ctypes-coding-standard.md)

## License

Licensed under the [MIT License](LICENSE).
