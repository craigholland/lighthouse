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
  call.mockResolvedValueOnce(registry);
  call.mockResolvedValueOnce({
    runtime_uid: runtime.uid, credential_uid: 'synthetic', filename: 'fixture.pem',
    outcome: 'saved_awaiting_authentication',
  });
  call.mockResolvedValueOnce({ ...registry, runtimes: [{ ...runtime, has_credential: true }] });
  render(<AgentRegistry />);
  await userEvent.click(await screen.findByRole('button', { name: 'Issue and save key' }));
  expect(call).toHaveBeenNthCalledWith(2, 'enroll_runtime_credential', { runtimeUid: 'fixture' });
  expect(await screen.findByRole('status')).toHaveTextContent('Awaiting authentication');
  expect(await screen.findByRole('button', { name: 'Replace and save key' })).toBeEnabled();
  expect(within(screen.getByRole('list')).getByText(/Awaiting authentication/)).toBeVisible();
});
