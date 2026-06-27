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

int lljit_lazy_jitdylib_add_thread_safe_module(
    lljit_jitdylib_t *jitdylib,
    lljit_thread_safe_module_t *module,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    return add_owned_lazy_thread_safe_module(jitdylib, module, error);
}

} // extern "C"
