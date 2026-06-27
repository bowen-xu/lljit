#include "c_api_internal.h"

#include "llvm/Object/ArchiveWriter.h"
#include "llvm/Support/Error.h"
#include "llvm/Support/FileSystem.h"
#include "llvm/Support/raw_ostream.h"

#if LLJIT_NATIVE_HAS_MACHO_LLD_LINKER
#include "lld/Common/Driver.h"
LLD_HAS_DRIVER(macho)
#endif

#include <cstdint>
#include <cstring>
#include <sstream>
#include <string>
#include <system_error>
#include <vector>

#ifndef LLJIT_NATIVE_LLD_CONFIG_FOUND
#define LLJIT_NATIVE_LLD_CONFIG_FOUND 0
#endif

#ifndef LLJIT_NATIVE_LLD_ROOT
#define LLJIT_NATIVE_LLD_ROOT ""
#endif

#ifndef LLJIT_NATIVE_LLD_INCLUDE_DIR
#define LLJIT_NATIVE_LLD_INCLUDE_DIR ""
#endif

#ifndef LLJIT_NATIVE_LLD_LIBRARY_DIR
#define LLJIT_NATIVE_LLD_LIBRARY_DIR ""
#endif

#ifndef LLJIT_NATIVE_LLD_COMMON_LIBRARY
#define LLJIT_NATIVE_LLD_COMMON_LIBRARY ""
#endif

#ifndef LLJIT_NATIVE_LLD_MACHO_LIBRARY
#define LLJIT_NATIVE_LLD_MACHO_LIBRARY ""
#endif

#ifndef LLJIT_NATIVE_LLD_LINK_LIBRARIES_FOUND
#define LLJIT_NATIVE_LLD_LINK_LIBRARIES_FOUND 0
#endif

#ifndef LLJIT_NATIVE_HAS_MACHO_LLD_LINKER
#define LLJIT_NATIVE_HAS_MACHO_LLD_LINKER 0
#endif

#ifndef LLJIT_NATIVE_DARWIN_ARCH
#define LLJIT_NATIVE_DARWIN_ARCH ""
#endif

#ifndef LLJIT_NATIVE_MACOS_SYSROOT
#define LLJIT_NATIVE_MACOS_SYSROOT ""
#endif

#ifndef LLJIT_NATIVE_MACOS_MIN_VERSION
#define LLJIT_NATIVE_MACOS_MIN_VERSION "11.0"
#endif

#ifndef LLJIT_NATIVE_CLANG_RT_OSX_LIBRARY
#define LLJIT_NATIVE_CLANG_RT_OSX_LIBRARY ""
#endif

namespace {

lljit_error_t *make_error_ptr(std::string message)
{
    return new lljit_error{std::move(message)};
}

lljit_error_t *make_error_ptr(llvm::Error error)
{
    return new lljit_error{llvm::toString(std::move(error))};
}

void append_json_bool(std::ostringstream &out, bool value)
{
    out << (value ? "true" : "false");
}

void append_lld_probe_details(std::ostringstream &out)
{
    out << ",\"details\":{";
    append_json_string(out, "lld_config_found");
    out << ':';
    append_json_bool(out, LLJIT_NATIVE_LLD_CONFIG_FOUND != 0);
    out << ',';
    append_json_string(out, "lld_headers_found");
    out << ':';
    append_json_bool(out, has_text(LLJIT_NATIVE_LLD_INCLUDE_DIR));
    out << ',';
    append_json_string(out, "lld_link_libraries_found");
    out << ':';
    append_json_bool(out, LLJIT_NATIVE_LLD_LINK_LIBRARIES_FOUND != 0);
    out << ',';
    append_json_string(out, "lld_root");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_LLD_ROOT);
    out << ',';
    append_json_string(out, "lld_include_dir");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_LLD_INCLUDE_DIR);
    out << ',';
    append_json_string(out, "lld_library_dir");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_LLD_LIBRARY_DIR);
    out << ',';
    append_json_string(out, "lld_common_library");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_LLD_COMMON_LIBRARY);
    out << ',';
    append_json_string(out, "lld_macho_library");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_LLD_MACHO_LIBRARY);
    out << ',';
    append_json_string(out, "macho_lld_linker_found");
    out << ':';
    append_json_bool(out, LLJIT_NATIVE_HAS_MACHO_LLD_LINKER != 0);
    out << ',';
    append_json_string(out, "darwin_arch");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_DARWIN_ARCH);
    out << ',';
    append_json_string(out, "macos_sysroot");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_MACOS_SYSROOT);
    out << ',';
    append_json_string(out, "macos_min_version");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_MACOS_MIN_VERSION);
    out << ',';
    append_json_string(out, "cxx_standard_library");
    out << ':';
    append_json_string(out, "c++");
    out << ',';
    append_json_string(out, "clang_rt_osx_library");
    out << ':';
    append_json_string(out, LLJIT_NATIVE_CLANG_RT_OSX_LIBRARY);
    out << '}';
}

bool macho_lld_linker_available()
{
    return (
        LLJIT_NATIVE_HAS_MACHO_LLD_LINKER != 0
        && has_text(LLJIT_NATIVE_DARWIN_ARCH)
        && has_text(LLJIT_NATIVE_MACOS_SYSROOT)
        && has_text(LLJIT_NATIVE_MACOS_MIN_VERSION));
}

std::vector<std::string> macho_lld_arguments(
    const char *primary_object_path,
    const char *output_path,
    const char **extra_object_paths,
    uint64_t extra_object_count,
    bool shared_library)
{
    std::vector<std::string> args;
    args.emplace_back("ld64.lld");
    args.emplace_back("-arch");
    args.emplace_back(LLJIT_NATIVE_DARWIN_ARCH);
    args.emplace_back("-platform_version");
    args.emplace_back("macos");
    args.emplace_back(LLJIT_NATIVE_MACOS_MIN_VERSION);
    args.emplace_back(LLJIT_NATIVE_MACOS_MIN_VERSION);
    args.emplace_back("-syslibroot");
    args.emplace_back(LLJIT_NATIVE_MACOS_SYSROOT);
    if (shared_library)
    {
        args.emplace_back("-dylib");
        args.emplace_back("-install_name");
        args.emplace_back(output_path);
    }
    args.emplace_back("-o");
    args.emplace_back(output_path);
    args.emplace_back(primary_object_path);
    for (uint64_t index = 0; index < extra_object_count; ++index)
        args.emplace_back(extra_object_paths[index]);
    args.emplace_back("-lc++");
    args.emplace_back("-lSystem");
    if (has_text(LLJIT_NATIVE_CLANG_RT_OSX_LIBRARY))
        args.emplace_back(LLJIT_NATIVE_CLANG_RT_OSX_LIBRARY);
    return args;
}

std::string lld_arguments_to_json(const std::vector<std::string> &args)
{
    std::ostringstream out;
    out << '[';
    for (size_t index = 0; index < args.size(); ++index)
    {
        if (index != 0)
            out << ',';
        append_json_string(out, args[index]);
    }
    out << ']';
    return out.str();
}

lljit_error_t *validate_final_link_inputs(
    const char *object_path,
    const char *output_path,
    const char **extra_object_paths,
    uint64_t extra_object_count,
    const char *artifact_kind)
{
    if (!object_path || !*object_path)
        return make_error_ptr(std::string(artifact_kind) + " link requires a primary object path");
    if (!output_path || !*output_path)
        return make_error_ptr(std::string(artifact_kind) + " link requires an output path");
    if (extra_object_count != 0 && !extra_object_paths)
        return make_error_ptr("extra object path count is non-zero but the path list is null");
    for (uint64_t index = 0; index < extra_object_count; ++index)
    {
        if (!extra_object_paths[index] || !*extra_object_paths[index])
            return make_error_ptr("extra object path list contains an empty entry");
    }
    return nullptr;
}

lljit_result_u64_t run_macho_lld(
    const char *primary_object_path,
    const char *output_path,
    const char **extra_object_paths,
    uint64_t extra_object_count,
    bool shared_library)
{
    if (!macho_lld_linker_available())
    {
        return {
            0,
            0,
            make_error_ptr(
                "in-process Mach-O LLD linker is unavailable; rebuild lljit with LLD headers, "
                "lldCommon/lldMachO libraries, and a macOS SDK sysroot"),
        };
    }

#if LLJIT_NATIVE_HAS_MACHO_LLD_LINKER
    std::vector<std::string> arg_storage = macho_lld_arguments(
        primary_object_path,
        output_path,
        extra_object_paths,
        extra_object_count,
        shared_library);
    std::vector<const char *> args;
    args.reserve(arg_storage.size());
    for (const std::string &arg : arg_storage)
        args.push_back(arg.c_str());

    std::string stdout_buffer;
    std::string stderr_buffer;
    llvm::raw_string_ostream stdout_stream(stdout_buffer);
    llvm::raw_string_ostream stderr_stream(stderr_buffer);
    bool ok = lld::macho::link(args, stdout_stream, stderr_stream, false, false);
    stdout_stream.flush();
    stderr_stream.flush();
    if (!ok)
    {
        std::string message = stderr_buffer.empty() ? stdout_buffer : stderr_buffer;
        if (message.empty())
            message = "in-process Mach-O LLD link failed";
        return {0, 0, make_error_ptr(message)};
    }
    uint64_t file_size = 0;
    if (std::error_code ec = llvm::sys::fs::file_size(output_path, file_size))
        return {0, 0, make_error_ptr("failed to stat linked artifact: " + ec.message())};
    return {1, file_size, nullptr};
#else
    (void)primary_object_path;
    (void)output_path;
    (void)extra_object_paths;
    (void)extra_object_count;
    (void)shared_library;
    return {
        0,
        0,
        make_error_ptr(
            "in-process Mach-O LLD linker is not compiled into lljit_native; "
            "external clang++/c++ linking is disabled"),
    };
#endif
}

} // namespace

extern "C" {

lljit_result_u64_t lljit_create_static_archive(
    const char *archive_path,
    const char **object_paths,
    uint64_t object_count)
{
    if (!archive_path || !*archive_path)
        return {0, 0, make_error_ptr("archive output path is empty")};
    if (!object_paths || object_count == 0)
        return {0, 0, make_error_ptr("static archive requires at least one object file")};

    std::vector<llvm::NewArchiveMember> members;
    members.reserve(static_cast<size_t>(object_count));
    for (uint64_t index = 0; index < object_count; ++index)
    {
        if (!object_paths[index] || !*object_paths[index])
            return {0, 0, make_error_ptr("object path list contains an empty entry")};
        auto expected_member = llvm::NewArchiveMember::getFile(object_paths[index], true);
        if (!expected_member)
            return {0, 0, make_error_ptr(expected_member.takeError())};
        members.push_back(std::move(*expected_member));
    }

#if defined(__APPLE__)
    constexpr llvm::object::Archive::Kind archive_kind = llvm::object::Archive::K_DARWIN;
#else
    constexpr llvm::object::Archive::Kind archive_kind = llvm::object::Archive::K_GNU;
#endif
    if (auto error = llvm::writeArchive(
            archive_path,
            members,
            llvm::SymtabWritingMode::NormalSymtab,
            archive_kind,
            true,
            false))
    {
        return {0, 0, make_error_ptr(std::move(error))};
    }

    uint64_t file_size = 0;
    if (std::error_code ec = llvm::sys::fs::file_size(archive_path, file_size))
        return {0, 0, make_error_ptr("failed to stat static archive: " + ec.message())};
    return {1, file_size, nullptr};
}

lljit_result_string_t lljit_executable_linker_capabilities(void)
{
    std::ostringstream out;
    bool available = macho_lld_linker_available();
    out << "{\"available\":";
    append_json_bool(out, available);
    out << ",\"backend\":";
    append_json_string(out, "lljit");
    out << ",\"missing\":[";
    if (!available)
    {
        append_json_string(out, "link_executable");
        out << ',';
        append_json_string(out, "in_process_lld");
        if (!has_text(LLJIT_NATIVE_MACOS_SYSROOT))
        {
            out << ',';
            append_json_string(out, "macos_sysroot");
        }
    }
    out << "]";
    out << ",\"strict_no_external_linker\":true";
    append_lld_probe_details(out);
    out << ",\"message\":";
    append_json_string(out, available
        ? "in-process Mach-O executable linking is available through LLD"
        : "in-process executable linking is unavailable in this lljit build; external clang++/c++ linking is disabled");
    out << '}';
    return {1, copy_c_string(out.str()), nullptr};
}

lljit_result_u64_t lljit_link_executable(
    const char *object_path,
    const char *executable_path,
    const char **extra_object_paths,
    uint64_t extra_object_count)
{
    if (lljit_error_t *error = validate_final_link_inputs(
            object_path,
            executable_path,
            extra_object_paths,
            extra_object_count,
            "executable"))
        return {0, 0, error};

    return run_macho_lld(object_path, executable_path, extra_object_paths, extra_object_count, false);
}

lljit_result_string_t lljit_executable_linker_arguments(
    const char *object_path,
    const char *executable_path,
    const char **extra_object_paths,
    uint64_t extra_object_count)
{
    if (lljit_error_t *error = validate_final_link_inputs(
            object_path,
            executable_path,
            extra_object_paths,
            extra_object_count,
            "executable"))
        return {0, nullptr, error};
    return {
        1,
        copy_c_string(lld_arguments_to_json(macho_lld_arguments(
            object_path,
            executable_path,
            extra_object_paths,
            extra_object_count,
            false))),
        nullptr,
    };
}

lljit_result_string_t lljit_shared_library_linker_capabilities(void)
{
    std::ostringstream out;
    bool available = macho_lld_linker_available();
    out << "{\"available\":";
    append_json_bool(out, available);
    out << ",\"backend\":";
    append_json_string(out, "lljit");
    out << ",\"missing\":[";
    if (!available)
    {
        append_json_string(out, "link_shared_library");
        out << ',';
        append_json_string(out, "in_process_lld");
        if (!has_text(LLJIT_NATIVE_MACOS_SYSROOT))
        {
            out << ',';
            append_json_string(out, "macos_sysroot");
        }
    }
    out << "]";
    out << ",\"strict_no_external_linker\":true";
    append_lld_probe_details(out);
    out << ",\"message\":";
    append_json_string(out, available
        ? "in-process Mach-O shared-library linking is available through LLD"
        : "in-process shared-library linking is unavailable in this lljit build; external clang++/c++ linking is disabled");
    out << '}';
    return {1, copy_c_string(out.str()), nullptr};
}

lljit_result_u64_t lljit_link_shared_library(
    const char *object_path,
    const char *shared_library_path,
    const char **extra_object_paths,
    uint64_t extra_object_count)
{
    if (lljit_error_t *error = validate_final_link_inputs(
            object_path,
            shared_library_path,
            extra_object_paths,
            extra_object_count,
            "shared-library"))
        return {0, 0, error};

    return run_macho_lld(object_path, shared_library_path, extra_object_paths, extra_object_count, true);
}

lljit_result_string_t lljit_shared_library_linker_arguments(
    const char *object_path,
    const char *shared_library_path,
    const char **extra_object_paths,
    uint64_t extra_object_count)
{
    if (lljit_error_t *error = validate_final_link_inputs(
            object_path,
            shared_library_path,
            extra_object_paths,
            extra_object_count,
            "shared-library"))
        return {0, nullptr, error};
    return {
        1,
        copy_c_string(lld_arguments_to_json(macho_lld_arguments(
            object_path,
            shared_library_path,
            extra_object_paths,
            extra_object_count,
            true))),
        nullptr,
    };
}

} // extern "C"
