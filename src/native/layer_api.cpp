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


} // namespace

extern "C" {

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

} // extern "C"
