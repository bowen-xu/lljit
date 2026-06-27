#include "c_api_internal.h"

extern "C" {

const char *lljit_error_message(const lljit_error_t *error)
{
    if (!error)
        return "";
    return error->message.c_str();
}

uint32_t lljit_error_kind(const lljit_error_t *error)
{
    if (!error)
        return LLJIT_ERROR_KIND_GENERIC;
    return error->kind;
}

void lljit_error_destroy(lljit_error_t *error)
{
    delete error;
}

void lljit_string_destroy(const char *value)
{
    delete[] value;
}

void lljit_transform_output_set_bytes(
    lljit_transform_output_t *output,
    const char *data,
    uint64_t size)
{
    if (!output)
        return;
    output->bytes.assign(data ? data : "", static_cast<size_t>(data ? size : 0));
    output->has_bytes = true;
}

void lljit_transform_output_set_error(
    lljit_transform_output_t *output,
    const char *message)
{
    if (!output)
        return;
    output->error_message = has_text(message) ? message : "object transform callback failed";
}

} // extern "C"
