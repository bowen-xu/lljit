#include "c_api_internal.h"

#include <atomic>
#include <string>

#include <llvm/ExecutionEngine/Orc/IndirectionUtils.h>
#include <llvm/Support/Error.h>
#include <llvm/TargetParser/Host.h>
#include <llvm/TargetParser/Triple.h>

extern "C" {

lljit_indirect_stubs_manager_t *lljit_local_indirect_stubs_manager_create(
    const char *target_triple,
    lljit_error_t **error)
{
    std::string triple = has_text(target_triple) ? target_triple : llvm::sys::getDefaultTargetTriple();
    auto builder = llvm::orc::createLocalIndirectStubsManagerBuilder(llvm::Triple(triple));
    if (!builder)
    {
        set_error(error, "local indirect stubs manager is not supported for target triple: " + triple);
        return nullptr;
    }

    auto manager = builder();
    if (!manager)
    {
        set_error(error, "failed to create local indirect stubs manager for target triple: " + triple);
        return nullptr;
    }

    auto *handle = new lljit_indirect_stubs_manager;
    handle->manager = std::move(manager);
    handle->target_triple = std::move(triple);
    return handle;
}

void lljit_indirect_stubs_manager_destroy(lljit_indirect_stubs_manager_t *manager)
{
    if (!manager)
        return;
    manager->closed = true;
    manager->manager.reset();
    delete manager;
}

int lljit_indirect_stubs_manager_is_closed(lljit_indirect_stubs_manager_t *manager)
{
    return (!manager || manager->closed || !manager->manager) ? 1 : 0;
}

int lljit_indirect_stubs_manager_create_stub(
    lljit_indirect_stubs_manager_t *manager,
    const char *name,
    uint64_t address,
    uint32_t flags,
    uint32_t target_flags,
    lljit_error_t **error)
{
    auto *native_manager = require_indirect_stubs_manager(manager, error);
    if (!native_manager)
        return 0;
    if (!has_text(name))
    {
        set_error(error, "stub name is null or empty");
        return 0;
    }

    if (auto stub_error = native_manager->createStub(
            name,
            llvm::orc::ExecutorAddr(address),
            make_symbol_flags_from_raw(flags, target_flags)))
    {
        set_error(error, std::move(stub_error));
        return 0;
    }
    return 1;
}

int lljit_indirect_stubs_manager_create_stubs(
    lljit_indirect_stubs_manager_t *manager,
    const char **names,
    const uint64_t *addresses,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t stub_count,
    lljit_error_t **error)
{
    auto *native_manager = require_indirect_stubs_manager(manager, error);
    if (!native_manager)
        return 0;
    if (!names || !addresses || !flags || !target_flags || stub_count == 0)
    {
        set_error(error, "stub arrays are empty or incomplete");
        return 0;
    }

    llvm::orc::IndirectStubsManager::StubInitsMap stubs;
    for (uint64_t index = 0; index < stub_count; ++index)
    {
        if (!has_text(names[index]))
        {
            set_error(error, "stub name is null or empty");
            return 0;
        }
        stubs[names[index]] = {
            llvm::orc::ExecutorAddr(addresses[index]),
            make_symbol_flags_from_raw(flags[index], target_flags[index]),
        };
    }

    if (auto stub_error = native_manager->createStubs(stubs))
    {
        set_error(error, std::move(stub_error));
        return 0;
    }
    return 1;
}

lljit_result_symbol_t lljit_indirect_stubs_manager_find_stub(
    lljit_indirect_stubs_manager_t *manager,
    const char *name,
    int exported_stubs_only)
{
    auto *native_manager = require_indirect_stubs_manager(manager, nullptr);
    if (!native_manager)
        return {0, 0, 0, 0, new lljit_error{"IndirectStubsManager handle is null or closed"}};
    if (!has_text(name))
        return {0, 0, 0, 0, new lljit_error{"stub name is null or empty"}};

    auto symbol = native_manager->findStub(name, exported_stubs_only != 0);
    if (symbol.getAddress().getValue() == 0)
        return {0, 0, 0, 0, new lljit_error{"indirect stub not found: " + std::string(name)}};
    return symbol_result_from_def(symbol);
}

lljit_result_symbol_t lljit_indirect_stubs_manager_find_pointer(
    lljit_indirect_stubs_manager_t *manager,
    const char *name)
{
    auto *native_manager = require_indirect_stubs_manager(manager, nullptr);
    if (!native_manager)
        return {0, 0, 0, 0, new lljit_error{"IndirectStubsManager handle is null or closed"}};
    if (!has_text(name))
        return {0, 0, 0, 0, new lljit_error{"stub name is null or empty"}};

    auto symbol = native_manager->findPointer(name);
    if (symbol.getAddress().getValue() == 0)
        return {0, 0, 0, 0, new lljit_error{"indirect stub pointer not found: " + std::string(name)}};
    return symbol_result_from_def(symbol);
}

int lljit_indirect_stubs_manager_update_pointer(
    lljit_indirect_stubs_manager_t *manager,
    const char *name,
    uint64_t address,
    lljit_error_t **error)
{
    auto *native_manager = require_indirect_stubs_manager(manager, error);
    if (!native_manager)
        return 0;
    if (!has_text(name))
    {
        set_error(error, "stub name is null or empty");
        return 0;
    }

    if (native_manager->findPointer(name).getAddress().getValue() == 0)
    {
        set_error(error, "indirect stub pointer not found: " + std::string(name));
        return 0;
    }
    if (auto pointer_error = native_manager->updatePointer(name, llvm::orc::ExecutorAddr(address)))
    {
        set_error(error, std::move(pointer_error));
        return 0;
    }
    return 1;
}

lljit_lazy_call_through_manager_t *lljit_local_lazy_call_through_manager_create(
    lljit_engine_t *engine,
    uint64_t error_handler_address,
    lljit_error_t **error)
{
    if (!engine || !engine->jit)
    {
        set_error(error, "lljit engine is null or closed");
        return nullptr;
    }

    auto expected_manager = llvm::orc::createLocalLazyCallThroughManager(
        engine->jit->getTargetTriple(),
        engine->jit->getExecutionSession(),
        llvm::orc::ExecutorAddr(error_handler_address));
    if (!expected_manager)
    {
        set_error(error, expected_manager.takeError());
        return nullptr;
    }

    auto *handle = new lljit_lazy_call_through_manager;
    handle->engine = engine;
    handle->manager = std::move(*expected_manager);
    return handle;
}

void lljit_lazy_call_through_manager_destroy(lljit_lazy_call_through_manager_t *manager)
{
    if (!manager)
        return;
    manager->closed = true;
    manager->manager.reset();
    delete manager;
}

int lljit_lazy_call_through_manager_is_closed(lljit_lazy_call_through_manager_t *manager)
{
    return (!manager || manager->closed || !manager->manager || !manager->engine || !manager->engine->jit) ? 1 : 0;
}

lljit_result_u64_t lljit_lazy_call_through_manager_get_trampoline(
    lljit_lazy_call_through_manager_t *manager,
    lljit_jitdylib_t *source_jitdylib,
    const char *symbol,
    int mangle)
{
    return lljit_lazy_call_through_manager_get_trampoline_with_notify(
        manager,
        source_jitdylib,
        symbol,
        mangle,
        nullptr,
        nullptr);
}

lljit_result_u64_t lljit_lazy_call_through_manager_get_trampoline_with_notify(
    lljit_lazy_call_through_manager_t *manager,
    lljit_jitdylib_t *source_jitdylib,
    const char *symbol,
    int mangle,
    lljit_lazy_call_through_notify_resolved_callback_t notify_resolved,
    void *user_data)
{
    auto *native_manager = require_lazy_call_through_manager(manager, nullptr);
    if (!native_manager)
        return {0, 0, new lljit_error{"LazyCallThroughManager handle is null, closed, or detached from its engine"}};
    if (!source_jitdylib || source_jitdylib->closed || source_jitdylib->engine != manager->engine || !source_jitdylib->jd)
        return {0, 0, new lljit_error{"source JITDylib handle is null, closed, or detached from this engine"}};
    if (!has_text(symbol))
        return {0, 0, new lljit_error{"symbol name is null or empty"}};

    llvm::orc::SymbolStringPtr symbol_name =
        mangle ? manager->engine->jit->mangleAndIntern(symbol)
               : manager->engine->jit->getExecutionSession().intern(symbol);
    auto expected_trampoline = native_manager->getCallThroughTrampoline(
        *source_jitdylib->jd,
        symbol_name,
        [manager, notify_resolved, user_data](llvm::orc::ExecutorAddr resolved_address) -> llvm::Error {
            if (manager)
                manager->last_resolved_address.store(resolved_address.getValue(), std::memory_order_relaxed);
            if (notify_resolved)
            {
                lljit_transform_output output;
                int ok = notify_resolved(resolved_address.getValue(), &output, user_data);
                if (!ok)
                {
                    std::string message = output.error_message.empty()
                                              ? "LazyCallThroughManager notify-resolved callback failed"
                                              : output.error_message;
                    return llvm::make_error<llvm::StringError>(
                        std::move(message),
                        llvm::inconvertibleErrorCode());
                }
            }
            return llvm::Error::success();
        });
    if (!expected_trampoline)
        return {0, 0, make_lljit_error_ptr(expected_trampoline.takeError())};
    return {1, expected_trampoline->getValue(), nullptr};
}

uint64_t lljit_lazy_call_through_manager_last_resolved_address(
    lljit_lazy_call_through_manager_t *manager)
{
    if (!manager)
        return 0;
    return manager->last_resolved_address.load(std::memory_order_relaxed);
}

} // extern "C"
