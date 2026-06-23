# lljit

`lljit` is an experimental Python package for exposing LLVM ORC LLJIT through a small native `extern "C"` ABI and Python `ctypes` wrappers.

The current repository includes an in-progress LLJIT binding with:

- a native `extern "C"` ABI over LLVM ORC LLJIT
- a stable Python facade (`lljit.LLJIT`, `lljit.Library`, safe entry wrappers)
- an initial ORC-shaped namespace (`lljit.orc`)
- small runtime helper APIs for attaching host symbols
- object diagnostics for symbols, sections, relocations, and unwind-section metadata

Implementation status is tracked in `.codex/docs/implementation-status.md`.

## Local install check

Use the Python interpreter or conda environment you want to install into:

```bash
cd /Users/bowenxu/Codes/cy-lang/lljit
python setup.py install
python examples/jit_add.py
```

Expected output:

```text
add_i64(40, 2) = 42
```

Uninstall from the same Python environment:

```bash
python setup.py uninstall
```

CMake discovers LLVM through normal CMake package discovery. On this machine it also falls back to Homebrew LLVM at `/opt/homebrew/opt/llvm/lib/cmake/llvm` when `LLVM_DIR` is not set. If LLVM is installed elsewhere, pass `LLVM_DIR=/path/to/llvm/lib/cmake/llvm`.

The PEP 517 wheel path is also expected to work locally:

```bash
python -m pip wheel . --no-build-isolation -w /private/tmp/lljit-wheel-test
python -m pip install /private/tmp/lljit-wheel-test/lljit-*.whl
python -c "from lljit.verify import verify_smoke; print(verify_smoke().format())"
```


## Quick facade example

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

For may-throw entrypoints, use `EntryFunction` instead of calling through a raw `ctypes` frame:

```python
with lljit.LLJIT() as jit:
    jit.add_ir("math", ir)
    entry = jit.entry_function("add_i64", lljit.EntrySignature.i64_i64_i64())
    assert entry.call_or_raise(40, 2) == 42
```
