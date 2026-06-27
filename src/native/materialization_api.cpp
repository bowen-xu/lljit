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

int define_basic_ir_materialization_unit(
    lljit_jitdylib_t *jitdylib,
    lljit_thread_safe_module_t *module,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    if (!module || module->consumed || !module->module)
    {
        set_error(error, "ThreadSafeModule is null, consumed, or empty");
        return 0;
    }
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;

    apply_engine_layout(jitdylib->engine, module->module);
    auto &layer = jitdylib->engine->jit->getIRCompileLayer();
    const auto *mangling_options = layer.getManglingOptions();
    if (!mangling_options)
    {
        set_error(error, "IRCompileLayer mangling options are not available");
        return 0;
    }

    auto materialization_unit = std::make_unique<llvm::orc::BasicIRLayerMaterializationUnit>(
        layer,
        *mangling_options,
        std::move(module->module));
    if (auto define_error = jd->define(std::move(materialization_unit), rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    module->consumed = true;
    return 1;
}

int define_basic_object_materialization_unit(
    lljit_jitdylib_t *jitdylib,
    std::unique_ptr<llvm::MemoryBuffer> buffer,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    if (!buffer)
    {
        set_error(error, "object buffer is null");
        return 0;
    }
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;

    auto materialization_unit = llvm::orc::BasicObjectLayerMaterializationUnit::Create(
        jitdylib->engine->jit->getObjLinkingLayer(),
        std::move(buffer));
    if (!materialization_unit)
    {
        set_error(error, materialization_unit.takeError());
        return 0;
    }
    if (auto define_error = jd->define(std::move(*materialization_unit), rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

class LazyAbsoluteMaterializationUnit final : public llvm::orc::MaterializationUnit
{
public:
    struct SymbolEntry
    {
        std::string public_name;
        llvm::orc::SymbolStringPtr interned_name;
        llvm::JITSymbolFlags flags;
    };

    struct SymbolInfo
    {
        std::string public_name;
        llvm::JITSymbolFlags flags;
    };

    LazyAbsoluteMaterializationUnit(
        lljit_engine_t *engine,
        std::string unit_name,
        std::vector<SymbolEntry> entries,
        llvm::orc::MaterializationUnit::Interface interface,
        lljit_absolute_materialization_callback_t callback,
        lljit_absolute_discard_callback_t discard_callback,
        int mangle,
        int materialize_requested_only,
        void *user_data)
        : llvm::orc::MaterializationUnit(std::move(interface)),
          engine(engine),
          unit_name(std::move(unit_name)),
          callback(callback),
          discard_callback(discard_callback),
          mangle(mangle != 0),
          materialize_requested_only(materialize_requested_only != 0),
          user_data(user_data)
    {
        for (auto &entry : entries)
        {
            public_symbols[entry.interned_name] = {std::move(entry.public_name), entry.flags};
        }
    }

    llvm::StringRef getName() const override
    {
        return unit_name;
    }

private:
    std::string public_name_for(const llvm::orc::SymbolStringPtr &name) const
    {
        auto found = public_symbols.find(name);
        return found == public_symbols.end() ? (*name).str() : found->second.public_name;
    }

    std::vector<lljit_materialization_result::NamedSymbolFlags> public_names_for(
        const llvm::orc::SymbolNameSet &names,
        const llvm::orc::SymbolFlagsMap &flags) const
    {
        std::vector<lljit_materialization_result::NamedSymbolFlags> result;
        result.reserve(names.size());
        for (const auto &name : names)
        {
            auto found = flags.find(name);
            result.push_back({
                public_name_for(name),
                found == flags.end() ? llvm::JITSymbolFlags() : found->second,
            });
        }
        return result;
    }

    std::vector<SymbolEntry> entries_for(const llvm::orc::SymbolNameSet &names) const
    {
        std::vector<SymbolEntry> result;
        result.reserve(names.size());
        for (const auto &name : names)
        {
            auto found = public_symbols.find(name);
            if (found == public_symbols.end())
                continue;
            result.push_back({found->second.public_name, name, found->second.flags});
        }
        return result;
    }

    void materialize(std::unique_ptr<llvm::orc::MaterializationResponsibility> responsibility) override
    {
        if (!callback)
        {
            fail(std::move(responsibility), "materialization callback is null");
            return;
        }

        llvm::orc::SymbolNameSet requested_symbols = responsibility->getRequestedSymbols();
        if (materialize_requested_only && !requested_symbols.empty() &&
            requested_symbols.size() < responsibility->getSymbols().size())
        {
            llvm::orc::SymbolNameSet deferred_symbols;
            for (const auto &entry : responsibility->getSymbols())
            {
                if (!requested_symbols.count(entry.first))
                    deferred_symbols.insert(entry.first);
            }
            if (!deferred_symbols.empty())
            {
                auto deferred_entries = entries_for(deferred_symbols);
                llvm::orc::SymbolFlagsMap deferred_flags;
                for (const auto &entry : deferred_entries)
                    deferred_flags[entry.interned_name] = entry.flags;
                llvm::orc::SymbolStringPtr deferred_initializer;
                if (auto initializer = getInitializerSymbol())
                {
                    if (deferred_symbols.count(initializer))
                        deferred_initializer = initializer;
                }
                auto deferred_interface = llvm::orc::MaterializationUnit::Interface(
                    std::move(deferred_flags),
                    std::move(deferred_initializer));
                auto deferred_unit = std::make_unique<LazyAbsoluteMaterializationUnit>(
                    engine,
                    unit_name,
                    std::move(deferred_entries),
                    std::move(deferred_interface),
                    callback,
                    discard_callback,
                    mangle ? 1 : 0,
                    materialize_requested_only ? 1 : 0,
                    user_data);
                if (auto replace_error = responsibility->replace(std::move(deferred_unit)))
                {
                    fail(std::move(responsibility), std::move(replace_error));
                    return;
                }
            }
        }

        std::vector<llvm::orc::SymbolStringPtr> active_symbols;
        active_symbols.reserve(responsibility->getSymbols().size());
        if (materialize_requested_only && !requested_symbols.empty())
        {
            for (const auto &name : requested_symbols)
                active_symbols.push_back(name);
        }
        else
        {
            for (const auto &entry : responsibility->getSymbols())
                active_symbols.push_back(entry.first);
        }

        std::vector<std::string> symbol_names;
        std::vector<const char *> symbol_name_ptrs;
        symbol_names.reserve(active_symbols.size());
        symbol_name_ptrs.reserve(active_symbols.size());
        for (const auto &symbol_name : active_symbols)
        {
            symbol_names.push_back(public_name_for(symbol_name));
            symbol_name_ptrs.push_back(symbol_names.back().c_str());
        }

        lljit_materialization_result result;
        result.engine = engine;
        result.mangle = mangle;
        result.responsibility = responsibility.get();
        result.resource_tracker = responsibility->getResourceTracker();
        result.unit_name = unit_name;
        result.target_jitdylib_name = responsibility->getTargetJITDylib().getName();
        for (const auto &symbol_name : active_symbols)
        {
            auto symbol_info = responsibility->getSymbols().find(symbol_name);
            result.responsible_symbols.push_back({
                public_name_for(symbol_name),
                symbol_info == responsibility->getSymbols().end() ? llvm::JITSymbolFlags() : symbol_info->second,
            });
        }
        result.requested_symbols = public_names_for(requested_symbols, responsibility->getSymbols());
        if (auto initializer = responsibility->getInitializerSymbol())
            result.initializer_symbol = public_name_for(initializer);

        int ok = callback(
            unit_name.c_str(),
            symbol_name_ptrs.empty() ? nullptr : symbol_name_ptrs.data(),
            static_cast<uint64_t>(symbol_name_ptrs.size()),
            &result,
            user_data);
        if (!ok)
        {
            fail(std::move(responsibility), result.error_message.empty()
                                           ? "materialization callback failed"
                                           : result.error_message);
            return;
        }
        if (!result.error_message.empty())
        {
            fail(std::move(responsibility), result.error_message);
            return;
        }

        if (!result.deferred_symbols.empty())
        {
            llvm::orc::SymbolNameSet deferred_symbol_names;
            for (const auto &symbol : result.deferred_symbols)
            {
                auto symbol_name = intern_symbol_name(engine, symbol.c_str(), mangle ? 1 : 0);
                if (!responsibility->getSymbols().count(symbol_name))
                {
                    fail(std::move(responsibility), "deferred symbol is not covered: " + symbol);
                    return;
                }
                if (requested_symbols.count(symbol_name))
                {
                    fail(std::move(responsibility), "requested symbol cannot be deferred: " + symbol);
                    return;
                }
                deferred_symbol_names.insert(symbol_name);
            }

            auto deferred_entries = entries_for(deferred_symbol_names);
            if (deferred_entries.size() != deferred_symbol_names.size())
            {
                fail(std::move(responsibility), "deferred symbol mapping is incomplete");
                return;
            }
            llvm::orc::SymbolFlagsMap deferred_flags;
            for (const auto &entry : deferred_entries)
                deferred_flags[entry.interned_name] = entry.flags;
            llvm::orc::SymbolStringPtr deferred_initializer;
            if (auto initializer = getInitializerSymbol())
            {
                if (deferred_symbol_names.count(initializer))
                    deferred_initializer = initializer;
            }
            auto deferred_interface = llvm::orc::MaterializationUnit::Interface(
                std::move(deferred_flags),
                std::move(deferred_initializer));
            auto deferred_unit = std::make_unique<LazyAbsoluteMaterializationUnit>(
                engine,
                unit_name,
                std::move(deferred_entries),
                std::move(deferred_interface),
                callback,
                discard_callback,
                mangle ? 1 : 0,
                materialize_requested_only ? 1 : 0,
                user_data);
            if (auto replace_error = responsibility->replace(std::move(deferred_unit)))
            {
                fail(std::move(responsibility), std::move(replace_error));
                return;
            }

            active_symbols.erase(
                std::remove_if(
                    active_symbols.begin(),
                    active_symbols.end(),
                    [&](const llvm::orc::SymbolStringPtr &symbol_name)
                    {
                        return deferred_symbol_names.count(symbol_name) != 0;
                    }),
                active_symbols.end());
        }

        if (!result.replacement_symbols.empty())
        {
            llvm::orc::SymbolNameSet active_symbol_names;
            for (const auto &symbol_name : active_symbols)
                active_symbol_names.insert(symbol_name);

            llvm::orc::SymbolNameSet replacement_symbol_names;
            llvm::orc::SymbolMap replacement_symbols;
            for (const auto &symbol : result.replacement_symbols)
            {
                if (!has_text(symbol.name.c_str()))
                {
                    fail(std::move(responsibility), "replacement symbol name is empty");
                    return;
                }
                auto symbol_name = intern_symbol_name(engine, symbol.name.c_str(), mangle ? 1 : 0);
                auto symbol_info = responsibility->getSymbols().find(symbol_name);
                if (symbol_info == responsibility->getSymbols().end())
                {
                    fail(std::move(responsibility), "replacement symbol is not covered: " + symbol.name);
                    return;
                }
                if (!active_symbol_names.count(symbol_name))
                {
                    fail(std::move(responsibility), "replacement symbol is no longer active: " + symbol.name);
                    return;
                }
                if (replacement_symbol_names.count(symbol_name))
                {
                    fail(std::move(responsibility), "replacement symbol is duplicated: " + symbol.name);
                    return;
                }
                replacement_symbol_names.insert(symbol_name);
                replacement_symbols[symbol_name] = llvm::orc::ExecutorSymbolDef(
                    llvm::orc::ExecutorAddr(symbol.address),
                    symbol.has_flags ? symbol.flags : symbol_info->second);
            }

            if (auto replace_error = responsibility->replace(llvm::orc::absoluteSymbols(std::move(replacement_symbols))))
            {
                fail(std::move(responsibility), std::move(replace_error));
                return;
            }

            active_symbols.erase(
                std::remove_if(
                    active_symbols.begin(),
                    active_symbols.end(),
                    [&](const llvm::orc::SymbolStringPtr &symbol_name)
                    {
                        return replacement_symbol_names.count(symbol_name) != 0;
                    }),
                active_symbols.end());
        }

        if (!result.delegated_responsibility_symbols.empty())
        {
            active_symbols.erase(
                std::remove_if(
                    active_symbols.begin(),
                    active_symbols.end(),
                    [&](const llvm::orc::SymbolStringPtr &symbol_name)
                    {
                        return std::find(
                                   result.delegated_responsibility_symbols.begin(),
                                   result.delegated_responsibility_symbols.end(),
                                   symbol_name) != result.delegated_responsibility_symbols.end();
                    }),
                active_symbols.end());
        }

        if (!result.delegated_symbols.empty())
        {
            llvm::orc::SymbolNameSet active_symbol_names;
            for (const auto &symbol_name : active_symbols)
                active_symbol_names.insert(symbol_name);

            llvm::orc::SymbolNameSet delegated_symbol_names;
            llvm::orc::SymbolMap delegated_resolved_symbols;
            for (const auto &symbol : result.delegated_symbols)
            {
                if (!has_text(symbol.name.c_str()))
                {
                    fail(std::move(responsibility), "delegated symbol name is empty");
                    return;
                }
                auto symbol_name = intern_symbol_name(engine, symbol.name.c_str(), mangle ? 1 : 0);
                auto symbol_info = responsibility->getSymbols().find(symbol_name);
                if (symbol_info == responsibility->getSymbols().end())
                {
                    fail(std::move(responsibility), "delegated symbol is not covered: " + symbol.name);
                    return;
                }
                if (!active_symbol_names.count(symbol_name))
                {
                    fail(std::move(responsibility), "delegated symbol is no longer active: " + symbol.name);
                    return;
                }
                if (delegated_symbol_names.count(symbol_name))
                {
                    fail(std::move(responsibility), "delegated symbol is duplicated: " + symbol.name);
                    return;
                }
                delegated_symbol_names.insert(symbol_name);
                delegated_resolved_symbols[symbol_name] = llvm::orc::ExecutorSymbolDef(
                    llvm::orc::ExecutorAddr(symbol.address),
                    symbol.has_flags ? symbol.flags : symbol_info->second);
            }

            auto delegated_responsibility = responsibility->delegate(delegated_symbol_names);
            if (!delegated_responsibility)
            {
                fail(std::move(responsibility), delegated_responsibility.takeError());
                return;
            }
            auto delegated = std::move(*delegated_responsibility);
            if (auto resolve_error = delegated->notifyResolved(std::move(delegated_resolved_symbols)))
            {
                delegated->failMaterialization();
                fail(std::move(responsibility), std::move(resolve_error));
                return;
            }
            if (auto emit_error = delegated->notifyEmitted({}))
            {
                delegated->failMaterialization();
                fail(std::move(responsibility), std::move(emit_error));
                return;
            }

            active_symbols.erase(
                std::remove_if(
                    active_symbols.begin(),
                    active_symbols.end(),
                    [&](const llvm::orc::SymbolStringPtr &symbol_name)
                    {
                        return delegated_symbol_names.count(symbol_name) != 0;
                    }),
                active_symbols.end());
        }

        if (!result.materializing_symbols.empty())
        {
            llvm::orc::SymbolFlagsMap new_symbol_flags;
            for (const auto &symbol : result.materializing_symbols)
            {
                if (!has_text(symbol.name.c_str()))
                {
                    fail(std::move(responsibility), "materializing symbol name is empty");
                    return;
                }
                auto symbol_name = intern_symbol_name(engine, symbol.name.c_str(), mangle ? 1 : 0);
                if (responsibility->getSymbols().count(symbol_name) || new_symbol_flags.count(symbol_name))
                {
                    fail(std::move(responsibility), "materializing symbol is already covered: " + symbol.name);
                    return;
                }
                public_symbols[symbol_name] = {symbol.name, symbol.flags};
                new_symbol_flags[symbol_name] = symbol.flags;
            }
            if (auto define_error = responsibility->defineMaterializing(std::move(new_symbol_flags)))
            {
                fail(std::move(responsibility), std::move(define_error));
                return;
            }
            for (const auto &symbol : result.materializing_symbols)
                active_symbols.push_back(intern_symbol_name(engine, symbol.name.c_str(), mangle ? 1 : 0));
        }

        if (active_symbols.empty())
        {
            if (!result.emitted_dependencies.empty())
            {
                fail(std::move(responsibility), "emitted dependencies require active parent symbols");
                return;
            }
            return;
        }

        std::unordered_map<std::string, lljit_materialization_result::AbsoluteSymbol> resolved_by_name;
        resolved_by_name.reserve(result.symbols.size());
        for (const auto &symbol : result.symbols)
            resolved_by_name[symbol.name] = symbol;

        llvm::orc::SymbolMap resolved_symbols;
        for (const auto &symbol_name : active_symbols)
        {
            std::string lookup_name = public_name_for(symbol_name);
            auto resolved = resolved_by_name.find(lookup_name);
            if (resolved == resolved_by_name.end())
            {
                fail(std::move(responsibility), "materialization callback did not provide symbol: " + lookup_name);
                return;
            }
            auto symbol_info = responsibility->getSymbols().find(symbol_name);
            if (symbol_info == responsibility->getSymbols().end())
            {
                fail(std::move(responsibility), "materialization lost responsibility for symbol: " + lookup_name);
                return;
            }
            resolved_symbols[symbol_name] = llvm::orc::ExecutorSymbolDef(
                llvm::orc::ExecutorAddr(resolved->second.address),
                resolved->second.has_flags ? resolved->second.flags : symbol_info->second);
        }

        if (auto resolve_error = responsibility->notifyResolved(std::move(resolved_symbols)))
        {
            fail(std::move(responsibility), std::move(resolve_error));
            return;
        }
        std::vector<llvm::orc::SymbolDependenceGroup> emitted_dependencies;
        emitted_dependencies.reserve(result.emitted_dependencies.size());
        for (const auto &dependency : result.emitted_dependencies)
        {
            llvm::orc::SymbolDependenceGroup group;
            for (const auto &symbol : dependency.symbols)
            {
                auto symbol_name = intern_symbol_name(engine, symbol.c_str(), result.mangle ? 1 : 0);
                if (!responsibility->getSymbols().count(symbol_name))
                {
                    fail(std::move(responsibility), "emitted dependency symbol is not covered: " + symbol);
                    return;
                }
                group.Symbols.insert(symbol_name);
            }
            for (const auto &dependency_symbol : dependency.dependency_symbols)
                group.Dependencies[dependency.dependency_jd].insert(
                    intern_symbol_name(engine, dependency_symbol.c_str(), dependency.mangle ? 1 : 0));
            emitted_dependencies.push_back(std::move(group));
        }

        if (auto emit_error = responsibility->notifyEmitted(emitted_dependencies))
        {
            fail(std::move(responsibility), std::move(emit_error));
            return;
        }
    }

    void discard(const llvm::orc::JITDylib &, const llvm::orc::SymbolStringPtr &name) override
    {
        std::string public_name = public_name_for(name);
        if (discard_callback)
            discard_callback(unit_name.c_str(), public_name.c_str(), user_data);
        public_symbols.erase(name);
    }

    void fail(std::unique_ptr<llvm::orc::MaterializationResponsibility> responsibility, std::string message)
    {
        fail(std::move(responsibility), llvm::make_error<llvm::StringError>(std::move(message), llvm::inconvertibleErrorCode()));
    }

    void fail(std::unique_ptr<llvm::orc::MaterializationResponsibility> responsibility, llvm::Error error)
    {
        responsibility->failMaterialization();
        responsibility->getExecutionSession().reportError(std::move(error));
    }

    lljit_engine_t *engine = nullptr;
    std::string unit_name;
    lljit_absolute_materialization_callback_t callback = nullptr;
    lljit_absolute_discard_callback_t discard_callback = nullptr;
    bool mangle = true;
    bool materialize_requested_only = false;
    void *user_data = nullptr;
    llvm::DenseMap<llvm::orc::SymbolStringPtr, SymbolInfo> public_symbols;
};

static int define_lazy_absolute_symbols_impl(
    lljit_jitdylib_t *jitdylib,
    const char *unit_name,
    const char **symbols,
    const uint32_t *raw_symbol_flags,
    const uint32_t *raw_target_flags,
    uint64_t symbol_count,
    int exported,
    int weak,
    int mangle,
    int materialize_requested_only,
    lljit_absolute_materialization_callback_t callback,
    lljit_absolute_discard_callback_t discard_callback,
    void *user_data,
    const char *initializer_symbol,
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
    if (!callback)
    {
        set_error(error, "materialization callback is null");
        return 0;
    }
    if (!symbols || symbol_count == 0)
    {
        set_error(error, "materialization symbol list is empty");
        return 0;
    }
    if ((raw_symbol_flags && !raw_target_flags) || (!raw_symbol_flags && raw_target_flags))
    {
        set_error(error, "materialization symbol flags are incomplete");
        return 0;
    }

    llvm::orc::SymbolFlagsMap symbol_flags;
    std::vector<LazyAbsoluteMaterializationUnit::SymbolEntry> entries;
    entries.reserve(static_cast<size_t>(symbol_count));
    for (uint64_t index = 0; index < symbol_count; ++index)
    {
        const char *name = symbols[index];
        if (!has_text(name))
        {
            set_error(error, "materialization symbol name is empty");
            return 0;
        }
        auto symbol_name = intern_symbol_name(jitdylib->engine, name, mangle);
        auto flags = raw_symbol_flags
                         ? make_symbol_flags_from_raw(raw_symbol_flags[index], raw_target_flags[index])
                         : make_symbol_flags(exported, weak);
        symbol_flags[symbol_name] = flags;
        entries.push_back({name, std::move(symbol_name), flags});
    }

    llvm::orc::SymbolStringPtr init_symbol;
    if (has_text(initializer_symbol))
    {
        init_symbol = intern_symbol_name(jitdylib->engine, initializer_symbol, mangle);
        if (!symbol_flags.count(init_symbol))
        {
            set_error(error, "initializer symbol must be included in lazy absolute symbols");
            return 0;
        }
    }

    auto interface = llvm::orc::MaterializationUnit::Interface(std::move(symbol_flags), std::move(init_symbol));
    auto materialization_unit = std::make_unique<LazyAbsoluteMaterializationUnit>(
        jitdylib->engine,
        has_text(unit_name) ? unit_name : "<lljit-lazy-absolute>",
        std::move(entries),
        std::move(interface),
        callback,
        discard_callback,
        mangle,
        materialize_requested_only,
        user_data);
    if (auto define_error = jd->define(std::move(materialization_unit), rt))
    {
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

} // namespace

extern "C" {

void lljit_materialization_result_set_error(
    lljit_materialization_result_t *result,
    const char *message)
{
    if (!result)
        return;
    result->error_message = has_text(message) ? message : "materialization callback failed";
}

void lljit_materialization_result_set_absolute_symbol(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address)
{
    if (!result || !has_text(name))
        return;
    result->symbols.push_back({name, address, llvm::JITSymbolFlags(), false});
}

void lljit_materialization_result_set_absolute_symbol_with_flags(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address,
    uint32_t flags,
    uint32_t target_flags)
{
    if (!result || !has_text(name))
        return;
    result->symbols.push_back({name, address, make_symbol_flags_from_raw(flags, target_flags), true});
}

void lljit_materialization_result_define_materializing_symbol(
    lljit_materialization_result_t *result,
    const char *name,
    uint32_t flags,
    uint32_t target_flags)
{
    if (!result || !has_text(name))
        return;
    result->materializing_symbols.push_back({name, make_symbol_flags_from_raw(flags, target_flags)});
}

void lljit_materialization_result_defer_symbols(
    lljit_materialization_result_t *result,
    const char **symbols,
    uint64_t symbol_count)
{
    if (!result)
        return;
    if (!symbols || symbol_count == 0)
    {
        result->error_message = "deferred symbol list must be non-empty";
        return;
    }
    result->deferred_symbols.reserve(result->deferred_symbols.size() + static_cast<size_t>(symbol_count));
    for (uint64_t index = 0; index < symbol_count; ++index)
    {
        if (!has_text(symbols[index]))
        {
            result->error_message = "deferred symbol name is empty";
            return;
        }
        result->deferred_symbols.emplace_back(symbols[index]);
    }
}

void lljit_materialization_result_replace_absolute_symbol(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address)
{
    if (!result || !has_text(name))
        return;
    result->replacement_symbols.push_back({name, address, llvm::JITSymbolFlags(), false});
}

void lljit_materialization_result_replace_absolute_symbol_with_flags(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address,
    uint32_t flags,
    uint32_t target_flags)
{
    if (!result || !has_text(name))
        return;
    result->replacement_symbols.push_back({name, address, make_symbol_flags_from_raw(flags, target_flags), true});
}

void lljit_materialization_result_delegate_absolute_symbol(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address)
{
    if (!result || !has_text(name))
        return;
    result->delegated_symbols.push_back({name, address, llvm::JITSymbolFlags(), false});
}

void lljit_materialization_result_delegate_absolute_symbol_with_flags(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address,
    uint32_t flags,
    uint32_t target_flags)
{
    if (!result || !has_text(name))
        return;
    result->delegated_symbols.push_back({name, address, make_symbol_flags_from_raw(flags, target_flags), true});
}

lljit_materialization_responsibility_t *lljit_materialization_result_delegate_symbols(
    lljit_materialization_result_t *result,
    const char **symbols,
    uint64_t symbol_count,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!result || !result->engine || !result->responsibility)
    {
        set_error(error, "materialization responsibility is not available");
        return nullptr;
    }
    if (!symbols || symbol_count == 0)
    {
        set_error(error, "delegated symbol list must be non-empty");
        return nullptr;
    }

    llvm::orc::SymbolNameSet delegated_symbol_names;
    std::vector<llvm::orc::SymbolStringPtr> delegated_symbols;
    delegated_symbols.reserve(static_cast<size_t>(symbol_count));
    for (uint64_t index = 0; index < symbol_count; ++index)
    {
        const char *symbol = symbols[index];
        if (!has_text(symbol))
        {
            set_error(error, "delegated symbol name is empty");
            return nullptr;
        }
        auto symbol_name = intern_symbol_name(result->engine, symbol, result->mangle ? 1 : 0);
        if (!result->responsibility->getSymbols().count(symbol_name))
        {
            set_error(error, "delegated symbol is not covered: " + std::string(symbol));
            return nullptr;
        }
        if (delegated_symbol_names.count(symbol_name))
        {
            set_error(error, "delegated symbol is duplicated: " + std::string(symbol));
            return nullptr;
        }
        delegated_symbol_names.insert(symbol_name);
        delegated_symbols.push_back(symbol_name);
    }

    auto delegated_responsibility = result->responsibility->delegate(delegated_symbol_names);
    if (!delegated_responsibility)
    {
        set_error(error, delegated_responsibility.takeError());
        return nullptr;
    }

    auto *handle = new lljit_materialization_responsibility;
    handle->engine = result->engine;
    handle->mangle = result->mangle;
    handle->responsibility = std::move(*delegated_responsibility);
    handle->target_jitdylib_name = handle->responsibility->getTargetJITDylib().getName();
    result->delegated_responsibility_symbols.insert(
        result->delegated_responsibility_symbols.end(),
        delegated_symbols.begin(),
        delegated_symbols.end());
    return handle;
}

void lljit_materialization_responsibility_destroy(
    lljit_materialization_responsibility_t *responsibility)
{
    if (!responsibility)
        return;
    if (!responsibility->closed && responsibility->responsibility)
    {
        responsibility->responsibility->failMaterialization();
        responsibility->failed = true;
        responsibility->closed = true;
        responsibility->responsibility.reset();
    }
    delete responsibility;
}

int lljit_materialization_responsibility_is_closed(
    lljit_materialization_responsibility_t *responsibility)
{
    return !responsibility || responsibility->closed || !responsibility->responsibility;
}

const char *lljit_materialization_responsibility_target_jitdylib_name(
    lljit_materialization_responsibility_t *responsibility,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!responsibility || responsibility->closed || !responsibility->responsibility)
    {
        set_error(error, "MaterializationResponsibility is closed");
        return nullptr;
    }
    return responsibility->target_jitdylib_name.c_str();
}

lljit_resource_tracker_t *lljit_materialization_responsibility_resource_tracker(
    lljit_materialization_responsibility_t *responsibility,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!responsibility || responsibility->closed || !responsibility->responsibility || !responsibility->engine)
    {
        set_error(error, "MaterializationResponsibility is closed");
        return nullptr;
    }

    auto tracker_sp = responsibility->responsibility->getResourceTracker();
    if (!tracker_sp)
    {
        set_error(error, "materialization resource tracker is not available");
        return nullptr;
    }

    auto *tracker = new lljit_resource_tracker;
    tracker->engine = responsibility->engine;
    tracker->tracker = tracker_sp;
    return tracker;
}

uint64_t lljit_materialization_responsibility_resource_key(
    lljit_materialization_responsibility_t *responsibility,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!responsibility || responsibility->closed || !responsibility->responsibility)
    {
        set_error(error, "MaterializationResponsibility is closed");
        return 0;
    }

    auto tracker_sp = responsibility->responsibility->getResourceTracker();
    if (!tracker_sp)
    {
        set_error(error, "materialization resource tracker is not available");
        return 0;
    }

    llvm::orc::ResourceKey key = 0;
    if (auto key_error = tracker_sp->withResourceKeyDo(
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

int lljit_materialization_responsibility_notify_resolved_absolute_symbols(
    lljit_materialization_responsibility_t *responsibility,
    const char **symbols,
    const uint64_t *addresses,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t symbol_count,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!responsibility || responsibility->closed || !responsibility->responsibility || !responsibility->engine)
    {
        set_error(error, "MaterializationResponsibility is closed");
        return 0;
    }
    if (!symbols || !addresses || !flags || !target_flags || symbol_count == 0)
    {
        set_error(error, "resolved symbol arrays are empty or incomplete");
        return 0;
    }

    llvm::orc::SymbolMap resolved_symbols;
    for (uint64_t index = 0; index < symbol_count; ++index)
    {
        const char *symbol = symbols[index];
        if (!has_text(symbol))
        {
            set_error(error, "resolved symbol name is empty");
            return 0;
        }
        auto symbol_name = intern_symbol_name(responsibility->engine, symbol, responsibility->mangle ? 1 : 0);
        if (!responsibility->responsibility->getSymbols().count(symbol_name))
        {
            set_error(error, "resolved symbol is not covered: " + std::string(symbol));
            return 0;
        }
        if (resolved_symbols.count(symbol_name))
        {
            set_error(error, "resolved symbol is duplicated: " + std::string(symbol));
            return 0;
        }
        resolved_symbols[symbol_name] = llvm::orc::ExecutorSymbolDef(
            llvm::orc::ExecutorAddr(addresses[index]),
            make_symbol_flags_from_raw(flags[index], target_flags[index]));
    }

    if (auto resolve_error = responsibility->responsibility->notifyResolved(std::move(resolved_symbols)))
    {
        responsibility->responsibility->failMaterialization();
        responsibility->failed = true;
        responsibility->closed = true;
        responsibility->responsibility.reset();
        set_error(error, std::move(resolve_error));
        return 0;
    }

    responsibility->resolved = true;
    return 1;
}

int lljit_materialization_responsibility_define_materializing_symbols(
    lljit_materialization_responsibility_t *responsibility,
    const char **symbols,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t symbol_count,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!responsibility || responsibility->closed || !responsibility->responsibility || !responsibility->engine)
    {
        set_error(error, "MaterializationResponsibility is closed");
        return 0;
    }
    if (!symbols || !flags || !target_flags || symbol_count == 0)
    {
        set_error(error, "materializing symbol arrays are empty or incomplete");
        return 0;
    }

    llvm::orc::SymbolFlagsMap new_symbol_flags;
    for (uint64_t index = 0; index < symbol_count; ++index)
    {
        const char *symbol = symbols[index];
        if (!has_text(symbol))
        {
            set_error(error, "materializing symbol name is empty");
            return 0;
        }
        auto symbol_name = intern_symbol_name(responsibility->engine, symbol, responsibility->mangle ? 1 : 0);
        if (responsibility->responsibility->getSymbols().count(symbol_name) || new_symbol_flags.count(symbol_name))
        {
            set_error(error, "materializing symbol is already covered: " + std::string(symbol));
            return 0;
        }
        new_symbol_flags[symbol_name] = make_symbol_flags_from_raw(flags[index], target_flags[index]);
    }

    if (auto define_error = responsibility->responsibility->defineMaterializing(std::move(new_symbol_flags)))
    {
        responsibility->responsibility->failMaterialization();
        responsibility->failed = true;
        responsibility->closed = true;
        responsibility->responsibility.reset();
        set_error(error, std::move(define_error));
        return 0;
    }
    return 1;
}

int lljit_materialization_responsibility_add_emitted_dependency(
    lljit_materialization_responsibility_t *responsibility,
    const char **symbols,
    uint64_t symbol_count,
    lljit_jitdylib_t *dependency_jitdylib,
    const char **dependency_symbols,
    uint64_t dependency_symbol_count,
    int mangle,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!responsibility || responsibility->closed || !responsibility->responsibility || !responsibility->engine)
    {
        set_error(error, "MaterializationResponsibility is closed");
        return 0;
    }
    if (!symbols || symbol_count == 0 || !dependency_symbols || dependency_symbol_count == 0)
    {
        set_error(error, "emitted dependency symbol lists must be non-empty");
        return 0;
    }
    auto *dependency_jd = require_jitdylib(dependency_jitdylib, error);
    if (!dependency_jd)
        return 0;
    if (dependency_jitdylib->engine != responsibility->engine)
    {
        set_error(error, "dependency JITDylib belongs to a different LLJIT engine");
        return 0;
    }

    lljit_materialization_responsibility::EmittedDependency dependency;
    dependency.dependency_jd = dependency_jd;
    dependency.mangle = mangle != 0;
    dependency.symbols.reserve(static_cast<size_t>(symbol_count));
    dependency.dependency_symbols.reserve(static_cast<size_t>(dependency_symbol_count));

    for (uint64_t index = 0; index < symbol_count; ++index)
    {
        const char *symbol = symbols[index];
        if (!has_text(symbol))
        {
            set_error(error, "emitted dependency symbol name is empty");
            return 0;
        }
        auto symbol_name = intern_symbol_name(responsibility->engine, symbol, responsibility->mangle ? 1 : 0);
        if (!responsibility->responsibility->getSymbols().count(symbol_name))
        {
            set_error(error, "emitted dependency symbol is not covered: " + std::string(symbol));
            return 0;
        }
        dependency.symbols.emplace_back(symbol);
    }

    for (uint64_t index = 0; index < dependency_symbol_count; ++index)
    {
        const char *dependency_symbol = dependency_symbols[index];
        if (!has_text(dependency_symbol))
        {
            set_error(error, "emitted dependency target symbol name is empty");
            return 0;
        }
        dependency.dependency_symbols.emplace_back(dependency_symbol);
    }

    responsibility->emitted_dependencies.push_back(std::move(dependency));
    return 1;
}

int lljit_materialization_responsibility_notify_emitted(
    lljit_materialization_responsibility_t *responsibility,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!responsibility || responsibility->closed || !responsibility->responsibility)
    {
        set_error(error, "MaterializationResponsibility is closed");
        return 0;
    }

    std::vector<llvm::orc::SymbolDependenceGroup> emitted_dependencies;
    emitted_dependencies.reserve(responsibility->emitted_dependencies.size());
    for (const auto &dependency : responsibility->emitted_dependencies)
    {
        llvm::orc::SymbolDependenceGroup group;
        for (const auto &symbol : dependency.symbols)
        {
            auto symbol_name = intern_symbol_name(responsibility->engine, symbol.c_str(), responsibility->mangle ? 1 : 0);
            if (!responsibility->responsibility->getSymbols().count(symbol_name))
            {
                responsibility->responsibility->failMaterialization();
                responsibility->failed = true;
                responsibility->closed = true;
                responsibility->responsibility.reset();
                set_error(error, "emitted dependency symbol is not covered: " + symbol);
                return 0;
            }
            group.Symbols.insert(symbol_name);
        }
        for (const auto &dependency_symbol : dependency.dependency_symbols)
            group.Dependencies[dependency.dependency_jd].insert(
                intern_symbol_name(responsibility->engine, dependency_symbol.c_str(), dependency.mangle ? 1 : 0));
        emitted_dependencies.push_back(std::move(group));
    }

    if (auto emit_error = responsibility->responsibility->notifyEmitted(emitted_dependencies))
    {
        responsibility->responsibility->failMaterialization();
        responsibility->failed = true;
        responsibility->closed = true;
        responsibility->responsibility.reset();
        set_error(error, std::move(emit_error));
        return 0;
    }

    responsibility->emitted = true;
    responsibility->closed = true;
    responsibility->responsibility.reset();
    return 1;
}

void lljit_materialization_responsibility_fail(
    lljit_materialization_responsibility_t *responsibility)
{
    if (!responsibility || responsibility->closed || !responsibility->responsibility)
        return;
    responsibility->responsibility->failMaterialization();
    responsibility->failed = true;
    responsibility->closed = true;
    responsibility->responsibility.reset();
}

void lljit_materialization_responsibility_fail_with_message(
    lljit_materialization_responsibility_t *responsibility,
    const char *message)
{
    if (!responsibility || responsibility->closed || !responsibility->responsibility)
        return;
    std::string error_message = has_text(message) ? message : "MaterializationResponsibility failed";
    auto &session = responsibility->responsibility->getExecutionSession();
    responsibility->responsibility->failMaterialization();
    responsibility->failed = true;
    responsibility->closed = true;
    responsibility->responsibility.reset();
    session.reportError(
        llvm::make_error<llvm::StringError>(
            std::move(error_message),
            llvm::inconvertibleErrorCode()));
}

lljit_resource_tracker_t *lljit_materialization_result_resource_tracker(
    lljit_materialization_result_t *result,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!result || !result->resource_tracker)
    {
        set_error(error, "materialization resource tracker is not available");
        return nullptr;
    }
    auto *tracker = new lljit_resource_tracker;
    tracker->engine = result->engine;
    tracker->tracker = result->resource_tracker;
    return tracker;
}

uint64_t lljit_materialization_result_resource_key(
    lljit_materialization_result_t *result,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!result || !result->resource_tracker)
    {
        set_error(error, "materialization resource tracker is not available");
        return 0;
    }

    llvm::orc::ResourceKey key = 0;
    if (auto key_error = result->resource_tracker->withResourceKeyDo(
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

void lljit_materialization_result_add_emitted_dependency(
    lljit_materialization_result_t *result,
    const char **symbols,
    uint64_t symbol_count,
    lljit_jitdylib_t *dependency_jitdylib,
    const char **dependency_symbols,
    uint64_t dependency_symbol_count,
    int mangle)
{
    if (!result)
        return;
    if (!symbols || symbol_count == 0 || !dependency_symbols || dependency_symbol_count == 0)
    {
        result->error_message = "emitted dependency symbol lists must be non-empty";
        return;
    }
    auto *dependency_jd = require_jitdylib(dependency_jitdylib, nullptr);
    if (!dependency_jd)
    {
        result->error_message = "dependency JITDylib handle is null, closed, or detached from its engine";
        return;
    }
    if (result->engine && dependency_jitdylib->engine != result->engine)
    {
        result->error_message = "dependency JITDylib belongs to a different engine";
        return;
    }

    lljit_materialization_result::EmittedDependency dependency;
    dependency.dependency_jd = dependency_jd;
    dependency.mangle = mangle != 0;
    dependency.symbols.reserve(static_cast<size_t>(symbol_count));
    dependency.dependency_symbols.reserve(static_cast<size_t>(dependency_symbol_count));
    for (uint64_t index = 0; index < symbol_count; ++index)
    {
        if (!has_text(symbols[index]))
        {
            result->error_message = "emitted dependency symbol name is empty";
            return;
        }
        dependency.symbols.emplace_back(symbols[index]);
    }
    for (uint64_t index = 0; index < dependency_symbol_count; ++index)
    {
        if (!has_text(dependency_symbols[index]))
        {
            result->error_message = "dependency symbol name is empty";
            return;
        }
        dependency.dependency_symbols.emplace_back(dependency_symbols[index]);
    }
    result->emitted_dependencies.push_back(std::move(dependency));
}

const char *lljit_materialization_result_unit_name(
    const lljit_materialization_result_t *result)
{
    if (!result)
        return "";
    return result->unit_name.c_str();
}

const char *lljit_materialization_result_target_jitdylib_name(
    const lljit_materialization_result_t *result)
{
    if (!result)
        return "";
    return result->target_jitdylib_name.c_str();
}

uint64_t lljit_materialization_result_responsible_symbol_count(
    const lljit_materialization_result_t *result)
{
    if (!result)
        return 0;
    return static_cast<uint64_t>(result->responsible_symbols.size());
}

const char *lljit_materialization_result_responsible_symbol(
    const lljit_materialization_result_t *result,
    uint64_t index)
{
    if (!result || index >= result->responsible_symbols.size())
        return "";
    return result->responsible_symbols[static_cast<size_t>(index)].name.c_str();
}

uint32_t lljit_materialization_result_responsible_symbol_flags(
    const lljit_materialization_result_t *result,
    uint64_t index)
{
    if (!result || index >= result->responsible_symbols.size())
        return 0;
    return static_cast<uint32_t>(result->responsible_symbols[static_cast<size_t>(index)].flags.getRawFlagsValue());
}

uint32_t lljit_materialization_result_responsible_symbol_target_flags(
    const lljit_materialization_result_t *result,
    uint64_t index)
{
    if (!result || index >= result->responsible_symbols.size())
        return 0;
    return static_cast<uint32_t>(result->responsible_symbols[static_cast<size_t>(index)].flags.getTargetFlags());
}

uint64_t lljit_materialization_result_requested_symbol_count(
    const lljit_materialization_result_t *result)
{
    if (!result)
        return 0;
    return static_cast<uint64_t>(result->requested_symbols.size());
}

const char *lljit_materialization_result_requested_symbol(
    const lljit_materialization_result_t *result,
    uint64_t index)
{
    if (!result || index >= result->requested_symbols.size())
        return "";
    return result->requested_symbols[static_cast<size_t>(index)].name.c_str();
}

uint32_t lljit_materialization_result_requested_symbol_flags(
    const lljit_materialization_result_t *result,
    uint64_t index)
{
    if (!result || index >= result->requested_symbols.size())
        return 0;
    return static_cast<uint32_t>(result->requested_symbols[static_cast<size_t>(index)].flags.getRawFlagsValue());
}

uint32_t lljit_materialization_result_requested_symbol_target_flags(
    const lljit_materialization_result_t *result,
    uint64_t index)
{
    if (!result || index >= result->requested_symbols.size())
        return 0;
    return static_cast<uint32_t>(result->requested_symbols[static_cast<size_t>(index)].flags.getTargetFlags());
}

const char *lljit_materialization_result_initializer_symbol(
    const lljit_materialization_result_t *result)
{
    if (!result)
        return "";
    return result->initializer_symbol.c_str();
}

int lljit_jitdylib_define_basic_ir_materialization_unit(
    lljit_jitdylib_t *jitdylib,
    lljit_thread_safe_module_t *module,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    return define_basic_ir_materialization_unit(jitdylib, module, tracker, error);
}

int lljit_jitdylib_define_basic_object_materialization_unit(
    lljit_jitdylib_t *jitdylib,
    const char *object_name,
    const char *data,
    uint64_t size,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!data)
    {
        set_error(error, "object input is null");
        return 0;
    }
    auto buffer = make_buffer(data, size, has_text(object_name) ? object_name : "<lljit-object-mu>");
    return define_basic_object_materialization_unit(jitdylib, std::move(buffer), tracker, error);
}

int lljit_jitdylib_define_basic_object_file_materialization_unit(
    lljit_jitdylib_t *jitdylib,
    const char *path,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!has_text(path))
    {
        set_error(error, "object file path is empty");
        return 0;
    }
    auto expected_buffer = llvm::MemoryBuffer::getFile(path, false, false);
    if (!expected_buffer)
    {
        set_error(error, "failed to read object file: " + std::string(path));
        return 0;
    }
    return define_basic_object_materialization_unit(jitdylib, std::move(*expected_buffer), tracker, error);
}

int lljit_jitdylib_define_lazy_absolute_symbols(
    lljit_jitdylib_t *jitdylib,
    const char *unit_name,
    const char **symbols,
    uint64_t symbol_count,
    int exported,
    int weak,
    int mangle,
    int materialize_requested_only,
    lljit_absolute_materialization_callback_t callback,
    lljit_absolute_discard_callback_t discard_callback,
    void *user_data,
    const char *initializer_symbol,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    return define_lazy_absolute_symbols_impl(
        jitdylib,
        unit_name,
        symbols,
        nullptr,
        nullptr,
        symbol_count,
        exported,
        weak,
        mangle,
        materialize_requested_only,
        callback,
        discard_callback,
        user_data,
        initializer_symbol,
        tracker,
        error);
}

int lljit_jitdylib_define_lazy_absolute_symbols_with_flags(
    lljit_jitdylib_t *jitdylib,
    const char *unit_name,
    const char **symbols,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t symbol_count,
    int mangle,
    int materialize_requested_only,
    lljit_absolute_materialization_callback_t callback,
    lljit_absolute_discard_callback_t discard_callback,
    void *user_data,
    const char *initializer_symbol,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    return define_lazy_absolute_symbols_impl(
        jitdylib,
        unit_name,
        symbols,
        flags,
        target_flags,
        symbol_count,
        0,
        0,
        mangle,
        materialize_requested_only,
        callback,
        discard_callback,
        user_data,
        initializer_symbol,
        tracker,
        error);
}

int lljit_jitdylib_define_custom_materialization_unit(
    lljit_jitdylib_t *jitdylib,
    const char *unit_name,
    const char **symbols,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t symbol_count,
    int mangle,
    int materialize_requested_only,
    lljit_absolute_materialization_callback_t callback,
    lljit_absolute_discard_callback_t discard_callback,
    void *user_data,
    const char *initializer_symbol,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    return define_lazy_absolute_symbols_impl(
        jitdylib,
        unit_name,
        symbols,
        flags,
        target_flags,
        symbol_count,
        0,
        0,
        mangle,
        materialize_requested_only,
        callback,
        discard_callback,
        user_data,
        initializer_symbol,
        tracker,
        error);
}

} // extern "C"
