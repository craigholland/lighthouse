import { render, screen, within } from '@testing-library/react';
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
  expect(within(screen.getByRole('list')).getByText(/Awaiting authentication/)).toBeVisible();
  expect(await screen.findByText('Connection: CONNECTED. Work state: UNKNOWN.')).toBeVisible();
  expect(await screen.findByText(/not current/)).toBeVisible();
});
