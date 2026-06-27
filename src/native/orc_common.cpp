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

llvm::orc::JITDylib *find_jitdylib(lljit_engine_t *engine, const char *name, lljit_error_t **error)
{
    if (!engine || !engine->jit)
    {
        set_error(error, "lljit engine is null or closed");
        return nullptr;
    }
    if (!has_text(name))
        return &engine->jit->getMainJITDylib();

    auto *jd = engine->jit->getJITDylibByName(name);
    if (!jd)
        set_error(error, "JITDylib not found: " + std::string(name));
    return jd;
}

lljit_jitdylib_t *wrap_jitdylib(lljit_engine_t *engine, llvm::orc::JITDylib &jd)
{
    auto *handle = new lljit_jitdylib;
    handle->engine = engine;
    handle->jd = &jd;
    handle->name = jd.getName();
    return handle;
}

llvm::orc::JITDylib *require_jitdylib(lljit_jitdylib_t *jitdylib, lljit_error_t **error)
{
    if (!jitdylib || jitdylib->closed || !jitdylib->engine || !jitdylib->engine->jit || !jitdylib->jd)
    {
        set_error(error, "JITDylib handle is null, closed, or detached from its engine");
        return nullptr;
    }
    return jitdylib->jd;
}

llvm::orc::ExecutionSession *require_execution_session(lljit_execution_session_t *session, lljit_error_t **error)
{
    if (!session || session->closed || !session->engine || !session->engine->jit || !session->session)
    {
        set_error(error, "ExecutionSession handle is null, closed, or detached from its engine");
        return nullptr;
    }
    return session->session;
}

llvm::orc::JITTargetMachineBuilder *require_jtmb(
    lljit_jit_target_machine_builder_t *jtmb,
    lljit_error_t **error)
{
    if (!jtmb)
    {
        set_error(error, "JITTargetMachineBuilder handle is null");
        return nullptr;
    }
    return &jtmb->builder;
}

llvm::orc::IndirectStubsManager *require_indirect_stubs_manager(
    lljit_indirect_stubs_manager_t *manager,
    lljit_error_t **error)
{
    if (!manager || manager->closed || !manager->manager)
    {
        set_error(error, "IndirectStubsManager handle is null or closed");
        return nullptr;
    }
    return manager->manager.get();
}

llvm::orc::LazyCallThroughManager *require_lazy_call_through_manager(
    lljit_lazy_call_through_manager_t *manager,
    lljit_error_t **error)
{
    if (!manager || manager->closed || !manager->manager || !manager->engine || !manager->engine->jit)
    {
        set_error(error, "LazyCallThroughManager handle is null, closed, or detached from its engine");
        return nullptr;
    }
    return manager->manager.get();
}

llvm::orc::MangleAndInterner *require_mangler(lljit_mangle_and_interner_t *mangler, lljit_error_t **error)
{
    if (!mangler || mangler->closed || !mangler->mangler)
    {
        set_error(error, "MangleAndInterner handle is null or closed");
        return nullptr;
    }
    if (!require_execution_session(mangler->session, error))
        return nullptr;
    return mangler->mangler.get();
}

llvm::orc::LocalCXXRuntimeOverrides *require_cxx_runtime_overrides(
    lljit_cxx_runtime_overrides_t *overrides,
    lljit_error_t **error)
{
    if (!overrides || overrides->closed)
    {
        set_error(error, "LocalCXXRuntimeOverrides handle is null or closed");
        return nullptr;
    }
    return &overrides->overrides;
}

llvm::orc::CtorDtorRunner *require_ctor_dtor_runner(
    lljit_ctor_dtor_runner_t *runner,
    lljit_error_t **error)
{
    if (!runner || runner->closed || !runner->engine || !runner->engine->jit || !runner->jd || !runner->runner)
    {
        set_error(error, "CtorDtorRunner handle is null, closed, or detached from its engine");
        return nullptr;
    }
    return runner->runner.get();
}

llvm::orc::IRLayer *require_ir_layer(lljit_ir_layer_t *layer, lljit_error_t **error)
{
    if (!layer || layer->closed || !layer->engine || !layer->engine->jit || !layer->layer)
    {
        set_error(error, "IRLayer handle is null, closed, or detached from its engine");
        return nullptr;
    }
    return layer->layer;
}

llvm::orc::ObjectLayer *require_object_layer(lljit_object_layer_t *layer, lljit_error_t **error)
{
    if (!layer || layer->closed || !layer->engine || !layer->engine->jit || !layer->layer)
    {
        set_error(error, "ObjectLayer handle is null, closed, or detached from its engine");
        return nullptr;
    }
    return layer->layer;
}

llvm::orc::ObjectLinkingLayer *require_object_linking_layer(lljit_object_layer_t *layer, lljit_error_t **error)
{
    auto *native_layer = require_object_layer(layer, error);
    if (!native_layer)
        return nullptr;
    auto *object_linking_layer = llvm::dyn_cast<llvm::orc::ObjectLinkingLayer>(native_layer);
    if (!object_linking_layer)
    {
        set_error(error, "ObjectLayer is not an ObjectLinkingLayer");
        return nullptr;
    }
    return object_linking_layer;
}

llvm::orc::LinkGraphLinkingLayer::Plugin *require_object_linking_layer_plugin(
    lljit_object_linking_layer_plugin_t *plugin,
    lljit_error_t **error)
{
    if (!plugin || plugin->closed || plugin->removed || !plugin->engine || !plugin->engine->jit || !plugin->layer || !plugin->plugin)
    {
        set_error(error, "ObjectLinkingLayer plugin handle is null, closed, removed, or detached from its engine");
        return nullptr;
    }
    return plugin->plugin.get();
}

llvm::orc::IRCompileLayer::IRCompiler *require_ir_compiler(
    lljit_ir_compiler_t *compiler,
    lljit_error_t **error)
{
    if (!compiler || compiler->closed || !compiler->engine || !compiler->engine->jit || !compiler->compiler)
    {
        set_error(error, "IRCompiler handle is null, closed, or detached from its engine");
        return nullptr;
    }
    return compiler->compiler;
}

llvm::orc::ResourceTrackerSP tracker_or_default(
    lljit_jitdylib_t *jitdylib,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (tracker)
    {
        if (tracker->closed || !tracker->tracker)
        {
            set_error(error, "ResourceTracker is closed");
            return nullptr;
        }
        if (tracker->engine != jitdylib->engine)
        {
            set_error(error, "ResourceTracker belongs to a different LLJIT engine");
            return nullptr;
        }
        return tracker->tracker;
    }
    return jitdylib->jd->getDefaultResourceTracker();
}

llvm::orc::JITDylibSearchOrder make_search_order(
    const lljit_jitdylib_t **order,
    uint64_t count,
    lljit_engine_t *engine,
    lljit_error_t **error)
{
    llvm::orc::JITDylibSearchOrder search_order;
    for (uint64_t i = 0; i < count; ++i)
    {
        const lljit_jitdylib_t *entry = order ? order[i] : nullptr;
        if (!entry || entry->closed || !entry->jd || entry->engine != engine)
        {
            set_error(error, "link-order entry is null, closed, or belongs to a different engine");
            return {};
        }
        search_order.push_back({entry->jd, llvm::orc::JITDylibLookupFlags::MatchExportedSymbolsOnly});
    }
    return search_order;
}

std::optional<llvm::orc::JITDylibLookupFlags> parse_jitdylib_lookup_flags(int flags, lljit_error_t **error)
{
    switch (flags)
    {
    case 0:
        return llvm::orc::JITDylibLookupFlags::MatchExportedSymbolsOnly;
    case 1:
        return llvm::orc::JITDylibLookupFlags::MatchAllSymbols;
    default:
        set_error(error, "unknown JITDylib lookup flags value: " + std::to_string(flags));
        return std::nullopt;
    }
}

std::optional<llvm::orc::SymbolLookupFlags> parse_symbol_lookup_flags(int flags, lljit_error_t **error)
{
    switch (flags)
    {
    case 0:
        return llvm::orc::SymbolLookupFlags::RequiredSymbol;
    case 1:
        return llvm::orc::SymbolLookupFlags::WeaklyReferencedSymbol;
    default:
        set_error(error, "unknown symbol lookup flags value: " + std::to_string(flags));
        return std::nullopt;
    }
}

std::optional<llvm::orc::LookupKind> parse_lookup_kind(int kind, lljit_error_t **error)
{
    switch (kind)
    {
    case 0:
        return llvm::orc::LookupKind::Static;
    case 1:
        return llvm::orc::LookupKind::DLSym;
    default:
        set_error(error, "unknown lookup kind value: " + std::to_string(kind));
        return std::nullopt;
    }
}

std::optional<llvm::orc::SymbolState> parse_symbol_state(int state, lljit_error_t **error)
{
    switch (state)
    {
    case 1:
        return llvm::orc::SymbolState::NeverSearched;
    case 2:
        return llvm::orc::SymbolState::Materializing;
    case 3:
        return llvm::orc::SymbolState::Resolved;
    case 4:
        return llvm::orc::SymbolState::Emitted;
    case 5:
        return llvm::orc::SymbolState::Ready;
    default:
        set_error(error, "unknown symbol state value: " + std::to_string(state));
        return std::nullopt;
    }
}

llvm::orc::JITDylibSearchOrder make_search_order_with_flags(
    const lljit_jitdylib_t **order,
    const int *order_flags,
    uint64_t count,
    lljit_engine_t *engine,
    lljit_error_t **error)
{
    llvm::orc::JITDylibSearchOrder search_order;
    search_order.reserve(static_cast<size_t>(count));
    for (uint64_t i = 0; i < count; ++i)
    {
        const lljit_jitdylib_t *entry = order ? order[i] : nullptr;
        if (!entry || entry->closed || !entry->jd || entry->engine != engine)
        {
            set_error(error, "lookup search-order entry is null, closed, or belongs to a different engine");
            return {};
        }
        auto flags = parse_jitdylib_lookup_flags(order_flags ? order_flags[i] : 0, error);
        if (!flags)
            return {};
        search_order.push_back({entry->jd, *flags});
    }
    return search_order;
}

std::unique_ptr<llvm::MemoryBuffer> make_buffer(const char *data, uint64_t size, const char *name)
{
    const char *buffer_name = has_text(name) ? name : "<lljit-buffer>";
    return llvm::MemoryBuffer::getMemBufferCopy(llvm::StringRef(data, static_cast<size_t>(size)), buffer_name);
}

void apply_engine_layout(lljit_engine_t *engine, llvm::orc::ThreadSafeModule &module)
{
    if (!engine || !engine->jit)
        return;
    module.withModuleDo([&](llvm::Module &llvm_module) {
        llvm_module.setDataLayout(engine->jit->getDataLayout());
        if (llvm_module.getTargetTriple().empty())
            llvm_module.setTargetTriple(llvm::Triple(engine->jit->getTargetTriple().str()));
    });
}

llvm::Expected<llvm::orc::ThreadSafeModule> parse_ir_module_from_string(
    lljit_engine_t *engine,
    const char *module_name,
    llvm::StringRef ir)
{
    if (!ir.data())
        return llvm::make_error<llvm::StringError>("LLVM IR input is null", llvm::inconvertibleErrorCode());

    auto context = std::make_unique<llvm::LLVMContext>();
    llvm::SMDiagnostic diagnostic;
    const char *buffer_name = has_text(module_name) ? module_name : "<lljit-ir>";
    auto buffer = llvm::MemoryBuffer::getMemBuffer(ir, buffer_name, false);
    auto module = llvm::parseIR(buffer->getMemBufferRef(), diagnostic, *context);
    if (!module)
        return llvm::make_error<llvm::StringError>(diagnostic_to_string(diagnostic), llvm::inconvertibleErrorCode());

    module->setDataLayout(engine->jit->getDataLayout());
    if (module->getTargetTriple().empty())
        module->setTargetTriple(llvm::Triple(engine->jit->getTargetTriple().str()));

    return llvm::orc::ThreadSafeModule(std::move(module), std::move(context));
}

llvm::Expected<llvm::orc::ThreadSafeModule> parse_ir_module(
    lljit_engine_t *engine,
    const char *module_name,
    const char *ir)
{
    if (!ir)
        return llvm::make_error<llvm::StringError>("LLVM IR input is null", llvm::inconvertibleErrorCode());
    return parse_ir_module_from_string(engine, module_name, llvm::StringRef(ir));
}

llvm::Expected<llvm::orc::ThreadSafeModule> parse_ir_module_with_context(
    lljit_thread_safe_context_t *context,
    const char *source_name,
    const char *ir)
{
    if (!context || context->closed)
        return llvm::make_error<llvm::StringError>("ThreadSafeContext is null or closed", llvm::inconvertibleErrorCode());
    if (!ir)
        return llvm::make_error<llvm::StringError>("LLVM IR input is null", llvm::inconvertibleErrorCode());

    llvm::SMDiagnostic diagnostic;
    const char *buffer_name = has_text(source_name) ? source_name : "<lljit-ir>";
    auto buffer = llvm::MemoryBuffer::getMemBuffer(llvm::StringRef(ir), buffer_name, false);
    auto module = context->context.withContextDo([&](llvm::LLVMContext *llvm_context) {
        return llvm::parseIR(buffer->getMemBufferRef(), diagnostic, *llvm_context);
    });
    if (!module)
        return llvm::make_error<llvm::StringError>(diagnostic_to_string(diagnostic), llvm::inconvertibleErrorCode());

    return llvm::orc::ThreadSafeModule(std::move(module), context->context);
}

llvm::Expected<llvm::orc::ThreadSafeModule> parse_bitcode_module(
    lljit_engine_t *engine,
    const char *module_name,
    const char *data,
    uint64_t size)
{
    if (!data)
        return llvm::make_error<llvm::StringError>("LLVM bitcode input is null", llvm::inconvertibleErrorCode());

    auto context = std::make_unique<llvm::LLVMContext>();
    auto buffer = make_buffer(data, size, has_text(module_name) ? module_name : "<lljit-bitcode>");
    auto expected_module = llvm::parseBitcodeFile(buffer->getMemBufferRef(), *context);
    if (!expected_module)
        return expected_module.takeError();

    auto module = std::move(*expected_module);
    module->setDataLayout(engine->jit->getDataLayout());
    if (module->getTargetTriple().empty())
        module->setTargetTriple(llvm::Triple(engine->jit->getTargetTriple().str()));

    return llvm::orc::ThreadSafeModule(std::move(module), std::move(context));
}

llvm::Expected<llvm::orc::ThreadSafeModule> parse_bitcode_module_with_context(
    lljit_thread_safe_context_t *context,
    const char *source_name,
    const char *data,
    uint64_t size)
{
    if (!context || context->closed)
        return llvm::make_error<llvm::StringError>("ThreadSafeContext is null or closed", llvm::inconvertibleErrorCode());
    if (!data)
        return llvm::make_error<llvm::StringError>("LLVM bitcode input is null", llvm::inconvertibleErrorCode());

    auto buffer = make_buffer(data, size, has_text(source_name) ? source_name : "<lljit-bitcode>");
    auto expected_module = context->context.withContextDo([&](llvm::LLVMContext *llvm_context) {
        return llvm::parseBitcodeFile(buffer->getMemBufferRef(), *llvm_context);
    });
    if (!expected_module)
        return expected_module.takeError();

    return llvm::orc::ThreadSafeModule(std::move(*expected_module), context->context);
}

int add_thread_safe_module(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    llvm::Expected<llvm::orc::ThreadSafeModule> expected_module,
    lljit_error_t **error)
{
    auto *jd = find_jitdylib(engine, jitdylib_name, error);
    if (!jd)
        return 0;
    if (!expected_module)
    {
        set_error(error, expected_module.takeError());
        return 0;
    }
    if (auto add_error = engine->jit->addIRModule(*jd, std::move(*expected_module)))
    {
        set_error(error, std::move(add_error));
        return 0;
    }
    return 1;
}

int add_lazy_thread_safe_module(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    llvm::Expected<llvm::orc::ThreadSafeModule> expected_module,
    lljit_error_t **error)
{
    auto *jd = find_jitdylib(engine, jitdylib_name, error);
    if (!jd)
        return 0;
    if (!expected_module)
    {
        set_error(error, expected_module.takeError());
        return 0;
    }
    if (!engine || !engine->lazy_jit)
    {
        set_error(error, "engine is not an LLLazyJIT instance");
        return 0;
    }
    auto *lazy_jit = static_cast<llvm::orc::LLLazyJIT *>(engine->jit.get());
    if (auto add_error = lazy_jit->addLazyIRModule(*jd, std::move(*expected_module)))
    {
        set_error(error, std::move(add_error));
        return 0;
    }
    return 1;
}

int add_owned_thread_safe_module(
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
    llvm::Error add_error = jitdylib->engine->jit->addIRModule(rt, std::move(module->module));
    if (add_error)
    {
        set_error(error, std::move(add_error));
        return 0;
    }
    module->consumed = true;
    return 1;
}

int add_owned_lazy_thread_safe_module(
    lljit_jitdylib_t *jitdylib,
    lljit_thread_safe_module_t *module,
    lljit_error_t **error)
{
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    if (!module || module->consumed || !module->module)
    {
        set_error(error, "ThreadSafeModule is null or already consumed");
        return 0;
    }
    if (!jitdylib->engine || !jitdylib->engine->lazy_jit)
    {
        set_error(error, "engine is not an LLLazyJIT instance");
        return 0;
    }
    auto *lazy_jit = static_cast<llvm::orc::LLLazyJIT *>(jitdylib->engine->jit.get());
    apply_engine_layout(jitdylib->engine, module->module);
    if (auto add_error = lazy_jit->addLazyIRModule(*jd, std::move(module->module)))
    {
        set_error(error, std::move(add_error));
        return 0;
    }
    module->consumed = true;
    return 1;
}

int add_expected_thread_safe_module(
    lljit_jitdylib_t *jitdylib,
    llvm::Expected<llvm::orc::ThreadSafeModule> expected_module,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto rt = tracker_or_default(jitdylib, tracker, error);
    if (!rt)
        return 0;
    if (!expected_module)
    {
        set_error(error, expected_module.takeError());
        return 0;
    }
    auto module = std::move(*expected_module);
    apply_engine_layout(jitdylib->engine, module);
    if (auto add_error = jitdylib->engine->jit->addIRModule(rt, std::move(module)))
    {
        set_error(error, std::move(add_error));
        return 0;
    }
    return 1;
}

llvm::orc::DynamicLibrarySearchGenerator::SymbolPredicate make_symbol_predicate(
    lljit_symbol_predicate_callback_t predicate,
    void *user_data)
{
    if (!predicate)
        return llvm::orc::DynamicLibrarySearchGenerator::SymbolPredicate();
    return [predicate, user_data](const llvm::orc::SymbolStringPtr &symbol_name) {
        std::string name = (*symbol_name).str();
        return predicate(name.c_str(), user_data) != 0;
    };
}

int symbol_lookup_flags_to_c(llvm::orc::SymbolLookupFlags flags)
{
    return flags == llvm::orc::SymbolLookupFlags::WeaklyReferencedSymbol ? 1 : 0;
}

int jitdylib_lookup_flags_to_c(llvm::orc::JITDylibLookupFlags flags)
{
    return flags == llvm::orc::JITDylibLookupFlags::MatchAllSymbols ? 1 : 0;
}

int lookup_kind_to_c(llvm::orc::LookupKind kind)
{
    return kind == llvm::orc::LookupKind::DLSym ? 1 : 0;
}
