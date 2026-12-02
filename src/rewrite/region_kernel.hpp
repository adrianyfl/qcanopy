#pragma once
#include "json.hpp"
#include <chrono>
#include <map>
#include <ostream>
#include <string>
#include <vector>
namespace qcanopy::regions {
namespace j = qcanopy::testgen::json;
using Clock = std::chrono::steady_clock;
using Adj = std::vector<std::vector<int>>;
struct Gate {
    std::string id;
    int atom;
    std::vector<int> q;
};
struct Rule {
    int width, seed, atom;
    std::vector<int> output;
    std::vector<Gate> pattern;
    Adj prev, next;
};
struct Event {
    int rule;
    std::string emitted;
    std::vector<int> ports;
    std::vector<std::string> matched;
};
struct Region {
    int id, n;
    std::vector<Gate> gates;
};
struct Result {
    std::vector<Gate> gates;
    std::vector<Event> events;
    long attempts = 0, reads = 0, rejected_cycles = 0;
    double seconds = 0;
    bool limited = false;
};

std::vector<int> ints(const j::Value &x);
Gate gate(const j::Value &x);
void adjacency(const std::vector<Gate> &gs, int n, Adj &prev, Adj &next);
bool match(const Rule &, int anchor, const std::vector<int> &ports, const std::vector<Gate> &, const Adj &,
           const Adj &, std::vector<int> &found, long &reads);
bool replace(const std::vector<Gate> &, const Adj &, const std::vector<int> &, const Gate &,
             std::vector<Gate> &);
Result rewrite(const Region &, const std::vector<Rule> &, const std::map<int, std::vector<int>> &,
               int max_steps, long max_attempts);
void out_ints(std::ostream &, const std::vector<int> &);
} // namespace qcanopy::regions
