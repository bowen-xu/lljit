#include "c_api_internal.h"

#include <algorithm>
#include <cstdint>
#include <exception>
#include <sstream>
#include <string>

#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
#include "eh.hpp"
#endif

namespace {

lljit_error_t *exception_error(const char *prefix, const std::exception &ex)
{
    return new lljit_error{std::string(prefix) + ex.what()};
}

lljit_error_t *unknown_exception_error(const char *message)
{
    return new lljit_error{message};
}

#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
lljit_error_t *cy_runtime_exception_error(const cy_runtime_exception &ex)
{
    std::ostringstream out;
    out << "uncaught Cy exception: type_id=" << ex.type_id;
    if (ex.message_ptr && ex.message_len > 0)
    {
        constexpr int64_t max_message_preview = 256;
        auto length = std::min<int64_t>(ex.message_len, max_message_preview);
        auto *message = static_cast<const char *>(ex.message_ptr);
        out << " message=\"";
        out.write(message, length);
        if (length < ex.message_len)
            out << "...";
        out << "\"";
    }
    return new lljit_error{out.str()};
}
#endif

} // namespace

extern "C" {

lljit_call_result_void_t lljit_call_void_0_catching(uint64_t function_address)
{
    using function_t = void (*)();
    auto function = reinterpret_cast<function_t>(static_cast<uintptr_t>(function_address));
    try
    {
        function();
        return {1, 0, nullptr};
    }
#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
    catch (const cy_runtime_exception &ex)
    {
        return {0, 1, cy_runtime_exception_error(ex)};
    }
#endif
    catch (const std::exception &ex)
    {
        return {0, 1, exception_error("uncaught native exception: ", ex)};
    }
    catch (...)
    {
        return {0, 1, unknown_exception_error("uncaught unknown native exception")};
    }
}

lljit_call_result_i32_t lljit_call_i32_0_catching(uint64_t function_address)
{
    using function_t = int32_t (*)();
    auto function = reinterpret_cast<function_t>(static_cast<uintptr_t>(function_address));
    try
    {
        return {1, 0, function(), nullptr};
    }
#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
    catch (const cy_runtime_exception &ex)
    {
        return {0, 1, 0, cy_runtime_exception_error(ex)};
    }
#endif
    catch (const std::exception &ex)
    {
        return {0, 1, 0, exception_error("uncaught native exception: ", ex)};
    }
    catch (...)
    {
        return {0, 1, 0, unknown_exception_error("uncaught unknown native exception")};
    }
}

lljit_call_result_i64_t lljit_call_i64_0_catching(uint64_t function_address)
{
    using function_t = int64_t (*)();
    auto function = reinterpret_cast<function_t>(static_cast<uintptr_t>(function_address));
    try
    {
        return {1, 0, function(), nullptr};
    }
#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
    catch (const cy_runtime_exception &ex)
    {
        return {0, 1, 0, cy_runtime_exception_error(ex)};
    }
#endif
    catch (const std::exception &ex)
    {
        return {0, 1, 0, exception_error("uncaught native exception: ", ex)};
    }
    catch (...)
    {
        return {0, 1, 0, unknown_exception_error("uncaught unknown native exception")};
    }
}

lljit_call_result_ptr_t lljit_call_ptr_0_catching(uint64_t function_address)
{
    using function_t = void *(*)();
    auto function = reinterpret_cast<function_t>(static_cast<uintptr_t>(function_address));
    try
    {
        return {1, 0, reinterpret_cast<uint64_t>(function()), nullptr};
    }
#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
    catch (const cy_runtime_exception &ex)
    {
        return {0, 1, 0, cy_runtime_exception_error(ex)};
    }
#endif
    catch (const std::exception &ex)
    {
        return {0, 1, 0, exception_error("uncaught native exception: ", ex)};
    }
    catch (...)
    {
        return {0, 1, 0, unknown_exception_error("uncaught unknown native exception")};
    }
}

lljit_call_result_i64_t lljit_call_i64_i64_catching(uint64_t function_address, int64_t arg0)
{
    using function_t = int64_t (*)(int64_t);
    auto function = reinterpret_cast<function_t>(static_cast<uintptr_t>(function_address));
    try
    {
        return {1, 0, function(arg0), nullptr};
    }
#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
    catch (const cy_runtime_exception &ex)
    {
        return {0, 1, 0, cy_runtime_exception_error(ex)};
    }
#endif
    catch (const std::exception &ex)
    {
        return {0, 1, 0, exception_error("uncaught native exception: ", ex)};
    }
    catch (...)
    {
        return {0, 1, 0, unknown_exception_error("uncaught unknown native exception")};
    }
}

lljit_call_result_i64_t lljit_call_i64_i64_i64_catching(uint64_t function_address, int64_t arg0, int64_t arg1)
{
    using function_t = int64_t (*)(int64_t, int64_t);
    auto function = reinterpret_cast<function_t>(static_cast<uintptr_t>(function_address));
    try
    {
        return {1, 0, function(arg0, arg1), nullptr};
    }
#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
    catch (const cy_runtime_exception &ex)
    {
        return {0, 1, 0, cy_runtime_exception_error(ex)};
    }
#endif
    catch (const std::exception &ex)
    {
        return {0, 1, 0, exception_error("uncaught native exception: ", ex)};
    }
    catch (...)
    {
        return {0, 1, 0, unknown_exception_error("uncaught unknown native exception")};
    }
}

} // extern "C"
