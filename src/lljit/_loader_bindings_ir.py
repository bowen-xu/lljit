"""Bind build metadata and Cy IR APIs to their ctypes signatures."""

from __future__ import annotations

import ctypes

from lljit._loader_types import (
    BytesResult,
    StringResult,
    U64Result,
)

def bind_ir_api(lib: ctypes.CDLL) -> None:
    """Bind build metadata and Cy IR APIs in declaration order."""

    lib.lljit_native_abi_version.restype = ctypes.c_uint32

    lib.lljit_native_package_version.restype = ctypes.c_char_p

    lib.lljit_native_build_type.restype = ctypes.c_char_p

    lib.lljit_native_compiler_id.restype = ctypes.c_char_p

    lib.lljit_native_compiler_version.restype = ctypes.c_char_p

    lib.lljit_llvm_config_path.restype = ctypes.c_char_p

    lib.lljit_llvm_version.restype = ctypes.c_char_p

    lib.lljit_llvm_version_major.restype = ctypes.c_uint32

    lib.lljit_llvm_version_minor.restype = ctypes.c_uint32

    lib.lljit_llvm_version_patch.restype = ctypes.c_uint32

    lib.lljit_default_triple.restype = ctypes.c_char_p

    lib.lljit_supported_targets.restype = StringResult

    lib.lljit_cy_support_runtime_symbols.restype = StringResult

    lib.lljit_cy_support_runtime_info.restype = StringResult

    lib.lljit_verify_ir.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
    ]

    lib.lljit_verify_ir.restype = StringResult

    lib.lljit_optimize_ir.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int,
    ]

    lib.lljit_optimize_ir.restype = StringResult

    lib.lljit_link_ir_modules.argtypes = [
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_int,
    ]

    lib.lljit_link_ir_modules.restype = StringResult

    lib.lljit_emit_object.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int,
    ]

    lib.lljit_emit_object.restype = BytesResult

    lib.lljit_cy_ir_builder_probe.restype = StringResult

    lib.lljit_cy_ir_context_create.restype = ctypes.c_void_p

    lib.lljit_cy_ir_context_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_context_destroy.restype = None

    lib.lljit_cy_ir_type_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_type_destroy.restype = None

    lib.lljit_cy_ir_type_is_int.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_type_is_int.restype = ctypes.c_int

    lib.lljit_cy_ir_type_is_float.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_type_is_float.restype = ctypes.c_int

    lib.lljit_cy_ir_type_is_double.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_type_is_double.restype = ctypes.c_int

    lib.lljit_cy_ir_type_is_pointer.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_type_is_pointer.restype = ctypes.c_int

    lib.lljit_cy_ir_type_is_array.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_type_is_array.restype = ctypes.c_int

    lib.lljit_cy_ir_type_is_literal_struct.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_type_is_literal_struct.restype = ctypes.c_int

    lib.lljit_cy_ir_type_is_void.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_type_is_void.restype = ctypes.c_int

    lib.lljit_cy_ir_type_is_function.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_type_is_function.restype = ctypes.c_int

    lib.lljit_cy_ir_type_int_width.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_type_int_width.restype = U64Result

    lib.lljit_cy_ir_type_pointee_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_type_pointee_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_type_element_count.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_type_element_count.restype = U64Result

    lib.lljit_cy_ir_type_element_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_type_element_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_value_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_value_destroy.restype = None

    lib.lljit_cy_ir_value_is_function.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_value_is_function.restype = ctypes.c_int

    lib.lljit_cy_ir_value_is_global_variable.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_value_is_global_variable.restype = ctypes.c_int

    lib.lljit_cy_ir_value_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_value_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_value_name.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_value_name.restype = StringResult

    lib.lljit_cy_ir_value_set_name.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_value_set_name.restype = ctypes.c_int

    lib.lljit_cy_ir_function_is_declaration.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_function_is_declaration.restype = ctypes.c_int

    lib.lljit_cy_ir_module_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_module_destroy.restype = None

    lib.lljit_cy_ir_block_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_block_destroy.restype = None

    lib.lljit_cy_ir_builder_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_builder_destroy.restype = None

    lib.lljit_cy_ir_int_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_int_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_float_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_float_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_double_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_double_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_pointer_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_pointer_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_array_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_array_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_literal_struct_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_literal_struct_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_void_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_void_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_function_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_function_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_function_type_arg_count.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_function_type_arg_count.restype = U64Result

    lib.lljit_cy_ir_function_type_arg_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_function_type_arg_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_function_type_return_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_function_type_return_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_module_create.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_module_create.restype = ctypes.c_void_p

    lib.lljit_cy_ir_module_set_triple.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_module_set_triple.restype = ctypes.c_int

    lib.lljit_cy_ir_module_ir.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_module_ir.restype = StringResult

    lib.lljit_cy_ir_module_find_global.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_module_find_global.restype = ctypes.c_void_p

    lib.lljit_cy_ir_module_get_global.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_module_get_global.restype = ctypes.c_void_p

    lib.lljit_cy_ir_const_int.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_const_int.restype = ctypes.c_void_p

    lib.lljit_cy_ir_const_null.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_const_null.restype = ctypes.c_void_p

    lib.lljit_cy_ir_const_float.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_double,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_const_float.restype = ctypes.c_void_p

    lib.lljit_cy_ir_const_bytes.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_const_bytes.restype = ctypes.c_void_p

    lib.lljit_cy_ir_const_aggregate.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_const_aggregate.restype = ctypes.c_void_p

    lib.lljit_cy_ir_const_bitcast.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_const_bitcast.restype = ctypes.c_void_p

    lib.lljit_cy_ir_const_gep.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_const_gep.restype = ctypes.c_void_p

    lib.lljit_cy_ir_function_create.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_function_create.restype = ctypes.c_void_p

    lib.lljit_cy_ir_function_arg_count.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_function_arg_count.restype = U64Result

    lib.lljit_cy_ir_function_arg.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_function_arg.restype = ctypes.c_void_p

    lib.lljit_cy_ir_function_arg_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_function_arg_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_function_return_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_function_return_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_global_variable_create.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_global_variable_create.restype = ctypes.c_void_p

    lib.lljit_cy_ir_value_set_linkage.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_value_set_linkage.restype = ctypes.c_int

    lib.lljit_cy_ir_function_set_personality.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_function_set_personality.restype = ctypes.c_int

    lib.lljit_cy_ir_function_add_attribute.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_function_add_attribute.restype = ctypes.c_int

    lib.lljit_cy_ir_global_set_constant.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_global_set_constant.restype = ctypes.c_int

    lib.lljit_cy_ir_global_set_initializer.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_global_set_initializer.restype = ctypes.c_int

    lib.lljit_cy_ir_append_basic_block.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_append_basic_block.restype = ctypes.c_void_p

    lib.lljit_cy_ir_block_name.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_block_name.restype = StringResult

    lib.lljit_cy_ir_block_is_terminated.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_block_is_terminated.restype = U64Result

    lib.lljit_cy_ir_block_is_empty.argtypes = [ctypes.c_void_p]

    lib.lljit_cy_ir_block_is_empty.restype = U64Result

    lib.lljit_cy_ir_builder_at.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_at.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_position_at_end.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_position_at_end.restype = ctypes.c_int

    lib.lljit_cy_ir_builder_current_block.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_current_block.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_current_function.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_current_function.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_return.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_return.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_return_void.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_return_void.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_unreachable.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_unreachable.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_branch.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_branch.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_conditional_branch.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_conditional_branch.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_switch.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_switch.restype = ctypes.c_void_p

    lib.lljit_cy_ir_switch_add_case.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_switch_add_case.restype = ctypes.c_int

    lib.lljit_cy_ir_builder_alloca.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_alloca.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_load.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_load.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_store.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_store.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_bitcast.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_bitcast.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_gep.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_gep.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_extract_value.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_extract_value.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_insert_value.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_insert_value.restype = ctypes.c_void_p

    for _cy_ir_binary_name in (
        "add",
        "sub",
        "mul",
        "fadd",
        "fsub",
        "fmul",
        "fdiv",
        "sdiv",
        "udiv",
        "srem",
        "urem",
        "and",
        "or",
        "xor",
        "shl",
        "lshr",
        "ashr",
    ):
        _cy_ir_binary = getattr(lib, f"lljit_cy_ir_builder_{_cy_ir_binary_name}")
        _cy_ir_binary.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        _cy_ir_binary.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_not.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_not.restype = ctypes.c_void_p

    for _cy_ir_cmp_name in (
        "icmp_signed",
        "icmp_unsigned",
        "fcmp_ordered",
    ):
        _cy_ir_cmp = getattr(lib, f"lljit_cy_ir_builder_{_cy_ir_cmp_name}")
        _cy_ir_cmp.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        _cy_ir_cmp.restype = ctypes.c_void_p

    for _cy_ir_cast_name in (
        "inttoptr",
        "ptrtoint",
        "zext",
        "sext",
        "trunc",
        "sitofp",
        "uitofp",
        "fptrunc",
        "fpext",
    ):
        _cy_ir_cast = getattr(lib, f"lljit_cy_ir_builder_{_cy_ir_cast_name}")
        _cy_ir_cast.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        _cy_ir_cast.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_select.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_select.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_phi.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_phi.restype = ctypes.c_void_p

    lib.lljit_cy_ir_phi_add_incoming.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_phi_add_incoming.restype = ctypes.c_int

    lib.lljit_cy_ir_builder_call.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_call.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_invoke.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_invoke.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_landingpad.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_landingpad.restype = ctypes.c_void_p

    lib.lljit_cy_ir_landingpad_add_catch_clause.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_landingpad_add_catch_clause.restype = ctypes.c_int

    lib.lljit_cy_ir_builder_resume.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cy_ir_builder_resume.restype = ctypes.c_void_p

    lib.lljit_cy_ir_debug_builder_create.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_debug_builder_create.restype = ctypes.c_void_p

    lib.lljit_cy_ir_debug_builder_finalize.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_debug_builder_finalize.restype = ctypes.c_int

    lib.lljit_cy_ir_debug_builder_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_debug_builder_destroy.restype = None

    lib.lljit_cy_ir_di_scope_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_di_scope_destroy.restype = None

    lib.lljit_cy_ir_di_type_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_di_type_destroy.restype = None

    lib.lljit_cy_ir_debug_default_file.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_debug_default_file.restype = ctypes.c_void_p

    lib.lljit_cy_ir_debug_file.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_debug_file.restype = ctypes.c_void_p

    lib.lljit_cy_ir_debug_basic_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_debug_basic_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_debug_pointer_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_debug_pointer_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_debug_array_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_debug_array_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_debug_struct_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_debug_struct_type.restype = ctypes.c_void_p

    lib.lljit_cy_ir_debug_function.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_debug_function.restype = ctypes.c_void_p

    lib.lljit_cy_ir_builder_set_debug_location.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_set_debug_location.restype = ctypes.c_int

    lib.lljit_cy_ir_builder_clear_debug_location.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_clear_debug_location.restype = ctypes.c_int

    lib.lljit_cy_ir_debug_declare_local.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_debug_declare_local.restype = ctypes.c_int
