#nullable enable
using System;
using System.IO;
using System.Net.Sockets;
using System.Net.WebSockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Threading;

public static class LighthouseObserverFixture
{
    public static void Serve(string path, string context, string agent, string mode = "approval")
    {
        using var stop = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        using var listener = new Socket(AddressFamily.Unix, SocketType.Stream, ProtocolType.Unspecified);
        listener.Bind(new UnixDomainSocketEndPoint(path));
        listener.Listen(1);
        Console.WriteLine("ready");
        Console.Out.Flush();
        using var connection = listener.AcceptAsync(stop.Token).AsTask().GetAwaiter().GetResult();
        using var stream = new NetworkStream(connection, ownsSocket: true);
        string request = Header(stream, stop.Token);
        string? clientKey = null;
        foreach (string line in request.Split("\r\n"))
            if (line.StartsWith("Sec-WebSocket-Key:", StringComparison.OrdinalIgnoreCase)) clientKey = line[18..].Trim();
        if (clientKey == null) throw new InvalidDataException();
        byte[] hash = SHA1.HashData(Encoding.ASCII.GetBytes(clientKey + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"));
        byte[] upgrade = Encoding.ASCII.GetBytes("HTTP/1.1 101 Switching Protocols\r\nConnection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Accept: " +
            Convert.ToBase64String(hash) + "\r\n\r\n");
        stream.Write(upgrade);
        using var server = WebSocket.CreateFromStream(stream, true, null, Timeout.InfiniteTimeSpan);
        using var init = Receive(server, stop.Token);
        Ensure(init.RootElement, "initialize");
        long id = init.RootElement.GetProperty("id").GetInt64();
        Reply(server, new { id, result = new { userAgent = mode == "wrong-version" ? "unsupported/0" : agent } }, stop.Token);
        if (mode == "wrong-version") { ExpectClose(server, stop.Token); return; }
        using var initialized = Receive(server, stop.Token);
        Ensure(initialized.RootElement, "initialized");
        using var first = Receive(server, stop.Token);
        ValidateRead(first.RootElement, context);
        id = first.RootElement.GetProperty("id").GetInt64();
        if (mode == "eof") return;
        if (mode == "hang") {
            ExpectClose(server, stop.Token);
            Console.WriteLine("observer-detached"); Console.Out.Flush();
            Console.ReadLine(); return;
        }
        if (mode == "foreign-notification")
            Reply(server, new { method="thread/status/changed", @params=new {
                threadId=Guid.NewGuid().ToString("D"), status=new {type="active",activeFlags=Array.Empty<string>()}
            } }, stop.Token);
        if (mode == "malformed") {
            byte[] malformed = Encoding.UTF8.GetBytes("{\"id\":"+id+",\"id\":"+id+",\"result\":{}}");
            server.SendAsync(malformed.AsMemory(), WebSocketMessageType.Text, true, stop.Token).AsTask().GetAwaiter().GetResult();
            ExpectClose(server, stop.Token); return;
        }
        if (mode is "wrong-context" or "unknown-state" or "duplicate-flag") {
            Reply(server, new { id, result = new { thread = new {
                id = mode == "wrong-context" ? Guid.NewGuid().ToString("D") : context,
                status = new { type = mode == "unknown-state" ? "unexpected" : "active",
                    activeFlags = new [] {"waitingOnApproval", "waitingOnApproval"} }
            } } }, stop.Token);
            ExpectClose(server, stop.Token); return;
        }
        Reply(server, new { id, result = new { thread = new {
            id = context, status = new { type = "active", activeFlags = new [] {"waitingOnApproval"} },
            title = "synthetic field never forwarded"
        } } }, stop.Token);
        if (mode == "foreign-notification") { ExpectClose(server, stop.Token); return; }
        using var second = Receive(server, stop.Token);
        ValidateRead(second.RootElement, context);
        Reply(server, new { id = 991, method = "item/commandExecution/requestApproval", @params = new { summary = "synthetic only" } },
              stop.Token);
        ExpectClose(server, stop.Token);
    }

    private static void ExpectClose(WebSocket server, CancellationToken stop)
    {
        try {
            using var unexpected = Receive(server, stop);
            throw new InvalidOperationException("Observer sent an unexpected third frame");
        } catch (WebSocketException) { }
        catch (IOException) { }
        Console.WriteLine("closed-without-answer");
    }

    private static void ValidateRead(JsonElement request, string context)
    {
        Ensure(request, "thread/read");
        var fields = request.GetProperty("params");
        if (fields.GetProperty("threadId").GetString() != context || fields.GetProperty("includeTurns").GetBoolean())
            throw new InvalidDataException();
    }

    private static void Ensure(JsonElement frame, string expected)
    {
        if (frame.GetProperty("method").GetString() != expected) throw new InvalidDataException();
    }

    private static string Header(Stream stream, CancellationToken stop)
    {
        using var bytes = new MemoryStream();
        byte[] one = new byte[1];
        while (bytes.Length < 8192 && stream.ReadAsync(one.AsMemory(), stop).AsTask().GetAwaiter().GetResult() == 1) {
            bytes.WriteByte(one[0]);
            string actual = Encoding.ASCII.GetString(bytes.ToArray());
            if (actual.EndsWith("\r\n\r\n", StringComparison.Ordinal)) return actual;
        }
        throw new InvalidDataException();
    }

    private static JsonDocument Receive(WebSocket socket, CancellationToken stop)
    {
        byte[] raw = new byte[4096];
        var message = socket.ReceiveAsync(raw.AsMemory(), stop).AsTask().GetAwaiter().GetResult();
        if (!message.EndOfMessage || message.MessageType != WebSocketMessageType.Text) throw new IOException();
        return JsonDocument.Parse(raw.AsSpan(0, message.Count).ToArray());
    }

    private static void Reply(WebSocket socket, object frame, CancellationToken stop)
    {
        byte[] raw = JsonSerializer.SerializeToUtf8Bytes(frame);
        socket.SendAsync(raw.AsMemory(), WebSocketMessageType.Text, true, stop).AsTask().GetAwaiter().GetResult();
    }
}
