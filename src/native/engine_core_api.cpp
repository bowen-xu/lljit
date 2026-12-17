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

int emit_dwarf_unwind_to_c(llvm::EmitDwarfUnwindType value)
{
    switch (value)
    {
    case llvm::EmitDwarfUnwindType::Always:
        return 0;
    case llvm::EmitDwarfUnwindType::NoCompactUnwind:
        return 1;
    case llvm::EmitDwarfUnwindType::Default:
        return 2;
#if LLVM_VERSION_MAJOR >= 23
    case llvm::EmitDwarfUnwindType::DwarfOnly:
        return 3;
#endif
    }
    return static_cast<int>(value);
}

bool emit_dwarf_unwind_from_c(
    int value,
    llvm::EmitDwarfUnwindType &out,
    lljit_error_t **error)
{
    switch (value)
    {
    case 0:
        out = llvm::EmitDwarfUnwindType::Always;
        return true;
    case 1:
        out = llvm::EmitDwarfUnwindType::NoCompactUnwind;
        return true;
    case 2:
        out = llvm::EmitDwarfUnwindType::Default;
        return true;
#if LLVM_VERSION_MAJOR >= 23
    case 3:
        out = llvm::EmitDwarfUnwindType::DwarfOnly;
        return true;
#endif
    default:
#if LLVM_VERSION_MAJOR >= 23
        set_error(error, "EmitDwarfUnwind must be between 0 and 3");
#else
        set_error(error, "EmitDwarfUnwind must be between 0 and 2");
#endif
        return false;
    }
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
        emit_dwarf_unwind_to_c(options.EmitDwarfUnwind),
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
    llvm::EmitDwarfUnwindType emit_dwarf_unwind = llvm::EmitDwarfUnwindType::Default;
    if (!emit_dwarf_unwind_from_c(input.emit_dwarf_unwind, emit_dwarf_unwind, error) ||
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
    options.EmitDwarfUnwind = emit_dwarf_unwind;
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
#if LLVM_VERSION_MAJOR < 23
        options.NoInfsFPMath ? 1 : 0,
        options.NoNaNsFPMath ? 1 : 0,
#else
        0,
        0,
#endif
        options.NoTrappingFPMath ? 1 : 0,
#if LLVM_VERSION_MAJOR < 23
        options.NoSignedZerosFPMath ? 1 : 0,
#else
        0,
#endif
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
#if LLVM_VERSION_MAJOR < 23
        options.StackUsageOutput.c_str(),
#else
        "",
#endif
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
#if LLVM_VERSION_MAJOR < 23
    options.NoInfsFPMath = input.no_infs_fp_math != 0;
    options.NoNaNsFPMath = input.no_nans_fp_math != 0;
#endif
    options.NoTrappingFPMath = input.no_trapping_fp_math != 0;
#if LLVM_VERSION_MAJOR < 23
    options.NoSignedZerosFPMath = input.no_signed_zeros_fp_math != 0;
#endif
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
#if LLVM_VERSION_MAJOR < 23
    options.StackUsageOutput = input.stack_usage_output ? input.stack_usage_output : "";
#endif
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
#if LLVM_VERSION_MAJOR >= 23
        builder.setObjectLinkingLayerCreator(
            [](llvm::orc::ExecutionSession &execution_session,
               llvm::jitlink::JITLinkMemoryManager &memory_manager)
                -> llvm::Expected<std::unique_ptr<llvm::orc::ObjectLayer>> {
                return std::make_unique<llvm::orc::ObjectLinkingLayer>(
                    execution_session, memory_manager);
            });
#else
        builder.setObjectLinkingLayerCreator(
            [](llvm::orc::ExecutionSession &execution_session)
                -> llvm::Expected<std::unique_ptr<llvm::orc::ObjectLayer>> {
                return std::make_unique<llvm::orc::ObjectLinkingLayer>(execution_session);
            });
#endif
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

extern "C" {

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

} // extern "C"
