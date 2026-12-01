"""Interactive single-owner bootstrap/recovery console, never a backend component.

Run only in a private terminal in a disposable operator container with logging
disabled. Initialization displays recovery material for secure Owner custody.
There is no unattended initialization/unseal mode and no root-token file/cache.
"""

import argparse
import base64
import getpass
import hashlib
import http.client
import json
import os
from pathlib import Path
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.request
from uuid import UUID


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Keep administrative credentials inside the exact verified TLS origin."""

    def redirect_request(self, request, response, code, message, headers, new_url):
        """Reject every redirect without forwarding authorization or request data."""
        return None


class Operator:
    """Keep administrative authorization and recovery progress only in memory."""

    def __init__(self, address, ca_file, identity_directory):
        """Select the fixed internal TLS service and protected bootstrap destination."""
        if address not in ('https://openbao:8200', 'https://openbao-restore:8200'):
            raise ValueError('Use the internal service name')
        self.address = address
        self.context = ssl.create_default_context(cafile=ca_file)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=self.context), _NoRedirect())
        self.directory = Path(identity_directory)
        self.token = ''
        self.recovery = None
        self.custody_pending = False

    def call(self, method, path, data=None, *, token=None):
        """Perform one bounded admin JSON operation, suppressing raw error bodies."""
        body = None if data is None else json.dumps(data).encode()
        headers = {'Content-Type': 'application/json'}
        authorization = self.token if token is None else token
        if authorization:
            headers['X-Vault-Token'] = authorization
        request = urllib.request.Request(self.address + '/v1/' + path, data=body, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=30) as response:
                raw = response.read(65537)
                length = response.getheader('Content-Length')
                if (len(raw) > 65536 or (length is not None and
                        (not length.isdecimal() or len(raw) != int(length)))
                        or (length is not None and response.getheader('Transfer-Encoding') is not None)):
                    raise ValueError
                return None if not raw else json.loads(raw)
        except urllib.error.HTTPError as error:
            error.close()
            raise RuntimeError('Administrative operation unconfirmed; inspect status before repeating') from None
        except (OSError, ValueError, http.client.HTTPException, RecursionError):
            raise RuntimeError('Administrative operation unconfirmed; inspect status before repeating') from None

    def initialize(self, shares, threshold):
        """Initialize only after explicit terminal confirmation of Owner-approved custody."""
        if not 1 < threshold <= shares <= 10:
            raise ValueError('Invalid explicit Shamir selection')
        confirmation = input('Owner-approved Shamir selection and secure terminal, logging disabled? Type INITIALIZE: ')
        if confirmation != 'INITIALIZE':
            return
        result = self.call('POST', 'sys/init', {'secret_shares': shares, 'secret_threshold': threshold}, token='')
        self.token = result['root_token']
        self.custody_pending = True
        # Intentionally displayed only to the Owner's private, non-recorded terminal.
        for index, share in enumerate(result['keys_base64'], 1):
            print(f'Unseal share {index}: {share}')
        print('Temporary initial root token:', self.token)
        self.confirm_custody()

    def confirm_custody(self):
        """Keep privileged work blocked until the Owner explicitly confirms secure receipt."""
        if input('Securely store shares separately and temporary root in protected custody. Type SECURED: ') != 'SECURED':
            raise RuntimeError('Stop; custody remains unconfirmed')
        self.custody_pending = False

    def unseal(self):
        """Submit exactly one manually supplied share; never retain or loop over shares."""
        result = self.call('POST', 'sys/unseal', {'key': getpass.getpass('One unseal share: ')}, token='')
        print('Sealed:', result['sealed'], 'progress:', result.get('progress', 0))

    def bootstrap(self):
        """Provision only the approved GitHub mount, AppRole and operator recovery identity."""
        self.require_root()
        mounts = self.call('GET', 'sys/mounts')['data']
        if 'lighthouse/' not in mounts:
            self.call('POST', 'sys/mounts/lighthouse', {'type': 'kv', 'options': {'version': '2'}})
        elif mounts['lighthouse/']['type'] != 'kv' or mounts['lighthouse/'].get('options', {}).get('version') != '2':
            raise RuntimeError('Existing mount is incompatible; stop')
        # A newly mounted KV-v2 engine briefly upgrades its internal empty layout.
        deadline = time.monotonic() + 15
        while True:
            try:
                self.call('GET', 'lighthouse/config')
                break
            except RuntimeError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.25)
        self.call('POST', 'lighthouse/config', {'max_versions': 1})
        auth = self.call('GET', 'sys/auth')['data']
        for name, kind in (('approle', 'approle'), ('userpass', 'userpass')):
            if name + '/' not in auth:
                self.call('POST', 'sys/auth/' + name, {'type': kind})
            elif auth[name + '/']['type'] != kind:
                raise RuntimeError('Existing authentication mount is incompatible; stop')
        for name, file in (('lighthouse-github', 'github-policy.hcl'), ('lighthouse-recovery', 'recovery-policy.hcl')):
            self.call('PUT', 'sys/policies/acl/' + name, {'policy': Path(__file__).with_name(file).read_text()})
        self.call('POST', 'auth/approle/role/lighthouse-backend', {
            'bind_secret_id': True, 'secret_id_ttl': '720h', 'secret_id_num_uses': 0,
            'token_policies': ['lighthouse-github'], 'token_no_default_policy': True,
            'token_ttl': '15m', 'token_period': '15m', 'token_explicit_max_ttl': '1h', 'token_type': 'service'})
        self.rotate_identity()
        password = getpass.getpass('New separately held operator recovery password: ')
        if not password or password != getpass.getpass('Repeat recovery password: '):
            raise ValueError('Recovery password confirmation failed')
        self.call('POST', 'auth/userpass/users/lighthouse-operator', {
            'password': password, 'token_policies': ['lighthouse-recovery'], 'token_no_default_policy': True,
            'token_ttl': '5m', 'token_max_ttl': '15m'})
        operator = self.call('POST', 'auth/userpass/login/lighthouse-operator', {'password': password}, token='')['auth']['client_token']
        self.call('GET', 'sys/generate-root-token/attempt', token=operator)
        print('Restricted bootstrap and independent recovery login verified. Secure the recovery password separately.')

    def require_root(self):
        """Verify the currently supplied maintenance token before privileged changes."""
        if self.custody_pending:
            raise RuntimeError('Confirm secure receipt before privileged work')
        result = self.call('GET', 'auth/token/lookup-self')
        if result['data']['policies'] != ['root']:
            raise RuntimeError('A temporary maintenance root token is required')

    def rotate_identity(self):
        """Write a fresh finite SecretID to protected backend-only files, never stdout.

        Stop backend first. Recreate its container after atomic file replacement.
        The new SecretID accessor is reported as non-secret rotation evidence;
        its explicit revocation remains a separate operator maintenance step.
        """
        self.require_root()
        if not self.directory.is_dir() or self.directory.stat().st_mode & 0o077:
            raise ValueError('Bootstrap destination must be an existing private directory')
        role = self.call('GET', 'auth/approle/role/lighthouse-backend/role-id')['data']['role_id']
        identity = self.call('POST', 'auth/approle/role/lighthouse-backend/secret-id', {})['data']
        for name, value in (('role-id', role), ('secret-id', identity['secret_id'])):
            descriptor, temporary = tempfile.mkstemp(dir=self.directory)
            try:
                with os.fdopen(descriptor, 'w') as stream:
                    stream.write(value)
                    stream.flush()
                    os.fsync(stream.fileno())
                    os.fchmod(stream.fileno(), 0o400)
                    os.fchown(stream.fileno(), 10001, 10001)
                os.replace(temporary, self.directory / name)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        print('Fresh backend identity files written. New SecretID accessor:', identity['secret_id_accessor'])

    def recovery_start(self):
        """Start authenticated recovery using a separately held operator password."""
        self.recovery_login()
        state = self.call('GET', 'sys/generate-root-token/attempt')['data']
        if state['started']:
            raise RuntimeError('An existing attempt requires recovery-status/resume or explicit recovery-cancel')
        result = self.call('POST', 'sys/generate-root-token/attempt', {})
        self.recovery = result['data']
        print('Recovery started; submit shares individually within the operator token lifetime.')

    def revoke_secret_id_accessor(self):
        """Revoke one explicitly confirmed SecretID by its nonsecret accessor."""
        self.require_root()
        accessor = input('Previous SecretID accessor (not the SecretID value): ').strip()
        if str(UUID(accessor)) != accessor:
            raise ValueError('Invalid accessor')
        if input('Revoke that SecretID? Type REVOKE: ') == 'REVOKE':
            self.call('POST', 'auth/approle/role/lighthouse-backend/secret-id-accessor/destroy',
                      {'secret_id_accessor': accessor})
            print('SecretID revocation acknowledged. Previously issued tokens have their own lifecycle.')

    def disable_approle(self):
        """Disable the sole application auth mount and revoke its issued tokens."""
        self.require_root()
        if input('Backend stopped? Disable AppRole and revoke its tokens? Type DISABLE: ') == 'DISABLE':
            self.call('DELETE', 'sys/auth/approle')
            print('AppRole disabled. Bootstrap fresh identity files before resuming backend.')

    def recovery_login(self):
        """Refresh the restricted operator token without losing retained attempt progress."""
        password = getpass.getpass('Operator recovery password: ')
        self.token = self.call('POST', 'auth/userpass/login/lighthouse-operator', {'password': password}, token='')['auth']['client_token']

    def recovery_status(self):
        """Inspect nonsecret progress and distinguish resumable from lost-OTP attempts."""
        result = self.call('GET', 'sys/generate-root-token/attempt')['data']
        print('Started:', result['started'], 'progress:', result['progress'], 'required:', result['required'])
        if result['started'] and not self.recovery:
            print('This console has no original OTP. Explicitly cancel and start a fresh attempt.')

    def recovery_cancel(self):
        """Cancel an abandoned authenticated attempt only after explicit confirmation."""
        if input('Cancel the existing root-recovery attempt? Type CANCEL: ') == 'CANCEL':
            self.call('DELETE', 'sys/generate-root-token/attempt')
            self.recovery = None
            print('Recovery attempt cancelled.')

    def recovery_share(self):
        """Submit one manual quorum share and keep any recovered root only in memory."""
        if not self.recovery:
            raise RuntimeError('Start authenticated recovery first')
        result = self.call('POST', 'sys/generate-root-token/update', {
            'nonce': self.recovery['nonce'], 'key': getpass.getpass('One recovery share: ')})['data']
        if result['complete']:
            encoded = base64.b64decode(result['encoded_token'] + '===')
            self.token = bytes(a ^ b for a, b in zip(encoded, self.recovery['otp'].encode())).decode()
            self.require_root()
            self.recovery = None
            print('Recovered temporary root verified in memory. Revoke it after maintenance.')
        else:
            print('Recovery progress:', result['progress'], 'of', result['required'])

    def snapshot(self, destination):
        """Save a supported encrypted Raft snapshot to an exclusive protected file.

        The operator must quiesce backend writes across both database and vault
        backups. This command neither stops the backend nor creates a DB backup.
        A 128 MiB size bound and 30-second socket inactivity limit apply.
        """
        self.require_root()
        request = urllib.request.Request(self.address + '/v1/sys/storage/raft/snapshot',
            headers={'X-Vault-Token': self.token})
        path = Path(destination)
        try:
            with self.opener.open(request, timeout=30) as response:
                with path.open('xb') as output:
                    os.fchmod(output.fileno(), 0o600)
                    size = 0
                    digest = hashlib.sha256()
                    deadline = time.monotonic() + 60
                    length = response.getheader('Content-Length')
                    if length is not None and (not length.isdecimal() or int(length) > 134217728):
                        raise ValueError
                    if length is not None and response.getheader('Transfer-Encoding') is not None:
                        raise ValueError
                    while True:
                        if time.monotonic() >= deadline:
                            raise TimeoutError
                        chunk = response.read1(65536)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > 134217728:
                            raise ValueError
                        output.write(chunk)
                        digest.update(chunk)
                    if length is not None and size != int(length):
                        raise ValueError
                    output.flush()
                    os.fsync(output.fileno())
            print('Snapshot saved:', size, 'bytes; SHA256:', digest.hexdigest())
        except urllib.error.HTTPError as error:
            error.close()
            raise RuntimeError('Snapshot unconfirmed; quarantine any partial output') from None
        except (OSError, ValueError, http.client.HTTPException):
            # A partial file is deliberately retained and never reported as valid.
            raise RuntimeError('Snapshot unconfirmed; quarantine any partial output') from None

    def restore_snapshot(self, source):
        """Force-restore only to the separately named disposable/replacement vault."""
        self.require_root()
        if self.address != 'https://openbao-restore:8200':
            raise ValueError('Restore must target the separate replacement vault')
        if input('Verified separate volumes, snapshot digest and quiesced backend? Type RESTORE: ') != 'RESTORE':
            return
        with Path(source).open('rb') as stream:
            payload = stream.read(134217729)
        if not payload or len(payload) > 134217728:
            raise ValueError('Invalid snapshot size')
        request = urllib.request.Request(self.address + '/v1/sys/storage/raft/snapshot-force',
            data=payload, method='POST', headers={'X-Vault-Token': self.token, 'Content-Type': 'application/octet-stream'})
        try:
            with self.opener.open(request, timeout=60) as response:
                raw = response.read(65537)
                length = response.getheader('Content-Length')
                if (response.status not in (200, 204) or len(raw) > 65536
                        or (length is not None and (not length.isdecimal() or len(raw) != int(length)))
                        or (length is not None and response.getheader('Transfer-Encoding') is not None)):
                    raise ValueError
            self.token = ''
            print('Restore accepted. Replacement is sealed; manually use source-vault shares.')
        except urllib.error.HTTPError as error:
            error.close()
            raise RuntimeError('Restore unconfirmed; inspect replacement status before repeating') from None
        except (OSError, ValueError, http.client.HTTPException):
            raise RuntimeError('Restore unconfirmed; inspect replacement status before repeating') from None


def main():
    """Offer only manual, explicitly selected administrative actions on a private TTY."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--address', default='https://openbao:8200')
    parser.add_argument('--ca-file', required=True)
    parser.add_argument('--identity-directory', required=True)
    parser.add_argument('--shares', type=int)
    parser.add_argument('--threshold', type=int)
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error('A private interactive terminal with container logging disabled is required')
    operator = Operator(args.address, args.ca_file, args.identity_directory)
    print('Commands: initialize, confirm-custody, unseal, root, bootstrap, rotate-identity, revoke-secret-id-accessor, disable-approle, recovery-login, recovery-status, recovery-cancel, recovery-start, recovery-share, revoke-root, snapshot PATH, restore-snapshot PATH, quit')
    while True:
        try:
            command = input('OpenBao operator> ').strip()
            if command == 'quit':
                return
            if command == 'initialize':
                if args.shares is None or args.threshold is None:
                    raise ValueError('Supply explicit Owner-approved --shares and --threshold before initializing')
                operator.initialize(args.shares, args.threshold)
            elif command == 'root':
                operator.token = getpass.getpass('Temporary root token: ')
                operator.require_root()
            elif command == 'revoke-root':
                operator.require_root()
                password = getpass.getpass('Verify operator recovery password before root revocation: ')
                recovery_token = operator.call('POST', 'auth/userpass/login/lighthouse-operator',
                    {'password': password}, token='')['auth']['client_token']
                operator.call('GET', 'sys/generate-root-token/attempt', token=recovery_token)
                operator.call('POST', 'auth/token/revoke-self', {})
                operator.token = ''
                print('Temporary root revoked. Delete its temporary protected custody copy.')
            elif command in ('confirm-custody', 'unseal', 'bootstrap', 'rotate-identity', 'revoke-secret-id-accessor', 'disable-approle', 'recovery-login', 'recovery-status', 'recovery-cancel', 'recovery-start', 'recovery-share'):
                getattr(operator, command.replace('-', '_'))()
            elif command.startswith('snapshot '):
                operator.snapshot(command.removeprefix('snapshot '))
            elif command.startswith('restore-snapshot '):
                operator.restore_snapshot(command.removeprefix('restore-snapshot '))
            else:
                print('Unknown command')
        except (ValueError, RuntimeError, OSError, KeyError, TypeError):
            print('Operation unconfirmed. Check status and recovery procedure before repeating; no response values were logged.')
        except (EOFError, KeyboardInterrupt):
            return


if __name__ == '__main__':
    main()
