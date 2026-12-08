import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { invoke } from '@tauri-apps/api/core';
import { expect, it, vi } from 'vitest';
import { NodeSettings } from './views/NodeSettings';

vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn() }));

it('separates observed readiness from desired mode and refreshes after an unconfirmed write', async () => {
  const call = vi.mocked(invoke);
  const status = { desired_mode: 'ENABLED', ready: false, postgres_ready: true,
    redis_ready: false, interfaces_ready: true, detail: 'Dependency not verified' };
  call.mockResolvedValueOnce(status).mockRejectedValueOnce(new Error('unconfirmed'))
    .mockResolvedValueOnce({ ...status, desired_mode: 'SUSPENDED', ready: true });
  render(<NodeSettings />);
  const suspend = await screen.findByRole('button', { name: 'Suspend Node participation' });
  expect(screen.getByText(/Readiness: Not ready/)).toBeVisible();
  await userEvent.click(suspend);
  expect(call).toHaveBeenCalledWith('set_node_mode', { mode: 'SUSPENDED' });
  expect(await screen.findByRole('alert')).toHaveTextContent('Refresh Node status');
  expect(screen.queryByRole('button', { name: 'Enable Node participation' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Refresh Node status' }));
  expect(await screen.findByRole('button', { name: 'Enable Node participation' })).toBeVisible();
  expect(screen.getByText('Desired mode: SUSPENDED')).toBeVisible();
});
