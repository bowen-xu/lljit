"""IR and object layer handles."""

from __future__ import annotations

from lljit.orc._dylib import (
    IRCompiler,
)
from lljit.orc._common import (
    IRLayerNotifyCompiledCallback,
    InvalidStateError,
    _decode_native_string,
    _raise_native,
    _take_string_result,
    ctypes,
    dataclass,
    json,
    native,
)
from lljit.orc._target import (
    IRManglingOptions,
)

@dataclass(frozen=True)
class IRLayerInfo:
    """Stable diagnostic snapshot of an LLJIT-owned IR layer."""

    kind: str
    clone_to_new_context_on_emit: bool
    compiler_kind: str | None = None
    compiler_mangling_options: IRManglingOptions | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "clone_to_new_context_on_emit": self.clone_to_new_context_on_emit,
            "compiler_kind": self.compiler_kind,
            "compiler_mangling_options": (
                None if self.compiler_mangling_options is None else self.compiler_mangling_options.to_dict()
            ),
        }

class IRLayer:
    """Borrowed native ``llvm::orc::IRLayer`` handle owned by ``LLJIT``."""

    def __init__(self, handle: int, owner: "LLJIT") -> None:
        self._handle = ctypes.c_void_p(handle)
        self._owner = owner
        self._closed = False

    @property
    def closed(self) -> bool:
        return (
            self._closed
            or not self._handle
            or self._owner.closed
            or bool(native().lljit_ir_layer_is_closed(self._handle))
        )

    @property
    def kind(self) -> str:
        value = native().lljit_ir_layer_kind(self._require_open())
        return "" if value is None else value.decode("utf-8")

    @property
    def clone_to_new_context_on_emit(self) -> bool:
        return bool(native().lljit_ir_layer_get_clone_to_new_context_on_emit(self._require_open()))

    def set_clone_to_new_context_on_emit(self, enabled: bool) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_ir_layer_set_clone_to_new_context_on_emit(
            self._require_open(),
            int(bool(enabled)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set IRLayer clone-to-new-context flag")

    def set_notify_compiled(self, callback) -> None:
        """Set or clear an ``IRCompileLayer`` notify-compiled callback."""

        error = ctypes.c_void_p()
        if callback is None:
            ok = native().lljit_ir_compile_layer_set_notify_compiled(
                self._require_open(),
                IRLayerNotifyCompiledCallback(),
                None,
                ctypes.byref(error),
            )
            if not ok:
                _raise_native(error, "failed to clear IRCompileLayer notify-compiled callback")
            self._owner._ir_layer_notify_callbacks.pop(id(self), None)
            return

        def _callback(module_name, symbols, symbol_count, _user_data) -> int:
            try:
                name = _decode_native_string(module_name)
                symbol_names = tuple(
                    _decode_native_string(symbols[index])
                    for index in range(int(symbol_count))
                )
                callback(name, symbol_names)
                return 1
            except Exception:
                return 0

        native_callback = IRLayerNotifyCompiledCallback(_callback)
        ok = native().lljit_ir_compile_layer_set_notify_compiled(
            self._require_open(),
            native_callback,
            None,
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set IRCompileLayer notify-compiled callback")
        self._owner._ir_layer_notify_callbacks[id(self)] = (self, callback, native_callback)

    @property
    def compiler(self) -> IRCompiler:
        error = ctypes.c_void_p()
        handle = native().lljit_ir_compile_layer_compiler(self._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get IRCompileLayer compiler")
        return IRCompiler(handle, self._owner)

    def describe(self) -> IRLayerInfo:
        """Return a stable diagnostic snapshot for this borrowed IR layer."""

        kind = self.kind
        compiler_kind = None
        compiler_mangling_options = None
        if kind == "IRCompileLayer":
            compiler = self.compiler
            try:
                compiler_kind = compiler.kind
                compiler_mangling_options = compiler.mangling_options
            finally:
                compiler.close()
        return IRLayerInfo(
            kind=kind,
            clone_to_new_context_on_emit=self.clone_to_new_context_on_emit,
            compiler_kind=compiler_kind,
            compiler_mangling_options=compiler_mangling_options,
        )

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("IRLayer is closed")
        self._owner._require_open()
        return self._handle

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_ir_layer_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

class ObjectLinkingLayerPlugin:
    """Handle for a plugin installed on an LLJIT-owned ObjectLinkingLayer."""

    def __init__(self, handle: int, owner: "LLJIT") -> None:
        self._handle = ctypes.c_void_p(handle)
        self._owner = owner
        self._closed = False

    @property
    def closed(self) -> bool:
        return (
            self._closed
            or not self._handle
            or self._owner.closed
            or bool(native().lljit_object_linking_layer_plugin_is_closed(self._handle))
        )

    @property
    def kind(self) -> str:
        value = native().lljit_object_linking_layer_plugin_kind(self._require_open())
        return "" if value is None else value.decode("utf-8")

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("ObjectLinkingLayerPlugin is closed")
        self._owner._require_open()
        return self._handle

    def remove(self) -> None:
        error = ctypes.c_void_p()
        handle = self._require_open()
        ok = native().lljit_object_linking_layer_plugin_remove(handle, ctypes.byref(error))
        if not ok:
            _raise_native(error, "failed to remove ObjectLinkingLayer plugin")
        native().lljit_object_linking_layer_plugin_destroy(handle)
        self._handle = ctypes.c_void_p()
        self._closed = True

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_object_linking_layer_plugin_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

@dataclass(frozen=True)
class ObjectLayerPluginCapabilities:
    """Capability report for built-in object-linking-layer plugin creation."""

    is_object_linking_layer: bool
    supports_eh_frame_registration: bool
    supports_unwind_info_registration: bool
    eh_frame_message: str = ""
    unwind_info_message: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "is_object_linking_layer": self.is_object_linking_layer,
            "supports_eh_frame_registration": self.supports_eh_frame_registration,
            "supports_unwind_info_registration": self.supports_unwind_info_registration,
            "eh_frame_message": self.eh_frame_message,
            "unwind_info_message": self.unwind_info_message,
        }

    @classmethod
    def _from_json(cls, payload: str) -> "ObjectLayerPluginCapabilities":
        value = json.loads(payload)
        return cls(
            is_object_linking_layer=bool(value.get("is_object_linking_layer", False)),
            supports_eh_frame_registration=bool(value.get("supports_eh_frame_registration", False)),
            supports_unwind_info_registration=bool(value.get("supports_unwind_info_registration", False)),
            eh_frame_message=str(value.get("eh_frame_message", "")),
            unwind_info_message=str(value.get("unwind_info_message", "")),
        )

@dataclass(frozen=True)
class ObjectLayerInfo:
    """Stable diagnostic snapshot of an LLJIT-owned object layer."""

    kind: str
    is_jitlink: bool
    plugin_capabilities: ObjectLayerPluginCapabilities

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "is_jitlink": self.is_jitlink,
            "plugin_capabilities": self.plugin_capabilities.to_dict(),
        }

class ObjectLayer:
    """Borrowed native ``llvm::orc::ObjectLayer`` handle owned by ``LLJIT``."""

    def __init__(self, handle: int, owner: "LLJIT") -> None:
        self._handle = ctypes.c_void_p(handle)
        self._owner = owner
        self._closed = False

    @property
    def closed(self) -> bool:
        return (
            self._closed
            or not self._handle
            or self._owner.closed
            or bool(native().lljit_object_layer_is_closed(self._handle))
        )

    @property
    def kind(self) -> str:
        value = native().lljit_object_layer_kind(self._require_open())
        return "" if value is None else value.decode("utf-8")

    @property
    def is_jitlink(self) -> bool:
        return bool(native().lljit_object_layer_is_jitlink(self._require_open()))

    def plugin_capabilities(self) -> ObjectLayerPluginCapabilities:
        result = native().lljit_object_layer_plugin_capabilities(self._require_open())
        payload = _take_string_result(result, "failed to query ObjectLayer plugin capabilities")
        return ObjectLayerPluginCapabilities._from_json(payload)

    def describe(self) -> ObjectLayerInfo:
        """Return a stable diagnostic snapshot for this borrowed object layer."""

        return ObjectLayerInfo(
            kind=self.kind,
            is_jitlink=self.is_jitlink,
            plugin_capabilities=self.plugin_capabilities(),
        )

    def set_override_object_flags_with_responsibility_flags(self, enabled: bool) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_object_linking_layer_set_override_object_flags_with_responsibility_flags(
            self._require_open(),
            int(bool(enabled)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set ObjectLinkingLayer object-flag override")

    def set_auto_claim_responsibility_for_object_symbols(self, enabled: bool) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_object_linking_layer_set_auto_claim_responsibility_for_object_symbols(
            self._require_open(),
            int(bool(enabled)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set ObjectLinkingLayer auto-claim policy")

    def add_eh_frame_registration_plugin(self) -> ObjectLinkingLayerPlugin:
        error = ctypes.c_void_p()
        handle = native().lljit_object_linking_layer_add_eh_frame_registration_plugin(
            self._require_open(),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, "failed to add EHFrameRegistrationPlugin")
        return ObjectLinkingLayerPlugin(handle, self._owner)

    def add_unwind_info_registration_plugin(self) -> ObjectLinkingLayerPlugin:
        error = ctypes.c_void_p()
        handle = native().lljit_object_linking_layer_add_unwind_info_registration_plugin(
            self._require_open(),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, "failed to add UnwindInfoRegistrationPlugin")
        return ObjectLinkingLayerPlugin(handle, self._owner)

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("ObjectLayer is closed")
        self._owner._require_open()
        return self._handle

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_object_layer_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass
