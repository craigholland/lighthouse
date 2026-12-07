import { invoke, isTauri } from '@tauri-apps/api/core';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Placeholder } from './Placeholder';

type Snapshot = {
  machine_name: string | null;
  agents: { uid: string; name: string }[];
  runtimes: { uid: string; name: string; lifecycle: string; has_credential: boolean }[];
};
type Saved = {
  runtime_uid: string;
  credential_uid: string;
  filename: string;
  outcome: 'saved_awaiting_authentication';
};

export function AgentRegistry() {
  if (!isTauri()) return <Placeholder kind="agents" />;
  return <NativeRegistry />;
}

function NativeRegistry() {
  const [registry, setRegistry] = useState<Snapshot>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const active = useRef(false);
  useEffect(() => {
    let disposed = false;
    invoke<Snapshot>('registry_snapshot')
      .then(snapshot => { if (!disposed) setRegistry(snapshot); })
      .catch(() => { if (!disposed) setError('Native registry unavailable. Check your local enrollment configuration.'); });
    return () => { disposed = true; };
  }, []);

  async function run<T>(operation: () => Promise<T>, accept: (value: T) => void, mutation = false) {
    if (active.current) return;
    active.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      accept(await operation());
    } catch (cause) {
      setError(typeof cause === 'string' ? cause : 'Native enrollment request failed.');
      if (mutation) setNeedsRefresh(true);
    } finally {
      setBusy(false);
      active.current = false;
    }
  }

  const refresh = () => run(() => invoke<Snapshot>('registry_snapshot'), snapshot => {
    setRegistry(snapshot);
    setNeedsRefresh(false);
  });
  function submit(event: FormEvent<HTMLFormElement>, command: string, keys: string[]) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const body = Object.fromEntries(keys.map(key => [key, String(fields.get(key) ?? '')]));
    void run(() => invoke<Snapshot>(command, body), setRegistry, true);
  }

  function save(runtime: Snapshot['runtimes'][number]) {
    if (runtime.has_credential && !window.confirm('Replace the current Runtime key? The previous key will be revoked.')) return;
    void run(
      async () => {
        const saved = await invoke<Saved>('enroll_runtime_credential', { runtimeUid: runtime.uid });
        setNotice(`Saved ${saved.filename}. Provision it manually. Awaiting authentication.`);
        return invoke<Snapshot>('registry_snapshot');
      },
      setRegistry,
      true,
    );
  }

  function changeRuntime(command: string, runtimeUid: string, confirmation?: string) {
    if (confirmation && !window.confirm(confirmation)) return;
    void run(() => invoke<Snapshot>(command, { runtimeUid }), setRegistry, true);
  }

  return <section className="detail-card space-y-4" aria-label="Agent enrollment">
    <h1>Agent Registry</h1>
    <p>Register local identities and save keys for manual provisioning. A saved key does not prove a Runtime authenticated.</p>
    <button type="button" onClick={() => void refresh()} disabled={busy}>Refresh registry</button>
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {needsRefresh && <p>Refresh stored state before making another change.</p>}
    {registry && <fieldset className="space-y-4" disabled={busy || needsRefresh}>
      {!registry.machine_name
        ? <form onSubmit={event => submit(event, 'initialize_local_installation', ['machineName'])}>
          <label>Local Machine name <input name="machineName" required /></label>
          <button type="submit">Register Machine and Node</button>
        </form>
        : <p>Local Machine: {registry.machine_name}</p>}
      <form onSubmit={event => submit(event, 'register_registry_agent', ['name', 'description'])}>
        <label>Agent name <input name="name" required /></label>
        <label>Description <input name="description" /></label>
        <button type="submit">Register Agent</button>
      </form>
      {registry.machine_name && registry.agents.length > 0 &&
        <form onSubmit={event => submit(event, 'register_registry_runtime', ['agentUid', 'name', 'integrationKey'])}>
          <label>Agent <select name="agentUid" required>{registry.agents.map(agent =>
            <option key={agent.uid} value={agent.uid}>{agent.name}</option>)}</select></label>
          <label>Runtime name <input name="name" required /></label>
          <label>Integration <select name="integrationKey">
            <option value="codex">Codex</option><option value="dot">Dot</option>
            <option value="claude-code">Claude Code</option>
          </select></label>
          <button type="submit">Register Runtime</button>
        </form>}
      {registry.runtimes.length > 0 && <ul>{registry.runtimes.map(runtime =>
        <li key={runtime.uid} className="my-2">
          <span>{runtime.name} ({runtime.lifecycle}) · {runtime.has_credential ? 'Awaiting authentication' : 'No key issued'}</span>{' '}
          <button type="button" onClick={() => save(runtime)} disabled={runtime.lifecycle === 'RETIRED'}>
            {runtime.has_credential ? 'Replace and save key' : 'Issue and save key'}
          </button>{' '}
          {runtime.has_credential && runtime.lifecycle !== 'RETIRED' &&
            <button type="button" onClick={() => changeRuntime('revoke_runtime_credential', runtime.uid,
              'Revoke this key? The Runtime will need a new key to authenticate.')}>Revoke key</button>}{' '}
          {runtime.lifecycle === 'ENABLED' &&
            <button type="button" onClick={() => changeRuntime('suspend_runtime', runtime.uid)}>Suspend</button>}
          {runtime.lifecycle === 'SUSPENDED' &&
            <button type="button" onClick={() => changeRuntime('reactivate_runtime', runtime.uid)}>Reactivate Runtime</button>}{' '}
          {(runtime.lifecycle === 'ENABLED' || runtime.lifecycle === 'SUSPENDED') &&
            <button type="button" onClick={() => changeRuntime('retire_runtime', runtime.uid,
              'Retire this Runtime permanently? Its key will be revoked and its role released.')}>Retire Runtime</button>}
        </li>)}</ul>}
    </fieldset>}
  </section>;
}
