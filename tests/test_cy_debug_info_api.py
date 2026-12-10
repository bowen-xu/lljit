"""Tests for the narrow Cy DWARF DIBuilder C ABI in lljit."""

from __future__ import annotations

import ctypes
from pathlib import Path

import lljit
from lljit import _loader


def _check_no_error(err: ctypes.c_void_p) -> None:
    if err.value:
        raise AssertionError(_loader.take_error_message(err))


def test_cy_debug_info_api_emits_verified_dwarf_sections(tmp_path: Path) -> None:
    lib = _loader.native()
    ctx = lib.lljit_cy_ir_context_create()
    assert ctx
    dib = None
    default_file = None
    fn_scope = None
    i64_di = None
    struct_di = None
    mod = None
    builder = None
    entry = None
    i64_ty = None
    ptr_ty = None
    struct_ty = None
    fn_ty = None
    fn_val = None
    alloca_val = None
    const_val = None
    store_val = None
    load_val = None
    ret_val = None
    try:
        err = ctypes.c_void_p()
        mod = lib.lljit_cy_ir_module_create(ctx, b"dbg_demo", ctypes.byref(err))
        _check_no_error(err)
        triple = lljit.default_triple().encode("utf-8")
        assert lib.lljit_cy_ir_module_set_triple(mod, triple, ctypes.byref(err)) == 1
        _check_no_error(err)

        dib = lib.lljit_cy_ir_debug_builder_create(
            mod,
            b"demo.cy",
            str(tmp_path).encode("utf-8"),
            b"cyc-test",
            0,
            ctypes.byref(err),
        )
        _check_no_error(err)
        assert dib

        default_file = lib.lljit_cy_ir_debug_default_file(dib, ctypes.byref(err))
        _check_no_error(err)

        # DW_ATE_signed = 0x05
        i64_di = lib.lljit_cy_ir_debug_basic_type(dib, b"int64", 64, 5, ctypes.byref(err))
        _check_no_error(err)

        i64_ty = lib.lljit_cy_ir_int_type(ctx, 64, ctypes.byref(err))
        _check_no_error(err)
        ptr_ty = lib.lljit_cy_ir_pointer_type(ctx, i64_ty, ctypes.byref(err))
        _check_no_error(err)
        elem_ir = (ctypes.c_void_p * 2)(ptr_ty, i64_ty)
        struct_ty = lib.lljit_cy_ir_literal_struct_type(ctx, elem_ir, 2, ctypes.byref(err))
        _check_no_error(err)

        ptr_di = lib.lljit_cy_ir_debug_pointer_type(dib, i64_di, b"ptr", ctypes.byref(err))
        _check_no_error(err)
        member_names = (ctypes.c_char_p * 2)(b"ptr", b"len")
        member_dis = (ctypes.c_void_p * 2)(ptr_di, i64_di)
        struct_di = lib.lljit_cy_ir_debug_struct_type(
            dib,
            default_file,
            b"str",
            1,
            struct_ty,
            member_names,
            member_dis,
            2,
            ctypes.byref(err),
        )
        _check_no_error(err)
        lib.lljit_cy_ir_di_type_destroy(ptr_di)

        fn_ty = lib.lljit_cy_ir_function_type(ctx, i64_ty, None, 0, ctypes.byref(err))
        _check_no_error(err)
        fn_val = lib.lljit_cy_ir_function_create(mod, fn_ty, b"main", ctypes.byref(err))
        _check_no_error(err)

        fn_scope = lib.lljit_cy_ir_debug_function(
            dib,
            default_file,
            fn_val,
            b"main",
            b"main",
            10,
            10,
            i64_di,
            None,
            0,
            0,
            0,
            ctypes.byref(err),
        )
        _check_no_error(err)

        entry = lib.lljit_cy_ir_append_basic_block(fn_val, b"entry", ctypes.byref(err))
        _check_no_error(err)
        builder = lib.lljit_cy_ir_builder_at(entry, ctypes.byref(err))
        _check_no_error(err)

        assert (
            lib.lljit_cy_ir_builder_set_debug_location(
                builder, fn_scope, 11, 5, ctypes.byref(err)
            )
            == 1
        )
        _check_no_error(err)

        alloca_val = lib.lljit_cy_ir_builder_alloca(
            builder, i64_ty, b"answer", ctypes.byref(err)
        )
        _check_no_error(err)
        assert (
            lib.lljit_cy_ir_debug_declare_local(
                dib,
                fn_scope,
                default_file,
                alloca_val,
                entry,
                b"answer",
                11,
                0,
                i64_di,
                ctypes.byref(err),
            )
            == 1
        )
        _check_no_error(err)

        const_val = lib.lljit_cy_ir_const_int(ctx, i64_ty, 42, ctypes.byref(err))
        _check_no_error(err)
        store_val = lib.lljit_cy_ir_builder_store(
            builder, const_val, alloca_val, ctypes.byref(err)
        )
        _check_no_error(err)
        load_val = lib.lljit_cy_ir_builder_load(
            builder, alloca_val, b"loaded", ctypes.byref(err)
        )
        _check_no_error(err)

        # line=0 represents synthetic compiler cleanup location under the subprogram scope
        assert (
            lib.lljit_cy_ir_builder_set_debug_location(
                builder, fn_scope, 0, 0, ctypes.byref(err)
            )
            == 1
        )
        _check_no_error(err)
        ret_val = lib.lljit_cy_ir_builder_return(builder, load_val, ctypes.byref(err))
        _check_no_error(err)

        assert lib.lljit_cy_ir_debug_builder_finalize(dib, ctypes.byref(err)) == 1
        _check_no_error(err)

        ir_res = lib.lljit_cy_ir_module_ir(mod)
        ir_text = _loader.take_string_result(ir_res)
        assert "!DICompileUnit" in ir_text
        assert "!DISubprogram" in ir_text
        assert "!DILocalVariable(name: \"answer\"" in ir_text
        lljit.verify_ir(ir_text)

        obj_path = tmp_path / "dbg_demo.o"
        lljit.emit_object_file(ir_text, str(obj_path), opt_level=0)
        inspection = lljit.inspect_object_file(str(obj_path))
        section_names = {sec.name for sec in inspection.sections}
        assert any("debug_info" in name for name in section_names)
        assert any("debug_line" in name for name in section_names)
    finally:
        for val_h in (ret_val, load_val, store_val, const_val, alloca_val, fn_val):
            if val_h:
                lib.lljit_cy_ir_value_destroy(val_h)
        if builder:
            lib.lljit_cy_ir_builder_destroy(builder)
        if entry:
            lib.lljit_cy_ir_block_destroy(entry)
        for ty_h in (fn_ty, struct_ty, ptr_ty, i64_ty):
            if ty_h:
                lib.lljit_cy_ir_type_destroy(ty_h)
        for di_ty in (struct_di, i64_di):
            if di_ty:
                lib.lljit_cy_ir_di_type_destroy(di_ty)
        for di_sc in (fn_scope, default_file):
            if di_sc:
                lib.lljit_cy_ir_di_scope_destroy(di_sc)
        if dib:
            lib.lljit_cy_ir_debug_builder_destroy(dib)
        if mod:
            lib.lljit_cy_ir_module_destroy(mod)
        lib.lljit_cy_ir_context_destroy(ctx)
