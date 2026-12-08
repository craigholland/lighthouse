import { Channel, invoke } from '@tauri-apps/api/core';
import { flushSync } from 'react-dom';
import { useEffect, useEffectEvent, useRef, useState, type FormEvent } from 'react';
import {
  assignProjectRole, createProjectRole, deactivateProject, getProjectConversation, getProjectLifecycle, getProjectParticipation,
  getProjectChanges, reactivateProject, releaseProjectRole, replaceProjectRole,
  stopProjectConversationWatch, watchProjectConversation,
  markProjectMessageRead, prepareProjectMessage, requestProjectMessageRetry, submitProjectMessage,
  type CommunicationFailure, type ConversationChanges, type Message, type OwnerJournalEntry, type Participant, type ParticipationView, type ProjectLifecycle,
} from '../api/communications';

type RuntimeOption = { uid: string; name: string; lifecycle: string };
const permissions = ['message.send', 'message.read', 'message.acknowledge'];
// Keep the original value available across project navigation in this window; no persistent client datastore.
const pending = new Map<string, Message>();

function confirmedRejection(error: unknown): error is CommunicationFailure {
  return !!error && typeof error === 'object' && 'detail' in error &&
    typeof error.detail === 'string' && error.detail.trim() !== '' &&
    'outcome_unknown' in error && error.outcome_unknown === false;
}

function errorDetail(error: unknown): string {
  if (error && typeof error === 'object' && 'detail' in error && typeof error.detail === 'string' && error.detail.trim() !== '') {
    return (error as CommunicationFailure).detail;
  }
  return 'Communication unavailable. Verify the disposable native Backend and Node.';
}

// Native IPC emits UTC with 0, 3, 6 or 9 fractional digits. Pad without Date.parse,
// which would discard precision below milliseconds before the UUID tiebreaker.
function acceptedOrderKey(timestamp: string): string {
  const [seconds, fraction = ''] = timestamp.slice(0, -1).split('.');
  return seconds + '.' + fraction.padEnd(9, '0');
}

export function ProjectConversation({ projectUid, onLifecycleChange }: { projectUid: string; onLifecycleChange?: (state: 'ACTIVE' | 'INACTIVE') => void }) {
  const [roles, setRoles] = useState<ParticipationView>();
  const [runtimeOptions, setRuntimeOptions] = useState<RuntimeOption[]>([]);
  const [lifecycle, setLifecycle] = useState<ProjectLifecycle>();
  const [history, setHistory] = useState<OwnerJournalEntry[]>([]);
  const [limit, setLimit] = useState(50);
  const [prepared, setPrepared] = useState(() => pending.get(projectUid));
  const [content, setContent] = useState(prepared?.content ?? '');
  const [recipient, setRecipient] = useState(prepared?.recipient.kind === 'PROJECT_ROLE' ? prepared.recipient.project_role_uid : '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const active = useRef(false);

  const [requestedLimit, requestLoad] = useState({ limit: 50 });
  const [loading, setLoading] = useState(true);
  const [feedNotice, setFeedNotice] = useState('');
  const reportLifecycleReadback = useEffectEvent((next: ProjectLifecycle) => onLifecycleChange?.(next.state));

  useEffect(() => {
    let current = true;
    let firstError = '';
    let watching = false;
    setLoading(true);
    setError('');
    setLifecycle(undefined);
    setFeedNotice('');

    async function read<T>(request: () => Promise<T>, apply: (value: T) => void) {
      if (!current) return;
      try {
        const value = await request();
        if (current) apply(value);
      } catch (cause) {
        if (current) firstError ||= errorDetail(cause);
      }
    }

    async function load() {
      await read(() => getProjectParticipation(projectUid), setRoles);
      await read(() => invoke<{ runtimes: RuntimeOption[] }>('registry_snapshot'), registry => {
        setRuntimeOptions(registry.runtimes);
      });
      await read(() => getProjectConversation(projectUid, requestedLimit.limit), setHistory);
      await read(() => getProjectLifecycle(projectUid), next => {
        setLifecycle(next);
        reportLifecycleReadback(next);
      });
      if (current) {
        setError(firstError);
        setLoading(false);
        void watch();
      }
    }

    function apply(page: ConversationChanges, prior: OwnerJournalEntry[]) {
      const byUid = new Map(prior.map(entry => [entry.envelope.message.uid, entry]));
      for (const entry of page.entries) byUid.set(entry.envelope.message.uid, entry);
      return Array.from(byUid.values()).sort((a, b) => {
        const left = acceptedOrderKey(a.envelope.accepted_datetime);
        const right = acceptedOrderKey(b.envelope.accepted_datetime);
        return left < right ? -1 : left > right ? 1 : a.envelope.message.uid.localeCompare(b.envelope.message.uid);
      }).slice(-requestedLimit.limit);
    }

    async function watch() {
      let cursor = '';
      let displayed: OwnerJournalEntry[] = [];
      let replaying = true;
      while (current) {
        try {
          let page: ConversationChanges;
          if (replaying) {
            page = await getProjectChanges(projectUid, cursor, requestedLimit.limit);
          } else {
            const channel = new Channel<ConversationChanges>();
            const received = new Promise<ConversationChanges>(resolve => { channel.onmessage = resolve; });
            watching = true;
            try {
              [page] = await Promise.all([received, watchProjectConversation(projectUid, cursor, channel)]);
            } finally {
              watching = false;
            }
          }
          if (!current) return;
          if (page.project_uid !== projectUid) throw new Error('Unexpected Project replay page');
          displayed = apply(page, displayed);
          if (!replaying || !page.has_more) {
            replaying = false;
            flushSync(() => {
              setHistory(displayed);
              setFeedNotice('');
            });
          }
          // Replay batches accumulate in the bounded projection; watched pages
          // are committed to the selected view before arming the next invocation.
          cursor = page.next_cursor;
        } catch (cause) {
          if (!current) return;
          if (errorDetail(cause).startsWith('Conversation view changed')) {
            cursor = '';
            displayed = [];
            replaying = true;
          }
          setFeedNotice('Live history interrupted. Reconnecting from the last applied changes.');
          await new Promise(resolve => setTimeout(resolve, 1000));
        }
      }
    }

    void load();
    return () => {
      current = false;
      if (watching) void stopProjectConversationWatch().catch(() => {});
    };
  }, [projectUid, requestedLimit]);

  async function run(action: () => Promise<void>) {
    if (active.current) return;
    active.current = true;
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (cause) {
      setError(errorDetail(cause));
    } finally {
      active.current = false;
      setBusy(false);
    }
  }

  function createRole(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    void run(async () => {
      await createProjectRole({
        project_uid: projectUid, name: String(data.get('role_name') ?? '').trim(),
        description: '', responsibilities: [], permissions: data.getAll('permission').map(String),
      });
      form.reset();
      setRoles(await getProjectParticipation(projectUid));
    });
  }

  function assign(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void run(async () => {
      await assignProjectRole(String(data.get('role_uid')), String(data.get('runtime_uid')));
      setRoles(await getProjectParticipation(projectUid));
    });
  }

  const projectActive = lifecycle?.state === 'ACTIVE';
  const candidates = runtimeOptions.filter(runtime => runtime.lifecycle === 'ENABLED' &&
    !roles?.assignments.some(assignment => assignment.runtime_uid === runtime.uid));

  function changeProjectState() {
    if (!lifecycle) return;
    if (projectActive && !window.confirm('Deactivate this Project? New work will pause; its history and assignments stay.')) return;
    void run(async () => {
      setLifecycle(undefined);
      const next = await (projectActive ? deactivateProject(projectUid) : reactivateProject(projectUid));
      setLifecycle(next);
      onLifecycleChange?.(next.state);
    });
  }

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(async () => {
      const retained = pending.get(projectUid);
      const message = retained ?? await prepareProjectMessage({
        project_uid: projectUid, recipient: { kind: 'PROJECT_ROLE', project_role_uid: recipient },
        content, reply_to_uid: null,
      });
      pending.set(projectUid, message);
      setPrepared(message);
      try {
        const receipt = await submitProjectMessage(message);
        if (receipt?.message?.uid !== message.uid) {
          throw new Error('Submission not confirmed. Refresh history or retry the original Message.');
        }
      } catch (cause) {
        // A rejection of a retry cannot rule out acceptance of the earlier attempt.
        if (!retained && confirmedRejection(cause)) {
          pending.delete(projectUid);
          setPrepared(undefined);
        }
        throw cause;
      }
      pending.delete(projectUid);
      setPrepared(undefined);
      setContent('');

    });
  }

  function name(participant: Participant) {
    if (participant.kind === 'OWNER') return 'Owner';
    return roles?.roles.find(role => role.uid === participant.project_role_uid)?.name ?? 'Project role';
  }

  return <section className="detail-card mt-5 space-y-4" aria-label="Project conversation">
    <h2>Project conversation</h2>
    {lifecycle && <div>
      <p>{projectActive ? 'Project active.' : 'Project inactive. New work is paused; history and assignments are retained.'}</p>
      <button type="button" disabled={busy || loading} onClick={changeProjectState}>
        {projectActive ? 'Deactivate Project' : 'Reactivate Project'}
      </button>
    </div>}
    {error && <p role="alert">{error}</p>}
    {feedNotice && <p role="status">{feedNotice}</p>}
    <label>History limit <input type="number" min={1} max={100} value={limit} onChange={event => setLimit(Number(event.target.value))} /></label>
    <button type="button" disabled={busy || loading || !Number.isInteger(limit) || limit < 1 || limit > 100}
      onClick={() => { setLoading(true); requestLoad({ limit }); }}>Refresh history</button>
    <ul className="space-y-3">
      {history.map(({ envelope, attempts, submission, diagnostic }) => <li key={envelope.message.uid}>
        <p>{name(envelope.message.sender)} → {name(envelope.message.recipient)} · {envelope.status}</p>
        <p className="whitespace-pre-wrap break-words">{envelope.message.content}</p>
        <details>
          <summary>Message details</summary>
          <p className="break-all">{envelope.message.uid}{envelope.message.reply_to_uid && ' · Reply to ' + envelope.message.reply_to_uid}</p>
          {diagnostic && <p>{envelope.status !== 'PENDING' && 'Historical delivery diagnostic: '}{diagnostic}</p>}
          {submission && <p className="break-all">Submitted by Runtime {submission.runtime_uid}; Role Assignment {submission.role_assignment_uid}</p>}
          {attempts.map(attempt => <p className="break-all" key={attempt.correlation_uid}>
            Attempt {attempt.correlation_uid} · Runtime {attempt.runtime_uid} · Assignment {attempt.role_assignment_uid}
          </p>)}
          {envelope.status === 'PENDING' && attempts.length > 0 && (() => {
            const last = attempts[attempts.length - 1];
            const outcome = last.outcome === 'PERMANENT_FAILURE' ? 'Permanent handoff failure'
              : last.outcome === 'NOT_ACCEPTED' ? 'Recipient did not accept' : 'Recipient acceptance unconfirmed';
            return <>
              <p>{outcome}. Offers: {last.offer_count}.
                {last.outcome !== 'PERMANENT_FAILURE' && last.retry_after_datetime &&
                  <> Retry not before <time dateTime={last.retry_after_datetime}>{last.retry_after_datetime}</time>.</>}
              </p>
              {last.retry_requested ? <p>Owner retry requested.</p> : last.outcome !== 'PERMANENT_FAILURE' && projectActive &&
                <button type="button" disabled={busy || loading} onClick={() => void run(async () => {
                  await requestProjectMessageRetry(envelope.message.uid);

                })}>Request delivery retry</button>}
            </>;
          })()}
        </details>
        {envelope.message.recipient.kind === 'OWNER' && envelope.status !== 'READ' &&
          <button type="button" disabled={busy || loading} onClick={() => void run(async () => {
            await markProjectMessageRead(envelope.message.uid);
          })}>Mark read</button>}
      </li>)}
    </ul>
    {roles && <fieldset className="space-y-3" disabled={busy || loading}>
      {projectActive && <form onSubmit={send} className="space-y-2">
        <label>To <select value={recipient} onChange={event => setRecipient(event.target.value)} disabled={!!prepared} required>
          <option value="">Select role</option>
          {roles.roles.map(role => <option key={role.uid} value={role.uid}>{role.name}</option>)}
        </select></label>
        <label>Message <textarea value={content} onChange={event => setContent(event.target.value)} readOnly={!!prepared} required /></label>
        {prepared && <p role="status">Submission not confirmed. Refresh history or retry this exact Message.</p>}
        <button type="submit" disabled={!recipient || !content}>{prepared ? 'Retry original message' : 'Send'}</button>
      </form>}
      <details>
        <summary>Roles and assignments</summary>
        <ul>{roles.roles.map(role => {
          const assignment = roles.assignments.find(item => item.project_role_uid === role.uid);
          const label = runtimeOptions.find(runtime => runtime.uid === assignment?.runtime_uid)?.name;
          return <li key={role.uid}>
            <span>{role.name}: {label ?? (assignment ? 'Assigned' : 'Unoccupied')}</span>{' '}
            {assignment && lifecycle && <button type="button" onClick={() => void run(async () => {
              await releaseProjectRole(assignment.uid);
              setRoles(await getProjectParticipation(projectUid));
            })}>Release {role.name}</button>}
            {assignment && projectActive && candidates.length > 0 && <form onSubmit={event => {
              event.preventDefault();
              const data = new FormData(event.currentTarget);
              void run(async () => {
                await replaceProjectRole(role.uid, String(data.get('replacement_uid')), assignment.uid);
                setRoles(await getProjectParticipation(projectUid));
              });
            }}>
              <label>Replacement for {role.name} <select name="replacement_uid" required>
                <option value="">Select a free Runtime</option>
                {candidates.map(runtime => <option key={runtime.uid} value={runtime.uid}>{runtime.name}</option>)}
              </select></label>
              <button type="submit">Replace {role.name}</button>
            </form>}
          </li>;
        })}</ul>
        {projectActive && <>
        <form onSubmit={createRole} className="space-y-2">
          <label>Role name <input name="role_name" required /></label>
          {permissions.map(permission => <label key={permission}><input type="checkbox" name="permission" value={permission} /> {permission}</label>)}
          <button type="submit">Create role</button>
        </form>
        <form onSubmit={assign} className="space-y-2">
          <label>Role <select name="role_uid" required>
            <option value="">Select unoccupied role</option>
            {roles.roles.filter(role => !roles.assignments.some(assignment => assignment.project_role_uid === role.uid))
              .map(role => <option key={role.uid} value={role.uid}>{role.name}</option>)}
          </select></label>
          <label>Runtime <select name="runtime_uid" required>
            <option value="">Select enabled Runtime</option>
            {candidates
              .map(runtime => <option key={runtime.uid} value={runtime.uid}>{runtime.name}</option>)}
          </select></label>
          <button type="submit">Assign role</button>
        </form>
        </>}
      </details>
    </fieldset>}
  </section>;
}
