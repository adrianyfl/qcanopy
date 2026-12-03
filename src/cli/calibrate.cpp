// `qcanopy calibrate`: measure this machine's cost model (cost_model.hpp) and save it as a
// profile that `check` and `sim` load.
//
// Every measurement runs in this process on circuits it generates (h, rz and cx gates on
// random qubits), timing Simulator::execute on one input state, so no files are needed:
//   1. GPU probe and CUDA start-up: the first gpu_available() call, then the first GPU run
//      minus a later one. Done first, since only the first CUDA calls in a process pay them.
//   2. CPU, one thread: seconds per gate per amplitude at several sizes (median).
//   3. CPU threads: candidate counts at an in-cache and an out-of-cache size; the fastest
//      becomes the default. Its speed-ups below and above the last-level cache give the caps,
//      2 threads gives the gain per thread, and the smallest size where splitting a gate
//      across threads wins by 10% gives split_min_qubits.
//   4. GPU: two gate counts per size; the slope is the cost per gate, fitted as
//      gpu_per_gate + amplitudes * gpu_per_gate_amp, and the intercept the cost per call.
//   5. Rewriter: run.py pair, in the mode check uses by default (guided), on unrelated random
//      circuits of growing size (it then peels and cancels without a proof search, the cost
//      check must plan for), fitted as start-up plus a cost per gate.
// Then held-out runs are compared with the fitted model's predictions, and the choices the
// model implies (GPU crossover, rewriter, Choi) are printed.

#include "check.hpp"
#include "commands.hpp"
#include "common.hpp"
#include "cost_model.hpp"
#include "rewriter.hpp"

#include "qcanopy/sim.hpp"
#include "qcanopy/stimulus.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <random>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#ifndef QCANOPY_VERSION
#define QCANOPY_VERSION "unknown"
#endif

namespace qcanopy::cli {

    namespace {
        const char* const help =
            "qcanopy calibrate [options]\n"
            "Measure how fast this machine simulates and rewrites, and save the result as the cost\n"
            "model that 'check' and 'sim' use for their automatic choices (CPU or GPU, CPU threads,\n"
            "the Choi check, the rewriter). Takes about a minute (--quick: about 15 s).\n"
            "\n"
            "  --quick          Fewer and shorter measurements.\n"
            "  --max-qubits N   Largest state to time (default 24, or less if memory is short).\n"
            "  --no-gpu         Do not measure the GPU (its built-in constants are kept).\n"
            "  --no-rewriter    Do not measure the rewriter (its built-in constants are kept).\n"
            "  --output FILE    Where to save the profile (default below).\n"
            "  --dry-run        Measure and report, but save nothing.\n"
            "  --help           Show this help.\n"
            "\n"
            "The profile is saved to $QCANOPY_PROFILE if set, else %APPDATA%\\qcanopy\\calibration.json\n"
            "on Windows or ~/.config/qcanopy/calibration.json ($XDG_CONFIG_HOME) elsewhere. check and\n"
            "sim load it from there unless given --profile FILE or --no-profile, and ignore it (with a\n"
            "warning) on a machine with another CPU. Run calibrate again after changing hardware,\n"
            "drivers or qcanopy builds. Close other heavy programs first: the timings are wall time.\n"
            "Only the CPU threads this process may use are timed: OMP_NUM_THREADS if set (HTCondor and\n"
            "other batch systems set it to the cores requested), else the CPUs it may run on, capped\n"
            "by a container's CPU quota. In a batch job, calibrate inside the job, with the same\n"
            "request, so the profile matches the CPUs the checks will get.\n"
            "\n"
            "Not calibrated, because they are the same everywhere: the tolerance and number of input\n"
            "states (statistics), and how much time a proof is worth (check's policy).\n";

        using Clock = std::chrono::steady_clock;

        double since(Clock::time_point t0) {
            return std::chrono::duration<double>(Clock::now() - t0).count();
        }

        // h, rz and cx on random qubits (35% cx), as in the profiling scripts.
        Circuit random_circuit(int n, std::size_t gates, uint64_t seed) {
            std::mt19937_64 rng(seed);
            std::uniform_real_distribution<double> angle(-3.0, 3.0);
            Circuit c(n);
            c.gates.reserve(gates);
            for (std::size_t g = 0; g < gates; ++g) {
                const double r = std::uniform_real_distribution<double>(0.0, 1.0)(rng);
                const auto q = static_cast<uint8_t>(rng() % static_cast<uint64_t>(n));
                if (r < 0.35 && n > 1) {
                    const auto t = static_cast<uint8_t>((q + 1 + rng() % static_cast<uint64_t>(n - 1)) % n);
                    c.add(make_gate(GateKind::CX, q, t));
                } else if (r < 0.65) {
                    c.add(make_gate(GateKind::H, q));
                } else {
                    c.add(make_gate(GateKind::RZ, q, {angle(rng), 0, 0}));
                }
            }
            return c;
        }

        // Median of `reps` timed calls.
        template <class F>
        double median_time(int reps, F&& f) {
            std::vector<double> xs;
            for (int i = 0; i < std::max(1, reps); ++i) {
                const auto t0 = Clock::now();
                f();
                xs.push_back(since(t0));
            }
            std::sort(xs.begin(), xs.end());
            return xs[xs.size() / 2];
        }

        // Gates for one run of about `target` seconds at `per_gate` seconds each, within [lo, hi].
        std::size_t gates_for(double target, double per_gate, std::size_t lo, std::size_t hi) {
            const double g = per_gate > 0 ? target / per_gate : static_cast<double>(hi);
            return static_cast<std::size_t>(std::clamp(g, static_cast<double>(lo), static_cast<double>(hi)));
        }

        double median(std::vector<double> xs) {
            if (xs.empty()) return 0.0;
            std::sort(xs.begin(), xs.end());
            const std::size_t k = xs.size() / 2;
            return xs.size() % 2 ? xs[k] : 0.5 * (xs[k - 1] + xs[k]);
        }

        // Least squares for y = a + b x with relative errors (weights 1/y^2). Returns false if
        // the system is degenerate.
        bool fit_line(const std::vector<double>& x, const std::vector<double>& y, double& a, double& b) {
            double s0 = 0, s1 = 0, s2 = 0, t0 = 0, t1 = 0;
            for (std::size_t i = 0; i < x.size(); ++i) {
                if (!(y[i] > 0)) continue;
                const double w = 1.0 / (y[i] * y[i]);
                s0 += w; s1 += w * x[i]; s2 += w * x[i] * x[i]; t0 += w * y[i]; t1 += w * x[i] * y[i];
            }
            const double det = s0 * s2 - s1 * s1;
            if (!(std::abs(det) > 0) || !std::isfinite(det)) return false;
            a = (t0 * s2 - s1 * t1) / det;
            b = (s0 * t1 - s1 * t0) / det;
            return std::isfinite(a) && std::isfinite(b);
        }

        std::string pct(double predicted, double measured) {
            std::ostringstream o;
            o << std::showpos << std::fixed << std::setprecision(0) << 100.0 * (predicted - measured) / measured << "%";
            return o.str();
        }

        struct Settings {
            bool quick = false;
            int max_qubits = 24;
            bool gpu = true;
            bool rewriter = true;
            bool dry_run = false;
            std::string output;
        };

        class Calibration {
        public:
            explicit Calibration(const Settings& s) : s_(s), target_(s.quick ? 0.12 : 0.35), reps_(s.quick ? 1 : 3) {}

            Profile run() {
                const auto start = Clock::now();
                machine_ = this_machine(false);
                limit_qubits();
                std::cout << "qcanopy calibrate" << (s_.quick ? " --quick" : "") << ": " << machine_.cpu << ", "
                          << machine_.logical_cpus << " hardware threads";
                if (machine_.available_threads < machine_.logical_cpus)
                    std::cout << " (" << machine_.available_threads << " available to this process)";
                std::cout << ", states up to " << max_q_ << " qubits\n";

                measure_gpu_fixed();   // first: only the first CUDA calls pay the probe and start-up
                measure_cpu();
                measure_threads();
                measure_gpu();
                measure_rewriter();
                validate();
                summarize();

                Profile p;
                p.model = m_;
                p.machine = machine_;
                p.version = QCANOPY_VERSION;
                p.quick = s_.quick;
                p.validation = validation_;
                std::cout << "Done in " << format_seconds(since(start)) << ".\n";
                return p;
            }

        private:
            const Settings s_;
            const double target_;   // seconds per timed run
            const int reps_;
            CostModel m_;            // starts built in; each step overwrites what it measures
            MachineInfo machine_;
            int max_q_ = 20;
            bool gpu_ = false;       // a GPU is present and measured
            std::map<int, double> serial_;   // one-thread seconds per gate per amplitude, by qubits
            std::vector<Validation> validation_;

            // Largest state that fits: the input, its working copy and slack for a third.
            void limit_qubits() {
                max_q_ = std::min(s_.max_qubits, kMaxQubits);
                if (const auto avail = available_memory())
                    while (max_q_ > 4 && 3 * state_bytes(max_q_) > *avail) --max_q_;
            }

            // Seconds for one run of `c` on one Haar-random state.
            double time_run(const Simulator& sim, const Circuit& c, int reps) {
                const StateVector in = haar_random_state(c.n, 1);
                return median_time(reps, [&] { (void)sim.execute(c, in); });
            }

            void measure_gpu_fixed() {
                if (!s_.gpu || !Simulator::built_with_cuda()) {
                    std::cout << "GPU: " << (s_.gpu ? "this build has no CUDA support" : "skipped (--no-gpu)")
                              << "; built-in constants kept\n";
                    return;
                }
                auto t0 = Clock::now();
                const bool present = Simulator::gpu_available();
                m_.gpu_probe = std::max(1e-4, since(t0));
                if (!present) {
                    std::cout << "GPU: none detected (probe " << format_seconds(m_.gpu_probe) << ")\n";
                    return;
                }
                const Simulator gpu(true, 1);
                const Circuit tiny = random_circuit(4, 16, 1);
                const StateVector in = haar_random_state(4, 1);
                t0 = Clock::now();
                (void)gpu.execute(tiny, in);
                const double first = since(t0);
                const double steady = median_time(5, [&] { (void)gpu.execute(tiny, in); });
                m_.gpu_startup = std::max(1e-3, first - steady);
                machine_.gpu = Simulator::gpu_name();
                gpu_ = true;
                std::cout << "GPU: " << machine_.gpu << ", probe " << format_seconds(m_.gpu_probe) << ", start-up "
                          << format_seconds(m_.gpu_startup) << "\n";
            }

            void measure_cpu() {
                const Simulator one(false, 1);
                std::vector<int> sizes = s_.quick ? std::vector<int>{10, 14, 18} : std::vector<int>{10, 12, 14, 16, 18, 20, 22, 24};
                std::vector<double> fit;
                std::cout << "CPU, 1 thread:";
                for (const int n : sizes) {
                    if (n > max_q_) continue;
                    const std::size_t g = gates_for(target_, m_.cpu_per_gate_amp * std::ldexp(1.0, n), 64, 50000);
                    const double t = time_run(one, random_circuit(n, g, 100 + n), n >= 22 ? 1 : reps_);
                    serial_[n] = t / (static_cast<double>(g) * std::ldexp(1.0, n));
                    if (n >= 12) fit.push_back(serial_[n]);
                    std::cout << " " << n << "q " << std::fixed << std::setprecision(2) << serial_[n] * 1e9 << " ns"
                              << std::defaultfloat;
                }
                if (fit.empty())
                    for (const auto& [n, c] : serial_) fit.push_back(c);
                if (!fit.empty()) m_.cpu_per_gate_amp = median(fit);
                std::cout << " per gate per amplitude -> " << std::fixed << std::setprecision(2)
                          << m_.cpu_per_gate_amp * 1e9 << " ns\n" << std::defaultfloat;
            }

            // One-thread seconds for g gates on n qubits (measured value, else the fit).
            double serial_seconds(int n, std::size_t g) const {
                const auto it = serial_.find(n);
                return (it != serial_.end() ? it->second : m_.cpu_per_gate_amp) * static_cast<double>(g) * std::ldexp(1.0, n);
            }

            void measure_threads() {
                // Only the threads this process may use (OMP_NUM_THREADS, the affinity mask, a
                // cgroup CPU quota): in a batch slot or container, timing every hardware thread
                // would oversubscribe the CPUs granted and calibrate for a machine it can't use.
                const int logical = std::max(1, machine_.available_threads);
                const int cores = std::clamp(machine_.default_threads, 1, logical);
                if (!Simulator::built_with_openmp() || logical < 2 || max_q_ < 14) {
                    std::cout << "CPU threads: "
                              << (!Simulator::built_with_openmp() ? "this build has no OpenMP" :
                                  logical < 2 ? "one thread available" : "states too small to time")
                              << "; single-threaded\n";
                    m_.threads = 1;
                    return;
                }
                std::set<int> cand{2, cores, logical};
                if (!s_.quick) {
                    cand.insert(4);
                    cand.insert(std::max(2, cores / 2));
                    cand.insert(std::min(logical, cores + cores / 2));
                }
                std::vector<int> counts;
                for (const int t : cand) if (t >= 2 && t <= logical) counts.push_back(t);

                // Sizes: one inside the last-level cache, one well outside it (if allowed).
                if (machine_.l3_bytes) m_.cpu_cache_qubits = static_cast<int>(std::floor(std::log2(machine_.l3_bytes / 16.0)));
                std::vector<int> sizes{std::min(16, max_q_)};
                const int big = std::min(max_q_, m_.cpu_cache_qubits + 3);
                if (big > sizes[0] + 1 && big > m_.cpu_cache_qubits) sizes.push_back(big);

                std::map<int, std::map<int, double>> speedup;   // [threads][qubits]
                for (const int n : sizes) {
                    const std::size_t g = gates_for(target_, m_.cpu_per_gate_amp * std::ldexp(1.0, n), 64, 50000);
                    const Circuit c = random_circuit(n, g, 200 + n);
                    const double t1 = time_run(Simulator(false, 1), c, n >= 22 ? 1 : reps_);
                    for (const int t : counts) {
                        const Simulator sim(false, t, 1);
                        (void)sim.execute(random_circuit(14, 64, 1), haar_random_state(14, 2));   // start the team
                        speedup[t][n] = t1 / time_run(sim, c, n >= 22 ? 1 : reps_);
                    }
                }
                // Best: highest geometric-mean speed-up; within 3%, fewer threads.
                int best = 1;
                double best_score = 1.0;
                std::cout << "CPU threads:";
                for (const int t : counts) {
                    double logsum = 0;
                    for (const int n : sizes) logsum += std::log(speedup[t][n]);
                    const double score = std::exp(logsum / static_cast<double>(sizes.size()));
                    std::cout << " " << t << ":";
                    for (const int n : sizes) std::cout << " " << std::fixed << std::setprecision(2) << speedup[t][n] << "x";
                    std::cout << (t == counts.back() ? "" : ",") << std::defaultfloat;
                    if (score > best_score * 1.03) { best = t; best_score = score; }
                }
                std::cout << " (speed-up at " << sizes[0] << (sizes.size() > 1 ? " / " + std::to_string(sizes[1]) : "")
                          << " qubits)\n";
                if (best_score < 1.1) {
                    m_.threads = 1;
                    std::cout << "  -> threads do not pay off here: single-threaded\n";
                    return;
                }
                m_.threads = best;
                m_.cpu_max_speedup = speedup[best][sizes[0]];
                m_.cpu_max_speedup_large = sizes.size() > 1 ? speedup[best][sizes[1]]
                                                            : m_.cpu_max_speedup * (2.5 / 3.3);   // built-in ratio
                if (speedup.count(2)) m_.cpu_thread_gain = std::clamp(speedup[2][sizes[0]] - 1.0, 0.05, 1.0);

                // Split size: smallest n from which splitting each gate wins by 10% at every size.
                const std::vector<int> small = s_.quick ? std::vector<int>{12, 14} : std::vector<int>{10, 11, 12, 13, 14, 15, 16};
                const Simulator split(false, best, 1), one(false, 1);
                int from = 0;
                std::cout << "  split each gate from:";
                for (const int n : small) {
                    if (n > max_q_) continue;
                    const std::size_t g = gates_for(target_ / 3, m_.cpu_per_gate_amp * std::ldexp(1.0, n), 64, 50000);
                    const Circuit c = random_circuit(n, g, 300 + n);
                    const double s = time_run(one, c, reps_) / time_run(split, c, reps_);
                    std::cout << " " << n << "q " << std::fixed << std::setprecision(2) << s << "x" << std::defaultfloat;
                    if (s >= 1.1) { if (!from) from = n; }
                    else from = 0;
                }
                if (from) m_.split_min_qubits = from;
                else if (!small.empty() && small.back() <= max_q_) m_.split_min_qubits = small.back() + 1;
                std::cout << " -> " << m_.split_min_qubits << " qubits\n  -> " << best << " threads by default, "
                          << std::fixed << std::setprecision(1) << m_.cpu_max_speedup << "x up to "
                          << m_.cpu_cache_qubits << " qubits, " << m_.cpu_max_speedup_large << "x above"
                          << (sizes.size() > 1 ? "" : " (estimated)") << "\n" << std::defaultfloat;
            }

            void measure_gpu() {
                if (!gpu_) return;
                const Simulator gpu(true, 1);
                const std::size_t free = Simulator::gpu_free_memory();
                std::vector<int> sizes = s_.quick ? std::vector<int>{10, 18, 22} : std::vector<int>{10, 14, 18, 20, 22, 24};
                std::vector<double> x, slope, intercept;
                std::cout << "GPU:";
                for (const int n : sizes) {
                    if (n > max_q_ || state_bytes(n) > free / 10 * 8) continue;
                    const double per_gate = m_.gpu_per_gate + std::ldexp(1.0, n) * m_.gpu_per_gate_amp;
                    const std::size_t g1 = gates_for(target_ / 3, per_gate, 200, 200000), g2 = 3 * g1;
                    const Circuit c2 = random_circuit(n, g2, 400 + n);
                    Circuit c1(n);
                    c1.gates.assign(c2.gates.begin(), c2.gates.begin() + static_cast<std::ptrdiff_t>(g1));
                    (void)time_run(gpu, c1, 1);   // warm up this size
                    const double t1 = time_run(gpu, c1, reps_), t2 = time_run(gpu, c2, reps_);
                    const double s = (t2 - t1) / static_cast<double>(g2 - g1);
                    if (!(s > 0)) continue;
                    x.push_back(std::ldexp(1.0, n));
                    slope.push_back(s);
                    intercept.push_back(std::max(0.0, t1 - s * static_cast<double>(g1)));
                    std::cout << " " << n << "q " << format_seconds(s) << "/gate";
                }
                double a = 0, b = 0;
                if (x.size() >= 2 && fit_line(x, slope, a, b)) {
                    m_.gpu_per_gate = std::max(a, 1e-8);
                    m_.gpu_per_gate_amp = std::max(b, 1e-14);
                }
                std::vector<double> small_intercepts;
                for (std::size_t i = 0; i < x.size(); ++i) if (x[i] <= std::ldexp(1.0, 18)) small_intercepts.push_back(intercept[i]);
                if (!small_intercepts.empty()) m_.gpu_per_check = std::max(1e-5, median(small_intercepts));
                std::cout << "\n  -> " << format_seconds(m_.gpu_per_gate) << " per gate + " << std::setprecision(3)
                          << m_.gpu_per_gate_amp * 1e12 << " ps per gate per amplitude, " << format_seconds(m_.gpu_per_check)
                          << " per call\n" << std::defaultfloat;
            }

            void measure_rewriter() {
                if (!s_.rewriter) {
                    std::cout << "Rewriter: skipped (--no-rewriter); built-in constants kept\n";
                    return;
                }
                const RewriterConfig cfg = default_rewriter_config();
                std::vector<std::size_t> sizes = s_.quick ? std::vector<std::size_t>{2000, 20000}
                                                          : std::vector<std::size_t>{2000, 20000, 100000};
                std::vector<double> x, y;
                std::cout << "Rewriter (" << rewriter_mode_name(cfg.mode) << "):";
                for (const std::size_t total : sizes) {
                    const Circuit a = random_circuit(12, total / 2, 500 + total), b = random_circuit(12, total / 2, 501 + total);
                    try {
                        const auto t0 = Clock::now();
                        (void)prove_pair(a, b, cfg);
                        const double t = since(t0);
                        x.push_back(static_cast<double>(total));
                        y.push_back(t);
                        std::cout << " " << total << " gates " << format_seconds(t);
                    } catch (const RewriterError& e) {
                        std::cout << " not available (" << e.what() << "); built-in constants kept\n";
                        return;
                    }
                }
                double a = 0, b = 0;
                if (x.size() >= 2 && fit_line(x, y, a, b)) {
                    m_.rewriter_start = std::max(a, 0.01);
                    m_.rewriter_per_gate = std::max(b, 1e-8);
                }
                std::cout << "\n  -> " << format_seconds(m_.rewriter_start) << " to start + "
                          << format_seconds(m_.rewriter_per_gate * 1000) << " per 1,000 gates\n";
            }

            void check_one(const std::string& what, double predicted, double measured) {
                validation_.push_back({what, predicted, measured});
                std::cout << "  " << what << ": predicted " << format_seconds(predicted) << ", measured "
                          << format_seconds(measured) << " (" << pct(predicted, measured) << ")\n";
            }

            // Held-out runs: sizes and gate counts not used in the fit.
            void validate() {
                std::cout << "Check against new runs:\n";
                const int threads = choose_threads(0, m_);
                for (const int n : {15, 19}) {
                    if (n > max_q_) continue;
                    const std::size_t g = gates_for(target_, m_.cpu_per_gate_amp * std::ldexp(1.0, n), 64, 30000) + 37;
                    const Circuit c = random_circuit(n, g, 600 + n);
                    const Simulator sim(false, threads, m_.split_min_qubits);
                    check_one("CPU, " + std::to_string(n) + " qubits, " + std::to_string(g) + " gates, " +
                                  std::to_string(sim.threads_used(n, g, 1)) + " threads",
                              predict_seconds(m_, n, g, 1, false, threads), time_run(sim, c, reps_));
                }
                if (gpu_) {
                    const Simulator gpu(true, 1);
                    for (const int n : {17, 21}) {
                        if (n > max_q_ || state_bytes(n) > Simulator::gpu_free_memory() / 10 * 8) continue;
                        const std::size_t g = 3001;
                        const Circuit c = random_circuit(n, g, 700 + n);
                        check_one("GPU, " + std::to_string(n) + " qubits, " + std::to_string(g) + " gates",
                                  predict_seconds(m_, n, g, 1, true) - m_.gpu_startup, time_run(gpu, c, reps_));
                    }
                }
            }

            // What the model implies for pairs of 1,000-gate circuits with the default options.
            void summarize() {
                CheckOptions o;
                o.model = m_;
                int gpu_from = 0, rewrite_cpu = 0, rewrite_gpu = 0, choi_to = 0;
                for (int n = 2; n <= 30; ++n) {
                    const CheckPlan cpu = plan_check(n, 1000, 1000, o, false);
                    if (cpu.choi) choi_to = n;
                    if (cpu.rewrite && !rewrite_cpu) rewrite_cpu = n;
                    if (gpu_) {
                        const CheckPlan g = plan_check(n, 1000, 1000, o, true);
                        if (g.gpu && !gpu_from) gpu_from = n;
                        if (g.rewrite && !rewrite_gpu) rewrite_gpu = n;
                    }
                }
                std::cout << "What this means for check on two 1,000-gate circuits:\n"
                          << "  CPU threads: " << choose_threads(0, m_) << "\n"
                          << "  Choi check: up to " << choi_to << " qubits\n";
                if (gpu_) std::cout << "  GPU: from " << gpu_from << " qubits\n";
                std::cout << "  Rewriter: from " << rewrite_cpu << " qubits on the CPU";
                if (gpu_) std::cout << ", " << rewrite_gpu << " on the GPU";
                std::cout << "\n";
            }
        };
    } // namespace

    int calibrate_main(int argc, const char* const* argv) {
        return guarded("calibrate", [&] {
            const Args args(argc, argv, {"--quick", "--no-gpu", "--no-rewriter", "--dry-run"}, {"--max-qubits", "--output"});
            if (args.help()) { std::cout << help; return kExitOk; }
            args.expect_positional(0, 0, "no file arguments");
            Settings s;
            s.quick = args.has("--quick");
            s.gpu = !args.has("--no-gpu");
            s.rewriter = !args.has("--no-rewriter");
            s.dry_run = args.has("--dry-run");
            if (auto v = args.get("--max-qubits")) {
                const uint64_t q = parse_uint("--max-qubits", *v);
                if (q < 8 || q > static_cast<uint64_t>(kMaxQubits))
                    throw UsageError("--max-qubits must be between 8 and " + std::to_string(kMaxQubits));
                s.max_qubits = static_cast<int>(q);
            } else if (s.quick) {
                s.max_qubits = 22;
            }
            s.output = args.get("--output").value_or(default_profile_path());
            if (args.has("--output") && s.dry_run) throw UsageError("--output and --dry-run cannot be combined");
            if (!s.dry_run && s.output.empty())
                throw UsageError("no place to save the profile (set QCANOPY_PROFILE or use --output FILE)");

            const Profile profile = Calibration(s).run();
            if (s.dry_run) {
                std::cout << "Not saved (--dry-run).\n";
                return kExitOk;
            }
            namespace fs = std::filesystem;
            const fs::path out(s.output);
            if (out.has_parent_path()) fs::create_directories(out.parent_path());
            std::ofstream f(out, std::ios::binary);
            write_profile(f, profile);
            f.close();
            if (!f) throw std::runtime_error("cannot write " + s.output);
            std::cout << "Saved to " << s.output << "; check and sim use it from now on (--no-profile to ignore it).\n";
            return kExitOk;
        });
    }

} // namespace qcanopy::cli
