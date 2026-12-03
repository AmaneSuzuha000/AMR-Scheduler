#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <deque>
#include <future>
#include <iostream>
#include <numeric>
#include <queue>
#include <random>
#include <thread>
#include <tuple>
#include <vector>

using Clock = std::chrono::steady_clock;
constexpr int TicksPerSecond = 4, Travel = 8, Window = 3 * Travel;
constexpr int Horizon = 13, End = 120 * TicksPerSecond, NominalDwell = 8;
constexpr int K = 3, ExpansionCap = 72;
enum Arm { Orig, PlanOnly, ExecOnly, NoCone, WithCone, PBS, PIBT, PIE };

struct Graph {
    std::vector<std::array<int, 2>> xy;
    std::vector<std::vector<int>> adj, distance;
    explicit Graph(int topology) {
        constexpr int width = 24, height = 20;
        int vertex[width][height];
        for (int x = 0; x < width; ++x) for (int y = 0; y < height; ++y) {
            bool keep;
            if (topology == 0) {
                keep = y % 3 == 1 || x == 0 || x == 6 || x == 12 || x == 18 || x == 23;
            } else if (topology == 1) {
                const bool chamber = (y % 3 != 0 || x % 4 == 0 || y == 15);
                keep = x >= 10 && x <= 13 ? y == 5 || y == 15 : chamber;
            } else {
                const int level = std::min({x, width - 1 - x, y, height - 1 - y});
                keep = level % 3 == 1 || ((x == 5 || x == 11 || x == 18 || y == 9) && level >= 1);
            }
            vertex[x][y] = keep ? static_cast<int>(xy.size()) : -1;
            if (keep) xy.push_back({x, y});
        }
        adj.resize(xy.size());
        for (int u = 0; u < static_cast<int>(xy.size()); ++u) {
            const auto [x, y] = xy[u];
            for (auto [dx, dy] : {std::array<int,2>{1,0}, {-1,0}, {0,1}, {0,-1}}) {
                const int a = x + dx, b = y + dy;
                if (a >= 0 && a < width && b >= 0 && b < height && vertex[a][b] >= 0)
                    adj[u].push_back(vertex[a][b]);
            }
        }
        for (int s = 0; s < static_cast<int>(xy.size()); ++s) {
            auto& d = distance.emplace_back(xy.size(), 10000);
            std::queue<int> queue;
            d[s] = 0;
            queue.push(s);
            while (!queue.empty()) {
                const int u = queue.front();
                queue.pop();
                for (int v : adj[u]) if (d[v] == 10000) {
                    d[v] = d[u] + 1;
                    queue.push(v);
                }
            }
            assert(*std::max_element(d.begin(), d.end()) < 10000);
        }
    }
};

struct Job { int goal, release, due, dwell; };
struct Workload {
    std::vector<int> starts;
    std::vector<std::vector<Job>> jobs;
    std::vector<std::array<bool, End>> delay;
    uint64_t fingerprint = 1469598103934665603ULL;
    int offered = 0;
    Workload(const Graph& graph, int topology, int fleet, int sigma, int seed) {
        std::mt19937 rng(seed + 10103 * topology + 1009 * fleet);
        std::normal_distribution<double> gaussian;
        std::vector<int> candidates(graph.xy.size());
        std::iota(candidates.begin(), candidates.end(), 0);
        if (topology == 1) {
            candidates.erase(std::remove_if(candidates.begin(),candidates.end(),[&](int v) {
                const int x = graph.xy[v][0];
                return x >= 9 && x <= 14;
            }),candidates.end());
        }
        assert(static_cast<int>(candidates.size()) >= fleet);
        std::shuffle(candidates.begin(), candidates.end(), rng);
        starts.assign(candidates.begin(), candidates.begin() + fleet);
        auto mix = [&](int value) { fingerprint = (fingerprint ^ value) * 1099511628211ULL; };
        for (int r = 0; r < fleet; ++r) {
            const int phase = rng() % 25;
            int last = starts[r];
            mix(last);
            auto& row = jobs.emplace_back();
            for (int release = 0; release < End; release = release ? release + 136 : 136 + phase) {
                const bool cross = topology == 1 && rng() % 3 != 0;
                int goal;
                do {
                    goal = candidates[rng() % candidates.size()];
                } while (graph.distance[last][goal] < 7 || graph.distance[last][goal] > 34 ||
                         (cross && (graph.xy[goal][0] < 12) == (graph.xy[last][0] < 12)));
                const int dwell = std::max(2, static_cast<int>(std::lround(NominalDwell + 4 * gaussian(rng))));
                row.push_back({goal, release, release + 192, dwell});
                ++offered;
                for (int value : {goal, release, release + 192, dwell}) mix(value);
                last = goal;
            }
        }
        delay.resize(fleet);
        for (auto& row : delay) {
            row.fill(false);
            for (int t = 0; t < End; t += 12) {
                const bool event = rng() % 100 < 28;
                const int length = static_cast<int>(std::lround(std::abs(gaussian(rng)) * sigma * TicksPerSecond));
                if (event) for (int d = t; d < std::min(End, t + length); ++d) row[d] = true;
            }
            for (bool bit : row) mix(bit);
        }
    }
};

struct Move { int from, to, at, id = 0, prior = 0, prefixPrior = 0; };
using Paths = std::vector<std::vector<Move>>;
struct Robot {
    int v = 0, to = -1, arrival = -1, service = -1, serviceStart = -1;
    int task = 0, stall = 0, blocker = -1;
    size_t next = 0;
    int active = 0;
};
struct Metrics {
    int done = 0, ontime = 0, sumFlow = 0, moves = 0, stallTicks = 0, maxStall = 0;
    int shieldHolds = 0, delayHolds = 0, depHolds = 0, violations = 0, livenessGap = 0;
    int repairs = 0, preserved = 0, forecastDecoded = 0, carried = 0, improved = 0, probes = 0;
    int inheritance = 0, backtracks = 0, replans = 0, cone = 0, expanded = 0;
    int censoredStall = 0, delayedForecasts = 0;
    double minClearance = 100;
    std::vector<double> us;
};

struct Reservations {
    std::vector<uint32_t> mask;
    int epoch;
    Reservations(int vertices, int tick) : mask(vertices), epoch(tick) {}
    bool free(int u, int q) const { return !(mask[u] & (1u << q)); }
    void toggle(int u, const std::vector<Move>& path) {
        size_t i = 0;
        for (int q = 0; q <= Horizon; ++q) {
            mask[u] ^= 1u << q;
            if (i < path.size() && path[i].at == epoch + q * Travel) {
                u = path[i++].to;
                mask[u] ^= 1u << q;
            }
        }
        assert(i == path.size());
    }
    bool fits(int u, const std::vector<Move>& path) const {
        size_t i = 0;
        for (int q = 0; q <= Horizon; ++q) {
            if (!free(u, q)) return false;
            if (i < path.size() && path[i].at == epoch + q * Travel) {
                if (path[i].from != u || q == Horizon) return false;
                u = path[i++].to;
                if (!free(u, q)) return false;
            }
        }
        return i == path.size();
    }
};

struct Label { int vertex, time, cost, parent, departure, end; bool live = true; };
struct Search {
    const Graph& graph;
    const Reservations& reservations;
    const std::vector<int>& density;
    int lc, le;
    Metrics& metrics;
    std::vector<Move> run(int start, int goal, int ready) const {
        if (start == goal || ready >= Horizon) return {};
        std::vector<Label> labels;
        labels.reserve(256);
        std::vector<std::array<int,K>> fronts(graph.xy.size() * (Horizon+1), {-1,-1,-1});
        using Key = std::pair<int,int>;
        std::priority_queue<Key,std::vector<Key>,std::greater<Key>> queue;
        const auto& distance = graph.distance[goal];
        auto insert = [&](int u, int t, int g, int parent, int depart) {
            const uint32_t later = reservations.mask[u] >> t;
            assert(!(later & 1u));
            const int end = later ? t + __builtin_ctz(later) - 1 : Horizon;
            auto& front = fronts[u*(Horizon+1) + end];
            for (int i : front) if (i >= 0) {
                const auto& old = labels[i];
                if (old.time <= t && old.cost + 100 * (t - old.time) <= g) return;
            }
            int slot = -1;
            for (int j = 0; j < K; ++j) {
                const int i = front[j];
                if (i >= 0 && t <= labels[i].time && g + 100*(labels[i].time-t) <= labels[i].cost) {
                    labels[i].live = false;
                    front[j] = -1;
                }
                if (front[j] < 0) slot = j;
            }
            auto rank = [](int time, int cost) { return std::pair<int,int>{cost, time}; };
            if (slot < 0) {
                slot = 0;
                for (int j = 1; j < K; ++j) {
                    const auto& a = labels[front[slot]];
                    const auto& b = labels[front[j]];
                    if (rank(a.time,a.cost) < rank(b.time,b.cost)) slot = j;
                }
                auto& evicted = labels[front[slot]];
                if (rank(t,g) >= rank(evicted.time,evicted.cost)) return;
                evicted.live = false;
            }
            const int id = static_cast<int>(labels.size());
            front[slot] = id;
            labels.push_back({u,t,g,parent,depart,end});
            queue.push({g + 100 * distance[u],id});
        };
        insert(start,0,0,-1,-1);
        std::pair<int,int> quality{10000,0};
        int best = 0;
        for (int expanded = 0; expanded < ExpansionCap && !queue.empty();) {
            const int id = queue.top().second;
            queue.pop();
            const auto label = labels[id];
            if (!label.live) continue;
            ++expanded;
            ++metrics.expanded;
            const auto [u,t,g,parent,depart,end,live] = label;
            if (end == Horizon && std::pair<int,int>{distance[u],g} < quality) {
                quality = {distance[u],g};
                best = id;
            }
            if (u == goal && end == Horizon) break;
            for (int v : graph.adj[u]) {
                unsigned seen = 0;
                for (int d = std::max(t, ready); d <= end && d < Horizon; ++d) {
                    if ((reservations.mask[v] >> d) & 3u) continue;
                    if (lc == 0 && le == 0) {
                        const unsigned future = reservations.mask[v] >> (d + 1);
                        const int endV = future ? d + __builtin_ctz(future) : Horizon;
                        if (seen & (1u << endV)) continue;
                        seen |= 1u << endV;
                    }
                    const int q = d + 1;
                    int slot = 0;
                    if (lc) {
                        for (int a : graph.adj[v]) {
                            const unsigned booked = reservations.mask[a] >> d;
                            slot += 2*(booked & 1u) + ((booked >> 1) & 1u);
                        }
                    }
                    const int exec = (density[u] + density[v]) * std::max(0,8 - d) / 8;
                    const int cost = g + (q - t) * 100 + lc * slot + le * exec;
                    insert(v,q,cost,id,d);
                }
            }
        }
        std::vector<Move> path;
        while (labels[best].parent >= 0) {
            const auto at = labels[best];
            best = at.parent;
            path.push_back({labels[best].vertex,at.vertex,reservations.epoch + at.departure * Travel});
        }
        std::reverse(path.begin(),path.end());
        assert(path.empty() || reservations.fits(start,path));
        return path;
    }
};

struct World {
    const Graph& graph;
    const Workload& work;
    std::vector<Robot> robots;
    std::vector<unsigned char> complete{0};
    std::vector<int> owner;
    int lastCompletion = 0;
    World(const Graph& g, const Workload& w) : graph(g), work(w), owner(g.xy.size(), -1) {
        for (int v : w.starts) robots.push_back(Robot{v});
    }
    const Job* job(int r, int tick) const {
        const size_t i = robots[r].task;
        return i < work.jobs[r].size() && work.jobs[r][i].release <= tick ? &work.jobs[r][i] : nullptr;
    }
    void settle(int tick, bool actual, Metrics& m) {
        for (int r = 0; r < static_cast<int>(robots.size()); ++r) {
            auto& state = robots[r];
            if (state.to >= 0 && state.arrival == tick) {
                state.v = state.to;
                state.to = -1;
                if (state.active > 0) complete[state.active] = true;
                state.active = 0;
                if (actual) ++m.moves;
            }
            if (state.to >= 0) continue;
            const auto* task = job(r,tick);
            if (!task) continue;
            if (state.service >= 0 && tick >= state.service) {
                if (actual) {
                    ++m.done;
                    m.ontime += tick <= task->due;
                    m.sumFlow += tick - task->release;
                    m.livenessGap = std::max(m.livenessGap,tick - lastCompletion);
                    lastCompletion = tick;
                }
                ++state.task;
                state.service = -1;
                state.serviceStart = -1;
                task = job(r,tick);
            }
            if (state.service < 0 && task && state.v == task->goal) {
                state.serviceStart = tick;
                state.service = tick + (actual ? task->dwell : NominalDwell);
            }
        }
    }
    void forecastService(int tick) {
        for (auto& r : robots) if (r.service >= 0) r.service = std::max(tick,r.serviceStart+NominalDwell);
    }
    bool released(int id) const { return id == 0 || (id < static_cast<int>(complete.size()) && complete[id]); }
    void setOwners() {
        std::fill(owner.begin(),owner.end(),-1);
        for (int i = 0; i < static_cast<int>(robots.size()); ++i) {
            const auto& r = robots[i];
            assert(owner[r.v] < 0);
            owner[r.v] = i;
            if (r.to >= 0) {
                assert(owner[r.to] < 0);
                owner[r.to] = i;
            }
        }
    }
    void start(int r, int to, int tick, int id) {
        auto& s = robots[r];
        assert(s.to < 0 && owner[s.v] == r && owner[to] < 0);
        owner[to] = r;
        s.to = to;
        s.arrival = tick + Travel;
        s.active = id;
        s.blocker = -1;
    }
    void audit(int tick, Metrics& m) const {
        // Continuous swept lower bound: distinct unit-grid edges or points with
        // disjoint endpoint sets have center separation at least one metre.
        for (int i = 0; i < static_cast<int>(robots.size()); ++i) {
            const auto& r = robots[i];
            if (owner[r.v] != i || (r.to >= 0 && (owner[r.to] != i ||
                graph.distance[r.v][r.to] != 1))) ++m.violations;
            if (r.to < 0) continue;
            const double phase = (tick + Travel - r.arrival) / static_cast<double>(TicksPerSecond);
            const double x = phase <= 1 ? phase*phase/2 : 1 - (2-phase)*(2-phase)/2;
            const double speed = std::min(phase,2-phase);
            if (phase < 0 || phase >= 2 || speed*speed/2 > 1-x+1e-12) ++m.violations;
        }
        // Graph edges lie on the unit-grid centerlines. Radius = 0.22 m.
        m.minClearance = std::min(m.minClearance, 1.0-2*0.22);
    }
};

std::vector<int> executionDensity(const World& w, const std::vector<int>& old) {
    std::vector<int> density = old;
    for (int& val : density) val = val * 3 / 4;
    for (const auto& r : w.robots) if (r.stall >= 6 && r.service < 0 && r.to < 0) {
        density[r.v] = std::min(32,density[r.v] + 12);
        for (int v : w.graph.adj[r.v]) density[v] = std::min(32,density[v]+6);
    }
    return density;
}

struct Planned { Paths paths; Metrics diagnostics; };

Planned plan(const World& w, int tick, int arm, int lc, int le,
             const std::vector<int>& density, const Paths& guide = {}) {
    const int count = static_cast<int>(w.robots.size());
    Planned result{Paths(count), {}};
    auto& [paths,m] = result;
    Reservations reservations(static_cast<int>(w.graph.xy.size()),tick);
    Search search{w.graph,reservations,density,lc,le,m};
    std::vector<int> start(count), goal(count), ready(count), order(count);
    std::iota(order.begin(),order.end(),0);
    std::rotate(order.begin(),order.begin()+(tick/Window)%count,order.end());
    for (int r : order) {
        const auto& state = w.robots[r];
        assert(state.to < 0);
        start[r] = state.v;
        const auto* task = w.job(r,tick);
        goal[r] = task ? task->goal : state.v;
        ready[r] = state.service >= 0 ? std::max(0,(state.serviceStart+NominalDwell-tick+Travel-1)/Travel) : 0;
    }
    auto remove = [&](int r) { reservations.toggle(start[r],paths[r]); paths[r].clear(); };
    auto install = [&](int r, std::vector<Move> path) {
        assert(reservations.fits(start[r],path));
        reservations.toggle(start[r],path);
        paths[r] = std::move(path);
    };
    auto solve = [&](int r) { install(r,search.run(start[r],goal[r],ready[r])); ++m.replans; };
    std::vector<int> todo;
    for (int r : order) {
        if (!guide.empty() && !guide[r].empty()) {
            install(r,guide[r]);
            ++m.preserved;
        } else {
            install(r,{});
            todo.push_back(r);
        }
    }
    for (int r : todo) {
        if (start[r] == goal[r]) continue;
        remove(r);
        solve(r);
    }
    auto quality = [&](int r) {
        const auto& path = paths[r];
        const int terminal = path.empty() ? start[r] : path.back().to;
        return 4*w.graph.distance[terminal][goal[r]]*Travel + (path.empty() ? 0 : path.back().at + Travel - tick);
    };
    auto explore = [&](std::vector<int> group) {
        if (group.size() < 2) return;
        std::vector<std::vector<Move>> best;
        int bestCost = 0;
        for (int r : group) { best.push_back(paths[r]); bestCost += quality(r); }
        const auto initial = best;
        auto trial = [&](bool reverse) {
            for (int r : group) remove(r);
            for (size_t j = 0; j < group.size(); ++j) install(group[j],initial[j]);
            for (size_t j = 0; j < group.size(); ++j) {
                const int r = group[reverse ? group.size()-1-j : j];
                auto old = paths[r];
                remove(r);
                auto path = search.run(start[r],goal[r],ready[r]);
                ++m.replans;
                if (!reservations.fits(start[r],path)) path = std::move(old);
                install(r,std::move(path));
            }
            int cost = 0;
            for (int r : group) cost += quality(r);
            ++m.probes;
            if (cost < bestCost) {
                bestCost = cost;
                for (size_t j = 0; j < group.size(); ++j) best[j] = paths[group[j]];
                ++m.improved;
            }
        };
        trial(false);
        trial(true);
        for (int r : group) remove(r);
        for (size_t j = 0; j < group.size(); ++j) install(group[j],std::move(best[j]));
    };
    int candidate = -1, blocking = -1;
    for (int r : order) if (start[r] != goal[r]) {
        if (candidate < 0 || w.robots[r].stall > w.robots[candidate].stall) candidate = r;
    }
    if (candidate >= 0 && (arm == PBS || arm == PIE || arm == WithCone)) {
        blocking = w.robots[candidate].blocker;
        if (blocking < 0) {
            for (int r : order) if (r != candidate && start[r] != goal[r] &&
                w.graph.distance[start[candidate]][start[r]] <= 3) { blocking = r; break; }
        }
        if (arm == WithCone) {
            std::vector<int> group;
            for (int r : order) if (w.robots[r].stall >= 6 && w.robots[r].blocker >= 0) {
                group = {w.robots[r].blocker,r};
                break;
            }
            for (size_t j = 0; j < group.size() && group.size() < 8; ++j) {
                for (int r : order) if (group.size() < 8 && w.robots[r].blocker == group[j] &&
                    std::find(group.begin(),group.end(),r) == group.end()) group.push_back(r);
            }
            m.cone += !group.empty();
            explore(group);
        } else if (blocking >= 0 && blocking != candidate) {
            explore({candidate,blocking});
        }
    }
    return result;
}

void dependencyOrder(Paths& paths, int& serial, const std::vector<int>& prefixRelease, int vertices) {
    std::vector<Move*> moves;
    for (auto& path : paths) for (auto& edge : path) moves.push_back(&edge);
    std::stable_sort(moves.begin(),moves.end(),[](const Move* a,const Move* b){return a->at < b->at;});
    std::vector<int> prior(vertices,0);
    for (auto* move : moves) {
        move->id = ++serial;
        move->prior = prior[move->to];
        move->prefixPrior = prefixRelease.empty() ? 0 : prefixRelease[move->to];
        prior[move->from] = move->id;
    }
}

void execute(World& w, const Paths& paths, const std::vector<size_t>& limits,
             int begin, int end, int arm, bool actual, Metrics& m, Paths* trace = nullptr,
             bool gridClock = false) {
    const int count = static_cast<int>(w.robots.size());
    std::vector<int> inherited(count);
    for (int tick = begin; tick < end; ++tick) {
        w.settle(tick,actual,m);
        w.setOwners();
        if (actual) w.audit(tick,m);
        std::fill(inherited.begin(),inherited.end(),0);
        const bool allowStart = tick + Travel <= end && (!gridClock || (tick-begin)%Travel == 0);
        auto attempt = [&](auto&& self, int r, int depth) -> void {
            auto& s = w.robots[r];
            if (!allowStart || s.to >= 0 || s.service >= 0 || !w.job(r,tick) || inherited[r]) return;
            inherited[r] = 1;
            const auto* action = s.next < limits[r] ? &paths[r][s.next] : nullptr;
            if (!action || action->from != s.v || tick < action->at) return;
            const int blocker = w.owner[action->to];
            s.blocker = blocker;
            const bool delayed = actual && w.work.delay[r][tick];
            const bool dependency = (arm == PIE || arm == PIBT) &&
                (!w.released(action->prior) || !w.released(action->prefixPrior));
            if (delayed) { ++m.delayHolds; return; }
            if (blocker < 0 && !dependency) {
                w.start(r,action->to,tick,action->id);
                if (trace) trace->at(r).push_back({action->from,action->to,tick,action->id,action->prior,action->prefixPrior});
                ++s.next;
                return;
            }
            if (dependency) ++m.depHolds;
            if (blocker >= 0) ++m.shieldHolds;
            if (arm != PIBT || !actual) return;
            if (blocker >= 0 && depth < 8 && !inherited[blocker]) {
                ++m.inheritance;
                self(self,blocker,depth+1);
            }
            if (s.stall < 8 || (blocker < 0 && dependency)) return;
            const int goal = w.job(r,tick)->goal;
            int alternative = -1;
            for (int v : w.graph.adj[s.v]) if (v != action->to && w.owner[v] < 0 &&
                (alternative < 0 || w.graph.distance[v][goal] < w.graph.distance[alternative][goal])) alternative = v;
            if (alternative >= 0) {
                w.start(r,alternative,tick,0);
                s.next = limits[r];
                ++m.backtracks;
            }
        };
        for (int k = 0; k < count; ++k) attempt(attempt,(k+begin/Window)%count,0);
        for (int r = 0; r < count; ++r) {
            auto& state = w.robots[r];
            if (state.to < 0 && state.service < 0 && w.job(r,tick) && state.v != w.job(r,tick)->goal) {
                ++state.stall;
                ++m.stallTicks;
                m.maxStall = std::max(m.maxStall,state.stall);
            } else {
                state.stall = 0;
                state.blocker = -1;
            }
        }
    }
    w.settle(end,actual,m);
}

std::vector<size_t> lengths(const Paths& paths) {
    std::vector<size_t> sizes;
    for (const auto& row : paths) sizes.push_back(row.size());
    return sizes;
}

void resetPaths(World& w, int serial) {
    for (auto& r : w.robots) r.next = 0;
    w.complete.resize(serial+1,0);
}

void accumulate(Metrics& to, const Metrics& from) {
    to.preserved += from.preserved;
    to.probes += from.probes;
    to.improved += from.improved;
    to.replans += from.replans;
    to.cone += from.cone;
    to.expanded += from.expanded;
}

struct Condition { int phase, topology, fleet, sigma, seed, arm, lc, le; };
struct Output { Condition c; Metrics metrics; int offered; uint64_t fingerprint; };

Output run(Condition c, const Graph& graph) {
    const Workload work(graph,c.topology,c.fleet,c.sigma,c.seed);
    World actual(graph,work);
    Metrics m;
    int serial = 0;
    Paths pending(c.fleet);
    std::vector<int> density(graph.xy.size());
    for (int t = 0; t < End; t += Window) {
        actual.settle(t,true,m);
        density = executionDensity(actual,density);
        if (c.arm != PIE || t == 0) {
            const auto begin = Clock::now();
            auto batch = plan(actual,t,c.arm,c.lc,c.le,density);
            accumulate(m,batch.diagnostics);
            pending = std::move(batch.paths);
            dependencyOrder(pending,serial,{},static_cast<int>(graph.xy.size()));
            resetPaths(actual,serial);
            m.us.push_back(std::chrono::duration<double,std::micro>(Clock::now()-begin).count());
        }
        if (c.arm != PIE) {
            execute(actual,pending,lengths(pending),t,t+Window,c.arm,true,m);
            continue;
        }
        const auto dummyBegin = Clock::now();
        // Simulate the current commit from the actual state. The command list
        // already includes unfinished commands ahead of the prior future plan.
        World prediction = actual;
        prediction.forecastService(t);
        Paths prefix(c.fleet);
        Metrics dummy;
        const auto full = lengths(pending);
        execute(prediction,pending,full,t,t+Window,PIE,false,dummy,&prefix);
        const auto cut = lengths(prefix);
        for (size_t n : cut) m.forecastDecoded += static_cast<int>(n);
        Paths guide(c.fleet);
        auto worker = std::async(std::launch::async,[&, prediction] () mutable {
            const auto start = Clock::now();
            // Simulate then replan. Preserve the old visit order while replaying
            // the uncommitted suffix, quantized to the common planning clock.
            Metrics scratch;
            World frontier = prediction;
            execute(prediction,pending,full,t+Window,t+Window+Horizon*Travel,PIE,false,scratch,&guide,true);
            auto batch = plan(frontier,t+Window,PIE,0,0,density,guide);
            return std::make_pair(std::move(batch),
                std::chrono::duration<double,std::micro>(Clock::now()-start).count());
        });
        const double dummyUs = std::chrono::duration<double,std::micro>(Clock::now()-dummyBegin).count();
        execute(actual,pending,cut,t,t+Window,PIE,true,m);
        auto [batch,elapsed] = worker.get();
        accumulate(m,batch.diagnostics);
        const auto mergeBegin = Clock::now();
        std::vector<int> prefixRelease(graph.xy.size(),0), latest(graph.xy.size(),-1);
        for (const auto& row : prefix) for (const auto& move : row) if (move.at > latest[move.from]) {
            latest[move.from] = move.at;
            prefixRelease[move.from] = move.id;
        }
        dependencyOrder(batch.paths,serial,prefixRelease,static_cast<int>(graph.xy.size()));
        for (int r = 0; r < c.fleet; ++r) {
            const size_t consumed = actual.robots[r].next;
            m.carried += static_cast<int>(cut[r]-consumed);
            m.delayedForecasts += consumed != cut[r] || actual.robots[r].task != prediction.robots[r].task;
            std::vector<Move> joined;
            for (size_t i = consumed; i < cut[r]; ++i) {
                auto move = pending[r][i];
                move.at = std::min(move.at,t+Window);
                joined.push_back(move);
            }
            joined.insert(joined.end(),batch.paths[r].begin(),batch.paths[r].end());
            pending[r] = std::move(joined);
        }
        resetPaths(actual,serial);
        m.repairs += 1;
        m.us.push_back(dummyUs+elapsed+std::chrono::duration<double,std::micro>(Clock::now()-mergeBegin).count());
    }
    m.livenessGap = std::max(m.livenessGap,End-actual.lastCompletion);
    for (const auto& r : actual.robots) m.censoredStall += r.stall >= Window;
    return {c,std::move(m),work.offered,work.fingerprint};
}

void fixture() {
    Graph graph(0);
    Workload work(graph,0,2,0,42);
    const int a = 1;
    const int b = graph.adj[a].front();
    const int c = *std::find_if(graph.adj[b].begin(),graph.adj[b].end(),[&](int v){return v!=a;});
    const int d = *std::find_if(graph.adj[c].begin(),graph.adj[c].end(),[&](int v){return v!=b && v!=a;});
    work.starts = {b,a};
    work.jobs = {{{d,0,100,8}},{{b,0,100,8}}};
    for (int t = 0; t < 12; ++t) work.delay[0][t] = true;
    World w(graph,work);
    Paths p{{{b,c,0,1},{c,d,8,2}},{{a,b,8,3,1}}};
    resetPaths(w,3);
    Metrics actual;
    execute(w,p,lengths(p),0,16,PIE,true,actual);
    assert(w.robots[0].v == b && w.robots[1].v == a && actual.depHolds > 0);
    World forecast = w;
    Paths trace(2);
    Metrics dummy;
    execute(forecast,p,lengths(p),16,40,PIE,false,dummy,&trace);
    assert(trace[0].size() == 2 && trace[1].size() == 1 && trace[1][0].at >= trace[0][0].at + Travel);
    assert(forecast.robots[0].v == d && forecast.robots[1].v == b);
    assert(actual.violations == 0);
}

int main(int argc, char** argv) {
    fixture();
    const int workers = argc > 1 ? std::max(1,std::stoi(argv[1])) : 4;
    const std::array<Graph,3> graphs{Graph(0),Graph(1),Graph(2)};
    std::vector<Condition> jobs;
    Condition c;
    while (std::cin >> c.phase >> c.topology >> c.fleet >> c.sigma >> c.seed >> c.arm >> c.lc >> c.le)
        jobs.push_back(c);
    std::vector<Output> results(jobs.size());
    std::atomic<size_t> next{0};
    auto worker = [&] {
        for (size_t i = next++; i < jobs.size(); i = next++) results[i] = run(jobs[i],graphs[jobs[i].topology]);
    };
    std::vector<std::thread> pool;
    for (int i = 1; i < workers; ++i) pool.emplace_back(worker);
    worker();
    for (auto& thread : pool) thread.join();
    for (const auto& [condition,m,offered,fingerprint] : results) {
        std::cout << condition.phase << ' ' << condition.topology << ' ' << condition.fleet << ' '
                  << condition.sigma << ' ' << condition.seed << ' ' << condition.arm << ' '
                  << condition.lc << ' ' << condition.le << ' ' << offered << ' ' << fingerprint;
        for (int n : {m.done,m.ontime,m.sumFlow,m.moves,m.stallTicks,m.maxStall,m.shieldHolds,m.delayHolds,
                      m.depHolds,m.violations,m.livenessGap,m.repairs,m.preserved,m.forecastDecoded,m.carried,
                      m.improved,m.probes,m.inheritance,m.backtracks,m.replans,m.cone,m.expanded,
                      m.censoredStall,m.delayedForecasts}) std::cout << ' ' << n;
        std::cout << ' ' << m.minClearance;
        for (double us : m.us) std::cout << ' ' << us;
        std::cout << '\n';
    }
}
