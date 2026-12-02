#include "qcanopy/reuse.hpp"
#include <chrono>
#include <map>
#include <numeric>
#include <set>
#include <stdexcept>

namespace qcanopy {
    namespace {
        using Clock = std::chrono::steady_clock;
        double elapsed(Clock::time_point start) {
            return std::chrono::duration<double>(Clock::now()-start).count();
        }
        void check_plan(const PrefixReusePlan& p, int n) {
            if (p.core.n != n || p.output_to_core.size() != static_cast<std::size_t>(n))
                throw std::invalid_argument("prefix plan width mismatch");
            auto mapping=p.output_to_core;
            std::sort(mapping.begin(),mapping.end());
            for (int q=0;q<n;++q) if (mapping[q]!=q) throw std::invalid_argument("prefix output mapping is not a permutation");
            validate(p.core);
            std::vector<int> wire_owner(n,-1), owner(p.core.size(),-1), seed_owner(p.core.size(),-1);
            for (std::size_t i=0;i<p.blocks.size();++i) {
                const auto& b=p.blocks[i];
                if (b.wires.empty() || b.wires.size()>4 || b.gates.empty() || b.key.empty())
                    throw std::invalid_argument("invalid prefix block");
                for (int q:b.wires) {
                    if (q<0 || q>=n || wire_owner[q]>=0) throw std::invalid_argument("overlapping prefix block wires");
                    wire_owner[q]=static_cast<int>(i);
                }
                for (auto g:b.gates) {
                    if (g>=p.core.size() || owner[g]>=0) throw std::invalid_argument("duplicate/unknown prefix gate");
                    owner[g]=static_cast<int>(i);
                    for (int j=0;j<p.core.gates[g].nq;++j)
                        if (std::find(b.wires.begin(),b.wires.end(),p.core.gates[g].q[j])==b.wires.end())
                            throw std::invalid_argument("prefix gate outside local ports");
                }
                if (b.seed_gates.empty()!=b.seed_key.empty()) throw std::invalid_argument("invalid seed key/gates");
                for (auto g:b.seed_gates) {
                    if (g>=p.core.size() || owner[g]!=static_cast<int>(i) || seed_owner[g]>=0)
                        throw std::invalid_argument("seed outside its execution block");
                    seed_owner[g]=static_cast<int>(i);
                }
            }
            std::vector<int> previous(n,-1);
            for (std::size_t g=0;g<p.core.size();++g) {
                const auto& gate=p.core.gates[g];
                for (int j=0;j<gate.nq;++j) {
                    const int q=gate.q[j], prev=previous[q];
                    if (prev>=0 && owner[g]>=0 && owner[prev]!=owner[g])
                        throw std::invalid_argument("execution block is not a causal prefix");
                    if (prev>=0 && seed_owner[g]>=0 && seed_owner[prev]!=seed_owner[g])
                        throw std::invalid_argument("cached seed is not a causal prefix");
                    previous[q]=static_cast<int>(g);
                }
            }
        }
        Circuit local_circuit(const Circuit& core, const PrefixBlock& b, const std::vector<std::size_t>& ids) {
            Circuit small(static_cast<int>(b.wires.size()));
            auto order=ids;std::sort(order.begin(),order.end());
            for (auto i:order) {
                Gate g=core.gates[i];
                for (int j=0;j<g.nq;++j)
                    g.q[j]=static_cast<uint8_t>(std::find(b.wires.begin(),b.wires.end(),g.q[j])-b.wires.begin());
                small.add(g);
            }
            return small;
        }
    }

    PrefixReuseResult execute_prefix_plan(const Circuit& original, const PrefixReusePlan& plan,
                                         const Simulator& simulator, bool cache_states) {
        PrefixReuseStats stats;
        if (plan.direct) return {simulator.execute(original),stats};
        check_plan(plan,original.n);
        // Tiny local states use the CPU; the full-state remainder uses the requested backend.
        const Simulator local(false,1);
        std::map<std::string,StateVector> full_cache,seed_cache;
        std::vector<StateVector> states;
        std::vector<bool> consumed(plan.core.size(),false);
        auto start=Clock::now();
        for (const auto& b:plan.blocks) {
            for (auto g:b.gates) consumed[g]=true;
            const auto full=cache_states?full_cache.find(b.key):full_cache.end();
            if (full!=full_cache.end()) {
                if (full->second.num_qbits!=static_cast<int>(b.wires.size())) throw std::invalid_argument("full cache width mismatch");
                states.push_back(full->second);++stats.full_cache_hits;
                stats.reused_gate_applications+=b.gates.size();continue;
            }
            StateVector initial(static_cast<int>(b.wires.size()));
            std::set<std::size_t> seed_ids(b.seed_gates.begin(),b.seed_gates.end());
            if (!b.seed_gates.empty()) {
                const auto seed=cache_states?seed_cache.find(b.seed_key):seed_cache.end();
                if (seed==seed_cache.end()) {
                    initial=local.execute(local_circuit(plan.core,b,b.seed_gates));
                    if (cache_states) seed_cache.emplace(b.seed_key,initial);
                    ++stats.seed_computations;
                    stats.local_gate_applications+=b.seed_gates.size();
                } else {
                    if (seed->second.num_qbits!=initial.num_qbits) throw std::invalid_argument("seed cache width mismatch");
                    initial=seed->second;++stats.seed_cache_hits;
                    stats.reused_gate_applications+=b.seed_gates.size();
                }
            }
            std::vector<std::size_t> rest;
            for (auto g:b.gates) if (!seed_ids.count(g)) rest.push_back(g);
            auto state=local.execute(local_circuit(plan.core,b,rest),std::move(initial));
            stats.local_gate_applications+=rest.size();
            if (cache_states) full_cache.emplace(b.key,state);
            states.push_back(std::move(state));
        }
        stats.local_seconds=elapsed(start);start=Clock::now();
        StateVector initial(original.n);
        if (!plan.blocks.empty()) {
            std::size_t occupied=0;
            for (const auto& b:plan.blocks) for (int q:b.wires) occupied|=std::size_t{1}<<q;
            for (std::size_t i=0;i<initial.amplitudes.size();++i) {
                if (i&~occupied) {initial.amplitudes[i]=0;continue;}
                cplx amplitude=1;
                for (std::size_t j=0;j<plan.blocks.size();++j) {
                    std::size_t sub=0;
                    const auto& wires=plan.blocks[j].wires;
                    for (std::size_t k=0;k<wires.size();++k) sub|=((i>>wires[k])&1)<<k;
                    amplitude*=states[j].amplitudes[sub];
                }
                initial.amplitudes[i]=amplitude;
            }
        }
        stats.assembly_seconds=elapsed(start);start=Clock::now();
        Circuit rest(original.n);rest.global_phase=plan.core.global_phase;
        for (std::size_t i=0;i<plan.core.size();++i) if (!consumed[i]) rest.add(plan.core.gates[i]);
        auto state=simulator.execute(rest,std::move(initial));
        stats.remaining_seconds=elapsed(start);start=Clock::now();
        bool remap=false;
        for (int q=0;q<original.n;++q) remap|=plan.output_to_core[q]!=q;
        if (remap) {
            StateVector restored(original.n);
            for (std::size_t i=0;i<state.amplitudes.size();++i) {
                std::size_t source=0;
                for (int q=0;q<original.n;++q) source|=((i>>q)&1)<<plan.output_to_core[q];
                restored.amplitudes[i]=state.amplitudes[source];
            }
            state=std::move(restored);
        }
        stats.mapping_seconds=elapsed(start);
        return {std::move(state),stats};
    }
}
