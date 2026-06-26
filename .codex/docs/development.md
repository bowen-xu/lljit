# Development Setup

This project uses a native `extern "C"` library loaded from Python through `ctypes`.

## Required tools

Check Python:

```bash
python --version
```

Check CMake:

```bash
cmake --version
```

Check the C++ compiler:

```bash
c++ --version
```

Check Python build/test packages:

```bash
python -m pip show scikit-build-core
```

Check LLVM. On this machine LLVM is installed through Homebrew but is not on `PATH`:

```bash
/opt/homebrew/opt/llvm/bin/llvm-config --version
/opt/homebrew/opt/llvm/bin/llvm-config --components
```

Use this CMake package path when building:

```bash
export LLVM_DIR=/opt/homebrew/opt/llvm/lib/cmake/llvm
```

## Current local verification

This workspace has been verified with:

```text
Python: 3.12.7
CMake: 3.29.2
C++ compiler: Apple clang 17.0.0
LLVM: 22.1.8 at /opt/homebrew/opt/llvm
scikit-build-core: 0.12.1
```

Important local note:

```text
llvm-config is not on PATH.
Use /opt/homebrew/opt/llvm/bin/llvm-config or pass LLVM_DIR to CMake.
```

The initial CMake integration needs both C and CXX enabled because LLVM's CMake package runs C header checks for optional dependencies.

The native library is built as standard C++23 with compiler extensions disabled.

The native build links LLVM Object support so diagnostics can inspect object bytes and object files without shelling out to `llvm-objdump`.

## Direct Python LLJIT loop with setup.py

This is the simplest loop for checking that Python can build the native library, install `lljit` into the current Python environment, create an LLJIT engine, add LLVM IR, look up a function, and call the JIT-compiled function from Python:

```bash
cd /Users/bowenxu/Codes/cy-lang/lljit
python setup.py install
python examples/jit_add.py
```

PEP 517 wheel build check, without network/build isolation:

```bash
python -m pip wheel . --no-build-isolation -w /private/tmp/lljit-wheel-test
```

Source distribution check:

```bash
python -m build --sdist --no-isolation --outdir /private/tmp/lljit-sdist-test
python -m pip wheel /private/tmp/lljit-sdist-test/lljit-0.0.0.tar.gz --no-build-isolation -w /private/tmp/lljit-wheel-from-sdist
```

Wheel install smoke check in a clean CPython 3.12 venv:

```bash
python -m venv /private/tmp/lljit-wheel-venv312
/private/tmp/lljit-wheel-venv312/bin/python -m pip install /private/tmp/lljit-wheel-test/lljit-0.0.0-cp312-cp312-macosx_26_0_arm64.whl
/private/tmp/lljit-wheel-venv312/bin/python -c "from lljit.verify import verify_smoke; print(verify_smoke().format())"
```

Expected output:

```text
add_i64(40, 2) = 42
```

The example calls this minimal user-facing interface:

```python
with lljit.LLJIT() as jit:
    jit.add_ir("add_module", IR)
    add_i64 = jit.function("add_i64", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])
    print(add_i64(40, 2))
```

`setup.py install` uses the current Python interpreter. If you are using conda, activate the target conda environment first and then run the same command:

```bash
conda activate <env-name>
cd /Users/bowenxu/Codes/cy-lang/lljit
python setup.py install
python examples/jit_add.py
```

On this machine `setup.py` defaults to Homebrew LLVM at `/opt/homebrew/opt/llvm/lib/cmake/llvm`. If LLVM is installed elsewhere, pass `LLVM_DIR`:

```bash
LLVM_DIR=/path/to/llvm/lib/cmake/llvm python setup.py install
```

If using an LLVM build that ships LLD headers and libraries, provide them with
environment variables before rebuilding. `setup.py` forwards these values to
CMake. CMake also auto-probes the common standalone Homebrew prefixes
`/opt/homebrew/opt/lld` and `/usr/local/opt/lld`, so installing a separate LLD
package there should make the in-process Mach-O linker available without
manually spelling out each library path.

```bash
lld_DIR=/path/to/lld/lib/cmake/lld \
  python setup.py build_ext --inplace

CMAKE_PREFIX_PATH=/path/to/lld/install \
  python setup.py build_ext --inplace

LLJIT_LLD_ROOT=/path/to/lld/install \
  python setup.py build_ext --inplace

LLJIT_LLD_INCLUDE_DIR=/path/to/lld/include \
LLJIT_LLD_LIBRARY_DIR=/path/to/lld/lib \
  python setup.py build_ext --inplace

LLJIT_LLD_INCLUDE_DIR=/path/to/lld/include \
LLJIT_LLD_COMMON_LIBRARY=/path/to/liblldCommon.a \
LLJIT_LLD_MACHO_LIBRARY=/path/to/liblldMachO.a \
  python setup.py build_ext --inplace
```

Uninstall from the same Python environment:

```bash
python setup.py uninstall
```

For development only, `build_ext --inplace` is still available:

```bash
python setup.py build_ext --inplace
PYTHONPATH=src python examples/jit_add.py
```

Run the source test suite:

```bash
PYTHONPATH=src python -m unittest discover -s tests -p 'test_*.py'
```

Current expected result:

```text
Ran 206 tests
OK
```

After `python setup.py install`, a direct low-level ORC smoke check should also work:

```bash
python -c 'import ctypes; from lljit import orc; ir="define i64 @answer() {\nentry:\n  ret i64 42\n}\n"; b=orc.LLJITBuilder(); b.set_codegen_opt_level(2); jit=b.create(); jd=jit.create_jit_dylib("install_layering"); jit.add_ir_module(jd, orc.parse_ir(orc.ThreadSafeContext(), ir)); sym=jit.lookup(jd, "answer"); print(ctypes.CFUNCTYPE(ctypes.c_int64)(sym.address)()); jit.close()'
```

Expected output:

```text
42
```

The installed package should also support explicit `JITDylib` search-order lookup:

```bash
python -c 'import ctypes; from lljit import orc; ir="define i64 @ordered_answer() {\nentry:\n  ret i64 42\n}\n"; jit=orc.LLJITBuilder().create(); first=jit.create_jit_dylib("first"); second=jit.create_jit_dylib("second"); jit.add_ir_module(second, orc.parse_ir(orc.ThreadSafeContext(), ir)); sym=jit.lookup([first, second], "ordered_answer"); print(ctypes.CFUNCTYPE(ctypes.c_int64)(sym.address)()); jit.close()'
```

Expected output:

```text
42
```

## Object diagnostics check

After installing or building in place, object diagnostics can be called directly from Python:

```python
import lljit

inspection = lljit.inspect_object_file("path/to/file.o")
print(inspection.format_summary())
print([symbol.name for symbol in inspection.symbols])
```

The runtime diagnostics API does not require `llvm-objdump`. Tests use `llvm-as` and `llc -filetype=obj` only to generate sample objects.

## Native smoke loop

Use this if you only want to verify that Python can load the native library and query LLVM metadata:

```bash
python examples/verify_smoke.py
```

You can also call the verification function directly:

```bash
python -c "import lljit; print(lljit.verify_smoke().format())"
```

Expected current smoke output:

```text
lljit smoke verification: ok
native library: /Users/bowenxu/Codes/cy-lang/lljit/src/lljit/liblljit_native.dylib
native ABI version: 40
native package version: 0.0.0
LLVM version: 22.1.8
LLVM version tuple: (22, 1, 8)
default triple: arm64-apple-darwin25.3.0
```

## Editable install loop

Create a local virtual environment that can see the already-installed build tools:

```bash
python -m venv --system-site-packages .venv
```

Install the package in editable mode without build isolation:

```bash
.venv/bin/python -m pip install -e . --no-build-isolation -Ccmake.define.LLVM_DIR=/opt/homebrew/opt/llvm/lib/cmake/llvm
```

Run tests:

```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p 'test_*.py'
```

The current source-tree test loop is:

```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p 'test_*.py'
```

Expected current result:

```text
Ran 206 tests
OK
```

The materialization and static archive tests require `llvm-as`, `llc`, and `llvm-ar`. On this machine they are resolved from:

```text
/opt/homebrew/opt/llvm/bin/llvm-as
/opt/homebrew/opt/llvm/bin/llc
/opt/homebrew/opt/llvm/bin/llvm-ar
```

Run a direct smoke import:

```bash
.venv/bin/python -c "import lljit; print(lljit.llvm_version()); print(lljit.default_triple())"
```

Expected current direct import output:

```text
22.1.8
arm64-apple-darwin25.3.0
```

## Implementation status

The active design is tracked in `.codex/cy-lang-lljit-design.md`. The old
public-package design in `.codex/design.md` is deprecated.

Current implementation coverage and known gaps are tracked in:

```text
.codex/docs/implementation-status.md
.codex/docs/api-coverage-llvm-22.md
```
