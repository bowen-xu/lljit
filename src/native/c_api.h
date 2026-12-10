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
typedef struct lljit_jitdylib lljit_jitdylib_t;
typedef struct lljit_resource_tracker lljit_resource_tracker_t;
typedef struct lljit_thread_safe_context lljit_thread_safe_context_t;
typedef struct lljit_thread_safe_module lljit_thread_safe_module_t;
typedef struct lljit_execution_session lljit_execution_session_t;
typedef struct lljit_jit_target_machine_builder lljit_jit_target_machine_builder_t;
typedef struct lljit_mangle_and_interner lljit_mangle_and_interner_t;
typedef struct lljit_definition_generator lljit_definition_generator_t;
typedef struct lljit_resource_manager lljit_resource_manager_t;
typedef struct lljit_cxx_runtime_overrides lljit_cxx_runtime_overrides_t;
typedef struct lljit_ctor_dtor_runner lljit_ctor_dtor_runner_t;
typedef struct lljit_ir_layer lljit_ir_layer_t;
typedef struct lljit_object_layer lljit_object_layer_t;
typedef struct lljit_object_linking_layer_plugin lljit_object_linking_layer_plugin_t;
typedef struct lljit_ir_compiler lljit_ir_compiler_t;
typedef struct lljit_indirect_stubs_manager lljit_indirect_stubs_manager_t;
typedef struct lljit_lazy_call_through_manager lljit_lazy_call_through_manager_t;
typedef struct lljit_transform_output lljit_transform_output_t;
typedef struct lljit_materialization_result lljit_materialization_result_t;
typedef struct lljit_materialization_responsibility lljit_materialization_responsibility_t;
typedef struct lljit_cy_ir_context lljit_cy_ir_context_t;
typedef struct lljit_cy_ir_type lljit_cy_ir_type_t;
typedef struct lljit_cy_ir_value lljit_cy_ir_value_t;
typedef struct lljit_cy_ir_module lljit_cy_ir_module_t;
typedef struct lljit_cy_ir_block lljit_cy_ir_block_t;
typedef struct lljit_cy_ir_builder lljit_cy_ir_builder_t;
typedef struct lljit_cy_ir_debug_builder lljit_cy_ir_debug_builder_t;
typedef struct lljit_cy_ir_di_scope lljit_cy_ir_di_scope_t;
typedef struct lljit_cy_ir_di_type lljit_cy_ir_di_type_t;
typedef struct lljit_error lljit_error_t;

typedef enum lljit_error_kind {
    LLJIT_ERROR_KIND_GENERIC = 0,
    LLJIT_ERROR_KIND_SYMBOLS_NOT_FOUND = 1,
    LLJIT_ERROR_KIND_FAILED_TO_MATERIALIZE = 2,
    LLJIT_ERROR_KIND_MISSING_SYMBOL_DEFINITIONS = 3,
    LLJIT_ERROR_KIND_UNEXPECTED_SYMBOL_DEFINITIONS = 4,
    LLJIT_ERROR_KIND_SYMBOLS_COULD_NOT_BE_REMOVED = 5,
    LLJIT_ERROR_KIND_RESOURCE_TRACKER_DEFUNCT = 6,
    LLJIT_ERROR_KIND_JITDYLIB_DEFUNCT = 7,
    LLJIT_ERROR_KIND_UNSATISFIED_SYMBOL_DEPENDENCIES = 8,
} lljit_error_kind_t;

typedef int (*lljit_object_transform_callback_t)(
    const char *buffer_name,
    const char *data,
    uint64_t size,
    lljit_transform_output_t *output,
    void *user_data);

typedef int (*lljit_ir_transform_callback_t)(
    const char *module_name,
    const char *ir,
    uint64_t size,
    lljit_transform_output_t *output,
    void *user_data);

typedef int (*lljit_object_cache_get_callback_t)(
    const char *module_name,
    const char *ir,
    uint64_t ir_size,
    lljit_transform_output_t *output,
    void *user_data);

typedef int (*lljit_object_cache_notify_callback_t)(
    const char *module_name,
    const char *ir,
    uint64_t ir_size,
    const char *object,
    uint64_t object_size,
    lljit_transform_output_t *output,
    void *user_data);

typedef int (*lljit_notify_created_callback_t)(
    const char *target_triple,
    const char *data_layout,
    const char *main_jitdylib_name,
    lljit_transform_output_t *output,
    void *user_data);

typedef int (*lljit_lazy_call_through_notify_resolved_callback_t)(
    uint64_t resolved_address,
    lljit_transform_output_t *output,
    void *user_data);

typedef int (*lljit_absolute_materialization_callback_t)(
    const char *unit_name,
    const char **symbols,
    uint64_t symbol_count,
    lljit_materialization_result_t *result,
    void *user_data);

typedef void (*lljit_absolute_discard_callback_t)(
    const char *unit_name,
    const char *symbol,
    void *user_data);

typedef int (*lljit_symbol_predicate_callback_t)(
    const char *symbol,
    void *user_data);

typedef int (*lljit_definition_generator_callback_t)(
    const char **symbols,
    const uint8_t *symbol_lookup_flags,
    uint64_t symbol_count,
    int lookup_kind,
    int jitdylib_lookup_flags,
    lljit_transform_output_t *output,
    void *user_data);

typedef void (*lljit_error_reporter_callback_t)(
    const char *message,
    void *user_data);

typedef int (*lljit_resource_manager_remove_callback_t)(
    const char *jitdylib_name,
    uint64_t resource_key,
    void *user_data);

typedef void (*lljit_resource_manager_transfer_callback_t)(
    const char *jitdylib_name,
    uint64_t destination_resource_key,
    uint64_t source_resource_key,
    void *user_data);

typedef int (*lljit_ir_layer_notify_compiled_callback_t)(
    const char *module_name,
    const char **symbols,
    uint64_t symbol_count,
    void *user_data);

typedef enum lljit_lazy_partition_function {
    LLJIT_LAZY_PARTITION_FUNCTION_DEFAULT = 0,
    LLJIT_LAZY_PARTITION_FUNCTION_COMPILE_REQUESTED = 1,
    LLJIT_LAZY_PARTITION_FUNCTION_COMPILE_WHOLE_MODULE = 2,
} lljit_lazy_partition_function_t;

typedef struct lljit_engine_options {
    const char *target_triple;
    const char *data_layout;
    const char *cpu;
    const char *features;
    int opt_level;
    int use_jitlink;
    /* -1 preserves LLVM's builder default; 0/1 explicitly disables/enables it. */
    int expose_current_process_symbols;
    int num_compile_threads;
    int support_concurrent_compilation;
    int platform_setup;
    int compile_function_creator;
    int pre_platform_eh_frame_registration_plugin;
    int pre_platform_unwind_info_registration_plugin;
    int process_symbols_jitdylib_setup;
    uint64_t lazy_compile_failure_addr;
    int lazy_partition_function;
} lljit_engine_options_t;

typedef struct lljit_result_u64 {
    int ok;
    uint64_t value;
    lljit_error_t *error;
} lljit_result_u64_t;

typedef struct lljit_result_string {
    int ok;
    const char *value;
    lljit_error_t *error;
} lljit_result_string_t;

typedef struct lljit_result_bytes {
    int ok;
    const char *value;
    uint64_t size;
    lljit_error_t *error;
} lljit_result_bytes_t;

typedef struct lljit_result_symbol {
    int ok;
    uint64_t address;
    uint32_t flags;
    uint32_t target_flags;
    lljit_error_t *error;
} lljit_result_symbol_t;

typedef struct lljit_call_result_i64 {
    int ok;
    int uncaught_exception;
    int64_t value;
    lljit_error_t *error;
} lljit_call_result_i64_t;

typedef struct lljit_call_result_i32 {
    int ok;
    int uncaught_exception;
    int32_t value;
    lljit_error_t *error;
} lljit_call_result_i32_t;

typedef struct lljit_call_result_ptr {
    int ok;
    int uncaught_exception;
    uint64_t value;
    lljit_error_t *error;
} lljit_call_result_ptr_t;

typedef struct lljit_call_result_void {
    int ok;
    int uncaught_exception;
    lljit_error_t *error;
} lljit_call_result_void_t;

typedef struct lljit_eh_capabilities {
    int jitlink_enabled;
    int supports_eh_frame_registration;
    int supports_platform_unwind;
    int supports_native_throw_through_jit;
    const char *platform_abi;
} lljit_eh_capabilities_t;

typedef struct lljit_mc_target_options {
    int mc_relax_all;
    int mc_no_exec_stack;
    int mc_fatal_warnings;
    int mc_no_warn;
    int mc_no_deprecated_warn;
    int mc_no_type_check;
    int mc_save_temp_labels;
    int mc_incremental_linker_compatible;
    int fdpic;
    int show_mc_encoding;
    int show_mc_inst;
    int asm_verbose;
    int preserve_asm_comments;
    int dwarf64;
    int crel;
    int implicit_map_syms;
    int x86_relax_relocations;
    int x86_sse2avx;
    int output_asm_variant_present;
    uint32_t output_asm_variant;
    int emit_dwarf_unwind;
    int dwarf_version;
    int mc_use_dwarf_directory;
    int compress_debug_sections;
    const char *abi_name;
    const char *assembly_language;
    const char *split_dwarf_file;
    const char *as_secure_log_file;
    const char *argv0;
    const char *commandline_args;
    const char **ias_search_paths;
    uint64_t ias_search_paths_count;
    const char **inst_printer_options;
    uint64_t inst_printer_options_count;
    int emit_compact_unwind_non_canonical;
    int emit_sframe_unwind;
    int ppc_use_full_register_names;
} lljit_mc_target_options_t;

typedef struct lljit_target_options {
    int binutils_version_major;
    int binutils_version_minor;
    int no_infs_fp_math;
    int no_nans_fp_math;
    int no_trapping_fp_math;
    int no_signed_zeros_fp_math;
    int enable_aix_extended_altivec_abi;
    int honor_sign_dependent_rounding_fp_math_option;
    int no_zeros_in_bss;
    int guaranteed_tail_call_opt;
    int stack_symbol_ordering;
    int enable_fast_isel;
    int enable_global_isel;
    int global_isel_abort;
    int swift_async_frame_pointer;
    int use_init_array;
    int disable_integrated_as;
    int function_sections;
    int data_sections;
    int ignore_xcoff_visibility;
    int xcoff_traceback_table;
    int unique_section_names;
    int unique_basic_block_section_names;
    int separate_named_sections;
    int trap_unreachable;
    int no_trap_after_noreturn;
    int tls_size;
    int emulated_tls;
    int enable_tlsdesc;
    int enable_ipra;
    int emit_stack_size_section;
    int enable_machine_outliner;
    int enable_machine_function_splitter;
    int enable_static_data_partitioning;
    int supports_default_outlining;
    int emit_addrsig;
    int bb_addr_map;
    int bb_sections;
    const char *bb_sections_func_list;
    uint64_t bb_sections_func_list_size;
    int emit_call_graph_section;
    int emit_call_site_info;
    int supports_debug_entry_values;
    int enable_debug_entry_values;
    int value_tracking_variable_locations;
    int force_dwarf_frame_section;
    int xray_function_index;
    int debug_strict_dwarf;
    int hotpatch;
    int ppc_gen_scalar_mass_entries;
    int jmc_instrument;
    int enable_cfi_fixup;
    int mis_expect;
    int xcoff_read_only_pointers;
    int verify_arg_abi_compliance;
    const char *stack_usage_output;
    uint32_t loop_alignment;
    int float_abi_type;
    int allow_fp_op_fusion;
    int thread_model;
    int eabi_version;
    int debugger_tuning;
    int vec_lib;
    int exception_model;
    lljit_mc_target_options_t mc_options;
    const char *object_filename_for_debug;
} lljit_target_options_t;

typedef struct lljit_ir_mangling_options {
    int emulated_tls;
} lljit_ir_mangling_options_t;

LLJIT_NATIVE_EXPORT uint32_t lljit_native_abi_version(void);
LLJIT_NATIVE_EXPORT const char *lljit_native_package_version(void);
LLJIT_NATIVE_EXPORT const char *lljit_native_build_type(void);
LLJIT_NATIVE_EXPORT const char *lljit_native_compiler_id(void);
LLJIT_NATIVE_EXPORT const char *lljit_native_compiler_version(void);
LLJIT_NATIVE_EXPORT const char *lljit_llvm_config_path(void);

LLJIT_NATIVE_EXPORT const char *lljit_llvm_version(void);
LLJIT_NATIVE_EXPORT uint32_t lljit_llvm_version_major(void);
LLJIT_NATIVE_EXPORT uint32_t lljit_llvm_version_minor(void);
LLJIT_NATIVE_EXPORT uint32_t lljit_llvm_version_patch(void);

LLJIT_NATIVE_EXPORT const char *lljit_default_triple(void);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_supported_targets(void);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_cy_support_runtime_symbols(void);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_cy_support_runtime_info(void);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_verify_ir(
    const char *module_name,
    const char *ir);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_optimize_ir(
    const char *module_name,
    const char *ir,
    int opt_level);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_link_ir_modules(
    const char *module_name,
    const char **irs,
    uint64_t module_count,
    int opt_level);
LLJIT_NATIVE_EXPORT lljit_result_bytes_t lljit_emit_object(
    const char *module_name,
    const char *ir,
    int opt_level);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_cy_ir_builder_probe(void);
LLJIT_NATIVE_EXPORT lljit_cy_ir_context_t *lljit_cy_ir_context_create(void);
LLJIT_NATIVE_EXPORT void lljit_cy_ir_context_destroy(lljit_cy_ir_context_t *context);
LLJIT_NATIVE_EXPORT void lljit_cy_ir_type_destroy(lljit_cy_ir_type_t *type);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_type_is_int(lljit_cy_ir_type_t *type);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_type_is_float(lljit_cy_ir_type_t *type);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_type_is_double(lljit_cy_ir_type_t *type);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_type_is_pointer(lljit_cy_ir_type_t *type);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_type_is_array(lljit_cy_ir_type_t *type);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_type_is_literal_struct(lljit_cy_ir_type_t *type);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_type_is_void(lljit_cy_ir_type_t *type);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_type_is_function(lljit_cy_ir_type_t *type);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_cy_ir_type_int_width(lljit_cy_ir_type_t *type);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_type_pointee_type(
    lljit_cy_ir_type_t *type,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_cy_ir_type_element_count(
    lljit_cy_ir_type_t *type);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_type_element_type(
    lljit_cy_ir_type_t *type,
    uint64_t index,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_cy_ir_value_destroy(lljit_cy_ir_value_t *value);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_value_is_function(lljit_cy_ir_value_t *value);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_value_is_global_variable(lljit_cy_ir_value_t *value);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_value_type(
    lljit_cy_ir_value_t *value,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_cy_ir_value_name(lljit_cy_ir_value_t *value);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_value_set_name(
    lljit_cy_ir_value_t *value,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_function_is_declaration(lljit_cy_ir_value_t *function);
LLJIT_NATIVE_EXPORT void lljit_cy_ir_module_destroy(lljit_cy_ir_module_t *module);
LLJIT_NATIVE_EXPORT void lljit_cy_ir_block_destroy(lljit_cy_ir_block_t *block);
LLJIT_NATIVE_EXPORT void lljit_cy_ir_builder_destroy(lljit_cy_ir_builder_t *builder);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_int_type(
    lljit_cy_ir_context_t *context,
    uint32_t bits,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_float_type(
    lljit_cy_ir_context_t *context,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_double_type(
    lljit_cy_ir_context_t *context,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_pointer_type(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *pointee_type,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_array_type(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *element_type,
    uint64_t count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_literal_struct_type(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t **element_types,
    uint64_t element_count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_void_type(
    lljit_cy_ir_context_t *context,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_function_type(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *return_type,
    lljit_cy_ir_type_t **arg_types,
    uint64_t arg_count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_cy_ir_function_type_arg_count(
    lljit_cy_ir_type_t *function_type);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_function_type_arg_type(
    lljit_cy_ir_type_t *function_type,
    uint64_t index,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_function_type_return_type(
    lljit_cy_ir_type_t *function_type,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_module_t *lljit_cy_ir_module_create(
    lljit_cy_ir_context_t *context,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_module_set_triple(
    lljit_cy_ir_module_t *module,
    const char *triple,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_cy_ir_module_ir(lljit_cy_ir_module_t *module);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_module_find_global(
    lljit_cy_ir_module_t *module,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_module_get_global(
    lljit_cy_ir_module_t *module,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_const_int(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *type,
    int64_t value,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_const_null(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *type,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_const_float(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *type,
    double value,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_const_bytes(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *type,
    const char *data,
    uint64_t size,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_const_aggregate(
    lljit_cy_ir_context_t *context,
    lljit_cy_ir_type_t *type,
    lljit_cy_ir_value_t **values,
    uint64_t value_count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_const_bitcast(
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_const_gep(
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_value_t **indices,
    uint64_t index_count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_function_create(
    lljit_cy_ir_module_t *module,
    lljit_cy_ir_type_t *function_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_cy_ir_function_arg_count(
    lljit_cy_ir_value_t *function);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_function_arg(
    lljit_cy_ir_value_t *function,
    uint64_t index,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_function_arg_type(
    lljit_cy_ir_value_t *function,
    uint64_t index,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_type_t *lljit_cy_ir_function_return_type(
    lljit_cy_ir_value_t *function,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_global_variable_create(
    lljit_cy_ir_module_t *module,
    lljit_cy_ir_type_t *type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_value_set_linkage(
    lljit_cy_ir_value_t *value,
    const char *linkage,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_function_set_personality(
    lljit_cy_ir_value_t *function,
    lljit_cy_ir_value_t *personality,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_function_add_attribute(
    lljit_cy_ir_value_t *function,
    const char *attribute,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_global_set_constant(
    lljit_cy_ir_value_t *global_value,
    int is_constant,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_global_set_initializer(
    lljit_cy_ir_value_t *global_value,
    lljit_cy_ir_value_t *initializer,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_block_t *lljit_cy_ir_append_basic_block(
    lljit_cy_ir_value_t *function,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_cy_ir_block_name(
    lljit_cy_ir_block_t *block);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_cy_ir_block_is_terminated(
    lljit_cy_ir_block_t *block);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_cy_ir_block_is_empty(
    lljit_cy_ir_block_t *block);
LLJIT_NATIVE_EXPORT lljit_cy_ir_builder_t *lljit_cy_ir_builder_at(
    lljit_cy_ir_block_t *block,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_builder_position_at_end(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_block_t *block,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_block_t *lljit_cy_ir_builder_current_block(
    lljit_cy_ir_builder_t *builder,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_current_function(
    lljit_cy_ir_builder_t *builder,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_return(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_return_void(
    lljit_cy_ir_builder_t *builder,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_unreachable(
    lljit_cy_ir_builder_t *builder,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_branch(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_block_t *target_block,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_conditional_branch(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *condition,
    lljit_cy_ir_block_t *true_block,
    lljit_cy_ir_block_t *false_block,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_switch(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_block_t *default_block,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_switch_add_case(
    lljit_cy_ir_value_t *switch_value,
    lljit_cy_ir_value_t *case_value,
    lljit_cy_ir_block_t *target_block,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_alloca(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_type_t *type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_load(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *ptr,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_store(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_value_t *ptr,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_bitcast(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_gep(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_value_t **indices,
    uint64_t index_count,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_extract_value(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *aggregate,
    uint64_t index,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_insert_value(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *aggregate,
    lljit_cy_ir_value_t *value,
    uint64_t index,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_add(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_sub(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_mul(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_fadd(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_fsub(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_fmul(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_fdiv(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_sdiv(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_udiv(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_srem(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_urem(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_and(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_or(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_xor(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_shl(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_lshr(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_ashr(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_not(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_icmp_signed(
    lljit_cy_ir_builder_t *builder,
    const char *op,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_icmp_unsigned(
    lljit_cy_ir_builder_t *builder,
    const char *op,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_fcmp_ordered(
    lljit_cy_ir_builder_t *builder,
    const char *op,
    lljit_cy_ir_value_t *lhs,
    lljit_cy_ir_value_t *rhs,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_inttoptr(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_ptrtoint(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_zext(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_sext(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_trunc(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_sitofp(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_uitofp(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_fptrunc(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_fpext(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_type_t *target_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_select(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *condition,
    lljit_cy_ir_value_t *true_value,
    lljit_cy_ir_value_t *false_value,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_phi(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_type_t *type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_phi_add_incoming(
    lljit_cy_ir_value_t *phi,
    lljit_cy_ir_value_t *value,
    lljit_cy_ir_block_t *block,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_call(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *function,
    lljit_cy_ir_value_t **args,
    uint64_t arg_count,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_invoke(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *function,
    lljit_cy_ir_value_t **args,
    uint64_t arg_count,
    lljit_cy_ir_block_t *normal_block,
    lljit_cy_ir_block_t *unwind_block,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_landingpad(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_type_t *type,
    const char *name,
    int cleanup,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_landingpad_add_catch_clause(
    lljit_cy_ir_value_t *landingpad,
    lljit_cy_ir_value_t *clause_value,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_value_t *lljit_cy_ir_builder_resume(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_value_t *value,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_debug_builder_t *lljit_cy_ir_debug_builder_create(
    lljit_cy_ir_module_t *module,
    const char *filename,
    const char *directory,
    const char *producer,
    int is_optimized,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_debug_builder_finalize(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_cy_ir_debug_builder_destroy(
    lljit_cy_ir_debug_builder_t *debug_builder);
LLJIT_NATIVE_EXPORT void lljit_cy_ir_di_scope_destroy(
    lljit_cy_ir_di_scope_t *scope);
LLJIT_NATIVE_EXPORT void lljit_cy_ir_di_type_destroy(
    lljit_cy_ir_di_type_t *di_type);
LLJIT_NATIVE_EXPORT lljit_cy_ir_di_scope_t *lljit_cy_ir_debug_default_file(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_di_scope_t *lljit_cy_ir_debug_file(
    lljit_cy_ir_debug_builder_t *debug_builder,
    const char *filename,
    const char *directory,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_di_type_t *lljit_cy_ir_debug_basic_type(
    lljit_cy_ir_debug_builder_t *debug_builder,
    const char *name,
    uint64_t size_in_bits,
    uint32_t dwarf_encoding,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_di_type_t *lljit_cy_ir_debug_pointer_type(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_cy_ir_di_type_t *pointee_type,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_di_type_t *lljit_cy_ir_debug_array_type(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_cy_ir_di_type_t *element_type,
    uint64_t element_count,
    lljit_cy_ir_type_t *ir_array_type,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_di_type_t *lljit_cy_ir_debug_struct_type(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_cy_ir_di_scope_t *file_scope,
    const char *name,
    uint32_t line,
    lljit_cy_ir_type_t *ir_struct_type,
    const char **member_names,
    lljit_cy_ir_di_type_t **member_types,
    uint64_t member_count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_cy_ir_di_scope_t *lljit_cy_ir_debug_function(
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
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_builder_set_debug_location(
    lljit_cy_ir_builder_t *builder,
    lljit_cy_ir_di_scope_t *local_scope,
    uint32_t line,
    uint32_t column,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_builder_clear_debug_location(
    lljit_cy_ir_builder_t *builder,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cy_ir_debug_declare_local(
    lljit_cy_ir_debug_builder_t *debug_builder,
    lljit_cy_ir_di_scope_t *local_scope,
    lljit_cy_ir_di_scope_t *file_scope,
    lljit_cy_ir_value_t *storage_value,
    lljit_cy_ir_block_t *insert_block,
    const char *name,
    uint32_t line,
    uint32_t arg_index_1based,
    lljit_cy_ir_di_type_t *var_type,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_create_static_archive(
    const char *archive_path,
    const char **object_paths,
    uint64_t object_count);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_executable_linker_capabilities(void);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_executable_linker_arguments(
    const char *object_path,
    const char *executable_path,
    const char **extra_object_paths,
    uint64_t extra_object_count);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_link_executable(
    const char *object_path,
    const char *executable_path,
    const char **extra_object_paths,
    uint64_t extra_object_count);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_shared_library_linker_capabilities(void);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_shared_library_linker_arguments(
    const char *object_path,
    const char *shared_library_path,
    const char **extra_object_paths,
    uint64_t extra_object_count);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_link_shared_library(
    const char *object_path,
    const char *shared_library_path,
    const char **extra_object_paths,
    uint64_t extra_object_count);
LLJIT_NATIVE_EXPORT uint64_t lljit_eh_test_throw_i64_address(void);
LLJIT_NATIVE_EXPORT uint64_t lljit_eh_test_personality_address(void);
LLJIT_NATIVE_EXPORT uint64_t lljit_eh_test_cxa_begin_catch_address(void);
LLJIT_NATIVE_EXPORT uint64_t lljit_eh_test_cxa_end_catch_address(void);
LLJIT_NATIVE_EXPORT uint64_t lljit_eh_test_cxa_rethrow_address(void);
LLJIT_NATIVE_EXPORT uint64_t lljit_eh_test_cleanup_marker_address(void);
LLJIT_NATIVE_EXPORT void lljit_eh_test_cleanup_counter_reset(void);
LLJIT_NATIVE_EXPORT uint64_t lljit_eh_test_cleanup_counter_value(void);

LLJIT_NATIVE_EXPORT const char *lljit_error_message(const lljit_error_t *error);
LLJIT_NATIVE_EXPORT uint32_t lljit_error_kind(const lljit_error_t *error);
LLJIT_NATIVE_EXPORT void lljit_error_destroy(lljit_error_t *error);
LLJIT_NATIVE_EXPORT void lljit_string_destroy(const char *value);
LLJIT_NATIVE_EXPORT void lljit_transform_output_set_bytes(
    lljit_transform_output_t *output,
    const char *data,
    uint64_t size);
LLJIT_NATIVE_EXPORT void lljit_transform_output_set_error(
    lljit_transform_output_t *output,
    const char *message);
LLJIT_NATIVE_EXPORT lljit_indirect_stubs_manager_t *lljit_local_indirect_stubs_manager_create(
    const char *target_triple,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_indirect_stubs_manager_destroy(
    lljit_indirect_stubs_manager_t *manager);
LLJIT_NATIVE_EXPORT int lljit_indirect_stubs_manager_is_closed(
    lljit_indirect_stubs_manager_t *manager);
LLJIT_NATIVE_EXPORT int lljit_indirect_stubs_manager_create_stub(
    lljit_indirect_stubs_manager_t *manager,
    const char *name,
    uint64_t address,
    uint32_t flags,
    uint32_t target_flags,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_indirect_stubs_manager_create_stubs(
    lljit_indirect_stubs_manager_t *manager,
    const char **names,
    const uint64_t *addresses,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t stub_count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_symbol_t lljit_indirect_stubs_manager_find_stub(
    lljit_indirect_stubs_manager_t *manager,
    const char *name,
    int exported_stubs_only);
LLJIT_NATIVE_EXPORT lljit_result_symbol_t lljit_indirect_stubs_manager_find_pointer(
    lljit_indirect_stubs_manager_t *manager,
    const char *name);
LLJIT_NATIVE_EXPORT int lljit_indirect_stubs_manager_update_pointer(
    lljit_indirect_stubs_manager_t *manager,
    const char *name,
    uint64_t address,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_lazy_call_through_manager_t *lljit_local_lazy_call_through_manager_create(
    lljit_engine_t *engine,
    uint64_t error_handler_address,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_lazy_call_through_manager_destroy(
    lljit_lazy_call_through_manager_t *manager);
LLJIT_NATIVE_EXPORT int lljit_lazy_call_through_manager_is_closed(
    lljit_lazy_call_through_manager_t *manager);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_lazy_call_through_manager_get_trampoline(
    lljit_lazy_call_through_manager_t *manager,
    lljit_jitdylib_t *source_jitdylib,
    const char *symbol,
    int mangle);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_lazy_call_through_manager_get_trampoline_with_notify(
    lljit_lazy_call_through_manager_t *manager,
    lljit_jitdylib_t *source_jitdylib,
    const char *symbol,
    int mangle,
    lljit_lazy_call_through_notify_resolved_callback_t notify_resolved,
    void *user_data);
LLJIT_NATIVE_EXPORT uint64_t lljit_lazy_call_through_manager_last_resolved_address(
    lljit_lazy_call_through_manager_t *manager);
LLJIT_NATIVE_EXPORT void lljit_materialization_result_set_error(
    lljit_materialization_result_t *result,
    const char *message);
LLJIT_NATIVE_EXPORT void lljit_materialization_result_set_absolute_symbol(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address);
LLJIT_NATIVE_EXPORT void lljit_materialization_result_set_absolute_symbol_with_flags(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address,
    uint32_t flags,
    uint32_t target_flags);
LLJIT_NATIVE_EXPORT void lljit_materialization_result_define_materializing_symbol(
    lljit_materialization_result_t *result,
    const char *name,
    uint32_t flags,
    uint32_t target_flags);
LLJIT_NATIVE_EXPORT void lljit_materialization_result_defer_symbols(
    lljit_materialization_result_t *result,
    const char **symbols,
    uint64_t symbol_count);
LLJIT_NATIVE_EXPORT void lljit_materialization_result_replace_absolute_symbol(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address);
LLJIT_NATIVE_EXPORT void lljit_materialization_result_replace_absolute_symbol_with_flags(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address,
    uint32_t flags,
    uint32_t target_flags);
LLJIT_NATIVE_EXPORT void lljit_materialization_result_delegate_absolute_symbol(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address);
LLJIT_NATIVE_EXPORT void lljit_materialization_result_delegate_absolute_symbol_with_flags(
    lljit_materialization_result_t *result,
    const char *name,
    uint64_t address,
    uint32_t flags,
    uint32_t target_flags);
LLJIT_NATIVE_EXPORT lljit_materialization_responsibility_t *lljit_materialization_result_delegate_symbols(
    lljit_materialization_result_t *result,
    const char **symbols,
    uint64_t symbol_count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_materialization_responsibility_destroy(
    lljit_materialization_responsibility_t *responsibility);
LLJIT_NATIVE_EXPORT int lljit_materialization_responsibility_is_closed(
    lljit_materialization_responsibility_t *responsibility);
LLJIT_NATIVE_EXPORT const char *lljit_materialization_responsibility_target_jitdylib_name(
    lljit_materialization_responsibility_t *responsibility,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_resource_tracker_t *lljit_materialization_responsibility_resource_tracker(
    lljit_materialization_responsibility_t *responsibility,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT uint64_t lljit_materialization_responsibility_resource_key(
    lljit_materialization_responsibility_t *responsibility,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_materialization_responsibility_notify_resolved_absolute_symbols(
    lljit_materialization_responsibility_t *responsibility,
    const char **symbols,
    const uint64_t *addresses,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t symbol_count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_materialization_responsibility_define_materializing_symbols(
    lljit_materialization_responsibility_t *responsibility,
    const char **symbols,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t symbol_count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_materialization_responsibility_add_emitted_dependency(
    lljit_materialization_responsibility_t *responsibility,
    const char **symbols,
    uint64_t symbol_count,
    lljit_jitdylib_t *dependency_jitdylib,
    const char **dependency_symbols,
    uint64_t dependency_symbol_count,
    int mangle,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_materialization_responsibility_notify_emitted(
    lljit_materialization_responsibility_t *responsibility,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_materialization_responsibility_fail(
    lljit_materialization_responsibility_t *responsibility);
LLJIT_NATIVE_EXPORT void lljit_materialization_responsibility_fail_with_message(
    lljit_materialization_responsibility_t *responsibility,
    const char *message);
LLJIT_NATIVE_EXPORT lljit_resource_tracker_t *lljit_materialization_result_resource_tracker(
    lljit_materialization_result_t *result,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT uint64_t lljit_materialization_result_resource_key(
    lljit_materialization_result_t *result,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_materialization_result_add_emitted_dependency(
    lljit_materialization_result_t *result,
    const char **symbols,
    uint64_t symbol_count,
    lljit_jitdylib_t *dependency_jitdylib,
    const char **dependency_symbols,
    uint64_t dependency_symbol_count,
    int mangle);
LLJIT_NATIVE_EXPORT const char *lljit_materialization_result_unit_name(
    const lljit_materialization_result_t *result);
LLJIT_NATIVE_EXPORT const char *lljit_materialization_result_target_jitdylib_name(
    const lljit_materialization_result_t *result);
LLJIT_NATIVE_EXPORT uint64_t lljit_materialization_result_responsible_symbol_count(
    const lljit_materialization_result_t *result);
LLJIT_NATIVE_EXPORT const char *lljit_materialization_result_responsible_symbol(
    const lljit_materialization_result_t *result,
    uint64_t index);
LLJIT_NATIVE_EXPORT uint32_t lljit_materialization_result_responsible_symbol_flags(
    const lljit_materialization_result_t *result,
    uint64_t index);
LLJIT_NATIVE_EXPORT uint32_t lljit_materialization_result_responsible_symbol_target_flags(
    const lljit_materialization_result_t *result,
    uint64_t index);
LLJIT_NATIVE_EXPORT uint64_t lljit_materialization_result_requested_symbol_count(
    const lljit_materialization_result_t *result);
LLJIT_NATIVE_EXPORT const char *lljit_materialization_result_requested_symbol(
    const lljit_materialization_result_t *result,
    uint64_t index);
LLJIT_NATIVE_EXPORT uint32_t lljit_materialization_result_requested_symbol_flags(
    const lljit_materialization_result_t *result,
    uint64_t index);
LLJIT_NATIVE_EXPORT uint32_t lljit_materialization_result_requested_symbol_target_flags(
    const lljit_materialization_result_t *result,
    uint64_t index);
LLJIT_NATIVE_EXPORT const char *lljit_materialization_result_initializer_symbol(
    const lljit_materialization_result_t *result);

LLJIT_NATIVE_EXPORT lljit_engine_t *lljit_engine_create(lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_engine_t *lljit_engine_create_with_options(
    const lljit_engine_options_t *options,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_engine_t *lljit_engine_create_with_jtmb(
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_engine_t *lljit_engine_create_with_object_cache(
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb,
    lljit_object_cache_get_callback_t get_callback,
    lljit_object_cache_notify_callback_t notify_callback,
    lljit_notify_created_callback_t notify_created_callback,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_engine_t *lljit_lazy_engine_create(
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb,
    lljit_notify_created_callback_t notify_created_callback,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_engine_t *lljit_lazy_engine_create_with_object_cache(
    const lljit_engine_options_t *options,
    const lljit_jit_target_machine_builder_t *jtmb,
    lljit_object_cache_get_callback_t get_callback,
    lljit_object_cache_notify_callback_t notify_callback,
    lljit_notify_created_callback_t notify_created_callback,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_engine_destroy(lljit_engine_t *engine);

LLJIT_NATIVE_EXPORT const char *lljit_engine_target_triple(lljit_engine_t *engine);
LLJIT_NATIVE_EXPORT const char *lljit_engine_data_layout(lljit_engine_t *engine);
LLJIT_NATIVE_EXPORT const char *lljit_engine_main_jitdylib_name(lljit_engine_t *engine);
LLJIT_NATIVE_EXPORT lljit_eh_capabilities_t lljit_engine_eh_capabilities(lljit_engine_t *engine);
LLJIT_NATIVE_EXPORT int lljit_engine_has_platform_support(lljit_engine_t *engine);
LLJIT_NATIVE_EXPORT int lljit_engine_initialize_jitdylib(
    lljit_engine_t *engine,
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_deinitialize_jitdylib(
    lljit_engine_t *engine,
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_set_object_transform(
    lljit_engine_t *engine,
    lljit_object_transform_callback_t callback,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_set_ir_transform(
    lljit_engine_t *engine,
    lljit_ir_transform_callback_t callback,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_execution_session_t *lljit_engine_execution_session(
    lljit_engine_t *engine,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_mangle_and_interner_t *lljit_engine_create_mangle_and_interner(
    lljit_engine_t *engine,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_ir_layer_t *lljit_engine_ir_compile_layer(
    lljit_engine_t *engine,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_ir_layer_t *lljit_engine_ir_transform_layer(
    lljit_engine_t *engine,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_object_layer_t *lljit_engine_object_transform_layer(
    lljit_engine_t *engine,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_object_layer_t *lljit_engine_object_linking_layer(
    lljit_engine_t *engine,
    lljit_error_t **error);

LLJIT_NATIVE_EXPORT void lljit_ir_layer_destroy(lljit_ir_layer_t *layer);
LLJIT_NATIVE_EXPORT const char *lljit_ir_layer_kind(lljit_ir_layer_t *layer);
LLJIT_NATIVE_EXPORT int lljit_ir_layer_is_closed(lljit_ir_layer_t *layer);
LLJIT_NATIVE_EXPORT int lljit_ir_layer_get_clone_to_new_context_on_emit(lljit_ir_layer_t *layer);
LLJIT_NATIVE_EXPORT int lljit_ir_layer_set_clone_to_new_context_on_emit(
    lljit_ir_layer_t *layer,
    int enabled,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_ir_compile_layer_set_notify_compiled(
    lljit_ir_layer_t *layer,
    lljit_ir_layer_notify_compiled_callback_t callback,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_ir_compiler_t *lljit_ir_compile_layer_compiler(
    lljit_ir_layer_t *layer,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_ir_compiler_destroy(lljit_ir_compiler_t *compiler);
LLJIT_NATIVE_EXPORT int lljit_ir_compiler_is_closed(lljit_ir_compiler_t *compiler);
LLJIT_NATIVE_EXPORT const char *lljit_ir_compiler_kind(lljit_ir_compiler_t *compiler);
LLJIT_NATIVE_EXPORT lljit_ir_mangling_options_t lljit_ir_compiler_mangling_options(
    lljit_ir_compiler_t *compiler);
LLJIT_NATIVE_EXPORT void lljit_object_layer_destroy(lljit_object_layer_t *layer);
LLJIT_NATIVE_EXPORT const char *lljit_object_layer_kind(lljit_object_layer_t *layer);
LLJIT_NATIVE_EXPORT int lljit_object_layer_is_closed(lljit_object_layer_t *layer);
LLJIT_NATIVE_EXPORT int lljit_object_layer_is_jitlink(lljit_object_layer_t *layer);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_object_layer_plugin_capabilities(
    lljit_object_layer_t *layer);
LLJIT_NATIVE_EXPORT int lljit_object_linking_layer_set_override_object_flags_with_responsibility_flags(
    lljit_object_layer_t *layer,
    int enabled,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_object_linking_layer_set_auto_claim_responsibility_for_object_symbols(
    lljit_object_layer_t *layer,
    int enabled,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_object_linking_layer_plugin_t *lljit_object_linking_layer_add_eh_frame_registration_plugin(
    lljit_object_layer_t *layer,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_object_linking_layer_plugin_t *lljit_object_linking_layer_add_unwind_info_registration_plugin(
    lljit_object_layer_t *layer,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_object_linking_layer_plugin_destroy(
    lljit_object_linking_layer_plugin_t *plugin);
LLJIT_NATIVE_EXPORT int lljit_object_linking_layer_plugin_is_closed(
    lljit_object_linking_layer_plugin_t *plugin);
LLJIT_NATIVE_EXPORT const char *lljit_object_linking_layer_plugin_kind(
    lljit_object_linking_layer_plugin_t *plugin);
LLJIT_NATIVE_EXPORT int lljit_object_linking_layer_plugin_remove(
    lljit_object_linking_layer_plugin_t *plugin,
    lljit_error_t **error);

LLJIT_NATIVE_EXPORT int lljit_engine_create_jitdylib(
    lljit_engine_t *engine,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_clear_jitdylib(
    lljit_engine_t *engine,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_jitdylib_t *lljit_engine_main_jitdylib(
    lljit_engine_t *engine,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_jitdylib_t *lljit_engine_process_symbols_jitdylib(
    lljit_engine_t *engine,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_jitdylib_t *lljit_engine_platform_jitdylib(
    lljit_engine_t *engine,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_jitdylib_t *lljit_engine_load_platform_dynamic_library(
    lljit_engine_t *engine,
    const char *path,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_jitdylib_t *lljit_engine_create_jitdylib_handle(
    lljit_engine_t *engine,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_jitdylib_t *lljit_engine_get_jitdylib_handle(
    lljit_engine_t *engine,
    const char *name,
    lljit_error_t **error);

LLJIT_NATIVE_EXPORT void lljit_jitdylib_destroy(lljit_jitdylib_t *jitdylib);
LLJIT_NATIVE_EXPORT const char *lljit_jitdylib_name(lljit_jitdylib_t *jitdylib);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_clear(
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_set_link_order(
    lljit_jitdylib_t *jitdylib,
    const lljit_jitdylib_t **order,
    uint64_t count,
    int link_against_self_first,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_add_to_link_order(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *target,
    int match_all_symbols,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_replace_in_link_order(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *old_target,
    lljit_jitdylib_t *new_target,
    int match_all_symbols,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_remove_from_link_order(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *target,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT const char *lljit_jitdylib_link_order_names(lljit_jitdylib_t *jitdylib);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_jitdylib_dfs_link_order_names(lljit_jitdylib_t *jitdylib);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_jitdylib_reverse_dfs_link_order_names(lljit_jitdylib_t *jitdylib);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_jitdylib_dump(lljit_jitdylib_t *jitdylib);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_remove_symbols(
    lljit_jitdylib_t *jitdylib,
    const char **symbols,
    uint64_t count,
    int mangle,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_definition_generator_t *lljit_jitdylib_add_process_symbols_generator(
    lljit_jitdylib_t *jitdylib,
    const char *global_prefix,
    lljit_symbol_predicate_callback_t predicate,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_definition_generator_t *lljit_jitdylib_add_dynamic_library_generator(
    lljit_jitdylib_t *jitdylib,
    const char *path,
    const char *global_prefix,
    lljit_symbol_predicate_callback_t predicate,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_definition_generator_t *lljit_jitdylib_add_callback_generator(
    lljit_jitdylib_t *jitdylib,
    lljit_definition_generator_callback_t callback,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_definition_generator_t *lljit_jitdylib_add_reexports_generator(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *source_jitdylib,
    int source_jitdylib_lookup_flags,
    lljit_symbol_predicate_callback_t predicate,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_definition_generator_t *lljit_jitdylib_add_static_library_generator_file(
    lljit_jitdylib_t *jitdylib,
    const char *path,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_definition_generator_t *lljit_jitdylib_add_static_library_generator(
    lljit_jitdylib_t *jitdylib,
    const char *archive_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_definition_generator_remove(
    lljit_definition_generator_t *generator,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_definition_generator_is_closed(
    lljit_definition_generator_t *generator);
LLJIT_NATIVE_EXPORT void lljit_definition_generator_destroy(lljit_definition_generator_t *generator);
LLJIT_NATIVE_EXPORT lljit_resource_tracker_t *lljit_jitdylib_create_resource_tracker(
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_resource_tracker_t *lljit_jitdylib_default_resource_tracker(
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error);

LLJIT_NATIVE_EXPORT void lljit_resource_tracker_destroy(lljit_resource_tracker_t *tracker);
LLJIT_NATIVE_EXPORT int lljit_resource_tracker_remove(
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_resource_tracker_transfer_to(
    lljit_resource_tracker_t *tracker,
    lljit_resource_tracker_t *target,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_resource_tracker_is_closed(lljit_resource_tracker_t *tracker);
LLJIT_NATIVE_EXPORT uint64_t lljit_resource_tracker_resource_key(
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);

LLJIT_NATIVE_EXPORT lljit_thread_safe_context_t *lljit_thread_safe_context_create(
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_thread_safe_context_destroy(lljit_thread_safe_context_t *context);
LLJIT_NATIVE_EXPORT int lljit_thread_safe_context_is_closed(lljit_thread_safe_context_t *context);

LLJIT_NATIVE_EXPORT void lljit_execution_session_destroy(lljit_execution_session_t *session);
LLJIT_NATIVE_EXPORT const char *lljit_execution_session_target_triple(lljit_execution_session_t *session);
LLJIT_NATIVE_EXPORT uint64_t lljit_execution_session_page_size(lljit_execution_session_t *session);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_execution_session_dump(lljit_execution_session_t *session);
LLJIT_NATIVE_EXPORT lljit_jitdylib_t *lljit_execution_session_create_jitdylib(
    lljit_execution_session_t *session,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_jitdylib_t *lljit_execution_session_create_bare_jitdylib(
    lljit_execution_session_t *session,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_jitdylib_t *lljit_execution_session_get_jitdylib_by_name(
    lljit_execution_session_t *session,
    const char *name,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_execution_session_remove_jitdylib(
    lljit_execution_session_t *session,
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_execution_session_remove_jitdylibs(
    lljit_execution_session_t *session,
    lljit_jitdylib_t **jitdylibs,
    uint64_t jitdylib_count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_execution_session_intern(
    lljit_execution_session_t *session,
    const char *symbol);
LLJIT_NATIVE_EXPORT int lljit_execution_session_symbol_pool_empty(lljit_execution_session_t *session);
LLJIT_NATIVE_EXPORT void lljit_execution_session_report_error(
    lljit_execution_session_t *session,
    const char *message);
LLJIT_NATIVE_EXPORT int lljit_execution_session_set_error_reporter(
    lljit_execution_session_t *session,
    lljit_error_reporter_callback_t callback,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_execution_session_clear_error_reporter(
    lljit_execution_session_t *session,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_resource_manager_t *lljit_execution_session_register_resource_manager(
    lljit_execution_session_t *session,
    lljit_resource_manager_remove_callback_t remove_callback,
    lljit_resource_manager_transfer_callback_t transfer_callback,
    void *user_data,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_resource_manager_unregister(
    lljit_resource_manager_t *manager,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_resource_manager_is_closed(lljit_resource_manager_t *manager);
LLJIT_NATIVE_EXPORT void lljit_resource_manager_destroy(lljit_resource_manager_t *manager);

LLJIT_NATIVE_EXPORT lljit_jit_target_machine_builder_t *lljit_jtmb_detect_host(lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_jit_target_machine_builder_t *lljit_jtmb_create_for_triple(
    const char *triple,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_jtmb_destroy(lljit_jit_target_machine_builder_t *jtmb);
LLJIT_NATIVE_EXPORT const char *lljit_jtmb_target_triple(lljit_jit_target_machine_builder_t *jtmb);
LLJIT_NATIVE_EXPORT const char *lljit_jtmb_cpu(lljit_jit_target_machine_builder_t *jtmb);
LLJIT_NATIVE_EXPORT const char *lljit_jtmb_features(lljit_jit_target_machine_builder_t *jtmb);
LLJIT_NATIVE_EXPORT const char *lljit_jtmb_relocation_model(lljit_jit_target_machine_builder_t *jtmb);
LLJIT_NATIVE_EXPORT const char *lljit_jtmb_code_model(lljit_jit_target_machine_builder_t *jtmb);
LLJIT_NATIVE_EXPORT lljit_target_options_t lljit_jtmb_target_options(lljit_jit_target_machine_builder_t *jtmb);
LLJIT_NATIVE_EXPORT int lljit_jtmb_set_cpu(
    lljit_jit_target_machine_builder_t *jtmb,
    const char *cpu,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jtmb_set_features(
    lljit_jit_target_machine_builder_t *jtmb,
    const char *features,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jtmb_add_features(
    lljit_jit_target_machine_builder_t *jtmb,
    const char **features,
    uint64_t count,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jtmb_set_codegen_opt_level(
    lljit_jit_target_machine_builder_t *jtmb,
    int opt_level,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jtmb_set_relocation_model(
    lljit_jit_target_machine_builder_t *jtmb,
    const char *model,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jtmb_set_code_model(
    lljit_jit_target_machine_builder_t *jtmb,
    const char *model,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jtmb_set_target_options(
    lljit_jit_target_machine_builder_t *jtmb,
    const lljit_target_options_t *options,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_jtmb_default_data_layout(
    lljit_jit_target_machine_builder_t *jtmb);
LLJIT_NATIVE_EXPORT int lljit_jtmb_create_target_machine(
    lljit_jit_target_machine_builder_t *jtmb,
    lljit_error_t **error);

LLJIT_NATIVE_EXPORT lljit_mangle_and_interner_t *lljit_mangle_and_interner_create(
    lljit_execution_session_t *session,
    const char *data_layout,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_mangle_and_interner_destroy(lljit_mangle_and_interner_t *mangler);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_mangle_and_interner_mangle(
    lljit_mangle_and_interner_t *mangler,
    const char *symbol);

LLJIT_NATIVE_EXPORT lljit_cxx_runtime_overrides_t *lljit_cxx_runtime_overrides_create(void);
LLJIT_NATIVE_EXPORT void lljit_cxx_runtime_overrides_destroy(lljit_cxx_runtime_overrides_t *overrides);
LLJIT_NATIVE_EXPORT int lljit_cxx_runtime_overrides_enable(
    lljit_cxx_runtime_overrides_t *overrides,
    lljit_jitdylib_t *jitdylib,
    lljit_mangle_and_interner_t *mangler,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_cxx_runtime_overrides_run_destructors(
    lljit_cxx_runtime_overrides_t *overrides,
    lljit_error_t **error);

LLJIT_NATIVE_EXPORT lljit_ctor_dtor_runner_t *lljit_ctor_dtor_runner_create(
    lljit_jitdylib_t *jitdylib,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_ctor_dtor_runner_destroy(lljit_ctor_dtor_runner_t *runner);
LLJIT_NATIVE_EXPORT int lljit_ctor_dtor_runner_add_constructors(
    lljit_ctor_dtor_runner_t *runner,
    lljit_thread_safe_module_t *module,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_ctor_dtor_runner_add_destructors(
    lljit_ctor_dtor_runner_t *runner,
    lljit_thread_safe_module_t *module,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_ctor_dtor_runner_run(
    lljit_ctor_dtor_runner_t *runner,
    lljit_error_t **error);

LLJIT_NATIVE_EXPORT lljit_thread_safe_module_t *lljit_parse_ir_module(
    lljit_thread_safe_context_t *context,
    const char *source_name,
    const char *ir,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_thread_safe_module_t *lljit_parse_bitcode_module(
    lljit_thread_safe_context_t *context,
    const char *source_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT void lljit_thread_safe_module_destroy(lljit_thread_safe_module_t *module);
LLJIT_NATIVE_EXPORT const char *lljit_thread_safe_module_source_name(lljit_thread_safe_module_t *module);
LLJIT_NATIVE_EXPORT int lljit_thread_safe_module_is_consumed(lljit_thread_safe_module_t *module);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_add_thread_safe_module(
    lljit_jitdylib_t *jitdylib,
    lljit_thread_safe_module_t *module,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_basic_ir_materialization_unit(
    lljit_jitdylib_t *jitdylib,
    lljit_thread_safe_module_t *module,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_basic_object_materialization_unit(
    lljit_jitdylib_t *jitdylib,
    const char *object_name,
    const char *data,
    uint64_t size,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_basic_object_file_materialization_unit(
    lljit_jitdylib_t *jitdylib,
    const char *path,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_add_ir(
    lljit_jitdylib_t *jitdylib,
    const char *module_name,
    const char *ir,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_add_bitcode(
    lljit_jitdylib_t *jitdylib,
    const char *module_name,
    const char *data,
    uint64_t size,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_add_object(
    lljit_jitdylib_t *jitdylib,
    const char *object_name,
    const char *data,
    uint64_t size,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_add_object_file(
    lljit_jitdylib_t *jitdylib,
    const char *path,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_link_static_library_file(
    lljit_jitdylib_t *jitdylib,
    const char *path,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_link_static_library(
    lljit_jitdylib_t *jitdylib,
    const char *archive_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_absolute_symbol(
    lljit_jitdylib_t *jitdylib,
    const char *name,
    uint64_t address,
    int exported,
    int weak,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_absolute_symbols(
    lljit_jitdylib_t *jitdylib,
    const char **names,
    const uint64_t *addresses,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t symbol_count,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_lazy_absolute_symbols(
    lljit_jitdylib_t *jitdylib,
    const char *unit_name,
    const char **symbols,
    uint64_t symbol_count,
    int exported,
    int weak,
    int mangle,
    int materialize_requested_only,
    lljit_absolute_materialization_callback_t callback,
    lljit_absolute_discard_callback_t discard_callback,
    void *user_data,
    const char *initializer_symbol,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_lazy_absolute_symbols_with_flags(
    lljit_jitdylib_t *jitdylib,
    const char *unit_name,
    const char **symbols,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t symbol_count,
    int mangle,
    int materialize_requested_only,
    lljit_absolute_materialization_callback_t callback,
    lljit_absolute_discard_callback_t discard_callback,
    void *user_data,
    const char *initializer_symbol,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_custom_materialization_unit(
    lljit_jitdylib_t *jitdylib,
    const char *unit_name,
    const char **symbols,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t symbol_count,
    int mangle,
    int materialize_requested_only,
    lljit_absolute_materialization_callback_t callback,
    lljit_absolute_discard_callback_t discard_callback,
    void *user_data,
    const char *initializer_symbol,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_alias(
    lljit_jitdylib_t *jitdylib,
    const char *alias_name,
    const char *aliasee_name,
    int exported,
    int weak,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_aliases(
    lljit_jitdylib_t *jitdylib,
    const char **alias_names,
    const char **aliasee_names,
    uint64_t alias_count,
    int exported,
    int weak,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_aliases_with_flags(
    lljit_jitdylib_t *jitdylib,
    const char **alias_names,
    const char **aliasee_names,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t alias_count,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_reexport(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *source_jitdylib,
    const char *alias_name,
    const char *aliasee_name,
    int exported,
    int weak,
    int mangle,
    int match_all_symbols,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_reexports(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *source_jitdylib,
    const char **alias_names,
    const char **aliasee_names,
    uint64_t alias_count,
    int exported,
    int weak,
    int mangle,
    int match_all_symbols,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_reexports_with_flags(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *source_jitdylib,
    const char **alias_names,
    const char **aliasee_names,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t alias_count,
    int mangle,
    int match_all_symbols,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_jitdylib_define_lazy_reexports_with_flags(
    lljit_jitdylib_t *jitdylib,
    lljit_jitdylib_t *source_jitdylib,
    lljit_lazy_call_through_manager_t *call_through_manager,
    lljit_indirect_stubs_manager_t *stubs_manager,
    const char **alias_names,
    const char **aliasee_names,
    const uint32_t *flags,
    const uint32_t *target_flags,
    uint64_t alias_count,
    int mangle,
    lljit_resource_tracker_t *tracker,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_jitdylib_lookup(
    lljit_jitdylib_t *jitdylib,
    const char *symbol,
    int mangle);
LLJIT_NATIVE_EXPORT lljit_result_symbol_t lljit_jitdylib_lookup_symbol(
    lljit_jitdylib_t *jitdylib,
    const char *symbol,
    int mangle);

LLJIT_NATIVE_EXPORT int lljit_engine_add_ir(
    lljit_engine_t *engine,
    const char *module_name,
    const char *ir,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_add_ir_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *module_name,
    const char *ir,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_lazy_engine_add_ir_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *module_name,
    const char *ir,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_lazy_jitdylib_add_thread_safe_module(
    lljit_jitdylib_t *jitdylib,
    lljit_thread_safe_module_t *module,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_lazy_engine_add_bitcode_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *module_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_add_bitcode_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *module_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_add_object_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *object_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_add_object_file_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *path,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_link_static_library_file_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *path,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_link_static_library_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *archive_name,
    const char *data,
    uint64_t size,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_add_symbol_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *name,
    uint64_t address,
    int exported,
    int weak,
    int mangle,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_add_process_symbols_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *global_prefix,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT int lljit_engine_add_dynamic_library_to_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *path,
    const char *global_prefix,
    lljit_error_t **error);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_engine_lookup(
    lljit_engine_t *engine,
    const char *symbol);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_engine_lookup_in_jitdylib(
    lljit_engine_t *engine,
    const char *jitdylib_name,
    const char *symbol,
    int mangle);
LLJIT_NATIVE_EXPORT lljit_result_u64_t lljit_engine_lookup_in_order(
    lljit_engine_t *engine,
    const lljit_jitdylib_t **order,
    uint64_t count,
    const char *symbol,
    int mangle);
LLJIT_NATIVE_EXPORT lljit_result_symbol_t lljit_engine_lookup_symbol_in_order(
    lljit_engine_t *engine,
    const lljit_jitdylib_t **order,
    uint64_t count,
    const char *symbol,
    int mangle);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_engine_lookup_symbols_in_order(
    lljit_engine_t *engine,
    const lljit_jitdylib_t **order,
    uint64_t order_count,
    const char **symbols,
    uint64_t symbol_count,
    int mangle,
    int weakly_referenced);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_engine_lookup_symbols_ex(
    lljit_engine_t *engine,
    const lljit_jitdylib_t **order,
    const int *order_flags,
    uint64_t order_count,
    const char **symbols,
    const int *symbol_flags,
    uint64_t symbol_count,
    int mangle,
    int lookup_kind,
    int required_state);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_engine_lookup_flags_ex(
    lljit_engine_t *engine,
    const lljit_jitdylib_t **order,
    const int *order_flags,
    uint64_t order_count,
    const char **symbols,
    const int *symbol_flags,
    uint64_t symbol_count,
    int mangle,
    int lookup_kind);

LLJIT_NATIVE_EXPORT lljit_call_result_void_t lljit_call_void_0_catching(uint64_t function_address);
LLJIT_NATIVE_EXPORT lljit_call_result_i32_t lljit_call_i32_0_catching(uint64_t function_address);
LLJIT_NATIVE_EXPORT lljit_call_result_i64_t lljit_call_i64_0_catching(uint64_t function_address);
LLJIT_NATIVE_EXPORT lljit_call_result_ptr_t lljit_call_ptr_0_catching(uint64_t function_address);
LLJIT_NATIVE_EXPORT lljit_call_result_i64_t lljit_call_i64_i64_catching(
    uint64_t function_address,
    int64_t arg0);
LLJIT_NATIVE_EXPORT lljit_call_result_i64_t lljit_call_i64_i64_i64_catching(
    uint64_t function_address,
    int64_t arg0,
    int64_t arg1);

LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_inspect_object(
    const char *data,
    uint64_t size);
LLJIT_NATIVE_EXPORT lljit_result_string_t lljit_inspect_object_file(
    const char *path);

#ifdef __cplusplus
}
#endif
