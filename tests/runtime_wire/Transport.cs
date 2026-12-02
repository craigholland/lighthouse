#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;
using System.Threading.Tasks;

public static class FixtureTransport
{
    private const string Host = "runtime-pass3-fixture.invalid";

    // Anonymous pipes carry transient synthetic requests; errors never echo them.
    public static void Serve(string root, int port, ECDsa signer, X509Certificate2 machine, X509Certificate2 wrong)
    {
        using var ca = X509CertificateLoader.LoadCertificateFromFile(Path.Combine(root, "edge-ca.der"));
        Console.WriteLine("{\"ready\":true}");
        for (string? line; (line = Console.ReadLine()) != null;)
        {
            try
            {
                if (line.Length > 65536) throw new InvalidOperationException();
                using var command = JsonDocument.Parse(line);
                var request = command.RootElement;
                object result = request.GetProperty("action").GetString() switch {
                    "sign" => new { signature = Convert.ToBase64String(signer.SignData(
                        request.GetProperty("base").GetBytesFromBase64(), HashAlgorithmName.SHA256,
                        DSASignatureFormat.IeeeP1363FixedFieldConcatenation)) },
                    "send" => Send(request, port, ca, machine, wrong).GetAwaiter().GetResult(),
                    _ => throw new InvalidOperationException()
                };
                Console.WriteLine(JsonSerializer.Serialize(result));
            }
            catch (HttpRequestException failure)
            {
                Console.WriteLine(JsonSerializer.Serialize(new { transport = failure.HttpRequestError.ToString() }));
            }
            catch (IOException)
            {
                Console.WriteLine("{\"transport\":\"IncompleteResponse\"}");
            }
            catch (OperationCanceledException)
            {
                Console.WriteLine("{\"transport\":\"Deadline\"}");
            }
            catch (Exception failure)
            {
                Console.WriteLine(JsonSerializer.Serialize(new { failed = failure.GetType().Name }));
            }
        }
    }

    private static async Task<object> Send(JsonElement wire, int port, X509Certificate2 ca,
                                           X509Certificate2 machine, X509Certificate2 wrong)
    {
        var cert = wire.GetProperty("certificate").GetString() switch {
            "machine" => machine, "wrong" => wrong, "missing" => null,
            _ => throw new InvalidOperationException()
        };
        var version = wire.GetProperty("version").GetInt32();
        string target = wire.GetProperty("target").GetString()!;
        if (!target.StartsWith("/", StringComparison.Ordinal) || target.StartsWith("//", StringComparison.Ordinal)
            || target.Contains('#') || target.Contains('\\') || (version != 1 && version != 2))
            throw new InvalidOperationException();
        using var handler = new SocketsHttpHandler { UseProxy = false, AllowAutoRedirect = false, UseCookies = false };
        if (cert != machine) handler.SslOptions.EnabledSslProtocols = SslProtocols.Tls12;
        handler.SslOptions.CertificateChainPolicy = new X509ChainPolicy {
            TrustMode = X509ChainTrustMode.CustomRootTrust, RevocationMode = X509RevocationMode.NoCheck,
            DisableCertificateDownloads = true
        };
        handler.SslOptions.CertificateChainPolicy.CustomTrustStore.Add(ca);
        if (cert != null)
        {
            handler.SslOptions.ClientCertificates = new X509CertificateCollection { cert };
            handler.SslOptions.LocalCertificateSelectionCallback = (sender, host, local, remote, issuers) => cert;
        }
        var endpoint = new IPEndPoint(IPAddress.Loopback, port);
        bool dialed = false;
        handler.ConnectCallback = async (context, cancellation) => {
            if (context.DnsEndPoint.Host != Host || context.DnsEndPoint.Port != port)
                throw new InvalidOperationException();
            var socket = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp);
            try {
                await socket.ConnectAsync(endpoint, cancellation);
                if (!endpoint.Equals(socket.RemoteEndPoint)) throw new InvalidOperationException();
                dialed = true;
                return new NetworkStream(socket, ownsSocket: true);
            } catch { socket.Dispose(); throw; }
        };
        using var client = new HttpClient(handler) { Timeout = TimeSpan.FromSeconds(7), MaxResponseContentBufferSize = 32768 };
        bool post = wire.GetProperty("post").GetBoolean();
        using var request = new HttpRequestMessage(post ? HttpMethod.Post : HttpMethod.Get, $"https://{Host}:{port}{target}") {
            Version = version == 1 ? HttpVersion.Version11 : HttpVersion.Version20,
            VersionPolicy = HttpVersionPolicy.RequestVersionExact
        };
        if (post)
        {
            request.Content = new ByteArrayContent(wire.GetProperty("body").GetBytesFromBase64());
            request.Content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
        }
        foreach (var field in wire.GetProperty("headers").EnumerateObject())
        {
            if (field.Value.ValueKind == JsonValueKind.Array)
            {
                if (!request.Headers.TryAddWithoutValidation(field.Name, field.Value.EnumerateArray().Select(x => x.GetString())))
                    throw new InvalidOperationException();
            }
            else if (field.NameEquals("Content-Encoding") && request.Content != null)
            {
                if (!request.Content.Headers.TryAddWithoutValidation(field.Name, field.Value.GetString()))
                    throw new InvalidOperationException();
            }
            else if (!request.Headers.TryAddWithoutValidation(field.Name, field.Value.GetString()))
                throw new InvalidOperationException();
        }
        if (!request.Headers.TryAddWithoutValidation("Origin", "https://ignored.invalid")
            || !request.Headers.TryAddWithoutValidation("X-Forwarded-Host", "ignored.invalid")
            || !request.Headers.TryAddWithoutValidation("Lighthouse-Machine-Certificate", new string('0', 64)))
            throw new InvalidOperationException();
        using var response = await client.SendAsync(request);
        if (!dialed || response.Version.Major != version) throw new InvalidOperationException();
        return new { status = (int)response.StatusCode, version = response.Version.ToString(),
                     body = await response.Content.ReadAsStringAsync() };
    }
}
