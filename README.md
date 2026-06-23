# lljit

`lljit` is an experimental Python package for exposing LLVM ORC LLJIT through a small native `extern "C"` ABI and Python `ctypes` wrappers.

The current repository includes a minimal LLJIT binding that can compile textual LLVM IR, look up a JIT symbol, and call it from Python.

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

On this machine `setup.py` defaults to Homebrew LLVM at `/opt/homebrew/opt/llvm/lib/cmake/llvm`. If LLVM is installed elsewhere, pass `LLVM_DIR=/path/to/llvm/lib/cmake/llvm`.
