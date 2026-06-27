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

class CallbackDefinitionGenerator final : public llvm::orc::DefinitionGenerator
{
public:
    CallbackDefinitionGenerator(lljit_definition_generator_callback_t callback, void *user_data)
        : callback(callback), user_data(user_data)
    {
    }

    llvm::Error tryToGenerate(
        llvm::orc::LookupState &lookup_state,
        llvm::orc::LookupKind lookup_kind,
        llvm::orc::JITDylib &jitdylib,
        llvm::orc::JITDylibLookupFlags jitdylib_lookup_flags,
        const llvm::orc::SymbolLookupSet &lookup_set) override
    {
        (void)lookup_state;
        (void)jitdylib;
        if (!callback)
            return llvm::make_error<llvm::StringError>(
                "Python DefinitionGenerator callback is null",
                llvm::inconvertibleErrorCode());

        std::vector<std::string> symbol_names;
        std::vector<const char *> symbol_name_ptrs;
        std::vector<uint8_t> symbol_flags;
        symbol_names.reserve(lookup_set.size());
        symbol_name_ptrs.reserve(lookup_set.size());
        symbol_flags.reserve(lookup_set.size());

        for (const auto &[symbol_name, lookup_flags] : lookup_set)
        {
            symbol_names.push_back((*symbol_name).str());
            symbol_flags.push_back(static_cast<uint8_t>(symbol_lookup_flags_to_c(lookup_flags)));
        }
        for (const auto &symbol_name : symbol_names)
            symbol_name_ptrs.push_back(symbol_name.c_str());

        lljit_transform_output_t output;
        int ok = callback(
            symbol_name_ptrs.data(),
            symbol_flags.data(),
            static_cast<uint64_t>(symbol_name_ptrs.size()),
            lookup_kind_to_c(lookup_kind),
            jitdylib_lookup_flags_to_c(jitdylib_lookup_flags),
            &output,
            user_data);
        if (ok)
            return llvm::Error::success();
        std::string message = output.error_message.empty()
                                  ? "Python DefinitionGenerator callback failed"
                                  : output.error_message;
        return llvm::make_error<llvm::StringError>(std::move(message), llvm::inconvertibleErrorCode());
    }

private:
    lljit_definition_generator_callback_t callback = nullptr;
    void *user_data = nullptr;
};

char generator_prefix(lljit_engine_t *engine, const char *global_prefix)
{
    if (has_text(global_prefix))
        return global_prefix[0];
    if (engine && engine->jit)
        return engine->jit->getDataLayout().getGlobalPrefix();
    return '\0';
}

} // namespace

extern "C" {

int lljit_engine_create_jitdylib(
    lljit_engine_t *engine,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!engine || !engine->jit)
    {
        set_error(error, "lljit engine is null or closed");
        return 0;
    }
    if (!has_text(name))
    {
        set_error(error, "JITDylib name is empty");
        return 0;
    }
    if (engine->jit->getJITDylibByName(name))
    {
        set_error(error, "JITDylib already exists: " + std::string(name));
        return 0;
    }
    auto expected_jd = engine->jit->createJITDylib(name);
    if (!expected_jd)
    {
        set_error(error, expected_jd.takeError());
        return 0;
    }
    return 1;
}

int lljit_engine_clear_jitdylib(
    lljit_engine_t *engine,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = find_jitdylib(engine, name, error);
    if (!jd)
        return 0;
    if (auto clear_error = jd->clear())
    {
        set_error(error, std::move(clear_error));
        return 0;
    }
    return 1;
}

lljit_jitdylib_t *lljit_engine_main_jitdylib(
    lljit_engine_t *engine,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = find_jitdylib(engine, nullptr, error);
    if (!jd)
        return nullptr;
    return wrap_jitdylib(engine, *jd);
}

lljit_jitdylib_t *lljit_engine_process_symbols_jitdylib(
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
    auto jd = engine->jit->getProcessSymbolsJITDylib();
    if (!jd)
    {
        set_error(error, "LLJIT engine has no ProcessSymbols JITDylib");
        return nullptr;
    }
    return wrap_jitdylib(engine, *jd);
}

lljit_jitdylib_t *lljit_engine_platform_jitdylib(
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
    auto jd = engine->jit->getPlatformJITDylib();
    if (!jd)
    {
        set_error(error, "LLJIT engine has no Platform JITDylib");
        return nullptr;
    }
    return wrap_jitdylib(engine, *jd);
}

lljit_jitdylib_t *lljit_engine_load_platform_dynamic_library(
    lljit_engine_t *engine,
    const char *path,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!engine || !engine->jit)
    {
        set_error(error, "lljit engine is null or closed");
        return nullptr;
    }
    if (!has_text(path))
    {
        set_error(error, "platform dynamic library path is empty");
        return nullptr;
    }
    auto expected_jd = engine->jit->loadPlatformDynamicLibrary(path);
    if (!expected_jd)
    {
        set_error(error, expected_jd.takeError());
        return nullptr;
    }
    return wrap_jitdylib(engine, *expected_jd);
}

lljit_jitdylib_t *lljit_engine_create_jitdylib_handle(
    lljit_engine_t *engine,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!engine || !engine->jit)
    {
        set_error(error, "lljit engine is null or closed");
        return nullptr;
    }
    if (!has_text(name))
    {
        set_error(error, "JITDylib name is empty");
        return nullptr;
    }
    if (engine->jit->getJITDylibByName(name))
    {
        set_error(error, "JITDylib already exists: " + std::string(name));
        return nullptr;
    }
    auto expected_jd = engine->jit->createJITDylib(name);
    if (!expected_jd)
    {
        set_error(error, expected_jd.takeError());
        return nullptr;
    }
    return wrap_jitdylib(engine, *expected_jd);
}

lljit_jitdylib_t *lljit_engine_get_jitdylib_handle(
    lljit_engine_t *engine,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = find_jitdylib(engine, name, error);
    if (!jd)
        return nullptr;
    return wrap_jitdylib(engine, *jd);
}

void lljit_jitdylib_destroy(lljit_jitdylib_t *jitdylib)
{
    delete jitdylib;
}

const char *lljit_jitdylib_name(lljit_jitdylib_t *jitdylib)
{
    if (!jitdylib)
        return "";
    return jitdylib->name.c_str();
}

int lljit_jitdylib_clear(
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    if (auto clear_error = jd->clear())
    {
        set_error(error, std::move(clear_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_set_link_order(
    lljit_jitdylib_t *jitdylib,
    const lljit_jitdylib_t **order,
    uint64_t count,
    int link_against_self_first,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto search_order = make_search_order(order, count, jitdylib->engine, error);
    if (error && *error)
        return 0;
    jd->setLinkOrder(std::move(search_order), link_against_self_first != 0);
    return 1;
}

int lljit_jitdylib_add_to_link_order(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *target,
    int match_all_symbols,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto *target_jd = require_jitdylib(target, error);
    if (!target_jd)
        return 0;
    if (jitdylib->engine != target->engine)
    {
        set_error(error, "target JITDylib belongs to a different engine");
        return 0;
    }
    jd->addToLinkOrder(*target_jd,
                       match_all_symbols
                           ? llvm::orc::JITDylibLookupFlags::MatchAllSymbols
                           : llvm::orc::JITDylibLookupFlags::MatchExportedSymbolsOnly);
    return 1;
}

int lljit_jitdylib_remove_from_link_order(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *target,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto *target_jd = require_jitdylib(target, error);
    if (!target_jd)
        return 0;
    if (jitdylib->engine != target->engine)
    {
        set_error(error, "target JITDylib belongs to a different engine");
        return 0;
    }
    jd->removeFromLinkOrder(*target_jd);
    return 1;
}

int lljit_jitdylib_replace_in_link_order(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *old_target,
    lljit_jitdylib_t *new_target,
    int match_all_symbols,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto *old_jd = require_jitdylib(old_target, error);
    if (!old_jd)
        return 0;
    auto *new_jd = require_jitdylib(new_target, error);
    if (!new_jd)
        return 0;
    if (jitdylib->engine != old_target->engine || jitdylib->engine != new_target->engine)
    {
        set_error(error, "replacement JITDylib belongs to a different engine");
        return 0;
    }
    jd->replaceInLinkOrder(
        *old_jd,
        *new_jd,
        match_all_symbols
            ? llvm::orc::JITDylibLookupFlags::MatchAllSymbols
            : llvm::orc::JITDylibLookupFlags::MatchExportedSymbolsOnly);
    return 1;
}

const char *lljit_jitdylib_link_order_names(lljit_jitdylib_t *jitdylib)
{
    auto *jd = require_jitdylib(jitdylib, nullptr);
    if (!jd)
        return "";

    std::ostringstream names;
    bool first = true;
    jd->withLinkOrderDo([&](const llvm::orc::JITDylibSearchOrder &order) {
        for (const auto &entry : order)
        {
            if (!first)
                names << ",";
            first = false;
            names << entry.first->getName();
        }
    });
    jitdylib->link_order_names_cache = names.str();
    return jitdylib->link_order_names_cache.c_str();
}

lljit_result_string_t lljit_jitdylib_dfs_link_order_names(lljit_jitdylib_t *jitdylib)
{
    auto *jd = require_jitdylib(jitdylib, nullptr);
    if (!jd)
        return {0, nullptr, new lljit_error{"JITDylib handle is null, closed, or detached from its engine"}};
    auto expected_order = jd->getDFSLinkOrder();
    if (!expected_order)
        return {0, nullptr, make_lljit_error_ptr(expected_order.takeError())};
    return {1, copy_c_string(jitdylib_names_string(*expected_order)), nullptr};
}

lljit_result_string_t lljit_jitdylib_reverse_dfs_link_order_names(lljit_jitdylib_t *jitdylib)
{
    auto *jd = require_jitdylib(jitdylib, nullptr);
    if (!jd)
        return {0, nullptr, new lljit_error{"JITDylib handle is null, closed, or detached from its engine"}};
    auto expected_order = jd->getReverseDFSLinkOrder();
    if (!expected_order)
        return {0, nullptr, make_lljit_error_ptr(expected_order.takeError())};
    return {1, copy_c_string(jitdylib_names_string(*expected_order)), nullptr};
}

lljit_result_string_t lljit_jitdylib_dump(lljit_jitdylib_t *jitdylib)
{
    auto *jd = require_jitdylib(jitdylib, nullptr);
    if (!jd)
        return {0, nullptr, new lljit_error{"JITDylib handle is null, closed, or detached from its engine"}};
    std::string dump;
    llvm::raw_string_ostream os(dump);
    jd->dump(os);
    os.flush();
    return {1, copy_c_string(dump), nullptr};
}

int lljit_jitdylib_remove_symbols(
    lljit_jitdylib_t *jitdylib,
    const char **symbols,
    uint64_t count,
    int mangle,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    if (!symbols || count == 0)
    {
        set_error(error, "symbol list is empty");
        return 0;
    }

    llvm::orc::SymbolNameSet symbol_set;
    for (uint64_t i = 0; i < count; ++i)
    {
        const char *symbol = symbols[i];
        if (!has_text(symbol))
        {
            set_error(error, "symbol name is empty");
            return 0;
        }
        symbol_set.insert(intern_symbol_name(jitdylib->engine, symbol, mangle));
    }

    if (auto remove_error = jd->remove(symbol_set))
    {
        set_error(error, std::move(remove_error));
        return 0;
    }
    return 1;
}

lljit_definition_generator_t *lljit_jitdylib_add_process_symbols_generator(
    lljit_jitdylib_t *jitdylib,
    const char *global_prefix,
    lljit_symbol_predicate_callback_t predicate,
    void *user_data,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return nullptr;
    auto expected_generator =
        llvm::orc::DynamicLibrarySearchGenerator::GetForCurrentProcess(
            generator_prefix(jitdylib->engine, global_prefix),
            make_symbol_predicate(predicate, user_data));
    if (!expected_generator)
    {
        set_error(error, expected_generator.takeError());
        return nullptr;
    }
    auto &generator_ref = jd->addGenerator(std::move(*expected_generator));
    return new lljit_definition_generator{jitdylib->engine, jd, &generator_ref, false};
}

lljit_definition_generator_t *lljit_jitdylib_add_dynamic_library_generator(
    lljit_jitdylib_t *jitdylib,
    const char *path,
    const char *global_prefix,
    lljit_symbol_predicate_callback_t predicate,
    void *user_data,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return nullptr;
    if (!has_text(path))
    {
        set_error(error, "dynamic library path is empty");
        return nullptr;
    }
    auto expected_generator =
        llvm::orc::DynamicLibrarySearchGenerator::Load(
            path,
            generator_prefix(jitdylib->engine, global_prefix),
            make_symbol_predicate(predicate, user_data));
    if (!expected_generator)
    {
        set_error(error, expected_generator.takeError());
        return nullptr;
    }
    auto &generator_ref = jd->addGenerator(std::move(*expected_generator));
    return new lljit_definition_generator{jitdylib->engine, jd, &generator_ref, false};
}

lljit_definition_generator_t *lljit_jitdylib_add_callback_generator(
    lljit_jitdylib_t *jitdylib,
    lljit_definition_generator_callback_t callback,
    void *user_data,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return nullptr;
    if (!callback)
    {
        set_error(error, "DefinitionGenerator callback is null");
        return nullptr;
    }
    auto generator = std::make_unique<CallbackDefinitionGenerator>(callback, user_data);
    auto &generator_ref = jd->addGenerator(std::move(generator));
    return new lljit_definition_generator{jitdylib->engine, jd, &generator_ref, false};
}

lljit_definition_generator_t *lljit_jitdylib_add_reexports_generator(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *source_jitdylib,
    int source_jitdylib_lookup_flags,
    lljit_symbol_predicate_callback_t predicate,
    void *user_data,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return nullptr;
    auto *source_jd = require_jitdylib(source_jitdylib, error);
    if (!source_jd)
        return nullptr;
    if (jitdylib->engine != source_jitdylib->engine)
    {
        set_error(error, "target and source JITDylibs belong to different LLJIT engines");
        return nullptr;
    }
    auto source_lookup_flags = parse_jitdylib_lookup_flags(source_jitdylib_lookup_flags, error);
    if (!source_lookup_flags)
        return nullptr;

    auto generator = std::make_unique<llvm::orc::ReexportsGenerator>(
        *source_jd,
        *source_lookup_flags,
        make_symbol_predicate(predicate, user_data));
    auto &generator_ref = jd->addGenerator(std::move(generator));
    return new lljit_definition_generator{jitdylib->engine, jd, &generator_ref, false};
}

lljit_definition_generator_t *lljit_jitdylib_add_static_library_generator_file(
    lljit_jitdylib_t *jitdylib,
    const char *path,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return nullptr;
    if (!has_text(path))
    {
        set_error(error, "static library path is empty");
        return nullptr;
    }
    auto expected_generator = llvm::orc::StaticLibraryDefinitionGenerator::Load(
        jitdylib->engine->jit->getObjLinkingLayer(),
        path);
    if (!expected_generator)
    {
        set_error(error, expected_generator.takeError());
        return nullptr;
    }
    auto &generator_ref = jd->addGenerator(std::move(*expected_generator));
    return new lljit_definition_generator{jitdylib->engine, jd, &generator_ref, false};
}

lljit_definition_generator_t *lljit_jitdylib_add_static_library_generator(
    lljit_jitdylib_t *jitdylib,
    const char *archive_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return nullptr;
    if (!data)
    {
        set_error(error, "static library archive input is null");
        return nullptr;
    }
    auto buffer = make_buffer(data, size, has_text(archive_name) ? archive_name : "<lljit-archive>");
    auto expected_generator = llvm::orc::StaticLibraryDefinitionGenerator::Create(
        jitdylib->engine->jit->getObjLinkingLayer(),
        std::move(buffer));
    if (!expected_generator)
    {
        set_error(error, expected_generator.takeError());
        return nullptr;
    }
    auto &generator_ref = jd->addGenerator(std::move(*expected_generator));
    return new lljit_definition_generator{jitdylib->engine, jd, &generator_ref, false};
}

int lljit_definition_generator_remove(
    lljit_definition_generator_t *generator,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!generator || generator->closed || !generator->engine || !generator->engine->jit || !generator->jd || !generator->generator)
    {
        set_error(error, "DefinitionGenerator handle is null or closed");
        return 0;
    }
    generator->jd->removeGenerator(*generator->generator);
    generator->closed = true;
    generator->generator = nullptr;
    generator->jd = nullptr;
    return 1;
}

int lljit_definition_generator_is_closed(
    lljit_definition_generator_t *generator)
{
    return !generator || generator->closed || !generator->generator;
}

void lljit_definition_generator_destroy(lljit_definition_generator_t *generator)
{
    delete generator;
}

lljit_resource_tracker_t *lljit_jitdylib_create_resource_tracker(
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return nullptr;
    auto *tracker = new lljit_resource_tracker;
    tracker->engine = jitdylib->engine;
    tracker->tracker = jd->createResourceTracker();
    return tracker;
}

lljit_resource_tracker_t *lljit_jitdylib_default_resource_tracker(
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return nullptr;
    auto *tracker = new lljit_resource_tracker;
    tracker->engine = jitdylib->engine;
    tracker->tracker = jd->getDefaultResourceTracker();
    return tracker;
}

void lljit_resource_tracker_destroy(lljit_resource_tracker_t *tracker)
{
    delete tracker;
}

int lljit_resource_tracker_remove(
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!tracker || tracker->closed || !tracker->tracker)
    {
        set_error(error, "ResourceTracker is null or closed");
        return 0;
    }
    if (auto remove_error = tracker->tracker->remove())
    {
        set_error(error, std::move(remove_error));
        return 0;
    }
    tracker->closed = true;
    return 1;
}

int lljit_resource_tracker_transfer_to(
    lljit_resource_tracker_t *tracker,
    lljit_resource_tracker_t *target,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!tracker || tracker->closed || !tracker->tracker)
    {
        set_error(error, "ResourceTracker is null or closed");
        return 0;
    }
    if (!target || target->closed || !target->tracker)
    {
        set_error(error, "target ResourceTracker is null or closed");
        return 0;
    }
    tracker->tracker->transferTo(*target->tracker);
    tracker->closed = true;
    return 1;
}

int lljit_resource_tracker_is_closed(lljit_resource_tracker_t *tracker)
{
    return !tracker || tracker->closed || !tracker->tracker || tracker->tracker->isDefunct();
}

uint64_t lljit_resource_tracker_resource_key(
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!tracker || tracker->closed || !tracker->tracker)
    {
        set_error(error, "ResourceTracker is null or closed");
        return 0;
    }

    llvm::orc::ResourceKey key = 0;
    if (auto key_error = tracker->tracker->withResourceKeyDo(
            [&](llvm::orc::ResourceKey resource_key)
            {
                key = resource_key;
            }))
    {
        set_error(error, std::move(key_error));
        return 0;
    }
    return static_cast<uint64_t>(key);
}

int lljit_jitdylib_add_ir(
    lljit_jitdylib_t *jitdylib,
    const char *module_name,
    const char *ir,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!jitdylib || !jitdylib->engine)
    {
        set_error(error, "JITDylib handle is null");
        return 0;
    }
    return add_expected_thread_safe_module(
        jitdylib,
        parse_ir_module(jitdylib->engine, module_name, ir),
        tracker,
        error);
}

int lljit_jitdylib_add_bitcode(
    lljit_jitdylib_t *jitdylib,
    const char *module_name,
    const char *data,
    uint64_t size,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!jitdylib || !jitdylib->engine)
    {
        set_error(error, "JITDylib handle is null");
        return 0;
    }
    return add_expected_thread_safe_module(
        jitdylib,
        parse_bitcode_module(jitdylib->engine, module_name, data, size),
        tracker,
        error);
}

int lljit_jitdylib_add_object(
    lljit_jitdylib_t *jitdylib,
    const char *object_name,
    const char *data,
    uint64_t size,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!require_jitdylib(jitdylib, error))
        return 0;
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;
    if (!data)
    {
        set_error(error, "object input is null");
        return 0;
    }
    auto buffer = make_buffer(data, size, has_text(object_name) ? object_name : "<lljit-object>");
    if (auto add_error = jitdylib->engine->jit->addObjectFile(rt, std::move(buffer)))
    {
        set_error(error, std::move(add_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_add_object_file(
    lljit_jitdylib_t *jitdylib,
    const char *path,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!require_jitdylib(jitdylib, error))
        return 0;
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;
    if (!has_text(path))
    {
        set_error(error, "object file path is empty");
        return 0;
    }
    auto expected_buffer = llvm::MemoryBuffer::getFile(path);
    if (!expected_buffer)
    {
        set_error(error, expected_buffer.getError().message());
        return 0;
    }
    if (auto add_error = jitdylib->engine->jit->addObjectFile(rt, std::move(*expected_buffer)))
    {
        set_error(error, std::move(add_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_link_static_library_file(
    lljit_jitdylib_t *jitdylib,
    const char *path,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    if (!has_text(path))
    {
        set_error(error, "static library path is empty");
        return 0;
    }
    if (auto link_error = jitdylib->engine->jit->linkStaticLibraryInto(*jd, path))
    {
        set_error(error, std::move(link_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_link_static_library(
    lljit_jitdylib_t *jitdylib,
    const char *archive_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    if (!data)
    {
        set_error(error, "static library archive input is null");
        return 0;
    }
    auto buffer = make_buffer(data, size, has_text(archive_name) ? archive_name : "<lljit-archive>");
    if (auto link_error = jitdylib->engine->jit->linkStaticLibraryInto(*jd, std::move(buffer)))
    {
        set_error(error, std::move(link_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_define_absolute_symbol(
    lljit_jitdylib_t *jitdylib,
    const char *name,
    uint64_t address,
    int exported,
    int weak,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;
    if (!has_text(name))
    {
        set_error(error, "symbol name is empty");
        return 0;
    }

    auto symbol_name = intern_symbol_name(jitdylib->engine, name, mangle);
    llvm::orc::SymbolMap symbols;
    symbols[symbol_name] = llvm::orc::ExecutorSymbolDef(
        llvm::orc::ExecutorAddr(address),
        make_symbol_flags(exported, weak));
    if (auto define_error = jd->define(llvm::orc::absoluteSymbols(std::move(symbols)), rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_define_absolute_symbols(
    lljit_jitdylib_t *jitdylib,
    const char **names,
    const uint64_t *addresses,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t symbol_count,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;
    if (!names || !addresses || !flags || !target_flags || symbol_count == 0)
    {
        set_error(error, "absolute symbol arrays are empty or incomplete");
        return 0;
    }

    llvm::orc::SymbolMap symbols;
    for (uint64_t index = 0; index < symbol_count; ++index)
    {
        const char *name = names[index];
        if (!has_text(name))
        {
            set_error(error, "absolute symbol name is empty");
            return 0;
        }
        symbols[intern_symbol_name(jitdylib->engine, name, mangle)] = llvm::orc::ExecutorSymbolDef(
            llvm::orc::ExecutorAddr(addresses[index]),
            make_symbol_flags_from_raw(flags[index], target_flags[index]));
    }

    if (auto define_error = jd->define(llvm::orc::absoluteSymbols(std::move(symbols)), rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_define_alias(
    lljit_jitdylib_t *jitdylib,
    const char *alias_name,
    const char *aliasee_name,
    int exported,
    int weak,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;
    const char *alias_names[] = {alias_name};
    const char *aliasee_names[] = {aliasee_name};
    auto expected_aliases = make_symbol_alias_map_with_common_flags(
        jitdylib->engine,
        alias_names,
        aliasee_names,
        1,
        exported,
        weak,
        mangle);
    if (!expected_aliases)
    {
        set_error(error, expected_aliases.takeError());
        return 0;
    }
    if (auto define_error = jd->define(llvm::orc::symbolAliases(std::move(*expected_aliases)), rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_define_aliases(
    lljit_jitdylib_t *jitdylib,
    const char **alias_names,
    const char **aliasee_names,
    uint64_t alias_count,
    int exported,
    int weak,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;

    auto expected_aliases = make_symbol_alias_map_with_common_flags(
        jitdylib->engine,
        alias_names,
        aliasee_names,
        alias_count,
        exported,
        weak,
        mangle);
    if (!expected_aliases)
    {
        set_error(error, expected_aliases.takeError());
        return 0;
    }
    if (auto define_error = jd->define(llvm::orc::symbolAliases(std::move(*expected_aliases)), rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_define_aliases_with_flags(
    lljit_jitdylib_t *jitdylib,
    const char **alias_names,
    const char **aliasee_names,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t alias_count,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;
    if (!flags || !target_flags)
    {
        set_error(error, "alias flag arrays are empty or incomplete");
        return 0;
    }

    auto expected_aliases = make_symbol_alias_map(
        jitdylib->engine,
        alias_names,
        aliasee_names,
        alias_count,
        flags,
        target_flags,
        mangle);
    if (!expected_aliases)
    {
        set_error(error, expected_aliases.takeError());
        return 0;
    }
    if (auto define_error = jd->define(llvm::orc::symbolAliases(std::move(*expected_aliases)), rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_define_reexport(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *source_jitdylib,
    const char *alias_name,
    const char *aliasee_name,
    int exported,
    int weak,
    int mangle,
    int match_all_symbols,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto *source_jd = require_jitdylib(source_jitdylib, error);
    if (!source_jd)
        return 0;
    if (jitdylib->engine != source_jitdylib->engine)
    {
        set_error(error, "source JITDylib belongs to a different engine");
        return 0;
    }
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;
    const char *alias_names[] = {alias_name};
    const char *aliasee_names[] = {aliasee_name};
    auto expected_aliases = make_symbol_alias_map_with_common_flags(
        jitdylib->engine,
        alias_names,
        aliasee_names,
        1,
        exported,
        weak,
        mangle);
    if (!expected_aliases)
    {
        set_error(error, expected_aliases.takeError());
        return 0;
    }
    auto lookup_flags = match_all_symbols
                            ? llvm::orc::JITDylibLookupFlags::MatchAllSymbols
                            : llvm::orc::JITDylibLookupFlags::MatchExportedSymbolsOnly;
    if (auto define_error = jd->define(llvm::orc::reexports(*source_jd, std::move(*expected_aliases), lookup_flags), rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_define_reexports(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *source_jitdylib,
    const char **alias_names,
    const char **aliasee_names,
    uint64_t alias_count,
    int exported,
    int weak,
    int mangle,
    int match_all_symbols,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto *source_jd = require_jitdylib(source_jitdylib, error);
    if (!source_jd)
        return 0;
    if (jitdylib->engine != source_jitdylib->engine)
    {
        set_error(error, "source JITDylib belongs to a different engine");
        return 0;
    }
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;

    auto expected_aliases = make_symbol_alias_map_with_common_flags(
        jitdylib->engine,
        alias_names,
        aliasee_names,
        alias_count,
        exported,
        weak,
        mangle);
    if (!expected_aliases)
    {
        set_error(error, expected_aliases.takeError());
        return 0;
    }
    auto lookup_flags = match_all_symbols
                            ? llvm::orc::JITDylibLookupFlags::MatchAllSymbols
                            : llvm::orc::JITDylibLookupFlags::MatchExportedSymbolsOnly;
    if (auto define_error = jd->define(llvm::orc::reexports(*source_jd, std::move(*expected_aliases), lookup_flags), rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_define_reexports_with_flags(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *source_jitdylib,
    const char **alias_names,
    const char **aliasee_names,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t alias_count,
    int mangle,
    int match_all_symbols,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto *source_jd = require_jitdylib(source_jitdylib, error);
    if (!source_jd)
        return 0;
    if (jitdylib->engine != source_jitdylib->engine)
    {
        set_error(error, "source JITDylib belongs to a different engine");
        return 0;
    }
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;
    if (!flags || !target_flags)
    {
        set_error(error, "reexport flag arrays are empty or incomplete");
        return 0;
    }

    auto expected_aliases = make_symbol_alias_map(
        jitdylib->engine,
        alias_names,
        aliasee_names,
        alias_count,
        flags,
        target_flags,
        mangle);
    if (!expected_aliases)
    {
        set_error(error, expected_aliases.takeError());
        return 0;
    }
    auto lookup_flags = match_all_symbols
                            ? llvm::orc::JITDylibLookupFlags::MatchAllSymbols
                            : llvm::orc::JITDylibLookupFlags::MatchExportedSymbolsOnly;
    if (auto define_error = jd->define(llvm::orc::reexports(*source_jd, std::move(*expected_aliases), lookup_flags), rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

int lljit_jitdylib_define_lazy_reexports_with_flags(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *source_jitdylib,
    lljit_lazy_call_through_manager_t *call_through_manager,
    lljit_indirect_stubs_manager_t *stubs_manager,
    const char **alias_names,
    const char **aliasee_names,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t alias_count,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto *source_jd = require_jitdylib(source_jitdylib, error);
    if (!source_jd)
        return 0;
    if (source_jitdylib->engine != jitdylib->engine)
    {
        set_error(error, "lazy reexports require source and target JITDylibs from the same engine");
        return 0;
    }
    auto *native_call_through_manager = require_lazy_call_through_manager(call_through_manager, error);
    if (!native_call_through_manager)
        return 0;
    if (call_through_manager->engine != jitdylib->engine)
    {
        set_error(error, "lazy call-through manager belongs to a different engine");
        return 0;
    }
    auto *native_stubs_manager = require_indirect_stubs_manager(stubs_manager, error);
    if (!native_stubs_manager)
        return 0;
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;
    if (!flags || !target_flags)
    {
        set_error(error, "lazy reexport flag arrays are empty or incomplete");
        return 0;
    }

    auto expected_aliases = make_symbol_alias_map(
        jitdylib->engine,
        alias_names,
        aliasee_names,
        alias_count,
        flags,
        target_flags,
        mangle);
    if (!expected_aliases)
    {
        set_error(error, expected_aliases.takeError());
        return 0;
    }
    if (auto define_error = jd->define(
            llvm::orc::lazyReexports(
                *native_call_through_manager,
                *native_stubs_manager,
                *source_jd,
                std::move(*expected_aliases)),
            rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

lljit_result_u64_t lljit_jitdylib_lookup(
    lljit_jitdylib_t *jitdylib,
    const char *symbol,
    int mangle)
{
    auto result = lljit_jitdylib_lookup_symbol(jitdylib, symbol, mangle);
    return {result.ok, result.address, result.error};
}

lljit_result_symbol_t lljit_jitdylib_lookup_symbol(
    lljit_jitdylib_t *jitdylib,
    const char *symbol,
    int mangle)
{
    if (!jitdylib || jitdylib->closed || !jitdylib->engine || !jitdylib->engine->jit || !jitdylib->jd)
        return {0, 0, 0, 0, new lljit_error{"JITDylib handle is null, closed, or detached from its engine"}};
    if (!symbol)
        return {0, 0, 0, 0, new lljit_error{"symbol name is null"}};

    auto &session = jitdylib->engine->jit->getExecutionSession();
    llvm::orc::SymbolStringPtr symbol_name =
        mangle ? jitdylib->engine->jit->mangleAndIntern(symbol)
               : session.intern(symbol);
    llvm::orc::JITDylibSearchOrder search_order = {
        {jitdylib->jd, llvm::orc::JITDylibLookupFlags::MatchExportedSymbolsOnly}};
    auto expected_symbol = session.lookup(search_order, symbol_name);
    if (!expected_symbol)
        return {0, 0, 0, 0, make_lljit_error_ptr(expected_symbol.takeError())};
    return symbol_result_from_def(*expected_symbol);
}

int lljit_engine_add_ir(
    lljit_engine_t *engine,
    const char *module_name,
    const char *ir,
    lljit_error_t **error)
{
    return lljit_engine_add_ir_to_jitdylib(engine, nullptr, module_name, ir, error);
}

int lljit_engine_add_ir_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *module_name,
    const char *ir,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    return add_thread_safe_module(engine, jitdylib_name, parse_ir_module(engine, module_name, ir), error);
}

int lljit_lazy_engine_add_ir_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *module_name,
    const char *ir,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    return add_lazy_thread_safe_module(engine, jitdylib_name, parse_ir_module(engine, module_name, ir), error);
}

int lljit_lazy_engine_add_bitcode_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *module_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    return add_lazy_thread_safe_module(engine, jitdylib_name, parse_bitcode_module(engine, module_name, data, size), error);
}

int lljit_engine_add_bitcode_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *module_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    return add_thread_safe_module(engine, jitdylib_name, parse_bitcode_module(engine, module_name, data, size), error);
}

int lljit_engine_add_object_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *object_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = find_jitdylib(engine, jitdylib_name, error);
    if (!jd)
        return 0;
    if (!data)
    {
        set_error(error, "object input is null");
        return 0;
    }
    auto buffer = make_buffer(data, size, has_text(object_name) ? object_name : "<lljit-object>");
    if (auto add_error = engine->jit->addObjectFile(*jd, std::move(buffer)))
    {
        set_error(error, std::move(add_error));
        return 0;
    }
    return 1;
}

int lljit_engine_add_object_file_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *path,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = find_jitdylib(engine, jitdylib_name, error);
    if (!jd)
        return 0;
    if (!has_text(path))
    {
        set_error(error, "object file path is empty");
        return 0;
    }
    auto expected_buffer = llvm::MemoryBuffer::getFile(path);
    if (!expected_buffer)
    {
        set_error(error, expected_buffer.getError().message());
        return 0;
    }
    if (auto add_error = engine->jit->addObjectFile(*jd, std::move(*expected_buffer)))
    {
        set_error(error, std::move(add_error));
        return 0;
    }
    return 1;
}

int lljit_engine_link_static_library_file_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *path,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = find_jitdylib(engine, jitdylib_name, error);
    if (!jd)
        return 0;
    if (!has_text(path))
    {
        set_error(error, "static library path is empty");
        return 0;
    }
    if (auto link_error = engine->jit->linkStaticLibraryInto(*jd, path))
    {
        set_error(error, std::move(link_error));
        return 0;
    }
    return 1;
}

int lljit_engine_link_static_library_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *archive_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = find_jitdylib(engine, jitdylib_name, error);
    if (!jd)
        return 0;
    if (!data)
    {
        set_error(error, "static library archive input is null");
        return 0;
    }
    auto buffer = make_buffer(data, size, has_text(archive_name) ? archive_name : "<lljit-archive>");
    if (auto link_error = engine->jit->linkStaticLibraryInto(*jd, std::move(buffer)))
    {
        set_error(error, std::move(link_error));
        return 0;
    }
    return 1;
}

int lljit_engine_add_symbol_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *name,
    uint64_t address,
    int exported,
    int weak,
    int mangle,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = find_jitdylib(engine, jitdylib_name, error);
    if (!jd)
        return 0;
    if (!has_text(name))
    {
        set_error(error, "symbol name is empty");
        return 0;
    }

    llvm::JITSymbolFlags flags = llvm::JITSymbolFlags::Callable;
    flags |= llvm::JITSymbolFlags::Absolute;
    if (exported)
        flags |= llvm::JITSymbolFlags::Exported;
    if (weak)
        flags |= llvm::JITSymbolFlags::Weak;

    auto symbol_name = mangle ? engine->jit->mangleAndIntern(name)
                              : engine->jit->getExecutionSession().intern(name);
    llvm::orc::SymbolMap symbols;
    symbols[symbol_name] = llvm::orc::ExecutorSymbolDef(llvm::orc::ExecutorAddr(address), flags);
    if (auto define_error = jd->define(llvm::orc::absoluteSymbols(std::move(symbols))))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

int lljit_engine_add_process_symbols_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *global_prefix,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = find_jitdylib(engine, jitdylib_name, error);
    if (!jd)
        return 0;
    auto *jitdylib = wrap_jitdylib(engine, *jd);
    auto *generator = lljit_jitdylib_add_process_symbols_generator(jitdylib, global_prefix, nullptr, nullptr, error);
    lljit_jitdylib_destroy(jitdylib);
    if (!generator)
        return 0;
    lljit_definition_generator_destroy(generator);
    return 1;
}

int lljit_engine_add_dynamic_library_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *path,
    const char *global_prefix,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = find_jitdylib(engine, jitdylib_name, error);
    if (!jd)
        return 0;
    auto *jitdylib = wrap_jitdylib(engine, *jd);
    auto *generator = lljit_jitdylib_add_dynamic_library_generator(jitdylib, path, global_prefix, nullptr, nullptr, error);
    lljit_jitdylib_destroy(jitdylib);
    if (!generator)
        return 0;
    lljit_definition_generator_destroy(generator);
    return 1;
}

lljit_result_u64_t lljit_engine_lookup(lljit_engine_t *engine, const char *symbol)
{
    return lljit_engine_lookup_in_jitdylib(engine, nullptr, symbol, 1);
}

lljit_result_u64_t lljit_engine_lookup_in_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *symbol,
    int mangle)
{
    if (!engine || !engine->jit)
        return {0, 0, new lljit_error{"lljit engine is null or closed"}};
    if (!symbol)
        return {0, 0, new lljit_error{"symbol name is null"}};
    auto *jd = find_jitdylib(engine, jitdylib_name, nullptr);
    if (!jd)
        return {0, 0, new lljit_error{"JITDylib not found"}};

    llvm::Expected<llvm::orc::ExecutorAddr> expected_addr =
        mangle ? engine->jit->lookup(*jd, symbol)
               : engine->jit->lookupLinkerMangled(*jd, symbol);
    if (!expected_addr)
        return {0, 0, make_lljit_error_ptr(expected_addr.takeError())};
    return {1, expected_addr->getValue(), nullptr};
}

lljit_result_u64_t lljit_engine_lookup_in_order(
    lljit_engine_t *engine,
    const lljit_jitdylib_t **order,
    uint64_t count,
    const char *symbol,
    int mangle)
{
    auto result = lljit_engine_lookup_symbol_in_order(engine, order, count, symbol, mangle);
    return {result.ok, result.address, result.error};
}

lljit_result_symbol_t lljit_engine_lookup_symbol_in_order(
    lljit_engine_t *engine,
    const lljit_jitdylib_t **order,
    uint64_t count,
    const char *symbol,
    int mangle)
{
    if (!engine || !engine->jit)
        return {0, 0, 0, 0, new lljit_error{"lljit engine is null or closed"}};
    if (!symbol)
        return {0, 0, 0, 0, new lljit_error{"symbol name is null"}};
    if (!order || count == 0)
        return {0, 0, 0, 0, new lljit_error{"lookup search order is empty"}};

    lljit_error_t *error = nullptr;
    auto search_order = make_search_order(order, count, engine, &error);
    if (error)
        return {0, 0, 0, 0, error};

    auto &session = engine->jit->getExecutionSession();
    llvm::orc::SymbolStringPtr symbol_name =
        mangle ? engine->jit->mangleAndIntern(symbol)
               : session.intern(symbol);
    auto expected_symbol = session.lookup(search_order, symbol_name);
    if (!expected_symbol)
        return {0, 0, 0, 0, make_lljit_error_ptr(expected_symbol.takeError())};
    return symbol_result_from_def(*expected_symbol);
}

lljit_result_string_t lljit_engine_lookup_symbols_in_order(
    lljit_engine_t *engine,
    const lljit_jitdylib_t **order,
    uint64_t order_count,
    const char **symbols,
    uint64_t symbol_count,
    int mangle,
    int weakly_referenced)
{
    if (!engine || !engine->jit)
        return {0, nullptr, new lljit_error{"lljit engine is null or closed"}};
    if (!order || order_count == 0)
        return {0, nullptr, new lljit_error{"lookup search order is empty"}};
    if (!symbols || symbol_count == 0)
        return {0, nullptr, new lljit_error{"symbol list is empty"}};

    lljit_error_t *error = nullptr;
    auto search_order = make_search_order(order, order_count, engine, &error);
    if (error)
        return {0, nullptr, error};

    auto &session = engine->jit->getExecutionSession();
    llvm::orc::SymbolLookupSet lookup_set;
    std::vector<std::pair<std::string, llvm::orc::SymbolStringPtr>> requested_symbols;
    requested_symbols.reserve(static_cast<size_t>(symbol_count));
    llvm::orc::SymbolLookupFlags lookup_flags =
        weakly_referenced ? llvm::orc::SymbolLookupFlags::WeaklyReferencedSymbol
                          : llvm::orc::SymbolLookupFlags::RequiredSymbol;

    for (uint64_t i = 0; i < symbol_count; ++i)
    {
        const char *symbol = symbols[i];
        if (!has_text(symbol))
            return {0, nullptr, new lljit_error{"symbol name is empty"}};
        llvm::orc::SymbolStringPtr symbol_name =
            mangle ? engine->jit->mangleAndIntern(symbol)
                   : session.intern(symbol);
        lookup_set.add(symbol_name, lookup_flags);
        requested_symbols.push_back({symbol, symbol_name});
    }

    auto expected_symbols = session.lookup(search_order, std::move(lookup_set));
    if (!expected_symbols)
        return {0, nullptr, make_lljit_error_ptr(expected_symbols.takeError())};
    return {1, copy_c_string(symbol_map_to_json(requested_symbols, *expected_symbols)), nullptr};
}

lljit_result_string_t lljit_engine_lookup_symbols_ex(
    lljit_engine_t *engine,
    const lljit_jitdylib_t **order,
    const int *order_flags,
    uint64_t order_count,
    const char **symbols,
    const int *symbol_flags,
    uint64_t symbol_count,
    int mangle,
    int lookup_kind,
    int required_state)
{
    if (!engine || !engine->jit)
        return {0, nullptr, new lljit_error{"lljit engine is null or closed"}};
    if (!order || order_count == 0)
        return {0, nullptr, new lljit_error{"lookup search order is empty"}};
    if (!symbols || symbol_count == 0)
        return {0, nullptr, new lljit_error{"symbol list is empty"}};

    lljit_error_t *error = nullptr;
    auto search_order = make_search_order_with_flags(order, order_flags, order_count, engine, &error);
    if (error)
        return {0, nullptr, error};
    auto kind = parse_lookup_kind(lookup_kind, &error);
    if (error)
        return {0, nullptr, error};
    auto state = parse_symbol_state(required_state, &error);
    if (error)
        return {0, nullptr, error};

    auto &session = engine->jit->getExecutionSession();
    llvm::orc::SymbolLookupSet lookup_set;
    std::vector<std::pair<std::string, llvm::orc::SymbolStringPtr>> requested_symbols;
    requested_symbols.reserve(static_cast<size_t>(symbol_count));

    for (uint64_t i = 0; i < symbol_count; ++i)
    {
        const char *symbol = symbols[i];
        if (!has_text(symbol))
            return {0, nullptr, new lljit_error{"symbol name is empty"}};
        auto lookup_flags = parse_symbol_lookup_flags(symbol_flags ? symbol_flags[i] : 0, &error);
        if (error)
            return {0, nullptr, error};
        llvm::orc::SymbolStringPtr symbol_name =
            mangle ? engine->jit->mangleAndIntern(symbol)
                   : session.intern(symbol);
        lookup_set.add(symbol_name, *lookup_flags);
        requested_symbols.push_back({symbol, symbol_name});
    }

    auto expected_symbols = session.lookup(search_order, std::move(lookup_set), *kind, *state);
    if (!expected_symbols)
        return {0, nullptr, make_lljit_error_ptr(expected_symbols.takeError())};
    return {1, copy_c_string(symbol_map_to_json(requested_symbols, *expected_symbols)), nullptr};
}

lljit_result_string_t lljit_engine_lookup_flags_ex(
    lljit_engine_t *engine,
    const lljit_jitdylib_t **order,
    const int *order_flags,
    uint64_t order_count,
    const char **symbols,
    const int *symbol_flags,
    uint64_t symbol_count,
    int mangle,
    int lookup_kind)
{
    if (!engine || !engine->jit)
        return {0, nullptr, new lljit_error{"lljit engine is null or closed"}};
    if (!order || order_count == 0)
        return {0, nullptr, new lljit_error{"lookup search order is empty"}};
    if (!symbols || symbol_count == 0)
        return {0, nullptr, new lljit_error{"symbol list is empty"}};

    lljit_error_t *error = nullptr;
    auto search_order = make_search_order_with_flags(order, order_flags, order_count, engine, &error);
    if (error)
        return {0, nullptr, error};
    auto kind = parse_lookup_kind(lookup_kind, &error);
    if (error)
        return {0, nullptr, error};

    auto &session = engine->jit->getExecutionSession();
    llvm::orc::SymbolLookupSet lookup_set;
    std::vector<std::pair<std::string, llvm::orc::SymbolStringPtr>> requested_symbols;
    requested_symbols.reserve(static_cast<size_t>(symbol_count));

    for (uint64_t i = 0; i < symbol_count; ++i)
    {
        const char *symbol = symbols[i];
        if (!has_text(symbol))
            return {0, nullptr, new lljit_error{"symbol name is empty"}};
        auto lookup_flags = parse_symbol_lookup_flags(symbol_flags ? symbol_flags[i] : 0, &error);
        if (error)
            return {0, nullptr, error};
        llvm::orc::SymbolStringPtr symbol_name =
            mangle ? engine->jit->mangleAndIntern(symbol)
                   : session.intern(symbol);
        lookup_set.add(symbol_name, *lookup_flags);
        requested_symbols.push_back({symbol, symbol_name});
    }

    auto expected_flags = session.lookupFlags(*kind, std::move(search_order), std::move(lookup_set));
    if (!expected_flags)
        return {0, nullptr, make_lljit_error_ptr(expected_flags.takeError())};
    return {1, copy_c_string(symbol_flags_map_to_json(requested_symbols, *expected_flags)), nullptr};
}

} // extern "C"
