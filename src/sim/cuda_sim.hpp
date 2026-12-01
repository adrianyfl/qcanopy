#pragma once
#include "qcanopy/sim.hpp"
namespace qcanopy::cuda {
    bool device_available();
    std::size_t free_memory();   // cudaMemGetInfo's free bytes (creates the context)
    void evolve(const Circuit& circuit, StateVector& state);
}