#nullable enable

using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading;

public static class LighthouseRuntimeHelper
{
    private const int Protocol = 1;
    private const int FrameLimit = 144 * 1024;
    private const int BodyLimit = 16 * 1024;
    private const int ResponseLimit = 32 * 1024;
    private static readonly HashSet<string> Paths = new(StringComparer.Ordinal) {
        "/runtime/v1/challenges", "/runtime/v1/enrollments", "/runtime/v1/enrollments/complete",
        "/runtime/v1/sessions", "/runtime/v1/sessions/inspect", "/runtime/v1/operations/recover",
        "/runtime/v1/heartbeats", "/runtime/v1/heartbeats/recover"
    };
    private static readonly HashSet<string> Headers = new(StringComparer.OrdinalIgnoreCase) {
        "content-type", "content-digest", "lighthouse-runtime", "lighthouse-machine-certificate",
        "authorization", "signature", "signature-input"
    };

    public static int Serve()
    {
        using Stream stdin = Console.OpenStandardInput();
        using Stream stdout = Console.OpenStandardOutput();
        try {
            using var hello = Read(stdin) ?? throw new InvalidDataException();
            var start = hello.RootElement;
            if (start.GetProperty("version").GetInt32() != Protocol) throw new InvalidDataException();
            string channel = Required(start, "channel");
            if (channel == "wire") {
                VerifyFields(start, "version", "channel", "origin", "loopback", "key_name", "runtime_digest",
                             "machine_digest", "server_ca_der");
                using var wire = new Wire(start);
                Send(stdout, new { version = Protocol, ready = true });
                Pump(stdin, stdout, wire.Execute);
            } else if (channel == "observer") {
                VerifyFields(start, "version", "channel", "socket_path", "context_uid", "schema_digest", "expected_user_agent");
                using var observer = new LighthouseRuntimeObserver(Required(start, "socket_path"), Required(start, "context_uid"),
                    Required(start, "schema_digest"), Required(start, "expected_user_agent"));
                Send(stdout, new { version = Protocol, ready = true });
                Pump(stdin, stdout, value => {
                    VerifyFields(value, "action");
                    if (Required(value, "action") != "observe") throw new InvalidDataException();
                    return observer.Observe();
                });
            } else if (channel == "journal") {
                VerifyFields(start, "version", "channel", "root", "binding_entropy");
                using var journal = new LighthouseRuntimeJournal(Required(start, "root"),
                    start.GetProperty("binding_entropy").GetBytesFromBase64());
                Send(stdout, new { version = Protocol, ready = true });
                Pump(stdin, stdout, value => Journal(journal, value));
            } else {
                throw new InvalidDataException();
            }
            return 0;
        } catch (Exception) {
            try { Send(stdout, new { error = "helper_held" }); } catch (IOException) { }
            return 1;
        }
    }

    private static void Pump(Stream stdin, Stream stdout, Func<JsonElement, object> operate)
    {
        while (true) {
            using var next = Read(stdin);
            if (next == null) return;
            try { Send(stdout, operate(next.RootElement)); }
            catch (Exception) {
                // An ambiguous operation must be reconciled, not retried on this channel.
                Send(stdout, new { error = "helper_held" });
                return;
            }
        }
    }

    private static object Journal(LighthouseRuntimeJournal journal, JsonElement data)
    {
        string action = Required(data, "action");
        if (action == "journal_read") {
            VerifyFields(data, "action");
            byte[]? value = journal.Read();
            try { return new { journal = value == null ? null : Convert.ToBase64String(value) }; }
            finally { if (value != null) CryptographicOperations.ZeroMemory(value); }
        }
        if (action == "journal_replace") {
            VerifyFields(data, "action", "expected", "journal");
            var expected = data.GetProperty("expected");
            byte[] value = data.GetProperty("journal").GetBytesFromBase64();
            try {
                journal.Replace(value, expected.ValueKind == JsonValueKind.Null ? null : expected.GetInt64());
                return new { saved = true };
            } finally { CryptographicOperations.ZeroMemory(value); }
        }
        throw new InvalidDataException();
    }

    private static JsonDocument? Read(Stream stream)
    {
        byte[] bytes = new byte[FrameLimit];
        try {
            for (int count = 0; count < bytes.Length; count++) {
                int next = stream.ReadByte();
                if (next == -1) {
                    if (count == 0) return null;
                    throw new InvalidDataException();
                }
                if (next == 10) {
                    return JsonDocument.Parse(bytes.AsSpan(0, count).ToArray(),
                                              new JsonDocumentOptions { MaxDepth = 16 });
                }
                if (next == 13 || next < 32 || next >= 127) throw new InvalidDataException();
                bytes[count] = (byte)next;
            }
            throw new InvalidDataException();
        } finally { CryptographicOperations.ZeroMemory(bytes); }
    }

    private static void Send(Stream stream, object response)
    {
        byte[] bytes = JsonSerializer.SerializeToUtf8Bytes(response);
        try {
            if (bytes.Length >= FrameLimit) throw new InvalidDataException();
            stream.Write(bytes);
            stream.WriteByte(10);
            stream.Flush();
        } finally { CryptographicOperations.ZeroMemory(bytes); }
    }

    private static string Required(JsonElement data, string field)
        => data.GetProperty(field).GetString() ?? throw new InvalidDataException();

    private static void VerifyFields(JsonElement data, params string[] expected)
    {
        if (data.ValueKind != JsonValueKind.Object) throw new InvalidDataException();
        var unseen = new HashSet<string>(expected, StringComparer.Ordinal);
        foreach (var property in data.EnumerateObject())
            if (!unseen.Remove(property.Name)) throw new InvalidDataException();
        if (unseen.Count != 0) throw new InvalidDataException();
    }

    private static string Digest(string value)
    {
        if (!Regex.IsMatch(value, @"\A[a-f0-9]{64}\z")) throw new InvalidDataException();
        return value;
    }

    private sealed class Wire : IDisposable
    {
        private readonly string _origin;
        private readonly string _machineDigest;
        private readonly CngKey _key;
        private readonly ECDsaCng _signer;
        private readonly X509Certificate2 _machine;
        private readonly X509Certificate2 _root;
        private readonly HttpClient _http;
        private readonly byte[] _spki;

        public Wire(JsonElement configuration)
        {
            _origin = Required(configuration, "origin");
            if (!Uri.TryCreate(_origin, UriKind.Absolute, out Uri? uri)
                || !Regex.IsMatch(_origin, @"\Ahttps://[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::[0-9]{1,5})?\z")
                || uri.Port <= 0 || !_origin.StartsWith("https://" + uri.IdnHost, StringComparison.Ordinal))
                throw new InvalidDataException();
            _machineDigest = Digest(Required(configuration, "machine_digest"));
            string keyName = Required(configuration, "key_name");
            if (!Regex.IsMatch(keyName, @"\A[A-Za-z0-9_.-]{1,128}\z")) throw new InvalidDataException();
            string runtimeDigest = Digest(Required(configuration, "runtime_digest"));
            byte[] root = configuration.GetProperty("server_ca_der").GetBytesFromBase64();
            if (root.Length is <= 0 or > 4096) throw new InvalidDataException();
            bool loopback = configuration.GetProperty("loopback").GetBoolean();

            _key = CngKey.Open(keyName, CngProvider.MicrosoftSoftwareKeyStorageProvider, CngKeyOpenOptions.UserKey);
            try {
                if (_key.IsMachineKey || _key.ExportPolicy != CngExportPolicies.None ||
                    _key.Algorithm != CngAlgorithm.ECDsaP256)
                    throw new InvalidDataException();
                _signer = new ECDsaCng(_key);
                _spki = _signer.ExportSubjectPublicKeyInfo();
                if (!string.Equals(Convert.ToHexStringLower(SHA256.HashData(_spki)), runtimeDigest, StringComparison.Ordinal))
                    throw new InvalidDataException();
                _machine = MachineCertificate(_machineDigest);
                _root = X509CertificateLoader.LoadCertificate(root);
                _http = CreateHttp(uri, _machine, _root, loopback);
            } catch {
                _signer?.Dispose();
                _machine?.Dispose();
                _root?.Dispose();
                _key.Dispose();
                throw;
            }
        }

        public object Execute(JsonElement request)
        {
            string action = Required(request, "action");
            if (action == "public_key") {
                VerifyFields(request, "action");
                return new { spki = Convert.ToBase64String(_spki) };
            }
            if (action == "sign") {
                VerifyFields(request, "action", "base");
                byte[] value = request.GetProperty("base").GetBytesFromBase64();
                try {
                    if (value.Length is <= 0 or > 8192) throw new InvalidDataException();
                    return new { signature = Convert.ToBase64String(_signer.SignData(
                        value, HashAlgorithmName.SHA256, DSASignatureFormat.IeeeP1363FixedFieldConcatenation)) };
                } finally { CryptographicOperations.ZeroMemory(value); }
            }
            if (action == "send") return Request(request);
            throw new InvalidDataException();
        }

        private object Request(JsonElement request)
        {
            VerifyFields(request, "action", "path", "headers", "body", "timeout_ms");
            string path = Required(request, "path");
            int timeout = request.GetProperty("timeout_ms").GetInt32();
            byte[] body = request.GetProperty("body").GetBytesFromBase64();
            try {
                if (!Paths.Contains(path) || timeout is <= 0 or > 10000 || body.Length is <= 0 or > BodyLimit)
                    throw new InvalidDataException();
                using var message = new HttpRequestMessage(HttpMethod.Post, _origin + path) {
                    Version = HttpVersion.Version20,
                    VersionPolicy = HttpVersionPolicy.RequestVersionOrLower,
                    Content = new ByteArrayContent(body),
                };
                var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (var header in request.GetProperty("headers").EnumerateObject()) {
                    string value = header.Value.GetString() ?? throw new InvalidDataException();
                    if (!Headers.Contains(header.Name) || !seen.Add(header.Name) || value.Length is <= 0 or > 4096 ||
                        !Regex.IsMatch(value, @"\A[\x20-\x7E]+\z") || !string.Equals(value, value.Trim(), StringComparison.Ordinal))
                        throw new InvalidDataException();
                    if (header.Name.Equals("content-type", StringComparison.OrdinalIgnoreCase)) {
                        if (value != "application/json") throw new InvalidDataException();
                        message.Content.Headers.ContentType = new MediaTypeHeaderValue(value);
                    } else if (header.Name.Equals("content-digest", StringComparison.OrdinalIgnoreCase)) {
                        if (!message.Content.Headers.TryAddWithoutValidation(header.Name, value))
                            throw new InvalidDataException();
                    } else {
                        if ((header.Name.Equals("lighthouse-machine-certificate", StringComparison.OrdinalIgnoreCase)
                                && value != _machineDigest)
                            || !message.Headers.TryAddWithoutValidation(header.Name, value))
                            throw new InvalidDataException();
                    }
                }
                if (message.Content.Headers.ContentType == null) throw new InvalidDataException();
                using var cancellation = new CancellationTokenSource(TimeSpan.FromMilliseconds(timeout));
                using var response = _http.SendAsync(message, HttpCompletionOption.ResponseHeadersRead,
                    cancellation.Token).GetAwaiter().GetResult();
                if (response.Content.Headers.ContentLength is long length && length > ResponseLimit)
                    throw new InvalidDataException();
                using var stream = response.Content.ReadAsStreamAsync(cancellation.Token).GetAwaiter().GetResult();
                byte[] bytes = new byte[ResponseLimit + 1];
                int used = 0, count;
                while (used < bytes.Length && (count = stream.ReadAsync(bytes.AsMemory(used), cancellation.Token)
                           .AsTask().GetAwaiter().GetResult()) != 0)
                    used += count;
                if (used > ResponseLimit || (response.Content.Headers.ContentLength is long expected && used != expected))
                    throw new InvalidDataException();
                return new { status = (int)response.StatusCode, body = Convert.ToBase64String(bytes, 0, used) };
            } finally { CryptographicOperations.ZeroMemory(body); }
        }

        private static HttpClient CreateHttp(Uri uri, X509Certificate2 machine, X509Certificate2 root, bool loopback)
        {
            var options = new SocketsHttpHandler {
                UseProxy = false, AllowAutoRedirect = false, UseCookies = false,
                MaxResponseHeadersLength = 16, MaxConnectionsPerServer = 1,
                ConnectTimeout = TimeSpan.FromSeconds(5)
            };
            options.SslOptions.CertificateChainPolicy = new X509ChainPolicy {
                TrustMode = X509ChainTrustMode.CustomRootTrust, RevocationMode = X509RevocationMode.NoCheck,
                DisableCertificateDownloads = true
            };
            options.SslOptions.CertificateChainPolicy.CustomTrustStore.Add(root);
            options.SslOptions.ClientCertificates = new X509CertificateCollection { machine };
            options.SslOptions.LocalCertificateSelectionCallback = (_, _, _, _, _) => machine;
            if (loopback) {
                var endpoint = new IPEndPoint(IPAddress.Loopback, uri.Port);
                options.ConnectCallback = async (context, token) => {
                    if (context.DnsEndPoint.Host != uri.Host || context.DnsEndPoint.Port != uri.Port)
                        throw new InvalidDataException();
                    var socket = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp);
                    try {
                        await socket.ConnectAsync(endpoint, token);
                        if (!endpoint.Equals(socket.RemoteEndPoint)) throw new InvalidDataException();
                        return new NetworkStream(socket, ownsSocket: true);
                    } catch { socket.Dispose(); throw; }
                };
            }
            return new HttpClient(options) { Timeout = Timeout.InfiniteTimeSpan };
        }

        private static X509Certificate2 MachineCertificate(string digest)
        {
            using var store = new X509Store(StoreName.My, StoreLocation.CurrentUser);
            store.Open(OpenFlags.ReadOnly | OpenFlags.OpenExistingOnly);
            X509Certificate2? selected = null;
            try {
                foreach (var candidate in store.Certificates) {
                    using (candidate) {
                        if (!string.Equals(candidate.GetCertHashString(HashAlgorithmName.SHA256), digest,
                                           StringComparison.OrdinalIgnoreCase)) continue;
                        if (selected != null || !candidate.HasPrivateKey || !NonExportable(candidate))
                            throw new InvalidDataException();
                        selected = new X509Certificate2(candidate);
                    }
                }
                return selected ?? throw new InvalidDataException();
            } catch {
                selected?.Dispose();
                throw;
            }
        }

        private static bool NonExportable(X509Certificate2 certificate)
        {
            using var ec = certificate.GetECDsaPrivateKey();
            if (ec is ECDsaCng e) {
                using var key = e.Key;
                return !key.IsMachineKey && key.ExportPolicy == CngExportPolicies.None;
            }
            using var rsa = certificate.GetRSAPrivateKey();
            if (rsa is RSACng r) {
                using var key = r.Key;
                return !key.IsMachineKey && key.ExportPolicy == CngExportPolicies.None;
            }
            return false;
        }

        public void Dispose()
        {
            _http.Dispose();
            _root.Dispose();
            _machine.Dispose();
            _signer.Dispose();
            _key.Dispose();
        }
    }
}
