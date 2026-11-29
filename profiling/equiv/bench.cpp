// qcanopy_bench — testbenches for choosing the default method of `qcanopy check`.
//
// Each experiment answers one question and writes one CSV into --out (see README.md):
//
//   selftest   the bench's own circuit builders are correct (aborts the run if not)
//   e1         GPU and CPU simulators agree (amplitude differences)
//   e2         noise floor: deviation on EQUIVALENT pairs        -> lower bound for tol
//   e3         hard negatives: single-state deviation per method -> miss rate, states needed
//   e3b        real k-state verdicts on hard negatives           -> validates e3's P^k model
//   e4         cost: seconds per check vs qubits, gates, method  -> Choi/Haar crossover
//   e5         rewriter: how often it proves, its cost, residual savings
//   e6         candidate default policies end to end: correctness and time
//
// Deviation is the checker's residual || M|psi> - u|psi> || (equiv.hpp); a pair is reported
// equivalent iff deviation <= tol. Hard negatives are pairs that differ only slightly.

#include "qcanopy/equiv.hpp"
#include "qcanopy/generator.hpp"
#include "qcanopy/parser.hpp"
#include "qcanopy/sim.hpp"
#include "qcanopy/stimulus.hpp"
#include "rewriter.hpp"  // src/cli: prove_pair, default_rewriter_config

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <locale>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#ifndef _WIN32
#include <unistd.h>
#endif

namespace {

    using namespace qcanopy;
    namespace fs = std::filesystem;
    using Clock = std::chrono::steady_clock;

    constexpr const char* kBenchVersion = "1";
    constexpr double kTol = 1e-9;   // the verdict column uses this; analysis re-thresholds deviations
    constexpr double kPi = 3.14159265358979323846;

    // ---------------------------------------------------------------- options

    struct Options {
        fs::path out;
        std::set<std::string> experiments;
        std::vector<bool> devices;      // false = CPU, true = GPU
        bool quick = false;             // tiny sizes: a smoke test of the whole pipeline
        double budget = 60.0;           // e2/e4: stop growing n once one run exceeds this
        double config_budget = 30.0;    // e3: stop adding seeds to one config after this
        int max_qubits = 24;
        double max_gib = 0;             // host memory cap for states (0 = half of RAM)
        int seeds = 200;                // e3 seeds per config (k = 1)
        int threads = 0;                // e3/e3b CPU threads (0 = all cores)
        fs::path qasm_dir;              // optional real circuits for e2
        uint64_t seed = 20261128;
    };

    const char* const kHelp =
        "qcanopy_bench [EXPERIMENT...|all] --out DIR [options]\n"
        "Experiments: selftest e1 e2 e3 e3b e4 e5 e6 (default: all). See profiling/equiv/README.md.\n"
        "  --out DIR            Directory for the CSV files (created if needed).\n"
        "  --device D           cpu | gpu | both (default both; both = cpu only if no GPU).\n"
        "  --quick              Tiny sizes (at most 10 qubits); checks the pipeline end to end in a minute or two.\n"
        "  --max-qubits N       Largest circuit width (default 24).\n"
        "  --max-gib X          Host memory for state vectors (default: half of RAM).\n"
        "  --budget S           e2/e4: stop growing n after a run takes S seconds (default 60).\n"
        "  --config-budget S    e3: seconds per configuration before it stops adding seeds (default 30).\n"
        "  --seeds N            e3: random states per configuration (default 200).\n"
        "  --threads N          e3/e3b: CPU threads (default: all cores).\n"
        "  --qasm-dir DIR       e2: also use the OpenQASM files in DIR (A vs normalized A).\n"
        "  --seed S             Master seed (default 20261128).\n";

    // ---------------------------------------------------------------- small utilities

    double since(Clock::time_point t0) { return std::chrono::duration<double>(Clock::now() - t0).count(); }

    std::string now_string() {
        const std::time_t t = std::time(nullptr);
        char buf[32];
        std::strftime(buf, sizeof buf, "%H:%M:%S", std::localtime(&t));
        return buf;
    }

    std::mutex log_mu;
    template <class... T>
    void log(const T&... parts) {
        std::lock_guard<std::mutex> lock(log_mu);
        std::cerr << "[" << now_string() << "] ";
        (std::cerr << ... << parts);
        std::cerr << std::endl;
    }

    uint64_t mix(uint64_t z) {
        z = (z ^ (z >> 30)) * UINT64_C(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)) * UINT64_C(0x94d049bb133111eb);
        return z ^ (z >> 31);
    }
    uint64_t derive(uint64_t a, uint64_t b, uint64_t c = 0, uint64_t d = 0) {
        return mix(a ^ mix(b + 0x9e3779b97f4a7c15ULL) ^ mix(c * 31 + 7) ^ mix(d * 131 + 11));
    }

    // One CSV file; every row is flushed so a crash keeps what was measured.
    class Csv {
    public:
        Csv(const fs::path& path, const std::string& header) : f_(path) {
            if (!f_) throw std::runtime_error("cannot write " + path.string());
            f_.imbue(std::locale::classic());
            f_ << std::setprecision(17) << header << '\n';
        }
        template <class... T>
        void row(const T&... v) {
            std::lock_guard<std::mutex> lock(mu_);
            bool first = true;
            ((f_ << (first ? "" : ",") << v, first = false), ...);
            f_ << '\n';
            f_.flush();
        }
    private:
        std::ofstream f_;
        std::mutex mu_;
    };

    // Errors are recorded, never fatal: one bad configuration must not lose the rest.
    std::unique_ptr<Csv> errors;
    void record_error(const std::string& experiment, const std::string& context, const std::string& what) {
        std::string msg = what;
        std::replace(msg.begin(), msg.end(), ',', ';');
        std::replace(msg.begin(), msg.end(), '\n', ' ');
        log("ERROR ", experiment, " ", context, ": ", msg);
        if (errors) errors->row(experiment, context, msg);
    }

    const char* dev(bool gpu) { return gpu ? "gpu" : "cpu"; }

    // ---------------------------------------------------------------- memory guard

    double max_bytes(const Options& o) {
        if (o.max_gib > 0) return o.max_gib * 1073741824.0;
#ifndef _WIN32
        const double ram = static_cast<double>(sysconf(_SC_PHYS_PAGES)) * static_cast<double>(sysconf(_SC_PAGE_SIZE));
        if (ram > 0) return ram / 2;
#endif
        return 8.0 * 1073741824.0;
    }

    // `copies` state vectors of `qubits` qubits (16 bytes per amplitude).
    bool fits(int qubits, double copies, const Options& o) {
        return qubits <= kMaxQubits && copies * std::ldexp(16.0, qubits) <= max_bytes(o);
    }

    // ---------------------------------------------------------------- circuits

    Circuit random_circuit(int n, std::size_t gates, uint64_t seed) {
        testgen::GeneratorConfig c;
        c.qubits = n;
        c.gates = gates;
        c.pairs = 1;
        c.verify = "none";
        return testgen::generate_circuit(c, seed);
    }

    // An exactly equivalent partner: the generator's local rewrites, several times over.
    Circuit equivalent_partner(const Circuit& a, uint64_t seed) {
        using TK = testgen::TransformKind;
        Circuit b = a;
        const TK kinds[] = {TK::InsertInverse, TK::XtoHZH, TK::StoTT, TK::SwapToCX, TK::Commute, TK::GlobalPhase};
        int i = 0;
        for (const TK k : kinds) {
            try {
                testgen::apply_equivalent_transform(b, k, 0, derive(seed, 77, static_cast<uint64_t>(i++)));
            } catch (const std::exception&) {
                // Not applicable to this circuit (e.g. no X to rewrite); the others still apply.
            }
        }
        return b;
    }

    // Multi-controlled phase: e^{i theta} on the basis states where every qubit in qs is 1,
    // from 1- and 2-qubit gates via the phase polynomial
    //   prod_i x_i = 2^{-(m-1)} sum_{S != {}} (-1)^{|S|+1} XOR_{i in S} x_i   (m = |qs|).
    // 2^m - 1 parity terms, so keep m small (12 -> ~50k gates). theta = pi gives C^{m-1}Z.
    std::vector<Gate> mcphase(const std::vector<int>& qs, double theta) {
        const int m = static_cast<int>(qs.size());
        const double scale = theta / std::ldexp(1.0, m - 1);
        std::vector<Gate> out;
        for (uint32_t s = 1; s < (1u << m); ++s) {
            std::vector<uint8_t> members;
            for (int i = 0; i < m; ++i) if ((s >> i) & 1) members.push_back(static_cast<uint8_t>(qs[static_cast<std::size_t>(i)]));
            const uint8_t t = members.back();
            for (std::size_t j = 0; j + 1 < members.size(); ++j) out.push_back(make_gate(GateKind::CX, members[j], t));
            const double phi = (members.size() % 2 ? 1.0 : -1.0) * scale;
            out.push_back(make_gate(GateKind::P, t, {phi, 0, 0}));
            for (std::size_t j = members.size() - 1; j-- > 0;) out.push_back(make_gate(GateKind::CX, members[j], t));
        }
        return out;
    }

    // m distinct qubits of n, chosen from seed.
    std::vector<int> pick_qubits(int n, int m, uint64_t seed) {
        std::vector<int> all(static_cast<std::size_t>(n));
        for (int i = 0; i < n; ++i) all[static_cast<std::size_t>(i)] = i;
        for (int i = n - 1; i > 0; --i) std::swap(all[static_cast<std::size_t>(i)], all[derive(seed, static_cast<uint64_t>(i)) % static_cast<uint64_t>(i + 1)]);
        all.resize(static_cast<std::size_t>(m));
        return all;
    }

    Circuit insert_at(const Circuit& a, std::size_t pos, const std::vector<Gate>& gates) {
        Circuit b(a.n);
        b.global_phase = a.global_phase;
        b.gates.reserve(a.size() + gates.size());
        b.gates.insert(b.gates.end(), a.gates.begin(), a.gates.begin() + static_cast<std::ptrdiff_t>(pos));
        b.gates.insert(b.gates.end(), gates.begin(), gates.end());
        b.gates.insert(b.gates.end(), a.gates.begin() + static_cast<std::ptrdiff_t>(pos), a.gates.end());
        return b;
    }

    // Hard negatives: a copy of A with one small defect in the middle.
    //   mcp     param = number of qubits m in a multi-controlled Z (m = 1 is a plain Z): the
    //           difference touches a 2^-m fraction of the state space
    //   angle   param = epsilon of an inserted RZ(epsilon)
    //   wrong   a gate near the middle replaced by its inverse (T -> Tdg, RX(a) -> RX(-a), ...)
    //   xend    an X appended at the end (the generator's own negatives; easy)
    Circuit with_defect(const Circuit& a, const std::string& defect, double param, uint64_t seed) {
        const std::size_t mid = a.size() / 2;
        if (defect == "mcp")
            return insert_at(a, mid, mcphase(pick_qubits(a.n, static_cast<int>(param), seed), kPi));
        if (defect == "angle")
            return insert_at(a, mid, {make_gate(GateKind::RZ, static_cast<uint8_t>(derive(seed, 1) % static_cast<uint64_t>(a.n)), {param, 0, 0})});
        if (defect == "xend")
            return insert_at(a, a.size(), {make_gate(GateKind::X, static_cast<uint8_t>(derive(seed, 2) % static_cast<uint64_t>(a.n)))});
        if (defect == "wrong") {
            for (std::size_t d = 0; d <= mid + 1; ++d) {
                for (const std::size_t idx : {mid + d, mid - std::min(d, mid)}) {
                    if (idx >= a.size()) continue;
                    const Gate& g = a.gates[idx];
                    const bool fixed = g.kind == GateKind::T || g.kind == GateKind::Tdg || g.kind == GateKind::S ||
                                       g.kind == GateKind::Sdg || g.kind == GateKind::SX || g.kind == GateKind::SXdg;
                    const bool rot = (g.kind == GateKind::RX || g.kind == GateKind::RY || g.kind == GateKind::RZ ||
                                      g.kind == GateKind::P) && std::abs(std::sin(g.params[0])) > 1e-3;  // g^2 != phase
                    if (fixed || rot) {
                        Circuit b = a;
                        b.gates[idx] = inverse(g);
                        return b;
                    }
                }
            }
            return insert_at(a, mid, {make_gate(GateKind::T, 0)});
        }
        throw std::invalid_argument("unknown defect " + defect);
    }

    // ---------------------------------------------------------------- running a method

    struct Run {
        bool equivalent = false;
        double deviation = 0;
        std::size_t states_checked = 0;
        double t_stimulus = 0, t_check = 0;
    };

    // method: haar | product | basis (k states) or choi (k ignored).
    Run run_method(const std::string& method, int k, const Circuit& a, const Circuit& b, uint64_t seed, bool gpu) {
        const EquivalenceChecker checker(kTol, gpu);
        Run r;
        EquivResult e;
        if (method == "choi") {
            const auto t0 = Clock::now();
            e = checker.check_choi(a, b);
            r.t_check = since(t0);
        } else {
            const auto t0 = Clock::now();
            const auto kk = static_cast<std::size_t>(k);
            const Stimulus s = method == "haar" ? haar_random_states(a.n, kk, seed)
                             : method == "product" ? random_product_states(a.n, kk, seed)
                             : method == "basis" ? random_basis_states(a.n, kk, seed)
                             : throw std::invalid_argument("unknown method " + method);
            r.t_stimulus = since(t0);
            const auto t1 = Clock::now();
            e = checker.check(a, b, s);
            r.t_check = since(t1);
        }
        r.equivalent = e.equivalent;
        r.deviation = e.deviation;
        r.states_checked = e.stimuli_checked;
        return r;
    }

    // State-vector copies a check holds at once: k stimuli + a working state + its output.
    double copies_for(const std::string& method, int k) { return method == "choi" ? 3.0 : k + 2.0; }
    int width_for(const std::string& method, int n) { return method == "choi" ? 2 * n : n; }

    // Runs f(i) for i in [0, count) on `threads` threads.
    void parallel_for(std::size_t count, int threads, const std::function<void(std::size_t)>& f) {
        std::atomic<std::size_t> next{0};
        std::vector<std::thread> pool;
        for (int t = 0; t < std::max(1, threads); ++t)
            pool.emplace_back([&] { for (std::size_t i; (i = next++) < count;) f(i); });
        for (auto& th : pool) th.join();
    }

    // Predicts a run's seconds from the last measured size of the same configuration: the
    // work grows with the state, 2^width (Choi's width is 2n, so 4^n).
    class Predictor {
    public:
        // True if the next run at width `w` is expected to take longer than `budget`.
        bool too_slow(const std::string& key, int w, double budget) const {
            const auto it = last_.find(key);
            if (it == last_.end()) return false;
            return it->second.second * std::ldexp(1.0, w - it->second.first) > budget;
        }
        void record(const std::string& key, int w, double seconds) { last_[key] = {w, seconds}; }
    private:
        std::map<std::string, std::pair<int, double>> last_;
    };

    int thread_count(const Options& o) {
        return o.threads > 0 ? o.threads : static_cast<int>(std::max(1u, std::thread::hardware_concurrency()));
    }

    std::vector<int> qubit_list(std::initializer_list<int> full, std::initializer_list<int> quick, const Options& o) {
        std::vector<int> out;
        for (int n : (o.quick ? quick : full)) if (n <= o.max_qubits) out.push_back(n);
        return out;
    }

    // ---------------------------------------------------------------- selftest

    void selftest(const Options& o) {
        Csv csv(o.out / "selftest.csv", "check,n,param,passed");
        int failed = 0;
        auto expect = [&](const std::string& what, int n, double param, bool ok) {
            csv.row(what, n, param, ok ? 1 : 0);
            if (!ok) { ++failed; log("SELFTEST FAILED: ", what, " n=", n, " param=", param); }
        };

        // mcphase(qs, theta) is diag(e^{i theta}) on the states with all qs set (dense, n <= 5).
        for (int n = 1; n <= 5; ++n) {
            for (int m = 1; m <= n; ++m) {
                const auto qs = pick_qubits(n, m, derive(o.seed, 900, static_cast<uint64_t>(n), static_cast<uint64_t>(m)));
                Circuit c(n);
                for (const Gate& g : mcphase(qs, 0.7)) c.add(g);
                const auto u = testgen::reference_unitary(c);
                const std::size_t d = std::size_t{1} << n;
                bool ok = true;
                for (std::size_t col = 0; col < d; ++col) {
                    bool all = true;
                    for (int q : qs) all = all && ((col >> q) & 1);
                    for (std::size_t row = 0; row < d; ++row) {
                        const cplx want = row != col ? cplx{0, 0} : all ? std::polar(1.0, 0.7) : cplx{1, 0};
                        ok = ok && std::abs(u[col * d + row] - want) < 1e-10;
                    }
                }
                expect("mcphase_exact", n, m, ok);
            }
        }
        // Equivalent partners are equivalent; every defect makes a non-equivalent pair.
        for (int n = 2; n <= 5; ++n) {
            for (int inst = 0; inst < 4; ++inst) {
                const uint64_t s = derive(o.seed, 901, static_cast<uint64_t>(n), static_cast<uint64_t>(inst));
                const Circuit a = random_circuit(n, 60, s);
                expect("partner_equivalent", n, inst, testgen::equivalent_up_to_phase(a, equivalent_partner(a, s)));
                for (int m = 1; m <= n; ++m)
                    expect("mcp_nonequivalent", n, m, !testgen::equivalent_up_to_phase(a, with_defect(a, "mcp", m, s)));
                expect("wrong_nonequivalent", n, inst, !testgen::equivalent_up_to_phase(a, with_defect(a, "wrong", 0, s)));
                expect("xend_nonequivalent", n, inst, !testgen::equivalent_up_to_phase(a, with_defect(a, "xend", 0, s)));
                expect("angle_nonequivalent", n, 1e-3, !testgen::equivalent_up_to_phase(a, with_defect(a, "angle", 1e-3, s), 1e-12));
            }
        }
        // The checker agrees with the dense reference on CPU and every requested device.
        for (const bool gpu : o.devices) {
            const Circuit a = random_circuit(4, 80, derive(o.seed, 902));
            const Circuit b = equivalent_partner(a, derive(o.seed, 903));
            expect(std::string("checker_equivalent_") + dev(gpu), 4, 0, run_method("haar", 4, a, b, 1, gpu).equivalent);
            expect(std::string("checker_choi_equivalent_") + dev(gpu), 4, 0, run_method("choi", 1, a, b, 1, gpu).equivalent);
            expect(std::string("checker_nonequivalent_") + dev(gpu), 4, 0,
                   !run_method("haar", 4, a, with_defect(a, "mcp", 4, 5), 1, gpu).equivalent);
        }
        if (failed) throw std::runtime_error(std::to_string(failed) + " selftest checks failed; results would be meaningless");
        log("selftest passed");
    }

    // ---------------------------------------------------------------- e1: GPU vs CPU

    void e1_agreement(const Options& o) {
        Csv csv(o.out / "e1_agreement.csv", "n,gates,max_abs_diff,l2_diff,cpu_seconds,gpu_seconds");
        if (!Simulator::gpu_available()) { log("e1: no GPU, skipped"); return; }
        const Simulator cpu(false), gpu(true);
        for (int n = 2; n <= o.max_qubits; n += 2) {
            if (!fits(n, 4, o)) break;
            for (const std::size_t gates : {std::size_t{100}, std::size_t{1000}}) {
                if (o.quick && gates > 100) continue;
                try {
                    const Circuit c = random_circuit(n, gates, derive(o.seed, 10, static_cast<uint64_t>(n), gates));
                    const StateVector in = haar_random_state(n, derive(o.seed, 11, static_cast<uint64_t>(n)));
                    auto t0 = Clock::now();
                    const StateVector x = cpu.execute(c, in);
                    const double tc = since(t0);
                    t0 = Clock::now();
                    const StateVector y = gpu.execute(c, in);
                    const double tg = since(t0);
                    double mx = 0, l2 = 0;
                    for (std::size_t i = 0; i < x.amplitudes.size(); ++i) {
                        const double d = std::abs(x.amplitudes[i] - y.amplitudes[i]);
                        mx = std::max(mx, d);
                        l2 += d * d;
                    }
                    csv.row(n, gates, mx, std::sqrt(l2), tc, tg);
                    log("e1 n=", n, " gates=", gates, " max|diff|=", mx, " cpu ", tc, "s gpu ", tg, "s");
                    if (tc > o.budget) return;
                } catch (const std::exception& e) {
                    record_error("e1", "n=" + std::to_string(n), e.what());
                }
            }
        }
    }

    // ---------------------------------------------------------------- e2: noise floor

    void e2_noise(const Options& o) {
        Csv csv(o.out / "e2_noise.csv", "device,family,n,gates_a,gates_b,instance,method,seed,deviation,seconds");
        const auto ns = qubit_list({4, 8, 12, 16, 20, 24}, {4, 8}, o);
        const std::vector<std::size_t> gate_counts = o.quick ? std::vector<std::size_t>{100} : std::vector<std::size_t>{100, 1000, 10000};
        const int instances = o.quick ? 1 : 2, seeds = o.quick ? 2 : 3;
        const std::vector<std::string> methods = {"haar", "product", "choi"};

        for (const bool gpu : o.devices) {
            Predictor predict;
            for (const std::string family : {"transform", "normalized"}) {
                for (const std::size_t gates : gate_counts) {
                    for (const int n : ns) {
                        for (int inst = 0; inst < instances; ++inst) {
                            const uint64_t s = derive(o.seed, 20, static_cast<uint64_t>(n), gates * 10 + static_cast<uint64_t>(inst));
                            const bool slow_n = inst > 0 && predict.too_slow("haar/" + std::to_string(gates) + "/" + family, n, 5.0);
                            if (slow_n) break;   // large sizes: one instance is enough
                            const Circuit a = random_circuit(n, gates, s);
                            const Circuit b = family == "transform" ? equivalent_partner(a, s) : testgen::normalized_copy(a);
                            for (const auto& method : methods) {
                                const std::string key = method + "/" + std::to_string(gates) + "/" + family;
                                const int w = width_for(method, n);
                                if (method == "choi" && 2 * n > kMaxQubits) continue;
                                if (!fits(w, copies_for(method, 1), o) || predict.too_slow(key, w, o.budget)) continue;
                                for (int sd = 0; sd < (method == "choi" ? 1 : seeds); ++sd) {
                                    try {
                                        const Run r = run_method(method, 1, a, b, derive(s, 21, static_cast<uint64_t>(sd)), gpu);
                                        csv.row(dev(gpu), family, n, a.size(), b.size(), inst, method, sd, r.deviation, r.t_check);
                                        predict.record(key, w, r.t_check);
                                        if (r.t_check > 5.0) break;   // slow: one seed is enough
                                    } catch (const std::exception& e) {
                                        record_error("e2", std::string(dev(gpu)) + " " + key + " n=" + std::to_string(n), e.what());
                                        predict.record(key, w, 1e300);
                                        break;
                                    }
                                }
                            }
                        }
                        log("e2 ", dev(gpu), " ", family, " gates=", gates, " n=", n, " done");
                    }
                }
            }
            // Real circuits: A vs normalize(A) (exactly equivalent, different gates).
            if (!o.qasm_dir.empty()) {
                std::vector<fs::path> files;
                for (const auto& e : fs::recursive_directory_iterator(o.qasm_dir))
                    if (e.is_regular_file() && e.path().extension() == ".qasm") files.push_back(e.path());
                std::sort(files.begin(), files.end());
                for (const auto& f : files) {
                    try {
                        const Circuit a = parse_qasm_file(f.string());
                        if (a.n > o.max_qubits) continue;
                        const Circuit b = testgen::normalized_copy(a);
                        for (const std::string method : {"haar", "choi"}) {
                            if (!fits(width_for(method, a.n), copies_for(method, 1), o) || (method == "choi" && 2 * a.n > kMaxQubits)) continue;
                            const Run r = run_method(method, 1, a, b, derive(o.seed, 22), gpu);
                            csv.row(dev(gpu), "qasm:" + f.filename().string(), a.n, a.size(), b.size(), 0, method, 0, r.deviation, r.t_check);
                            if (r.t_check > o.budget) break;
                        }
                    } catch (const std::exception& e) {
                        record_error("e2", f.filename().string(), e.what());
                    }
                }
            }
        }
    }

    // ---------------------------------------------------------------- e3: hard negatives

    struct Defect { std::string kind; double param; };

    std::vector<Defect> defects_for(int n, bool quick) {
        std::vector<Defect> out;
        for (int m = 1; m <= std::min(n, quick ? 3 : 10); ++m) out.push_back({"mcp", static_cast<double>(m)});
        for (int e = 1; e <= 12; e += quick ? 4 : 1) out.push_back({"angle", std::pow(10.0, -e)});
        out.push_back({"wrong", 0});
        out.push_back({"xend", 0});
        return out;
    }

    // Single-state (k = 1) deviation distributions. The miss probability of k independent
    // states is P(dev <= tol)^k, so this one sweep gives every k. Runs on CPU threads: the
    // deviations do not depend on the device, and this is the bulk of the work.
    void e3_hardneg(const Options& o) {
        Csv csv(o.out / "e3_hardneg.csv", "device,defect,param,n,gates_a,gates_b,instance,method,seed,deviation,seconds");
        const auto ns = qubit_list({4, 6, 8, 10, 12, 14, 16}, {4, 6}, o);
        const int instances = o.quick ? 1 : 3;
        const int seeds = o.quick ? 8 : o.seeds;
        const int threads = thread_count(o);

        for (const int n : ns) {
            for (int inst = 0; inst < instances; ++inst) {
                const uint64_t s = derive(o.seed, 30, static_cast<uint64_t>(n), static_cast<uint64_t>(inst));
                const Circuit a = random_circuit(n, 200, s);
                for (const Defect& d : defects_for(n, o.quick)) {
                    const Circuit b = with_defect(a, d.kind, d.param, derive(s, 31));
                    // Choi: deterministic, once. Capped at n = 10 (20 qubits): its deviation is the
                    // exact normalized distance, so small n shows the trend, and e4 times it.
                    if (n <= (o.quick ? 6 : 10) && fits(2 * n, 3, o)) {
                        try {
                            const Run r = run_method("choi", 1, a, b, 0, false);
                            csv.row("cpu", d.kind, d.param, n, a.size(), b.size(), inst, "choi", 0, r.deviation, r.t_check);
                        } catch (const std::exception& e) {
                            record_error("e3", "choi n=" + std::to_string(n), e.what());
                        }
                    }
                    for (const std::string method : {"haar", "product", "basis"}) {
                        const auto t0 = Clock::now();
                        std::atomic<bool> over{false};
                        // Seeds in blocks so the per-config budget can stop the sweep early.
                        for (int start = 0; start < seeds && !over; start += threads) {
                            const int count = std::min(threads, seeds - start);
                            parallel_for(static_cast<std::size_t>(count), threads, [&](std::size_t i) {
                                const int sd = start + static_cast<int>(i);
                                try {
                                    const Run r = run_method(method, 1, a, b, derive(s, 32, static_cast<uint64_t>(sd)), false);
                                    csv.row("cpu", d.kind, d.param, n, a.size(), b.size(), inst, method, sd, r.deviation, r.t_check);
                                } catch (const std::exception& e) {
                                    record_error("e3", method + " n=" + std::to_string(n), e.what());
                                }
                            });
                            if (since(t0) > o.config_budget) over = true;
                        }
                    }
                }
                log("e3 n=", n, " instance=", inst, " done");
            }
        }
    }

    // ---------------------------------------------------------------- e3b: real k-state verdicts

    // Validates e3's independence model on the hardest cases, and covers what k = 1 cannot:
    // the common-phase test across states (basis inputs need it to see a Z).
    void e3b_kcheck(const Options& o) {
        Csv csv(o.out / "e3b_kcheck.csv", "device,defect,param,n,method,k,trial,equivalent,deviation,states_checked,seconds");
        const auto ns = qubit_list({8, 12}, {4}, o);
        const int trials = o.quick ? 3 : 40;
        const int threads = thread_count(o);
        for (const int n : ns) {
            const uint64_t s = derive(o.seed, 35, static_cast<uint64_t>(n));
            const Circuit a = random_circuit(n, 200, s);
            const std::vector<Defect> defects = {{"mcp", static_cast<double>(std::min(n, 8))}, {"mcp", 1}, {"wrong", 0},
                                                 {"angle", 1e-8}, {"angle", 3e-9}, {"angle", 1e-9}};
            for (const Defect& d : defects) {
                const Circuit b = with_defect(a, d.kind, d.param, derive(s, 36));
                for (const std::string method : {"haar", "product", "basis"}) {
                    for (const int k : {1, 2, 4, 8, 16}) {
                        parallel_for(static_cast<std::size_t>(trials), threads, [&](std::size_t t) {
                            try {
                                const Run r = run_method(method, k, a, b, derive(s, 37, static_cast<uint64_t>(k), t), false);
                                csv.row("cpu", d.kind, d.param, n, method, k, t, r.equivalent ? 1 : 0, r.deviation,
                                        r.states_checked, r.t_check);
                            } catch (const std::exception& e) {
                                record_error("e3b", method + " n=" + std::to_string(n), e.what());
                            }
                        });
                    }
                }
            }
            log("e3b n=", n, " done");
        }
    }

    // ---------------------------------------------------------------- e4: cost

    void e4_cost(const Options& o) {
        Csv csv(o.out / "e4_cost.csv",
                "device,method,k,pair,n,gates_a,gates_b,repeat,equivalent,states_checked,seconds_stimulus,seconds_check,seconds_total");
        struct M { std::string method; int k; bool negative; };
        const std::vector<M> methods = {{"haar", 1, false}, {"haar", 4, false}, {"haar", 16, false}, {"product", 4, false},
                                        {"choi", 1, false}, {"haar", 16, true}};
        const std::vector<std::size_t> gate_counts = o.quick ? std::vector<std::size_t>{100} : std::vector<std::size_t>{100, 1000, 10000};

        for (const bool gpu : o.devices) {
            for (const std::size_t gates : gate_counts) {
                for (const M& m : methods) {
                    Predictor predict;
                    for (int n = 2; n <= o.max_qubits; n += 2) {
                        if (m.method == "choi" && 2 * n > kMaxQubits) break;
                        if (!fits(width_for(m.method, n), copies_for(m.method, m.k), o)) break;
                        if (predict.too_slow("t", width_for(m.method, n), o.budget)) break;
                        const uint64_t s = derive(o.seed, 40, static_cast<uint64_t>(n), gates);
                        const Circuit a = random_circuit(n, gates, s);
                        const Circuit b = m.negative ? with_defect(a, "xend", 0, s) : equivalent_partner(a, s);
                        double worst = 0;
                        for (int rep = 0; rep < (o.quick ? 1 : 3); ++rep) {
                            try {
                                const Run r = run_method(m.method, m.k, a, b, derive(s, 41, static_cast<uint64_t>(rep)), gpu);
                                csv.row(dev(gpu), m.method, m.k, m.negative ? "nonequivalent" : "equivalent", n, a.size(), b.size(),
                                        rep, r.equivalent ? 1 : 0, r.states_checked, r.t_stimulus, r.t_check, r.t_stimulus + r.t_check);
                                worst = std::max(worst, r.t_stimulus + r.t_check);
                                if (worst > 10) break;   // slow configs: one repeat is enough
                            } catch (const std::exception& e) {
                                record_error("e4", std::string(dev(gpu)) + " " + m.method + " n=" + std::to_string(n), e.what());
                                worst = o.budget + 1;
                                break;
                            }
                        }
                        log("e4 ", dev(gpu), " ", m.method, " k=", m.k, m.negative ? " (nonequivalent)" : "", " gates=", gates,
                            " n=", n, " ", worst, "s");
                        predict.record("t", width_for(m.method, n), worst);
                        if (worst > o.budget) break;
                    }
                }
            }
        }
    }

    // ---------------------------------------------------------------- the check pipeline

    // Mirrors `qcanopy check` (src/cli/check.cpp): a proved pair costs one full-circuit phase
    // run; an inconclusive one simulates the residual with `stim`, then the phase run; a
    // failed rewriter means the full circuits are simulated.
    struct Pipeline {
        bool equivalent = false;
        double seconds = 0;   // simulation only; the caller adds rewriter time
    };

    using Stimuli = std::vector<std::pair<std::string, int>>;

    // The stimulus kinds run in order and stop at the first failure (like --stimulus a,b).
    Pipeline after_rewrite(const cli::PairProof* proof, const Circuit& a, const Circuit& b,
                           const Stimuli& stimuli, uint64_t seed, bool gpu) {
        Pipeline p;
        const auto t0 = Clock::now();
        bool equivalent = true;
        if (!(proof && proof->proved)) {
            const Circuit& x = proof ? proof->left : a;
            const Circuit& y = proof ? proof->right : b;
            for (std::size_t i = 0; i < stimuli.size() && equivalent; ++i)
                equivalent = run_method(stimuli[i].first, stimuli[i].second, x, y, derive(seed, i), gpu).equivalent;
        }
        if (proof && equivalent) equivalent = run_method("haar", 1, a, b, derive(seed, 99), gpu).equivalent;  // phase run
        p.equivalent = equivalent;
        p.seconds = since(t0);
        return p;
    }

    struct Proof {
        std::optional<cli::PairProof> proof;   // empty if the rewriter failed
        std::string status;                    // proved | inconclusive | failed
        double seconds = 0;
        std::string error;
    };

    Proof prove(const Circuit& a, const Circuit& b, bool overlap) {
        Proof p;
        cli::RewriterConfig cfg = cli::default_rewriter_config();
        cfg.overlap = overlap;
        const auto t0 = Clock::now();
        try {
            p.proof = cli::prove_pair(a, b, cfg);
            p.status = p.proof->proved ? "proved" : "inconclusive";
        } catch (const std::exception& e) {
            p.status = "failed";
            p.error = e.what();
            std::replace(p.error.begin(), p.error.end(), ',', ';');
        }
        p.seconds = since(t0);
        return p;
    }

    // ---------------------------------------------------------------- e5: rewriter

    void e5_rewriter(const Options& o) {
        Csv csv(o.out / "e5_rewriter.csv",
                "device,n,gates,pair,expected,overlap,rewriter_status,proof_steps,gates_a,gates_b,residual_a,residual_b,"
                "seconds_rewriter,seconds_after_rewrite,seconds_full_haar4,pipeline_equivalent,full_equivalent,error");
        const auto ns = qubit_list({4, 8, 12, 16, 20}, {4}, o);
        const std::vector<std::size_t> gate_counts = o.quick ? std::vector<std::size_t>{100} : std::vector<std::size_t>{100, 1000};
        for (const int n : ns) {
            for (const std::size_t gates : gate_counts) {
                testgen::GeneratorConfig cfg;
                cfg.qubits = n;
                cfg.gates = gates;
                cfg.pairs = o.quick ? 2 : 8;
                cfg.verify = "none";
                cfg.seed = derive(o.seed, 50, static_cast<uint64_t>(n), gates);
                const auto pairs = testgen::generate_batch(cfg);
                for (std::size_t i = 0; i < pairs.size(); ++i) {
                    const auto& pr = pairs[i];
                    const bool expected = pr.expected == testgen::ExpectedRelation::Equivalent;
                    for (const bool overlap : {false, true}) {
                        if (overlap && gates > 100) continue;   // overlap search is bounded to small windows
                        const Proof p = prove(pr.a, pr.b, overlap);
                        for (const bool gpu : o.devices) {
                            try {
                                if (!fits(n, 6, o)) continue;
                                const uint64_t s = derive(cfg.seed, 51, i);
                                const Pipeline after = after_rewrite(p.proof ? &*p.proof : nullptr, pr.a, pr.b, {{"haar", 4}}, s, gpu);
                                const auto t0 = Clock::now();
                                const bool full = run_method("haar", 4, pr.a, pr.b, s, gpu).equivalent;
                                const double t_full = since(t0);
                                csv.row(dev(gpu), n, gates, i, expected ? 1 : 0, overlap ? 1 : 0, p.status,
                                        p.proof ? p.proof->steps : 0, pr.a.size(), pr.b.size(),
                                        p.proof ? p.proof->left.size() : pr.a.size(), p.proof ? p.proof->right.size() : pr.b.size(),
                                        p.seconds, after.seconds, t_full, after.equivalent ? 1 : 0, full ? 1 : 0, p.error);
                            } catch (const std::exception& e) {
                                record_error("e5", "n=" + std::to_string(n), e.what());
                            }
                        }
                    }
                }
                log("e5 n=", n, " gates=", gates, " done");
            }
        }
    }

    // ---------------------------------------------------------------- e6: candidate policies

    struct Policy {
        std::string name;
        bool rewrite;          // rewriter first (for circuits above choi_max)
        int choi_max;          // n <= choi_max: Choi alone, no rewriter (0 = never)
        Stimuli stimuli;       // otherwise these, in order
    };

    void e6_policy(const Options& o) {
        Csv csv(o.out / "e6_policy.csv", "device,policy,n,case,defect,expected,equivalent,correct,seconds,rewriter_status");
        const std::vector<Policy> policies = {
            {"current=rw+haar8+product8", true, 0, {{"haar", 8}, {"product", 8}}},
            {"rw+haar2", true, 0, {{"haar", 2}}},
            {"rw+haar4", true, 0, {{"haar", 4}}},
            {"haar2", false, 0, {{"haar", 2}}},
            {"haar4", false, 0, {{"haar", 4}}},
            {"choi<=6|rw+haar4", true, 6, {{"haar", 4}}},
            {"choi<=8|rw+haar4", true, 8, {{"haar", 4}}},
            {"choi<=10|rw+haar4", true, 10, {{"haar", 4}}},
            {"choi<=12|rw+haar4", true, 12, {{"haar", 4}}},
            {"choi<=8|haar4", false, 8, {{"haar", 4}}},
            {"choi<=10|haar4", false, 10, {{"haar", 4}}},
        };
        const auto ns = qubit_list({4, 6, 8, 10, 12, 14, 16, 20}, {4, 6}, o);
        const std::size_t gates = o.quick ? 100 : 500;
        for (const int n : ns) {
            struct Case { std::string defect; Circuit a, b; bool expected; };
            std::vector<Case> cases;
            for (int i = 0; i < 3; ++i) {
                const uint64_t s = derive(o.seed, 60, static_cast<uint64_t>(n), static_cast<uint64_t>(i));
                const Circuit a = random_circuit(n, gates, s);
                cases.push_back({"equivalent", a, equivalent_partner(a, s), true});
            }
            const uint64_t s = derive(o.seed, 61, static_cast<uint64_t>(n));
            const Circuit a = random_circuit(n, gates, s);
            cases.push_back({"mcp" + std::to_string(std::min(n, 6)), a, with_defect(a, "mcp", std::min(n, 6), s), false});
            cases.push_back({"wrong", a, with_defect(a, "wrong", 0, s), false});
            cases.push_back({"angle1e-7", a, with_defect(a, "angle", 1e-7, s), false});
            cases.push_back({"xend", a, with_defect(a, "xend", 0, s), false});

            for (std::size_t ci = 0; ci < cases.size(); ++ci) {
                const Case& c = cases[ci];
                const Proof p = prove(c.a, c.b, false);   // shared by every rewriting policy
                for (const bool gpu : o.devices) {
                    for (const Policy& pol : policies) {
                        try {
                            const uint64_t ps = derive(s, 62, ci);
                            bool eq = true;
                            double t = 0;
                            std::string status = "skipped";
                            if (n <= pol.choi_max) {
                                if (!fits(2 * n, 3, o)) continue;
                                const Run r = run_method("choi", 1, c.a, c.b, ps, gpu);
                                eq = r.equivalent;
                                t = r.t_check;
                            } else {
                                if (!fits(n, 18, o)) continue;
                                const cli::PairProof* proof = pol.rewrite && p.proof ? &*p.proof : nullptr;
                                if (pol.rewrite) { t += p.seconds; status = p.status; }
                                const Pipeline r = after_rewrite(proof, c.a, c.b, pol.stimuli, ps, gpu);
                                t += r.seconds;
                                eq = r.equivalent;
                            }
                            csv.row(dev(gpu), pol.name, n, ci, c.defect, c.expected ? 1 : 0, eq ? 1 : 0, eq == c.expected ? 1 : 0, t, status);
                        } catch (const std::exception& e) {
                            record_error("e6", pol.name + " n=" + std::to_string(n), e.what());
                        }
                    }
                }
            }
            log("e6 n=", n, " done");
        }
    }

    // ---------------------------------------------------------------- main

    Options parse(int argc, char** argv) {
        Options o;
        std::string device = "both";
        for (int i = 1; i < argc; ++i) {
            const std::string a = argv[i];
            auto value = [&]() -> std::string {
                if (i + 1 >= argc) throw std::invalid_argument("missing value for " + a);
                return argv[++i];
            };
            if (a == "--help" || a == "-h") { std::cout << kHelp; std::exit(0); }
            else if (a == "--out") o.out = value();
            else if (a == "--device") device = value();
            else if (a == "--quick") o.quick = true;
            else if (a == "--max-qubits") o.max_qubits = std::stoi(value());
            else if (a == "--max-gib") o.max_gib = std::stod(value());
            else if (a == "--budget") o.budget = std::stod(value());
            else if (a == "--config-budget") o.config_budget = std::stod(value());
            else if (a == "--seeds") o.seeds = std::stoi(value());
            else if (a == "--threads") o.threads = std::stoi(value());
            else if (a == "--qasm-dir") o.qasm_dir = value();
            else if (a == "--seed") o.seed = std::stoull(value());
            else if (a.rfind("--", 0) == 0) throw std::invalid_argument("unknown option " + a);
            else o.experiments.insert(a);
        }
        if (o.out.empty()) throw std::invalid_argument("--out DIR is required");
        if (o.experiments.empty() || o.experiments.count("all"))
            o.experiments = {"selftest", "e1", "e2", "e3", "e3b", "e4", "e5", "e6"};
        o.experiments.insert("selftest");   // never measure with broken builders
        if (device == "cpu") o.devices = {false};
        else if (device == "gpu") {
            if (!Simulator::gpu_available()) throw std::invalid_argument("--device gpu: no usable GPU (built_with_cuda=" +
                                                                         std::to_string(Simulator::built_with_cuda()) + ")");
            o.devices = {true};
        } else if (device == "both") {
            o.devices = {false};
            if (Simulator::gpu_available()) o.devices.push_back(true);
            else log("WARNING: no usable GPU (built_with_cuda=", Simulator::built_with_cuda(), "); CPU only");
        } else throw std::invalid_argument("--device expects cpu, gpu or both");
        o.max_qubits = std::min(o.max_qubits, o.quick ? 10 : kMaxQubits);
        return o;
    }

} // namespace

int main(int argc, char** argv) {
    Options o;
    try {
        o = parse(argc, argv);
    } catch (const std::exception& e) {
        std::cerr << "qcanopy_bench: " << e.what() << "\n" << kHelp;
        return 2;
    }
    fs::create_directories(o.out);
    errors = std::make_unique<Csv>(o.out / "errors.csv", "experiment,context,message");
    {
        std::ofstream meta(o.out / "bench_meta.csv");
        meta << "key,value\nbench_version," << kBenchVersion << "\nquick," << o.quick << "\nbuilt_with_cuda,"
             << Simulator::built_with_cuda() << "\ngpu_available," << Simulator::gpu_available() << "\nmax_qubits,"
             << o.max_qubits << "\nmax_state_bytes," << static_cast<uint64_t>(max_bytes(o)) << "\nthreads," << thread_count(o)
             << "\nseeds," << o.seeds << "\nbudget," << o.budget << "\nconfig_budget," << o.config_budget << "\nseed," << o.seed
             << "\ntol," << kTol << "\n";
    }
    // The first CUDA call creates the context (up to a second); keep it out of the timings.
    if (Simulator::gpu_available()) (void)Simulator(true).execute(random_circuit(2, 10, 1));

    const std::vector<std::pair<std::string, void (*)(const Options&)>> order = {
        {"selftest", selftest}, {"e1", e1_agreement}, {"e2", e2_noise}, {"e3", e3_hardneg}, {"e3b", e3b_kcheck},
        {"e4", e4_cost}, {"e5", e5_rewriter}, {"e6", e6_policy}};
    int failures = 0;
    for (const auto& [name, run] : order) {
        if (!o.experiments.count(name)) continue;
        const auto t0 = Clock::now();
        log("=== ", name, " ===");
        try {
            run(o);
        } catch (const std::exception& e) {
            record_error(name, "experiment aborted", e.what());
            ++failures;
            if (name == "selftest") return 1;
        }
        log("=== ", name, " finished in ", since(t0), "s ===");
    }
    return failures ? 1 : 0;
}
