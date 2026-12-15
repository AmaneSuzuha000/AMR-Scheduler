using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;
using RAWSimO.Live.Drivers;
using RAWSimO.Live.Networking;
using RAWSimO.Live.Protocol;
using Xunit;

namespace RAWSimO.Live.Tests;

/// <summary>
/// Phase-2 hardening tests for the live link and the protocol it speaks.
///
/// <para>
/// Every test here pins behaviour that only shows up when something goes wrong: a bridge that is
/// not on this machine, a token that must be presented before the hello, a refusal that must not
/// be retried, an idle socket that must not look connected, a subscriber that throws, and numbers
/// that arrive in a shape that is not a number. Those are the cases a happy-path test never
/// reaches, so each one is a named, separate test rather than a branch inside another.
/// </para>
/// </summary>
public class SecurityAndProtocolHardeningTests
{
    private static readonly TimeSpan Window = TimeSpan.FromSeconds(10);

    // ----------------------------------------------------------------- T6-01

    [Theory]
    [InlineData("localhost", true)]
    [InlineData("LOCALHOST", true)]
    [InlineData("localhost.", true)]
    [InlineData("127.0.0.1", true)]
    [InlineData("127.8.9.10", true)]
    [InlineData("::1", true)]
    [InlineData("[::1]", true)]
    [InlineData("10.20.30.40", false)]
    [InlineData("0.0.0.0", false)]
    [InlineData("bridge.plant.local", false)]
    [InlineData("", false)]
    [InlineData("   ", false)]
    [InlineData(null, false)]
    public void LoopbackRecognitionIsExact(string? host, bool expected)
    {
        Assert.Equal(expected, LiveTcpClient.IsLoopbackHost(host));
    }

    [Fact]
    public void SecurityDefaultsAreConservative()
    {
        var options = new LiveClientOptions();

        // Silence on the wire must never mean "commands are allowed": both the transport switch
        // and the token default to absent, and the escape hatch defaults to closed.
        Assert.False(options.UseTls);
        Assert.Null(options.AuthToken);
        Assert.False(options.AllowInsecureNonLoopback);
        Assert.Null(options.TlsTargetHost);
        Assert.Equal(15_000, options.ReadTimeoutMs);
        Assert.Equal(5_000, options.WriteTimeoutMs);
    }

    [Fact]
    public async Task NonLoopbackPlaintextIsRefused()
    {
        var options = new LiveClientOptions { Host = "10.20.30.40", Port = 9300 };
        await using var client = new LiveTcpClient(options);

        var refusal = Assert.Throws<InvalidOperationException>(() => client.EnsureTransportSecurity());
        Assert.Contains("non-loopback", refusal.Message);

        // The refusal must reach a caller that only starts the client, not just one that reads
        // the options itself; otherwise the failure would be hidden in a background task.
        await Assert.ThrowsAsync<InvalidOperationException>(() => client.StartAsync());
        Assert.Equal(LiveConnectionState.Disconnected, client.State);
        Assert.False(client.Connected);
    }

    [Theory]
    [InlineData(false, null, false)]
    [InlineData(false, "shared-secret", false)]
    [InlineData(true, null, false)]
    [InlineData(true, "  ", false)]
    [InlineData(true, "shared-secret", true)]
    public void NonLoopbackNeedsBothTlsAndToken(bool useTls, string? token, bool allowed)
    {
        var options = new LiveClientOptions { Host = "10.20.30.40", Port = 9300, UseTls = useTls, AuthToken = token };
        var client = new LiveTcpClient(options);

        if (allowed)
        {
            client.EnsureTransportSecurity();
            Assert.True(client.UseTls);
            Assert.True(client.HasAuthToken);
        }
        else
        {
            Assert.Throws<InvalidOperationException>(() => client.EnsureTransportSecurity());
        }
    }

    [Fact]
    public void InsecureNonLoopbackEscapeIsExplicit()
    {
        var client = new LiveTcpClient(new LiveClientOptions
        {
            Host = "10.20.30.40",
            Port = 9300,
            AllowInsecureNonLoopback = true,
        });

        client.EnsureTransportSecurity();
        Assert.False(client.UseTls);
        Assert.False(client.HasAuthToken);
    }

    [Fact]
    public async Task AuthTokenIsPresentedBeforeTheHello()
    {
        var listener = StartLoopbackListener();
        try
        {
            var port = PortOf(listener);
            await using var client = new LiveTcpClient(new LiveClientOptions
            {
                Host = "127.0.0.1",
                Port = port,
                AuthToken = "bench-token",
                ConnectTimeout = Window,
                HelloTimeout = Window,
            });
            var hello = new TaskCompletionSource<HelloMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
            client.HelloReceived += message => hello.TrySetResult(message);
            await client.StartAsync();

            using var server = await listener.AcceptTcpClientAsync().WaitAsync(Window);
            using var stream = server.GetStream();
            using var reader = new StreamReader(stream, new UTF8Encoding(false), false, 4096, leaveOpen: true);

            // The bridge compares this line before it will greet, so it has to be the first bytes
            // on the wire, in exactly the shape tools/live_bridge parses.
            var authLine = await reader.ReadLineAsync().WaitAsync(Window);
            Assert.False(string.IsNullOrWhiteSpace(authLine));
            using (var document = JsonDocument.Parse(authLine!))
            {
                Assert.Equal("auth", document.RootElement.GetProperty("type").GetString());
                Assert.Equal("bench-token", document.RootElement.GetProperty("token").GetString());
            }

            using var writer = new StreamWriter(stream, new UTF8Encoding(false)) { AutoFlush = true };
            await writer.WriteLineAsync("{\"type\":\"hello\",\"vehicle\":\"agv1\",\"proto\":1,\"frame\":\"chassis\"}");
            var greeted = await hello.Task.WaitAsync(Window);
            Assert.Equal("agv1", greeted.Vehicle);
            await client.StopAsync();
        }
        finally
        {
            listener.Stop();
        }
    }

    // ----------------------------------------------------------------- T6-02

    [Fact]
    public void HelloActuationDefaultsToDisabled()
    {
        var hello = Assert.IsType<HelloMessage>(LiveMessageParser.Parse(
            "{\"type\":\"hello\",\"vehicle\":\"agv1\",\"proto\":1,\"frame\":\"chassis\"}"));

        // An unannounced actuator is treated as unable to actuate. Reading silence as permission
        // is the one default a console must never choose.
        Assert.False(hello.ActuationEnabled);
        Assert.Equal(HelloMessage.SupportedSchema, hello.Schema);
    }

    [Fact]
    public void HelloParsesAnnouncedActuation()
    {
        var hello = Assert.IsType<HelloMessage>(LiveMessageParser.Parse(
            "{\"type\":\"hello\",\"vehicle\":\"agv1\",\"proto\":1,\"frame\":\"chassis\",\"actuation_enabled\":true}"));

        Assert.True(hello.ActuationEnabled);
    }

    // ----------------------------------------------------------------- T6-03

    [Theory]
    [InlineData("unauthorized", true)]
    [InlineData("Unauthorized", true)]
    [InlineData(" active_client_lease_held ", true)]
    [InlineData("ACTIVE_CLIENT_LEASE_HELD", true)]
    [InlineData("actuation_disabled", false)]
    [InlineData("odom_stale", false)]
    [InlineData("", false)]
    [InlineData(null, false)]
    public void ErrorTerminalityFollowsTheReason(string? reason, bool terminal)
    {
        Assert.Equal(terminal, ErrorMessage.IsTerminalReason(reason));
        if (reason is null) return;
        if (string.IsNullOrWhiteSpace(reason))
        {
            Assert.Throws<FormatException>(() => LiveMessageParser.Parse("{\"type\":\"error\",\"reason\":\"\"}"));
            return;
        }
        var error = Assert.IsType<ErrorMessage>(LiveMessageParser.Parse(
            "{\"type\":\"error\",\"reason\":\"" + reason.Trim() + "\"}"));
        Assert.Equal(terminal, error.IsTerminal);
    }

    [Fact]
    public void RouteDecisionReportsThePythonDecisionVerbatim()
    {
        var decision = Assert.IsType<RouteDecisionMessage>(LiveMessageParser.Parse(
            "{\"type\":\"route_decision\",\"action\":\"reroute\",\"robot_id\":\"agv2\"," +
            "\"blocked_edge\":[\"n1\",\"n2\"],\"nodes\":[\"n1\",\"n3\",\"n2\"],\"meters\":12.5," +
            "\"reason\":\"edge blocked\"}"));

        Assert.Equal("reroute", decision.Action);
        Assert.Equal("agv2", decision.RobotId);
        Assert.Equal(new[] { "n1", "n2" }, decision.BlockedEdge);
        Assert.Equal(new[] { "n1", "n3", "n2" }, decision.Nodes);
        Assert.Equal(12.5, decision.Meters);
        Assert.Equal("edge blocked", decision.Reason);
    }

    [Fact]
    public void DoneKeepsAbsentScalarsUnknown()
    {
        var done = Assert.IsType<DoneMessage>(LiveMessageParser.Parse(
            "{\"type\":\"done\",\"step\":120,\"summary\":\"run finished\"}"));
        Assert.Equal(120L, done.Step);
        Assert.Equal("run finished", done.Summary);

        // A step the producer did not report is unknown, not step zero.
        var bare = Assert.IsType<DoneMessage>(LiveMessageParser.Parse("{\"type\":\"done\"}"));
        Assert.Null(bare.Step);
        Assert.Null(bare.Summary);
    }

    [Fact]
    public async Task RouteDecisionAndDoneReachTheirSubscribers()
    {
        var listener = StartLoopbackListener();
        try
        {
            var port = PortOf(listener);
            await using var client = new LiveTcpClient(new LiveClientOptions
            {
                Host = "127.0.0.1",
                Port = port,
                ConnectTimeout = Window,
                HelloTimeout = Window,
            });
            var hello = new TaskCompletionSource<HelloMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
            var decision = new TaskCompletionSource<RouteDecisionMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
            var done = new TaskCompletionSource<DoneMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
            client.HelloReceived += message => hello.TrySetResult(message);
            client.RouteDecisionReceived += message => decision.TrySetResult(message);
            client.DoneReceived += message => done.TrySetResult(message);
            await client.StartAsync();

            using var server = await listener.AcceptTcpClientAsync().WaitAsync(Window);
            using var stream = server.GetStream();
            using var writer = new StreamWriter(stream, new UTF8Encoding(false)) { AutoFlush = true };
            await writer.WriteLineAsync("{\"type\":\"hello\",\"vehicle\":\"agv1\",\"proto\":1,\"frame\":\"chassis\"}");
            await hello.Task.WaitAsync(Window);

            await writer.WriteLineAsync("{\"type\":\"route_decision\",\"action\":\"reassign\",\"robot_id\":\"agv1\"}");
            await writer.WriteLineAsync("{\"type\":\"done\",\"step\":900,\"summary\":\"finished\"}");

            var reported = await decision.Task.WaitAsync(Window);
            Assert.Equal("reassign", reported.Action);
            var finished = await done.Task.WaitAsync(Window);
            Assert.Equal(900L, finished.Step);
            Assert.True(client.Connected);
            await client.StopAsync();
        }
        finally
        {
            listener.Stop();
        }
    }

    [Fact]
    public async Task TerminalRefusalAtHandshakeStopsReconnecting()
    {
        var listener = StartLoopbackListener();
        try
        {
            var port = PortOf(listener);
            await using var client = new LiveTcpClient(new LiveClientOptions
            {
                Host = "127.0.0.1",
                Port = port,
                ConnectTimeout = Window,
                HelloTimeout = Window,
            });
            var refusal = new TaskCompletionSource<ErrorMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
            var disconnected = new TaskCompletionSource<LiveConnectionState>(TaskCreationOptions.RunContinuationsAsynchronously);
            client.ErrorReceived += message => refusal.TrySetResult(message);
            client.StateChanged += state =>
            {
                if (state == LiveConnectionState.Disconnected) disconnected.TrySetResult(state);
            };
            await client.StartAsync();

            using var server = await listener.AcceptTcpClientAsync().WaitAsync(Window);
            using var stream = server.GetStream();
            using var writer = new StreamWriter(stream, new UTF8Encoding(false)) { AutoFlush = true };
            // A refused admission is answered instead of greeted: the socket never reaches hello.
            await writer.WriteLineAsync("{\"type\":\"error\",\"reason\":\"unauthorized\"}");

            var error = await refusal.Task.WaitAsync(Window);
            Assert.True(error.IsTerminal);
            Assert.Equal(ErrorMessage.UnauthorizedReason, error.Reason);

            Assert.Equal(LiveConnectionState.Disconnected, await disconnected.Task.WaitAsync(Window));
            Assert.True(client.IsTerminal);
            Assert.False(client.Connected);

            // The whole point of the terminal flag: no retry against a bridge that keeps saying no.
            var retry = listener.AcceptTcpClientAsync();
            var race = await Task.WhenAny(retry, Task.Delay(TimeSpan.FromSeconds(1)));
            if (retry.IsCompleted) retry.Result.Dispose();
            Assert.True(race != retry, "the client reconnected after a terminal refusal");
        }
        finally
        {
            listener.Stop();
        }
    }

    [Fact]
    public async Task TerminalRefusalMidSessionStopsReconnecting()
    {
        var listener = StartLoopbackListener();
        try
        {
            var port = PortOf(listener);
            await using var client = new LiveTcpClient(new LiveClientOptions
            {
                Host = "127.0.0.1",
                Port = port,
                ConnectTimeout = Window,
                HelloTimeout = Window,
            });
            var hello = new TaskCompletionSource<HelloMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
            var refusal = new TaskCompletionSource<ErrorMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
            client.HelloReceived += message => hello.TrySetResult(message);
            client.ErrorReceived += message => refusal.TrySetResult(message);
            await client.StartAsync();

            using var server = await listener.AcceptTcpClientAsync().WaitAsync(Window);
            using var stream = server.GetStream();
            using var writer = new StreamWriter(stream, new UTF8Encoding(false)) { AutoFlush = true };
            await writer.WriteLineAsync("{\"type\":\"hello\",\"vehicle\":\"agv1\",\"proto\":1,\"frame\":\"chassis\"}");
            await hello.Task.WaitAsync(Window);

            await writer.WriteLineAsync("{\"type\":\"error\",\"reason\":\"active_client_lease_held\"}");

            var error = await refusal.Task.WaitAsync(Window);
            Assert.True(error.IsTerminal);
            Assert.Equal(ErrorMessage.LeaseHeldReason, error.Reason);

            var deadline = DateTime.UtcNow + Window;
            while (client.Connected && DateTime.UtcNow < deadline) await Task.Delay(20);
            Assert.True(client.IsTerminal);
            Assert.False(client.Connected);
            await client.StopAsync();
        }
        finally
        {
            listener.Stop();
        }
    }

    // ----------------------------------------------------------------- T6-04

    [Theory]
    [InlineData("{\"type\":\"pose\",\"vehicle\":\"agv1\",\"seq\":1,\"t\":1,\"x\":true,\"y\":0,\"yaw\":0}")]
    [InlineData("{\"type\":\"pose\",\"vehicle\":\"agv1\",\"seq\":1,\"t\":1,\"x\":null,\"y\":0,\"yaw\":0}")]
    [InlineData("{\"type\":\"pose\",\"vehicle\":\"agv1\",\"seq\":1,\"t\":1,\"x\":[1],\"y\":0,\"yaw\":0}")]
    [InlineData("{\"type\":\"pose\",\"vehicle\":\"agv1\",\"seq\":1,\"t\":1,\"x\":{\"v\":1},\"y\":0,\"yaw\":0}")]
    [InlineData("{\"type\":\"pose\",\"vehicle\":\"agv1\",\"seq\":1,\"t\":1,\"x\":\"1.5\",\"y\":0,\"yaw\":0}")]
    [InlineData("{\"type\":\"pose\",\"vehicle\":\"agv1\",\"seq\":true,\"t\":1,\"x\":0,\"y\":0,\"yaw\":0}")]
    [InlineData("{\"type\":\"pose\",\"vehicle\":\"agv1\",\"seq\":\"7\",\"t\":1,\"x\":0,\"y\":0,\"yaw\":0}")]
    [InlineData("{\"type\":\"status\",\"battery\":\"full\"}")]
    [InlineData("{\"type\":\"status\",\"battery\":[]}")]
    [InlineData("{\"type\":\"ping\",\"t1\":\"now\"}")]
    [InlineData("{\"type\":\"route_result\",\"meters\":\"far\"}")]
    [InlineData("{\"type\":\"route_request\",\"target\":\"t\",\"from\":[\"a\",\"b\"]}")]
    [InlineData("{\"type\":\"nav\",\"goal\":\"g\",\"path\":[[true,0]]}")]
    [InlineData("{\"type\":\"nav\",\"goal\":\"g\",\"path\":[[0,\"1\"]]}")]
    public void MalformedNumericKindsAreRejectedCleanly(string line)
    {
        // The value is well-formed JSON but not a number. Coercing it (or throwing something
        // other than FormatException) would either corrupt the pose pipeline or crash the
        // reader loop, so the parser has to reject it by kind.
        var parsed = LiveMessageParser.TryParse(line, out var message, out var error);
        Assert.False(parsed);
        Assert.Null(message);
        Assert.False(string.IsNullOrWhiteSpace(error));
        Assert.Throws<FormatException>(() => LiveMessageParser.Parse(line));
    }

    // ----------------------------------------------------------------- T6-05 / T6-07

    [Fact]
    public async Task ConnectedIsFalseBeforeTheHandshake()
    {
        var listener = StartLoopbackListener();
        try
        {
            var port = PortOf(listener);
            await using var client = new LiveTcpClient(new LiveClientOptions
            {
                Host = "127.0.0.1",
                Port = port,
                ConnectTimeout = Window,
                HelloTimeout = Window,
            });
            var hello = new TaskCompletionSource<HelloMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
            client.HelloReceived += message => hello.TrySetResult(message);
            await client.StartAsync();

            using var server = await listener.AcceptTcpClientAsync().WaitAsync(Window);
            using var stream = server.GetStream();
            using var writer = new StreamWriter(stream, new UTF8Encoding(false)) { AutoFlush = true };

            await WaitForStateAsync(client, LiveConnectionState.WaitingHello);
            // A socket with no session is not a connected session: nothing may be sent on it.
            Assert.False(client.Connected);
            await Assert.ThrowsAsync<InvalidOperationException>(() => client.SendAsync(new PingMessage(1.0)));

            await writer.WriteLineAsync("{\"type\":\"hello\",\"vehicle\":\"agv1\",\"proto\":1,\"frame\":\"chassis\"}");
            await hello.Task.WaitAsync(Window);
            Assert.True(client.Connected);
            Assert.Equal(LiveConnectionState.Connected, client.State);
            await client.StopAsync();
        }
        finally
        {
            listener.Stop();
        }
    }

    [Fact]
    public async Task IdleBridgeIsNotHeldConnected()
    {
        var listener = StartLoopbackListener();
        try
        {
            var port = PortOf(listener);
            await using var client = new LiveTcpClient(new LiveClientOptions
            {
                Host = "127.0.0.1",
                Port = port,
                ConnectTimeout = Window,
                HelloTimeout = Window,
                ReadTimeoutMs = 300,
            });
            var hello = new TaskCompletionSource<HelloMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
            var reported = new TaskCompletionSource<Exception>(TaskCreationOptions.RunContinuationsAsynchronously);
            client.HelloReceived += message => hello.TrySetResult(message);
            client.Error += exception => reported.TrySetResult(exception);
            await client.StartAsync();

            using var server = await listener.AcceptTcpClientAsync().WaitAsync(Window);
            using var stream = server.GetStream();
            using var writer = new StreamWriter(stream, new UTF8Encoding(false)) { AutoFlush = true };
            await writer.WriteLineAsync("{\"type\":\"hello\",\"vehicle\":\"agv1\",\"proto\":1,\"frame\":\"chassis\"}");
            await hello.Task.WaitAsync(Window);

            // The server now says nothing at all. Without the idle deadline the client would sit
            // in Connected forever, because a silent socket looks exactly like a quiet bridge.
            var failure = await reported.Task.WaitAsync(Window);
            Assert.False(string.IsNullOrWhiteSpace(failure.Message));

            var deadline = DateTime.UtcNow + Window;
            while (client.Connected && DateTime.UtcNow < deadline) await Task.Delay(20);
            Assert.False(client.Connected);
            await client.StopAsync();
        }
        finally
        {
            listener.Stop();
        }
    }

    [Fact]
    public async Task SendAfterDisposeReportsNotConnected()
    {
        var client = new LiveTcpClient(new LiveClientOptions { Host = "127.0.0.1", Port = 9300 });
        await client.DisposeAsync();

        // A lifetime race must read as "not connected", never as an ObjectDisposedException
        // escaping from a stream the reconnect loop already replaced.
        await Assert.ThrowsAsync<InvalidOperationException>(() => client.SendAsync(new PingMessage(1.0)));
        await Assert.ThrowsAsync<InvalidOperationException>(() => client.StartAsync());
    }

    // ----------------------------------------------------------------- T6-08

    [Fact]
    public async Task ThrowingSubscriberDoesNotTearDownTheLink()
    {
        var listener = StartLoopbackListener();
        try
        {
            var port = PortOf(listener);
            await using var client = new LiveTcpClient(new LiveClientOptions
            {
                Host = "127.0.0.1",
                Port = port,
                ConnectTimeout = Window,
                HelloTimeout = Window,
            });
            var hello = new TaskCompletionSource<HelloMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
            var pose = new TaskCompletionSource<PoseMessage>(TaskCreationOptions.RunContinuationsAsynchronously);
            var subscriberError = new TaskCompletionSource<Exception>(TaskCreationOptions.RunContinuationsAsynchronously);
            // An array element is a stable ref target for Interlocked from inside a lambda.
            var transportErrors = new int[1];
            client.HelloReceived += message =>
            {
                hello.TrySetResult(message);
                throw new InvalidOperationException("subscriber bug");
            };
            client.MessageReceived += message =>
            {
                if (message is PoseMessage parsed) pose.TrySetResult(parsed);
            };
            client.SubscriberError += exception => subscriberError.TrySetResult(exception);
            client.Error += _ => Interlocked.Increment(ref transportErrors[0]);
            await client.StartAsync();

            using var server = await listener.AcceptTcpClientAsync().WaitAsync(Window);
            using var stream = server.GetStream();
            using var writer = new StreamWriter(stream, new UTF8Encoding(false)) { AutoFlush = true };
            await writer.WriteLineAsync("{\"type\":\"hello\",\"vehicle\":\"agv1\",\"proto\":1,\"frame\":\"chassis\"}");
            await hello.Task.WaitAsync(Window);

            var bug = await subscriberError.Task.WaitAsync(Window);
            Assert.Contains("subscriber bug", bug.Message);

            // The link must still be live: the throwing handler is one consumer's fault, so the
            // next message has to arrive and no transport error may be reported.
            await writer.WriteLineAsync("{\"type\":\"pose\",\"vehicle\":\"agv1\",\"seq\":3,\"t\":2.5,\"x\":1.5,\"y\":-0.5,\"yaw\":0.25}");
            var received = await pose.Task.WaitAsync(Window);
            Assert.Equal(3, received.Seq);
            Assert.Equal(1.5, received.X, 12);
            Assert.True(client.Connected);
            Assert.Equal(0, Volatile.Read(ref transportErrors[0]));
            await client.StopAsync();
        }
        finally
        {
            listener.Stop();
        }
    }

    // ----------------------------------------------------------------- T6-06

    [Theory]
    [InlineData("2.0")]
    [InlineData("1.1")]
    [InlineData("0.9")]
    [InlineData("1")]
    [InlineData("")]
    public void UnsupportedSchemaIsRejected(string schema)
    {
        var line = "{\"type\":\"hello\",\"vehicle\":\"agv1\",\"proto\":1,\"frame\":\"chassis\",\"schema\":\"" + schema + "\"}";
        var parsed = LiveMessageParser.TryParse(line, out var message, out var error);

        // An announced dialect this build does not implement would give the same field names a
        // different meaning, so the handshake is refused instead of half-read.
        Assert.False(parsed);
        Assert.Null(message);
        Assert.False(string.IsNullOrWhiteSpace(error));
        Assert.Contains("schema", error);
    }

    [Fact]
    public void UnsupportedFleetSchemaIsRejected()
    {
        Assert.False(LiveMessageParser.TryParse(
            "{\"type\":\"hello\",\"schema\":\"9.9\",\"network\":{\"nodes\":[],\"edges\":[]}}", out _, out var error));
        Assert.False(string.IsNullOrWhiteSpace(error));
        Assert.Contains("schema", error);
    }

    [Fact]
    public void SupportedSchemaIsAccepted()
    {
        var hello = Assert.IsType<HelloMessage>(LiveMessageParser.Parse(
            "{\"type\":\"hello\",\"vehicle\":\"agv1\",\"proto\":1,\"frame\":\"chassis\",\"schema\":\"1.0\"}"));
        Assert.Equal(HelloMessage.SupportedSchema, hello.Schema);
    }

    // ----------------------------------------------------------------- T6-09

    [Fact]
    public void WheelOdometryRejectsNonFinitePose()
    {
        Assert.Throws<ArgumentOutOfRangeException>(() => new WheelOdometry(ScoutMiniGeometry.Default, double.NaN, 0.0, 0.0));
        Assert.Throws<ArgumentOutOfRangeException>(() => new WheelOdometry(ScoutMiniGeometry.Default, 0.0, double.PositiveInfinity, 0.0));
        Assert.Throws<ArgumentOutOfRangeException>(() => new WheelOdometry(ScoutMiniGeometry.Default, 0.0, 0.0, double.NaN));

        var odometry = new WheelOdometry(ScoutMiniGeometry.Default, 1.0, 2.0, 0.5);
        Assert.Throws<ArgumentOutOfRangeException>(() => odometry.Reset(double.NaN, 0.0, 0.0));
        Assert.Throws<ArgumentOutOfRangeException>(() => odometry.Reset(0.0, double.NegativeInfinity, 0.0));
        Assert.Throws<ArgumentOutOfRangeException>(() => odometry.Reset(0.0, 0.0, double.PositiveInfinity));

        // A refused reseat must not have moved the integrator half-way.
        Assert.Equal(1.0, odometry.X);
        Assert.Equal(2.0, odometry.Y);
        Assert.Equal(0.5, odometry.Yaw);
    }

    [Fact]
    public void DriftToleranceFailsClosedOnNonFinite()
    {
        var poisoned = new DriftReport();
        poisoned.Add(new DriftSample(1.0, double.NaN, 0.0, 0.0, 0.0, 0.0, 0.0));
        Assert.False(double.IsFinite(poisoned.FinalPositionError));
        Assert.True(poisoned.ExceedsTolerance(0.1));
        Assert.True(poisoned.ExceedsTolerance(double.NaN));

        var withinTolerance = new DriftReport();
        withinTolerance.Add(new DriftSample(1.0, 0.2, 0.0, 0.0, 0.0, 0.0, double.NaN));
        Assert.False(withinTolerance.ExceedsTolerance(0.5));
        Assert.True(withinTolerance.ExceedsYawTolerance(0.5));
        Assert.True(withinTolerance.ExceedsYawTolerance(double.NaN));

        var healthy = new DriftReport();
        healthy.Add(new DriftSample(1.0, 0.2, 0.0, 0.0, 0.0, 0.0, 0.0));
        Assert.False(healthy.ExceedsTolerance(0.5));
        Assert.False(healthy.ExceedsYawTolerance(0.5));
    }

    // ------------------------------------------------------------------ helpers

    private static TcpListener StartLoopbackListener()
    {
        var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        return listener;
    }

    private static int PortOf(TcpListener listener) => ((IPEndPoint)listener.LocalEndpoint).Port;

    private static async Task WaitForStateAsync(LiveTcpClient client, LiveConnectionState expected)
    {
        var deadline = DateTime.UtcNow + Window;
        while (client.State != expected && DateTime.UtcNow < deadline) await Task.Delay(20);
        Assert.Equal(expected, client.State);
    }
}
