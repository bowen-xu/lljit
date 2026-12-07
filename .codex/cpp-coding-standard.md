# LLJIT native C++ standard

This standard covers handwritten LLJIT-owned C++
under `src/native/` and LLJIT-owned native test code. Cy's parent `support/`,
generated code, build outputs, dependencies, and vendored code are outside this
scope. The parent repository's instructions and the active LLJIT design
`.codex/cy-lang-lljit-design.md` remain authoritative; the historical
`.codex/design.md` is deprecated and is not an implementation specification.
The companion C ABI and ctypes standard governs that boundary separately.

## Build and organization

- Preserve the existing CMake/scikit-build-core build, C++23 target and disabled
  compiler extensions. Do not silently migrate the language level or ABI.
- Extend the existing feature-area files in `src/native/`; expose necessary C
  declarations through the existing `c_api.h` and internal collaboration through
  `c_api_internal.h`. Avoid broad reorganization and unrelated formatting.
- Keep file names and existing API symbols in their established lowercase
  underscore style. Use existing `lljit_*` and `lljit_cy_*` names for the
  corresponding ABI areas. Existing types use both `class` and `struct`.
- Continue conventional return-type-before-name declarations where surrounding
  code does so. Do not require a project-wide trailing-return conversion, new
  top-level namespace, private member renaming, or `.decl.hpp` split.
- Use anonymous namespaces for file-local helpers when appropriate; honor an
  existing shared internal helper's linkage and ownership instead of duplicating
  it. Include the direct dependencies and follow the touched file's grouping.
- Keep state and its lifecycle together; prefer clear ownership and simple
  functions for independent calculations. Introduce abstraction only to solve a
  demonstrated boundary or duplication problem.

## Formatting and documentation

- Match surrounding code. When the checkout is inside cy-lang and its parent
  `.clang-format` is applicable, use that existing configuration on the touched
  range: spaces, four-space indentation, Allman braces, 120 columns and no
  automatic include sorting. A standalone LLJIT checkout currently has no
  established local `.clang-format`; do not claim one exists or reformat all
  files merely to impose the parent's policy.
- Document non-obvious LLVM ownership, error handling, thread, ABI, callback and
  resource-lifetime invariants. Use meaningful English comments consistent with
  nearby LLJIT code. Keep declarations and implementation in their established
  files; comment the public contract at the boundary where callers need it.

## Ownership, errors and concurrency

- Follow LLVM ownership and `Error` / `Expected` contracts; consume or propagate
  errors through the existing structured C API. Define each resource's owner,
  borrowing lifetime, transfer point and matching release operation. Use RAII
  for internal resources where it expresses these rules; raw pointers remain
  appropriate for the existing C ABI and documented borrowed handles.
- Catch or translate errors at the actual Python-facing boundary. Do not permit
  a C++ exception to unwind across Python/ctypes frames. Internal Cy runtime
  throw/unwind operations are a distinct boundary and must preserve their
  documented exception semantics; do not silently convert them to success or
  mark them `noexcept`.
- State thread, callback and reentrancy rules where relevant. Do not add global or
  thread-local mutable state without defining initialization, synchronization,
  teardown and ownership across engines, modules and dynamic libraries.
- Preserve externally visible symbol, error and lifetime behavior unless a
  reviewed, versioned ABI change explicitly defines compatibility.

## Validation

- First reproduce the relevant problem, then run targeted native/ctypes and
  Cy integration tests covering success, failure and lifetime boundaries. For
  shared LLJIT changes, run the repository's `PYTHONPATH=lljit/src python -m
  pytest -q lljit/tests` and applicable Cy gates using the `cylang` environment.
- Rebuild the native library in an isolated build location and check that tests
  actually load the rebuilt provider and matching support runtime. Do not treat a
  test of an installed stale library as validation. Check platform capability
  and report unsupported native/JIT cases rather than assuming a skip is a pass.
- Review the intended diff and ABI changes; do not commit build products or make
  unrelated submodule changes.
