// Tests for fuse_1q_gates(): same result as applying the original gates one by one,
// fewer (never more) gates, and no mergeable 1-qubit gates left over.
#include "qcanopy/sim.hpp"

#include <cmath>
#include <cstdio>
#include <random>
#include <vector>

using namespace qcanopy;

namespace {
    int failures = 0;

#define CHECK(cond) \
    do { if (!(cond)) { std::printf("%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

    using K = GateKind;

    double max_diff(const StateVector& a, const StateVector& b) {
        double d = 0;
        for (std::size_t i = 0; i < a.amplitudes.size(); ++i)
            d = std::max(d, std::abs(a.amplitudes[i] - b.amplitudes[i]));
        return d;
    }

    Circuit random_circuit(int n, int num_gates, uint64_t seed, int two_q_one_in = 3) {
        std::mt19937_64 rng(seed);
        std::uniform_real_distribution<double> angle(-M_PI, M_PI);
        const K one_q[] = {K::H, K::X, K::Y, K::Z, K::S, K::Sdg, K::T, K::SX, K::RX, K::RY, K::RZ, K::P, K::U};
        const K two_q[] = {K::CX, K::CZ, K::SWAP};
        Circuit c(n);
        for (int g = 0; g < num_gates; ++g) {
            const auto q0 = static_cast<uint8_t>(rng() % n);
            if (n > 1 && two_q_one_in > 0 && rng() % two_q_one_in == 0) {
                auto q1 = static_cast<uint8_t>(rng() % (n - 1));
                if (q1 >= q0) ++q1;
                c.add(make_gate(two_q[rng() % 3], q0, q1));
            } else {
                c.add(make_gate(one_q[rng() % 13], q0, {angle(rng), angle(rng), angle(rng)}));
            }
        }
        c.global_phase = angle(rng);
        return c;
    }

    // Reference result without fusing: one single-gate circuit at a time
    // (fusing a one-gate circuit leaves it unchanged).
    StateVector gate_by_gate(const Simulator& sim, const Circuit& c) {
        StateVector s(c.n);
        for (const Gate& g : c.gates) {
            Circuit one(c.n);
            one.add(g);
            s = sim.execute(one, s);
        }
        s.apply_global_phase(c.global_phase);
        return s;
    }

    // True if some qubit has two 1-qubit gates with no 2-qubit gate on it in between.
    bool has_mergeable_pair(const Circuit& c) {
        std::vector<bool> open(c.n, false);   // last gate seen on q was a 1-qubit gate
        for (const Gate& g : c.gates) {
            if (g.nq == 1) {
                if (open[g.q[0]]) return true;
                open[g.q[0]] = true;
            } else {
                for (int k = 0; k < g.nq; ++k) open[g.q[k]] = false;
            }
        }
        return false;
    }

    void test_same_result() {
        const Simulator sim(false);   // CPU reference
        for (int n : {1, 2, 3, 5, 8}) {
            for (uint64_t seed = 1; seed <= 10; ++seed) {
                const Circuit c = random_circuit(n, 200, seed * 100 + n);
                const Circuit f = fuse_1q_gates(c);
                CHECK(f.n == c.n);
                CHECK(f.global_phase == c.global_phase);
                CHECK(f.size() <= c.size());
                CHECK(!has_mergeable_pair(f));
                CHECK(max_diff(gate_by_gate(sim, c), sim.execute(c)) < 1e-10);
            }
        }
    }

    void test_counts() {
        // Only 1-qubit gates: at most one gate per qubit remains.
        const Circuit only_1q = random_circuit(4, 500, 7, /*two_q_one_in=*/0);
        CHECK(fuse_1q_gates(only_1q).size() <= 4);

        // The example from the design notes:
        //   H q0; RZ q1; CX q2,q3; T q0; CX q0,q1; X q0  ->  5 gates (H and T on q0 merge)
        Circuit c(4);
        c.add(make_gate(K::H, 0)).add(make_gate(K::RZ, 1, {0.3, 0, 0}))
         .add(make_gate(K::CX, 2, 3)).add(make_gate(K::T, 0))
         .add(make_gate(K::CX, 0, 1)).add(make_gate(K::X, 0));
        const Circuit f = fuse_1q_gates(c);
        CHECK(f.size() == 5);
        CHECK(!has_mergeable_pair(f));

        // Single-gate runs keep their original kind (not turned into U1Q).
        Circuit one(2);
        one.add(make_gate(K::H, 0)).add(make_gate(K::CX, 0, 1));
        const Circuit g = fuse_1q_gates(one);
        CHECK(g.size() == 2 && g.gates[0].kind == K::H);

        // Empty circuit stays empty.
        CHECK(fuse_1q_gates(Circuit(3)).size() == 0);
    }

    // fuse = false must run the gates exactly as given (bit-identical to gate by gate).
    void test_fuse_off() {
        const Simulator merged(false), plain(false, 14, /*fuse=*/false);
        CHECK(merged.fuses() && !plain.fuses());
        for (uint64_t seed = 1; seed <= 5; ++seed) {
            const Circuit c = random_circuit(6, 200, seed);
            CHECK(max_diff(gate_by_gate(plain, c), plain.execute(c)) == 0.0);
            CHECK(max_diff(plain.execute(c), merged.execute(c)) < 1e-10);
        }
    }
} // namespace

int main() {
    test_fuse_off();
    test_same_result();
    test_counts();
    if (failures) { std::printf("%d failure(s)\n", failures); return 1; }
    std::printf("test_fuse: all passed\n");
    return 0;
}