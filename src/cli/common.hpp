// src/cli/common.hpp — pieces shared by every `qcanopy` subcommand.
//
// Exit status, unless a command's help says otherwise: 0 success, 2 usage, parse or I/O error.
// Circuit files are OpenQASM 3.0 or 2.0 (parser.hpp; the version line decides), or JSON IR v1
// (dataset_io.hpp) when the name ends in ".json".

#pragma once

#include "qcanopy/ir.hpp"

#include <cstddef>
#include <cstdint>
#include <functional>
#include <initializer_list>
#include <iosfwd>
#include <map>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

namespace qcanopy::cli {

    inline constexpr int kExitOk = 0;
    inline constexpr int kExitEquivalent = 0;
    inline constexpr int kExitNotEquivalent = 1;
    inline constexpr int kExitError = 2;

    // Bad command line. what() is the message without the "qcanopy <command>:" prefix.
    class UsageError : public std::invalid_argument {
    public:
        using std::invalid_argument::invalid_argument;
    };

    // The arguments of one subcommand, split into flags, "--key value" options and positionals.
    // "--help" is always accepted and stops parsing (so it wins over later bad arguments).
    // Unknown, duplicate and value-less options throw UsageError.
    class Args {
    public:
        // argv[0] is the command name and is skipped.
        Args(int argc, const char* const* argv, std::initializer_list<const char*> flags,
             std::initializer_list<const char*> valued);

        bool help() const { return help_; }
        const std::vector<std::string>& positional() const { return positional_; }
        bool has(const std::string& key) const { return flags_.count(key) || values_.count(key); }
        std::optional<std::string> get(const std::string& key) const;

        // Throws UsageError unless there are between min and max positionals.
        void expect_positional(std::size_t min, std::size_t max, const char* what) const;

    private:
        bool help_ = false;
        std::vector<std::string> positional_;
        std::set<std::string> flags_;
        std::map<std::string, std::string> values_;
    };

    // Strict number parsing for option values; `key` names the option in the error.
    uint64_t parse_uint(const std::string& key, const std::string& s);
    double parse_real(const std::string& key, const std::string& s);

    enum class Format : uint8_t { Qasm, Ir };
    Format parse_format(const std::string& key, const std::string& s);   // "qasm" | "ir"

    // Which simulator backend to use (--device). Auto picks whichever the cost model below
    // predicts is faster, among the devices that are present.
    enum class Device : uint8_t { Auto, Gpu, Cpu };
    Device parse_device(const std::string& key, const std::string& s);   // "auto" | "gpu" | "cpu"
    const char* device_name(bool gpu);                                   // "gpu" | "cpu"

    // --threads: "auto" -> 0 (Simulator::default_threads()), else an integer >= 1. 1 turns CPU
    // multithreading off (for profiling); without OpenMP every value means 1.
    int parse_threads(const std::string& key, const std::string& s);

    // The allow_gpu flag for Simulator / EquivalenceChecker. Throws std::runtime_error for
    // Device::Gpu when no GPU can be used, saying whether CUDA support or a device is missing.
    bool allow_gpu(Device device);

    // ---- Simulation cost model (drives the automatic choices of `check` and `sim`) ----
    //
    // Fitted to the equivalence testbench (profiling/equiv on branch profile/qcanopy, run
    // Adrian-20261129-025433, experiment E4): single-threaded CPU simulator on a Ryzen 7 9700X,
    // CUDA simulator on an RTX 4070. Both grow linearly in gates and runs. The CPU also grows
    // linearly in amplitudes; the GPU has a fixed cost per gate (kernel launch) that dominates
    // below about 2^16 amplitudes. The fit is within about 30% from 2 to 24 qubits and 100 to
    // 10,000 gates. The model only ranks options, so other machines shift the crossovers
    // somewhat but every choice it makes stays correct.
    //
    // The two per-process GPU costs were measured with whole `qcanopy check` runs on a 4-qubit
    // pair (profiling/check on branch profile/qcanopy): 12.5 ms on the CPU, 79 ms when a GPU is
    // probed for but not used, 236 ms on the GPU.
    namespace cost {
        inline constexpr double kCpuPerGateAmp = 1.5e-9;   // s per gate per amplitude
        inline constexpr double kGpuPerGate = 6e-6;        // s per gate, independent of size
        inline constexpr double kGpuPerGateAmp = 9e-11;    // s per gate per amplitude
        inline constexpr double kGpuPerCheck = 3e-3;       // s per call (transfers, synchronization)
        inline constexpr double kGpuStartup = 0.15;        // s once per process (CUDA context)
        inline constexpr double kGpuProbe = 0.065;         // s to ask the driver whether a GPU exists
        // CPU multithreading (Simulator, OpenMP), measured with `qcanopy sim --threads N` on
        // the 9700X: inside each gate from Simulator::kParallelMinQubits, each extra thread
        // adds about kCpuThreadGain until memory bandwidth caps it: 3.0-3.7x at 8 threads while
        // the state fits the 32 MB L3 (up to kCpuCacheQubits), 2.0-2.7x above.
        inline constexpr double kCpuThreadGain = 0.6;        // speed-up per extra thread, before the cap
        inline constexpr double kCpuMaxSpeedup = 3.3;        // cap while the state fits the cache
        inline constexpr double kCpuMaxSpeedupLarge = 2.5;   // cap above kCpuCacheQubits
        inline constexpr int kCpuCacheQubits = 21;           // 2^21 x 16 bytes = 32 MiB
    }

    // Predicted speed-up of the CPU simulator with `threads` threads (resolved, >= 1) on
    // `runs` states of `qubits` qubits.
    double cpu_speedup(int threads, int qubits, std::size_t runs);

    // Predicted seconds to simulate `gates` gates on `runs` input states of `qubits` qubits,
    // including the GPU's start-up (a process makes one such prediction count). `threads` is
    // the CPU simulator's resolved thread count (Simulator::resolve_threads).
    double predict_seconds(int qubits, std::size_t gates, std::size_t runs, bool gpu, int threads = 1);

    // Whether probing for a GPU can pay for itself when the best CPU option is predicted to
    // take cpu_seconds: the GPU can never take less than its fixed costs, so below those the
    // probe alone would make the run slower.
    bool gpu_worth_probing(double cpu_seconds);

    // The device for that work: Gpu and Cpu are honoured (allow_gpu() checks Gpu first); Auto
    // picks the GPU iff gpu_present and the model predicts it is faster.
    bool choose_gpu(Device device, bool gpu_present, int qubits, std::size_t gates, std::size_t runs,
                    int threads = 1);

    // ---- Memory ----

    // Bytes of one state vector on q qubits (16 * 2^q).
    std::uint64_t state_bytes(int qubits);

    // Bytes this process can still allocate, as far as the OS says: the smallest of free RAM
    // (MemAvailable on Linux, available physical memory on Windows), the cgroup's memory
    // limit minus its usage, and the address-space limit (RLIMIT_AS) minus what is mapped.
    // nullopt when none of these can be read; callers then skip the check.
    std::optional<std::uint64_t> available_memory();

    // Throws std::runtime_error ("not enough memory: <what> needs X GiB, but only Y GiB is
    // available") if `bytes` exceeds available_memory().
    void require_memory(std::uint64_t bytes, const std::string& what);

    // "1.5 GiB" / "320 MiB".
    std::string format_bytes(std::uint64_t bytes);

    // Reads a circuit (see the header comment). Throws ParseError ("file:line:column: ...")
    // for bad QASM and std::runtime_error ("file: ...") otherwise.
    Circuit load_circuit(const std::string& path);

    // Writes c as OpenQASM 3.0 or JSON IR v1 (one object and a newline).
    void write_circuit(std::ostream& out, const Circuit& c, Format format);

    // s as a JSON string literal, quotes included.
    std::string json_string(const std::string& s);

    // Runs body, turning exceptions into a message on stderr and kExitError. `command` is the
    // name used in messages, e.g. "parse" or "rewrite peel".
    int guarded(const std::string& command, const std::function<int()>& body);

} // namespace qcanopy::cli
