# qcanopy_rewrite: normalization and rewrite passes over CircuitDAG (include/qcanopy/normalize.hpp).

add_library(qcanopy_rewrite STATIC
  normalize.cpp
  peel.cpp
)
add_library(qcanopy::rewrite ALIAS qcanopy_rewrite)

target_link_libraries(qcanopy_rewrite PUBLIC qcanopy::ir PRIVATE qcanopy_warnings)

find_package(Threads REQUIRED)
add_executable(qcanopy_region_rewriter region_main.cpp region_kernel.cpp)
target_include_directories(qcanopy_region_rewriter PRIVATE ${PROJECT_SOURCE_DIR}/src/generator)
target_link_libraries(qcanopy_region_rewriter PRIVATE Threads::Threads qcanopy_warnings)
