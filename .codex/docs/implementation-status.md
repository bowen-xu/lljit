# Implementation Status

This file tracks the implementation state of the current code. The active design
target is `.codex/cy-lang-lljit-design.md`.

The previous broad public-package design in `.codex/design.md` is deprecated and
should be treated as historical context only.

## Current Target

The current development machine builds against LLVM 22.1.3. The current target is
Cy-specific native LLVM / ORC LLJIT backend integration, not public ORC / LLJIT
API completeness. The backend target covers Cy's current `llvmlite.binding`
usage for linking, optimization, JIT execution, and object emission; EH support
is required but is not the only design driver. After the backend migration, the
producer side must also remove `llvmlite.ir` so the final Cy toolchain has no
`llvmlite` dependency.

LLVM 22 API coverage is still recorded in `.codex/docs/api-coverage-llvm-22.md`,
but that file belongs to the deprecated public-package completeness plan.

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
  - `ptr()`
  - `i64(i64)`
  - `i64(i64, i64)`
- Inspect object bytes and object files through LLVM Object APIs and return structured symbol, section, relocation, and unwind-section metadata.
- Conservative EH capability reporting.
- Native EH probe helpers for a package-owned C++ throw helper, Itanium personality, catch bookkeeping, rethrow, and cleanup marker function addresses.

### Stable Facade Layer

- `LLJITOptions`
- Public `lljit.__version__` exported from `lljit._version`; `setup.py`, `pyproject.toml` dynamic metadata, and CMake/native build metadata read the same module for package versioning.
- Effective `LLJIT.options` snapshots after constructor keyword overrides, including explicit boolean overrides for `process_symbols` and `auto_mangle`
- PEP 517 wheel builds through `scikit-build-core` and installs a wheel containing `lljit/liblljit_native.dylib`; local CPython 3.12 wheel-install smoke verification passes.
- Package includes a `py.typed` marker so downstream type checkers can consume the inline type annotations.
- PEP 517 source distribution builds successfully, contains the CMake/native sources and `py.typed`, and can be used as input to build a wheel locally.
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
- Facade `create_library(..., link_against=...)`, `Library.set_link_order()`, and `Library.get_link_order()` for stable multi-library dependency lookup.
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
- Owner-retaining no-throw `ctypes` wrappers that reject calls after the owner is closed.
- Owner-retaining safe-entry wrappers that reject calls after the owner is closed.
- Native safe-entry wrappers for narrow signatures, including `EntrySignature.ptr_0()`.
- `require_eh()` fails explicitly when native throw-through-JIT support is not validated.

### Low-Level `lljit.orc` Namespace

Implemented as a native-handle-backed ORC-shaped Python API for core objects:

- `LLJITBuilder`
- `LLJIT`
- `JITDylib`
- `LLJIT.process_symbols_jit_dylib`, `LLJIT.platform_jit_dylib`, and `LLJIT.load_platform_dynamic_library()`
- `ExecutionSession` native borrowed handle with target triple, page size, session dump diagnostics, direct JITDylib creation and lookup, bare JITDylib creation, symbol interning, symbol-pool state, error reporting, and Python error-reporter callbacks.
- `ExecutionSession.remove_jit_dylib(s)` and `LLJIT.remove_jit_dylib(s)` for single and ordered batch JITDylib removal, with known Python borrowed handles marked closed after removal
- `ExecutionSession.register_resource_manager()` for native `ResourceManager` callbacks on resource removal and transfer, using either positional JITDylib/resource-key payloads or `ResourceRemoveContext` / `ResourceTransferContext` objects that can resolve the current `JITDylib` wrapper
- `JITTargetMachineBuilder` native owned handle with host detection, explicit triple construction, CPU/features/feature-vector/codegen opt/relocation-model/code-model settings, typed `TargetOptions` and `MCTargetOptions` snapshots, BB sections function-list buffers, default data-layout query, and target-machine creation validation
- `MangleAndInterner` native owned handle for linker symbol mangling and interning
- `ThreadSafeContext`
- `ThreadSafeModule`
- `parse_ir`
- `parse_bitcode`
- `LLJIT.add_object_file()` for object paths and object bytes through tracker-aware `JITDylib` ownership
- `LLJIT.link_static_library()` for archive paths and archive bytes
- `LLJITBuilder` setters are chainable, matching the builder-style public API used by `JITTargetMachineBuilder`, and `LLJITBuilder.describe()` returns serializable `LLJITBuilderInfo` configuration snapshots before engine creation.
- `LLJITBuilder.set_data_layout()` for explicit LLVM data layout selection before engine creation.
- `LLJITBuilder.set_process_symbols_jitdylib_setup()` for LLVM ProcessSymbols JITDylib setup policy control in inactive/no-process configurations.
- `LLJITBuilder.set_link_process_symbols_by_default()` is tri-state internally: unset preserves LLVM's default link-order policy, while explicit `False`/`True` calls LLVM's builder setter with that value. LLVM's native platform setup still requires a ProcessSymbols JITDylib, so disabling this flag is intended for inactive/manual platform configurations unless the caller supplies a compatible platform setup.
- `LLJITBuilder.set_compile_function_creator()` for controlled LLVM compile-function creator policies: default, `SimpleCompiler`, or `ConcurrentIRCompiler`.
- `LLJITBuilder.set_pre_platform_object_linking_plugins()` for installing LLVM's built-in EH frame and unwind-info registration plugins before platform setup.
- `LLJITBuilder.set_notify_created()` for read-only LLVM `NotifyCreated` snapshots that can abort engine creation on callback failure.
- `LLJITBuilder.set_object_cache()` and `LLLazyJITBuilder.set_object_cache()` for builder-time object cache callbacks
- `LLJITBuilder.set_num_compile_threads()` and `set_support_concurrent_compilation()` for native LLJIT compile-concurrency settings
- `LLJITBuilder.set_platform_setup()` for LLVM default, generic IR platform, or inactive platform setup selection
- `LLLazyJIT` and `LLLazyJITBuilder` for creating a real LLVM lazy JIT sibling engine while reusing the existing low-level `LLJIT` lifecycle, JITDylib, lookup, and layer wrappers.
- `LLLazyJITBuilder.set_lazy_compile_failure_addr()` for LLVM's lazy compile failure address option.
- `LLLazyJITBuilder.set_lazy_partition_function()` for LLVM's built-in lazy IR partition policies: default, compile requested symbols, or compile whole module.
- `LLLazyJIT.add_lazy_ir()`, `add_lazy_bitcode()`, and `add_lazy_ir_module()` for textual IR, LLVM bitcode, and `ThreadSafeModule` inputs through LLVM's `addLazyIRModule` path.
- `LocalIndirectStubsManager` for LLVM's local indirect stubs manager: create stubs, bulk-create stubs, find callable stub symbols, find implementation-pointer symbols, and update implementation pointers.
- `LocalLazyCallThroughManager` for LLVM's local lazy call-through manager: create call-through trampolines for existing `JITDylib` symbols, observe the last resolved target address, and register Python notify-resolved callbacks.
- `JITDylib.define_lazy_reexports()` and `LazyReexportsMaterializationUnit` for LLVM's local lazy reexport materialization-unit path using local call-through and indirect-stub managers.
- `LLJIT.set_ir_transform()` and `LLJITBuilder.set_ir_transform()` for textual IR bytes-in/bytes-out callbacks
- `LLJIT.set_object_transform()` and `LLJITBuilder.set_object_transform()` for object bytes-in/bytes-out callbacks
- `JITDylib.define_lazy_absolute_symbols()` for a first custom `MaterializationUnit` surface backed by native `MaterializationResponsibility` resolve/emit/fail handling and optional discard callbacks
- Lazy absolute materialization units can declare per-symbol `JITSymbolFlags` through dict-style symbol definitions.
- Lazy absolute materialization units can declare an optional initializer symbol, validated against the unit symbol set and exposed through callback context.
- `MaterializationContext` for lazy absolute callbacks, exposing the unit name, target JITDylib name and object, owning `ExecutionSession`, all responsibility symbols, current requested-symbol subset, declared symbol flags for both sets, stable covered/requested flag query helpers, initializer symbol metadata, the associated responsibility `ResourceTracker`, the associated ORC resource key through LLVM's safe `withResourceKeyDo` path, runtime materializing-symbol declaration via `define_materializing_symbol()` / `define_materializing_symbols()` on parent and child responsibilities, user-directed lazy replacement of unrequested symbols via `defer_symbols()`, explicit replacement with native absolute-symbol MUs via `replace_absolute_symbol()` / `replace_absolute_symbols()`, synchronous delegated absolute-symbol resolution via `delegate_absolute_symbol()` / `delegate_absolute_symbols()`, callback-scoped child `MaterializationResponsibility` handles via `delegate_symbols()` with target/resource/symbol/requested context observation, emitted dependency groups via `add_emitted_dependency()` and all-covered-symbol dependency helpers via `add_emitted_dependency_for_all()` on parent and child responsibilities, and imperative `define_absolute_symbol()`, `define_absolute_symbols()`, and diagnostic `fail()` operations while preserving the older `(unit_name, symbols)` callback form
- `materialize_requested_only` lazy absolute mode, which uses `MaterializationResponsibility::replace` to keep unrequested symbols lazy and materialize requested subsets incrementally
- `JITEvaluatedSymbol`
- `JITSymbolFlags` with raw bitset and dict round-trip helpers
- Native `SymbolMap`-style absolute symbol batches with per-symbol raw and target flags.
- lookup flag value objects
- `LLJIT.lookup()` against a single `JITDylib`
- `LLJIT.lookup()` against an explicit `JITDylib` search order
- `LLJIT.lookup_many()` with structured `JITEvaluatedSymbol` results
- `LLJIT.lookup_many_ex()` with lookup kind, required symbol state, per-symbol lookup flags, and per-JITDylib lookup flags
- `LLJIT.lookup_flags()` for non-materializing symbol flag checks with lookup kind, per-symbol flags, and per-JITDylib flags
- `LLJIT.has_platform_support`, `LLJIT.initialize()`, `LLJIT.deinitialize()`, and `JITDylib` initialize/deinitialize proxies, guarded against engines without PlatformSupport and verified with a real `llvm.global_ctors` / `llvm.global_dtors` lifecycle fixture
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
- `ReexportsGenerator` and `generator_for_reexports()` for lazy cross-`JITDylib` reexports with optional Python predicates and removable native handles.
- `StaticLibraryDefinitionGenerator` and `generator_for_static_library()` for removable path/bytes archive generators backed by LLVM's static-library generator.
- `CustomDefinitionGenerator`, `DefinitionGeneratorContext`, and `generator_from_callback()` for synchronous Python-backed definition generators that can inspect lookup kind, JITDylib lookup flags, required/weak symbol groups, and serializable context snapshots, then define requested symbols through context helpers, return an absolute-symbol map, or explicitly continue lookup to later generators.
- `JITDylib` retains attached Python generator wrappers so ctypes callback trampolines remain alive while native ORC may call them; generator removal and engine/JITDylib close paths release those references after native use is finished.
- `LocalCXXRuntimeOverrides` for local `__cxa_atexit` / `__dso_handle` overrides and explicit destructor execution
- `CtorDtorRunner` for explicit `llvm.global_ctors` / `llvm.global_dtors` scanning from unconsumed `ThreadSafeModule` handles and manual `run()`
- `JITDylib.define_custom_materialization_unit()` for context-first Python callback MUs with per-symbol flags, optional initializer symbols, discard callbacks, requested-only replacement, and runtime-added materializing symbols.
- Public Python `MaterializationUnit` descriptors, including `AliasMaterializationUnit`, `ReexportsMaterializationUnit`, `AbsoluteSymbolsMaterializationUnit`, `CustomMaterializationUnit`, `LazyAbsoluteSymbolsMaterializationUnit`, `BasicIRLayerMaterializationUnit`, and `BasicObjectLayerMaterializationUnit`, plus `JITDylib.define_materialization_unit()` and `LLJIT.define_materialization_unit()` helpers for separating MU construction from definition.
- `JITDylib.define_ir_materialization_unit()` for explicit native `BasicIRLayerMaterializationUnit` definition through LLJIT's `IRCompileLayer`.
- `JITDylib.define_object_materialization_unit()` for explicit native `BasicObjectLayerMaterializationUnit` definition through LLJIT's object linking layer.
- Borrowed layer handles for LLJIT's IR compile layer, IR transform layer, object transform layer, and object linking layer; IR layers expose `clone_to_new_context_on_emit`, stable `IRLayerInfo` diagnostic snapshots, and compile-layer notify-compiled observation callbacks; the compile layer's borrowed compiler exposes read-only mangling options, and object layers expose `ObjectLayerInfo` diagnostic snapshots, JITLink detection, built-in plugin capability reporting, plus stable LinkGraph/ObjectLinkingLayer option setters.
- `ObjectLayer.add_eh_frame_registration_plugin()` and `.add_unwind_info_registration_plugin()` install LLVM's built-in registration plugins on an LLJIT-owned `ObjectLinkingLayer` and return removable `ObjectLinkingLayerPlugin` handles.
- The low-level `lljit.orc` module owns its builder options directly and does not import the stable facade layer.

Important limitation: this is not complete ORC coverage yet. Unsupported deep ORC operations raise `NotImplementedError`.

### Runtime Helper Layer

- `RuntimeSpec`
- `RuntimeSpec.from_symbols()` covers required, optional, personality, throw, catch, and version symbol groups.
- `RuntimeLibrary` descriptor
- `SymbolCheckReport`
- `RuntimeLibraryReport`
- `check_object_symbols()` for checking runtime symbol specifications against LLVM object inspection results from object paths, bytes, or precomputed `ObjectInspection` values.
- `check_dynamic_library_symbols()` for checking required and optional runtime symbols in a local dynamic library through the platform dynamic loader.
- `address_of_ctypes_function`
- `address_of_symbol`
- `attach_symbols`
- `load_dynamic_library`
- `attach_dynamic_library`

### Diagnostics Layer

- `BuildInfo`
- `build_info()` for loaded package/native-library version, ABI version, LLVM version, native library path, native build type, compiler id/version, and recorded llvm-config path metadata.
- `native_library_path()` in the diagnostics namespace.
- `HostTargetInfo`
- `host_target_info()` reports target triple, host CPU, feature string, default data layout, inferred object format, and LLVM version.
- `supported_targets()` reports LLVM target names registered by the native library.
- `RegisteredSymbolInfo`
- `list_registered_symbols()` reports explicit absolute-symbol registrations known to the Python facade and low-level ORC wrappers.
- `ObjectInspection`
- `SectionInfo`
- `SymbolInfo`
- `RelocationInfo`
- `inspect_object`
- `inspect_object_file`
- `dump_symbols`, `dump_sections`, and `dump_relocations` for object files and in-memory object bytes.
- `LibraryInfo`
- `list_libraries()` for facade and low-level LLJIT engines, including tracked closed facade libraries.
- `LookupFailureReport`
- `explain_lookup_failure()` explains weak ORC lookup visibility, stable facade lookup visibility, missing symbols, runtime/EH-like missing symbol candidates, similar registered-symbol hints, searched `JITDylib`s/libraries, `ExecutionSession.dump()`, and per-`JITDylib.dump()` state when low-level ORC handles are available.
- `check_required_symbols()` returns `SymbolCheckReport` for required-symbol visibility checks over stable facade libraries or low-level ORC `JITDylib` search targets.
- `check_runtime_library()` checks required exported symbols from a dynamic runtime library and returns `RuntimeLibraryReport`.
- `LookupFailureReport`, `EHProbeReport`, and `EHCapabilityReport` expose both `format_summary()` and `format()` for CLI-friendly summaries; `EHCapabilityReport.require()` raises `LLVMError` with explicit missing EH capability keys when validation fails.
- Object-file inspection does not invoke external LLVM command-line tools at runtime.
- Real symbol, section, and relocation inspection is covered by tests using objects generated from `llvm-as` and `llc -filetype=obj`.
- `probe_eh()` runs real JITLink-backed EH probes through native safe-entry wrappers:
  - a JIT `invoke` / `landingpad` function that catches a native C++ exception
  - a may-throw JIT function without a landingpad whose uncaught exception is caught by the native safe-entry wrapper
  - a nested JIT-to-JIT call where an exception unwinds through the inner JIT frame and is caught by an outer JIT landingpad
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
  - lazy callbacks can inspect basic `MaterializationResponsibility` context, including declared symbol flags, define extra materializing symbols, declare emitted dependency groups over explicit or all covered symbols, delegate child responsibilities, and resolve/fail absolute symbols imperatively
  - requested-only lazy materialization uses `replace` internally for unrequested symbols, and callback contexts can explicitly replace covered symbols with a native absolute-symbol MU
  - callback-scoped delegated child `MaterializationResponsibility` handles are exposed for target/resource/symbol/requested context observation, runtime materializing-symbol declaration, explicit absolute-symbol resolve, explicit and all-symbol emitted-dependency declaration, emit, and diagnostic fail workflows
  - Python MaterializationUnit descriptors are exposed for aliases, reexports, absolute symbols, callback-backed units, and basic IR/object-layer units, with static pre-definition metadata available through `describe()` / `MaterializationUnitInfo`; native C++ MaterializationUnit subclass handles and arbitrary public MaterializationResponsibility handles are not exposed yet
- Layer exposure is intentionally shallow so far:
  - LLJIT-owned IR/Object layer handles are exposed as borrowed wrappers
  - object-linking layers expose JITLink detection, built-in plugin capability reporting, object-flag override, and auto-claim-responsibility toggles
  - LLVM's built-in EH frame and unwind-info registration plugins can be installed and removed through named plugin handles
  - custom compiler construction/replacement, object-layer diagnostics, generic plugin callbacks, and platform-specific plugin families are not exposed yet
- Lazy JIT builder-level custom call-through manager injection, arbitrary partition callbacks, remote/EPC call-through and stubs managers, and ORC-runtime `LazyReexportsManager`.

### EH / Unwind

- JITLink can be requested, LLVM's built-in EH frame and unwind-info registration plugins can be installed on the object linking layer, and native throw-through-JIT probes exist for JIT landingpad catch, nested JIT-to-JIT unwind, cleanup/resume, JIT catch/rethrow, and safe-entry catch-all behavior.
- EH capability reporting is conservative.
- The EH test runtime is still minimal and embedded in the native library rather than a broader reusable runtime fixture.
- No Cy-like runtime EH integration test yet.

### Diagnostics

- Lookup failure explanation is implemented for synchronous low-level ORC LLJIT lookups and stable facade library lookups through `diagnostics.explain_lookup_failure()`, including simple similar-symbol hints from explicit Python-registered absolute symbols and runtime/EH-like missing symbol candidate classification.
- Registered-symbol diagnostics currently cover explicit absolute symbols registered through Python wrappers; full IR/object/generator symbol enumeration remains future work.
- Runtime object-symbol checking is integrated with object inspection for object files and object bytes; local dynamic-library symbol inspection is implemented for loadability and required/optional exported-symbol checks.
- EH probe and capability reports are implemented for native C++ throw-through-JIT cases, including nested JIT-to-JIT unwind into an outer landingpad.

### Packaging

- `python setup.py install` and `python setup.py uninstall` work for local development.
- Public package release policy is no longer the current target.
- Packaging work should focus on making the native LLJIT backend importable from
  the cy-lang development environment.

## Current Verification Commands

```bash
cd /Users/bowenxu/Codes/cy-lang/lljit
.venv/bin/python setup.py build_ext --inplace
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p 'test_*.py'
```

Current result:

```text
206 unittest tests passed
```

## Next Implementation Priorities

1. Add source-audit guardrails for current `llvmlite.binding`, MCJIT, `clang`, and `clang++` backend usage.
2. Add narrow Cy-specific native LLVM ABI entry points for parse/link/verify, optimization, and object emission so `cyc.support` and `cyc.optimization` can stop using `llvmlite.binding`.
3. Add Cy-specific ORC LLJIT create/run/destroy and safe `i64()` entry execution for `cy run`.
4. Move support runtime out of per-run `support.ll` parsing/linking; preserve inline primitives as codegen-emitted `alwaysinline` IR, use cached package-built bitcode only for small helpers that truly need IR-level optimization, and register normal runtime support as native process/absolute symbols.
5. Remove `clang` / `clang++` and external linker subprocesses from strict `cy run`; `cy build` must also move object emission and linking into native LLVM/LLD or Cy-owned in-process APIs.
6. Add a Cy-shaped EH validation fixture that covers personality, throw/catch, cleanup/resume, rethrow, and safe-entry uncaught handling before making LLJIT the default run backend.
7. After the backend is stable, replace `cyc.codegen`'s `llvmlite.ir` producer dependency through the planned C++ compiler path using LLVM's official C++ `IRBuilder<>` APIs; avoid building a large Python IRBuilder clone.
