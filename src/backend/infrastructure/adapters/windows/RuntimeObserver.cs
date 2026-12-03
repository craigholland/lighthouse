#nullable enable

using System;
using System.Collections.Generic;
using System.IO;
using System.Net.Http;
using System.Net.Sockets;
using System.Net.WebSockets;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading;

public sealed class LighthouseRuntimeObserver : IDisposable
{
    private const string Schema = "6207620bfd8e98a03a36330ed5e416b551086b91202f93a3759a937065bf2ca7";
    private readonly HttpMessageInvoker _channel;
    private readonly ClientWebSocket _socket;
    private readonly string _context;
    private readonly string _expectedAgent;
    private long _request;
    private bool _initialized;

    public LighthouseRuntimeObserver(string path, string context, string schema, string expectedAgent)
    {
        if (schema != Schema || !Guid.TryParseExact(context, "D", out Guid id) || id.ToString("D") != context
            || expectedAgent.Length is < 10 or > 200 || !Regex.IsMatch(expectedAgent,
                @"(?:^|[/ ])0\.171\.0-alpha\.13\.2(?:$|[ (;])") || !Path.IsPathFullyQualified(path)
            || path.StartsWith(@"\\", StringComparison.Ordinal))
            throw new InvalidDataException();
        _context = context;
        _expectedAgent = expectedAgent;
        var endpoint = new UnixDomainSocketEndPoint(Path.GetFullPath(path));
        RequireOwnedDirectory(Path.GetDirectoryName(endpoint.ToString()) ?? throw new InvalidDataException());
        var handler = new SocketsHttpHandler { UseProxy = false, AllowAutoRedirect = false, UseCookies = false };
        handler.ConnectCallback = async (invocation, token) => {
            if (invocation.DnsEndPoint.Host != "localhost" || invocation.DnsEndPoint.Port != 80)
                throw new InvalidDataException();
            var socket = new Socket(AddressFamily.Unix, SocketType.Stream, ProtocolType.Unspecified);
            try {
                await socket.ConnectAsync(endpoint, token);
                return new NetworkStream(socket, ownsSocket: true);
            } catch { socket.Dispose(); throw; }
        };
        _channel = new HttpMessageInvoker(handler, disposeHandler: true);
        _socket = new ClientWebSocket();
        _socket.Options.KeepAliveInterval = Timeout.InfiniteTimeSpan;
    }

    public object Observe()
    {
        using var stop = new CancellationTokenSource(TimeSpan.FromSeconds(5));
        if (!_initialized) {
            _socket.ConnectAsync(new Uri("ws://localhost/"), _channel, stop.Token).GetAwaiter().GetResult();
            using var hello = Command("initialize", new {
                clientInfo = new { name = "lighthouse-observer", title = "Lighthouse observer", version = "1" }
            }, stop.Token);
            if (Property(hello.RootElement.GetProperty("result"), "userAgent") != _expectedAgent)
                throw new InvalidDataException();
            Send(new { method = "initialized", @params = new { } }, stop.Token);
            _initialized = true;
        }
        using var reply = Command("thread/read", new { threadId = _context, includeTurns = false }, stop.Token);
        if (reply.RootElement.TryGetProperty("error", out _))
            return new { health="degraded", availability="unknown", operation="unknown", diagnostic="provider_unavailable" };
        return Project(reply.RootElement.GetProperty("result").GetProperty("thread"), _context);
    }

    public static object Project(JsonElement thread, string expected)
    {
        if (Property(thread, "id") != expected) throw new InvalidDataException();
        var status = thread.GetProperty("status");
        string type = Property(status, "type");
        if (type == "notLoaded")
            return new { health="healthy", availability="unavailable", operation="unknown", diagnostic="context_absent" };
        if (type == "systemError")
            return new { health="degraded", availability="unavailable", operation="unknown", diagnostic="provider_unavailable" };
        if (type == "idle")
            return new { health="healthy", availability="available", operation="idle", diagnostic=(string?)null };
        if (type != "active") throw new InvalidDataException();
        bool approval = false, input = false;
        foreach (var flag in status.GetProperty("activeFlags").EnumerateArray()) {
            string? value = flag.GetString();
            if (value == "waitingOnApproval" && !approval) approval = true;
            else if (value == "waitingOnUserInput" && !input) input = true;
            else throw new InvalidDataException();
        }
        return new { health="healthy", availability="available", operation=approval || input ? "awaiting_input" : "busy",
                     diagnostic=approval ? (input ? "waiting_on_approval_and_input" : "waiting_on_approval")
                                         : (input ? "waiting_on_user_input" : null) };
    }

    private JsonDocument Command(string method, object parameters, CancellationToken token)
    {
        long id = checked(++_request);
        Send(new { id, method, @params = parameters }, token);
        for (int sideMessages = 0; sideMessages < 8; sideMessages++) {
            JsonDocument answer = Receive(token);
            var root = answer.RootElement;
            if (root.TryGetProperty("method", out _)) {
                bool request = root.TryGetProperty("id", out _);
                answer.Dispose();
                if (request) throw new InvalidDataException();
                continue;
            }
            if (root.TryGetProperty("id", out var key) && key.TryGetInt64(out long actual) && actual == id &&
                root.TryGetProperty("result", out _) != root.TryGetProperty("error", out _))
                return answer;
            answer.Dispose();
            throw new InvalidDataException();
        }
        throw new InvalidDataException();
    }

    private void Send(object value, CancellationToken stop)
    {
        byte[] raw = JsonSerializer.SerializeToUtf8Bytes(value);
        _socket.SendAsync(raw.AsMemory(), WebSocketMessageType.Text, true, stop).AsTask().GetAwaiter().GetResult();
    }

    private JsonDocument Receive(CancellationToken stop)
    {
        byte[] buffer = new byte[32 * 1024];
        int used = 0;
        try {
            while (used < buffer.Length) {
                var frame = _socket.ReceiveAsync(buffer.AsMemory(used), stop).AsTask().GetAwaiter().GetResult();
                if (frame.MessageType != WebSocketMessageType.Text || frame.Count == 0) throw new InvalidDataException();
                used += frame.Count;
                if (frame.EndOfMessage)
                {
                    var document = JsonDocument.Parse(buffer.AsSpan(0, used).ToArray(), new JsonDocumentOptions {MaxDepth=16});
                    try { RequireUnique(document.RootElement); return document; }
                    catch { document.Dispose(); throw; }
                }
            }
            throw new InvalidDataException();
        } finally { CryptographicOperations.ZeroMemory(buffer); }
    }

    private static void RequireUnique(JsonElement value)
    {
        if (value.ValueKind == JsonValueKind.Object) {
            var names = new HashSet<string>(StringComparer.Ordinal);
            foreach (var member in value.EnumerateObject()) {
                if (!names.Add(member.Name)) throw new InvalidDataException();
                RequireUnique(member.Value);
            }
        } else if (value.ValueKind == JsonValueKind.Array) {
            foreach (var member in value.EnumerateArray()) RequireUnique(member);
        }
    }

    private static string Property(JsonElement data, string name) =>
        data.GetProperty(name).GetString() ?? throw new InvalidDataException();

    private static void RequireOwnedDirectory(string path)
    {
        var actual = new DirectoryInfo(path);
        if (!actual.Exists) throw new InvalidDataException();
        for (DirectoryInfo? item = actual; item != null; item = item.Parent)
            if ((item.Attributes & FileAttributes.ReparsePoint) != 0) throw new InvalidDataException();
        using var user = WindowsIdentity.GetCurrent();
        var acl = actual.GetAccessControl();
        if (user.User is null || !acl.AreAccessRulesProtected || !user.User.Equals(acl.GetOwner(typeof(SecurityIdentifier))))
            throw new InvalidDataException();
        foreach (FileSystemAccessRule rule in acl.GetAccessRules(true, true, typeof(SecurityIdentifier)))
            if (!user.User.Equals(rule.IdentityReference)) throw new InvalidDataException();
    }

    public void Dispose()
    {
        _socket.Abort();
        _socket.Dispose();
        _channel.Dispose();
    }
}
