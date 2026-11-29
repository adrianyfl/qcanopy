cmake_minimum_required(VERSION 3.18)
project(qcanopy VERSION 0.1.0 LANGUAGES CXX)
 
option(QCANOPY_BUILD_TESTS "Build unit tests" ON)
option(QCANOPY_BUILD_PROFILING "Build the equivalence-checking testbench (profiling/equiv)" OFF)
 
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()
 
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON) 
 
# Shared warning flags: link into every target we own
add_library(qcanopy_warnings INTERFACE)
if(MSVC)
  target_compile_options(qcanopy_warnings INTERFACE $<$<COMPILE_LANGUAGE:CXX>:/W4 /permissive->)
else()
  target_compile_options(qcanopy_warnings INTERFACE $<$<COMPILE_LANGUAGE:CXX>:-Wall -Wextra -Wpedantic>)
endif()
 
# Python 3.9+ runs the rewriting/ pair prover for `qcanopy check`; optional (check falls back
# to plain simulation without it).
find_package(Python3 3.9 COMPONENTS Interpreter QUIET)

# Modules
add_subdirectory(src/ir)                # qcanopy::ir
add_subdirectory(src/parser)             # qcanopy::parser
add_subdirectory(src/rewrite)            # qcanopy::rewrite
add_subdirectory(src/sim)                # qcanpoy::sim
add_subdirectory(src/equiv)              # qcanopy::equiv
add_subdirectory(src/generator)          # qcanopy::generator, qcanopy_generate
add_subdirectory(src/cli)                # qcanopy::cli, qcanopy (the CLI binary)
if(QCANOPY_BUILD_PROFILING)
  add_subdirectory(profiling/equiv)      # qcanopy_bench
endif()
 
# Tests
if(QCANOPY_BUILD_TESTS)
  enable_testing()
  add_subdirectory(tests)
endif()
