"""Bind engine, layer, and generator APIs to their ctypes signatures."""

from __future__ import annotations

import ctypes

from lljit._loader_types import (
    DefinitionGeneratorCallback,
    DynamicLibrarySymbolPredicateCallback,
    EngineOptions,
    IRLayerNotifyCompiledCallback,
    IRTransformCallback,
    NativeEHCapabilities,
    NativeIRManglingOptions,
    NotifyCreatedCallback,
    ObjectCacheGetCallback,
    ObjectCacheNotifyCallback,
    ObjectTransformCallback,
    StringResult,
)

def bind_engine_api(lib: ctypes.CDLL) -> None:
    """Bind engine, layer, and generator APIs in declaration order."""

    lib.lljit_engine_create.argtypes = [ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_engine_create.restype = ctypes.c_void_p

    lib.lljit_engine_create_with_options.argtypes = [
        ctypes.POINTER(EngineOptions),
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_create_with_options.restype = ctypes.c_void_p

    lib.lljit_engine_create_with_jtmb.argtypes = [
        ctypes.POINTER(EngineOptions),
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_create_with_jtmb.restype = ctypes.c_void_p

    lib.lljit_engine_create_with_object_cache.argtypes = [
        ctypes.POINTER(EngineOptions),
        ctypes.c_void_p,
        ObjectCacheGetCallback,
        ObjectCacheNotifyCallback,
        NotifyCreatedCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_create_with_object_cache.restype = ctypes.c_void_p

    lib.lljit_lazy_engine_create.argtypes = [
        ctypes.POINTER(EngineOptions),
        ctypes.c_void_p,
        NotifyCreatedCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_lazy_engine_create.restype = ctypes.c_void_p

    lib.lljit_lazy_engine_create_with_object_cache.argtypes = [
        ctypes.POINTER(EngineOptions),
        ctypes.c_void_p,
        ObjectCacheGetCallback,
        ObjectCacheNotifyCallback,
        NotifyCreatedCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_lazy_engine_create_with_object_cache.restype = ctypes.c_void_p

    lib.lljit_engine_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_engine_destroy.restype = None

    lib.lljit_engine_target_triple.argtypes = [ctypes.c_void_p]

    lib.lljit_engine_target_triple.restype = ctypes.c_char_p

    lib.lljit_engine_data_layout.argtypes = [ctypes.c_void_p]

    lib.lljit_engine_data_layout.restype = ctypes.c_char_p

    lib.lljit_engine_main_jitdylib_name.argtypes = [ctypes.c_void_p]

    lib.lljit_engine_main_jitdylib_name.restype = ctypes.c_char_p

    lib.lljit_engine_eh_capabilities.argtypes = [ctypes.c_void_p]

    lib.lljit_engine_eh_capabilities.restype = NativeEHCapabilities

    lib.lljit_engine_has_platform_support.argtypes = [ctypes.c_void_p]

    lib.lljit_engine_has_platform_support.restype = ctypes.c_int

    lib.lljit_engine_initialize_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_initialize_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_deinitialize_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_deinitialize_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_set_object_transform.argtypes = [
        ctypes.c_void_p,
        ObjectTransformCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_set_object_transform.restype = ctypes.c_int

    lib.lljit_engine_set_ir_transform.argtypes = [
        ctypes.c_void_p,
        IRTransformCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_set_ir_transform.restype = ctypes.c_int

    lib.lljit_engine_execution_session.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_engine_execution_session.restype = ctypes.c_void_p

    lib.lljit_engine_create_mangle_and_interner.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_engine_create_mangle_and_interner.restype = ctypes.c_void_p

    lib.lljit_engine_ir_compile_layer.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_engine_ir_compile_layer.restype = ctypes.c_void_p

    lib.lljit_engine_ir_transform_layer.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_engine_ir_transform_layer.restype = ctypes.c_void_p

    lib.lljit_engine_object_transform_layer.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_engine_object_transform_layer.restype = ctypes.c_void_p

    lib.lljit_engine_object_linking_layer.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_engine_object_linking_layer.restype = ctypes.c_void_p

    lib.lljit_ir_layer_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_ir_layer_destroy.restype = None

    lib.lljit_ir_layer_kind.argtypes = [ctypes.c_void_p]

    lib.lljit_ir_layer_kind.restype = ctypes.c_char_p

    lib.lljit_ir_layer_is_closed.argtypes = [ctypes.c_void_p]

    lib.lljit_ir_layer_is_closed.restype = ctypes.c_int

    lib.lljit_ir_layer_get_clone_to_new_context_on_emit.argtypes = [ctypes.c_void_p]

    lib.lljit_ir_layer_get_clone_to_new_context_on_emit.restype = ctypes.c_int

    lib.lljit_ir_layer_set_clone_to_new_context_on_emit.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_ir_layer_set_clone_to_new_context_on_emit.restype = ctypes.c_int

    lib.lljit_ir_compile_layer_set_notify_compiled.argtypes = [
        ctypes.c_void_p,
        IRLayerNotifyCompiledCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_ir_compile_layer_set_notify_compiled.restype = ctypes.c_int

    lib.lljit_ir_compile_layer_compiler.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_ir_compile_layer_compiler.restype = ctypes.c_void_p

    lib.lljit_ir_compiler_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_ir_compiler_destroy.restype = None

    lib.lljit_ir_compiler_is_closed.argtypes = [ctypes.c_void_p]

    lib.lljit_ir_compiler_is_closed.restype = ctypes.c_int

    lib.lljit_ir_compiler_kind.argtypes = [ctypes.c_void_p]

    lib.lljit_ir_compiler_kind.restype = ctypes.c_char_p

    lib.lljit_ir_compiler_mangling_options.argtypes = [ctypes.c_void_p]

    lib.lljit_ir_compiler_mangling_options.restype = NativeIRManglingOptions

    lib.lljit_object_layer_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_object_layer_destroy.restype = None

    lib.lljit_object_layer_kind.argtypes = [ctypes.c_void_p]

    lib.lljit_object_layer_kind.restype = ctypes.c_char_p

    lib.lljit_object_layer_is_closed.argtypes = [ctypes.c_void_p]

    lib.lljit_object_layer_is_closed.restype = ctypes.c_int

    lib.lljit_object_layer_is_jitlink.argtypes = [ctypes.c_void_p]

    lib.lljit_object_layer_is_jitlink.restype = ctypes.c_int

    lib.lljit_object_layer_plugin_capabilities.argtypes = [ctypes.c_void_p]

    lib.lljit_object_layer_plugin_capabilities.restype = StringResult

    lib.lljit_object_linking_layer_set_override_object_flags_with_responsibility_flags.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_object_linking_layer_set_override_object_flags_with_responsibility_flags.restype = ctypes.c_int

    lib.lljit_object_linking_layer_set_auto_claim_responsibility_for_object_symbols.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_object_linking_layer_set_auto_claim_responsibility_for_object_symbols.restype = ctypes.c_int

    lib.lljit_object_linking_layer_add_eh_frame_registration_plugin.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_object_linking_layer_add_eh_frame_registration_plugin.restype = ctypes.c_void_p

    lib.lljit_object_linking_layer_add_unwind_info_registration_plugin.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_object_linking_layer_add_unwind_info_registration_plugin.restype = ctypes.c_void_p

    lib.lljit_object_linking_layer_plugin_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_object_linking_layer_plugin_destroy.restype = None

    lib.lljit_object_linking_layer_plugin_is_closed.argtypes = [ctypes.c_void_p]

    lib.lljit_object_linking_layer_plugin_is_closed.restype = ctypes.c_int

    lib.lljit_object_linking_layer_plugin_kind.argtypes = [ctypes.c_void_p]

    lib.lljit_object_linking_layer_plugin_kind.restype = ctypes.c_char_p

    lib.lljit_object_linking_layer_plugin_remove.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_object_linking_layer_plugin_remove.restype = ctypes.c_int

    lib.lljit_engine_create_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_create_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_clear_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_clear_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_main_jitdylib.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_engine_main_jitdylib.restype = ctypes.c_void_p

    lib.lljit_engine_process_symbols_jitdylib.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_engine_process_symbols_jitdylib.restype = ctypes.c_void_p

    lib.lljit_engine_platform_jitdylib.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_engine_platform_jitdylib.restype = ctypes.c_void_p

    lib.lljit_engine_load_platform_dynamic_library.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_load_platform_dynamic_library.restype = ctypes.c_void_p

    lib.lljit_engine_create_jitdylib_handle.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_create_jitdylib_handle.restype = ctypes.c_void_p

    lib.lljit_engine_get_jitdylib_handle.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_get_jitdylib_handle.restype = ctypes.c_void_p

    lib.lljit_jitdylib_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_jitdylib_destroy.restype = None

    lib.lljit_jitdylib_name.argtypes = [ctypes.c_void_p]

    lib.lljit_jitdylib_name.restype = ctypes.c_char_p

    lib.lljit_jitdylib_clear.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_jitdylib_clear.restype = ctypes.c_int

    lib.lljit_jitdylib_set_link_order.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_set_link_order.restype = ctypes.c_int

    lib.lljit_jitdylib_add_to_link_order.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_to_link_order.restype = ctypes.c_int

    lib.lljit_jitdylib_replace_in_link_order.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_replace_in_link_order.restype = ctypes.c_int

    lib.lljit_jitdylib_remove_from_link_order.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_remove_from_link_order.restype = ctypes.c_int

    lib.lljit_jitdylib_link_order_names.argtypes = [ctypes.c_void_p]

    lib.lljit_jitdylib_link_order_names.restype = ctypes.c_char_p

    lib.lljit_jitdylib_dfs_link_order_names.argtypes = [ctypes.c_void_p]

    lib.lljit_jitdylib_dfs_link_order_names.restype = StringResult

    lib.lljit_jitdylib_reverse_dfs_link_order_names.argtypes = [ctypes.c_void_p]

    lib.lljit_jitdylib_reverse_dfs_link_order_names.restype = StringResult

    lib.lljit_jitdylib_dump.argtypes = [ctypes.c_void_p]

    lib.lljit_jitdylib_dump.restype = StringResult

    lib.lljit_jitdylib_remove_symbols.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_remove_symbols.restype = ctypes.c_int

    lib.lljit_jitdylib_add_process_symbols_generator.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        DynamicLibrarySymbolPredicateCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_process_symbols_generator.restype = ctypes.c_void_p

    lib.lljit_jitdylib_add_dynamic_library_generator.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        DynamicLibrarySymbolPredicateCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_dynamic_library_generator.restype = ctypes.c_void_p

    lib.lljit_jitdylib_add_callback_generator.argtypes = [
        ctypes.c_void_p,
        DefinitionGeneratorCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_callback_generator.restype = ctypes.c_void_p

    lib.lljit_jitdylib_add_reexports_generator.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        DynamicLibrarySymbolPredicateCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_reexports_generator.restype = ctypes.c_void_p

    lib.lljit_jitdylib_add_static_library_generator_file.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_static_library_generator_file.restype = ctypes.c_void_p

    lib.lljit_jitdylib_add_static_library_generator.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_static_library_generator.restype = ctypes.c_void_p

    lib.lljit_definition_generator_remove.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_definition_generator_remove.restype = ctypes.c_int

    lib.lljit_definition_generator_is_closed.argtypes = [ctypes.c_void_p]

    lib.lljit_definition_generator_is_closed.restype = ctypes.c_int

    lib.lljit_definition_generator_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_definition_generator_destroy.restype = None
