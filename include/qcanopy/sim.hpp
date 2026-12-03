#pragma once

#include <atomic>
#include <cstddef>
#include <functional>
#include <vector>
#include <complex>
#include <cstdint>
#include <cmath>
#include <algorithm>
#include <string>
#include "qcanopy/ir.hpp"
#include "qcanopy/dag.hpp"

namespace qcanopy {
    // A simple state-vector representation of a quantum system.
    class StateVector {
    public:
        int num_qbits;
        std::vector<cplx> amplitudes;

        // Initializes the |0...0> state for n qubits.
        explicit StateVector(int n);

        // Returns the probability of measuring a specific basis state (0 to 2^n - 1).
        double probability(size_t state_index) const;

        // Applies a global phase to the entire state vector.
        void apply_global_phase(double phase);
    };

    // Which generator produced a stimulus state (see qcanopy/stimulus.hpp).
    enum class StimulusKind : uint8_t {
        Custom,     // added by hand
        Haar,       // Haar-random state
        Product,    // random product state
        Basis,      // computational basis state
        Choi,       // maximally entangled Choi state on 2n qubits (see qcanopy/equiv.hpp)
    };

    // A batch of input states for one circuit width, possibly mixing several kinds.
    // Invariant: every state has num_qbits qubits, and kinds[i] describes states[i].
    // Each state is simulated independently, so a batch is the unit of parallel work.
    struct Stimulus {
        int num_qbits;
        std::vector<StateVector> states;
        std::vector<StimulusKind> kinds;

        explicit Stimulus(int n) : num_qbits(n) {}

        // Appends one state. Throws std::invalid_argument if s.num_qbits != num_qbits.
        Stimulus& add(StateVector s, StimulusKind kind = StimulusKind::Custom);

        // Appends all of `other`, preserving order. Throws std::invalid_argument on width mismatch.
        // The rvalue overload moves the states instead of copying them (no second copy of
        // each state vector at the peak).
        Stimulus& append(const Stimulus& other);
        Stimulus& append(Stimulus&& other);

        std::size_t size() const { return states.size(); }
        bool empty() const { return states.empty(); }
    };
    
    // Merges each run of 1-qubit gates on the same qubit into a single U1Q gate.
    Circuit fuse_1q_gates(const Circuit& circuit);

    // Returned by an execute_each() callback: keep going, or cancel the remaining states.
    enum class Control : uint8_t { Continue, Stop };

    // Callback for execute_each(): receives (stimulus index, output state).
    using OutputVisitor = std::function<Control(std::size_t, const StateVector&)>;

    // Core simulator engine.
    //
    // CPU multithreading (OpenMP, if the build has it). Two levels, never both at once:
    //   - Inside each gate, for states of at least kParallelMinQubits qubits: the amplitude
    //     pairs of one gate are split across threads, and all threads finish a gate before the
    //     next starts. Results are bit-identical to one thread (no sums are reordered).
    //   - Across the states of a batch (execute_each, execute on a Stimulus), for smaller
    //     states, where one gate is too little work to split: each thread runs whole states.
    // The GPU backend is unaffected.
    class Simulator {
    public:
        // Default for split_min_qubits: states of at least this many qubits are split across
        // threads inside each gate (measured on a Ryzen 7 9700X; `qcanopy calibrate` measures it
        // per machine).
        static constexpr int kParallelMinQubits = 14;

        // Uses the CUDA backend if allow_gpu and gpu_available(); otherwise the CPU, with
        // `threads` threads (0 = default_threads(); 1 = single-threaded). States of at least
        // split_min_qubits qubits are split inside each gate; smaller ones may run one per thread.
        explicit Simulator(bool allow_gpu = true, int threads = 0, int split_min_qubits = kParallelMinQubits);
        bool uses_gpu() const { return use_gpu_; }
        // CPU threads this simulator may use (>= 1; 1 without OpenMP).
        int threads() const { return threads_; }
        int split_min_qubits() const { return split_min_qubits_; }
        // CPU threads it actually uses for `states` states of n qubits through `gates` gates:
        // threads() inside each gate from split_min_qubits(), up to one per state below that
        // if the batch is worth it, else 1 (also 1 on the GPU).
        int threads_used(int n, std::size_t gates, std::size_t states) const;

        // True if this build has OpenMP.
        static bool built_with_openmp();
        // The most CPU threads this process should use: OMP_NUM_THREADS if set (batch systems
        // such as HTCondor set it to the cores requested), else the CPUs it may run on, capped
        // by a cgroup CPU quota (docker --cpus); 1 without OpenMP. Can be far below
        // std::thread::hardware_concurrency(), which counts the whole machine.
        static int max_threads();
        // Threads used for `threads = 0`: OMP_NUM_THREADS if set, else one per physical core
        // this process may run on (not per hardware thread; see sim.cpp), at most
        // max_threads(); 1 without OpenMP.
        static int default_threads();
        // What a `threads` argument resolves to: 0 -> default_threads(); 1 without OpenMP.
        static int resolve_threads(int threads);

        // True if this build was compiled with CUDA (a CUDA compiler was found by CMake).
        static bool built_with_cuda();
        // True if built_with_cuda() and a CUDA device is present at run time.
        static bool gpu_available();
        // Free bytes on the CUDA device (creates the CUDA context); 0 without a GPU.
        static std::size_t gpu_free_memory();
        // Name of the CUDA device ("" without a GPU).
        static std::string gpu_name();

        // Executes a flattened circuit and returns the final state.
        StateVector execute(const Circuit& circuit) const;

        // Executes a flattened circuit starting from `initial` instead of |0...0>.
        // Throws std::invalid_argument if initial.num_qbits != circuit.n.
        StateVector execute(const Circuit& circuit, StateVector initial) const;

        // Executes the circuit on every stimulus state; result[i] is the output for
        // stimulus.states[i]. Throws std::invalid_argument if stimulus.num_qbits != circuit.n.
        std::vector<StateVector> execute(const Circuit& circuit, const Stimulus& stimulus) const;

        // Streams the batch: runs the circuit on each stimulus state and calls
        // on_output(i, output) as soon as state i finishes; the output is discarded afterwards.
        // If on_output returns Control::Stop for index i, every state with index > i is
        // cancelled (skipped if not started, abandoned at the next checkpoint if running).
        // States with index < i always run to completion, so the caller sees every result
        // up to the first stop: the lowest failing index is found regardless of timing.
        //
        // With more than one thread and states below kParallelMinQubits, states run
        // concurrently: on_output may then be called concurrently and out of order, so it must
        // be thread-safe. Throws std::invalid_argument if stimulus.num_qbits != circuit.n.
        void execute_each(const Circuit& circuit, const Stimulus& stimulus, const OutputVisitor& on_output) const;

        // Extracts the topological schedule from the DAG and executes it.
        StateVector execute(const CircuitDAG& dag) const;

    private:
        bool use_gpu_ = false;
        int threads_ = 1;
        int split_min_qubits_ = kParallelMinQubits;

        // Whether a batch of `count` states of n qubits through `gates` gates is run one
        // state per thread: only below split_min_qubits_, on the CPU, with enough work.
        bool per_state(int n, std::size_t gates, std::size_t count) const;
        // Gates applied between cancellation checks inside a single run.
        static constexpr std::size_t kCancelCheckInterval = 64;

        // Applies the circuit (gates + global phase) to `state` in place. If stop_at is non-null,
        // abandons the run as soon as index > *stop_at, checked every kCancelCheckInterval gates.
        // Returns false if the run was abandoned (state is then partially evolved).
        bool evolve(const Circuit& circuit, StateVector& state,
                    const std::atomic<std::size_t>* stop_at = nullptr, std::size_t index = 0) const;

        // Core bitwise application of unitary matrices. With split, the loop over amplitudes is
        // shared by the threads of evolve's parallel region (call it from every thread of the
        // team); otherwise it is a plain loop.
        void apply_1q_gate(StateVector& state, const Gate& gate, bool split = false) const;
        void apply_2q_gate(StateVector& state, const Gate& gate, bool split = false) const;
    };

} // namespace qcanopy
