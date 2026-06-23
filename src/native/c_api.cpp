#include "c_api.h"

#include <memory>
#include <mutex>
#include <string>

#include "llvm/Config/llvm-config.h"
#include "llvm/ExecutionEngine/Orc/LLJIT.h"
#include "llvm/IR/LLVMContext.h"
#include "llvm/IR/Module.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/Support/Error.h"
#include "llvm/Support/MemoryBuffer.h"
#include "llvm/Support/SourceMgr.h"
#include "llvm/Support/TargetSelect.h"
#include "llvm/TargetParser/Host.h"

#ifndef LLJIT_NATIVE_VERSION
#define LLJIT_NATIVE_VERSION "0.0.0"
#endif

struct lljit_error
{
    std::string message;
};

struct lljit_engine
{
    std::unique_ptr<llvm::orc::LLJIT> jit;
};

namespace
{

void set_error(lljit_error_t **out, std::string message)
{
    if (!out)
        return;
    *out = new lljit_error{std::move(message)};
}

void set_error(lljit_error_t **out, llvm::Error error)
{
    set_error(out, llvm::toString(std::move(error)));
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

} // namespace

extern "C" {

uint32_t lljit_native_abi_version(void)
{
    return 1;
}

const char *lljit_native_package_version(void)
{
    return LLJIT_NATIVE_VERSION;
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

const char *lljit_error_message(const lljit_error_t *error)
{
    if (!error)
        return "";
    return error->message.c_str();
}

void lljit_error_destroy(lljit_error_t *error)
{
    delete error;
}

lljit_engine_t *lljit_engine_create(lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!ensure_native_target(error))
        return nullptr;

    auto expected_jit = llvm::orc::LLJITBuilder().create();
    if (!expected_jit)
    {
        set_error(error, expected_jit.takeError());
        return nullptr;
    }

    auto *engine = new lljit_engine;
    engine->jit = std::move(*expected_jit);
    return engine;
}

void lljit_engine_destroy(lljit_engine_t *engine)
{
    delete engine;
}

int lljit_engine_add_ir(
    lljit_engine_t *engine,
    const char *module_name,
    const char *ir,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!engine || !engine->jit)
    {
        set_error(error, "lljit engine is null or closed");
        return 0;
    }
    if (!ir)
    {
        set_error(error, "LLVM IR input is null");
        return 0;
    }

    auto context = std::make_unique<llvm::LLVMContext>();
    llvm::SMDiagnostic diagnostic;
    const char *buffer_name = module_name && module_name[0] ? module_name : "<lljit-ir>";
    auto buffer = llvm::MemoryBuffer::getMemBuffer(llvm::StringRef(ir), buffer_name, false);
    auto module = llvm::parseIR(buffer->getMemBufferRef(), diagnostic, *context);
    if (!module)
    {
        set_error(error, diagnostic_to_string(diagnostic));
        return 0;
    }

    module->setDataLayout(engine->jit->getDataLayout());
    if (module->getTargetTriple().empty())
        module->setTargetTriple(llvm::Triple(engine->jit->getTargetTriple().str()));

    llvm::orc::ThreadSafeModule tsm(std::move(module), std::move(context));
    if (auto add_error = engine->jit->addIRModule(std::move(tsm)))
    {
        set_error(error, std::move(add_error));
        return 0;
    }
    return 1;
}

lljit_result_u64_t lljit_engine_lookup(lljit_engine_t *engine, const char *symbol)
{
    if (!engine || !engine->jit)
        return {0, 0, new lljit_error{"lljit engine is null or closed"}};
    if (!symbol)
        return {0, 0, new lljit_error{"symbol name is null"}};

    auto expected_addr = engine->jit->lookup(symbol);
    if (!expected_addr)
        return {0, 0, new lljit_error{llvm::toString(expected_addr.takeError())}};
    return {1, expected_addr->getValue(), nullptr};
}

}
