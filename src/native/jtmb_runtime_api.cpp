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

} // extern "C"
