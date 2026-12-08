"""Check resolved public Compose boundaries; never change host/network policy."""

import ipaddress
import json
import sys


def check(configuration):
    """Reject accidental wildcard/storage exposure and unpublished internal-only ingress.

    Args:
        configuration: JSON produced by docker compose config --format json.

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
    if len(ports) != 1 or ports[0].get('protocol') != 'tcp':
        raise ValueError('Caddy must publish exactly one TCP listener')
    address = ipaddress.ip_address(ports[0]['host_ip'])
    private_ranges = tuple(ipaddress.ip_network(value) for value in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
    if not isinstance(address, ipaddress.IPv4Address) or not any(address in value for value in private_ranges):
        raise ValueError('Supply one explicit private LAN IPv4 bind address, never wildcard/loopback')
    port = int(ports[0]['published'])
    if not 1 <= port <= 65535:
        raise ValueError('Invalid HTTPS port')
    members = set(caddy['networks'])
    if 'proxy' not in members or members.intersection(('database', 'secrets', 'outbound')):
        raise ValueError('Caddy must use proxy isolation, never storage or backend outbound networks')
    if networks['proxy'].get('internal') is not True:
        raise ValueError('The dedicated proxy network must remain internal')
    if any(members.intersection(services[name].get('networks', {})) for name in ('db', 'openbao') if name in services):
        raise ValueError('Caddy must share no network with storage services')
    if all(networks[name].get('internal', False) for name in members):
        raise ValueError('Internal-only Caddy cannot publish a host listener; an Owner-approved topology adjustment is required')
    if not caddy.get('read_only') or caddy.get('privileged') or caddy.get('cap_add') or 'ALL' not in caddy.get('cap_drop', []):
        raise ValueError('Caddy must retain readonly, unprivileged, capability-free execution')
    mounted = {item['source'] if isinstance(item, dict) else item for item in caddy.get('secrets', [])}
    if mounted != {'lan_certificate', 'lan_private_key', 'lan_client_ca'}:
        raise ValueError('Caddy may mount only its server identity and public client trust')
    for mount in caddy.get('volumes', []):
        target = mount['target']
        if target == '/var/log/caddy' and mount.get('type') == 'volume':
            continue
        if target in ('/run/lighthouse/clients', '/etc/caddy/Caddyfile') and mount.get('type') == 'bind' and mount.get('read_only'):
            continue
        raise ValueError('Caddy mounts are restricted to public allowlist/config and its log volume')
    for name in ('db', 'openbao'):
        if services.get(name, {}).get('ports'):
            raise ValueError('Storage services must not publish host ports')
    local = backend.get('ports', [])
    if len(local) != 1 or local[0].get('host_ip') != '127.0.0.1' or int(local[0]['published']) != 8000 or int(local[0]['target']) != 8000:
        raise ValueError('Native desktop backend publication must remain 127.0.0.1:8000')
    return {'bind_address': str(address), 'https_port': port, 'routes': ['GET /health/live', 'GET /health/ready'],
            'host_and_multi_machine_acceptance': 'not established by structural checks'}


def main():
    """Read resolved configuration from stdin and emit only sanitized preflight results."""
    try:
        raw = sys.stdin.buffer.read(1048577)
        if len(raw) > 1048576:
            raise ValueError('Resolved configuration exceeds its bound')
        result = check(json.loads(raw))
    except (ValueError, KeyError, TypeError, OSError):
        print('Deployment preflight failed. Check explicit LAN bind, network approval and service boundaries.', file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(result))


if __name__ == '__main__':
    main()
