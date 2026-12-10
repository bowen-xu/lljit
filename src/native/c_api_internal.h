#pragma once

#include "c_api.h"

#include <cstdint>
#include <atomic>
#include <memory>
#include <optional>
#include <sstream>
#include <string>
#include <vector>

#include "llvm/ADT/StringRef.h"
#include "llvm/IR/DataLayout.h"
#include "llvm/IR/DIBuilder.h"
#include "llvm/IR/DebugInfoMetadata.h"
#include "llvm/IR/BasicBlock.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/LLVMContext.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Type.h"
#include "llvm/IR/Value.h"
#include "llvm/ExecutionEngine/Orc/Core.h"
#include "llvm/ExecutionEngine/Orc/CompileUtils.h"
#include "llvm/ExecutionEngine/Orc/ExecutionUtils.h"
#include "llvm/ExecutionEngine/Orc/IndirectionUtils.h"
#include "llvm/ExecutionEngine/Orc/JITTargetMachineBuilder.h"
#include "llvm/ExecutionEngine/Orc/Layer.h"
#include "llvm/ExecutionEngine/Orc/LLJIT.h"
#include "llvm/ExecutionEngine/Orc/Mangling.h"
#include "llvm/ExecutionEngine/Orc/ObjectLinkingLayer.h"
#include "llvm/ExecutionEngine/ObjectCache.h"
#include "llvm/Support/MemoryBuffer.h"
#include "llvm/Support/Error.h"

namespace llvm
{
class LLVMContext;
class Module;
class TargetMachine;
class SMDiagnostic;
} // namespace llvm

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
    llvm::Type *return_pointee_type = nullptr;
    llvm::FunctionType *return_function_type = nullptr;
    std::vector<llvm::Type *> return_element_pointee_types;
    std::vector<llvm::FunctionType *> return_element_function_types;
    std::vector<llvm::Type *> param_pointee_types;
    std::vector<llvm::FunctionType *> param_function_types;
    std::vector<std::vector<llvm::Type *>> param_element_pointee_types;
    std::vector<std::vector<llvm::FunctionType *>> param_element_function_types;
    std::vector<llvm::Type *> element_pointee_types;
    std::vector<llvm::FunctionType *> element_function_types;
};

struct lljit_cy_ir_value
{
    lljit_cy_ir_context_t *context = nullptr;
    llvm::Value *value = nullptr;
    llvm::Type *pointee_type = nullptr;
    llvm::FunctionType *function_type = nullptr;
    llvm::Type *loaded_pointee_type = nullptr;
    llvm::FunctionType *loaded_function_type = nullptr;
    std::vector<llvm::Type *> loaded_pointee_element_pointee_types;
    std::vector<llvm::FunctionType *> loaded_pointee_element_function_types;
    llvm::Type *return_pointee_type = nullptr;
    llvm::FunctionType *return_function_type = nullptr;
    std::vector<llvm::Type *> return_element_pointee_types;
    std::vector<llvm::FunctionType *> return_element_function_types;
    std::vector<llvm::Type *> param_pointee_types;
    std::vector<llvm::FunctionType *> param_function_types;
    std::vector<std::vector<llvm::Type *>> param_element_pointee_types;
    std::vector<std::vector<llvm::FunctionType *>> param_element_function_types;
    std::vector<llvm::Type *> pointee_element_pointee_types;
    std::vector<llvm::FunctionType *> pointee_element_function_types;
    std::vector<llvm::Type *> element_pointee_types;
    std::vector<llvm::FunctionType *> element_function_types;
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

struct lljit_cy_ir_debug_builder
{
    lljit_cy_ir_context_t *context = nullptr;
    llvm::Module *module = nullptr;
    std::unique_ptr<llvm::DIBuilder> builder;
    llvm::DIFile *default_file = nullptr;
    llvm::DICompileUnit *compile_unit = nullptr;
    bool finalized = false;
};

struct lljit_cy_ir_di_scope
{
    lljit_cy_ir_context_t *context = nullptr;
    llvm::DIScope *scope = nullptr;
};

struct lljit_cy_ir_di_type
{
    lljit_cy_ir_context_t *context = nullptr;
    llvm::DIType *type = nullptr;
};

void append_error_message(std::string &message, const std::string &part);
lljit_error make_lljit_error(std::string message, uint32_t kind = LLJIT_ERROR_KIND_GENERIC);
lljit_error make_lljit_error(llvm::Error error);
lljit_error_t *make_lljit_error_ptr(std::string message, uint32_t kind = LLJIT_ERROR_KIND_GENERIC);
lljit_error_t *make_lljit_error_ptr(llvm::Error error);
void set_error(lljit_error_t **out, std::string message);
void set_error(lljit_error_t **out, llvm::Error error);

int ensure_native_target(lljit_error_t **error);
std::string diagnostic_to_string(const llvm::SMDiagnostic &diagnostic);
bool has_text(const char *value);

char *copy_c_string(const std::string &value);
char *copy_bytes(llvm::StringRef value);
void append_json_string(std::ostringstream &out, llvm::StringRef value);

llvm::Expected<std::unique_ptr<llvm::Module>> parse_text_ir_module(
    llvm::LLVMContext &context,
    const char *module_name,
    llvm::StringRef ir);
llvm::Error verify_module_error(const llvm::Module &module);
llvm::Expected<std::unique_ptr<llvm::TargetMachine>> create_target_machine_for_module(
    llvm::Module &module,
    int opt_level = 2,
    bool object_emission = false);
llvm::Error optimize_module_with_pass_builder(
    llvm::Module &module,
    llvm::TargetMachine &target_machine,
    int opt_level);
std::string module_to_string(llvm::Module &module);

llvm::JITSymbolFlags make_symbol_flags(int exported, int weak);
llvm::JITSymbolFlags make_symbol_flags_from_raw(uint32_t flags, uint32_t target_flags);
llvm::orc::SymbolStringPtr intern_symbol_name(lljit_engine_t *engine, const char *name, int mangle);
llvm::Expected<llvm::orc::SymbolAliasMap> make_symbol_alias_map(
    lljit_engine_t *engine,
    const char **alias_names,
    const char **aliasee_names,
    uint64_t alias_count,
    const uint32_t *flags,
    const uint32_t *target_flags,
    int mangle);
llvm::Expected<llvm::orc::SymbolAliasMap> make_symbol_alias_map_with_common_flags(
    lljit_engine_t *engine,
    const char **alias_names,
    const char **aliasee_names,
    uint64_t alias_count,
    int exported,
    int weak,
    int mangle);
lljit_result_symbol_t symbol_result_from_def(llvm::orc::ExecutorSymbolDef symbol);
std::string symbol_map_to_json(
    const std::vector<std::pair<std::string, llvm::orc::SymbolStringPtr>> &requested_symbols,
    const llvm::orc::SymbolMap &symbols);
std::string symbol_flags_map_to_json(
    const std::vector<std::pair<std::string, llvm::orc::SymbolStringPtr>> &requested_symbols,
    const llvm::orc::SymbolFlagsMap &symbols);
std::string jitdylib_names_string(const std::vector<llvm::orc::JITDylibSP> &jitdylibs);

llvm::orc::JITDylib *find_jitdylib(lljit_engine_t *engine, const char *name, lljit_error_t **error);
lljit_jitdylib_t *wrap_jitdylib(lljit_engine_t *engine, llvm::orc::JITDylib &jd);
llvm::orc::JITDylib *require_jitdylib(lljit_jitdylib_t *jitdylib, lljit_error_t **error);
llvm::orc::ExecutionSession *require_execution_session(lljit_execution_session_t *session, lljit_error_t **error);
llvm::orc::JITTargetMachineBuilder *require_jtmb(
    lljit_jit_target_machine_builder_t *jtmb,
    lljit_error_t **error);
llvm::orc::IndirectStubsManager *require_indirect_stubs_manager(
    lljit_indirect_stubs_manager_t *manager,
    lljit_error_t **error);
llvm::orc::LazyCallThroughManager *require_lazy_call_through_manager(
    lljit_lazy_call_through_manager_t *manager,
    lljit_error_t **error);
llvm::orc::MangleAndInterner *require_mangler(lljit_mangle_and_interner_t *mangler, lljit_error_t **error);
llvm::orc::LocalCXXRuntimeOverrides *require_cxx_runtime_overrides(
    lljit_cxx_runtime_overrides_t *overrides,
    lljit_error_t **error);
llvm::orc::CtorDtorRunner *require_ctor_dtor_runner(
    lljit_ctor_dtor_runner_t *runner,
    lljit_error_t **error);
llvm::orc::IRLayer *require_ir_layer(lljit_ir_layer_t *layer, lljit_error_t **error);
llvm::orc::ObjectLayer *require_object_layer(lljit_object_layer_t *layer, lljit_error_t **error);
llvm::orc::ObjectLinkingLayer *require_object_linking_layer(lljit_object_layer_t *layer, lljit_error_t **error);
llvm::orc::LinkGraphLinkingLayer::Plugin *require_object_linking_layer_plugin(
    lljit_object_linking_layer_plugin_t *plugin,
    lljit_error_t **error);
llvm::orc::IRCompileLayer::IRCompiler *require_ir_compiler(
    lljit_ir_compiler_t *compiler,
    lljit_error_t **error);

llvm::orc::ResourceTrackerSP tracker_or_default(
    lljit_jitdylib_t *jitdylib,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
llvm::orc::JITDylibSearchOrder make_search_order(
    const lljit_jitdylib_t **order,
    uint64_t count,
    lljit_engine_t *engine,
    lljit_error_t **error);
std::optional<llvm::orc::JITDylibLookupFlags> parse_jitdylib_lookup_flags(int flags, lljit_error_t **error);
std::optional<llvm::orc::SymbolLookupFlags> parse_symbol_lookup_flags(int flags, lljit_error_t **error);
std::optional<llvm::orc::LookupKind> parse_lookup_kind(int kind, lljit_error_t **error);
std::optional<llvm::orc::SymbolState> parse_symbol_state(int state, lljit_error_t **error);
llvm::orc::JITDylibSearchOrder make_search_order_with_flags(
    const lljit_jitdylib_t **order,
    const int *order_flags,
    uint64_t count,
    lljit_engine_t *engine,
    lljit_error_t **error);

std::unique_ptr<llvm::MemoryBuffer> make_buffer(const char *data, uint64_t size, const char *name);
void apply_engine_layout(lljit_engine_t *engine, llvm::orc::ThreadSafeModule &module);
llvm::Expected<llvm::orc::ThreadSafeModule> parse_ir_module_from_string(
    lljit_engine_t *engine,
    const char *module_name,
    llvm::StringRef ir);
llvm::Expected<llvm::orc::ThreadSafeModule> parse_ir_module(
    lljit_engine_t *engine,
    const char *module_name,
    const char *ir);
llvm::Expected<llvm::orc::ThreadSafeModule> parse_ir_module_with_context(
    lljit_thread_safe_context_t *context,
    const char *source_name,
    const char *ir);
llvm::Expected<llvm::orc::ThreadSafeModule> parse_bitcode_module(
    lljit_engine_t *engine,
    const char *module_name,
    const char *data,
    uint64_t size);
llvm::Expected<llvm::orc::ThreadSafeModule> parse_bitcode_module_with_context(
    lljit_thread_safe_context_t *context,
    const char *source_name,
    const char *data,
    uint64_t size);
int add_thread_safe_module(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    llvm::Expected<llvm::orc::ThreadSafeModule> expected_module,
    lljit_error_t **error);
int add_lazy_thread_safe_module(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    llvm::Expected<llvm::orc::ThreadSafeModule> expected_module,
    lljit_error_t **error);
int add_owned_thread_safe_module(
    lljit_jitdylib_t *jitdylib,
    lljit_thread_safe_module_t *module,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
int add_owned_lazy_thread_safe_module(
    lljit_jitdylib_t *jitdylib,
    lljit_thread_safe_module_t *module,
    lljit_error_t **error);
int add_expected_thread_safe_module(
    lljit_jitdylib_t *jitdylib,
    llvm::Expected<llvm::orc::ThreadSafeModule> expected_module,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);

llvm::orc::DynamicLibrarySearchGenerator::SymbolPredicate make_symbol_predicate(
    lljit_symbol_predicate_callback_t predicate,
    void *user_data);
int symbol_lookup_flags_to_c(llvm::orc::SymbolLookupFlags flags);
int jitdylib_lookup_flags_to_c(llvm::orc::JITDylibLookupFlags flags);
int lookup_kind_to_c(llvm::orc::LookupKind kind);

llvm::CodeGenOptLevel codegen_opt_level(int value);
std::string relocation_model_name(llvm::Reloc::Model model);
std::optional<llvm::Reloc::Model> parse_relocation_model(const char *model, lljit_error_t **error);
std::string code_model_name(llvm::CodeModel::Model model);
std::optional<llvm::CodeModel::Model> parse_code_model(const char *model, lljit_error_t **error);
lljit_target_options_t target_options_to_c(
    const llvm::TargetOptions &options,
    lljit_jit_target_machine_builder_t *jtmb = nullptr);
bool apply_c_target_options(llvm::TargetOptions &options, const lljit_target_options_t &input, lljit_error_t **error);
