# Implementation Status

This file tracks the implementation state of the current code. The active design
target is `.codex/cy-lang-lljit-design.md`.

The previous broad public-package design in `.codex/design.md` is deprecated and
should be treated as historical context only.

## Current Target

The current development machine builds against LLVM 22.1.8. The current target is
Cy-specific native LLVM / ORC LLJIT backend integration, not public ORC / LLJIT
API completeness. The backend target covers Cy's current `llvmlite.binding`
usage for linking, optimization, JIT execution, and object emission; EH support
is required but is not the only design driver. After the backend migration, the
producer side must also remove `llvmlite.ir` so the final Cy toolchain has no
`llvmlite` dependency.

LLVM 22 API coverage is still recorded in `.codex/docs/api-coverage-llvm-22.md`,
but that file belongs to the deprecated public-package completeness plan.

## Latest Native IR Producer Progress

The active producer follow-up plan is
`.codex/plans/cy-native-ir-producer-plan.md`. The current implementation has
advanced several of that plan's compatibility phases:

- Pointer-to-aggregate legacy "bitcasts" are now treated as opaque-pointer
  metadata reannotation in the Cy IR C API rather than as invalid LLVM
  `CreateBitCast(ptr, aggregate)` operations.
- Store coercion now detects aggregate destinations with pointer sources and
  emits a load of the aggregate value before storing, fixing raw class-value
  copy lowering under opaque pointers.
- Native type/value handles now expose additional llvmlite-compatible surface
  needed by current Python codegen: array `.element` / `.count` and builder
  arithmetic/bitwise method proxies such as `builder.add(...)`.
- GEP lowering can recover pointee metadata from MIR `ref` / `cref` / `uref`
  types when the runtime value is an opaque pointer without attached metadata.
- Aggregate type/value handles now preserve direct pointer/function element
  metadata through null constants, aggregate constants, load, insertvalue, and
  extractvalue. This is enough for tuple iterator pointer slots and representative
  vref table access paths under LLVM opaque pointers.
- Tuple iterator storage now treats the tuple slot as `ref[tuple[...]]`, so the
  iterator stores a tuple address instead of copying tuple aggregate bytes into a
  pointer field.
- Vref table helper code explicitly reannotates vtable pointers and erased
  function-slot pointers at the Cy ABI boundary.
- Class assignment integration tests now accept LLVM 22 opaque-pointer textual
  IR while continuing to verify semantic behavior: `call` versus `invoke`,
  target symbols, zero-cost EH lowering, absence of legacy EH state, module
  init/fini behavior, and runtime results.
- Container and iterator producer fixes now cover several previously crashing
  paths: aggregate temporary stores copy the pointed-to aggregate value instead
  of storing raw `ptr` into aggregate slots, saved iterator cleanup loads the
  saved iterator pointer before GEP, array iterator storage slots are typed as
  `ref[array[...]]`, and return lowering uses the MIR return type before
  falling back to the declared LLVM function signature. These fixes keep the
  compatibility behavior at the producer/codegen boundary rather than expanding
  `lljit` into a general Python IRBuilder clone.
- Native constant handles now expose llvmlite-compatible `.constant` metadata.
  Null constants report `constant is None`, while integer, floating, bytes, and
  aggregate constants preserve their Python payload. This fixes variant
  hash/equality wrapper lowering paths that call `_is_null_constant(...)`.
- Array value-boundary retain now treats pointer-backed array values as array
  addresses and loads them before `extractvalue`, including native handles whose
  equivalent array type metadata is not the same handle identity. This removes a
  native-provider segfault in vref interface array parameter lowering.
- Function type and function value metadata now preserve aggregate element
  pointee/function metadata for native function parameters and returns. This
  lets vref method wrappers load vtable fields and callable arguments from
  aggregate function arguments without falling back to textual typed-pointer
  assumptions.
- Class values stored in variant payloads are normalized to inline aggregate
  values before storage. Variant member address lowering can therefore return
  the payload address for both direct constructor and type-object constructor
  paths, fixing class-interface `isinstance` narrowing after attr/subscript
  assignment and callable parameters over `variant[Class, None]`.
- Recent verification:
  - `tests.unit.test_native_ir_provider`,
    `tests.unit.test_codegen_ir_factory`,
    `tests.unit.test_cy_lljit_backend_audit`,
    `tests.integration.test_lljit_backend_integration`, and
    `tests.integration.test_lljit_status_cli`: 119 tests OK.
  - `tests.integration.test_class_assign_integration`,
    `tests.integration.test_tuple_integration`,
    `tests.integration.test_container_integration`, and
    `tests.integration.test_vref_integration`: 418 tests OK.
  - Full `tests.integration.test_vref_integration`: 207 tests OK, including
    vref callable parameters with variant class arguments, type-object
    construction into variants, and class-interface narrowing invalidation after
    attr/subscript assignment.
  - `lljit` submodule unittest discovery: 242 tests OK.
  - `./cy run fibonacci.cy`: prints `102334155`.
  - `./cy lljit-status --enforce-complete`: complete, 10/10 gates.
  - `python tools/audit_cy_lljit_backend.py`: only the two approved
    test/tooling `llvmlite.ir` fixtures remain.

## Cy Backend Migration Guardrails

- `tools/audit_cy_lljit_backend.py` inventories the current Cy backend migration
  surface by scope: `runtime_backend`, `legacy_backend`, `producer_codegen`,
  `tooling`, and `tests`.
- The audit tracks `llvmlite.binding`, `llvmlite.ir`, MCJIT compiler creation,
  and external compiler/linker/archive subprocess usage, including
  `clang`, `clang++`, `c++`, `ld`, `ld64`, `lld`, `llvm-ar`, `ar`, and
  `ranlib`.
- External build-tool subprocess detection covers literal argv lists, absolute
  tool paths such as `/usr/bin/clang++`, shell command strings passed to
  subprocess APIs, `os.system()` / `os.popen()`, and wrapper forms such as
  `xcrun --sdk macosx clang++` or `xcrun ld64`. This closes the common ways
  external compiler/linker/archive fallback could re-enter while still ignoring
  mock assertions that merely mention those commands in tests.
- The same audit now has a `--enforce-no-support-ir-hot-path` gate that rejects
  non-test calls to `ensure_support_ir()`, preventing `support/support.ll` from
  re-entering the Cy runtime or tooling hot path after the native support runtime
  migration.
- It also has a `--enforce-no-support-ir-cache-api` gate that rejects non-test
  definitions of removed runtime-facing cache APIs such as
  `ensure_support_ir()`.
- `--enforce-no-support-ir-file-references` rejects non-test direct file-path
  references to `support/support.ll`; there is no runtime-facing support IR
  cache API left in `cyc.support`.
- `tests/unit/test_cy_lljit_backend_audit.py` records the current inventory shape
  without treating legacy paths as the final state. The current enforced
  inventory is exactly two non-production hits:
  `tests/unit/codegen_ir_helpers.py` and `tools/codegen_ir_helpers.py` import
  `llvmlite.ir` as test/tooling fixtures. Production source no longer contains
  an active `llvmlite.ir` producer hit.
- The status audit also runs an import-time isolation probe in fresh Python
  subprocesses. Importing `cyc.compiler`, `cyc.codegen.llvm_gen`,
  `cyc.codegen.ir_factory`, and `cyc.codegen.ir_backend_registry` must not load
  `cyc.codegen.ir`, `cyc.codegen.llvmlite_ir_provider`, or `llvmlite.ir`. This
  proves the current provider boundary and default-provider registry can be
  imported without activating the transitional producer shim, leaving room for
  a C++ producer backend to be injected later.
- The migration status JSON now includes `capabilities.producer_backend`, a
  provider-selection report that records the selected
  `CY_LLJIT_PRODUCER_BACKEND` value, provider cache key, native-replacement
  status, and the remaining producer gap. The native provider is now the default
  production backend, implements the current 87-method Python provider contract,
  and reports `native_replacement=true` with no missing provider methods. The
  transitional production `llvmlite_ir_provider.py` file has been removed; only
  test/tooling fixture imports remain in the source audit.
- The `lljit` native layer now exposes `cy_ir_builder_probe()`, a narrow
  capability probe that constructs and verifies a minimal `i64 @main()`
  module through LLVM's C++ `LLVMContext` / `Module` / `IRBuilder<>` APIs. The
  Cy producer registry reports this under
  `capabilities.producer_backend.native_cpp_ir_builder_probe` when
  `CY_LLJIT_PRODUCER_BACKEND=native` is selected. This proves the intended C++
  IR construction route without exposing a general Python `lljit.ir` clone, and
  it does not mark the native producer provider as available.
- `cyc.codegen.native_ir_provider.NativeIRProviderSkeleton` is now the concrete
  native producer cutover object. It now implements the first real C++ producer
  method slices through native opaque handles: `int_type`, `pointer_type`,
  `array_type`, `literal_struct_type`, `void_type`, `function_type`, `module`,
  `set_module_triple`, `module_ir`, integer `constant`, `function`,
  `function_type_arg_types`, `function_type_return_type`, `function_args`,
  `function_arg_types`, `function_return_type`, `find_global`, `get_global`,
  `global_variable`, `set_linkage`, `set_global_constant`, `set_initializer`,
  `append_basic_block`, `block_name`, `block_is_terminated`, `builder_at`,
  `builder_position_at_end`, `builder_current_block`,
  `builder_current_function`, `builder_return`, `builder_return_void`,
  `builder_unreachable`, `builder_branch`, `builder_add`, `builder_sub`,
  `builder_mul`, `builder_sdiv`, `builder_udiv`, `builder_srem`,
  `builder_urem`, `builder_and_`, `builder_or_`, `builder_xor`, `builder_shl`,
  `builder_lshr`, `builder_ashr`, and `builder_not_`. These slices
  can build and verify a minimal `i64 @main()` returning `42`, an internal
  constant global initialized to `42`, function metadata/global lookup, integer
  arithmetic/bitwise/shift expressions, simple branch-to-`ret void` control
  flow, conditional branch diamond control flow, block
  introspection/insertion-point movement, and basic local-memory IR through
  `builder_alloca`, `builder_store`, and
  `builder_load` for alloca/global pointer values. The builder pointer slice now
  also covers `builder_bitcast` and `builder_gep`; the native value handles carry
  minimal pointee-type metadata so LLVM opaque-pointer GEP/load calls can be
  formed without exposing a Python `lljit.ir` type system. Integer comparison
  and cast lowering now covers `builder_icmp_signed`, `builder_icmp_unsigned`,
  `builder_inttoptr`, `builder_ptrtoint`, `builder_zext`, `builder_sext`, and
  `builder_trunc`, giving the native producer enough surface for basic
  condition values and integer width/pointer conversions. Floating-point
  producer coverage now includes `float_type`, `double_type`, floating
  constants, `builder_fadd`, `builder_fsub`, `builder_fmul`, `builder_fdiv`,
  ordered `builder_fcmp_ordered`, `builder_sitofp`, `builder_uitofp`,
  `builder_fptrunc`, and `builder_fpext`. Branchless choice and
  SSA join lowering now covers `builder_select` and `builder_phi`; native PHI
  handles provide the same `.add_incoming(value, block)` shape that existing
  llvmlite-backed codegen uses, keeping the provider cutover localized.
  Function calls now cover `builder_call` for direct `Function` values and
  function-pointer values carrying function-type metadata from `pointer_type`,
  `bitcast`, or `inttoptr`. Aggregate field projection and rebuild now covers
  `builder_extract_value` and `builder_insert_value`, moving tuple, string,
  callable, vref, variant, landingpad, and type-object aggregate operations
  closer to the native C++ producer path. EH cleanup control flow now covers
  native `builder_invoke`, `builder_landingpad(cleanup=True)`,
  `builder_resume`, and `function_set_personality`, so a minimal
  invoke-to-cleanup-landingpad-resume slice is verifier-clean without relying on
  post-printed personality string injection. The native provider now also
  supports `constant(pointer_type, None)` and `catch_clause(value)` through
  `LandingPadInst::addClause`, covering the catch-all
  `landingpad ... catch ptr null` shape used by Cy EH. Typed catch clauses that
  require runtime typeinfo globals still depend on the existing global/typeinfo
  lowering paths. Constant producer coverage now includes bytes/bytearray,
  array, and literal-struct constants via `ConstantDataArray`,
  `ConstantArray`, and `ConstantStruct`, plus constant-expression
  `bitcast_value` and `gep_value` backed by LLVM
  `ConstantExpr::getBitCast` and `ConstantExpr::getGetElementPtr`; string
  storage globals, vref table aggregates, global/function pointer
  initializers, and vref-table style constant GEPs no longer need the
  llvmlite-backed provider. Switch lowering now covers native `builder_switch` and
  `SwitchInst::addCase`, matching the existing `.add_case(constant, block)`
  shape used by Cy catch dispatch. Remaining methods still raise a
  method-specific
  `NativeIRProviderNotImplementedError` that includes the planned LLVM C++
  target from the provider contract map. This keeps future work method-by-method
  and prevents a registry-level `NotImplementedError` from hiding which
  producer API still needs implementation.
- The native producer compatibility layer now covers function-level attributes
  and common llvmlite-style value metadata used by existing Cy codegen:
  `function_add_attribute()` maps to `llvm::Function::addFnAttr(...)`, native
  function handles expose `.name` and `.is_declaration`, and nested pointer
  metadata is preserved across `alloca` / `load` so loaded function-pointer and
  pointee types remain available to the provider. This fixes the previous
  `_NativeIRHandle` failure path where existing codegen attempted to add
  `alwaysinline`, `nounwind`, or `readnone` attributes through
  `llvm_func.attributes.add(...)`; those call sites now route through the
  provider boundary. Void-returning native call/invoke construction also avoids
  passing a result name to LLVM, matching LLVM verifier requirements.
- `python tools/audit_cy_lljit_backend.py --enforce-current-inventory
  --enforce-producer-ir-surface --enforce-no-external-build-tools
  --enforce-no-support-ir-hot-path
  --enforce-no-support-ir-cache-api --enforce-no-support-ir-file-references` is the
  command-line guard for this current state; it exits non-zero if any backend
  `llvmlite.binding`, MCJIT, external compiler/linker/archive subprocess,
  support-IR hot-path call, removed support-IR cache API definition, direct
  support-IR file read, or extra `llvmlite.ir` hit reappears.
- The audit can also write a machine-readable migration status report with
  `--migration-status-json <path>`. That report combines the source inventory,
  producer IR shim surface, support-IR gates, Cy LLJIT runtime/EH capability
  probe, and in-process executable/shared-library linker capability probes into
  one JSON object. This is the preferred status artifact for deciding whether
  the backend migration is complete instead of inferring completion from a clean
  source audit alone.

## Implemented

### Native C ABI

- Create and destroy an `LLJIT` engine.
- Create an engine with basic options:
  - target triple
  - CPU
  - feature string
  - codegen opt level
  - requested JITLink object layer
- Query target triple, data layout, main JITDylib name, LLVM version, package
  version, ABI version, and Cy support-runtime build metadata.
- Create and clear named JITDylibs.
- Create borrowed native `JITDylib` handles.
- Set, append, remove, and inspect native JITDylib link order.
- Define native symbol aliases and cross-JITDylib reexports.
- Define native symbol alias and reexport maps in one native call, including per-alias raw/target flags.
- Create native `ResourceTracker` handles, remove resources, and transfer resources.
- Create native `ThreadSafeContext` handles.
- Parse textual IR and bitcode into native `ThreadSafeModule` handles.
- Link textual LLVM IR modules in-process and return linked textual IR, with
  optional native PassBuilder optimization.
- Emit native object bytes from textual LLVM IR through LLVM target-machine
  codegen.
- When built inside the cy-lang workspace, `lljit_native` can compile the Cy
  support runtime C++ sources directly into the native library and expose a
  fixed Cy runtime symbol table for registration with LLJIT.
- The same package build now produces `liblljit_cy_support_runtime.a` from the
  Cy support runtime source set and installs/copies it into the Python package.
  This archive is the required link artifact for `cy build` executable and
  shared-library outputs; final file links must not depend on in-process runtime
  addresses from `lljit_native`.
- `lljit.cy_support_runtime_info()` reports whether that built-in Cy runtime is
  available, the compiled support source list, source count, and runtime symbol
  count. Integration tests compare the reported source list with
  `cyc.grounding.grounding_space.support_sources()` so support-runtime source
  drift is visible from the loaded backend, not only from CMake text parsing.
- `lljit.cy_support_runtime_archive_path()` and
  `lljit.cy_support_runtime_link_artifacts()` expose the package-built support
  archive for final-artifact linking.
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

### Cy Backend Adapter

- `cyc.jit_backend` defines Cy-facing backend dataclasses and a narrow
  `execute_linked_ir_with_lljit()` entry that runs linked LLVM IR through
  the Cy-specific `lljit.run_ir()` helper. `cyc` no longer constructs generic
  facade engines, attaches runtime symbols, adds IR modules, or looks up entry
  functions directly.
- `cyc.lljit_loader.load_lljit()` imports an installed `lljit` package when
  available and falls back to the checked-out `lljit/src` submodule package. This
  lets backend runs work from the cy-lang workspace without setting
  `PYTHONPATH` manually.
- Backend selection flags have been removed from production code. LLJIT is the
  mandatory execution/link/optimization/object-emission backend, and legacy
  selector environment variables cannot re-enable MCJIT, `llvmlite.binding`, or
  external compiler/linker fallbacks.
- `cyc.legacy_llvm_backend` no longer contains `llvmlite.binding`, MCJIT, support
  IR generation, or external executable linking. It only retains the stale-engine
  cleanup list used by compatibility `reset_jit_state()` calls while integration
  tests continue importing that public helper. Native-backed IR optimization, IR
  linking, object emission, target discovery, and JIT execution no longer have
  legacy fallback implementations. `cyc.optimization.optimize_ir()` always uses
  the native `lljit.optimize_ir()` service for O1+.
- `cyc.target_info.default_triple()` now centralizes host triple lookup for
  code generation. `cyc.codegen.llvm_gen` no longer imports
  `llvmlite.binding` only to call `get_default_triple()`; it now requires the
  `lljit.default_triple()` facade. Producer-codegen audit findings now represent
  the remaining `llvmlite.ir` builder dependency rather than scattered
  `llvmlite.binding` use.
- The transitional production `cyc.codegen.llvmlite_ir_provider` adapter has
  been removed. Production codegen now defaults to the native provider through
  `cyc.codegen.ir_backend_registry`. The remaining direct `llvmlite.ir` imports
  are limited to test/tooling fixture helpers that build expected IR objects for
  compatibility assertions; they are tracked separately from production source
  inventory and do not keep the producer replacement gate open.
- The compatibility boundary now exposes an explicit allowlist of the IR builder
  names currently used by Python codegen and tests instead of forwarding
  arbitrary `llvmlite.ir` attributes through `__getattr__`. New producer-side IR
  API usage must update this list, keeping the eventual C++ `IRBuilder<>`
  migration surface measurable.
- The aggregate `IRBackendProvider` contract is now composed from migration-group
  protocols: `IRBackendTypeProvider`, `IRBackendModuleProvider`,
  `IRBackendBuilderProvider`, `IRBackendConstantProvider`, and
  `IRBackendEHProvider`. The status audit follows inherited protocol methods, so
  the total provider contract is 87 methods while future native producer
  work can replace one coherent construction group at a time.
- The transitional `LLVMLiteIRBackendProvider` implementation mirrors the same
  groups through `LLVMLiteIRTypeProviderMixin`,
  `LLVMLiteIRModuleProviderMixin`, `LLVMLiteIRBuilderProviderMixin`,
  `LLVMLiteIRConstantProviderMixin`, and `LLVMLiteIREHProviderMixin`. This keeps
  the remaining llvmlite-backed provider internally decomposed along the same
  seams the future C++ producer must replace.
- Non-allowlisted backend classes such as `AllocaInstr`, `CatchClause`, `Type`,
  and `Value` are no longer exported as public `cyc.codegen.ir` module
  attributes. The llvmlite-backed provider owns the raw backend class dispatch
  table used by internal type predicates, and EH landingpad catch construction
  is kept behind the provider `catch_clause()` contract instead of a public shim
  constructor.
- Module-level symbol attributes are now routed through the provider/factory
  boundary. Feature-specific codegen uses `_set_linkage()`,
  `_set_global_constant()`, and `_set_initializer()` instead of assigning
  llvmlite `.linkage`, `.global_constant`, or `.initializer` fields directly;
  the provider contract maps these calls to the corresponding
  `llvm::GlobalValue` / `llvm::GlobalVariable` setters for the future C++
  producer.
- Basic block creation is also provider-owned. Production codegen calls
  `_append_basic_block(function, name)` instead of invoking llvmlite
  `Function.append_basic_block(...)` directly, mapping this control-flow
  construction seam to `llvm::BasicBlock::Create(context, name, function)`.
- Builder-level pointer casts and GEPs are now routed through the provider
  boundary.
  `LLVMIRFactoryMixin` now exposes `_bitcast(...)` and `_gep(...)`, backed by
  provider methods `builder_bitcast(...)` and `builder_gep(...)`; migrated
  feature modules include `cyc.codegen.values`, `cyc.codegen.numeric`,
  `cyc.codegen.objects`, `cyc.codegen.vref`, `cyc.codegen.memory`,
  `cyc.codegen.container_dict`, `cyc.codegen.container_list`,
  `cyc.codegen.container_set`, `cyc.codegen.eh`,
  `cyc.codegen.vref_wrappers`, `cyc.codegen.container_slice_cleanup`, and
  `cyc.codegen.container_cleanup`, `cyc.codegen.container_utils`,
  `cyc.codegen.variant`, `cyc.codegen.vref_tables`, and `cyc.codegen.calls`.
  This
  moves pointer adjustment, trap pointer coercion, pointer comparison casts,
  string copy/compare addressing, heap object/array pointer setup, array
  element addressing, vref slot/function lookup casts, raw allocation/deallocation
  pointer casts, dict/list/set runtime raw-pointer typed views, exception-state
  object field addressing, vref wrapper self casts, and slice cleanup element
  casts, container cleanup wrapper typed views, shared container hash/equality
  byte-loop addressing, hash/equality/destructor callback typed views, variant
  member-data storage projections, and type-object dispatch table pointer
  projections, string/UTF-8 byte addressing, closure environment casts, and
  callable thunk/union capture projections toward the same future C++
  `llvm::IRBuilder<>` boundary. `rg
  "self\._builder\.(bitcast|gep)\(" cyc/codegen` now has no production hits,
  leaving builder pointer instruction creation fully behind `_bitcast()` /
  `_gep()`.
- Stack allocation instruction construction is also inside the provider
  boundary. `LLVMIRFactoryMixin` now exposes `_alloca(...)`, backed by
  `builder_alloca(...)`, mapping local slots, closure scratch storage,
  type-object dispatch temporaries, and container cleanup indexes to
  `llvm::IRBuilder<>::CreateAlloca(...)` for the future C++ producer.
- Load/store instruction construction is also inside the provider boundary.
  `LLVMIRFactoryMixin` now exposes `_load(...)` and `_store(...)`, backed by
  `builder_load(...)` and `builder_store(...)`, mapping all remaining
  production `self._builder.load(...)` / `self._builder.store(...)` call sites
  in `cyc.codegen` to `llvm::IRBuilder<>::CreateLoad(...)` and
  `llvm::IRBuilder<>::CreateStore(...)` for the future C++ producer. `rg
  "self\._builder\.(load|store)\(" cyc/codegen` now has no production hits.
- Builder insertion-point movement is also inside the provider boundary.
  `LLVMIRFactoryMixin` now exposes `_position_at_end(...)`, backed by
  `builder_position_at_end(...)`, mapping all production
  `self._builder.position_at_end(...)` call sites in `cyc.codegen` to
  `llvm::IRBuilder<>::SetInsertPoint(block)` for the future C++ producer. `rg
  "self\._builder\.position_at_end\(" cyc/codegen` now has no production hits.
- Aggregate value projection and update instruction construction is also inside
  the provider boundary. `LLVMIRFactoryMixin` now exposes `_extract_value(...)`
  and `_insert_value(...)`, backed by `builder_extract_value(...)` and
  `builder_insert_value(...)`, mapping tuple/string/callable/vref/variant,
  landingpad, and type-object aggregate field extraction/rebuilds to
  `llvm::IRBuilder<>::CreateExtractValue(...)` and
  `llvm::IRBuilder<>::CreateInsertValue(...)` for the future C++ producer. `rg
  "self\._builder\.(extract_value|insert_value)\(" cyc/codegen` now has no
  production hits.
- SSA select and PHI construction is also inside the provider boundary.
  `LLVMIRFactoryMixin` now exposes `_select(...)` and `_phi(...)`, backed by
  `builder_select(...)` and `builder_phi(...)`, mapping branchless choice logic
  and loop/join PHI node creation to `llvm::IRBuilder<>::CreateSelect(...)` and
  `llvm::IRBuilder<>::CreatePHI(...)` for the future C++ producer. Existing PHI
  incoming-edge mutation remains on the PHI value itself. `rg
  "self\._builder\.(select|phi)\(" cyc/codegen` now has no production hits.
- Direct call instruction construction is also inside the provider boundary.
  `LLVMIRFactoryMixin` now exposes `_call(function, args, ...)`, backed by
  `builder_call(...)`, mapping runtime helper calls, user function calls,
  destructor/constructor calls, container helper calls, and indirect function
  pointer calls to `llvm::IRBuilder<>::CreateCall(...)` for the future C++
  producer. `rg "self\._builder\.call\(" cyc/codegen` now has no production
  hits, and local temporary-builder trap/noreturn calls in
  `cyc.codegen.functions` also route through `_call(..., builder=builder)`.
- EH and switch terminator construction is also inside the provider boundary.
  `LLVMIRFactoryMixin` now exposes `_invoke(...)`, `_landingpad(...)`,
  `_resume(...)`, and `_switch(...)`, backed by matching provider methods. These
  map zero-cost EH invokes, landingpads, resume terminators, and catch-dispatch
  switches to the corresponding future C++ `llvm::IRBuilder<>` construction
  calls. `rg "self\._builder\.(invoke|landingpad|resume|switch)\("
  cyc/codegen` now has no production hits.
- Scalar arithmetic, bitwise, and comparison instruction construction is also
  inside the provider boundary. `LLVMIRFactoryMixin` now exposes integer and
  floating arithmetic helpers (`_add`, `_sub`, `_mul`, `_sdiv`, `_udiv`,
  `_srem`, `_urem`, `_fadd`, `_fsub`, `_fmul`, `_fdiv`), bitwise/shift helpers
  (`_and_`, `_or_`, `_xor`, `_shl`, `_lshr`, `_ashr`, `_not_`), and comparison
  helpers (`_icmp_signed`, `_icmp_unsigned`, `_fcmp_ordered`), backed by matching
  provider methods. These map numeric/string length arithmetic, UTF-8 decoding,
  hashing, slicing, vref/type-object scans, and inline primitive arithmetic to
  the corresponding future C++ `llvm::IRBuilder<>` scalar instruction creation
  calls. `rg
  "self\._builder\.(add|sub|mul|sdiv|udiv|srem|urem|fadd|fsub|fmul|fdiv|and_|or_|xor|shl|lshr|ashr|not_|icmp_signed|icmp_unsigned|fcmp_ordered)\("
  cyc/codegen` now has no production hits.
- Integer/pointer/integer-width/float conversion instruction construction is
  also inside the provider boundary. `LLVMIRFactoryMixin` now exposes
  `_inttoptr`, `_ptrtoint`, `_zext`, `_sext`, `_trunc`, `_sitofp`, `_uitofp`,
  `_fptrunc`, and `_fpext`, backed by matching provider methods. These map raw
  pointer/integer coercions, boolean widening, integer promotion/truncation,
  integer-to-float conversion, and float widening/narrowing to
  `llvm::IRBuilder<>::CreateIntToPtr`, `CreatePtrToInt`, `CreateZExt`,
  `CreateSExt`, `CreateTrunc`, `CreateSIToFP`, `CreateUIToFP`, `CreateFPTrunc`,
  and `CreateFPExt` for the future C++ producer. `rg
  "self\._builder\.(inttoptr|ptrtoint|zext|sext|trunc|sitofp|uitofp|fptrunc|fpext)\("
  cyc/codegen` now has no production hits.
- Constant GEP expressions for global/vtable/witness-table initializers are
  routed through `_gep_value(value, indices)`, mapping the remaining direct
  llvmlite `.gep(...)` value helper use to
  `llvm::ConstantExpr::getGetElementPtr(...)`.
- LLVM function parameter access is routed through `_function_args(function)`,
  mapping llvmlite `Function.args` usage to future `llvm::Function::args()`
  iteration at the provider boundary.
- LLVM function parameter type access is routed through
  `_function_arg_types(function)`, mapping llvmlite
  `Function.function_type.args` usage to future
  `llvm::Function::getFunctionType()->params()` iteration.
- LLVM function return type access is routed through
  `_function_return_type(function)`, mapping llvmlite
  `Function.function_type.return_type` usage to future
  `llvm::Function::getFunctionType()->getReturnType()` lookup.
- Direct LLVM function-type shape reads are routed through
  `_function_type_arg_types(function_type)` and
  `_function_type_return_type(function_type)`, mapping llvmlite
  `FunctionType.args` / `FunctionType.return_type` usage to future
  `llvm::FunctionType::params()` and `llvm::FunctionType::getReturnType()`.
- Builder/block state lookup is routed through `_current_block()`,
  `_current_function()`, `_block_is_terminated()`, and `_block_name()`, mapping
  llvmlite `builder.block`, `builder.function` / `builder.block.function`,
  `block.is_terminated`, and `block.name` usage to future `llvm::IRBuilder<>`
  and `llvm::BasicBlock` accessors.
- Control-flow terminators are routed through `_branch()`, `_cbranch()`,
  `_ret()`, `_ret_void()`, and `_unreachable()`, mapping llvmlite
  `builder.branch/cbranch/ret/ret_void/unreachable` usage to future
  `llvm::IRBuilder<>::CreateBr`, `CreateCondBr`, `CreateRet`,
  `CreateRetVoid`, and `CreateUnreachable`.
- Low-frequency raw constructor exports `ArrayType`, `DoubleType`, `FloatType`,
  `IntType`, `LiteralStructType`, `Module`, `PointerType`, and `VoidType` have also been
  removed from the public transitional shim surface. Codegen-related tests and
  migration tooling now use dedicated test/tool helper modules backed by the
  provider contract, so `cyc.codegen.ir` no longer has active symbol users.
- `tools/audit_cy_lljit_backend.py` now also emits a producer IR surface
  inventory through `scan_producer_ir_surface()` and
  `--list-producer-ir-surface` / `--producer-ir-surface-json`, and
  `--enforce-producer-ir-surface` rejects star imports or non-allowlisted shim
  symbols. The same gate now reads the source-only
  `cyc.codegen.ir_migration_manifest.IR_BUILDER_LEGACY_EXPORTS` tuple and
  rejects an expanded shim export surface even if the new export is not used
  yet. The inventory covers both `from cyc.codegen import ir as ll` alias usage
  and direct `from cyc.codegen.ir import Name` imports, so the eventual C++
  IRBuilder migration has an auditable symbol-by-symbol replacement map rather
  than an implicit dependency on the Python shim.
- The same producer-surface gate now audits imports of the transitional
  `cyc.codegen.ir` shim. Production codegen, tests, and tooling may not import
  that shim anymore; a stray import from any `cyc/codegen`, `tests`, or `tools`
  module fails `--enforce-producer-ir-surface` even if it does not use any shim
  symbol yet. Migration fixtures inspect the transitional boundary by parsing
  source metadata, not by importing the shim.
- `cyc.codegen.ir_migration_manifest` now carries
  `IR_BUILDER_MIGRATION_TARGETS`, a read-only map from each transitional shim
  export to the intended LLVM C++ API or construction pattern. The producer IR
  audit includes this map in JSON output, and `--enforce-producer-ir-surface`
  rejects missing or extra migration targets. Phase 8 can now work from an
  explicit handoff map instead of reverse-engineering each `llvmlite.ir` use
  later.
- `cyc.codegen.ir_migration_manifest` also carries
  `IR_BUILDER_MIGRATION_GROUPS`, a read-only map from each shim export to a
  coarse C++ migration group such as `type`, `constant`, `module_function`,
  `builder`, `instruction`, `eh`, or `value`. The audit JSON now includes
  `shim_migration_groups` and `by_migration_group`, and the producer-surface
  gate rejects missing or unknown groups. This lets the future C++ compiler
  migration split the producer-side replacement by coherent LLVM API area
  instead of by an undifferentiated symbol list.
- `tools/audit_cy_lljit_backend.py --producer-ir-migration-plan-json <path>`
  now writes the grouped Phase 8 handoff plan. The current plan has zero
  `cyc.codegen.ir` symbol uses: production codegen, unit tests, and migration
  tooling all route through provider/factory-facing helpers instead of the
  public shim. The report still prints factory/provider handoff metadata so the
  final provider replacement has an explicit C++ target map, but there is no
  remaining shim symbol-use backlog to triage.
  For quick human triage,
  `--print-producer-ir-migration-plan --producer-ir-plan-top-files N`
  prints this same production-focused summary without requiring JSON parsing.
  The user-facing `./cy lljit-status --producer-plan --producer-plan-top-files N`
  command delegates to the same formatter so the default status entrypoint can
  show the remaining producer migration batches without dumping full JSON. The
  human formatter also prints the factory boundary methods by migration group
  and the explicit C++ LLVM API target for each helper, so the future C++
  `IRBuilder<>` migration can start from the CLI output instead of reopening
  the full JSON report.
  The `producer_codegen_llvmlite_ir_shim` completion blocker in
  `lljit-status --json` now also includes a compact `migration_plan` with total
  use counts, scope totals, group totals, and the top production file batches
  for automation that reads completion blockers directly.
- The first production-codegen surface reductions replaced direct `ll.VoidType`
  checks with the Cy-owned `LLVMCodeGen._is_void_type()` helper, reused
  `self._void` for void type construction where available, and removed one
  `ll.Type` annotation from class layout code. This reduced the measured
  producer shim surface from 1916 to 1811 total uses, and the production
  compiler scope from 1423 to 1318 uses, without moving those uses into another
  `llvmlite.ir` call site. This is the intended pattern for later low-risk
  reductions: introduce narrow Cy-owned helpers only where they map cleanly to
  future C++ LLVM APIs. The current helper set covers void, integer, float32,
  float64, and general floating-point type predicates plus cached primitive
  LLVM types for `int16` and `float32`.
- The next producer-codegen reduction introduced centralized constant helpers
  on `LLVMValueCodegenMixin` (`_const`, `_const_i64`, `_const_i32`,
  `_const_i1`, and `_null`) and migrated `values.py` / `vref.py` simple
  integer, boolean, and null constants onto them. This reduced the measured
  producer shim surface from 1811 to 1787 total uses and the production
  compiler scope from 1318 to 1294 uses. A follow-up variant pass migrated
  tag, boolean, and GEP-index constants in `cyc/codegen/variant.py`, reducing
  the measured surface again to 1761 total uses and 1268 production compiler
  uses. A container-runtime pass then migrated hash/equality helper constants
  and centralized null-function-pointer checks behind `_is_null_constant()`,
  reducing the measured surface to 1737 total uses and 1244 production compiler
  uses. The shared zero-value helpers were then moved into
  `LLVMValueCodegenMixin`, `numeric.py` was migrated to the shared constant
  helpers, and the duplicate `_zero_llvm_constant()` definition in `calls.py`
  was removed, reducing the surface to 1714 total uses and 1221 production
  compiler uses. The current helper pass removes direct `ll.Constant(...)`
  calls from `cyc/codegen/vref.py`, `cyc/codegen/variant.py`,
  `cyc/codegen/container_utils.py`, `cyc/codegen/numeric.py`, and
  `cyc/codegen/calls.py`, reducing the surface to 1591 total uses and 1098
  production compiler uses. A follow-up vref table pass removed direct
  `ll.Constant(...)` construction from `cyc/codegen/vref_tables.py`, reducing
  the surface to 1519 total uses and 1026 production compiler uses. `calls.py`
  and `vref_tables.py` are no longer constant-heavy producer batches; their
  remaining shim uses are type, module/function, builder, and value construction
  points that should be migrated with the future C++ IRBuilder handoff rather
  than by adding more Python-side compatibility wrappers. Runtime extern
  declarations were then centralized behind `_ptr_to()`, `_fn_type()`,
  `_fn_ptr_type()`, and `_declare_runtime_function()` in `cyc/codegen/externs.py`,
  reducing the surface to 1420 total uses and 927 production compiler uses.
  `externs.py` now has only the narrow helper boundary and the string struct
  declaration left as direct shim uses, instead of repeating `Function`,
  `FunctionType`, and `PointerType` at every runtime symbol declaration.
  The same type/function construction helpers now live in
  `LLVMTypeCodegenMixin` and are shared by `externs.py` and
  `container_utils.py`; container runtime wrapper construction no longer
  repeats pointer type, function type, or `Function` construction directly. This
  reduces the surface to 1387 total uses and 894 production compiler uses.
  `container_utils.py` is no longer a top producer batch; its remaining uses are
  annotations, `IRBuilder` block-local construction, and value-boundary types
  that should be migrated with the future C++ IRBuilder handoff.
  A follow-up vref table pass moved direct pointer, array, function type,
  function wrapper, and global variable construction behind the same helper
  boundary, reducing the surface to 1337 total uses and 844 production compiler
  uses. `vref_tables.py` is no longer a top producer batch; its remaining
  direct shim uses are annotations, `IRBuilder`, and value-boundary operations.
  The type mapping pass then moved most `types.py` layout construction through
  `_ptr_to()`, `_array_type()`, `_struct_type()`, and `_fn_type()`, reducing the
  surface to 1279 total uses and 786 production compiler uses. `types.py` is no
  longer a top producer batch; its remaining direct shim uses are the helper
  boundary itself, return annotations, ABI-size `isinstance` checks, and
  function/global creation helpers that are already centralized for the future
  C++ `llvm::Module` handoff.
  The callable/string call lowering pass then moved direct string literal
  globals, closure environment structs, callable thunk function types, and
  closure lifecycle function construction through the same helpers, reducing
  the surface to 1239 total uses and 746 production compiler uses. `calls.py`
  is no longer a top producer batch; its remaining direct shim use is a
  `FunctionType` runtime type check plus annotations and value-boundary types.
  The inline primitive pass then moved direct `Function`, `FunctionType`, and
  `Constant` construction in `cyc/codegen/inline_builtins.py` through
  `_create_function()` and `_const()`, reducing the surface to 1230 total uses
  and 737 production compiler uses. `inline_builtins.py` now retains only
  annotations, one local `IRBuilder` for the generated function body, and
  `Function` checks for existing module globals.
  The EH codegen pass then moved landingpad layout construction, personality
  declarations, null exception pointers, switch/GEP constants, temporary string
  aggregates, and typeinfo globals behind `_struct_type()`, `_ptr_to()`,
  `_create_function()`, `_const_*()`, `_null()`, and `_global_variable()`,
  reducing the surface to 1202 total uses and 709 production compiler uses.
  `eh.py` is no longer a top producer batch; its remaining direct shim uses are
  EH-specific `CatchClause`, local `IRBuilder` continuation blocks, `Function`
  checks, `FunctionType` runtime checks, and value annotations for the future C++
  EH/IRBuilder handoff.
  The container cleanup pass then moved iterator/dict-view cleanup constants,
  container wrapper function declarations, pointer casts, external dependency
  destructor declarations, and dictionary-value cleanup guards through
  `_const_*()`, `_ptr_to()`, and `_create_function()`, reducing the surface to
  1169 total uses and 676 production compiler uses. `container_cleanup.py` is no
  longer a top producer batch; its remaining direct shim uses are local
  `IRBuilder` instances used while emitting generated destructor wrapper bodies.
  The vref wrapper pass then moved vref wrapper/stub function creation,
  erased `i8*` casts, wrapper function type construction, protocol-default
  self aggregates, tuple coercion zero aggregates, and literal default constants
  behind `_create_function_from_type()`, `_ptr_to()`, `_fn_type()`, `_null()`,
  and `_const()`, reducing the surface to 1155 total uses and 662 production
  compiler uses. `vref_wrappers.py` is no longer a top producer batch; its
  remaining direct shim uses are local `IRBuilder` instances and `FunctionType`
  annotations for the future C++ vref wrapper handoff.
  The LLVM module-initialization pass then moved primitive type, pointer,
  struct, and module creation in `cyc/codegen/llvm_gen.py` behind the
  Cy-owned `_int_type()`, `_float_type()`, `_double_type()`, `_void_type()`,
  `_ptr_to()`, `_struct_type()`, and `_create_module()` helpers, reducing the
  surface to 1125 total uses and 632 production compiler uses. `llvm_gen.py`
  dropped from 54 to 14 direct shim uses and is no longer a top producer batch;
  its remaining uses are boundary annotations, the active `IRBuilder`, and
  module/global cache types.
  The type-helper annotation pass then removed `ll.Type`, `ll.FunctionType`,
  `ll.Function`, `ll.GlobalVariable`, and `ll.Constant` annotations from
  `cyc/codegen/types.py` helper signatures, keeping those APIs backend-neutral
  while preserving the same runtime behavior. This reduced the current surface
  to 1088 total uses and 595 production compiler uses. `types.py` dropped from
  51 to 14 direct shim uses and is no longer a top producer batch; its remaining
  uses are the actual low-level factory calls and the two `_abi_sizeof()` type
  predicates.
  The inline-builtin annotation pass then removed `ll.Value`, `ll.Type`, and
  `ll.IntType` annotations from inline primitive helpers while keeping the
  actual always-inline IR emission unchanged. This reduced the current surface
  to 1038 total uses and 545 production compiler uses. `inline_builtins.py`
  dropped from 54 to 4 direct shim uses and is no longer a top producer batch;
  its remaining uses are the local entry-block `IRBuilder` and `Function`
  existence checks around inline builtin declarations.
  The container-runtime annotation pass then removed `ll.Value`, `ll.Type`, and
  `ll.Function` annotations from shared container hashing/equality helper
  signatures while preserving wrapper-body emission. This reduced the current
  surface to 1000 total uses and 507 production compiler uses.
  `container_utils.py` dropped from 44 to 6 direct shim uses and is no longer a
  top producer batch; its remaining uses are local `IRBuilder` instances for
  generated variant/class hash, equality, and destructor wrappers.
  The vref-table pass then removed `ll.GlobalVariable`, `ll.Function`, `ll.Type`,
  and `ll.Value` annotations from vref/type-object table helpers and routed
  global/function type checks through Cy-owned predicates in
  `LLVMTypePredicateMixin`. This reduced the current surface to 960 total uses
  and 467 production compiler uses. `vref_tables.py` dropped from 44 to 2 direct
  shim uses and is no longer a top producer batch; its remaining uses are local
  `IRBuilder` instances for generated type-object constructor/drop helpers.
  The call/value annotation pass then removed `ll.Function`, `ll.FunctionType`,
  `ll.Value`, `ll.Type`, `ll.Constant`, `ll.LiteralStructType`, `ll.ArrayType`,
  and `ll.AllocaInstr` exposure from call lowering and value helper signatures,
  routing runtime checks through `LLVMTypePredicateMixin`. This reduced the
  current surface to 889 total uses and 396 production compiler uses.
  `calls.py` dropped from 43 to 3 direct shim uses and `values.py` dropped from
  42 to 5; both are no longer top producer batches. Their remaining direct uses
  are actual local `IRBuilder`, constant, and pointer-type construction points
  for the future C++ LLVM API handoff.
  The list-container pass then moved direct `Constant` and `PointerType`
  construction through `_const_*()`, `_const()`, `_null()`, and `_ptr_to()`, and
  removed `ll.Value` / `ll.Type` annotations from list retain/clone helpers.
  This reduced the current surface to 850 total uses and 357 production
  compiler uses. `container_list.py` dropped from 39 to 0 direct shim uses and
  is no longer part of the producer shim inventory.
  The vref-wrapper annotation/predicate pass then removed `ll.Value`, `ll.Type`,
  `ll.Function`, and `ll.FunctionType` annotations from vref wrapper helpers and
  routed pointer, literal-struct, integer, and floating-point checks through
  `LLVMTypePredicateMixin`. This reduced the current surface to 820 total uses
  and 327 production compiler uses. `vref_wrappers.py` dropped from 33 to 2
  direct shim uses; its remaining uses are local `IRBuilder` instances for
  generated wrapper and unimplemented-stub bodies.
  The EH annotation/predicate pass then removed `ll.LiteralStructType`,
  `ll.Function`, `ll.FunctionType`, `ll.Value`, and `ll.Type` exposure from EH
  helper signatures and routed invoke callee/value checks through
  `LLVMTypePredicateMixin`. This reduced the current surface to 790 total uses
  and 297 production compiler uses. `eh.py` dropped from 33 to 2 direct shim
  uses; its remaining uses are local `IRBuilder` instances for generated
  throw/rethrow normal continuation blocks. EH-specific `CatchClause`,
  `landingpad`, `invoke`, and `resume` semantics remain intentionally unchanged.
  The slice-cleanup pass then moved direct constants and pointer type
  construction through `_const_*()`, `_const()`, and `_ptr_to()`, and removed
  `ll.Value` annotations from slice-cleanup helpers. This reduced the current
  surface to 759 total uses and 266 production compiler uses.
  `container_slice_cleanup.py` dropped from 31 to 0 direct shim uses and is no
  longer part of the producer inventory.
  The numeric pass then removed `ll.Value` annotations, routed string-struct,
  pointer, and float checks through shared predicates, and replaced ad hoc
  integer type construction with `_int_type()`. This reduced the current
  surface to 728 total uses and 235 production compiler uses. `numeric.py`
  dropped from 31 to 0 direct shim uses and is no longer part of the producer
  inventory.
  The memory pass then moved slice, pointer, GEP, allocation, and store-coercion
  constants and pointer types behind `_const_*()`, `_null()`, `_ptr_to()`, and
  shared type/value predicates. This reduced the current surface to 698 total
  uses and 205 production compiler uses. `memory.py` dropped from 30 to 0
  direct shim uses and is no longer part of the producer inventory.
  The dict-container pass then moved dict creation, copy, key/value address, and
  iteration constants and pointer types behind `_const_i64()` and `_ptr_to()`,
  and removed local `ll.Value` / `ll.Type` helper annotations. This reduced the
  current surface to 669 total uses and 176 production compiler uses.
  `container_dict.py` dropped from 29 to 0 direct shim uses and is no longer
  part of the producer inventory.
  The vref pass then routed erased-object and function pointer casts through
  `_ptr_to()` and removed local `ll.Value` helper annotations. This reduced the
  current surface to 644 total uses and 151 production compiler uses.
  `vref.py` dropped from 25 to 0 direct shim uses and is no longer part of the
  producer inventory.
  The object-lifecycle pass then moved allocation sizes, fixed-array GEP
  indices, array null storage, and erased deallocation pointer casts through
  `_const_*()`, `_null()`, and `_ptr_to()`. This reduced the current surface to
  625 total uses and 132 production compiler uses. `objects.py` dropped from 19
  to 0 direct shim uses and is no longer part of the producer inventory.
  The container-cleanup annotation pass then removed remaining `ll.Value`
  exposure from cleanup helpers while intentionally leaving the local
  `ll.IRBuilder(block)` construction sites used for generated cleanup wrapper
  bodies. This reduced the current surface to 612 total uses and 119 production
  compiler uses. `container_cleanup.py` dropped from 17 to 4 direct shim uses;
  its remaining uses are builder construction points.
  The set-container pass then moved set creation/copy sizes, hash-kind
  constants, index slots, element pointer casts, and helper annotations through
  `_const_i64()` and `_ptr_to()`. This reduced the current surface to 595 total
  uses and 102 production compiler uses. `container_set.py` dropped from 17 to
  0 direct shim uses and is no longer part of the producer inventory.
  The function-codegen pass then moved function type construction, function
  declaration creation, pointer types, and function/value/type checks through
  the shared helper/predicate boundary, reducing the current surface to 585
  total uses and 92 production compiler uses. `functions.py` dropped from 14 to
  3 direct shim uses; the remaining uses are active `IRBuilder` construction
  points for generated function entry and basic block emission. The
  module-dispatcher annotation pass then removed `ll.Value`, `ll.Block`,
  `ll.Function`, `ll.Type`, `ll.GlobalVariable`, `ll.IRBuilder`, and
  `ll.Module` annotations from `cyc/codegen/llvm_gen.py`, reducing the current
  surface to 571 total uses and 78 production compiler uses. `llvm_gen.py`
  dropped from 14 to 0 direct shim uses and is no longer part of the producer
  inventory.
  The variant pass then moved member-data pointer casts and variant storage
  array construction through `_ptr_to()` and `_array_type()`, and removed
  variant helper return annotations that exposed `ll.Type` /
  `ll.LiteralStructType`. The value helper pass also routed the remaining
  `i8*` pointer construction in class-base adjustment and null traps through
  `_ptr_to()`. This reduced the current surface to 554 total uses and 61
  production compiler uses. `variant.py` dropped from 13 to 0 direct shim uses
  and left the producer inventory; `values.py` dropped from 5 to 1, with only
  the central `_const()` factory boundary remaining.
  The builder-centralization pass then added `_ir_builder_at()` to the type/code
  generation factory boundary and routed generated helper body emission in
  `functions.py`, `calls.py`, `container_cleanup.py`, `container_utils.py`,
  `eh.py`, `inline_builtins.py`, `vref_tables.py`, and `vref_wrappers.py`
  through it. `inline_builtins.py` also moved remaining `Function` checks onto
  `_is_function_value()`, and `_abi_sizeof()` now uses existing array/struct
  predicates. This reduced the current surface to 527 total uses and 34
  production compiler uses. Direct production `IRBuilder` construction now has
  one remaining use, the central `_ir_builder_at()` factory.
  The remaining scatter pass then removed direct shim exposure from
  `externs.py`, `globals.py`, and `classes.py`: runtime declaration annotations
  were made backend-neutral, string/class structs now use `_struct_type()`,
  global storage uses `_global_variable()`, and null global initializers use
  `_null()`. This reduced the then-current surface to 521 total uses and 28
  production compiler uses. Direct producer shim use is now limited to the
  central type factory boundary, the central type predicate boundary, the
  central constant factory boundary, and the EH `CatchClause` construction.
  The final boundary-consolidation pass moved `_const()` and EH `CatchClause`
  creation into the type/factory boundary. This did not change total use count,
  but it reduced production direct-shim files from 4 to 2: `types.py` now owns
  all producer factory construction, and `type_predicates.py` owns all producer
  type/value class checks. Business codegen mixins no longer import
  `cyc.codegen.ir` directly.
  The predicate-boundary pass then removed `cyc.codegen.ir` from
  `type_predicates.py`; predicate methods now delegate class checks to
  `_is_backend_instance()` on the factory boundary. This again keeps the same
  total use count, but reduces production direct-shim files from 2 to 1. The
  factory-boundary extraction then moved the remaining direct shim import and
  factory methods out of `types.py` into `ir_factory.py`, initially keeping the same 521
  total uses / 28 production uses while making `types.py` a HIR/Cy type mapping
  module again. `ir_factory.py` is now the only production file that imports
  `cyc.codegen.ir`, and it is the explicit Python-transition boundary to remove
  during the future C++ `llvm::IRBuilder<>` migration.
  The factory boundary now also carries method-level migration metadata:
  `IR_FACTORY_METHOD_MIGRATION_TARGETS` and
  `IR_FACTORY_METHOD_MIGRATION_GROUPS` map all 18 transitional helper methods
  to their intended LLVM C++ APIs and migration groups. The audit/status gate
  includes this handoff in the producer plan and rejects new factory helpers
  that do not declare a C++ target and allowed group.
  The factory boundary is now internally split into grouped mixins:
  `LLVMIRTypeFactoryMixin`, `LLVMIRModuleFactoryMixin`,
  `LLVMIRBuilderFactoryMixin`, `LLVMIRConstantFactoryMixin`, and
  `LLVMIREHFactoryMixin`, composed by `LLVMIRFactoryMixin`. This does not
  remove the transitional `llvmlite.ir` shim, but it makes the remaining C++
  handoff match the migration groups reported by the audit and avoids a new
  single-purpose sink for unrelated IR construction responsibilities.
  The raw backend class dispatch table now lives in
  `LLVMLiteIRBackendProvider`, not in the public shim. This keeps all type
  predicate checks behind `_is_backend_instance()` without requiring the future
  C++ producer to mimic a `cyc.codegen.ir.backend_classes()` export.
  `ir_factory.py` now depends only on the `IRBackendProvider` contract and
  grouped factory mixins; the concrete `LLVMLiteIRBackendProvider` lives in
  `llvmlite_ir_provider.py`. Factory mixins call provider methods rather than
  calling `cyc.codegen.ir` wrapper functions directly. Default provider
  selection is centralized in `cyc.codegen.ir_backend_registry`, so replacing
  the llvmlite-backed provider with the future C++ producer is a registry
  cutover instead of an edit to the feature-family codegen mixins. The default
  provider policy is selected with `CY_LLJIT_PRODUCER_BACKEND`; `llvmlite` is
  the only implemented provider, while `native` fails explicitly until the C++
  producer exists. `compile_file()` now includes the registry-selected default
  provider cache key in emitted-IR cache entries, so a future default-provider
  switch cannot reuse llvmlite-generated IR by accident. The default provider is
  still backed by `llvmlite.ir`; the audit now counts that direct provider
  import as the only remaining production producer-codegen finding.
  `IRBackendProvider` is an explicit
  runtime-checkable provider contract, and unit tests verify both the current
  llvmlite-backed provider and a recording provider implement that contract.
  This keeps the remaining producer migration boundary honest: the shim is
  still present, but the eventual C++ producer has a concrete method surface to
  satisfy.
  The provider contract now also carries method-level migration metadata:
  `IR_BACKEND_PROVIDER_MIGRATION_TARGETS` and
  `IR_BACKEND_PROVIDER_MIGRATION_GROUPS` map all 15 provider methods to their
  intended LLVM C++ APIs and migration groups. The producer audit/status gate
  rejects provider contract changes that do not update those maps, and
  `./cy lljit-status --producer-plan` prints the provider contract methods,
  grouped migration plan, and C++ targets alongside the factory boundary.
  `compile_file()` and `LLVMCodeGen` now accept an explicit
  `ir_backend_provider=` argument before codegen creates the module and cached
  primitive types. The default still uses the llvmlite-backed provider, but it
  is created lazily through `_get_ir_backend()` instead of imported when
  `ir_factory.py` is imported. The future C++ producer handoff therefore has a
  direct compiler-pipeline dependency-injection point that can bypass the
  transitional llvmlite provider rather than relying on a hidden class variable
  or patching feature-family mixins. The compile cache key includes non-default
  provider identity so alternate producer backends cannot accidentally reuse IR
  emitted by a different provider.
  Because `AllocaInstr`, `Type`, and `Value` are no longer referenced outside
  that internal dispatch table, they have also been removed from the public
  transitional shim exports; the producer plan now has no unused shim exports.
  The remaining production factory calls now use Cy-owned wrapper names such as
  `create_int_type()`, `create_function()`, and `create_constant()` instead of
  calling llvmlite-style class constructors
  like `ll.IntType` or `ll.Function` directly. Test/tooling fixtures now use
  dedicated helper modules backed by the provider contract instead of importing
  the shim, and the production boundary describes construction intent in terms
  that map directly to the future C++ `IRBuilder<>` handoff. The unused bare
  `CatchClause` export was removed after EH construction moved behind the
  provider `catch_clause()` boundary, and low-frequency raw type/module
  constructors have since moved behind `create_*` wrappers. Raw `FunctionType` and
  `Function`, `GlobalVariable`, and `Constant` construction have also moved
  behind `create_function_type()`, `create_function()`,
  `create_global_variable()`, and `create_constant()`.
  Raw `IRBuilder` construction has also moved behind `create_ir_builder_at()`.
  The producer-surface audit now enforces this distinction: production files
  under `cyc/codegen/`, unit tests, and tooling no longer import the shim. The
  transitional shim now
  delegates to the provider instead of importing `llvmlite.ir` directly, and
  its public surface is factory/provider shaped rather than raw
  llvmlite-style constructor shaped. The status audit exposes this as
  `producer_ir_factory_surface_only=true` so the remaining
  `producer_codegen_llvmlite_ir_shim` blocker cannot be confused with an
  unbounded public constructor surface.
- The `IRBackendProvider` contract now includes `cache_key()`. `compile_file()`
  uses the provider-declared key before falling back to object identity, so
  future C++ producer providers can distinguish emitted-IR cache entries by
  backend/configuration instead of by incidental Python object identity. The
  provider migration plan reports this method in the `provider` group.
- The provider contract also includes `module_ir()`, and
  `EHCodegenMixin._llvm_ir_with_personalities()` now renders the module through
  that provider method instead of directly calling `str(self._llvm_module)`.
  This moves final module serialization into the same factory/provider boundary
  that a future C++ `llvm::Module::print(raw_string_ostream)` producer must
  implement.
- Module target/global access has also moved into the same provider boundary.
  `LLVMCodeGen.__init__()` now sets the target triple through
  `_set_module_triple()`, and feature-specific codegen mixins use `_get_global()`
  / `_find_global()` instead of directly calling `self._llvm_module.get_global`
  or `self._llvm_module.globals.get`. The default llvmlite provider still owns
  those object-specific calls, while a future C++ producer can implement them
  with `llvm::Module::setTargetTriple()` and `llvm::Module::getNamedValue()`.
  Constant/function/global bitcasts used by vref wrapper/table emission now go
  through `_bitcast_value()` / `bitcast_value()`, while builder-level
  instruction bitcasts/GEPs go through `_bitcast()` and `_gep()`. This maps both
  non-instruction bitcast semantics and builder-level pointer instruction seams
  to explicit future C++ producer APIs.
  `./cy lljit-status --producer-plan` now reports 45 factory methods and 43
  provider contract methods, including `_set_module_triple`, `_get_global`,
  `_find_global`, `_bitcast_value`, `_alloca`, `_bitcast`, `_gep`, and their
  provider counterparts.
- Codegen-related unit tests use `tests.unit.codegen_ir_helpers` for IRBuilder
  fixture access instead of importing `cyc.codegen.ir` or `llvmlite.ir`
  directly, so tests exercise the provider contract without keeping the public
  shim surface alive.
- `cyc.support.execute_linked_ir()` routes to the LLJIT backend. Legacy MCJIT
  fallback after LLJIT failure has been removed.
- `cyc.jit_backend.check_lljit_backend_capabilities()` returns a Cy-shaped
  readiness report before execution. It validates the required narrow `lljit`
  facade attributes, built-in Cy support runtime symbols, and EH support when
  requested, then emits a `support.lljit.capabilities` profiler event. Execution
  failures now report a capability reason instead of falling through to a generic
  missing-attribute or unresolved-runtime error.
- Support linking also uses this capability report before loading
  runtime symbols or attempting native IR linking, so missing `lljit` features or
  missing built-in Cy runtime symbols fail with the same Cy-shaped backend
  reason; `cyc.support` no longer considers a `support/support.ll` fallback.
- Direct calls to `cyc.support.jit_execute()` are now compatibility entrypoints:
  they route to the same LLJIT adapter instead of calling MCJIT. Legacy MCJIT
  fallback has been removed.
- `cyc.support.execute_linked_ir()` now emits `support.execution.selected` with
  `backend=lljit`, normalized optimization level, EH requirement, and
  `legacy_fallback=false`; both that event and `support.execution.lljit` also
  record `external_tool_subprocess=false` next to the no-fallback/JITLink
  execution decision. This makes backend selection and the no-external-tool
  invariant visible in profiler output before the LLJIT engine is created.
- Direct legacy `llvmlite.binding` backend initialization through
  `cyc.support.init_llvm()` and shutdown through
  `reset_jit_state(shutdown_llvm=True)` are removed. Ordinary stale-engine list
  cleanup without LLVM shutdown remains allowed so older tests can call
  `reset_jit_state()` harmlessly.
- `lljit.verify_ir()` exposes native LLVM parsing/verifier checks for textual
  LLVM IR, and `lljit.optimize_ir()` exposes a narrow native LLVM PassBuilder
  optimization service. `cyc.optimization.optimize_ir()` now always uses this
  native service for O1+.
- `lljit.link_ir_modules()` exposes a narrow native LLVM IR linker. In
  `cyc.support.link_support_into_module()`, dependency/support IR linking
  always goes through this native backend. The old `llvmlite.binding` IR linker
  helper has been removed rather than kept as a fallback.
- The runtime-facing `cyc.support.ensure_support_ir()` API has been removed.
  `cyc.support` no longer owns any `support/support.ll` cache lookup or refresh
  path, so `cy run` and normal build orchestration cannot accidentally re-enter
  support IR materialization.
- `lljit.emit_object()` and `lljit.emit_object_file()` expose native object
  emission. `cyc.support.emit_object()` always uses this native backend; the old
  `llvmlite.binding` object-emission helper has been removed rather than kept as
  a fallback.
- `lljit.create_static_archive()` exposes native LLVM archive writing through
  `llvm::writeArchive` with a normal symbol table. `cyc.build_backend`
  provides `create_static_archive_in_process()` so Cy can produce static archive
  artifacts without invoking `ar`, `llvm-ar`, or `ranlib`. Tests verify the
  generated archive can be consumed by the existing LLJIT static-library loader.
- `cyc.support.compile_to_object()` and `compile_to_static_archive()` expose
  native build artifact paths that avoid external tools. `python -m cyc.main
  build --emit object ...` produces a relocatable object through
  `lljit.emit_object_file()`, and `--emit static-archive ...` wraps the emitted
  main object plus dependency objects with `lljit.create_static_archive()`.
- `lljit.cy_support_runtime_symbols()` reports the Cy support runtime ABI
  symbols compiled into `lljit_native`, and `lljit.attach_cy_support_runtime()`
  registers them as absolute symbols on a facade `LLJIT` engine.
- `lljit.cy_support_runtime_info()` reports whether `lljit_native` was built
  with the embedded Cy runtime, the exact package-relative support source list,
  and the exported symbol count. `cyc.jit_backend.check_lljit_backend_capabilities()`
  now rejects runtime metadata that is missing or out of sync with
  `cyc.grounding.grounding_space.support_sources()`, so a stale native runtime
  cannot pass the Cy LLJIT readiness gate just because a few symbols exist.
- The `lljit` backend tests now compare the exported Cy support runtime symbol
  table against public declarations in the support headers plus the EH/basic
  conversion entrypoints. This keeps future support ABI additions from silently
  missing the LLJIT runtime-symbol path.
- A Cy integration smoke now calls
  `cyc.jit_backend.check_lljit_backend_capabilities(require_eh=True)` against
  the built workspace backend. It must pass runtime symbols, runtime build
  metadata, and the Cy-shaped EH probe before strict LLJIT execution is
  considered available.
- `lljit.probe_cy_eh_support()` is now a Cy-shaped probe rather than only a
  generic C++ EH capability mapper. It first validates generic JITLink/native
  unwind support, then verifies that built-in Cy support runtime symbols are
  available and executes a real Cy runtime EH fixture using `cy_throw`,
  `__cy_personality_v0`, `cy_begin_catch`, and
  `cy_caught_exception_type_id`. Its compact report exposes both
  `runtime_symbols` and `cy_runtime_eh`.
- `lljit.run_ir()` is the narrow Cy-shaped execution helper used by
  `cyc.jit_backend`: it creates a facade engine with JITLink, attaches built-in
  Cy support runtime symbols, validates EH with the probe-backed
  `lljit.require_eh(engine)` path when requested, verifies the linked user
  module through the native LLVM parser/verifier, adds the verified module,
  calls the `i64()` safe entrypoint, and closes the engine. This lets
  backend runs resolve normal runtime support calls without linking the whole
  `support/support.ll` module while keeping generic engine details out of
  `cyc`.
- `lljit.run_ir()` now accepts the Cy profiler object and emits fine-grained
  stages for `support.lljit.create_engine`, `attach_runtime`, `require_eh`,
  `parse_verify_ir`, `add_module`, `lookup_entry`, `run_entry`, and
  `destroy_engine`, plus a `support.lljit.runtime_symbols` event. This keeps
  profiler output useful for cold-start comparison without moving generic engine
  lifecycle details back into `cyc`.
- `lljit.probe_cy_eh_support()` returns a compact Cy-shaped EH support report.
  `cyc.jit_backend.probe_cy_eh_support()` consumes that report instead of
  depending on the lower-level diagnostics report shape.
- `cyc.support.link_support_into_module()` requires built-in Cy support runtime
  symbols and refuses to fall back to `support/support.ll`. It links only the
  main module and real dependency IR modules through native LLVM. Interface ABI
  sidecars participate in validation/materialization but are not linked as
  executable LLVM modules.
- Dependency object sidecars can now materialize type-object/vref tables without
  linking sidecar definitions such as `__cy_module_init` and duplicating module
  lifecycle symbols.
- The Cy-facing parameter name is now `interface_abi_materialization_ir_modules`
  to reflect that behavior. The old `linkable_interface_abi_ir_modules` spelling
  is kept only as a compatibility alias and rejects simultaneous use with the new
  name.
- After native IR linking, `cyc.support.link_support_into_module()` validates
  any remaining native support runtime declarations (`cy_*`,
  `__cy_personality_v0`, `__cy_typeinfo_*`, and the current
  conversion/print/time helpers) against the built-in
  `lljit.cy_support_runtime_symbols()` table. Compiler-generated interface ABI
  helpers such as `__cy_type_object_constructor_box_*` and
  `__cy_type_object_result_drop_*` are intentionally not treated as native
  runtime symbols. Missing runtime entries fail at link time with a clear error
  instead of surfacing later as an ORC lookup failure or encouraging a fallback
  to `support/support.ll`.
- `cyc.support_runtime_policy` now owns the code-level support tiering rules:
  Tier A inline primitive symbols, Tier C native runtime symbols, compiler-
  generated interface ABI helpers, and ordinary external user symbols are
  classified in one place. `cyc.support` delegates native runtime declaration
  validation to this module, so link orchestration is separated from support
  symbol policy and future Tier B cached bitcode fragments have a clear
  integration point.
- The Tier B support-fragment manifest is explicit and empty by default.
  Future entries must name the LLVM symbol, cached artifact identity, and
  optimization reason. Duplicate or incomplete entries fail policy validation,
  and artifact paths must be package-relative built `.bc` or `.ll` fragments.
  The policy rejects absolute paths, parent-directory escapes,
  `support/support.ll`, C/C++ source/header files, and unknown suffixes. Declared
  Tier B helpers are rejected until cached bitcode materialization is
  implemented, which prevents them from silently falling back to native runtime
  symbols or the full support IR module.
- The native Cy runtime export table is also validated against the tier policy.
  `lljit_native` must not export Tier A inline primitive symbols or Tier B
  bitcode-fragment symbols; those categories belong to codegen-emitted
  `alwaysinline` IR and future cached bitcode materialization respectively, not
  to opaque native runtime calls. The LLJIT integration suite now checks the
  actual `lljit_native` export table, not only mocked Python dictionaries.
- `cyc.support_runtime_policy.support_runtime_policy_report()` provides a
  structured Tier A/B/C report for linked LLVM IR plus the native runtime symbol
  table. It records declared symbols by tier, missing Tier C exports,
  unmaterialized Tier B fragments, and forbidden native-runtime exports. During
  `link_support_into_module()`, `cyc.support` emits a
  `support.runtime_policy_report` profiler event before running the existing
  strict validators, so support tiering is visible in successful runs as well as
  failures.
- The `lljit_native` support-runtime source list in `lljit/CMakeLists.txt` is
  now tested against `cyc.grounding.grounding_space.support_sources()`, filtered
  to `.cpp` files. This prevents Cy runtime support additions from being visible
  to the compiler but silently missing from the built-in LLJIT native runtime.
- `lljit_native` now also reports a CMake-computed aggregate hash of the
  embedded Cy support `.cpp` sources. `cyc.jit_backend` recomputes the same
  manifest hash from the current working tree and rejects LLJIT capability
  checks when the native runtime was built from stale support source content,
  not merely a stale source list.
- `cyc.optimization.inline_primitive_symbols()` and the compiler runtime
  optimization gate now derive their Tier A primitive symbol/function inventory
  from `cyc.support_runtime_policy`, so optimizer residual checks, support
  validation, and release-gate summaries use the same policy source instead of
  separately walking the grounding registry.
- `cyc.main.run_file()` has both a unit-level orchestration guard and a real
  integration guard proving the `cy run` path calls
  `compile_file -> link_support_into_module -> execute_linked_ir` without
  a support IR cache API. The integration guard runs the real compiler, native
  IR linker, and LLJIT execution while asserting `cyc.support` no longer exposes
  `ensure_support_ir()`.
- `cyc.jit_backend.CyJITEHReport` and the `support.lljit.capabilities` profiler
  event now preserve Cy-runtime-specific EH evidence (`runtime_symbols` and
  `cy_runtime_eh`) from `lljit.probe_cy_eh_support()`, so capability checks do
  not collapse Cy's runtime EH probe into a generic C++ EH success flag.
- The current development LLVM/LLD installation exposes LLVM 22.1.8 and LLD
  22.1.8. In-process Mach-O executable and shared-library linking is available
  through the `lljit` native backend, and `cyc.support.link_exe()` /
  `cyc.support.link_shared_library()` no longer rely on external `clang++` /
  `c++` linker subprocesses.
- `lljit` CMake now probes the build-time LLD package, headers, and Mach-O/common
  link libraries. The native executable/shared-library capability reports expose
  those probe results under `report.details`, so the Cy build layer can explain
  whether the in-process linker is available or, on machines without LLD,
  whether it is blocked on LLD config, headers, library directory, or link
  libraries rather than only reporting a generic `in_process_lld` gap.
  Developers can point the probe at a separate LLD build with CMake's standard
  `lld_DIR` or `CMAKE_PREFIX_PATH` discovery variables, or with the
  `LLJIT_LLD_ROOT`, `LLJIT_LLD_INCLUDE_DIR`, `LLJIT_LLD_LIBRARY_DIR`,
  `LLJIT_LLD_COMMON_LIBRARY`, and `LLJIT_LLD_MACHO_LIBRARY` environment
  variables or equivalent CMake cache entries. `setup.py build_ext` now
  forwards those environment variables as CMake `-D` definitions, and
  `lljit/CMakeLists.txt` also uses them as default
  cache values. `lljit/CMakeLists.txt` also auto-probes standalone Homebrew LLD
  installs at `/opt/homebrew/opt/lld` and `/usr/local/opt/lld`, setting the LLD
  root hint when those prefixes contain `lld/Common/Driver.h`. This keeps the
  current unavailable behavior unchanged on machines without LLD, but lets the
  in-process Mach-O linker gate turn on after installing a separate LLD build
  without manually spelling every library path. The selected root/path details
  are included in the capability report.
- The native layer now contains a conditional Mach-O LLD implementation path.
  When built on macOS with LLD headers plus `lldCommon` and `lldMachO`, CMake
  defines `LLJIT_NATIVE_HAS_MACHO_LLD_LINKER=1`, links those libraries, records
  the Darwin arch / macOS sysroot / deployment target, and
  `lljit_link_executable()` / `lljit_link_shared_library()` call
  `lld::macho::link(...)` in-process. In the current development environment
  standalone Homebrew LLD is installed under `/opt/homebrew/opt/lld`, so the
  capability reports are available with `macho_lld_linker_found=true`.
- `lljit.executable_linker_capabilities()` / `lljit.link_executable()` and
  `lljit.shared_library_linker_capabilities()` /
  `lljit.link_shared_library()` are now stable Cy-shaped facade entrypoints for
  final-artifact linking. The capability reports and native handoffs are exposed
  through the C ABI, so `cyc` orchestration does not change between the current
  unavailable build and a future LLD-capable build. The current native reports
  return `available=False` with missing `link_executable`/`link_shared_library`
  plus `in_process_lld`, and both native link entrypoints raise instead of
  falling back to external tooling.
- `cyc.build_backend.check_in_process_linker_capabilities()` and
  `check_in_process_shared_library_linker_capabilities()` now centralize the
  `cy build` final-link capability reports by consuming the corresponding
  `lljit` facade reports. They emit the `build.linker.capabilities` profiler
  event with `artifact_kind`, `strict_no_external_linker`,
  `external_tool_subprocess=false`, and native linker probe `details`, instead
  of letting mandatory backend paths discover the gap by attempting an external
  linker subprocess. Unavailable reports also carry a `diagnostic_hint`, and
  contextual errors include both the LLD probe details and the Cy support
  runtime archive status. A final-artifact link is available only when the
  in-process linker is available and the package contains
  `liblljit_cy_support_runtime.a`. Missing archive reports use the
  `cy_support_runtime_archive` capability name and point developers to rebuild
  `lljit`; missing LLD reports include the exact rebuild knobs
  (`lld_DIR`, `CMAKE_PREFIX_PATH`, `LLJIT_LLD_ROOT`, or
  `LLJIT_LLD_INCLUDE_DIR` plus `LLJIT_LLD_LIBRARY_DIR`, or explicit
  `LLJIT_LLD_COMMON_LIBRARY`/`LLJIT_LLD_MACHO_LIBRARY`) needed to supply an
  in-process linker backend.
- `link_executable_in_process()` and `link_shared_library_in_process()` append
  `lljit.cy_support_runtime_link_artifacts()` to the final link inputs
  automatically after capability validation. Callers pass Cy/dependency objects;
  the backend owns adding the package-built support runtime archive.
- Final executable/shared-library/archive wrappers reject source-like inputs
  (`.cy`, C/C++/Objective-C source, textual LLVM IR, and LLVM bitcode) even if
  they are passed through an object-list parameter. This keeps the in-process
  build layer honest: it links or archives prebuilt artifacts only and never
  hides an implicit compile step behind the final artifact API.
- The Mach-O LLD argument builder now includes `-lc++` and, when discoverable
  from the active compiler's resource directory, the `libclang_rt.osx.a`
  compiler runtime archive. The capability details expose
  `cxx_standard_library` and `clang_rt_osx_library`, so a future LLD-enabled
  build can be diagnosed against the C++ runtime inputs needed by Cy's support
  archive and EH runtime.
- `lljit.planned_executable_linker_args()` and
  `planned_shared_library_linker_args()` expose the exact Mach-O LLD argv that
  the native backend would use for final artifacts. These diagnostics are
  available even on builds without LLD, so tests and status tooling can verify
  planned inputs (`-arch`, `-platform_version`, `-syslibroot`, support objects,
  `-lc++`, `-lSystem`, and the compiler runtime archive) without invoking
  `clang++` or attempting a final link.
- `cyc.build_backend.planned_executable_linker_args_in_process()` and
  `planned_shared_library_linker_args_in_process()` lift those diagnostics to
  the Cy build layer. They use the same final-artifact input rules as the real
  link wrappers: source/IR/bitcode inputs are rejected, the package-built Cy
  support runtime archive is required, and the archive is appended to the
  planned final-link argv before returning it to tests or future status tooling.
- `cy lljit-status --linker-details` now includes those Cy-layer planned argv
  lines alongside the LLD probe details. On the current development machine the
  status command reports `10/10` completion; on machines without LLD it still
  shows the final `ld64.lld` command shape that will be used once the
  in-process linker gate is satisfied.
- `require_in_process_linker()` and
  `require_in_process_shared_library_linker()` include those LLD probe details
  in their user-visible failure messages, so `cy build --emit executable` and
  `--emit shared-library` explain the current blocker as concrete
  `lld_config_found` / `lld_headers_found` / `lld_link_libraries_found` values
  rather than only saying that final linking is unavailable.
- `tests/integration/test_build_cli_integration.py` includes a real build
  capability guard that imports the workspace `lljit` backend and confirms the
  Cy build report exposes LLD probe details (`lld_config_found`,
  `lld_headers_found`, and `lld_link_libraries_found`) alongside the current
  `in_process_lld` missing capability when the linker is unavailable. The
  executable/shared-library CLI cases are capability-driven: on the current
  machine they assert the strict no-`clang++` failure path, while a future
  in-process linker implementation will make the same tests verify produced
  final artifacts instead of continuing to encode this machine's missing LLD
  state.
- `cyc.build_backend.link_executable_in_process()` and
  `link_shared_library_in_process()` define the narrow future handoffs from
  `cyc.support`/future build modes to `lljit`. They reject C++ source inputs
  because mandatory build paths cannot compile sources by spawning `clang++`,
  and otherwise call the future `lljit.link_executable` /
  `lljit.link_shared_library` facade with prebuilt object inputs.
- Native executable cache helpers for the legacy EH runner / `cy build` path
  have been removed from `cyc.support`; there is no longer a Python path that
  builds a temporary executable and runs it as an EH strategy.
- `cyc.support.ir_needs_zero_cost_eh_execution()` is the active name for
  detecting Cy zero-cost EH personality use. The old
  `ir_needs_native_eh_execution()` spelling remains only as a compatibility
  alias while callers migrate away from native-executable terminology.
- `cyc.support.compile_to_exe()` now fails at entry until an in-process
  executable linker exists, so `cy build --emit executable` cannot spend time
  compiling/linking IR only to fall into a legacy native executable pipeline.
- `cyc.main.build_file()` also preflights the executable-link capability before
  compiling dependency sources or the main module for `--emit executable`. When
  the final linker is unavailable, the CLI now fails at the build-orchestration
  boundary instead of doing expensive IR lowering/object work that cannot
  produce a runnable artifact. The preflight handoff passes the actual
  `CyBuildLinkCapabilityReport` into `compile_to_exe()` rather than a boolean
  bypass flag, so internal callers cannot skip the mandatory capability check
  without providing an available linker report.
- Real local smoke checks without manual `PYTHONPATH` execute a minimal LLVM IR
  `main`, a real non-EH `.cy` source, and a real `raise` / `except` `.cy`
  source compiled through `compile_file()` via the Cy adapter and return the
  expected integer result.
- `tests/integration/test_lljit_backend_integration.py` covers LLJIT backend
  smoke paths as optional integration tests. The minimal path now uses
  built-in Cy support runtime symbols and does not require a fresh
  `support/support.ll` cache. Another path directly executes modules that call
  representative native support runtime APIs without calling
  `link_support_into_module()` or linking support IR:
  - allocation/deallocation
  - list append/get/len/free
  - set add/contains/remove/len/free
  - dict set/get/contains/len/free
  - vref make/object/vtable access
- The same integration file now alternates repeated default runs through
  `cyc.support.jit_execute()` with the same module name and different compiled
  `main` bodies, proving the current one-engine-per-run lifecycle avoids stale
  symbol collisions for the default backend.
- The missing-entry error boundary is covered at both layers: `lljit.run_ir()`
  reports a missing `main` as a normal `SymbolNotFoundError` after module
  materialization and still destroys the engine, while
  `cyc.support.execute_linked_ir()` wraps the same condition as an LLJIT backend
  failure without legacy fallback or external tool subprocess use.
  - type-object owned result allocation/destruction
  - `_print`, integer/bool/string conversion helpers, and zero-length output
    without observable stdout noise
  - Cy-like `cy_throw` / `__cy_personality_v0` / landingpad catch /
    `cy_begin_catch` / `cy_caught_exception_type_id` / `cy_end_catch`
  - real Cy source lowered by the current Python compiler, native-linked by the
    LLJIT path, and executed through `execute_linked_ir()`
  - real Cy exception source with `raise ValueError` / `except ValueError`
    lowered with `__cy_personality_v0` / `cy_throw`, native-linked, and executed
    through LLJIT instead of native executable fallback
  - real Cy EH matrix cases for normal `try/finally`, `finally` during unwind,
    caught built-in rethrow, and user exception payload readback
  - representative checked-in examples through the default LLJIT backend, covering
    loops, closures, default arguments, lambdas, classes, refs, operator
    overloads, placement new, `try` / `except`, RAII-style destructors, and
    `isinstance`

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
- A Cy-like runtime EH integration smoke now executes without `support.ll`: a
  JIT function constructs `cy_eh_exception_object`, invokes `cy_throw`, catches
  through a landingpad using `__cy_personality_v0`, calls `cy_begin_catch`,
  reads the type id through `cy_caught_exception_type_id`, and ends the catch.
- The native safe-entry wrappers recognize Cy's `cy_runtime_exception` carrier
  when the Cy support runtime is compiled into `lljit_native`, so uncaught Cy
  exceptions report the Cy type id and a bounded message preview instead of
  degrading to an "unknown native exception" diagnostic.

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

### Native Code Organization

- `lljit_native` is no longer a single-translation-unit native library. The
  first refactor pass moved build/version metadata C APIs into
  `src/native/build_info_api.cpp`, Cy support-runtime symbol/info reporting into
  `src/native/cy_support_runtime_api.cpp`, EH test probe addresses and cleanup
  counters into `src/native/eh_test_api.cpp`, and public error/string/transform
  output C APIs into `src/native/error_api.cpp`. Safe-entry call wrappers now
  live in `src/native/safe_entry_api.cpp`, keeping Cy/native exception boundary
  handling separate from the ORC engine/JITDylib implementation. Object-file
  inspection now lives in `src/native/object_inspection_api.cpp`, keeping
  diagnostic object parsing separate from ORC lookup and execution APIs. Final
  artifact creation and in-process link argument construction now live in
  `src/native/final_artifact_api.cpp`, separating `cy build` artifact plumbing
  from the remaining ORC engine/JITDylib implementation.
- The next refactor batch promoted shared implementation helpers out of
  `c_api.cpp`: `src/native/native_common.cpp` now owns common error
  conversion, native-target initialization, string/bytes copying, `has_text`,
  and JSON string emission; `src/native/llvm_module_utils.cpp` now owns textual
  LLVM IR parse/verify/print, target-machine setup, and PassBuilder module
  optimization helpers. The low-dependency IR backend exports
  `lljit_supported_targets`, `lljit_optimize_ir`, `lljit_verify_ir`,
  `lljit_link_ir_modules`, and `lljit_emit_object` now live in
  `src/native/ir_transform_api.cpp`. `src/native/symbol_utils.cpp` now owns
  shared ORC symbol helpers such as raw flag conversion, mangling/interning,
  alias-map construction, symbol-result conversion, and symbol JSON helpers.
  `src/native/cy_ir_api.cpp` now owns the Cy-specific native LLVM IR producer
  surface, including the `lljit_cy_ir_*` opaque handles, builder helpers, and
  C ABI functions used by `cyc.codegen.native_ir_provider`.
  `src/native/indirection_api.cpp` now owns local indirect-stubs manager and
  local lazy call-through manager APIs. Lazy reexports still remain with the
  JITDylib/resource-tracker code because they depend on JITDylib link semantics
  and resource ownership.
- `src/native/c_api_internal.h` now owns the shared internal definitions for
  opaque C ABI structs such as `lljit_error`, `lljit_transform_output`, and the
  Cy IR producer handles, plus the internal helper declarations shared by
  extracted translation units. This gives later native splits a controlled
  internal boundary without polluting the public `c_api.h` surface.
- The remaining monolithic `src/native/c_api.cpp` body has now been split in one
  batch. The file is a 4-line compatibility translation unit; 282 top-level
  definitions moved into feature-specific files including `engine_core_api.cpp`,
  `execution_session_api.cpp`, `jitdylib_api.cpp`, `jtmb_runtime_api.cpp`,
  `layer_api.cpp`, `materialization_api.cpp`, `orc_common.cpp`, and
  `thread_safe_module_api.cpp`. `src/native/c_api_internal.h` now owns the
  shared opaque-handle structs and internal helper declarations needed by those
  translation units.
- The full split was verified by rebuilding `lljit_native`, running 90 focused
  lljit-side tests, running `cy lljit-status --enforce-complete`, running
  `./cy run fibonacci.cy`, and running the 94-test root native producer / audit /
  Fibonacci integration set.
- `setup.py build_ext` now ad-hoc signs copied Darwin dylibs after CMake builds
  them. This prevents local `ctypes.CDLL(...)` smoke tests from failing on a
  freshly relinked `liblljit_native.dylib` with macOS library-load policy errors.

## Current Verification Commands

```bash
cd /Users/bowenxu/Codes/cy-lang/lljit
.venv/bin/python setup.py build_ext --inplace
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p 'test_*.py'

cd /Users/bowenxu/Codes/cy-lang
python -m unittest \
  tests.unit.test_lljit_loader \
  tests.unit.test_jit_backend \
  tests.unit.test_optimization_native_backend \
  tests.unit.test_cy_lljit_backend_audit \
  tests.unit.test_build_backend \
  tests.unit.test_target_info
python -m unittest tests.integration.test_lljit_backend_integration
python -m unittest tests.integration.test_lljit_status_cli
python -c 'from cyc.support import jit_execute, link_support_into_module; ir="""define i64 @main() {\nentry:\n  ret i64 42\n}\n"""; linked=link_support_into_module(ir, opt_level=2); print(jit_execute(linked, "default_auto_jit_smoke", opt_level=2))'
./cy lljit-status
python tools/audit_cy_lljit_backend.py
python tools/audit_cy_lljit_backend.py --enforce-complete
```

Current result:

```text
56 focused root backend unittest tests passed.
222 codegen ABI/value tests passed through the same test/tooling helper boundary
after removing direct unit-test `llvmlite.ir` imports.
854 EH/codegen tests passed after fixing caller-owned container argument cleanup
for call sites and allowing read-only user-exception payload ref helpers to
return borrowed refs or ref containers inside the active handler while preserving
the existing handler-escape rejection tests.
`tests.unit.test_codegen_values` and targeted optimization CLI verifier tests
now use `lljit.verify_ir()` instead of `llvmlite.binding.parse_assembly()`.
`tests.unit.test_codegen_eh` no longer imports `llvmlite.binding`; its IR
verification helper now routes through `lljit.verify_ir()`.
Representative integration tests that previously built a tiny C++ runner with
`clang++` now call full-width i64 entrypoints in-process through the LLJIT
helper in `tests.integration.lljit_execution_helpers`.
`tests.integration.test_sequence_iterator_integration` now uses the same
in-process LLJIT helper instead of emitting an object, linking a temporary
executable, and running it. Vref integration tests that intentionally exercise
trap/abort behavior use a Python child-process LLJIT helper for isolation; this
preserves return-code assertions without building an external executable.
`tests.integration.test_ref_model_integration` and
`tests.integration.test_optimization_cli` no longer inspect `support/support.ll`
as the runtime source of truth for inline primitive or memory/container support
coverage. Those checks now use the built-in `lljit_native` runtime symbol table,
which matches the mandatory backend model.
The primitive support release-gate summary also no longer calls
`ensure_support_ir()` or reads `support/support.ll`; it fails if any Tier A
inline primitive symbol is exported by the native runtime symbol table.
The runtime optimization gate and Fibonacci benchmark tooling no longer import
`llvmlite.ir` directly or build the C++ baseline with an embedded `clang++`
command; tooling now uses `tools.codegen_ir_helpers` for IR fixture construction
and requires a prebuilt C++ baseline executable through `--cpp-exe` or
`CY_FIBONACCI_CPP_EXE`.
13 LLJIT backend integration test methods passed, including the native runtime
symbol-table policy check, eight no-`support.ll` runtime-symbol subcases, a real
`run_file()` path that verifies `ensure_support_ir()` is not exposed, a link path
that no longer depends on the
`support/support.ll` cache, a real `.cy` source compiled by `compile_file()`,
real `.cy` EH sources executed through LLJIT, and an uncaught Cy exception that
rethrows through native safe-entry instead of aborting or lowering to a panic
trap. Uncaught Cy exception diagnostics now preserve the original exception
message through the native safe-entry boundary. The EH matrix now includes
user-payload reraise preservation, constructor
cleanup that resumes unwinding to an outer handler, try-body local destructor
cleanup before catch dispatch, and destructor-throws-during-active-unwind
reporting through safe-entry. It also covers 16 representative checked-in
examples through the mandatory default backend and repeated `jit_execute()`
calls with the same module name and different `main` results to catch stale
symbol collisions. The integration file also covers a linked module with no
`main` symbol, verifying that missing-entry lookup failure remains an LLJIT
error with no legacy fallback.
`tests.integration.test_reflection_integration` now passes through the strict
zero-cost boundary for type-object dynamic construction, imported hidden actual
classes, and `variant[type[...]]` alias assignment. `tests.integration.test_vref_integration`
also passes after the LLJIT migration, including the child-process trap/abort
cases that no longer build temporary executables.
`tests.integration.test_build_cli_integration` now exercises the real `cy build`
CLI contract: `--emit object` writes a native relocatable object through the
LLJIT object-emission backend, `--emit static-archive` writes a native archive
through the in-process archive writer, and `--emit executable` /
`--emit shared-library` write final artifacts through the in-process Mach-O LLD
linker without falling back to `clang++` or the platform linker. The focused
build CLI artifact tests currently pass on this development machine.
Legacy optimization CLI cases that require a default executable output are gated
on the in-process executable-linker capability. They continue to test executable
semantics when such a linker exists, but no longer treat the current strict
no-external-linker failure as a runtime regression.
`tests.integration.test_optimization_cli` now passes as a suite on the current
development machine, with default-executable cases skipped when the in-process
linker capability is unavailable.
The Fibonacci hot-path integration test now relies on the structured
`assert_clean_fibonacci_hot_path()` guard instead of a brittle substring check
that confused legitimate LLVM SSA names such as `%n.tr913` with the old
signed-base-case pattern.
Typeflow bridge coverage for build artifact generation now verifies
`typeflow_return_gate` forwarding through `compile_to_object()` instead of the
removed native executable cache path.
70 focused lljit backend/facade/smoke/diagnostics tests passed.
After the current native source split, `PYTHONPATH=src .venv/bin/python -m
unittest tests.test_backend tests.test_diagnostics tests.test_facade
tests.test_materialization tests.test_smoke tests.test_runtime` passes 90
lljit-side tests, and the root focused native producer / audit / Fibonacci
integration set still passes 94 tests.
The local smokes returned 42 through the default `jit_execute()`
compatibility entrypoint.
Current migration audit total is 2 findings, both outside production source:
`tests/unit/codegen_ir_helpers.py` and `tools/codegen_ir_helpers.py` import
`llvmlite.ir` as compatibility fixtures. There are no remaining
`runtime_backend`, `legacy_backend`, or production `producer_codegen` findings:
the active runtime orchestration and production codegen no longer directly
import `llvmlite.binding`, import `llvmlite.ir`, create MCJIT compilers, read
`support/support.ll`, or directly invoke compiler/linker/archive subprocesses.
The audit still detects `llvmlite.ir.*` submodule imports so any reintroduction
outside the approved test/tooling fixtures fails the inventory gate.
The same command can now also write `/private/tmp/cy-lljit-migration-status.json`
through `--migration-status-json`. On the current development machine that report
shows `runtime_backend_ready=true`, `eh_available=true`,
`external_build_tools_clean=true`, all support-IR gates clean,
`producer_codegen_replaced=true`, `blocked_by_lld=false`, and no remaining
major gaps. The status JSON also includes `completion.blockers[]`; linker
blockers carry `artifact_kind`, missing capability names, LLD probe details,
`diagnostic_hint`, and `strict_no_external_linker=true` when a future machine is
missing LLD. The same tool now accepts `--enforce-complete`, which fails unless
`completion.complete=true`; on the current machine it succeeds. `cy lljit-status`
wraps the same data for normal users through the real `./cy` entrypoint, with
human summary output by default, `--json` for the full machine-readable status,
`--linker-details` for the actionable in-process linker probe fields, and
`--enforce-complete` for the same non-zero completion gate. The CLI integration
suite exercises all of these modes.
The completion object now also includes a `progress` breakdown. This is a
verified gate count, not a subjective estimate: it currently reports `10/10`
gates complete on this machine. The human `cy lljit-status` output prints the
same `verified progress` line so the user-facing percentage stays tied to the
status audit.

### Latest Native IR Producer Progress

The native producer compatibility layer now preserves enough aggregate and
pointer metadata to cover more tuple/vref paths under LLVM opaque pointers:

- aggregate type handles record direct element pointer/function metadata;
- aggregate value handles preserve direct element metadata through null
  constants, aggregate constants, load, insertvalue, and extractvalue;
- global variables carry pointee aggregate element metadata so vtable globals
  can be loaded through typed metadata;
- GEP into pointer-valued aggregate fields can preserve the loaded pointer's
  pointee metadata;
- tuple iterator tuple slots are now typed as `ref[tuple[...]]`, so the iterator
  stores tuple addresses instead of copying tuple aggregate bytes into a pointer
  field;
- vref table helper code explicitly reannotates vtable pointers and vtable slot
  pointers at the Cy ABI boundary instead of depending on recursive native
  metadata inference.

Focused verification from this milestone:

- `python -m unittest tests.unit.test_native_ir_provider tests.unit.test_codegen_ir_factory`
  passed 38 tests.
- `python -m unittest tests.integration.test_class_assign_integration` passed
  26 tests.
- Two representative vref integration cases now pass:
  `test_class_can_explicitly_implement_protocol` and
  `test_associated_type_binding_order_does_not_change_vtable_identity`.
- The initial tuple milestone reached 57/58 tests. Later producer fixes for
  tuple slots and class-value equality paths moved the combined class-assignment
  plus tuple integration run to 84 tests OK.
- The container suite later reached 127 tests OK after adding LLVM 22
  opaque-pointer-compatible IR assertion helpers and native constant metadata
  compatibility.
- Full vref integration now passes 207 tests, including the former interface
  array parameter segfault, callable variant-class parameter ABI case,
  type-object construction into variants, and class-interface narrowing
  invalidation after attr/subscript assignment.
- `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p 'test_*.py'`
  passes 242 lljit-side tests.
- `./cy run fibonacci.cy` returns `102334155`.
- `./cy lljit-status --enforce-complete` succeeds with `10/10` gates.
- `python tools/audit_cy_lljit_backend.py` reports only the two approved
  test/tooling `llvmlite.ir` fixtures.
```

## Next Implementation Priorities

1. Broaden integration coverage beyond the focused artifact tests: run and
   stabilize representative `cy run`, `cy build --emit executable`, and
   `cy build --emit shared-library` programs that exercise runtime symbols,
   inline primitives, imports, and EH.
2. Keep support runtime tiering strict: inline primitives remain codegen-emitted
   `alwaysinline` IR, ordinary runtime support remains native symbols, and any
   future IR-level helper fragments must be cached/package-built rather than
   linked from `support.ll` on the hot path.
3. Continue native producer integration cleanup from
   `.codex/plans/cy-native-ir-producer-plan.md`: classify and fix remaining
   tuple/container/vref/exception failures as either producer metadata gaps,
   runtime backend issues, or pre-existing semantic mismatches.
4. Add broader Cy-shaped EH validation fixtures only where they exercise real
   LLJIT semantics, especially remaining edge cases around
   error reporting and complex cleanup graphs before declaring the LLJIT backend
   complete. The current integration suite already covers personality,
   throw/catch, cleanup/resume, rethrow, local destructor cleanup, user payload
   preservation, and uncaught safe-entry reporting.
