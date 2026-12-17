#include "c_api_internal.h"

#include <exception>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include "llvm/Config/llvm-config.h"
#include "llvm/IR/BasicBlock.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/DerivedTypes.h"
#include "llvm/IR/Function.h"
#include "llvm/IR/GlobalVariable.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Verifier.h"
#include "llvm/Support/Casting.h"
#include "llvm/TargetParser/Host.h"
#include "llvm/TargetParser/Triple.h"

namespace
{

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

struct CyIRIndexedMetadata
{
    llvm::Type *loaded_pointee_type = nullptr;
    llvm::FunctionType *loaded_function_type = nullptr;
};

std::optional<uint64_t> cy_ir_constant_index(llvm::Value *value)
{
    auto *constant = llvm::dyn_cast_or_null<llvm::ConstantInt>(value);
    if (!constant || constant->isNegative())
        return std::nullopt;
    return constant->getZExtValue();
}

CyIRIndexedMetadata cy_ir_direct_element_metadata(
    llvm::Type *aggregate_type,
    const std::vector<llvm::Type *> &element_pointee_types,
    const std::vector<llvm::FunctionType *> &element_function_types,
    uint64_t index)
{
    CyIRIndexedMetadata result;
    if (auto *struct_type = llvm::dyn_cast_or_null<llvm::StructType>(aggregate_type))
    {
        if (index < struct_type->getNumElements())
        {
            if (index < element_pointee_types.size())
                result.loaded_pointee_type = element_pointee_types[static_cast<size_t>(index)];
            if (index < element_function_types.size())
                result.loaded_function_type = element_function_types[static_cast<size_t>(index)];
        }
        return result;
    }
    if (auto *array_type = llvm::dyn_cast_or_null<llvm::ArrayType>(aggregate_type))
    {
        if (index < array_type->getNumElements())
        {
            if (!element_pointee_types.empty())
                result.loaded_pointee_type = element_pointee_types.front();
            if (!element_function_types.empty())
                result.loaded_function_type = element_function_types.front();
        }
    }
    return result;
}

const std::vector<llvm::Type *> &empty_type_vector()
{
    static const std::vector<llvm::Type *> values;
    return values;
}

const std::vector<llvm::FunctionType *> &empty_function_type_vector()
{
    static const std::vector<llvm::FunctionType *> values;
    return values;
}

CyIRIndexedMetadata cy_ir_gep_result_metadata(
    lljit_cy_ir_value_t *base,
    const std::vector<llvm::Value *> &indices)
{
    if (!base || !base->pointee_type || indices.empty())
        return {};

    llvm::Type *current_type = base->pointee_type;
    const auto *current_element_pointees = &base->pointee_element_pointee_types;
    const auto *current_element_functions = &base->pointee_element_function_types;
    CyIRIndexedMetadata result;

    for (size_t index_pos = 0; index_pos < indices.size(); ++index_pos)
    {
        auto constant_index = cy_ir_constant_index(indices[index_pos]);
        if (!constant_index)
            return {};

        if (index_pos == 0)
        {
            if (*constant_index != 0)
                return {};
            continue;
        }

        result = cy_ir_direct_element_metadata(
            current_type,
            *current_element_pointees,
            *current_element_functions,
            *constant_index);

        if (auto *struct_type = llvm::dyn_cast_or_null<llvm::StructType>(current_type))
        {
            if (*constant_index >= struct_type->getNumElements())
                return {};
            current_type = struct_type->getElementType(static_cast<unsigned>(*constant_index));
        }
        else if (auto *array_type = llvm::dyn_cast_or_null<llvm::ArrayType>(current_type))
        {
            if (*constant_index >= array_type->getNumElements())
                return {};
            current_type = array_type->getElementType();
        }
        else
        {
            return {};
        }

        current_element_pointees = &empty_type_vector();
        current_element_functions = &empty_function_type_vector();
    }

    return result;
}

} // namespace

extern "C" {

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

lljit_result_u64_t lljit_cy_ir_type_element_count(
    lljit_cy_ir_type_t *type)
{
    if (!type || !type->type || !type->context || type->context->closed)
        return {0, 0, make_lljit_error_ptr("Cy IR type is null or closed")};
    if (auto *struct_type = llvm::dyn_cast<llvm::StructType>(type->type))
        return {1, struct_type->getNumElements(), nullptr};
    if (auto *array_type = llvm::dyn_cast<llvm::ArrayType>(type->type))
        return {1, array_type->getNumElements(), nullptr};
    return {0, 0, make_lljit_error_ptr("Cy IR type does not have elements")};
}

lljit_cy_ir_type_t *lljit_cy_ir_type_element_type(
    lljit_cy_ir_type_t *type,
    uint64_t index,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!type || !type->type || !type->context || type->context->closed)
    {
        set_error(error, "Cy IR type is null or closed");
        return nullptr;
    }
    llvm::Type *element_type = nullptr;
    llvm::Type *element_pointee_type = nullptr;
    llvm::FunctionType *element_function_metadata = nullptr;
    if (auto *struct_type = llvm::dyn_cast<llvm::StructType>(type->type))
    {
        if (index >= struct_type->getNumElements())
        {
            set_error(error, "struct element index is out of range");
            return nullptr;
        }
        element_type = struct_type->getElementType(static_cast<unsigned>(index));
        if (index < type->element_pointee_types.size())
            element_pointee_type = type->element_pointee_types[static_cast<size_t>(index)];
        if (index < type->element_function_types.size())
            element_function_metadata = type->element_function_types[static_cast<size_t>(index)];
    }
    else if (auto *array_type = llvm::dyn_cast<llvm::ArrayType>(type->type))
    {
        if (index >= array_type->getNumElements())
        {
            set_error(error, "array element index is out of range");
            return nullptr;
        }
        element_type = array_type->getElementType();
        if (!type->element_pointee_types.empty())
            element_pointee_type = type->element_pointee_types.front();
        if (!type->element_function_types.empty())
            element_function_metadata = type->element_function_types.front();
    }
    else
    {
        set_error(error, "Cy IR type does not have elements");
        return nullptr;
    }
    auto *element_function_type = llvm::dyn_cast<llvm::FunctionType>(element_type);
    return new lljit_cy_ir_type{
        type->context,
        element_type,
        element_pointee_type,
        element_function_metadata ? element_function_metadata : element_function_type,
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
    auto *result = new lljit_cy_ir_type{
        value->context,
        native_type,
        value->pointee_type,
        value->function_type ? value->function_type : native_function_type,
    };
    result->return_pointee_type = value->return_pointee_type;
    result->return_function_type = value->return_function_type;
    result->return_element_pointee_types = value->return_element_pointee_types;
    result->return_element_function_types = value->return_element_function_types;
    result->param_pointee_types = value->param_pointee_types;
    result->param_function_types = value->param_function_types;
    result->param_element_pointee_types = value->param_element_pointee_types;
    result->param_element_function_types = value->param_element_function_types;
    result->element_pointee_types = value->element_pointee_types;
    result->element_function_types = value->element_function_types;
    return result;
}

lljit_result_string_t lljit_cy_ir_value_name(lljit_cy_ir_value_t *value)
{
    if (!value || !value->value || !value->context || value->context->closed)
        return {0, nullptr, make_lljit_error_ptr("Cy IR value is null or closed")};
    return {1, copy_c_string(value->value->getName().str()), nullptr};
}

int lljit_cy_ir_value_set_name(
    lljit_cy_ir_value_t *value,
    const char *name,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!value || !value->value || !value->context || value->context->closed)
    {
        set_error(error, "Cy IR value is null or closed");
        return 0;
    }
    value->value->setName(has_text(name) ? name : "");
    return 1;
}

int lljit_cy_ir_function_is_declaration(lljit_cy_ir_value_t *function)
{
    if (!function || !function->value || !function->context || function->context->closed)
        return 0;
    auto *native_function = llvm::dyn_cast<llvm::Function>(function->value);
    return native_function && native_function->isDeclaration() ? 1 : 0;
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
    auto *result = new lljit_cy_ir_type{
        context,
        llvm::PointerType::get(context->context, 0),
        native_pointee_type,
        native_function_type,
    };
    if (pointee_type)
    {
        result->element_pointee_types = pointee_type->element_pointee_types;
        result->element_function_types = pointee_type->element_function_types;
        result->return_element_pointee_types = pointee_type->return_element_pointee_types;
        result->return_element_function_types = pointee_type->return_element_function_types;
        result->param_element_pointee_types = pointee_type->param_element_pointee_types;
        result->param_element_function_types = pointee_type->param_element_function_types;
        result->return_pointee_type = pointee_type->return_pointee_type;
        result->return_function_type = pointee_type->return_function_type;
        result->param_pointee_types = pointee_type->param_pointee_types;
        result->param_function_types = pointee_type->param_function_types;
    }
    return result;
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
    auto *result = new lljit_cy_ir_type{context, llvm::ArrayType::get(element_type->type, count)};
    result->element_pointee_types.push_back(element_type->pointee_type);
    result->element_function_types.push_back(element_type->function_type);
    return result;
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
    std::vector<llvm::Type *> element_pointee_types;
    std::vector<llvm::FunctionType *> element_function_types;
    native_element_types.reserve(static_cast<size_t>(element_count));
    element_pointee_types.reserve(static_cast<size_t>(element_count));
    element_function_types.reserve(static_cast<size_t>(element_count));
    for (uint64_t index = 0; index < element_count; ++index)
    {
        lljit_cy_ir_type_t *element_type = element_types ? element_types[index] : nullptr;
        if (!element_type || element_type->context != context || !element_type->type)
        {
            set_error(error, "struct element type is null or belongs to a different Cy IR context");
            return nullptr;
        }
        native_element_types.push_back(element_type->type);
        element_pointee_types.push_back(element_type->pointee_type);
        element_function_types.push_back(element_type->function_type);
    }
    auto *result = new lljit_cy_ir_type{context, llvm::StructType::get(context->context, native_element_types)};
    result->element_pointee_types = std::move(element_pointee_types);
    result->element_function_types = std::move(element_function_types);
    return result;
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
    std::vector<llvm::Type *> param_pointee_types;
    std::vector<llvm::FunctionType *> param_function_types;
    std::vector<std::vector<llvm::Type *>> param_element_pointee_types;
    std::vector<std::vector<llvm::FunctionType *>> param_element_function_types;
    native_arg_types.reserve(static_cast<size_t>(arg_count));
    param_pointee_types.reserve(static_cast<size_t>(arg_count));
    param_function_types.reserve(static_cast<size_t>(arg_count));
    param_element_pointee_types.reserve(static_cast<size_t>(arg_count));
    param_element_function_types.reserve(static_cast<size_t>(arg_count));
    for (uint64_t index = 0; index < arg_count; ++index)
    {
        lljit_cy_ir_type_t *arg_type = arg_types ? arg_types[index] : nullptr;
        if (!arg_type || arg_type->context != context || !arg_type->type)
        {
            set_error(error, "function argument type is null or belongs to a different Cy IR context");
            return nullptr;
        }
        native_arg_types.push_back(arg_type->type);
        param_pointee_types.push_back(arg_type->pointee_type);
        param_function_types.push_back(arg_type->function_type);
        param_element_pointee_types.push_back(arg_type->element_pointee_types);
        param_element_function_types.push_back(arg_type->element_function_types);
    }
    llvm::FunctionType *native_function_type = llvm::FunctionType::get(return_type->type, native_arg_types, false);
    auto *result = new lljit_cy_ir_type{context, native_function_type, nullptr, native_function_type};
    result->return_pointee_type = return_type->pointee_type;
    result->return_function_type = return_type->function_type;
    result->return_element_pointee_types = return_type->element_pointee_types;
    result->return_element_function_types = return_type->element_function_types;
    result->param_pointee_types = std::move(param_pointee_types);
    result->param_function_types = std::move(param_function_types);
    result->param_element_pointee_types = std::move(param_element_pointee_types);
    result->param_element_function_types = std::move(param_element_function_types);
    return result;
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
    llvm::Type *pointee_type = nullptr;
    llvm::FunctionType *param_function_type = nullptr;
    if (index < function_type->param_pointee_types.size())
        pointee_type = function_type->param_pointee_types[static_cast<size_t>(index)];
    if (index < function_type->param_function_types.size())
        param_function_type = function_type->param_function_types[static_cast<size_t>(index)];
    auto *result = new lljit_cy_ir_type{
        function_type->context,
        native_function_type->getParamType(index),
        pointee_type,
        param_function_type,
    };
    if (index < function_type->param_element_pointee_types.size())
        result->element_pointee_types = function_type->param_element_pointee_types[static_cast<size_t>(index)];
    if (index < function_type->param_element_function_types.size())
        result->element_function_types = function_type->param_element_function_types[static_cast<size_t>(index)];
    return result;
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
    auto *result = new lljit_cy_ir_type{
        function_type->context,
        native_function_type->getReturnType(),
        function_type->return_pointee_type,
        function_type->return_function_type,
    };
    result->element_pointee_types = function_type->return_element_pointee_types;
    result->element_function_types = function_type->return_element_function_types;
    return result;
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
    auto *result = new lljit_cy_ir_value{
        context,
        llvm::Constant::getNullValue(type->type),
        type->type->isPointerTy() ? type->pointee_type : nullptr,
        type->type->isPointerTy() ? type->function_type : nullptr,
    };
    if (type->type->isPointerTy())
    {
        result->pointee_element_pointee_types = type->element_pointee_types;
        result->pointee_element_function_types = type->element_function_types;
    }
    else if (type->type->isStructTy() || type->type->isArrayTy())
    {
        result->element_pointee_types = type->element_pointee_types;
        result->element_function_types = type->element_function_types;
    }
    return result;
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
        auto *result = new lljit_cy_ir_value{context, llvm::ConstantArray::get(array_type, constants)};
        result->element_pointee_types = type->element_pointee_types;
        result->element_function_types = type->element_function_types;
        return result;
    }
    if (auto *struct_type = llvm::dyn_cast<llvm::StructType>(type->type))
    {
        if (struct_type->getNumElements() != value_count)
        {
            set_error(error, "struct constant element count does not match struct type");
            return nullptr;
        }
        auto *result = new lljit_cy_ir_value{context, llvm::ConstantStruct::get(struct_type, constants)};
        result->element_pointee_types = type->element_pointee_types;
        result->element_function_types = type->element_function_types;
        return result;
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
    else if (constant->getType()->isPointerTy())
    {
        return new lljit_cy_ir_value{
            value->context,
            constant,
            target_type->type,
        };
    }
    auto *result = new lljit_cy_ir_value{
        value->context,
        llvm::ConstantExpr::getBitCast(constant, target_type->type),
        pointee_type,
        function_type,
    };
    if (target_type->type->isPointerTy())
    {
        result->pointee_element_pointee_types = target_type->element_pointee_types;
        result->pointee_element_function_types = target_type->element_function_types;
    }
    return result;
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
    auto *result = new lljit_cy_ir_value{module->context, function, nullptr, native_function_type};
    result->return_pointee_type = function_type->return_pointee_type;
    result->return_function_type = function_type->return_function_type;
    result->return_element_pointee_types = function_type->return_element_pointee_types;
    result->return_element_function_types = function_type->return_element_function_types;
    result->param_pointee_types = function_type->param_pointee_types;
    result->param_function_types = function_type->param_function_types;
    result->param_element_pointee_types = function_type->param_element_pointee_types;
    result->param_element_function_types = function_type->param_element_function_types;
    return result;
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
    llvm::Type *pointee_type = nullptr;
    llvm::FunctionType *arg_function_type = nullptr;
    if (index < function->param_pointee_types.size())
        pointee_type = function->param_pointee_types[static_cast<size_t>(index)];
    if (index < function->param_function_types.size())
        arg_function_type = function->param_function_types[static_cast<size_t>(index)];
    auto *result = new lljit_cy_ir_value{
        function->context,
        &*iterator,
        pointee_type,
        arg_function_type,
    };
    if (index < function->param_element_pointee_types.size())
        result->element_pointee_types = function->param_element_pointee_types[static_cast<size_t>(index)];
    if (index < function->param_element_function_types.size())
        result->element_function_types = function->param_element_function_types[static_cast<size_t>(index)];
    return result;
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
    llvm::Type *pointee_type = nullptr;
    llvm::FunctionType *arg_function_type = nullptr;
    if (index < function->param_pointee_types.size())
        pointee_type = function->param_pointee_types[static_cast<size_t>(index)];
    if (index < function->param_function_types.size())
        arg_function_type = function->param_function_types[static_cast<size_t>(index)];
    auto *result = new lljit_cy_ir_type{
        function->context,
        native_function->getFunctionType()->getParamType(index),
        pointee_type,
        arg_function_type,
    };
    if (index < function->param_element_pointee_types.size())
        result->element_pointee_types = function->param_element_pointee_types[static_cast<size_t>(index)];
    if (index < function->param_element_function_types.size())
        result->element_function_types = function->param_element_function_types[static_cast<size_t>(index)];
    return result;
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
    auto *result = new lljit_cy_ir_value{module->context, global, type->type};
    result->pointee_element_pointee_types = type->element_pointee_types;
    result->pointee_element_function_types = type->element_function_types;
    return result;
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

int lljit_cy_ir_function_add_attribute(
    lljit_cy_ir_value_t *function,
    const char *attribute,
    lljit_error_t **error)
{
    if (error)
        *error = nullptr;
    if (!function || !function->value || !function->context || function->context->closed)
    {
        set_error(error, "Cy IR function value is null or closed");
        return 0;
    }
    if (!has_text(attribute))
    {
        set_error(error, "function attribute name is empty");
        return 0;
    }
    auto *native_function = llvm::dyn_cast<llvm::Function>(function->value);
    if (!native_function)
    {
        set_error(error, "value handle does not contain an LLVM Function");
        return 0;
    }
    native_function->addFnAttr(attribute);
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
#if LLVM_VERSION_MAJOR >= 23
    return {1, block->block->hasTerminator() ? 1u : 0u, nullptr};
#else
    return {1, block->block->getTerminator() ? 1u : 0u, nullptr};
#endif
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
    auto *result = new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateAlloca(type->type, nullptr, has_text(name) ? name : ""),
        type->type,
        nullptr,
        type->pointee_type,
        type->function_type,
    };
    result->pointee_element_pointee_types = type->element_pointee_types;
    result->pointee_element_function_types = type->element_function_types;
    return result;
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
    auto *result = new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateLoad(loaded_type, ptr->value, has_text(name) ? name : ""),
        loaded_type && loaded_type->isPointerTy() ? ptr->loaded_pointee_type : nullptr,
        loaded_type && loaded_type->isPointerTy() ? ptr->loaded_function_type : nullptr,
    };
    if (loaded_type && loaded_type->isPointerTy())
    {
        result->pointee_element_pointee_types = ptr->loaded_pointee_element_pointee_types;
        result->pointee_element_function_types = ptr->loaded_pointee_element_function_types;
    }
    else if (loaded_type && (loaded_type->isStructTy() || loaded_type->isArrayTy()))
    {
        result->element_pointee_types = ptr->pointee_element_pointee_types;
        result->element_function_types = ptr->pointee_element_function_types;
    }
    return result;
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
    llvm::Type *stored_type = value->value->getType();
    llvm::Type *slot_type = infer_cy_ir_load_type(ptr);
    if (stored_type && stored_type->isPointerTy() && slot_type && slot_type->isPointerTy())
    {
        ptr->loaded_pointee_type = value->pointee_type;
        ptr->loaded_function_type = value->function_type;
        ptr->loaded_pointee_element_pointee_types = value->pointee_element_pointee_types;
        ptr->loaded_pointee_element_function_types = value->pointee_element_function_types;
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
    else if (value->value->getType()->isPointerTy())
    {
        auto *result = new lljit_cy_ir_value{
            builder->context,
            value->value,
            target_type->type,
        };
        result->pointee_element_pointee_types = target_type->element_pointee_types;
        result->pointee_element_function_types = target_type->element_function_types;
        result->return_pointee_type = target_type->return_pointee_type;
        result->return_function_type = target_type->return_function_type;
        result->return_element_pointee_types = target_type->return_element_pointee_types;
        result->return_element_function_types = target_type->return_element_function_types;
        result->param_pointee_types = target_type->param_pointee_types;
        result->param_function_types = target_type->param_function_types;
        result->param_element_pointee_types = target_type->param_element_pointee_types;
        result->param_element_function_types = target_type->param_element_function_types;
        return result;
    }
    auto *result = new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateBitCast(value->value, target_type->type, has_text(name) ? name : ""),
        pointee_type,
        function_type,
    };
    if (target_type->type->isPointerTy())
    {
        result->pointee_element_pointee_types = target_type->element_pointee_types;
        result->pointee_element_function_types = target_type->element_function_types;
        result->return_pointee_type = target_type->return_pointee_type;
        result->return_function_type = target_type->return_function_type;
        result->return_element_pointee_types = target_type->return_element_pointee_types;
        result->return_element_function_types = target_type->return_element_function_types;
        result->param_pointee_types = target_type->param_pointee_types;
        result->param_function_types = target_type->param_function_types;
        result->param_element_pointee_types = target_type->param_element_pointee_types;
        result->param_element_function_types = target_type->param_element_function_types;
    }
    return result;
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
    CyIRIndexedMetadata indexed_metadata = cy_ir_gep_result_metadata(value, native_indices);
    auto *result = new lljit_cy_ir_value{builder->context, gep, result_pointee_type};
    if (result_pointee_type && result_pointee_type->isPointerTy())
    {
        result->loaded_pointee_type = indexed_metadata.loaded_pointee_type;
        result->loaded_function_type = indexed_metadata.loaded_function_type;
    }
    return result;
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
    auto *extracted = new lljit_cy_ir_value{builder->context, result};
    if (result && result->getType()->isPointerTy())
    {
        if (index < aggregate->element_pointee_types.size())
            extracted->pointee_type = aggregate->element_pointee_types[static_cast<size_t>(index)];
        if (index < aggregate->element_function_types.size())
            extracted->function_type = aggregate->element_function_types[static_cast<size_t>(index)];
    }
    return extracted;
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
    auto *inserted = new lljit_cy_ir_value{builder->context, result};
    inserted->element_pointee_types = aggregate->element_pointee_types;
    inserted->element_function_types = aggregate->element_function_types;
    if (value->value->getType()->isPointerTy())
    {
        const auto required_size = static_cast<size_t>(index + 1);
        if (inserted->element_pointee_types.size() < required_size)
            inserted->element_pointee_types.resize(required_size, nullptr);
        if (inserted->element_function_types.size() < required_size)
            inserted->element_function_types.resize(required_size, nullptr);
        inserted->element_pointee_types[static_cast<size_t>(index)] = value->pointee_type;
        inserted->element_function_types[static_cast<size_t>(index)] = value->function_type;
    }
    return inserted;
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

    auto *result = new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateCall(
            native_function_type,
            function->value,
            native_args,
            !native_function_type->getReturnType()->isVoidTy() && has_text(name) ? name : ""),
        native_function_type->getReturnType()->isPointerTy() ? function->return_pointee_type : nullptr,
        native_function_type->getReturnType()->isPointerTy() ? function->return_function_type : nullptr,
    };
    if (native_function_type->getReturnType()->isStructTy() || native_function_type->getReturnType()->isArrayTy())
    {
        result->element_pointee_types = function->return_element_pointee_types;
        result->element_function_types = function->return_element_function_types;
    }
    return result;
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

    auto *result = new lljit_cy_ir_value{
        builder->context,
        builder->builder->CreateInvoke(
            native_function_type,
            function->value,
            normal_block->block,
            unwind_block->block,
            native_args,
            !native_function_type->getReturnType()->isVoidTy() && has_text(name) ? name : ""),
        native_function_type->getReturnType()->isPointerTy() ? function->return_pointee_type : nullptr,
        native_function_type->getReturnType()->isPointerTy() ? function->return_function_type : nullptr,
    };
    if (native_function_type->getReturnType()->isStructTy() || native_function_type->getReturnType()->isArrayTy())
    {
        result->element_pointee_types = function->return_element_pointee_types;
        result->element_function_types = function->return_element_function_types;
    }
    return result;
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


} // extern "C"
