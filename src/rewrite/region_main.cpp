#include "region_kernel.hpp"
#include <algorithm>
#include <atomic>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <mutex>
#include <numeric>
#include <queue>
#include <set>
#include <sstream>
#include <thread>
#include <tuple>

namespace qcanopy::regions {
struct Checked {
    Result search;
    double replay_seconds = 0;
};
struct WireEdge {
    int from, to, q;
    bool operator==(const WireEdge &other) const {
        return from == other.from && to == other.to && q == other.q;
    }
};
struct Stitched {
    int n = 0;
    std::vector<Gate> gates;
    std::vector<std::string> origin;
    std::vector<WireEdge> edges;
};

bool same_gates(const std::vector<Gate> &a, const std::vector<Gate> &b) {
    if (a.size() != b.size())
        return false;
    for (std::size_t i = 0; i < a.size(); ++i)
        if (a[i].id != b[i].id || a[i].atom != b[i].atom || a[i].q != b[i].q)
            return false;
    return true;
}

// No anchor search/ranking/BFS is reused here. Validate the supplied witness by
// exact token/port equality and every immediate internal wire connection.
std::vector<Gate> replay_events(const Region &region, const std::vector<Rule> &rules,
                                const std::vector<Event> &events) {
    auto state = region.gates;
    for (const auto &event : events) {
        if (event.rule < 0 || event.rule >= int(rules.size()))
            throw std::invalid_argument("certificate rule index");
        const auto &rule = rules[event.rule];
        if (event.ports.size() != std::size_t(rule.width) || event.matched.size() != rule.pattern.size())
            throw std::invalid_argument("certificate dimensions");
        std::set<int> ports(event.ports.begin(), event.ports.end());
        if (ports.size() != event.ports.size() || *ports.begin() < 0 || *ports.rbegin() >= region.n)
            throw std::invalid_argument("certificate wire map");
        std::map<std::string, int> positions;
        for (int i = 0; i < int(state.size()); ++i)
            if (!positions.emplace(state[i].id, i).second)
                throw std::invalid_argument("duplicate native gate ID");
        if (positions.count(event.emitted))
            throw std::invalid_argument("certificate gate ID collision");
        std::vector<int> found;
        std::set<int> unique;
        for (auto &id : event.matched) {
            auto it = positions.find(id);
            if (it == positions.end() || !unique.insert(it->second).second)
                throw std::invalid_argument("certificate occurrence");
            found.push_back(it->second);
        }
        Adj prev, next;
        adjacency(state, region.n, prev, next);
        for (int p = 0; p < int(found.size()); ++p) {
            const auto &expected = rule.pattern[p];
            const auto &actual = state[found[p]];
            if (expected.atom != actual.atom || expected.q.size() != actual.q.size())
                throw std::invalid_argument("certificate atom mismatch");
            for (int k = 0; k < int(expected.q.size()); ++k)
                if (event.ports[expected.q[k]] != actual.q[k])
                    throw std::invalid_argument("certificate port order");
            for (int q : expected.q) {
                int after = rule.next[p][q];
                if (after >= 0 && next[found[p]][event.ports[q]] != found[after])
                    throw std::invalid_argument("certificate skips wire interaction");
            }
        }
        std::vector<int> qs;
        for (int q : rule.output)
            qs.push_back(event.ports[q]);
        std::vector<Gate> changed;
        if (!replace(state, next, found, {event.emitted, rule.atom, qs}, changed))
            throw std::invalid_argument("certificate creates cyclic cut");
        state = std::move(changed);
    }
    std::set<int> before, after;
    for (auto &g : region.gates)
        for (int q : g.q)
            before.insert(q);
    for (auto &g : state)
        for (int q : g.q)
            after.insert(q);
    if (before != after)
        throw std::invalid_argument("region wire interface changed");
    return state;
}

std::string stitched_id(std::size_t index) {
    std::ostringstream out;
    out << "@stitched:" << std::setfill('0') << std::setw(12) << index;
    return out.str();
}

Stitched stitch(const std::vector<Region> &regions, const std::vector<Checked> &checked) {
    Stitched out;
    if (!regions.empty())
        out.n = regions[0].n;
    std::vector<int> last(out.n, -1);
    for (std::size_t r = 0; r < regions.size(); ++r) {
        if (regions[r].id != int(r) || regions[r].n != out.n)
            throw std::invalid_argument("region interface ordering");
        for (const auto &g : checked[r].search.gates) {
            int i = int(out.gates.size());
            out.gates.push_back({stitched_id(i), g.atom, g.q});
            out.origin.push_back(g.id);
            for (int q : g.q) {
                if (last[q] >= 0)
                    out.edges.push_back({last[q], i, q});
                last[q] = i;
            }
        }
    }
    std::sort(out.edges.begin(), out.edges.end(),
              [](auto &a, auto &b) { return std::tie(a.from, a.to, a.q) < std::tie(b.from, b.to, b.q); });
    // Verify immediate per-wire chains and a valid global topological order.
    Adj prev, next;
    adjacency(out.gates, out.n, prev, next);
    std::vector<WireEdge> reference;
    for (int i = 0; i < int(out.gates.size()); ++i)
        for (int q : out.gates[i].q)
            if (next[i][q] >= 0)
                reference.push_back({i, next[i][q], q});
    std::sort(reference.begin(), reference.end(),
              [](auto &a, auto &b) { return std::tie(a.from, a.to, a.q) < std::tie(b.from, b.to, b.q); });
    if (reference != out.edges)
        throw std::invalid_argument("stitched wire chains differ");
    for (auto &e : out.edges)
        if (e.from >= e.to)
            throw std::invalid_argument("stitched cycle");
    return out;
}

Event parse_event(const j::Value &x) {
    Event e;
    e.rule = x.field("rule").integer(10000000);
    e.emitted = x.field("emitted").str();
    e.ports = ints(x.field("ports"));
    for (auto &g : x.field("matched").items())
        e.matched.push_back(g.str());
    return e;
}

void write_output(const char *path, const std::vector<Region> &regions, const std::vector<Checked> &checked,
                  const Stitched &assembled, int active_threads, double decode, double work,
                  double assembly) {
    std::ofstream out(path);
    j::numbers(out);
    double replay_cpu = 0, search_cpu = 0;
    for (auto &c : checked) {
        replay_cpu += c.replay_seconds;
        search_cpu += c.search.seconds;
    }
    out << "{\"schema\":\"qregion-result/1\",\"decode_seconds\":" << decode << ",\"kernel_seconds\":" << work
        << ",\"assembly_seconds\":" << assembly << ",\"replay_cpu_seconds\":" << replay_cpu
        << ",\"search_cpu_seconds\":" << search_cpu << ",\"threads\":" << active_threads
        << ",\"verified\":true,\"regions\":[";
    for (int i = 0; i < int(checked.size()); ++i) {
        const auto &c = checked[i];
        const auto &r = c.search;
        if (i)
            out << ',';
        out << "{\"id\":" << regions[i].id << ",\"seconds\":" << r.seconds
            << ",\"replay_seconds\":" << c.replay_seconds << ",\"attempts\":" << r.attempts
            << ",\"reads\":" << r.reads << ",\"rejected_cycles\":" << r.rejected_cycles
            << ",\"limited\":" << (r.limited ? "true" : "false") << ",\"order\":[";
        for (int k = 0; k < int(r.gates.size()); ++k)
            out << (k ? "," : "") << j::quote(r.gates[k].id);
        out << "],\"events\":[";
        for (int k = 0; k < int(r.events.size()); ++k) {
            auto &e = r.events[k];
            if (k)
                out << ',';
            out << "{\"rule\":" << e.rule << ",\"emitted\":" << j::quote(e.emitted) << ",\"ports\":";
            out_ints(out, e.ports);
            out << ",\"matched\":[";
            for (int h = 0; h < int(e.matched.size()); ++h)
                out << (h ? "," : "") << j::quote(e.matched[h]);
            out << "]}";
        }
        out << "]}";
    }
    out << "],\"stitched\":{\"num_qubits\":" << assembled.n << ",\"nodes\":[";
    for (int i = 0; i < int(assembled.gates.size()); ++i) {
        auto &g = assembled.gates[i];
        if (i)
            out << ',';
        out << "{\"id\":" << j::quote(g.id) << ",\"origin\":" << j::quote(assembled.origin[i])
            << ",\"atom\":" << g.atom << ",\"qubits\":";
        out_ints(out, g.q);
        out << '}';
    }
    out << "],\"edges\":[";
    for (int i = 0; i < int(assembled.edges.size()); ++i) {
        auto &e = assembled.edges[i];
        if (i)
            out << ',';
        out << "[" << e.from << ',' << e.to << ',' << e.q << ']';
    }
    out << "]}}\n";
    if (!out)
        throw std::runtime_error("native output write failed");
}

} // namespace qcanopy::regions

int main(int argc, char **argv) {
    using namespace qcanopy::regions;
    try {
        bool verify_only = argc == 4 && std::string(argv[1]) == "--verify";
        if (argc != 3 && !verify_only)
            throw std::invalid_argument("request.json output.json OR --verify "
                                        "request.json saved-output.json");
        auto start = Clock::now();
        std::ifstream in(argv[verify_only ? 2 : 1]);
        auto request = j::Parser(in).parse();
        if (request.field("schema").str() != "qregion-request/1")
            throw std::invalid_argument("expected qregion-request/1");
        int threads = request.field("threads").integer(64);
        if (threads < 1)
            throw std::invalid_argument("positive threads required");
        int max_steps = request.field("max_steps").integer(100000);
        long max_attempts = request.field("max_attempts").integer(1000000000);
        if (max_steps < 1 || max_attempts < 1)
            throw std::invalid_argument("positive work limits required");
        std::vector<Rule> rules;
        std::map<int, std::vector<int>> by_seed;
        for (auto &x : request.field("rules").items()) {
            Rule r;
            r.width = x.field("width").integer(32);
            r.seed = x.field("seed").integer(10000);
            r.atom = x.field("atom").integer(100000000);
            r.output = ints(x.field("output"));
            for (auto &g : x.field("pattern").items())
                r.pattern.push_back(gate(g));
            if (r.width < 1 || r.seed >= int(r.pattern.size()))
                throw std::invalid_argument("invalid native rule");
            std::set<int> ports(r.output.begin(), r.output.end());
            if (r.output.size() != std::size_t(r.width) || ports.size() != std::size_t(r.width) ||
                *ports.begin() != 0 || *ports.rbegin() != r.width - 1)
                throw std::invalid_argument("rule output must preserve all ports");
            adjacency(r.pattern, r.width, r.prev, r.next);
            by_seed[r.pattern[r.seed].atom].push_back(int(rules.size()));
            rules.push_back(std::move(r));
        }
        std::vector<Region> regions;
        std::set<std::string> original_ids;
        for (auto &x : request.field("regions").items()) {
            Region r;
            r.id = x.field("id").integer(100000000);
            r.n = x.field("qubits").integer(1024);
            if (r.n < 1)
                throw std::invalid_argument("invalid region width");
            for (auto &xg : x.field("gates").items()) {
                auto g = gate(xg);
                std::set<int> qs(g.q.begin(), g.q.end());
                if (g.q.empty() || qs.size() != g.q.size() || *qs.begin() < 0 || *qs.rbegin() >= r.n ||
                    !original_ids.insert(g.id).second)
                    throw std::invalid_argument("invalid region gate");
                r.gates.push_back(std::move(g));
            }
            regions.push_back(std::move(r));
        }
        double decode = std::chrono::duration<double>(Clock::now() - start).count();
        std::vector<Checked> checked(regions.size());
        if (verify_only) {
            std::ifstream saved(argv[3]);
            auto output = j::Parser(saved).parse();
            auto &entries = output.field("regions").items();
            if (entries.size() != regions.size())
                throw std::invalid_argument("saved region count");
            for (int i = 0; i < int(entries.size()); ++i) {
                if (entries[i].field("id").integer(100000000) != i)
                    throw std::invalid_argument("saved region order");
                auto &c = checked[i];
                for (auto &e : entries[i].field("events").items())
                    c.search.events.push_back(parse_event(e));
                c.search.gates = replay_events(regions[i], rules, c.search.events);
                auto &order = entries[i].field("order").items();
                if (order.size() != c.search.gates.size())
                    throw std::invalid_argument("saved order cardinality");
                for (int k = 0; k < int(order.size()); ++k)
                    if (order[k].str() != c.search.gates[k].id)
                        throw std::invalid_argument("saved order changed");
            }
            auto expected = stitch(regions, checked);
            const auto &body = output.field("stitched");
            auto &nodes = body.field("nodes").items();
            auto &edges = body.field("edges").items();
            if (body.field("num_qubits").integer(1024) != expected.n ||
                nodes.size() != expected.gates.size() || edges.size() != expected.edges.size())
                throw std::invalid_argument("saved stitched dimensions");
            for (int i = 0; i < int(nodes.size()); ++i) {
                auto &n = nodes[i];
                auto &g = expected.gates[i];
                if (n.field("id").str() != g.id || n.field("origin").str() != expected.origin[i] ||
                    n.field("atom").integer(100000000) != g.atom || ints(n.field("qubits")) != g.q)
                    throw std::invalid_argument("saved stitched node changed");
            }
            for (int i = 0; i < int(edges.size()); ++i) {
                auto v = ints(edges[i]);
                auto e = expected.edges[i];
                if (v != std::vector<int>{e.from, e.to, e.q})
                    throw std::invalid_argument("saved stitched edge changed");
            }
            std::cout << "{\"verified\":true}\n";
            return 0;
        }
        auto tick = Clock::now();
        std::atomic<std::size_t> cursor{0};
        std::exception_ptr error;
        std::mutex mu;
        auto work = [&]() {
            try {
                while (true) {
                    auto i = cursor.fetch_add(1);
                    if (i >= regions.size())
                        break;
                    auto &c = checked[i];
                    c.search = rewrite(regions[i], rules, by_seed, max_steps, max_attempts);
                    auto t = Clock::now();
                    auto replayed = replay_events(regions[i], rules, c.search.events);
                    if (!same_gates(replayed, c.search.gates))
                        throw std::invalid_argument("native replay differs from search");
                    c.replay_seconds = std::chrono::duration<double>(Clock::now() - t).count();
                }
            } catch (...) {
                std::lock_guard<std::mutex> lock(mu);
                if (!error)
                    error = std::current_exception();
            }
        };
        int actual = std::min<int>(threads, regions.size());
        if (actual <= 1)
            work();
        else {
            std::vector<std::thread> pool;
            for (int i = 0; i < actual; ++i)
                pool.emplace_back(work);
            for (auto &t : pool)
                t.join();
        }
        if (error)
            std::rethrow_exception(error);
        double kernel = std::chrono::duration<double>(Clock::now() - tick).count();
        tick = Clock::now();
        auto assembled = stitch(regions, checked);
        double assembly = std::chrono::duration<double>(Clock::now() - tick).count();
        write_output(argv[2], regions, checked, assembled, actual, decode, kernel, assembly);
        return 0;
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
