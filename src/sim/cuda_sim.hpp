#pragma once
#include <string>
#include "qcanopy/sim.hpp"
namespace qcanopy::cuda {
    bool device_available();
    void evolve(const Circuit& circuit, StateVector& state);
    GpuTimings last_timings();      // phases of this thread's most recent evolve()
    std::string device_name();      // name of device 0
}
