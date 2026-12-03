#include <algorithm>
#include <array>
#include <limits>
#include <vector>

#if defined(_WIN32)
#define P03_EXPORT __declspec(dllexport)
#else
#define P03_EXPORT
#endif

namespace {
constexpr int max_jobs = 5;
constexpr int max_masks = 1 << max_jobs;
constexpr int infinity = std::numeric_limits<int>::max() / 4;

struct Routes {
    int jobs;
    const int* duration;
    const int* eligible;
    const int* release;
    const int* due;
    const int* dest;
    const int* weight;
    std::array<int, max_masks> cost;
    std::array<int, max_masks> first;

    void enumerate(int mask, int node, int t, int value, int root) {
        if (value < cost[mask]) {
            cost[mask] = value;
            first[mask] = root;
        }
        for (int job = 0; job < jobs; ++job) {
            const int bit = 1 << job;
            if ((mask & bit) || !eligible[job]) continue;
            const int finish = std::max(t, release[job]) + duration[node * jobs + job];
            const int add = weight[job] * (finish - release[job] + 2 * std::max(0, finish - due[job]));
            enumerate(mask | bit, dest[job], finish, value + add, mask ? root : job);
        }
    }
};
}

extern "C" P03_EXPORT int rolling_partition(int robots, int jobs, int nodes, const int* duration,
                                             const int* eligible, const int* location, const int* available,
                                             const int* release, const int* due, const int* dest,
                                             const int* weight, int* selected_first) {
    if (jobs < 1 || jobs > max_jobs) return -1;
    const int masks = 1 << jobs;
    std::array<int, max_masks> state, next;
    state.fill(infinity);
    state[0] = 0;
    std::vector<std::array<int, max_masks>> choice(robots), first(robots);
    for (int robot = 0; robot < robots; ++robot) {
        Routes routes{jobs, duration + robot * nodes * jobs, eligible + robot * jobs,
                      release, due, dest, weight, {}, {}};
        routes.cost.fill(infinity);
        routes.first.fill(-1);
        routes.enumerate(0, location[robot], available[robot], 0, -1);
        first[robot] = routes.first;
        next.fill(infinity);
        for (int mask = 0; mask < masks; ++mask) {
            if (state[mask] == infinity) continue;
            const int remaining = (masks - 1) ^ mask;
            int subset = 0;
            do {
                const int combined = subset | mask;
                const int value = state[mask] + routes.cost[subset];
                if (value < next[combined]) {
                    next[combined] = value;
                    choice[robot][combined] = subset;
                }
                subset = (subset - remaining) & remaining;
            } while (subset);
        }
        state = next;
    }
    if (state[masks - 1] == infinity) return -1;
    int outstanding = masks - 1;
    for (int robot = robots - 1; robot >= 0; --robot) {
        const int subset = choice[robot][outstanding];
        selected_first[robot] = first[robot][subset];
        outstanding ^= subset;
    }
    return state[masks - 1];
}

// Exact root-conditioned path-column decomposition of the v7 MILP. A state
// is (covered jobs, largest kit return). Keep the cheapest path to each state
// and drop dominated endpoints at equal job coverage after each robot.
extern "C" P03_EXPORT int fixed_root_partition(int robots, int jobs, int horizon, int columns,
                                                int assembly, int kit_release, int kit_due,
                                                const int* routes, const int* root, int* path_ids) {
    const int masks = 1 << jobs;
    const int times = horizon + 1;
    const int states = masks * times;
    const int all = masks - 1;
    int root_jobs = 0;
    for (int r = 0; r < robots; ++r) if (root[r] >= 0) root_jobs |= 1 << root[r];
    std::vector<int> costs(states, infinity), next(states, infinity);
    struct Link { int prev, column; };
    std::vector<Link> links(robots * states);
    std::vector<std::vector<int>> by_subset(masks);
    costs[0] = 0;
    int offset = 0;
    for (int robot = 0; robot < robots; ++robot) {
        for (auto& group : by_subset) group.clear();
        const int own = root[robot] < 0 ? 0 : 1 << root[robot];
        const int blocked = root_jobs ^ own;
        for (; offset < columns && routes[offset*5] == robot; ++offset) {
            const int* row = routes + offset*5;
            if (row[2] == root[robot] && !(row[1] & blocked)) by_subset[row[1]].push_back(offset);
        }
        std::fill(next.begin(), next.end(), infinity);
        for (int covered = 0; covered < masks; ++covered) {
            if (covered & own) continue;
            const int left = all ^ (covered | blocked | own);
            for (int end = 0; end < times; ++end) {
                const int src = covered*times + end;
                if (costs[src] == infinity) continue;
                int mask = left;
                do {
                    const int subset = mask | own;
                    const int dst = (covered | subset) * times;
                    for (const int id : by_subset[subset]) {
                        const int* row = routes + id*5;
                        const int to = dst + std::max(end, row[4]);
                        const int val = costs[src] + row[3];
                        if (val < next[to]) {
                            next[to] = val;
                            links[robot*states+to] = {src, id};
                        }
                    }
                    if (!mask) break;
                    mask = (mask - 1) & left;
                } while (true);
            }
        }
        for (int mask = 0; mask < masks; ++mask) {
            int best = infinity;
            for (int end = 0; end < times; ++end) {
                const int ix = mask*times + end;
                if (next[ix] >= best) next[ix] = infinity;
                else best = next[ix];
            }
        }
        costs.swap(next);
    }
    int best = infinity, state = -1;
    for (int end = 0; end < times; ++end) {
        const int ix = all*times + end;
        if (costs[ix] == infinity) continue;
        int value = costs[ix];
        if (assembly > 0) {
            const int finish = end + assembly;
            value += finish - kit_release + 2*std::max(0, finish - kit_due);
        }
        if (value < best) { best = value; state = ix; }
    }
    if (state < 0) return -1;
    for (int r = robots - 1; r >= 0; --r) {
        auto [prev, column] = links[r*states+state];
        path_ids[r] = column;
        state = prev;
    }
    return best;
}
