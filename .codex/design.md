# DEPRECATED: lljit Complete Public Package Design

This document is deprecated.

It records the previous direction: building `lljit` as a broad public Python
package that exposes most ORC / LLJIT capabilities. The current project
direction is narrower: use the `lljit` submodule as a Cy-specific native JIT
backend and expose only the interfaces needed by cy-lang.

The active design is now:

- `.codex/cy-lang-lljit-design.md`

Keep this document only as historical context and as a source of reusable
technical notes. Do not use it as the implementation target unless the project
explicitly returns to the public-package plan.

## 1. Project Positioning

`lljit` is a public Python package that exposes LLVM ORC LLJIT to Python.

The package has two equal goals:

1. Provide a broad, low-level Python binding for ORC LLJIT concepts so advanced users can access LLJIT power directly.
2. Provide stable, Pythonic convenience APIs for common JIT use cases such as adding LLVM IR, loading object files, resolving symbols, and calling JIT-compiled functions from Python.

The package should not be designed only around Cy. Cy is one consumer. The public package should be useful to compiler authors, runtime authors, language experimenters, testing tools, and Python users who need direct JIT access.

## 2. Design Principles

### 2.1 Expose ORC Concepts, Do Not Hide Them Entirely

The low-level API must expose actual ORC concepts:

- `ExecutionSession`
- `LLJIT`
- `LLJITBuilder`
- `JITDylib`
- `ResourceTracker`
- `ThreadSafeContext`
- `ThreadSafeModule`
- `JITEvaluatedSymbol`
- symbol flags
- generators
- link order
- materialization
- transforms
- object and IR layers where practical

This is necessary for users who want complete LLJIT control.

### 2.2 Keep a Stable High-Level Facade

Most users should not need to understand `ThreadSafeModule`, symbol string pools, ORC materialization, or resource trackers.

The high-level API should provide stable, documented behavior:

- add IR
- add bitcode
- add object bytes
- add object files
- add symbols
- expose current-process symbols
- lookup functions
- call functions through `ctypes`
- unload JIT libraries

The facade can use the low-level API internally.

### 2.3 Track LLVM Major Versions Explicitly

LLVM ORC APIs change across major versions. `lljit` must not pretend that one binding can be stable across arbitrary LLVM versions.

Version policy:

```text
lljit 20.x -> LLVM 20.x
lljit 21.x -> LLVM 21.x
```

Patch releases may add Python helpers, bug fixes, diagnostics, and platform support without changing the LLVM major target.

### 2.4 Prefer Correct Ownership Over Convenience

JIT code addresses are unsafe if ownership is unclear. The design must make these rules explicit:

- A JIT function address is valid only while its owning resource remains alive.
- Unloading a `ResourceTracker` invalidates symbols produced by it.
- Closing `LLJIT` invalidates all libraries and addresses.
- High-level callable wrappers must retain the owning library or engine.

### 2.5 Python Is Not the Error Boundary

LLVM `Error` and `Expected<T>` must be consumed in C++ and converted into Python exceptions. LLVM assertion failures or aborts must not be normal error paths.

## 3. Package Layout

Target structure:

```text
lljit/
  pyproject.toml
  CMakeLists.txt
  README.md
  LICENSE
  docs/
    index.md
    install.md
    versioning.md
    low-level-orc.md
    high-level-lljit.md
    ownership.md
    symbol-resolution.md
    exceptions-and-eh.md
    packaging.md
  src/
    lljit/
      __init__.py
      _version.py
      errors.py
      facade.py
      ctypes.py
      diagnostics.py
      runtime.py
      orc/
        __init__.py
        enums.py
        symbols.py
        ownership.py
    native/
      c_api.cpp
      c_api.h
      c_handles.cpp
      c_handles.h
      errors.cpp
      errors.h
      module_parse.cpp
      module_parse.h
      orc_core.cpp
      orc_core.h
      orc_lljit.cpp
      orc_lljit.h
      orc_symbols.cpp
      orc_symbols.h
      orc_generators.cpp
      orc_generators.h
      orc_transforms.cpp
      orc_transforms.h
      facade_api.cpp
      facade_api.h
  tests/
    test_import.py
    test_low_level_lljit.py
    test_facade.py
    test_ownership.py
    test_symbols.py
    test_object_files.py
    test_jitdylib.py
    test_errors.py
    test_eh.py
```

## 4. Implementation Technology

### 4.1 Binding Layer

Use a native `extern "C"` ABI plus Python standard-library `ctypes` wrappers.

The C++ layer uses LLVM ORC / LLJIT directly. The public ABI exposes opaque handles, plain integers, byte buffers, and explicit error objects. Python builds the object-oriented API on top of that ABI.

Native implementation standard:

- The native library is built as standard C++23.
- Compiler-specific C++ extensions are disabled in normal builds.
- The exported ABI remains C-compatible even though the implementation uses C++23 internally.
- Public headers must not expose C++ templates, exceptions, STL types, LLVM C++ types, or name-mangled C++ symbols.

Implementation discipline:

- Build from whole to part: establish ownership, lifecycle, and error contracts for the core ORC objects before exposing specialized convenience APIs.
- Build from outline to detail: first expose stable handles and query operations, then add mutation, callback, lazy materialization, and platform-specific behavior.
- Build from trunk to branch: prioritize `LLJIT`, `ExecutionSession`, `JITDylib`, `ResourceTracker`, `ThreadSafeContext`, `ThreadSafeModule`, `JITTargetMachineBuilder`, and `MangleAndInterner` before object cache, transforms, custom materialization units, lazy JIT, and EH probes.
- Keep responsibilities concentrated: native code owns LLVM objects, move-only values, `Expected<T>`/`Error` consumption, callback trampolines, and platform ABI details; Python owns user-facing object composition, lifetime wrappers, argument validation, and exception classes.
- Keep layers decoupled: the low-level `lljit.orc` layer should not depend on the stable facade; the facade may depend on low-level/native primitives only through small internal helpers.
- Add abstractions only where they clarify ownership or reduce repeated native-call boilerplate. Avoid broad manager objects that obscure which LLVM object owns which resource.

Recommended stack:

- `scikit-build-core`
- `CMake`
- LLVM CMake package discovery, with `llvm-config` fallback

Reasoning:

- ORC APIs use C++ ownership, move-only types, callbacks, `Expected<T>`, `Error`, `unique_ptr`, and `ThreadSafeModule`.
- A pure `extern "C"` ABI minimizes Python-side dependencies. Runtime loading can use `ctypes`, which is part of the Python standard library.
- Opaque handles make ABI ownership explicit and avoid exposing C++ templates, exceptions, RTTI, or name mangling to Python.
- The cost is manual: the native layer must define handles for `ExecutionSession`, `LLJIT`, `JITDylib`, `ResourceTracker`, `ThreadSafeModule`, callbacks, and every owned/moved ORC object.
- The C ABI should be treated as the stable native boundary. Python classes are wrappers, not the source of native ownership.

### 4.2 What `scikit-build-core` Provides

`scikit-build-core` is a PEP 517 Python build backend that lets a Python package use CMake as its native build system.

For `lljit`, it would handle:

- building the C++ extension when users run `pip install .`
- passing Python extension settings to CMake
- integrating `pyproject.toml` metadata with CMake builds
- producing source distributions and wheels
- working with LLVM discovery inside a standard Python packaging flow

It does not replace CMake. It is the bridge between Python packaging and CMake.

### 4.3 Native Module Shape

One native shared library should back the package:

```python
from lljit._loader import native
```

Python modules call the native library through `ctypes` and expose typed wrappers.

The C++ layer owns all LLVM objects. Python objects hold opaque native handles, not LLVM raw pointers. Resolved executable addresses are returned as integers.

Suggested library names:

- macOS: `liblljit_native.dylib`
- Linux: `liblljit_native.so`
- Windows later: `lljit_native.dll`

The loader should locate the library relative to the installed Python package, not via global system search paths.

### 4.4 C ABI Shape

All exported native functions should use simple C-compatible types:

```c
typedef struct lljit_engine lljit_engine_t;
typedef struct lljit_jitdylib lljit_jitdylib_t;
typedef struct lljit_resource_tracker lljit_resource_tracker_t;
typedef struct lljit_thread_safe_context lljit_thread_safe_context_t;
typedef struct lljit_thread_safe_module lljit_thread_safe_module_t;
typedef struct lljit_error lljit_error_t;

typedef struct lljit_engine_options {
    const char* target_triple;
    const char* cpu;
    const char* features;
    int opt_level;
    int use_jitlink;
    int expose_current_process_symbols;
} lljit_engine_options_t;

typedef struct lljit_result_u64 {
    int ok;
    uint64_t value;
    lljit_error_t* error;
} lljit_result_u64_t;

lljit_engine_t* lljit_engine_create(const lljit_engine_options_t* options, lljit_error_t** error);
void lljit_engine_destroy(lljit_engine_t* engine);

lljit_result_u64_t lljit_lookup(lljit_engine_t* engine, const char* symbol);
void lljit_error_destroy(lljit_error_t* error);
const char* lljit_error_message(const lljit_error_t* error);
```

Rules:

- Native functions never throw across the C ABI.
- Native functions return status/result structs or write errors into `lljit_error_t**`.
- Every returned native object has a matching destroy/remove function.
- C strings returned by native code must have documented ownership.
- Python wrappers must convert every failed native call into a Python exception.

### 4.5 EH and Safe Entry C ABI

Exception handling support must be visible at the native ABI boundary. The package should not rely on undocumented behavior or accidental platform defaults.

Required C ABI surface:

```c
typedef struct lljit_eh_capabilities {
    int jitlink_enabled;
    int supports_eh_frame_registration;
    int supports_platform_unwind;
    int supports_native_throw_through_jit;
    const char* platform_abi;
} lljit_eh_capabilities_t;

typedef struct lljit_call_result_i64 {
    int ok;
    int uncaught_exception;
    int64_t value;
    lljit_error_t* error;
} lljit_call_result_i64_t;

lljit_eh_capabilities_t lljit_engine_eh_capabilities(lljit_engine_t* engine);

int lljit_engine_add_symbol(
    lljit_engine_t* engine,
    const char* name,
    uint64_t address,
    lljit_error_t** error);

int lljit_engine_add_dynamic_library(
    lljit_engine_t* engine,
    const char* path,
    lljit_error_t** error);

lljit_call_result_i64_t lljit_call_i64_0_catching(
    lljit_engine_t* engine,
    uint64_t function_address);
```

The exact family of `lljit_call_*_catching` functions can grow over time. Their purpose is to keep C++ exceptions inside the native layer. C++ carrier exceptions must not unwind through Python `ctypes` frames.

Rules:

- `use_jitlink` should default to enabled on platforms where JITLink EH frame registration is required for reliable unwinding.
- EH capability probes must be runtime checks, not only compile-time macros.
- If EH frame registration is unavailable, the package may still support non-EH JIT use, but EH support must report false.
- Safe entry wrappers catch native exceptions and convert them into result/error objects.
- Direct `ctypes` calls to arbitrary JIT addresses are allowed for no-throw functions, but docs must warn that throwing through Python is unsupported.

## 5. Public API Overview

The public API has three layers.

### 5.1 Top-Level Convenience API

```python
from lljit import LLJIT

jit = LLJIT()
lib = jit.add_ir("math", ir_text)
addr = lib.lookup("add_i64")
fn = jit.ctypes_function(addr, restype=int, argtypes=[int, int])
assert fn(1, 2) == 3
```

Top-level exports:

```python
from lljit import (
    LLJIT,
    LLJITOptions,
    Library,
    EHCapabilities,
    EntrySignature,
    EntryFunction,
    EntryResult,
    JITFunction,
    LLJITError,
    LLVMError,
    SymbolNotFoundError,
    ModuleParseError,
    LinkError,
    InvalidStateError,
    llvm_version,
    default_triple,
    host_target_info,
)
```

### 5.2 Low-Level ORC API

```python
from lljit import orc

builder = orc.LLJITBuilder()
builder.set_jit_link_enabled(True)

jit = builder.create()
jd = jit.main_jit_dylib

ctx = orc.ThreadSafeContext()
mod = orc.parse_ir(ctx, ir_text)
tracker = jit.add_ir_module(jd, mod)

sym = jit.lookup(jd, "foo")
addr = sym.address
```

### 5.3 Diagnostics API

```python
from lljit import diagnostics

report = diagnostics.inspect_object_file("module.o")
print(report.sections)
print(report.symbols)
```

Diagnostics are optional helpers. They should not become required for normal JIT use.

## 6. High-Level Facade Design

### 6.1 `LLJIT`

```python
class LLJIT:
    def __init__(
        self,
        *,
        target_triple: str | None = None,
        cpu: str | None = None,
        features: str | None = None,
        opt_level: int | None = None,
        use_jitlink: bool | None = None,
        process_symbols: bool = False,
    ) -> None: ...

    @property
    def target_triple(self) -> str: ...

    @property
    def data_layout(self) -> str: ...

    @property
    def closed(self) -> bool: ...

    def add_ir(self, name: str, ir: str | bytes) -> Library: ...
    def add_bitcode(self, name: str, data: bytes) -> Library: ...
    def add_object(self, name: str, data: bytes) -> Library: ...
    def add_object_file(self, name: str, path: str) -> Library: ...

    def create_library(self, name: str) -> Library: ...
    def get_library(self, name: str) -> Library: ...

    def add_symbol(self, name: str, address: int) -> None: ...
    def add_symbols(self, symbols: dict[str, int]) -> None: ...
    def add_process_symbols(self) -> None: ...
    def load_dynamic_library(self, path: str) -> None: ...
    def eh_capabilities(self) -> EHCapabilities: ...

    def lookup(self, symbol: str, *, library: str | Library | None = None) -> int: ...
    def lookup_many(
        self,
        symbols: list[str],
        *,
        library: str | Library | None = None,
    ) -> dict[str, int]: ...

    def ctypes_function(self, address: int, restype, argtypes, *, owner=None): ...
    def entry_function(self, address: int, signature: EntrySignature, *, owner=None) -> EntryFunction: ...
    def close(self) -> None: ...
```

`LLJIT` facade owns a low-level `orc.LLJIT`.

### 6.2 `Library`

```python
class Library:
    @property
    def name(self) -> str: ...

    @property
    def closed(self) -> bool: ...

    def add_ir(self, ir: str | bytes) -> None: ...
    def add_bitcode(self, data: bytes) -> None: ...
    def add_object(self, data: bytes) -> None: ...
    def add_object_file(self, path: str) -> None: ...

    def lookup(self, symbol: str) -> int: ...
    def lookup_many(self, symbols: list[str]) -> dict[str, int]: ...
    def function(self, symbol: str, restype, argtypes): ...
    def entry_function(self, symbol: str, signature: EntrySignature): ...
    def unload(self) -> None: ...
```

Each `Library` maps to a named `JITDylib` plus one or more `ResourceTracker` instances.

The high-level facade may hide multiple trackers behind one `Library`, but it must guarantee that unloading the library invalidates all resources added through that library.

### 6.3 Callable Wrapper

`ctypes_function()` should not return a bare `ctypes` function if doing so loses ownership.

Recommended:

```python
class JITFunction:
    @property
    def address(self) -> int: ...

    @property
    def owner(self): ...

    def __call__(self, *args): ...
```

Internally it wraps `ctypes.CFUNCTYPE` and stores an owner reference.

### 6.4 Safe Entry Wrapper

JIT functions that may throw must not be called directly through `ctypes.CFUNCTYPE`, because a C++ exception crossing a Python frame is undefined behavior.

The high-level facade should expose safe entry wrappers:

```python
entry = lib.entry_function("main", lljit.EntrySignature.i64_0())
result = entry()

if result.ok:
    print(result.value)
else:
    print(result.error)
```

Design:

```python
class EHCapabilities:
    jitlink_enabled: bool
    supports_eh_frame_registration: bool
    supports_platform_unwind: bool
    supports_native_throw_through_jit: bool
    platform_abi: str

class EntryResult:
    ok: bool
    value: object | None
    uncaught_exception: bool
    error: LLJITError | None

class EntryFunction:
    address: int
    owner: object
    signature: EntrySignature

    def __call__(self, *args) -> EntryResult: ...
```

The first supported entry signatures can be narrow, for example `i64()`, `void()`, and `i32()`. More signatures can be added after the ABI pattern is stable.

### 6.5 High-Level Facade Completeness Policy

The high-level facade is not meant to expose every ORC API. It is complete when it covers the stable workflows expected by Python users and language-runtime authors.

Required facade coverage:

| Area | Required API |
| --- | --- |
| Engine lifecycle | `LLJIT(...)`, context manager support, `close()`, `closed`, deterministic cleanup. |
| Target info | `target_triple`, `data_layout`, `eh_capabilities()`, version helpers. |
| Library lifecycle | `create_library()`, `get_library()`, `Library.unload()`, library state checks. |
| Input formats | `add_ir`, `add_bitcode`, `add_object`, `add_object_file` on both engine and library. |
| Symbol registration | `add_symbol`, `add_symbols`, `add_process_symbols`, `load_dynamic_library`. |
| Symbol lookup | `lookup`, `lookup_many`, library-scoped lookup, clear `SymbolNotFoundError`. |
| Callable wrappers | `JITFunction`, `ctypes_function()`, owner-retaining no-throw calls. |
| Safe entry calls | `EntrySignature`, `EntryFunction`, `EntryResult`, catching native entry wrappers. |
| Ownership safety | owner retention, invalid-state checks, no silent use-after-unload. |
| Error conversion | all native failures become documented Python exceptions. |

The concrete user-facing facade interfaces are listed in the next section. The first release can implement a narrow entry signature set, but unsupported signatures must fail explicitly with a clear error.

### 6.6 Second-Layer User-Facing API To Implement

This section is the implementation checklist for the stable facade layer. These APIs are intended for normal users and language-runtime authors. They should remain stable across patch releases and should not expose ORC internals unless explicitly documented.

#### Top-Level Construction and Helpers

```python
@dataclass(frozen=True)
class LLJITOptions:
    target_triple: str | None = None
    cpu: str | None = None
    features: str | None = None
    opt_level: int | None = None
    use_jitlink: bool | None = None
    process_symbols: bool = False
    auto_mangle: bool = True

def llvm_version() -> str: ...
def default_triple() -> str: ...
def host_target_info() -> HostTargetInfo: ...
```

`LLJITOptions` is optional syntactic sugar around the `LLJIT(...)` constructor. It is useful for reproducible engine configuration and test fixtures.

#### `LLJIT`

```python
class LLJIT:
    def __init__(
        self,
        options: LLJITOptions | None = None,
        *,
        target_triple: str | None = None,
        cpu: str | None = None,
        features: str | None = None,
        opt_level: int | None = None,
        use_jitlink: bool | None = None,
        process_symbols: bool | None = None,
        auto_mangle: bool | None = None,
    ) -> None: ...

    def __enter__(self) -> LLJIT: ...
    def __exit__(self, exc_type, exc, tb) -> None: ...

    @property
    def options(self) -> LLJITOptions: ...

    @property
    def closed(self) -> bool: ...

    @property
    def target_triple(self) -> str: ...

    @property
    def data_layout(self) -> str: ...

    @property
    def main_library(self) -> Library: ...

    def list_libraries(self) -> list[str]: ...
    def create_library(
        self,
        name: str,
        *,
        link_against: list[str | Library] | None = None,
        replace: bool = False,
    ) -> Library: ...
    def get_library(self, name: str) -> Library: ...
    def remove_library(self, name: str | Library) -> None: ...

    def add_ir(
        self,
        name: str,
        ir: str | bytes,
        *,
        library: str | Library | None = None,
        verify: bool = True,
    ) -> Library: ...
    def add_bitcode(
        self,
        name: str,
        data: bytes,
        *,
        library: str | Library | None = None,
    ) -> Library: ...
    def add_object(
        self,
        name: str,
        data: bytes,
        *,
        library: str | Library | None = None,
    ) -> Library: ...
    def add_object_file(
        self,
        name: str,
        path: str,
        *,
        library: str | Library | None = None,
    ) -> Library: ...

    def add_symbol(
        self,
        name: str,
        address: int,
        *,
        library: str | Library | None = None,
        exported: bool = True,
        weak: bool = False,
        mangle: bool | None = None,
    ) -> None: ...
    def add_symbols(
        self,
        symbols: dict[str, int],
        *,
        library: str | Library | None = None,
        exported: bool = True,
        mangle: bool | None = None,
    ) -> None: ...
    def add_process_symbols(
        self,
        *,
        library: str | Library | None = None,
        global_prefix: str | None = None,
    ) -> None: ...
    def load_dynamic_library(
        self,
        path: str,
        *,
        library: str | Library | None = None,
        global_prefix: str | None = None,
    ) -> RuntimeLibrary: ...

    def lookup(
        self,
        symbol: str,
        *,
        library: str | Library | None = None,
        mangle: bool | None = None,
    ) -> int: ...
    def lookup_many(
        self,
        symbols: list[str],
        *,
        library: str | Library | None = None,
        mangle: bool | None = None,
    ) -> dict[str, int]: ...
    def find_symbol(
        self,
        symbol: str,
        *,
        library: str | Library | None = None,
        mangle: bool | None = None,
    ) -> int | None: ...

    def function(
        self,
        symbol: str,
        restype,
        argtypes,
        *,
        library: str | Library | None = None,
        mangle: bool | None = None,
    ) -> JITFunction: ...
    def ctypes_function(self, address: int, restype, argtypes, *, owner=None) -> JITFunction: ...

    def entry_function(
        self,
        symbol_or_address: str | int,
        signature: EntrySignature,
        *,
        library: str | Library | None = None,
        mangle: bool | None = None,
        owner=None,
    ) -> EntryFunction: ...

    def eh_capabilities(self) -> EHCapabilities: ...
    def require_eh(self) -> EHCapabilities: ...
    def close(self) -> None: ...
```

Behavioral rules:

- Constructor keyword arguments override `LLJITOptions` fields. Boolean keyword arguments use `None` as the "not supplied" sentinel so callers can explicitly override an option value to either `False` or `True`.
- `auto_mangle=True` means high-level symbol APIs accept logical symbol names by default.
- `create_library(..., replace=False)` raises if the name already exists.
- `remove_library()` unloads all resources owned by that `Library`.
- `add_ir()` on the engine creates or uses a named library and returns it.
- `find_symbol()` returns `None`; `lookup()` raises `SymbolNotFoundError`.
- `function()` and `ctypes_function()` are for no-throw calls.
- `entry_function()` is required for may-throw top-level calls.
- `require_eh()` raises if the engine cannot support native throw-through-JIT on the current platform.

#### `Library`

```python
class Library:
    @property
    def name(self) -> str: ...

    @property
    def closed(self) -> bool: ...

    @property
    def engine(self) -> LLJIT: ...

    def add_ir(self, ir: str | bytes, *, verify: bool = True) -> Library: ...
    def add_bitcode(self, data: bytes) -> Library: ...
    def add_object(self, data: bytes) -> Library: ...
    def add_object_file(self, path: str) -> Library: ...

    def add_symbol(
        self,
        name: str,
        address: int,
        *,
        exported: bool = True,
        weak: bool = False,
        mangle: bool | None = None,
    ) -> None: ...
    def add_symbols(
        self,
        symbols: dict[str, int],
        *,
        exported: bool = True,
        mangle: bool | None = None,
    ) -> None: ...
    def add_process_symbols(self, *, global_prefix: str | None = None) -> None: ...
    def load_dynamic_library(self, path: str, *, global_prefix: str | None = None) -> RuntimeLibrary: ...

    def lookup(self, symbol: str, *, mangle: bool | None = None) -> int: ...
    def lookup_many(self, symbols: list[str], *, mangle: bool | None = None) -> dict[str, int]: ...
    def find_symbol(self, symbol: str, *, mangle: bool | None = None) -> int | None: ...

    def function(self, symbol: str, restype, argtypes, *, mangle: bool | None = None) -> JITFunction: ...
    def entry_function(self, symbol: str, signature: EntrySignature, *, mangle: bool | None = None) -> EntryFunction: ...

    def unload(self) -> None: ...
```

`Library.add_*()` returns `self` so users can build fluent setup code.

#### Callable and Entry Objects

```python
class JITFunction:
    symbol: str | None
    address: int
    owner: object
    restype: object
    argtypes: tuple[object, ...]
    no_throw: bool

    def __call__(self, *args): ...
    def as_ctypes(self): ...

class EntrySignature:
    result: str
    args: tuple[str, ...]

    @staticmethod
    def void_0() -> EntrySignature: ...
    @staticmethod
    def i32_0() -> EntrySignature: ...
    @staticmethod
    def i64_0() -> EntrySignature: ...
    @staticmethod
    def i64_i64() -> EntrySignature: ...
    @staticmethod
    def i64_i64_i64() -> EntrySignature: ...
    @staticmethod
    def ptr_0() -> EntrySignature: ...

class EntryResult:
    ok: bool
    value: object | None
    uncaught_exception: bool
    error: LLJITError | None
    raw_status: int

    def unwrap(self): ...

class EntryFunction:
    symbol: str | None
    address: int
    owner: object
    signature: EntrySignature

    def __call__(self, *args) -> EntryResult: ...
    def call_or_raise(self, *args): ...
```

`EntryResult.unwrap()` returns `value` when `ok=True`; otherwise it raises `error` or `UncaughtJITExceptionError`.

#### Second-Layer Release Checklist

The second layer is ready for a public release when:

- every method above exists or is explicitly deferred in release notes
- all methods have docstrings with ownership and may-throw behavior
- context-manager cleanup is deterministic
- no-throw function calls and safe-entry calls are documented separately
- duplicate library names, missing symbols, closed engines, and unloaded libraries have tests
- owner-retaining `JITFunction` and `EntryFunction` tests prevent use-after-unload
- `require_eh()` and `entry_function()` have platform-specific tests

## 7. Low-Level ORC API Design

The low-level namespace is `lljit.orc`.

Low-level APIs should follow LLVM naming where useful, but Python naming should still be readable.

### 7.1 Core Objects

```python
class LLJITBuilder: ...
class LLJIT: ...
class ExecutionSession: ...
class JITDylib: ...
class ResourceTracker: ...
class ThreadSafeContext: ...
class ThreadSafeModule: ...
class JITTargetMachineBuilder: ...
class DataLayout: ...
class MangleAndInterner: ...
```

### 7.2 Symbol Objects

```python
class JITEvaluatedSymbol:
    address: int
    flags: JITSymbolFlags

class JITSymbolFlags:
    exported: bool
    weak: bool
    callable: bool
    materialization_side_effects_only: bool

class SymbolMap:
    ...

class SymbolAliasMap:
    ...
```

Also expose enums where applicable:

- symbol lookup kind
- symbol state
- lookup flags
- JITDylib lookup flags

### 7.3 `LLJITBuilder`

Initial builder API:

```python
class LLJITBuilder:
    def set_target_triple(self, triple: str) -> None: ...
    def set_cpu(self, cpu: str) -> None: ...
    def set_features(self, features: str) -> None: ...
    def set_jit_link_enabled(self, enabled: bool) -> None: ...
    def set_object_cache(self, cache) -> None: ...
    def set_ir_transform(self, transform) -> None: ...
    def set_object_transform(self, transform) -> None: ...
    def create(self) -> LLJIT: ...
```

Not every callback has to be implemented in the first release, but the design reserves the API shape.

### 7.4 `LLJIT`

```python
class LLJIT:
    @property
    def execution_session(self) -> ExecutionSession: ...

    @property
    def main_jit_dylib(self) -> JITDylib: ...

    @property
    def data_layout(self) -> DataLayout: ...

    def create_jit_dylib(self, name: str) -> JITDylib: ...
    def get_jit_dylib_by_name(self, name: str) -> JITDylib | None: ...

    def add_ir_module(
        self,
        jd: JITDylib,
        module: ThreadSafeModule,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker: ...

    def add_object_file(
        self,
        jd: JITDylib,
        object: bytes | str,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker: ...

    def lookup(
        self,
        jd_or_order,
        symbol: str,
        *,
        mangle: bool = True,
    ) -> JITEvaluatedSymbol: ...
```

### 7.5 `JITDylib`

```python
class JITDylib:
    @property
    def name(self) -> str: ...

    def create_resource_tracker(self) -> ResourceTracker: ...
    def get_default_resource_tracker(self) -> ResourceTracker: ...
    def define_absolute_symbols(self, symbols: dict[str, int]) -> None: ...
    def add_generator(self, generator: DefinitionGenerator) -> None: ...
    def set_link_order(self, order: list[JITDylib]) -> None: ...
    def get_link_order(self) -> list[JITDylib]: ...
```

### 7.6 `ResourceTracker`

```python
class ResourceTracker:
    @property
    def closed(self) -> bool: ...

    def remove(self) -> None: ...
    def transfer_to(self, target: ResourceTracker) -> None: ...
```

`remove()` maps to ORC resource removal. The Python wrapper must prevent double removal.

### 7.7 Thread-Safe Modules

```python
class ThreadSafeContext: ...

class ThreadSafeModule:
    @property
    def source_name(self) -> str | None: ...

def parse_ir(context: ThreadSafeContext, ir: str | bytes) -> ThreadSafeModule: ...
def parse_bitcode(context: ThreadSafeContext, data: bytes) -> ThreadSafeModule: ...
```

The package does not need to expose full LLVM IR construction. Users can generate IR with LLVM textual IR, llvmlite, clang, MLIR, or their own compiler.

### 7.8 Definition Generators

Expose common generators:

```python
class DefinitionGenerator: ...
class DynamicLibrarySearchGenerator(DefinitionGenerator): ...
```

Factory functions:

```python
def generator_for_current_process(
    *,
    global_prefix: str | None = None,
    predicate=None,
) -> DynamicLibrarySearchGenerator: ...

def generator_for_dynamic_library(
    path: str,
    *,
    global_prefix: str | None = None,
    predicate=None,
) -> DynamicLibrarySearchGenerator: ...
```

Python callbacks for generator predicates are powerful but risky. They require clear GIL handling and exception conversion.

### 7.9 Transforms and Customization Hooks

To support "complete LLJIT capabilities", users need hooks around module and object processing.

Design these as optional callbacks:

```python
def ir_transform(module: orc.ThreadSafeModule) -> orc.ThreadSafeModule:
    ...

def object_transform(obj: bytes) -> bytes:
    ...
```

Rules:

- C++ must reacquire the GIL before invoking Python callbacks.
- Python exceptions become LLVM errors.
- Callbacks must not outlive the owning `LLJIT`.
- Callbacks must document whether they are called concurrently.

Custom materialization callbacks should expose `MaterializationResponsibility`
progressively rather than requiring Python users to subclass C++ ORC classes.
The first stable surface is lazy absolute materialization:

```python
class MaterializationContext:
    unit_name: str
    symbols: tuple[str, ...]
    requested_symbols: tuple[str, ...]
    initializer_symbol: str | None

jd.define_lazy_absolute_symbols(
    ["foo", "bar"],
    materialize,
    with_context=True,
    materialize_requested_only=True,
)
```

`materialize_requested_only=True` lets the native layer use ORC
`MaterializationResponsibility::replace` to keep unrequested symbols lazy while
the current callback resolves and emits only the requested subset.

### 7.10 Lazy JIT and LLLazyJIT

If LLVM major exposes `LLLazyJIT` in a usable form, design it as a sibling API:

```python
class LLLazyJITBuilder: ...
class LLLazyJIT: ...
```

Do not mix lazy behavior implicitly into `LLJIT`.

Lazy JIT support is part of the long-term complete design, but it can ship after core LLJIT.

### 7.11 Low-Level API Completeness Policy

The current low-level API section is not an exhaustive list of every LLVM ORC / LLJIT method.

It is a coverage target and public API shape. Before each LLVM-major release line, implementation must audit `lljit.orc` against the official LLVM documentation and headers for that LLVM major.

Rules:

- The project should not claim "complete ORC/LLJIT binding" until an API coverage table exists for the target LLVM major.
- The low-level API should expose all LLJIT-level and common ORC program-model capabilities first.
- Advanced layer-author APIs may be marked experimental, but they should still be tracked in the coverage table.
- C++ template-heavy or callback-heavy APIs may be exposed through purpose-built C ABI wrappers rather than one-to-one function translations.
- APIs that are deliberately not exposed must be listed with a reason.
- Coverage is LLVM-major-bound. A complete LLVM 20 map does not imply complete LLVM 21 coverage.

Coverage levels:

```text
Required      Must exist before the package claims low-level completeness.
Recommended   Should exist for serious ORC users, but may ship after the first release.
Experimental  Useful for advanced users; API may change in minor releases.
Deferred      Explicitly out of early scope, but tracked.
Unsupported   Not planned; must document the reason.
```

Initial coverage targets:

| Area | Level | Notes |
| --- | --- | --- |
| `LLJIT` / `LLJITBuilder` | Required | Engine creation, target setup, data layout, add IR/object, lookup, dylib access. |
| `ExecutionSession` | Required | Symbol interning, lookup, error reporting, JITDylib management. |
| `JITDylib` | Required | Link order, generators, absolute symbols, define, remove/clear where supported. |
| `ResourceTracker` | Required | Remove, transfer, default tracker access, lifetime state. |
| Symbol types and maps | Required | `JITEvaluatedSymbol`, flags, alias maps, lookup sets, search order. |
| `ThreadSafeContext` / `ThreadSafeModule` | Required | Parse IR/bitcode, consume module, module inspection where safe. |
| `DynamicLibrarySearchGenerator` | Required | Current process and dynamic library symbol exposure. |
| Object loading and linking | Required | Add object buffer/file, JITLink-backed linking, EH frame capability. |
| Absolute symbols, aliases, reexports | Required | Required for runtime ABI and library composition. |
| IR/object transforms | Recommended | Needed for optimization hooks and diagnostics. |
| Object cache | Recommended | Important for cold-start control and public package usefulness. |
| `MaterializationUnit` / `MaterializationResponsibility` | Experimental | Needed for custom program representations and custom compilers. |
| `ObjectLinkingLayer` plugin hooks | Experimental | Needed for deep JITLink inspection and registration hooks. |
| Lazy reexports / `LLLazyJIT` | Experimental | Separate namespace/API; do not hide inside eager `LLJIT`. |
| Remote execution / EPC | Deferred | Useful but too large for early releases. |
| Windows SEH | Deferred | Requires separate unwind ABI validation. |

### 7.12 Official LLVM Reference Index

Implementation must use official LLVM documentation and headers as the source of truth. Search engine snippets, third-party examples, and llvmlite internals are not authoritative.

Primary conceptual documentation:

| Topic | Official reference |
| --- | --- |
| ORCv2 design, program model, symbol resolution, JITDylibs, resource trackers | https://llvm.org/docs/ORCv2.html |
| LLJIT / LLLazyJIT overview and minimal LLJIT usage | https://llvm.org/docs/ORCv2.html#lljit-and-lllazyjit |
| JITLink, ObjectLinkingLayer, plugins, EH frame/runtime registration context | https://llvm.org/docs/JITLink.html |
| Building a JIT tutorial series | https://llvm.org/docs/tutorial/BuildingAJIT1.html |

Primary API references:

| LLVM API area | Official reference |
| --- | --- |
| `llvm::orc::LLJIT` | https://llvm.org/doxygen/classllvm_1_1orc_1_1LLJIT.html |
| `llvm::orc::LLJITBuilder` | https://llvm.org/doxygen/classllvm_1_1orc_1_1LLJITBuilder.html |
| `llvm::orc::LLLazyJIT` | https://llvm.org/doxygen/classllvm_1_1orc_1_1LLLazyJIT.html |
| `llvm::orc::LLLazyJITBuilder` | https://llvm.org/doxygen/classllvm_1_1orc_1_1LLLazyJITBuilder.html |
| `llvm::orc::ExecutionSession` | https://llvm.org/doxygen/classllvm_1_1orc_1_1ExecutionSession.html |
| `llvm::orc::JITDylib` | https://llvm.org/doxygen/classllvm_1_1orc_1_1JITDylib.html |
| `llvm::orc::ResourceTracker` | https://llvm.org/doxygen/classllvm_1_1orc_1_1ResourceTracker.html |
| `llvm::orc::ThreadSafeModule` | https://llvm.org/doxygen/classllvm_1_1orc_1_1ThreadSafeModule.html |
| `llvm::orc::DynamicLibrarySearchGenerator` | https://llvm.org/doxygen/classllvm_1_1orc_1_1DynamicLibrarySearchGenerator.html |
| `llvm::orc::MaterializationUnit` | https://llvm.org/doxygen/classllvm_1_1orc_1_1MaterializationUnit.html |
| `llvm::orc::MaterializationResponsibility` | https://llvm.org/doxygen/classllvm_1_1orc_1_1MaterializationResponsibility.html |
| `llvm::orc::ObjectLinkingLayer` | https://llvm.org/doxygen/classllvm_1_1orc_1_1ObjectLinkingLayer.html |
| `llvm::orc::IRCompileLayer` | https://llvm.org/doxygen/classllvm_1_1orc_1_1IRCompileLayer.html |
| LLVM C ORC API, useful for ABI design comparison | https://llvm.org/doxygen/Orc_8h.html |

Primary source headers:

| Header | Official source |
| --- | --- |
| `llvm/ExecutionEngine/Orc/LLJIT.h` | https://github.com/llvm/llvm-project/blob/main/llvm/include/llvm/ExecutionEngine/Orc/LLJIT.h |
| `llvm/ExecutionEngine/Orc/Core.h` | https://github.com/llvm/llvm-project/blob/main/llvm/include/llvm/ExecutionEngine/Orc/Core.h |
| `llvm/ExecutionEngine/Orc/ExecutionUtils.h` | https://github.com/llvm/llvm-project/blob/main/llvm/include/llvm/ExecutionEngine/Orc/ExecutionUtils.h |
| `llvm-c/Orc.h` | https://github.com/llvm/llvm-project/blob/main/llvm/include/llvm-c/Orc.h |
| `llvm-c/LLJIT.h` | https://github.com/llvm/llvm-project/blob/main/llvm/include/llvm-c/LLJIT.h |

Official examples:

| Example | Official source |
| --- | --- |
| `HowToUseLLJIT` | https://github.com/llvm/llvm-project/tree/main/llvm/examples/OrcV2Examples/HowToUseLLJIT |
| `LLJITWithObjectCache` | https://github.com/llvm/llvm-project/tree/main/llvm/examples/OrcV2Examples/LLJITWithObjectCache |

Implementation workflow for each LLVM major:

1. Pick the target LLVM major.
2. Read `ORCv2.html` and `JITLink.html` for behavior and terminology.
3. Audit the Doxygen pages for each required class.
4. Audit the source headers for methods missing from Doxygen summaries or changed since the previous LLVM major.
5. Update `docs/api-coverage-llvm-XX.md` with method-level status.
6. Implement or explicitly defer every required/recommended item.
7. Add tests for every exposed C ABI function and Python wrapper.

## 8. Symbol Resolution Design

### 8.1 Mangling Policy

High-level API accepts logical symbol names by default:

```python
jit.lookup("foo")
```

It handles platform mangling internally.

Low-level API allows explicit control:

```python
jit.lookup(jd, "foo", mangle=True)
jit.lookup(jd, "_foo", mangle=False)
```

### 8.2 Absolute Symbols

Users must be able to register host function addresses:

```python
jit.add_symbol("host_print", address)
```

Low-level form:

```python
jd.define_absolute_symbols({
    "host_print": orc.JITEvaluatedSymbol(address, flags),
})
```

### 8.3 Current Process Symbols

High-level:

```python
jit.add_process_symbols()
```

Low-level:

```python
generator = orc.generator_for_current_process()
jd.add_generator(generator)
```

### 8.4 Dynamic Libraries

High-level:

```python
jit.load_dynamic_library("/path/to/libruntime.dylib")
```

Low-level:

```python
generator = orc.generator_for_dynamic_library("/path/to/libruntime.dylib")
jd.add_generator(generator)
```

## 9. Ownership and Lifetime

### 9.1 Native Ownership

All LLVM objects are owned by C++ wrapper classes. Python owns wrapper objects, not LLVM raw pointers.

Rules:

- `LLJIT` owns `llvm::orc::LLJIT`.
- `ExecutionSession` exposed from `LLJIT` is borrowed and cannot outlive `LLJIT`.
- `JITDylib` handles are borrowed from an `ExecutionSession` and cannot outlive it.
- `ResourceTracker` is a strong resource owner while alive.
- `ThreadSafeModule` is move-only. After it is added to JIT, the Python wrapper becomes consumed.

### 9.2 Python Invalid State Handling

Operations on consumed or closed objects raise `InvalidStateError`.

Examples:

- adding a consumed `ThreadSafeModule`
- removing a resource tracker twice
- lookup after `LLJIT.close()`
- using a `Library` after `unload()`

### 9.3 Function Address Safety

Raw addresses are unavoidable, but the facade should encourage safe wrappers.

Unsafe:

```python
addr = lib.lookup("foo")
```

Safer:

```python
fn = lib.function("foo", restype=int, argtypes=[int])
```

`fn` keeps `lib` alive.

## 10. Error Handling

Python exception hierarchy:

```python
class LLJITError(Exception): ...
class LLVMError(LLJITError): ...
class UnsupportedLLVMVersionError(LLJITError): ...
class ModuleParseError(LLVMError): ...
class BitcodeParseError(LLVMError): ...
class LinkError(LLVMError): ...
class SymbolNotFoundError(LLVMError): ...
class MaterializationError(LLVMError): ...
class InvalidStateError(LLJITError): ...
class CallbackError(LLJITError): ...
class UncaughtJITExceptionError(LLJITError): ...
```

C++ rules:

- Every `llvm::Error` must be consumed exactly once.
- Every `llvm::Expected<T>` error path must become a Python exception.
- Native destructors must not throw.
- Error messages should include LLVM error text and relevant object names.
- Symbol lookup errors should include the queried symbol and lookup scope.

## 11. Threading and GIL

Initial policy:

- Public methods are synchronous.
- Native calls may release the GIL for long-running compilation or linking.
- Native code reacquires the GIL before invoking Python callbacks.
- The package documents whether an `LLJIT` instance supports concurrent calls.

Recommended first public guarantee:

- Multiple independent `LLJIT` instances may be used from different Python threads.
- Concurrent calls into the same `LLJIT` instance are not guaranteed unless explicitly documented.

Future work can add a per-engine mutex or expose ORC concurrent compilation behavior more directly.

## 12. Platform Support

### 12.1 Tier 1

- macOS arm64
- Linux x86_64
- Python 3.10+
- LLVM 20 for the first major line

### 12.2 Tier 2

- macOS x86_64
- Linux arm64

### 12.3 Later

- Windows x86_64

Windows needs separate validation for COFF, symbol names, unwind data, and dynamic library resolution.

## 13. Packaging and Distribution

The package should support two installation modes.

### 13.1 Source Build Against User LLVM

Users install LLVM separately, then build:

```bash
LLVM_DIR=/path/to/llvm/lib/cmake/llvm pip install .
```

or:

```bash
CMAKE_PREFIX_PATH=/path/to/llvm pip install .
```

This is the first implementation target.

### 13.2 Binary Wheels

Binary wheels require a separate decision:

- bundle LLVM shared libraries
- link statically where license and size permit
- depend on system LLVM

The first public release can start with source distributions only if README is honest about requirements.

Wheel policy must document:

- supported platforms
- bundled LLVM version
- expected library search path behavior
- wheel size tradeoffs
- license implications

## 14. Documentation Plan

Required docs before public release:

- Install from source
- LLVM version compatibility
- Quickstart: compile and call `add`
- Low-level ORC concepts
- High-level facade guide
- Ownership and lifetime rules
- Symbol resolution and mangling
- Loading runtime libraries
- Error handling
- EH/unwind capabilities, limitations, safe entry wrappers, and tests
- Platform support matrix

API docs should clearly mark:

- stable facade API
- low-level ORC API
- experimental callback/customization API

## 15. Testing Strategy

### 15.1 Unit Tests

- import and version reporting
- LLVM version mismatch handling
- IR parsing success/failure
- bitcode parsing success/failure
- object file loading
- symbol lookup success/failure
- absolute symbol registration
- current process symbol lookup
- dynamic library symbol lookup
- resource tracker removal
- double-close and invalid state behavior

### 15.2 Integration Tests

- JIT `add(i64, i64)`
- JIT function calls native Python-provided `ctypes` callback
- JIT function calls C runtime function loaded from dylib/so
- multiple JITDylibs with link order
- symbol shadowing across JITDylibs
- unload and reload same symbol name
- transform callback modifies IR/object

### 15.3 EH Tests

EH is critical for language runtimes but platform-sensitive.

Tests should cover:

- EH capability probe reports accurate JITLink/unwind support
- JIT IR with `invoke` and `landingpad`
- personality symbol resolution
- dynamic library loading for runtime EH symbols
- native throw through JIT frame
- JIT landingpad catches runtime exception
- cleanup path runs
- uncaught exception is caught by native safe-entry wrapper
- C++ exception does not cross Python `ctypes`
- nested throw or rethrow where supported

These tests may be marked platform-specific until support is validated. A platform without EH frame registration support can pass non-EH JIT tests while reporting EH support as unavailable.

### 15.4 ABI and Lifetime Tests

- function wrapper keeps library alive
- raw address becomes invalid after unload and is not used by tests
- consumed modules cannot be reused
- closing engine invalidates libraries
- independent engines do not share accidental state

## 16. Diagnostics and Runtime Helpers

The third layer is not another ORC binding layer. It is the observability and runtime-integration layer.

It is complete when users can answer these questions without dropping into a debugger:

- Which LLVM and target configuration is this package using?
- Which symbols does this object file or JIT library define?
- Why did symbol lookup fail?
- Are runtime/personality symbols visible before materialization?
- Does this engine support EH frame registration and native throw-through-JIT?
- Can a language runtime safely enter a may-throw JIT function without unwinding through Python?

### 16.1 Diagnostics API

User-facing diagnostics namespace to implement:

```python
from lljit import diagnostics

diagnostics.llvm_version() -> str
diagnostics.llvm_version_tuple() -> tuple[int, int, int]
diagnostics.native_library_path() -> str
diagnostics.build_info() -> BuildInfo
diagnostics.default_triple() -> str
diagnostics.host_target_info() -> HostTargetInfo
diagnostics.supported_targets() -> list[str]

diagnostics.inspect_object_file(path: str) -> ObjectInspection
diagnostics.inspect_object(data: bytes) -> ObjectInspection
diagnostics.dump_symbols(obj: str | bytes) -> list[SymbolInfo]
diagnostics.dump_sections(obj: str | bytes) -> list[SectionInfo]
diagnostics.dump_relocations(obj: str | bytes) -> list[RelocationInfo]

diagnostics.list_libraries(jit: LLJIT) -> list[LibraryInfo]
diagnostics.list_registered_symbols(jit: LLJIT) -> list[RegisteredSymbolInfo]
diagnostics.explain_lookup_failure(jit: LLJIT, symbol: str) -> LookupFailureReport
diagnostics.check_required_symbols(
    jit: LLJIT,
    symbols: list[str],
    *,
    library: str | Library | None = None,
) -> SymbolCheckReport
diagnostics.check_runtime_library(path: str, symbols: list[str]) -> RuntimeLibraryReport

diagnostics.probe_eh(jit: LLJIT) -> EHProbeReport
diagnostics.explain_eh_capabilities(jit: LLJIT) -> EHCapabilityReport
diagnostics.require_eh(jit: LLJIT) -> EHCapabilities
```

User-facing diagnostics data objects to implement:

```python
class BuildInfo:
    lljit_version: str
    llvm_version: str
    llvm_config_path: str | None
    native_library_path: str
    build_type: str
    compiler_id: str | None
    compiler_version: str | None

class HostTargetInfo:
    triple: str
    cpu: str
    features: str
    data_layout: str
    object_format: str

class ObjectInspection:
    format: str
    arch: str | None
    symbols: list[SymbolInfo]
    sections: list[SectionInfo]
    relocations: list[RelocationInfo]
    has_unwind_info: bool
    has_eh_frame: bool
    has_compact_unwind: bool

class SymbolInfo:
    name: str
    address: int | None
    size: int | None
    binding: str | None
    kind: str | None
    defined: bool
    exported: bool

class SectionInfo:
    name: str
    address: int | None
    size: int
    flags: list[str]

class RelocationInfo:
    section: str
    offset: int
    symbol: str | None
    kind: str

class LibraryInfo:
    name: str
    closed: bool
    symbol_count: int | None
    resource_count: int | None

class RegisteredSymbolInfo:
    name: str
    address: int
    library: str | None
    exported: bool
    source: str

class LookupFailureReport:
    symbol: str
    searched_libraries: list[str]
    available_similar_symbols: list[str]
    missing_runtime_candidates: list[str]
    message: str

class SymbolCheckReport:
    ok: bool
    found: dict[str, int]
    missing: list[str]
    library: str | None
    message: str

class RuntimeLibraryReport:
    path: str
    loadable: bool
    found_symbols: list[str]
    missing_symbols: list[str]
    error: str | None

class EHCapabilityReport:
    ok: bool
    capabilities: EHCapabilities
    missing: list[str]
    warnings: list[str]
    message: str

class EHProbeReport:
    ok: bool
    capabilities: EHCapabilities
    native_throw_through_jit: bool
    jit_landingpad_caught: bool
    safe_entry_caught_uncaught: bool
    message: str
```

Diagnostics should avoid depending on private LLVM details where possible. If a diagnostic requires LLVM-version-specific behavior, it must document that version dependency.

Diagnostics object rules:

- Report objects should be dataclasses or dataclass-like immutable value objects.
- Every report should have `ok` or an equivalent success indicator when it represents a check.
- Every report should expose `to_dict()` and `format()` for CLI integration.
- Diagnostics should not mutate the JIT engine except for explicit probe functions.
- Probe functions that materialize test code must use isolated temporary libraries and unload them before returning.

### 16.2 Runtime Helper API

Runtime helpers provide a higher-level way to declare, load, and validate language runtime symbols.

They should not hard-code Cy, but they should support Cy-like runtimes naturally.

```python
from lljit import runtime

spec = runtime.RuntimeSpec(
    name="cy",
    required_symbols=[
        "__cy_personality_v0",
        "cy_throw",
        "cy_rethrow",
        "cy_begin_catch",
        "cy_end_catch",
    ],
    optional_symbols=[
        "cy_caught_exception_type_id",
        "cy_caught_exception_message_ptr",
    ],
)

library = runtime.load_dynamic_library("libcy_runtime.dylib", spec=spec)
report = library.check_symbols()
library.attach(jit)
```

User-facing runtime helper API to implement:

```python
class RuntimeSpec:
    name: str
    required_symbols: list[str]
    optional_symbols: list[str]
    personality_symbols: list[str]
    throw_symbols: list[str]
    catch_symbols: list[str]
    version_symbols: list[str]

    @staticmethod
    def from_symbols(
        name: str,
        *,
        required: list[str],
        optional: list[str] | None = None,
        personality: list[str] | None = None,
        throw: list[str] | None = None,
        catch: list[str] | None = None,
    ) -> RuntimeSpec: ...

class RuntimeLibrary:
    path: str
    spec: RuntimeSpec | None
    report: RuntimeLibraryReport | None

    def check_symbols(self) -> RuntimeLibraryReport: ...
    def attach(self, jit: LLJIT) -> None: ...
    def require_symbols(self) -> None: ...

def load_dynamic_library(path: str, *, spec: RuntimeSpec | None = None) -> RuntimeLibrary: ...
def attach_dynamic_library(jit: LLJIT, path: str, *, spec: RuntimeSpec | None = None) -> RuntimeLibrary: ...
def attach_symbols(
    jit: LLJIT,
    symbols: dict[str, int],
    *,
    name: str | None = None,
    required: list[str] | None = None,
) -> SymbolCheckReport: ...
def address_of_ctypes_function(fn) -> int: ...
def address_of_symbol(name: str, *, library_path: str | None = None) -> int | None: ...
```

Runtime helper behavior:

- `RuntimeSpec` is language-neutral; Cy-like EH symbols are examples, not built-ins.
- `RuntimeLibrary.attach(jit)` calls the facade layer's dynamic-library registration and then verifies required symbols if a spec is present.
- `attach_symbols()` is for absolute in-process symbol addresses, including addresses derived from `ctypes` callbacks.
- `address_of_ctypes_function()` keeps no ownership by itself; callers must keep the original ctypes function alive.
- `require_symbols()` raises a documented exception if required symbols are missing.

### 16.3 Third-Layer Completeness Policy

The diagnostics/runtime layer is complete when it covers:

| Area | Required API |
| --- | --- |
| Environment introspection | LLVM version, target triple, data layout, object format, JITLink availability. |
| Object inspection | symbols, sections, relocations for object files and object bytes. |
| Symbol diagnosis | required symbol checking, lookup failure explanation, similar-symbol hints. |
| Runtime loading | dynamic library report, required/optional symbol validation, attach to engine. |
| EH diagnosis | capability probe, native throw-through-JIT probe, safe-entry probe. |
| User-facing reports | structured dataclasses with `ok`, `message`, and machine-readable fields. |

The third layer should stay optional. Normal `LLJIT.add_ir()` and `Library.lookup()` must not depend on diagnostics helpers.

#### Third-Layer Release Checklist

The third layer is ready for a public release when:

- object inspection works for object files and in-memory object bytes on Tier 1 platforms
- lookup failure reports include searched libraries and at least simple similar-symbol hints
- runtime library checks distinguish "library cannot load" from "symbol missing"
- `probe_eh()` validates JITLink EH frame behavior with an isolated temporary module
- runtime helpers can attach a Cy-like EH runtime without hard-coding Cy-specific names
- every report object supports `to_dict()` and `format()`
- diagnostics have tests that do not require users to install Cy

## 17. Exception Handling and Unwinding

EH/unwind support is a first-class design requirement. Language runtimes such as Cy need exceptions to cross JIT frames and native runtime frames reliably.

`lljit` should not hard-code one language exception ABI, but it must expose enough LLJIT/JITLink behavior for users to build one.

### 17.1 Supported EH Model

Initial support target:

- macOS arm64 and Linux x86_64
- Itanium-style C++ unwinding
- LLVM IR using `personality`, `invoke`, `landingpad`, `resume`
- native runtime functions that throw C++ carrier exceptions
- JIT landingpads that catch those exceptions

Windows SEH is out of scope for the first line and must be designed separately.

### 17.2 Required Runtime Behavior

For EH to work, the native LLJIT layer must ensure:

- generated object files preserve unwind info, LSDA, landingpad tables, and personality references
- JITLink registers EH frames/unwind metadata before JIT code is executed
- resource teardown unregisters or safely releases EH metadata with the corresponding code
- personality/runtime symbols can be resolved from registered absolute symbols, current-process symbols, or dynamic libraries
- lookup and materialization errors report missing personality/runtime symbols clearly

This is not a Python feature. It is a native LLJIT/JITLink correctness requirement.

### 17.3 Runtime Symbol Requirements

Language runtimes should be able to provide symbols such as:

```text
__cy_personality_v0
cy_throw
cy_rethrow
cy_begin_catch
cy_end_catch
cy_caught_exception_type_id
cy_caught_exception_message_ptr
cy_caught_exception_message_len
cy_caught_exception_payload
```

`lljit` must support both styles:

```python
jit.add_symbol("__cy_personality_v0", personality_addr)
jit.load_dynamic_library("libcy_runtime.dylib")
```

The package should not assume these exact names. They are examples of a consumer language ABI.

### 17.4 Python Boundary Rule

C++ exceptions must not escape through Python `ctypes` frames.

Allowed:

```text
JIT function -> native runtime throw -> platform unwinder -> JIT landingpad
JIT function -> native runtime throw -> native safe-entry catch-all -> result object
```

Not allowed:

```text
JIT function -> native runtime throw -> Python ctypes frame
```

Therefore:

- `ctypes_function()` is intended for no-throw functions.
- `entry_function()` or `lljit_call_*_catching` wrappers are required for may-throw top-level entrypoints.
- Docs must state this limitation prominently.

### 17.5 EH Capability Probe

The engine should expose runtime capability information:

```python
caps = jit.eh_capabilities()
assert caps.jitlink_enabled
assert caps.supports_eh_frame_registration
assert caps.supports_native_throw_through_jit
```

Capability probing should use a real native test where practical:

1. JIT a small function containing `invoke` / `landingpad`.
2. Register a native throw helper and personality function.
3. Execute through a native safe-entry wrapper.
4. Confirm the JIT landingpad catches the exception.

Compile-time feature checks are useful, but they are not sufficient.

### 17.6 EH Test Runtime

The package should include a small native EH test runtime independent of Cy.

It should expose:

- a personality function forwarding to the platform C++ personality where appropriate
- a native throw helper
- caught exception field readers
- one or more test exception types

This test runtime validates the package's EH mechanics without depending on Cy source code.

### 17.7 Cy Compatibility

The design can support Cy zero-cost EH if the following hold:

- Cy emits LLVM IR with valid `personality`, `invoke`, `landingpad`, and `resume`.
- Cy registers or loads its EH runtime symbols before materializing JIT modules that reference them.
- Cy enters the program through a native safe-entry wrapper rather than a raw Python `ctypes` function pointer.
- Cy keeps the owning `Library` / `ResourceTracker` alive while any JIT function or frame may be active.
- Cy treats Windows SEH as unsupported until a separate ABI plan exists.

For Cy, expected supported flows are:

```text
JIT try block -> cy_throw in native runtime -> JIT landingpad -> catch body
JIT frame -> native runtime -> throw -> outer JIT frame landingpad
JIT cleanup landingpad -> resume -> native safe-entry catch-all
```

The final flow is for uncaught exceptions. It should return a structured failure to Python instead of crossing the Python boundary as a C++ exception.

## 18. Completeness Roadmap

The project should define completeness as coverage across these ORC areas:

### 18.1 Core LLJIT

- builder
- engine creation
- data layout
- main JITDylib
- create/find JITDylib
- add IR
- add bitcode
- add object
- lookup

### 18.2 Symbol System

- symbol flags
- absolute symbols
- aliases
- reexports
- lookup order
- dynamic library generators
- current-process generators

### 18.3 Resource Management

- resource trackers
- remove resources
- transfer resources
- module consumption
- engine close

### 18.4 Customization Hooks

- IR transforms
- object transforms
- object cache
- custom definition generators
- Python callback safety

### 18.5 Advanced JIT

- lazy JIT if exposed and maintainable
- concurrent compilation where practical
- remote execution is explicitly out of scope for early releases

### 18.6 EH and Unwind

- JITLink-backed EH frame registration
- personality symbol resolution
- runtime dylib loading for EH symbols
- native throw through JIT frame
- JIT landingpad catch
- cleanup and resume
- native safe-entry wrappers
- platform capability probes

## 19. Implementation Phases

This is an implementation plan, not the full design.

### Phase 1: Skeleton

- package layout
- CMake/scikit-build
- native extension imports
- `llvm_version()`
- CI source build

### Phase 2: Low-Level Core

- `LLJITBuilder`
- `LLJIT`
- `JITDylib`
- `ThreadSafeContext`
- `ThreadSafeModule`
- parse IR
- add IR module
- lookup

### Phase 3: High-Level Facade

- `LLJIT`
- `Library`
- add IR/object/bitcode
- lookup
- safe callable wrappers

### Phase 4: Symbols, Libraries, and EH Runtime Loading

- absolute symbols
- current process generator
- dynamic library generator
- link order
- symbol flags
- personality/runtime symbol resolution
- EH capability probe

### Phase 5: Ownership Completeness

- explicit resource trackers
- unload
- transfer
- consumed object states
- lifetime tests

### Phase 6: Customization

- IR transform callback
- object transform callback
- object cache
- callback error handling

### Phase 7: EH and Platform Validation

- native EH test runtime
- JITLink EH frame validation
- safe-entry catch wrappers
- native throw through JIT frame
- JIT landingpad catch
- macOS arm64
- Linux x86_64

### Phase 8: Public Release Readiness

- docs
- examples
- CI matrix
- packaging decision
- API stability labels

## 20. Public API Stability Labels

Every public object should belong to one stability group.

### Stable

- `lljit.LLJIT`
- `lljit.Library`
- `lljit.EHCapabilities`
- `lljit.EntryFunction`
- `lljit.EntryResult`
- exception classes
- version helpers

### Low-Level LLVM-Major-Bound

- `lljit.orc.*`

These APIs may change when the LLVM major changes.

### Experimental

- Python callbacks
- transforms
- lazy JIT
- object cache
- EH diagnostics helpers

Experimental APIs may change in minor releases until stabilized.

## 21. Initial Decisions

- Package name: `lljit`
- Import name: `lljit`
- Low-level namespace: `lljit.orc`
- High-level facade: `lljit.LLJIT`
- First LLVM target: LLVM 20
- First Python target: Python 3.10+
- First platform target: macOS arm64
- First native boundary: `extern "C"` ABI
- First Python wrapper: standard-library `ctypes`
- First build backend: `scikit-build-core`

## 22. Open Questions

- Should binary wheels bundle LLVM, or should the first release be source-only?
- Should the build backend remain `scikit-build-core`, or should the project use `setuptools` plus a custom `build_ext` to reduce build dependencies further?
- Should `lljit.orc` expose Python subclassing for custom generators, or factory functions only?
- Should high-level `Library` map one-to-one to a `JITDylib`, or should it support multiple trackers inside one `JITDylib`?
- How much of `ExecutionSession` should be exposed before lazy/concurrent JIT support?
- Which EH tests can be made portable enough for public CI?
- Should low-level API names use LLVM-style camelCase or Python snake_case? This design assumes Python snake_case with LLVM concepts preserved.
