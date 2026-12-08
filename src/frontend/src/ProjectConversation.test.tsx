import { invoke } from '@tauri-apps/api/core';
import { StrictMode } from 'react';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { ProjectConversation } from './views/ProjectConversation';
import { ProjectDetails } from './views/ProjectDetails';

vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn(), isTauri: () => true, Channel: class {} }));

const call = vi.mocked(invoke);
const projectUid = 'fixture-project';
const participation = {
  roles: [{ uid: 'fixture-role', name: 'Codex' }],
  assignments: [{ project_role_uid: 'fixture-role', runtime_uid: 'fixture-runtime' }],
};
const lifecycle = { project_uid: projectUid, state: 'ACTIVE' };
const feed = (entries: unknown[] = [], cursor = 'fixture-cursor') => ({
  project_uid: projectUid, entries, next_cursor: cursor, has_more: false,
});
const parked = new Promise(() => {});
const snapshotCalls = () => call.mock.calls.filter(([command]) =>
  !['get_project_changes', 'watch_project_conversation', 'stop_project_conversation_watch'].includes(command));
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

    expect(snapshotCalls()).toHaveLength(5);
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
    if (command === 'get_project_changes') return feed();
    if (command === 'watch_project_conversation') return parked;
    if (command === 'registry_snapshot') return registry;
      if (command === 'get_project_conversation') return [];
      if (command === 'get_project_changes') return feed();
      if (command === 'watch_project_conversation') return parked;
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
    expect(snapshotCalls()).toEqual([
      ['get_project_participation', { projectUid }],
      ['registry_snapshot'],
      ['get_project_conversation', { projectUid, limit: 37 }],
      ['get_project_lifecycle', { projectUid }],
    ]);
  },
);


function preparedMessage(content: string, uid = 'fixture-message') {
  return {
    uid, project_uid: projectUid, sender: { kind: 'OWNER' },
    recipient: { kind: 'PROJECT_ROLE', project_role_uid: 'fixture-role' },
    content, reply_to_uid: null, created_datetime: '2026-12-06T00:00:00Z',
  };
}

it.each([
  { detail: 'Outcome unknown.', outcome_unknown: true },
  { detail: 'Outcome unknown.', outcome_unknown: 'not-a-boolean' },
  { detail: '', outcome_unknown: false },
])('keeps the pending draft after unknown or malformed failure %#', async failure => {
  const prepared = preparedMessage('Keep this exact draft');
  let submissions = 0;
  call.mockImplementation(async command => {
    if (command === 'get_project_participation') return participation;
    if (command === 'get_project_lifecycle') return lifecycle;
    if (command === 'get_project_changes') return feed();
    if (command === 'watch_project_conversation') return parked;
    if (command === 'registry_snapshot') return registry;
    if (command === 'get_project_conversation') return [];
    if (command === 'prepare_project_message') return prepared;
    if (command === 'submit_project_message') {
      if (++submissions === 1) throw failure;
      if (submissions === 2) throw { detail: 'This retry was rejected.', outcome_unknown: false };
      return { message: prepared };
    }
    throw new Error(command);
  });
  render(conversation);
  expect(await screen.findByRole('option', { name: 'Codex' })).toBeVisible();
  await waitFor(() => expect(screen.getByRole('button', { name: 'Refresh history' })).toBeEnabled());
  fireEvent.change(screen.getByLabelText('To'), { target: { value: 'fixture-role' } });
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: prepared.content } });
  fireEvent.click(screen.getByRole('button', { name: 'Send' }));
  expect(await screen.findByRole('alert')).toBeVisible();

  fireEvent.click(screen.getByRole('button', { name: 'Refresh history' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Retry original message' })).toBeEnabled());
  expect(screen.getByLabelText('Message')).toHaveValue(prepared.content);
  expect(submissions).toBe(1);
  fireEvent.click(screen.getByRole('button', { name: 'Retry original message' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('This retry was rejected.');
  // A rejected retry does not settle the original submission.
  fireEvent.click(screen.getByRole('button', { name: 'Retry original message' }));
  await screen.findByRole('button', { name: 'Send' });
  expect(call.mock.calls.filter(([command]) => command === 'prepare_project_message')).toHaveLength(1);
  expect(call.mock.calls.filter(([command]) => command === 'submit_project_message')).toEqual([
    ['submit_project_message', { message: prepared }],
    ['submit_project_message', { message: prepared }],
    ['submit_project_message', { message: prepared }],
  ]);
});

it('unlocks editing and prepares a new Message after a confirmed first rejection', async () => {
  const first = preparedMessage('Original draft');
  const second = preparedMessage('Edited draft', 'second-message');
  call.mockImplementation(async (command, args) => {
    if (command === 'get_project_participation') return participation;
    if (command === 'registry_snapshot') return registry;
    if (command === 'get_project_conversation') return [];
    if (command === 'get_project_lifecycle') return lifecycle;
    if (command === 'get_project_changes') return feed();
    if (command === 'watch_project_conversation') return parked;
    if (command === 'prepare_project_message') {
      return (args as { draft: { content: string } }).draft.content === first.content ? first : second;
    }
    if (command === 'submit_project_message') {
      const { message } = args as { message: typeof first };
      if (message.uid === first.uid) throw { detail: 'Message UID conflict.', outcome_unknown: false };
      return { message };
    }
    throw new Error(command);
  });
  render(conversation);
  await waitFor(() => expect(screen.getByRole('button', { name: 'Refresh history' })).toBeEnabled());
  fireEvent.change(screen.getByLabelText('To'), { target: { value: 'fixture-role' } });
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: first.content } });
  fireEvent.click(screen.getByRole('button', { name: 'Send' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Message UID conflict.');
  expect(screen.getByLabelText('Message')).toHaveValue(first.content);
  expect(screen.getByLabelText('Message')).not.toHaveAttribute('readonly');
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: second.content } });
  fireEvent.click(screen.getByRole('button', { name: 'Send' }));
  await waitFor(() => expect(screen.getByLabelText('Message')).toHaveValue(''));
  expect(call.mock.calls.filter(([command]) => command === 'prepare_project_message')).toHaveLength(2);
  expect(call.mock.calls.filter(([command]) => command === 'submit_project_message')).toEqual([
    ['submit_project_message', { message: first }],
    ['submit_project_message', { message: second }],
  ]);
});

it('applies the original retained UID retry update before rearming its cursor', async () => {
  const envelope = {
    accepted_datetime: '2026-12-07T00:00:00Z', status: 'PENDING',
    message: { uid: 'retained-message', sender: { kind: 'OWNER' },
      recipient: { kind: 'PROJECT_ROLE', project_role_uid: 'fixture-role' }, content: 'Existing message' },
  };
  const entry = (requested: boolean) => ({
    envelope, diagnostic: '', attempts: [{ correlation_uid: 'original-correlation',
      outcome: 'UNCERTAIN', offer_count: 3, retry_requested: requested, retry_after_datetime: null }],
  });
  const first = deferred();
  let deliver: ((page: ReturnType<typeof feed>) => void) | undefined;
  let appliedBeforeRearm = false;
  call.mockImplementation(async (command, args) => {
    if (command === 'get_project_participation') return participation;
    if (command === 'get_project_lifecycle') return lifecycle;
    if (command === 'registry_snapshot') return registry;
    if (command === 'get_project_conversation') return [entry(false)];
    if (command === 'get_project_changes') return feed([entry(false)]);
    if (command === 'watch_project_conversation') {
      const watchArgs = args as { cursor: string; onChanges: { onmessage: typeof deliver } };
      if (watchArgs.cursor === 'fixture-cursor') {
        deliver = watchArgs.onChanges.onmessage;
        return first.promise;
      }
      appliedBeforeRearm = Boolean(screen.queryByText('Owner retry requested.'));
      return parked;
    }
    if (command === 'stop_project_conversation_watch') return;
    if (command === 'request_project_message_retry') return envelope;
    throw new Error(command);
  });
  const view = render(conversation);
  await waitFor(() => expect(deliver).toBeTypeOf('function'));
  fireEvent.click(screen.getByText('Message details'));
  fireEvent.click(screen.getByRole('button', { name: 'Request delivery retry' }));
  await waitFor(() => expect(call).toHaveBeenCalledWith('request_project_message_retry', { messageUid: 'retained-message' }));

  // A native completion alone cannot move the applied cursor.
  await act(async () => { first.resolve(undefined); });
  expect(call.mock.calls.filter(([command]) => command === 'watch_project_conversation')).toHaveLength(1);
  await act(async () => { deliver?.(feed([entry(true)], 'advanced-cursor')); });
  expect(screen.getByText('Owner retry requested.')).toBeVisible();
  expect(appliedBeforeRearm).toBe(true);
  expect(screen.getAllByText('Existing message')).toHaveLength(1);
  expect(call).toHaveBeenCalledWith('watch_project_conversation', expect.objectContaining({ cursor: 'advanced-cursor' }));
  expect(call.mock.calls.some(([command]) => command === 'prepare_project_message'
    || command === 'submit_project_message')).toBe(false);
  view.unmount();
  expect(call).toHaveBeenCalledWith('stop_project_conversation_watch');
});

it.each([
  ['2026-12-07T00:00:00Z', '2026-12-07T00:00:00.100Z', 'z', 'a'],
  ['2026-12-07T00:00:00.123Z', '2026-12-07T00:00:00.123001Z', 'z', 'a'],
  ['2026-12-07T00:00:00.123001Z', '2026-12-07T00:00:00.123001Z', 'a', 'z'],
])('trims live history by full timestamp precision, then UID %#', async (earlier, later, firstUid, secondUid) => {
  const entry = (accepted_datetime: string, uid: string, content: string) => ({
    attempts: [], envelope: {
      accepted_datetime, status: 'READ',
      message: preparedMessage(content, uid),
    },
  });
  const rows = [entry(later, secondUid, 'Keep this row'), entry(earlier, firstUid, 'Drop this row')];
  call.mockImplementation(async (command, args) => {
    if (command === 'get_project_participation') return participation;
    if (command === 'registry_snapshot') return registry;
    if (command === 'get_project_conversation') return [];
    if (command === 'get_project_lifecycle') return lifecycle;
    if (command === 'get_project_changes') return feed((args as { limit: number }).limit === 1 ? rows : []);
    if (command === 'watch_project_conversation') return parked;
    if (command === 'stop_project_conversation_watch') return;
    throw new Error(command);
  });
  render(conversation);
  await waitFor(() => expect(screen.getByRole('button', { name: 'Refresh history' })).toBeEnabled());
  fireEvent.change(screen.getByLabelText('History limit'), { target: { value: '1' } });
  fireEvent.click(screen.getByRole('button', { name: 'Refresh history' }));
  expect(await screen.findByText('Keep this row')).toBeVisible();
  expect(screen.queryByText('Drop this row')).not.toBeInTheDocument();
});

it('reconciles the Project header on Refresh after a committed deactivation loses its response', async () => {
  const notifyWorkspace = vi.fn();
  let state = 'ACTIVE';
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  try {
    call.mockImplementation(async command => {
      if (command === 'get_project') return {
        uid: projectUid, repo_account_uid: 'account', github_repository_id: '9007199254740993',
        github_repository: 'fixture/example', name: 'Fixture', description: '', state: 'ACTIVE',
      };
      if (command === 'get_project_participation') return participation;
      if (command === 'registry_snapshot') return registry;
      if (command === 'get_project_conversation') {
        if (state === 'INACTIVE') throw { detail: 'History unavailable.' };
        return [];
      }
      if (command === 'get_project_lifecycle') return { ...lifecycle, state };
      if (command === 'get_project_changes') return feed();
      if (command === 'watch_project_conversation') return parked;
      if (command === 'stop_project_conversation_watch') return;
      if (command === 'deactivate_project') {
        state = 'INACTIVE';
        throw { detail: 'Outcome unknown.', outcome_unknown: true };
      }
      throw new Error(command);
    });
    render(<StrictMode><ProjectDetails uid={projectUid} onLifecycleChange={notifyWorkspace} /></StrictMode>);
    await waitFor(() => expect(screen.getByRole('button', { name: 'Deactivate Project' })).toBeEnabled());
    expect(screen.getByText(/Project information.*Active$/)).toBeVisible();
    expect(notifyWorkspace).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Deactivate Project' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Outcome unknown.');
    expect(screen.getByText(/Project information.*Active$/)).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Send' })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Refresh history' }));
    expect(await screen.findByText(/Project information.*Inactive$/)).toBeVisible();
    expect(screen.getByRole('alert')).toHaveTextContent('History unavailable.');
    expect(screen.getByRole('button', { name: 'Reactivate Project' })).toBeEnabled();
    expect(screen.queryByRole('button', { name: 'Send' })).not.toBeInTheDocument();
    expect(notifyWorkspace).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: 'Refresh history' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Reactivate Project' })).toBeEnabled());
    expect(notifyWorkspace).toHaveBeenCalledTimes(1);
    expect(call.mock.calls.filter(([command]) => command === 'deactivate_project')).toHaveLength(1);
  } finally {
    confirm.mockRestore();
  }
});

it('labels retained delivery diagnostics as historical only after delivery or READ', async () => {
  const diagnostic = 'Awaiting recipient evidence';
  const statuses = ['PENDING', 'DELIVERED', 'READ'] as const;
  const rows = statuses.map((status, index) => ({
    attempts: [], diagnostic, envelope: {
      accepted_datetime: '2026-12-07T00:00:00Z', status,
      message: preparedMessage('Fixture ' + status, String(index)),
    },
  }));
  call.mockImplementation(async command => {
    if (command === 'get_project_participation') return participation;
    if (command === 'registry_snapshot') return registry;
    if (command === 'get_project_conversation') return rows;
    if (command === 'get_project_lifecycle') return lifecycle;
    if (command === 'get_project_changes') return feed(rows);
    if (command === 'watch_project_conversation') return parked;
    if (command === 'stop_project_conversation_watch') return;
    throw new Error(command);
  });
  render(conversation);
  for (const status of statuses) {
    const row = (await screen.findByText('Fixture ' + status)).closest('li')!;
    fireEvent.click(within(row).getByText('Message details'));
    expect(within(row).getByText(new RegExp(' · ' + status + '$'))).toBeVisible();
    expect(within(row).getByText(status === 'PENDING' ? diagnostic :
      'Historical delivery diagnostic: ' + diagnostic)).toBeVisible();
  }
  expect(rows.every(row => row.diagnostic === diagnostic)).toBe(true);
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
      if (command === 'get_project_changes') return feed();
      if (command === 'watch_project_conversation') return parked;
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
