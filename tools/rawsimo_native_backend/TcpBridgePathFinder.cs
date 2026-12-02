using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using RAWSimO.MultiAgentPathFinding;
using RAWSimO.MultiAgentPathFinding.Elements;
using MapfPath = RAWSimO.MultiAgentPathFinding.Path;

namespace RAWSimO.NativeBackend
{
    internal sealed class PlanStepDto
    {
        [JsonPropertyName("node")]
        public int Node { get; set; }

        [JsonPropertyName("wait_s")]
        public double WaitS { get; set; }
    }

    internal sealed class PlanResponseDto
    {
        [JsonPropertyName("paths")]
        public Dictionary<string, List<PlanStepDto>> Paths { get; set; } = new();

        [JsonPropertyName("plan_calls")]
        public int PlanCalls { get; set; }

        [JsonPropertyName("expansions")]
        public long Expansions { get; set; }

        [JsonPropertyName("exec_events")]
        public long ExecEvents { get; set; }
    }

    /// <summary>
    /// Bridges <see cref="RAWSimO.Core.Control.PathManager"/> to external Python/Rust
    /// <c>RustAdaptiveContext</c> (`Orig_SIPP` / `EA_CPSIPP`) over loopback TCP JSON lines.
    /// </summary>
    public sealed class TcpBridgePathFinder : PathFinder, IDisposable
    {
        private readonly TcpClient _client;
        private readonly StreamReader _reader;
        private readonly StreamWriter _writer;
        private readonly Func<int> _failedReservationsProvider;
        private readonly string _plannerMode;
        private readonly double _maxVelocity;
        private readonly double _acceleration;
        private readonly double _deceleration;
        private readonly double _turnSpeed;
        private readonly bool _useAcceleration;
        private readonly bool _useTurnDelay;
        private readonly List<object> _hopEvents = new();
        private readonly List<object> _reachedEvents = new();
        private readonly List<object> _failEvents = new();
        private List<object> _stationaryOccupants = new();

        public long BridgeFindCalls { get; private set; }
        public long AgentPathsAssigned { get; private set; }
        public long LastServerExpansions { get; private set; }
        public long LastServerExecEvents { get; private set; }

        public override void OnAgentHopStarted(double currentTime, int agentId, int fromNode, int toNode, double expectedArrivalTime)
        {
            _hopEvents.Add(new { time = currentTime, agent_id = agentId, from_node = fromNode, to_node = toNode, expected_arrival = expectedArrivalTime });
        }

        public override void OnAgentWaypointReached(double currentTime, int agentId, int waypointId)
        {
            _reachedEvents.Add(new { time = currentTime, agent_id = agentId, node = waypointId });
        }

        public override void OnReservationFailed(double currentTime, int agentId, int fromNode, int toNode, int blockingNode, int blockingAgentId, string reason)
        {
            _failEvents.Add(new { time = currentTime, agent_id = agentId, from_node = fromNode, to_node = toNode, blocking_node = blockingNode, blocking_agent = blockingAgentId, reason = reason ?? "" });
        }

        public override void OnStationaryOccupantsUpdated(double currentTime, List<Tuple<int, int, double>> stationaryOccupants)
        {
            _stationaryOccupants = stationaryOccupants != null
                ? stationaryOccupants.Select(t => (object)new { id = t.Item1, node = t.Item2, ready_time = t.Item3 }).ToList()
                : new List<object>();
        }

        public TcpBridgePathFinder(
            Graph graph,
            int seed,
            PathPlanningCommunicator communicator,
            string host,
            int port,
            string plannerMode,
            double maxVelocity,
            Func<int> failedReservationsProvider,
            double acceleration = 1.0,
            double deceleration = 1.0,
            double turnSpeed = 2.5,
            bool useAcceleration = false,
            bool useTurnDelay = false)
            : base(graph, seed, communicator)
        {
            _plannerMode = plannerMode;
            _maxVelocity = maxVelocity > 0.05 ? maxVelocity : 1.5;
            _acceleration = acceleration > 0.05 ? acceleration : 1.0;
            _deceleration = deceleration > 0.05 ? deceleration : 1.0;
            _turnSpeed = turnSpeed > 0.05 ? turnSpeed : 2.5;
            _useAcceleration = useAcceleration;
            _useTurnDelay = useTurnDelay;
            _failedReservationsProvider = failedReservationsProvider;

            _client = new TcpClient();
            _client.NoDelay = true;
            _client.Connect(host, port);
            var stream = _client.GetStream();
            _reader = new StreamReader(stream, new UTF8Encoding(false), leaveOpen: true);
            _writer = new StreamWriter(stream, new UTF8Encoding(false), leaveOpen: true) { AutoFlush = true };

            InitializeRemoteGraph();
        }

        private void InitializeRemoteGraph()
        {
            var nodes = new List<object>(Graph.NodeCount);
            for (int i = 0; i < Graph.NodeCount; i++)
            {
                nodes.Add(new { id = i, x = Graph.PositionX[i], y = Graph.PositionY[i] });
            }

            var seen = new HashSet<(int, int)>();
            var edges = new List<object>();
            for (int i = 0; i < Graph.NodeCount; i++)
            {
                var adj = Graph.Edges[i];
                if (adj == null) continue;
                foreach (var e in adj)
                {
                    if (e.From == e.To) continue;
                    if (!seen.Add((e.From, e.To))) continue;
                    edges.Add(new { u = e.From, v = e.To, distance = e.Distance });
                }
            }

            var initPayload = JsonSerializer.Serialize(new
            {
                cmd = "init_graph",
                planner_mode = _plannerMode,
                max_velocity = _maxVelocity,
                acceleration = _acceleration,
                deceleration = _deceleration,
                turn_speed = _turnSpeed,
                use_acceleration = _useAcceleration,
                use_turn_delay = _useTurnDelay,
                nodes,
                edges,
            });
            _writer.WriteLine(initPayload);
            var ack = _reader.ReadLine();
            if (string.IsNullOrWhiteSpace(ack))
                throw new InvalidOperationException("Remote Rust planner closed connection during init_graph.");
        }

        public override void FindPaths(double currentTime, List<Agent> agents)
        {
            BridgeFindCalls++;
            var lockedNodes = new List<int>();
            var obstacleNodes = new List<int>();
            for (int i = 0; i < Graph.NodeCount; i++)
            {
                var info = Graph.NodeInfo[i];
                if (info == null) continue;
                if (info.IsLocked) lockedNodes.Add(i);
                if (info.IsObstacle) obstacleNodes.Add(i);
            }

            var fixedAgents = new List<object>();
            var movableAgents = new List<object>();
            var agentById = new Dictionary<int, Agent>();

            foreach (var ag in agents)
            {
                agentById[ag.ID] = ag;
                if (ag.FixedPosition)
                {
                    fixedAgents.Add(new
                    {
                        id = ag.ID,
                        next_node = ag.NextNode,
                        arrival_time = ag.ArrivalTimeAtNextNode,
                    });
                }
                else
                {
                    var resList = ag.ReservationsToNextNode != null
                        ? ag.ReservationsToNextNode.Select(r => new { node = r.Node, start = r.Start, end = r.End }).ToList()
                        : new();
                    movableAgents.Add(new
                    {
                        id = ag.ID,
                        next_node = ag.NextNode,
                        dest_node = ag.DestinationNode,
                        arrival_time = ag.ArrivalTimeAtNextNode,
                        ready_time = ag.ReadyTime,
                        orientation = ag.OrientationAtNextNode,
                        can_tunnel = ag.CanGoThroughObstacles,
                        request_reopt = ag.RequestReoptimization,
                        max_velocity = ag.Physics != null ? ag.Physics.MaxSpeed : _maxVelocity,
                        acceleration = ag.Physics != null ? ag.Physics.Acceleration : _acceleration,
                        deceleration = ag.Physics != null ? ag.Physics.Deceleration : _deceleration,
                        turn_speed = ag.Physics != null ? ag.Physics.TurnSpeed : _turnSpeed,
                        last_fail_from = ag.LastFailedFromNode,
                        last_fail_to = ag.LastFailedToNode,
                        last_blocking_node = ag.LastBlockingNode,
                        last_blocking_agent = ag.LastBlockingAgentId,
                        last_fail_reason = ag.LastFailureReason ?? "",
                        res_nodes = resList,
                    });
                }
            }

            var reqJson = JsonSerializer.Serialize(new
            {
                cmd = "plan",
                current_time = currentTime,
                failed_reservations = _failedReservationsProvider(),
                locked_nodes = lockedNodes,
                obstacle_nodes = obstacleNodes,
                stationary_occupants = _stationaryOccupants,
                hop_events = _hopEvents,
                reached_events = _reachedEvents,
                fail_events = _failEvents,
                fixed_agents = fixedAgents,
                movable_agents = movableAgents,
            });
            _hopEvents.Clear();
            _reachedEvents.Clear();
            _failEvents.Clear();
            _writer.WriteLine(reqJson);
            var respLine = _reader.ReadLine();
            if (string.IsNullOrWhiteSpace(respLine))
                throw new InvalidOperationException("Remote Rust planner closed connection during plan.");

            var resp = JsonSerializer.Deserialize<PlanResponseDto>(respLine);
            if (resp == null) return;
            LastServerExpansions = resp.Expansions;
            LastServerExecEvents = resp.ExecEvents;

            foreach (var kv in resp.Paths)
            {
                if (!int.TryParse(kv.Key, out int botId)) continue;
                if (!agentById.TryGetValue(botId, out var ag) || ag.FixedPosition) continue;
                if (kv.Value == null || kv.Value.Count == 0) continue;

                ag.Path ??= new MapfPath();
                ag.Path.Clear();

                // Coalesce colinear zero-wait straight segments (StopAtNode = false) matching SpaceTimeAStar
                // whenever Graph.getIntermediateNodes(anchor, target) reproduces the exact intermediate sequence.
                var steps = kv.Value;
                int n = steps.Count;
                var stopFlags = new bool[n];
                for (int k = 0; k < n; k++) stopFlags[k] = true;

                int i = 0;
                while (i < n - 1)
                {
                    int anchor = steps[i].Node;
                    int far = i + 1;
                    while (far + 1 < n && steps[far].WaitS <= 1e-6)
                    {
                        int candEnd = steps[far + 1].Node;
                        var expectedMids = Graph.getIntermediateNodes(anchor, candEnd);
                        int span = (far + 1) - i - 1;
                        if (expectedMids != null && expectedMids.Count == span)
                        {
                            bool exact = true;
                            for (int m = 0; m < span; m++)
                            {
                                if (expectedMids[m] != steps[i + 1 + m].Node)
                                {
                                    exact = false;
                                    break;
                                }
                            }
                            if (exact)
                            {
                                far++;
                                continue;
                            }
                        }
                        break;
                    }
                    for (int m = i + 1; m < far; m++)
                        stopFlags[m] = false;
                    i = far;
                }

                for (int k = 0; k < n; k++)
                {
                    ag.Path.AddLast(steps[k].Node, stopFlags[k], steps[k].WaitS);
                }
                AgentPathsAssigned++;
            }
        }

        public void Dispose()
        {
            try
            {
                if (_client.Connected)
                {
                    _writer.WriteLine("{\"cmd\":\"shutdown\"}");
                    _reader.ReadLine();
                }
            }
            catch
            {
                // Ignore clean shutdown errors
            }
            _writer.Dispose();
            _reader.Dispose();
            _client.Dispose();
        }
    }
}
