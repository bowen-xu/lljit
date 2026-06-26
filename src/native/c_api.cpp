#include "c_api.h"

#include <algorithm>
#include <atomic>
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
#include "llvm/ExecutionEngine/Orc/IndirectionUtils.h"
#include "llvm/ExecutionEngine/Orc/JITTargetMachineBuilder.h"
#include "llvm/ExecutionEngine/Orc/Layer.h"
#include "llvm/ExecutionEngine/Orc/LLJIT.h"
#include "llvm/ExecutionEngine/Orc/Mangling.h"
#include "llvm/ExecutionEngine/Orc/ObjectLinkingLayer.h"
#include "llvm/ExecutionEngine/Orc/ObjectTransformLayer.h"
#include "llvm/ExecutionEngine/Orc/IRTransformLayer.h"
#include "llvm/ExecutionEngine/Orc/UnwindInfoRegistrationPlugin.h"
#include "llvm/ExecutionEngine/ObjectCache.h"
#include "llvm/Linker/Linker.h"
#include "llvm/Object/ArchiveWriter.h"
#include "llvm/Object/ObjectFile.h"
#include "llvm/Object/SymbolicFile.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/GlobalVariable.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/LLVMContext.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/LegacyPassManager.h"
#include "llvm/IR/Verifier.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/Passes/OptimizationLevel.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/Compiler.h"
#include "llvm/Support/CodeGen.h"
#include "llvm/Support/Error.h"
#include "llvm/Support/FileSystem.h"
#include "llvm/Support/MemoryBuffer.h"
#include "llvm/Support/raw_ostream.h"
#include "llvm/Support/SourceMgr.h"
#include "llvm/Support/Casting.h"
#include "llvm/Support/TargetSelect.h"
#include "llvm/TargetParser/Host.h"
#include "llvm/Target/TargetMachine.h"

#ifndef LLJIT_NATIVE_HAS_MACHO_LLD_LINKER
#define LLJIT_NATIVE_HAS_MACHO_LLD_LINKER 0
#endif

#if LLJIT_NATIVE_HAS_MACHO_LLD_LINKER
#include "lld/Common/Driver.h"
LLD_HAS_DRIVER(macho)
#endif

#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
#include "basic_types.hpp"
#include "eh.hpp"
#include "hash_table.hpp"
#include "list.hpp"
#include "memory.hpp"
#include "vref.hpp"
#endif

#ifndef LLJIT_NATIVE_VERSION
#define LLJIT_NATIVE_VERSION "0.0.0"
#endif

#ifndef LLJIT_NATIVE_BUILD_TYPE
#define LLJIT_NATIVE_BUILD_TYPE "unknown"
#endif

#ifndef LLJIT_NATIVE_COMPILER_ID
#define LLJIT_NATIVE_COMPILER_ID "unknown"
#endif

#ifndef LLJIT_NATIVE_COMPILER_VERSION
#define LLJIT_NATIVE_COMPILER_VERSION "unknown"
#endif

#ifndef LLJIT_NATIVE_LLVM_CONFIG_PATH
#define LLJIT_NATIVE_LLVM_CONFIG_PATH ""
#endif

#ifndef LLJIT_NATIVE_LLD_CONFIG_FOUND
#define LLJIT_NATIVE_LLD_CONFIG_FOUND 0
#endif

#ifndef LLJIT_NATIVE_LLD_ROOT
#define LLJIT_NATIVE_LLD_ROOT ""
#endif

#ifndef LLJIT_NATIVE_LLD_INCLUDE_DIR
#define LLJIT_NATIVE_LLD_INCLUDE_DIR ""
#endif

#ifndef LLJIT_NATIVE_LLD_LIBRARY_DIR
#define LLJIT_NATIVE_LLD_LIBRARY_DIR ""
#endif

#ifndef LLJIT_NATIVE_LLD_COMMON_LIBRARY
#define LLJIT_NATIVE_LLD_COMMON_LIBRARY ""
#endif

#ifndef LLJIT_NATIVE_LLD_MACHO_LIBRARY
#define LLJIT_NATIVE_LLD_MACHO_LIBRARY ""
#endif

#ifndef LLJIT_NATIVE_LLD_LINK_LIBRARIES_FOUND
#define LLJIT_NATIVE_LLD_LINK_LIBRARIES_FOUND 0
#endif

#ifndef LLJIT_NATIVE_DARWIN_ARCH
#define LLJIT_NATIVE_DARWIN_ARCH ""
#endif

#ifndef LLJIT_NATIVE_MACOS_SYSROOT
#define LLJIT_NATIVE_MACOS_SYSROOT ""
#endif

#ifndef LLJIT_NATIVE_MACOS_MIN_VERSION
#define LLJIT_NATIVE_MACOS_MIN_VERSION "11.0"
#endif

#ifndef LLJIT_NATIVE_CLANG_RT_OSX_LIBRARY
#define LLJIT_NATIVE_CLANG_RT_OSX_LIBRARY ""
#endif

#ifndef LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCES
#define LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCES ""
#endif

#ifndef LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCE_HASH
#define LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCE_HASH ""
#endif

struct lljit_error
{
    std::string message;
    uint32_t kind = LLJIT_ERROR_KIND_GENERIC;
};

struct lljit_transform_output
{
    std::string bytes;
    std::string error_message;
    bool has_bytes = false;
};

struct lljit_engine;

struct lljit_materialization_result
{
    struct AbsoluteSymbol
    {
        std::string name;
        uint64_t address = 0;
        llvm::JITSymbolFlags flags;
        bool has_flags = false;
    };

    struct NamedSymbolFlags
    {
        std::string name;
        llvm::JITSymbolFlags flags;
    };

    struct EmittedDependency
    {
        std::vector<std::string> symbols;
        llvm::orc::JITDylib *dependency_jd = nullptr;
        std::vector<std::string> dependency_symbols;
        bool mangle = true;
    };

    lljit_engine *engine = nullptr;
    bool mangle = true;
    llvm::orc::MaterializationResponsibility *responsibility = nullptr;
    llvm::orc::ResourceTrackerSP resource_tracker;
    std::string unit_name;
    std::string target_jitdylib_name;
    std::string initializer_symbol;
    std::vector<NamedSymbolFlags> responsible_symbols;
    std::vector<NamedSymbolFlags> requested_symbols;
    std::vector<NamedSymbolFlags> materializing_symbols;
    std::vector<EmittedDependency> emitted_dependencies;
    std::vector<std::string> deferred_symbols;
    std::vector<AbsoluteSymbol> replacement_symbols;
    std::vector<llvm::orc::SymbolStringPtr> delegated_responsibility_symbols;
    std::vector<AbsoluteSymbol> delegated_symbols;
    std::vector<AbsoluteSymbol> symbols;
    std::string error_message;
};

struct lljit_materialization_responsibility
{
    struct EmittedDependency
    {
        std::vector<std::string> symbols;
        llvm::orc::JITDylib *dependency_jd = nullptr;
        std::vector<std::string> dependency_symbols;
        bool mangle = true;
    };

    lljit_engine *engine = nullptr;
    std::unique_ptr<llvm::orc::MaterializationResponsibility> responsibility;
    std::vector<EmittedDependency> emitted_dependencies;
    std::string target_jitdylib_name;
    bool mangle = true;
    bool resolved = false;
    bool emitted = false;
    bool failed = false;
    bool closed = false;
};

struct lljit_engine
{
    std::unique_ptr<llvm::orc::LLJIT> jit;
    std::unique_ptr<llvm::ObjectCache> object_cache;
    bool jitlink_enabled = false;
    bool lazy_jit = false;
    std::string target_triple;
    std::string data_layout;
    std::string main_jitdylib_name;
    std::string platform_abi;
};

struct lljit_jitdylib
{
    lljit_engine_t *engine = nullptr;
    llvm::orc::JITDylib *jd = nullptr;
    std::string name;
    std::string link_order_names_cache;
    bool closed = false;
};

struct lljit_resource_tracker
{
    lljit_engine_t *engine = nullptr;
    llvm::orc::ResourceTrackerSP tracker;
    bool closed = false;
};

struct lljit_resource_manager
{
    lljit_engine_t *engine = nullptr;
    llvm::orc::ExecutionSession *session = nullptr;
    std::unique_ptr<llvm::orc::ResourceManager> manager;
    bool registered = false;
    bool closed = false;
};

struct lljit_definition_generator
{
    lljit_engine_t *engine = nullptr;
    llvm::orc::JITDylib *jd = nullptr;
    llvm::orc::DefinitionGenerator *generator = nullptr;
    bool closed = false;
};

struct lljit_thread_safe_context
{
    llvm::orc::ThreadSafeContext context;
    bool closed = false;
};

struct lljit_thread_safe_module
{
    llvm::orc::ThreadSafeModule module;
    std::string source_name;
    bool consumed = false;
};

struct lljit_execution_session
{
    lljit_engine_t *engine = nullptr;
    llvm::orc::ExecutionSession *session = nullptr;
    std::string target_triple_cache;
    lljit_error_reporter_callback_t error_reporter = nullptr;
    void *error_reporter_user_data = nullptr;
    bool closed = false;
};

struct lljit_jit_target_machine_builder
{
    llvm::orc::JITTargetMachineBuilder builder;
    std::string target_triple_cache;
    std::string features_cache;
    std::string relocation_model_cache;
    std::string code_model_cache;
    std::vector<const char *> ias_search_path_ptrs;
    std::vector<const char *> inst_printer_option_ptrs;

    explicit lljit_jit_target_machine_builder(llvm::orc::JITTargetMachineBuilder value)
        : builder(std::move(value))
    {
    }
};

struct lljit_indirect_stubs_manager
{
    std::unique_ptr<llvm::orc::IndirectStubsManager> manager;
    std::string target_triple;
    bool closed = false;
};

struct lljit_lazy_call_through_manager
{
    lljit_engine_t *engine = nullptr;
    std::unique_ptr<llvm::orc::LazyCallThroughManager> manager;
    std::atomic<uint64_t> last_resolved_address{0};
    bool closed = false;
};

struct lljit_mangle_and_interner
{
    lljit_execution_session_t *session = nullptr;
    llvm::DataLayout data_layout;
    std::unique_ptr<llvm::orc::MangleAndInterner> mangler;
    bool owns_session_wrapper = false;
    bool closed = false;

    lljit_mangle_and_interner(lljit_execution_session_t *session, llvm::DataLayout data_layout, bool owns_session_wrapper)
        : session(session), data_layout(std::move(data_layout)), owns_session_wrapper(owns_session_wrapper)
    {
        mangler = std::make_unique<llvm::orc::MangleAndInterner>(*session->session, this->data_layout);
    }
};

struct lljit_cxx_runtime_overrides
{
    llvm::orc::LocalCXXRuntimeOverrides overrides;
    bool closed = false;
};

struct lljit_ctor_dtor_runner
{
    lljit_engine_t *engine = nullptr;
    llvm::orc::JITDylib *jd = nullptr;
    std::unique_ptr<llvm::orc::CtorDtorRunner> runner;
    bool closed = false;
};

struct lljit_ir_layer
{
    lljit_engine_t *engine = nullptr;
    llvm::orc::IRLayer *layer = nullptr;
    std::string kind;
    bool closed = false;
};

struct lljit_object_layer
{
    lljit_engine_t *engine = nullptr;
    llvm::orc::ObjectLayer *layer = nullptr;
    std::string kind;
    bool closed = false;
};

struct lljit_object_linking_layer_plugin
{
    lljit_engine_t *engine = nullptr;
    llvm::orc::ObjectLinkingLayer *layer = nullptr;
    std::shared_ptr<llvm::orc::LinkGraphLinkingLayer::Plugin> plugin;
    std::string kind;
    bool removed = false;
    bool closed = false;
};

struct lljit_ir_compiler
{
    lljit_engine_t *engine = nullptr;
    llvm::orc::IRCompileLayer::IRCompiler *compiler = nullptr;
    std::string kind;
    bool closed = false;
};

struct lljit_cy_ir_context
{
    llvm::LLVMContext context;
    std::vector<std::unique_ptr<llvm::Module>> modules;
    std::vector<std::unique_ptr<llvm::IRBuilder<>>> builders;
    bool closed = false;
};

struct lljit_cy_ir_type
{
    lljit_cy_ir_context_t *context = nullptr;
    llvm::Type *type = nullptr;
    llvm::Type *pointee_type = nullptr;
    llvm::FunctionType *function_type = nullptr;
};

struct lljit_cy_ir_value
{
    lljit_cy_ir_context_t *context = nullptr;
    llvm::Value *value = nullptr;
    llvm::Type *pointee_type = nullptr;
    llvm::FunctionType *function_type = nullptr;
};

struct lljit_cy_ir_module
{
    lljit_cy_ir_context_t *context = nullptr;
    llvm::Module *module = nullptr;
};

struct lljit_cy_ir_block
{
    lljit_cy_ir_context_t *context = nullptr;
    llvm::BasicBlock *block = nullptr;
};

struct lljit_cy_ir_builder
{
    lljit_cy_ir_context_t *context = nullptr;
    llvm::IRBuilder<> *builder = nullptr;
};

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

void append_error_message(std::string &message, const std::string &part)
{
    if (part.empty())
        return;
    if (!message.empty())
        message += "\n";
    message += part;
}

lljit_error make_lljit_error(std::string message, uint32_t kind = LLJIT_ERROR_KIND_GENERIC)
{
    return lljit_error{std::move(message), kind};
}

lljit_error make_lljit_error(llvm::Error error)
{
    lljit_error result;
    if (!error)
        return result;

    auto record = [&](llvm::ErrorInfoBase &info, uint32_t kind) {
        if (result.kind == LLJIT_ERROR_KIND_GENERIC)
            result.kind = kind;
        append_error_message(result.message, info.message());
    };

    llvm::handleAllErrors(
        std::move(error),
        [&](llvm::orc::SymbolsNotFound &info) {
            record(info, LLJIT_ERROR_KIND_SYMBOLS_NOT_FOUND);
        },
        [&](llvm::orc::FailedToMaterialize &info) {
            record(info, LLJIT_ERROR_KIND_FAILED_TO_MATERIALIZE);
        },
        [&](llvm::orc::MissingSymbolDefinitions &info) {
            record(info, LLJIT_ERROR_KIND_MISSING_SYMBOL_DEFINITIONS);
        },
        [&](llvm::orc::UnexpectedSymbolDefinitions &info) {
            record(info, LLJIT_ERROR_KIND_UNEXPECTED_SYMBOL_DEFINITIONS);
        },
        [&](llvm::orc::SymbolsCouldNotBeRemoved &info) {
            record(info, LLJIT_ERROR_KIND_SYMBOLS_COULD_NOT_BE_REMOVED);
        },
        [&](llvm::orc::ResourceTrackerDefunct &info) {
            record(info, LLJIT_ERROR_KIND_RESOURCE_TRACKER_DEFUNCT);
        },
        [&](llvm::orc::JITDylibDefunct &info) {
            record(info, LLJIT_ERROR_KIND_JITDYLIB_DEFUNCT);
        },
        [&](llvm::orc::UnsatisfiedSymbolDependencies &info) {
            record(info, LLJIT_ERROR_KIND_UNSATISFIED_SYMBOL_DEPENDENCIES);
        },
        [&](llvm::ErrorInfoBase &info) {
            record(info, LLJIT_ERROR_KIND_GENERIC);
        });

    if (result.message.empty())
        result.message = "unknown LLVM error";
    return result;
}

lljit_error_t *make_lljit_error_ptr(std::string message, uint32_t kind = LLJIT_ERROR_KIND_GENERIC)
{
    return new lljit_error{std::move(message), kind};
}

lljit_error_t *make_lljit_error_ptr(llvm::Error error)
{
    return new lljit_error{make_lljit_error(std::move(error))};
}

void set_error(lljit_error_t **out, std::string message)
{
    if (!out)
        return;
    *out = make_lljit_error_ptr(std::move(message));
}

void set_error(lljit_error_t **out, llvm::Error error)
{
    if (!out)
        return;
    *out = make_lljit_error_ptr(std::move(error));
}

int ensure_native_target(lljit_error_t **error)
{
    static std::once_flag once;
    static std::string init_error;
    std::call_once(once, [] {
        if (llvm::InitializeNativeTarget())
            init_error = "failed to initialize LLVM native target";
        else if (llvm::InitializeNativeTargetAsmPrinter())
            init_error = "failed to initialize LLVM native target asm printer";
        else if (llvm::InitializeNativeTargetAsmParser())
            init_error = "failed to initialize LLVM native target asm parser";
    });
    if (!init_error.empty())
    {
        set_error(error, init_error);
        return 0;
    }
    return 1;
}

std::string diagnostic_to_string(const llvm::SMDiagnostic &diagnostic)
{
    std::string message;
    llvm::raw_string_ostream os(message);
    diagnostic.print("lljit", os);
    return os.str();
}

bool has_text(const char *value)
{
    return value && value[0];
}

struct ModuleSnapshot
{
    std::string name;
    std::string ir;
};

ModuleSnapshot snapshot_module(const llvm::Module *module)
{
    ModuleSnapshot snapshot;
    if (!module)
    {
        snapshot.name = "<lljit-ir>";
        return snapshot;
    }
    snapshot.name = module->getModuleIdentifier();
    if (snapshot.name.empty())
        snapshot.name = "<lljit-ir>";
    llvm::raw_string_ostream os(snapshot.ir);
    module->print(os, nullptr);
    os.flush();
    return snapshot;
}

class CallbackObjectCache final : public llvm::ObjectCache
{
public:
    CallbackObjectCache(
        lljit_object_cache_get_callback_t get_callback,
        lljit_object_cache_notify_callback_t notify_callback,
        void *user_data)
        : get_callback(get_callback), notify_callback(notify_callback), user_data(user_data)
    {
    }

    void notifyObjectCompiled(const llvm::Module *module, llvm::MemoryBufferRef object) override
    {
        if (!notify_callback)
            return;
        ModuleSnapshot snapshot = snapshot_module(module);
        llvm::StringRef object_bytes = object.getBuffer();
        lljit_transform_output output;
        (void)notify_callback(
            snapshot.name.c_str(),
            snapshot.ir.data(),
            static_cast<uint64_t>(snapshot.ir.size()),
            object_bytes.data(),
            static_cast<uint64_t>(object_bytes.size()),
            &output,
            user_data);
    }

    std::unique_ptr<llvm::MemoryBuffer> getObject(const llvm::Module *module) override
    {
        if (!get_callback)
            return nullptr;
        ModuleSnapshot snapshot = snapshot_module(module);
        lljit_transform_output output;
        int ok = get_callback(
            snapshot.name.c_str(),
            snapshot.ir.data(),
            static_cast<uint64_t>(snapshot.ir.size()),
            &output,
            user_data);
        if (!ok || !output.has_bytes)
            return nullptr;
        return llvm::MemoryBuffer::getMemBufferCopy(
            llvm::StringRef(output.bytes.data(), static_cast<size_t>(output.bytes.size())),
            snapshot.name);
    }

private:
    lljit_object_cache_get_callback_t get_callback = nullptr;
    lljit_object_cache_notify_callback_t notify_callback = nullptr;
    void *user_data = nullptr;
};

llvm::CodeGenOptLevel codegen_opt_level(int value)
{
    switch (value)
    {
    case 0:
        return llvm::CodeGenOptLevel::None;
    case 1:
        return llvm::CodeGenOptLevel::Less;
    case 2:
        return llvm::CodeGenOptLevel::Default;
    case 3:
        return llvm::CodeGenOptLevel::Aggressive;
    default:
        return llvm::CodeGenOptLevel::Default;
    }
}

std::string relocation_model_name(llvm::Reloc::Model model)
{
    switch (model)
    {
    case llvm::Reloc::Static:
        return "static";
    case llvm::Reloc::PIC_:
        return "pic";
    case llvm::Reloc::DynamicNoPIC:
        return "dynamic-no-pic";
    case llvm::Reloc::ROPI:
        return "ropi";
    case llvm::Reloc::RWPI:
        return "rwpi";
    case llvm::Reloc::ROPI_RWPI:
        return "ropi-rwpi";
    }
    return "";
}

std::optional<llvm::Reloc::Model> parse_relocation_model(const char *model, lljit_error_t **error)
{
    if (!has_text(model))
        return std::nullopt;

    std::string value(model);
    if (value == "static")
        return llvm::Reloc::Static;
    if (value == "pic" || value == "PIC")
        return llvm::Reloc::PIC_;
    if (value == "dynamic-no-pic" || value == "dynamic_nopic" || value == "dynamic-noPIC")
        return llvm::Reloc::DynamicNoPIC;
    if (value == "ropi")
        return llvm::Reloc::ROPI;
    if (value == "rwpi")
        return llvm::Reloc::RWPI;
    if (value == "ropi-rwpi" || value == "ropi_rwpi")
        return llvm::Reloc::ROPI_RWPI;

    set_error(error, "unknown relocation model: " + value);
    return std::nullopt;
}

std::string code_model_name(llvm::CodeModel::Model model)
{
    switch (model)
    {
    case llvm::CodeModel::Tiny:
        return "tiny";
    case llvm::CodeModel::Small:
        return "small";
    case llvm::CodeModel::Kernel:
        return "kernel";
    case llvm::CodeModel::Medium:
        return "medium";
    case llvm::CodeModel::Large:
        return "large";
    }
    return "";
}

std::optional<llvm::CodeModel::Model> parse_code_model(const char *model, lljit_error_t **error)
{
    if (!has_text(model))
        return std::nullopt;

    std::string value(model);
    if (value == "tiny")
        return llvm::CodeModel::Tiny;
    if (value == "small")
        return llvm::CodeModel::Small;
    if (value == "kernel")
        return llvm::CodeModel::Kernel;
    if (value == "medium")
        return llvm::CodeModel::Medium;
    if (value == "large")
        return llvm::CodeModel::Large;

    set_error(error, "unknown code model: " + value);
    return std::nullopt;
}

bool validate_enum_range(const char *name, int value, int min_value, int max_value, lljit_error_t **error)
{
    if (value < min_value || value > max_value)
    {
        set_error(error, std::string("invalid ") + name + " value: " + std::to_string(value));
        return false;
    }
    return true;
}

lljit_mc_target_options_t mc_target_options_to_c(
    const llvm::MCTargetOptions &options,
    lljit_jit_target_machine_builder_t *jtmb)
{
    jtmb->ias_search_path_ptrs.clear();
    jtmb->ias_search_path_ptrs.reserve(options.IASSearchPaths.size());
    for (const auto &path : options.IASSearchPaths)
        jtmb->ias_search_path_ptrs.push_back(path.c_str());

    jtmb->inst_printer_option_ptrs.clear();
    jtmb->inst_printer_option_ptrs.reserve(options.InstPrinterOptions.size());
    for (const auto &option : options.InstPrinterOptions)
        jtmb->inst_printer_option_ptrs.push_back(option.c_str());

    return {
        options.MCRelaxAll ? 1 : 0,
        options.MCNoExecStack ? 1 : 0,
        options.MCFatalWarnings ? 1 : 0,
        options.MCNoWarn ? 1 : 0,
        options.MCNoDeprecatedWarn ? 1 : 0,
        options.MCNoTypeCheck ? 1 : 0,
        options.MCSaveTempLabels ? 1 : 0,
        options.MCIncrementalLinkerCompatible ? 1 : 0,
        options.FDPIC ? 1 : 0,
        options.ShowMCEncoding ? 1 : 0,
        options.ShowMCInst ? 1 : 0,
        options.AsmVerbose ? 1 : 0,
        options.PreserveAsmComments ? 1 : 0,
        options.Dwarf64 ? 1 : 0,
        options.Crel ? 1 : 0,
        options.ImplicitMapSyms ? 1 : 0,
        options.X86RelaxRelocations ? 1 : 0,
        options.X86Sse2Avx ? 1 : 0,
        options.OutputAsmVariant ? 1 : 0,
        options.OutputAsmVariant ? *options.OutputAsmVariant : 0,
        static_cast<int>(options.EmitDwarfUnwind),
        options.DwarfVersion,
        static_cast<int>(options.MCUseDwarfDirectory),
        static_cast<int>(options.CompressDebugSections),
        options.ABIName.c_str(),
        options.AssemblyLanguage.c_str(),
        options.SplitDwarfFile.c_str(),
        options.AsSecureLogFile.c_str(),
        options.Argv0.c_str(),
        options.CommandlineArgs.c_str(),
        jtmb->ias_search_path_ptrs.empty() ? nullptr : jtmb->ias_search_path_ptrs.data(),
        static_cast<uint64_t>(jtmb->ias_search_path_ptrs.size()),
        jtmb->inst_printer_option_ptrs.empty() ? nullptr : jtmb->inst_printer_option_ptrs.data(),
        static_cast<uint64_t>(jtmb->inst_printer_option_ptrs.size()),
        options.EmitCompactUnwindNonCanonical ? 1 : 0,
        options.EmitSFrameUnwind ? 1 : 0,
        options.PPCUseFullRegisterNames ? 1 : 0};
}

bool apply_c_string_vector(
    std::vector<std::string> &out,
    const char **values,
    uint64_t count,
    const char *name,
    lljit_error_t **error)
{
    out.clear();
    if (count == 0)
        return true;
    if (!values)
    {
        set_error(error, std::string(name) + " input is null");
        return false;
    }
    out.reserve(static_cast<size_t>(count));
    for (uint64_t i = 0; i < count; ++i)
    {
        if (!values[i])
        {
            set_error(error, std::string(name) + " contains a null entry");
            return false;
        }
        out.emplace_back(values[i]);
    }
    return true;
}

bool apply_c_mc_target_options(
    llvm::MCTargetOptions &options,
    const lljit_mc_target_options_t &input,
    lljit_error_t **error)
{
    if (!validate_enum_range("EmitDwarfUnwind", input.emit_dwarf_unwind, 0, 2, error) ||
        !validate_enum_range("DwarfDirectory", input.mc_use_dwarf_directory, 0, 2, error) ||
        !validate_enum_range("DebugCompressionType", input.compress_debug_sections, 0, 2, error))
        return false;

    options.MCRelaxAll = input.mc_relax_all != 0;
    options.MCNoExecStack = input.mc_no_exec_stack != 0;
    options.MCFatalWarnings = input.mc_fatal_warnings != 0;
    options.MCNoWarn = input.mc_no_warn != 0;
    options.MCNoDeprecatedWarn = input.mc_no_deprecated_warn != 0;
    options.MCNoTypeCheck = input.mc_no_type_check != 0;
    options.MCSaveTempLabels = input.mc_save_temp_labels != 0;
    options.MCIncrementalLinkerCompatible = input.mc_incremental_linker_compatible != 0;
    options.FDPIC = input.fdpic != 0;
    options.ShowMCEncoding = input.show_mc_encoding != 0;
    options.ShowMCInst = input.show_mc_inst != 0;
    options.AsmVerbose = input.asm_verbose != 0;
    options.PreserveAsmComments = input.preserve_asm_comments != 0;
    options.Dwarf64 = input.dwarf64 != 0;
    options.Crel = input.crel != 0;
    options.ImplicitMapSyms = input.implicit_map_syms != 0;
    options.X86RelaxRelocations = input.x86_relax_relocations != 0;
    options.X86Sse2Avx = input.x86_sse2avx != 0;
    options.OutputAsmVariant = input.output_asm_variant_present ? std::optional<unsigned>(input.output_asm_variant) : std::nullopt;
    options.EmitDwarfUnwind = static_cast<llvm::EmitDwarfUnwindType>(input.emit_dwarf_unwind);
    options.DwarfVersion = input.dwarf_version;
    options.MCUseDwarfDirectory = static_cast<llvm::MCTargetOptions::DwarfDirectory>(input.mc_use_dwarf_directory);
    options.CompressDebugSections = static_cast<llvm::DebugCompressionType>(input.compress_debug_sections);
    options.ABIName = input.abi_name ? input.abi_name : "";
    options.AssemblyLanguage = input.assembly_language ? input.assembly_language : "";
    options.SplitDwarfFile = input.split_dwarf_file ? input.split_dwarf_file : "";
    options.AsSecureLogFile = input.as_secure_log_file ? input.as_secure_log_file : "";
    options.Argv0 = input.argv0 ? input.argv0 : "";
    options.CommandlineArgs = input.commandline_args ? input.commandline_args : "";
    if (!apply_c_string_vector(options.IASSearchPaths, input.ias_search_paths, input.ias_search_paths_count, "IASSearchPaths", error) ||
        !apply_c_string_vector(options.InstPrinterOptions, input.inst_printer_options, input.inst_printer_options_count, "InstPrinterOptions", error))
        return false;
    options.EmitCompactUnwindNonCanonical = input.emit_compact_unwind_non_canonical != 0;
    options.EmitSFrameUnwind = input.emit_sframe_unwind != 0;
    options.PPCUseFullRegisterNames = input.ppc_use_full_register_names != 0;
    return true;
}

lljit_target_options_t target_options_to_c(
    const llvm::TargetOptions &options,
    lljit_jit_target_machine_builder_t *jtmb)
{
    llvm::StringRef bb_sections_func_list;
    if (options.BBSectionsFuncListBuf)
        bb_sections_func_list = options.BBSectionsFuncListBuf->getBuffer();

    return {
        options.BinutilsVersion.first,
        options.BinutilsVersion.second,
        options.NoInfsFPMath ? 1 : 0,
        options.NoNaNsFPMath ? 1 : 0,
        options.NoTrappingFPMath ? 1 : 0,
        options.NoSignedZerosFPMath ? 1 : 0,
        options.EnableAIXExtendedAltivecABI ? 1 : 0,
        options.HonorSignDependentRoundingFPMathOption ? 1 : 0,
        options.NoZerosInBSS ? 1 : 0,
        options.GuaranteedTailCallOpt ? 1 : 0,
        options.StackSymbolOrdering ? 1 : 0,
        options.EnableFastISel ? 1 : 0,
        options.EnableGlobalISel ? 1 : 0,
        static_cast<int>(options.GlobalISelAbort),
        static_cast<int>(options.SwiftAsyncFramePointer),
        options.UseInitArray ? 1 : 0,
        options.DisableIntegratedAS ? 1 : 0,
        options.FunctionSections ? 1 : 0,
        options.DataSections ? 1 : 0,
        options.IgnoreXCOFFVisibility ? 1 : 0,
        options.XCOFFTracebackTable ? 1 : 0,
        options.UniqueSectionNames ? 1 : 0,
        options.UniqueBasicBlockSectionNames ? 1 : 0,
        options.SeparateNamedSections ? 1 : 0,
        options.TrapUnreachable ? 1 : 0,
        options.NoTrapAfterNoreturn ? 1 : 0,
        static_cast<int>(options.TLSSize),
        options.EmulatedTLS ? 1 : 0,
        options.EnableTLSDESC ? 1 : 0,
        options.EnableIPRA ? 1 : 0,
        options.EmitStackSizeSection ? 1 : 0,
        options.EnableMachineOutliner ? 1 : 0,
        options.EnableMachineFunctionSplitter ? 1 : 0,
        options.EnableStaticDataPartitioning ? 1 : 0,
        options.SupportsDefaultOutlining ? 1 : 0,
        options.EmitAddrsig ? 1 : 0,
        options.BBAddrMap ? 1 : 0,
        static_cast<int>(options.BBSections),
        bb_sections_func_list.data(),
        static_cast<uint64_t>(bb_sections_func_list.size()),
        options.EmitCallGraphSection ? 1 : 0,
        options.EmitCallSiteInfo ? 1 : 0,
        options.SupportsDebugEntryValues ? 1 : 0,
        options.EnableDebugEntryValues ? 1 : 0,
        options.ValueTrackingVariableLocations ? 1 : 0,
        options.ForceDwarfFrameSection ? 1 : 0,
        options.XRayFunctionIndex ? 1 : 0,
        options.DebugStrictDwarf ? 1 : 0,
        options.Hotpatch ? 1 : 0,
        options.PPCGenScalarMASSEntries ? 1 : 0,
        options.JMCInstrument ? 1 : 0,
        options.EnableCFIFixup ? 1 : 0,
        options.MisExpect ? 1 : 0,
        options.XCOFFReadOnlyPointers ? 1 : 0,
        options.VerifyArgABICompliance ? 1 : 0,
        options.StackUsageOutput.c_str(),
        options.LoopAlignment,
        static_cast<int>(options.FloatABIType),
        static_cast<int>(options.AllowFPOpFusion),
        static_cast<int>(options.ThreadModel),
        static_cast<int>(options.EABIVersion),
        static_cast<int>(options.DebuggerTuning),
        static_cast<int>(options.VecLib),
        static_cast<int>(options.ExceptionModel),
        mc_target_options_to_c(options.MCOptions, jtmb),
        options.ObjectFilenameForDebug.c_str()};
}

bool apply_c_target_options(llvm::TargetOptions &options, const lljit_target_options_t &input, lljit_error_t **error)
{
    if (!validate_enum_range("GlobalISelAbort", input.global_isel_abort, 0, 2, error) ||
        !validate_enum_range("SwiftAsyncFramePointer", input.swift_async_frame_pointer, 0, 2, error) ||
        !validate_enum_range("BasicBlockSection", input.bb_sections, 0, 3, error) ||
        !validate_enum_range("FloatABI", input.float_abi_type, 0, 2, error) ||
        !validate_enum_range("FPOpFusion", input.allow_fp_op_fusion, 0, 2, error) ||
        !validate_enum_range("ThreadModel", input.thread_model, 0, 1, error) ||
        !validate_enum_range("EABI", input.eabi_version, 0, 4, error) ||
        !validate_enum_range("DebuggerKind", input.debugger_tuning, 0, 4, error) ||
        !validate_enum_range("VectorLibrary", input.vec_lib, 0, 8, error) ||
        !validate_enum_range("ExceptionHandling", input.exception_model, 0, 7, error))
        return false;
    if (input.tls_size < 0 || input.tls_size > 255)
    {
        set_error(error, "TLSSize must be between 0 and 255");
        return false;
    }
    if (input.bb_sections_func_list_size > 0 && !input.bb_sections_func_list)
    {
        set_error(error, "BBSectionsFuncListBuf input is null");
        return false;
    }

    options.BinutilsVersion = {input.binutils_version_major, input.binutils_version_minor};
    options.NoInfsFPMath = input.no_infs_fp_math != 0;
    options.NoNaNsFPMath = input.no_nans_fp_math != 0;
    options.NoTrappingFPMath = input.no_trapping_fp_math != 0;
    options.NoSignedZerosFPMath = input.no_signed_zeros_fp_math != 0;
    options.EnableAIXExtendedAltivecABI = input.enable_aix_extended_altivec_abi != 0;
    options.HonorSignDependentRoundingFPMathOption = input.honor_sign_dependent_rounding_fp_math_option != 0;
    options.NoZerosInBSS = input.no_zeros_in_bss != 0;
    options.GuaranteedTailCallOpt = input.guaranteed_tail_call_opt != 0;
    options.StackSymbolOrdering = input.stack_symbol_ordering != 0;
    options.EnableFastISel = input.enable_fast_isel != 0;
    options.EnableGlobalISel = input.enable_global_isel != 0;
    options.GlobalISelAbort = static_cast<llvm::GlobalISelAbortMode>(input.global_isel_abort);
    options.SwiftAsyncFramePointer = static_cast<llvm::SwiftAsyncFramePointerMode>(input.swift_async_frame_pointer);
    options.UseInitArray = input.use_init_array != 0;
    options.DisableIntegratedAS = input.disable_integrated_as != 0;
    options.FunctionSections = input.function_sections != 0;
    options.DataSections = input.data_sections != 0;
    options.IgnoreXCOFFVisibility = input.ignore_xcoff_visibility != 0;
    options.XCOFFTracebackTable = input.xcoff_traceback_table != 0;
    options.UniqueSectionNames = input.unique_section_names != 0;
    options.UniqueBasicBlockSectionNames = input.unique_basic_block_section_names != 0;
    options.SeparateNamedSections = input.separate_named_sections != 0;
    options.TrapUnreachable = input.trap_unreachable != 0;
    options.NoTrapAfterNoreturn = input.no_trap_after_noreturn != 0;
    options.TLSSize = static_cast<unsigned>(input.tls_size);
    options.EmulatedTLS = input.emulated_tls != 0;
    options.EnableTLSDESC = input.enable_tlsdesc != 0;
    options.EnableIPRA = input.enable_ipra != 0;
    options.EmitStackSizeSection = input.emit_stack_size_section != 0;
    options.EnableMachineOutliner = input.enable_machine_outliner != 0;
    options.EnableMachineFunctionSplitter = input.enable_machine_function_splitter != 0;
    options.EnableStaticDataPartitioning = input.enable_static_data_partitioning != 0;
    options.SupportsDefaultOutlining = input.supports_default_outlining != 0;
    options.EmitAddrsig = input.emit_addrsig != 0;
    options.BBAddrMap = input.bb_addr_map != 0;
    options.BBSections = static_cast<llvm::BasicBlockSection>(input.bb_sections);
    if (input.bb_sections_func_list_size > 0)
    {
        options.BBSectionsFuncListBuf = llvm::MemoryBuffer::getMemBufferCopy(
            llvm::StringRef(input.bb_sections_func_list, static_cast<size_t>(input.bb_sections_func_list_size)),
            "<lljit-bb-sections-func-list>");
    }
    else
    {
        options.BBSectionsFuncListBuf.reset();
    }
    options.EmitCallGraphSection = input.emit_call_graph_section != 0;
    options.EmitCallSiteInfo = input.emit_call_site_info != 0;
    options.SupportsDebugEntryValues = input.supports_debug_entry_values != 0;
    options.EnableDebugEntryValues = input.enable_debug_entry_values != 0;
    options.ValueTrackingVariableLocations = input.value_tracking_variable_locations != 0;
    options.ForceDwarfFrameSection = input.force_dwarf_frame_section != 0;
    options.XRayFunctionIndex = input.xray_function_index != 0;
    options.DebugStrictDwarf = input.debug_strict_dwarf != 0;
    options.Hotpatch = input.hotpatch != 0;
    options.PPCGenScalarMASSEntries = input.ppc_gen_scalar_mass_entries != 0;
    options.JMCInstrument = input.jmc_instrument != 0;
    options.EnableCFIFixup = input.enable_cfi_fixup != 0;
    options.MisExpect = input.mis_expect != 0;
    options.XCOFFReadOnlyPointers = input.xcoff_read_only_pointers != 0;
    options.VerifyArgABICompliance = input.verify_arg_abi_compliance != 0;
    options.StackUsageOutput = input.stack_usage_output ? input.stack_usage_output : "";
    options.LoopAlignment = input.loop_alignment;
    options.FloatABIType = static_cast<llvm::FloatABI::ABIType>(input.float_abi_type);
    options.AllowFPOpFusion = static_cast<llvm::FPOpFusion::FPOpFusionMode>(input.allow_fp_op_fusion);
    options.ThreadModel = static_cast<llvm::ThreadModel::Model>(input.thread_model);
    options.EABIVersion = static_cast<llvm::EABI>(input.eabi_version);
    options.DebuggerTuning = static_cast<llvm::DebuggerKind>(input.debugger_tuning);
    options.VecLib = static_cast<llvm::VectorLibrary>(input.vec_lib);
    options.ExceptionModel = static_cast<llvm::ExceptionHandling>(input.exception_model);
    if (!apply_c_mc_target_options(options.MCOptions, input.mc_options, error))
        return false;
    options.ObjectFilenameForDebug = input.object_filename_for_debug ? input.object_filename_for_debug : "";
    return true;
}

struct CreatedJIT
{
    std::unique_ptr<llvm::orc::LLJIT> jit;
    std::unique_ptr<llvm::ObjectCache> object_cache;
};

template <typename BuilderT>
llvm::Error configure_jit_builder(
    BuilderT &builder,
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb,
    llvm::ObjectCache *object_cache_ptr,
    lljit_notify_created_callback_t notify_created_callback,
    void *notify_user_data);

llvm::Expected<CreatedJIT> create_jit(
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb = nullptr,
    lljit_object_cache_get_callback_t object_cache_get_callback = nullptr,
    lljit_object_cache_notify_callback_t object_cache_notify_callback = nullptr,
    lljit_notify_created_callback_t notify_created_callback = nullptr,
    void *object_cache_user_data = nullptr)
{
    llvm::orc::LLJITBuilder builder;
    std::unique_ptr<llvm::ObjectCache> object_cache;
    if (object_cache_get_callback || object_cache_notify_callback)
    {
        object_cache = std::make_unique<CallbackObjectCache>(
            object_cache_get_callback,
            object_cache_notify_callback,
            object_cache_user_data);
    }
    llvm::ObjectCache *object_cache_ptr = object_cache.get();
    if (auto error = configure_jit_builder(
            builder,
            options,
            jtmb,
            object_cache_ptr,
            notify_created_callback,
            object_cache_user_data))
        return std::move(error);

    auto expected_jit = builder.create();
    if (!expected_jit)
        return expected_jit.takeError();
    return CreatedJIT{std::move(*expected_jit), std::move(object_cache)};
}

template <typename BuilderT>
llvm::Error configure_jit_builder(
    BuilderT &builder,
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb,
    llvm::ObjectCache *object_cache_ptr,
    lljit_notify_created_callback_t notify_created_callback,
    void *notify_user_data)
{
    if (options && has_text(options->data_layout))
        builder.setDataLayout(llvm::DataLayout(options->data_layout));
    if (options && options->expose_current_process_symbols >= 0)
        builder.setLinkProcessSymbolsByDefault(options->expose_current_process_symbols != 0);
    if (options && options->process_symbols_jitdylib_setup == 0)
    {
        builder.setProcessSymbolsJITDylibSetup(
            [](llvm::orc::LLJIT &) -> llvm::Expected<llvm::orc::JITDylibSP> {
                return llvm::orc::JITDylibSP();
            });
    }
    if (options && options->num_compile_threads >= 0)
        builder.setNumCompileThreads(static_cast<unsigned>(options->num_compile_threads));
    if (options && options->support_concurrent_compilation >= 0)
        builder.setSupportConcurrentCompilation(options->support_concurrent_compilation != 0);
    if (options && options->platform_setup == 0)
        builder.setPlatformSetUp(llvm::orc::setUpInactivePlatform);
    else if (options && options->platform_setup == 1)
        builder.setPlatformSetUp(llvm::orc::setUpGenericLLVMIRPlatform);

    if (notify_created_callback)
    {
        builder.setNotifyCreatedCallback(
            [notify_created_callback, notify_user_data](llvm::orc::LLJIT &jit) -> llvm::Error {
                lljit_transform_output output;
                std::string target_triple = jit.getTargetTriple().str();
                std::string data_layout = jit.getDataLayout().getStringRepresentation();
                std::string main_jitdylib_name = jit.getMainJITDylib().getName();
                int ok = notify_created_callback(
                    target_triple.c_str(),
                    data_layout.c_str(),
                    main_jitdylib_name.c_str(),
                    &output,
                    notify_user_data);
                if (ok)
                    return llvm::Error::success();
                std::string message = output.error_message.empty()
                                          ? "LLJIT notify-created callback failed"
                                          : output.error_message;
                return llvm::make_error<llvm::StringError>(std::move(message), llvm::inconvertibleErrorCode());
            });
    }

    if (options && options->use_jitlink > 0)
    {
        builder.setObjectLinkingLayerCreator(
            [](llvm::orc::ExecutionSession &execution_session)
                -> llvm::Expected<std::unique_ptr<llvm::orc::ObjectLayer>> {
                return std::make_unique<llvm::orc::ObjectLinkingLayer>(execution_session);
            });
    }

    if (options && (options->pre_platform_eh_frame_registration_plugin ||
                    options->pre_platform_unwind_info_registration_plugin))
    {
        const bool add_eh_frame_plugin = options->pre_platform_eh_frame_registration_plugin != 0;
        const bool add_unwind_info_plugin = options->pre_platform_unwind_info_registration_plugin != 0;
        builder.setPrePlatformSetup(
            [add_eh_frame_plugin, add_unwind_info_plugin](llvm::orc::LLJIT &jit) -> llvm::Error {
                auto *object_linking_layer = llvm::dyn_cast<llvm::orc::ObjectLinkingLayer>(&jit.getObjLinkingLayer());
                if (!object_linking_layer)
                    return llvm::make_error<llvm::StringError>(
                        "pre-platform object-linking plugins require ObjectLinkingLayer",
                        llvm::inconvertibleErrorCode());

                if (add_eh_frame_plugin)
                {
                    auto expected_plugin = llvm::orc::EHFrameRegistrationPlugin::Create(
                        object_linking_layer->getExecutionSession());
                    if (!expected_plugin)
                        return expected_plugin.takeError();
                    object_linking_layer->addPlugin(std::move(*expected_plugin));
                }

                if (add_unwind_info_plugin)
                {
                    auto expected_plugin = llvm::orc::UnwindInfoRegistrationPlugin::Create(
                        object_linking_layer->getExecutionSession());
                    if (!expected_plugin)
                        return expected_plugin.takeError();
                    object_linking_layer->addPlugin(std::move(*expected_plugin));
                }

                return llvm::Error::success();
            });
    }

    if (options && options->compile_function_creator == 0)
    {
        builder.setCompileFunctionCreator(
            [object_cache_ptr](llvm::orc::JITTargetMachineBuilder builder)
                -> llvm::Expected<std::unique_ptr<llvm::orc::IRCompileLayer::IRCompiler>> {
                auto target_machine = builder.createTargetMachine();
                if (!target_machine)
                    return target_machine.takeError();
                return std::unique_ptr<llvm::orc::IRCompileLayer::IRCompiler>(
                    std::make_unique<llvm::orc::TMOwningSimpleCompiler>(
                        std::move(*target_machine),
                        object_cache_ptr));
            });
    }
    else if ((options && options->compile_function_creator == 1) || object_cache_ptr)
    {
        builder.setCompileFunctionCreator(
            [object_cache_ptr](llvm::orc::JITTargetMachineBuilder builder)
                -> llvm::Expected<std::unique_ptr<llvm::orc::IRCompileLayer::IRCompiler>> {
                return std::unique_ptr<llvm::orc::IRCompileLayer::IRCompiler>(
                    std::make_unique<llvm::orc::ConcurrentIRCompiler>(std::move(builder), object_cache_ptr));
            });
    }

    if (jtmb)
    {
        builder.setJITTargetMachineBuilder(jtmb->builder);
    }
    else if (options && (has_text(options->target_triple) || has_text(options->cpu) ||
                         has_text(options->features) || options->opt_level >= 0))
    {
        llvm::Expected<llvm::orc::JITTargetMachineBuilder> expected_jtmb =
            has_text(options->target_triple)
                ? llvm::orc::JITTargetMachineBuilder(llvm::Triple(options->target_triple))
                : llvm::orc::JITTargetMachineBuilder::detectHost();
        if (!expected_jtmb)
            return expected_jtmb.takeError();

        auto jtmb = std::move(*expected_jtmb);
        if (has_text(options->cpu))
            jtmb.setCPU(options->cpu);
        if (has_text(options->features))
            jtmb.setFeatures(options->features);
        if (options->opt_level >= 0)
            jtmb.setCodeGenOptLevel(codegen_opt_level(options->opt_level));
        builder.setJITTargetMachineBuilder(std::move(jtmb));
    }
    return llvm::Error::success();
}

llvm::Expected<CreatedJIT> create_lazy_jit(
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb = nullptr,
    lljit_notify_created_callback_t notify_created_callback = nullptr,
    void *notify_user_data = nullptr,
    lljit_object_cache_get_callback_t object_cache_get_callback = nullptr,
    lljit_object_cache_notify_callback_t object_cache_notify_callback = nullptr,
    void *object_cache_user_data = nullptr)
{
    llvm::orc::LLLazyJITBuilder builder;
    std::unique_ptr<llvm::ObjectCache> object_cache;
    if (object_cache_get_callback || object_cache_notify_callback)
    {
        object_cache = std::make_unique<CallbackObjectCache>(
            object_cache_get_callback,
            object_cache_notify_callback,
            object_cache_user_data);
    }
    llvm::ObjectCache *object_cache_ptr = object_cache.get();
    if (options && options->lazy_compile_failure_addr != 0)
        builder.setLazyCompileFailureAddr(llvm::orc::ExecutorAddr(options->lazy_compile_failure_addr));
    if (auto error = configure_jit_builder(
            builder,
            options,
            jtmb,
            object_cache_ptr,
            notify_created_callback,
            notify_user_data))
        return std::move(error);

    auto expected_jit = builder.create();
    if (!expected_jit)
        return expected_jit.takeError();

    if (options)
    {
        switch (options->lazy_partition_function)
        {
        case LLJIT_LAZY_PARTITION_FUNCTION_DEFAULT:
            break;
        case LLJIT_LAZY_PARTITION_FUNCTION_COMPILE_REQUESTED:
            (*expected_jit)->setPartitionFunction(llvm::orc::IRPartitionLayer::compileRequested);
            break;
        case LLJIT_LAZY_PARTITION_FUNCTION_COMPILE_WHOLE_MODULE:
            (*expected_jit)->setPartitionFunction(llvm::orc::IRPartitionLayer::compileWholeModule);
            break;
        default:
            return llvm::make_error<llvm::StringError>(
                "invalid lazy partition function",
                llvm::inconvertibleErrorCode());
        }
    }
    return CreatedJIT{std::move(*expected_jit), std::move(object_cache)};
}

lljit_engine_t *wrap_jit(CreatedJIT created, bool jitlink_enabled, bool lazy_jit = false)
{
    auto *engine = new lljit_engine;
    engine->jit = std::move(created.jit);
    engine->object_cache = std::move(created.object_cache);
    engine->jitlink_enabled = jitlink_enabled;
    engine->lazy_jit = lazy_jit;
    engine->target_triple = engine->jit->getTargetTriple().str();
    engine->data_layout = engine->jit->getDataLayout().getStringRepresentation();
    engine->main_jitdylib_name = engine->jit->getMainJITDylib().getName();
#if defined(__APPLE__)
    engine->platform_abi = "mach-o";
#elif defined(__ELF__)
    engine->platform_abi = "elf";
#elif defined(_WIN32)
    engine->platform_abi = "coff";
#else
    engine->platform_abi = "unknown";
#endif
    return engine;
}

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

llvm::JITSymbolFlags make_symbol_flags(int exported, int weak)
{
    llvm::JITSymbolFlags flags = llvm::JITSymbolFlags::Callable;
    flags |= llvm::JITSymbolFlags::Absolute;
    if (exported)
        flags |= llvm::JITSymbolFlags::Exported;
    if (weak)
        flags |= llvm::JITSymbolFlags::Weak;
    return flags;
}

llvm::JITSymbolFlags make_symbol_flags_from_raw(uint32_t flags, uint32_t target_flags)
{
    return llvm::JITSymbolFlags(
        static_cast<llvm::JITSymbolFlags::FlagNames>(
            static_cast<llvm::JITSymbolFlags::UnderlyingType>(flags)),
        static_cast<llvm::JITSymbolFlags::TargetFlagsType>(target_flags));
}

llvm::orc::SymbolStringPtr intern_symbol_name(lljit_engine_t *engine, const char *name, int mangle)
{
    return mangle ? engine->jit->mangleAndIntern(name)
                  : engine->jit->getExecutionSession().intern(name);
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

llvm::Expected<llvm::orc::SymbolAliasMap> make_symbol_alias_map(
    lljit_engine_t *engine,
    const char **alias_names,
    const char **aliasee_names,
    uint64_t alias_count,
    const uint32_t *flags,
    const uint32_t *target_flags,
    int mangle)
{
    if (!alias_names || !aliasee_names || alias_count == 0)
        return llvm::make_error<llvm::StringError>("alias arrays are empty or incomplete", llvm::inconvertibleErrorCode());

    llvm::orc::SymbolAliasMap aliases;
    for (uint64_t index = 0; index < alias_count; ++index)
    {
        const char *alias_name = alias_names[index];
        const char *aliasee_name = aliasee_names[index];
        if (!has_text(alias_name) || !has_text(aliasee_name))
            return llvm::make_error<llvm::StringError>("alias and aliasee names must be non-empty", llvm::inconvertibleErrorCode());
        aliases[intern_symbol_name(engine, alias_name, mangle)] =
            llvm::orc::SymbolAliasMapEntry(
                intern_symbol_name(engine, aliasee_name, mangle),
                make_symbol_flags_from_raw(flags[index], target_flags ? target_flags[index] : 0));
    }
    return std::move(aliases);
}

llvm::Expected<llvm::orc::SymbolAliasMap> make_symbol_alias_map_with_common_flags(
    lljit_engine_t *engine,
    const char **alias_names,
    const char **aliasee_names,
    uint64_t alias_count,
    int exported,
    int weak,
    int mangle)
{
    uint32_t common_flags = 0x08 | 0x20;
    if (exported)
        common_flags |= 0x10;
    if (weak)
        common_flags |= 0x02;
    std::vector<uint32_t> flags(alias_count, common_flags);
    std::vector<uint32_t> target_flags(alias_count, 0);
    return make_symbol_alias_map(
        engine,
        alias_names,
        aliasee_names,
        alias_count,
        flags.data(),
        target_flags.data(),
        mangle);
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

char generator_prefix(lljit_engine_t *engine, const char *global_prefix)
{
    if (has_text(global_prefix))
        return global_prefix[0];
    if (engine && engine->jit)
        return engine->jit->getDataLayout().getGlobalPrefix();
    return '\0';
}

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

#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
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

std::atomic<uint64_t> eh_test_cleanup_counter{0};

void eh_test_throw_i64(int64_t value)
{
    throw EHTestException(value);
}

void eh_test_note_cleanup(void)
{
    eh_test_cleanup_counter.fetch_add(1, std::memory_order_relaxed);
}

#define function_address(function) static_cast<uint64_t>(reinterpret_cast<uintptr_t>(function))

template <typename ObjectT>
uint64_t object_address(ObjectT *object)
{
    return static_cast<uint64_t>(reinterpret_cast<uintptr_t>(object));
}

char *copy_c_string(const std::string &value)
{
    auto *copy = new char[value.size() + 1];
    std::memcpy(copy, value.c_str(), value.size() + 1);
    return copy;
}

char *copy_bytes(llvm::StringRef value)
{
    auto *copy = new char[value.size() ? value.size() : 1];
    if (!value.empty())
        std::memcpy(copy, value.data(), value.size());
    return copy;
}

void append_json_string(std::ostringstream &out, llvm::StringRef value)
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
                out << "\\u";
                constexpr char hex[] = "0123456789abcdef";
                unsigned char byte = static_cast<unsigned char>(ch);
                out << "00" << hex[(byte >> 4) & 0x0f] << hex[byte & 0x0f];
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

void append_json_bool(std::ostringstream &out, bool value)
{
    out << (value ? "true" : "false");
}

void append_lld_probe_details(std::ostringstream &out)
{
    out << ",\"details\":{";
    append_json_string(out, "lld_config_found");
    out << ':';
    append_json_bool(out, LLJIT_NATIVE_LLD_CONFIG_FOUND != 0);
    out << ',';
    append_json_string(out, "lld_headers_found");
    out << ':';
    append_json_bool(out, has_text(LLJIT_NATIVE_LLD_INCLUDE_DIR));
    out << ',';
    append_json_string(out, "lld_link_libraries_found");
    out << ':';
    append_json_bool(out, LLJIT_NATIVE_LLD_LINK_LIBRARIES_FOUND != 0);
    out << ',';
    append_json_string(out, "lld_root");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_LLD_ROOT);
    out << ',';
    append_json_string(out, "lld_include_dir");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_LLD_INCLUDE_DIR);
    out << ',';
    append_json_string(out, "lld_library_dir");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_LLD_LIBRARY_DIR);
    out << ',';
    append_json_string(out, "lld_common_library");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_LLD_COMMON_LIBRARY);
    out << ',';
    append_json_string(out, "lld_macho_library");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_LLD_MACHO_LIBRARY);
    out << ',';
    append_json_string(out, "macho_lld_linker_found");
    out << ':';
    append_json_bool(out, LLJIT_NATIVE_HAS_MACHO_LLD_LINKER != 0);
    out << ',';
    append_json_string(out, "darwin_arch");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_DARWIN_ARCH);
    out << ',';
    append_json_string(out, "macos_sysroot");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_MACOS_SYSROOT);
    out << ',';
    append_json_string(out, "macos_min_version");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_MACOS_MIN_VERSION);
    out << ',';
    append_json_string(out, "cxx_standard_library");
    out << ':';
    append_json_string(out, "c++");
    out << ',';
    append_json_string(out, "clang_rt_osx_library");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_CLANG_RT_OSX_LIBRARY);
    out << '}';
}

bool macho_lld_linker_available()
{
    return (
        LLJIT_NATIVE_HAS_MACHO_LLD_LINKER != 0
        && has_text(LLJIT_NATIVE_DARWIN_ARCH)
        && has_text(LLJIT_NATIVE_MACOS_SYSROOT)
        && has_text(LLJIT_NATIVE_MACOS_MIN_VERSION));
}

std::vector<std::string> macho_lld_arguments(
    const char *primary_object_path,
    const char *output_path,
    const char **extra_object_paths,
    uint64_t extra_object_count,
    bool shared_library)
{
    std::vector<std::string> args;
    args.emplace_back("ld64.lld");
    args.emplace_back("-arch");
    args.emplace_back(LLJIT_NATIVE_DARWIN_ARCH);
    args.emplace_back("-platform_version");
    args.emplace_back("macos");
    args.emplace_back(LLJIT_NATIVE_MACOS_MIN_VERSION);
    args.emplace_back(LLJIT_NATIVE_MACOS_MIN_VERSION);
    args.emplace_back("-syslibroot");
    args.emplace_back(LLJIT_NATIVE_MACOS_SYSROOT);
    if (shared_library)
    {
        args.emplace_back("-dylib");
        args.emplace_back("-install_name");
        args.emplace_back(output_path);
    }
    args.emplace_back("-o");
    args.emplace_back(output_path);
    args.emplace_back(primary_object_path);
    for (uint64_t index = 0; index < extra_object_count; ++index)
        args.emplace_back(extra_object_paths[index]);
    args.emplace_back("-lc++");
    args.emplace_back("-lSystem");
    if (has_text(LLJIT_NATIVE_CLANG_RT_OSX_LIBRARY))
        args.emplace_back(LLJIT_NATIVE_CLANG_RT_OSX_LIBRARY);
    return args;
}

std::string lld_arguments_to_json(const std::vector<std::string> &args)
{
    std::ostringstream out;
    out << '[';
    for (size_t index = 0; index < args.size(); ++index)
    {
        if (index != 0)
            out << ',';
        append_json_string(out, args[index]);
    }
    out << ']';
    return out.str();
}

lljit_error_t *validate_final_link_inputs(
    const char *object_path,
    const char *output_path,
    const char **extra_object_paths,
    uint64_t extra_object_count,
    const char *artifact_kind)
{
    if (!object_path || !*object_path)
        return make_lljit_error_ptr(std::string(artifact_kind) + " link requires a primary object path");
    if (!output_path || !*output_path)
        return make_lljit_error_ptr(std::string(artifact_kind) + " link requires an output path");
    if (extra_object_count != 0 && !extra_object_paths)
        return make_lljit_error_ptr("extra object path count is non-zero but the path list is null");
    for (uint64_t index = 0; index < extra_object_count; ++index)
    {
        if (!extra_object_paths[index] || !*extra_object_paths[index])
            return make_lljit_error_ptr("extra object path list contains an empty entry");
    }
    return nullptr;
}

lljit_result_u64_t run_macho_lld(
    const char *primary_object_path,
    const char *output_path,
    const char **extra_object_paths,
    uint64_t extra_object_count,
    bool shared_library)
{
    if (!macho_lld_linker_available())
    {
        return {
            0,
            0,
            make_lljit_error_ptr(
                "in-process Mach-O LLD linker is unavailable; rebuild lljit with LLD headers, "
                "lldCommon/lldMachO libraries, and a macOS SDK sysroot"),
        };
    }

#if LLJIT_NATIVE_HAS_MACHO_LLD_LINKER
    std::vector<std::string> arg_storage = macho_lld_arguments(
        primary_object_path,
        output_path,
        extra_object_paths,
        extra_object_count,
        shared_library);
    std::vector<const char *> args;
    args.reserve(arg_storage.size());
    for (const std::string &arg : arg_storage)
        args.push_back(arg.c_str());

    std::string stdout_buffer;
    std::string stderr_buffer;
    llvm::raw_string_ostream stdout_stream(stdout_buffer);
    llvm::raw_string_ostream stderr_stream(stderr_buffer);
    bool ok = lld::macho::link(args, stdout_stream, stderr_stream, false, false);
    stdout_stream.flush();
    stderr_stream.flush();
    if (!ok)
    {
        std::string message = stderr_buffer.empty() ? stdout_buffer : stderr_buffer;
        if (message.empty())
            message = "in-process Mach-O LLD link failed";
        return {0, 0, make_lljit_error_ptr(message)};
    }
    uint64_t file_size = 0;
    if (std::error_code ec = llvm::sys::fs::file_size(output_path, file_size))
        return {0, 0, make_lljit_error_ptr("failed to stat linked artifact: " + ec.message())};
    return {1, file_size, nullptr};
#else
    (void)primary_object_path;
    (void)output_path;
    (void)extra_object_paths;
    (void)extra_object_count;
    (void)shared_library;
    return {
        0,
        0,
        make_lljit_error_ptr(
            "in-process Mach-O LLD linker is not compiled into lljit_native; "
            "external clang++/c++ linking is disabled"),
    };
#endif
}

void append_csv_json_array(std::ostringstream &out, llvm::StringRef csv)
{
    out << '[';
    size_t start = 0;
    bool first = true;
    while (start <= csv.size())
    {
        size_t end = csv.find(',', start);
        llvm::StringRef item = csv.slice(start, end == llvm::StringRef::npos ? csv.size() : end);
        if (!item.empty())
        {
            if (!first)
                out << ',';
            first = false;
            append_json_string(out, item);
        }
        if (end == llvm::StringRef::npos)
            break;
        start = end + 1;
    }
    out << ']';
}

uint64_t csv_item_count(llvm::StringRef csv)
{
    if (csv.empty())
        return 0;
    uint64_t count = 0;
    size_t start = 0;
    while (start <= csv.size())
    {
        size_t end = csv.find(',', start);
        if (!csv.slice(start, end == llvm::StringRef::npos ? csv.size() : end).empty())
            ++count;
        if (end == llvm::StringRef::npos)
            break;
        start = end + 1;
    }
    return count;
}

std::string expected_string_or_empty(llvm::Expected<llvm::StringRef> expected)
{
    if (expected)
        return expected->str();
    llvm::consumeError(expected.takeError());
    return "";
}

uint64_t expected_u64_or_zero(llvm::Expected<uint64_t> expected)
{
    if (expected)
        return *expected;
    llvm::consumeError(expected.takeError());
    return 0;
}

uint32_t expected_u32_or_zero(llvm::Expected<uint32_t> expected)
{
    if (expected)
        return *expected;
    llvm::consumeError(expected.takeError());
    return 0;
}

const char *symbol_type_name(llvm::object::SymbolRef::Type type)
{
    switch (type)
    {
    case llvm::object::SymbolRef::ST_Unknown:
        return "unknown";
    case llvm::object::SymbolRef::ST_Other:
        return "other";
    case llvm::object::SymbolRef::ST_Data:
        return "data";
    case llvm::object::SymbolRef::ST_Debug:
        return "debug";
    case llvm::object::SymbolRef::ST_File:
        return "file";
    case llvm::object::SymbolRef::ST_Function:
        return "function";
    }
    return "unknown";
}

std::string expected_symbol_type_name(llvm::Expected<llvm::object::SymbolRef::Type> expected)
{
    if (expected)
        return symbol_type_name(*expected);
    llvm::consumeError(expected.takeError());
    return "unknown";
}

bool section_name_matches(const std::string &name, llvm::StringRef suffix)
{
    return llvm::StringRef(name).ends_with(suffix);
}

std::string inspect_object_file(llvm::object::ObjectFile &object)
{
    std::ostringstream out;
    const llvm::Triple triple = object.makeTriple();
    bool has_eh_frame = false;
    bool has_compact_unwind = false;
    bool has_exception_table = false;

    out << '{';
    out << "\"format\":";
    append_json_string(out, object.getFileFormatName());
    out << ",\"triple\":";
    append_json_string(out, triple.str());
    out << ",\"arch\":";
    append_json_string(out, llvm::Triple::getArchTypeName(triple.getArch()));
    out << ",\"relocatable\":" << (object.isRelocatableObject() ? "true" : "false");

    out << ",\"sections\":[";
    bool first = true;
    for (const llvm::object::SectionRef &section : object.sections())
    {
        std::string name = expected_string_or_empty(section.getName());
        if (section_name_matches(name, "eh_frame") || section_name_matches(name, "__eh_frame"))
            has_eh_frame = true;
        if (section_name_matches(name, "compact_unwind") || section_name_matches(name, "__compact_unwind"))
            has_compact_unwind = true;
        if (section_name_matches(name, "gcc_except_table") || section_name_matches(name, "__gcc_except_tab"))
            has_exception_table = true;

        if (!first)
            out << ',';
        first = false;
        out << '{';
        out << "\"name\":";
        append_json_string(out, name);
        out << ",\"address\":" << section.getAddress();
        out << ",\"size\":" << section.getSize();
        out << ",\"index\":" << section.getIndex();
        out << ",\"text\":" << (section.isText() ? "true" : "false");
        out << ",\"data\":" << (section.isData() ? "true" : "false");
        out << ",\"bss\":" << (section.isBSS() ? "true" : "false");
        out << ",\"virtual\":" << (section.isVirtual() ? "true" : "false");
        out << ",\"debug\":" << (section.isDebugSection() ? "true" : "false");
        out << '}';
    }
    out << ']';

    out << ",\"symbols\":[";
    first = true;
    for (const llvm::object::SymbolRef &symbol : object.symbols())
    {
        uint32_t flags = expected_u32_or_zero(symbol.getFlags());
        if (!first)
            out << ',';
        first = false;
        out << '{';
        out << "\"name\":";
        append_json_string(out, expected_string_or_empty(symbol.getName()));
        out << ",\"address\":" << expected_u64_or_zero(symbol.getAddress());
        out << ",\"value\":" << expected_u64_or_zero(symbol.getValue());
        out << ",\"size\":" << ((flags & llvm::object::SymbolRef::SF_Common) ? symbol.getCommonSize() : 0);
        out << ",\"alignment\":" << symbol.getAlignment();
        out << ",\"type\":";
        append_json_string(out, expected_symbol_type_name(symbol.getType()));
        out << ",\"flags\":" << flags;
        out << ",\"defined\":" << ((flags & llvm::object::SymbolRef::SF_Undefined) ? "false" : "true");
        out << ",\"global\":" << ((flags & llvm::object::SymbolRef::SF_Global) ? "true" : "false");
        out << ",\"weak\":" << ((flags & llvm::object::SymbolRef::SF_Weak) ? "true" : "false");
        out << ",\"exported\":" << ((flags & llvm::object::SymbolRef::SF_Exported) ? "true" : "false");
        out << ",\"absolute\":" << ((flags & llvm::object::SymbolRef::SF_Absolute) ? "true" : "false");
        out << '}';
    }
    out << ']';

    out << ",\"relocations\":[";
    first = true;
    for (const llvm::object::SectionRef &section : object.sections())
    {
        std::string section_name = expected_string_or_empty(section.getName());
        for (const llvm::object::RelocationRef &relocation : section.relocations())
        {
            std::string symbol_name;
            llvm::object::symbol_iterator symbol = relocation.getSymbol();
            if (symbol != object.symbol_end())
                symbol_name = expected_string_or_empty(symbol->getName());

            llvm::SmallString<64> type_name;
            relocation.getTypeName(type_name);

            if (!first)
                out << ',';
            first = false;
            out << '{';
            out << "\"section\":";
            append_json_string(out, section_name);
            out << ",\"offset\":" << relocation.getOffset();
            out << ",\"type\":" << relocation.getType();
            out << ",\"type_name\":";
            append_json_string(out, type_name);
            out << ",\"symbol\":";
            append_json_string(out, symbol_name);
            out << '}';
        }
    }
    out << ']';

    out << ",\"has_eh_frame\":" << (has_eh_frame ? "true" : "false");
    out << ",\"has_compact_unwind\":" << (has_compact_unwind ? "true" : "false");
    out << ",\"has_exception_table\":" << (has_exception_table ? "true" : "false");
    out << ",\"has_unwind_info\":" << ((has_eh_frame || has_compact_unwind) ? "true" : "false");
    out << '}';
    return out.str();
}

lljit_result_symbol_t symbol_result_from_def(llvm::orc::ExecutorSymbolDef symbol)
{
    const llvm::JITSymbolFlags &flags = symbol.getFlags();
    return {
        1,
        symbol.getAddress().getValue(),
        static_cast<uint32_t>(flags.getRawFlagsValue()),
        static_cast<uint32_t>(flags.getTargetFlags()),
        nullptr,
    };
}

std::string symbol_map_to_json(
    const std::vector<std::pair<std::string, llvm::orc::SymbolStringPtr>> &requested_symbols,
    const llvm::orc::SymbolMap &symbols)
{
    std::ostringstream out;
    out << '{';
    bool first = true;
    for (const auto &[requested_name, interned_name] : requested_symbols)
    {
        auto found = symbols.find(interned_name);
        if (found == symbols.end())
            continue;
        const llvm::orc::ExecutorSymbolDef &symbol_def = found->second;
        const llvm::JITSymbolFlags &flags = symbol_def.getFlags();
        if (!first)
            out << ',';
        first = false;
        append_json_string(out, requested_name);
        out << ":{";
        out << "\"address\":" << symbol_def.getAddress().getValue();
        out << ",\"flags\":" << static_cast<uint32_t>(flags.getRawFlagsValue());
        out << ",\"target_flags\":" << static_cast<uint32_t>(flags.getTargetFlags());
        out << '}';
    }
    out << '}';
    return out.str();
}

std::string symbol_flags_map_to_json(
    const std::vector<std::pair<std::string, llvm::orc::SymbolStringPtr>> &requested_symbols,
    const llvm::orc::SymbolFlagsMap &symbols)
{
    std::ostringstream out;
    out << '{';
    bool first = true;
    for (const auto &[requested_name, interned_name] : requested_symbols)
    {
        auto found = symbols.find(interned_name);
        if (found == symbols.end())
            continue;
        const llvm::JITSymbolFlags &flags = found->second;
        if (!first)
            out << ',';
        first = false;
        append_json_string(out, requested_name);
        out << ":{";
        out << "\"flags\":" << static_cast<uint32_t>(flags.getRawFlagsValue());
        out << ",\"target_flags\":" << static_cast<uint32_t>(flags.getTargetFlags());
        out << '}';
    }
    out << '}';
    return out.str();
}

std::string jitdylib_names_string(const std::vector<llvm::orc::JITDylibSP> &jitdylibs)
{
    std::ostringstream names;
    bool first = true;
    for (const auto &jd : jitdylibs)
    {
        if (!first)
            names << ",";
        first = false;
        names << jd->getName();
    }
    return names.str();
}

} // namespace

extern "C" {

uint32_t lljit_native_abi_version(void)
{
    return 40;
}

const char *lljit_native_package_version(void)
{
    return LLJIT_NATIVE_VERSION;
}

const char *lljit_native_build_type(void)
{
    return LLJIT_NATIVE_BUILD_TYPE;
}

const char *lljit_native_compiler_id(void)
{
    return LLJIT_NATIVE_COMPILER_ID;
}

const char *lljit_native_compiler_version(void)
{
    return LLJIT_NATIVE_COMPILER_VERSION;
}

const char *lljit_llvm_config_path(void)
{
    return LLJIT_NATIVE_LLVM_CONFIG_PATH;
}

const char *lljit_llvm_version(void)
{
    return LLVM_VERSION_STRING;
}

uint32_t lljit_llvm_version_major(void)
{
    return LLVM_VERSION_MAJOR;
}

uint32_t lljit_llvm_version_minor(void)
{
    return LLVM_VERSION_MINOR;
}

uint32_t lljit_llvm_version_patch(void)
{
    return LLVM_VERSION_PATCH;
}

const char *lljit_default_triple(void)
{
    static const std::string triple = llvm::sys::getDefaultTargetTriple();
    return triple.c_str();
}

lljit_result_string_t lljit_supported_targets(void)
{
    llvm::InitializeAllTargetInfos();
    llvm::InitializeAllTargets();
    std::vector<std::string> names;
    for (const llvm::Target &target : llvm::TargetRegistry::targets())
        names.emplace_back(target.getName());
    std::sort(names.begin(), names.end());
    names.erase(std::unique(names.begin(), names.end()), names.end());

    std::ostringstream out;
    out << '[';
    for (size_t index = 0; index < names.size(); ++index)
    {
        if (index)
            out << ',';
        append_json_string(out, names[index]);
    }
    out << ']';
    return {1, copy_c_string(out.str()), nullptr};
}

lljit_result_string_t lljit_cy_support_runtime_symbols(void)
{
    std::ostringstream out;
    out << "{\"available\":";
#if defined(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
    out << "true,\"symbols\":{";
    bool first = true;
    auto append_symbol = [&](llvm::StringRef name, uint64_t address) {
        if (!first)
            out << ',';
        first = false;
        append_json_string(out, name);
        out << ':' << address;
    };

    append_symbol("_print", function_address(&_print));
    append_symbol("_time", function_address(&_time));
    append_symbol("_int8_to_str", function_address(&_int8_to_str));
    append_symbol("_int16_to_str", function_address(&_int16_to_str));
    append_symbol("_int32_to_str", function_address(&_int32_to_str));
    append_symbol("_int64_to_str", function_address(&_int64_to_str));
    append_symbol("_uint8_to_str", function_address(&_uint8_to_str));
    append_symbol("_uint16_to_str", function_address(&_uint16_to_str));
    append_symbol("_uint32_to_str", function_address(&_uint32_to_str));
    append_symbol("_uint64_to_str", function_address(&_uint64_to_str));
    append_symbol("_float32_to_str", function_address(&_float32_to_str));
    append_symbol("_float64_to_str", function_address(&_float64_to_str));
    append_symbol("_bool_to_str", function_address(&_bool_to_str));
    append_symbol("_str_to_str", function_address(&_str_to_str));

    append_symbol("cy_alloc", function_address(&cy_alloc));
    append_symbol("cy_dealloc", function_address(&cy_dealloc));
    append_symbol("cy_type_object_owned_result_alloc", function_address(&cy_type_object_owned_result_alloc));
    append_symbol("cy_type_object_owned_result_destroy", function_address(&cy_type_object_owned_result_destroy));

    append_symbol("cy_make_vref", function_address(&cy_make_vref));
    append_symbol("cy_vref_object", function_address(&cy_vref_object));
    append_symbol("cy_vref_vtable", function_address(&cy_vref_vtable));
    append_symbol("cy_panic_null_ref", function_address(&cy_panic_null_ref));

    append_symbol("cy_list_create", function_address(&cy_list_create));
    append_symbol("cy_list_free", function_address(&cy_list_free));
    append_symbol("cy_list_append", function_address(&cy_list_append));
    append_symbol("cy_list_get_ref", function_address(&cy_list_get_ref));
    append_symbol("cy_list_len", function_address(&cy_list_len));
    append_symbol("cy_list_slice", function_address(&cy_list_slice));
    append_symbol("cy_list_set_slice", function_address(&cy_list_set_slice));

    append_symbol("cy_dict_create", function_address(&cy_dict_create));
    append_symbol("cy_dict_free", function_address(&cy_dict_free));
    append_symbol("cy_dict_set", function_address(&cy_dict_set));
    append_symbol("cy_dict_get_ref", function_address(&cy_dict_get_ref));
    append_symbol("cy_dict_key_ref", function_address(&cy_dict_key_ref));
    append_symbol("cy_dict_value_ref", function_address(&cy_dict_value_ref));
    append_symbol("cy_dict_contains", function_address(&cy_dict_contains));
    append_symbol("cy_dict_remove", function_address(&cy_dict_remove));
    append_symbol("cy_dict_len", function_address(&cy_dict_len));

    append_symbol("cy_set_create", function_address(&cy_set_create));
    append_symbol("cy_set_free", function_address(&cy_set_free));
    append_symbol("cy_set_add", function_address(&cy_set_add));
    append_symbol("cy_set_elem_ref", function_address(&cy_set_elem_ref));
    append_symbol("cy_set_contains", function_address(&cy_set_contains));
    append_symbol("cy_set_remove", function_address(&cy_set_remove));
    append_symbol("cy_set_len", function_address(&cy_set_len));

    append_symbol("cy_throw", function_address(&cy_throw));
    append_symbol("cy_rethrow", function_address(&cy_rethrow));
    append_symbol("cy_begin_catch", function_address(&cy_begin_catch));
    append_symbol("cy_end_catch", function_address(&cy_end_catch));
    append_symbol("cy_caught_exception_type_id", function_address(&cy_caught_exception_type_id));
    append_symbol("cy_caught_exception_message_ptr", function_address(&cy_caught_exception_message_ptr));
    append_symbol("cy_caught_exception_message_len", function_address(&cy_caught_exception_message_len));
    append_symbol("cy_caught_exception_payload", function_address(&cy_caught_exception_payload));
    append_symbol("__cy_personality_v0", function_address(&__cy_personality_v0));
    append_symbol("__cy_typeinfo_BaseException", object_address(&__cy_typeinfo_BaseException));
    append_symbol("__cy_typeinfo_Exception", object_address(&__cy_typeinfo_Exception));
    append_symbol("__cy_typeinfo_ValueError", object_address(&__cy_typeinfo_ValueError));
    append_symbol("__cy_typeinfo_StopIteration", object_address(&__cy_typeinfo_StopIteration));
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

namespace
{

llvm::Expected<std::unique_ptr<llvm::Module>> parse_text_ir_module(
    llvm::LLVMContext &context,
    const char *module_name,
    llvm::StringRef ir)
{
    if (!ir.data())
        return llvm::make_error<llvm::StringError>("LLVM IR input is null", llvm::inconvertibleErrorCode());

    llvm::SMDiagnostic diagnostic;
    const char *buffer_name = has_text(module_name) ? module_name : "<lljit-ir>";
    auto buffer = llvm::MemoryBuffer::getMemBuffer(ir, buffer_name, false);
    auto module = llvm::parseIR(buffer->getMemBufferRef(), diagnostic, context);
    if (!module)
        return llvm::make_error<llvm::StringError>(diagnostic_to_string(diagnostic), llvm::inconvertibleErrorCode());
    return module;
}

llvm::Error verify_module_error(const llvm::Module &module)
{
    std::string verify_error;
    llvm::raw_string_ostream verify_stream(verify_error);
    if (llvm::verifyModule(module, &verify_stream))
        return llvm::make_error<llvm::StringError>(verify_stream.str(), llvm::inconvertibleErrorCode());
    return llvm::Error::success();
}

llvm::Expected<std::unique_ptr<llvm::TargetMachine>> create_target_machine_for_module(
    llvm::Module &module,
    int opt_level = 2,
    bool object_emission = false)
{
    if (module.getTargetTriple().empty())
        module.setTargetTriple(llvm::Triple(llvm::sys::getDefaultTargetTriple()));

    std::string target_error;
    const llvm::Triple triple = module.getTargetTriple();
    const llvm::Target *target = llvm::TargetRegistry::lookupTarget(triple, target_error);
    if (!target)
        return llvm::make_error<llvm::StringError>(target_error, llvm::inconvertibleErrorCode());

    llvm::TargetOptions target_options;
    std::optional<llvm::Reloc::Model> relocation_model;
    std::optional<llvm::CodeModel::Model> code_model;
    if (object_emission && triple.isOSDarwin())
    {
        relocation_model = llvm::Reloc::PIC_;
        code_model = llvm::CodeModel::Small;
    }
    std::optional<llvm::CodeGenOptLevel> codegen_opt_level = llvm::CodeGenOpt::getLevel(opt_level);
    if (!codegen_opt_level)
        return llvm::make_error<llvm::StringError>(
            "optimization level must be between 0 and 3",
            llvm::inconvertibleErrorCode());
    std::unique_ptr<llvm::TargetMachine> target_machine(
        target->createTargetMachine(
            triple,
            llvm::sys::getHostCPUName(),
            "",
            target_options,
            relocation_model,
            code_model,
            *codegen_opt_level));
    if (!target_machine)
        return llvm::make_error<llvm::StringError>(
            "failed to create target machine for IR backend",
            llvm::inconvertibleErrorCode());
    module.setDataLayout(target_machine->createDataLayout());
    return target_machine;
}

llvm::OptimizationLevel optimization_level_from_int(int opt_level)
{
    if (opt_level == 2)
        return llvm::OptimizationLevel::O2;
    if (opt_level == 3)
        return llvm::OptimizationLevel::O3;
    return llvm::OptimizationLevel::O1;
}

llvm::Error optimize_module_with_pass_builder(
    llvm::Module &module,
    llvm::TargetMachine &target_machine,
    int opt_level)
{
    if (opt_level <= 0)
        return llvm::Error::success();

    llvm::LoopAnalysisManager loop_analysis_manager;
    llvm::FunctionAnalysisManager function_analysis_manager;
    llvm::CGSCCAnalysisManager cgscc_analysis_manager;
    llvm::ModuleAnalysisManager module_analysis_manager;
    llvm::PassBuilder pass_builder(&target_machine);
    pass_builder.registerModuleAnalyses(module_analysis_manager);
    pass_builder.registerCGSCCAnalyses(cgscc_analysis_manager);
    pass_builder.registerFunctionAnalyses(function_analysis_manager);
    pass_builder.registerLoopAnalyses(loop_analysis_manager);
    pass_builder.crossRegisterProxies(
        loop_analysis_manager,
        function_analysis_manager,
        cgscc_analysis_manager,
        module_analysis_manager);

    llvm::ModulePassManager module_pass_manager =
        pass_builder.buildPerModuleDefaultPipeline(optimization_level_from_int(opt_level));
    module_pass_manager.run(module, module_analysis_manager);
    return llvm::Error::success();
}

std::string module_to_string(llvm::Module &module)
{
    std::string output;
    llvm::raw_string_ostream output_stream(output);
    module.print(output_stream, nullptr);
    return output_stream.str();
}

enum class CyIRBinaryOp
{
    Add,
    Sub,
    Mul,
    FAdd,
    FSub,
    FMul,
    FDiv,
    SDiv,
    UDiv,
    SRem,
    URem,
    And,
    Or,
    Xor,
    Shl,
    LShr,
    AShr,
};

enum class CyIRCastOp
{
    IntToPtr,
    PtrToInt,
    ZExt,
    SExt,
    Trunc,
    SIToFP,
    UIToFP,
    FPTrunc,
    FPExt,
};

std::optional<llvm::CmpInst::Predicate> cy_ir_icmp_predicate(const char *op, bool is_signed)
{
    std::string predicate = has_text(op) ? op : "";
    if (predicate == "==")
        return llvm::CmpInst::ICMP_EQ;
    if (predicate == "!=")
        return llvm::CmpInst::ICMP_NE;
    if (predicate == "<")
        return is_signed ? llvm::CmpInst::ICMP_SLT : llvm::CmpInst::ICMP_ULT;
    if (predicate == "<=")
        return is_signed ? llvm::CmpInst::ICMP_SLE : llvm::CmpInst::ICMP_ULE;
    if (predicate == ">")
        return is_signed ? llvm::CmpInst::ICMP_SGT : llvm::CmpInst::ICMP_UGT;
    if (predicate == ">=")
        return is_signed ? llvm::CmpInst::ICMP_SGE : llvm::CmpInst::ICMP_UGE;
    return std::nullopt;
}

std::optional<llvm::CmpInst::Predicate> cy_ir_ordered_fcmp_predicate(const char *op)
{
    std::string predicate = has_text(op) ? op : "";
    if (predicate == "==")
        return llvm::CmpInst::FCMP_OEQ;
    if (predicate == "!=")
        return llvm::CmpInst::FCMP_ONE;
    if (predicate == "<")
        return llvm::CmpInst::FCMP_OLT;
    if (predicate == "<=")
        return llvm::CmpInst::FCMP_OLE;
    if (predicate == ">")
        return llvm::CmpInst::FCMP_OGT;
    if (predicate == ">=")
        return llvm::CmpInst::FCMP_OGE;
    return std::nullopt;
}

lljit_cy_ir_value_t *build_cy_ir_binary_instruction(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    CyIRBinaryOp operation,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!lhs || lhs->context != builder->context || !lhs->value)
    {
        set_error(error, "left operand is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!rhs || rhs->context != builder->context || !rhs->value)
    {
        set_error(error, "right operand is null or belongs to a different Cy IR context");
        return nullptr;
    }

    llvm::Value *instruction = nullptr;
    const llvm::Twine instruction_name(has_text(name) ? name : "");
    switch (operation)
    {
    case CyIRBinaryOp::Add:
        instruction = builder->builder->CreateAdd(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::Sub:
        instruction = builder->builder->CreateSub(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::Mul:
        instruction = builder->builder->CreateMul(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::FAdd:
        instruction = builder->builder->CreateFAdd(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::FSub:
        instruction = builder->builder->CreateFSub(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::FMul:
        instruction = builder->builder->CreateFMul(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::FDiv:
        instruction = builder->builder->CreateFDiv(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::SDiv:
        instruction = builder->builder->CreateSDiv(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::UDiv:
        instruction = builder->builder->CreateUDiv(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::SRem:
        instruction = builder->builder->CreateSRem(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::URem:
        instruction = builder->builder->CreateURem(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::And:
        instruction = builder->builder->CreateAnd(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::Or:
        instruction = builder->builder->CreateOr(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::Xor:
        instruction = builder->builder->CreateXor(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::Shl:
        instruction = builder->builder->CreateShl(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::LShr:
        instruction = builder->builder->CreateLShr(lhs->value, rhs->value, instruction_name);
        break;
    case CyIRBinaryOp::AShr:
        instruction = builder->builder->CreateAShr(lhs->value, rhs->value, instruction_name);
        break;
    }
    return new lljit_cy_ir_value{builder->context, instruction};
}

lljit_cy_ir_value_t *build_cy_ir_not_instruction(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!value || value->context != builder->context || !value->value)
    {
        set_error(error, "not operand is null or belongs to a different Cy IR context");
        return nullptr;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateNot(value->value, has_text(name) ? name : ""),
    };
}

lljit_cy_ir_value_t *build_cy_ir_cast_instruction(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    CyIRCastOp operation,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!value || value->context != builder->context || !value->value)
    {
        set_error(error, "cast value is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!target_type || target_type->context != builder->context || !target_type->type)
    {
        set_error(error, "cast target type is null or belongs to a different Cy IR context");
        return nullptr;
    }

    llvm::Value *instruction = nullptr;
    const llvm::Twine instruction_name(has_text(name) ? name : "");
    llvm::Type *pointee_type = nullptr;
    llvm::FunctionType *function_type = nullptr;
    switch (operation)
    {
    case CyIRCastOp::IntToPtr:
        instruction = builder->builder->CreateIntToPtr(value->value, target_type->type, instruction_name);
        pointee_type = target_type->pointee_type;
        function_type = target_type->function_type;
        break;
    case CyIRCastOp::PtrToInt:
        instruction = builder->builder->CreatePtrToInt(value->value, target_type->type, instruction_name);
        break;
    case CyIRCastOp::ZExt:
        instruction = builder->builder->CreateZExt(value->value, target_type->type, instruction_name);
        break;
    case CyIRCastOp::SExt:
        instruction = builder->builder->CreateSExt(value->value, target_type->type, instruction_name);
        break;
    case CyIRCastOp::Trunc:
        instruction = builder->builder->CreateTrunc(value->value, target_type->type, instruction_name);
        break;
    case CyIRCastOp::SIToFP:
        instruction = builder->builder->CreateSIToFP(value->value, target_type->type, instruction_name);
        break;
    case CyIRCastOp::UIToFP:
        instruction = builder->builder->CreateUIToFP(value->value, target_type->type, instruction_name);
        break;
    case CyIRCastOp::FPTrunc:
        instruction = builder->builder->CreateFPTrunc(value->value, target_type->type, instruction_name);
        break;
    case CyIRCastOp::FPExt:
        instruction = builder->builder->CreateFPExt(value->value, target_type->type, instruction_name);
        break;
    }
    return new lljit_cy_ir_value{builder->context, instruction, pointee_type, function_type};
}

llvm::Type *infer_cy_ir_load_type(llvm::Value *ptr)
{
    if (auto *alloca_inst = llvm::dyn_cast<llvm::AllocaInst>(ptr))
        return alloca_inst->getAllocatedType();
    if (auto *global = llvm::dyn_cast<llvm::GlobalVariable>(ptr))
        return global->getValueType();
    return nullptr;
}

llvm::Type *infer_cy_ir_load_type(lljit_cy_ir_value_t *ptr)
{
    if (!ptr || !ptr->value)
        return nullptr;
    if (ptr->pointee_type)
        return ptr->pointee_type;
    return infer_cy_ir_load_type(ptr->value);
}

} // namespace

extern "C" {

lljit_result_string_t lljit_optimize_ir(
    const char *module_name,
    const char *ir,
    int opt_level)
{
    if (!ir)
        return {0, nullptr, make_lljit_error_ptr("LLVM IR input is null")};
    if (opt_level < 0 || opt_level > 3)
        return {0, nullptr, make_lljit_error_ptr("optimization level must be between 0 and 3")};
    if (opt_level == 0)
        return {1, copy_c_string(std::string(ir)), nullptr};

    lljit_error_t *init_error = nullptr;
    if (!ensure_native_target(&init_error))
        return {0, nullptr, init_error};

    llvm::LLVMContext context;
    auto expected_module = parse_text_ir_module(context, module_name, llvm::StringRef(ir));
    if (!expected_module)
        return {0, nullptr, make_lljit_error_ptr(expected_module.takeError())};
    std::unique_ptr<llvm::Module> module = std::move(*expected_module);

    auto expected_target_machine = create_target_machine_for_module(*module);
    if (!expected_target_machine)
        return {0, nullptr, make_lljit_error_ptr(expected_target_machine.takeError())};

    if (auto verify_error = verify_module_error(*module))
        return {0, nullptr, make_lljit_error_ptr(std::move(verify_error))};

    if (auto optimize_error = optimize_module_with_pass_builder(*module, **expected_target_machine, opt_level))
        return {0, nullptr, make_lljit_error_ptr(std::move(optimize_error))};

    if (auto verify_error = verify_module_error(*module))
        return {0, nullptr, make_lljit_error_ptr(std::move(verify_error))};

    return {1, copy_c_string(module_to_string(*module)), nullptr};
}

lljit_result_string_t lljit_verify_ir(
    const char *module_name,
    const char *ir)
{
    if (!ir)
        return {0, nullptr, make_lljit_error_ptr("LLVM IR input is null")};

    llvm::LLVMContext context;
    auto expected_module = parse_text_ir_module(context, module_name, llvm::StringRef(ir));
    if (!expected_module)
        return {0, nullptr, make_lljit_error_ptr(expected_module.takeError())};
    std::unique_ptr<llvm::Module> module = std::move(*expected_module);

    if (auto verify_error = verify_module_error(*module))
        return {0, nullptr, make_lljit_error_ptr(std::move(verify_error))};

    return {1, copy_c_string(module_to_string(*module)), nullptr};
}

lljit_result_string_t lljit_link_ir_modules(
    const char *module_name,
    const char **irs,
    uint64_t module_count,
    int opt_level)
{
    if (opt_level < 0 || opt_level > 3)
        return {0, nullptr, make_lljit_error_ptr("optimization level must be between 0 and 3")};
    if (!irs || module_count == 0)
        return {0, nullptr, make_lljit_error_ptr("IR module list is empty or incomplete")};
    for (uint64_t index = 0; index < module_count; ++index)
    {
        if (!irs[index])
            return {0, nullptr, make_lljit_error_ptr("IR module list contains a null entry")};
    }

    lljit_error_t *init_error = nullptr;
    if (!ensure_native_target(&init_error))
        return {0, nullptr, init_error};

    llvm::LLVMContext context;
    auto expected_main = parse_text_ir_module(context, module_name, llvm::StringRef(irs[0]));
    if (!expected_main)
        return {0, nullptr, make_lljit_error_ptr(expected_main.takeError())};
    std::unique_ptr<llvm::Module> linked_module = std::move(*expected_main);

    auto expected_target_machine = create_target_machine_for_module(*linked_module);
    if (!expected_target_machine)
        return {0, nullptr, make_lljit_error_ptr(expected_target_machine.takeError())};

    if (auto verify_error = verify_module_error(*linked_module))
        return {0, nullptr, make_lljit_error_ptr(std::move(verify_error))};

    for (uint64_t index = 1; index < module_count; ++index)
    {
        std::string source_name = std::string(has_text(module_name) ? module_name : "<lljit-link>") +
                                  "#module" + std::to_string(index);
        auto expected_source = parse_text_ir_module(context, source_name.c_str(), llvm::StringRef(irs[index]));
        if (!expected_source)
            return {0, nullptr, make_lljit_error_ptr(expected_source.takeError())};
        std::unique_ptr<llvm::Module> source = std::move(*expected_source);
        source->setTargetTriple(linked_module->getTargetTriple());
        source->setDataLayout(linked_module->getDataLayout());
        if (auto verify_error = verify_module_error(*source))
            return {0, nullptr, make_lljit_error_ptr(std::move(verify_error))};
        if (llvm::Linker::linkModules(*linked_module, std::move(source)))
        {
            return {
                0,
                nullptr,
                make_lljit_error_ptr("failed to link LLVM IR module at index " + std::to_string(index)),
            };
        }
    }

    if (auto verify_error = verify_module_error(*linked_module))
        return {0, nullptr, make_lljit_error_ptr(std::move(verify_error))};

    if (auto optimize_error = optimize_module_with_pass_builder(*linked_module, **expected_target_machine, opt_level))
        return {0, nullptr, make_lljit_error_ptr(std::move(optimize_error))};

    if (auto verify_error = verify_module_error(*linked_module))
        return {0, nullptr, make_lljit_error_ptr(std::move(verify_error))};

    return {1, copy_c_string(module_to_string(*linked_module)), nullptr};
}

lljit_result_bytes_t lljit_emit_object(
    const char *module_name,
    const char *ir,
    int opt_level)
{
    if (!ir)
        return {0, nullptr, 0, make_lljit_error_ptr("LLVM IR input is null")};
    if (opt_level < 0 || opt_level > 3)
        return {0, nullptr, 0, make_lljit_error_ptr("optimization level must be between 0 and 3")};

    lljit_error_t *init_error = nullptr;
    if (!ensure_native_target(&init_error))
        return {0, nullptr, 0, init_error};

    llvm::LLVMContext context;
    auto expected_module = parse_text_ir_module(context, module_name, llvm::StringRef(ir));
    if (!expected_module)
        return {0, nullptr, 0, make_lljit_error_ptr(expected_module.takeError())};
    std::unique_ptr<llvm::Module> module = std::move(*expected_module);

    auto expected_target_machine = create_target_machine_for_module(*module, opt_level, true);
    if (!expected_target_machine)
        return {0, nullptr, 0, make_lljit_error_ptr(expected_target_machine.takeError())};

    if (auto verify_error = verify_module_error(*module))
        return {0, nullptr, 0, make_lljit_error_ptr(std::move(verify_error))};

    llvm::SmallVector<char, 0> object_buffer;
    llvm::raw_svector_ostream object_stream(object_buffer);
    llvm::legacy::PassManager pass_manager;
    if ((*expected_target_machine)->addPassesToEmitFile(
            pass_manager,
            object_stream,
            nullptr,
            llvm::CodeGenFileType::ObjectFile))
    {
        return {
            0,
            nullptr,
            0,
            make_lljit_error_ptr("target machine cannot emit object files for this target"),
        };
    }
    pass_manager.run(*module);
    llvm::StringRef object_data(object_buffer.data(), object_buffer.size());
    return {1, copy_bytes(object_data), object_data.size(), nullptr};
}

lljit_result_string_t lljit_cy_ir_builder_probe(void)
{
    try
    {
        llvm::LLVMContext context;
        auto module = std::make_unique<llvm::Module>("cy_ir_builder_probe", context);
        module->setTargetTriple(llvm::Triple(llvm::sys::getDefaultTargetTriple()));

        llvm::IRBuilder<> builder(context);
        llvm::Type *i64_type = builder.getInt64Ty();
        llvm::FunctionType *main_type = llvm::FunctionType::get(i64_type, false);
        llvm::Function *main_function = llvm::Function::Create(
            main_type,
            llvm::Function::ExternalLinkage,
            "main",
            module.get());
        llvm::BasicBlock *entry_block = llvm::BasicBlock::Create(context, "entry", main_function);
        builder.SetInsertPoint(entry_block);
        builder.CreateRet(builder.getInt64(42));

        if (auto verify_error = verify_module_error(*module))
            return {0, nullptr, make_lljit_error_ptr(std::move(verify_error))};

        return {1, copy_c_string(module_to_string(*module)), nullptr};
    }
    catch (const std::exception &exc)
    {
        return {0, nullptr, make_lljit_error_ptr(std::string("native IRBuilder probe failed: ") + exc.what())};
    }
    catch (...)
    {
        return {0, nullptr, make_lljit_error_ptr("native IRBuilder probe failed with an unknown exception")};
    }
}

lljit_cy_ir_context_t *lljit_cy_ir_context_create(void)
{
    return new lljit_cy_ir_context;
}

void lljit_cy_ir_context_destroy(lljit_cy_ir_context_t *context)
{
    if (!context)
        return;
    context->closed = true;
    delete context;
}

void lljit_cy_ir_type_destroy(lljit_cy_ir_type_t *type)
{
    delete type;
}

int lljit_cy_ir_type_is_int(lljit_cy_ir_type_t *type)
{
    return type && type->type && llvm::isa<llvm::IntegerType>(type->type) ? 1 : 0;
}

int lljit_cy_ir_type_is_float(lljit_cy_ir_type_t *type)
{
    return type && type->type && type->type->isFloatTy() ? 1 : 0;
}

int lljit_cy_ir_type_is_double(lljit_cy_ir_type_t *type)
{
    return type && type->type && type->type->isDoubleTy() ? 1 : 0;
}

int lljit_cy_ir_type_is_pointer(lljit_cy_ir_type_t *type)
{
    return type && type->type && type->type->isPointerTy() ? 1 : 0;
}

int lljit_cy_ir_type_is_array(lljit_cy_ir_type_t *type)
{
    return type && type->type && llvm::isa<llvm::ArrayType>(type->type) ? 1 : 0;
}

int lljit_cy_ir_type_is_literal_struct(lljit_cy_ir_type_t *type)
{
    auto *struct_type = type && type->type ? llvm::dyn_cast<llvm::StructType>(type->type) : nullptr;
    return struct_type && struct_type->isLiteral() ? 1 : 0;
}

int lljit_cy_ir_type_is_void(lljit_cy_ir_type_t *type)
{
    return type && type->type && type->type->isVoidTy() ? 1 : 0;
}

int lljit_cy_ir_type_is_function(lljit_cy_ir_type_t *type)
{
    return type && (type->function_type || (type->type && llvm::isa<llvm::FunctionType>(type->type))) ? 1 : 0;
}

lljit_result_u64_t lljit_cy_ir_type_int_width(lljit_cy_ir_type_t *type)
{
    if (!type || !type->type || !type->context || type->context->closed)
        return {0, 0, make_lljit_error_ptr("Cy IR type is null or closed")};
    auto *integer_type = llvm::dyn_cast<llvm::IntegerType>(type->type);
    if (!integer_type)
        return {0, 0, make_lljit_error_ptr("Cy IR type is not an integer type")};
    return {1, integer_type->getBitWidth(), nullptr};
}

lljit_cy_ir_type_t *lljit_cy_ir_type_pointee_type(
    lljit_cy_ir_type_t *type,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!type || !type->type || !type->context || type->context->closed)
    {
        set_error(error, "Cy IR type is null or closed");
        return nullptr;
    }
    if (!type->pointee_type)
    {
        set_error(error, "Cy IR type does not carry pointee metadata");
        return nullptr;
    }
    auto *native_function_type = llvm::dyn_cast<llvm::FunctionType>(type->pointee_type);
    return new lljit_cy_ir_type{
        type->context,
        type->pointee_type,
        nullptr,
        native_function_type,
    };
}

void lljit_cy_ir_value_destroy(lljit_cy_ir_value_t *value)
{
    delete value;
}

int lljit_cy_ir_value_is_function(lljit_cy_ir_value_t *value)
{
    return value && value->value && llvm::isa<llvm::Function>(value->value) ? 1 : 0;
}

int lljit_cy_ir_value_is_global_variable(lljit_cy_ir_value_t *value)
{
    return value && value->value && llvm::isa<llvm::GlobalVariable>(value->value) ? 1 : 0;
}

lljit_cy_ir_type_t *lljit_cy_ir_value_type(
    lljit_cy_ir_value_t *value,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!value || !value->value || !value->context || value->context->closed)
    {
        set_error(error, "Cy IR value is null or closed");
        return nullptr;
    }
    llvm::Type *native_type = value->value->getType();
    auto *native_function_type = llvm::dyn_cast<llvm::FunctionType>(native_type);
    return new lljit_cy_ir_type{
        value->context,
        native_type,
        value->pointee_type,
        value->function_type ? value->function_type : native_function_type,
    };
}

void lljit_cy_ir_module_destroy(lljit_cy_ir_module_t *module)
{
    delete module;
}

void lljit_cy_ir_block_destroy(lljit_cy_ir_block_t *block)
{
    delete block;
}

void lljit_cy_ir_builder_destroy(lljit_cy_ir_builder_t *builder)
{
    delete builder;
}

lljit_cy_ir_type_t *lljit_cy_ir_int_type(
    lljit_cy_ir_context_t *context,
    uint32_t bits,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    if (bits == 0)
    {
        set_error(error, "integer type bit width must be greater than zero");
        return nullptr;
    }
    return new lljit_cy_ir_type{context, llvm::IntegerType::get(context->context, bits)};
}

lljit_cy_ir_type_t *lljit_cy_ir_float_type(
    lljit_cy_ir_context_t *context,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    return new lljit_cy_ir_type{context, llvm::Type::getFloatTy(context->context)};
}

lljit_cy_ir_type_t *lljit_cy_ir_double_type(
    lljit_cy_ir_context_t *context,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    return new lljit_cy_ir_type{context, llvm::Type::getDoubleTy(context->context)};
}

lljit_cy_ir_type_t *lljit_cy_ir_pointer_type(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *pointee_type,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    if (pointee_type && pointee_type->context != context)
    {
        set_error(error, "pointer pointee type belongs to a different Cy IR context");
        return nullptr;
    }
    llvm::Type *native_pointee_type = pointee_type ? pointee_type->type : nullptr;
    auto *native_function_type = native_pointee_type ? llvm::dyn_cast<llvm::FunctionType>(native_pointee_type) : nullptr;
    return new lljit_cy_ir_type{
        context,
        llvm::PointerType::get(context->context, 0),
        native_pointee_type,
        native_function_type,
    };
}

lljit_cy_ir_type_t *lljit_cy_ir_array_type(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *element_type,
    uint64_t count,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    if (!element_type || element_type->context != context || !element_type->type)
    {
        set_error(error, "array element type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    return new lljit_cy_ir_type{context, llvm::ArrayType::get(element_type->type, count)};
}

lljit_cy_ir_type_t *lljit_cy_ir_literal_struct_type(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t **element_types,
    uint64_t element_count,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    std::vector<llvm::Type *> native_element_types;
    native_element_types.reserve(static_cast<size_t>(element_count));
    for (uint64_t index = 0; index < element_count; ++index)
    {
        lljit_cy_ir_type_t *element_type = element_types ? element_types[index] : nullptr;
        if (!element_type || element_type->context != context || !element_type->type)
        {
            set_error(error, "struct element type is null or belongs to a different Cy IR context");
            return nullptr;
        }
        native_element_types.push_back(element_type->type);
    }
    return new lljit_cy_ir_type{context, llvm::StructType::get(context->context, native_element_types)};
}

lljit_cy_ir_type_t *lljit_cy_ir_void_type(
    lljit_cy_ir_context_t *context,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    return new lljit_cy_ir_type{context, llvm::Type::getVoidTy(context->context)};
}

lljit_cy_ir_type_t *lljit_cy_ir_function_type(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *return_type,
    lljit_cy_ir_type_t **arg_types,
    uint64_t arg_count,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    if (!return_type || return_type->context != context || !return_type->type)
    {
        set_error(error, "function return type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    std::vector<llvm::Type *> native_arg_types;
    native_arg_types.reserve(static_cast<size_t>(arg_count));
    for (uint64_t index = 0; index < arg_count; ++index)
    {
        lljit_cy_ir_type_t *arg_type = arg_types ? arg_types[index] : nullptr;
        if (!arg_type || arg_type->context != context || !arg_type->type)
        {
            set_error(error, "function argument type is null or belongs to a different Cy IR context");
            return nullptr;
        }
        native_arg_types.push_back(arg_type->type);
    }
    llvm::FunctionType *native_function_type = llvm::FunctionType::get(return_type->type, native_arg_types, false);
    return new lljit_cy_ir_type{
        context,
        native_function_type,
        nullptr,
        native_function_type,
    };
}

lljit_result_u64_t lljit_cy_ir_function_type_arg_count(
    lljit_cy_ir_type_t *function_type)
{
    if (!function_type || !function_type->context || function_type->context->closed || !function_type->type)
        return {0, 0, make_lljit_error_ptr("function type is null or closed")};
    auto *native_function_type = llvm::dyn_cast<llvm::FunctionType>(function_type->type);
    if (!native_function_type)
        return {0, 0, make_lljit_error_ptr("type handle does not contain an LLVM FunctionType")};
    return {1, native_function_type->getNumParams(), nullptr};
}

lljit_cy_ir_type_t *lljit_cy_ir_function_type_arg_type(
    lljit_cy_ir_type_t *function_type,
    uint64_t index,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!function_type || !function_type->context || function_type->context->closed || !function_type->type)
    {
        set_error(error, "function type is null or closed");
        return nullptr;
    }
    auto *native_function_type = llvm::dyn_cast<llvm::FunctionType>(function_type->type);
    if (!native_function_type)
    {
        set_error(error, "type handle does not contain an LLVM FunctionType");
        return nullptr;
    }
    if (index >= native_function_type->getNumParams())
    {
        set_error(error, "function type argument index is out of range");
        return nullptr;
    }
    return new lljit_cy_ir_type{function_type->context, native_function_type->getParamType(index)};
}

lljit_cy_ir_type_t *lljit_cy_ir_function_type_return_type(
    lljit_cy_ir_type_t *function_type,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!function_type || !function_type->context || function_type->context->closed || !function_type->type)
    {
        set_error(error, "function type is null or closed");
        return nullptr;
    }
    auto *native_function_type = llvm::dyn_cast<llvm::FunctionType>(function_type->type);
    if (!native_function_type)
    {
        set_error(error, "type handle does not contain an LLVM FunctionType");
        return nullptr;
    }
    return new lljit_cy_ir_type{function_type->context, native_function_type->getReturnType()};
}

lljit_cy_ir_module_t *lljit_cy_ir_module_create(
    lljit_cy_ir_context_t *context,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    auto module = std::make_unique<llvm::Module>(has_text(name) ? name : "<cy-module>", context->context);
    llvm::Module *module_ptr = module.get();
    context->modules.push_back(std::move(module));
    return new lljit_cy_ir_module{context, module_ptr};
}

int lljit_cy_ir_module_set_triple(
    lljit_cy_ir_module_t *module,
    const char *triple,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!module || !module->module || !module->context || module->context->closed)
    {
        set_error(error, "Cy IR module is null or closed");
        return 0;
    }
    module->module->setTargetTriple(llvm::Triple(has_text(triple) ? triple : llvm::sys::getDefaultTargetTriple()));
    return 1;
}

lljit_result_string_t lljit_cy_ir_module_ir(lljit_cy_ir_module_t *module)
{
    if (!module || !module->module || !module->context || module->context->closed)
        return {0, nullptr, make_lljit_error_ptr("Cy IR module is null or closed")};
    if (auto verify_error = verify_module_error(*module->module))
        return {0, nullptr, make_lljit_error_ptr(std::move(verify_error))};
    return {1, copy_c_string(module_to_string(*module->module)), nullptr};
}

lljit_cy_ir_value_t *lljit_cy_ir_module_find_global(
    lljit_cy_ir_module_t *module,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!module || !module->module || !module->context || module->context->closed)
    {
        set_error(error, "Cy IR module is null or closed");
        return nullptr;
    }
    if (!has_text(name))
    {
        set_error(error, "global name is empty");
        return nullptr;
    }
    llvm::Value *value = module->module->getNamedValue(name);
    if (!value)
        return nullptr;
    return new lljit_cy_ir_value{module->context, value};
}

lljit_cy_ir_value_t *lljit_cy_ir_module_get_global(
    lljit_cy_ir_module_t *module,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    lljit_error_t *find_error = nullptr;
    lljit_cy_ir_value_t *value = lljit_cy_ir_module_find_global(module, name, &find_error);
    if (find_error)
    {
        if (error)
            *error = find_error;
        else
            lljit_error_destroy(find_error);
        return nullptr;
    }
    if (!value)
    {
        set_error(error, "required global not found: " + std::string(has_text(name) ? name : "<empty>"));
        return nullptr;
    }
    return value;
}

lljit_cy_ir_value_t *lljit_cy_ir_const_int(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *type,
    int64_t value,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    if (!type || type->context != context || !type->type)
    {
        set_error(error, "constant type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    auto *integer_type = llvm::dyn_cast<llvm::IntegerType>(type->type);
    if (!integer_type)
    {
        set_error(error, "minimal native producer currently supports integer constants only");
        return nullptr;
    }
    return new lljit_cy_ir_value{context, llvm::ConstantInt::get(integer_type, value, true)};
}

lljit_cy_ir_value_t *lljit_cy_ir_const_null(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *type,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    if (!type || type->context != context || !type->type)
    {
        set_error(error, "constant type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!type->type->isFirstClassType())
    {
        set_error(error, "null constants require a first-class LLVM type");
        return nullptr;
    }
    return new lljit_cy_ir_value{context, llvm::Constant::getNullValue(type->type)};
}

lljit_cy_ir_value_t *lljit_cy_ir_const_float(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *type,
    double value,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    if (!type || type->context != context || !type->type)
    {
        set_error(error, "constant type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!type->type->isFloatingPointTy())
    {
        set_error(error, "floating constants require an LLVM floating-point type");
        return nullptr;
    }
    return new lljit_cy_ir_value{context, llvm::ConstantFP::get(type->type, value)};
}

lljit_cy_ir_value_t *lljit_cy_ir_const_bytes(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *type,
    const char *data,
    uint64_t size,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    if (!type || type->context != context || !type->type)
    {
        set_error(error, "byte constant type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!data && size > 0)
    {
        set_error(error, "byte constant data is null");
        return nullptr;
    }
    auto *array_type = llvm::dyn_cast<llvm::ArrayType>(type->type);
    if (!array_type || !array_type->getElementType()->isIntegerTy(8) || array_type->getNumElements() != size)
    {
        set_error(error, "byte constants require an LLVM [N x i8] array type with matching length");
        return nullptr;
    }
    auto bytes = llvm::ArrayRef(reinterpret_cast<const uint8_t *>(data), static_cast<size_t>(size));
    return new lljit_cy_ir_value{context, llvm::ConstantDataArray::get(context->context, bytes)};
}

lljit_cy_ir_value_t *lljit_cy_ir_const_aggregate(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *type,
    lljit_cy_ir_value_t **values,
    uint64_t value_count,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!context || context->closed)
    {
        set_error(error, "Cy IR context is null or closed");
        return nullptr;
    }
    if (!type || type->context != context || !type->type)
    {
        set_error(error, "aggregate constant type is null or belongs to a different Cy IR context");
        return nullptr;
    }

    std::vector<llvm::Constant *> constants;
    constants.reserve(static_cast<size_t>(value_count));
    for (uint64_t index = 0; index < value_count; ++index)
    {
        lljit_cy_ir_value_t *value = values ? values[index] : nullptr;
        if (!value || value->context != context || !value->value)
        {
            set_error(error, "aggregate constant element is null or belongs to a different Cy IR context");
            return nullptr;
        }
        auto *constant = llvm::dyn_cast<llvm::Constant>(value->value);
        if (!constant)
        {
            set_error(error, "aggregate constant elements must be LLVM constants");
            return nullptr;
        }
        constants.push_back(constant);
    }

    if (auto *array_type = llvm::dyn_cast<llvm::ArrayType>(type->type))
    {
        if (array_type->getNumElements() != value_count)
        {
            set_error(error, "array constant element count does not match array type");
            return nullptr;
        }
        return new lljit_cy_ir_value{context, llvm::ConstantArray::get(array_type, constants)};
    }
    if (auto *struct_type = llvm::dyn_cast<llvm::StructType>(type->type))
    {
        if (struct_type->getNumElements() != value_count)
        {
            set_error(error, "struct constant element count does not match struct type");
            return nullptr;
        }
        return new lljit_cy_ir_value{context, llvm::ConstantStruct::get(struct_type, constants)};
    }

    set_error(error, "aggregate constants require an LLVM array or struct type");
    return nullptr;
}

lljit_cy_ir_value_t *lljit_cy_ir_const_bitcast(
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!value || !value->context || value->context->closed || !value->value)
    {
        set_error(error, "constant bitcast value is null or belongs to a closed Cy IR context");
        return nullptr;
    }
    if (!target_type || target_type->context != value->context || !target_type->type)
    {
        set_error(error, "constant bitcast target type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    auto *constant = llvm::dyn_cast<llvm::Constant>(value->value);
    if (!constant)
    {
        set_error(error, "constant bitcast requires an LLVM constant value");
        return nullptr;
    }

    llvm::Type *pointee_type = nullptr;
    llvm::FunctionType *function_type = nullptr;
    if (target_type->type->isPointerTy())
    {
        pointee_type = target_type->pointee_type ? target_type->pointee_type : infer_cy_ir_load_type(value);
        function_type = target_type->function_type;
    }
    return new lljit_cy_ir_value{
        value->context,
        llvm::ConstantExpr::getBitCast(constant, target_type->type),
        pointee_type,
        function_type,
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_const_gep(
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_value_t **indices,
    uint64_t index_count,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!value || !value->context || value->context->closed || !value->value)
    {
        set_error(error, "constant GEP base value is null or belongs to a closed Cy IR context");
        return nullptr;
    }
    auto *base_constant = llvm::dyn_cast<llvm::Constant>(value->value);
    if (!base_constant)
    {
        set_error(error, "constant GEP requires an LLVM constant base value");
        return nullptr;
    }
    llvm::Type *pointee_type = value->pointee_type ? value->pointee_type : infer_cy_ir_load_type(value);
    if (!pointee_type)
    {
        set_error(error, "constant GEP requires a value with known pointee type");
        return nullptr;
    }

    std::vector<llvm::Constant *> native_indices;
    native_indices.reserve(static_cast<size_t>(index_count));
    std::vector<llvm::Value *> index_values;
    index_values.reserve(static_cast<size_t>(index_count));
    for (uint64_t index = 0; index < index_count; ++index)
    {
        lljit_cy_ir_value_t *index_value = indices ? indices[index] : nullptr;
        if (!index_value || index_value->context != value->context || !index_value->value)
        {
            set_error(error, "constant GEP index is null or belongs to a different Cy IR context");
            return nullptr;
        }
        auto *index_constant = llvm::dyn_cast<llvm::Constant>(index_value->value);
        if (!index_constant)
        {
            set_error(error, "constant GEP indices must be LLVM constants");
            return nullptr;
        }
        native_indices.push_back(index_constant);
        index_values.push_back(index_constant);
    }

    llvm::Type *result_pointee_type = nullptr;
    if (llvm::Type *indexed_type = llvm::GetElementPtrInst::getIndexedType(pointee_type, index_values))
        result_pointee_type = indexed_type;
    return new lljit_cy_ir_value{
        value->context,
        llvm::ConstantExpr::getGetElementPtr(pointee_type, base_constant, native_indices),
        result_pointee_type,
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_function_create(
    lljit_cy_ir_module_t *module,
    lljit_cy_ir_type_t *function_type,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!module || !module->module || !module->context || module->context->closed)
    {
        set_error(error, "Cy IR module is null or closed");
        return nullptr;
    }
    if (!function_type || function_type->context != module->context || !function_type->type)
    {
        set_error(error, "function type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    auto *native_function_type = llvm::dyn_cast<llvm::FunctionType>(function_type->type);
    if (!native_function_type)
    {
        set_error(error, "function type handle does not contain an LLVM FunctionType");
        return nullptr;
    }
    llvm::Function *function = llvm::Function::Create(
        native_function_type,
        llvm::Function::ExternalLinkage,
        has_text(name) ? name : "",
        module->module);
    return new lljit_cy_ir_value{module->context, function, nullptr, native_function_type};
}

lljit_result_u64_t lljit_cy_ir_function_arg_count(
    lljit_cy_ir_value_t *function)
{
    if (!function || !function->value || !function->context || function->context->closed)
        return {0, 0, make_lljit_error_ptr("Cy IR function value is null or closed")};
    auto *native_function = llvm::dyn_cast<llvm::Function>(function->value);
    if (!native_function)
        return {0, 0, make_lljit_error_ptr("value handle does not contain an LLVM Function")};
    return {1, native_function->arg_size(), nullptr};
}

lljit_cy_ir_value_t *lljit_cy_ir_function_arg(
    lljit_cy_ir_value_t *function,
    uint64_t index,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!function || !function->value || !function->context || function->context->closed)
    {
        set_error(error, "Cy IR function value is null or closed");
        return nullptr;
    }
    auto *native_function = llvm::dyn_cast<llvm::Function>(function->value);
    if (!native_function)
    {
        set_error(error, "value handle does not contain an LLVM Function");
        return nullptr;
    }
    if (index >= native_function->arg_size())
    {
        set_error(error, "function argument index is out of range");
        return nullptr;
    }
    auto iterator = native_function->arg_begin();
    std::advance(iterator, static_cast<long>(index));
    return new lljit_cy_ir_value{function->context, &*iterator};
}

lljit_cy_ir_type_t *lljit_cy_ir_function_arg_type(
    lljit_cy_ir_value_t *function,
    uint64_t index,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!function || !function->value || !function->context || function->context->closed)
    {
        set_error(error, "Cy IR function value is null or closed");
        return nullptr;
    }
    auto *native_function = llvm::dyn_cast<llvm::Function>(function->value);
    if (!native_function)
    {
        set_error(error, "value handle does not contain an LLVM Function");
        return nullptr;
    }
    if (index >= native_function->getFunctionType()->getNumParams())
    {
        set_error(error, "function argument type index is out of range");
        return nullptr;
    }
    return new lljit_cy_ir_type{function->context, native_function->getFunctionType()->getParamType(index)};
}

lljit_cy_ir_type_t *lljit_cy_ir_function_return_type(
    lljit_cy_ir_value_t *function,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!function || !function->value || !function->context || function->context->closed)
    {
        set_error(error, "Cy IR function value is null or closed");
        return nullptr;
    }
    auto *native_function = llvm::dyn_cast<llvm::Function>(function->value);
    if (!native_function)
    {
        set_error(error, "value handle does not contain an LLVM Function");
        return nullptr;
    }
    return new lljit_cy_ir_type{function->context, native_function->getFunctionType()->getReturnType()};
}

lljit_cy_ir_value_t *lljit_cy_ir_global_variable_create(
    lljit_cy_ir_module_t *module,
    lljit_cy_ir_type_t *type,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!module || !module->module || !module->context || module->context->closed)
    {
        set_error(error, "Cy IR module is null or closed");
        return nullptr;
    }
    if (!type || type->context != module->context || !type->type)
    {
        set_error(error, "global variable type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    auto *global = new llvm::GlobalVariable(
        *module->module,
        type->type,
        false,
        llvm::GlobalValue::ExternalLinkage,
        nullptr,
        has_text(name) ? name : "");
    return new lljit_cy_ir_value{module->context, global, type->type};
}

int lljit_cy_ir_value_set_linkage(
    lljit_cy_ir_value_t *value,
    const char *linkage,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!value || !value->value || !value->context || value->context->closed)
    {
        set_error(error, "Cy IR value is null or closed");
        return 0;
    }
    auto *global_value = llvm::dyn_cast<llvm::GlobalValue>(value->value);
    if (!global_value)
    {
        set_error(error, "value handle does not contain an LLVM GlobalValue");
        return 0;
    }
    std::string linkage_name = has_text(linkage) ? linkage : "";
    if (linkage_name == "external")
        global_value->setLinkage(llvm::GlobalValue::ExternalLinkage);
    else if (linkage_name == "internal")
        global_value->setLinkage(llvm::GlobalValue::InternalLinkage);
    else if (linkage_name == "private")
        global_value->setLinkage(llvm::GlobalValue::PrivateLinkage);
    else
    {
        set_error(error, "unsupported linkage for native Cy IR producer: " + linkage_name);
        return 0;
    }
    return 1;
}

int lljit_cy_ir_function_set_personality(
    lljit_cy_ir_value_t *function,
    lljit_cy_ir_value_t *personality,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!function || !function->value || !function->context || function->context->closed)
    {
        set_error(error, "Cy IR function value is null or closed");
        return 0;
    }
    if (!personality || !personality->value || personality->context != function->context)
    {
        set_error(error, "personality function is null or belongs to a different Cy IR context");
        return 0;
    }
    auto *native_function = llvm::dyn_cast<llvm::Function>(function->value);
    if (!native_function)
    {
        set_error(error, "value handle does not contain an LLVM Function");
        return 0;
    }
    auto *native_personality = llvm::dyn_cast<llvm::Function>(personality->value);
    if (!native_personality)
    {
        set_error(error, "personality handle does not contain an LLVM Function");
        return 0;
    }
    native_function->setPersonalityFn(native_personality);
    return 1;
}

int lljit_cy_ir_global_set_constant(
    lljit_cy_ir_value_t *global_value,
    int is_constant,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!global_value || !global_value->value || !global_value->context || global_value->context->closed)
    {
        set_error(error, "Cy IR global value is null or closed");
        return 0;
    }
    auto *global = llvm::dyn_cast<llvm::GlobalVariable>(global_value->value);
    if (!global)
    {
        set_error(error, "value handle does not contain an LLVM GlobalVariable");
        return 0;
    }
    global->setConstant(is_constant != 0);
    return 1;
}

int lljit_cy_ir_global_set_initializer(
    lljit_cy_ir_value_t *global_value,
    lljit_cy_ir_value_t *initializer,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!global_value || !global_value->value || !global_value->context || global_value->context->closed)
    {
        set_error(error, "Cy IR global value is null or closed");
        return 0;
    }
    if (!initializer || initializer->context != global_value->context || !initializer->value)
    {
        set_error(error, "initializer is null or belongs to a different Cy IR context");
        return 0;
    }
    auto *global = llvm::dyn_cast<llvm::GlobalVariable>(global_value->value);
    if (!global)
    {
        set_error(error, "value handle does not contain an LLVM GlobalVariable");
        return 0;
    }
    auto *constant = llvm::dyn_cast<llvm::Constant>(initializer->value);
    if (!constant)
    {
        set_error(error, "initializer handle does not contain an LLVM Constant");
        return 0;
    }
    global->setInitializer(constant);
    return 1;
}

lljit_cy_ir_block_t *lljit_cy_ir_append_basic_block(
    lljit_cy_ir_value_t *function,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!function || !function->value || !function->context || function->context->closed)
    {
        set_error(error, "Cy IR function value is null or closed");
        return nullptr;
    }
    auto *native_function = llvm::dyn_cast<llvm::Function>(function->value);
    if (!native_function)
    {
        set_error(error, "value handle does not contain an LLVM Function");
        return nullptr;
    }
    llvm::BasicBlock *block = llvm::BasicBlock::Create(
        function->context->context,
        has_text(name) ? name : "",
        native_function);
    return new lljit_cy_ir_block{function->context, block};
}

lljit_result_string_t lljit_cy_ir_block_name(lljit_cy_ir_block_t *block)
{
    if (!block || !block->block || !block->context || block->context->closed)
        return {0, nullptr, make_lljit_error_ptr("Cy IR block is null or closed")};
    return {1, copy_c_string(block->block->getName().str()), nullptr};
}

lljit_result_u64_t lljit_cy_ir_block_is_terminated(lljit_cy_ir_block_t *block)
{
    if (!block || !block->block || !block->context || block->context->closed)
        return {0, 0, make_lljit_error_ptr("Cy IR block is null or closed")};
    return {1, block->block->getTerminator() ? 1u : 0u, nullptr};
}

lljit_result_u64_t lljit_cy_ir_block_is_empty(lljit_cy_ir_block_t *block)
{
    if (!block || !block->block || !block->context || block->context->closed)
        return {0, 0, make_lljit_error_ptr("Cy IR block is null or closed")};
    return {1, block->block->empty() ? 1u : 0u, nullptr};
}

lljit_cy_ir_builder_t *lljit_cy_ir_builder_at(
    lljit_cy_ir_block_t *block,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!block || !block->block || !block->context || block->context->closed)
    {
        set_error(error, "Cy IR block is null or closed");
        return nullptr;
    }
    auto builder = std::make_unique<llvm::IRBuilder<>>(block->block);
    llvm::IRBuilder<> *builder_ptr = builder.get();
    block->context->builders.push_back(std::move(builder));
    return new lljit_cy_ir_builder{block->context, builder_ptr};
}

int lljit_cy_ir_builder_position_at_end(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_block_t *block,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return 0;
    }
    if (!block || block->context != builder->context || !block->block)
    {
        set_error(error, "target block is null or belongs to a different Cy IR context");
        return 0;
    }
    builder->builder->SetInsertPoint(block->block);
    return 1;
}

lljit_cy_ir_block_t *lljit_cy_ir_builder_current_block(
    lljit_cy_ir_builder_t *builder,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    llvm::BasicBlock *block = builder->builder->GetInsertBlock();
    if (!block)
    {
        set_error(error, "Cy IR builder has no current insertion block");
        return nullptr;
    }
    return new lljit_cy_ir_block{builder->context, block};
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_current_function(
    lljit_cy_ir_builder_t *builder,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    llvm::BasicBlock *block = builder->builder->GetInsertBlock();
    if (!block || !block->getParent())
    {
        set_error(error, "Cy IR builder current block has no parent function");
        return nullptr;
    }
    llvm::Function *function = block->getParent();
    return new lljit_cy_ir_value{builder->context, function, nullptr, function->getFunctionType()};
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_return(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!value || value->context != builder->context || !value->value)
    {
        set_error(error, "return value is null or belongs to a different Cy IR context");
        return nullptr;
    }
    return new lljit_cy_ir_value{builder->context, builder->builder->CreateRet(value->value)};
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_return_void(
    lljit_cy_ir_builder_t *builder,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    return new lljit_cy_ir_value{builder->context, builder->builder->CreateRetVoid()};
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_unreachable(
    lljit_cy_ir_builder_t *builder,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    return new lljit_cy_ir_value{builder->context, builder->builder->CreateUnreachable()};
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_branch(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_block_t *target_block,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!target_block || target_block->context != builder->context || !target_block->block)
    {
        set_error(error, "branch target block is null or belongs to a different Cy IR context");
        return nullptr;
    }
    return new lljit_cy_ir_value{builder->context, builder->builder->CreateBr(target_block->block)};
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_conditional_branch(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *condition,
    lljit_cy_ir_block_t *true_block,
    lljit_cy_ir_block_t *false_block,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!condition || condition->context != builder->context || !condition->value)
    {
        set_error(error, "conditional branch condition is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!true_block || true_block->context != builder->context || !true_block->block)
    {
        set_error(error, "conditional branch true block is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!false_block || false_block->context != builder->context || !false_block->block)
    {
        set_error(error, "conditional branch false block is null or belongs to a different Cy IR context");
        return nullptr;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateCondBr(condition->value, true_block->block, false_block->block),
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_switch(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_block_t *default_block,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!value || value->context != builder->context || !value->value)
    {
        set_error(error, "switch value is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!default_block || default_block->context != builder->context || !default_block->block)
    {
        set_error(error, "switch default block is null or belongs to a different Cy IR context");
        return nullptr;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateSwitch(value->value, default_block->block),
    };
}

int lljit_cy_ir_switch_add_case(
    lljit_cy_ir_value_t *switch_value,
    lljit_cy_ir_value_t *case_value,
    lljit_cy_ir_block_t *target_block,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!switch_value || !switch_value->value || !switch_value->context || switch_value->context->closed)
    {
        set_error(error, "switch value handle is null or closed");
        return 0;
    }
    if (!case_value || !case_value->value || case_value->context != switch_value->context)
    {
        set_error(error, "switch case value is null or belongs to a different Cy IR context");
        return 0;
    }
    if (!target_block || target_block->context != switch_value->context || !target_block->block)
    {
        set_error(error, "switch case target block is null or belongs to a different Cy IR context");
        return 0;
    }
    auto *native_switch = llvm::dyn_cast<llvm::SwitchInst>(switch_value->value);
    if (!native_switch)
    {
        set_error(error, "value handle does not contain an LLVM SwitchInst");
        return 0;
    }
    auto *native_case = llvm::dyn_cast<llvm::ConstantInt>(case_value->value);
    if (!native_case)
    {
        set_error(error, "switch case value handle does not contain an LLVM ConstantInt");
        return 0;
    }
    native_switch->addCase(native_case, target_block->block);
    return 1;
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_alloca(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_type_t *type,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!type || type->context != builder->context || !type->type)
    {
        set_error(error, "alloca type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateAlloca(type->type, nullptr, has_text(name) ? name : ""),
        type->type,
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_load(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *ptr,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!ptr || ptr->context != builder->context || !ptr->value)
    {
        set_error(error, "load pointer is null or belongs to a different Cy IR context");
        return nullptr;
    }
    llvm::Type *loaded_type = infer_cy_ir_load_type(ptr);
    if (!loaded_type)
    {
        set_error(error, "native Cy IR load currently supports alloca/global pointer values only");
        return nullptr;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateLoad(loaded_type, ptr->value, has_text(name) ? name : ""),
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_store(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_value_t *ptr,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!value || value->context != builder->context || !value->value)
    {
        set_error(error, "store value is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!ptr || ptr->context != builder->context || !ptr->value)
    {
        set_error(error, "store pointer is null or belongs to a different Cy IR context");
        return nullptr;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateStore(value->value, ptr->value),
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_bitcast(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!value || value->context != builder->context || !value->value)
    {
        set_error(error, "bitcast value is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!target_type || target_type->context != builder->context || !target_type->type)
    {
        set_error(error, "bitcast target type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    llvm::Type *pointee_type = nullptr;
    llvm::FunctionType *function_type = nullptr;
    if (target_type->type->isPointerTy())
    {
        pointee_type = target_type->pointee_type ? target_type->pointee_type : infer_cy_ir_load_type(value);
        function_type = target_type->function_type;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateBitCast(value->value, target_type->type, has_text(name) ? name : ""),
        pointee_type,
        function_type,
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_gep(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_value_t **indices,
    uint64_t index_count,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!value || value->context != builder->context || !value->value)
    {
        set_error(error, "GEP base value is null or belongs to a different Cy IR context");
        return nullptr;
    }
    llvm::Type *pointee_type = value->pointee_type ? value->pointee_type : infer_cy_ir_load_type(value);
    if (!pointee_type)
    {
        set_error(error, "native Cy IR GEP requires a value with known pointee type");
        return nullptr;
    }
    std::vector<llvm::Value *> native_indices;
    native_indices.reserve(static_cast<size_t>(index_count));
    for (uint64_t index = 0; index < index_count; ++index)
    {
        lljit_cy_ir_value_t *index_value = indices ? indices[index] : nullptr;
        if (!index_value || index_value->context != builder->context || !index_value->value)
        {
            set_error(error, "GEP index is null or belongs to a different Cy IR context");
            return nullptr;
        }
        native_indices.push_back(index_value->value);
    }
    llvm::Value *gep = builder->builder->CreateGEP(
        pointee_type,
        value->value,
        native_indices,
        has_text(name) ? name : "");
    llvm::Type *result_pointee_type = nullptr;
    if (llvm::Type *indexed_type = llvm::GetElementPtrInst::getIndexedType(pointee_type, native_indices))
        result_pointee_type = indexed_type;
    return new lljit_cy_ir_value{builder->context, gep, result_pointee_type};
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_extract_value(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *aggregate,
    uint64_t index,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!aggregate || aggregate->context != builder->context || !aggregate->value)
    {
        set_error(error, "extractvalue aggregate is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (index > static_cast<uint64_t>(std::numeric_limits<unsigned>::max()))
    {
        set_error(error, "extractvalue index is too large for LLVM aggregate indexing");
        return nullptr;
    }
    llvm::Value *result = builder->builder->CreateExtractValue(
        aggregate->value,
        {static_cast<unsigned>(index)},
        has_text(name) ? name : "");
    return new lljit_cy_ir_value{builder->context, result};
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_insert_value(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *aggregate,
    lljit_cy_ir_value_t *value,
    uint64_t index,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!aggregate || aggregate->context != builder->context || !aggregate->value)
    {
        set_error(error, "insertvalue aggregate is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!value || value->context != builder->context || !value->value)
    {
        set_error(error, "insertvalue element is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (index > static_cast<uint64_t>(std::numeric_limits<unsigned>::max()))
    {
        set_error(error, "insertvalue index is too large for LLVM aggregate indexing");
        return nullptr;
    }
    llvm::Value *result = builder->builder->CreateInsertValue(
        aggregate->value,
        value->value,
        {static_cast<unsigned>(index)},
        has_text(name) ? name : "");
    return new lljit_cy_ir_value{builder->context, result};
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_add(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::Add, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_sub(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::Sub, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_mul(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::Mul, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_fadd(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::FAdd, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_fsub(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::FSub, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_fmul(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::FMul, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_fdiv(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::FDiv, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_sdiv(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::SDiv, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_udiv(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::UDiv, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_srem(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::SRem, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_urem(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::URem, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_and(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::And, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_or(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::Or, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_xor(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::Xor, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_shl(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::Shl, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_lshr(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::LShr, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_ashr(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_binary_instruction(builder, lhs, rhs, name, CyIRBinaryOp::AShr, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_not(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_not_instruction(builder, value, name, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_icmp_signed(
    lljit_cy_ir_builder_t *builder,
    const char *op,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!lhs || lhs->context != builder->context || !lhs->value)
    {
        set_error(error, "left operand is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!rhs || rhs->context != builder->context || !rhs->value)
    {
        set_error(error, "right operand is null or belongs to a different Cy IR context");
        return nullptr;
    }
    auto predicate = cy_ir_icmp_predicate(op, true);
    if (!predicate)
    {
        set_error(error, "unsupported signed integer comparison predicate: " + std::string(has_text(op) ? op : ""));
        return nullptr;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateICmp(*predicate, lhs->value, rhs->value, has_text(name) ? name : ""),
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_icmp_unsigned(
    lljit_cy_ir_builder_t *builder,
    const char *op,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!lhs || lhs->context != builder->context || !lhs->value)
    {
        set_error(error, "left operand is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!rhs || rhs->context != builder->context || !rhs->value)
    {
        set_error(error, "right operand is null or belongs to a different Cy IR context");
        return nullptr;
    }
    auto predicate = cy_ir_icmp_predicate(op, false);
    if (!predicate)
    {
        set_error(error, "unsupported unsigned integer comparison predicate: " + std::string(has_text(op) ? op : ""));
        return nullptr;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateICmp(*predicate, lhs->value, rhs->value, has_text(name) ? name : ""),
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_fcmp_ordered(
    lljit_cy_ir_builder_t *builder,
    const char *op,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!lhs || lhs->context != builder->context || !lhs->value)
    {
        set_error(error, "left operand is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!rhs || rhs->context != builder->context || !rhs->value)
    {
        set_error(error, "right operand is null or belongs to a different Cy IR context");
        return nullptr;
    }
    auto predicate = cy_ir_ordered_fcmp_predicate(op);
    if (!predicate)
    {
        set_error(error, "unsupported ordered floating-point comparison predicate: " + std::string(has_text(op) ? op : ""));
        return nullptr;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateFCmp(*predicate, lhs->value, rhs->value, has_text(name) ? name : ""),
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_inttoptr(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_cast_instruction(builder, value, target_type, name, CyIRCastOp::IntToPtr, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_ptrtoint(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_cast_instruction(builder, value, target_type, name, CyIRCastOp::PtrToInt, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_zext(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_cast_instruction(builder, value, target_type, name, CyIRCastOp::ZExt, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_sext(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_cast_instruction(builder, value, target_type, name, CyIRCastOp::SExt, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_trunc(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_cast_instruction(builder, value, target_type, name, CyIRCastOp::Trunc, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_sitofp(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_cast_instruction(builder, value, target_type, name, CyIRCastOp::SIToFP, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_uitofp(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_cast_instruction(builder, value, target_type, name, CyIRCastOp::UIToFP, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_fptrunc(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_cast_instruction(builder, value, target_type, name, CyIRCastOp::FPTrunc, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_fpext(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error)
{
    return build_cy_ir_cast_instruction(builder, value, target_type, name, CyIRCastOp::FPExt, error);
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_select(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *condition,
    lljit_cy_ir_value_t *true_value,
    lljit_cy_ir_value_t *false_value,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!condition || condition->context != builder->context || !condition->value)
    {
        set_error(error, "select condition is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!true_value || true_value->context != builder->context || !true_value->value)
    {
        set_error(error, "select true value is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!false_value || false_value->context != builder->context || !false_value->value)
    {
        set_error(error, "select false value is null or belongs to a different Cy IR context");
        return nullptr;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateSelect(
            condition->value,
            true_value->value,
            false_value->value,
            has_text(name) ? name : ""),
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_phi(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_type_t *type,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!type || type->context != builder->context || !type->type)
    {
        set_error(error, "PHI type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreatePHI(type->type, 0, has_text(name) ? name : ""),
    };
}

int lljit_cy_ir_phi_add_incoming(
    lljit_cy_ir_value_t *phi,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_block_t *block,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!phi || !phi->value || !phi->context || phi->context->closed)
    {
        set_error(error, "PHI value is null or closed");
        return 0;
    }
    if (!value || value->context != phi->context || !value->value)
    {
        set_error(error, "PHI incoming value is null or belongs to a different Cy IR context");
        return 0;
    }
    if (!block || block->context != phi->context || !block->block)
    {
        set_error(error, "PHI incoming block is null or belongs to a different Cy IR context");
        return 0;
    }
    auto *native_phi = llvm::dyn_cast<llvm::PHINode>(phi->value);
    if (!native_phi)
    {
        set_error(error, "value handle does not contain an LLVM PHINode");
        return 0;
    }
    native_phi->addIncoming(value->value, block->block);
    return 1;
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_call(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *function,
    lljit_cy_ir_value_t **args,
    uint64_t arg_count,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!function || function->context != builder->context || !function->value)
    {
        set_error(error, "call target is null or belongs to a different Cy IR context");
        return nullptr;
    }

    llvm::FunctionType *native_function_type = function->function_type;
    if (!native_function_type)
    {
        if (auto *native_function = llvm::dyn_cast<llvm::Function>(function->value))
            native_function_type = native_function->getFunctionType();
    }
    if (!native_function_type)
    {
        set_error(error, "call target does not carry a native LLVM FunctionType");
        return nullptr;
    }

    std::vector<llvm::Value *> native_args;
    native_args.reserve(static_cast<size_t>(arg_count));
    for (uint64_t index = 0; index < arg_count; ++index)
    {
        lljit_cy_ir_value_t *arg = args ? args[index] : nullptr;
        if (!arg || arg->context != builder->context || !arg->value)
        {
            set_error(error, "call argument is null or belongs to a different Cy IR context");
            return nullptr;
        }
        native_args.push_back(arg->value);
    }

    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateCall(
            native_function_type,
            function->value,
            native_args,
            has_text(name) ? name : ""),
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_invoke(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *function,
    lljit_cy_ir_value_t **args,
    uint64_t arg_count,
    lljit_cy_ir_block_t *normal_block,
    lljit_cy_ir_block_t *unwind_block,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!function || function->context != builder->context || !function->value)
    {
        set_error(error, "invoke target is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!normal_block || normal_block->context != builder->context || !normal_block->block)
    {
        set_error(error, "invoke normal block is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!unwind_block || unwind_block->context != builder->context || !unwind_block->block)
    {
        set_error(error, "invoke unwind block is null or belongs to a different Cy IR context");
        return nullptr;
    }

    llvm::FunctionType *native_function_type = function->function_type;
    if (!native_function_type)
    {
        if (auto *native_function = llvm::dyn_cast<llvm::Function>(function->value))
            native_function_type = native_function->getFunctionType();
    }
    if (!native_function_type)
    {
        set_error(error, "invoke target does not carry a native LLVM FunctionType");
        return nullptr;
    }

    std::vector<llvm::Value *> native_args;
    native_args.reserve(static_cast<size_t>(arg_count));
    for (uint64_t index = 0; index < arg_count; ++index)
    {
        lljit_cy_ir_value_t *arg = args ? args[index] : nullptr;
        if (!arg || arg->context != builder->context || !arg->value)
        {
            set_error(error, "invoke argument is null or belongs to a different Cy IR context");
            return nullptr;
        }
        native_args.push_back(arg->value);
    }

    return new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateInvoke(
            native_function_type,
            function->value,
            normal_block->block,
            unwind_block->block,
            native_args,
            has_text(name) ? name : ""),
    };
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_landingpad(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_type_t *type,
    const char *name,
    int cleanup,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!type || type->context != builder->context || !type->type)
    {
        set_error(error, "landingpad type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    llvm::LandingPadInst *landing_pad = builder->builder->CreateLandingPad(
        type->type,
        0,
        has_text(name) ? name : "");
    landing_pad->setCleanup(cleanup != 0);
    return new lljit_cy_ir_value{builder->context, landing_pad};
}

int lljit_cy_ir_landingpad_add_catch_clause(
    lljit_cy_ir_value_t *landingpad,
    lljit_cy_ir_value_t *clause_value,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!landingpad || !landingpad->value || !landingpad->context || landingpad->context->closed)
    {
        set_error(error, "landingpad value is null or closed");
        return 0;
    }
    if (!clause_value || !clause_value->value || clause_value->context != landingpad->context)
    {
        set_error(error, "catch clause value is null or belongs to a different Cy IR context");
        return 0;
    }
    auto *native_landingpad = llvm::dyn_cast<llvm::LandingPadInst>(landingpad->value);
    if (!native_landingpad)
    {
        set_error(error, "value handle does not contain an LLVM LandingPadInst");
        return 0;
    }
    auto *native_clause = llvm::dyn_cast<llvm::Constant>(clause_value->value);
    if (!native_clause)
    {
        set_error(error, "catch clause value handle does not contain an LLVM Constant");
        return 0;
    }
    native_landingpad->addClause(native_clause);
    return 1;
}

lljit_cy_ir_value_t *lljit_cy_ir_builder_resume(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return nullptr;
    }
    if (!value || value->context != builder->context || !value->value)
    {
        set_error(error, "resume value is null or belongs to a different Cy IR context");
        return nullptr;
    }
    return new lljit_cy_ir_value{builder->context, builder->builder->CreateResume(value->value)};
}

lljit_result_u64_t lljit_create_static_archive(
    const char *archive_path,
    const char **object_paths,
    uint64_t object_count)
{
    if (!archive_path || !*archive_path)
        return {0, 0, make_lljit_error_ptr("archive output path is empty")};
    if (!object_paths || object_count == 0)
        return {0, 0, make_lljit_error_ptr("static archive requires at least one object file")};

    std::vector<llvm::NewArchiveMember> members;
    members.reserve(static_cast<size_t>(object_count));
    for (uint64_t index = 0; index < object_count; ++index)
    {
        if (!object_paths[index] || !*object_paths[index])
            return {0, 0, make_lljit_error_ptr("object path list contains an empty entry")};
        auto expected_member = llvm::NewArchiveMember::getFile(object_paths[index], true);
        if (!expected_member)
            return {0, 0, make_lljit_error_ptr(expected_member.takeError())};
        members.push_back(std::move(*expected_member));
    }

#if defined(__APPLE__)
    constexpr llvm::object::Archive::Kind archive_kind = llvm::object::Archive::K_DARWIN;
#else
    constexpr llvm::object::Archive::Kind archive_kind = llvm::object::Archive::K_GNU;
#endif
    if (auto error = llvm::writeArchive(
            archive_path,
            members,
            llvm::SymtabWritingMode::NormalSymtab,
            archive_kind,
            true,
            false))
    {
        return {0, 0, make_lljit_error_ptr(std::move(error))};
    }

    uint64_t file_size = 0;
    if (std::error_code ec = llvm::sys::fs::file_size(archive_path, file_size))
        return {0, 0, make_lljit_error_ptr("failed to stat static archive: " + ec.message())};
    return {1, file_size, nullptr};
}

lljit_result_string_t lljit_executable_linker_capabilities(void)
{
    std::ostringstream out;
    bool available = macho_lld_linker_available();
    out << "{\"available\":";
    append_json_bool(out, available);
    out << ",\"backend\":";
    append_json_string(out, "lljit");
    out << ",\"missing\":[";
    if (!available)
    {
        append_json_string(out, "link_executable");
        out << ',';
        append_json_string(out, "in_process_lld");
        if (!has_text(LLJIT_NATIVE_MACOS_SYSROOT))
        {
            out << ',';
            append_json_string(out, "macos_sysroot");
        }
    }
    out << "]";
    out << ",\"strict_no_external_linker\":true";
    append_lld_probe_details(out);
    out << ",\"message\":";
    append_json_string(out, available
        ? "in-process Mach-O executable linking is available through LLD"
        : "in-process executable linking is unavailable in this lljit build; external clang++/c++ linking is disabled");
    out << '}';
    return {1, copy_c_string(out.str()), nullptr};
}

lljit_result_u64_t lljit_link_executable(
    const char *object_path,
    const char *executable_path,
    const char **extra_object_paths,
    uint64_t extra_object_count)
{
    if (lljit_error_t *error = validate_final_link_inputs(
            object_path,
            executable_path,
            extra_object_paths,
            extra_object_count,
            "executable"))
        return {0, 0, error};

    return run_macho_lld(object_path, executable_path, extra_object_paths, extra_object_count, false);
}

lljit_result_string_t lljit_executable_linker_arguments(
    const char *object_path,
    const char *executable_path,
    const char **extra_object_paths,
    uint64_t extra_object_count)
{
    if (lljit_error_t *error = validate_final_link_inputs(
            object_path,
            executable_path,
            extra_object_paths,
            extra_object_count,
            "executable"))
        return {0, nullptr, error};
    return {
        1,
        copy_c_string(lld_arguments_to_json(macho_lld_arguments(
            object_path,
            executable_path,
            extra_object_paths,
            extra_object_count,
            false))),
        nullptr,
    };
}

lljit_result_string_t lljit_shared_library_linker_capabilities(void)
{
    std::ostringstream out;
    bool available = macho_lld_linker_available();
    out << "{\"available\":";
    append_json_bool(out, available);
    out << ",\"backend\":";
    append_json_string(out, "lljit");
    out << ",\"missing\":[";
    if (!available)
    {
        append_json_string(out, "link_shared_library");
        out << ',';
        append_json_string(out, "in_process_lld");
        if (!has_text(LLJIT_NATIVE_MACOS_SYSROOT))
        {
            out << ',';
            append_json_string(out, "macos_sysroot");
        }
    }
    out << "]";
    out << ",\"strict_no_external_linker\":true";
    append_lld_probe_details(out);
    out << ",\"message\":";
    append_json_string(out, available
        ? "in-process Mach-O shared-library linking is available through LLD"
        : "in-process shared-library linking is unavailable in this lljit build; external clang++/c++ linking is disabled");
    out << '}';
    return {1, copy_c_string(out.str()), nullptr};
}

lljit_result_u64_t lljit_link_shared_library(
    const char *object_path,
    const char *shared_library_path,
    const char **extra_object_paths,
    uint64_t extra_object_count)
{
    if (lljit_error_t *error = validate_final_link_inputs(
            object_path,
            shared_library_path,
            extra_object_paths,
            extra_object_count,
            "shared-library"))
        return {0, 0, error};

    return run_macho_lld(object_path, shared_library_path, extra_object_paths, extra_object_count, true);
}

lljit_result_string_t lljit_shared_library_linker_arguments(
    const char *object_path,
    const char *shared_library_path,
    const char **extra_object_paths,
    uint64_t extra_object_count)
{
    if (lljit_error_t *error = validate_final_link_inputs(
            object_path,
            shared_library_path,
            extra_object_paths,
            extra_object_count,
            "shared-library"))
        return {0, nullptr, error};
    return {
        1,
        copy_c_string(lld_arguments_to_json(macho_lld_arguments(
            object_path,
            shared_library_path,
            extra_object_paths,
            extra_object_count,
            true))),
        nullptr,
    };
}

uint64_t lljit_eh_test_throw_i64_address(void)
{
    return function_address(&eh_test_throw_i64);
}

uint64_t lljit_eh_test_personality_address(void)
{
    return function_address(&__gxx_personality_v0);
}

uint64_t lljit_eh_test_cxa_begin_catch_address(void)
{
    return function_address(&__cxa_begin_catch);
}

uint64_t lljit_eh_test_cxa_end_catch_address(void)
{
    return function_address(&__cxa_end_catch);
}

uint64_t lljit_eh_test_cxa_rethrow_address(void)
{
    return function_address(&__cxa_rethrow);
}

uint64_t lljit_eh_test_cleanup_marker_address(void)
{
    return function_address(&eh_test_note_cleanup);
}

void lljit_eh_test_cleanup_counter_reset(void)
{
    eh_test_cleanup_counter.store(0, std::memory_order_relaxed);
}

uint64_t lljit_eh_test_cleanup_counter_value(void)
{
    return eh_test_cleanup_counter.load(std::memory_order_relaxed);
}

const char *lljit_error_message(const lljit_error_t *error)
{
    if (!error)
        return "";
    return error->message.c_str();
}

uint32_t lljit_error_kind(const lljit_error_t *error)
{
    if (!error)
        return LLJIT_ERROR_KIND_GENERIC;
    return error->kind;
}

void lljit_error_destroy(lljit_error_t *error)
{
    delete error;
}

void lljit_string_destroy(const char *value)
{
    delete[] value;
}

void lljit_transform_output_set_bytes(
    lljit_transform_output_t *output,
    const char *data,
    uint64_t size)
{
    if (!output)
        return;
    output->bytes.assign(data ? data : "", static_cast<size_t>(data ? size : 0));
    output->has_bytes = true;
}

void lljit_transform_output_set_error(
    lljit_transform_output_t *output,
    const char *message)
{
    if (!output)
        return;
    output->error_message = has_text(message) ? message : "object transform callback failed";
}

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

lljit_engine_t *lljit_engine_create(lljit_error_t **error)
{
    return lljit_engine_create_with_options(nullptr, error);
}

lljit_engine_t *lljit_engine_create_with_options(
    const lljit_engine_options_t *options,
    lljit_error_t **error)
{
    return lljit_engine_create_with_jtmb(options, nullptr, error);
}

lljit_engine_t *lljit_engine_create_with_jtmb(
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb,
    lljit_error_t **error)
{
    return lljit_engine_create_with_object_cache(options, jtmb, nullptr, nullptr, nullptr, nullptr, error);
}

lljit_engine_t *lljit_engine_create_with_object_cache(
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb,
    lljit_object_cache_get_callback_t get_callback,
    lljit_object_cache_notify_callback_t notify_callback,
    lljit_notify_created_callback_t notify_created_callback,
    void *user_data,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!ensure_native_target(error))
        return nullptr;

    auto expected_created = create_jit(options, jtmb, get_callback, notify_callback, notify_created_callback, user_data);
    if (!expected_created)
    {
        set_error(error, expected_created.takeError());
        return nullptr;
    }

    return wrap_jit(std::move(*expected_created), options && options->use_jitlink > 0);
}

lljit_engine_t *lljit_lazy_engine_create(
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb,
    lljit_notify_created_callback_t notify_created_callback,
    void *user_data,
    lljit_error_t **error)
{
    return lljit_lazy_engine_create_with_object_cache(
        options,
        jtmb,
        nullptr,
        nullptr,
        notify_created_callback,
        user_data,
        error);
}

lljit_engine_t *lljit_lazy_engine_create_with_object_cache(
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb,
    lljit_object_cache_get_callback_t get_callback,
    lljit_object_cache_notify_callback_t notify_callback,
    lljit_notify_created_callback_t notify_created_callback,
    void *user_data,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!ensure_native_target(error))
        return nullptr;

    auto expected_created = create_lazy_jit(
        options,
        jtmb,
        notify_created_callback,
        user_data,
        get_callback,
        notify_callback,
        user_data);
    if (!expected_created)
    {
        set_error(error, expected_created.takeError());
        return nullptr;
    }

    return wrap_jit(std::move(*expected_created), options && options->use_jitlink > 0, true);
}

void lljit_engine_destroy(lljit_engine_t *engine)
{
    delete engine;
}

const char *lljit_engine_target_triple(lljit_engine_t *engine)
{
    if (!engine)
        return "";
    return engine->target_triple.c_str();
}

const char *lljit_engine_data_layout(lljit_engine_t *engine)
{
    if (!engine)
        return "";
    return engine->data_layout.c_str();
}

const char *lljit_engine_main_jitdylib_name(lljit_engine_t *engine)
{
    if (!engine)
        return "";
    return engine->main_jitdylib_name.c_str();
}

lljit_eh_capabilities_t lljit_engine_eh_capabilities(lljit_engine_t *engine)
{
    static const char *unknown = "unknown";
    if (!engine)
        return {0, 0, 0, 0, unknown};
    return {
        engine->jitlink_enabled ? 1 : 0,
        0,
        0,
        0,
        engine->platform_abi.c_str(),
    };
}

int lljit_engine_has_platform_support(lljit_engine_t *engine)
{
    return engine && engine->jit && engine->jit->getPlatformSupport() ? 1 : 0;
}

int lljit_engine_initialize_jitdylib(
    lljit_engine_t *engine,
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!engine || !engine->jit)
    {
        set_error(error, "LLJIT engine handle is null");
        return 0;
    }
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    if (jitdylib->engine != engine)
    {
        set_error(error, "JITDylib belongs to a different engine");
        return 0;
    }
    if (!engine->jit->getPlatformSupport())
    {
        set_error(error, "LLJIT engine has no PlatformSupport; initializers cannot be run");
        return 0;
    }
    if (auto init_error = engine->jit->initialize(*jd))
    {
        set_error(error, std::move(init_error));
        return 0;
    }
    return 1;
}

int lljit_engine_deinitialize_jitdylib(
    lljit_engine_t *engine,
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!engine || !engine->jit)
    {
        set_error(error, "LLJIT engine handle is null");
        return 0;
    }
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    if (jitdylib->engine != engine)
    {
        set_error(error, "JITDylib belongs to a different engine");
        return 0;
    }
    if (!engine->jit->getPlatformSupport())
    {
        set_error(error, "LLJIT engine has no PlatformSupport; deinitializers cannot be run");
        return 0;
    }
    if (auto deinit_error = engine->jit->deinitialize(*jd))
    {
        set_error(error, std::move(deinit_error));
        return 0;
    }
    return 1;
}

int lljit_engine_set_object_transform(
    lljit_engine_t *engine,
    lljit_object_transform_callback_t callback,
    void *user_data,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!engine || !engine->jit)
    {
        set_error(error, "LLJIT engine handle is null");
        return 0;
    }

    if (!callback)
    {
        engine->jit->getObjTransformLayer().setTransform(nullptr);
        return 1;
    }

    engine->jit->getObjTransformLayer().setTransform(
        [callback, user_data](std::unique_ptr<llvm::MemoryBuffer> object)
            -> llvm::Expected<std::unique_ptr<llvm::MemoryBuffer>> {
            lljit_transform_output output;
            llvm::StringRef object_name = object->getBufferIdentifier();
            llvm::StringRef object_bytes = object->getBuffer();
            std::string object_name_copy = object_name.str();
            int ok = callback(
                object_name_copy.c_str(),
                object_bytes.data(),
                static_cast<uint64_t>(object_bytes.size()),
                &output,
                user_data);
            if (!ok)
            {
                return llvm::make_error<llvm::StringError>(
                    output.error_message.empty() ? "object transform callback failed" : output.error_message,
                    llvm::inconvertibleErrorCode());
            }
            if (!output.has_bytes)
                return object;
            return make_buffer(output.bytes.data(), static_cast<uint64_t>(output.bytes.size()), object_name_copy.c_str());
        });
    return 1;
}

int lljit_engine_set_ir_transform(
    lljit_engine_t *engine,
    lljit_ir_transform_callback_t callback,
    void *user_data,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!engine || !engine->jit)
    {
        set_error(error, "LLJIT engine handle is null");
        return 0;
    }

    if (!callback)
    {
        engine->jit->getIRTransformLayer().setTransform(llvm::orc::IRTransformLayer::identityTransform);
        return 1;
    }

    engine->jit->getIRTransformLayer().setTransform(
        [engine, callback, user_data](
            llvm::orc::ThreadSafeModule module,
            llvm::orc::MaterializationResponsibility &)
            -> llvm::Expected<llvm::orc::ThreadSafeModule> {
            lljit_transform_output output;
            std::string module_name;
            std::string module_ir;
            module.withModuleDo([&](llvm::Module &llvm_module) {
                module_name = llvm_module.getModuleIdentifier();
                llvm::raw_string_ostream os(module_ir);
                llvm_module.print(os, nullptr);
                os.flush();
            });
            std::string module_name_copy = module_name.empty() ? "<lljit-ir>" : module_name;
            int ok = callback(
                module_name_copy.c_str(),
                module_ir.data(),
                static_cast<uint64_t>(module_ir.size()),
                &output,
                user_data);
            if (!ok)
            {
                return llvm::make_error<llvm::StringError>(
                    output.error_message.empty() ? "IR transform callback failed" : output.error_message,
                    llvm::inconvertibleErrorCode());
            }
            if (!output.has_bytes)
                return module;
            return parse_ir_module_from_string(
                engine,
                module_name_copy.c_str(),
                llvm::StringRef(output.bytes.data(), static_cast<size_t>(output.bytes.size())));
        });
    return 1;
}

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

lljit_mangle_and_interner_t *lljit_engine_create_mangle_and_interner(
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
    auto *session = lljit_engine_execution_session(engine, error);
    if (!session)
        return nullptr;
    return new lljit_mangle_and_interner(session, engine->jit->getDataLayout(), true);
}

lljit_ir_layer_t *lljit_engine_ir_compile_layer(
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
    auto *layer = new lljit_ir_layer;
    layer->engine = engine;
    layer->layer = &engine->jit->getIRCompileLayer();
    layer->kind = "IRCompileLayer";
    return layer;
}

lljit_ir_layer_t *lljit_engine_ir_transform_layer(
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
    auto *layer = new lljit_ir_layer;
    layer->engine = engine;
    layer->layer = &engine->jit->getIRTransformLayer();
    layer->kind = "IRTransformLayer";
    return layer;
}

lljit_object_layer_t *lljit_engine_object_transform_layer(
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
    auto *layer = new lljit_object_layer;
    layer->engine = engine;
    layer->layer = &engine->jit->getObjTransformLayer();
    layer->kind = "ObjectTransformLayer";
    return layer;
}

lljit_object_layer_t *lljit_engine_object_linking_layer(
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
    auto *layer = new lljit_object_layer;
    layer->engine = engine;
    layer->layer = &engine->jit->getObjLinkingLayer();
    layer->kind = "ObjectLayer";
    return layer;
}

void lljit_ir_layer_destroy(lljit_ir_layer_t *layer)
{
    if (!layer)
        return;
    layer->closed = true;
    delete layer;
}

const char *lljit_ir_layer_kind(lljit_ir_layer_t *layer)
{
    if (!layer)
        return "";
    return layer->kind.c_str();
}

int lljit_ir_layer_is_closed(lljit_ir_layer_t *layer)
{
    return !layer || layer->closed || !layer->engine || !layer->engine->jit || !layer->layer;
}

int lljit_ir_layer_get_clone_to_new_context_on_emit(lljit_ir_layer_t *layer)
{
    auto *native_layer = require_ir_layer(layer, nullptr);
    if (!native_layer)
        return 0;
    return native_layer->getCloneToNewContextOnEmit() ? 1 : 0;
}

int lljit_ir_layer_set_clone_to_new_context_on_emit(
    lljit_ir_layer_t *layer,
    int enabled,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *native_layer = require_ir_layer(layer, error);
    if (!native_layer)
        return 0;
    native_layer->setCloneToNewContextOnEmit(enabled != 0);
    return 1;
}

int lljit_ir_compile_layer_set_notify_compiled(
    lljit_ir_layer_t *layer,
    lljit_ir_layer_notify_compiled_callback_t callback,
    void *user_data,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *native_layer = require_ir_layer(layer, error);
    if (!native_layer)
        return 0;
    if (layer->kind != "IRCompileLayer")
    {
        set_error(error, "notify-compiled callback can only be set on IRCompileLayer");
        return 0;
    }

    auto *compile_layer = static_cast<llvm::orc::IRCompileLayer *>(native_layer);
    if (!callback)
    {
        compile_layer->setNotifyCompiled(nullptr);
        return 1;
    }

    compile_layer->setNotifyCompiled(
        [callback, user_data](llvm::orc::MaterializationResponsibility &responsibility,
                              llvm::orc::ThreadSafeModule module) {
            std::string module_name;
            if (module)
                module.withModuleDo([&](const llvm::Module &module_ref) {
                    module_name = module_ref.getModuleIdentifier();
                });

            std::vector<std::string> symbols;
            std::vector<const char *> symbol_ptrs;
            symbols.reserve(responsibility.getSymbols().size());
            symbol_ptrs.reserve(responsibility.getSymbols().size());
            for (const auto &entry : responsibility.getSymbols())
            {
                symbols.push_back((*entry.first).str());
                symbol_ptrs.push_back(symbols.back().c_str());
            }

            int ok = callback(
                module_name.c_str(),
                symbol_ptrs.empty() ? nullptr : symbol_ptrs.data(),
                static_cast<uint64_t>(symbol_ptrs.size()),
                user_data);
            if (!ok)
                responsibility.getExecutionSession().reportError(
                    llvm::make_error<llvm::StringError>(
                        "IRCompileLayer notify-compiled callback failed",
                        llvm::inconvertibleErrorCode()));
        });
    return 1;
}

lljit_ir_compiler_t *lljit_ir_compile_layer_compiler(
    lljit_ir_layer_t *layer,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *native_layer = require_ir_layer(layer, error);
    if (!native_layer)
        return nullptr;
    if (layer->kind != "IRCompileLayer")
    {
        set_error(error, "compiler handle can only be retrieved from IRCompileLayer");
        return nullptr;
    }

    auto *compile_layer = static_cast<llvm::orc::IRCompileLayer *>(native_layer);
    auto *compiler = new lljit_ir_compiler;
    compiler->engine = layer->engine;
    compiler->compiler = &compile_layer->getCompiler();
    compiler->kind = "IRCompiler";
    return compiler;
}

void lljit_ir_compiler_destroy(lljit_ir_compiler_t *compiler)
{
    if (!compiler)
        return;
    compiler->closed = true;
    delete compiler;
}

int lljit_ir_compiler_is_closed(lljit_ir_compiler_t *compiler)
{
    return !compiler || compiler->closed || !compiler->engine || !compiler->engine->jit || !compiler->compiler;
}

const char *lljit_ir_compiler_kind(lljit_ir_compiler_t *compiler)
{
    if (!compiler)
        return "";
    return compiler->kind.c_str();
}

lljit_ir_mangling_options_t lljit_ir_compiler_mangling_options(
    lljit_ir_compiler_t *compiler)
{
    auto *native_compiler = require_ir_compiler(compiler, nullptr);
    if (!native_compiler)
        return {0};
    const auto &options = native_compiler->getManglingOptions();
    return {options.EmulatedTLS ? 1 : 0};
}

void lljit_object_layer_destroy(lljit_object_layer_t *layer)
{
    if (!layer)
        return;
    layer->closed = true;
    delete layer;
}

const char *lljit_object_layer_kind(lljit_object_layer_t *layer)
{
    if (!layer)
        return "";
    return layer->kind.c_str();
}

int lljit_object_layer_is_closed(lljit_object_layer_t *layer)
{
    return !layer || layer->closed || !layer->engine || !layer->engine->jit || !layer->layer;
}

int lljit_object_layer_is_jitlink(lljit_object_layer_t *layer)
{
    auto *native_layer = require_object_layer(layer, nullptr);
    if (!native_layer)
        return 0;
    return llvm::isa<llvm::orc::ObjectLinkingLayer>(native_layer) ? 1 : 0;
}

lljit_result_string_t lljit_object_layer_plugin_capabilities(
    lljit_object_layer_t *layer)
{
    auto *native_layer = require_object_layer(layer, nullptr);
    if (!native_layer)
        return {0, nullptr, new lljit_error{"ObjectLayer handle is null, closed, or detached from its engine"}};

    std::ostringstream out;
    out << '{';
    auto *object_linking_layer = llvm::dyn_cast<llvm::orc::ObjectLinkingLayer>(native_layer);
    if (!object_linking_layer)
    {
        out << "\"is_object_linking_layer\":false";
        out << ",\"supports_eh_frame_registration\":false";
        out << ",\"supports_unwind_info_registration\":false";
        out << ",\"eh_frame_message\":";
        append_json_string(out, "ObjectLayer is not an ObjectLinkingLayer");
        out << ",\"unwind_info_message\":";
        append_json_string(out, "ObjectLayer is not an ObjectLinkingLayer");
        out << '}';
        return {1, copy_c_string(out.str()), nullptr};
    }

    bool supports_eh_frame_registration = false;
    bool supports_unwind_info_registration = false;
    std::string eh_frame_message = "available";
    std::string unwind_info_message = "available";

    auto expected_eh_frame_plugin = llvm::orc::EHFrameRegistrationPlugin::Create(
        object_linking_layer->getExecutionSession());
    if (expected_eh_frame_plugin)
        supports_eh_frame_registration = true;
    else
        eh_frame_message = llvm::toString(expected_eh_frame_plugin.takeError());

    auto expected_unwind_info_plugin = llvm::orc::UnwindInfoRegistrationPlugin::Create(
        object_linking_layer->getExecutionSession());
    if (expected_unwind_info_plugin)
        supports_unwind_info_registration = true;
    else
        unwind_info_message = llvm::toString(expected_unwind_info_plugin.takeError());

    out << "\"is_object_linking_layer\":true";
    out << ",\"supports_eh_frame_registration\":" << (supports_eh_frame_registration ? "true" : "false");
    out << ",\"supports_unwind_info_registration\":" << (supports_unwind_info_registration ? "true" : "false");
    out << ",\"eh_frame_message\":";
    append_json_string(out, eh_frame_message);
    out << ",\"unwind_info_message\":";
    append_json_string(out, unwind_info_message);
    out << '}';
    return {1, copy_c_string(out.str()), nullptr};
}

int lljit_object_linking_layer_set_override_object_flags_with_responsibility_flags(
    lljit_object_layer_t *layer,
    int enabled,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *object_linking_layer = require_object_linking_layer(layer, error);
    if (!object_linking_layer)
        return 0;
    object_linking_layer->setOverrideObjectFlagsWithResponsibilityFlags(enabled != 0);
    return 1;
}

int lljit_object_linking_layer_set_auto_claim_responsibility_for_object_symbols(
    lljit_object_layer_t *layer,
    int enabled,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *object_linking_layer = require_object_linking_layer(layer, error);
    if (!object_linking_layer)
        return 0;
    object_linking_layer->setAutoClaimResponsibilityForObjectSymbols(enabled != 0);
    return 1;
}

lljit_object_linking_layer_plugin_t *lljit_object_linking_layer_add_eh_frame_registration_plugin(
    lljit_object_layer_t *layer,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *object_linking_layer = require_object_linking_layer(layer, error);
    if (!object_linking_layer)
        return nullptr;

    auto expected_plugin = llvm::orc::EHFrameRegistrationPlugin::Create(
        object_linking_layer->getExecutionSession());
    if (!expected_plugin)
    {
        set_error(error, expected_plugin.takeError());
        return nullptr;
    }

    std::shared_ptr<llvm::orc::LinkGraphLinkingLayer::Plugin> plugin(std::move(*expected_plugin));
    object_linking_layer->addPlugin(plugin);

    auto *handle = new lljit_object_linking_layer_plugin;
    handle->engine = layer->engine;
    handle->layer = object_linking_layer;
    handle->plugin = std::move(plugin);
    handle->kind = "EHFrameRegistrationPlugin";
    return handle;
}

lljit_object_linking_layer_plugin_t *lljit_object_linking_layer_add_unwind_info_registration_plugin(
    lljit_object_layer_t *layer,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *object_linking_layer = require_object_linking_layer(layer, error);
    if (!object_linking_layer)
        return nullptr;

    auto expected_plugin = llvm::orc::UnwindInfoRegistrationPlugin::Create(
        object_linking_layer->getExecutionSession());
    if (!expected_plugin)
    {
        set_error(error, expected_plugin.takeError());
        return nullptr;
    }

    std::shared_ptr<llvm::orc::LinkGraphLinkingLayer::Plugin> plugin = std::move(*expected_plugin);
    object_linking_layer->addPlugin(plugin);

    auto *handle = new lljit_object_linking_layer_plugin;
    handle->engine = layer->engine;
    handle->layer = object_linking_layer;
    handle->plugin = std::move(plugin);
    handle->kind = "UnwindInfoRegistrationPlugin";
    return handle;
}

void lljit_object_linking_layer_plugin_destroy(
    lljit_object_linking_layer_plugin_t *plugin)
{
    if (!plugin)
        return;
    plugin->closed = true;
    plugin->plugin.reset();
    delete plugin;
}

int lljit_object_linking_layer_plugin_is_closed(
    lljit_object_linking_layer_plugin_t *plugin)
{
    return !plugin || plugin->closed || plugin->removed || !plugin->engine || !plugin->engine->jit || !plugin->plugin;
}

const char *lljit_object_linking_layer_plugin_kind(
    lljit_object_linking_layer_plugin_t *plugin)
{
    if (!plugin)
        return "";
    return plugin->kind.c_str();
}

int lljit_object_linking_layer_plugin_remove(
    lljit_object_linking_layer_plugin_t *plugin,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *native_plugin = require_object_linking_layer_plugin(plugin, error);
    if (!native_plugin)
        return 0;
    plugin->layer->removePlugin(*native_plugin);
    plugin->removed = true;
    plugin->plugin.reset();
    return 1;
}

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

lljit_thread_safe_context_t *lljit_thread_safe_context_create(
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *context = new lljit_thread_safe_context;
    context->context = llvm::orc::ThreadSafeContext(std::make_unique<llvm::LLVMContext>());
    return context;
}

void lljit_thread_safe_context_destroy(lljit_thread_safe_context_t *context)
{
    delete context;
}

int lljit_thread_safe_context_is_closed(lljit_thread_safe_context_t *context)
{
    return !context || context->closed;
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

lljit_jit_target_machine_builder_t *lljit_jtmb_detect_host(lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!ensure_native_target(error))
        return nullptr;
    auto expected_jtmb = llvm::orc::JITTargetMachineBuilder::detectHost();
    if (!expected_jtmb)
    {
        set_error(error, expected_jtmb.takeError());
        return nullptr;
    }
    return new lljit_jit_target_machine_builder(std::move(*expected_jtmb));
}

lljit_jit_target_machine_builder_t *lljit_jtmb_create_for_triple(
    const char *triple,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!has_text(triple))
    {
        set_error(error, "target triple is empty");
        return nullptr;
    }
    return new lljit_jit_target_machine_builder(llvm::orc::JITTargetMachineBuilder(llvm::Triple(triple)));
}

void lljit_jtmb_destroy(lljit_jit_target_machine_builder_t *jtmb)
{
    delete jtmb;
}

const char *lljit_jtmb_target_triple(lljit_jit_target_machine_builder_t *jtmb)
{
    auto *builder = require_jtmb(jtmb, nullptr);
    if (!builder)
        return "";
    jtmb->target_triple_cache = builder->getTargetTriple().str();
    return jtmb->target_triple_cache.c_str();
}

const char *lljit_jtmb_cpu(lljit_jit_target_machine_builder_t *jtmb)
{
    auto *builder = require_jtmb(jtmb, nullptr);
    if (!builder)
        return "";
    return builder->getCPU().c_str();
}

const char *lljit_jtmb_features(lljit_jit_target_machine_builder_t *jtmb)
{
    auto *builder = require_jtmb(jtmb, nullptr);
    if (!builder)
        return "";
    jtmb->features_cache = builder->getFeatures().getString();
    return jtmb->features_cache.c_str();
}

const char *lljit_jtmb_relocation_model(lljit_jit_target_machine_builder_t *jtmb)
{
    auto *builder = require_jtmb(jtmb, nullptr);
    if (!builder)
        return "";
    const auto &model = builder->getRelocationModel();
    jtmb->relocation_model_cache = model ? relocation_model_name(*model) : "";
    return jtmb->relocation_model_cache.c_str();
}

const char *lljit_jtmb_code_model(lljit_jit_target_machine_builder_t *jtmb)
{
    auto *builder = require_jtmb(jtmb, nullptr);
    if (!builder)
        return "";
    const auto &model = builder->getCodeModel();
    jtmb->code_model_cache = model ? code_model_name(*model) : "";
    return jtmb->code_model_cache.c_str();
}

lljit_target_options_t lljit_jtmb_target_options(lljit_jit_target_machine_builder_t *jtmb)
{
    auto *builder = require_jtmb(jtmb, nullptr);
    if (!builder)
        return {};
    return target_options_to_c(builder->getOptions(), jtmb);
}

int lljit_jtmb_set_cpu(
    lljit_jit_target_machine_builder_t *jtmb,
    const char *cpu,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *builder = require_jtmb(jtmb, error);
    if (!builder)
        return 0;
    builder->setCPU(has_text(cpu) ? cpu : "");
    return 1;
}

int lljit_jtmb_set_features(
    lljit_jit_target_machine_builder_t *jtmb,
    const char *features,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *builder = require_jtmb(jtmb, error);
    if (!builder)
        return 0;
    builder->setFeatures(has_text(features) ? features : "");
    return 1;
}

int lljit_jtmb_add_features(
    lljit_jit_target_machine_builder_t *jtmb,
    const char **features,
    uint64_t count,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *builder = require_jtmb(jtmb, error);
    if (!builder)
        return 0;
    if (!features || count == 0)
    {
        set_error(error, "feature list is empty");
        return 0;
    }

    std::vector<std::string> feature_vector;
    feature_vector.reserve(static_cast<size_t>(count));
    for (uint64_t i = 0; i < count; ++i)
    {
        if (!has_text(features[i]))
        {
            set_error(error, "feature name is empty");
            return 0;
        }
        feature_vector.emplace_back(features[i]);
    }
    builder->addFeatures(feature_vector);
    return 1;
}

int lljit_jtmb_set_codegen_opt_level(
    lljit_jit_target_machine_builder_t *jtmb,
    int opt_level,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *builder = require_jtmb(jtmb, error);
    if (!builder)
        return 0;
    builder->setCodeGenOptLevel(codegen_opt_level(opt_level));
    return 1;
}

int lljit_jtmb_set_relocation_model(
    lljit_jit_target_machine_builder_t *jtmb,
    const char *model,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *builder = require_jtmb(jtmb, error);
    if (!builder)
        return 0;
    if (!has_text(model))
    {
        builder->setRelocationModel(std::nullopt);
        return 1;
    }
    auto parsed = parse_relocation_model(model, error);
    if (!parsed)
        return 0;
    builder->setRelocationModel(*parsed);
    return 1;
}

int lljit_jtmb_set_code_model(
    lljit_jit_target_machine_builder_t *jtmb,
    const char *model,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *builder = require_jtmb(jtmb, error);
    if (!builder)
        return 0;
    if (!has_text(model))
    {
        builder->setCodeModel(std::nullopt);
        return 1;
    }
    auto parsed = parse_code_model(model, error);
    if (!parsed)
        return 0;
    builder->setCodeModel(*parsed);
    return 1;
}

int lljit_jtmb_set_target_options(
    lljit_jit_target_machine_builder_t *jtmb,
    const lljit_target_options_t *options,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *builder = require_jtmb(jtmb, error);
    if (!builder)
        return 0;
    if (!options)
    {
        set_error(error, "TargetOptions input is null");
        return 0;
    }

    llvm::TargetOptions updated = builder->getOptions();
    if (!apply_c_target_options(updated, *options, error))
        return 0;
    builder->setOptions(std::move(updated));
    return 1;
}

lljit_result_string_t lljit_jtmb_default_data_layout(
    lljit_jit_target_machine_builder_t *jtmb)
{
    if (!ensure_native_target(nullptr))
        return {0, nullptr, new lljit_error{"failed to initialize LLVM native target"}};
    auto *builder = require_jtmb(jtmb, nullptr);
    if (!builder)
        return {0, nullptr, new lljit_error{"JITTargetMachineBuilder handle is null"}};
    auto expected_layout = builder->getDefaultDataLayoutForTarget();
    if (!expected_layout)
        return {0, nullptr, make_lljit_error_ptr(expected_layout.takeError())};
    return {1, copy_c_string(expected_layout->getStringRepresentation()), nullptr};
}

int lljit_jtmb_create_target_machine(
    lljit_jit_target_machine_builder_t *jtmb,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!ensure_native_target(error))
        return 0;
    auto *builder = require_jtmb(jtmb, error);
    if (!builder)
        return 0;
    auto expected_target_machine = builder->createTargetMachine();
    if (!expected_target_machine)
    {
        set_error(error, expected_target_machine.takeError());
        return 0;
    }
    return 1;
}

lljit_mangle_and_interner_t *lljit_mangle_and_interner_create(
    lljit_execution_session_t *session,
    const char *data_layout,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!require_execution_session(session, error))
        return nullptr;
    if (!has_text(data_layout))
    {
        set_error(error, "data layout is empty");
        return nullptr;
    }
    return new lljit_mangle_and_interner(session, llvm::DataLayout(data_layout), false);
}

void lljit_mangle_and_interner_destroy(lljit_mangle_and_interner_t *mangler)
{
    if (!mangler)
        return;
    mangler->closed = true;
    mangler->mangler.reset();
    if (mangler->owns_session_wrapper)
        lljit_execution_session_destroy(mangler->session);
    delete mangler;
}

lljit_result_string_t lljit_mangle_and_interner_mangle(
    lljit_mangle_and_interner_t *mangler,
    const char *symbol)
{
    if (!has_text(symbol))
        return {0, nullptr, new lljit_error{"symbol name is empty"}};
    auto *native_mangler = require_mangler(mangler, nullptr);
    if (!native_mangler)
        return {0, nullptr, new lljit_error{"MangleAndInterner handle is null or closed"}};
    auto interned = (*native_mangler)(symbol);
    return {1, copy_c_string((*interned).str()), nullptr};
}

lljit_cxx_runtime_overrides_t *lljit_cxx_runtime_overrides_create(void)
{
    return new lljit_cxx_runtime_overrides;
}

void lljit_cxx_runtime_overrides_destroy(lljit_cxx_runtime_overrides_t *overrides)
{
    if (!overrides)
        return;
    overrides->closed = true;
    delete overrides;
}

int lljit_cxx_runtime_overrides_enable(
    lljit_cxx_runtime_overrides_t *overrides,
    lljit_jitdylib_t *jitdylib,
    lljit_mangle_and_interner_t *mangler,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *native_overrides = require_cxx_runtime_overrides(overrides, error);
    if (!native_overrides)
        return 0;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return 0;
    auto *native_mangler = require_mangler(mangler, error);
    if (!native_mangler)
        return 0;
    if (jitdylib->engine != mangler->session->engine)
    {
        set_error(error, "MangleAndInterner belongs to a different engine");
        return 0;
    }
    if (auto enable_error = native_overrides->enable(*jd, *native_mangler))
    {
        set_error(error, std::move(enable_error));
        return 0;
    }
    return 1;
}

int lljit_cxx_runtime_overrides_run_destructors(
    lljit_cxx_runtime_overrides_t *overrides,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *native_overrides = require_cxx_runtime_overrides(overrides, error);
    if (!native_overrides)
        return 0;
    native_overrides->runDestructors();
    return 1;
}

lljit_ctor_dtor_runner_t *lljit_ctor_dtor_runner_create(
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *jd = require_jitdylib(jitdylib, error);
    if (!jd)
        return nullptr;

    auto *runner = new lljit_ctor_dtor_runner;
    runner->engine = jitdylib->engine;
    runner->jd = jd;
    runner->runner = std::make_unique<llvm::orc::CtorDtorRunner>(*jd);
    return runner;
}

void lljit_ctor_dtor_runner_destroy(lljit_ctor_dtor_runner_t *runner)
{
    if (!runner)
        return;
    runner->closed = true;
    runner->runner.reset();
    delete runner;
}

int lljit_ctor_dtor_runner_add_constructors(
    lljit_ctor_dtor_runner_t *runner,
    lljit_thread_safe_module_t *module,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *native_runner = require_ctor_dtor_runner(runner, error);
    if (!native_runner)
        return 0;
    if (!module || module->consumed || !module->module)
    {
        set_error(error, "ThreadSafeModule is null, consumed, or empty");
        return 0;
    }

    apply_engine_layout(runner->engine, module->module);
    module->module.withModuleDo([&](const llvm::Module &module_ref) {
        native_runner->add(llvm::orc::getConstructors(module_ref));
    });
    return 1;
}

int lljit_ctor_dtor_runner_add_destructors(
    lljit_ctor_dtor_runner_t *runner,
    lljit_thread_safe_module_t *module,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *native_runner = require_ctor_dtor_runner(runner, error);
    if (!native_runner)
        return 0;
    if (!module || module->consumed || !module->module)
    {
        set_error(error, "ThreadSafeModule is null, consumed, or empty");
        return 0;
    }

    apply_engine_layout(runner->engine, module->module);
    module->module.withModuleDo([&](const llvm::Module &module_ref) {
        native_runner->add(llvm::orc::getDestructors(module_ref));
    });
    return 1;
}

int lljit_ctor_dtor_runner_run(
    lljit_ctor_dtor_runner_t *runner,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto *native_runner = require_ctor_dtor_runner(runner, error);
    if (!native_runner)
        return 0;
    if (auto run_error = native_runner->run())
    {
        set_error(error, std::move(run_error));
        return 0;
    }
    return 1;
}

lljit_thread_safe_module_t *lljit_parse_ir_module(
    lljit_thread_safe_context_t *context,
    const char *source_name,
    const char *ir,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto expected_module = parse_ir_module_with_context(context, source_name, ir);
    if (!expected_module)
    {
        set_error(error, expected_module.takeError());
        return nullptr;
    }
    return new lljit_thread_safe_module{std::move(*expected_module), has_text(source_name) ? source_name : "", false};
}

lljit_thread_safe_module_t *lljit_parse_bitcode_module(
    lljit_thread_safe_context_t *context,
    const char *source_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    auto expected_module = parse_bitcode_module_with_context(context, source_name, data, size);
    if (!expected_module)
    {
        set_error(error, expected_module.takeError());
        return nullptr;
    }
    return new lljit_thread_safe_module{std::move(*expected_module), has_text(source_name) ? source_name : "", false};
}

void lljit_thread_safe_module_destroy(lljit_thread_safe_module_t *module)
{
    delete module;
}

const char *lljit_thread_safe_module_source_name(lljit_thread_safe_module_t *module)
{
    if (!module)
        return "";
    return module->source_name.c_str();
}

int lljit_thread_safe_module_is_consumed(lljit_thread_safe_module_t *module)
{
    return !module || module->consumed || !module->module;
}

int lljit_jitdylib_add_thread_safe_module(
    lljit_jitdylib_t *jitdylib,
    lljit_thread_safe_module_t *module,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    return add_owned_thread_safe_module(jitdylib, module, tracker, error);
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

int lljit_lazy_jitdylib_add_thread_safe_module(
    lljit_jitdylib_t *jitdylib,
    lljit_thread_safe_module_t *module,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    return add_owned_lazy_thread_safe_module(jitdylib, module, error);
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

lljit_result_string_t lljit_inspect_object(const char *data, uint64_t size)
{
    if (!data)
        return {0, nullptr, new lljit_error{"object bytes input is null"}};
    try
    {
        auto buffer = make_buffer(data, size, "<lljit-object>");
        auto expected_object = llvm::object::ObjectFile::createObjectFile(buffer->getMemBufferRef());
        if (!expected_object)
            return {0, nullptr, make_lljit_error_ptr(expected_object.takeError())};
        return {1, copy_c_string(inspect_object_file(**expected_object)), nullptr};
    }
    catch (const std::exception &ex)
    {
        return {0, nullptr, exception_error("object inspection failed: ", ex)};
    }
    catch (...)
    {
        return {0, nullptr, unknown_exception_error("object inspection failed with unknown exception")};
    }
}

lljit_result_string_t lljit_inspect_object_file(const char *path)
{
    if (!has_text(path))
        return {0, nullptr, new lljit_error{"object file path is empty"}};
    try
    {
        auto expected_object = llvm::object::ObjectFile::createObjectFile(path);
        if (!expected_object)
            return {0, nullptr, make_lljit_error_ptr(expected_object.takeError())};
        return {1, copy_c_string(inspect_object_file(*expected_object->getBinary())), nullptr};
    }
    catch (const std::exception &ex)
    {
        return {0, nullptr, exception_error("object file inspection failed: ", ex)};
    }
    catch (...)
    {
        return {0, nullptr, unknown_exception_error("object file inspection failed with unknown exception")};
    }
}

}
