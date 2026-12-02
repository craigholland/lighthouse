"""Check structural exposure safeguards without approving or applying host changes."""

from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('lighthouse_caddy_preflight', Path(__file__).resolve().parents[2] / 'docker/caddy/check_deployment.py')
preflight = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preflight)


class DeploymentChecks(unittest.TestCase):
    """Keep accidental wildcard, storage and internal-only publication failures visible."""

    def setUp(self):
        # This is the proposed topology's STRUCTURAL specimen, never Owner approval.
        self.config = {'services': {
            'caddy': {'ports': [{'host_ip': '10.77.1.10', 'published': '8443', 'target': 8443, 'protocol': 'tcp'}],
                      'networks': {'proxy': {}, 'ingress': {}}, 'read_only': True, 'cap_drop': ['ALL'],
                      'secrets': [{'source': name} for name in ('lan_certificate', 'lan_private_key', 'lan_client_ca', 'backend_ca')]},
            'backend': {'ports': [{'host_ip': '127.0.0.1', 'published': '8000', 'target': 8000}]},
            'db': {}, 'openbao': {}},
            'networks': {'proxy': {'internal': True}, 'ingress': {}}}

    def test_structural_specimen_does_not_claim_live_acceptance(self):
        result = preflight.check(self.config)
        self.assertEqual(result['https_port'], 8443)
        self.assertIn('not established', result['host_and_multi_machine_acceptance'])

    def test_wildcard_loopback_public_and_non_ipv4_bindings_are_rejected(self):
        for address in ('0.0.0.0', '127.0.0.1', '::', '::1', '8.8.8.8', '169.254.1.1'):
            self.config['services']['caddy']['ports'][0]['host_ip'] = address
            with self.subTest(address=address), self.assertRaises(ValueError):
                preflight.check(self.config)

    def test_approved_brief_internal_only_shape_is_explicitly_reported_unpublishable(self):
        self.config['services']['caddy']['networks'] = {'proxy': {}}
        with self.assertRaisesRegex(ValueError, 'Owner-approved topology adjustment'):
            preflight.check(self.config)

    def test_storage_and_outbound_network_membership_and_proxy_exposure_are_rejected(self):
        for network in ('database', 'secrets', 'outbound'):
            candidate = deepcopy(self.config)
            candidate['services']['caddy']['networks'][network] = {}
            with self.subTest(network=network), self.assertRaises(ValueError):
                preflight.check(candidate)
        self.config['networks']['proxy']['internal'] = False
        with self.assertRaises(ValueError):
            preflight.check(self.config)

    def test_storage_publication_backend_rebinding_and_extra_proxy_secrets_are_rejected(self):
        for service in ('db', 'openbao'):
            candidate = deepcopy(self.config)
            candidate['services'][service]['ports'] = [{'published': '5432'}]
            with self.subTest(service=service), self.assertRaises(ValueError):
                preflight.check(candidate)
        self.config['services']['backend']['ports'][0]['host_ip'] = '0.0.0.0'
        with self.assertRaises(ValueError):
            preflight.check(self.config)
        self.setUp()
        self.config['services']['caddy']['secrets'].append({'source': 'bao_secret_id'})
        with self.assertRaises(ValueError):
            preflight.check(self.config)

    def test_privileged_or_writable_proxy_execution_is_rejected(self):
        for field, value in (('read_only', False), ('privileged', True), ('cap_add', ['NET_ADMIN']), ('cap_drop', [])):
            candidate = deepcopy(self.config)
            candidate['services']['caddy'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                preflight.check(candidate)

    def test_storage_cannot_share_even_a_differently_named_proxy_network(self):
        for service in ('db', 'openbao'):
            candidate = deepcopy(self.config)
            candidate['services'][service]['networks'] = {'ingress': {}}
            with self.subTest(service=service), self.assertRaises(ValueError):
                preflight.check(candidate)

    def test_socket_and_other_unapproved_mounts_are_rejected(self):
        for target in ('/var/run/docker.sock', '/unexpected'):
            candidate = deepcopy(self.config)
            candidate['services']['caddy']['volumes'] = [{'type': 'bind', 'source': '/synthetic',
                                                         'target': target, 'read_only': True}]
            with self.subTest(target=target), self.assertRaises(ValueError):
                preflight.check(candidate)


    def test_candidate_adds_only_same_caddy_port_and_separates_proxy_key(self):
        candidate = deepcopy(self.config)
        caddy, backend = (candidate['services'][service] for service in ('caddy', 'backend'))
        caddy['ports'].append(dict(caddy['ports'][0], host_ip='127.0.0.1'))
        caddy['secrets'] += [{'source': 'proxy_client_certificate'}, {'source': 'proxy_client_key'}]
        caddy['volumes'] = [{'type': 'bind', 'source': '/fixture/docker/caddy/Caddyfile.runtime',
                             'target': '/etc/caddy/Caddyfile', 'read_only': True}]
        backend['command'] = ['python', '-m', 'src.backend.services.api', '--runtime-pair']
        backend['secrets'] = [{'source': 'proxy_client_certificate'}, {'source': 'lan_client_ca'}]
        result = preflight.check(candidate, runtime_candidate=True)
        self.assertEqual(result['https_port'], 8443)
        self.assertEqual(len(result['routes']), 8)
        with self.assertRaises(ValueError):
            preflight.check(candidate)
        for key, value in (('host_ip', '0.0.0.0'), ('target', 8001), ('published', '8444')):
            changed = deepcopy(candidate)
            changed['services']['caddy']['ports'][1][key] = value
            with self.subTest(changed=key), self.assertRaises(ValueError):
                preflight.check(changed, runtime_candidate=True)
        backend['secrets'].append({'source': 'proxy_client_key'})
        with self.assertRaises(ValueError):
            preflight.check(candidate, runtime_candidate=True)


if __name__ == '__main__':
    unittest.main()
