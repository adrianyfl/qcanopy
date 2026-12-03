#include "common.hpp"

#include "json.hpp"                // src/generator: json::quote
#include "qcanopy/dataset_io.hpp"  // read_ir, write_ir, write_qasm
#include "qcanopy/parser.hpp"
#include "qcanopy/sim.hpp"

#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <locale>
#include <new>
#include <sstream>

#if defined(__linux__)
#include <sys/resource.h>
#include <unistd.h>
#elif defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#endif

namespace qcanopy::cli {

    Args::Args(int argc, const char* const* argv, std::initializer_list<const char*> flags,
               std::initializer_list<const char*> valued) {
        const std::set<std::string> flag_set(flags.begin(), flags.end());
        const std::set<std::string> valued_set(valued.begin(), valued.end());
        for (int i = 1; i < argc; ++i) {
            const std::string key = argv[i];
            if (key == "--help" || key == "-h") { help_ = true; return; }
            if (key.size() < 2 || key.rfind("--", 0) != 0) { positional_.push_back(key); continue; }
            if (has(key)) throw UsageError("duplicate option " + key);
            if (flag_set.count(key)) { flags_.insert(key); continue; }
            if (!valued_set.count(key)) throw UsageError("unknown option " + key);
            if (i + 1 == argc) throw UsageError("missing value for " + key);
            values_[key] = argv[++i];
        }
    }

    std::optional<std::string> Args::get(const std::string& key) const {
        const auto it = values_.find(key);
        if (it == values_.end()) return std::nullopt;
        return it->second;
    }

    void Args::expect_positional(std::size_t min, std::size_t max, const char* what) const {
        const std::size_t n = positional_.size();
        if (n >= min && n <= max) return;
        throw UsageError(std::string("expected ") + what + ", got " + std::to_string(n) + " argument" +
                         (n == 1 ? "" : "s"));
    }

    uint64_t parse_uint(const std::string& key, const std::string& s) {
        uint64_t out = 0;
        const auto r = std::from_chars(s.data(), s.data() + s.size(), out);
        if (s.empty() || r.ec != std::errc{} || r.ptr != s.data() + s.size())
            throw UsageError(key + " expects a non-negative integer, got '" + s + "'");
        return out;
    }

    double parse_real(const std::string& key, const std::string& s) {
        std::istringstream in(s);
        in.imbue(std::locale::classic());
        double out = 0.0;
        in >> std::noskipws >> out;
        if (!in || !in.eof() || !std::isfinite(out))
            throw UsageError(key + " expects a finite number, got '" + s + "'");
        return out;
    }

    Format parse_format(const std::string& key, const std::string& s) {
        if (s == "qasm") return Format::Qasm;
        if (s == "ir") return Format::Ir;
        throw UsageError(key + " expects qasm or ir, got '" + s + "'");
    }

    Device parse_device(const std::string& key, const std::string& s) {
        if (s == "auto") return Device::Auto;
        if (s == "gpu") return Device::Gpu;
        if (s == "cpu") return Device::Cpu;
        throw UsageError(key + " expects auto, gpu or cpu, got '" + s + "'");
    }

    const char* device_name(bool gpu) { return gpu ? "gpu" : "cpu"; }

    int parse_threads(const std::string& key, const std::string& s) {
        if (s == "auto") return 0;
        const uint64_t v = parse_uint(key, s);
        if (v < 1 || v > 4096) throw UsageError(key + " expects auto or a thread count from 1 to 4096, got '" + s + "'");
        return static_cast<int>(v);
    }

    bool allow_gpu(Device device) {
        if (device == Device::Cpu) return false;
        if (device == Device::Gpu && !Simulator::gpu_available())
            throw std::runtime_error(Simulator::built_with_cuda()
                ? "--device gpu: no CUDA GPU detected"
                : "--device gpu: this build has no CUDA support (CMake found no CUDA compiler); rebuild with CUDA or use --device cpu");
        return true;
    }

    double cpu_speedup(const CostModel& m, int threads, int qubits, std::size_t runs) {
        if (threads <= 1) return 1.0;
        if (qubits >= m.split_min_qubits)
            return std::min(qubits <= m.cpu_cache_qubits ? m.cpu_max_speedup : m.cpu_max_speedup_large,
                            1.0 + m.cpu_thread_gain * (threads - 1));
        // One state per thread: whole states in parallel, in rounds of `threads`.
        if (runs <= 1) return 1.0;
        const double rounds = std::ceil(static_cast<double>(runs) / threads);
        return static_cast<double>(runs) / rounds;
    }

    double predict_seconds(const CostModel& m, int qubits, std::size_t gates, std::size_t runs, bool gpu,
                           int threads) {
        const double amps = std::ldexp(1.0, qubits);
        const double work = static_cast<double>(gates) * static_cast<double>(runs);
        if (!gpu) return work * amps * m.cpu_per_gate_amp / cpu_speedup(m, threads, qubits, runs);
        return m.gpu_startup + m.gpu_per_check + work * (m.gpu_per_gate + amps * m.gpu_per_gate_amp);
    }

    bool gpu_worth_probing(const CostModel& m, double cpu_seconds, double gpu_seconds) {
        return cpu_seconds - gpu_seconds > m.gpu_probe;
    }

    int choose_threads(int threads_opt, const CostModel& m) {
        if (threads_opt > 0) return Simulator::resolve_threads(threads_opt);
        const char* env = std::getenv("OMP_NUM_THREADS");
        if ((env && *env) || m.threads <= 0) return Simulator::resolve_threads(0);
        return Simulator::resolve_threads(std::min(m.threads, Simulator::max_threads()));
    }

    std::uint64_t state_bytes(int qubits) { return std::uint64_t{16} << qubits; }

    namespace {
#if defined(__linux__)
        // First integer in a file, or nullopt ("max" in cgroup files reads as nullopt).
        std::optional<std::uint64_t> read_number(const std::filesystem::path& path) {
            std::ifstream in(path);
            std::uint64_t v = 0;
            if (in >> v) return v;
            return std::nullopt;
        }

        // The tightest cgroup v2 limit on this process: every ancestor's memory.max minus its
        // memory.current. In a container the process's cgroup is usually the root of the view.
        std::optional<std::uint64_t> cgroup_available() {
            std::ifstream self("/proc/self/cgroup");
            std::string line, rel;
            while (std::getline(self, line))
                if (line.rfind("0::", 0) == 0) rel = line.substr(3);
            const std::filesystem::path root = "/sys/fs/cgroup";
            std::filesystem::path dir = root;
            const std::filesystem::path sub = std::filesystem::path(rel).relative_path();
            if (!sub.empty()) dir /= sub;
            std::optional<std::uint64_t> best;
            for (;;) {
                const auto max = read_number(dir / "memory.max");
                const auto cur = read_number(dir / "memory.current");
                if (max && cur) {
                    const std::uint64_t left = *max > *cur ? *max - *cur : 0;
                    best = best ? std::min(*best, left) : left;
                }
                if (dir == root || dir.parent_path() == dir) break;
                dir = dir.parent_path();
            }
            return best;
        }
#endif
    } // namespace

    std::optional<std::uint64_t> available_memory() {
        std::optional<std::uint64_t> best;
        const auto take = [&](std::uint64_t v) { best = best ? std::min(*best, v) : v; };
#if defined(__linux__)
        {
            std::ifstream in("/proc/meminfo");
            std::string key;
            std::uint64_t kib = 0;
            std::string unit;
            while (in >> key >> kib >> unit)
                if (key == "MemAvailable:") { take(kib * 1024); break; }
        }
        if (const auto c = cgroup_available()) take(*c);
        rlimit lim{};
        if (getrlimit(RLIMIT_AS, &lim) == 0 && lim.rlim_cur != RLIM_INFINITY) {
            std::ifstream statm("/proc/self/statm");
            std::uint64_t pages = 0;
            statm >> pages;
            const std::uint64_t mapped = pages * static_cast<std::uint64_t>(sysconf(_SC_PAGESIZE));
            take(lim.rlim_cur > mapped ? lim.rlim_cur - mapped : 0);
        }
#elif defined(_WIN32)
        MEMORYSTATUSEX status{};
        status.dwLength = sizeof(status);
        if (GlobalMemoryStatusEx(&status)) take(status.ullAvailPhys);
#endif
        return best;
    }

    std::string format_bytes(std::uint64_t bytes) {
        std::ostringstream s;
        s.imbue(std::locale::classic());
        s << std::fixed << std::setprecision(1);
        if (bytes >= (std::uint64_t{1} << 30)) s << std::ldexp(static_cast<double>(bytes), -30) << " GiB";
        else s << std::setprecision(0) << std::ldexp(static_cast<double>(bytes), -20) << " MiB";
        return s.str();
    }

    void require_memory(std::uint64_t bytes, const std::string& what) {
        const auto avail = available_memory();
        if (avail && bytes > *avail)
            throw std::runtime_error("not enough memory: " + what + " needs " + format_bytes(bytes) +
                                     ", but only " + format_bytes(*avail) + " is available");
    }

    bool choose_gpu(const CostModel& m, Device device, bool gpu_present, int qubits, std::size_t gates,
                    std::size_t runs, int threads) {
        if (device != Device::Auto) return device == Device::Gpu;
        return gpu_present &&
               predict_seconds(m, qubits, gates, runs, true) < predict_seconds(m, qubits, gates, runs, false, threads);
    }

    Circuit load_circuit(const std::string& path) {
        if (std::filesystem::path(path).extension() != ".json") return parse_qasm_file(path);
        std::ifstream in(path, std::ios::binary);
        if (!in) throw std::runtime_error(path + ": cannot read file");
        try {
            return testgen::read_ir(in);
        } catch (const std::exception& e) {
            throw std::runtime_error(path + ": " + e.what());
        }
    }

    void write_circuit(std::ostream& out, const Circuit& c, Format format) {
        if (format == Format::Ir) testgen::write_ir(out, c);
        else testgen::write_qasm(out, c);
    }

    std::string json_string(const std::string& s) { return testgen::json::quote(s); }

    int guarded(const std::string& command, const std::function<int()>& body) {
        try {
            return body();
        } catch (const UsageError& e) {
            std::cerr << "qcanopy " << command << ": " << e.what() << "\nTry 'qcanopy " << command << " --help'.\n";
        } catch (const ParseError& e) {
            std::cerr << e.what() << "\n";  // already "file:line:column: message"
        } catch (const std::bad_alloc&) {
            std::cerr << "qcanopy " << command << ": out of memory\n";
        } catch (const std::exception& e) {
            std::cerr << "qcanopy " << command << ": " << e.what() << "\n";
        }
        return kExitError;
    }

} // namespace qcanopy::cli
