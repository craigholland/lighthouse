import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { RegistryView } from './RegistryView';
import { runtimeTrust, type Certificate, type RuntimeEvidence } from '../api/runtimeTrust';
import { registry, type Association, type Identity, type Machine, type Runtime } from '../api/registry';

vi.mock('../api/registry', () => ({
  registry: { agents: vi.fn(), machines: vi.fn(), runtimes: vi.fn(), history: vi.fn(), machineHistory: vi.fn(),
    register: vi.fn(), registerRuntime: vi.fn(), transition: vi.fn(), associate: vi.fn(), close: vi.fn() },
}));

vi.mock('../api/runtimeTrust', () => ({
  runtimeTrust: { authentication: vi.fn(), certificates: vi.fn(), issue: vi.fn(), prepare: vi.fn(),
    importCertificate: vi.fn(), certificateAction: vi.fn(), confirmRevocation: vi.fn(),
    revokeAuthorization: vi.fn(), revokeKey: vi.fn(), transitionAction: vi.fn(), approveReplacement: vi.fn(),
    operation: vi.fn(), transition: vi.fn() },
}));

const a = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const r = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const m = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const other = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
const old = 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee';
const agent: Identity = { uid: a, name: 'Agent A', description: 'Agent notes', status: 'active' };
const runtime: Runtime = { uid: r, agent_uid: a, name: 'Runtime R', description: '', status: 'pending_enrollment' };
const machine: Machine = { uid: m, name: 'Machine M', description: '', operating_system: 'Windows', status: 'active', registered_at: '2026-12-02T00:00:00Z', retired_at: null };
const current: Association = { uid: old, runtime_uid: r, machine_uid: m, started_at: '2026-12-02T00:00:00Z',
  ended_at: null, close_reason: null };

const leaf = '11111111-1111-4111-8111-111111111111';
const key = '22222222-2222-4222-8222-222222222222';
const receiptUid = '33333333-3333-4333-8333-333333333333';
const then = '2026-12-02T00:00:00Z';
const later = '2099-12-02T00:00:00Z';
const empty: RuntimeEvidence = {
  runtime_uid: r, lifecycle: 'pending_enrollment', authority_epoch: '1', observed_at: then,
  keys: [], sessions: [], authorizations: [], operations: [], transitions: [], audit: [],
};
const cert: Certificate = {
  uid: leaf, machine_uid: m, state: 'active', serial: '012', fingerprint: 'a'.repeat(64), issuer_fingerprint: 'b'.repeat(64),
  not_before: '2020-12-02T00:00:00Z', not_after: later, observed_at: then, registered_at: then, activated_at: then,
  revoked_at: null, network_revocation_observed_at: null,
};
const receipt = { uid: receiptUid, expires_at: later, transition_uid: null, clipboard_status: 'discarded' as const };

async function chooseRuntime(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole('button', { name: 'Agent A' }));
  await user.click(await screen.findByRole('button', { name: 'Runtime R' }));
  await screen.findByText(/Showing up to 128/);
}

describe('Owner Registry workspace', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(registry.agents).mockResolvedValue([agent]);
    vi.mocked(registry.runtimes).mockResolvedValue([runtime]);
    vi.mocked(registry.machines).mockResolvedValue([machine, { ...machine, uid: other, name: 'Machine N' }]);
    vi.mocked(registry.history).mockResolvedValue([current]);
    vi.mocked(registry.machineHistory).mockResolvedValue([]);
    vi.mocked(runtimeTrust.authentication).mockResolvedValue(empty);
    vi.mocked(runtimeTrust.certificates).mockImplementation(async uid => [{ ...cert, machine_uid: uid }]);
  });

  it('shows enrollment honestly, history and only exact reassignment identities', async () => {
    const user = userEvent.setup();
    render(<RegistryView panel="agents" />);
    await user.click(await screen.findByRole('button', { name: 'Agent A' }));
    await user.click(await screen.findByRole('button', { name: 'Runtime R' }));
    expect(screen.getByText('Registry status: pending enrollment')).toBeVisible();
    expect(screen.getByText(/Registration does not mean connected/)).toBeVisible();
    expect(await screen.findByText('Current Machine: Machine M')).toBeVisible();
    expect(within(screen.getByRole('list', { name: 'Association history' })).getByText(/Machine M/)).toBeVisible();
    await user.selectOptions(await screen.findByLabelText('Available Machine'), other);
    vi.mocked(registry.associate).mockResolvedValue('{}');
    await user.click(screen.getByRole('button', { name: 'Reassign Machine' }));
    expect(registry.associate).toHaveBeenCalledExactlyOnceWith(r, other, old, expect.any(AbortSignal));
  });

  it('shows Machine timestamps, current Runtimes, and preserved closed history separately', async () => {
    const user = userEvent.setup();
    vi.mocked(registry.machineHistory).mockResolvedValue([
      { runtime, association: { ...current, ended_at: '2026-12-02T01:00:00Z', close_reason: 'recovery' } },
      { runtime: { ...runtime, uid: other, name: 'New Runtime' },
        association: { ...current, uid: other, runtime_uid: other } },
    ]);
    render(<RegistryView panel="machines" />);
    await user.click(await screen.findByRole('button', { name: 'Machine M' }));
    expect(screen.getByText(/Registered:/)).toBeVisible();
    const currentList = await screen.findByRole('list', { name: 'Current Runtime associations' });
    expect(within(currentList).getByText(/New Runtime/)).toBeVisible();
    expect(within(currentList).queryByText(/Runtime R/)).not.toBeInTheDocument();
    const history = screen.getByRole('list', { name: 'Machine association history' });
    expect(within(history).getByText(/Runtime R.*recovery/)).toBeVisible();
    expect(registry.machineHistory).toHaveBeenCalledWith(m, expect.any(AbortSignal));
  });

  it('requires exact destination evidence before native issuance and never displays token-shaped response data', async () => {
    const user = userEvent.setup();
    const extra = { ...receipt, credential: 'fixture-only-content-that-must-not-render' };
    vi.mocked(runtimeTrust.issue).mockResolvedValue(extra);
    render(<RegistryView panel="agents" />);
    await chooseRuntime(user);
    await user.selectOptions(screen.getByLabelText('Runtime credential action'), 'initial');
    expect(screen.getByRole('button', { name: 'Issue one-time authorization' })).toBeDisabled();
    await user.selectOptions(screen.getByLabelText('Destination Machine'), m);
    await user.selectOptions(await screen.findByLabelText('Destination certificate'), leaf);
    await user.click(screen.getByRole('button', { name: 'Issue one-time authorization' }));
    expect(runtimeTrust.issue).toHaveBeenCalledExactlyOnceWith(r,
      { machine_uid: m, association_uid: old, machine_certificate_uid: leaf }, expect.any(AbortSignal));
    expect(await screen.findByText(/Not copied. It cannot be retrieved/)).toBeVisible();
    expect(screen.queryByText(extra.credential)).not.toBeInTheDocument();
  });

  it('moves an enrolled Runtime only through an exact key transition', async () => {
    const user = userEvent.setup();
    vi.mocked(registry.runtimes).mockResolvedValue([{ ...runtime, status: 'active' }]);
    vi.mocked(runtimeTrust.authentication).mockResolvedValue({ ...empty, lifecycle: 'active', keys: [{
      uid: key, state: 'active', algorithm: 'ecdsa-p256-sha256', fingerprint: 'd'.repeat(64), authority_epoch: '1',
    }] });
    vi.mocked(runtimeTrust.prepare).mockResolvedValue({ ...receipt, transition_uid: receiptUid });
    render(<RegistryView panel="agents" />);
    await chooseRuntime(user);
    expect(await screen.findByText('Use a key transition to move an enrolled Runtime.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Reassign Machine' })).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Runtime credential action'), 'migrate');
    await user.selectOptions(screen.getByLabelText('Destination Machine'), other);
    await user.selectOptions(await screen.findByLabelText('Destination certificate'), leaf);
    await user.type(screen.getByLabelText('Transition reason'), 'Fixture migration');
    await user.click(screen.getByRole('button', { name: 'Prepare key transition' }));
    expect(runtimeTrust.prepare).toHaveBeenCalledExactlyOnceWith(r, {
      kind: 'migrate', machine_uid: other, machine_certificate_uid: leaf,
      source_key_uid: key, source_key_state: 'active', source_association_uid: old,
      source_association_open: true, reason: 'Fixture migration',
    }, expect.any(AbortSignal));
    expect(registry.associate).not.toHaveBeenCalled();
  });

  it('requires explicit absence selections for a forced migration from no current source', async () => {
    const user = userEvent.setup();
    vi.mocked(registry.history).mockResolvedValue([]);
    vi.mocked(runtimeTrust.prepare).mockResolvedValue({ ...receipt, transition_uid: receiptUid });
    render(<RegistryView panel="agents" />);
    await chooseRuntime(user);
    await user.selectOptions(screen.getByLabelText('Runtime credential action'), 'force_migrate');
    await user.selectOptions(screen.getByLabelText('Expected source key'), 'none');
    await user.selectOptions(screen.getByLabelText('Destination Machine'), other);
    await user.selectOptions(await screen.findByLabelText('Destination certificate'), leaf);
    await user.type(screen.getByLabelText('Transition reason'), 'Source retired');
    expect(screen.getByRole('button', { name: 'Prepare key transition' })).toBeDisabled();
    await user.selectOptions(screen.getByLabelText('Expected source association'), 'none');
    await user.selectOptions(screen.getByLabelText('Destination Machine'), other);
    await user.selectOptions(await screen.findByLabelText('Destination certificate'), leaf);
    await user.click(screen.getByRole('button', { name: 'Prepare key transition' }));
    expect(runtimeTrust.prepare).toHaveBeenCalledExactlyOnceWith(r, {
      kind: 'force_migrate', machine_uid: other, machine_certificate_uid: leaf,
      source_key_uid: null, source_key_state: null, source_association_uid: null,
      source_association_open: null, reason: 'Source retired',
    }, expect.any(AbortSignal));
  });

  it('distinguishes revoked application authority from an independently observed network rejection', async () => {
    const user = userEvent.setup();
    vi.mocked(runtimeTrust.certificates).mockResolvedValue([{ ...cert, state: 'revoked', revoked_at: then }]);
    vi.mocked(runtimeTrust.confirmRevocation).mockResolvedValue('{}');
    render(<RegistryView panel="machines" />);
    await user.click(await screen.findByRole('button', { name: 'Machine M' }));
    expect(await screen.findByText('External fresh TLS rejection not recorded')).toBeVisible();
    expect(screen.getByText('Revoked')).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Record external TLS rejection' }));
    await user.type(screen.getByLabelText('Observed at (ISO UTC)'), then);
    await user.click(screen.getByRole('checkbox', { name: /observed the fresh/ }));
    await user.click(screen.getByRole('button', { name: 'Record observation' }));
    expect(runtimeTrust.confirmRevocation).toHaveBeenCalledExactlyOnceWith(leaf, cert.fingerprint, then, expect.any(AbortSignal));
  });

  it('asks native review using only the original replacement operation identity', async () => {
    const user = userEvent.setup();
    vi.mocked(runtimeTrust.authentication).mockResolvedValue({ ...empty, operations: [{
      uid: receiptUid, runtime_uid: r, purpose: 'session_replace', verified_at: then,
      approval_expires_at: null, proposal_expires_at: later, outcome: null,
      result_session_uid: null, authorization_uid: null,
    }] });
    vi.mocked(runtimeTrust.approveReplacement).mockResolvedValue('{}');
    render(<RegistryView panel="agents" />);
    await chooseRuntime(user);
    await user.click(screen.getByRole('button', { name: 'Review Session replacement' }));
    expect(runtimeTrust.approveReplacement).toHaveBeenCalledExactlyOnceWith(receiptUid, expect.any(AbortSignal));
  });

  it('does not replay a rejected write and abandons a pending result on unmount', async () => {
    const user = userEvent.setup();
    let complete: (() => void) | undefined;
    vi.mocked(registry.register).mockImplementation(() => new Promise((resolve) => { complete = () => resolve('{}'); }));
    const { unmount } = render(<RegistryView panel="machines" />);
    await user.click(screen.getByRole('button', { name: 'Add Machine' }));
    await user.type(screen.getByLabelText('Machine name'), 'Test Machine');
    await user.click(screen.getByRole('button', { name: 'Register Machine' }));
    expect(registry.register).toHaveBeenCalledTimes(1);
    const signal = vi.mocked(registry.register).mock.calls[0][2];
    unmount();
    expect(signal.aborted).toBe(true);
    await act(async () => complete?.());
    expect(registry.register).toHaveBeenCalledTimes(1);
  });
});
