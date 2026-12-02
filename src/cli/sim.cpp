// `qcanopy sim`: run a circuit on one input state (sim.hpp) and print the output amplitudes.

#include "commands.hpp"
#include "common.hpp"
#include "rewriter.hpp"

#include "qcanopy/sim.hpp"
#include "qcanopy/stimulus.hpp"

#include <algorithm>
#include <cmath>
#include <chrono>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

namespace qcanopy::cli {

    namespace {
        const char* const help =
            "qcanopy sim FILE [options]\n"
            "Simulate a circuit (OpenQASM 3.0 or 2.0, or JSON IR v1 if *.json) and print its output state.\n"
            "\n"
            "  --input SPEC   Input state (default zero):\n"
            "                   zero           |0...0>\n"
            "                   basis:INDEX    basis state |INDEX> (qubit k = bit k)\n"
            "                   haar:SEED      Haar-random state\n"
            "                   product:SEED   random product state\n"
            "  --top K        Show the K most likely basis states (default 16).\n"
            "  --all          Show every basis state with nonzero probability.\n"
            "  --device DEV   auto (default; the GPU if one is detected and the circuit is large\n"
            "                 enough to gain from it), gpu (fail if none), or cpu.\n"
            "  --threads N    CPU simulator threads: auto (default) or a number; 1 turns\n"
            "                 multithreading off. Only states of 14+ qubits are split.\n"
            "  --profile FILE Cost model from this calibration profile (default: the one\n"
            "                 'qcanopy calibrate' saved, if any).\n"
            "  --no-profile   Use the built-in cost model.\n"
            "  --reuse-prefix Enable single-circuit local-prefix state reuse (zero input only).\n"
            "  --reuse-mode M balanced (default): cache A inside A+r_i; local: no shared seeds.\n"
            "  --reuse-force  Bypass the planner's cost gate (diagnostic).\n"
            "  --reuse-no-cache  Execute the same plan without cached states (diagnostic).\n"
            "  --reuse-search auto (default), always or never: semantic-rule search policy.\n"
            "  --reuse-classes FILE  Optional exact-unitary class catalog.\n"
            "  --overlap      Allow bounded overlap matching in the single-circuit planner.\n"
            "  --json         Print the shown amplitudes as one JSON object.\n"
            "  --help         Show this help.\n"
            "\n"
            "Basis states are written |q[n-1] ... q[0]>. Probabilities below 1e-12 are hidden.\n"
            "The state vector needs 2^n x 16 bytes (n = 30 -> 16 GiB).\n";

        constexpr double kShowThreshold = 1e-12;

        StateVector input_state(int n, const std::string& spec) {
            if (spec == "zero") return StateVector(n);
            const auto colon = spec.find(':');
            const std::string kind = spec.substr(0, colon);
            if (colon == std::string::npos) throw UsageError("--input expects zero, basis:INDEX, haar:SEED or product:SEED");
            const uint64_t value = parse_uint("--input " + kind, spec.substr(colon + 1));
            if (kind == "basis") {
                if (n < 64 && value >> n) throw UsageError("--input basis index " + std::to_string(value) + " needs more than " + std::to_string(n) + " qubits");
                return basis_state(n, value);
            }
            if (kind == "haar") return haar_random_state(n, value);
            if (kind == "product") return random_product_state(n, value);
            throw UsageError("--input expects zero, basis:INDEX, haar:SEED or product:SEED");
        }

        std::string bits(uint64_t index, int n) {
            std::string s(static_cast<std::size_t>(n), '0');
            for (int q = 0; q < n; ++q) if ((index >> q) & 1) s[static_cast<std::size_t>(n - 1 - q)] = '1';
            return s;
        }
    } // namespace

    int sim_main(int argc, const char* const* argv) {
        return guarded("sim", [&] {
            using Clock=std::chrono::steady_clock;
            auto seconds=[](Clock::time_point t){return std::chrono::duration<double>(Clock::now()-t).count();};
            const auto start=Clock::now();
            const Args args(argc, argv, {"--all", "--json", "--no-profile", "--reuse-prefix", "--reuse-force", "--reuse-no-cache", "--overlap"},
                            {"--input", "--top", "--device", "--threads", "--profile", "--reuse-mode", "--reuse-search", "--reuse-classes"});
            if (args.help()) { std::cout << help; return kExitOk; }
            args.expect_positional(1, 1, "one circuit file");
            if (args.has("--all") && args.has("--top")) throw UsageError("--all and --top cannot be combined");
            const std::size_t top = args.has("--all") ? SIZE_MAX
                : static_cast<std::size_t>(parse_uint("--top", args.get("--top").value_or("16")));
            const std::string spec = args.get("--input").value_or("zero");
            const bool reuse_requested=args.has("--reuse-prefix");
            RewriterConfig reuse_config=default_rewriter_config();
            reuse_config.reuse_strategy=args.get("--reuse-mode").value_or("balanced");
            reuse_config.reuse_semantic=args.get("--reuse-search").value_or("auto");
            reuse_config.force_reuse=args.has("--reuse-force");
            reuse_config.overlap=args.has("--overlap");
            reuse_config.classes=args.get("--reuse-classes").value_or("");
            if (reuse_config.reuse_strategy!="balanced" && reuse_config.reuse_strategy!="local") throw UsageError("--reuse-mode expects balanced or local");
            if (reuse_config.reuse_semantic!="auto" && reuse_config.reuse_semantic!="always" && reuse_config.reuse_semantic!="never")
                throw UsageError("--reuse-search expects auto, always or never");
            if (!reuse_requested && (args.has("--reuse-mode") || args.has("--reuse-search") || args.has("--reuse-classes") || args.has("--reuse-force") || args.has("--reuse-no-cache") || args.has("--overlap")))
                throw UsageError("reuse options require --reuse-prefix");
            if (reuse_requested && spec!="zero") throw UsageError("--reuse-prefix requires --input zero");
            const Device device = parse_device("--device", args.get("--device").value_or("auto"));
            const int threads_opt = parse_threads("--threads", args.get("--threads").value_or("auto"));
            if (args.has("--profile") && args.has("--no-profile"))
                throw UsageError("--profile and --no-profile cannot be combined");
            const LoadedModel lm = load_cost_model(args.get("--profile").value_or(""), !args.has("--no-profile"));
            if (!lm.warning.empty()) std::cerr << "qcanopy sim: warning: " << lm.warning << "\n";
            const CostModel& model = lm.model;
            const int threads = choose_threads(threads_opt, model);

            const std::string& file = args.positional()[0];
            const Circuit c = load_circuit(file);
            // Probe for a GPU only if it could pay for itself, and fail fast without the memory.
            const bool probe = device == Device::Gpu ||
                               (device == Device::Auto &&
                                gpu_worth_probing(model, predict_seconds(model, c.n, c.size(), 1, false, threads),
                                                  predict_seconds(model, c.n, c.size(), 1, true)));
            const bool gpu_present = allow_gpu(device) && probe && Simulator::gpu_available();
            require_memory(state_bytes(c.n)*(reuse_requested?2:1) + static_cast<std::uint64_t>(c.size()) * sizeof(Gate),
                           "a state of 2^" + std::to_string(c.n) + " amplitudes");
            const Simulator simulator(choose_gpu(model, device, gpu_present, c.n, c.size(), 1, threads), threads,
                                      model.split_min_qubits);
            PrefixReuseStats reuse_stats;
            std::string reuse_status=reuse_requested?"direct":"disabled",reuse_error;
            std::size_t reuse_blocks=0;
            bool semantic_search=false;
            double planning_seconds=0,execution_seconds=0;
            const StateVector out = [&]() {
                if (reuse_requested) {
                    try {
                        auto t=Clock::now();
                        const auto plan=prepare_prefix_reuse(c,reuse_config);
                        planning_seconds=seconds(t);reuse_blocks=plan.blocks.size();
                        semantic_search=plan.semantic_search;
                        t=Clock::now();auto result=execute_prefix_plan(c,plan,simulator,!args.has("--reuse-no-cache"));
                        execution_seconds=seconds(t);reuse_stats=result.stats;
                        reuse_status=plan.direct?"direct":(plan.blocks.empty()?"swap_only":"prefix");
                        return std::move(result.state);
                    } catch (const std::exception& e) {
                        reuse_status="failed";reuse_error=e.what();
                        std::cerr<<"qcanopy sim: prefix reuse failed; simulating original circuit: "<<e.what()<<"\n";
                    }
                }
                const auto t=Clock::now();auto state=simulator.execute(c,input_state(c.n,spec));
                execution_seconds=seconds(t);return state;
            }();
            const double pipeline_seconds=seconds(start);
            const int used = simulator.threads_used(c.n, c.size(), 1);
            const std::string dev = std::string(device_name(simulator.uses_gpu())) +
                                    (used > 1 ? ", " + std::to_string(used) + " threads" : "");

            // Nonzero entries, most likely first (ties by index).
            std::vector<uint64_t> shown;
            for (uint64_t i = 0; i < out.amplitudes.size(); ++i)
                if (std::norm(out.amplitudes[i]) > kShowThreshold) shown.push_back(i);
            const std::size_t nonzero = shown.size();
            std::stable_sort(shown.begin(), shown.end(), [&](uint64_t x, uint64_t y) {
                return std::norm(out.amplitudes[x]) > std::norm(out.amplitudes[y]);
            });
            if (shown.size() > top) shown.resize(top);

            if (args.has("--json")) {
                std::cout << std::setprecision(17) << "{\"file\":" << json_string(file) << ",\"qubits\":" << c.n
                          << ",\"gates\":" << c.size() << ",\"input\":" << json_string(spec)
                          << ",\"device\":\"" << device_name(simulator.uses_gpu()) << "\""
                          << ",\"threads\":" << used
                          << ",\"cost_model\":\"" << (lm.calibrated ? "calibrated" : "built-in") << "\""
                          << ",\"pipeline_seconds\":"<<pipeline_seconds<<",\"planning_seconds\":"<<planning_seconds
                          << ",\"execution_seconds\":"<<execution_seconds
                          << ",\"reuse\":{\"status\":"<<json_string(reuse_status)<<",\"strategy\":"<<json_string(reuse_config.reuse_strategy)
                          << ",\"error\":"<<json_string(reuse_error)<<",\"blocks\":"<<reuse_blocks
                          << ",\"semantic_search\":"<<(semantic_search?"true":"false")
                          << ",\"cache_enabled\":"<<(args.has("--reuse-no-cache")?"false":"true")
                          << ",\"seed_computations\":"<<reuse_stats.seed_computations<<",\"seed_cache_hits\":"<<reuse_stats.seed_cache_hits
                          << ",\"full_cache_hits\":"<<reuse_stats.full_cache_hits
                          << ",\"local_gate_applications\":"<<reuse_stats.local_gate_applications
                          << ",\"reused_gate_applications\":"<<reuse_stats.reused_gate_applications<<"}"
                          << ",\"nonzero\":" << nonzero << ",\"amplitudes\":[";
                for (std::size_t k = 0; k < shown.size(); ++k) {
                    const uint64_t i = shown[k];
                    const cplx a = out.amplitudes[i];
                    std::cout << (k ? "," : "") << "{\"index\":" << i << ",\"bits\":\"" << bits(i, c.n)
                              << "\",\"re\":" << a.real() << ",\"im\":" << a.imag() << ",\"p\":" << std::norm(a) << "}";
                }
                std::cout << "]}\n";
                return kExitOk;
            }

            std::cout << c.n << " qubits, " << c.size() << " gates, input " << spec << ", " << dev << "\n"
                      << std::fixed;
            if (reuse_requested) std::cout<<"  prefix reuse: "<<reuse_status<<", seed cache hits "<<reuse_stats.seed_cache_hits
                                          <<", full block hits "<<reuse_stats.full_cache_hits<<"\n";
            for (const uint64_t i : shown) {
                const cplx a = out.amplitudes[i];
                std::cout << "  |" << bits(i, c.n) << ">  " << std::showpos << std::setprecision(6) << a.real() << ' '
                          << a.imag() << "i" << std::noshowpos << "   p=" << std::norm(a) << "\n";
            }
            std::cout << std::defaultfloat;
            if (shown.size() < nonzero)
                std::cout << "  ... " << nonzero - shown.size() << " more (use --top K or --all)\n";
            std::cout << "(" << nonzero << " of " << out.amplitudes.size() << " basis states have p > 1e-12)\n";
            return kExitOk;
        });
    }

} // namespace qcanopy::cli
