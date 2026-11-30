// bench_compare: times qcanopy::Simulator variants on the circuits of one generator dataset.
//
//   bench_compare --dataset DIR [--csv FILE] [--repeats 3] [--max-circuits 2]
//                 [--cpu-max-qubits 28] [--variants cpu,cpu_fuse,gpu,gpu_fuse] [--label TEXT]
//
// Variants (all run the same circuits from |0...0>):
//   cpu       sequential CPU simulator, gates applied as given
//   cpu_fuse  CPU with 1-qubit gate merging (fuse_1q_gates)
//   gpu       CUDA simulator at every size (threshold 0), no merging
//   gpu_fuse  CUDA simulator at every size, with merging
//   hybrid    the default Simulator: merging on, GPU from 14 qubits up (optional)
//
// Timing: wall time of Simulator::execute(circuit, state) with the input state built
// beforehand, so host allocation of the input is not counted. GPU times include the
// copies to and from the GPU and the gate merging; the GPU rows also report the
// breakdown (cudaMalloc, copy in, kernels, copy out) from last_gpu_timings().
// Each variant is checked against the cpu result (or gpu, above --cpu-max-qubits).
//
// One CSV row per (circuit, variant) is appended to --csv (header written if new).
#include "qcanopy/dataset_io.hpp"
#include "qcanopy/sim.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using namespace qcanopy;
namespace fs = std::filesystem;

namespace {

    struct Args {
        fs::path dataset;
        fs::path csv;
        int repeats = 3;
        int max_circuits = 2;
        int cpu_max_qubits = 28;
        std::vector<std::string> variants = {"cpu", "cpu_fuse", "gpu", "gpu_fuse"};
        std::string label;
    };

    [[noreturn]] void usage(const std::string& msg) {
        std::fprintf(stderr, "bench_compare: %s\n"
            "usage: bench_compare --dataset DIR [--csv FILE] [--repeats N] [--max-circuits K]\n"
            "                     [--cpu-max-qubits N] [--variants a,b,...] [--label TEXT]\n", msg.c_str());
        std::exit(2);
    }

    std::vector<std::string> split(const std::string& s, char sep) {
        std::vector<std::string> out;
        std::stringstream ss(s);
        for (std::string item; std::getline(ss, item, sep);)
            if (!item.empty()) out.push_back(item);
        return out;
    }

    Args parse(int argc, char** argv) {
        Args a;
        for (int i = 1; i < argc; ++i) {
            const std::string k = argv[i];
            auto value = [&]() -> std::string {
                if (i + 1 >= argc) usage("missing value for " + k);
                return argv[++i];
            };
            if (k == "--dataset") a.dataset = value();
            else if (k == "--csv") a.csv = value();
            else if (k == "--repeats") a.repeats = std::stoi(value());
            else if (k == "--max-circuits") a.max_circuits = std::stoi(value());
            else if (k == "--cpu-max-qubits") a.cpu_max_qubits = std::stoi(value());
            else if (k == "--variants") a.variants = split(value(), ',');
            else if (k == "--label") a.label = value();
            else usage("unknown option " + k);
        }
        if (a.dataset.empty()) usage("--dataset is required");
        if (a.repeats < 1) usage("--repeats must be >= 1");
        for (const auto& v : a.variants)
            if (v != "cpu" && v != "cpu_fuse" && v != "gpu" && v != "gpu_fuse" && v != "hybrid")
                usage("unknown variant " + v);
        return a;
    }

    // Circuit files of the dataset, sorted (case-000000.a, case-000000.b, ...).
    std::vector<fs::path> circuit_files(const fs::path& dataset, int max_circuits) {
        std::vector<fs::path> files;
        for (const auto& e : fs::directory_iterator(dataset / "cases")) {
            const std::string name = e.path().filename().string();
            if (name.size() > 8 && name.compare(name.size() - 8, 8, ".ir.json") == 0)
                files.push_back(e.path());
        }
        std::sort(files.begin(), files.end());
        if (static_cast<int>(files.size()) > max_circuits) files.resize(max_circuits);
        return files;
    }

    Circuit load(const fs::path& file) {
        std::ifstream in(file);
        if (!in) throw std::runtime_error("cannot open " + file.string());
        return testgen::read_ir(in);
    }

    Simulator make_simulator(const std::string& variant) {
        if (variant == "cpu")      return Simulator(false, 0, false);
        if (variant == "cpu_fuse") return Simulator(false, 0, true);
        if (variant == "gpu")      return Simulator(true, 0, false);
        if (variant == "gpu_fuse") return Simulator(true, 0, true);
        return Simulator();        // hybrid: library defaults
    }

    bool is_gpu_variant(const std::string& v) { return v == "gpu" || v == "gpu_fuse" || v == "hybrid"; }

    double median(std::vector<double> v) {
        std::sort(v.begin(), v.end());
        const std::size_t m = v.size() / 2;
        return v.size() % 2 ? v[m] : 0.5 * (v[m - 1] + v[m]);
    }

    double max_diff(const StateVector& a, const StateVector& b) {
        if (a.amplitudes.size() != b.amplitudes.size()) return INFINITY;
        double d = 0;
        for (std::size_t i = 0; i < a.amplitudes.size(); ++i)
            d = std::max(d, std::abs(a.amplitudes[i] - b.amplitudes[i]));
        return d;
    }

    void free_state(StateVector& s) {
        s.amplitudes.clear();
        s.amplitudes.shrink_to_fit();
    }

    struct Row {
        std::string circuit, variant, status;
        int n = 0;
        std::size_t gates = 0, gates_fused = 0;
        double median_ms = NAN, min_ms = NAN;
        GpuTimings gpu;            // medians of each phase (GPU variants only)
        bool has_gpu = false;
        double max_diff = NAN;
    };

    void write_csv(const fs::path& path, const std::vector<Row>& rows,
                   const std::string& label, const std::string& gpu, const std::string& dataset) {
        const bool fresh = !fs::exists(path) || fs::file_size(path) == 0;
        std::ofstream out(path, std::ios::app);
        if (!out) throw std::runtime_error("cannot write " + path.string());
        if (fresh)
            out << "label,gpu,dataset,circuit,n,gates,gates_fused,variant,median_ms,min_ms,"
                   "alloc_ms,h2d_ms,kernels_ms,d2h_ms,max_diff,status\n";
        auto num = [](double x) {
            if (std::isnan(x)) return std::string();
            char b[32];
            std::snprintf(b, sizeof b, "%.6g", x);
            return std::string(b);
        };
        for (const Row& r : rows) {
            out << label << ',' << '"' << gpu << '"' << ',' << dataset << ',' << r.circuit << ','
                << r.n << ',' << r.gates << ',' << r.gates_fused << ',' << r.variant << ','
                << num(r.median_ms) << ',' << num(r.min_ms) << ','
                << (r.has_gpu ? num(r.gpu.alloc_ms) : "") << ','
                << (r.has_gpu ? num(r.gpu.h2d_ms) : "") << ','
                << (r.has_gpu ? num(r.gpu.kernels_ms) : "") << ','
                << (r.has_gpu ? num(r.gpu.d2h_ms) : "") << ','
                << num(r.max_diff) << ',' << r.status << '\n';
        }
    }

} // namespace

int main(int argc, char** argv) {
    std::setvbuf(stdout, nullptr, _IOLBF, 0);   // line-buffered, so Slurm logs show progress
    const Args args = parse(argc, argv);

    const bool gpu_ok = Simulator(true, 0).uses_gpu();
    const std::string gpu = gpu_ok ? gpu_name() : "none";
    if (gpu_ok) Simulator(true, 0).execute(Circuit(1));   // warm-up: CUDA context creation
    else std::printf("No GPU available: GPU variants are recorded as no_gpu.\n");
    std::printf("GPU: %s\n", gpu.c_str());

    std::vector<Row> rows;
    for (const fs::path& file : circuit_files(args.dataset, args.max_circuits)) {
        const Circuit c = load(file);
        const std::size_t fused_gates = fuse_1q_gates(c).size();
        const std::string name = file.filename().string();
        std::printf("%s  n=%d  gates=%zu -> %zu after merging\n", name.c_str(), c.n, c.size(), fused_gates);

        std::optional<StateVector> reference;   // first completed result: cpu, or gpu above the CPU limit
        for (const std::string& v : args.variants) {
            Row r;
            r.circuit = name; r.variant = v; r.n = c.n;
            r.gates = c.size(); r.gates_fused = fused_gates;

            if (is_gpu_variant(v) && !gpu_ok) { r.status = "no_gpu"; rows.push_back(r); continue; }
            if (!is_gpu_variant(v) && c.n > args.cpu_max_qubits) { r.status = "skipped"; rows.push_back(r); continue; }

            const Simulator sim = make_simulator(v);
            std::vector<double> total, alloc, h2d, kern, d2h;
            StateVector out(0);
            try {
                for (int rep = 0; rep < args.repeats; ++rep) {
                    free_state(out);
                    StateVector in(c.n);                         // built outside the timer
                    const auto t0 = std::chrono::steady_clock::now();
                    out = sim.execute(c, std::move(in));
                    const auto t1 = std::chrono::steady_clock::now();
                    total.push_back(std::chrono::duration<double, std::milli>(t1 - t0).count());
                    if (is_gpu_variant(v) && (v != "hybrid" || c.n >= 14)) {
                        const GpuTimings g = last_gpu_timings();
                        alloc.push_back(g.alloc_ms); h2d.push_back(g.h2d_ms);
                        kern.push_back(g.kernels_ms); d2h.push_back(g.d2h_ms);
                    }
                }
            } catch (const std::exception& e) {
                r.status = std::string("error: ") + e.what();
                for (char& ch : r.status) if (ch == ',' || ch == '\n') ch = ';';
                std::printf("  %-9s %s\n", v.c_str(), r.status.c_str());
                rows.push_back(r);
                continue;
            }

            r.median_ms = median(total);
            r.min_ms = *std::min_element(total.begin(), total.end());
            if (!alloc.empty()) {
                r.has_gpu = true;
                r.gpu = {median(alloc), median(h2d), median(kern), median(d2h)};
            }
            if (!reference) {
                reference = std::move(out);
                r.max_diff = 0;
            } else {
                r.max_diff = max_diff(*reference, out);
            }
            r.status = r.max_diff < 1e-9 ? "ok" : "MISMATCH";

            std::printf("  %-9s %12.3f ms", v.c_str(), r.median_ms);
            if (r.has_gpu)
                std::printf("   (malloc %.2f, copy in %.2f, kernels %.2f, copy out %.2f)",
                            r.gpu.alloc_ms, r.gpu.h2d_ms, r.gpu.kernels_ms, r.gpu.d2h_ms);
            std::printf("   max|diff| %.1e %s\n", r.max_diff, r.status == "ok" ? "" : "  <-- MISMATCH");
            rows.push_back(r);
        }
    }

    if (!args.csv.empty())
        write_csv(args.csv, rows, args.label, gpu, args.dataset.filename().string());

    for (const Row& r : rows)
        if (r.status == "MISMATCH") return 1;
    return 0;
}
