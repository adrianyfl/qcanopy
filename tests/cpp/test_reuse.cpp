#include "qcanopy/reuse.hpp"
#include "qcanopy/parser.hpp"
#include <cmath>
#include <iostream>
#include <stdexcept>

using namespace qcanopy;
int main() {
    try {
        Circuit c(4);c.global_phase=.37;
        // Two identical entangled A blocks, followed by different r_i and a cross-block gate.
        for (int offset:{0,2}) {
            c.add(make_gate(GateKind::H,offset));
            c.add(make_gate(GateKind::CX,offset,offset+1));
            c.add(make_gate(GateKind::T,offset+1));
            c.add(make_gate(offset?GateKind::Y:GateKind::X,offset));
        }
        c.add(make_gate(GateKind::CX,1,2));
        PrefixReusePlan p;p.direct=false;p.core=c;p.output_to_core={0,1,2,3};
        p.blocks={{{0,1,2,3},{0,1},"Ar1",{0,1,2},"A"},
                  {{4,5,6,7},{2,3},"Ar2",{4,5,6},"A"}};
        const Simulator sim(false,1);
        const auto reference=sim.execute(c);
        auto output=execute_prefix_plan(c,p,sim);
        if (output.stats.seed_computations!=1 || output.stats.seed_cache_hits!=1 ||
            output.stats.local_gate_applications!=5 || output.stats.reused_gate_applications!=3)
            throw std::runtime_error("incorrect seed reuse counters");
        for (std::size_t i=0;i<reference.amplitudes.size();++i)
            if (std::abs(reference.amplitudes[i]-output.state.amplitudes[i])>1e-12)
                throw std::runtime_error("cached A+r_i state differs from direct simulation");
        // Output permutation is part of single-circuit simulation, including phase.
        Circuit swapped=c;swapped.add(make_gate(GateKind::SWAP,0,3));
        p.output_to_core={3,1,2,0};output=execute_prefix_plan(swapped,p,sim);
        const auto expected=sim.execute(swapped);
        for (std::size_t i=0;i<expected.amplitudes.size();++i)
            if (std::abs(expected.amplitudes[i]-output.state.amplitudes[i])>1e-12)
                throw std::runtime_error("output mapping or global phase was lost");
        // A seed may not consume a later gate without its input dependency.
        auto bad=p;bad.blocks[0].seed_gates={2};
        bool rejected=false;
        try {execute_prefix_plan(swapped,bad,sim);} catch (const std::invalid_argument&) {rejected=true;}
        if (!rejected) throw std::runtime_error("noncausal seed accepted");
        bad=p;bad.blocks[1].wires={0,3};rejected=false;
        try {execute_prefix_plan(swapped,bad,sim);} catch (const std::invalid_argument&) {rejected=true;}
        if (!rejected) throw std::runtime_error("overlapping block ports accepted");
        std::cout<<"prefix state reuse tests passed\n";return 0;
    } catch (const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}
