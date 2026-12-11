# LLJIT C ABI and ctypes binding standard

This standard complements the LLJIT native C++ standard. LLJIT uses a native C
library and Python `ctypes`; it does not use the
pybind11 registration, module initialization or binding-file conventions from
the generic pybind11 template.

## Boundary and layout

- Native declarations and C-compatible exported structures live in
  `src/native/c_api.h`; implementations stay in their existing feature-area
  `.cpp` files. Shared Python-side `ctypes.Structure` and callback definitions
  live in `src/lljit/_loader_types.py`, and API-domain function signatures are
  registered by the corresponding `_loader_bindings_*.py` binder through
  `_loader.py`. Higher-level ownership and behavior belong to the existing
  façade/backend components, not the signature binder.
- Preserve `extern "C"`, symbol spelling, calling convention, result/error
  layout, enum values and field order. Set exact `argtypes` and `restype` for
  each Python-exposed native function and make structures and callback
  signatures agree in width, signedness, pointer indirection and alignment.
- Expose only the narrow capabilities needed by Cy. Do not broaden the public
  ORC surface merely to avoid modeling a Cy-specific boundary.

## Version, ownership and callbacks

- Describe whether each pointer, buffer, handle, function address or callback is
  borrowed, owned or transferred; record nullability and the matching release
  operation. Preserve ownership distinctions such as owned string/byte results
  versus borrowed `c_char_p` data. Keep backing buffers and callback objects
  alive for the native use period, including asynchronous/reentrant callbacks.
- Any ABI layout, calling convention, callback signature or symbol capability
  change must specify producer/consumer and old/new binary compatibility. Use
  explicit version or capability checks where required and test mismatches;
  incrementing an ABI number alone does not establish safety.
- Define callback threading, error reporting and lifetime at the specific
  boundary. Do not assume a callback executes on the registering thread or that
  a Python exception can be propagated through a C callback; translate errors
  by the API's stated result/error channel.
- Python-facing exported operations must not let C++ exceptions unwind through
  `ctypes` or Python frames. Execute may-throw generated code through an
  appropriate native safe-entry boundary and report errors according to the
  existing result contract. This rule does not ban internal Cy throw/unwind
  within the native runtime and JIT; it preserves that separate contract.

## Validation

- Test the actual native library and Python binder together, including function
  signatures, structure layout where applicable, callbacks, ownership and
  release, error propagation, version/capability mismatch, and repeated or
  reentrant use where affected. Validate the library path and build identity so
  stale installed artifacts cannot masquerade as the changed provider.
- For EH changes, include generated Cy programs as well as direct C ABI and
  Python/ctypes tests; distinguish JIT execution from native object/executable
  linking and report the platform and ABI that were actually exercised.
- Run focused LLJIT tests first, then relevant LLJIT and Cy regression gates.
  Preserve current supported interfaces unless an authorized design explicitly
  changes them.
