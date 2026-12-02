"""Check resolved public Compose boundaries; never change host/network policy."""

import argparse
import ipaddress
import json
import sys


def check(configuration, *, runtime_candidate=False):
    """Reject accidental wildcard/storage exposure and unpublished internal-only ingress.

    Args:
        configuration: JSON produced by docker compose config --format json.
        runtime_candidate: Require the opt-in pair and the Caddy-only loopback publication.

    Returns:
        Public target information, without file paths or private configuration.

    Raises:
        ValueError: A required deployment boundary or publication prerequisite fails.

    This is a structural preflight, not firewall, certificate, Owner authorization
    or second-machine acceptance evidence. Run it before the reviewed start command.
    """
    services, networks = configuration['services'], configuration['networks']
    caddy, backend = services['caddy'], services['backend']
    ports = caddy.get('ports', [])
    if len(ports) != (2 if runtime_candidate else 1) or any(p.get('protocol') != 'tcp' for p in ports):
        raise ValueError('Unexpected Caddy TCP publication count')
    lan = [p for p in ports if p.get('host_ip') != '127.0.0.1']
    if len(lan) != 1:
        raise ValueError('Exactly one explicit LAN publication is required')
    address = ipaddress.ip_address(lan[0]['host_ip'])
    private_ranges = tuple(ipaddress.ip_network(value) for value in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
    if not isinstance(address, ipaddress.IPv4Address) or not any(address in value for value in private_ranges):
        raise ValueError('Supply one explicit private LAN IPv4 bind address, never wildcard/loopback')
    port = int(lan[0]['published'])
    if not 1 <= port <= 65535 or any(int(p['target']) != port or int(p['published']) != port for p in ports):
        raise ValueError('All Caddy publications must target the same exact HTTPS port')
    pair_command = ['python', '-m', 'src.backend.services.api', '--runtime-pair']
    if (backend.get('command') == pair_command) != runtime_candidate:
        raise ValueError('Paired API command must agree with candidate preflight mode')
    members = set(caddy['networks'])
    if 'proxy' not in members or members.intersection(('database', 'secrets', 'outbound')):
        raise ValueError('Caddy must use proxy isolation, never storage or backend outbound networks')
    if networks['proxy'].get('internal') is not True:
        raise ValueError('The dedicated proxy network must remain internal')
    if any(members.intersection(services[name].get('networks', {})) for name in ('db', 'openbao')):
        raise ValueError('Caddy must share no network with storage services')
    if all(networks[name].get('internal', False) for name in members):
        raise ValueError('Internal-only Caddy cannot publish a host listener; an Owner-approved topology adjustment is required')
    if not caddy.get('read_only') or caddy.get('privileged') or caddy.get('cap_add') or 'ALL' not in caddy.get('cap_drop', []):
        raise ValueError('Caddy must retain readonly, unprivileged, capability-free execution')
    mounted = {item['source'] if isinstance(item, dict) else item for item in caddy.get('secrets', [])}
    expected = {'lan_certificate', 'lan_private_key', 'lan_client_ca', 'backend_ca'}
    if runtime_candidate:
        expected |= {'proxy_client_certificate', 'proxy_client_key'}
    if mounted != expected:
        raise ValueError('Unexpected private/public Caddy trust mounts')
    backend_secrets = {item['source'] if isinstance(item, dict) else item for item in backend.get('secrets', [])}
    if ('proxy_client_key' in backend_secrets
            or (('proxy_client_certificate' in backend_secrets) != runtime_candidate)
            or (runtime_candidate and 'lan_client_ca' not in backend_secrets)):
        raise ValueError('The paired backend may receive only the public proxy leaf and Machine CA')
    for mount in caddy.get('volumes', []):
        target = mount['target']
        if target == '/var/log/caddy' and mount.get('type') == 'volume':
            continue
        if target in ('/run/lighthouse/clients', '/etc/caddy/Caddyfile') and mount.get('type') == 'bind' and mount.get('read_only'):
            continue
        raise ValueError('Caddy mounts are restricted to public allowlist/config and its log volume')
    for name in ('db', 'openbao'):
        if services[name].get('ports'):
            raise ValueError('Storage services must not publish host ports')
    local = backend.get('ports', [])
    if len(local) != 1 or local[0].get('host_ip') != '127.0.0.1' or int(local[0]['published']) != 8000 or int(local[0]['target']) != 8000:
        raise ValueError('Native desktop backend publication must remain 127.0.0.1:8000')
    if runtime_candidate:
        configs = [v for v in caddy.get('volumes', []) if v['target'] == '/etc/caddy/Caddyfile']
        if len(configs) != 1 or not configs[0]['source'].replace('\\', '/').endswith('/docker/caddy/Caddyfile.runtime'):
            raise ValueError('Missing opt-in Runtime edge configuration')
    routes = ['GET /health/live', 'GET /health/ready']
    if runtime_candidate:
        routes += ['POST /runtime/v1/' + path for path in (
            'challenges', 'enrollments', 'enrollments/complete', 'sessions', 'sessions/inspect', 'operations/recover',
        )]
    return {'bind_address': str(address), 'https_port': port, 'routes': routes,
            'host_and_multi_machine_acceptance': 'not established by structural checks'}


def main():
    """Read resolved configuration from stdin and emit only sanitized preflight results."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-candidate', action='store_true')
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(1048577)
        if len(raw) > 1048576:
            raise ValueError('Resolved configuration exceeds its bound')
        result = check(json.loads(raw), runtime_candidate=args.runtime_candidate)
    except (ValueError, KeyError, TypeError, OSError):
        print('Deployment preflight failed. Check explicit LAN bind, network approval and service boundaries.', file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(result))


if __name__ == '__main__':
    main()
