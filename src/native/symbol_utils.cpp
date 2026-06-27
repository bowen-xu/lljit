#include "c_api_internal.h"

#include <sstream>
#include <string>
#include <vector>

llvm::JITSymbolFlags make_symbol_flags(int exported, int weak)
{
    llvm::JITSymbolFlags flags = llvm::JITSymbolFlags::Callable;
    flags |= llvm::JITSymbolFlags::Absolute;
    if (exported)
        flags |= llvm::JITSymbolFlags::Exported;
    if (weak)
        flags |= llvm::JITSymbolFlags::Weak;
    return flags;
}

llvm::JITSymbolFlags make_symbol_flags_from_raw(uint32_t flags, uint32_t target_flags)
{
    return llvm::JITSymbolFlags(
        static_cast<llvm::JITSymbolFlags::FlagNames>(
            static_cast<llvm::JITSymbolFlags::UnderlyingType>(flags)),
        static_cast<llvm::JITSymbolFlags::TargetFlagsType>(target_flags));
}

llvm::orc::SymbolStringPtr intern_symbol_name(lljit_engine_t *engine, const char *name, int mangle)
{
    return mangle ? engine->jit->mangleAndIntern(name)
                  : engine->jit->getExecutionSession().intern(name);
}

llvm::Expected<llvm::orc::SymbolAliasMap> make_symbol_alias_map(
    lljit_engine_t *engine,
    const char **alias_names,
    const char **aliasee_names,
    uint64_t alias_count,
    const uint32_t *flags,
    const uint32_t *target_flags,
    int mangle)
{
    if (!alias_names || !aliasee_names || alias_count == 0)
        return llvm::make_error<llvm::StringError>("alias arrays are empty or incomplete", llvm::inconvertibleErrorCode());

    llvm::orc::SymbolAliasMap aliases;
    for (uint64_t index = 0; index < alias_count; ++index)
    {
        const char *alias_name = alias_names[index];
        const char *aliasee_name = aliasee_names[index];
        if (!has_text(alias_name) || !has_text(aliasee_name))
            return llvm::make_error<llvm::StringError>("alias and aliasee names must be non-empty", llvm::inconvertibleErrorCode());
        aliases[intern_symbol_name(engine, alias_name, mangle)] =
            llvm::orc::SymbolAliasMapEntry(
                intern_symbol_name(engine, aliasee_name, mangle),
                make_symbol_flags_from_raw(flags[index], target_flags ? target_flags[index] : 0));
    }
    return std::move(aliases);
}

llvm::Expected<llvm::orc::SymbolAliasMap> make_symbol_alias_map_with_common_flags(
    lljit_engine_t *engine,
    const char **alias_names,
    const char **aliasee_names,
    uint64_t alias_count,
    int exported,
    int weak,
    int mangle)
{
    std::vector<uint32_t> raw_flags;
    uint32_t common_flags = 0x08 | 0x20;
    if (exported)
        common_flags |= 0x10;
    if (weak)
        common_flags |= 0x02;
    raw_flags.assign(static_cast<size_t>(alias_count), common_flags);
    std::vector<uint32_t> target_flags(alias_count, 0);
    return make_symbol_alias_map(
        engine,
        alias_names,
        aliasee_names,
        alias_count,
        raw_flags.data(),
        target_flags.data(),
        mangle);
}

lljit_result_symbol_t symbol_result_from_def(llvm::orc::ExecutorSymbolDef symbol)
{
    const llvm::JITSymbolFlags &flags = symbol.getFlags();
    return {
        1,
        symbol.getAddress().getValue(),
        static_cast<uint32_t>(flags.getRawFlagsValue()),
        static_cast<uint32_t>(flags.getTargetFlags()),
        nullptr,
    };
}

std::string symbol_map_to_json(
    const std::vector<std::pair<std::string, llvm::orc::SymbolStringPtr>> &requested_symbols,
    const llvm::orc::SymbolMap &symbols)
{
    std::ostringstream out;
    out << '{';
    bool first = true;
    for (const auto &[requested_name, interned_name] : requested_symbols)
    {
        auto found = symbols.find(interned_name);
        if (found == symbols.end())
            continue;
        const llvm::orc::ExecutorSymbolDef &symbol_def = found->second;
        const llvm::JITSymbolFlags &flags = symbol_def.getFlags();
        if (!first)
            out << ',';
        first = false;
        append_json_string(out, requested_name);
        out << ":{";
        out << "\"address\":" << symbol_def.getAddress().getValue();
        out << ",\"flags\":" << static_cast<uint32_t>(flags.getRawFlagsValue());
        out << ",\"target_flags\":" << static_cast<uint32_t>(flags.getTargetFlags());
        out << '}';
    }
    out << '}';
    return out.str();
}

std::string symbol_flags_map_to_json(
    const std::vector<std::pair<std::string, llvm::orc::SymbolStringPtr>> &requested_symbols,
    const llvm::orc::SymbolFlagsMap &symbols)
{
    std::ostringstream out;
    out << '{';
    bool first = true;
    for (const auto &[requested_name, interned_name] : requested_symbols)
    {
        auto found = symbols.find(interned_name);
        if (found == symbols.end())
            continue;
        const llvm::JITSymbolFlags &flags = found->second;
        if (!first)
            out << ',';
        first = false;
        append_json_string(out, requested_name);
        out << ":{";
        out << "\"flags\":" << static_cast<uint32_t>(flags.getRawFlagsValue());
        out << ",\"target_flags\":" << static_cast<uint32_t>(flags.getTargetFlags());
        out << '}';
    }
    out << '}';
    return out.str();
}

std::string jitdylib_names_string(const std::vector<llvm::orc::JITDylibSP> &jitdylibs)
{
    std::ostringstream names;
    bool first = true;
    for (const auto &jd : jitdylibs)
    {
        if (!first)
            names << ",";
        first = false;
        names << jd->getName();
    }
    return names.str();
}
