# Cy-Lang LLJIT Backend Design

## 1. Direction Change

`lljit` is no longer designed first as a general public Python package.

The new goal is to make `lljit` a focused native LLVM backend for cy-lang:

- replace Cy's current `llvmlite.binding` execution, linking, optimization, and
  object-emission backend paths;
- remove Cy's `llvmlite.ir` producer dependency after the native backend is
  stable, so the final Cy toolchain does not depend on `llvmlite`;
- replace MCJIT with ORC LLJIT for `cy run`;
- ban `clang` / `clang++` subprocesses from the `cy run` hot path;
- support Cy zero-cost exception handling through JITLink / ORC LLJIT as one
  required capability, not as the only reason for this backend;
- expose a small, stable Python surface that matches `cyc.support`;
- keep the native C ABI narrow enough to maintain.

The old broad package design is kept in `.codex/design.md` as deprecated
historical context. It should not drive implementation priorities.

## 2. Non-Goals

This design intentionally does not try to expose the full LLVM ORC API.

Out of scope:

- public ORC binding completeness;
- arbitrary user-defined `MaterializationUnit` wrappers;
- custom Python `ObjectLinkingLayer` plugins;
- lazy JIT / remote EPC / ORC runtime features;
- Windows SEH support;
- stable public package API guarantees for non-Cy users;
- cross-LLVM-major API compatibility beyond the LLVM version used by cy-lang.

The implementation may keep already-written generic code if it helps, but new
work should be justified by Cy's needs.

## 3. Cy Requirements

### 3.1 Legacy Execution Path

The migration started from a Cy toolchain that used `llvmlite` in two different
roles. This inventory is kept as the replacement checklist; it should not be
read as the current desired implementation.

Backend role, which this design replaces:

- `cyc.support.link_support_into_module()` parses and links LLVM IR with
  `llvmlite.binding`;
- `cyc.optimization.optimize_ir()` runs LLVM optimization passes through
  `llvmlite.binding`;
- `cyc.support.jit_execute()` uses MCJIT through `llvmlite.binding`;
- `cyc.support.emit_object()` emits native objects through `llvmlite.binding`;
- the removed `cyc.support.ensure_support_ir()` runtime-facing cache API shelled
  out to `clang` to produce `support/support.ll`;
- the native EH `cy run` fallback emits an object, links with `clang++`, and
  starts a child process.

Producer role, which is related but not an ORC API:

- `cyc.codegen.*` uses `llvmlite.ir` as the LLVM IR builder.

ORC LLJIT replaces the backend role. It does not itself replace an IR builder,
so the producer role needs its own follow-up migration. The first backend
migration may continue consuming LLVM IR text produced by the existing codegen,
but the final target is zero `llvmlite` dependency: `llvmlite.binding` leaves the
backend path first, then `llvmlite.ir` is replaced by a Cy-owned textual or
native IR emitter.

The legacy `cyc.support.execute_linked_ir()` path chose:

- MCJIT for linked IR without Cy zero-cost EH personality;
- native executable build through `clang` / object emission / linker when the IR
  uses `__cy_personality_v0`.

The MCJIT path is fast enough for simple non-EH programs but cannot be the final
answer for zero-cost EH because it does not give us the JITLink / ORC control
needed for unwind metadata registration.

The native executable fallback gives correct EH behavior but pays the cold-start
cost that this project is meant to avoid. Under this design, it is a temporary
compatibility path only. It must not remain the default or accepted implementation
for `cy run`.

### 3.2 Required Behavior

The Cy LLJIT backend must support:

- LLVM IR string input produced by the existing Cy codegen;
- native parsing, verification, linking, optimization, and object materialization
  without `llvmlite.binding`;
- module verification before execution;
- target triple and data layout consistent with Cy's current LLVM pipeline;
- optimization level selection matching `cy run -O...`;
- lookup and call of `main` or renamed runner entry;
- deterministic teardown between tests;
- native support symbols from the selected support-runtime form;
- Cy zero-cost EH symbols and unwind metadata;
- profiler events for LLJIT engine creation, runtime-symbol attachment, module
  verification, entry lookup, execution, and teardown;
- clear failure when LLJIT capability checks fail and no explicitly allowed
  development fallback is configured.

### 3.3 `clang` / `clang++` Policy

`cy run` must not execute `clang`, `clang++`, `c++`, or the platform linker as a
normal execution strategy.

Forbidden in the `cy run` hot path:

- compiling support C++ to `support.ll` by spawning `clang`;
- emitting an object and linking a temporary executable;
- using `clang++` as the EH fallback;
- starting a child executable just to get platform unwinding.

Allowed only outside the `cy run` hot path:

- building the `lljit` native extension itself;
- explicit developer maintenance commands that regenerate checked-in artifacts;
- temporary legacy `cy build` paths while the in-process build backend is being
  migrated.

Final `cy build` policy:

- no `clang`, `clang++`, `c++`, or external linker subprocess;
- object emission happens through LLVM native APIs exposed by `lljit`;
- executable/static/shared linking happens inside the Cy process, either through
  LLVM/LLD in-process APIs or another Cy-owned native linking layer;
- on macOS, the intended in-process linker implementation is a conditional
  native `lld::macho::link(...)` path compiled into `lljit_native` when LLD
  headers and `lldCommon` / `lldMachO` libraries are available;
- ORC/LLJIT remains the execution backend for `cy run`; file-producing build
  output may use LLVM object emission plus in-process LLD rather than LLJIT
  itself, because LLJIT links for execution in memory rather than producing a
  conventional executable file.
- executable and shared-library outputs must not try to link against in-process
  support-runtime addresses. They require a package-built Cy support runtime
  object/archive artifact, installed with the `lljit` package and appended to
  the final in-process link inputs.
- final executable/shared-library/archive builders must only accept prebuilt
  artifact inputs such as object files, archives, and dynamic libraries. Passing
  Cy/C/C++/Objective-C source, textual LLVM IR, or LLVM bitcode to the final
  link/archive layer is rejected instead of compiling it implicitly.
- on Darwin, final artifact linking must model the relevant `clang++` runtime
  libraries without invoking `clang++`: the in-process Mach-O LLD argument
  builder includes the C++ standard library (`-lc++`) and, when discoverable
  from the active compiler resource directory, `libclang_rt.osx.a`.
- the native backend should expose planned final-link argv diagnostics even
  before LLD is available. This lets Cy tests and `lljit-status` verify the
  intended in-process linker inputs without spawning `clang++` or attempting a
  final link on machines that still lack LLD headers/libraries.

The staged build surface can expose native artifacts before executable linking
is complete:

- `cy build --emit object` emits a relocatable object through the native LLVM
  object-emission backend;
- `cy build --emit static-archive` emits the main object and wraps it with
  dependency objects through the native archive writer;
- `cy build --emit executable` must continue to fail clearly until an
  in-process executable linker and a package-built Cy support runtime archive
  exist, rather than falling back to `clang++`;
- `cy build --emit shared-library` follows the same rule for the in-process
  shared-library linker and support runtime archive.

For `cy run`, support runtime code should be available through one of these
efficient forms:

1. linked into the native `lljit` backend library and registered as absolute or
   process symbols;
2. compiled once into a reusable object/archive during package build and loaded
   by LLJIT without spawning a compiler;
3. embedded as LLVM bitcode/IR data in the backend and parsed natively.

The first implementation should prefer the simplest option that removes
per-run compiler subprocesses.

### 3.4 Efficiency Requirements

The backend exists to make `cy run` latency predictable.

Required efficiency properties:

- no compiler or linker subprocess in strict `cy run`;
- no temporary executable build for normal execution;
- support runtime preparation must be amortized at package build time, checked in
  as an artifact, embedded in the native backend, or represented by registered
  native symbols;
- native LLVM module parsing/linking/optimization should run in-process;
- repeated runs in the same Python process must release JIT resources
  deterministically;
- profiler output must make backend time visible enough to compare legacy MCJIT,
  legacy native executable fallback, and ORC LLJIT.

The first performance gate should compare:

- simple no-EH `main`;
- Fibonacci or another hot recursive benchmark;
- a representative `try/except` program;
- a representative `try/finally` cleanup program.

### 3.5 EH Requirements

Cy zero-cost EH requires the JIT backend to prove:

- JITLink is used for object linking where the platform needs it;
- EH frame and platform unwind metadata are registered before JIT code runs;
- unwind metadata is released safely with JIT code teardown;
- `invoke` / `landingpad` / `resume` compiled from Cy IR work inside JIT code;
- native runtime calls such as `cy_throw`, `cy_rethrow`, `cy_begin_catch`, and
  `cy_end_catch` are resolvable;
- C++ carrier exceptions never unwind through Python `ctypes` frames.

The Python entry into JIT code must therefore use a native safe-entry wrapper
for may-throw Cy code. Direct `ctypes.CFUNCTYPE(...)(addr)()` is acceptable only
for no-EH probes or explicitly no-throw entrypoints.

## 4. Architecture

The design has two layers, not the previous public three-layer package.

```text
cyc.support
  Cy-facing execution selection and profiler integration

cyc.jit_backend or lljit.cy_backend
  Narrow Python wrapper around the native Cy LLJIT ABI

lljit native C ABI
  C-compatible functions implemented in C++23 over LLVM IR parser/linker,
  pass pipeline, target/object emission APIs, ORC LLJIT, and JITLink
```

### 4.1 Cy-Facing Layer

This layer lives in cy-lang's Python code and should look like a normal backend
implementation, not a public ORC binding.

Proposed module:

```text
cyc/jit_backend.py
```

Primary API:

```python
@dataclass(frozen=True)
class CyJITOptions:
    opt_level: int = 0
    require_eh: bool = False
    module_name: str = "<jit>"

@dataclass(frozen=True)
class CyJITResult:
    exit_code: int
    backend: str
    used_eh: bool
    optimized: bool

@dataclass(frozen=True)
class CyJITEHReport:
    supported: bool
    jitlink: bool
    eh_frame_registration: bool
    platform_unwind: bool
    safe_entry: bool
    runtime_symbols: bool
    cy_runtime_eh: bool
    message: str

def execute_linked_ir_with_lljit(
    ir: str,
    *,
    options: CyJITOptions,
    profiler=None,
) -> CyJITResult: ...

def lljit_available() -> bool: ...

def probe_cy_eh_support(*, profiler=None) -> CyJITEHReport: ...
```

`cyc.support.execute_linked_ir()` becomes the selection point:

1. Detect whether linked IR needs native EH.
2. Use the LLJIT backend for both EH and non-EH programs.
3. If LLJIT reports unsupported capability, raise a clear `RuntimeError`.
4. Only in explicit development mode may Cy fall back to legacy MCJIT or native
   executable execution, and such fallback must be visible in profiler output.

### 4.2 Native ABI Layer

The native ABI should be Cy-specific and narrow.

Required C ABI shape:

```c
typedef struct cy_lljit_engine cy_lljit_engine_t;
typedef struct cy_lljit_error cy_lljit_error_t;

typedef struct {
    int opt_level;
    int require_jitlink;
    int require_eh;
    int run_optimization_pipeline;
    const char *module_name;
} cy_lljit_options_t;

typedef struct {
    int ok;
    int exit_code;
    int uncaught_exception;
    const char *backend_message;
    cy_lljit_error_t *error;
} cy_lljit_run_result_t;

int cy_lljit_available(void);
int cy_lljit_probe_eh(cy_lljit_error_t **error);

char *cy_llvm_link_modules(
    const char **llvm_ir_modules,
    size_t llvm_ir_module_count,
    cy_lljit_error_t **error
);

char *cy_llvm_optimize_ir(
    const char *llvm_ir,
    size_t llvm_ir_len,
    int opt_level,
    cy_lljit_error_t **error
);

int cy_llvm_emit_object(
    const char *llvm_ir,
    size_t llvm_ir_len,
    const char *output_path,
    int opt_level,
    cy_lljit_error_t **error
);

cy_lljit_engine_t *cy_lljit_create(
    const cy_lljit_options_t *options,
    cy_lljit_error_t **error
);

cy_lljit_run_result_t cy_lljit_run_ir(
    cy_lljit_engine_t *engine,
    const char *llvm_ir,
    size_t llvm_ir_len,
    const char *entry_symbol
);

void cy_lljit_destroy(cy_lljit_engine_t *engine);
const char *cy_lljit_error_message(const cy_lljit_error_t *error);
void cy_lljit_error_destroy(cy_lljit_error_t *error);
void cy_llvm_string_destroy(char *value);
```

This deliberately avoids exposing:

- `ExecutionSession`;
- `JITDylib`;
- `ResourceTracker`;
- arbitrary lookup APIs;
- materialization callbacks;
- user object caches.

Internally the implementation may still use those ORC concepts, but they are
not part of the Cy-facing contract.

The ABI does expose a few non-JIT LLVM backend operations because Cy currently
uses `llvmlite.binding` for them. These are not public ORC APIs; they are
Cy-shaped replacement points for parsing/linking, optimization, and object
emission.

## 5. Backend Flow

### 5.1 Non-EH Program

```text
LLVM IR modules
  -> native link/verify/optimize if needed
  -> cy_lljit_create(require_eh=false)
  -> parse ThreadSafeModule
  -> LLJIT addIRModule
  -> lookup "main"
  -> safe or direct i64() entry call
  -> return exit code
```

For consistency and simpler ownership, even non-EH entrypoints may use the same
native safe-entry call wrapper.

### 5.2 EH Program

```text
LLVM IR modules containing __cy_personality_v0
  -> native link/verify/optimize if needed
  -> cy_lljit_create(require_eh=true, require_jitlink=true)
  -> create LLJIT with JITLink object layer
  -> install EH frame / unwind registration support before execution
  -> add linked IR module
  -> lookup "main"
  -> invoke through native safe-entry wrapper
  -> return exit code or structured uncaught-exception error
```

The backend must fail before executing user code if EH metadata registration
cannot be proven on the current platform.

### 5.3 Support Runtime Symbols

The backend must remove per-run support compilation and per-run support IR
linking.

The removed `ensure_support_ir()` runtime-facing API shelled out to `clang` to
refresh `support/support.ll`. That cannot return to `cy run`.

Required direction:

1. Compile Cy support runtime code into the native `lljit` / Cy runtime library
   at package build time.
2. Register required runtime entrypoints with LLJIT as process symbols or
   absolute symbols.
3. Keep support runtime addresses stable for the lifetime of the process or the
   owning backend instance.

For `cy build` file artifacts, the same support runtime source set must also be
available as a package-built link artifact, such as
`liblljit_cy_support_runtime.a`. This archive is not used to speed up `cy run`;
it exists because executable/shared-library outputs need relocatable definitions
that an in-process linker can place in the final file. A build capability report
is not complete unless both the in-process linker and this support archive are
present.

Support code should be split by optimization need:

| Tier | Kind | Backend form |
| --- | --- | --- |
| A | Primitive operations that must inline away, such as numeric arithmetic, comparisons, bit operations, shifts, and scalar conversions | Generated directly by Cy codegen as internal `alwaysinline` LLVM IR in the user module |
| B | Small runtime helpers whose function bodies must participate in LLVM optimization with user code | Package-built bitcode/IR fragments, selected by used symbol and cached or pre-parsed by the backend |
| C | Normal runtime support, allocation, containers, string/runtime services, EH entrypoints, and larger helpers | Native symbols in the Cy runtime / `lljit` backend library registered with LLJIT |

Allowed only for Tier B, when there is a proven need for IR-level optimization
with user modules:

- package-built support bitcode or object archives loaded by LLJIT;
- pre-parsed or cached support modules owned by the backend.
- an explicit manifest entry for each helper, including the LLVM symbol, cached
  artifact identity, and the reason the helper must participate in IR-level
  optimization rather than becoming an opaque native runtime symbol.

Even in that case, support runtime materialization must be amortized. It must
not parse and link the full support runtime for every `cy run`.

The runtime path must not regenerate support IR with `clang`, and it must not
repeatedly parse/link the full support runtime per execution.

Meaning of "link support IR into each JIT module":

Today Cy compiles support C++ into `support/support.ll`, then `link_support_into_module()`
links that support LLVM IR into every user module before execution. That makes
support functions ordinary IR definitions in the same final module. It is simple,
but it means each run repeatedly parses and links a large support module.

That repeated parse/link model is rejected for the new backend.

The new default is to keep support runtime code separate and make it available
to LLJIT as native process symbols or backend-owned precompiled artifacts. The
symbol-registration design is part of the first implementation, not a later
optimization.

Current Cy already follows this direction for primitive operators:
`GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)` is emitted as an
internal `alwaysinline` LLVM body by codegen, and optimized IR checks reject
residual calls or declarations. The new backend must preserve that behavior.
Basic operations such as `_add_int64_int64` should not move back into opaque
native support symbols if they are expected to inline away.

### 5.4 Backend Replacement Inventory

The migration is complete only when these Cy backend call sites no longer depend
on `llvmlite.binding`:

| Current function | Current dependency | Replacement |
| --- | --- | --- |
| `cyc.support.link_support_into_module()` | `llvm.parse_assembly`, `link_in` | native C ABI module parse/link |
| `cyc.optimization.optimize_ir()` | LLVM pass builder via llvmlite | native C ABI optimization pipeline |
| `cyc.support.jit_execute()` | MCJIT | ORC LLJIT run API |
| `cyc.support.emit_object()` | target-machine object emission | native C ABI object emission |
| removed `cyc.support.ensure_support_ir()` | `clang -S -emit-llvm` | build-time artifact or native runtime symbols; no runtime-facing cache API |
| `cyc.support.execute_linked_ir()` EH path | object + `clang++` + child process | ORC LLJIT + JITLink + safe entry |

The migration should add a source audit test that fails if `cyc.support` or
`cyc.optimization` imports `llvmlite.binding` after the backend switch.

`cyc.codegen.*` usage of `llvmlite.ir` is separately tracked as producer-side
technical debt. It should be isolated behind the codegen module boundary and
must not be used for execution, optimization, linking, or object emission.

## 6. Ownership and Lifetime

The Cy backend should use one engine per `execute_linked_ir()` call initially.

Reasons:

- deterministic teardown in tests;
- avoids cross-run symbol collisions;
- matches current MCJIT lifecycle;
- simplifies EH metadata unregistering.

Long-lived process-level engines can be considered later for REPL or server
workloads, but only after resource unloading and repeated module execution are
well tested.

Python must not own raw JIT code addresses. Python calls one native function
that creates the engine, runs the entrypoint, catches native exceptions, and
destroys the engine.

## 7. Error Model

The native layer converts all LLVM `Error` / `Expected<T>` failures into
`cy_lljit_error_t`.

Python converts those into `RuntimeError` or a dedicated internal exception such
as `CyLLJITError`.

Error messages must include:

- stage: create engine, parse IR, verify IR, add module, lookup entry, run entry;
- LLVM message when available;
- whether a development-only fallback was explicitly enabled;
- EH capability status when `require_eh=True`.

Uncaught user exceptions from JIT code must not crash Python. They should be
reported as a failed `cy_lljit_run_result_t` with `uncaught_exception=1`.

## 8. Profiler Integration

Add profiler stages parallel to current support stages:

```text
support.execution.select
support.execution.lljit
support.lljit.create_engine
support.lljit.parse_verify_ir
support.lljit.add_module
support.lljit.lookup_entry
support.lljit.run_entry
support.lljit.destroy_engine
```

Profiler events should record:

- backend selected: `lljit`;
- EH required;
- LLJIT available;
- JITLink requested;
- EH probe result;
- whether any external compiler/linker/archive subprocess was used, exposed as
  `external_tool_subprocess=false` on mandatory in-process paths.

This keeps the existing compiler profiler useful for comparing cold-start and
runtime behavior before and after migration.

The normal Cy CLI should also expose a status view for the migration state:

```text
cy lljit-status [--json] [--enforce-complete]
```

This command must reuse the same migration-status data as the audit tool. It is
not a separate source of truth. Human output should summarize gates, remaining
major gaps, and blocker hints; `--json` should expose the machine-readable
status; `--enforce-complete` should return non-zero until the full migration
status proves completion.

## 9. Implementation Plan

### Phase 0: Inventory and Guardrails

- Add source-audit tests that inventory all `llvmlite.binding`, MCJIT,
  and external compiler/linker/archive subprocess usage in Cy backend paths,
  including `clang`, `clang++`, `c++`, `ld`, `ld64`, `lld`, `llvm-ar`, `ar`,
  and `ranlib`.
- Make LLJIT the mandatory backend target. Compatibility environment variables
  from earlier experiments must not re-enable MCJIT, `llvmlite.binding`, or
  external compiler/linker paths.
- Remove legacy fallback surfaces as soon as each native replacement exists.

Completion evidence:

- current backend inventory is explicit and tested;
- `--enforce-no-external-build-tools` rejects compiler/linker/archive
  subprocess usage independently from the temporary producer-codegen shim;
- attempted external compiler/linker/archive fallback is rejected
  unconditionally;
- backend tests prove old selector variables are ignored rather than treated as
  supported modes.

### Phase 1: Native LLVM Replacement for `llvmlite.binding`

Implement narrow native replacements for:

- parse and verify LLVM IR;
- link main, dependency, interface ABI, and support modules;
- run the O1/O2/O3 optimization pipeline;
- emit object files for build/test paths.

Completion evidence:

- `cyc.support.link_support_into_module()` no longer imports
  `llvmlite.binding`;
- `cyc.optimization.optimize_ir()` no longer imports `llvmlite.binding`;
- `cyc.support.emit_object()` no longer imports `llvmlite.binding`;
- optimization and object-emission tests pass against native backend output.

### Phase 2: Minimal LLJIT Run

Implement:

- native engine create/destroy;
- native linked/optimized IR add;
- `main` lookup;
- `i64()` safe-entry call;
- Python wrapper and profiler stages.

Use non-EH programs first.

Completion evidence:

- Fibonacci and simple print examples run through LLJIT;
- repeated in-process runs do not leak symbol collisions or stale engines;
- `cy run` uses no MCJIT and no compiler subprocess.

### Phase 3: Support Runtime Without Per-Run `clang`

Move support runtime availability out of the `cy run` hot path.

Completion evidence:

- `ensure_support_ir()` is not exposed or called from `cy run`;
- support functions are resolved through native symbols, build-time artifact, or
  embedded IR/bitcode;
- a source audit rejects external compiler/linker/archive subprocess use from
  run mode.

### Phase 4: Cy EH Probe

Implement a Cy-shaped EH validation fixture, not a generic package probe.

The fixture should compile or embed IR that exercises:

- `invoke` into a native or JIT throw helper;
- landingpad catch using `__cy_personality_v0`;
- cleanup landingpad plus `resume`;
- rethrow path;
- safe-entry uncaught exception capture.

Completion evidence:

- `probe_cy_eh_support()` returns structured success on supported Darwin/Linux
  targets;
- failure reports explain the missing capability;
- EH capability failure reports clearly instead of using native executable
  fallback.

### Phase 5: EH `cy run` Through LLJIT

Route linked Cy EH programs through LLJIT when the probe passes.

Completion evidence:

- representative `try/except`, `try/finally`, rethrow, and payload tests pass
  through the default LLJIT backend;
- no C++ exception crosses Python frames;
- native executable fallback is not used as a normal EH strategy.

### Phase 6: Default Backend Hardening

Completion evidence:

- integration suite passes under default backend;
- profiler shows reduced cold-start versus the old native executable fallback for
  EH programs;
- failure modes remain understandable.

### Phase 7: Remove Remaining Legacy Artifacts

- remove stale MCJIT-specific state cleanup;
- remove maintenance-only support IR paths from runtime-facing APIs;
- keep `cy build --emit executable` behind the in-process linker capability
  boundary until the final executable/shared linker is implemented.

### Phase 8: Producer-Side `llvmlite.ir` Replacement

After the backend is stable, remove `llvmlite.ir` from `cyc.codegen`.

This is not an ORC/LLJIT problem, but it is required for the final zero
`llvmlite` target. Since the compiler is expected to migrate to C++, the final
producer-side replacement should use LLVM's official C++ IR construction APIs:

- `llvm::LLVMContext`
- `llvm::Module`
- `llvm::IRBuilder<>`
- `llvm::Type`, `llvm::FunctionType`, `llvm::Function`
- `llvm::BasicBlock`
- `llvm::DIBuilder` when debug information is needed
- LLVM verifier and pass-manager APIs

Do not build a large Python clone of LLVM IRBuilder as a long-term investment.
If a short transition is needed before the C++ compiler exists, keep it narrow:

- a minimal textual IR emitter for the subset Cy already emits; or
- a small native helper that constructs only the patterns needed by current
  codegen.

That transition layer should be treated as disposable scaffolding, not a second
compiler backend.

While the Python compiler still exists, the transitional `cyc.codegen.ir` shim
must remain auditable, but production codegen, unit tests, and migration tooling
must not depend on its symbols. The production `llvmlite.ir` provider has been
removed; the default production provider is now the native provider. Source-only
handoff metadata lives in `cyc.codegen.ir_migration_manifest`, not in the
runtime shim; importing the manifest must not import `cyc.codegen.ir`,
`cyc.codegen.llvmlite_ir_provider`, or `llvmlite.ir`. Directly importing
`cyc.codegen.ir` must also avoid loading any `llvmlite.ir` provider.
`tools/audit_cy_lljit_backend.py` owns the producer IR surface inventory and can
emit both a line-oriented list and JSON summary; the expected active symbol-use
and shim-import inventories are now empty. Adding a new shim symbol use or
runtime shim import without updating that inventory is a design regression. The
shim's public surface must stay
factory-only while it exists: exported symbols are Cy-owned `create_*`
functions, not raw llvmlite
constructor classes. The manifest handoff map must include the exported factory
symbol, intended LLVM C++ API or construction pattern, and a coarse migration
group. The current allowed groups are `type`, `constant`, `module_function`,
`builder`, `eh`, and `provider`; raw `instruction`/`value` groups must not be
reintroduced into the public shim surface. The audit also provides
`--enforce-producer-ir-surface`, which must reject star imports,
non-allowlisted shim symbols, non-factory shim exports, missing migration
targets, or missing migration groups.

The audit must also emit a grouped migration plan for the eventual C++ compiler
handoff. That plan should be machine-readable and grouped by migration area so
the work can move in coherent batches instead of by an undifferentiated list of
nearly two thousand `llvmlite.ir` uses. The report must include the group order,
per-group use counts, per-symbol use counts, touched files, and the target LLVM
C++ API for each shim export. It must also split production compiler code,
tests, and tooling, and provide ordered per-file batches with the dominant
migration group for each file. Phase 8 implementation work should start from
the production `cyc/codegen` batches before chasing tests and migration tools.
The transitional Python factory boundary mirrors those groups internally so
type construction, module/function construction, builder creation, constants,
and EH construction can be replaced independently by the future C++ LLVM
`IRBuilder<>` implementation. The `IRBackendProvider` contract is the expected
replacement seam: the current default provider is llvmlite-backed, but the
final C++ producer should implement the same construction concepts with LLVM C++
objects rather than expanding Python's shim surface. The aggregate provider
contract is deliberately composed from smaller group protocols:
`IRBackendTypeProvider`, `IRBackendModuleProvider`,
`IRBackendBuilderProvider`, `IRBackendConstantProvider`, and
`IRBackendEHProvider`. A future native producer can therefore replace and test
one coherent construction group at a time while still satisfying the aggregate
`IRBackendProvider` expected by current codegen.

Providers must also expose a stable cache discriminator so compiler IR caches
are keyed by producer backend/configuration, not by incidental Python object
identity. The default provider selection policy lives behind
`cyc.codegen.ir_backend_registry` and is selected with
`CY_LLJIT_PRODUCER_BACKEND`; the current supported value is `llvmlite`, while
`native` is reserved for the future C++ producer cutover and must fail
explicitly until implemented. The compiler cache key must include the selected
default provider cache key even when no provider object is explicitly injected.
Migration status must also expose this producer selection as a capability
report so `native` misconfiguration or the still-missing C++ provider is visible
without instantiating the llvmlite-backed provider.
The contract also owns final module serialization through `module_ir()`, so
codegen does not assume that a backend module can always be rendered by Python
`str(module)`. Target triple assignment and module global lookup must also pass
through this provider boundary (`set_module_triple()`,
`get_global()`, and `find_global()`), keeping module ownership semantics out of
feature-specific codegen mixins. Constant/function/global bitcasts must use the
same boundary through `bitcast_value()`, mapping to
`llvm::ConstantExpr::getBitCast(...)` rather than direct llvmlite value methods.
Symbol attributes are also owned by the provider boundary: feature-specific
codegen must call `set_linkage()`, `set_global_constant()`, and
`set_initializer()` instead of assigning llvmlite-specific `.linkage`,
`.global_constant`, or `.initializer` fields. Those calls map to
`llvm::GlobalValue::setLinkage(...)`,
`llvm::GlobalVariable::setConstant(...)`, and
`llvm::GlobalVariable::setInitializer(...)` in the future C++ producer. Basic
block creation is likewise routed through the boundary with
`append_basic_block()`, mapping to `llvm::BasicBlock::Create(context, name,
function)` instead of feature mixins calling llvmlite
`Function.append_basic_block(...)` directly. Constant GEP expressions used for
global table initializers use `gep_value()`, mapping to
`llvm::ConstantExpr::getGetElementPtr(...)`, so vtable and witness-table code
does not depend on llvmlite value helper methods. Reading LLVM function
parameters uses `function_args()`, mapping to iteration over
`llvm::Function::args()`, instead of feature mixins depending on llvmlite's
`Function.args` container API. Reading LLVM function parameter types uses
`function_arg_types()`, mapping to
`llvm::Function::getFunctionType()->params()`, instead of depending on
llvmlite's `Function.function_type.args` shape. Reading LLVM function return
types uses `function_return_type()`, mapping to
`llvm::Function::getFunctionType()->getReturnType()`, instead of depending on
llvmlite's `Function.function_type.return_type` layout. Direct `FunctionType`
shape reads use `function_type_arg_types()` and
`function_type_return_type()`, mapping to `llvm::FunctionType::params()` and
`llvm::FunctionType::getReturnType()`, so callable/vref/EH code does not depend
on llvmlite's `FunctionType.args` or `FunctionType.return_type` fields. Builder
state reads use `_current_block()`, `_current_function()`,
`_block_is_terminated()`, and `_block_name()`, mapping llvmlite
`builder.block`, `builder.function` / `builder.block.function`,
`block.is_terminated`, and `block.name` reads to `llvm::IRBuilder<>::GetInsertBlock()`,
`llvm::IRBuilder<>::GetInsertBlock()->getParent()`,
`llvm::BasicBlock::getTerminator()`, and `llvm::BasicBlock::getName()`.
Control-flow terminators use `_branch()`, `_cbranch()`, `_ret()`,
`_ret_void()`, and `_unreachable()`, mapping llvmlite builder calls to
`llvm::IRBuilder<>::CreateBr(...)`,
`llvm::IRBuilder<>::CreateCondBr(...)`, `llvm::IRBuilder<>::CreateRet(...)`,
`llvm::IRBuilder<>::CreateRetVoid()`, and
`llvm::IRBuilder<>::CreateUnreachable()`.
Builder-level pointer casts and address calculations use `_bitcast()` and
`_gep()`, backed by `builder_bitcast()` and `builder_gep()` on the provider
contract. They map llvmlite instruction-builder calls to
`llvm::IRBuilder<>::CreateBitCast(...)` and
`llvm::IRBuilder<>::CreateGEP(...)`, so feature-specific emitters do not depend
on the concrete Python builder object's method surface for pointer adjustment,
runtime pointer coercion, string loops, or container/vref addressing.

Completion evidence:

- `cyc.codegen` no longer imports `llvmlite.ir`;
- source audit rejects all `llvmlite` imports outside explicitly quarantined
  historical tests or migration fixtures;
- compiler output remains verifier-clean under the native LLVM parser.

## 10. Test Strategy

Use `unittest`.

Required tests:

- native ABI smoke: create/destroy engine;
- native parse/link/verify replacement for `link_support_into_module()`;
- native optimization replacement for `optimize_ir()`;
- native object emission replacement for `emit_object()`;
- non-EH `main() -> int64` execution;
- repeated execution in one Python process;
- missing `main` error;
- invalid IR error;
- simple print/support function execution;
- Cy EH probe success/failure shape;
- `try/except` JIT execution;
- `try/finally` cleanup execution;
- uncaught exception reports error instead of crashing;
- strict mode failure when LLJIT is unavailable or EH probe fails;
- source audit forbidding `llvmlite.binding` in `cyc.support` and
  `cyc.optimization` after backend replacement;
- source audit forbidding external compiler/linker/archive subprocesses in
  strict `cy run`;
- source audit forbidding `llvmlite.ir` after producer-side replacement;
- profiler event names and selected backend.

Tests that require platform EH support should skip with an explicit reason when
the probe reports unsupported.

## 11. Migration Impact on Existing `lljit` Code

Already-written generic package code can be kept temporarily, but it should no
longer define the implementation target.

Recommended cleanup path:

1. Add the narrow Cy ABI alongside existing code.
2. Make Cy tests exercise only the narrow ABI.
3. Stop expanding public `lljit.orc` coverage.
4. After Cy integration is stable, decide whether to delete generic public APIs,
   keep them as private experiments, or split them out.

The important rule is that new work must reduce Cy integration risk. It should
not chase ORC API completeness unless Cy directly needs that capability.

## 12. Resolved Decisions and Clarifications

1. The `lljit` submodule owns the replacement interface for Cy's LLVM backend.
   - `lljit` exposes and lightly wraps the native LLVM / ORC / LLJIT operations
     that replace `llvmlite`'s role.
   - `cyc` owns compiler orchestration, backend selection, profiler events, and
     Cy-specific policy.

2. Support IR does not have to remain linked into each JIT module.
   - "Support IR" means the LLVM IR generated from Cy's C++ runtime support
     sources, currently cached as `support/support.ll`.
   - The old model links that IR into every user module. This is rejected for
     the new backend because it repeats parse/link work on the cold path.
   - The new backend should expose support runtime functions as native process
     symbols first. Package-built bitcode/object/archive inputs are allowed only
     if they are cached or backend-owned, not reparsed/relinked per run.
   - The deciding rule is predictable `cy run` latency under the no-`clang`
     constraint.

3. `cy build` must also avoid `clang++` and external linker subprocesses.
   - Compile/object emission should use LLVM native APIs through `lljit`.
   - Linking should happen inside the Cy process through LLVM/LLD in-process APIs
     or a Cy-owned native linking layer.
   - On macOS, the first concrete linker path is the conditional
     `lld::macho::link(...)` implementation inside `lljit_native`; builds
     without LLD must report unavailable rather than spawning external tools.
   - ORC/LLJIT is the right model for `cy run` in-memory execution. File output
     for `cy build` may use LLVM object emission plus in-process LLD rather than
     LLJIT directly.

4. Producer-side replacement means removing `llvmlite.ir` from code generation.
   - Today `cyc.codegen.*` uses `llvmlite.ir` to construct LLVM IR text.
   - ORC/LLJIT consumes LLVM IR or objects; it is not an IR builder.
   - In the final C++ compiler, this should use LLVM's official C++ APIs:
     `LLVMContext`, `Module`, `IRBuilder<>`, `Type`, `Function`,
     `BasicBlock`, verifier, and pass manager.
   - That is not repeating LLVM's IR builder; it is using LLVM's normal C++
     frontend API.
   - Before the C++ compiler migration, avoid a large Python IRBuilder rewrite.
     Any textual or native helper should be small, temporary, and scoped to the
     current Cy codegen patterns.
