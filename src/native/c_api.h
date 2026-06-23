#pragma once

#include <stdint.h>

#if defined(_WIN32)
#define LLJIT_NATIVE_EXPORT __declspec(dllexport)
#else
#define LLJIT_NATIVE_EXPORT __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct lljit_engine lljit_engine_t;
typedef struct lljit_error lljit_error_t;

typedef struct lljit_result_u64 {
    int ok;
    uint64_t value;
    lljit_error_t *error;
} lljit_result_u64_t;

LLJIT_NATIVE_EXPORT uint32_t lljit_native_abi_version(void);
LLJIT_NATIVE_EXPORT const char *lljit_native_package_version(void);

LLJIT_NATIVE_EXPORT const char *lljit_llvm_version(void);
LLJIT_NATIVE_EXPORT uint32_t lljit_llvm_version_major(void);
LLJIT_NATIVE_EXPORT uint32_t lljit_llvm_version_minor(void);
LLJIT_NATIVE_EXPORT uint32_t lljit_llvm_version_patch(void);

LLJIT_NATIVE_EXPORT const char *lljit_default_triple(void);

LLJIT_NATIVE_EXPORT const char *lljit_error_message(const lljit_error_t *error);
LLJIT_NATIVE_EXPORT void lljit_error_destroy(lljit_error_t *error);

LLJIT_NATIVE_EXPORT lljit_engine_t *lljit_engine_create(lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_engine_destroy(lljit_engine_t *engine);
LLJIT_NATIVE_EXPORT int lljit_engine_add_ir(
    lljit_engine_t *engine,
    const char *module_name,
    const char *ir,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_engine_lookup(
    lljit_engine_t *engine,
    const char *symbol);

#ifdef __cplusplus
}
#endif
