# Native C API Refactor Plan

This plan records the completed `src/native/c_api.cpp` split. The goal was to
avoid piecemeal extraction by collecting entry points, dependency shape, target
files, and verification gates before splitting by coherent blocks in one batch.

## Current State

The monolithic `src/native/c_api.cpp` split has been completed. The exported C
ABI implementations now live in feature-specific translation units, and the
empty compatibility translation unit has been removed from the build.

The current native source layout is:

```text
src/native/
  c_api.h                       public C ABI only
  c_api_internal.h              shared internal structs and helper declarations

  native_common.cpp             error conversion, text checks, JSON/string/bytes helpers
  llvm_module_utils.cpp         parse/verify/print/PassBuilder/target-machine helpers
  symbol_utils.cpp              symbol flags, mangling, alias maps, JSON symbol helpers
  orc_common.cpp                shared ORC handle/resource/module/link-order helpers

  build_info_api.cpp            package/native/LLVM metadata and default target queries
  error_api.cpp                 public error/string-result/transform-output lifetimes
  safe_entry_api.cpp            `lljit_call_*_catching` safe-entry wrappers
  object_inspection_api.cpp     object-file and object-bytes diagnostics
  final_artifact_api.cpp        static archive, executable, and shared-library artifact APIs
  cy_support_runtime_api.cpp    embedded Cy support-runtime symbol table and metadata
  eh_test_api.cpp               test/probe-only EH runtime symbol addresses

  engine_core_api.cpp           engine creation/options/platform/lifecycle
  execution_session_api.cpp     ExecutionSession and resource-manager callbacks
  indirection_api.cpp           local indirect stubs and lazy call-through
  ir_transform_api.cpp          IR verify/optimize/link/object emission
  jitdylib_api.cpp              JITDylib symbols, generators, lookup, reexports
  jtmb_runtime_api.cpp          JITTargetMachineBuilder, mangling, C++ runtime, ctor/dtor
  layer_api.cpp                 IR/object layer APIs and object-linking plugins
  materialization_api.cpp       MaterializationResponsibility and custom/lazy MU APIs
  thread_safe_module_api.cpp    ThreadSafeContext/Module parse/add/lifetime APIs
  cy_ir_api.cpp                 Cy-specific native LLVM IR producer handles
```

Current approximate line counts after the split:

| File | Lines | Notes |
|---|---:|---|
| `cy_ir_api.cpp` | 2623 | Cy-specific native IR producer surface; still the largest intentionally domain-specific file. |
| `jitdylib_api.cpp` | 1929 | JITDylib symbols/generators/lookup/reexports and engine convenience wrappers. |
| `materialization_api.cpp` | 1625 | Custom/lazy materialization units and callback result/responsibility APIs. |
| `engine_core_api.cpp` | 1020 | Engine construction, target options, object cache, builder configuration. |
| `orc_common.cpp` | 632 | Shared ORC helper boundary used by split files. |
| `layer_api.cpp` | 592 | IR/object layer and object-linking plugin APIs. |
| `jtmb_runtime_api.cpp` | 525 | JTMB, mangle/interner, C++ runtime override, ctor/dtor runner APIs. |
| `execution_session_api.cpp` | 475 | ExecutionSession and ResourceManager APIs. |

The split was performed by first inventorying function entries and dependency
shape, then moving 282 top-level definitions in one batch. The resulting native
library rebuilt cleanly after fixing the expected internal-helper boundaries.

## Remaining Refactor Notes

This milestone completes the `c_api.cpp` split, but there are still follow-up
cleanup opportunities:

- Narrow include lists in the newly split translation units. The first full
  split intentionally used broad include preludes to keep the mechanical move
  focused on ownership and linkage boundaries.
- Consider further splitting `cy_ir_api.cpp`, `jitdylib_api.cpp`, and
  `materialization_api.cpp` if future work makes those files hard to navigate.
- Keep `c_api_internal.h` internal-only. Do not move private declarations into
  public `c_api.h` unless they are part of the stable exported ABI.
- Preserve callback keepalive ordering: Python callback wrappers must outlive
  any native ORC object that can call them.

## Verification Matrix

Run this after future native API refactors:

```bash
cd /Users/bowenxu/Codes/cy-lang/lljit
python setup.py build_ext --inplace
PYTHONPATH=src .venv/bin/python -m unittest \
  tests.test_backend \
  tests.test_diagnostics \
  tests.test_facade \
  tests.test_materialization \
  tests.test_smoke \
  tests.test_runtime

cd /Users/bowenxu/Codes/cy-lang
python -m unittest \
  tests.unit.test_native_ir_provider \
  tests.unit.test_codegen_ir_factory \
  tests.unit.test_cy_lljit_backend_audit \
  tests.integration.test_lljit_backend_integration.CyLLJITBackendIntegrationTests.test_lljit_backend_executes_repository_fibonacci
./cy lljit-status --enforce-complete
./cy run fibonacci.cy
git diff --check HEAD
git -C lljit diff --check HEAD
```

## Guardrails

- Do not expose private helper declarations in public `c_api.h`.
- Do not duplicate error/string/bytes ownership helpers.
- Do not change exported C ABI signatures during the split unless there is a
  separate behavior fix with tests.
- Keep opaque-handle ownership comments next to the handle structs or the file
  that owns them.
- Preserve callback keepalive ordering: Python callback wrappers must outlive
  any native ORC object that can call them.
- Prefer compile errors over weak forward declarations. If a file needs access
  to a private struct, move that struct to an internal header intentionally.
