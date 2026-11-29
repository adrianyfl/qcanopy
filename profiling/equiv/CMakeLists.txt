# qcanopy_bench: testbenches for choosing `qcanopy check`'s default method (see README.md).
# Built only with -DQCANOPY_BUILD_PROFILING=ON; run.sh does that.

add_executable(qcanopy_bench bench.cpp)
target_link_libraries(qcanopy_bench PRIVATE
  qcanopy::cli qcanopy::equiv qcanopy::generator qcanopy::rewrite qcanopy_warnings)
find_package(Threads REQUIRED)
target_link_libraries(qcanopy_bench PRIVATE Threads::Threads)
