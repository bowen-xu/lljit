# Implementation Status

This file tracks the implementation state against `.codex/design.md`.

## Current Target

The current development machine builds against LLVM 22.1.3. The design still records the first public major-line target as LLVM 20; before public release, the project must choose the actual LLVM-major line.

LLVM 22 API coverage is tracked in `.codex/docs/api-coverage-llvm-22.md`.

## Implemented

### Native C ABI

- Create and destroy an `LLJIT` engine.
- Create an engine with basic options:
  - target triple
  - CPU
  - feature string
  - codegen opt level
  - requested JITLink object layer
- Query target triple, data layout, main JITDylib name, LLVM version, package version, and ABI version.
- Create and clear named JITDylibs.
- Create borrowed native `JITDylib` handles.
- Set, append, remove, and inspect native JITDylib link order.
- Define native symbol aliases and cross-JITDylib reexports.
- Define native symbol alias and reexport maps in one native call, including per-alias raw/target flags.
- Create native `ResourceTracker` handles, remove resources, and transfer resources.
- Create native `ThreadSafeContext` handles.
- Parse textual IR and bitcode into native `ThreadSafeModule` handles.
- Add native `ThreadSafeModule` handles through optional `ResourceTracker` ownership.
- Add textual LLVM IR to a named JITDylib.
- Add LLVM bitcode to a named JITDylib.
- Add object bytes and object files to a named JITDylib.
- Link static libraries / archives to a named JITDylib.
- Register absolute symbols.
- Add current-process and dynamic-library search generators.
- Lookup symbols in a named JITDylib.
- Native safe-entry wrappers for:
  - `void()`
  - `i32()`
  - `i64()`
  - `i64(i64)`
  - `i64(i64, i64)`
- Inspect object bytes and object files through LLVM Object APIs and return structured symbol, section, relocation, and unwind-section metadata.
- Conservative EH capability reporting.
- Native EH probe helpers for a package-owned C++ throw helper, Itanium personality, catch bookkeeping, rethrow, and cleanup marker function addresses.

### Stable Facade Layer

- `LLJITOptions`
- `LLJIT`
- `Library`
- `JITFunction`
- `EntrySignature`
- `EntryFunction`
- `EntryResult`
- `EHCapabilities`
- Engine lifecycle, context manager cleanup, and closed-state checks.
- Target triple and data layout properties.
- Main library access.
- ProcessSymbols and Platform JITDylib borrowed handles.
- Platform dynamic-library loading wrapper with normal Python error reporting.
- PlatformSupport presence query plus guarded JITDylib initialize/deinitialize calls.
- Named library creation, lookup, listing, and unload.
- `Library` resources are owned by native `ResourceTracker` handles.
- `Library.unload()` removes only resources owned by that library tracker, not the whole JITDylib.
- Add IR/bitcode/object/object-file through engine or library.
- Real bitcode materialization is covered by tests using `llvm-as`.
- Real object-file and object-bytes materialization are covered by tests using `llvm-as` and `llc -filetype=obj`.
- Real static-library archive materialization is covered by tests using `llvm-as`, `llc -filetype=obj`, and `llvm-ar`.
- Add absolute symbols and batches of symbols through library trackers.
- Define low-level ORC absolute symbols and symbol maps, including single-symbol and per-symbol raw/target flags.
- Add current-process symbols.
- Load dynamic libraries as ORC search generators.
- `lookup`, `lookup_many`, and `find_symbol`.
- Owner-retaining no-throw `ctypes` wrappers.
- Native safe-entry wrappers for narrow signatures.
- `require_eh()` fails explicitly when native throw-through-JIT support is not validated.

### Low-Level `lljit.orc` Namespace

Implemented as a native-handle-backed ORC-shaped Python API for core objects:

- `LLJITBuilder`
- `LLJIT`
- `JITDylib`
- `LLJIT.process_symbols_jit_dylib`, `LLJIT.platform_jit_dylib`, and `LLJIT.load_platform_dynamic_library()`
- `ExecutionSession` native borrowed handle with target triple, page size, session dump diagnostics, direct JITDylib lookup, bare JITDylib creation, symbol interning, symbol-pool state, and error reporting
- `ExecutionSession.remove_jit_dylib(s)` and `LLJIT.remove_jit_dylib(s)` for single and ordered batch JITDylib removal, with known Python borrowed handles marked closed after removal
- `ExecutionSession.register_resource_manager()` for native `ResourceManager` callbacks on resource removal and transfer, using JITDylib names plus ORC resource keys as the callback payload
- `JITTargetMachineBuilder` native owned handle with host detection, explicit triple construction, CPU/features/feature-vector/codegen opt/relocation-model/code-model settings, typed `TargetOptions` and `MCTargetOptions` snapshots, BB sections function-list buffers, default data-layout query, and target-machine creation validation
- `MangleAndInterner` native owned handle for linker symbol mangling and interning
- `ThreadSafeContext`
- `ThreadSafeModule`
- `parse_ir`
- `parse_bitcode`
- `LLJIT.add_object_file()` for object paths and object bytes through tracker-aware `JITDylib` ownership
- `LLJIT.link_static_library()` for archive paths and archive bytes
- `LLJITBuilder.set_object_cache()` for builder-time object cache callbacks
- `LLJITBuilder.set_num_compile_threads()` and `set_support_concurrent_compilation()` for native LLJIT compile-concurrency settings
- `LLJIT.set_ir_transform()` and `LLJITBuilder.set_ir_transform()` for textual IR bytes-in/bytes-out callbacks
- `LLJIT.set_object_transform()` and `LLJITBuilder.set_object_transform()` for object bytes-in/bytes-out callbacks
- `JITDylib.define_lazy_absolute_symbols()` for a first custom `MaterializationUnit` surface backed by native `MaterializationResponsibility` resolve/emit/fail handling and optional discard callbacks
- Lazy absolute materialization units can declare per-symbol `JITSymbolFlags` through dict-style symbol definitions.
- Lazy absolute materialization units can declare an optional initializer symbol, validated against the unit symbol set and exposed through callback context.
- `MaterializationContext` for lazy absolute callbacks, exposing the unit name, target JITDylib name and object, owning `ExecutionSession`, all responsibility symbols, current requested-symbol subset, declared symbol flags for both sets, stable covered/requested flag query helpers, initializer symbol metadata, the associated responsibility `ResourceTracker`, the associated ORC resource key through LLVM's safe `withResourceKeyDo` path, runtime materializing-symbol declaration via `define_materializing_symbol()` / `define_materializing_symbols()`, user-directed lazy replacement of unrequested symbols via `defer_symbols()`, synchronous delegated absolute-symbol resolution via `delegate_absolute_symbol()` / `delegate_absolute_symbols()`, emitted dependency groups via `add_emitted_dependency()`, and imperative `define_absolute_symbol()`, `define_absolute_symbols()`, and `fail()` operations while preserving the older `(unit_name, symbols)` callback form
- `materialize_requested_only` lazy absolute mode, which uses `MaterializationResponsibility::replace` to keep unrequested symbols lazy and materialize requested subsets incrementally
- `JITEvaluatedSymbol`
- `JITSymbolFlags`
- Native `SymbolMap`-style absolute symbol batches with per-symbol raw and target flags.
- lookup flag value objects
- `LLJIT.lookup()` against a single `JITDylib`
- `LLJIT.lookup()` against an explicit `JITDylib` search order
- `LLJIT.lookup_many()` with structured `JITEvaluatedSymbol` results
- `LLJIT.lookup_many_ex()` with lookup kind, required symbol state, per-symbol lookup flags, and per-JITDylib lookup flags
- `LLJIT.lookup_flags()` for non-materializing symbol flag checks with lookup kind, per-symbol flags, and per-JITDylib flags
- `LLJIT.has_platform_support`, `LLJIT.initialize()`, `LLJIT.deinitialize()`, and `JITDylib` initialize/deinitialize proxies, guarded against engines without PlatformSupport
- lookup result flags including raw and target flags
- typed native ORC error classification for common ORC errors, including symbol-not-found and materialization-failure paths
- weakly-referenced multi-symbol lookup
- `ResourceTracker`
- `JITDylib.set_link_order()`
- `JITDylib.add_to_link_order()`
- `JITDylib.replace_in_link_order()`
- `JITDylib.remove_from_link_order()`
- `JITDylib.get_link_order()`
- `JITDylib.get_dfs_link_order()`
- `JITDylib.get_reverse_dfs_link_order()`
- `JITDylib.remove_symbols()`
- `JITDylib.dump()`
- `JITDylib.define_alias()`
- `JITDylib.define_aliases()`
- `JITDylib.define_reexport()`
- `JITDylib.define_reexports()`
- Native `SymbolAliasMap`-style alias and eager reexport batches, including per-alias raw/target flags.
- dynamic-library generator factories with optional Python symbol predicates and removable native `DefinitionGenerator` handles
- `LocalCXXRuntimeOverrides` for local `__cxa_atexit` / `__dso_handle` overrides and explicit destructor execution
- `CtorDtorRunner` for explicit `llvm.global_ctors` / `llvm.global_dtors` scanning from unconsumed `ThreadSafeModule` handles and manual `run()`
- `JITDylib.define_custom_materialization_unit()` for context-first Python callback MUs with per-symbol flags, optional initializer symbols, discard callbacks, requested-only replacement, and runtime-added materializing symbols.
- `JITDylib.define_ir_materialization_unit()` for explicit native `BasicIRLayerMaterializationUnit` definition through LLJIT's `IRCompileLayer`.
- `JITDylib.define_object_materialization_unit()` for explicit native `BasicObjectLayerMaterializationUnit` definition through LLJIT's object linking layer.
- Borrowed layer handles for LLJIT's IR compile layer, IR transform layer, object transform layer, and object linking layer; IR layers expose `clone_to_new_context_on_emit`, the compile layer exposes a notify-compiled observation callback, the compile layer's borrowed compiler exposes read-only mangling options, and object layers expose JITLink detection plus stable LinkGraph/ObjectLinkingLayer option setters.
- `ObjectLayer.add_eh_frame_registration_plugin()` and `.add_unwind_info_registration_plugin()` install LLVM's built-in registration plugins on an LLJIT-owned `ObjectLinkingLayer` and return removable `ObjectLinkingLayerPlugin` handles.
- The low-level `lljit.orc` module owns its builder options directly and does not import the stable facade layer.

Important limitation: this is not complete ORC coverage yet. Unsupported deep ORC operations raise `NotImplementedError`.

### Runtime Helper Layer

- `RuntimeSpec`
- `RuntimeLibrary` descriptor
- `SymbolCheckReport`
- `address_of_ctypes_function`
- `address_of_symbol`
- `attach_symbols`
- `load_dynamic_library`
- `attach_dynamic_library`

### Diagnostics Layer

- `ObjectInspection`
- `SectionInfo`
- `SymbolInfo`
- `RelocationInfo`
- `inspect_object`
- `inspect_object_file`
- `dump_symbols`
- `dump_sections`
- `dump_relocations`
- Object-file inspection does not invoke external LLVM command-line tools at runtime.
- Real symbol, section, and relocation inspection is covered by tests using objects generated from `llvm-as` and `llc -filetype=obj`.
- `probe_eh()` runs real JITLink-backed EH probes through native safe-entry wrappers:
  - a JIT `invoke` / `landingpad` function that catches a native C++ exception
  - a may-throw JIT function without a landingpad whose uncaught exception is caught by the native safe-entry wrapper
  - a cleanup landingpad that runs cleanup code, resumes unwinding, and is then caught by the native safe-entry wrapper
  - a JIT catch-all landingpad that calls `__cxa_rethrow`, runs its catch cleanup, resumes unwinding, and is then caught by the native safe-entry wrapper
- `explain_eh_capabilities()` combines conservative engine capability fields with runtime probe evidence.
- `diagnostics.require_eh()` returns validated EH capabilities or raises when throw-through-JIT EH is not proven.

## Explicitly Incomplete

### Native ORC Coverage

- Full `ExecutionSession` management is not exposed yet:
  - session lifecycle remains owned by `LLJIT`
  - asynchronous lookup callbacks are not exposed
  - resource-manager registration is implemented as a lightweight callback wrapper; richer callback contexts are still future work
  - resource keys can be observed from `ResourceTracker` and `MaterializationContext`
- Full materialization units and responsibilities:
  - lazy absolute symbol materialization is implemented
  - context-first custom callback materialization units are implemented for absolute-address resolution workflows, including runtime-added materializing symbols
  - explicit IR layer materialization units are implemented for `ThreadSafeModule` inputs
  - explicit object layer materialization units are implemented for object bytes and object-file paths
  - lazy callbacks can inspect basic `MaterializationResponsibility` context, including declared symbol flags, define extra materializing symbols, declare emitted dependency groups, and resolve/fail absolute symbols imperatively
  - requested-only lazy materialization uses `replace` internally for unrequested symbols
  - public C++ MaterializationUnit subclass handles and public child-responsibility handles are not exposed yet
- Layer exposure is intentionally shallow so far:
  - LLJIT-owned IR/Object layer handles are exposed as borrowed wrappers
  - object-linking layers expose JITLink detection plus object-flag override and auto-claim-responsibility toggles
  - LLVM's built-in EH frame and unwind-info registration plugins can be installed and removed through named plugin handles
  - custom compiler construction/replacement, object-layer diagnostics, generic plugin callbacks, and platform-specific plugin families are not exposed yet
- Custom Python `DefinitionGenerator` implementations.
- Lazy JIT / `LLLazyJIT`.

### EH / Unwind

- JITLink can be requested, LLVM's built-in EH frame and unwind-info registration plugins can be installed on the object linking layer, and minimal native throw-through-JIT probes exist for JIT landingpad catch, cleanup/resume, JIT catch/rethrow, and safe-entry catch-all behavior.
- EH capability reporting is conservative.
- The EH test runtime is still minimal and embedded in the native library rather than a broader reusable runtime fixture.
- No Cy-like runtime EH integration test yet.

### Diagnostics

- Lookup failure explanation is not implemented beyond normal exceptions.
- Runtime library symbol checking is not integrated with object inspection yet.
- EH probe and capability reports are implemented for the minimal native C++ throw-through-JIT case.

### Packaging

- `python setup.py install` and `python setup.py uninstall` work for local development.
- Public source-distribution and wheel policy is not finalized.
- Binary wheel policy is not finalized.

## Current Verification Commands

```bash
cd /Users/bowenxu/Codes/cy-lang/lljit
.venv/bin/python setup.py build_ext --inplace
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p 'test_*.py'
```

Current result:

```text
120 unittest tests passed
```

## Next Implementation Priorities

1. Expand materialization unit and materialization responsibility surfaces.
2. Add EH validation probes and JITLink plugin capability reporting.
3. Add lazy JIT support as a sibling API.
