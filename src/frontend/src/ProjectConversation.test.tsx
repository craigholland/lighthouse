import { invoke } from '@tauri-apps/api/core';
import { StrictMode } from 'react';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { ProjectConversation } from './views/ProjectConversation';

vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn() }));

const call = vi.mocked(invoke);
const projectUid = 'fixture-project';
const participation = {
  roles: [{ uid: 'fixture-role', name: 'Codex' }],
  assignments: [{ project_role_uid: 'fixture-role', runtime_uid: 'fixture-runtime' }],
};
const lifecycle = { project_uid: projectUid, state: 'ACTIVE' };
const registry = { runtimes: [{ uid: 'fixture-runtime', name: 'Fixture Runtime', lifecycle: 'ENABLED' }] };

function deferred() {
  let resolve!: (value: unknown) => void;
  const promise = new Promise(accept => { resolve = accept; });
  return { promise, resolve };
}

const conversation = <StrictMode><ProjectConversation projectUid={projectUid} /></StrictMode>;

beforeEach(() => { call.mockReset(); });

it('sequences delayed native reads on first open and reopen without continuing abandoned StrictMode chains', async () => {
  for (const reopening of [false, true]) {
    call.mockClear();
    const abandoned = deferred();
    const live = deferred();
    const runtimes = deferred();
    const history = deferred();
    call.mockReturnValueOnce(abandoned.promise).mockReturnValueOnce(live.promise)
      .mockReturnValueOnce(runtimes.promise).mockReturnValueOnce(history.promise).mockResolvedValueOnce(lifecycle);
    const view = render(conversation);
    expect(call.mock.calls).toEqual([
      ['get_project_participation', { projectUid }],
      ['get_project_participation', { projectUid }],
    ]);

    // On reopen, let the abandoned read return last to also prove it cannot overwrite live roles.
    if (!reopening) {
      await act(async () => { abandoned.resolve({ roles: [], assignments: [] }); });
      expect(call).toHaveBeenCalledTimes(2);
    }
    await act(async () => { live.resolve(participation); });
    expect(call).toHaveBeenCalledTimes(3);
    expect(call).toHaveBeenNthCalledWith(3, 'registry_snapshot');
    await act(async () => { runtimes.resolve(registry); });
    expect(call).toHaveBeenCalledTimes(4);
    expect(call).toHaveBeenNthCalledWith(4, 'get_project_conversation', { projectUid, limit: 50 });
    await act(async () => { history.resolve([]); });
    if (reopening) await act(async () => { abandoned.resolve({ roles: [], assignments: [] }); });

    expect(call).toHaveBeenCalledTimes(5);
    expect(call).toHaveBeenNthCalledWith(5, 'get_project_lifecycle', { projectUid });
    expect(screen.getByRole('button', { name: 'Refresh history' })).toBeEnabled();
    expect(within(screen.getByLabelText('To')).getByRole('option', { name: 'Codex' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Send' })).toBeVisible();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    view.unmount();
  }
});

it.each(['get_project_participation', 'registry_snapshot'])(
  'recovers a failed %s read in place on Refresh at the selected history limit',
  async failed => {
    let failing = true;
    call.mockImplementation(async command => {
      if (failing && command === failed) throw { detail: 'Native Backend is busy.' };
      if (command === 'get_project_participation') return participation;
      if (command === 'get_project_lifecycle') return lifecycle;
    if (command === 'registry_snapshot') return registry;
      if (command === 'get_project_conversation') return [];
      throw new Error(command);
    });
    render(conversation);
    expect(await screen.findByRole('alert')).toHaveTextContent('Native Backend is busy.');
    if (failed === 'get_project_participation') expect(screen.queryByRole('button', { name: 'Send' })).toBeNull();

    failing = false;
    call.mockClear();
    fireEvent.change(screen.getByLabelText('History limit'), { target: { value: '37' } });
    fireEvent.click(screen.getByRole('button', { name: 'Refresh history' }));
    expect(await screen.findByRole('option', { name: 'Codex' })).toBeVisible();
    await screen.findByText('Codex: Fixture Runtime');
    expect(screen.getByRole('button', { name: 'Send' })).toBeVisible();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(call.mock.calls).toEqual([
      ['get_project_participation', { projectUid }],
      ['registry_snapshot'],
      ['get_project_conversation', { projectUid, limit: 37 }],
      ['get_project_lifecycle', { projectUid }],
    ]);
  },
);


it('keeps the pending draft and retries the same prepared Message after Refresh', async () => {
  const prepared = {
    uid: 'fixture-message', project_uid: projectUid, sender: { kind: 'OWNER' },
    recipient: { kind: 'PROJECT_ROLE', project_role_uid: 'fixture-role' },
    content: 'Keep this exact draft', reply_to_uid: null, created_datetime: '2026-12-06T00:00:00Z',
  };
  let submissions = 0;
  call.mockImplementation(async command => {
    if (command === 'get_project_participation') return participation;
    if (command === 'get_project_lifecycle') return lifecycle;
    if (command === 'registry_snapshot') return registry;
    if (command === 'get_project_conversation') return [];
    if (command === 'prepare_project_message') return prepared;
    if (command === 'submit_project_message') {
      if (++submissions === 1) throw { detail: 'Outcome unknown.', outcome_unknown: true };
      return {};
    }
    throw new Error(command);
  });
  render(conversation);
  expect(await screen.findByRole('option', { name: 'Codex' })).toBeVisible();
  await waitFor(() => expect(screen.getByRole('button', { name: 'Refresh history' })).toBeEnabled());
  fireEvent.change(screen.getByLabelText('To'), { target: { value: 'fixture-role' } });
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: prepared.content } });
  fireEvent.click(screen.getByRole('button', { name: 'Send' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Outcome unknown.');

  fireEvent.click(screen.getByRole('button', { name: 'Refresh history' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Retry original message' })).toBeEnabled());
  expect(screen.getByLabelText('Message')).toHaveValue(prepared.content);
  expect(submissions).toBe(1);
  fireEvent.click(screen.getByRole('button', { name: 'Retry original message' }));
  await screen.findByRole('button', { name: 'Send' });
  expect(call.mock.calls.filter(([command]) => command === 'prepare_project_message')).toHaveLength(1);
  expect(call.mock.calls.filter(([command]) => command === 'submit_project_message')).toEqual([
    ['submit_project_message', { message: prepared }],
    ['submit_project_message', { message: prepared }],
  ]);
});

it('requests delivery retry for the retained UID without preparing or resubmitting', async () => {
  let requested = false;
  const envelope = {
    status: 'PENDING',
    message: { uid: 'retained-message', sender: { kind: 'OWNER' },
      recipient: { kind: 'PROJECT_ROLE', project_role_uid: 'fixture-role' }, content: 'Existing message' },
  };
  call.mockImplementation(async command => {
    if (command === 'get_project_participation') return participation;
    if (command === 'get_project_lifecycle') return lifecycle;
    if (command === 'registry_snapshot') return registry;
    if (command === 'get_project_conversation') return [{
      envelope, diagnostic: '', attempts: [{ correlation_uid: 'original-correlation',
        outcome: 'UNCERTAIN', offer_count: 3, retry_requested: requested, retry_after_datetime: null }],
    }];
    if (command === 'request_project_message_retry') {
      requested = true;
      return envelope;
    }
    throw new Error(command);
  });
  render(conversation);
  await screen.findByText('Existing message');
  fireEvent.click(screen.getByText('Message details'));
  fireEvent.click(screen.getByRole('button', { name: 'Request delivery retry' }));
  expect(await screen.findByText('Owner retry requested.')).toBeVisible();
  expect(call).toHaveBeenCalledWith('request_project_message_retry', { messageUid: 'retained-message' });
  expect(call.mock.calls.filter(([command]) => command === 'get_project_conversation')).toHaveLength(2);
  expect(call.mock.calls.some(([command]) => command === 'prepare_project_message'
    || command === 'submit_project_message')).toBe(false);
});

it('pauses new work in an inactive Project but retains history and explicit release', async () => {
  const occupied = { ...participation, assignments: [{ ...participation.assignments[0], uid: 'fixture-assignment' }] };
  let active = true;
  let released = false;
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  try {
    call.mockImplementation(async command => {
      if (command === 'get_project_participation') return released ? { ...occupied, assignments: [] } : occupied;
      if (command === 'registry_snapshot') return registry;
      if (command === 'get_project_conversation') return [];
      if (command === 'deactivate_project') active = false;
      if (command === 'reactivate_project') active = true;
      if (command === 'release_project_role') released = true;
      if (['get_project_lifecycle', 'deactivate_project', 'reactivate_project', 'release_project_role'].includes(command)) {
        return { ...lifecycle, state: active ? 'ACTIVE' : 'INACTIVE' };
      }
      throw new Error(command);
    });
    render(conversation);
    await waitFor(() => expect(screen.getByRole('button', { name: 'Deactivate Project' })).toBeEnabled());
    fireEvent.click(screen.getByRole('button', { name: 'Deactivate Project' }));
    expect(await screen.findByText(/Project inactive/)).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Send' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Refresh history' })).toBeEnabled();
    fireEvent.click(screen.getByText('Roles and assignments'));
    fireEvent.click(screen.getByRole('button', { name: 'Release Codex' }));
    await screen.findByText('Codex: Unoccupied');
    expect(call).toHaveBeenCalledWith('release_project_role', { assignmentUid: 'fixture-assignment' });
    fireEvent.click(screen.getByRole('button', { name: 'Reactivate Project' }));
    expect(await screen.findByRole('button', { name: 'Send' })).toBeVisible();
  } finally {
    confirm.mockRestore();
  }
});
