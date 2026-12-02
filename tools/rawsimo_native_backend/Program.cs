using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using RAWSimO.Core;
using RAWSimO.Core.Bots;
using RAWSimO.Core.Control;
using RAWSimO.Core.IO;
using RAWSimO.Core.Randomization;
using RAWSimO.MultiAgentPathFinding;

namespace RAWSimO.NativeBackend
{
    internal static class Program
    {
        private static int Main(string[] args)
        {
            string? layoutPath = null;
            string? settingPath = null;
            string? controlPath = null;
            string method = "FAR";
            int seed = 101;
            string? statsDir = null;
            string plannerHost = "127.0.0.1";
            int plannerPort = 0;

            for (int i = 0; i < args.Length; i++)
            {
                switch (args[i])
                {
                    case "--layout": layoutPath = args[++i]; break;
                    case "--setting": settingPath = args[++i]; break;
                    case "--control": controlPath = args[++i]; break;
                    case "--method": method = args[++i]; break;
                    case "--seed": seed = int.Parse(args[++i], CultureInfo.InvariantCulture); break;
                    case "--stats-dir": statsDir = args[++i]; break;
                    case "--planner-host": plannerHost = args[++i]; break;
                    case "--planner-port": plannerPort = int.Parse(args[++i], CultureInfo.InvariantCulture); break;
                    default:
                        Console.Error.WriteLine($"Unknown argument: {args[i]}");
                        return 2;
                }
            }

            if (string.IsNullOrWhiteSpace(layoutPath) ||
                string.IsNullOrWhiteSpace(settingPath) ||
                string.IsNullOrWhiteSpace(controlPath))
            {
                Console.Error.WriteLine("Required: --layout --setting --control");
                return 2;
            }

            // Reset static flag before instantiating controller
            BotNormal.RequestReoptimizationAfterFailingOfNextWaypointReservation = false;

            var instance = InstanceIO.ReadInstance(layoutPath, settingPath, controlPath, logAction: null);
            instance.SettingConfig.LogAction = null;
            instance.SettingConfig.Seed = seed;
            instance.Randomizer = new RandomizerSimple(seed);
            if (!string.IsNullOrWhiteSpace(statsDir))
            {
                Directory.CreateDirectory(statsDir);
                instance.SettingConfig.StatisticsDirectory = statsDir;
            }

            TcpBridgePathFinder? bridge = null;
            try
            {
                if (method.StartsWith("Rust_", StringComparison.Ordinal))
                {
                    if (plannerPort <= 0)
                        throw new ArgumentException("--planner-port required for Rust_* method");
                    BotNormal.RequestReoptimizationAfterFailingOfNextWaypointReservation = true;
                    var pm = instance.Controller.PathManager;
                    var graph = pm.PathFinder.Graph;
                    var sampleBot = instance.Bots.OfType<BotNormal>().FirstOrDefault();
                    double maxVel = sampleBot?.MaxVelocity ?? 1.5;
                    double accel = sampleBot?.MaxAcceleration ?? 1.0;
                    double decel = sampleBot?.MaxDeceleration ?? 1.0;
                    double turnSpd = sampleBot?.TurnSpeed ?? 2.5;
                    bridge = new TcpBridgePathFinder(
                        graph,
                        seed,
                        PathPlanningCommunicator.DUMMY_COMMUNICATOR,
                        plannerHost,
                        plannerPort,
                        method,
                        maxVel,
                        () => instance.StatOverallFailedReservations,
                        accel,
                        decel,
                        turnSpd,
                        instance.SettingConfig.UseAcceleration,
                        instance.SettingConfig.UseTurnDelay);
                    bridge.LengthOfAWaitStep = instance.ControllerConfig.PathPlanningConfig.LengthOfAWaitStep;
                    bridge.RuntimeLimitPerAgent = instance.ControllerConfig.PathPlanningConfig.RuntimeLimitPerAgent;
                    bridge.RunTimeLimitOverall = instance.ControllerConfig.PathPlanningConfig.RunTimeLimitOverall;
                    pm.PathFinder = bridge;
                }

                try
                {
                    SimulationExecutor.Execute(instance);
                }
                catch (InvalidOperationException ex) when ((ex.StackTrace ?? string.Empty).Contains("FootprintDatapoint", StringComparison.Ordinal))
                {
                    // Upstream FootprintDatapoint averages over stations with StatNumItemsPicked > 0;
                    // baseline planners that achieve 0 picks in 600s (e.g. Dummy) finish Controller.Update cleanly before failing there.
                }

                var statLines = new List<string>();
                instance.PrintStatistics(s => statLines.AddRange(s.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries)));
                var statMap = new Dictionary<string, string>(StringComparer.Ordinal);
                foreach (var ln in statLines)
                {
                    int idx = ln.IndexOf(": ", StringComparison.Ordinal);
                    if (idx > 0)
                    {
                        statMap[ln.Substring(0, idx).Trim()] = ln.Substring(idx + 2).Trim();
                    }
                }
                double ParseDoubleStat(string key) =>
                    statMap.TryGetValue(key, out var raw) &&
                    double.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out var v)
                        ? v
                        : 0.0;
                int ParseIntStat(string key) =>
                    statMap.TryGetValue(key, out var raw) &&
                    int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out var v)
                        ? v
                        : 0;

                var payload = new Dictionary<string, object?>
                {
                    ["bot_count_actual"] = instance.Bots.Count,
                    ["pod_count"] = instance.Pods.Count,
                    ["orders_placed"] = instance.StatOverallOrdersPlaced,
                    ["orders_handled"] = instance.StatOverallOrdersHandled,
                    ["bundles_handled"] = instance.StatOverallBundlesHandled,
                    ["items_handled"] = instance.StatOverallItemsHandled,
                    ["lines_handled"] = instance.StatOverallLinesHandled,
                    ["assigned_tasks"] = instance.StatOverallAssignedTasks,
                    ["collisions"] = instance.StatOverallCollisions,
                    ["failed_reservations"] = instance.StatOverallFailedReservations,
                    ["path_planning_timeouts"] = instance.StatOverallPathPlanningTimeouts,
                    ["distance_traveled_m"] = Math.Round(instance.StatOverallDistanceTraveled, 3),
                    ["distance_estimated_m"] = Math.Round(instance.StatOverallDistanceEstimated, 3),
                    ["order_turnover_avg_s"] = Math.Round(ParseDoubleStat("StatAverageTurnoverTime"), 3),
                    ["order_turnover_median_s"] = Math.Round(ParseDoubleStat("StatMedianTurnoverTime"), 3),
                    ["order_throughput_avg_s"] = Math.Round(ParseDoubleStat("StatAverageThroughputTime"), 3),
                    ["path_planning_overall_s"] = Math.Round(ParseDoubleStat("StatTimingPathPlanningOverall"), 6),
                    ["path_planning_avg_s"] = Math.Round(ParseDoubleStat("StatTimingPathPlanningAverage"), 6),
                    ["path_planning_calls"] = ParseIntStat("StatTimingPathPlanningCount"),
                    ["bridge_find_calls"] = bridge?.BridgeFindCalls ?? 0,
                    ["bridge_paths_assigned"] = bridge?.AgentPathsAssigned ?? 0,
                };
                Console.WriteLine("NATIVE_RESULT_JSON:" + JsonSerializer.Serialize(payload));
                return 0;
            }
            finally
            {
                bridge?.Dispose();
            }
        }
    }
}
