#pragma once
#include "qcanopy/sim.hpp"
namespace qcanopy::cuda {
    bool device_available();
    std::size_t free_memory();   // cudaMemGetInfo's free bytes (creates the context)
    std::string device_name();   // name of device 0 ("" on error)
    void evolve(const Circuit& circuit, StateVector& state);
}