# bench_compare: CPU vs GPU vs gate-merging timings on generator datasets.
# See profiling/compare/README.md.
add_executable(bench_compare bench_compare.cpp)
target_link_libraries(bench_compare PRIVATE qcanopy::sim qcanopy::generator qcanopy_warnings)

if(CMAKE_BUILD_TYPE AND NOT CMAKE_BUILD_TYPE MATCHES "Release|RelWithDebInfo")
  message(WARNING "bench_compare: CMAKE_BUILD_TYPE=${CMAKE_BUILD_TYPE}; use Release for timing")
endif()
