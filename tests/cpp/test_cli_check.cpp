// Tests for `qcanopy check`: argument parsing, stimulus building, and check_circuits().
#include "check.hpp"

#include "qcanopy/parser.hpp"

#include <cmath>
#include <complex>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using namespace qcanopy;
using namespace qcanopy::cli;

namespace {
    int failures = 0;
    const CostModel kBuiltIn{};

#define CHECK(cond) \
    do { if (!(cond)) { std::printf("%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

    CheckOptions parse(std::vector<const char*> args) {
        args.insert(args.begin(), "check");
        return parse_check_args(static_cast<int>(args.size()), args.data());
    }

    bool rejects(std::vector<const char*> args) {
        try { parse(std::move(args)); } catch (const UsageError&) { return true; }
        return false;
    }

    Circuit qasm(int n, const std::string& body) {
        return parse_qasm("OPENQASM 3.0;\ninclude \"stdgates.inc\";\nqubit[" + std::to_string(n) + "] q;\n" + body);
    }

    double phase_of(const EquivResult& e) { return std::arg(e.global_phase); }

    void test_parse_defaults() {
        const CheckOptions o = parse({"a.qasm", "b.qasm"});
        CHECK(o.file_a == "a.qasm" && o.file_b == "b.qasm");
        CHECK((o.stimuli == std::vector<std::string>{"haar"}));
        CHECK(o.count == 2 && o.tol == 1e-9 && !o.json && !o.quiet && !o.help);
        CHECK(o.method == Method::Auto && o.rewrite == RewriteMode::Auto && o.device == Device::Auto);
    }

    void test_parse_options() {
        const CheckOptions o = parse({"--stimulus", "all-basis,haar,haar", "a", "--count", "3", "b",
                                      "--seed", "42", "--tol", "1e-6", "--no-rewrite", "--json"});
        CHECK(o.file_a == "a" && o.file_b == "b");
        CHECK((o.stimuli == std::vector<std::string>{"all-basis", "haar"}));  // duplicates dropped
        CHECK(o.count == 3 && o.seed == 42 && o.tol == 1e-6 && o.rewrite == RewriteMode::Off && o.json);
        CHECK(o.method == Method::States);  // --stimulus / --count choose the input states
        CHECK(parse({"--help"}).help);
        CHECK(parse({"a", "--help", "--bogus"}).help);
        CHECK(parse({"a", "b", "--overlap"}).rewriter.overlap);
        CHECK(parse({"a", "b", "--boundary-guided"}).rewriter.mode == RewriterMode::Guided);
        CHECK(parse({"a", "b", "--boundary-guided"}).rewrite == RewriteMode::On);
        // --rewrite-mode picks the prover (guided by default) without forcing it on.
        CHECK(parse({"a", "b"}).rewriter.mode == RewriterMode::Guided);
        CHECK(parse({"a", "b", "--rewrite-mode", "original"}).rewriter.mode == RewriterMode::Original);
        CHECK(parse({"a", "b", "--rewrite-mode", "original"}).rewrite == RewriteMode::Auto);
        CHECK(parse({"a", "b", "--rewrite-regions"}).rewriter.mode == RewriterMode::Regions);
        CHECK(parse({"a", "b", "--rewrite-mode", "regions", "--rewrite-threads", "4"}).rewriter.region_threads == 4);
        CHECK(parse({"a", "b", "--rewrite-mode", "guided", "--boundary-guided"}).rewriter.mode == RewriterMode::Guided);
        CHECK(rejects({"a", "b", "--rewrite-mode", "fast"}));
        CHECK(rejects({"a", "b", "--rewrite-mode", "original", "--boundary-guided"}));
        CHECK(rejects({"a", "b", "--rewrite-threads", "4"}));                 // guided has no threads
        CHECK(rejects({"a", "b", "--rewrite-mode", "original", "--no-rewrite"}));
        CHECK(parse({"a", "b", "--rewrite-classes", "rules.json"}).rewriter.classes == "rules.json");
        CHECK(rejects({"a", "b", "--boundary-guided", "--no-rewrite"}));
        CHECK(rejects({"a", "b", "--rewrite-classes", "x", "--rewrite", "off"}));
        CHECK(parse({"a", "b"}).threads == 0 && parse({"a", "b", "--threads", "auto"}).threads == 0);
        CHECK(parse({"a", "b", "--threads", "4"}).threads == 4);
        CHECK(rejects({"a", "b", "--threads", "0"}) && rejects({"a", "b", "--threads", "x"}));
        CHECK(parse({"a", "b"}).use_profile && parse({"a", "b"}).profile.empty());
        CHECK(parse({"a", "b", "--profile", "p.json"}).profile == "p.json");
        CHECK(!parse({"a", "b", "--no-profile"}).use_profile);
        CHECK(rejects({"a", "b", "--profile", "p.json", "--no-profile"}));
        CHECK(parse({"a", "b", "--overlap"}).rewrite == RewriteMode::On);        // --overlap implies on
        CHECK(parse({"a", "b", "--overlap", "--rewrite", "auto"}).rewrite == RewriteMode::Auto);
        CHECK(parse({"a", "b", "--rewrite", "on"}).rewrite == RewriteMode::On);
        CHECK(parse({"a", "b", "--rewrite", "off"}).rewrite == RewriteMode::Off);
        CHECK(parse({"a", "b", "--method", "choi"}).method == Method::Choi);
        CHECK(parse({"a", "b", "--method", "states"}).method == Method::States);
        CHECK(parse({"a", "b", "--count", "4"}).method == Method::States);
        CHECK(parse({"a", "b"}).device == Device::Auto);
        CHECK(parse({"a", "b", "--device", "cpu"}).device == Device::Cpu);
        CHECK(parse({"a", "b", "--device", "gpu"}).device == Device::Gpu);
    }

    void test_parse_errors() {
        CHECK(rejects({}));
        CHECK(rejects({"a"}));
        CHECK(rejects({"a", "b", "c"}));
        CHECK(rejects({"a", "b", "--bogus"}));
        CHECK(rejects({"a", "b", "--count"}));
        CHECK(rejects({"a", "b", "--count", "0"}));
        CHECK(rejects({"a", "b", "--count", "-1"}));
        CHECK(rejects({"a", "b", "--seed", "12x"}));
        CHECK(rejects({"a", "b", "--tol", "0"}));
        CHECK(rejects({"a", "b", "--tol", "nan"}));
        CHECK(rejects({"a", "b", "--stimulus", "haar,"}));
        CHECK(rejects({"a", "b", "--stimulus", "gaussian"}));
        CHECK(rejects({"a", "b", "--json", "--quiet"}));
        CHECK(rejects({"a", "b", "--json", "--json"}));
        CHECK(rejects({"a", "b", "--overlap", "--no-rewrite"}));
        CHECK(rejects({"a", "b", "--overlap", "--rewrite", "off"}));
        CHECK(rejects({"a", "b", "--rewrite", "on", "--no-rewrite"}));
        CHECK(rejects({"a", "b", "--rewrite", "maybe"}));
        CHECK(rejects({"a", "b", "--method", "dense"}));
        CHECK(rejects({"a", "b", "--method", "choi", "--stimulus", "haar"}));
        CHECK(rejects({"a", "b", "--method", "choi", "--count", "4"}));
        CHECK(rejects({"a", "b", "--device", "tpu"}));
        CHECK(rejects({"a", "b", "--device"}));
    }

    // ---- Args: the option parser every subcommand uses ----

    Args args(std::vector<const char*> v) {
        v.insert(v.begin(), "cmd");
        return Args(static_cast<int>(v.size()), v.data(), {"--flag"}, {"--key"});
    }

    bool args_reject(std::vector<const char*> v) {
        try { args(std::move(v)); } catch (const UsageError&) { return true; }
        return false;
    }

    void test_args() {
        const Args a = args({"x", "--key", "-1", "--flag", "y"});
        CHECK((a.positional() == std::vector<std::string>{"x", "y"}));
        CHECK(a.has("--flag") && a.get("--key") == std::string("-1") && !a.get("--other"));
        CHECK(!a.help() && args({"x", "-h", "--bogus"}).help());
        CHECK(args_reject({"--bogus"}));
        CHECK(args_reject({"--flag", "--flag"}));
        CHECK(args_reject({"--key", "1", "--key", "2"}));
        CHECK(args_reject({"--key"}));
        bool threw = false;
        try { a.expect_positional(3, 3, "three files"); } catch (const UsageError&) { threw = true; }
        CHECK(threw);
    }

    void test_build_stimulus() {
        CheckOptions o;
        o.stimuli = {"haar", "basis", "all-basis"};
        o.count = 3;
        CHECK(build_stimulus(2, o).size() == 3 + 3 + 4);
        o.stimuli = {"all-basis"};
        bool threw = false;
        try { build_stimulus(kMaxAllBasisQubits + 1, o); } catch (const UsageError&) { threw = true; }
        CHECK(threw);
    }

    // A config whose interpreter does not exist, so the rewriter, forced on, always fails.
    CheckOptions without_rewriter() {
        CheckOptions o;
        o.rewrite = RewriteMode::On;
        o.rewriter.python = "/nonexistent/qcanopy-test-python";
        return o;
    }

    CheckOptions with_rewriter() {
        CheckOptions o;
        o.rewrite = RewriteMode::On;
        return o;
    }

    // ---- parse_pair_proof: reading the prover's output ----

    const char* const kInconclusive = R"({"schema":"qrewrite-pair/1","swap_removal":{},
        "layout":{"cores_used":true,"policy":"x"},
        "proof":{"verdict":"inconclusive","proof":[{"kind":"structural"}],
          "residual_left":{"schema":"qdag/1","num_qubits":2,"global_phase":0.5,
            "nodes":[{"id":"g9","op":"cx","qubits":[0,1],"params":[]},
                     {"id":"g2","op":"rz","qubits":[0],"params":[0.25]}],
            "edges":[{"source":"g2","target":"g9","qubit":0}]},
          "residual_right":{"schema":"qdag/1","num_qubits":2,"global_phase":0,"nodes":[],"edges":[]}}})";

    std::string with(std::string text, const std::string& from, const std::string& to) {
        text.replace(text.find(from), from.size(), to);
        return text;
    }

    bool rejects_proof(const std::string& text) {
        std::istringstream in(text);
        try { parse_pair_proof(in, 2); } catch (const RewriterError&) { return true; }
        return false;
    }

    void test_parse_pair_proof() {
        std::istringstream in(kInconclusive);
        const PairProof p = parse_pair_proof(in, 2);
        CHECK(!p.proved && p.cores_used && p.steps == 1);
        // Nodes are listed out of order; the edge puts rz before cx.
        CHECK(p.left.size() == 2 && p.left.gates[0].kind == GateKind::RZ && p.left.gates[1].kind == GateKind::CX);
        CHECK(p.left.gates[0].params[0] == 0.25 && p.left.global_phase == 0.0);
        CHECK(p.right.size() == 0);

        CHECK(rejects_proof(with(kInconclusive, "\"rz\"", "\"rzz\"")));        // no IR gate
        CHECK(rejects_proof(with(kInconclusive, "[0.25]", "[\"pi/2\"]")));      // symbolic parameter
        CHECK(rejects_proof(with(kInconclusive, "\"num_qubits\":2", "\"num_qubits\":3")));
        CHECK(rejects_proof(with(kInconclusive, "\"inconclusive\"", "\"maybe\"")));
        CHECK(rejects_proof(with(kInconclusive, "\"inconclusive\"", "\"equivalent_up_to_global_phase\"")));
        CHECK(rejects_proof("{not json"));
        CHECK(rejects_proof(with(kInconclusive, "\"id\":\"g2\"", "\"id\":\"g9\"")));  // duplicate id
        CHECK(rejects_proof(with(kInconclusive, "\"layout\":", "\"normalization\":{\"exact\":false},\"layout\":")));
    }

    void test_native_transport() {
        const std::string text = R"({"schema":"qrewrite-pair/1","layout":{"cores_used":true},
          "proof":{"verdict":"inconclusive","proof":[],
            "residual_left":{"schema":"qdag/1","num_qubits":2,"nodes":[{"id":"u","op":"u2","qubits":[0],"params":[0,"pi"]}],"edges":[]},
            "residual_right":{"schema":"qdag/1","num_qubits":2,"nodes":[],"edges":[]}},
          "native_residuals":{"schema":"qnative-residuals/1",
            "left":{"schema":"qdag/1","num_qubits":2,"nodes":[{"id":"n","op":"u","qubits":[0],"params":[1.5707963267948966,0,3.141592653589793]}],"edges":[]},
            "right":{"schema":"qdag/1","num_qubits":2,"nodes":[],"edges":[]}}})";
        std::istringstream in(text);
        const PairProof p = parse_pair_proof(in, 2);
        CHECK(!p.proved && p.left.size() == 1 && p.left.gates[0].kind == GateKind::U);
        CHECK(std::abs(p.left.gates[0].m[0].real() - std::sqrt(0.5)) < 1e-12);
        CHECK(rejects_proof(with(text, "qnative-residuals/1", "unknown/1")));

        const std::string matrix = with(with(kInconclusive, "\"rz\"", "\"unitary_1q\""), "[0.25]", "[0,0,1,0,1,0,0,0]");
        std::istringstream min(matrix);
        const PairProof m = parse_pair_proof(min, 2);
        CHECK(m.left.gates[0].kind == GateKind::U1Q && m.left.gates[0].m[1] == cplx(1,0));
    }

    // A long residual is read in linear time (it used to be quadratic: minutes at 10^5 gates).
    // 50,000 gates listed in reverse, chained by edges, must come out in chain order.
    void test_parse_long_residual() {
        const int count = 50000;
        std::string nodes, edges;
        for (int i = count - 1; i >= 0; --i)
            nodes += std::string(nodes.empty() ? "" : ",") + "{\"id\":\"g" + std::to_string(i) +
                     "\",\"op\":\"rz\",\"qubits\":[0],\"params\":[" + std::to_string(i) + "]}";
        for (int i = 0; i + 1 < count; ++i)
            edges += std::string(edges.empty() ? "" : ",") + "{\"source\":\"g" + std::to_string(i) +
                     "\",\"target\":\"g" + std::to_string(i + 1) + "\",\"qubit\":0}";
        std::istringstream in(R"({"schema":"qrewrite-pair/1","swap_removal":{},
            "layout":{"cores_used":false,"policy":"x"},
            "proof":{"verdict":"inconclusive","proof":[],
              "residual_left":{"schema":"qdag/1","num_qubits":1,"global_phase":0,"nodes":[)" + nodes +
                              R"(],"edges":[)" + edges + R"(]},
              "residual_right":{"schema":"qdag/1","num_qubits":1,"global_phase":0,"nodes":[],"edges":[]}}})");
        const PairProof p = parse_pair_proof(in, 1);
        bool ordered = p.left.size() == static_cast<std::size_t>(count);
        for (int i = 0; ordered && i < count; ++i) ordered = p.left.gates[i].params[0] == i;
        CHECK(ordered);
    }

    // ---- check_circuits without the rewriter (always available) ----

    void test_fallback_when_rewriter_fails() {
        const Circuit a = qasm(2, "cx q[0],q[1];\n");
        const Circuit b = qasm(2, "h q[0];\nh q[1];\ncx q[1],q[0];\nh q[0];\nh q[1];\n");
        CheckOptions o = without_rewriter();
        o.method = Method::States;
        const CheckOutcome r = check_circuits(a, b, o);
        CHECK(r.rewrite == RewriteStatus::Failed && !r.rewrite_error.empty());
        CHECK(r.equiv.equivalent && !r.phase_measured && !r.plan.choi);
        CHECK(r.residual_a == 1 && r.residual_b == 5 && r.equiv.stimuli_checked == 2);
    }

    // The default on a small pair: the Choi check, on the CPU, without the rewriter.
    void test_default_small_pair() {
        const Circuit a = qasm(2, "gphase(0.25);\ncx q[0],q[1];\n");
        const Circuit b = qasm(2, "h q[0];\nh q[1];\ncx q[1],q[0];\nh q[0];\nh q[1];\n");
        CheckOutcome r = check_circuits(a, b, CheckOptions{});
        CHECK(r.plan.choi && !r.plan.rewrite && !r.used_gpu);
        CHECK(r.rewrite == RewriteStatus::Skipped && r.stimuli == 1);
        CHECK(r.equiv.equivalent && std::abs(phase_of(r.equiv) - 0.25) < 1e-9);

        r = check_circuits(a, qasm(2, "cz q[0],q[1];\n"), CheckOptions{});
        CHECK(r.plan.choi && !r.equiv.equivalent && r.equiv.failing_kind == StimulusKind::Choi);

        CheckOptions o;
        o.method = Method::Choi;
        bool threw = false;
        try { check_circuits(qasm(17, ""), qasm(17, ""), o); } catch (const UsageError&) { threw = true; }
        CHECK(threw);  // 34 qubits
    }

    // ---- plan_check: the automatic choices, from the testbench's cost model ----

    void test_plan() {
        // One thread, so the expectations do not depend on this machine's cores (threaded
        // plans are checked in test_plan_threads).
        CheckOptions o{};
        o.threads = 1;
        // Tiny: Choi on the CPU, even with a GPU (its fixed per-gate cost loses).
        CheckPlan p = plan_check(2, 10, 10, o, true);
        CHECK(p.choi && !p.gpu && !p.rewrite);
        // 8 qubits, 1,000 gates each: 2 states on the CPU (~0.002 s), with or without a GPU. GPU
        // Choi (~0.18 s with CUDA start-up) is neither cheap nor within 2x of the states.
        p = plan_check(8, 1000, 1000, o, true);
        CHECK(!p.choi && !p.gpu && !p.rewrite);
        p = plan_check(8, 1000, 1000, o, false);
        CHECK(!p.choi && !p.gpu && !p.rewrite);
        // 14 qubits, 1,000 gates: still the CPU (~0.1 s, under CUDA start-up alone).
        CHECK(!plan_check(14, 1000, 1000, o, true).gpu);
        // 18 qubits: the GPU wins (~0.27 s against ~1.6 s).
        p = plan_check(18, 1000, 1000, o, true);
        CHECK(!p.choi && p.gpu && !p.rewrite);
        CHECK(!plan_check(18, 1000, 1000, o, false).gpu);
        // 20 qubits, 1,000 gates: on the CPU a proof saves ~3 s, more than twice the rewriter's
        // ~0.4 s, so it runs; on the GPU one state costs ~0.2 s, less than twice the rewriter.
        p = plan_check(20, 1000, 1000, o, false);
        CHECK(!p.choi && !p.gpu && p.rewrite && p.seconds > 5.0);
        p = plan_check(20, 1000, 1000, o, true);
        CHECK(!p.choi && p.gpu && !p.rewrite);
        // 24 qubits on the GPU: one state ~3 s, so the rewriter runs there too.
        CHECK(plan_check(24, 1000, 1000, o, true).rewrite);
        // Grover, 14 qubits, mapped (144k vs 344k gates): a proof would save ~12 s on the CPU,
        // but the rewriter is predicted at ~54 s (the original prover measured 40 s), so it is skipped.
        p = plan_check(14, 144000, 344000, o, false);
        CHECK(!p.rewrite && p.rewriter_seconds > 35.0 && p.seconds > 20.0);

        // Memory: 2 states + a working copy, plus three copies of the gates.
        p = plan_check(28, 1000, 1000, o, false);
        CHECK(p.gpu_bytes == (std::uint64_t{4} << 30));
        CHECK(p.host_bytes == 3 * (std::uint64_t{4} << 30) + 3 * 2000 * sizeof(Gate));
        CHECK(p.memory_what.find("2 input states") != std::string::npos);
        p = plan_check(2, 10, 10, o, false);   // Choi: one 4-qubit state and its copy
        CHECK(p.choi && p.gpu_bytes == 256 && p.host_bytes == 512 + 3 * 20 * sizeof(Gate));

        // The rewriter's cost: a search on tiny pairs (as long as the mode's), then linear in gates.
        RewriterConfig original, original_ov, guided;
        original.mode = original_ov.mode = RewriterMode::Original;
        original_ov.overlap = true;
        CHECK(predict_rewriter_seconds(kBuiltIn, 100, original) > 6.0 && predict_rewriter_seconds(kBuiltIn, 100, original) < 7.0);
        CHECK(predict_rewriter_seconds(kBuiltIn, 100, original_ov) > 14.0);
        CHECK(predict_rewriter_seconds(kBuiltIn, 100, guided) < 1.0);
        guided.overlap = true;   // guided has no extra overlap budget
        CHECK(predict_rewriter_seconds(kBuiltIn, 100, guided) < 1.0);
        CHECK(predict_rewriter_seconds(kBuiltIn, 2000, original) > 0.35 && predict_rewriter_seconds(kBuiltIn, 2000, original) < 0.5);
        CHECK(predict_rewriter_seconds(kBuiltIn, 2000, original) == predict_rewriter_seconds(kBuiltIn, 2000, guided));
        CHECK(std::abs(predict_rewriter_seconds(kBuiltIn, 100000, guided) - 12.0) < 1.5);   // calibrate: 12.0 s

        // Probing for a GPU only when it could pay for itself.
        CHECK(!should_probe_gpu(2, 10, 10, o));
        CHECK(!should_probe_gpu(8, 1000, 1000, o));   // CPU Choi 0.2 s: not enough
        CHECK(should_probe_gpu(20, 1000, 1000, o));
        // 10-12 qubits: the Choi check on 2n qubits would be slow on the CPU, but the plan
        // takes the input states there, which the GPU cannot beat; probing was wasted.
        for (const int n : {10, 11, 12}) {
            CHECK(!plan_check(n, 1000, 1000, o, true).gpu);
            CHECK(!should_probe_gpu(n, 1000, 1000, o));
        }
        // The GPU must save more than the probe costs.
        CheckOptions slow_probe = o;
        slow_probe.model.gpu_probe = 1000.0;
        CHECK(plan_check(20, 1000, 1000, slow_probe, true).gpu && !should_probe_gpu(20, 1000, 1000, slow_probe));
        CheckOptions d;
        d.device = Device::Gpu;
        CHECK(should_probe_gpu(2, 10, 10, d));
        d.device = Device::Cpu;
        CHECK(!should_probe_gpu(20, 1000, 1000, d));
        CHECK(gpu_worth_probing(kBuiltIn, 1.0, 0.3) && !gpu_worth_probing(kBuiltIn, 0.3, 0.25));
        CHECK(!gpu_worth_probing(kBuiltIn, 0.1, 0.2));   // the GPU is slower

        // Options override the model.
        CheckOptions f;
        f.device = Device::Cpu;
        CHECK(!plan_check(20, 1000, 1000, f, true).gpu);
        f.device = Device::Gpu;
        CHECK(plan_check(2, 10, 10, f, true).gpu);
        f = CheckOptions{};
        f.threads = 1;
        f.rewrite = RewriteMode::Off;
        CHECK(!plan_check(20, 1000, 1000, f, false).rewrite);
        f.rewrite = RewriteMode::On;
        CHECK(plan_check(2, 10, 10, f, false).rewrite);
        f.method = Method::States;
        CHECK(!plan_check(2, 10, 10, f, false).choi);
        f.method = Method::Choi;
        CHECK(plan_check(12, 1000, 1000, f, false).choi);
        bool threw = false;
        try { plan_check(17, 10, 10, f, false); } catch (const UsageError&) { threw = true; }
        CHECK(threw);
        // Never Choi automatically on a large width, however few gates.
        CHECK(!plan_check(kAutoChoiMaxQubits + 1, 0, 0, CheckOptions{}, true).choi);

        // The cost model itself: CPU linear in amplitudes; GPU has a fixed cost per gate and
        // a start-up per process.
        CHECK(std::abs(predict_seconds(kBuiltIn, 20, 2000, 1, false) - 3.1) < 0.2);   // measured 3.1 s
        CHECK(predict_seconds(kBuiltIn, 2, 0, 1, true) >= kBuiltIn.gpu_startup);
        CHECK(predict_seconds(kBuiltIn, 12, 2000, 1, true) > predict_seconds(kBuiltIn, 12, 2000, 1, false));
        CHECK(predict_seconds(kBuiltIn, 16, 2000, 1, true) < predict_seconds(kBuiltIn, 16, 2000, 1, false));
        CHECK(choose_gpu(kBuiltIn, Device::Auto, true, 20, 2000, 1) && !choose_gpu(kBuiltIn, Device::Auto, false, 20, 2000, 1));
        CHECK(!choose_gpu(kBuiltIn, Device::Auto, true, 4, 2000, 1) && choose_gpu(kBuiltIn, Device::Gpu, true, 4, 2000, 1));
    }

    // The plan with CPU threads: the CPU gets faster from Simulator::kParallelMinQubits.
    void test_plan_threads() {
        // The speed-up model (fitted on the 9700X).
        CHECK(cpu_speedup(kBuiltIn, 1, 20, 2) == 1.0);
        CHECK(std::abs(cpu_speedup(kBuiltIn, 2, 20, 2) - 1.6) < 1e-12);
        CHECK(cpu_speedup(kBuiltIn, 8, 20, 2) == kBuiltIn.cpu_max_speedup && cpu_speedup(kBuiltIn, 8, 24, 2) == kBuiltIn.cpu_max_speedup_large);
        CHECK(cpu_speedup(kBuiltIn, 8, 10, 1) == 1.0 && cpu_speedup(kBuiltIn, 8, 10, 16) == 8.0 && cpu_speedup(kBuiltIn, 8, 10, 12) == 6.0);
        CHECK(predict_seconds(kBuiltIn, 20, 2000, 1, false, 8) < predict_seconds(kBuiltIn, 20, 2000, 1, false, 1) / 3.0);

        if (!Simulator::built_with_openmp()) return;   // --threads 8 resolves to 1
        CheckOptions one{}, eight{};
        one.threads = 1;
        eight.threads = 8;
        // 16 qubits, 1,000 gates each: the GPU beats one thread (~0.2 s vs ~0.4 s) but not
        // eight (~0.12 s).
        CHECK(plan_check(16, 1000, 1000, one, true).gpu);
        CHECK(!plan_check(16, 1000, 1000, eight, true).gpu);
        // 16 states of 10 qubits on 8 threads: each thread has its own working copy.
        eight.method = Method::States;
        eight.count = 16;
        const CheckPlan p = plan_check(10, 1000, 1000, eight, false);
        CHECK(p.host_bytes == (16 + 8) * state_bytes(10) + 3 * 2000 * sizeof(Gate));
        CHECK(p.memory_what.find("8 working copies") != std::string::npos);
    }

    // ---- Calibration profiles and the cost model they carry ----

    std::filesystem::path temp_file(const char* stem) {
        std::random_device rd;
        return std::filesystem::temp_directory_path() /
               (std::string(stem) + "-" + std::to_string(rd()) + std::to_string(rd()) + ".json");
    }

    void write_file(const std::filesystem::path& p, const std::string& text) {
        std::ofstream(p, std::ios::binary) << text;
    }

    void test_profile_io() {
        Profile p;
        p.model.cpu_per_gate_amp = 2.25e-9;
        p.model.threads = 6;
        p.model.split_min_qubits = 13;
        p.model.gpu_startup = 0.4;
        p.model.rewriter_per_gate = 1e-4;
        p.machine.cpu = "Test CPU \"9000\"";
        p.machine.logical_cpus = 12;
        p.machine.gpu = "Test GPU";
        p.version = "9.9.9";
        p.quick = true;
        p.validation.push_back({"CPU, 15 qubits", 0.5, 0.45});
        std::stringstream io;
        write_profile(io, p);
        const Profile q = read_profile(io);
        CHECK(q.model.cpu_per_gate_amp == 2.25e-9 && q.model.threads == 6 && q.model.split_min_qubits == 13);
        CHECK(q.model.gpu_startup == 0.4 && q.model.rewriter_per_gate == 1e-4);
        CHECK(q.model.gpu_per_gate == kBuiltIn.gpu_per_gate);   // untouched fields round-trip too
        CHECK(q.machine.cpu == p.machine.cpu && q.machine.logical_cpus == 12 && q.machine.gpu == "Test GPU");
        CHECK(q.version == "9.9.9" && q.quick && q.validation.size() == 1 && q.validation[0].measured == 0.45);

        // Missing model fields keep their built-in values; bad ones are rejected.
        const std::string minimal = R"({"schema":"qcanopy-calibration/1","machine":{"cpu":"x","logical_cpus":2},
            "model":{"gpu_probe":0.01}})";
        std::istringstream in(minimal);
        const Profile r = read_profile(in);
        CHECK(r.model.gpu_probe == 0.01 && r.model.cpu_per_gate_amp == kBuiltIn.cpu_per_gate_amp);
        auto rejected = [](const std::string& text) {
            std::istringstream bad(text);
            try { read_profile(bad); } catch (const std::runtime_error&) { return true; }
            return false;
        };
        CHECK(rejected("{not json"));
        CHECK(rejected(R"({"schema":"other/1","machine":{"cpu":"x","logical_cpus":2},"model":{}})"));
        CHECK(rejected(R"({"schema":"qcanopy-calibration/1","model":{}})"));   // no machine
        CHECK(rejected(R"({"schema":"qcanopy-calibration/1","machine":{"cpu":"x","logical_cpus":2},"model":{"cpu_per_gate_amp":-1}})"));
        CHECK(rejected(R"({"schema":"qcanopy-calibration/1","machine":{"cpu":"x","logical_cpus":2},"model":{"split_min_qubits":0}})"));
    }

    void test_load_cost_model() {
        // --no-profile: built in, whatever exists.
        LoadedModel lm = load_cost_model("", false);
        CHECK(!lm.calibrated && lm.warning.empty() && lm.model.cpu_per_gate_amp == kBuiltIn.cpu_per_gate_amp);

        // A profile from this machine is used.
        Profile here;
        here.machine = this_machine(false);
        here.model.cpu_per_gate_amp = 3e-9;
        const auto good = temp_file("qcanopy-test-profile");
        { std::ofstream f(good, std::ios::binary); write_profile(f, here); }
        lm = load_cost_model(good.string(), true);
        CHECK(lm.calibrated && lm.warning.empty() && lm.model.cpu_per_gate_amp == 3e-9 && lm.path == good.string());

        // One from another CPU is ignored with a warning (explicit or not).
        Profile other = here;
        other.machine.cpu = "Some Other CPU";
        const auto foreign = temp_file("qcanopy-test-profile");
        { std::ofstream f(foreign, std::ios::binary); write_profile(f, other); }
        lm = load_cost_model(foreign.string(), true);
        CHECK(!lm.calibrated && lm.warning.find("Some Other CPU") != std::string::npos);
        CHECK(lm.model.cpu_per_gate_amp == kBuiltIn.cpu_per_gate_amp);

        // An explicit profile that is missing or invalid is an error.
        bool threw = false;
        try { load_cost_model((good.string() + ".missing"), true); } catch (const std::runtime_error&) { threw = true; }
        CHECK(threw);
        const auto broken = temp_file("qcanopy-test-profile");
        write_file(broken, "{\"schema\":");
        threw = false;
        try { load_cost_model(broken.string(), true); } catch (const std::runtime_error&) { threw = true; }
        CHECK(threw);

        std::error_code ec;
        for (const auto& f : {good, foreign, broken}) std::filesystem::remove(f, ec);
    }

    // The model drives the plan: a calibrated model changes the choices, nothing else does.
    void test_plan_with_model() {
        CheckOptions o;
        o.threads = 1;
        CHECK(!plan_check(8, 1000, 1000, o, true).gpu);   // built in: CUDA start-up loses at 8 qubits
        o.model.gpu_startup = 1e-4;                        // a GPU that starts instantly and
        o.model.gpu_per_check = 1e-5;                      // launches kernels 100x faster
        o.model.gpu_per_gate = 6e-8;
        CHECK(plan_check(8, 1000, 1000, o, true).gpu);

        o = CheckOptions{};
        o.threads = 1;
        CHECK(plan_check(20, 1000, 1000, o, false).rewrite);
        o.model.rewriter_per_gate = 1e-2;                  // a rewriter 100x slower than built in
        CHECK(!plan_check(20, 1000, 1000, o, false).rewrite);

        // Threads: --threads wins, then OMP_NUM_THREADS, then the profile, then the cores.
        CostModel m;
        m.threads = 3;
        CHECK(choose_threads(2, m) == Simulator::resolve_threads(2));
        if (!std::getenv("OMP_NUM_THREADS")) {
            CHECK(choose_threads(0, m) == Simulator::resolve_threads(3));
            CHECK(choose_threads(0, CostModel{}) == Simulator::default_threads());
            // A profile made with more CPUs than this process has is capped, not obeyed.
            CostModel big;
            big.threads = 100000;
            CHECK(choose_threads(0, big) == Simulator::resolve_threads(Simulator::max_threads()));
        }
        // The split size comes from the model too.
        CheckOptions t;
        t.threads = 8;
        t.method = Method::States;
        t.count = 16;
        t.model.split_min_qubits = 10;   // 10 qubits are split per gate: one working copy
        if (Simulator::built_with_openmp())
            CHECK(plan_check(10, 1000, 1000, t, false).memory_what.find("a working copy") != std::string::npos);
    }

    void test_no_rewrite() {
        CheckOptions o;
        o.rewrite = RewriteMode::Off;
        o.method = Method::States;
        o.stimuli = {"all-basis"};
        const CheckOutcome r = check_circuits(qasm(1, "gphase(0.25);\nh q[0];\n"), qasm(1, "h q[0];\n"), o);
        CHECK(r.rewrite == RewriteStatus::Skipped && r.equiv.equivalent && r.stimuli == 2);
        CHECK(std::abs(phase_of(r.equiv) - 0.25) < 1e-9);
    }

    // ---- check_circuits with the real prover (needs Python 3.9+ at configure time) ----

#if QCANOPY_TEST_HAVE_PYTHON
    void test_rewriter_proves() {
        // rz(0.3) rz(-0.3) is an inverse pair; the rest matches structurally.
        const Circuit a = qasm(2, "gphase(0.25);\nh q[0];\nrz(0.3) q[1];\nrz(-0.3) q[1];\ncx q[0],q[1];\n");
        const Circuit b = qasm(2, "h q[0];\ncx q[0],q[1];\n");
        const CheckOutcome r = check_circuits(a, b, with_rewriter());
        CHECK(r.rewrite == RewriteStatus::Proved && r.proof_steps > 0);
        CHECK(r.equiv.equivalent && r.residual_a == 0 && r.residual_b == 0 && r.stimuli == 0);
        CHECK(r.phase_measured && std::abs(phase_of(r.equiv) - 0.25) < 1e-9);  // phase from the full run
    }

    void test_rewriter_residual_not_equivalent() {
        const Circuit a = qasm(2, "h q[0];\ncx q[0],q[1];\nt q[0];\n");
        const Circuit b = qasm(2, "h q[0];\ncx q[0],q[1];\nz q[0];\n");
        CheckOptions o = with_rewriter();
        o.method = Method::States;
        o.stimuli = {"all-basis"};
        const CheckOutcome r = check_circuits(a, b, o);
        CHECK(r.rewrite == RewriteStatus::Inconclusive);
        CHECK(r.residual_a == 1 && r.residual_b == 1);  // only t vs z is simulated
        CHECK(!r.equiv.equivalent && !r.rewriter_contradicted && !r.phase_measured);
    }

    void test_rewriter_residual_equivalent() {
        // s s vs z: the prover may or may not prove this, but the verdict and phase must hold.
        const Circuit a = qasm(2, "gphase(-0.5);\nh q[0];\ns q[1];\ns q[1];\ncx q[0],q[1];\n");
        const Circuit b = qasm(2, "h q[0];\nz q[1];\ncx q[0],q[1];\n");
        const CheckOutcome r = check_circuits(a, b, with_rewriter());
        CHECK(r.rewrite == RewriteStatus::Proved || r.rewrite == RewriteStatus::Inconclusive);
        CHECK(r.residual_a < a.size());
        CHECK(r.equiv.equivalent && r.phase_measured && !r.rewriter_contradicted);
        CHECK(std::abs(phase_of(r.equiv) + 0.5) < 1e-9);
    }

    void test_rewriter_overlap() {
        CheckOptions o = with_rewriter();
        o.rewriter.overlap = true;
        const CheckOutcome r = check_circuits(qasm(2, "cx q[0],q[1];\n"), qasm(2, "cz q[0],q[1];\n"), o);
        CHECK(r.rewrite != RewriteStatus::Skipped && !r.equiv.equivalent);
    }

    void test_boundary_guided_partial_proof() {
        CheckOptions o = with_rewriter();
        o.rewriter.mode = RewriterMode::Guided;
        o.rewriter.overlap = true;
        // The shipped catalog contains CX = H(target) CZ H(target).
        const CheckOutcome r = check_circuits(qasm(2, "cx q[0],q[1]; h q[1];"),
                                             qasm(2, "h q[1]; cz q[0],q[1];"), o);
        CHECK(r.rewrite == RewriteStatus::Proved && r.equiv.equivalent && r.phase_measured);
        CHECK(r.residual_a == 0 && r.residual_b == 0);
    }

    void test_symbolic_u2_residual_reaches_simulator() {
        const auto dir = std::filesystem::temp_directory_path() / ("qcanopy-native-" + std::to_string(std::random_device{}()));
        std::filesystem::create_directories(dir);
        const auto path = dir / "classes.json";
        std::ofstream f(path);
        // H = U2(0,5pi/4) Tdg. Partial cancellation leaves a symbolic U2.
        f << R"({"schema":"qclass-library/1","equivalence":"exact_unitary","classes":[
          {"id":"H","num_qubits":1,"members":[
            {"id":"h","dag":{"schema":"qdag/1","num_qubits":1,"nodes":[{"id":"h","op":"h","qubits":[0]}],"edges":[]}},
            {"id":"word","dag":{"schema":"qdag/1","num_qubits":1,"nodes":[{"id":"a","op":"tdg","qubits":[0]},
              {"id":"b","op":"u2","qubits":[0],"params":[0,"5*pi/4"]}],"edges":[{"source":"a","target":"b","qubit":0}]}}
          ]}]})";
        f.close();
        CheckOptions o = with_rewriter();
        o.rewriter.mode = RewriterMode::Guided; o.rewriter.overlap = true; o.rewriter.classes = path.string();
        o.method = Method::Choi;
        const CheckOutcome r = check_circuits(qasm(1, "h q[0];"), qasm(1, "tdg q[0];"), o);
        CHECK(r.rewrite == RewriteStatus::Inconclusive && !r.equiv.equivalent);
        CHECK(r.residual_a == 1 && r.residual_b == 0 && r.rewrite_error.empty());
        std::filesystem::remove_all(dir);
    }

    void test_opaque_residual_reaches_simulator() {
        Circuit a(1);
        const double s = std::sqrt(0.5);
        a.add(make_unitary_1q(0, {cplx(s),cplx(s),cplx(s),cplx(-s)}));
        CheckOptions o = with_rewriter();o.method = Method::Choi;
        const CheckOutcome r = check_circuits(a, qasm(1, "h q[0];"), o);
        CHECK(r.rewrite == RewriteStatus::Inconclusive && r.equiv.equivalent);
        CHECK(r.residual_a == 1 && r.residual_b == 1 && r.rewrite_error.empty());

        // Nonadjacent, reversed physical ports exercise the matrix wire convention.
        Circuit two(3);
        two.add(make_unitary_2q(2, 0, make_gate(GateKind::CX, 2, 0).m));
        const CheckOutcome t = check_circuits(two, qasm(3, "cx q[2],q[0];"), o);
        CHECK(t.rewrite == RewriteStatus::Inconclusive && t.equiv.equivalent);
        CHECK(t.residual_a == 1 && t.residual_b == 1 && t.rewrite_error.empty());
    }

    void test_rewriter_preserves_output_layout() {
        CheckOptions o = with_rewriter(); o.method = Method::Choi;
        const CheckOutcome r = check_circuits(qasm(2, "swap q[0],q[1];"), qasm(2, ""), o);
        CHECK(r.rewrite == RewriteStatus::Inconclusive);
        CHECK(!r.equiv.equivalent && !r.rewriter_contradicted && r.rewrite_error.empty());
    }

    // A check that does not fit in RAM runs the rewriter whatever its predicted cost, since a
    // proof is the only way to a verdict.
    void test_memory_forces_rewriter() {
        const Circuit a = qasm(2, "gphase(0.25);\nh q[0];\nrz(0.3) q[1];\nrz(-0.3) q[1];\ncx q[0],q[1];\n");
        const Circuit b = qasm(2, "h q[0];\ncx q[0],q[1];\n");
        CheckOptions o;   // --rewrite auto: a tiny pair is not worth rewriting...
        o.method = Method::States;
        const CheckPlan p = plan_check(2, a.size(), b.size(), o, false);
        CHECK(!p.rewrite);
        // ...unless step 4 does not fit. Step 5 (two states) still does, so the phase is measured.
        o.memory_limit = p.host_bytes - 1;
        CheckOutcome r = check_circuits(a, b, o);
        CHECK(r.rewrite_forced && r.rewrite == RewriteStatus::Proved && r.equiv.equivalent && r.stimuli == 0);
        CHECK(r.phase_measured && !r.phase_skipped_memory && std::abs(phase_of(r.equiv) - 0.25) < 1e-9);
        CHECK(r.memory_available == p.host_bytes - 1);
        // Nothing fits: the proof stands, without a phase.
        o.memory_limit = 1;
        r = check_circuits(a, b, o);
        CHECK(r.rewrite_forced && r.rewrite == RewriteStatus::Proved && r.equiv.equivalent);
        CHECK(!r.phase_measured && r.phase_skipped_memory);
        {   // ...and the report says so.
            const auto dir = std::filesystem::temp_directory_path() /
                             ("qcanopy-memory-" + std::to_string(std::random_device{}()));
            std::filesystem::create_directories(dir);
            const std::string header = "OPENQASM 3.0;\ninclude \"stdgates.inc\";\nqubit[2] q;\n";
            std::ofstream(dir / "a.qasm") << header << "gphase(0.25);\nh q[0];\nrz(0.3) q[1];\nrz(-0.3) q[1];\ncx q[0],q[1];\n";
            std::ofstream(dir / "b.qasm") << header << "h q[0];\ncx q[0],q[1];\n";
            CheckOptions f = o;
            f.file_a = (dir / "a.qasm").string();
            f.file_b = (dir / "b.qasm").string();
            f.use_profile = false;
            std::ostringstream text, json, err;
            CHECK(run_check(f, text, err) == 0);
            f.json = true;
            CHECK(run_check(f, json, err) == 0);
            CHECK(text.str().find("up to a global phase (not measured)") != std::string::npos);
            CHECK(text.str().find("rewriter run because simulating needs") != std::string::npos);
            CHECK(json.str().find("\"global_phase\":null") != std::string::npos);
            CHECK(json.str().find("\"rewriter_forced\":true") != std::string::npos);
            CHECK(json.str().find("\"rewriter_mode\":\"guided\"") != std::string::npos);
            std::filesystem::remove_all(dir);
        }
        // Not proved: the residual is as wide as the pair, so the check fails after all.
        bool threw = false;
        try {
            check_circuits(qasm(2, "h q[0];\nt q[1];\n"), qasm(2, "h q[0];\nz q[1];\n"), o);
        } catch (const std::runtime_error& e) {
            threw = std::string(e.what()).find("did not prove the pair") != std::string::npos;
        }
        CHECK(threw);
        // --rewrite on is not "forced": it was going to run anyway.
        o.rewrite = RewriteMode::On;
        o.memory_limit = p.host_bytes - 1;
        r = check_circuits(a, b, o);
        CHECK(!r.rewrite_forced && r.rewrite == RewriteStatus::Proved && r.phase_measured);
    }
#endif

    // Without a usable rewriter (or with --rewrite off) a check that does not fit fails.
    void test_memory_without_rewriter() {
        const Circuit a = qasm(2, "h q[0];\n"), b = qasm(2, "h q[0];\n");
        CheckOptions o = without_rewriter();
        o.rewrite = RewriteMode::Auto;
        o.memory_limit = 1;
        bool threw = false;
        try { check_circuits(a, b, o); } catch (const std::runtime_error& e) {
            const std::string m = e.what();
            threw = m.find("not enough memory") == 0 && m.find("could not be used") != std::string::npos;
        }
        CHECK(threw);
        o.rewrite = RewriteMode::Off;
        threw = false;
        try { check_circuits(a, b, o); } catch (const std::runtime_error& e) {
            const std::string m = e.what();
            threw = m.find("not enough memory") == 0 && m.find("rewriter") == std::string::npos;
        }
        CHECK(threw);
    }

    // --device: cpu never uses the GPU, auto does not use it for a tiny pair (plan_check covers
    // larger ones), and gpu either uses it or fails before doing any work. Covers both machine
    // types.
    void test_device() {
        const Circuit a = qasm(2, "cx q[0],q[1];\n");
        const Circuit b = qasm(2, "h q[0];\nh q[1];\ncx q[1],q[0];\nh q[0];\nh q[1];\n");
        CheckOptions o = without_rewriter();

        o.device = Device::Cpu;
        CheckOutcome r = check_circuits(a, b, o);
        CHECK(r.equiv.equivalent && !r.used_gpu);

        o.device = Device::Auto;
        r = check_circuits(a, b, o);
        CHECK(r.equiv.equivalent && !r.used_gpu);

        o.device = Device::Gpu;
        if (Simulator::gpu_available()) {
            r = check_circuits(a, b, o);
            CHECK(r.equiv.equivalent && r.used_gpu);
        } else {
            bool threw = false;
            try { check_circuits(a, b, o); } catch (const std::runtime_error& e) {
                threw = std::string(e.what()).find("--device gpu") != std::string::npos;
            }
            CHECK(threw);
        }
        CHECK(allow_gpu(Device::Cpu) == false);
        CHECK(!Simulator::gpu_available() || Simulator::built_with_cuda());
    }

    // Memory helpers. available_memory() is known on Linux and Windows; nothing fits 2^64 bytes.
    void test_memory() {
        CHECK(state_bytes(0) == 16 && state_bytes(30) == (std::uint64_t{16} << 30));
        CHECK(format_bytes(std::uint64_t{3} << 29) == "1.5 GiB" && format_bytes(std::uint64_t{320} << 20) == "320 MiB");
#if defined(__linux__) || defined(_WIN32)
        const auto avail = available_memory();
        CHECK(avail && *avail > 0);
        bool threw = false;
        try { require_memory(UINT64_MAX, "the test"); } catch (const std::runtime_error& e) {
            threw = std::string(e.what()).find("not enough memory: the test needs") == 0;
        }
        CHECK(threw);
#endif
        require_memory(1, "one byte");   // never throws
    }

    void test_width_mismatch() {
        bool threw = false;
        try { check_circuits(qasm(1, ""), qasm(2, ""), CheckOptions{}); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
    }
}

int main() {
    test_parse_defaults();
    test_parse_options();
    test_parse_errors();
    test_args();
    test_build_stimulus();
    test_parse_pair_proof();
    test_native_transport();
    test_parse_long_residual();
    test_fallback_when_rewriter_fails();
    test_default_small_pair();
    test_plan();
    test_plan_threads();
    test_profile_io();
    test_load_cost_model();
    test_plan_with_model();
    test_no_rewrite();
#if QCANOPY_TEST_HAVE_PYTHON
    test_rewriter_proves();
    test_rewriter_residual_not_equivalent();
    test_rewriter_residual_equivalent();
    test_rewriter_overlap();
    test_boundary_guided_partial_proof();
    test_symbolic_u2_residual_reaches_simulator();
    test_opaque_residual_reaches_simulator();
    test_rewriter_preserves_output_layout();
    test_memory_forces_rewriter();
#else
    std::printf("Python 3.9+ not found at configure time: skipping rewriter tests\n");
#endif
    test_device();
    test_width_mismatch();
    test_memory();
    test_memory_without_rewriter();
    if (failures) { std::printf("%d failure(s)\n", failures); return 1; }
    std::printf("all tests passed\n");
    return 0;
}
