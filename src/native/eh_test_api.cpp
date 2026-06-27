#include "c_api.h"

#include <atomic>
#include <cstdint>
#include <exception>
#include <string>

namespace {

class EHTestException final : public std::exception
{
public:
    explicit EHTestException(int64_t value)
        : message("lljit EH test exception: " + std::to_string(value))
    {
    }

    const char *what() const noexcept override
    {
        return message.c_str();
    }

private:
    std::string message;
};

extern "C" int __gxx_personality_v0(...);
extern "C" void *__cxa_begin_catch(void *exception_object);
extern "C" void __cxa_end_catch(void);
extern "C" void __cxa_rethrow(void);

std::atomic<uint64_t> eh_test_cleanup_counter{0};

void eh_test_throw_i64(int64_t value)
{
    throw EHTestException(value);
}

void eh_test_note_cleanup(void)
{
    eh_test_cleanup_counter.fetch_add(1, std::memory_order_relaxed);
}

#define LLJIT_EH_TEST_FUNCTION_ADDRESS(function) static_cast<uint64_t>(reinterpret_cast<uintptr_t>(function))

} // namespace

extern "C" {

uint64_t lljit_eh_test_throw_i64_address(void)
{
    return LLJIT_EH_TEST_FUNCTION_ADDRESS(&eh_test_throw_i64);
}

uint64_t lljit_eh_test_personality_address(void)
{
    return LLJIT_EH_TEST_FUNCTION_ADDRESS(&__gxx_personality_v0);
}

uint64_t lljit_eh_test_cxa_begin_catch_address(void)
{
    return LLJIT_EH_TEST_FUNCTION_ADDRESS(&__cxa_begin_catch);
}

uint64_t lljit_eh_test_cxa_end_catch_address(void)
{
    return LLJIT_EH_TEST_FUNCTION_ADDRESS(&__cxa_end_catch);
}

uint64_t lljit_eh_test_cxa_rethrow_address(void)
{
    return LLJIT_EH_TEST_FUNCTION_ADDRESS(&__cxa_rethrow);
}

uint64_t lljit_eh_test_cleanup_marker_address(void)
{
    return LLJIT_EH_TEST_FUNCTION_ADDRESS(&eh_test_note_cleanup);
}

void lljit_eh_test_cleanup_counter_reset(void)
{
    eh_test_cleanup_counter.store(0, std::memory_order_relaxed);
}

uint64_t lljit_eh_test_cleanup_counter_value(void)
{
    return eh_test_cleanup_counter.load(std::memory_order_relaxed);
}

} // extern "C"
