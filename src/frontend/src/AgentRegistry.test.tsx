import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import { invoke } from '@tauri-apps/api/core';
import { AgentRegistry } from './views/AgentRegistry';

vi.mock('@tauri-apps/api/core', () => ({ isTauri: () => true, invoke: vi.fn() }));

it('sends only the Runtime UID through IPC and labels save as awaiting authentication', async () => {
  const runtime = { uid: 'fixture', name: 'Fixture runtime', lifecycle: 'ENABLED', has_credential: false };
  const registry = { machine_name: 'Local Machine', agents: [], runtimes: [runtime] };
  const call = vi.mocked(invoke);
  let saved = false;
  call.mockImplementation(async command => {
    if (command === 'get_runtime_observations') return [{
      runtime_uid: runtime.uid, connection_state: 'CONNECTED', operational_state: 'UNKNOWN', stale: true,
      observation: { state: 'BUSY', source: 'HOST_OBSERVED', observed_datetime: '2026-12-07T00:00:00Z' },
    }];
    if (command === 'registry_snapshot') return saved
      ? { ...registry, runtimes: [{ ...runtime, has_credential: true }] } : registry;
    if (command === 'enroll_runtime_credential') {
      saved = true;
      return { runtime_uid: runtime.uid, credential_uid: 'synthetic', filename: 'fixture.pem',
        outcome: 'saved_awaiting_authentication' };
    }
    throw new Error(command);
  });
  render(<AgentRegistry />);
  await userEvent.click(await screen.findByRole('button', { name: 'Issue and save key' }));
  expect(call).toHaveBeenCalledWith('enroll_runtime_credential', { runtimeUid: 'fixture' });
  expect(await screen.findByRole('status')).toHaveTextContent('Awaiting authentication');
  expect(await screen.findByRole('button', { name: 'Replace and save key' })).toBeEnabled();
  expect(within(screen.getByRole('list')).getByText(/Key issued/)).toBeVisible();
  expect(await screen.findByText('Connection: CONNECTED. Work state: UNKNOWN.')).toBeVisible();
  expect(await screen.findByText(/not current/)).toBeVisible();
});

it('ages a fresh observation to UNKNOWN without refetching or changing connection evidence', async () => {
  vi.useFakeTimers();
  const reportedAt = '2026-12-07T12:00:00Z';
  vi.setSystemTime(new Date('2026-12-07T12:00:59.001Z'));
  const runtime = { uid: 'fixture', name: 'Fixture runtime', lifecycle: 'ENABLED', has_credential: true };
  const call = vi.mocked(invoke);
  call.mockClear();
  call.mockImplementation(async command => {
    if (command === 'registry_snapshot') return {
      machine_name: 'Local Machine', agents: [], runtimes: [runtime],
    };
    if (command === 'get_runtime_observations') return [{
      runtime_uid: runtime.uid, connection_state: 'CONNECTED', operational_state: 'BUSY', stale: false,
      observation: { state: 'BUSY', source: 'RUNTIME_REPORTED', observed_datetime: reportedAt },
    }];
    throw new Error(command);
  });
  const view = render(<AgentRegistry />);
  try {
    await act(async () => {});
    expect(screen.getByText('Connection: CONNECTED. Work state: BUSY.')).toBeVisible();
    expect(screen.getByText(/59s ago/)).toBeVisible();
    expect(screen.getByText(/Key issued/)).toBeVisible();
    act(() => vi.advanceTimersByTime(1000));
    expect(screen.getByText('Connection: CONNECTED. Work state: UNKNOWN.')).toBeVisible();
    expect(screen.getByText(/60s ago.*not current/)).toBeVisible();
    expect(screen.getByText(reportedAt)).toHaveAttribute('datetime', reportedAt);
    expect(call.mock.calls.map(([command]) => command)).toEqual(['registry_snapshot', 'get_runtime_observations']);
  } finally {
    view.unmount();
    vi.useRealTimers();
  }
});

it('registers LM Studio through the existing native Runtime command', async () => {
  const registry = { machine_name: 'Local Machine', agents: [{ uid: 'fixture-agent', name: 'Fixture agent' }], runtimes: [] };
  const call = vi.mocked(invoke);
  call.mockClear();
  call.mockImplementation(async command => {
    if (command === 'registry_snapshot' || command === 'register_registry_runtime') return registry;
    if (command === 'get_runtime_observations') return [];
    throw new Error(command);
  });
  render(<AgentRegistry />);
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText('Runtime name'), 'Local model');
  await user.selectOptions(screen.getByLabelText('Integration'), screen.getByRole('option', { name: 'LM Studio' }));
  await user.click(screen.getByRole('button', { name: 'Register Runtime' }));
  expect(call).toHaveBeenCalledWith('register_registry_runtime', {
    agentUid: 'fixture-agent', name: 'Local model', integrationKey: 'lm-studio',
  });
});
