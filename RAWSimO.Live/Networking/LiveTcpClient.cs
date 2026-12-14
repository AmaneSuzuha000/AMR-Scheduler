using System.Net;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Text.Json;
using RAWSimO.Live.Protocol;
using RAWSimO.Live.Tracking;

namespace RAWSimO.Live.Networking;

/// <summary>Connection state of <see cref="LiveTcpClient"/>.</summary>
public enum LiveConnectionState
{
    /// <summary>Not connected and not trying.</summary>
    Disconnected,
    /// <summary>TCP connection is being established.</summary>
    Connecting,
    /// <summary>TCP is connected; waiting for the bridge's hello message.</summary>
    WaitingHello,
    /// <summary>Hello received; messages are flowing.</summary>
    Connected,
    /// <summary>Connection was lost and a retry is scheduled.</summary>
    Reconnecting,
}

/// <summary>Options for the live TCP client.</summary>
public sealed class LiveClientOptions
{
    /// <summary>Bridge host.</summary>
    public string Host { get; set; } = "127.0.0.1";

    /// <summary>Bridge port.</summary>
    public int Port { get; set; } = 9300;

    /// <summary>TCP connect timeout.</summary>
    public TimeSpan ConnectTimeout { get; set; } = TimeSpan.FromSeconds(2);

    /// <summary>Time allowed for the bridge's hello after TCP connects.</summary>
    public TimeSpan HelloTimeout { get; set; } = TimeSpan.FromSeconds(2);

    /// <summary>Initial hello and ordinary message limit; at most 64 KiB of UTF-8 bytes.</summary>
    public int MaxLineBytes { get; set; } = LiveMessageParser.MaxLineBytes;

    /// <summary>Observation limit after a valid fleet hello; at most 4 MiB of UTF-8 bytes.</summary>
    public int MaxFleetLineBytes { get; set; } = LiveMessageParser.MaxFleetLineBytes;

    /// <summary>
    /// Encrypt the link with TLS. Off by default, because the local development bridge
    /// (<c>tools/live_bridge</c>) speaks plaintext on loopback; a non-loopback link is
    /// refused unless this is on and an <see cref="AuthToken"/> is configured.
    /// </summary>
    public bool UseTls { get; set; }

    /// <summary>
    /// Shared secret the bridge expects as its first line. The producer compares it in
    /// constant time and answers a wrong or missing token with an <c>unauthorized</c>
    /// <see cref="ErrorMessage"/>, which is terminal: the client does not retry.
    /// </summary>
    public string? AuthToken { get; set; }

    /// <summary>
    /// Accepted escape hatch for a plaintext non-loopback link (an isolated bench VLAN the
    /// operator owns). It is deliberately explicit: silence must never be read as consent to
    /// send commands over an unauthenticated network.
    /// </summary>
    public bool AllowInsecureNonLoopback { get; set; }

    /// <summary>
    /// Host name the TLS certificate is validated against. Defaults to <see cref="Host"/> so the
    /// name on the wire is also the name that must match the certificate.
    /// </summary>
    public string? TlsTargetHost { get; set; }

    /// <summary>
    /// Milliseconds a single read may stay idle before the link is treated as dead. Zero or
    /// negative disables the idle timeout. Defaults to 15 s: a scheduling stream that has gone
    /// quiet is indistinguishable from a frozen one, so the client must notice and reconnect.
    /// </summary>
    public int ReadTimeoutMs { get; set; } = 15_000;

    /// <summary>
    /// Milliseconds a single send may take before it is abandoned. Zero or negative disables the
    /// write timeout. Defaults to 5 s, so a stalled peer cannot block the sending thread forever.
    /// </summary>
    public int WriteTimeoutMs { get; set; } = 5_000;
}

/// <summary>
/// Asynchronous newline-framed JSON client with automatic reconnect. The
/// receive loop never touches WPF; consumers subscribe to
/// <see cref="MessageReceived"/> and marshal to their own UI thread.
/// </summary>
public sealed class LiveTcpClient : IAsyncDisposable
{
    private readonly LiveClientOptions _options;
    private readonly int _ordinaryLineBytes;
    private readonly int _fleetLineBytes;
    private readonly int _readTimeoutMs;
    private readonly int _writeTimeoutMs;
    private readonly SemaphoreSlim _sendLock = new(1, 1);
    private readonly object _lifecycleLock = new();
    private CancellationTokenSource? _cts;
    private Task? _loopTask;
    private TcpClient? _client;
    private Stream? _stream;
    private int _state = (int)LiveConnectionState.Disconnected;
    private int _backoffAttempt;
    private int _terminal;
    private int _disposed;

    /// <summary>Creates a client with the supplied options.</summary>
    public LiveTcpClient(LiveClientOptions? options = null)
    {
        _options = options ?? new LiveClientOptions();
        if (_options.MaxLineBytes <= 0 || _options.MaxLineBytes > LiveMessageParser.MaxLineBytes)
            throw new ArgumentOutOfRangeException(nameof(options), "Ordinary limit must be between 1 and 64 KiB.");
        if (_options.MaxFleetLineBytes <= 0 || _options.MaxFleetLineBytes > LiveMessageParser.MaxFleetLineBytes)
            throw new ArgumentOutOfRangeException(nameof(options), "Fleet limit must be between 1 byte and 4 MiB.");
        if (_options.Port is < 0 or > 65535)
            throw new ArgumentOutOfRangeException(nameof(options), "Port must be between 0 and 65535.");
        _ordinaryLineBytes = _options.MaxLineBytes;
        _fleetLineBytes = _options.MaxFleetLineBytes;
        // A non-positive timeout means "no timeout", which must not be turned into an
        // immediate cancellation by CancelAfter.
        _readTimeoutMs = Math.Max(0, _options.ReadTimeoutMs);
        _writeTimeoutMs = Math.Max(0, _options.WriteTimeoutMs);
    }

    /// <summary>Current connection state.</summary>
    public LiveConnectionState State => (LiveConnectionState)Volatile.Read(ref _state);

    /// <summary>
    /// True only while a transport stream is open *and* the handshake has completed, so a caller
    /// can never mistake "connected socket, hello pending" for "session established".
    /// </summary>
    public bool Connected => (LiveConnectionState)Volatile.Read(ref _state) == LiveConnectionState.Connected
        && Volatile.Read(ref _stream) is not null;

    /// <summary>
    /// True once the bridge answered with a terminal refusal (<c>unauthorized</c> or
    /// <c>active_client_lease_held</c>). The reconnect loop stops instead of hammering a bridge
    /// that will keep saying no.
    /// </summary>
    public bool IsTerminal => Volatile.Read(ref _terminal) != 0;

    /// <summary>True when this client encrypts its link with TLS.</summary>
    public bool UseTls => _options.UseTls;

    /// <summary>True when a shared secret was configured and will be presented on connect.</summary>
    public bool HasAuthToken => !string.IsNullOrWhiteSpace(_options.AuthToken);

    /// <summary>Raised for every parsed message, including the hello.</summary>
    public event Action<LiveMessage>? MessageReceived;

    /// <summary>Raised when a single-vehicle hello is received.</summary>
    public event Action<HelloMessage>? HelloReceived;

    /// <summary>
    /// Raised when the scheduling stream announces its network. A consumer needs this
    /// before it can place any frame: a frame names nodes and edges, not coordinates.
    /// </summary>
    public event Action<FleetHelloMessage>? FleetHelloReceived;

    /// <summary>
    /// Raised for every scheduling frame. Read-only: this channel never accepts
    /// commands, so there is no matching send path.
    /// </summary>
    public event Action<FleetFrameMessage>? FleetFrameReceived;

    /// <summary>Raised for a bridge-authored <see cref="ErrorMessage"/>.</summary>
    public event Action<ErrorMessage>? ErrorReceived;

    /// <summary>
    /// Raised when Python decided what happens to a vehicle that left its global route. The
    /// console only displays the decision; it never makes one.
    /// </summary>
    public event Action<RouteDecisionMessage>? RouteDecisionReceived;

    /// <summary>Raised for the final message of a finite run.</summary>
    public event Action<DoneMessage>? DoneReceived;

    /// <summary>Raised whenever the connection state changes.</summary>
    public event Action<LiveConnectionState>? StateChanged;

    /// <summary>Raised for recoverable I/O or parse errors.</summary>
    public event Action<Exception>? Error;

    /// <summary>
    /// Raised when a consumer's own event handler throws. The exception is reported here and
    /// swallowed: a bug in one subscriber must not be reported as a transport failure, and must
    /// not tear down the link the other subscribers are still reading.
    /// </summary>
    public event Action<Exception>? SubscriberError;

    /// <summary>
    /// True for hosts that need no transport security: <c>localhost</c>, <c>127.0.0.1</c>,
    /// <c>::1</c>, and any address for which <see cref="IPAddress.IsLoopback"/> holds. A name that
    /// is not an IP literal is not resolved here — it is treated as remote, because a DNS answer
    /// can change between the check and the connect.
    /// </summary>
    /// <param name="host">Host name or address literal taken from the options.</param>
    /// <returns>True when the host is unambiguously the local machine.</returns>
    public static bool IsLoopbackHost(string? host)
    {
        if (string.IsNullOrWhiteSpace(host)) return false;
        var candidate = host.Trim();
        if (candidate.StartsWith('[') && candidate.EndsWith(']') && candidate.Length > 2)
            candidate = candidate.Substring(1, candidate.Length - 2);
        if (candidate.EndsWith('.')) candidate = candidate.Substring(0, candidate.Length - 1);
        if (candidate.Length == 0) return false;
        if (string.Equals(candidate, "localhost", StringComparison.OrdinalIgnoreCase)) return true;
        return IPAddress.TryParse(candidate, out var address) && IPAddress.IsLoopback(address);
    }

    /// <summary>
    /// Enforces the transport contract for the configured host: loopback is free, anything else
    /// requires TLS and a shared secret unless the operator opted into an insecure link with
    /// <see cref="LiveClientOptions.AllowInsecureNonLoopback"/>.
    /// </summary>
    /// <exception cref="InvalidOperationException">The configured link would be plaintext and unauthenticated off-host.</exception>
    public void EnsureTransportSecurity()
    {
        if (IsLoopbackHost(_options.Host)) return;
        if (_options.AllowInsecureNonLoopback) return;
        if (_options.UseTls && HasAuthToken) return;
        throw new InvalidOperationException(
            $"Refusing to connect to non-loopback host '{_options.Host}': a remote live bridge requires both " +
            "TLS and an auth token. Set UseTls = true and AuthToken, or set AllowInsecureNonLoopback = true " +
            "to accept an unauthenticated plaintext link deliberately.");
    }

    /// <summary>Starts the connect/receive loop. Calling it twice is a no-op.</summary>
    /// <exception cref="InvalidOperationException">The configured endpoint would be reached insecurely.</exception>
    public Task StartAsync(CancellationToken cancellationToken = default)
    {
        lock (_lifecycleLock)
        {
            if (_loopTask is not null) return Task.CompletedTask;
            if (Volatile.Read(ref _disposed) != 0)
                throw new InvalidOperationException("The live client has been disposed.");
            // Refusing here, synchronously, keeps the refusal observable by the caller: a
            // background task would swallow it into a client that retried forever and never
            // told the operator why nothing arrived.
            EnsureTransportSecurity();
            Volatile.Write(ref _terminal, 0);
            _cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            var token = _cts.Token;
            _loopTask = Task.Run(() => RunAsync(token));
            return Task.CompletedTask;
        }
    }

    /// <summary>Stops the loop and closes the socket. No reconnect is attempted afterwards.</summary>
    public async Task StopAsync()
    {
        Task? loop;
        CancellationTokenSource? cts;
        lock (_lifecycleLock)
        {
            cts = _cts;
            _cts = null;
            cts?.Cancel();
            _client?.Close();
            loop = _loopTask;
            _loopTask = null;
        }
        if (loop is not null)
        {
            try { await loop.ConfigureAwait(false); }
            catch (OperationCanceledException) { }
        }
        cts?.Dispose();
    }

    /// <summary>
    /// Sends one message. Throws <see cref="InvalidOperationException"/> when the session is not
    /// established (or the client has been disposed) instead of surfacing the lifetime race as an
    /// <see cref="ObjectDisposedException"/> from a stream the reconnect loop already replaced.
    /// </summary>
    public async Task SendAsync(LiveMessage message, CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(message);
        if (Volatile.Read(ref _disposed) != 0)
            throw new InvalidOperationException("The live client has been disposed.");
        var bytes = Encoding.UTF8.GetBytes(LiveMessageParser.SerializeLine(message));
        try
        {
            await _sendLock.WaitAsync(cancellationToken).ConfigureAwait(false);
        }
        catch (ObjectDisposedException)
        {
            throw new InvalidOperationException("The live client has been disposed.");
        }
        try
        {
            // The stream is read under the same lock that guards the write: the reconnect loop
            // clears and replaces it in the finally block, and comparing it outside the lock let
            // a send reach a stream that had been cleared a moment later.
            var stream = Volatile.Read(ref _stream);
            if (stream is null || !Connected)
                throw new InvalidOperationException("The live client is not connected.");
            try
            {
                await WriteAsync(stream, bytes, cancellationToken).ConfigureAwait(false);
            }
            catch (ObjectDisposedException)
            {
                throw new InvalidOperationException("The live client is not connected.");
            }
            catch (IOException) when (Volatile.Read(ref _stream) is null)
            {
                throw new InvalidOperationException("The live client is not connected.");
            }
        }
        finally
        {
            _sendLock.Release();
        }
    }

    /// <inheritdoc />
    public async ValueTask DisposeAsync()
    {
        if (Interlocked.Exchange(ref _disposed, 1) != 0) return;
        await StopAsync().ConfigureAwait(false);
        _sendLock.Dispose();
    }

    private async Task RunAsync(CancellationToken cancellationToken)
    {
        try
        {
            EnsureTransportSecurity();
        }
        catch (InvalidOperationException refusal)
        {
            RaiseTransportError(refusal);
            SetState(LiveConnectionState.Disconnected);
            return;
        }

        while (!cancellationToken.IsCancellationRequested && !IsTerminal)
        {
            SetState(_backoffAttempt == 0 ? LiveConnectionState.Connecting : LiveConnectionState.Reconnecting);
            try
            {
                using var client = new TcpClient { NoDelay = true };
                using var connectCts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
                if (_options.ConnectTimeout > TimeSpan.Zero) connectCts.CancelAfter(_options.ConnectTimeout);
                await client.ConnectAsync(_options.Host, _options.Port, connectCts.Token).ConfigureAwait(false);
                _client = client;

                var stream = await OpenTransportAsync(client, cancellationToken).ConfigureAwait(false);
                try
                {
                    // The producer reads exactly this line before it emits its hello, so it has
                    // to arrive before anything else is written on the connection.
                    if (HasAuthToken) await SendAuthAsync(stream, cancellationToken).ConfigureAwait(false);

                    var reader = new Utf8LineReader(stream);
                    SetState(LiveConnectionState.WaitingHello);
                    var helloLine = await ReadLineWithTimeoutAsync(reader, _ordinaryLineBytes,
                        _options.HelloTimeout, cancellationToken)
                        .ConfigureAwait(false);
                    if (helloLine is null) throw new IOException("Connection closed before hello.");
                    // Both producers open with a message called "hello"; the parser has
                    // already decided which one this is by payload shape. Accept either
                    // here, otherwise the scheduling stream would fail the handshake and
                    // reconnect forever with no visible reason.
                    var first = LiveMessageParser.Parse(helloLine);
                    var singleHello = first as HelloMessage;
                    var fleetHello = first as FleetHelloMessage;
                    if (singleHello is null && fleetHello is null)
                    {
                        // A bridge that refuses admission answers the greeting with an error
                        // instead of a hello (wrong token, lease already held). That refusal is
                        // terminal and arrives *here*, before any session exists, so it must be
                        // recognised at the handshake or the client would retry forever against
                        // a bridge that will keep saying no.
                        if (first is ErrorMessage handshakeRefusal && handshakeRefusal.IsTerminal)
                        {
                            Interlocked.Exchange(ref _terminal, 1);
                            Dispatch(first);
                            break;
                        }
                        throw new IOException("The first message was not a hello.");
                    }
                    var fleetIdentity = fleetHello is null ? null : new FleetRunIdentity(fleetHello.Control);

                    // Published before the hello is announced: a consumer that reacts to the
                    // hello by sending a command must find a usable session, not a race.
                    Volatile.Write(ref _stream, stream);
                    SetState(LiveConnectionState.Connected);
                    _backoffAttempt = 0;
                    Dispatch(first);

                    while (!cancellationToken.IsCancellationRequested && !IsTerminal)
                    {
                        var line = await ReadLineWithIdleTimeoutAsync(reader,
                            fleetHello is null ? _ordinaryLineBytes : _fleetLineBytes,
                            cancellationToken).ConfigureAwait(false);
                        if (line is null) break;
                        LiveMessage? message;
                        string? error;
                        var parsed = fleetHello is null
                            ? LiveMessageParser.TryParse(line, out message, out error)
                            : LiveMessageParser.TryParseFleetStream(line, _ordinaryLineBytes, out message, out error);
                        if (!parsed)
                        {
                            RaiseTransportError(new FormatException(error));
                            continue;
                        }
                        if (message is null) continue;
                        // A restarted owner must announce its network on a fresh connection.
                        // Reject foreign observations and receipts before any consumer sees them.
                        fleetIdentity?.Observe(message);
                        var terminal = message is ErrorMessage refusal && refusal.IsTerminal;
                        Dispatch(message);
                        if (terminal)
                        {
                            // Both terminal reasons describe a refusal a reconnect would only
                            // repeat: stop here instead of hammering the bridge forever.
                            Interlocked.Exchange(ref _terminal, 1);
                            break;
                        }
                    }
                }
                finally
                {
                    Volatile.Write(ref _stream, null);
                    DisposeQuietly(stream);
                    _client?.Dispose();
                    _client = null;
                }
            }
            catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
            {
                break;
            }
            catch (Exception ex)
            {
                RaiseTransportError(ex);
            }
            finally
            {
                Volatile.Write(ref _stream, null);
                _client?.Dispose();
                _client = null;
            }

            if (cancellationToken.IsCancellationRequested || IsTerminal) break;
            SetState(LiveConnectionState.Reconnecting);
            try { await Task.Delay(NextBackoff(), cancellationToken).ConfigureAwait(false); }
            catch (OperationCanceledException) { break; }
        }
        SetState(LiveConnectionState.Disconnected);
    }

    /// <summary>
    /// Returns the stream messages are read from: the TCP stream itself, or an
    /// <see cref="SslStream"/> wrapped around it when <see cref="LiveClientOptions.UseTls"/> is
    /// set. The handshake uses the connect budget, so a peer that never completes it cannot hold
    /// the loop.
    /// </summary>
    private async Task<Stream> OpenTransportAsync(TcpClient client, CancellationToken cancellationToken)
    {
        var network = client.GetStream();
        if (!_options.UseTls) return network;

        var targetHost = string.IsNullOrWhiteSpace(_options.TlsTargetHost) ? _options.Host : _options.TlsTargetHost!;
        var ssl = new SslStream(network, leaveInnerStreamOpen: false);
        var sslOptions = new SslClientAuthenticationOptions
        {
            TargetHost = targetHost,
            EnabledSslProtocols = SslProtocols.None,
            // The leaf certificate is still validated against the platform trust store; only the
            // revocation lookup is skipped, because a plant network has no CRL/OCSP reachability
            // and a failed lookup would otherwise read as a failed handshake.
            CertificateRevocationCheckMode = X509RevocationMode.NoCheck,
        };
        try
        {
            using var handshake = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            if (_options.ConnectTimeout > TimeSpan.Zero) handshake.CancelAfter(_options.ConnectTimeout);
            await ssl.AuthenticateAsClientAsync(sslOptions, handshake.Token).ConfigureAwait(false);
            return ssl;
        }
        catch (OperationCanceledException) when (!cancellationToken.IsCancellationRequested)
        {
            ssl.Dispose();
            throw new IOException("Timed out during the TLS handshake with the live bridge.");
        }
        catch (Exception)
        {
            ssl.Dispose();
            throw;
        }
    }

    /// <summary>
    /// Presents the shared secret as the first line of the connection, in exactly the shape
    /// <c>tools/live_bridge</c> parses (<c>{"type":"auth","token":"..."}</c>).
    /// </summary>
    private async Task SendAuthAsync(Stream stream, CancellationToken cancellationToken)
    {
        var line = JsonSerializer.Serialize(new { type = "auth", token = _options.AuthToken }) + "\n";
        await WriteAsync(stream, Encoding.UTF8.GetBytes(line), cancellationToken).ConfigureAwait(false);
    }

    /// <summary>Writes one framed line, bounded by the configured write timeout.</summary>
    private async Task WriteAsync(Stream stream, byte[] bytes, CancellationToken cancellationToken)
    {
        if (_writeTimeoutMs <= 0)
        {
            await stream.WriteAsync(bytes, cancellationToken).ConfigureAwait(false);
            await stream.FlushAsync(cancellationToken).ConfigureAwait(false);
            return;
        }
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        deadline.CancelAfter(_writeTimeoutMs);
        try
        {
            await stream.WriteAsync(bytes, deadline.Token).ConfigureAwait(false);
            await stream.FlushAsync(deadline.Token).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (!cancellationToken.IsCancellationRequested)
        {
            throw new IOException($"The live bridge did not accept a write within {_writeTimeoutMs} ms.");
        }
    }

    private static async Task<string?> ReadLineWithTimeoutAsync(Utf8LineReader reader, int maximumBytes,
        TimeSpan timeout, CancellationToken cancellationToken)
    {
        using var helloTimeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        if (timeout > TimeSpan.Zero) helloTimeout.CancelAfter(timeout);
        try
        {
            return await reader.ReadLineAsync(maximumBytes, helloTimeout.Token).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (!cancellationToken.IsCancellationRequested)
        {
            throw new IOException("Timed out waiting for the bridge hello.");
        }
    }

    /// <summary>
    /// Reads one line with an idle deadline. A bridge that has stopped sending is dead even though
    /// its socket is still open, so silence becomes an <see cref="IOException"/> that the loop
    /// answers with a reconnect instead of a read that waits forever.
    /// </summary>
    private async Task<string?> ReadLineWithIdleTimeoutAsync(Utf8LineReader reader, int maximumBytes,
        CancellationToken cancellationToken)
    {
        if (_readTimeoutMs <= 0)
            return await reader.ReadLineAsync(maximumBytes, cancellationToken).ConfigureAwait(false);

        using var idle = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        idle.CancelAfter(_readTimeoutMs);
        try
        {
            return await reader.ReadLineAsync(maximumBytes, idle.Token).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (!cancellationToken.IsCancellationRequested)
        {
            throw new IOException($"The live bridge sent nothing for {_readTimeoutMs} ms.");
        }
    }

    private static void DisposeQuietly(Stream stream)
    {
        try { stream.Dispose(); }
        catch (Exception) { }
    }

    /// <summary>
    /// Routes one parsed message to its typed event and then to the catch-all event. Every
    /// callback is isolated: a throwing subscriber is reported on <see cref="SubscriberError"/>
    /// and never interrupts the reader or the remaining subscribers.
    /// </summary>
    private void Dispatch(LiveMessage message)
    {
        switch (message)
        {
            case HelloMessage hello: RaiseHello(hello); break;
            case FleetHelloMessage fleetHello: RaiseFleetHello(fleetHello); break;
            case FleetFrameMessage frame: RaiseFleetFrame(frame); break;
            case ErrorMessage error: RaiseMessageError(error); break;
            case RouteDecisionMessage decision: RaiseRouteDecision(decision); break;
            case DoneMessage done: RaiseDone(done); break;
        }
        RaiseMessage(message);
    }

    private void RaiseMessage(LiveMessage message)
    {
        try { MessageReceived?.Invoke(message); }
        catch (Exception ex) { ReportSubscriberError(ex); }
    }

    private void RaiseHello(HelloMessage hello)
    {
        try { HelloReceived?.Invoke(hello); }
        catch (Exception ex) { ReportSubscriberError(ex); }
    }

    private void RaiseFleetHello(FleetHelloMessage fleetHello)
    {
        try { FleetHelloReceived?.Invoke(fleetHello); }
        catch (Exception ex) { ReportSubscriberError(ex); }
    }

    private void RaiseFleetFrame(FleetFrameMessage frame)
    {
        try { FleetFrameReceived?.Invoke(frame); }
        catch (Exception ex) { ReportSubscriberError(ex); }
    }

    private void RaiseMessageError(ErrorMessage error)
    {
        try { ErrorReceived?.Invoke(error); }
        catch (Exception ex) { ReportSubscriberError(ex); }
    }

    private void RaiseRouteDecision(RouteDecisionMessage decision)
    {
        try { RouteDecisionReceived?.Invoke(decision); }
        catch (Exception ex) { ReportSubscriberError(ex); }
    }

    private void RaiseDone(DoneMessage done)
    {
        try { DoneReceived?.Invoke(done); }
        catch (Exception ex) { ReportSubscriberError(ex); }
    }

    private void RaiseTransportError(Exception exception)
    {
        try { Error?.Invoke(exception); }
        catch (Exception ex) { ReportSubscriberError(ex); }
    }

    private void ReportSubscriberError(Exception exception)
    {
        var handler = SubscriberError;
        if (handler is null) return;
        // Last line of defence: the reporter itself must not be able to stop the reader either.
        try { handler(exception); }
        catch (Exception) { }
    }

    private TimeSpan NextBackoff()
    {
        var exponent = Math.Min(_backoffAttempt, 4);
        _backoffAttempt++;
        var milliseconds = Math.Min(8000.0, 500.0 * Math.Pow(2.0, exponent));
        var jitter = 0.8 + Random.Shared.NextDouble() * 0.4;
        return TimeSpan.FromMilliseconds(milliseconds * jitter);
    }

    private void SetState(LiveConnectionState state)
    {
        var previous = Interlocked.Exchange(ref _state, (int)state);
        if (previous == (int)state) return;
        // The state has already been stored, so a throwing subscriber cannot leave the client
        // claiming the previous state.
        try { StateChanged?.Invoke(state); }
        catch (Exception ex) { ReportSubscriberError(ex); }
    }
}
