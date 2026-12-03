// src/cli/cost_model.hpp — the machine-dependent cost model behind the automatic choices of
// `check` and `sim`, and the calibration profiles that `qcanopy calibrate` writes.
//
// Every automatic choice (CPU or GPU, the Choi check or input states, whether to run the
// rewriter, CPU threads) comes from predicted times (common.hpp: predict_seconds and friends;
// check.hpp: plan_check). Those predictions use the constants below. The built-in values were
// measured on a Ryzen 7 9700X with an RTX 4070; `qcanopy calibrate` measures them on the
// current machine and saves a profile, which check and sim then load (load_cost_model).
//
// Not here, because they are the same on every machine: the tolerance and number of input
// states (statistical, from the equivalence testbench) and the policy ratios in check.hpp
// (how much time a proof is worth).

#pragma once

#include <cstdint>
#include <iosfwd>
#include <string>
#include <vector>

namespace qcanopy::cli {

    struct CostModel {
        // CPU simulator, single-threaded: seconds per gate per amplitude.
        double cpu_per_gate_amp = 1.5e-9;
        // CPU threads (OpenMP), inside each gate from split_min_qubits: each extra thread adds
        // cpu_thread_gain until memory bandwidth caps the speed-up, at cpu_max_speedup while the
        // state fits the last-level cache (up to cpu_cache_qubits) and cpu_max_speedup_large
        // above. On the 9700X: 3.0-3.7x at 8 threads up to 21 qubits (32 MB L3), 2.0-2.7x above.
        double cpu_thread_gain = 0.6;
        double cpu_max_speedup = 3.3;
        double cpu_max_speedup_large = 2.5;
        int cpu_cache_qubits = 21;
        int split_min_qubits = 14;   // Simulator::kParallelMinQubits
        int threads = 0;             // default thread count; 0 = Simulator::default_threads()

        // GPU simulator: a fixed cost per gate (kernel launch), a cost per gate per amplitude,
        // per call (transfers), once per process (CUDA context), and to probe for a GPU.
        double gpu_per_gate = 6e-6;
        double gpu_per_gate_amp = 9e-11;
        double gpu_per_check = 3e-3;
        double gpu_startup = 0.15;
        double gpu_probe = 0.065;

        // Python pair rewriter (guided mode): start-up, plus a cost per gate of both circuits.
        // Measured by `qcanopy calibrate` on the 9700X: 2k gates 0.42 s, 20k 2.2 s, 100k 12.0 s.
        double rewriter_start = 0.2;
        double rewriter_per_gate = 1.1e-4;
    };

    // What identifies a machine for a profile, plus what calibrate records about it.
    struct MachineInfo {
        std::string cpu;              // CPU model name ("" if unknown)
        int logical_cpus = 0;         // hardware threads
        int default_threads = 0;      // Simulator::default_threads() when calibrated
        int available_threads = 0;    // Simulator::max_threads() when calibrated (0: not recorded)
        std::uint64_t l3_bytes = 0;   // last-level cache, 0 if unknown
        bool openmp = false;
        bool cuda = false;
        std::string gpu;              // CUDA device name ("" if none or not asked)
    };

    // This machine. Asking for the GPU name starts CUDA, so only calibrate does (with_gpu).
    MachineInfo this_machine(bool with_gpu);

    // A held-out measurement compared with the fitted model's prediction.
    struct Validation {
        std::string what;
        double predicted = 0.0;
        double measured = 0.0;
    };

    struct Profile {
        CostModel model;
        MachineInfo machine;
        std::string created;          // UTC, ISO 8601
        std::string version;          // qcanopy version that wrote it
        bool quick = false;           // calibrate --quick (fewer, shorter measurements)
        std::vector<Validation> validation;
    };

    inline constexpr const char* kProfileSchema = "qcanopy-calibration/1";

    // JSON (schema qcanopy-calibration/1). read_profile throws std::runtime_error for anything
    // that is not a valid profile; model fields it does not find keep their built-in values.
    void write_profile(std::ostream& out, const Profile& profile);
    Profile read_profile(std::istream& in);

    // Where profiles live: $QCANOPY_PROFILE if set, else %APPDATA%\qcanopy\calibration.json on
    // Windows, $XDG_CONFIG_HOME/qcanopy/calibration.json or ~/.config/qcanopy/calibration.json
    // elsewhere. "" if none of those variables is set.
    std::string default_profile_path();

    // The model check and sim use.
    struct LoadedModel {
        CostModel model;              // the profile's, or the built-in one
        bool calibrated = false;      // a profile was loaded
        std::string path;             // the profile read, if any
        std::string warning;          // why a profile was not used ("" if fine or absent)
    };

    // explicit_path: --profile FILE ("" = default_profile_path()). use_profile = false is
    // --no-profile. A missing default file means the built-in model, silently. An unreadable or
    // invalid profile, or one made on another CPU, means the built-in model with a warning.
    // Throws std::runtime_error only for an explicit path that cannot be read or parsed.
    LoadedModel load_cost_model(const std::string& explicit_path, bool use_profile);

    // "0.0123" style text for reports (3 significant digits).
    std::string format_seconds(double s);

} // namespace qcanopy::cli
