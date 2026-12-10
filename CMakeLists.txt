cmake_minimum_required(VERSION 3.20)

file(READ "${CMAKE_CURRENT_SOURCE_DIR}/src/lljit/_version.py" LLJIT_VERSION_SOURCE)
string(REGEX MATCH "__version__[ \t]*=[ \t]*[\"']([^\"']+)[\"']" LLJIT_VERSION_MATCH "${LLJIT_VERSION_SOURCE}")
if(NOT CMAKE_MATCH_1)
  message(FATAL_ERROR "Could not read lljit package version from src/lljit/_version.py")
endif()

project(lljit VERSION "${CMAKE_MATCH_1}" LANGUAGES C CXX)

if(NOT DEFINED LLVM_DIR AND DEFINED ENV{LLVM_DIR})
  set(LLVM_DIR "$ENV{LLVM_DIR}" CACHE PATH "Path to LLVMConfig.cmake")
endif()
if(NOT DEFINED LLVM_DIR AND EXISTS "/opt/homebrew/opt/llvm/lib/cmake/llvm/LLVMConfig.cmake")
  set(LLVM_DIR "/opt/homebrew/opt/llvm/lib/cmake/llvm" CACHE PATH "Path to LLVMConfig.cmake")
endif()

if(NOT DEFINED lld_DIR AND DEFINED ENV{lld_DIR})
  set(lld_DIR "$ENV{lld_DIR}" CACHE PATH "Path to lldConfig.cmake")
endif()

set(_LLJIT_LLD_ROOT_DEFAULT "")
if(DEFINED ENV{LLJIT_LLD_ROOT})
  set(_LLJIT_LLD_ROOT_DEFAULT "$ENV{LLJIT_LLD_ROOT}")
else()
  foreach(_LLJIT_LLD_CANDIDATE IN ITEMS
      "/opt/homebrew/opt/lld"
      "/usr/local/opt/lld"
  )
    if(NOT _LLJIT_LLD_ROOT_DEFAULT AND EXISTS "${_LLJIT_LLD_CANDIDATE}/include/lld/Common/Driver.h")
      set(_LLJIT_LLD_ROOT_DEFAULT "${_LLJIT_LLD_CANDIDATE}")
    endif()
  endforeach()
endif()
set(LLJIT_LLD_ROOT "${_LLJIT_LLD_ROOT_DEFAULT}" CACHE PATH "Optional root directory for LLD headers, libraries, and CMake package")
set(_LLJIT_LLD_PREFIX_HINTS)
if(LLJIT_LLD_ROOT)
  list(APPEND _LLJIT_LLD_PREFIX_HINTS "${LLJIT_LLD_ROOT}")
endif()
foreach(_LLJIT_LLD_CANDIDATE IN ITEMS
    "/opt/homebrew/opt/lld"
    "/usr/local/opt/lld"
)
  if(EXISTS "${_LLJIT_LLD_CANDIDATE}")
    list(APPEND _LLJIT_LLD_PREFIX_HINTS "${_LLJIT_LLD_CANDIDATE}")
  endif()
endforeach()
list(REMOVE_DUPLICATES _LLJIT_LLD_PREFIX_HINTS)
foreach(_LLJIT_LLD_PREFIX IN LISTS _LLJIT_LLD_PREFIX_HINTS)
  if(NOT DEFINED lld_DIR AND EXISTS "${_LLJIT_LLD_PREFIX}/lib/cmake/lld")
    set(lld_DIR "${_LLJIT_LLD_PREFIX}/lib/cmake/lld" CACHE PATH "Path to lldConfig.cmake")
  endif()
endforeach()
if(LLJIT_LLD_ROOT)
  message(STATUS "Using LLD root hint: ${LLJIT_LLD_ROOT}")
endif()

find_package(LLVM REQUIRED CONFIG)
find_package(lld QUIET CONFIG)

message(STATUS "Found LLVM ${LLVM_PACKAGE_VERSION}")
message(STATUS "Using LLVMConfig.cmake in: ${LLVM_DIR}")
if(lld_FOUND)
  message(STATUS "Found LLD package")
  set(LLJIT_HAS_LLD_CONFIG 1)
else()
  message(STATUS "LLD package not found; final executable/shared linking will report unavailable")
  set(LLJIT_HAS_LLD_CONFIG 0)
endif()

if(CMAKE_CONFIGURATION_TYPES)
  set(LLJIT_NATIVE_BUILD_TYPE "$<CONFIG>")
elseif(CMAKE_BUILD_TYPE)
  set(LLJIT_NATIVE_BUILD_TYPE "${CMAKE_BUILD_TYPE}")
else()
  set(LLJIT_NATIVE_BUILD_TYPE "unknown")
endif()

find_program(LLJIT_LLVM_CONFIG_EXECUTABLE
  NAMES llvm-config llvm-config-${LLVM_VERSION_MAJOR}
  HINTS "${LLVM_TOOLS_BINARY_DIR}"
  NO_DEFAULT_PATH
)
if(NOT LLJIT_LLVM_CONFIG_EXECUTABLE)
  find_program(LLJIT_LLVM_CONFIG_EXECUTABLE
    NAMES llvm-config llvm-config-${LLVM_VERSION_MAJOR}
  )
endif()
if(NOT LLJIT_LLVM_CONFIG_EXECUTABLE)
  set(LLJIT_LLVM_CONFIG_EXECUTABLE "")
endif()

if(NOT DEFINED LLJIT_LLD_INCLUDE_DIR AND DEFINED ENV{LLJIT_LLD_INCLUDE_DIR})
  set(LLJIT_LLD_INCLUDE_DIR "$ENV{LLJIT_LLD_INCLUDE_DIR}" CACHE PATH "Path to LLD include directory")
endif()
if(NOT DEFINED LLJIT_LLD_LIBRARY_DIR AND DEFINED ENV{LLJIT_LLD_LIBRARY_DIR})
  set(LLJIT_LLD_LIBRARY_DIR "$ENV{LLJIT_LLD_LIBRARY_DIR}" CACHE PATH "Path to directory containing LLD libraries")
endif()
find_path(LLJIT_LLD_INCLUDE_DIR
  NAMES lld/Common/Driver.h
  HINTS
    ${_LLJIT_LLD_PREFIX_HINTS}
    "${LLJIT_LLD_ROOT}/include"
    ${LLVM_INCLUDE_DIRS}
    "${LLVM_TOOLS_BINARY_DIR}/../include"
    "/opt/homebrew/opt/lld/include"
    "/usr/local/opt/lld/include"
    "/opt/homebrew/opt/llvm/include"
  PATH_SUFFIXES include
)
if(NOT LLJIT_LLD_INCLUDE_DIR)
  set(LLJIT_LLD_INCLUDE_DIR "")
endif()

if(NOT DEFINED LLJIT_LLD_COMMON_LIBRARY AND DEFINED ENV{LLJIT_LLD_COMMON_LIBRARY})
  set(LLJIT_LLD_COMMON_LIBRARY "$ENV{LLJIT_LLD_COMMON_LIBRARY}" CACHE FILEPATH "Path to lldCommon library")
endif()
if(NOT DEFINED LLJIT_LLD_MACHO_LIBRARY AND DEFINED ENV{LLJIT_LLD_MACHO_LIBRARY})
  set(LLJIT_LLD_MACHO_LIBRARY "$ENV{LLJIT_LLD_MACHO_LIBRARY}" CACHE FILEPATH "Path to lldMachO library")
endif()
find_library(LLJIT_LLD_COMMON_LIBRARY
  NAMES lldCommon
  HINTS
    "${LLJIT_LLD_LIBRARY_DIR}"
    ${_LLJIT_LLD_PREFIX_HINTS}
    "${LLJIT_LLD_ROOT}/lib"
    "${LLVM_LIBRARY_DIR}"
    "/opt/homebrew/opt/lld/lib"
    "/usr/local/opt/lld/lib"
    "/opt/homebrew/opt/llvm/lib"
  PATH_SUFFIXES lib
)
find_library(LLJIT_LLD_MACHO_LIBRARY
  NAMES lldMachO
  HINTS
    "${LLJIT_LLD_LIBRARY_DIR}"
    ${_LLJIT_LLD_PREFIX_HINTS}
    "${LLJIT_LLD_ROOT}/lib"
    "${LLVM_LIBRARY_DIR}"
    "/opt/homebrew/opt/lld/lib"
    "/usr/local/opt/lld/lib"
    "/opt/homebrew/opt/llvm/lib"
  PATH_SUFFIXES lib
)
if(LLJIT_LLD_COMMON_LIBRARY AND LLJIT_LLD_MACHO_LIBRARY)
  set(LLJIT_HAS_LLD_LINK_LIBRARIES 1)
else()
  set(LLJIT_HAS_LLD_LINK_LIBRARIES 0)
endif()
if(NOT LLJIT_LLD_COMMON_LIBRARY)
  set(LLJIT_LLD_COMMON_LIBRARY "")
endif()
if(NOT LLJIT_LLD_MACHO_LIBRARY)
  set(LLJIT_LLD_MACHO_LIBRARY "")
endif()
if(APPLE AND LLJIT_LLD_INCLUDE_DIR AND LLJIT_LLD_COMMON_LIBRARY AND LLJIT_LLD_MACHO_LIBRARY)
  set(LLJIT_HAS_MACHO_LLD_LINKER 1)
else()
  set(LLJIT_HAS_MACHO_LLD_LINKER 0)
endif()
set(LLJIT_MACOS_SYSROOT "${CMAKE_OSX_SYSROOT}" CACHE PATH "macOS SDK path used by the in-process Mach-O linker")
if(APPLE AND NOT LLJIT_MACOS_SYSROOT AND EXISTS "/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk")
  set(LLJIT_MACOS_SYSROOT "/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk" CACHE PATH "macOS SDK path used by the in-process Mach-O linker" FORCE)
endif()
if(CMAKE_OSX_DEPLOYMENT_TARGET)
  set(LLJIT_MACOS_MIN_VERSION "${CMAKE_OSX_DEPLOYMENT_TARGET}")
else()
  set(LLJIT_MACOS_MIN_VERSION "11.0")
endif()
if(CMAKE_SYSTEM_PROCESSOR)
  set(LLJIT_DARWIN_ARCH "${CMAKE_SYSTEM_PROCESSOR}")
else()
  set(LLJIT_DARWIN_ARCH "${CMAKE_HOST_SYSTEM_PROCESSOR}")
endif()
set(LLJIT_CLANG_RT_OSX_LIBRARY "" CACHE FILEPATH "Optional compiler runtime archive passed to the in-process Mach-O linker")
if(APPLE AND NOT LLJIT_CLANG_RT_OSX_LIBRARY)
  execute_process(
    COMMAND "${CMAKE_CXX_COMPILER}" --print-resource-dir
    OUTPUT_VARIABLE _LLJIT_CLANG_RESOURCE_DIR
    OUTPUT_STRIP_TRAILING_WHITESPACE
    ERROR_QUIET
  )
  if(_LLJIT_CLANG_RESOURCE_DIR AND EXISTS "${_LLJIT_CLANG_RESOURCE_DIR}/lib/darwin/libclang_rt.osx.a")
    set(LLJIT_CLANG_RT_OSX_LIBRARY "${_LLJIT_CLANG_RESOURCE_DIR}/lib/darwin/libclang_rt.osx.a" CACHE FILEPATH "Optional compiler runtime archive passed to the in-process Mach-O linker" FORCE)
  endif()
endif()

add_library(lljit_native SHARED
  src/native/build_info_api.cpp
  src/native/cy_debug_info_api.cpp
  src/native/cy_ir_api.cpp
  src/native/cy_support_runtime_api.cpp
  src/native/eh_test_api.cpp
  src/native/engine_core_api.cpp
  src/native/error_api.cpp
  src/native/execution_session_api.cpp
  src/native/final_artifact_api.cpp
  src/native/indirection_api.cpp
  src/native/ir_transform_api.cpp
  src/native/jitdylib_api.cpp
  src/native/jtmb_runtime_api.cpp
  src/native/layer_api.cpp
  src/native/llvm_module_utils.cpp
  src/native/materialization_api.cpp
  src/native/native_common.cpp
  src/native/object_inspection_api.cpp
  src/native/orc_common.cpp
  src/native/safe_entry_api.cpp
  src/native/symbol_utils.cpp
  src/native/thread_safe_module_api.cpp
)

set(LLJIT_CY_SUPPORT_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../support" CACHE PATH "Path to cy-lang support runtime sources")
set(LLJIT_CY_SUPPORT_RUNTIME_SOURCE_NAMES
  "_print.cpp"
  "_time.cpp"
  "basic_types.cpp"
  "eh.cpp"
  "hash_table.cpp"
  "list.cpp"
  "memory.cpp"
  "vref.cpp"
)
set(LLJIT_CY_SUPPORT_RUNTIME_SOURCE_LIST)
foreach(source_name IN LISTS LLJIT_CY_SUPPORT_RUNTIME_SOURCE_NAMES)
  list(APPEND LLJIT_CY_SUPPORT_RUNTIME_SOURCE_LIST "support/${source_name}")
endforeach()
list(JOIN LLJIT_CY_SUPPORT_RUNTIME_SOURCE_LIST "," LLJIT_CY_SUPPORT_RUNTIME_SOURCES_CSV)
set(LLJIT_CY_SUPPORT_RUNTIME_SOURCE_HASH "")
if(EXISTS "${LLJIT_CY_SUPPORT_DIR}/basic_types.cpp")
  option(LLJIT_ENABLE_CY_SUPPORT_RUNTIME "Compile cy-lang support runtime into lljit_native" ON)
else()
  option(LLJIT_ENABLE_CY_SUPPORT_RUNTIME "Compile cy-lang support runtime into lljit_native" OFF)
endif()

if(LLJIT_ENABLE_CY_SUPPORT_RUNTIME)
  set(LLJIT_CY_SUPPORT_RUNTIME_ABSOLUTE_SOURCES)
  set(LLJIT_CY_SUPPORT_RUNTIME_SOURCE_HASH_INPUT "")
  foreach(source_name IN LISTS LLJIT_CY_SUPPORT_RUNTIME_SOURCE_NAMES)
    set(source_path "${LLJIT_CY_SUPPORT_DIR}/${source_name}")
    list(APPEND LLJIT_CY_SUPPORT_RUNTIME_ABSOLUTE_SOURCES "${source_path}")
    target_sources(lljit_native PRIVATE "${source_path}")
    file(SHA256 "${source_path}" source_hash)
    string(APPEND LLJIT_CY_SUPPORT_RUNTIME_SOURCE_HASH_INPUT "support/${source_name}:${source_hash}\n")
  endforeach()
  string(SHA256 LLJIT_CY_SUPPORT_RUNTIME_SOURCE_HASH "${LLJIT_CY_SUPPORT_RUNTIME_SOURCE_HASH_INPUT}")
  target_include_directories(lljit_native PRIVATE "${LLJIT_CY_SUPPORT_DIR}")
  target_compile_definitions(lljit_native PRIVATE LLJIT_ENABLE_CY_SUPPORT_RUNTIME=1)

  add_library(lljit_cy_support_runtime STATIC
    ${LLJIT_CY_SUPPORT_RUNTIME_ABSOLUTE_SOURCES}
  )
  target_include_directories(lljit_cy_support_runtime PRIVATE "${LLJIT_CY_SUPPORT_DIR}")
  target_compile_features(lljit_cy_support_runtime PRIVATE cxx_std_23)
  target_compile_definitions(lljit_cy_support_runtime PRIVATE LLJIT_ENABLE_CY_SUPPORT_RUNTIME=1)
  set_target_properties(lljit_cy_support_runtime PROPERTIES
    OUTPUT_NAME "lljit_cy_support_runtime"
    CXX_EXTENSIONS NO
    POSITION_INDEPENDENT_CODE ON
  )
endif()

target_compile_features(lljit_native PRIVATE cxx_std_23)
target_include_directories(lljit_native
  PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src/native
    ${LLVM_INCLUDE_DIRS}
)
target_compile_definitions(lljit_native
  PRIVATE
    LLJIT_NATIVE_VERSION="${PROJECT_VERSION}"
    LLJIT_NATIVE_BUILD_TYPE="${LLJIT_NATIVE_BUILD_TYPE}"
    LLJIT_NATIVE_COMPILER_ID="${CMAKE_CXX_COMPILER_ID}"
    LLJIT_NATIVE_COMPILER_VERSION="${CMAKE_CXX_COMPILER_VERSION}"
    LLJIT_NATIVE_LLVM_CONFIG_PATH="${LLJIT_LLVM_CONFIG_EXECUTABLE}"
    LLJIT_NATIVE_LLD_ROOT="${LLJIT_LLD_ROOT}"
    LLJIT_NATIVE_LLD_CONFIG_FOUND=${LLJIT_HAS_LLD_CONFIG}
    LLJIT_NATIVE_LLD_INCLUDE_DIR="${LLJIT_LLD_INCLUDE_DIR}"
    LLJIT_NATIVE_LLD_LIBRARY_DIR="${LLJIT_LLD_LIBRARY_DIR}"
    LLJIT_NATIVE_LLD_COMMON_LIBRARY="${LLJIT_LLD_COMMON_LIBRARY}"
    LLJIT_NATIVE_LLD_MACHO_LIBRARY="${LLJIT_LLD_MACHO_LIBRARY}"
    LLJIT_NATIVE_LLD_LINK_LIBRARIES_FOUND=${LLJIT_HAS_LLD_LINK_LIBRARIES}
    LLJIT_NATIVE_HAS_MACHO_LLD_LINKER=${LLJIT_HAS_MACHO_LLD_LINKER}
    LLJIT_NATIVE_DARWIN_ARCH="${LLJIT_DARWIN_ARCH}"
    LLJIT_NATIVE_MACOS_SYSROOT="${LLJIT_MACOS_SYSROOT}"
    LLJIT_NATIVE_MACOS_MIN_VERSION="${LLJIT_MACOS_MIN_VERSION}"
    LLJIT_NATIVE_CLANG_RT_OSX_LIBRARY="${LLJIT_CLANG_RT_OSX_LIBRARY}"
    LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCES="${LLJIT_CY_SUPPORT_RUNTIME_SOURCES_CSV}"
    LLJIT_NATIVE_CY_SUPPORT_RUNTIME_SOURCE_HASH="${LLJIT_CY_SUPPORT_RUNTIME_SOURCE_HASH}"
)

llvm_config(lljit_native USE_SHARED orcjit native irreader object passes linker)
if(LLJIT_HAS_MACHO_LLD_LINKER)
  target_include_directories(lljit_native PRIVATE "${LLJIT_LLD_INCLUDE_DIR}")
  target_link_libraries(lljit_native PRIVATE "${LLJIT_LLD_COMMON_LIBRARY}" "${LLJIT_LLD_MACHO_LIBRARY}")
endif()

set_target_properties(lljit_native PROPERTIES
  OUTPUT_NAME "lljit_native"
  CXX_EXTENSIONS NO
  CXX_VISIBILITY_PRESET hidden
  VISIBILITY_INLINES_HIDDEN YES
)

install(TARGETS lljit_native
  LIBRARY DESTINATION lljit
  RUNTIME DESTINATION lljit
  ARCHIVE DESTINATION lljit
)

if(TARGET lljit_cy_support_runtime)
  install(TARGETS lljit_cy_support_runtime
    ARCHIVE DESTINATION lljit
  )
endif()
