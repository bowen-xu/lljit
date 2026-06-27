#include "c_api_internal.h"

#include <memory>
#include <optional>
#include <string>

#include "llvm/IR/LegacyPassManager.h"
#include "llvm/IR/LLVMContext.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Verifier.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Passes/OptimizationLevel.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Support/CodeGen.h"
#include "llvm/Support/MemoryBuffer.h"
#include "llvm/Support/SourceMgr.h"
#include "llvm/Support/raw_ostream.h"
#include "llvm/Target/TargetMachine.h"
#include "llvm/TargetParser/Host.h"
#include "llvm/TargetParser/Triple.h"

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
    int opt_level,
    bool object_emission)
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

namespace
{

llvm::OptimizationLevel optimization_level_from_int(int opt_level)
{
    if (opt_level == 2)
        return llvm::OptimizationLevel::O2;
    if (opt_level == 3)
        return llvm::OptimizationLevel::O3;
    return llvm::OptimizationLevel::O1;
}

} // namespace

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
