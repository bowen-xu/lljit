# LLVM 22 ORC / LLJIT API Coverage

This file maps the public `lljit` design to LLVM 22.1.3 ORC / LLJIT headers.
It is the coverage ledger required by `.codex/design.md` before this package can
claim low-level ORC / LLJIT completeness for an LLVM major line.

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
| `LLJITBuilder` | `LLJIT.h` | Required | Partial | `lljit.orc.LLJITBuilder`; native engine options; JITTargetMachineBuilder; object cache compile creator; JITLink object layer toggle; compile-thread and concurrent-compilation settings | Missing platform setup hooks, custom compile-function creator, dispatcher options, object linking layer creator beyond JITLink toggle. |
| Target triple and data layout | `LLJIT.h` | Required | Implemented | `LLJIT.data_layout`, facade properties, native target triple/data layout | None for basic use. |
| Main `JITDylib` | `LLJIT.h` | Required | Implemented | `LLJIT.main_jit_dylib`, facade main library | None for basic use. |
| Named `JITDylib` create/get | `LLJIT.h`, `Core.h` | Required | Implemented | `create_jit_dylib`, `get_jit_dylib_by_name`, facade library registry | Add explicit remove-JITDylib support if exposed safely. |
| ProcessSymbols / Platform JITDylibs | `LLJIT.h` | Recommended | Implemented | `LLJIT.process_symbols_jit_dylib` and `LLJIT.platform_jit_dylib` return borrowed `JITDylib` handles | Add stronger platform-runtime fixtures if future PlatformSupport setup changes semantics. |
| `loadPlatformDynamicLibrary` | `LLJIT.h` | Recommended | Partial | `LLJIT.load_platform_dynamic_library()` wraps LLVM `loadPlatformDynamicLibrary` and returns a borrowed `JITDylib`; missing-path error path is tested | Add a success-path fixture once platform support setup is implemented. |
| `linkStaticLibraryInto` | `LLJIT.h` | Recommended | Implemented | `LLJIT.link_static_library`, `Library.link_static_library`, low-level `LLJIT.link_static_library` for paths and bytes | Generator removal semantics still depend on future remove-generator API. |
| `addIRModule` | `LLJIT.h` | Required | Implemented | `add_ir_module`, facade `add_ir`, tracker-aware native C ABI | None for current scope. |
| `addObjectFile` | `LLJIT.h` | Required | Implemented | object bytes and object-file path support through tracker-aware `JITDylib` ABI | None for current scope. |
| `lookup`, `lookupLinkerMangled` | `LLJIT.h`, `Core.h` | Required | Implemented | single-JITDylib and explicit search-order lookup; `mangle` flag; `lookup_many_ex` covers lookup kind, required state, per-symbol flags, and per-JITDylib flags | None for blocking lookup. |
| Initializers / deinitializers | `LLJIT.h` | Recommended | Partial | `LLJIT.has_platform_support`, `LLJIT.initialize()`, `LLJIT.deinitialize()`, and JITDylib proxy methods guard against missing PlatformSupport and call LLVM initialize/deinitialize when available | Platform setup and robust static ctor/dtor runtime fixtures are still needed. |
| PlatformSupport | `LLJIT.h` | Experimental | Planned | Not exposed | Requires native callback ownership design. |
| Access layer objects | `LLJIT.h` | Experimental | Implemented basic borrowed handles | `LLJIT.ir_compile_layer`, `.ir_transform_layer`, `.object_transform_layer`, and `.object_linking_layer` return borrowed layer wrappers with ownership tied to the engine; `ObjectLayer.is_jitlink` identifies LinkGraph-backed object layers | Add deeper layer-specific mutation and diagnostics only where useful. |

## ExecutionSession

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| Borrowed session from `LLJIT` | `Core.h`, `LLJIT.h` | Required | Implemented | `LLJIT.execution_session`, native borrowed handle | Session lifetime remains owned by `LLJIT`, as intended. |
| Target triple / page size | `Core.h` | Required | Implemented | `ExecutionSession.target_triple`, `.page_size` | None. |
| Symbol string pool / `intern` | `Core.h`, `SymbolStringPool.h` | Required | Implemented | `ExecutionSession.intern`, `.symbol_pool_empty` | Add explicit symbol-string wrapper only if needed by future APIs. |
| Error reporting | `Core.h` | Required | Implemented | `ExecutionSession.report_error` | Consider native error sink hooks for tests/diagnostics. |
| `getJITDylibByName`, `createJITDylib` | `Core.h` | Required | Implemented through `LLJIT`; session lookup also exposed | `LLJIT.create_jit_dylib`, `LLJIT.get_jit_dylib_by_name`, `ExecutionSession.get_jit_dylib_by_name` | Direct session-level `createJITDylib` can be added as an alias later. |
| `createBareJITDylib` | `Core.h` | Recommended | Implemented | `ExecutionSession.create_bare_jit_dylib()` returns a normal borrowed `JITDylib` wrapper | Bare JITDylibs intentionally skip platform setup, matching LLVM semantics. |
| `removeJITDylib(s)` | `Core.h` | Recommended | Implemented | `ExecutionSession.remove_jit_dylib(s)` and `LLJIT.remove_jit_dylib(s)` wrap single and ordered batch JITDylib removal and mark known Python borrowed handles closed | None for local JITDylib removal. |
| Blocking lookup variants | `Core.h` | Required | Implemented | single symbol, multi-symbol, explicit search order, `lookup_many_ex` with lookup kind, required symbol state, per-symbol flags, and per-JITDylib flags | Async callbacks remain separate experimental work. |
| `lookupFlags` | `Core.h` | Required | Implemented | `LLJIT.lookup_flags` supports lookup kind, per-symbol flags, and per-JITDylib flags without forcing materialization | None for blocking flag lookup. |
| Asynchronous lookup callbacks | `Core.h` | Experimental | Planned | Not exposed | Requires callback trampoline/GIL policy. |
| ResourceManager registration | `Core.h` | Experimental | Partial | `ExecutionSession.register_resource_manager()` registers a native `ResourceManager` backed by Python remove/transfer callbacks; `ResourceTracker.resource_key` and `MaterializationContext.resource_key()` expose resource-key observation for callback correlation | Add richer callback context only if future lazy reexports/speculation/resource tracking extensions need live `JITDylib` wrappers. |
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
| Add/remove generators | `Core.h` | Required | Implemented | current-process/dynamic-library generator factories return removable `DefinitionGenerator` handles; `JITDylib.remove_generator()` and `DefinitionGenerator.remove()` wrap `JITDylib::removeGenerator` | None for dynamic-library generators. |
| Link order set/append/replace/remove | `Core.h` | Required | Implemented | `set_link_order`, `add_to_link_order`, `replace_in_link_order`, `remove_from_link_order`, `get_link_order` | None. |
| DFS / reverse DFS link order | `Core.h` | Recommended | Implemented | `get_dfs_link_order`, `get_reverse_dfs_link_order` return ordered JITDylib names | Add handle-returning variant only if needed. |
| `define(MaterializationUnit)` | `Core.h` | Experimental | Partial | aliases/reexports/absolute symbols, `define_lazy_absolute_symbols`, and context-first `define_custom_materialization_unit` callback MUs all enter through native `JITDylib::define` | Arbitrary IR/Object layer materialization units and public C++ subclass handles are still missing. |
| Remove symbols | `Core.h` | Recommended | Implemented | `JITDylib.remove_symbols` with Python symbol lists and native `SymbolNameSet` conversion | Add richer batch error reporting only if LLVM exposes useful detail. |
| Dump JITDylib state | `Core.h` | Recommended | Implemented | `JITDylib.dump()` returns LLVM diagnostic text | Consider structured parsing later; keep raw text for low-level fidelity. |

## Symbol Model

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `ExecutorAddr`, `ExecutorSymbolDef` | Shared headers | Required | Implemented for lookup results and absolute-symbol defines | Python returns integer addresses plus raw/target flags in `JITEvaluatedSymbol`; single and bulk absolute-symbol define APIs accept full evaluated-symbol flags | Extend this pattern to future custom materialization and lazy reexport APIs. |
| `JITSymbolFlags` | `Core.h` | Required | Partial | Python dataclass covers exported/weak/common/absolute/callable/error/materialization-side-effects/raw/target flags; single absolute symbols, absolute symbol maps, alias/reexport maps, lazy absolute materialization units, and custom callback MUs can declare raw/target flags | Extend per-symbol flags to future lazy reexport APIs where ORC supports them. |
| `SymbolMap`, `SymbolAliasMap` | `Core.h` | Required | Partial | Python type aliases, `lookup_many` result maps, bulk absolute symbol-map defines, bulk alias/reexport maps with per-alias flags, lazy absolute per-symbol flag declarations, and custom callback MU symbol maps | Need broader map coverage for lazy reexports and arbitrary IR/Object materialization APIs. |
| `SymbolLookupSet`, lookup flags | `Core.h` | Required | Implemented | `lookup_many_ex` accepts per-symbol `RequiredSymbol` / `WeaklyReferencedSymbol` flags | None for blocking lookup. |
| `JITDylibSearchOrder` | `Core.h` | Required | Implemented | explicit `list[JITDylib]` lookup, flagged search-order entries, and link-order methods | None for blocking lookup. |
| Error types (`SymbolsNotFound`, etc.) | `Core.h` | Recommended | Implemented | native error kinds classify common ORC errors and Python maps them to typed exceptions such as `SymbolNotFoundError` and `MaterializationError` | Add richer payload extraction only if needed. |

## Modules, Object Files, and Diagnostics

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `ThreadSafeContext` | `ThreadSafeModule.h` | Required | Implemented | native handle and Python wrapper | None for current scope. |
| `ThreadSafeModule` | `ThreadSafeModule.h` | Required | Implemented | parse IR/bitcode, source name, consumed state | Add safe module inspection only if useful. |
| IR parsing | LLVM IRReader / bitcode headers | Required | Implemented | `parse_ir`, `parse_bitcode`, facade add IR/bitcode | None. |
| Object buffer/file loading | `LLJIT.h`, `Layer.h` | Required | Implemented | add object bytes/path through tracker-aware ownership, materialization tests | None for current scope. |
| Object inspection | LLVM Object headers | Recommended | Implemented | `inspect_object`, `inspect_object_file`, symbol/section/relocation dataclasses | Integrate with runtime symbol checks and EH reports. |
| JITLink object layer toggle | `LLJIT.h`, `ObjectLinkingLayer.h` | Required | Partial | `use_jitlink` option; `ObjectLayer.is_jitlink` verifies whether the borrowed object layer is an `ObjectLinkingLayer`; LinkGraph object-flag and auto-claim options are exposed | Need plugin/EH frame capability validation. |
| Static libraries / archives | `LLJIT.h`, `ExecutionUtils.h` | Recommended | Implemented | archive path/bytes loading with real `llvm-ar` fixture tests | None for current local archive scope. |

## Generators and Runtime Integration

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `DynamicLibrarySearchGenerator::GetForCurrentProcess` | `ExecutionUtils.h` | Required | Implemented | `generator_for_current_process`, facade current-process symbols, optional Python predicate callback | None. |
| `DynamicLibrarySearchGenerator::Load` | `ExecutionUtils.h` | Required | Implemented | dynamic library generator / facade attach dynamic library, optional Python predicate callback | None. |
| `StaticLibraryDefinitionGenerator` | `ExecutionUtils.h` | Recommended | Implemented through LLJIT helper | `link_static_library` uses `LLJIT::linkStaticLibraryInto` | Direct generator object wrapper only if users need generator lifecycle control. |
| `DLLImportDefinitionGenerator` | `ExecutionUtils.h` | Deferred | Deferred | Not exposed | Windows-specific. |
| Absolute symbols | `AbsoluteSymbols.h` | Required | Implemented | single-symbol and bulk `SymbolMap`-style absolute symbol registration, tracker-aware ABI, per-symbol raw and target flags | None for current absolute-symbol scope. |
| Aliases and reexports | `Core.h`, `LazyReexports.h` | Required | Implemented for eager aliases/reexports | `define_alias`, `define_aliases`, `define_reexport`, `define_reexports` use native `SymbolAliasMap` batches with optional per-alias flags | Lazy reexports separate below. |
| C++ runtime overrides / ctor-dtor runners | `ExecutionUtils.h` | Recommended | Implemented | `LocalCXXRuntimeOverrides.enable()` exposes `__cxa_atexit` / `__dso_handle` overrides and `run_destructors()`; `CtorDtorRunner` exposes explicit constructor/destructor scanning from unconsumed `ThreadSafeModule` handles and `run()` | Higher-level automatic ctor/dtor lifecycle orchestration can be added in the stable facade if needed. |

## Layers, Compilers, Transforms, and Caches

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `IRCompileLayer` | `IRCompileLayer.h` | Experimental | Implemented basic borrowed handle | `LLJIT.ir_compile_layer` exposes the LLJIT-owned compile layer as an `IRLayer`; `IRLayer.clone_to_new_context_on_emit` can be read and set; `IRLayer.set_notify_compiled()` wraps `IRCompileLayer::setNotifyCompiled`; `IRLayer.compiler` exposes a borrowed `IRCompiler` with mangling options | Custom compiler replacement/calling remains future work. |
| `IRTransformLayer` | `IRTransformLayer.h` | Recommended | Implemented | `LLJIT.set_ir_transform`, `LLJITBuilder.set_ir_transform` textual IR bytes-in/bytes-out callback; `LLJIT.ir_transform_layer` exposes the borrowed layer handle and IRLayer clone flag | Full `MaterializationResponsibility` handles are not exposed to transform callbacks yet. |
| `ObjectTransformLayer` | `ObjectTransformLayer.h` | Recommended | Implemented | `LLJIT.set_object_transform`, `LLJITBuilder.set_object_transform` bytes-in/bytes-out callback; `LLJIT.object_transform_layer` exposes the borrowed object layer handle | Add richer diagnostics only if needed. |
| `ObjectLayer` | `Layer.h` | Experimental | Implemented basic borrowed handle | `LLJIT.object_linking_layer` exposes the LLJIT-owned object linking layer as a borrowed `ObjectLayer`; `ObjectLayer.is_jitlink` detects LinkGraph-backed layers; basic object-layer MUs are supported separately | Add diagnostics/buffer-level direct layer APIs later. |
| `ObjectLinkingLayer` plugins | `ObjectLinkingLayer.h`, `EHFrameRegistrationPlugin.h`, `UnwindInfoRegistrationPlugin.h` | Experimental | Partial | `ObjectLayer.set_override_object_flags_with_responsibility_flags()` and `.set_auto_claim_responsibility_for_object_symbols()` expose stable `ObjectLinkingLayer`/`LinkGraphLinkingLayer` toggles; `ObjectLayer.add_eh_frame_registration_plugin()` and `.add_unwind_info_registration_plugin()` install LLVM's built-in registration plugins and return removable `ObjectLinkingLayerPlugin` handles | Add generic/custom plugin callback wrappers and platform-specific debug/perf plugins where useful. |
| `RTDyldObjectLinkingLayer` | `RTDyldObjectLinkingLayer.h` | Deferred | Deferred | Not exposed | Project direction is LLJIT/JITLink-first. |
| `SimpleCompiler`, `ConcurrentIRCompiler` | `CompileUtils.h` | Recommended | Partial | Object cache uses `ConcurrentIRCompiler` through a builder-time compile-function creator; `IRCompiler` borrowed handle exposes `IRSymbolMapper::ManglingOptions` | Expose custom compiler construction/replacement later for custom compile pipelines. |
| `ObjectCache` | `CompileUtils.h` / target machine APIs | Recommended | Implemented | `LLJITBuilder.set_object_cache` with `get_object` and `notify_object_compiled` callbacks | Cache callback errors cannot currently fail materialization because LLVM `ObjectCache` has no `Error` return path. |

## Materialization

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `MaterializationUnit` | `MaterializationUnit.h`, `Core.h` | Experimental | Partial | `JITDylib.define_lazy_absolute_symbols` and `JITDylib.define_custom_materialization_unit` create native callback MUs with Python materialize/discard ownership, per-symbol `JITSymbolFlags`, optional initializer symbol metadata, requested-only replacement, runtime-added symbols, and `MaterializationContext` control; `JITDylib.define_ir_materialization_unit` and `JITDylib.define_object_materialization_unit` define IR/object inputs via LLVM's basic layer MUs | Arbitrary user-provided C++ MU handles are not exposed yet. |
| `MaterializationResponsibility` | `Core.h` | Experimental | Partial | Native callback MUs use `getTargetJITDylib`, `getExecutionSession`, `getResourceTracker`, `withResourceKeyDo`, `notifyResolved`, `notifyEmitted`, `failMaterialization`, `defineMaterializing`, `replace`, and `delegate`; Python `MaterializationContext` exposes unit name, target `JITDylib` name/object, owning `ExecutionSession`, associated `ResourceTracker`, resource key, responsible/requested symbols, declared symbol flags, initializer symbol, stable symbol/requested flag query helpers, imperative absolute-symbol resolve helpers, runtime materializing-symbol declaration helpers, `defer_symbols()` for user-directed `replace` of unrequested symbols, `delegate_absolute_symbol(s)` for synchronous delegated absolute-symbol resolution, emitted dependency groups, and fail reporting for lazy/custom callbacks | Public MR handles are not exposed yet; replace and delegate are currently exposed only as safe callback-MU operations rather than arbitrary MaterializationUnit / child-responsibility handles. |
| `IRMaterializationUnit` | `Layer.h` | Experimental | Implemented through IR layer helper | `JITDylib.define_ir_materialization_unit()` consumes a `ThreadSafeModule`, constructs a native `BasicIRLayerMaterializationUnit`, and defines it through `JITDylib::define` with tracker ownership | Raw subclass handles are still not exposed. |
| `BasicIRLayerMaterializationUnit` | `Layer.h` | Experimental | Implemented | Native `lljit_jitdylib_define_basic_ir_materialization_unit` uses LLJIT's `IRCompileLayer` and its `IRSymbolMapper::ManglingOptions` | Add borrowed IR layer handles only if users need direct layer mutation. |
| `BasicObjectLayerMaterializationUnit` | `Layer.h` | Experimental | Implemented | Native `lljit_jitdylib_define_basic_object_materialization_unit` and path variant use LLJIT's object linking layer and LLVM's default object interface builder | Add borrowed object layer handles only if users need direct layer mutation. |
| Materialization errors | `Core.h` | Recommended | Implemented | common materialization errors are classified natively and mapped to `MaterializationError` | Add structured symbol payloads only if needed. |

## Lazy JIT and Indirection

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| `LLLazyJIT` | `LLJIT.h` | Experimental | Planned | Not exposed | Design says sibling API, not implicit LLJIT behavior. |
| `LLLazyJITBuilder` | `LLJIT.h` | Experimental | Planned | Not exposed | Add after core LLJIT and materialization surfaces are stable. |
| `addLazyIRModule` | `LLJIT.h` | Experimental | Planned | Not exposed | Requires lazy call-through manager. |
| `LazyReexportsMaterializationUnit` | `LazyReexports.h` | Experimental | Planned | Not exposed | Needs indirect stubs/call-through manager wrappers. |
| `LazyCallThroughManager` | `LazyReexports.h` | Experimental | Planned | Not exposed | Requires executor address/callback policy. |
| `IndirectStubsManager` | `IndirectionUtils.h` | Experimental | Planned | Not exposed | Needed for lazy call stubs. |
| Speculation APIs | `Speculation.h` | Deferred | Deferred | Not exposed | After lazy JIT is functional. |

## Platform, EH, and Remote Execution

| LLVM 22 API | Header | Level | Current State | lljit API / Evidence | Gap / Next Step |
| --- | --- | --- | --- | --- | --- |
| MachO / ELFNix platform setup | `MachOPlatform.h`, `ELFNixPlatform.h`, `LLJIT.h` | Recommended | Planned | Not exposed | Needed for robust platform initialization and EH runtime integration. |
| EH frame registration plugins | `EHFrameRegistrationPlugin.h`, `UnwindInfoRegistrationPlugin.h` | Required for Cy EH | Partial | `ObjectLayer.add_eh_frame_registration_plugin()` and `.add_unwind_info_registration_plugin()` install LLVM's in-process EH/unwind registration plugins with removable handles; `diagnostics.probe_eh()` runs real JITLink-backed native C++ throw-through-JIT probes for JIT `invoke` / `landingpad` catch, cleanup landingpad + `resume`, JIT catch-all + `__cxa_rethrow`, and uncaught exception capture by native safe-entry; `explain_eh_capabilities()` and `diagnostics.require_eh()` expose validated probe evidence while the raw engine capability report remains conservative | Broaden into reusable runtime fixture, nested/Cy-like runtime cases, and platform-specific registration checks. |
| `ObjectLinkingLayer` plugin hooks | `ObjectLinkingLayer.h`, `LinkGraphLinkingLayer.h` | Experimental | Partial | Named plugin handles are supported for LLVM's `EHFrameRegistrationPlugin` and `UnwindInfoRegistrationPlugin`; plugin removal is safe through `ObjectLinkingLayerPlugin.remove()` | Generic Python/C callback plugins still require LinkGraph, PassConfiguration, and MaterializationResponsibility wrapper design. |
| Executor process control | `ExecutorProcessControl.h`, `SelfExecutorProcessControl.h` | Deferred | Deferred | Not exposed | Remote/EPC support is outside early local package scope. |
| EPC dynamic library and memory access helpers | EPC headers | Deferred | Deferred | Not exposed | Track for future remote execution support. |
| Windows COFF / SEH platform support | COFF headers | Deferred | Deferred | Not exposed | Requires Windows-specific validation and CI. |

## Current Required Gaps

The following items block a future "low-level complete for LLVM 22" claim:

1. Complete materialization unit / responsibility wrappers for custom program representations.
2. Broader EH validation and JITLink/platform registration proof for Cy throw-through-JIT behavior.

## Recommended Next Implementation Order

1. Expand materialization unit / responsibility APIs.
2. Broaden EH validation probes and add JITLink plugin capability reporting.
3. Add lazy JIT as a sibling `lljit.orc.lazy` or `LLLazyJIT` API.
