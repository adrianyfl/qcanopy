#include "rewriter.hpp"

#include "common.hpp"              // Args, UsageError, parse_uint

#include "json.hpp"                // src/generator: private strict JSON reader
#include "qcanopy/dataset_io.hpp"  // write_ir

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>
#include <functional>
#include <filesystem>
#include <fstream>
#include <queue>
#include <sstream>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#ifndef _WIN32
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>
extern char** environ;
#endif

#ifndef QCANOPY_REWRITER_DIR
#define QCANOPY_REWRITER_DIR "rewriting"
#endif
#ifndef QCANOPY_PYTHON_DEFAULT
#define QCANOPY_PYTHON_DEFAULT "python3"
#endif

namespace qcanopy::cli {

    namespace fs = std::filesystem;
    namespace json = testgen::json;

    namespace {
        // IR gate kind for a prover op name; U1Q/U2Q have no name and are never returned.
        GateKind kind_for(const std::string& op) {
            for (int i = 0; i < static_cast<int>(GateKind::Count_); ++i) {
                const auto k = static_cast<GateKind>(i);
                if (!info(k).name.empty() && info(k).name == op) return k;
            }
            throw RewriterError("residual gate '" + op + "' has no IR equivalent");
        }

        // A qdag/1 residual as an IR circuit, in a topological order of its per-wire edges
        // (ties broken by node order, so an already ordered DAG is kept as is).
        Circuit residual_to_circuit(const json::Value& dag, int n, std::vector<std::string>* ordered_ids = nullptr) {
            if (dag.field("num_qubits").integer(kMaxQubits) != n)
                throw RewriterError("residual has a different qubit count");
            const auto& nodes = dag.field("nodes").items();
            std::vector<Gate> gates;
            std::unordered_map<std::string, std::size_t> index;   // node id -> position in gates
            gates.reserve(nodes.size());
            index.reserve(nodes.size());
            for (const auto& node : nodes) {
                const std::string& op = node.field("op").str();
                const bool matrix = op == "unitary_1q" || op == "unitary_2q";
                const GateKind kind = matrix ? (op == "unitary_1q" ? GateKind::U1Q : GateKind::U2Q) : kind_for(op);
                const auto& gi = info(kind);
                const auto& qs = node.field("qubits").items();
                const auto& ps = node.field("params").items();
                const std::size_t expected_params = matrix ? (gi.nq == 1 ? 8 : 32) : gi.nparams;
                if (qs.size() != gi.nq || ps.size() != expected_params)
                    throw RewriterError("residual gate '" + op + "' has the wrong arity");
                std::array<uint8_t, 2> q{};
                std::array<double, 3> p{};
                for (std::size_t i = 0; i < qs.size(); ++i) q[i] = static_cast<uint8_t>(qs[i].integer(n - 1));
                for (std::size_t i = 0; i < ps.size(); ++i) {
                    if (ps[i].type != json::Value::Number)
                        throw RewriterError("residual gate '" + op + "' has a symbolic parameter");
                    if (!std::isfinite(ps[i].real())) throw RewriterError("residual parameter is not finite");
                    if (!matrix) p[i] = ps[i].real();
                }
                if (!index.emplace(node.field("id").str(), gates.size()).second)
                    throw RewriterError("residual has two gates with id '" + node.field("id").str() + "'");
                if (matrix) {
                    std::array<cplx, 16> values{};
                    for (std::size_t i = 0; i < ps.size()/2; ++i) values[i] = {ps[2*i].real(), ps[2*i+1].real()};
                    if (gi.nq == 1) {
                        std::array<cplx, 4> one{};
                        std::copy_n(values.begin(), 4, one.begin());
                        gates.push_back(make_unitary_1q(q[0], one));
                    } else gates.push_back(make_unitary_2q(q[0], q[1], values));
                } else gates.push_back(gi.nq == 1 ? make_gate(kind, q[0], p) : make_gate(kind, q[0], q[1]));
            }

            // A hash lookup: a linear scan here made residuals of 10^5 gates take minutes.
            auto index_of = [&](const std::string& id) {
                const auto it = index.find(id);
                if (it == index.end()) throw RewriterError("residual edge names unknown gate '" + id + "'");
                return it->second;
            };
            std::vector<std::vector<std::size_t>> succ(gates.size());
            std::vector<std::size_t> indegree(gates.size(), 0);
            for (const auto& e : dag.field("edges").items()) {
                const std::size_t s = index_of(e.field("source").str()), t = index_of(e.field("target").str());
                succ[s].push_back(t);
                ++indegree[t];
            }
            std::priority_queue<std::size_t, std::vector<std::size_t>, std::greater<>> ready;
            for (std::size_t i = 0; i < gates.size(); ++i) if (!indegree[i]) ready.push(i);
            Circuit c(n);
            while (!ready.empty()) {
                const std::size_t i = ready.top();
                ready.pop();
                c.add(gates[i]);
                if (ordered_ids) ordered_ids->push_back(nodes[i].field("id").str());
                for (const std::size_t t : succ[i]) if (!--indegree[t]) ready.push(t);
            }
            if (c.size() != gates.size()) throw RewriterError("residual DAG has a cycle");
            return c;
        }

        std::string read_file(const fs::path& p) {
            std::ifstream in(p, std::ios::binary);
            std::ostringstream s;
            s << in.rdbuf();
            return s.str();
        }

        // Last non-empty line of the child's stderr, which is where run.py puts "error: ...".
        std::string last_line(const std::string& text) {
            std::size_t end = text.find_last_not_of(" \t\r\n");
            if (end == std::string::npos) return "";
            const std::size_t start = text.find_last_of('\n', end);
            return text.substr(start == std::string::npos ? 0 : start + 1, end - (start == std::string::npos ? 0 : start + 1) + 1);
        }

#ifndef _WIN32
        struct TempDir {
            fs::path path;
            TempDir() {
                std::string tmpl = (fs::temp_directory_path() / "qcanopy-check-XXXXXX").string();
                if (!mkdtemp(tmpl.data())) throw RewriterError(std::string("cannot create temp dir: ") + std::strerror(errno));
                path = tmpl;
            }
            ~TempDir() { std::error_code ec; fs::remove_all(path, ec); }
            TempDir(const TempDir&) = delete;
            TempDir& operator=(const TempDir&) = delete;
        };

        // Runs args (no shell) with stdout discarded and stderr sent to err_file; returns the
        // exit status. Throws RewriterError if the program cannot be started or is killed.
        int spawn_and_wait(const std::vector<std::string>& args, const fs::path& err_file) {
            posix_spawn_file_actions_t actions;
            posix_spawn_file_actions_init(&actions);
            const std::string err_path = err_file.string();
            posix_spawn_file_actions_addopen(&actions, 1, "/dev/null", O_WRONLY, 0);
            posix_spawn_file_actions_addopen(&actions, 2, err_path.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0600);

            std::vector<char*> argv;
            for (const auto& a : args) argv.push_back(const_cast<char*>(a.c_str()));
            argv.push_back(nullptr);

            pid_t pid = 0;
            const int rc = posix_spawnp(&pid, argv[0], &actions, nullptr, argv.data(), environ);
            posix_spawn_file_actions_destroy(&actions);
            if (rc != 0) throw RewriterError("cannot run " + args[0] + ": " + std::strerror(rc));

            int status = 0;
            while (waitpid(pid, &status, 0) < 0)
                if (errno != EINTR) throw RewriterError(std::string("waitpid failed: ") + std::strerror(errno));
            if (!WIFEXITED(status)) throw RewriterError("rewriter was killed by signal " + std::to_string(WTERMSIG(status)));
            return WEXITSTATUS(status);
        }
#endif
    } // namespace

    RewriterConfig default_rewriter_config() {
        RewriterConfig cfg;
        const char* py = std::getenv("QCANOPY_PYTHON");
        const char* dir = std::getenv("QCANOPY_REWRITER");
        cfg.python = py && *py ? py : QCANOPY_PYTHON_DEFAULT;
        cfg.dir = dir && *dir ? dir : QCANOPY_REWRITER_DIR;
        const char* region = std::getenv("QCANOPY_REGION_REWRITER");
        cfg.region_binary = region && *region ? region : QCANOPY_REGION_REWRITER_DEFAULT;
        return cfg;
    }

    const char* rewriter_mode_name(RewriterMode mode) {
        switch (mode) {
            case RewriterMode::Original: return "original";
            case RewriterMode::Guided: return "guided";
            case RewriterMode::Regions: break;
        }
        return "regions";
    }

    bool apply_rewriter_args(const Args& args, RewriterConfig& cfg) {
        const bool guided = args.has("--boundary-guided"), regions = args.has("--rewrite-regions");
        if (guided && regions) throw UsageError("select --boundary-guided or --rewrite-regions");
        if (auto v = args.get("--rewrite-mode")) {
            if (*v == "original") cfg.mode = RewriterMode::Original;
            else if (*v == "guided") cfg.mode = RewriterMode::Guided;
            else if (*v == "regions") cfg.mode = RewriterMode::Regions;
            else throw UsageError("--rewrite-mode expects original, guided or regions, got '" + *v + "'");
            if ((guided && cfg.mode != RewriterMode::Guided) || (regions && cfg.mode != RewriterMode::Regions))
                throw UsageError(std::string(guided ? "--boundary-guided" : "--rewrite-regions") +
                                 " contradicts --rewrite-mode " + *v);
        }
        if (guided) cfg.mode = RewriterMode::Guided;
        if (regions) cfg.mode = RewriterMode::Regions;
        if (auto v = args.get("--rewrite-threads")) {
            const auto n = parse_uint("--rewrite-threads", *v);
            if (n < 1 || n > 64) throw UsageError("--rewrite-threads must be between 1 and 64");
            if (cfg.mode != RewriterMode::Regions)
                throw UsageError("--rewrite-threads requires --rewrite-mode regions");
            cfg.region_threads = static_cast<int>(n);
        }
        cfg.overlap = args.has("--overlap");
        if (auto v = args.get("--rewrite-classes")) cfg.classes = *v;
        return cfg.overlap || guided || regions || !cfg.classes.empty();
    }

    PairProof parse_pair_proof(std::istream& in, int n, bool convert_residuals) {
        try {
            const json::Value root = json::Parser(in).parse();
            if (root.field("schema").str() != "qrewrite-pair/1")
                throw RewriterError("unexpected output schema " + root.field("schema").str());
            const json::Value& proof = root.field("proof");
            if (root.object.count("normalization")) {
                const auto& exact = root.field("normalization").field("exact");
                if (exact.type != json::Value::Boolean || exact.number == 0)
                    throw RewriterError("parameter-tolerant rewriting requires an error-budget-aware checker; checking original circuits instead");
            }
            const std::string& verdict = proof.field("verdict").str();
            if (verdict != "equivalent_up_to_global_phase" && verdict != "inconclusive")
                throw RewriterError("unexpected verdict " + verdict);

            const json::Value& cores = root.field("layout").field("cores_used");
            if (cores.type != json::Value::Boolean) throw RewriterError("layout.cores_used is not a boolean");

            PairProof out;
            out.proved = verdict == "equivalent_up_to_global_phase";
            out.cores_used = cores.number != 0;
            for (const auto& step : proof.field("proof").items()) out.step_kinds.push_back(step.field("kind").str());
            out.steps = out.step_kinds.size();
            out.residual_gates_left = proof.field("residual_left").field("nodes").items().size();
            out.residual_gates_right = proof.field("residual_right").field("nodes").items().size();
            if (out.proved && (out.residual_gates_left || out.residual_gates_right))
                throw RewriterError("proved verdict with a non-empty residual");
            if (convert_residuals) {
                const bool native = root.object.count("native_residuals") != 0;
                const auto& transport = native ? root.field("native_residuals") : proof;
                if (native && transport.field("schema").str() != "qnative-residuals/1")
                    throw RewriterError("unexpected native residual schema");
                out.left = residual_to_circuit(transport.field(native ? "left" : "residual_left"), n);
                out.right = residual_to_circuit(transport.field(native ? "right" : "residual_right"), n);
                validate(out.left); validate(out.right);
                if (out.proved && (out.left.size() || out.right.size()))
                    throw RewriterError("proved verdict with non-empty native residual");
            }
            return out;
        } catch (const RewriterError&) {
            throw;
        } catch (const std::exception& e) {
            throw RewriterError(std::string("unreadable rewriter output: ") + e.what());
        }
    }

    RewriterRun run_rewriter(const RewriterConfig& cfg, const std::string& command,
                             const std::vector<std::pair<std::string, const Circuit*>>& inputs) {
#ifdef _WIN32
        (void)cfg; (void)command; (void)inputs;
        throw RewriterError("running the rewriter is only implemented on POSIX systems");
#else
        const fs::path run_py = fs::path(cfg.dir) / "run.py";
        if (!fs::is_regular_file(run_py)) throw RewriterError("rewriter not found at " + run_py.string());

        TempDir tmp;
        std::vector<std::string> args{cfg.python, run_py.string(), command};
        for (std::size_t i = 0; i < inputs.size(); ++i) {
            const fs::path path = tmp.path / ("input" + std::to_string(i) + ".json");
            std::ofstream f(path);
            testgen::write_ir(f, *inputs[i].second);
            f.close();
            if (!f) throw RewriterError("cannot write " + path.string());
            args.push_back(inputs[i].first);
            args.push_back(path.string());
        }
        const fs::path out = tmp.path / "output.json", err = tmp.path / "stderr.txt";
        for (const char* a : {"--input-format", "qcanopy-ir", "-o"}) args.push_back(a);
        args.push_back(out.string());
        if (cfg.overlap) args.push_back("--enable-overlap");
        if (!cfg.classes.empty()) { args.push_back("--classes"); args.push_back(cfg.classes); }
        if (command == "pair") {
            args.push_back("--native-output");
            if (cfg.mode == RewriterMode::Guided) args.push_back("--boundary-guided");
            if (cfg.mode == RewriterMode::Regions) {
                args.insert(args.end(), {"--region-rewrite", "--region-threads", std::to_string(cfg.region_threads)});
                if (!cfg.region_binary.empty()) args.insert(args.end(), {"--region-binary", cfg.region_binary});
            }
        }
        if (command == "plan-reuse") {
            args.insert(args.end(), {"--reuse-strategy",cfg.reuse_strategy,"--semantic-policy",cfg.reuse_semantic});
            if (cfg.force_reuse) args.insert(args.end(), {"--execution-policy","always"});
        }

        // run.py: 0 completed/proved, 2 partial/inconclusive, 1 input/IO error.
        const int status = spawn_and_wait(args, err);
        if (status != 0 && status != 2) {
            const std::string why = last_line(read_file(err));
            throw RewriterError("rewriter exited with status " + std::to_string(status) + (why.empty() ? "" : ": " + why));
        }
        if (!fs::is_regular_file(out)) throw RewriterError("rewriter produced no output");
        return {status, read_file(out)};
#endif
    }

    PrefixReusePlan parse_prefix_reuse_plan(std::istream& in, int n) {
        try {
            const auto root=json::Parser(in).parse();
            if (root.field("schema").str()!="qreuse-plan/1" || root.field("task").str()!="single_circuit_simulation")
                throw RewriterError("expected a single-circuit reuse plan");
            PrefixReusePlan out;
            const auto& stats=root.field("statistics");
            if (stats.object.count("semantic_triggered")) {
                const auto& value=stats.field("semantic_triggered");
                if (value.type!=json::Value::Boolean) throw RewriterError("invalid semantic search flag");
                out.semantic_search=value.number!=0;
            }
            const auto execution=root.field("execution").str();
            if (execution=="direct") return out;
            if (execution!="prefix" && execution!="swap_only") throw RewriterError("unknown reuse execution mode");
            out.direct=false;
            const auto& prep=root.field("swap_removal");
            const auto& dag=prep.field("core_dag");
            std::vector<std::string> order;
            out.core=residual_to_circuit(dag,n,&order);
            out.core.global_phase=dag.field("global_phase").real();
            std::unordered_map<std::string,std::size_t> positions;
            for (std::size_t i=0;i<order.size();++i) positions.emplace(order[i],i);
            for (const auto& q:prep.field("output_wire_to_core").items()) out.output_to_core.push_back(q.integer(n-1));
            auto ids=[&](const json::Value& value) {
                std::vector<std::size_t> values;
                for (const auto& id:value.items()) {
                    const auto found=positions.find(id.str());
                    if (found==positions.end()) throw RewriterError("reuse block names an unknown core gate");
                    values.push_back(found->second);
                }
                return values;
            };
            for (const auto& item:root.field("blocks").items()) {
                PrefixBlock b;
                b.gates=ids(item.field("gate_ids"));b.key=item.field("cache_key").str();
                for (const auto& q:item.field("qubit_map").items()) b.wires.push_back(q.integer(n-1));
                if (item.object.count("reuse_prefix")) {
                    const auto& seed=item.field("reuse_prefix");
                    b.seed_gates=ids(seed.field("gate_ids"));b.seed_key=seed.field("cache_key").str();
                    std::vector<int> wires;
                    for (const auto& q:seed.field("qubit_map").items()) wires.push_back(q.integer(n-1));
                    if (wires!=b.wires) throw RewriterError("seed ports differ from execution block ports");
                }
                out.blocks.push_back(std::move(b));
            }
            return out;
        } catch (const RewriterError&) {throw;}
        catch (const std::exception& e) {throw RewriterError(std::string("unreadable reuse plan: ")+e.what());}
    }

    PrefixReusePlan prepare_prefix_reuse(const Circuit& circuit, const RewriterConfig& cfg) {
        const auto result=run_rewriter(cfg,"plan-reuse",{{"--dag",&circuit}});
        std::istringstream in(result.output);
        return parse_prefix_reuse_plan(in,circuit.n);
    }

    PairProof prove_pair(const Circuit& a, const Circuit& b, const RewriterConfig& cfg, bool convert_residuals) {
        if (a.n != b.n) throw RewriterError("circuits have different qubit counts");
        const RewriterRun run = run_rewriter(cfg, "pair", {{"--left", &a}, {"--right", &b}});
        std::istringstream in(run.output);
        PairProof proof = parse_pair_proof(in, a.n, convert_residuals);
        if (proof.proved != (run.status == 0)) throw RewriterError("rewriter exit status disagrees with its verdict");
        return proof;
    }

} // namespace qcanopy::cli
