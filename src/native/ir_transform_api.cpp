#include "c_api_internal.h"

#include <algorithm>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include "llvm/ADT/SmallVector.h"
#include "llvm/IR/LegacyPassManager.h"
#include "llvm/IR/LLVMContext.h"
#include "llvm/IR/Module.h"
#include "llvm/Linker/Linker.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/CodeGen.h"
#include "llvm/Support/TargetSelect.h"
#include "llvm/Support/raw_ostream.h"
#include "llvm/Target/TargetMachine.h"

extern "C" {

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

} // extern "C"
