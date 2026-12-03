#include "cost_model.hpp"

#include "json.hpp"   // src/generator: private strict JSON reader, quote(), numbers()
#include "qcanopy/sim.hpp"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdlib>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <stdexcept>
#include <thread>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#elif defined(__APPLE__)
#include <sys/sysctl.h>
#endif

namespace qcanopy::cli {

    namespace json = testgen::json;

    namespace {
        std::string trim(std::string s) {
            while (!s.empty() && std::isspace(static_cast<unsigned char>(s.back()))) s.pop_back();
            std::size_t i = 0;
            while (i < s.size() && std::isspace(static_cast<unsigned char>(s[i]))) ++i;
            return s.substr(i);
        }

        std::string cpu_name() {
#if defined(__linux__)
            std::ifstream in("/proc/cpuinfo");
            std::string line;
            while (std::getline(in, line))
                if (line.rfind("model name", 0) == 0) {
                    const auto colon = line.find(':');
                    if (colon != std::string::npos) return trim(line.substr(colon + 1));
                }
            return "";
#elif defined(_WIN32)
            char buf[256] = {};
            DWORD size = sizeof(buf);
            if (RegGetValueA(HKEY_LOCAL_MACHINE, "HARDWARE\\DESCRIPTION\\System\\CentralProcessor\\0",
                             "ProcessorNameString", RRF_RT_REG_SZ, nullptr, buf, &size) == ERROR_SUCCESS)
                return trim(buf);
            return "";
#elif defined(__APPLE__)
            char buf[256] = {};
            std::size_t size = sizeof(buf);
            if (sysctlbyname("machdep.cpu.brand_string", buf, &size, nullptr, 0) == 0) return trim(buf);
            return "";
#else
            return "";
#endif
        }

        std::uint64_t l3_bytes() {
#if defined(__linux__)
            std::uint64_t best = 0;
            for (int i = 0; i < 10; ++i) {
                const std::string dir = "/sys/devices/system/cpu/cpu0/cache/index" + std::to_string(i) + "/";
                std::ifstream level(dir + "level"), size(dir + "size");
                int lv = 0;
                std::string text;
                if (!(level >> lv) || !(size >> text) || lv < 3) continue;
                std::uint64_t v = std::strtoull(text.c_str(), nullptr, 10);
                if (!text.empty() && (text.back() == 'K' || text.back() == 'k')) v <<= 10;
                else if (!text.empty() && (text.back() == 'M' || text.back() == 'm')) v <<= 20;
                best = std::max(best, v);
            }
            return best;
#elif defined(_WIN32)
            DWORD len = 0;
            GetLogicalProcessorInformationEx(RelationCache, nullptr, &len);
            std::vector<char> buf(len);
            if (len == 0 || !GetLogicalProcessorInformationEx(
                    RelationCache, reinterpret_cast<SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*>(buf.data()), &len))
                return 0;
            std::uint64_t best = 0;
            for (DWORD off = 0; off < len;) {
                const auto* p = reinterpret_cast<const SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*>(buf.data() + off);
                if (p->Relationship == RelationCache && p->Cache.Level >= 3) best = std::max<std::uint64_t>(best, p->Cache.CacheSize);
                off += p->Size;
            }
            return best;
#elif defined(__APPLE__)
            std::uint64_t v = 0;
            std::size_t size = sizeof(v);
            return sysctlbyname("hw.l3cachesize", &v, &size, nullptr, 0) == 0 ? v : 0;
#else
            return 0;
#endif
        }

        // A positive, finite number from an optional object field.
        void read_positive(const json::Value& obj, const char* key, double& out) {
            if (!obj.object.count(key)) return;
            const double v = obj.field(key).real();
            if (!(v > 0.0) || !std::isfinite(v)) throw std::runtime_error(std::string("model.") + key + " must be positive");
            out = v;
        }

        void read_int(const json::Value& obj, const char* key, int lo, int hi, int& out) {
            if (!obj.object.count(key)) return;
            const int v = obj.field(key).integer(hi);
            if (v < lo) throw std::runtime_error(std::string("model.") + key + " out of range");
            out = v;
        }

        std::string read_string(const json::Value& obj, const char* key) {
            return obj.object.count(key) ? obj.field(key).str() : std::string();
        }

        std::string utc_now() {
            const std::time_t t = std::time(nullptr);
            std::tm tm{};
#if defined(_WIN32)
            gmtime_s(&tm, &t);
#else
            gmtime_r(&t, &tm);
#endif
            char buf[32];
            std::strftime(buf, sizeof(buf), "%Y-%m-%dT%H:%M:%SZ", &tm);
            return buf;
        }
    } // namespace

    MachineInfo this_machine(bool with_gpu) {
        MachineInfo m;
        m.cpu = cpu_name();
        m.logical_cpus = static_cast<int>(std::thread::hardware_concurrency());
        m.default_threads = Simulator::default_threads();
        m.available_threads = Simulator::max_threads();
        m.l3_bytes = l3_bytes();
        m.openmp = Simulator::built_with_openmp();
        m.cuda = Simulator::built_with_cuda();
        if (with_gpu) m.gpu = Simulator::gpu_name();
        return m;
    }

    void write_profile(std::ostream& out, const Profile& p) {
        json::numbers(out);
        const CostModel& m = p.model;
        const MachineInfo& h = p.machine;
        out << "{\n  \"schema\": " << json::quote(kProfileSchema)
            << ",\n  \"qcanopy_version\": " << json::quote(p.version)
            << ",\n  \"created\": " << json::quote(p.created.empty() ? utc_now() : p.created)
            << ",\n  \"quick\": " << (p.quick ? "true" : "false")
            << ",\n  \"machine\": {\"cpu\": " << json::quote(h.cpu) << ", \"logical_cpus\": " << h.logical_cpus
            << ", \"default_threads\": " << h.default_threads << ", \"available_threads\": " << h.available_threads
            << ", \"l3_bytes\": " << h.l3_bytes
            << ", \"openmp\": " << (h.openmp ? "true" : "false") << ", \"cuda\": " << (h.cuda ? "true" : "false")
            << ", \"gpu\": " << json::quote(h.gpu) << "}"
            << ",\n  \"model\": {"
            << "\n    \"cpu_per_gate_amp\": " << m.cpu_per_gate_amp
            << ",\n    \"cpu_thread_gain\": " << m.cpu_thread_gain
            << ",\n    \"cpu_max_speedup\": " << m.cpu_max_speedup
            << ",\n    \"cpu_max_speedup_large\": " << m.cpu_max_speedup_large
            << ",\n    \"cpu_cache_qubits\": " << m.cpu_cache_qubits
            << ",\n    \"split_min_qubits\": " << m.split_min_qubits
            << ",\n    \"threads\": " << m.threads
            << ",\n    \"gpu_per_gate\": " << m.gpu_per_gate
            << ",\n    \"gpu_per_gate_amp\": " << m.gpu_per_gate_amp
            << ",\n    \"gpu_per_check\": " << m.gpu_per_check
            << ",\n    \"gpu_startup\": " << m.gpu_startup
            << ",\n    \"gpu_probe\": " << m.gpu_probe
            << ",\n    \"rewriter_start\": " << m.rewriter_start
            << ",\n    \"rewriter_per_gate\": " << m.rewriter_per_gate
            << "\n  },\n  \"validation\": [";
        for (std::size_t i = 0; i < p.validation.size(); ++i) {
            const Validation& v = p.validation[i];
            out << (i ? "," : "") << "\n    {\"what\": " << json::quote(v.what) << ", \"predicted\": " << v.predicted
                << ", \"measured\": " << v.measured << "}";
        }
        out << (p.validation.empty() ? "" : "\n  ") << "]\n}\n";
    }

    Profile read_profile(std::istream& in) {
        try {
            const json::Value root = json::Parser(in).parse();
            if (root.field("schema").str() != kProfileSchema)
                throw std::runtime_error("not a " + std::string(kProfileSchema) + " profile");
            Profile p;
            p.version = read_string(root, "qcanopy_version");
            p.created = read_string(root, "created");
            if (root.object.count("quick")) p.quick = root.field("quick").number != 0;
            const json::Value& h = root.field("machine");
            p.machine.cpu = h.field("cpu").str();
            p.machine.logical_cpus = h.field("logical_cpus").integer(1 << 20);
            if (h.object.count("default_threads")) p.machine.default_threads = h.field("default_threads").integer(1 << 20);
            if (h.object.count("available_threads"))
                p.machine.available_threads = h.field("available_threads").integer(1 << 20);
            if (h.object.count("l3_bytes")) p.machine.l3_bytes = static_cast<std::uint64_t>(h.field("l3_bytes").real());
            if (h.object.count("openmp")) p.machine.openmp = h.field("openmp").number != 0;
            if (h.object.count("cuda")) p.machine.cuda = h.field("cuda").number != 0;
            p.machine.gpu = read_string(h, "gpu");

            const json::Value& m = root.field("model");
            CostModel& c = p.model;
            read_positive(m, "cpu_per_gate_amp", c.cpu_per_gate_amp);
            read_positive(m, "cpu_thread_gain", c.cpu_thread_gain);
            read_positive(m, "cpu_max_speedup", c.cpu_max_speedup);
            read_positive(m, "cpu_max_speedup_large", c.cpu_max_speedup_large);
            read_int(m, "cpu_cache_qubits", 1, 64, c.cpu_cache_qubits);
            read_int(m, "split_min_qubits", 1, 64, c.split_min_qubits);
            read_int(m, "threads", 0, 4096, c.threads);
            read_positive(m, "gpu_per_gate", c.gpu_per_gate);
            read_positive(m, "gpu_per_gate_amp", c.gpu_per_gate_amp);
            read_positive(m, "gpu_per_check", c.gpu_per_check);
            read_positive(m, "gpu_startup", c.gpu_startup);
            read_positive(m, "gpu_probe", c.gpu_probe);
            read_positive(m, "rewriter_start", c.rewriter_start);
            read_positive(m, "rewriter_per_gate", c.rewriter_per_gate);

            if (root.object.count("validation"))
                for (const auto& v : root.field("validation").items())
                    p.validation.push_back({v.field("what").str(), v.field("predicted").real(), v.field("measured").real()});
            return p;
        } catch (const std::runtime_error&) {
            throw;
        } catch (const std::exception& e) {
            throw std::runtime_error(e.what());
        }
    }

    std::string default_profile_path() {
        const auto env = [](const char* name) -> std::string {
            const char* v = std::getenv(name);
            return v && *v ? v : "";
        };
        if (const std::string p = env("QCANOPY_PROFILE"); !p.empty()) return p;
        namespace fs = std::filesystem;
#if defined(_WIN32)
        if (const std::string d = env("APPDATA"); !d.empty()) return (fs::path(d) / "qcanopy" / "calibration.json").string();
#else
        if (const std::string d = env("XDG_CONFIG_HOME"); !d.empty())
            return (fs::path(d) / "qcanopy" / "calibration.json").string();
        if (const std::string d = env("HOME"); !d.empty())
            return (fs::path(d) / ".config" / "qcanopy" / "calibration.json").string();
#endif
        return "";
    }

    LoadedModel load_cost_model(const std::string& explicit_path, bool use_profile) {
        LoadedModel out;
        if (!use_profile) return out;
        const bool chosen = !explicit_path.empty() || std::getenv("QCANOPY_PROFILE");
        const std::string path = explicit_path.empty() ? default_profile_path() : explicit_path;
        if (path.empty()) return out;

        std::error_code ec;
        if (!std::filesystem::is_regular_file(path, ec)) {
            if (!explicit_path.empty()) throw std::runtime_error(path + ": no such profile");
            if (chosen) out.warning = "profile " + path + " (QCANOPY_PROFILE) not found; using the built-in cost model";
            return out;
        }
        Profile p;
        try {
            std::ifstream in(path, std::ios::binary);
            p = read_profile(in);
        } catch (const std::exception& e) {
            if (!explicit_path.empty()) throw std::runtime_error(path + ": " + e.what());
            out.warning = "ignoring profile " + path + " (" + e.what() + "); using the built-in cost model";
            return out;
        }
        const MachineInfo here = this_machine(false);
        if (p.machine.cpu != here.cpu || p.machine.logical_cpus != here.logical_cpus) {
            out.warning = "ignoring profile " + path + ": it was made on " + p.machine.cpu + " (" +
                          std::to_string(p.machine.logical_cpus) + " threads), this is " + here.cpu + " (" +
                          std::to_string(here.logical_cpus) + " threads); run 'qcanopy calibrate' again";
            return out;
        }
        out.model = p.model;
        out.calibrated = true;
        out.path = path;
        return out;
    }

    std::string format_seconds(double s) {
        std::ostringstream o;
        o.imbue(std::locale::classic());
        if (s >= 1.0) o << std::fixed << std::setprecision(s >= 100 ? 0 : s >= 10 ? 1 : 2) << s << " s";
        else if (s >= 1e-3) o << std::fixed << std::setprecision(s >= 0.1 ? 0 : 1) << s * 1e3 << " ms";
        else if (s >= 1e-6) o << std::fixed << std::setprecision(s >= 1e-4 ? 0 : 1) << s * 1e6 << " us";
        else o << std::fixed << std::setprecision(1) << s * 1e9 << " ns";
        return o.str();
    }

} // namespace qcanopy::cli
