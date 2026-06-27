#include "c_api_internal.h"

#include <cstring>
#include <mutex>
#include <utility>

#include "llvm/ExecutionEngine/Orc/Core.h"
#include "llvm/Support/Error.h"
#include "llvm/Support/SourceMgr.h"
#include "llvm/Support/TargetSelect.h"
#include "llvm/Support/raw_ostream.h"

void append_error_message(std::string &message, const std::string &part)
{
    if (part.empty())
        return;
    if (!message.empty())
        message += "\n";
    message += part;
}

lljit_error make_lljit_error(std::string message, uint32_t kind)
{
    return lljit_error{std::move(message), kind};
}

lljit_error make_lljit_error(llvm::Error error)
{
    lljit_error result;
    if (!error)
        return result;

    auto record = [&](llvm::ErrorInfoBase &info, uint32_t kind) {
        if (result.kind == LLJIT_ERROR_KIND_GENERIC)
            result.kind = kind;
        append_error_message(result.message, info.message());
    };

    llvm::handleAllErrors(
        std::move(error),
        [&](llvm::orc::SymbolsNotFound &info) {
            record(info, LLJIT_ERROR_KIND_SYMBOLS_NOT_FOUND);
        },
        [&](llvm::orc::FailedToMaterialize &info) {
            record(info, LLJIT_ERROR_KIND_FAILED_TO_MATERIALIZE);
        },
        [&](llvm::orc::MissingSymbolDefinitions &info) {
            record(info, LLJIT_ERROR_KIND_MISSING_SYMBOL_DEFINITIONS);
        },
        [&](llvm::orc::UnexpectedSymbolDefinitions &info) {
            record(info, LLJIT_ERROR_KIND_UNEXPECTED_SYMBOL_DEFINITIONS);
        },
        [&](llvm::orc::SymbolsCouldNotBeRemoved &info) {
            record(info, LLJIT_ERROR_KIND_SYMBOLS_COULD_NOT_BE_REMOVED);
        },
        [&](llvm::orc::ResourceTrackerDefunct &info) {
            record(info, LLJIT_ERROR_KIND_RESOURCE_TRACKER_DEFUNCT);
        },
        [&](llvm::orc::JITDylibDefunct &info) {
            record(info, LLJIT_ERROR_KIND_JITDYLIB_DEFUNCT);
        },
        [&](llvm::orc::UnsatisfiedSymbolDependencies &info) {
            record(info, LLJIT_ERROR_KIND_UNSATISFIED_SYMBOL_DEPENDENCIES);
        },
        [&](llvm::ErrorInfoBase &info) {
            record(info, LLJIT_ERROR_KIND_GENERIC);
        });

    if (result.message.empty())
        result.message = "unknown LLVM error";
    return result;
}

lljit_error_t *make_lljit_error_ptr(std::string message, uint32_t kind)
{
    return new lljit_error{std::move(message), kind};
}

lljit_error_t *make_lljit_error_ptr(llvm::Error error)
{
    return new lljit_error{make_lljit_error(std::move(error))};
}

void set_error(lljit_error_t **out, std::string message)
{
    if (!out)
        return;
    *out = make_lljit_error_ptr(std::move(message));
}

void set_error(lljit_error_t **out, llvm::Error error)
{
    if (!out)
        return;
    *out = make_lljit_error_ptr(std::move(error));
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

bool has_text(const char *value)
{
    return value && value[0];
}

char *copy_c_string(const std::string &value)
{
    auto *copy = new char[value.size() + 1];
    std::memcpy(copy, value.c_str(), value.size() + 1);
    return copy;
}

char *copy_bytes(llvm::StringRef value)
{
    auto *copy = new char[value.size() ? value.size() : 1];
    if (!value.empty())
        std::memcpy(copy, value.data(), value.size());
    return copy;
}

void append_json_string(std::ostringstream &out, llvm::StringRef value)
{
    out << '"';
    for (char ch : value)
    {
        switch (ch)
        {
        case '"':
            out << "\\\"";
            break;
        case '\\':
            out << "\\\\";
            break;
        case '\b':
            out << "\\b";
            break;
        case '\f':
            out << "\\f";
            break;
        case '\n':
            out << "\\n";
            break;
        case '\r':
            out << "\\r";
            break;
        case '\t':
            out << "\\t";
            break;
        default:
            if (static_cast<unsigned char>(ch) < 0x20)
            {
                out << "\\u";
                constexpr char hex[] = "0123456789abcdef";
                unsigned char byte = static_cast<unsigned char>(ch);
                out << "00" << hex[(byte >> 4) & 0x0f] << hex[byte & 0x0f];
            }
            else
            {
                out << ch;
            }
            break;
        }
    }
    out << '"';
}
