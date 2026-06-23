cmake_minimum_required(VERSION 3.20)

project(lljit VERSION 0.0.0 LANGUAGES C CXX)

find_package(LLVM REQUIRED CONFIG)

message(STATUS "Found LLVM ${LLVM_PACKAGE_VERSION}")
message(STATUS "Using LLVMConfig.cmake in: ${LLVM_DIR}")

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
