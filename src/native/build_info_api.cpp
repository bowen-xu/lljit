#include "c_api.h"

#include "llvm/Config/llvm-config.h"
#include "llvm/TargetParser/Host.h"

#include <string>

#ifndef LLJIT_NATIVE_VERSION
#define LLJIT_NATIVE_VERSION "0.0.0"
#endif

#ifndef LLJIT_NATIVE_BUILD_TYPE
#define LLJIT_NATIVE_BUILD_TYPE "unknown"
#endif

#ifndef LLJIT_NATIVE_COMPILER_ID
#define LLJIT_NATIVE_COMPILER_ID "unknown"
#endif

#ifndef LLJIT_NATIVE_COMPILER_VERSION
#define LLJIT_NATIVE_COMPILER_VERSION "unknown"
#endif

#ifndef LLJIT_NATIVE_LLVM_CONFIG_PATH
#define LLJIT_NATIVE_LLVM_CONFIG_PATH ""
#endif

extern "C" {

uint32_t lljit_native_abi_version(void)
{
    return 43;
}

const char *lljit_native_package_version(void)
{
    return LLJIT_NATIVE_VERSION;
}

const char *lljit_native_build_type(void)
{
    return LLJIT_NATIVE_BUILD_TYPE;
}

const char *lljit_native_compiler_id(void)
{
    return LLJIT_NATIVE_COMPILER_ID;
}

const char *lljit_native_compiler_version(void)
{
    return LLJIT_NATIVE_COMPILER_VERSION;
}

const char *lljit_llvm_config_path(void)
{
    return LLJIT_NATIVE_LLVM_CONFIG_PATH;
}

const char *lljit_llvm_version(void)
{
    return LLVM_VERSION_STRING;
}

uint32_t lljit_llvm_version_major(void)
{
    return LLVM_VERSION_MAJOR;
}

uint32_t lljit_llvm_version_minor(void)
{
    return LLVM_VERSION_MINOR;
}

uint32_t lljit_llvm_version_patch(void)
{
    return LLVM_VERSION_PATCH;
}

const char *lljit_default_triple(void)
{
    static const std::string triple = llvm::sys::getDefaultTargetTriple();
    return triple.c_str();
}

} // extern "C"
