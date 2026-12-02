// src/cli/check.hpp — the `qcanopy check` subcommand.
//
//   qcanopy check A.qasm B.qasm [options]
//
// 1. Both files are loaded (OpenQASM, or JSON IR if *.json; common.hpp) and must have the
//    same qubit count.
// 2. A plan is made (plan_check): the Choi check or input states, CPU or GPU, and whether to
//    run the rewriter, each chosen from the predicted cost (common.hpp, cost model) unless
//    an option fixes it. The rules come from the equivalence testbench (profiling/equiv on
//    branch profile/qcanopy) and the benchmark-pair run (profiling/check, same branch):
//      - Input states: 2 Haar-random states. On every hard non-equivalent case tested, they
//        reach a miss chance below 1e-12; product and basis states added nothing.
//      - Choi: used whenever it is cheap (kChoiFreeSeconds, or kChoiRatio times the states'
//        cost). It is exact, but costs 4x per extra qubit, so in practice for small circuits.
//      - Device: whichever is predicted faster, counting CUDA start-up (about 0.15 s) and
//        the CPU's threads (--threads, cpu_speedup), so the CPU below about 16-17 qubits.
//        The GPU is not even probed for (about 0.065 s) unless the plan would use it and
//        save more than the probe (should_probe_gpu).
//      - Rewriter (--rewrite-mode, default guided): only when a proof would save at least
//        kRewriterRatio times its predicted cost (predict_rewriter_seconds, which grows with
//        the gate count and depends on the mode), since an inconclusive attempt saves
//        nothing and step 5 still simulates one state of the full circuits.
//    The plan also says how much memory step 4 needs (host_bytes, gpu_bytes). Before any
//    work, a GPU plan that does not fit on the GPU falls back to the CPU (Device::Auto) or
//    fails (--device gpu). A plan that does not fit in RAM fails with a message, unless the
//    rewriter is allowed (--rewrite auto or on): then it runs whatever its cost, since a
//    proof is the only way to a verdict (rewrite_forced), and the check fails only if it
//    does not prove the pair.
// 3. If the plan says so, the pair goes to the Python pair prover (rewriter.hpp), which
//    removes common boundaries, gate/inverse pairs and library identities. If it proves the
//    pair, step 4 is skipped. If it is inconclusive, only the residual it leaves is checked:
//    A ~ B iff residual_A ~ residual_B. If it fails (no Python, prover error, a residual gate
//    the IR cannot hold), a warning is printed and step 4 checks A and B.
// 4. The (residual) circuits are compared by EquivalenceChecker (equiv.hpp), with
//    check_choi() or on the stimulus batch from --stimulus / --count / --seed.
// 5. The prover does not track global phase. So whenever it was used and the verdict is
//    equivalent, A and B themselves are simulated on one Haar-random state to measure the
//    phase. That run also guards against a wrong proof: if it disagrees, the verdict is
//    NOT equivalent and rewriter_contradicted is set. It needs two states, so it can fit
//    when step 4 did not; if it does not fit either, a proof stands without a phase
//    (phase_measured false, phase_skipped_memory true).
//
// The cost model's constants are a CostModel (cost_model.hpp): built in, or measured on this
// machine by `qcanopy calibrate` and loaded from its profile by run_check().
//
// Exit status follows cmp(1): 0 equivalent, 1 not equivalent, 2 usage, parse or I/O error.
//
// The logic lives here rather than in main.cpp so tests can call parse_check_args(),
// plan_check() and check_circuits() directly.

#pragma once

#include "common.hpp"
#include "qcanopy/equiv.hpp"
#include "qcanopy/ir.hpp"
#include "rewriter.hpp"

#include <cstddef>
#include <cstdint>
#include <iosfwd>
#include <stdexcept>
#include <string>
#include <vector>

namespace qcanopy::cli {

    // all-basis needs 2^n states of 2^n amplitudes (n = 12 -> 256 MiB), so it is refused above this.
    inline constexpr int kMaxAllBasisQubits = 12;

    // ---- Thresholds of the automatic plan (see the header comment) ----

    // Auto uses the Choi check when its predicted cost is at most kChoiFreeSeconds, or at most
    // kChoiRatio times that of the input states. Its 2n-qubit state needs 16 * 4^n bytes, so it
    // is never chosen automatically above kAutoChoiMaxQubits (256 MiB).
    inline constexpr double kChoiFreeSeconds = 0.05;
    inline constexpr double kChoiRatio = 2.0;
    inline constexpr int kAutoChoiMaxQubits = 12;

    // Rewriter cost: CostModel::rewriter_start + rewriter_per_gate per gate of both circuits
    // (built in: about 0.2 s and 110 us, the guided mode on random pairs of 2k-100k gates;
    // `qcanopy calibrate` measures the default mode on this machine; the original prover was
    // slower on every benchmark pair tried). If at most kRewriterSearchGates gates are left
    // after peeling, it also searches for a proof, for as long as run.py's defaults for the
    // mode (--base-seconds, plus --overlap-seconds with --overlap): 6 s + 8 s for the
    // original prover, 0.25 s for guided and regions. These are the rewriter's own
    // settings, not properties of the machine.
    inline constexpr std::size_t kRewriterSearchGates = 128;
    inline constexpr double kOriginalSearchSeconds = 6.0;
    inline constexpr double kOriginalOverlapSeconds = 8.0;
    inline constexpr double kGuidedSearchSeconds = 0.25;   // guided and regions; no overlap budget

    // Seconds the prover in cfg's mode searches when few gates are left (above).
    double rewriter_search_seconds(const RewriterConfig& cfg);

    // Auto runs the rewriter when a proof would save at least kRewriterRatio times its
    // predicted cost: an inconclusive attempt saves nothing (on the benchmark pairs it proved
    // none of the large ones). For a few thousand gates this is about 1 s, as before.
    inline constexpr double kRewriterRatio = 2.0;

    // Predicted seconds for the rewriter (cfg: mode and --overlap) on a pair with `gates` gates
    // in total. The search is counted only when it is certain (gates <= kRewriterSearchGates).
    double predict_rewriter_seconds(const CostModel& m, std::size_t gates, const RewriterConfig& cfg);

    enum class Method : uint8_t {
        Auto,     // Choi when cheap (above), otherwise the input states
        Choi,     // EquivalenceChecker::check_choi; needs 2n <= kMaxQubits
        States,   // the stimulus batch from stimuli / count / seed
    };

    enum class RewriteMode : uint8_t {
        Auto,     // when a proof would save at least kRewriterRatio times its cost
        On,
        Off,
    };

    struct CheckOptions {
        std::string file_a, file_b;
        // Method::Auto picks between the Choi check and these states. parse_check_args() sets
        // Method::States when --stimulus or --count is given; set it yourself when you set
        // stimuli or count directly and want them used.
        Method method = Method::Auto;
        std::vector<std::string> stimuli{"haar"};              // haar | product | basis | all-basis
        std::size_t count = 2;                                 // states per random kind
        uint64_t seed = 759;
        double tol = 1e-9;
        RewriteMode rewrite = RewriteMode::Auto;               // run the pair prover first?
        Device device = Device::Auto;                          // simulator backend (--device)
        int threads = 0;                                       // CPU threads (--threads; 0 = auto)
        // Cost model for the automatic choices. run_check() loads it (--profile / --no-profile,
        // else the default profile if there is one); set it yourself when calling plan_check()
        // or check_circuits() directly, which use it as given (built-in by default).
        CostModel model;
        bool model_calibrated = false;                         // model came from a profile
        std::string profile;                                   // --profile FILE ("" = default)
        bool use_profile = true;                               // false: --no-profile
        RewriterConfig rewriter = default_rewriter_config();   // interpreter, run.py dir, mode, --overlap
        // RAM to plan with, in bytes; 0 asks the OS (available_memory()). Lets tests reach the
        // paths taken when the check does not fit.
        std::uint64_t memory_limit = 0;
        bool json = false;
        bool quiet = false;
        bool help = false;                                     // --help was given; nothing else is valid
    };

    // What check_circuits() will do, decided from sizes and options before any work.
    struct CheckPlan {
        bool choi = false;              // Choi check instead of input states
        bool gpu = false;               // simulate on the GPU
        bool rewrite = false;           // run the pair prover first
        double seconds = 0.0;           // predicted cost of step 4 on the full circuits (no rewriter)
        double rewriter_seconds = 0.0;  // predicted cost of the rewriter (whether or not it runs)
        std::uint64_t host_bytes = 0;   // peak RAM of step 4: input states, working copy, circuits
        std::uint64_t gpu_bytes = 0;    // device memory of step 4 if gpu (one state vector)
        std::string memory_what;        // what host_bytes holds, for the error message
    };

    enum class RewriteStatus : uint8_t {
        Skipped,        // not planned (--rewrite off, or auto and not worth it)
        Proved,         // the prover removed everything
        Inconclusive,   // a residual was left and simulated
        Failed,         // the prover could not be used; A and B were simulated instead
    };

    struct CheckOutcome {
        CheckPlan plan;                    // what was decided in step 2
        EquivResult equiv;                 // verdict (step 4, with the phase from step 5)
        RewriteStatus rewrite = RewriteStatus::Skipped;
        std::string rewrite_error;         // why, if rewrite == Failed
        std::size_t proof_steps = 0;       // steps the prover recorded
        bool rewrite_forced = false;       // the rewriter ran only because step 4 does not fit in RAM
        bool phase_measured = false;       // step 5 ran
        bool phase_skipped_memory = false; // step 5 was needed but does not fit in RAM either
        bool rewriter_contradicted = false;  // step 5 found the pair NOT equivalent after all
        std::uint64_t memory_available = 0;  // RAM the plan was checked against (0: unknown)
        int qubits = 0;
        std::size_t gates_a = 0, gates_b = 0;          // as parsed
        std::size_t residual_a = 0, residual_b = 0;    // checked in step 4 (= gates_* unless rewritten)
        std::size_t stimuli = 0;                       // states checked in step 4 (1 for Choi)
        bool used_gpu = false;                         // the simulator ran on the GPU
        int threads = 1;                               // CPU threads step 4 used (1 on the GPU)
    };

    extern const char* const check_help;

    // Parses the arguments after "check" (argv[0] is "check"). Throws UsageError.
    CheckOptions parse_check_args(int argc, const char* const* argv);

    // Builds the stimulus batch for n qubits. Throws UsageError for an unknown kind or for
    // all-basis above kMaxAllBasisQubits.
    Stimulus build_stimulus(int n, const CheckOptions& opts);

    // Step 2: the plan for checking a pair of n-qubit circuits with gates_a and gates_b gates.
    // gpu_present says whether the GPU can be used (Simulator::gpu_available(), unless
    // --device cpu). Throws UsageError if opts.method is Choi and 2n > kMaxQubits.
    CheckPlan plan_check(int n, std::size_t gates_a, std::size_t gates_b, const CheckOptions& opts,
                         bool gpu_present);

    // Whether check_circuits() should ask the driver for a GPU: always for --device gpu, never
    // for --device cpu, and for auto only if the plan made as if a GPU were present uses it
    // and is predicted to beat the CPU-only plan by more than the probe costs.
    bool should_probe_gpu(int n, std::size_t gates_a, std::size_t gates_b, const CheckOptions& opts);

    // Runs steps 2 to 5 above. Throws std::invalid_argument if a.n != b.n, UsageError for an
    // impossible plan, and std::runtime_error for --device gpu without a GPU or when the plan
    // does not fit in memory (checked before any work with --rewrite off; otherwise after
    // the rewriter, if it did not prove the pair).
    CheckOutcome check_circuits(const Circuit& a, const Circuit& b, const CheckOptions& opts);

    // Loads opts.file_a / opts.file_b, checks them, and writes the report to `out`
    // (errors to `err`). Returns an exit status.
    int run_check(const CheckOptions& opts, std::ostream& out, std::ostream& err);

    // check_main() is declared in commands.hpp.

} // namespace qcanopy::cli
