#include "qcanopy/sim.hpp"
#ifdef QCANOPY_HAS_CUDA
#include "cuda_sim.hpp"
#endif

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <exception>
#include <mutex>
#include <stdexcept>
#include <utility>
#include <array>
#include <vector>

#if defined(__linux__)
#include <sched.h>
#include <filesystem>
#include <fstream>
#include <set>
#include <string>
#elif defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#elif defined(__APPLE__)
#include <sys/sysctl.h>
#endif

#ifdef QCANOPY_HAS_OPENMP
#include <omp.h>
#  ifdef _MSC_VER
#    define QCANOPY_OMP(directive) __pragma(omp directive)
#  else
#    define QCANOPY_OMP_STR(x) #x
#    define QCANOPY_OMP(directive) _Pragma(QCANOPY_OMP_STR(omp directive))
#  endif
#else
#  define QCANOPY_OMP(directive)
#endif

namespace qcanopy {

    namespace {
        // Below this much work (gates x states x amplitudes), running states on separate
        // threads costs more than it saves (waking the threads takes tens of microseconds).
        constexpr double kPerStateMinWork = double(1 << 20);

#ifdef QCANOPY_HAS_OPENMP
        // Physical cores this process may run on (SMT siblings count once), or 0 if unknown.
        int physical_cores() {
#if defined(__linux__)
            cpu_set_t set;
            CPU_ZERO(&set);
            if (sched_getaffinity(0, sizeof(set), &set) != 0) return 0;
            std::set<std::string> cores;   // one sibling list per physical core
            for (int cpu = 0; cpu < CPU_SETSIZE; ++cpu) {
                if (!CPU_ISSET(cpu, &set)) continue;
                std::ifstream f("/sys/devices/system/cpu/cpu" + std::to_string(cpu) + "/topology/thread_siblings_list");
                std::string siblings;
                if (!(f >> siblings)) return 0;
                cores.insert(siblings);
            }
            return static_cast<int>(cores.size());
#elif defined(_WIN32)
            DWORD len = 0;
            GetLogicalProcessorInformationEx(RelationProcessorCore, nullptr, &len);
            std::vector<char> buf(len);
            if (len == 0 || !GetLogicalProcessorInformationEx(
                    RelationProcessorCore, reinterpret_cast<SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*>(buf.data()), &len))
                return 0;
            int cores = 0;
            for (DWORD off = 0; off < len;) {
                const auto* p = reinterpret_cast<const SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*>(buf.data() + off);
                if (p->Relationship == RelationProcessorCore) ++cores;
                off += p->Size;
            }
            return cores;
#elif defined(__APPLE__)
            int n = 0;
            std::size_t size = sizeof(n);
            return sysctlbyname("hw.physicalcpu", &n, &size, nullptr, 0) == 0 ? n : 0;
#else
            return 0;
#endif
        }

        // CPUs allowed by a cgroup CPU quota (ceil(quota / period), tightest over this
        // process's cgroup and its ancestors), or 0 if there is none or it is unknown.
        int cgroup_cpu_limit() {
#if defined(__linux__)
            int best = 0;
            const auto take = [&](double quota, double period) {
                if (quota <= 0 || period <= 0) return;
                const int cpus = std::max(1, static_cast<int>(std::ceil(quota / period - 1e-9)));
                best = best ? std::min(best, cpus) : cpus;
            };
            // cgroup v2: cpu.max holds "<quota> <period>" or "max <period>".
            std::ifstream self("/proc/self/cgroup");
            std::string line, rel;
            while (std::getline(self, line))
                if (line.rfind("0::", 0) == 0) rel = line.substr(3);
            const std::filesystem::path root = "/sys/fs/cgroup";
            std::filesystem::path dir = root;
            const std::filesystem::path sub = std::filesystem::path(rel).relative_path();
            if (!sub.empty()) dir /= sub;
            for (;;) {
                std::ifstream f(dir / "cpu.max");
                std::string quota;
                double period = 0;
                if (f >> quota >> period && quota != "max") take(std::atof(quota.c_str()), period);
                if (dir == root || dir.parent_path() == dir) break;
                dir = dir.parent_path();
            }
            // cgroup v1: cpu.cfs_quota_us is -1 without a limit.
            std::ifstream q("/sys/fs/cgroup/cpu/cpu.cfs_quota_us"), p("/sys/fs/cgroup/cpu/cpu.cfs_period_us");
            double quota = 0, period = 0;
            if (q >> quota && p >> period) take(quota, period);
            return best;
#else
            return 0;
#endif
        }
#endif

        // Runs body(0..count-1) on `threads` threads, one index at a time per thread. An
        // exception must not leave an OpenMP region, so the first one is rethrown afterwards.
        template <class Body>
        void for_each_parallel(std::size_t count, int threads, const Body& body) {
            std::exception_ptr error;
            std::mutex mu;
            const auto n = static_cast<std::int64_t>(count);
            QCANOPY_OMP(parallel for schedule(dynamic, 1) num_threads(threads))
            for (std::int64_t i = 0; i < n; ++i) {
                try {
                    body(static_cast<std::size_t>(i));
                } catch (...) {
                    const std::lock_guard<std::mutex> lock(mu);
                    if (!error) error = std::current_exception();
                }
            }
            (void)threads;
            if (error) std::rethrow_exception(error);
        }
    } // namespace

    // Initializes state vector.
    StateVector::StateVector(int n) : num_qbits(n){
        // caculate state size
        size_t total_states = 1ULL << n;
        // sets every amplitude to 0.0 + 0.0i
        amplitudes.assign(total_states, {0.0, 0.0});
        // We give |0...0> an amplitude of 1.0 + 0.0i
        amplitudes[0] = {1.0, 0.0};
    }

    // Returns the probability of a state
    double StateVector::probability(size_t state_idx) const{
        return std::norm(amplitudes[state_idx]);
    }

    // Applies a global phase to the entire state vector.
    void StateVector::apply_global_phase(double phase){
        // If the phase is 0, skip 
        if (std::abs(phase) < 1e-9) {
            return;
        }
        // Calculate the complex phase factor: e^{i * phase}
        cplx phase_factor = std::polar(1.0, phase);
        // multiply each amplitude with phase factor.
        for (auto& amp : amplitudes) {
            amp *= phase_factor;
        }
    }
    // Merges runs of 1-qubit gates on the same qubit.
    Circuit fuse_1q_gates(const Circuit& in) {
        Circuit out(in.n);
        out.global_phase = in.global_phase;
        out.gates.reserve(in.gates.size());

        // For each qubit: the product of its 1-qubit gates since its last 2-qubit gate,
        // and the original gate when the run has only one gate (so it keeps its name).
        std::vector<std::array<cplx, 4>> pending(in.n);
        std::vector<int> run_length(in.n, 0);
        std::vector<Gate> first(in.n);

        // Emits qubit q's pending run (if any) as one gate, then clears it.
        auto flush = [&](int q) {
            if (run_length[q] == 1) {
                out.add(first[q]);
            } else if (run_length[q] > 1) {
                Gate g;
                g.kind = GateKind::U1Q;
                g.nq = 1;
                g.q = {static_cast<uint8_t>(q), 0};
                g.m = {};
                for (int k = 0; k < 4; ++k) g.m[k] = pending[q][k];
                out.add(g);
            }
            run_length[q] = 0;
        };

        for (const Gate& g : in.gates) {
            if (g.nq == 1) {
                const int q = g.q[0];
                const auto& G = g.m;          // new gate (row-major 2x2 in m[0..3])
                auto& P = pending[q];         // what has been applied so far on q
                if (run_length[q] == 0) {
                    P = {G[0], G[1], G[2], G[3]};
                    first[q] = g;
                } else {
                    // G acts after P, so the combined gate is G * P.
                    const std::array<cplx, 4> C = {
                        G[0] * P[0] + G[1] * P[2],  G[0] * P[1] + G[1] * P[3],
                        G[2] * P[0] + G[3] * P[2],  G[2] * P[1] + G[3] * P[3],
                    };
                    P = C;
                }
                ++run_length[q];
            } else {
                // A multi-qubit gate ends the runs on the qubits it touches.
                for (int k = 0; k < g.nq && k < 2; ++k) flush(g.q[k]);
                out.add(g);
            }
        }
        for (int q = 0; q < in.n; ++q) flush(q);
        return out;
    }

    // Appends one stimulus state, enforcing a uniform qubit count.
    Stimulus& Stimulus::add(StateVector s, StimulusKind kind){
        if (s.num_qbits != num_qbits) {
            throw std::invalid_argument("Stimulus::add: state qubit count does not match stimulus");
        }
        states.push_back(std::move(s));
        kinds.push_back(kind);
        return *this;
    }

    // Appends another stimulus batch of the same width.
    Stimulus& Stimulus::append(const Stimulus& other){
        if (other.num_qbits != num_qbits) {
            throw std::invalid_argument("Stimulus::append: qubit count mismatch");
        }
        states.insert(states.end(), other.states.begin(), other.states.end());
        kinds.insert(kinds.end(), other.kinds.begin(), other.kinds.end());
        return *this;
    }

    Stimulus& Stimulus::append(Stimulus&& other){
        if (other.num_qbits != num_qbits) {
            throw std::invalid_argument("Stimulus::append: qubit count mismatch");
        }
        if (states.empty()) {
            states = std::move(other.states);
            kinds = std::move(other.kinds);
        } else {
            states.reserve(states.size() + other.states.size());
            for (auto& s : other.states) states.push_back(std::move(s));
            kinds.insert(kinds.end(), other.kinds.begin(), other.kinds.end());
        }
        other.states.clear();
        other.kinds.clear();
        return *this;
    }

    Simulator::Simulator(bool allow_gpu, int threads, int split_min_qubits)
        : use_gpu_(allow_gpu && gpu_available()), threads_(resolve_threads(threads)),
          split_min_qubits_(std::max(1, split_min_qubits)) {}

    bool Simulator::built_with_openmp() {
#ifdef QCANOPY_HAS_OPENMP
        return true;
#else
        return false;
#endif
    }

    int Simulator::default_threads() {
#ifdef QCANOPY_HAS_OPENMP
        // One per physical core, not per hardware thread: every gate ends in a barrier, so the
        // team runs at the pace of its slowest thread, and with all SMT siblings busy some
        // threads always lag. Measured on a Ryzen 7 9700X (8 cores, 16 threads), 14-16 qubits:
        // 8 threads 3.0-3.5x faster than 1, 16 threads 0.9-1.2x.
        static const int cached = [] {
            const char* env = std::getenv("OMP_NUM_THREADS");
            if (env && *env) return max_threads();
            const int cores = physical_cores();
            return cores > 0 ? std::min(cores, max_threads()) : max_threads();
        }();
        return cached;
#else
        return 1;
#endif
    }

    int Simulator::max_threads() {
#ifdef QCANOPY_HAS_OPENMP
        static const int cached = [] {
            const char* env = std::getenv("OMP_NUM_THREADS");
            if (env && *env) return std::max(1, omp_get_max_threads());
            const int procs = std::max(1, omp_get_num_procs());   // respects the affinity mask
            const int quota = cgroup_cpu_limit();
            return quota > 0 ? std::min(procs, quota) : procs;
        }();
        return cached;
#else
        return 1;
#endif
    }

    int Simulator::resolve_threads(int threads) {
        if (!built_with_openmp()) return 1;
        return threads <= 0 ? default_threads() : threads;
    }

    int Simulator::threads_used(int n, std::size_t gates, std::size_t states) const {
        if (use_gpu_) return 1;
        if (n >= split_min_qubits_) return threads_;
        if (per_state(n, gates, states)) return static_cast<int>(std::min<std::size_t>(threads_, states));
        return 1;
    }

    bool Simulator::per_state(int n, std::size_t gates, std::size_t count) const {
        return !use_gpu_ && threads_ > 1 && count > 1 && n < split_min_qubits_ &&
               static_cast<double>(gates) * static_cast<double>(count) * std::ldexp(1.0, n) >= kPerStateMinWork;
    }

    bool Simulator::built_with_cuda() {
#ifdef QCANOPY_HAS_CUDA
        return true;
#else
        return false;
#endif
    }

    bool Simulator::gpu_available() {
#ifdef QCANOPY_HAS_CUDA
        return cuda::device_available();
#else
        return false;
#endif
    }

    std::size_t Simulator::gpu_free_memory() {
#ifdef QCANOPY_HAS_CUDA
        return gpu_available() ? cuda::free_memory() : 0;
#else
        return 0;
#endif
    }

    std::string Simulator::gpu_name() {
#ifdef QCANOPY_HAS_CUDA
        return gpu_available() ? cuda::device_name() : std::string();
#else
        return std::string();
#endif
    }

    // Executes a flattened circuit and returns the final state.
    StateVector Simulator::execute(const Circuit& circuit) const{
        // Start from |0...0>
        return execute(circuit, StateVector(circuit.n));
    }

    // Executes a flattened circuit starting from a caller-provided state.
    StateVector Simulator::execute(const Circuit& circuit, StateVector state) const{

        if (state.num_qbits != circuit.n ||
            state.amplitudes.size() != (std::size_t{1} << circuit.n)) {
            throw std::invalid_argument("Simulator::execute: initial state size does not match circuit");
        }
        evolve(fuse_1q_gates(circuit), state);   // no cancellation: always completes
        return state;
    }

    // Applies the circuit in place, optionally abandoning the run once it has been cancelled.
    bool Simulator::evolve(const Circuit& circuit, StateVector& state,
                           const std::atomic<std::size_t>* stop_at, std::size_t index) const{
#ifdef QCANOPY_HAS_CUDA
        // Which circuits run on the GPU is the caller's choice (check and sim use the cost model,
        // which keeps small circuits on the CPU), so uses_gpu() always tells the truth.
        if (use_gpu_) {
            cuda::evolve(circuit, state);
            return true;
        }
#endif
        // Validate first: an exception must not leave the parallel region below.
        for (const Gate& gate : circuit.gates)
            if (gate.nq != 1 && gate.nq != 2)
                throw std::runtime_error("Simulator only supports 1-qubit and 2-qubit gates.");

        const std::size_t num_gates = circuit.gates.size();
        bool cancelled = false;
        // Periodic cancellation checkpoint (a relaxed load: just a plain read on x86/ARM).
        auto stop_requested = [&](std::size_t g) {
            return stop_at && g % kCancelCheckInterval == 0 && index > stop_at->load(std::memory_order_relaxed);
        };
        // split: inside the parallel region below, so each gate is shared by the team.
        auto apply = [&](const Gate& gate, bool split) {
            if (gate.nq == 1) apply_1q_gate(state, gate, split);
            else apply_2q_gate(state, gate, split);
        };

#ifdef QCANOPY_HAS_OPENMP
        if (threads_ > 1 && circuit.n >= split_min_qubits_) {
            // One team for the whole circuit: each gate's worksharing loop (apply_*_gate) ends
            // in a barrier, so gates still apply in order. The checkpoint is evaluated by one
            // thread and read by all after the single's barrier, so every thread leaves the
            // loop at the same gate (one leaving early would deadlock the next barrier).
            QCANOPY_OMP(parallel num_threads(threads_))
            {
                for (std::size_t g = 0; g < num_gates; ++g) {
                    if (stop_at && g % kCancelCheckInterval == 0) {
                        QCANOPY_OMP(single)
                        cancelled = stop_requested(g);
                        if (cancelled) break;
                    }
                    apply(circuit.gates[g], true);
                }
            }
        } else
#endif
        {
            for (std::size_t g = 0; g < num_gates; ++g) {
                if (stop_requested(g)) { cancelled = true; break; }
                apply(circuit.gates[g], false);
            }
        }
        if (cancelled) return false;
        state.apply_global_phase(circuit.global_phase);
        return true;
    }

    // Streams the batch through the circuit with early cancellation.
    void Simulator::execute_each(const Circuit& circuit, const Stimulus& stimulus,
                                 const OutputVisitor& on_output) const{
        if (stimulus.num_qbits != circuit.n) {
            throw std::invalid_argument("Simulator::execute_each: stimulus qubit count does not match circuit");
        }
        const Circuit fused = fuse_1q_gates(circuit);   // once for the whole batch
        // Lowest index whose callback returned Stop; states with a higher index are cancelled.
        std::atomic<std::size_t> stop_at{SIZE_MAX};

        // Each run touches only its own state plus stop_at, so runs can be concurrent.
        auto run = [&](std::size_t i) {
            if (i > stop_at.load(std::memory_order_relaxed)) return;   // cancelled before start

            StateVector state = stimulus.states[i];
            if (!evolve(fused, state, &stop_at, i)) return;            // cancelled mid-run

            if (on_output(i, state) == Control::Stop) {
                // Atomic min: concurrent stops keep the lowest index.
                std::size_t cur = stop_at.load(std::memory_order_relaxed);
                while (i < cur && !stop_at.compare_exchange_weak(cur, i, std::memory_order_relaxed)) {}
            }
        };
        if (per_state(circuit.n, fused.size(), stimulus.size())) {
            for_each_parallel(stimulus.size(), threads_, run);
        } else {
            for (std::size_t i = 0; i < stimulus.size(); ++i) run(i);
        }
    }

    // Executes the circuit on every state of a stimulus batch.
    std::vector<StateVector> Simulator::execute(const Circuit& circuit, const Stimulus& stimulus) const{
        if (stimulus.num_qbits != circuit.n) {
            throw std::invalid_argument("Simulator::execute: stimulus qubit count does not match circuit");
        }
        const Circuit fused = fuse_1q_gates(circuit);   // once for the whole batch
        // Copy the inputs, then evolve each slot in place. Iterations are fully independent
        // (each reads and writes only outputs[i]).
        std::vector<StateVector> outputs = stimulus.states;
        auto run = [&](std::size_t i) { evolve(fused, outputs[i]); };
        if (per_state(circuit.n, fused.size(), outputs.size())) {
            for_each_parallel(outputs.size(), threads_, run);
        } else {
            for (std::size_t i = 0; i < outputs.size(); ++i) run(i);
        }
        return outputs;
    }

    // Execute directly from the DAG
    StateVector Simulator::execute(const CircuitDAG& dag) const{
        // Flatten the graph into a linear schedule, then pass it to the main execute function
        StateVector final_state = execute(dag.to_circuit());
        
        return final_state;
    }


    namespace {
        // Runs body(i) for i in [0, count). With split, as a worksharing loop over the threads
        // of the enclosing parallel region (evolve's), ending in its barrier; otherwise as a
        // plain loop. It must not be an orphaned worksharing loop unconditionally: inside the
        // one-state-per-thread region (for_each_parallel) it would bind to that team, whose
        // threads are each running a different state, and deadlock.
        template <class Body>
        void for_amplitudes(std::size_t count, bool split, const Body& body) {
            if (split) {
                const auto n = static_cast<std::int64_t>(count);
                QCANOPY_OMP(for schedule(static))
                for (std::int64_t i = 0; i < n; ++i) body(static_cast<std::size_t>(i));
            } else {
                for (std::size_t i = 0; i < count; ++i) body(i);
            }
        }
    } // namespace

    // Core bitwise application of unitary matrices.
    void Simulator::apply_1q_gate(StateVector& state, const Gate& gate, bool split) const{
        int q = gate.q[0];                   // The target qubit
        size_t bit_mask = 1ULL << q;         // A mask for the q-th bit
        size_t half_dim = state.amplitudes.size() / 2;

        // Grab the matrix elements
        cplx u00 = gate.m[0], u01 = gate.m[1];
        cplx u10 = gate.m[2], u11 = gate.m[3];
        cplx* amp = state.amplitudes.data();

        // Loop 2^(n-1) times
        for_amplitudes(half_dim, split, [&](size_t i) {
            // grab the index pair s.t. only the target qbit differ
            // For example (target q-th bit) q = 1, n_qbit = 3
            // when i = 00 => idx0 = 000, idx1 = 010
            // when i = 01 => idx0 = 001, idx1 = 011
            // when i = 10 => idx0 = 100, idx1 = 110
            // when i = 11 => idx0 = 101, idx1 = 111

            // Splits the binary number 'i' in half, shifts the top half left by 1,
            // and glues the bottom half back on.
            size_t idx0 = ((i >> q) << (q + 1)) | (i & (bit_mask - 1));

            // The paired index, with the q-th bit set to 1.
            size_t idx1 = idx0 | bit_mask;

            // Fetch the two complex amplitudes
            cplx a0 = amp[idx0];
            cplx a1 = amp[idx1];

            // Apply the 2x2 matrix multiplication directly to this pair!
            amp[idx0] = u00 * a0 + u01 * a1;
            amp[idx1] = u10 * a0 + u11 * a1;
        });
    }
    void Simulator::apply_2q_gate(StateVector& state, const Gate& gate, bool split) const{
        int q0 = gate.q[0]; // control qubit
        int q1 = gate.q[1]; // target qubit

        // We must insert the zeros from right to left (lowest bit first)
        // so we don't mess up the offset for the second insertion.
        int q_min = std::min(q0, q1);
        int q_max = std::max(q0, q1);

        size_t mask0 = 1ULL << q0;
        size_t mask1 = 1ULL << q1;

        size_t quarter_dim = state.amplitudes.size() / 4;
        const auto& m = gate.m; // grab gate matrix
        cplx* amp = state.amplitudes.data();

        for_amplitudes(quarter_dim, split, [&](size_t i) {
            // Insert 0 at the q_min position
            size_t temp = ((i >> q_min) << (q_min + 1)) | (i & ((1ULL << q_min) - 1));

            // Insert 0 at the q_max position
            size_t idx00 = ((temp >> q_max) << (q_max + 1)) | (temp & ((1ULL << q_max) - 1));

            // Produce the other 3 pairs
            size_t idx01 = idx00 | mask0;           // q0 = 1, q1 = 0
            size_t idx10 = idx00 | mask1;           // q0 = 0, q1 = 1
            size_t idx11 = idx00 | mask0 | mask1;   // q0 = 1, q1 = 1

            // Grab amplitudes
            cplx a00 = amp[idx00];
            cplx a01 = amp[idx01];
            cplx a10 = amp[idx10];
            cplx a11 = amp[idx11];

            // Apply 4x4 matrix multiplication
            amp[idx00] = m[0]*a00  + m[1]*a01  + m[2]*a10  + m[3]*a11;
            amp[idx01] = m[4]*a00  + m[5]*a01  + m[6]*a10  + m[7]*a11;
            amp[idx10] = m[8]*a00  + m[9]*a01  + m[10]*a10 + m[11]*a11;
            amp[idx11] = m[12]*a00 + m[13]*a01 + m[14]*a10 + m[15]*a11;
        });
    }
} // namespace qcanopy