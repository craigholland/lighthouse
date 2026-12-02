import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { RegistryView } from './RegistryView';
import { registry, type Association, type Identity, type Machine, type Runtime } from '../api/registry';

vi.mock('../api/registry', () => ({
  registry: { agents: vi.fn(), machines: vi.fn(), runtimes: vi.fn(), history: vi.fn(), machineHistory: vi.fn(),
    register: vi.fn(), registerRuntime: vi.fn(), transition: vi.fn(), associate: vi.fn(), close: vi.fn() },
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

describe('Owner Registry workspace', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(registry.agents).mockResolvedValue([agent]);
    vi.mocked(registry.runtimes).mockResolvedValue([runtime]);
    vi.mocked(registry.machines).mockResolvedValue([machine, { ...machine, uid: other, name: 'Machine N' }]);
    vi.mocked(registry.history).mockResolvedValue([current]);
    vi.mocked(registry.machineHistory).mockResolvedValue([]);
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
    await user.selectOptions(screen.getByLabelText('Available Machine'), other);
    vi.mocked(registry.associate).mockResolvedValue('{}');
    await user.click(screen.getByRole('button', { name: 'Reassign Machine' }));
    expect(registry.associate).toHaveBeenCalledExactlyOnceWith(r, other, old, expect.any(AbortSignal));
  });

  it('shows Machine timestamps, current Runtimes, and preserved closed history separately', async () => {
    const user = userEvent.setup();
    vi.mocked(registry.machineHistory).mockResolvedValue([
      { runtime, association: { ...current, ended_at: '2026-12-02T01:00:00Z', close_reason: 'reassigned' } },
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
    expect(within(history).getByText(/Runtime R.*reassigned/)).toBeVisible();
    expect(registry.machineHistory).toHaveBeenCalledWith(m, expect.any(AbortSignal));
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
