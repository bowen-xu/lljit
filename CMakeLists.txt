cmake_minimum_required(VERSION 3.20)

file(READ "${CMAKE_CURRENT_SOURCE_DIR}/src/lljit/_version.py" LLJIT_VERSION_SOURCE)
string(REGEX MATCH "__version__[ \t]*=[ \t]*[\"']([^\"']+)[\"']" LLJIT_VERSION_MATCH "${LLJIT_VERSION_SOURCE}")
if(NOT CMAKE_MATCH_1)
  message(FATAL_ERROR "Could not read lljit package version from src/lljit/_version.py")
endif()

project(lljit VERSION "${CMAKE_MATCH_1}" LANGUAGES C CXX)

if(NOT DEFINED LLVM_DIR AND EXISTS "/opt/homebrew/opt/llvm/lib/cmake/llvm/LLVMConfig.cmake")
  set(LLVM_DIR "/opt/homebrew/opt/llvm/lib/cmake/llvm" CACHE PATH "Path to LLVMConfig.cmake")
endif()

find_package(LLVM REQUIRED CONFIG)

message(STATUS "Found LLVM ${LLVM_PACKAGE_VERSION}")
message(STATUS "Using LLVMConfig.cmake in: ${LLVM_DIR}")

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

add_library(lljit_native SHARED
  src/native/c_api.cpp
)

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
)

llvm_config(lljit_native USE_SHARED orcjit native irreader object)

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
