#include "c_api.h"

#include <cstdint>
#include <cstring>
#include <sstream>
#include <string>

#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
#include "basic_types.hpp"
#include "eh.hpp"
#include "hash_table.hpp"
#include "list.hpp"
#include "memory.hpp"
#include "vref.hpp"

extern "C" void _print(cy_str_t value);
extern "C" cy_float64_t _time(void);
extern "C" cy_str_t _int8_to_str(int8_t value);
extern "C" cy_str_t _int16_to_str(int16_t value);
extern "C" cy_str_t _int32_to_str(int32_t value);
extern "C" cy_str_t _int64_to_str(int64_t value);
extern "C" cy_str_t _uint8_to_str(uint8_t value);
extern "C" cy_str_t _uint16_to_str(uint16_t value);
extern "C" cy_str_t _uint32_to_str(uint32_t value);
extern "C" cy_str_t _uint64_to_str(uint64_t value);
extern "C" cy_str_t _float32_to_str(float value);
extern "C" cy_str_t _float64_to_str(double value);
extern "C" cy_str_t _bool_to_str(bool value);
extern "C" cy_str_t _str_to_str(cy_str_t value);
extern "C" int __cy_personality_v0(...);
#endif

#ifndef LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCES
#define LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCES ""
#endif

#ifndef LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCE_HASH
#define LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCE_HASH ""
#endif

namespace {

char *copy_c_string(const std::string &value)
{
    auto *copy = new char[value.size() + 1];
    std::memcpy(copy, value.c_str(), value.size() + 1);
    return copy;
}

void append_json_string(std::ostringstream &out, std::string_view value)
{
    out << '"';
    for (char ch : value)
    {
        switch (ch)
        {
        case '"':
            out << "\\\"";
            break;
        case '\\':
            out << "\\\\";
            break;
        case '\b':
            out << "\\b";
            break;
        case '\f':
            out << "\\f";
            break;
        case '\n':
            out << "\\n";
            break;
        case '\r':
            out << "\\r";
            break;
        case '\t':
            out << "\\t";
            break;
        default:
            if (static_cast<unsigned char>(ch) < 0x20)
            {
                constexpr char hex[] = "0123456789abcdef";
                out << "\\u00" << hex[(ch >> 4) & 0x0f] << hex[ch & 0x0f];
            }
            else
            {
                out << ch;
            }
            break;
        }
    }
    out << '"';
}

void append_csv_json_array(std::ostringstream &out, std::string_view csv)
{
    out << '[';
    size_t start = 0;
    bool first = true;
    while (start <= csv.size())
    {
        const auto end = csv.find(',', start);
        const auto item = csv.substr(start, end == std::string_view::npos ? std::string_view::npos : end - start);
        if (!item.empty())
        {
            if (!first)
                out << ',';
            first = false;
            append_json_string(out, item);
        }
        if (end == std::string_view::npos)
            break;
        start = end + 1;
    }
    out << ']';
}

uint64_t csv_item_count(std::string_view csv)
{
    if (csv.empty())
        return 0;
    uint64_t count = 0;
    size_t start = 0;
    while (start <= csv.size())
    {
        const auto end = csv.find(',', start);
        if (!csv.substr(start, end == std::string_view::npos ? std::string_view::npos : end - start).empty())
            ++count;
        if (end == std::string_view::npos)
            break;
        start = end + 1;
    }
    return count;
}

} // namespace

#define LLJIT_CY_FUNCTION_ADDRESS(function) static_cast<uint64_t>(reinterpret_cast<uintptr_t>(function))
#define LLJIT_CY_OBJECT_ADDRESS(object) static_cast<uint64_t>(reinterpret_cast<uintptr_t>(object))

extern "C" {

lljit_result_string_t lljit_cy_support_runtime_symbols(void)
{
    std::ostringstream out;
    out << "{\"available\":";
#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
    out << "true,\"symbols\":{";
    bool first = true;
    auto append_symbol = [&](std::string_view name, uint64_t address) {
        if (!first)
            out << ',';
        first = false;
        append_json_string(out, name);
        out << ':' << address;
    };

    append_symbol("_print", LLJIT_CY_FUNCTION_ADDRESS(&_print));
    append_symbol("_time", LLJIT_CY_FUNCTION_ADDRESS(&_time));
    append_symbol("_int8_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_int8_to_str));
    append_symbol("_int16_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_int16_to_str));
    append_symbol("_int32_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_int32_to_str));
    append_symbol("_int64_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_int64_to_str));
    append_symbol("_uint8_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_uint8_to_str));
    append_symbol("_uint16_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_uint16_to_str));
    append_symbol("_uint32_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_uint32_to_str));
    append_symbol("_uint64_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_uint64_to_str));
    append_symbol("_float32_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_float32_to_str));
    append_symbol("_float64_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_float64_to_str));
    append_symbol("_bool_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_bool_to_str));
    append_symbol("_str_to_str", LLJIT_CY_FUNCTION_ADDRESS(&_str_to_str));

    append_symbol("cy_alloc", LLJIT_CY_FUNCTION_ADDRESS(&cy_alloc));
    append_symbol("cy_dealloc", LLJIT_CY_FUNCTION_ADDRESS(&cy_dealloc));
    append_symbol("cy_type_object_owned_result_alloc", LLJIT_CY_FUNCTION_ADDRESS(&cy_type_object_owned_result_alloc));
    append_symbol("cy_type_object_owned_result_destroy", LLJIT_CY_FUNCTION_ADDRESS(&cy_type_object_owned_result_destroy));

    append_symbol("cy_make_vref", LLJIT_CY_FUNCTION_ADDRESS(&cy_make_vref));
    append_symbol("cy_vref_object", LLJIT_CY_FUNCTION_ADDRESS(&cy_vref_object));
    append_symbol("cy_vref_vtable", LLJIT_CY_FUNCTION_ADDRESS(&cy_vref_vtable));
    append_symbol("cy_panic_null_ref", LLJIT_CY_FUNCTION_ADDRESS(&cy_panic_null_ref));

    append_symbol("cy_list_create", LLJIT_CY_FUNCTION_ADDRESS(&cy_list_create));
    append_symbol("cy_list_free", LLJIT_CY_FUNCTION_ADDRESS(&cy_list_free));
    append_symbol("cy_list_append", LLJIT_CY_FUNCTION_ADDRESS(&cy_list_append));
    append_symbol("cy_list_get_ref", LLJIT_CY_FUNCTION_ADDRESS(&cy_list_get_ref));
    append_symbol("cy_list_len", LLJIT_CY_FUNCTION_ADDRESS(&cy_list_len));
    append_symbol("cy_list_slice", LLJIT_CY_FUNCTION_ADDRESS(&cy_list_slice));
    append_symbol("cy_list_set_slice", LLJIT_CY_FUNCTION_ADDRESS(&cy_list_set_slice));
    append_symbol("cy_list_elem_is_initialized", LLJIT_CY_FUNCTION_ADDRESS(&cy_list_elem_is_initialized));
    append_symbol("cy_list_elem_set_initialized", LLJIT_CY_FUNCTION_ADDRESS(&cy_list_elem_set_initialized));
    append_symbol("cy_list_elem_begin_destroy", LLJIT_CY_FUNCTION_ADDRESS(&cy_list_elem_begin_destroy));

    append_symbol("cy_dict_create", LLJIT_CY_FUNCTION_ADDRESS(&cy_dict_create));
    append_symbol("cy_dict_create_ex", LLJIT_CY_FUNCTION_ADDRESS(&cy_dict_create_ex));
    append_symbol("cy_dict_free", LLJIT_CY_FUNCTION_ADDRESS(&cy_dict_free));
    append_symbol("cy_dict_free_ex", LLJIT_CY_FUNCTION_ADDRESS(&cy_dict_free_ex));
    append_symbol("cy_dict_set", LLJIT_CY_FUNCTION_ADDRESS(&cy_dict_set));
    append_symbol("cy_dict_get_ref", LLJIT_CY_FUNCTION_ADDRESS(&cy_dict_get_ref));
    append_symbol("cy_dict_key_ref", LLJIT_CY_FUNCTION_ADDRESS(&cy_dict_key_ref));
    append_symbol("cy_dict_value_ref", LLJIT_CY_FUNCTION_ADDRESS(&cy_dict_value_ref));
    append_symbol("cy_dict_contains", LLJIT_CY_FUNCTION_ADDRESS(&cy_dict_contains));
    append_symbol("cy_dict_remove", LLJIT_CY_FUNCTION_ADDRESS(&cy_dict_remove));
    append_symbol("cy_dict_len", LLJIT_CY_FUNCTION_ADDRESS(&cy_dict_len));

    append_symbol("cy_set_create", LLJIT_CY_FUNCTION_ADDRESS(&cy_set_create));
    append_symbol("cy_set_create_ex", LLJIT_CY_FUNCTION_ADDRESS(&cy_set_create_ex));
    append_symbol("cy_set_free", LLJIT_CY_FUNCTION_ADDRESS(&cy_set_free));
    append_symbol("cy_set_free_ex", LLJIT_CY_FUNCTION_ADDRESS(&cy_set_free_ex));
    append_symbol("cy_set_add", LLJIT_CY_FUNCTION_ADDRESS(&cy_set_add));
    append_symbol("cy_set_elem_ref", LLJIT_CY_FUNCTION_ADDRESS(&cy_set_elem_ref));
    append_symbol("cy_set_contains", LLJIT_CY_FUNCTION_ADDRESS(&cy_set_contains));
    append_symbol("cy_set_remove", LLJIT_CY_FUNCTION_ADDRESS(&cy_set_remove));
    append_symbol("cy_set_len", LLJIT_CY_FUNCTION_ADDRESS(&cy_set_len));

    append_symbol("cy_throw", LLJIT_CY_FUNCTION_ADDRESS(&cy_throw));
    append_symbol("cy_rethrow", LLJIT_CY_FUNCTION_ADDRESS(&cy_rethrow));
    append_symbol("cy_terminate", LLJIT_CY_FUNCTION_ADDRESS(&cy_terminate));
    append_symbol("cy_eh_enter_active_unwind", LLJIT_CY_FUNCTION_ADDRESS(&cy_eh_enter_active_unwind));
    append_symbol("cy_eh_leave_active_unwind", LLJIT_CY_FUNCTION_ADDRESS(&cy_eh_leave_active_unwind));
    append_symbol("cy_eh_is_active_unwind", LLJIT_CY_FUNCTION_ADDRESS(&cy_eh_is_active_unwind));
    append_symbol("cy_cleanup_stack_init", LLJIT_CY_FUNCTION_ADDRESS(&cy_cleanup_stack_init));
    append_symbol("cy_cleanup_stack_mark", LLJIT_CY_FUNCTION_ADDRESS(&cy_cleanup_stack_mark));
    append_symbol("cy_cleanup_stack_push", LLJIT_CY_FUNCTION_ADDRESS(&cy_cleanup_stack_push));
    append_symbol("cy_cleanup_stack_deactivate", LLJIT_CY_FUNCTION_ADDRESS(&cy_cleanup_stack_deactivate));
    append_symbol("cy_cleanup_stack_destroy_slot", LLJIT_CY_FUNCTION_ADDRESS(&cy_cleanup_stack_destroy_slot));
    append_symbol("cy_cleanup_stack_drain", LLJIT_CY_FUNCTION_ADDRESS(&cy_cleanup_stack_drain));
    append_symbol("cy_cleanup_stack_drain_and_destroy", LLJIT_CY_FUNCTION_ADDRESS(&cy_cleanup_stack_drain_and_destroy));
    append_symbol("cy_begin_catch", LLJIT_CY_FUNCTION_ADDRESS(&cy_begin_catch));
    append_symbol("cy_end_catch", LLJIT_CY_FUNCTION_ADDRESS(&cy_end_catch));
    append_symbol("cy_caught_exception_type_id", LLJIT_CY_FUNCTION_ADDRESS(&cy_caught_exception_type_id));
    append_symbol("cy_caught_exception_message_ptr", LLJIT_CY_FUNCTION_ADDRESS(&cy_caught_exception_message_ptr));
    append_symbol("cy_caught_exception_message_len", LLJIT_CY_FUNCTION_ADDRESS(&cy_caught_exception_message_len));
    append_symbol("cy_caught_exception_payload", LLJIT_CY_FUNCTION_ADDRESS(&cy_caught_exception_payload));
    append_symbol("__cy_personality_v0", LLJIT_CY_FUNCTION_ADDRESS(&__cy_personality_v0));
    append_symbol("__cy_typeinfo_BaseException", LLJIT_CY_OBJECT_ADDRESS(&__cy_typeinfo_BaseException));
    append_symbol("__cy_typeinfo_Exception", LLJIT_CY_OBJECT_ADDRESS(&__cy_typeinfo_Exception));
    append_symbol("__cy_typeinfo_ValueError", LLJIT_CY_OBJECT_ADDRESS(&__cy_typeinfo_ValueError));
    append_symbol("__cy_typeinfo_StopIteration", LLJIT_CY_OBJECT_ADDRESS(&__cy_typeinfo_StopIteration));
    out << "}";
#else
    out << "false,\"symbols\":{}";
#endif
    out << "}";
    return {1, copy_c_string(out.str()), nullptr};
}

lljit_result_string_t lljit_cy_support_runtime_info(void)
{
    std::ostringstream out;
    out << "{\"available\":";
#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
    out << "true";
    out << ",\"source_count\":" << csv_item_count(LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCES);
    out << ",\"sources\":";
    append_csv_json_array(out, LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCES);
    out << ",\"source_hash\":";
    append_json_string(out, LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCE_HASH);
#else
    out << "false";
    out << ",\"source_count\":0";
    out << ",\"sources\":[]";
    out << ",\"source_hash\":\"\"";
#endif
    out << "}";
    return {1, copy_c_string(out.str()), nullptr};
}

} // extern "C"
