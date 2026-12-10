#include "c_api_internal.h"

#include <memory>
#include <string>
#include <vector>

#include "llvm/BinaryFormat/Dwarf.h"
#include "llvm/IR/DIBuilder.h"
#include "llvm/IR/DataLayout.h"
#include "llvm/IR/DebugInfo.h"
#include "llvm/IR/DebugInfoMetadata.h"
#include "llvm/IR/DerivedTypes.h"
#include "llvm/IR/Function.h"
#include "llvm/IR/Module.h"
#include "llvm/Support/Casting.h"

namespace
{

bool validate_debug_builder(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_error_t **error)
{
    if (!debug_builder || !debug_builder->builder || !debug_builder->module ||
        !debug_builder->context || debug_builder->context->closed)
    {
        set_error(error, "Cy IR debug builder is null or closed");
        return false;
    }
    return true;
}

llvm::DIFile *resolve_di_file(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_cy_ir_di_scope_t *file_scope,
    lljit_error_t **error)
{
    if (!file_scope)
        return debug_builder->default_file;
    if (file_scope->context != debug_builder->context || !file_scope->scope)
    {
        set_error(error, "DIFile scope belongs to a different Cy IR context or is null");
        return nullptr;
    }
    if (auto *file = llvm::dyn_cast<llvm::DIFile>(file_scope->scope))
        return file;
    return file_scope->scope->getFile();
}

} // namespace

extern "C"
{

lljit_cy_ir_debug_builder_t *lljit_cy_ir_debug_builder_create(
    lljit_cy_ir_module_t *module,
    const char *filename,
    const char *directory,
    const char *producer,
    int is_optimized,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!module || !module->module || !module->context || module->context->closed)
    {
        set_error(error, "Cy IR module is null or closed");
        return nullptr;
    }

    llvm::Module &llvm_mod = *module->module;
    if (!llvm_mod.getModuleFlag("Dwarf Version"))
    {
        llvm_mod.addModuleFlag(llvm::Module::Warning, "Dwarf Version", 4);
    }
    if (!llvm_mod.getModuleFlag("Debug Info Version"))
    {
        llvm_mod.addModuleFlag(
            llvm::Module::Warning,
            "Debug Info Version",
            llvm::DEBUG_METADATA_VERSION);
    }

    auto holder = std::make_unique<lljit_cy_ir_debug_builder>();
    holder->context = module->context;
    holder->module = &llvm_mod;
    holder->builder = std::make_unique<llvm::DIBuilder>(llvm_mod);
    holder->default_file = holder->builder->createFile(
        has_text(filename) ? filename : "<cy>",
        has_text(directory) ? directory : ".");
    holder->compile_unit = holder->builder->createCompileUnit(
        llvm::DISourceLanguageName(llvm::dwarf::DW_LANG_C99),
        holder->default_file,
        has_text(producer) ? producer : "cyc",
        is_optimized != 0,
        "",
        0);
    return holder.release();
}

int lljit_cy_ir_debug_builder_finalize(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!validate_debug_builder(debug_builder, error))
        return 0;
    if (!debug_builder->finalized)
    {
        debug_builder->builder->finalize();
        debug_builder->finalized = true;
    }
    return 1;
}

void lljit_cy_ir_debug_builder_destroy(lljit_cy_ir_debug_builder_t *debug_builder)
{
    delete debug_builder;
}

void lljit_cy_ir_di_scope_destroy(lljit_cy_ir_di_scope_t *scope)
{
    delete scope;
}

void lljit_cy_ir_di_type_destroy(lljit_cy_ir_di_type_t *di_type)
{
    delete di_type;
}

lljit_cy_ir_di_scope_t *lljit_cy_ir_debug_default_file(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!validate_debug_builder(debug_builder, error))
        return nullptr;
    return new lljit_cy_ir_di_scope{debug_builder->context, debug_builder->default_file};
}

lljit_cy_ir_di_scope_t *lljit_cy_ir_debug_file(
    lljit_cy_ir_debug_builder_t *debug_builder,
    const char *filename,
    const char *directory,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!validate_debug_builder(debug_builder, error))
        return nullptr;
    llvm::DIFile *file = debug_builder->builder->createFile(
        has_text(filename) ? filename : "<cy>",
        has_text(directory) ? directory : ".");
    return new lljit_cy_ir_di_scope{debug_builder->context, file};
}

lljit_cy_ir_di_type_t *lljit_cy_ir_debug_basic_type(
    lljit_cy_ir_debug_builder_t *debug_builder,
    const char *name,
    uint64_t size_in_bits,
    uint32_t dwarf_encoding,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!validate_debug_builder(debug_builder, error))
        return nullptr;
    if (!has_text(name))
    {
        set_error(error, "DWARF basic type requires a non-empty name");
        return nullptr;
    }
    llvm::DIBasicType *basic_ty = debug_builder->builder->createBasicType(
        name,
        size_in_bits,
        dwarf_encoding);
    return new lljit_cy_ir_di_type{debug_builder->context, basic_ty};
}

lljit_cy_ir_di_type_t *lljit_cy_ir_debug_pointer_type(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_cy_ir_di_type_t *pointee_type,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!validate_debug_builder(debug_builder, error))
        return nullptr;
    if (pointee_type && pointee_type->context != debug_builder->context)
    {
        set_error(error, "pointee DIType belongs to a different Cy IR context");
        return nullptr;
    }
    const llvm::DataLayout &dl = debug_builder->module->getDataLayout();
    const uint64_t ptr_bits = dl.getPointerSizeInBits(0);
    const uint32_t ptr_align_bits = static_cast<uint32_t>(dl.getPointerABIAlignment(0).value() * 8);
    llvm::DIDerivedType *ptr_ty = debug_builder->builder->createPointerType(
        pointee_type ? pointee_type->type : nullptr,
        ptr_bits,
        ptr_align_bits,
        std::nullopt,
        has_text(name) ? name : "");
    return new lljit_cy_ir_di_type{debug_builder->context, ptr_ty};
}

lljit_cy_ir_di_type_t *lljit_cy_ir_debug_array_type(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_cy_ir_di_type_t *element_type,
    uint64_t element_count,
    lljit_cy_ir_type_t *ir_array_type,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!validate_debug_builder(debug_builder, error))
        return nullptr;
    if (!element_type || !element_type->type || element_type->context != debug_builder->context)
    {
        set_error(error, "array element DIType is null or belongs to a different Cy IR context");
        return nullptr;
    }
    if (!ir_array_type || !ir_array_type->type || ir_array_type->context != debug_builder->context)
    {
        set_error(error, "array IR type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    const llvm::DataLayout &dl = debug_builder->module->getDataLayout();
    const uint64_t size_in_bits = dl.getTypeAllocSizeInBits(ir_array_type->type);
    const uint32_t align_in_bits =
        static_cast<uint32_t>(dl.getABITypeAlign(ir_array_type->type).value() * 8);
    llvm::Metadata *subrange = debug_builder->builder->getOrCreateSubrange(
        0,
        static_cast<int64_t>(element_count));
    llvm::DINodeArray subscripts = debug_builder->builder->getOrCreateArray({subrange});
    llvm::DICompositeType *arr_ty = debug_builder->builder->createArrayType(
        size_in_bits,
        align_in_bits,
        element_type->type,
        subscripts);
    return new lljit_cy_ir_di_type{debug_builder->context, arr_ty};
}

lljit_cy_ir_di_type_t *lljit_cy_ir_debug_struct_type(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_cy_ir_di_scope_t *file_scope,
    const char *name,
    uint32_t line,
    lljit_cy_ir_type_t *ir_struct_type,
    const char **member_names,
    lljit_cy_ir_di_type_t **member_types,
    uint64_t member_count,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!validate_debug_builder(debug_builder, error))
        return nullptr;
    llvm::DIFile *file = resolve_di_file(debug_builder, file_scope, error);
    if (!file)
        return nullptr;
    if (!ir_struct_type || !ir_struct_type->type || ir_struct_type->context != debug_builder->context)
    {
        set_error(error, "struct IR type is null or belongs to a different Cy IR context");
        return nullptr;
    }
    auto *llvm_struct = llvm::dyn_cast<llvm::StructType>(ir_struct_type->type);
    if (!llvm_struct || llvm_struct->isOpaque())
    {
        set_error(error, "struct IR type handle must be a sized non-opaque LLVM StructType");
        return nullptr;
    }
    if (member_count > llvm_struct->getNumElements())
    {
        set_error(error, "DWARF struct member_count exceeds LLVM StructType element count");
        return nullptr;
    }
    if (member_count > 0 && (!member_names || !member_types))
    {
        set_error(error, "member_names and member_types are required when member_count > 0");
        return nullptr;
    }

    const llvm::DataLayout &dl = debug_builder->module->getDataLayout();
    const llvm::StructLayout *layout = dl.getStructLayout(llvm_struct);
    const uint64_t struct_size_bits = layout->getSizeInBits();
    const uint32_t struct_align_bits = static_cast<uint32_t>(layout->getAlignment().value() * 8);

    std::vector<llvm::Metadata *> elements;
    elements.reserve(static_cast<size_t>(member_count));
    for (uint64_t idx = 0; idx < member_count; ++idx)
    {
        lljit_cy_ir_di_type_t *member_di = member_types[idx];
        if (!member_di || !member_di->type || member_di->context != debug_builder->context)
        {
            set_error(error, "struct member DIType is null or belongs to a different Cy IR context");
            return nullptr;
        }
        llvm::Type *elem_ir_ty = llvm_struct->getElementType(static_cast<unsigned>(idx));
        const uint64_t elem_size_bits = dl.getTypeAllocSizeInBits(elem_ir_ty);
        const uint32_t elem_align_bits =
            static_cast<uint32_t>(dl.getABITypeAlign(elem_ir_ty).value() * 8);
        const uint64_t elem_offset_bits = layout->getElementOffsetInBits(static_cast<unsigned>(idx));
        const char *field_name = (member_names[idx] && member_names[idx][0] != '\0')
            ? member_names[idx]
            : "_field";
        llvm::DIDerivedType *member = debug_builder->builder->createMemberType(
            file,
            field_name,
            file,
            line,
            elem_size_bits,
            elem_align_bits,
            elem_offset_bits,
            llvm::DINode::FlagZero,
            member_di->type);
        elements.push_back(member);
    }

    llvm::DICompositeType *composite = debug_builder->builder->createStructType(
        file,
        has_text(name) ? name : "cy_struct",
        file,
        line,
        struct_size_bits,
        struct_align_bits,
        llvm::DINode::FlagZero,
        nullptr,
        debug_builder->builder->getOrCreateArray(elements));
    return new lljit_cy_ir_di_type{debug_builder->context, composite};
}

lljit_cy_ir_di_scope_t *lljit_cy_ir_debug_function(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_cy_ir_di_scope_t *file_scope,
    lljit_cy_ir_value_t *function_value,
    const char *name,
    const char *linkage_name,
    uint32_t line,
    uint32_t scope_line,
    lljit_cy_ir_di_type_t *return_type,
    lljit_cy_ir_di_type_t **param_types,
    uint64_t param_count,
    int is_local_to_unit,
    int is_optimized,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!validate_debug_builder(debug_builder, error))
        return nullptr;
    llvm::DIFile *file = resolve_di_file(debug_builder, file_scope, error);
    if (!file)
        return nullptr;
    if (!function_value || !function_value->value || function_value->context != debug_builder->context)
    {
        set_error(error, "function handle is null or belongs to a different Cy IR context");
        return nullptr;
    }
    auto *llvm_func = llvm::dyn_cast<llvm::Function>(function_value->value);
    if (!llvm_func)
    {
        set_error(error, "value handle does not wrap an llvm::Function");
        return nullptr;
    }
    if (return_type && return_type->context != debug_builder->context)
    {
        set_error(error, "return DIType belongs to a different Cy IR context");
        return nullptr;
    }
    if (param_count > 0 && !param_types)
    {
        set_error(error, "param_types array is required when param_count > 0");
        return nullptr;
    }

    std::vector<llvm::Metadata *> signature_types;
    signature_types.reserve(static_cast<size_t>(param_count) + 1);
    signature_types.push_back(return_type ? return_type->type : nullptr);
    for (uint64_t idx = 0; idx < param_count; ++idx)
    {
        lljit_cy_ir_di_type_t *param_di = param_types[idx];
        if (param_di && param_di->context != debug_builder->context)
        {
            set_error(error, "parameter DIType belongs to a different Cy IR context");
            return nullptr;
        }
        signature_types.push_back(param_di ? param_di->type : nullptr);
    }

    llvm::DISubroutineType *subroutine_ty = debug_builder->builder->createSubroutineType(
        debug_builder->builder->getOrCreateTypeArray(signature_types));
    llvm::DISubprogram::DISPFlags sp_flags = llvm::DISubprogram::SPFlagDefinition;
    if (is_local_to_unit != 0)
        sp_flags |= llvm::DISubprogram::SPFlagLocalToUnit;
    if (is_optimized != 0)
        sp_flags |= llvm::DISubprogram::SPFlagOptimized;

    const std::string display_name = has_text(name) ? name : llvm_func->getName().str();
    const std::string mangled = has_text(linkage_name) ? linkage_name : llvm_func->getName().str();
    llvm::DISubprogram *subprogram = debug_builder->builder->createFunction(
        file,
        display_name,
        mangled,
        file,
        line,
        subroutine_ty,
        scope_line,
        llvm::DINode::FlagPrototyped,
        sp_flags);
    llvm_func->setSubprogram(subprogram);
    return new lljit_cy_ir_di_scope{debug_builder->context, subprogram};
}

int lljit_cy_ir_builder_set_debug_location(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_di_scope_t *local_scope,
    uint32_t line,
    uint32_t column,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return 0;
    }
    if (!local_scope || !local_scope->scope || local_scope->context != builder->context)
    {
        set_error(error, "DILocalScope is null or belongs to a different Cy IR context");
        return 0;
    }
    auto *di_local_scope = llvm::dyn_cast<llvm::DILocalScope>(local_scope->scope);
    if (!di_local_scope)
    {
        set_error(error, "DIScope handle is not a valid DILocalScope (e.g. DISubprogram)");
        return 0;
    }
    const uint32_t effective_col = (line == 0) ? 0 : column;
    builder->builder->SetCurrentDebugLocation(
        llvm::DILocation::get(builder->context->context, line, effective_col, di_local_scope));
    return 1;
}

int lljit_cy_ir_builder_clear_debug_location(
    lljit_cy_ir_builder_t *builder,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!builder || !builder->builder || !builder->context || builder->context->closed)
    {
        set_error(error, "Cy IR builder is null or closed");
        return 0;
    }
    builder->builder->SetCurrentDebugLocation(llvm::DebugLoc());
    return 1;
}

int lljit_cy_ir_debug_declare_local(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_cy_ir_di_scope_t *local_scope,
    lljit_cy_ir_di_scope_t *file_scope,
    lljit_cy_ir_value_t *storage_value,
    lljit_cy_ir_block_t *insert_block,
    const char *name,
    uint32_t line,
    uint32_t arg_index_1based,
    lljit_cy_ir_di_type_t *var_type,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!validate_debug_builder(debug_builder, error))
        return 0;
    if (!local_scope || !local_scope->scope || local_scope->context != debug_builder->context)
    {
        set_error(error, "local DIScope is null or belongs to a different Cy IR context");
        return 0;
    }
    auto *di_local_scope = llvm::dyn_cast<llvm::DILocalScope>(local_scope->scope);
    if (!di_local_scope)
    {
        set_error(error, "local DIScope handle is not a valid DILocalScope");
        return 0;
    }
    llvm::DIFile *file = resolve_di_file(debug_builder, file_scope, error);
    if (!file)
        return 0;
    if (!storage_value || !storage_value->value || storage_value->context != debug_builder->context)
    {
        set_error(error, "storage value is null or belongs to a different Cy IR context");
        return 0;
    }
    if (!insert_block || !insert_block->block || insert_block->context != debug_builder->context)
    {
        set_error(error, "insert basic block is null or belongs to a different Cy IR context");
        return 0;
    }
    if (!var_type || !var_type->type || var_type->context != debug_builder->context)
    {
        set_error(error, "variable DIType is null or belongs to a different Cy IR context");
        return 0;
    }
    if (!has_text(name))
    {
        set_error(error, "DWARF local variable requires a non-empty name");
        return 0;
    }

    llvm::DILocalVariable *var_info = nullptr;
    if (arg_index_1based > 0)
    {
        var_info = debug_builder->builder->createParameterVariable(
            di_local_scope,
            name,
            arg_index_1based,
            file,
            line,
            var_type->type,
            true);
    }
    else
    {
        var_info = debug_builder->builder->createAutoVariable(
            di_local_scope,
            name,
            file,
            line,
            var_type->type,
            true);
    }
    const llvm::DILocation *decl_loc =
        llvm::DILocation::get(debug_builder->context->context, line, 0, di_local_scope);
    debug_builder->builder->insertDeclare(
        storage_value->value,
        var_info,
        debug_builder->builder->createExpression(),
        decl_loc,
        insert_block->block);
    return 1;
}

} // extern "C"
