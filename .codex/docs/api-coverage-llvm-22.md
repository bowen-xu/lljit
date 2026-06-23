# LLVM 22 ORC / LLJIT API Coverage

Deprecated for the current Cy-specific LLJIT backend direction.

This file maps the public `lljit` design to LLVM 22.1.3 ORC / LLJIT headers.
It is the coverage ledger required by `.codex/design.md` before this package can
claim low-level ORC / LLJIT completeness for an LLVM major line.

The active design is now `.codex/cy-lang-lljit-design.md`, which intentionally
does not require full ORC / LLJIT API coverage. Keep this file only as a
historical audit of the old public-package plan.

## Scope

Target LLVM major:

```text
LLVM 22.1.3
```

Primary local headers used for this audit:

```text
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/LLJIT.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/Core.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/Layer.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/ThreadSafeModule.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/JITTargetMachineBuilder.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/Mangling.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/ExecutionUtils.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/CompileUtils.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/IRCompileLayer.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/IRTransformLayer.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/ObjectTransformLayer.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/ObjectLinkingLayer.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/LazyReexports.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/IndirectionUtils.h
/opt/homebrew/opt/llvm/include/llvm/ExecutionEngine/Orc/ExecutorProcessControl.h
```

Coverage states:

| State | Meaning |
| --- | --- |
| Implemented | Public Python API and native C ABI exist and are tested. |
| Partial | Some public API exists, but important LLVM 22 behavior is not exposed yet. |
| Planned | Required or useful for the complete design, but not implemented yet. |
| Deferred | Tracked, but intentionally outside early local LLJIT scope. |
| Unsupported | Not planned unless the design changes. |

Design levels:

| Level | Meaning |
| --- | --- |
| Required | Needed before claiming low-level completeness. |
| Recommended | Important for serious users, but can follow the first public line. |
| Experimental | Advanced ORC authoring APIs; public shape may change. |
| Deferred | Large platform or remote-execution areas tracked for later. |
| Unsupported | Excluded with a reason. |

## Core LLJIT

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `LLJIT` lifetime | `LLJIT.h` | Required | Implemented | `lljit.orc.LLJIT`, `lljit.LLJIT`; native `lljit_engine_t` | Add broader lifecycle diagnostics before public release. |
| `LLJITBuilder` | `LLJIT.h` | Required | Partial | `lljit.orc.LLJITBuilder`; chainable Python setters; `LLJITBuilder.describe()` / `LLJITBuilderInfo` config snapshots; native engine options including explicit `set_data_layout()`; JITTargetMachineBuilder; controlled ProcessSymbols JITDylib setup (`default` / `disabled`, for inactive/no-process platform setups); object cache compile creator; controlled `set_compile_function_creator("default" / "simple" / "concurrent")` policies backed by LLVM `SimpleCompiler` / `ConcurrentIRCompiler`; `set_notify_created()` read-only creation callback snapshots for target triple, data layout, and main JITDylib name; JITLink object layer toggle; pre-platform EH frame / unwind-info object-linking plugin setup; compile-thread and concurrent-compilation settings; explicit `set_platform_setup("default" / "generic" / "inactive")` for LLVM's generic IR platform or inactive platform setup | Missing arbitrary custom compile-function callbacks, dispatcher options, mutating notify-created contexts, and object linking layer creator beyond JITLink toggle. |
| Target triple and data layout | `LLJIT.h` | Required | Implemented | `LLJIT.data_layout`, facade properties, native target triple/data layout, and `LLJITBuilder.set_data_layout()` before engine creation | None for basic use. |
| Main `JITDylib` | `LLJIT.h` | Required | Implemented | `LLJIT.main_jit_dylib`, facade main library | None for basic use. |
| Named `JITDylib` create/get | `LLJIT.h`, `Core.h` | Required | Implemented | `create_jit_dylib`, `get_jit_dylib_by_name`, facade library registry, and explicit JITDylib removal through `LLJIT.remove_jit_dylib(s)` / `ExecutionSession.remove_jit_dylib(s)` | None for local JITDylib creation/removal. |
| ProcessSymbols / Platform JITDylibs | `LLJIT.h` | Recommended | Implemented | `LLJIT.process_symbols_jit_dylib` and `LLJIT.platform_jit_dylib` return borrowed `JITDylib` handles; `LLJITBuilder.set_link_process_symbols_by_default()` preserves LLVM's default when unset and explicitly controls default link order when set; `LLJITBuilder.set_process_symbols_jitdylib_setup("disabled")` can disable ProcessSymbols setup through LLVM's builder hook for inactive/no-process configurations. LLVM native platform setup requires ProcessSymbols, so link-order disabling is tested with inactive platform setup. | Add stronger platform-runtime fixtures if future PlatformSupport setup changes semantics. |
| `loadPlatformDynamicLibrary` | `LLJIT.h` | Recommended | Implemented | `LLJIT.load_platform_dynamic_library()` wraps LLVM `loadPlatformDynamicLibrary` and returns a borrowed `JITDylib`; missing-path error path and successful local native-library symbol lookup are tested | None for local platform dynamic-library loading. |
| `linkStaticLibraryInto` | `LLJIT.h` | Recommended | Implemented | `LLJIT.link_static_library`, `Library.link_static_library`, low-level `LLJIT.link_static_library` for paths and bytes | Direct static-library generator handles can be added only if users need generator lifecycle control beyond LLJIT's helper. |
| `addIRModule` | `LLJIT.h` | Required | Implemented | `add_ir_module`, facade `add_ir`, tracker-aware native C ABI | None for current scope. |
| `addObjectFile` | `LLJIT.h` | Required | Implemented | object bytes and object-file path support through tracker-aware `JITDylib` ABI | None for current scope. |
| `lookup`, `lookupLinkerMangled` | `LLJIT.h`, `Core.h` | Required | Implemented | single-JITDylib and explicit search-order lookup; `mangle` flag; `lookup_many_ex` covers lookup kind, required state, per-symbol flags, and per-JITDylib flags | None for blocking lookup. |
| Initializers / deinitializers | `LLJIT.h` | Recommended | Implemented | `LLJITBuilder.set_platform_setup()` can leave LLVM's default generic IR platform, explicitly use generic setup, or explicitly create an inactive-platform engine; `LLJIT.has_platform_support`, `LLJIT.initialize()`, `LLJIT.deinitialize()`, and JITDylib proxy methods guard against missing PlatformSupport and call LLVM initialize/deinitialize when available; a real `llvm.global_ctors` / `llvm.global_dtors` fixture verifies lifecycle execution | None for generic LLJIT initializer/deinitializer support. |
| PlatformSupport | `LLJIT.h` | Experimental | Partial | Builder-level selection of LLVM's default/generic/inactive LLJIT platform setup is exposed; runtime presence is observable through `LLJIT.has_platform_support` | Custom/native platform support callbacks still require ownership design. |
| Access layer objects | `LLJIT.h` | Experimental | Implemented basic borrowed handles | `LLJIT.ir_compile_layer`, `.ir_transform_layer`, `.object_transform_layer`, and `.object_linking_layer` return borrowed layer wrappers with ownership tied to the engine; `ObjectLayer.is_jitlink` identifies LinkGraph-backed object layers | Add deeper layer-specific mutation and diagnostics only where useful. |

## ExecutionSession

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| Borrowed session from `LLJIT` | `Core.h`, `LLJIT.h` | Required | Implemented | `LLJIT.execution_session`, native borrowed handle | Session lifetime remains owned by `LLJIT`, as intended. |
| Target triple / page size | `Core.h` | Required | Implemented | `ExecutionSession.target_triple`, `.page_size` | None. |
| Symbol string pool / `intern` | `Core.h`, `SymbolStringPool.h` | Required | Implemented | `ExecutionSession.intern`, `.symbol_pool_empty` | Add explicit symbol-string wrapper only if needed by future APIs. |
| Error reporting | `Core.h` | Required | Implemented | `ExecutionSession.report_error`, `ExecutionSession.set_error_reporter()`, and `ExecutionSession.clear_error_reporter()` expose consumed LLVM error messages to Python diagnostics callbacks | None for synchronous error reporting. |
| `getJITDylibByName`, `createJITDylib` | `Core.h` | Required | Implemented | `LLJIT.create_jit_dylib`, `LLJIT.get_jit_dylib_by_name`, `ExecutionSession.create_jit_dylib`, and `ExecutionSession.get_jit_dylib_by_name` | None for local JITDylib creation. |
| `createBareJITDylib` | `Core.h` | Recommended | Implemented | `ExecutionSession.create_bare_jit_dylib()` returns a normal borrowed `JITDylib` wrapper | Bare JITDylibs intentionally skip platform setup, matching LLVM semantics. |
| `removeJITDylib(s)` | `Core.h` | Recommended | Implemented | `ExecutionSession.remove_jit_dylib(s)` and `LLJIT.remove_jit_dylib(s)` wrap single and ordered batch JITDylib removal and mark known Python borrowed handles closed | None for local JITDylib removal. |
| Blocking lookup variants | `Core.h` | Required | Implemented | single symbol, multi-symbol, explicit search order, `lookup_many_ex` with lookup kind, required symbol state, per-symbol flags, and per-JITDylib flags | Async callbacks remain separate experimental work. |
| `lookupFlags` | `Core.h` | Required | Implemented | `LLJIT.lookup_flags` supports lookup kind, per-symbol flags, and per-JITDylib flags without forcing materialization; `diagnostics.explain_lookup_failure()` builds a weak lookup report with missing symbols, runtime/EH-like missing symbol candidates, similar registered-symbol hints, and ORC dump text for low-level ORC handles, and facade-visible found/missing reports for stable `lljit.LLJIT` libraries; `diagnostics.check_required_symbols()` returns runtime `SymbolCheckReport` values for facade and low-level ORC required-symbol checks; `diagnostics.list_registered_symbols()` reports explicit absolute-symbol registrations known to Python wrappers | None for blocking flag lookup; full IR/object/generator symbol enumeration remains future work. |
| Asynchronous lookup callbacks | `Core.h` | Experimental | Planned | Not exposed | Requires callback trampoline/GIL policy. |
| ResourceManager registration | `Core.h` | Experimental | Implemented | `ExecutionSession.register_resource_manager()` registers a native `ResourceManager` backed by Python remove/transfer callbacks; positional callbacks and `with_context=True` callbacks are supported through `ResourceRemoveContext` / `ResourceTransferContext`; context objects expose the current `JITDylib` wrapper when still registered; `ResourceTracker.resource_key` and `MaterializationContext.resource_key()` expose resource-key observation for callback correlation | Add more payload only if future lazy reexports/speculation APIs need it. |
| JIT dispatch handlers | `Core.h` | Deferred | Deferred | Not exposed | Tied to EPC/remote execution and wrapper-function ABI. |
| Dump state | `Core.h` | Recommended | Implemented | `ExecutionSession.dump()` returns LLVM diagnostic text for all JITDylibs in the session | Consider structured parsing later; keep raw text for low-level fidelity. |

## JIT Target Machine Builder

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `JITTargetMachineBuilder::detectHost` | `JITTargetMachineBuilder.h` | Required | Implemented | `JITTargetMachineBuilder.detect_host()` | None. |
| `JITTargetMachineBuilder(Triple)` | `JITTargetMachineBuilder.h` | Required | Implemented | `JITTargetMachineBuilder.for_triple()` | None. |
| CPU string | `JITTargetMachineBuilder.h` | Required | Implemented | `.cpu`, `set_cpu()` | None. |
| Subtarget features | `JITTargetMachineBuilder.h` | Required | Implemented | `.features`, `set_features()`, `add_features()` | Feature validation remains LLVM target-machine creation behavior. |
| CodeGen opt level | `JITTargetMachineBuilder.h` | Required | Implemented | `set_codegen_opt_level()` | Add readable opt-level property only if useful. |
| Relocation model | `JITTargetMachineBuilder.h`, `CodeGen.h` | Required | Implemented | `.relocation_model`, `set_relocation_model()` | None. |
| Code model | `JITTargetMachineBuilder.h`, `CodeGen.h` | Required | Implemented | `.code_model`, `set_code_model()` | None. |
| Default data layout | `JITTargetMachineBuilder.h` | Required | Implemented | `.default_data_layout` | None. |
| TargetMachine creation | `JITTargetMachineBuilder.h` | Required | Implemented | `create_target_machine()` validation helper | Expose an owned TargetMachine handle only when downstream APIs need it. |
| `TargetOptions` scalar fields | `TargetOptions.h` | Required | Implemented | `TargetOptions`, `JITTargetMachineBuilder.target_options`, `set_target_options()` | None for scalar TargetOptions. |
| `TargetOptions::MCOptions` | `MCTargetOptions.h` | Required | Implemented | `MCTargetOptions`, nested `TargetOptions.mc_options` | None for scalar/list MC options. |
| `TargetOptions::BBSectionsFuncListBuf` | `TargetOptions.h` | Required | Implemented | `TargetOptions.bb_sections_func_list` text buffer | None for UTF-8 function-list content. |

## JITDylib and ResourceTracker

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `JITDylib` borrowed handle and name | `Core.h` | Required | Implemented | `lljit.orc.JITDylib.name` | None for basic use. |
| `clear` | `Core.h` | Required | Implemented | `JITDylib.clear`, facade clear paths | None. |
| Default and custom `ResourceTracker` | `Core.h` | Required | Implemented | `get_default_resource_tracker`, `create_resource_tracker`, `ResourceTracker.resource_key` via LLVM's safe `withResourceKeyDo` path | None for local tracker ownership. |
| `ResourceTracker.remove` | `Core.h` | Required | Implemented | `ResourceTracker.remove`, facade `Library.unload` | None. |
| `ResourceTracker.transferTo` | `Core.h` | Required | Implemented | `ResourceTracker.transfer_to` | None. |
| Add/remove generators | `Core.h` | Required | Implemented | current-process/dynamic-library/static-library/reexports/custom callback generator factories return removable `DefinitionGenerator` handles; `JITDylib.add_generator()` retains attached Python generator wrappers so callback trampolines remain alive while native ORC may call them; `JITDylib.remove_generator()` and `DefinitionGenerator.remove()` wrap `JITDylib::removeGenerator` | Async/suspended lookup generators are not exposed. |
| Link order set/append/replace/remove | `Core.h` | Required | Implemented | `set_link_order`, `add_to_link_order`, `replace_in_link_order`, `remove_from_link_order`, `get_link_order`; stable facade `create_library(..., link_against=...)`, `Library.set_link_order()`, and `Library.get_link_order()` cover common multi-library dependency lookup | None. |
| DFS / reverse DFS link order | `Core.h` | Recommended | Implemented | `get_dfs_link_order`, `get_reverse_dfs_link_order` return ordered JITDylib names | Add handle-returning variant only if needed. |
| `define(MaterializationUnit)` | `Core.h` | Experimental | Partial | aliases/reexports/absolute symbols, `define_lazy_absolute_symbols`, context-first `define_custom_materialization_unit`, and Python `MaterializationUnit` descriptors all enter through native `JITDylib::define`; `AliasMaterializationUnit`, `ReexportsMaterializationUnit`, `AbsoluteSymbolsMaterializationUnit`, callback-backed units, and basic IR/object layer units can be defined through `JITDylib.define_materialization_unit()` and `LLJIT.define_materialization_unit()` | Native C++ subclass handles are still missing. |
| Remove symbols | `Core.h` | Recommended | Implemented | `JITDylib.remove_symbols` with Python symbol lists and native `SymbolNameSet` conversion | Add richer batch error reporting only if LLVM exposes useful detail. |
| Dump JITDylib state | `Core.h` | Recommended | Implemented | `JITDylib.dump()` returns LLVM diagnostic text | Consider structured parsing later; keep raw text for low-level fidelity. |

## Symbol Model

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `ExecutorAddr`, `ExecutorSymbolDef` | Shared headers | Required | Implemented for lookup results and absolute-symbol defines | Python returns integer addresses plus raw/target flags in `JITEvaluatedSymbol`; single and bulk absolute-symbol define APIs accept full evaluated-symbol flags | Extend this pattern to future custom materialization and lazy reexport APIs. |
| `JITSymbolFlags` | `Core.h` | Required | Partial | Python dataclass covers exported/weak/common/absolute/callable/error/materialization-side-effects/raw/target flags, `from_raw()`, `to_raw()`, and dict serialization; single absolute symbols, absolute symbol maps, alias/reexport maps, lazy absolute materialization units, and custom callback MUs can declare raw/target flags | Extend per-symbol flags to future lazy reexport APIs where ORC supports them. |
| `SymbolMap`, `SymbolAliasMap` | `Core.h` | Required | Partial | Python type aliases, `lookup_many` result maps, bulk absolute symbol-map defines, bulk alias/reexport maps with per-alias flags, lazy absolute per-symbol flag declarations, and custom callback MU symbol maps | Need broader map coverage for lazy reexports and arbitrary IR/Object materialization APIs. |
| `SymbolLookupSet`, lookup flags | `Core.h` | Required | Implemented | `lookup_many_ex` accepts per-symbol `RequiredSymbol` / `WeaklyReferencedSymbol` flags | None for blocking lookup. |
| `JITDylibSearchOrder` | `Core.h` | Required | Implemented | explicit `list[JITDylib]` lookup, flagged search-order entries, and link-order methods | None for blocking lookup. |
| Error types (`SymbolsNotFound`, etc.) | `Core.h` | Recommended | Implemented | native error kinds classify common ORC errors and Python maps them to typed exceptions such as `SymbolNotFoundError` and `MaterializationError`; lookup failure diagnostics expose requested/found/missing symbols plus session/JITDylib dumps | Add richer native error payload extraction only if needed. |

## Modules, Object Files, and Diagnostics

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| Build/runtime metadata | LLJIT native package ABI | Recommended | Implemented | `diagnostics.build_info()` and `diagnostics.native_library_path()` report loaded package/native-library version, ABI version, LLVM version, native library path, native build type, compiler id/version, and recorded llvm-config path; `diagnostics.host_target_info()` reports host target triple, CPU, feature string, default data layout, inferred object format, and LLVM version; `diagnostics.supported_targets()` reports LLVM target names registered by the native library | Add extra compiler flags/build provenance only if release engineering needs them. |
| `ThreadSafeContext` | `ThreadSafeModule.h` | Required | Implemented | native handle and Python wrapper | None for current scope. |
| `ThreadSafeModule` | `ThreadSafeModule.h` | Required | Implemented | parse IR/bitcode, source name, consumed state | Add safe module inspection only if useful. |
| IR parsing | LLVM IRReader / bitcode headers | Required | Implemented | `parse_ir`, `parse_bitcode`, facade add IR/bitcode | None. |
| Object buffer/file loading | `LLJIT.h`, `Layer.h` | Required | Implemented | add object bytes/path through tracker-aware ownership, materialization tests | None for current scope. |
| Object inspection | LLVM Object headers | Recommended | Implemented | `inspect_object`, `inspect_object_file`, symbol/section/relocation dataclasses, and `check_object_symbols` runtime coverage reports built from object inspection | Further EH report integration can build on the same inspection data. |
| JITLink object layer request/detection | `LLJIT.h`, `ObjectLinkingLayer.h` | Required | Implemented | `LLJITBuilder.set_jit_link_enabled(True)` requests an `ObjectLinkingLayer`; `ObjectLayer.is_jitlink` verifies whether the borrowed object layer is actually an `ObjectLinkingLayer`; LinkGraph object-flag and auto-claim options are exposed; plugin capability validation covers EH frame and unwind-info registration availability | None for local JITLink object-layer request and validation. |
| Static libraries / archives | `LLJIT.h`, `ExecutionUtils.h` | Recommended | Implemented | archive path/bytes loading with real `llvm-ar` fixture tests | None for current local archive scope. |

## Generators and Runtime Integration

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `DynamicLibrarySearchGenerator::GetForCurrentProcess` | `ExecutionUtils.h` | Required | Implemented | `generator_for_current_process`, facade current-process symbols, optional Python predicate callback | None. |
| `DynamicLibrarySearchGenerator::Load` | `ExecutionUtils.h` | Required | Implemented | dynamic library generator / facade attach dynamic library, optional Python predicate callback; runtime helpers can separately check local dynamic-library loadability and required/optional exported symbols through `runtime.check_dynamic_library_symbols()` and `diagnostics.check_runtime_library()` | None for local dynamic-library generator and symbol-check workflows. |
| `ReexportsGenerator` | `Core.h` | Recommended | Implemented | `ReexportsGenerator` and `generator_for_reexports()` lazily reexport symbols from a source `JITDylib`, with source lookup flags, optional predicate callback, removable generator handles, and real lookup tests | None for synchronous local reexports. |
| Custom `DefinitionGenerator` | `Core.h` | Experimental | Partial | `CustomDefinitionGenerator`, `DefinitionGeneratorContext`, and `generator_from_callback()` expose synchronous Python callbacks for unresolved lookup sets; context exposes lookup kind, JITDylib lookup flags, required/weak symbol groups, and `to_dict()` snapshots; callbacks can return an absolute-symbol map, call `DefinitionGeneratorContext.define_absolute_symbol(s)` to register symbols without extra mangling, or return `DefinitionGeneratorContext.continue_lookup()` to let later generators or link-order entries handle the request | Suspended asynchronous lookup state handoff is not exposed. |
| `StaticLibraryDefinitionGenerator` | `ExecutionUtils.h` | Recommended | Implemented | `StaticLibraryDefinitionGenerator` and `generator_for_static_library()` expose removable archive generators for paths and bytes; `link_static_library` remains as the LLJIT helper facade | None for local static-library generators. |
| `DLLImportDefinitionGenerator` | `ExecutionUtils.h` | Deferred | Deferred | Not exposed | Windows-specific. |
| Absolute symbols | `AbsoluteSymbols.h` | Required | Implemented | single-symbol and bulk `SymbolMap`-style absolute symbol registration, tracker-aware ABI, per-symbol raw and target flags | None for current absolute-symbol scope. |
| Aliases and reexports | `Core.h`, `LazyReexports.h` | Required | Implemented for eager aliases/reexports | `define_alias`, `define_aliases`, `define_reexport`, `define_reexports` use native `SymbolAliasMap` batches with optional per-alias flags | Lazy reexports separate below. |
| C++ runtime overrides / ctor-dtor runners | `ExecutionUtils.h` | Recommended | Implemented | `LocalCXXRuntimeOverrides.enable()` exposes `__cxa_atexit` / `__dso_handle` overrides and `run_destructors()`; `CtorDtorRunner` exposes explicit constructor/destructor scanning from unconsumed `ThreadSafeModule` handles and `run()` | Higher-level automatic ctor/dtor lifecycle orchestration can be added in the stable facade if needed. |

## Layers, Compilers, Transforms, and Caches

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `IRCompileLayer` | `IRCompileLayer.h` | Experimental | Implemented basic borrowed handle | `LLJIT.ir_compile_layer` exposes the LLJIT-owned compile layer as an `IRLayer`; `IRLayer.clone_to_new_context_on_emit` can be read and set; `IRLayer.set_notify_compiled()` wraps `IRCompileLayer::setNotifyCompiled`; `IRLayer.compiler` exposes a borrowed `IRCompiler` with mangling options; `IRLayer.describe()` returns a stable `IRLayerInfo` diagnostic snapshot | Custom compiler replacement/calling remains future work. |
| `IRTransformLayer` | `IRTransformLayer.h` | Recommended | Implemented | `LLJIT.set_ir_transform`, `LLJITBuilder.set_ir_transform` textual IR bytes-in/bytes-out callback; `LLJIT.ir_transform_layer` exposes the borrowed layer handle, IRLayer clone flag, and `IRLayer.describe()` diagnostics | Full `MaterializationResponsibility` handles are not exposed to transform callbacks yet. |
| `ObjectTransformLayer` | `ObjectTransformLayer.h` | Recommended | Implemented | `LLJIT.set_object_transform`, `LLJITBuilder.set_object_transform` bytes-in/bytes-out callback; `LLJIT.object_transform_layer` exposes the borrowed object layer handle | Add richer diagnostics only if needed. |
| `ObjectLayer` | `Layer.h` | Experimental | Implemented basic borrowed handle | `LLJIT.object_linking_layer` exposes the LLJIT-owned object linking layer as a borrowed `ObjectLayer`; `ObjectLayer.is_jitlink` detects LinkGraph-backed layers; `ObjectLayer.describe()` returns a stable `ObjectLayerInfo` snapshot with plugin capabilities; basic object-layer MUs are supported separately | Add buffer-level direct layer APIs later. |
| `ObjectLinkingLayer` plugins | `ObjectLinkingLayer.h`, `EHFrameRegistrationPlugin.h`, `UnwindInfoRegistrationPlugin.h` | Experimental | Partial | `ObjectLayer.set_override_object_flags_with_responsibility_flags()` and `.set_auto_claim_responsibility_for_object_symbols()` expose stable `ObjectLinkingLayer`/`LinkGraphLinkingLayer` toggles; `ObjectLayer.plugin_capabilities()` reports whether built-in EH frame and unwind-info plugins can be created; `ObjectLayer.add_eh_frame_registration_plugin()` and `.add_unwind_info_registration_plugin()` install LLVM's built-in registration plugins and return removable `ObjectLinkingLayerPlugin` handles; `LLJITBuilder.set_pre_platform_object_linking_plugins()` installs selected built-in plugins before LLVM platform setup | Add generic/custom plugin callback wrappers and platform-specific debug/perf plugins where useful. |
| `RTDyldObjectLinkingLayer` | `RTDyldObjectLinkingLayer.h` | Deferred | Deferred | Not exposed | Project direction is LLJIT/JITLink-first. |
| `SimpleCompiler`, `ConcurrentIRCompiler` | `CompileUtils.h` | Recommended | Partial | `LLJITBuilder.set_compile_function_creator()` can request LLVM `SimpleCompiler` or `ConcurrentIRCompiler`; object cache uses the selected builder-time compile-function creator where configured; `IRCompiler` borrowed handle exposes `IRSymbolMapper::ManglingOptions` | Expose arbitrary custom compiler construction/replacement later for custom compile pipelines. |
| `ObjectCache` | `CompileUtils.h` / target machine APIs | Recommended | Implemented | `LLJITBuilder.set_object_cache` and `LLLazyJITBuilder.set_object_cache` with `get_object` and `notify_object_compiled` callbacks; eager and lazy cache reuse tests execute cached objects, with lazy reuse using `compile-whole-module` partitioning for stable cache keys | Cache callback errors cannot currently fail materialization because LLVM `ObjectCache` has no `Error` return path. |

## Materialization

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `MaterializationUnit` | `MaterializationUnit.h`, `Core.h` | Experimental | Partial | `MaterializationUnit`, `AliasMaterializationUnit`, `ReexportsMaterializationUnit`, `AbsoluteSymbolsMaterializationUnit`, `CustomMaterializationUnit`, `LazyAbsoluteSymbolsMaterializationUnit`, `BasicIRLayerMaterializationUnit`, and `BasicObjectLayerMaterializationUnit` are public Python descriptors that can be defined through `JITDylib.define_materialization_unit()` / `LLJIT.define_materialization_unit()`; descriptors expose static pre-definition metadata through `describe()` / `MaterializationUnitInfo`; direct helpers still exist for aliases, reexports, absolute symbols, `define_lazy_absolute_symbols`, context-first `define_custom_materialization_unit`, and explicit IR/object layer MUs | Arbitrary user-provided native C++ MU handles are not exposed yet. |
| `MaterializationResponsibility` | `Core.h` | Experimental | Partial | Native callback MUs use `getTargetJITDylib`, `getExecutionSession`, `getResourceTracker`, `withResourceKeyDo`, `notifyResolved`, `notifyEmitted`, `failMaterialization`, `defineMaterializing`, `replace`, `delegate`, and `addDependenciesForAll`; Python `MaterializationContext` exposes unit name, target `JITDylib` name/object, owning `ExecutionSession`, associated `ResourceTracker`, resource key, responsible/requested symbols, declared symbol flags, initializer symbol, stable symbol/requested flag query helpers, imperative absolute-symbol resolve helpers, runtime materializing-symbol declaration helpers, `defer_symbols()` for user-directed lazy replacement of unrequested symbols, `replace_absolute_symbol(s)` for explicit replacement with a native absolute-symbol MU, `delegate_absolute_symbol(s)` for synchronous delegated absolute-symbol resolution, `delegate_symbols()` for callback-scoped child `MaterializationResponsibility` handles, emitted dependency groups through `add_emitted_dependency()` / `add_emitted_dependency_for_all()`, and fail reporting for lazy/custom callbacks. Child `MaterializationResponsibility` handles expose target JITDylib name/object, owning `ExecutionSession`, associated `ResourceTracker`, resource key, responsible/requested symbols, declared/requested symbol flags, initializer symbol metadata, explicit `define_materializing`, absolute-symbol `notify_resolved`, emitted dependency groups through `add_emitted_dependency()` / `add_emitted_dependency_for_all()`, `notify_emitted`, diagnostic `fail`, and close semantics. | Arbitrary MaterializationResponsibility handles outside callback-owned child delegation are not exposed yet; fully raw replacement of arbitrary user-provided native MUs is not exposed yet. |
| `IRMaterializationUnit` | `Layer.h` | Experimental | Implemented through IR layer helper | `JITDylib.define_ir_materialization_unit()` and `BasicIRLayerMaterializationUnit` descriptors consume a `ThreadSafeModule`, construct a native `BasicIRLayerMaterializationUnit`, and define it through `JITDylib::define` with tracker ownership | Raw native subclass handles are still not exposed. |
| `BasicIRLayerMaterializationUnit` | `Layer.h` | Experimental | Implemented | Native `lljit_jitdylib_define_basic_ir_materialization_unit` uses LLJIT's `IRCompileLayer` and its `IRSymbolMapper::ManglingOptions`; Python descriptor form is public | Add deeper borrowed IR layer handles only if users need direct layer mutation. |
| `BasicObjectLayerMaterializationUnit` | `Layer.h` | Experimental | Implemented | Native `lljit_jitdylib_define_basic_object_materialization_unit` and path variant use LLJIT's object linking layer and LLVM's default object interface builder; Python descriptor form is public for bytes/path inputs | Add deeper borrowed object layer handles only if users need direct layer mutation. |
| Materialization errors | `Core.h` | Recommended | Implemented | common materialization errors are classified natively and mapped to `MaterializationError` | Add structured symbol payloads only if needed. |

## Lazy JIT and Indirection

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `LLLazyJIT` | `LLJIT.h` | Experimental | Partial | `lljit.orc.LLLazyJIT` and top-level `lljit.LLLazyJIT` wrap a real LLVM `LLLazyJIT` while reusing the existing `LLJIT` lifecycle, JITDylib, lookup, and layer surfaces; lazy engines can be created with LLVM's built-in `compileRequested` or `compileWholeModule` IR partition policies; local call-through/stubs managers and lazy reexports are exposed as explicit low-level objects | Builder-level injection hooks and runtime partition callbacks are not exposed yet. |
| `LLLazyJITBuilder` | `LLJIT.h` | Experimental | Partial | `lljit.orc.LLLazyJITBuilder` and top-level `lljit.LLLazyJITBuilder` create a real LLVM `LLLazyJIT` with the shared LLJIT builder options where applicable; `set_lazy_compile_failure_addr()` exposes LLVM's lazy compile failure address option; `set_lazy_partition_function()` selects `default`, `compile-requested`, or `compile-whole-module`; `set_object_cache()` supports lazy compile object-cache callbacks | Builder-level custom lazy call-through manager/stubs manager injection and arbitrary partition callback controls are not exposed yet. |
| `addLazyIRModule` | `LLJIT.h` | Experimental | Implemented basic | `LLLazyJIT.add_lazy_ir()` parses textual LLVM IR into the lazy path; `LLLazyJIT.add_lazy_bitcode()` parses LLVM bitcode into the lazy path; `LLLazyJIT.add_lazy_ir_module()` consumes a `ThreadSafeModule` through LLVM `addLazyIRModule`; lookup tests execute lazily added IR and bitcode functions | Add direct resource-tracker/lazy partition controls only if LLVM exposes safe ownership hooks. |
| `LazyReexportsMaterializationUnit` | `LazyReexports.h` | Experimental | Implemented basic | `JITDylib.define_lazy_reexports()` defines LLVM lazy reexports from a source `JITDylib` using `LocalLazyCallThroughManager` and `LocalIndirectStubsManager`; `LazyReexportsMaterializationUnit` provides descriptor-style definition through `define_materialization_unit()`; tests lookup callable lazy reexport stubs, call through to native source symbols, and remove tracker-owned lazy reexports | `LazyReexportsManager`, ORC-runtime reentry trampoline emission, listeners, remote/EPC reentry, and advanced lazy reexport resource observation are not exposed yet. |
| `LazyCallThroughManager` | `LazyReexports.h` | Experimental | Partial | `LLLazyJITBuilder.set_lazy_compile_failure_addr()` exposes the failure-target address used by the default lazy call-through path; `lljit.orc.LocalLazyCallThroughManager` and top-level `lljit.LocalLazyCallThroughManager` wrap LLVM's local lazy call-through manager for an existing `LLJIT` execution session; users can request call-through trampolines for `JITDylib` symbols, observe the last resolved target address, and attach Python notify-resolved callbacks; tests execute a trampoline into a native callable symbol and assert the notify callback receives the resolved address | Builder-level custom manager injection and remote/EPC call-through managers are not exposed yet. |
| `IndirectStubsManager` | `IndirectionUtils.h` | Experimental | Partial | `lljit.orc.LocalIndirectStubsManager` and top-level `lljit.LocalIndirectStubsManager` wrap LLVM's local indirect stubs manager builder; users can create one or many stubs, find callable stub symbols, find implementation-pointer symbols, update pointers, and execute/update native callable stubs in tests | EPC/remote stubs managers and direct redirectable materialization integration are not exposed yet. |
| Speculation APIs | `Speculation.h` | Deferred | Deferred | Not exposed | After lazy JIT is functional. |

## Platform, EH, and Remote Execution

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| MachO / ELFNix platform setup | `MachOPlatform.h`, `ELFNixPlatform.h`, `LLJIT.h` | Recommended | Planned | Not exposed | Needed for robust platform initialization and EH runtime integration. |
| EH frame registration plugins | `EHFrameRegistrationPlugin.h`, `UnwindInfoRegistrationPlugin.h` | Required for Cy EH | Partial | `ObjectLayer.plugin_capabilities()` reports built-in EH frame and unwind-info plugin availability without installing plugins; `ObjectLayer.add_eh_frame_registration_plugin()` and `.add_unwind_info_registration_plugin()` install LLVM's in-process EH/unwind registration plugins with removable handles; `LLJITBuilder.set_pre_platform_object_linking_plugins()` can install EH frame / unwind-info registration plugins before platform setup; `diagnostics.probe_eh()` runs real JITLink-backed native C++ throw-through-JIT probes for JIT `invoke` / `landingpad` catch, nested JIT-to-JIT unwind into an outer JIT landingpad, cleanup landingpad + `resume`, JIT catch-all + `__cxa_rethrow`, and uncaught exception capture by native safe-entry; `explain_eh_capabilities()` and `diagnostics.require_eh()` expose validated probe evidence while the raw engine capability report remains conservative | Broaden into reusable runtime fixture, Cy-like runtime object cases, and platform-specific registration checks. |
| `ObjectLinkingLayer` plugin hooks | `ObjectLinkingLayer.h`, `LinkGraphLinkingLayer.h` | Experimental | Partial | Named plugin handles are supported for LLVM's `EHFrameRegistrationPlugin` and `UnwindInfoRegistrationPlugin`; plugin removal is safe through `ObjectLinkingLayerPlugin.remove()` | Generic Python/C callback plugins still require LinkGraph, PassConfiguration, and MaterializationResponsibility wrapper design. |
| Executor process control | `ExecutorProcessControl.h`, `SelfExecutorProcessControl.h` | Deferred | Deferred | Not exposed | Remote/EPC support is outside early local package scope. |
| EPC dynamic library and memory access helpers | EPC headers | Deferred | Deferred | Not exposed | Track for future remote execution support. |
| Windows COFF / SEH platform support | COFF headers | Deferred | Deferred | Not exposed | Requires Windows-specific validation and CI. |

## Current Required Gaps

The following items block a future "low-level complete for LLVM 22" claim:

1. Complete materialization unit / responsibility wrappers for custom program representations.
2. Broader EH validation with Cy-like runtime objects and JITLink/platform registration proof for Cy throw-through-JIT behavior.

## Recommended Next Implementation Order

1. Expand materialization unit / responsibility APIs.
2. Broaden EH validation probes and add JITLink plugin capability reporting.
3. Expand lazy JIT with ORC-runtime lazy reexports manager, remote/EPC call-through/stubs managers, and builder-level injection hooks.
