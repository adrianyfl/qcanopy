#include "region_kernel.hpp"
#include <algorithm>
#include <atomic>
#include <fstream>
#include <iostream>
#include <mutex>
#include <numeric>
#include <queue>
#include <set>
#include <thread>
#include <tuple>

namespace qcanopy::regions {
std::vector<int> ints(const j::Value &x) {
    std::vector<int> a;
    for (auto &v : x.items())
        a.push_back(v.integer(100000000));
    return a;
}
Gate gate(const j::Value &x) {
    return {x.field("id").str(), x.field("atom").integer(100000000), ints(x.field("qubits"))};
}
void adjacency(const std::vector<Gate> &gs, int n, Adj &prev, Adj &next) {
    prev.assign(gs.size(), std::vector<int>(n, -1));
    next = prev;
    std::vector<int> last(n, -1);
    for (int i = 0; i < int(gs.size()); ++i)
        for (int q : gs[i].q) {
            if (q < 0 || q >= n)
                throw std::invalid_argument("wire outside region");
            prev[i][q] = last[q];
            if (last[q] >= 0)
                next[last[q]][q] = i;
            last[q] = i;
        }
}

bool match(const Rule &rule, int anchor, const std::vector<int> &ports, const std::vector<Gate> &gs,
           const Adj &prev, const Adj &next, std::vector<int> &found, long &reads) {
    found.assign(rule.pattern.size(), -1);
    std::vector<int> reverse(gs.size(), -1);
    std::queue<std::pair<int, int>> queue;
    queue.push({rule.seed, anchor});
    while (!queue.empty()) {
        auto [p, a] = queue.front();
        queue.pop();
        if (a < 0)
            return false;
        if (found[p] >= 0) {
            if (found[p] != a)
                return false;
            continue;
        }
        if (reverse[a] >= 0)
            return false;
        const auto &expected = rule.pattern[p];
        const auto &actual = gs[a];
        ++reads;
        if (expected.atom != actual.atom || expected.q.size() != actual.q.size())
            return false;
        for (int k = 0; k < int(expected.q.size()); ++k)
            if (ports[expected.q[k]] != actual.q[k])
                return false;
        found[p] = a;
        reverse[a] = p;
        for (int q : expected.q) {
            if (rule.prev[p][q] >= 0)
                queue.push({rule.prev[p][q], prev[a][ports[q]]});
            if (rule.next[p][q] >= 0)
                queue.push({rule.next[p][q], next[a][ports[q]]});
        }
    }
    return std::all_of(found.begin(), found.end(), [](int x) { return x >= 0; });
}

// Collapse all matched nodes to a macro with EVERY original external wire arc.
// A cycle means the proposed replacement cannot occupy one legal cut.
bool replace(const std::vector<Gate> &old, const Adj &next, const std::vector<int> &found,
             const Gate &replacement, std::vector<Gate> &output) {
    std::vector<int> map(old.size(), -1);
    std::vector<bool> removed(old.size(), false);
    for (int g : found)
        removed[g] = true;
    std::vector<Gate> nodes;
    std::vector<int> priority;
    for (int i = 0; i < int(old.size()); ++i)
        if (!removed[i]) {
            map[i] = int(nodes.size());
            nodes.push_back(old[i]);
            priority.push_back(i);
        }
    int macro = int(nodes.size());
    nodes.push_back(replacement);
    priority.push_back(*std::min_element(found.begin(), found.end()));
    for (int g : found)
        map[g] = macro;
    std::vector<std::set<int>> edges(nodes.size());
    std::vector<int> indegree(nodes.size());
    for (int i = 0; i < int(old.size()); ++i)
        for (int q : old[i].q) {
            int to = next[i][q];
            if (to >= 0 && map[i] != map[to] && edges[map[i]].insert(map[to]).second)
                ++indegree[map[to]];
        }
    using Ready = std::pair<int, int>;
    std::priority_queue<Ready, std::vector<Ready>, std::greater<Ready>> ready;
    for (int i = 0; i < int(nodes.size()); ++i)
        if (!indegree[i])
            ready.push({priority[i], i});
    output.clear();
    while (!ready.empty()) {
        int i = ready.top().second;
        ready.pop();
        output.push_back(nodes[i]);
        for (int to : edges[i])
            if (--indegree[to] == 0)
                ready.push({priority[to], to});
    }
    return output.size() == nodes.size();
}

Result rewrite(const Region &region, const std::vector<Rule> &rules,
               const std::map<int, std::vector<int>> &by_seed, int max_steps, long max_attempts) {
    auto start = Clock::now();
    Result result;
    result.gates = region.gates;
    for (int step = 0; step < max_steps; ++step) {
        Adj prev, next;
        adjacency(result.gates, region.n, prev, next);
        std::set<int> used_wires;
        for (auto &g : result.gates)
            for (int q : g.q)
                used_wires.insert(q);
        bool has = false;
        std::tuple<int, int, int, std::vector<int>> best_key;
        Event best_event;
        std::vector<Gate> best_gates;
        for (int a = 0; a < int(result.gates.size()) && !result.limited; ++a) {
            auto candidates = by_seed.find(result.gates[a].atom);
            if (candidates == by_seed.end())
                continue;
            for (int ri : candidates->second) {
                const auto &rule = rules[ri];
                const auto &seed = rule.pattern[rule.seed];
                if (seed.q.size() != result.gates[a].q.size())
                    continue;
                std::vector<int> ports(rule.width, -1);
                std::set<int> taken;
                for (int k = 0; k < int(seed.q.size()); ++k) {
                    ports[seed.q[k]] = result.gates[a].q[k];
                    taken.insert(result.gates[a].q[k]);
                }
                std::vector<int> missing;
                for (int q = 0; q < rule.width; ++q)
                    if (ports[q] < 0)
                        missing.push_back(q);
                if (missing.size() > 1)
                    throw std::invalid_argument("unsupported unbound rule ports");
                std::vector<int> choices;
                if (missing.empty())
                    choices.push_back(-1);
                else
                    for (int q : used_wires)
                        if (!taken.count(q))
                            choices.push_back(q);
                for (int choice : choices) {
                    if (result.attempts >= max_attempts) {
                        result.limited = true;
                        break;
                    }
                    ++result.attempts;
                    if (choice >= 0)
                        ports[missing[0]] = choice;
                    std::vector<int> found;
                    if (!match(rule, a, ports, result.gates, prev, next, found, result.reads))
                        continue;
                    int gain = int(found.size()) - 1;
                    if (gain <= 0)
                        continue;
                    auto key = std::make_tuple(gain, -a, -ri, ports);
                    if (has && key <= best_key)
                        continue;
                    std::string id = "@region" + std::to_string(region.id) + ":" + std::to_string(step);
                    while (std::any_of(result.gates.begin(), result.gates.end(),
                                       [&](auto &g) { return g.id == id; }))
                        id += 'x';
                    std::vector<int> qs;
                    for (int q : rule.output)
                        qs.push_back(ports[q]);
                    std::vector<Gate> changed;
                    if (!replace(result.gates, next, found, {id, rule.atom, qs}, changed)) {
                        ++result.rejected_cycles;
                        continue;
                    }
                    Event event{ri, id, ports, {}};
                    for (int g : found)
                        event.matched.push_back(result.gates[g].id);
                    has = true;
                    best_key = key;
                    best_event = std::move(event);
                    best_gates = std::move(changed);
                }
                if (result.limited)
                    break;
            }
        }
        if (!has)
            break;
        result.gates = std::move(best_gates);
        result.events.push_back(std::move(best_event));
        if (result.limited)
            break;
        if (step + 1 == max_steps)
            result.limited = true;
    }
    result.seconds = std::chrono::duration<double>(Clock::now() - start).count();
    return result;
}

void out_ints(std::ostream &out, const std::vector<int> &xs) {
    out << '[';
    for (int i = 0; i < int(xs.size()); ++i)
        out << (i ? "," : "") << xs[i];
    out << ']';
}

} // namespace qcanopy::regions
