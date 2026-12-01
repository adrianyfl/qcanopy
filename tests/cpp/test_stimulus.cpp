// Tests for stimulus generation (Haar-random states) and Simulator::execute from an initial state.
#include "qcanopy/stimulus.hpp"

#include <cmath>
#include <cstdio>
#include <stdexcept>

using namespace qcanopy;

namespace {
    int failures = 0;

#define CHECK(cond) \
    do { if (!(cond)) { std::printf("%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

    double norm_sq(const StateVector& s) {
        double t = 0.0;
        for (const auto& a : s.amplitudes) t += std::norm(a);
        return t;
    }

    cplx inner(const StateVector& a, const StateVector& b) {
        cplx t{0.0, 0.0};
        for (std::size_t i = 0; i < a.amplitudes.size(); ++i) t += std::conj(a.amplitudes[i]) * b.amplitudes[i];
        return t;
    }

    bool same_state(const StateVector& a, const StateVector& b, double tol = 0.0) {
        if (a.num_qbits != b.num_qbits || a.amplitudes.size() != b.amplitudes.size()) return false;
        for (std::size_t i = 0; i < a.amplitudes.size(); ++i)
            if (std::abs(a.amplitudes[i] - b.amplitudes[i]) > tol) return false;
        return true;
    }

    void test_shape_and_norm() {
        for (int n = 0; n <= 8; ++n) {
            const StateVector s = haar_random_state(n, 42 + n);
            CHECK(s.num_qbits == n);
            CHECK(s.amplitudes.size() == (std::size_t{1} << n));
            CHECK(std::abs(norm_sq(s) - 1.0) < 1e-12);
        }
    }

    void test_determinism() {
        CHECK(same_state(haar_random_state(5, 7), haar_random_state(5, 7)));
        CHECK(!same_state(haar_random_state(5, 7), haar_random_state(5, 8), 1e-6));

        // Batch entries depend only on (n, seed, k): a longer batch extends a shorter one.
        const auto short_batch = haar_random_states(4, 3, 99).states;
        const auto long_batch = haar_random_states(4, 10, 99).states;
        CHECK(short_batch.size() == 3 && long_batch.size() == 10);
        for (std::size_t k = 0; k < short_batch.size(); ++k) CHECK(same_state(short_batch[k], long_batch[k]));
        // Batch entries are distinct from one another.
        CHECK(!same_state(long_batch[0], long_batch[1], 1e-6));
        CHECK(haar_random_states(3, 0, 1).empty());
    }

    void test_invalid_qubit_count() {
        bool threw = false;
        try { (void)haar_random_state(-1, 0); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
    }

    // Moments of the Haar measure on C^d: for each basis index i,
    //   E|a_i|^2 = 1/d,   E|a_i|^4 = 2/(d(d+1)),
    // and for two independent Haar states, E|<psi|phi>|^2 = 1/d.
    // Seeds are fixed, so this is deterministic; tolerances are ~5 standard errors.
    void test_haar_moments() {
        const int n = 2;
        const std::size_t d = std::size_t{1} << n;
        const std::size_t samples = 20000;
        const auto states = haar_random_states(n, samples, 2026).states;

        for (std::size_t i = 0; i < d; ++i) {
            double m2 = 0.0, m4 = 0.0;
            for (const auto& s : states) {
                const double p = std::norm(s.amplitudes[i]);
                m2 += p;
                m4 += p * p;
            }
            m2 /= samples;
            m4 /= samples;
            CHECK(std::abs(m2 - 1.0 / d) < 0.007);
            CHECK(std::abs(m4 - 2.0 / (d * (d + 1))) < 0.006);
        }

        // Real/imag parts should be unbiased (no preferred phase).
        cplx mean_amp{0.0, 0.0};
        for (const auto& s : states) mean_amp += s.amplitudes[0];
        mean_amp /= static_cast<double>(samples);
        CHECK(std::abs(mean_amp) < 0.02);

        double overlap = 0.0;
        for (std::size_t k = 0; k + 1 < samples; k += 2) overlap += std::norm(inner(states[k], states[k + 1]));
        overlap /= (samples / 2);
        CHECK(std::abs(overlap - 1.0 / d) < 0.01);
    }

    // Single-qubit reduced density matrix of qubit k: returns {rho00, rho01}; rho11 = 1 - rho00.
    struct Marginal { double p0; cplx coh; };
    Marginal marginal(const StateVector& s, int k) {
        const std::size_t bit = std::size_t{1} << k;
        Marginal m{0.0, {0.0, 0.0}};
        for (std::size_t i = 0; i < s.amplitudes.size(); ++i) {
            if (i & bit) continue;
            m.p0 += std::norm(s.amplitudes[i]);
            m.coh += s.amplitudes[i] * std::conj(s.amplitudes[i | bit]);
        }
        return m;
    }

    // Tr(rho_k^2): 1 iff qubit k is unentangled with the rest.
    double purity(const StateVector& s, int k) {
        const Marginal m = marginal(s, k);
        const double p1 = 1.0 - m.p0;
        return m.p0 * m.p0 + p1 * p1 + 2.0 * std::norm(m.coh);
    }

    void test_product_shape_and_determinism() {
        for (int n = 0; n <= 8; ++n) {
            const StateVector s = random_product_state(n, 300 + n);
            CHECK(s.num_qbits == n);
            CHECK(s.amplitudes.size() == (std::size_t{1} << n));
            CHECK(std::abs(norm_sq(s) - 1.0) < 1e-12);
        }
        CHECK(same_state(random_product_state(4, 5), random_product_state(4, 5)));
        CHECK(!same_state(random_product_state(4, 5), random_product_state(4, 6), 1e-6));

        const auto short_batch = random_product_states(4, 3, 99).states;
        const auto long_batch = random_product_states(4, 10, 99).states;
        for (std::size_t k = 0; k < short_batch.size(); ++k) CHECK(same_state(short_batch[k], long_batch[k]));
        CHECK(!same_state(long_batch[0], long_batch[1], 1e-6));

        // Same seed, different stimulus kind -> unrelated batches.
        CHECK(!same_state(random_product_states(1, 1, 99).states[0], haar_random_states(1, 1, 99).states[0], 1e-6));

        bool threw = false;
        try { (void)random_product_state(kMaxQubits + 1, 0); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
    }

    void test_product_is_unentangled() {
        const int n = 4;
        for (uint64_t seed = 0; seed < 20; ++seed) {
            const StateVector s = random_product_state(n, seed);
            for (int k = 0; k < n; ++k) CHECK(std::abs(purity(s, k) - 1.0) < 1e-12);
        }
        // Contrast: a Haar state is (almost surely) entangled, so the purity check has teeth.
        const StateVector h = haar_random_state(n, 0);
        for (int k = 0; k < n; ++k) CHECK(purity(h, k) < 0.99);
    }

    // Each qubit is uniform on the Bloch sphere, so p = |<0|v_k>|^2 ~ Uniform(0, 1):
    //   E[p] = 1/2, E[p^2] = 1/3,  and distinct qubits are independent: E[p_j p_k] = 1/4.
    void test_product_moments() {
        const int n = 3;
        const std::size_t samples = 20000;
        const auto states = random_product_states(n, samples, 2026).states;

        double m1[n] = {}, m2[n] = {}, cross01 = 0.0, cross12 = 0.0;
        for (const auto& s : states) {
            double p[n];
            for (int k = 0; k < n; ++k) {
                p[k] = marginal(s, k).p0;
                m1[k] += p[k];
                m2[k] += p[k] * p[k];
            }
            cross01 += p[0] * p[1];
            cross12 += p[1] * p[2];
        }
        for (int k = 0; k < n; ++k) {
            CHECK(std::abs(m1[k] / samples - 0.5) < 0.01);
            CHECK(std::abs(m2[k] / samples - 1.0 / 3.0) < 0.01);
        }
        CHECK(std::abs(cross01 / samples - 0.25) < 0.01);
        CHECK(std::abs(cross12 / samples - 0.25) < 0.01);
    }

    // Index of the single amplitude equal to 1, or SIZE_MAX if s is not exactly a basis state.
    std::size_t basis_index(const StateVector& s) {
        std::size_t found = SIZE_MAX;
        for (std::size_t i = 0; i < s.amplitudes.size(); ++i) {
            if (s.amplitudes[i] == cplx{1.0, 0.0}) {
                if (found != SIZE_MAX) return SIZE_MAX;
                found = i;
            } else if (s.amplitudes[i] != cplx{0.0, 0.0}) {
                return SIZE_MAX;
            }
        }
        return found;
    }

    void test_basis_state() {
        CHECK(basis_index(basis_state(0, 0)) == 0);
        CHECK(basis_index(basis_state(3, 0)) == 0);
        CHECK(basis_index(basis_state(3, 5)) == 5);
        CHECK(basis_index(basis_state(3, 7)) == 7);

        // Qubit ordering: |index> with only bit k set is X on qubit k applied to |0...0>.
        Simulator sim;
        Circuit flip(3);
        flip.add(make_gate(GateKind::X, 2));
        CHECK(same_state(sim.execute(flip), basis_state(3, 4)));

        bool threw = false;
        try { (void)basis_state(3, 8); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
        threw = false;
        try { (void)basis_state(-1, 0); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
    }

    void test_all_basis_states() {
        for (int n = 0; n <= 4; ++n) {
            const auto states = all_basis_states(n).states;
            CHECK(states.size() == (std::size_t{1} << n));
            for (std::size_t i = 0; i < states.size(); ++i) {
                CHECK(states[i].num_qbits == n);
                CHECK(basis_index(states[i]) == i);
            }
        }
    }

    void test_random_basis_states() {
        CHECK(same_state(random_basis_state(6, 3), random_basis_state(6, 3)));
        CHECK(basis_index(random_basis_state(0, 3)) == 0);

        const auto short_batch = random_basis_states(5, 3, 99).states;
        const auto long_batch = random_basis_states(5, 10, 99).states;
        for (std::size_t k = 0; k < short_batch.size(); ++k) CHECK(same_state(short_batch[k], long_batch[k]));

        // Uniform over [0, 2^n): 8000 draws into 8 bins, expect 1000 each (sd ~30, tol ~5 sd).
        const int n = 3;
        const std::size_t samples = 8000;
        std::size_t hist[8] = {};
        const Stimulus draws = random_basis_states(n, samples, 2026);
        for (const auto& s : draws.states) {
            const std::size_t i = basis_index(s);
            CHECK(i < 8);
            if (i < 8) ++hist[i];
        }
        for (std::size_t b = 0; b < 8; ++b) CHECK(hist[b] > 850 && hist[b] < 1150);
    }

    // Documents the caveat in stimulus.hpp: Z and I agree on every basis input up to a
    // per-input phase, and differ only in the RELATIVE phase between inputs.
    void test_basis_needs_common_phase() {
        Simulator sim;
        Circuit id(1), z(1);
        z.add(make_gate(GateKind::Z, 0));
        const auto inputs = all_basis_states(1).states;
        cplx phase[2];
        for (std::size_t i = 0; i < inputs.size(); ++i) {
            phase[i] = inner(sim.execute(id, inputs[i]), sim.execute(z, inputs[i]));
            CHECK(std::abs(std::abs(phase[i]) - 1.0) < 1e-12);   // per-input check passes...
        }
        CHECK(std::abs(phase[0] - phase[1]) > 1.0);             // ...but the phases disagree.
    }

    void test_stimulus_composition() {
        const int n = 2;
        Stimulus stim = haar_random_states(n, 3, 7);
        stim.append(random_product_states(n, 2, 7))
            .append(all_basis_states(n))
            .add(haar_random_state(n, 123));   // default kind: Custom

        CHECK(stim.num_qbits == n);
        CHECK(stim.size() == 3 + 2 + 4 + 1);
        CHECK(stim.kinds.size() == stim.states.size());
        using K = StimulusKind;
        const K expected[] = {K::Haar, K::Haar, K::Haar, K::Product, K::Product,
                              K::Basis, K::Basis, K::Basis, K::Basis, K::Custom};
        for (std::size_t i = 0; i < stim.size(); ++i) CHECK(stim.kinds[i] == expected[i]);

        // Appending preserves the source states and their order.
        const Stimulus haar = haar_random_states(n, 3, 7);
        for (std::size_t i = 0; i < haar.size(); ++i) CHECK(same_state(stim.states[i], haar.states[i]));
        CHECK(basis_index(stim.states[5 + 2]) == 2);

        // Width mismatches are rejected, and the stimulus is left unchanged.
        bool threw = false;
        try { stim.add(haar_random_state(n + 1, 0)); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
        threw = false;
        try { stim.append(all_basis_states(n + 1)); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
        CHECK(stim.size() == 10 && stim.kinds.size() == 10);

        // Appending a temporary moves its states (same result as copying), into an empty
        // batch or a non-empty one, and leaves the source empty.
        Stimulus moved(n), source = haar_random_states(n, 2, 7);
        moved.append(std::move(source));
        CHECK(moved.size() == 2 && source.empty() && source.kinds.empty());
        CHECK(same_state(moved.states[1], haar_random_states(n, 2, 7).states[1], 0.0));
        moved.append(all_basis_states(n));
        CHECK(moved.size() == 6 && moved.kinds[2] == StimulusKind::Basis);
        threw = false;
        try { moved.append(all_basis_states(n + 1)); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw && moved.size() == 6);
    }

    void test_execute_stimulus_batch() {
        Simulator sim;
        Circuit c(3);
        c.add(make_gate(GateKind::H, 1))
         .add(make_gate(GateKind::CZ, 1, 2))
         .add(make_gate(GateKind::U, 0, {0.3, -1.1, 2.4}))
         .add(make_gate(GateKind::CX, 2, 0));
        c.global_phase = -0.6;

        Stimulus stim = haar_random_states(3, 4, 1);
        stim.append(random_product_states(3, 4, 1)).append(all_basis_states(3));

        // Batch execution matches executing each state individually, index for index.
        const auto outputs = sim.execute(c, stim);
        CHECK(outputs.size() == stim.size());
        for (std::size_t i = 0; i < stim.size(); ++i)
            CHECK(same_state(outputs[i], sim.execute(c, stim.states[i]), 0.0));

        // The input stimulus is not modified.
        CHECK(same_state(stim.states[0], haar_random_states(3, 1, 1).states[0]));

        CHECK(sim.execute(c, Stimulus(3)).empty());

        bool threw = false;
        try { (void)sim.execute(c, all_basis_states(2)); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
    }

    void test_execute_from_initial_state() {
        Simulator sim;
        Circuit c(3);
        c.add(make_gate(GateKind::H, 0))
         .add(make_gate(GateKind::CX, 0, 1))
         .add(make_gate(GateKind::RY, 2, {0.37, 0, 0}))
         .add(make_gate(GateKind::T, 1))
         .add(make_gate(GateKind::SWAP, 1, 2));
        c.global_phase = 0.25;

        // Starting from |000> explicitly matches the default overload.
        CHECK(same_state(sim.execute(c), sim.execute(c, StateVector(3)), 1e-12));

        // C^-1 C |psi> = |psi> for a Haar-random |psi>.
        Circuit round_trip = c;
        for (auto it = c.gates.rbegin(); it != c.gates.rend(); ++it) round_trip.add(inverse(*it));
        round_trip.global_phase = 0.0;   // phases cancel
        const StateVector psi = haar_random_state(3, 11);
        CHECK(same_state(sim.execute(round_trip, psi), psi, 1e-12));

        // Unitarity: output stays normalized and inner products are preserved.
        const StateVector phi = haar_random_state(3, 12);
        const StateVector out_psi = sim.execute(c, psi), out_phi = sim.execute(c, phi);
        CHECK(std::abs(norm_sq(out_psi) - 1.0) < 1e-12);
        CHECK(std::abs(inner(out_psi, out_phi) - inner(psi, phi)) < 1e-12);

        // Size mismatch is rejected.
        bool threw = false;
        try { (void)sim.execute(c, haar_random_state(2, 0)); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
    }
} // namespace

int main() {
    test_shape_and_norm();
    test_determinism();
    test_invalid_qubit_count();
    test_haar_moments();
    test_product_shape_and_determinism();
    test_product_is_unentangled();
    test_product_moments();
    test_basis_state();
    test_all_basis_states();
    test_random_basis_states();
    test_basis_needs_common_phase();
    test_stimulus_composition();
    test_execute_stimulus_batch();
    test_execute_from_initial_state();
    if (failures) { std::printf("%d failure(s)\n", failures); return 1; }
    std::printf("all stimulus tests passed\n");
    return 0;
}
