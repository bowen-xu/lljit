#include "c_api_internal.h"

#include <algorithm>
#include <cstring>
#include <exception>
#include <iterator>
#include <limits>
#include <memory>
#include <mutex>
#include <optional>
#include <sstream>
#include <string>
#include <system_error>
#include <unordered_map>
#include <vector>

#include "llvm/ADT/SmallString.h"
#include "llvm/Bitcode/BitcodeReader.h"
#include "llvm/Config/llvm-config.h"
#include "llvm/ExecutionEngine/Orc/AbsoluteSymbols.h"
#include "llvm/ExecutionEngine/Orc/CompileUtils.h"
#include "llvm/ExecutionEngine/Orc/Core.h"
#include "llvm/ExecutionEngine/Orc/EHFrameRegistrationPlugin.h"
#include "llvm/ExecutionEngine/Orc/ExecutionUtils.h"
#include "llvm/ExecutionEngine/Orc/JITTargetMachineBuilder.h"
#include "llvm/ExecutionEngine/Orc/Layer.h"
#include "llvm/ExecutionEngine/Orc/LLJIT.h"
#include "llvm/ExecutionEngine/Orc/Mangling.h"
#include "llvm/ExecutionEngine/Orc/ObjectLinkingLayer.h"
#include "llvm/ExecutionEngine/Orc/ObjectTransformLayer.h"
#include "llvm/ExecutionEngine/Orc/IRTransformLayer.h"
#include "llvm/ExecutionEngine/Orc/UnwindInfoRegistrationPlugin.h"
#include "llvm/ExecutionEngine/ObjectCache.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/GlobalVariable.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/LLVMContext.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Verifier.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/Support/Casting.h"
#include "llvm/Support/CodeGen.h"
#include "llvm/Support/Error.h"
#include "llvm/Support/FileSystem.h"
#include "llvm/Support/MemoryBuffer.h"
#include "llvm/Support/raw_ostream.h"
#include "llvm/Support/SourceMgr.h"
#include "llvm/Target/TargetMachine.h"
#include "llvm/TargetParser/Host.h"

namespace
{

class CallbackResourceManager final : public llvm::orc::ResourceManager
{
public:
    CallbackResourceManager(
        lljit_resource_manager_remove_callback_t remove_callback,
        lljit_resource_manager_transfer_callback_t transfer_callback,
        void *user_data)
        : remove_callback(remove_callback),
          transfer_callback(transfer_callback),
          user_data(user_data)
    {
    }

    llvm::Error handleRemoveResources(
        llvm::orc::JITDylib &jd,
        llvm::orc::ResourceKey key) override
    {
        if (!remove_callback)
            return llvm::Error::success();
        std::string jitdylib_name = jd.getName();
        int ok = remove_callback(
            jitdylib_name.c_str(),
            static_cast<uint64_t>(key),
            user_data);
        if (ok)
            return llvm::Error::success();
        return llvm::make_error<llvm::StringError>(
            "ResourceManager remove callback failed",
            llvm::inconvertibleErrorCode());
    }

    void handleTransferResources(
        llvm::orc::JITDylib &jd,
        llvm::orc::ResourceKey destination_key,
        llvm::orc::ResourceKey source_key) override
    {
        if (!transfer_callback)
            return;
        std::string jitdylib_name = jd.getName();
        transfer_callback(
            jitdylib_name.c_str(),
            static_cast<uint64_t>(destination_key),
            static_cast<uint64_t>(source_key),
            user_data);
    }

private:
    lljit_resource_manager_remove_callback_t remove_callback = nullptr;
    lljit_resource_manager_transfer_callback_t transfer_callback = nullptr;
    void *user_data = nullptr;
};

} // namespace

extern "C" {

lljit_execution_session_t *lljit_engine_execution_session(
    lljit_engine_t *engine,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!engine || !engine->jit)
    {
        set_error(error, "lljit engine is null or closed");
        return nullptr;
    }
    auto *session = new lljit_execution_session;
    session->engine = engine;
    session->session = &engine->jit->getExecutionSession();
    session->target_triple_cache = session->session->getTargetTriple().str();
    return session;
}

void lljit_execution_session_destroy(lljit_execution_session_t *session)
{
    if (session)
    {
        if (session->session && session->error_reporter)
        {
            session->session->setErrorReporter([](llvm::Error err) {
                llvm::logAllUnhandledErrors(std::move(err), llvm::errs(), "JIT session error: ");
            });
            session->error_reporter = nullptr;
            session->error_reporter_user_data = nullptr;
        }
        session->closed = true;
    }
    delete session;
}

const char *lljit_execution_session_target_triple(lljit_execution_session_t *session)
{
    auto *es = require_execution_session(session, nullptr);
    if (!es)
        return "";
    session->target_triple_cache = es->getTargetTriple().str();
    return session->target_triple_cache.c_str();
}

uint64_t lljit_execution_session_page_size(lljit_execution_session_t *session)
{
    auto *es = require_execution_session(session, nullptr);
    if (!es)
        return 0;
    return static_cast<uint64_t>(es->getPageSize());
}

lljit_result_string_t lljit_execution_session_dump(lljit_execution_session_t *session)
{
    auto *es = require_execution_session(session, nullptr);
    if (!es)
        return {0, nullptr, new lljit_error{"ExecutionSession handle is null, closed, or detached from its engine"}};
    std::string dump;
    llvm::raw_string_ostream os(dump);
    es->dump(os);
    os.flush();
    return {1, copy_c_string(dump), nullptr};
}

lljit_jitdylib_t *lljit_execution_session_create_bare_jitdylib(
    lljit_execution_session_t *session,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *es = require_execution_session(session, error);
    if (!es)
        return nullptr;
    if (!has_text(name))
    {
        set_error(error, "JITDylib name is empty");
        return nullptr;
    }
    if (es->getJITDylibByName(name))
    {
        set_error(error, "JITDylib already exists: " + std::string(name));
        return nullptr;
    }
    auto &jd = es->createBareJITDylib(name);
    return wrap_jitdylib(session->engine, jd);
}

lljit_jitdylib_t *lljit_execution_session_create_jitdylib(
    lljit_execution_session_t *session,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *es = require_execution_session(session, error);
    if (!es)
        return nullptr;
    if (!has_text(name))
    {
        set_error(error, "JITDylib name is empty");
        return nullptr;
    }
    if (es->getJITDylibByName(name))
    {
        set_error(error, "JITDylib already exists: " + std::string(name));
        return nullptr;
    }
    auto expected_jd = es->createJITDylib(name);
    if (!expected_jd)
    {
        set_error(error, expected_jd.takeError());
        return nullptr;
    }
    return wrap_jitdylib(session->engine, *expected_jd);
}

lljit_jitdylib_t *lljit_execution_session_get_jitdylib_by_name(
    lljit_execution_session_t *session,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *es = require_execution_session(session, error);
    if (!es)
        return nullptr;
    if (!has_text(name))
    {
        set_error(error, "JITDylib name is empty");
        return nullptr;
    }
    auto *jd = es->getJITDylibByName(name);
    if (!jd)
    {
        set_error(error, "JITDylib not found: " + std::string(name));
        return nullptr;
    }
    return wrap_jitdylib(session->engine, *jd);
}

int lljit_execution_session_remove_jitdylib(
    lljit_execution_session_t *session,
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *es = require_execution_session(session, error);
    if (!es)
        return 0;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    if (jitdylib->engine != session->engine)
    {
        set_error(error, "JITDylib belongs to a different ExecutionSession");
        return 0;
    }
    if (auto remove_error = es->removeJITDylib(*jd))
    {
        set_error(error, std::move(remove_error));
        return 0;
    }
    jitdylib->closed = true;
    jitdylib->jd = nullptr;
    return 1;
}

int lljit_execution_session_remove_jitdylibs(
    lljit_execution_session_t *session,
    lljit_jitdylib_t **jitdylibs,
    uint64_t jitdylib_count,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *es = require_execution_session(session, error);
    if (!es)
        return 0;
    if (!jitdylibs || jitdylib_count == 0)
    {
        set_error(error, "JITDylib list is empty");
        return 0;
    }

    std::vector<llvm::orc::JITDylibSP> jds_to_remove;
    jds_to_remove.reserve(static_cast<size_t>(jitdylib_count));
    for (uint64_t index = 0; index < jitdylib_count; ++index)
    {
        auto *jd = require_jitdylib(jitdylibs[index], error);
        if (!jd)
            return 0;
        if (jitdylibs[index]->engine != session->engine)
        {
            set_error(error, "JITDylib belongs to a different ExecutionSession");
            return 0;
        }
        jds_to_remove.push_back(jd);
    }

    if (auto remove_error = es->removeJITDylibs(std::move(jds_to_remove)))
    {
        set_error(error, std::move(remove_error));
        return 0;
    }
    for (uint64_t index = 0; index < jitdylib_count; ++index)
    {
        jitdylibs[index]->closed = true;
        jitdylibs[index]->jd = nullptr;
    }
    return 1;
}

lljit_result_string_t lljit_execution_session_intern(
    lljit_execution_session_t *session,
    const char *symbol)
{
    if (!has_text(symbol))
        return {0, nullptr, new lljit_error{"symbol name is empty"}};
    auto *es = require_execution_session(session, nullptr);
    if (!es)
        return {0, nullptr, new lljit_error{"ExecutionSession handle is null, closed, or detached from its engine"}};
    auto interned = es->intern(symbol);
    return {1, copy_c_string((*interned).str()), nullptr};
}

int lljit_execution_session_symbol_pool_empty(lljit_execution_session_t *session)
{
    auto *es = require_execution_session(session, nullptr);
    if (!es)
        return 1;
    return es->getSymbolStringPool()->empty() ? 1 : 0;
}

void lljit_execution_session_report_error(
    lljit_execution_session_t *session,
    const char *message)
{
    auto *es = require_execution_session(session, nullptr);
    if (!es)
        return;
    es->reportError(llvm::make_error<llvm::StringError>(
        has_text(message) ? message : "lljit reported error",
        llvm::inconvertibleErrorCode()));
}

int lljit_execution_session_set_error_reporter(
    lljit_execution_session_t *session,
    lljit_error_reporter_callback_t callback,
    void *user_data,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *es = require_execution_session(session, error);
    if (!es)
        return 0;
    if (!callback)
    {
        set_error(error, "error reporter callback is null");
        return 0;
    }
    session->error_reporter = callback;
    session->error_reporter_user_data = user_data;
    es->setErrorReporter([session](llvm::Error err) {
        std::string message = llvm::toString(std::move(err));
        if (session && !session->closed && session->error_reporter)
            session->error_reporter(message.c_str(), session->error_reporter_user_data);
    });
    return 1;
}

int lljit_execution_session_clear_error_reporter(
    lljit_execution_session_t *session,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *es = require_execution_session(session, error);
    if (!es)
        return 0;
    session->error_reporter = nullptr;
    session->error_reporter_user_data = nullptr;
    es->setErrorReporter([](llvm::Error err) {
        llvm::logAllUnhandledErrors(std::move(err), llvm::errs(), "JIT session error: ");
    });
    return 1;
}

lljit_resource_manager_t *lljit_execution_session_register_resource_manager(
    lljit_execution_session_t *session,
    lljit_resource_manager_remove_callback_t remove_callback,
    lljit_resource_manager_transfer_callback_t transfer_callback,
    void *user_data,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *es = require_execution_session(session, error);
    if (!es)
        return nullptr;
    if (!remove_callback && !transfer_callback)
    {
        set_error(error, "ResourceManager requires at least one callback");
        return nullptr;
    }

    auto *manager = new lljit_resource_manager;
    manager->engine = session->engine;
    manager->session = es;
    manager->manager = std::make_unique<CallbackResourceManager>(
        remove_callback,
        transfer_callback,
        user_data);
    es->registerResourceManager(*manager->manager);
    manager->registered = true;
    return manager;
}

int lljit_resource_manager_unregister(
    lljit_resource_manager_t *manager,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!manager || manager->closed || !manager->manager)
    {
        set_error(error, "ResourceManager handle is null or closed");
        return 0;
    }
    if (!manager->registered)
    {
        set_error(error, "ResourceManager is not registered");
        return 0;
    }
    if (!manager->engine || !manager->engine->jit || !manager->session)
    {
        set_error(error, "ResourceManager is detached from its ExecutionSession");
        return 0;
    }

    manager->session->deregisterResourceManager(*manager->manager);
    manager->registered = false;
    manager->closed = true;
    return 1;
}

int lljit_resource_manager_is_closed(lljit_resource_manager_t *manager)
{
    return !manager || manager->closed || !manager->manager || !manager->registered;
}

void lljit_resource_manager_destroy(lljit_resource_manager_t *manager)
{
    if (!manager)
        return;
    if (manager->registered && manager->engine && manager->engine->jit && manager->session && manager->manager)
        manager->session->deregisterResourceManager(*manager->manager);
    manager->registered = false;
    manager->closed = true;
    manager->manager.reset();
    delete manager;
}

} // extern "C"
