#include "c_api_internal.h"

#include "llvm/ADT/SmallString.h"
#include "llvm/ADT/StringRef.h"
#include "llvm/Object/ObjectFile.h"
#include "llvm/Object/SymbolicFile.h"
#include "llvm/Support/Error.h"
#include "llvm/Support/MemoryBuffer.h"
#include "llvm/TargetParser/Triple.h"

#include <cstdint>
#include <cstring>
#include <exception>
#include <memory>
#include <sstream>
#include <string>

namespace {

lljit_error_t *llvm_error(llvm::Error error)
{
    return new lljit_error{llvm::toString(std::move(error))};
}

lljit_error_t *exception_error(const char *prefix, const std::exception &ex)
{
    return new lljit_error{std::string(prefix) + ex.what()};
}

lljit_error_t *unknown_exception_error(const char *message)
{
    return new lljit_error{message};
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
                constexpr char hex[] = "0123456789abcdef";
                out << "\\u00" << hex[(ch >> 4) & 0x0f] << hex[ch & 0x0f];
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

std::string expected_string_or_empty(llvm::Expected<llvm::StringRef> expected)
{
    if (expected)
        return expected->str();
    llvm::consumeError(expected.takeError());
    return "";
}

uint64_t expected_u64_or_zero(llvm::Expected<uint64_t> expected)
{
    if (expected)
        return *expected;
    llvm::consumeError(expected.takeError());
    return 0;
}

uint32_t expected_u32_or_zero(llvm::Expected<uint32_t> expected)
{
    if (expected)
        return *expected;
    llvm::consumeError(expected.takeError());
    return 0;
}

const char *symbol_type_name(llvm::object::SymbolRef::Type type)
{
    switch (type)
    {
    case llvm::object::SymbolRef::ST_Unknown:
        return "unknown";
    case llvm::object::SymbolRef::ST_Other:
        return "other";
    case llvm::object::SymbolRef::ST_Data:
        return "data";
    case llvm::object::SymbolRef::ST_Debug:
        return "debug";
    case llvm::object::SymbolRef::ST_File:
        return "file";
    case llvm::object::SymbolRef::ST_Function:
        return "function";
    }
    return "unknown";
}

std::string expected_symbol_type_name(llvm::Expected<llvm::object::SymbolRef::Type> expected)
{
    if (expected)
        return symbol_type_name(*expected);
    llvm::consumeError(expected.takeError());
    return "unknown";
}

bool section_name_matches(const std::string &name, llvm::StringRef suffix)
{
    return llvm::StringRef(name).ends_with(suffix);
}

std::string inspect_object_file(llvm::object::ObjectFile &object)
{
    std::ostringstream out;
    const llvm::Triple triple = object.makeTriple();
    bool has_eh_frame = false;
    bool has_compact_unwind = false;
    bool has_exception_table = false;

    out << '{';
    out << "\"format\":";
    append_json_string(out, object.getFileFormatName());
    out << ",\"triple\":";
    append_json_string(out, triple.str());
    out << ",\"arch\":";
    append_json_string(out, llvm::Triple::getArchTypeName(triple.getArch()));
    out << ",\"relocatable\":" << (object.isRelocatableObject() ? "true" : "false");

    out << ",\"sections\":[";
    bool first = true;
    for (const llvm::object::SectionRef &section : object.sections())
    {
        std::string name = expected_string_or_empty(section.getName());
        if (section_name_matches(name, "eh_frame") || section_name_matches(name, "__eh_frame"))
            has_eh_frame = true;
        if (section_name_matches(name, "compact_unwind") || section_name_matches(name, "__compact_unwind"))
            has_compact_unwind = true;
        if (section_name_matches(name, "gcc_except_table") || section_name_matches(name, "__gcc_except_tab"))
            has_exception_table = true;

        if (!first)
            out << ',';
        first = false;
        out << '{';
        out << "\"name\":";
        append_json_string(out, name);
        out << ",\"address\":" << section.getAddress();
        out << ",\"size\":" << section.getSize();
        out << ",\"index\":" << section.getIndex();
        out << ",\"text\":" << (section.isText() ? "true" : "false");
        out << ",\"data\":" << (section.isData() ? "true" : "false");
        out << ",\"bss\":" << (section.isBSS() ? "true" : "false");
        out << ",\"virtual\":" << (section.isVirtual() ? "true" : "false");
        out << ",\"debug\":" << (section.isDebugSection() ? "true" : "false");
        out << '}';
    }
    out << ']';

    out << ",\"symbols\":[";
    first = true;
    for (const llvm::object::SymbolRef &symbol : object.symbols())
    {
        uint32_t flags = expected_u32_or_zero(symbol.getFlags());
        if (!first)
            out << ',';
        first = false;
        out << '{';
        out << "\"name\":";
        append_json_string(out, expected_string_or_empty(symbol.getName()));
        out << ",\"address\":" << expected_u64_or_zero(symbol.getAddress());
        out << ",\"value\":" << expected_u64_or_zero(symbol.getValue());
        out << ",\"size\":" << ((flags & llvm::object::SymbolRef::SF_Common) ? symbol.getCommonSize() : 0);
        out << ",\"alignment\":" << symbol.getAlignment();
        out << ",\"type\":";
        append_json_string(out, expected_symbol_type_name(symbol.getType()));
        out << ",\"flags\":" << flags;
        out << ",\"defined\":" << ((flags & llvm::object::SymbolRef::SF_Undefined) ? "false" : "true");
        out << ",\"global\":" << ((flags & llvm::object::SymbolRef::SF_Global) ? "true" : "false");
        out << ",\"weak\":" << ((flags & llvm::object::SymbolRef::SF_Weak) ? "true" : "false");
        out << ",\"exported\":" << ((flags & llvm::object::SymbolRef::SF_Exported) ? "true" : "false");
        out << ",\"absolute\":" << ((flags & llvm::object::SymbolRef::SF_Absolute) ? "true" : "false");
        out << '}';
    }
    out << ']';

    out << ",\"relocations\":[";
    first = true;
    for (const llvm::object::SectionRef &section : object.sections())
    {
        std::string section_name = expected_string_or_empty(section.getName());
        for (const llvm::object::RelocationRef &relocation : section.relocations())
        {
            std::string symbol_name;
            llvm::object::symbol_iterator symbol = relocation.getSymbol();
            if (symbol != object.symbol_end())
                symbol_name = expected_string_or_empty(symbol->getName());

            llvm::SmallString<64> type_name;
            relocation.getTypeName(type_name);

            if (!first)
                out << ',';
            first = false;
            out << '{';
            out << "\"section\":";
            append_json_string(out, section_name);
            out << ",\"offset\":" << relocation.getOffset();
            out << ",\"type\":" << relocation.getType();
            out << ",\"type_name\":";
            append_json_string(out, type_name);
            out << ",\"symbol\":";
            append_json_string(out, symbol_name);
            out << '}';
        }
    }
    out << ']';

    out << ",\"has_eh_frame\":" << (has_eh_frame ? "true" : "false");
    out << ",\"has_compact_unwind\":" << (has_compact_unwind ? "true" : "false");
    out << ",\"has_exception_table\":" << (has_exception_table ? "true" : "false");
    out << ",\"has_unwind_info\":" << ((has_eh_frame || has_compact_unwind) ? "true" : "false");
    out << '}';
    return out.str();
}

} // namespace

extern "C" {

lljit_result_string_t lljit_inspect_object(const char *data, uint64_t size)
{
    if (!data)
        return {0, nullptr, new lljit_error{"object bytes input is null"}};
    try
    {
        auto buffer = make_buffer(data, size, "<lljit-object>");
        auto expected_object = llvm::object::ObjectFile::createObjectFile(buffer->getMemBufferRef());
        if (!expected_object)
            return {0, nullptr, llvm_error(expected_object.takeError())};
        return {1, copy_c_string(inspect_object_file(**expected_object)), nullptr};
    }
    catch (const std::exception &ex)
    {
        return {0, nullptr, exception_error("object inspection failed: ", ex)};
    }
    catch (...)
    {
        return {0, nullptr, unknown_exception_error("object inspection failed with unknown exception")};
    }
}

lljit_result_string_t lljit_inspect_object_file(const char *path)
{
    if (!has_text(path))
        return {0, nullptr, new lljit_error{"object file path is empty"}};
    try
    {
        auto expected_object = llvm::object::ObjectFile::createObjectFile(path);
        if (!expected_object)
            return {0, nullptr, llvm_error(expected_object.takeError())};
        return {1, copy_c_string(inspect_object_file(*expected_object->getBinary())), nullptr};
    }
    catch (const std::exception &ex)
    {
        return {0, nullptr, exception_error("object file inspection failed: ", ex)};
    }
    catch (...)
    {
        return {0, nullptr, unknown_exception_error("object file inspection failed with unknown exception")};
    }
}

} // extern "C"
