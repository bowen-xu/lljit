# Cy Native IR Producer Completion Plan

This plan covers the Cy-specific native IR construction layer in `lljit`.
It is a follow-up to `lljit/.codex/cy-lang-lljit-design.md`, not a revival of
the deprecated public "complete ORC binding" goal.

The target is to make the current Python `cyc.codegen` pipeline work against a
native LLVM-backed producer during the transition period. The long-term C++
compiler should use LLVM's official C++ APIs directly (`llvm::IRBuilder<>`,
`llvm::Module`, `llvm::Function`, verifier, and pass infrastructure), so this
plan must avoid building a large general-purpose Python clone of LLVM IRBuilder.

## Scope

In scope:

- Cy-specific native IR construction C API in `lljit`.
- Python wrapper compatibility needed by `cyc.codegen.native_ir_provider`.
- Opaque-pointer metadata tracking required by existing Cy codegen assumptions.
- Typed-pointer compatibility semantics for GEP/load/store/bitcast.
- Aggregate and function metadata introspection used by current emitters.
- Tests proving native producer behavior across Cy integration surfaces.

Out of scope:

- Full public ORC/LLJIT API coverage.
- A general `lljit.ir` replacement for `llvmlite.ir`.
- Long-term Python-level LLVM IRBuilder abstractions.
- Reworking Cy language semantics while fixing producer compatibility.

## Current Problem

LLVM opaque pointers make pointer values print and type-check as `ptr`. The old
`llvmlite.ir` producer preserved typed-pointer information implicitly, so Cy
codegen could ask questions such as:

- What does this pointer point to?
- What are this struct or array's elements?
- What is this function pointer's signature?
- What pointee type should GEP use?

The native producer must carry this metadata explicitly. Without it, class,
array, variant, vref, and callable paths can fail with missing GEP metadata,
invalid pointer-to-aggregate bitcasts, or missing `.elements` / function
signature information.

This does not mean `cy-lang-lljit-design.md` is "incomplete" at the architecture
level. The design deliberately says that `lljit` is no longer a complete public
ORC binding. The remaining work here is narrower: make the Cy-specific native IR
producer good enough for the current Python `cyc.codegen` transition layer.

## Work Breakdown Summary

| Area | Where it lives | Why Cy needs it | Done when |
| --- | --- | --- | --- |
| Cy native IR construction C API | `lljit/src/native/cy_ir_api.cpp`, `c_api.h` | Python codegen needs a small native LLVM producer until the compiler moves to C++ | all current Cy codegen operations used by integration tests have native equivalents |
| Opaque pointer metadata tracking | native handles plus `cyc/codegen/native_ir_provider.py` | LLVM 22 pointers are textual `ptr`, but Cy still needs pointee/signature metadata for GEP/load/store/calls | pointer values preserve best-effort pointee/function metadata across alloca/global/load/GEP/bitcast/call/invoke |
| Typed-pointer compatibility semantics | native C API and Python wrapper | existing emitters were written assuming `llvmlite.ir` typed pointers | GEP/load/store/bitcast produce valid opaque-pointer LLVM IR without weakening Cy semantics |
| Function arg/return pointer metadata | native function type/function/call wrappers | callable, vref, closure, and EH paths need signature recovery | direct and indirect calls can recover return/argument pointer metadata |
| Struct/array `.elements` introspection | type handle metadata | class, variant, tuple, array, and vref table construction inspect aggregate element types | `type.elements`, `type.element`, and `type.count` work where current codegen expects them |
| Cy compatibility layer | `cyc/codegen/native_ir_provider.py` and narrow emitter fixes | avoid rewriting all feature emitters during the transition | provider mimics only the `llvmlite.ir` surface actually used by Cy |
| Integration proof | unit and integration tests | prevent a producer slice from working only in isolation | native producer covers class, tuple, container, vref, callable, EH, and representative examples |

## Concrete Capability Checklist

This is the implementation checklist for the selected producer-side gap. These
items are Cy-specific compatibility requirements, not public ORC API work.

- Native IR construction C API:
  - expose only the operations current `cyc.codegen` needs;
  - keep handles opaque;
  - return structured native errors that the Python provider can translate into
    Cy-facing exceptions.
- Opaque pointer metadata tracking:
  - track pointee metadata for pointer-producing operations;
  - track function signature metadata for function pointers;
  - track aggregate element metadata for structs and arrays;
  - preserve metadata across alloca, global, load, GEP, bitcast, call, invoke,
    and aggregate constant paths.
- Typed-pointer compatibility:
  - make `GEP`, `load`, `store`, and `bitcast` behave like the subset of
    typed-pointer semantics Cy relied on;
  - treat pointer-to-aggregate reannotation as metadata repair, not invalid LLVM
    IR;
  - keep generated LLVM textual IR in valid LLVM 22 opaque-pointer form.
- Function metadata:
  - expose function argument and return metadata;
  - preserve pointer return metadata through direct and indirect calls;
  - make callable/vref/EH paths able to recover signatures without parsing
    textual IR.
- Aggregate introspection:
  - provide `.elements`, `.element`, and count-like metadata for struct and
    array handles;
  - support constant aggregate construction and constant GEP into globals/tables.
- Cy compatibility layer:
  - keep `cyc/codegen/native_ir_provider.py` as the temporary compatibility
    facade;
  - patch feature emitters only for genuine Cy-specific value-boundary cases;
  - document each temporary shim and its removal condition for the future C++
    compiler migration.

Implementation should move work out of individual feature emitters where
possible. If five emitters need the same opaque-pointer special case, the right
place is usually the native IR provider or C API metadata model.

## Design Principles

- Keep native handles opaque and small; do not expose raw LLVM ownership to Cy.
- Treat pointer pointee/function metadata as Cy producer metadata, not as LLVM
pointer type data.
- Preserve LLVM 22 opaque-pointer IR output. Tests should not require old
typed-pointer textual forms like `{i64}*`.
- Prefer fixing compatibility at the `lljit` Cy IR C API boundary rather than
scattering opaque-pointer special cases across feature emitters.
- Keep Python wrappers thin and explicit. If an operation is Cy-specific, name
and document it as such.
- Every compatibility rule needs a unit test and at least one Cy integration
test before it is considered complete.

## Phase 0: Inventory and Gate Baseline

Goal: make the remaining native producer work measurable.

Tasks:

- Keep `tools/audit_cy_lljit_backend.py` as the authoritative inventory for
  `llvmlite.binding`, `llvmlite.ir`, MCJIT, and external compiler/linker usage.
- Record native producer integration coverage separately from runtime LLJIT
  coverage.
- Maintain a focused failure log for native producer integration suites:
  `class_assign`, variants, containers, vref, EH, globals, and callable tests.
- Classify failures as:
  - real invalid LLVM IR,
  - missing native metadata,
  - unsupported native C API operation,
  - test expecting old `llvmlite` textual IR,
  - runtime/backend issue unrelated to producer.

Exit criteria:

- A current inventory report exists.
- Each failing integration group has a classified reason.
- No producer failure is hidden by broad "expected failure" markers.

## Phase 1: Metadata Model

Goal: make native type/value handles carry all metadata Cy currently expects.

Required metadata:

- Pointer pointee type metadata.
- Function pointer signature metadata.
- Function return pointer metadata.
- Function parameter pointer metadata.
- Loaded pointer pointee/function metadata.
- Struct/array element metadata.
- Global, function, alloca, call, invoke, load, GEP, and bitcast result metadata.

Implementation targets:

- `lljit/src/native/c_api_internal.h`
- `lljit/src/native/cy_ir_api.cpp`
- `lljit/src/lljit/_loader.py`
- `cyc/codegen/native_ir_provider.py`

Exit criteria:

- `_NativeIRHandle.type.pointee` behaves like a best-effort compatibility layer.
- `_NativeIRHandle.type.elements` works for literal structs and arrays.
- Function argument and return wrappers preserve pointer metadata.
- Missing metadata raises `AttributeError` in Python compatibility probes rather
  than leaking generic native errors through `hasattr`.

## Phase 2: Pointer Operation Semantics

Goal: make pointer-heavy codegen valid under opaque pointers.

Operations to complete:

- `builder_alloca`
- `builder_load`
- `builder_store`
- `builder_gep`
- `builder_bitcast`
- `const_gep`
- `const_bitcast`
- `inttoptr`
- `ptrtoint`
- null constants for pointer types

Compatibility rules:

- GEP must use explicit pointee metadata, never LLVM pointer element types.
- Loading from a slot containing a pointer must preserve the loaded pointer's
  pointee/function metadata where known.
- Storing a pointer into a slot may update the slot's loaded-pointer metadata
  when the slot type is opaque `ptr`.
- Pointer-to-pointer bitcasts should return a pointer handle with target pointee
  metadata.
- Pointer-to-aggregate "bitcasts" from legacy Cy codegen should be treated as
  metadata reannotation, not as LLVM `CreateBitCast(ptr, aggregate)`.

Exit criteria:

- Unit tests prove GEP works on struct, array, nested struct, global, and
  alloca-derived pointers.
- Unit tests prove pointer-to-aggregate reannotation does not emit invalid IR.
- `tests.integration.test_class_assign_integration` has no invalid bitcast or
  GEP errors.

## Phase 3: Function and Callable Semantics

Goal: make function declarations, function pointers, call, and invoke preserve
the metadata needed by callable/vref/EH paths.

Tasks:

- Preserve function parameter metadata in `function_type`,
  `function_type_arg_type`, `function_create`, `function_arg`, and
  `function_arg_type`.
- Preserve return pointer metadata in `function_type_return_type`, `call`, and
  `invoke`.
- Ensure function pointer bitcasts keep the callee signature metadata.
- Verify indirect call/invoke wrappers can recover function signatures.
- Keep EH personality and invoke/landingpad construction compatible with native
  producer output.

Exit criteria:

- Callable, closure, vref, and zero-cost EH integration tests compile under the
  native producer.
- Indirect call tests do not rely on old typed-pointer textual IR.

## Phase 4: Aggregate Introspection and Constants

Goal: make struct/array/variant/vref table construction complete enough for Cy.

Tasks:

- Complete `.elements` support for literal structs and arrays.
- Ensure aggregate constants retain their LLVM element types and are printable.
- Ensure insertvalue/extractvalue paths work on native aggregate handles.
- Ensure global initializers involving arrays, structs, function pointers, and
  vref tables verify.
- Support constant GEP into globals and aggregate constants with metadata.

Exit criteria:

- Variant field layout tests pass under native producer.
- Vref table tests pass under native producer.
- Module-global class construction/destruction IR verifies under native producer.

## Phase 5: Textual IR Compatibility Test Cleanup

Goal: keep tests semantic while accepting LLVM 22 opaque-pointer output.

Tasks:

- Replace assertions that require `@"name"` with helpers accepting both quoted
  and unquoted LLVM symbols where the name does not require quoting.
- Replace assertions that require `{i64}*` with helpers accepting opaque `ptr`.
- Keep checks for important semantics:
  - `call` versus `invoke`,
  - target symbol names,
  - absence of legacy exception state,
  - presence of landingpads and cleanup paths,
  - runtime result.
- Do not weaken tests to merely check compilation; preserve behavioral execution
  checks wherever support runtime is available.

Exit criteria:

- Tests no longer fail solely because LLVM 22 prints opaque-pointer IR.
- Any remaining test failure corresponds to a real semantic or runtime issue.

## Phase 6: Integration Coverage

Goal: prove the native producer covers real Cy programs, not just unit slices.

Current evidence:

- `tests.unit.test_native_ir_provider` and
  `tests.unit.test_codegen_ir_factory` pass 38 tests.
- `tests.integration.test_class_assign_integration` passes 26 tests.
- `tests.integration.test_class_assign_integration` plus
  `tests.integration.test_tuple_integration` pass 84 tests together. Recent
  tuple fixes cover tuple storage slots as `ref[tuple[...]]` and class-value
  equality paths under LLVM opaque pointers.
- Focused container producer cases now pass for class-value dict keys and saved
  array iterator tuple unpacking. Previously crashing or verifier-failing cases
  for dict class keys, saved array iterator slots, and narrow integer returns
  now lower valid IR.
- The full container integration suite now passes 127 tests after replacing
  brittle textual assertions with LLVM 22 opaque-pointer compatible helpers and
  after adding native constant `.constant` compatibility for null checks.
- The full vref integration suite now passes 207 tests. Coverage includes the
  former interface array parameter segfault, callable variant-class parameter
  ABI, function-return callable ABI, type-object construction into variants,
  and class-interface narrowing invalidation after attr/subscript assignment.
- Native function argument/return metadata now preserves aggregate element
  pointee/function metadata across function types, function creation, function
  args, direct calls, and invokes. Vref wrappers can load table/function fields
  from aggregate arguments without relying on typed-pointer textual IR.
- Variant class-value construction now normalizes pointer-backed class
  constructor results into inline aggregate payloads before storage, keeping
  direct constructors and type-object constructors on the same variant ABI.
- `lljit` submodule unittest discovery passes 242 tests.
- `./cy run fibonacci.cy` executes and returns `102334155`.
- `./cy lljit-status --enforce-complete` reports `10/10` verified gates.
- `python tools/audit_cy_lljit_backend.py` reports only the two approved
  test/tooling `llvmlite.ir` fixtures.

Required suites and examples:

- `tests.unit.test_native_ir_provider`
- `tests.unit.test_codegen_ir_factory`
- `tests.integration.test_class_assign_integration`
- variant and tuple integration suites
- container list/dict/set/slice integration suites
- vref and type-object integration suites
- zero-cost EH integration suites
- `tests.integration.test_lljit_backend_integration`
- `./cy run fibonacci.cy`
- representative examples with:
  - class construction/destruction,
  - assignment overloads,
  - arrays/lists/dicts,
  - closures/callables,
  - variants,
  - exceptions.

Exit criteria:

- Native producer failures are either fixed or explicitly documented with a
  targeted follow-up and owner.
- `./cy lljit-status --enforce-complete` remains green.
- Fibonacci and at least one aggregate-heavy Cy program execute through the
  LLJIT path.

## Phase 7: Documentation and Migration Control

Goal: make the producer transition maintainable.

Tasks:

- Update `lljit/.codex/docs/implementation-status.md` after each completed
  producer milestone.
- Keep this plan synchronized with actual native C API coverage.
- Keep `cy-lang-lljit-design.md` focused on the overall backend strategy; keep
  producer implementation details here.
- Add migration guardrails so accidental reintroduction of broad `llvmlite.ir`
  usage is visible.
- Record known temporary compatibility shims and their removal conditions.

Exit criteria:

- Implementation status distinguishes:
  - runtime LLJIT backend,
  - native LLVM backend services,
  - native IR producer compatibility,
  - future C++ compiler migration.
- No one has to infer producer gaps from scattered test failures.

## Recommended Implementation Order

When implementation resumes, use this order. It is designed to reduce the
number of feature-specific patches in `cyc.codegen` and keep most compatibility
logic in the native producer boundary.

1. Stabilize the native metadata model first.
   - Fix missing pointee/function/aggregate metadata in
     `lljit/src/native/cy_ir_api.cpp` and
     `lljit/src/native/c_api_internal.h`.
   - Add narrow native unit tests before changing a Cy feature emitter.
   - Prefer C API metadata propagation over Python-side guessing.

2. Fix pointer operation semantics next.
   - Cover GEP, load, store, bitcast, null, inttoptr, and ptrtoint.
   - Ensure GEP into pointer-valued aggregate fields preserves the loaded
     pointer's pointee/function metadata.
   - Ensure pointer slots can remember the metadata of values stored into them.

3. Patch Cy emitters only where the old typed-pointer assumption is genuinely
   feature-specific.
   - Examples: vref table layout reannotation, MIR ref/cref/uref value-boundary
     annotations, tuple iterator slot type correction.
   - Do not add generic opaque-pointer workarounds to every emitter.

4. Run focused integration suites after each producer capability batch.
   - Class assignment and object lifecycle first.
   - Tuple/variant/container suites next.
   - Vref/callable/EH suites after aggregate/function-pointer metadata is
     stable.

5. Classify remaining failures before fixing them.
   - Producer metadata failure.
   - Invalid LLVM IR construction.
   - Runtime semantic mismatch.
   - Test output expectation tied to old `llvmlite.ir` textual forms.
   - Unrelated LLJIT/runtime backend issue.

6. Update this plan and implementation status after each completed batch.
   - Record the exact test evidence.
   - Record any compatibility shim added to `cyc.codegen`.
   - Record the removal condition for temporary shims.

Avoid these implementation paths:

- Do not build a general `lljit.ir` package.
- Do not reintroduce broad `llvmlite.ir` use to avoid native producer gaps.
- Do not hide native producer failures behind legacy fallback paths.
- Do not make support runtime native-symbol work depend on repeatedly parsing
  or linking all of `support.ll`.

## Verification Checklist

Use these checks as the default acceptance gate for this plan. Broaden the list
when a change touches containers, vrefs, callables, EH, or support runtime.

Native producer and wrapper checks:

```bash
cd /Users/bowenxu/Codes/cy-lang/lljit
python setup.py build_ext --inplace
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p 'test_*.py'
```

Root unit checks:

```bash
cd /Users/bowenxu/Codes/cy-lang
python -m unittest \
  tests.unit.test_native_ir_provider \
  tests.unit.test_codegen_ir_factory \
  tests.unit.test_cy_lljit_backend_audit \
  tests.integration.test_lljit_backend_integration \
  tests.integration.test_lljit_status_cli
```

Focused integration checks:

```bash
python -m unittest \
  tests.integration.test_class_assign_integration \
  tests.integration.test_tuple_integration \
  tests.integration.test_container_integration \
  tests.integration.test_vref_integration
```

End-to-end and migration guard checks:

```bash
./cy run fibonacci.cy
./cy lljit-status --enforce-complete
python tools/audit_cy_lljit_backend.py
git diff --check HEAD
git -C lljit diff --check HEAD
```

If any focused integration test fails, update the failure classification before
continuing implementation. A runtime semantic mismatch should not be counted as
a native producer gap unless the IR is invalid or metadata is demonstrably
missing.

## Final Completion Criteria

The Cy native IR producer transition is complete when:

- Current Python `cyc.codegen` can generate valid LLVM 22 opaque-pointer IR via
  the native provider for the supported Cy feature set.
- Core unit and integration suites pass without relying on `llvmlite.ir`.
- The LLJIT runtime path can execute representative programs, including
  `fibonacci.cy` and aggregate-heavy examples.
- Remaining `llvmlite.ir` usage is either removed or explicitly limited to a
  documented temporary producer fallback.
- The next step toward C++ compiler migration is clear: replace the temporary
  Python native producer with direct LLVM C++ `IRBuilder<>` construction, not
  with a general-purpose Python `lljit.ir`.
