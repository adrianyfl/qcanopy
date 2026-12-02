#pragma once

#include "qcanopy/sim.hpp"
#include <string>
#include <vector>

namespace qcanopy {
    // Single zero-input circuit only. Pair equivalence uses a separate API.
    struct PrefixBlock {
        std::vector<std::size_t> gates;
        std::vector<int> wires;
        std::string key;
        std::vector<std::size_t> seed_gates;
        std::string seed_key;
    };
    struct PrefixReusePlan {
        bool direct = true;
        bool semantic_search = false;
        Circuit core;
        std::vector<int> output_to_core;
        std::vector<PrefixBlock> blocks;
    };
    struct PrefixReuseStats {
        std::size_t seed_computations = 0, seed_cache_hits = 0, full_cache_hits = 0;
        std::size_t local_gate_applications = 0, reused_gate_applications = 0;
        double local_seconds = 0, assembly_seconds = 0, remaining_seconds = 0, mapping_seconds = 0;
    };
    struct PrefixReuseResult {
        StateVector state;
        PrefixReuseStats stats;
    };

    // Cache lifetime is ONE invocation. Exact-unitary keys come from a trusted planner.
    // Validate causal cuts/ports, calculate A once, continue each local A+r_i block,
    // assemble the state, execute the remainder and restore the output permutation.
    PrefixReuseResult execute_prefix_plan(const Circuit& original, const PrefixReusePlan& plan,
                                         const Simulator& simulator, bool cache_states = true);
}
