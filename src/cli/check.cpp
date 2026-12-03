#include "check.hpp"

#include "commands.hpp"
#include "qcanopy/parser.hpp"
#include "qcanopy/stimulus.hpp"

#include <algorithm>
#include <cmath>
#include <complex>
#include <exception>
#include <iomanip>
#include <iostream>
#include <optional>
#include <set>

namespace qcanopy::cli {

    const char* const check_help =
        "qcanopy check A B [options]\n"
        "Check whether two circuits are equal up to a global phase. A and B are OpenQASM 3.0\n"
        "or 2.0 files, or JSON IR files if their names end in .json. 'qcanopy A B' is short\n"
        "for this.\n"
        "\n"
        "By default every choice below is made from the circuits' size: the Choi check when it\n"
        "is cheap (small circuits; exact), otherwise 2 Haar-random states; the CPU or GPU,\n"
        "whichever is predicted faster (CUDA start-up included); and the rewriter only when a\n"
        "proof would save at least twice the rewriter's predicted time, or when simulating\n"
        "would not fit in memory (then only a proof gives a verdict). With --rewrite off, a\n"
        "check that cannot fit in memory fails at once.\n"
        "\n"
        "  --method M        auto (default), choi (exact; one run on 2n qubits, so n <= 16), or\n"
        "                    states (the input states below).\n"
        "  --stimulus LIST   Comma-separated input states (default haar); implies --method states:\n"
        "                      haar       Haar-random states (--count of them)\n"
        "                      product    random product states (--count of them)\n"
        "                      basis      random computational basis states (--count of them)\n"
        "                      all-basis  every basis state; passing them is a proof (at most 12 qubits)\n"
        "  --count N         States per random kind (default 2); implies --method states.\n"
        "  --seed UINT64     Seed for the random kinds (default 759).\n"
        "  --tol X           Tolerance on the residual norm and phase (default 1e-9).\n"
        "  --device DEV      Simulator backend: auto (default; the GPU if one is detected and it is\n"
        "                    predicted faster), gpu (fail if none), or cpu.\n"
        "  --threads N       CPU simulator threads: auto (default; OMP_NUM_THREADS, else the\n"
        "                    calibrated count, else one per physical core, never more than the\n"
        "                    CPUs this process may use) or a number; 1 turns multithreading off.\n"
        "  --profile FILE    Cost model from this calibration profile (default: the one\n"
        "                    'qcanopy calibrate' saved, if any; see 'qcanopy calibrate --help').\n"
        "  --no-profile      Use the built-in cost model.\n"
        "  --rewrite MODE    Run the rewriter first: auto (default), on, or off.\n"
        "  --no-rewrite      Same as --rewrite off.\n"
        "  --rewrite-mode M  Which prover the rewriter uses (whether it runs is --rewrite):\n"
        "                      guided    fixed-member frontier links, compact verified catalog\n"
        "                                (default)\n"
        "                      original  the original matcher and catalog (searches longer)\n"
        "                      regions   rewrite B's DAG regions toward A, then guided\n"
        "  --boundary-guided Same as --rewrite-mode guided, and implies --rewrite on.\n"
        "  --rewrite-regions Same as --rewrite-mode regions, and implies --rewrite on.\n"
        "  --rewrite-threads N  Region search threads, 1..64 (default 1); requires\n"
        "                    --rewrite-mode regions. Independent of simulator --threads.\n"
        "  --overlap         Let the rewriter try overlapping rule substitutions (guided: allow\n"
        "                    partial members); implies --rewrite on unless --rewrite is given.\n"
        "  --rewrite-classes FILE  Optional verified Python class catalog; implies --rewrite on.\n"
        "  --json            Print the result as one JSON object.\n"
        "  --quiet           Print nothing; report the verdict by exit status only.\n"
        "  --help            Show this help.\n"
        "\n"
        "The rewriter (rewriting/run.py pair) removes common boundaries, inverse pairs and\n"
        "library identities; only what it leaves is checked. It takes about 0.2 s plus 0.11 s per\n"
        "thousand gates ('qcanopy calibrate' measures it), plus a search when few gates are\n"
        "left: 0.25 s guided or regions, 6 s original (14 s with --overlap). If it cannot run,\n"
        "the full circuits are checked instead. After a proof, one state of the full circuits\n"
        "is still simulated to measure the global phase, if it fits in memory. Environment:\n"
        "QCANOPY_PYTHON (interpreter), QCANOPY_REWRITER (directory holding run.py),\n"
        "QCANOPY_REGION_REWRITER (region search executable).\n"
        "\n"
        "Exit status: 0 equivalent, 1 not equivalent, 2 usage, parse or I/O error.\n"
        "A non-equivalent verdict is definitive. An equivalent verdict from random states means\n"
        "no state told the circuits apart; from the Choi check, all-basis or the rewriter it is\n"
        "a proof.\n";

    namespace {
        const std::set<std::string> kStimulusKinds{"haar", "product", "basis", "all-basis"};

        std::vector<std::string> parse_stimuli(const std::string& s) {
            std::vector<std::string> out;
            std::set<std::string> seen;
            std::size_t start = 0;
            while (true) {
                const std::size_t comma = s.find(',', start);
                const std::string item = s.substr(start, comma == std::string::npos ? std::string::npos : comma - start);
                if (!kStimulusKinds.count(item))
                    throw UsageError("unknown stimulus '" + item + "' (expected haar, product, basis or all-basis)");
                if (seen.insert(item).second) out.push_back(item);
                if (comma == std::string::npos) break;
                start = comma + 1;
            }
            return out;
        }

        const char* kind_name(StimulusKind k) {
            switch (k) {
                case StimulusKind::Haar: return "haar";
                case StimulusKind::Product: return "product";
                case StimulusKind::Basis: return "basis";
                case StimulusKind::Choi: return "choi";
                case StimulusKind::Custom: break;
            }
            return "custom";
        }

        const char* mismatch_name(Mismatch m) {
            switch (m) {
                case Mismatch::State: return "state";
                case Mismatch::Phase: return "phase";
                case Mismatch::None: break;
            }
            return "none";
        }

        bool has_all_basis(const CheckOptions& opts) {
            for (const auto& s : opts.stimuli) if (s == "all-basis") return true;
            return false;
        }

        Method parse_method(const std::string& s) {
            if (s == "auto") return Method::Auto;
            if (s == "choi") return Method::Choi;
            if (s == "states") return Method::States;
            throw UsageError("--method expects auto, choi or states, got '" + s + "'");
        }

        RewriteMode parse_rewrite(const std::string& s) {
            if (s == "auto") return RewriteMode::Auto;
            if (s == "on") return RewriteMode::On;
            if (s == "off") return RewriteMode::Off;
            throw UsageError("--rewrite expects auto, on or off, got '" + s + "'");
        }

        // Number of states build_stimulus() would return (all-basis capped, since it is refused
        // above kMaxAllBasisQubits anyway).
        std::size_t stimulus_size(int n, const CheckOptions& opts) {
            std::size_t total = 0;
            for (const auto& kind : opts.stimuli)
                total += kind == "all-basis" ? (std::size_t{1} << std::min(n, kMaxAllBasisQubits)) : opts.count;
            return total;
        }

        // Peak RAM of step 5: one input state and its working copy, plus A, B and the miter.
        std::uint64_t phase_run_bytes(int n, std::size_t gates) {
            return 2 * state_bytes(n) + 3 * static_cast<std::uint64_t>(gates) * sizeof(Gate);
        }

        // require_memory()'s error, against a given amount of RAM.
        [[noreturn]] void throw_no_memory(std::uint64_t bytes, const std::string& what, std::uint64_t avail,
                                          const std::string& note = "") {
            throw std::runtime_error("not enough memory: " + what + " needs " + format_bytes(bytes) + ", but only " +
                                     format_bytes(avail) + " is available" + note);
        }

        const char* rewrite_name(RewriteStatus s) {
            switch (s) {
                case RewriteStatus::Proved: return "proved";
                case RewriteStatus::Inconclusive: return "inconclusive";
                case RewriteStatus::Failed: return "failed";
                case RewriteStatus::Skipped: break;
            }
            return "skipped";
        }

        // "cpu", "cpu, 16 threads" or "gpu".
        std::string device_label(const CheckOutcome& r) {
            std::string s = device_name(r.used_gpu);
            if (r.threads > 1) s += ", " + std::to_string(r.threads) + " threads";
            return s;
        }

        void print_text(std::ostream& out, const CheckOptions& opts, const CheckOutcome& r) {
            const EquivResult& e = r.equiv;
            const bool on_residual = r.rewrite == RewriteStatus::Inconclusive;
            out << std::setprecision(6);
            if (e.equivalent) {
                double phase = std::arg(e.global_phase);
                if (std::abs(phase) < 1e-12) phase = 0.0;  // hide rounding noise like -2.9e-17
                if (r.phase_skipped_memory) out << "equivalent up to a global phase (not measured)";
                else out << "equivalent up to global phase e^{i*" << phase << "}";
                if (r.rewrite == RewriteStatus::Proved) {
                    out << " (proved by the rewriter in " << r.proof_steps << " steps)\n";
                } else if (r.plan.choi) {
                    out << " (Choi check" << (on_residual ? " on the rewriter's residual" : "") << " ["
                        << device_label(r) << "], deviation " << std::setprecision(2) << e.deviation
                        << "; proof)\n";
                } else {
                    out << " (" << e.stimuli_checked << " stimuli" << (on_residual ? " on the rewriter's residual" : "")
                        << " [" << device_label(r) << "]"
                        << ", max deviation " << std::setprecision(2) << e.deviation << "; "
                        << (has_all_basis(opts) ? "all basis states: proof" : "not a proof") << ")\n";
                }
            } else if (r.rewriter_contradicted) {
                out << "NOT equivalent: simulating the full circuits disagrees with the rewriter "
                    << (r.rewrite == RewriteStatus::Proved ? "proof" : "residual check")
                    << " (deviation " << std::setprecision(2) << e.deviation << "); this is a rewriter bug\n";
            } else if (r.plan.choi) {
                out << "NOT equivalent: Choi check" << (on_residual ? " on the rewriter's residual" : "")
                    << ": output is not a phase multiple of the input (deviation " << std::setprecision(2)
                    << e.deviation << ")\n";
            } else {
                out << "NOT equivalent: stimulus #" << e.failing_index << " (" << kind_name(e.failing_kind) << ")"
                    << (on_residual ? " on the rewriter's residual" : "") << ": "
                    << (e.mismatch == Mismatch::State ? "output is not a phase multiple of the input"
                                                      : "output phase differs from stimulus #0's")
                    << " (deviation " << std::setprecision(2) << e.deviation << ")\n";
            }
            if (r.rewrite == RewriteStatus::Proved || on_residual)
                out << "  gates: " << r.gates_a << " vs " << r.gates_b << ", left after rewriting " << r.residual_a
                    << " vs " << r.residual_b << "\n";
            if (r.rewrite_forced)
                out << "  rewriter run because simulating needs " << format_bytes(r.plan.host_bytes) << " and only "
                    << format_bytes(r.memory_available) << " is available\n";
            if (r.phase_skipped_memory)
                out << "  phase not measured: simulating one state of the full circuits needs "
                    << format_bytes(phase_run_bytes(r.qubits, r.gates_a + r.gates_b)) << "\n";
        }

        void print_json(std::ostream& out, const CheckOptions& opts, const CheckOutcome& r) {
            const EquivResult& e = r.equiv;
            out << std::setprecision(17);
            out << "{\"a\":" << json_string(opts.file_a) << ",\"b\":" << json_string(opts.file_b)
                << ",\"qubits\":" << r.qubits << ",\"equivalent\":" << (e.equivalent ? "true" : "false")
                << ",\"method\":\"" << (r.plan.choi ? "choi" : "states") << "\""
                << ",\"rewriter\":\"" << rewrite_name(r.rewrite) << "\""
                << ",\"rewriter_mode\":\"" << rewriter_mode_name(opts.rewriter.mode) << "\""
                << ",\"rewriter_forced\":" << (r.rewrite_forced ? "true" : "false");
            if (r.rewrite == RewriteStatus::Failed) out << ",\"rewriter_error\":" << json_string(r.rewrite_error);
            out << ",\"proof_steps\":" << r.proof_steps
                << ",\"rewriter_contradicted\":" << (r.rewriter_contradicted ? "true" : "false")
                << ",\"phase_measured\":" << (r.phase_measured ? "true" : "false")
                << ",\"phase_skipped_memory\":" << (r.phase_skipped_memory ? "true" : "false")
                << ",\"device\":\"" << device_name(r.used_gpu) << "\""
                << ",\"threads\":" << r.threads
                << ",\"cost_model\":\"" << (opts.model_calibrated ? "calibrated" : "built-in") << "\""
                << ",\"gates\":[" << r.gates_a << "," << r.gates_b << "]"
                << ",\"residual_gates\":[" << r.residual_a << "," << r.residual_b << "]"
                << ",\"stimuli\":" << r.stimuli << ",\"stimuli_checked\":" << e.stimuli_checked
                << ",\"deviation\":" << e.deviation;
            if (e.equivalent && r.phase_skipped_memory) out << ",\"global_phase\":null";
            else if (e.equivalent) out << ",\"global_phase\":" << std::arg(e.global_phase);
            else
                out << ",\"witness\":{\"index\":" << e.failing_index << ",\"kind\":\"" << kind_name(e.failing_kind)
                    << "\",\"mismatch\":\"" << mismatch_name(e.mismatch) << "\"}";
            out << "}\n";
        }
    } // namespace

    CheckOptions parse_check_args(int argc, const char* const* argv) {
        const Args args(argc, argv, {"--no-rewrite", "--overlap", "--boundary-guided", "--rewrite-regions", "--json", "--quiet", "--no-profile"},
                        {"--method", "--stimulus", "--count", "--seed", "--tol", "--device", "--rewrite",
                         "--threads", "--profile", "--rewrite-mode", "--rewrite-classes", "--rewrite-threads"});
        CheckOptions opts;
        if (args.help()) { opts.help = true; return opts; }
        args.expect_positional(2, 2, "two circuit files");
        opts.file_a = args.positional()[0];
        opts.file_b = args.positional()[1];
        const bool rewriting_asked = apply_rewriter_args(args, opts.rewriter);
        opts.json = args.has("--json");
        opts.quiet = args.has("--quiet");
        if (auto v = args.get("--method")) opts.method = parse_method(*v);
        if (auto v = args.get("--device")) opts.device = parse_device("--device", *v);
        if (auto v = args.get("--threads")) opts.threads = parse_threads("--threads", *v);
        if (auto v = args.get("--profile")) opts.profile = *v;
        opts.use_profile = !args.has("--no-profile");
        if (!opts.use_profile && !opts.profile.empty()) throw UsageError("--profile and --no-profile cannot be combined");
        if (auto v = args.get("--stimulus")) opts.stimuli = parse_stimuli(*v);
        if (auto v = args.get("--count")) opts.count = static_cast<std::size_t>(parse_uint("--count", *v));
        if (auto v = args.get("--seed")) opts.seed = parse_uint("--seed", *v);
        if (auto v = args.get("--tol")) opts.tol = parse_real("--tol", *v);

        const bool states_given = args.has("--stimulus") || args.has("--count");
        if (states_given) {
            if (opts.method == Method::Choi) throw UsageError("--stimulus and --count cannot be combined with --method choi");
            opts.method = Method::States;
        }
        if (auto v = args.get("--rewrite")) {
            if (args.has("--no-rewrite")) throw UsageError("--rewrite and --no-rewrite cannot be combined");
            opts.rewrite = parse_rewrite(*v);
        } else if (args.has("--no-rewrite")) {
            opts.rewrite = RewriteMode::Off;
        } else if (rewriting_asked) {
            opts.rewrite = RewriteMode::On;
        }

        if (opts.json && opts.quiet) throw UsageError("--json and --quiet cannot be combined");
        if (opts.rewriter.overlap && opts.rewrite == RewriteMode::Off)
            throw UsageError("--overlap needs the rewriter; drop --no-rewrite / --rewrite off");
        if ((rewriting_asked || args.has("--rewrite-mode") || args.has("--rewrite-threads")) && opts.rewrite == RewriteMode::Off)
            throw UsageError("rewriter options need rewriting; drop --no-rewrite / --rewrite off");
        if (opts.count == 0) throw UsageError("--count must be at least 1");
        if (!(opts.tol > 0.0)) throw UsageError("--tol must be positive");
        return opts;
    }

    Stimulus build_stimulus(int n, const CheckOptions& opts) {
        Stimulus stim(n);
        for (const auto& kind : opts.stimuli) {
            if (kind == "haar") stim.append(haar_random_states(n, opts.count, opts.seed));
            else if (kind == "product") stim.append(random_product_states(n, opts.count, opts.seed));
            else if (kind == "basis") stim.append(random_basis_states(n, opts.count, opts.seed));
            else if (kind == "all-basis") {
                if (n > kMaxAllBasisQubits)
                    throw UsageError("all-basis is limited to " + std::to_string(kMaxAllBasisQubits) +
                                     " qubits; these circuits have " + std::to_string(n));
                stim.append(all_basis_states(n));
            } else {
                throw UsageError("unknown stimulus '" + kind + "'");
            }
        }
        return stim;
    }

    double rewriter_search_seconds(const RewriterConfig& cfg) {
        if (cfg.mode != RewriterMode::Original) return kGuidedSearchSeconds;
        return kOriginalSearchSeconds + (cfg.overlap ? kOriginalOverlapSeconds : 0.0);
    }

    double predict_rewriter_seconds(const CostModel& m, std::size_t gates, const RewriterConfig& cfg) {
        return m.rewriter_start + m.rewriter_per_gate * static_cast<double>(gates) +
               (gates <= kRewriterSearchGates ? rewriter_search_seconds(cfg) : 0.0);
    }

    bool should_probe_gpu(int n, std::size_t gates_a, std::size_t gates_b, const CheckOptions& opts) {
        if (opts.device != Device::Auto) return opts.device == Device::Gpu;
        // Plan as if a GPU were there. Comparing with the costliest CPU option instead (the
        // Choi check on 2n qubits) probed at 10-12 qubits for plans that then ran on the CPU.
        const CheckPlan with_gpu = plan_check(n, gates_a, gates_b, opts, true);
        if (!with_gpu.gpu) return false;
        const CheckPlan cpu_only = plan_check(n, gates_a, gates_b, opts, false);
        return gpu_worth_probing(opts.model, cpu_only.seconds, with_gpu.seconds);
    }

    CheckPlan plan_check(int n, std::size_t gates_a, std::size_t gates_b, const CheckOptions& opts,
                         bool gpu_present) {
        const std::size_t gates = gates_a + gates_b;   // one miter run applies both circuits
        const bool choi_fits = 2 * n <= kMaxQubits;
        if (opts.method == Method::Choi && !choi_fits)
            throw UsageError("--method choi simulates 2n = " + std::to_string(2 * n) + " qubits; the limit is " +
                             std::to_string(kMaxQubits));

        // Predicted cost of `runs` runs on q qubits on the device that would be used for it.
        const CostModel& m = opts.model;
        const int threads = choose_threads(opts.threads, m);
        auto best = [&](int q, std::size_t runs, bool& gpu) {
            gpu = choose_gpu(m, opts.device, gpu_present, q, gates, runs, threads);
            return predict_seconds(m, q, gates, runs, gpu, threads);
        };

        CheckPlan plan;
        bool states_gpu = false, choi_gpu = false;
        const double states = best(n, stimulus_size(n, opts), states_gpu);
        const double choi = choi_fits ? best(2 * n, 1, choi_gpu) : 0.0;
        switch (opts.method) {
            case Method::Choi: plan.choi = true; break;
            case Method::States: plan.choi = false; break;
            case Method::Auto:
                plan.choi = choi_fits && n <= kAutoChoiMaxQubits &&
                            choi <= std::max(kChoiFreeSeconds, kChoiRatio * states);
                break;
        }
        plan.gpu = plan.choi ? choi_gpu : states_gpu;
        plan.seconds = plan.choi ? choi : states;
        plan.rewriter_seconds = predict_rewriter_seconds(m, gates, opts.rewriter);

        switch (opts.rewrite) {
            case RewriteMode::On: plan.rewrite = true; break;
            case RewriteMode::Off: plan.rewrite = false; break;
            case RewriteMode::Auto: {
                // A proof replaces step 4 with step 5's single state on the full circuits.
                const double phase_run = predict_seconds(m, n, gates, 1, plan.gpu, threads);
                plan.rewrite = plan.seconds - phase_run >= kRewriterRatio * plan.rewriter_seconds;
                break;
            }
        }

        // Peak memory of step 4. The input states all exist at once, plus the copy being
        // simulated (Simulator::execute_each); the Choi check has one 2n-qubit state and its
        // copy. Circuits: A, B and the miter (or Choi circuit), each up to `gates` gates. Step 5
        // needs two n-qubit states, never more than step 4 (phase_run_bytes). The rewriter
        // runs before any of this is allocated.
        const std::uint64_t circuit_bytes = 3 * static_cast<std::uint64_t>(gates) * sizeof(Gate);
        if (plan.choi) {
            plan.gpu_bytes = state_bytes(2 * n);
            plan.host_bytes = 2 * plan.gpu_bytes + circuit_bytes;
            plan.memory_what = "the Choi check (a state of 2^" + std::to_string(2 * n) + " amplitudes and its copy)";
        } else {
            // Below the split size, CPU threads may each simulate a state, each with its own
            // working copy.
            const std::size_t k = stimulus_size(n, opts);
            const std::size_t copies = !plan.gpu && threads > 1 && n < m.split_min_qubits
                ? std::min<std::size_t>(static_cast<std::size_t>(threads), k) : 1;
            plan.gpu_bytes = state_bytes(n);
            plan.host_bytes = (static_cast<std::uint64_t>(k) + copies) * plan.gpu_bytes + circuit_bytes;
            plan.memory_what = "the check (" + std::to_string(k) + " input state" + (k == 1 ? "" : "s") + " and " +
                               (copies == 1 ? std::string("a working copy") : std::to_string(copies) + " working copies") +
                               ", 2^" + std::to_string(n) + " amplitudes each)";
        }
        return plan;
    }

    CheckOutcome check_circuits(const Circuit& a, const Circuit& b, const CheckOptions& opts) {
        if (a.n != b.n) throw std::invalid_argument("circuits have different qubit counts");

        CheckOutcome r;
        r.qubits = a.n;
        r.gates_a = a.size();
        r.gates_b = b.size();

        // Step 2 (allow_gpu throws for --device gpu without a GPU). Probing costs ~0.065 s, so
        // skip it when the GPU cannot win anyway.
        const bool gpu_present = allow_gpu(opts.device) && should_probe_gpu(a.n, r.gates_a, r.gates_b, opts) &&
                                 Simulator::gpu_available();
        r.plan = plan_check(a.n, r.gates_a, r.gates_b, opts, gpu_present);

        // Memory, before any work. With --rewrite off, a check that does not fit in RAM fails at
        // once (checked first: the host holds the states on either device, and asking the GPU
        // starts CUDA). A state that does not fit on the GPU moves to the CPU (auto) or fails
        // (--device gpu); like the CUDA evolve, leave 10% of the GPU's free memory.
        const std::optional<std::uint64_t> avail =
            opts.memory_limit ? std::optional<std::uint64_t>(opts.memory_limit) : available_memory();
        const auto fits = [&](std::uint64_t bytes) { return !avail || bytes <= *avail; };
        r.memory_available = avail.value_or(0);
        if (opts.rewrite == RewriteMode::Off && !fits(r.plan.host_bytes))
            throw_no_memory(r.plan.host_bytes, r.plan.memory_what, *avail);
        if (r.plan.gpu) {
            const std::size_t free = Simulator::gpu_free_memory();
            if (r.plan.gpu_bytes > free / 10 * 9) {
                if (opts.device == Device::Gpu)
                    throw std::runtime_error("not enough GPU memory: a state of 2^" +
                                             std::to_string(r.plan.choi ? 2 * a.n : a.n) + " amplitudes needs " +
                                             format_bytes(r.plan.gpu_bytes) + ", but only " + format_bytes(free) +
                                             " is free on the GPU; try --device cpu");
                r.plan = plan_check(a.n, r.gates_a, r.gates_b, opts, false);
                if (opts.rewrite == RewriteMode::Off && !fits(r.plan.host_bytes))   // the CPU plan may differ
                    throw_no_memory(r.plan.host_bytes, r.plan.memory_what, *avail);
            }
        }
        // Otherwise a check that does not fit runs the rewriter whatever its predicted cost:
        // without a proof there is no verdict at all, so its time is never wasted.
        const bool step4_fits = fits(r.plan.host_bytes);
        if (!step4_fits) {
            r.rewrite_forced = !r.plan.rewrite;
            r.plan.rewrite = true;
        }

        const EquivalenceChecker checker(opts.tol, r.plan.gpu, choose_threads(opts.threads, opts.model),
                                         opts.model.split_min_qubits);
        r.used_gpu = checker.simulator().uses_gpu();

        // Step 3: let the prover shrink the pair to residuals with A ~ B iff res_A ~ res_B.
        // Without it, step 4 reads A and B directly (no copies: they can be 10^5 gates).
        std::optional<Circuit> a_res, b_res;
        if (r.plan.rewrite) {
            try {
                PairProof proof = prove_pair(a, b, opts.rewriter);
                r.rewrite = proof.proved ? RewriteStatus::Proved : RewriteStatus::Inconclusive;
                r.proof_steps = proof.steps;
                a_res = std::move(proof.left);
                b_res = std::move(proof.right);
            } catch (const RewriterError& e) {
                r.rewrite = RewriteStatus::Failed;
                r.rewrite_error = e.what();
            }
        }
        const Circuit& a_mid = a_res ? *a_res : a;
        const Circuit& b_mid = b_res ? *b_res : b;
        r.residual_a = a_mid.size();
        r.residual_b = b_mid.size();

        // A check that does not fit needed a proof. The residual is still n qubits wide, so
        // checking it needs as much memory as checking A and B.
        if (!step4_fits && r.rewrite != RewriteStatus::Proved) {
            const std::string who = r.rewrite_forced ? "; the rewriter, run because of this," : "; the rewriter";
            throw_no_memory(r.plan.host_bytes, r.plan.memory_what, *avail,
                            r.rewrite == RewriteStatus::Failed
                                ? who + " could not be used (" + r.rewrite_error + ")"
                                : who + " did not prove the pair (" + std::to_string(r.residual_a) + " vs " +
                                      std::to_string(r.residual_b) + " gates left)");
        }

        // Step 4: check whatever is left.
        const Simulator& sim = checker.simulator();
        if (r.rewrite == RewriteStatus::Proved) {
            r.equiv.equivalent = true;
        } else if (r.plan.choi) {
            r.stimuli = 1;
            r.threads = sim.threads_used(2 * a.n, a_mid.size() + b_mid.size(), 1);
            r.equiv = checker.check_choi(a_mid, b_mid);
        } else {
            const Stimulus stim = build_stimulus(a.n, opts);
            r.stimuli = stim.size();
            r.threads = sim.threads_used(a.n, a_mid.size() + b_mid.size(), stim.size());
            r.equiv = checker.check(a_mid, b_mid, stim);
        }

        // Step 5: residual phases are meaningless, so measure the A-B phase on one state of
        // the full pair. This also catches a wrong proof (a non-equivalent pair fails a
        // Haar-random state with probability 1). If step 4 did not fit, this run (two states)
        // may not either; then the proof stands and the phase stays unknown.
        const bool rewritten = r.rewrite == RewriteStatus::Proved || r.rewrite == RewriteStatus::Inconclusive;
        if (rewritten && r.equiv.equivalent && !step4_fits && !fits(phase_run_bytes(a.n, r.gates_a + r.gates_b))) {
            r.phase_skipped_memory = true;
        } else if (rewritten && r.equiv.equivalent) {
            const EquivResult full = checker.check(a, b, haar_random_states(a.n, 1, opts.seed));
            r.phase_measured = true;
            if (full.equivalent) {
                r.equiv.global_phase = full.global_phase;
            } else {
                r.rewriter_contradicted = true;
                r.equiv = full;
            }
        }
        return r;
    }

    int run_check(const CheckOptions& given, std::ostream& out, std::ostream& err) {
        try {
            CheckOptions opts = given;
            const LoadedModel lm = load_cost_model(opts.profile, opts.use_profile);
            if (!lm.warning.empty() && !opts.quiet) err << "qcanopy check: warning: " << lm.warning << "\n";
            opts.model = lm.model;
            opts.model_calibrated = lm.calibrated;

            const Circuit a = load_circuit(opts.file_a);
            const Circuit b = load_circuit(opts.file_b);
            if (a.n != b.n) {
                err << "qcanopy check: " << opts.file_a << " has " << a.n << " qubits but " << opts.file_b
                    << " has " << b.n << "\n";
                return kExitError;
            }
            const CheckOutcome r = check_circuits(a, b, opts);
            if (r.rewrite == RewriteStatus::Failed && !opts.quiet)
                err << "qcanopy check: warning: rewriter not used (" << r.rewrite_error
                    << "); simulating the full circuits\n";
            if (opts.json) print_json(out, opts, r);
            else if (!opts.quiet) print_text(out, opts, r);
            return r.equiv.equivalent ? kExitEquivalent : kExitNotEquivalent;
        } catch (const ParseError& e) {
            err << e.what() << "\n";  // already "file:line:column: message"
        } catch (const UsageError& e) {
            err << "qcanopy check: " << e.what() << "\n";
        } catch (const std::exception& e) {
            err << "qcanopy check: " << e.what() << "\n";
        }
        return kExitError;
    }

    int check_main(int argc, const char* const* argv) {
        CheckOptions opts;
        try {
            opts = parse_check_args(argc, argv);
        } catch (const UsageError& e) {
            std::cerr << "qcanopy check: " << e.what() << "\nTry 'qcanopy check --help'.\n";
            return kExitError;
        }
        if (opts.help) { std::cout << check_help; return kExitOk; }
        return run_check(opts, std::cout, std::cerr);
    }

} // namespace qcanopy::cli
