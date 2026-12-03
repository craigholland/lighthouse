import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { LocalRequestError } from '../api/localSession';
import { runtimeTrust } from '../api/runtimeTrust';
import { MachineTrustPane } from './MachineTrustPane';
import { RuntimeTrustPane } from './RuntimeTrustPane';
import { CapabilityReadPanel, RuntimePresencePane } from './RuntimePresencePane';
import { useRuntimeEvidence } from './runtimeEvidence';
import { registry, type Association, type Collection, type Identity, type Machine, type Runtime, type Transition } from '../api/registry';

type Request = (signal: AbortSignal) => Promise<unknown>;
type Write = (request: Request) => Promise<boolean>;
type Load<T> = { phase: 'loading' } | { phase: 'error' } | { phase: 'ready'; value: T };

function useRegistryList<T>(key: string, revision: number, read: (signal: AbortSignal) => Promise<T[]>) {
  const [snapshot, setSnapshot] = useState<{ key: string; value: Load<T[]> }>({ key, value: { phase: 'loading' } });
  const request = useRef(read);
  request.current = read;
  const token = key + ':' + revision;
  useEffect(() => {
    const controller = new AbortController();
    request.current(controller.signal).then(value => {
      if (!controller.signal.aborted) setSnapshot({ key: token, value: { phase: 'ready', value } });
    }).catch(() => {
      if (!controller.signal.aborted) setSnapshot({ key: token, value: { phase: 'error' } });
    });
    return () => controller.abort();
  }, [token]);
  return snapshot.key === token ? snapshot.value : { phase: 'loading' } as const;
}

function Inventory<T extends { uid: string; name: string }>({ label, rows, selected, select }: {
  label: string; rows: Load<T[]>; selected: string | null; select: (uid: string) => void;
}) {
  if (rows.phase === 'loading') return <p role="status">Loading {label}.</p>;
  if (rows.phase === 'error') return <p role="status">Unable to load {label}.</p>;
  if (rows.value.length === 0) return <p>No {label} registered.</p>;
  return <ul aria-label={label} className="space-y-1">{rows.value.map(item =>
    <li key={item.uid}><button type="button" className="nav-button" title={item.uid}
      aria-pressed={selected === item.uid} onClick={() => select(item.uid)}>{item.name}</button></li>
  )}</ul>;
}

function Registration({ label, submit, machine = false }: {
  label: string; submit: (body: { name: string; description: string; operating_system: string }) => Promise<boolean>;
  machine?: boolean;
}) {
  const [open, setOpen] = useState(false);
  async function register(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = { name: String(form.get('name')).trim(), description: String(form.get('description')),
      operating_system: String(form.get('operating_system') ?? '') };
    if (body.name && await submit(body)) setOpen(false);
  }
  return open ? <form className="detail-card space-y-2" onSubmit={register} aria-label={'Register ' + label}>
    <label className="block">{label} name <input autoFocus name="name" required maxLength={120} className="registration-label" /></label>
    <label className="block">Description <textarea name="description" maxLength={1000} className="registration-label" /></label>
    {machine && <label className="block">Operating system <input name="operating_system" maxLength={120} className="registration-label" /></label>}
    <button type="submit" className="registration-button">Register {label}</button>{' '}
    <button type="button" onClick={() => setOpen(false)}>Cancel</button>
  </form> : <button type="button" className="registration-button" onClick={() => setOpen(true)}>Add {label}</button>;
}

function Lifecycle({ collection, entry, write, reactivation = true }: {
  collection: Collection; entry: Identity | Runtime; write: Write; reactivation?: boolean;
}) {
  const actions: Transition[] = [];
  if (entry.status === 'active' || entry.status === 'pending_enrollment') actions.push('suspend');
  if (reactivation && (entry.status === 'suspended' || collection === 'agents' && entry.status === 'retired')) actions.push('reactivate');
  if (entry.status !== 'retired') actions.push('retire');
  return <div className="flex flex-wrap gap-3">{actions.map(action =>
    <button key={action} type="button" className="registration-button"
      onClick={() => void write(signal => registry.transition(collection, entry.uid, action, signal))}>
      {action[0].toUpperCase() + action.slice(1)}
    </button>
  )}</div>;
}

function Record({ entry, children }: { entry: Identity | Runtime; children?: ReactNode }) {
  return <article className="detail-card space-y-2">
    <h3 className="text-lg font-semibold">{entry.name}</h3>
    <p>{entry.description || 'No description.'}</p>
    <p>Registry status: {entry.status === 'active' ? 'Registered (active)' : entry.status.replaceAll('_', ' ')}</p>
    <p className="break-all text-xs">UID: {entry.uid}</p>
    {children}
  </article>;
}

function RuntimeDetail({ runtime, agent, machines, revision, write }: {
  runtime: Runtime; agent: Identity; machines: Load<Machine[]>; revision: number; write: Write;
}) {
  const history = useRegistryList(runtime.uid, revision, signal => registry.history(runtime.uid, signal));
  const snapshot = useRuntimeEvidence(runtime.uid, revision, signal => runtimeTrust.authentication(runtime.uid, signal));
  const [destination, setDestination] = useState('');
  const options = machines.phase === 'ready' ? machines.value : [];
  const records: Association[] = history.phase === 'ready' ? history.value : [];
  const current = records.find(row => row.ended_at === null);
  const activeKey = snapshot.phase === 'ready' && snapshot.value.keys.some(row => row.state === 'active');
  const ordinaryMove = !current || snapshot.phase === 'ready' && !activeKey;
  const eligible = options.filter(row => row.status === 'active' && row.uid !== current?.machine_uid);
  const machineName = (uid: string) => options.find(row => row.uid === uid)?.name ?? uid;
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!ordinaryMove || !eligible.some(row => row.uid === destination)) return;
    void write(signal => registry.associate(runtime.uid, destination, current?.uid ?? null, signal))
      .then(done => { if (done) setDestination(''); });
  }
  return <Record entry={runtime}>
    <Lifecycle collection="runtimes" entry={runtime} write={write} reactivation={agent.status === 'active'} />
    <h4 className="font-semibold">Machine association and history</h4>
    {history.phase === 'loading' && <p role="status">Loading associations.</p>}
    {history.phase === 'error' && <p role="status">Unable to load association history.</p>}
    {history.phase === 'ready' && <>
      <p>Current Machine: {current ? machineName(current.machine_uid) : 'Unassociated'}</p>
      {current && <button type="button" className="registration-button"
        onClick={() => void write(signal => registry.close(runtime.uid, current.uid, signal))}>Close association</button>}
      {current && activeKey && <p>Use a key transition to move an enrolled Runtime.</p>}
      {ordinaryMove && agent.status === 'active' && (runtime.status === 'pending_enrollment' || runtime.status === 'active') && eligible.length > 0 &&
        <form onSubmit={submit} className="flex flex-wrap gap-3">
          <label>Available Machine <select className="registration-label" value={destination}
            onChange={event => setDestination(event.target.value)} required>
            <option value="">Choose a Machine</option>
            {eligible.map(row => <option key={row.uid} value={row.uid}>{row.name} ({row.uid})</option>)}
          </select></label>
          <button className="registration-button" type="submit">{current ? 'Reassign Machine' : 'Associate Machine'}</button>
        </form>}
      <ul aria-label="Association history">
        {records.map(row => <li className="break-all" key={row.uid}>{machineName(row.machine_uid)}: {row.started_at}
          {row.ended_at ? ' to ' + row.ended_at + ' (' + row.close_reason?.replaceAll('_', ' ') + ')' : ' (current)'}</li>)}
      </ul>
    </>}
    <RuntimePresencePane uid={runtime.uid} revision={revision} />
    <CapabilityReadPanel subject="runtimes" uid={runtime.uid} revision={revision} />
    <RuntimeTrustPane runtime={runtime} machines={options} records={history.phase === 'ready' ? records : null}
      snapshot={snapshot} activeParent={agent.status === 'active'} revision={revision} write={write} />
  </Record>;
}

function AgentDetail({ agent, machines, revision, write }: {
  agent: Identity; machines: Load<Machine[]>; revision: number; write: Write;
}) {
  const runtimes = useRegistryList(agent.uid, revision, signal => registry.runtimes(agent.uid, signal));
  const [runtimeUid, select] = useState<string | null>(null);
  const runtime = runtimes.phase === 'ready' ? runtimes.value.find(row => row.uid === runtimeUid) : undefined;
  return <div className="space-y-4">
    <Record entry={agent}><Lifecycle collection="agents" entry={agent} write={write} />
      <CapabilityReadPanel key={agent.uid} subject="agents" uid={agent.uid} revision={revision} />
    </Record>
    <h3 className="font-semibold">Runtimes</h3>
    <Inventory label="Runtimes" rows={runtimes} selected={runtimeUid} select={select} />
    {agent.status === 'active' && <Registration label="Runtime" submit={body => write(signal =>
      registry.registerRuntime(agent.uid, { name: body.name, description: body.description }, signal))} />}
    {runtime && <RuntimeDetail key={runtime.uid} runtime={runtime} agent={agent} machines={machines} revision={revision} write={write} />}
  </div>;
}

function MachineDetail({ machine, revision, write }: { machine: Machine; revision: number; write: Write }) {
  const history = useRegistryList(machine.uid, revision, signal => registry.machineHistory(machine.uid, signal));
  return <Record entry={machine}>
    <p>Operating system: {machine.operating_system || 'Not specified'}</p>
    <p>Registered: <time dateTime={machine.registered_at}>{machine.registered_at}</time></p>
    {machine.retired_at && <p>Retired: <time dateTime={machine.retired_at}>{machine.retired_at}</time></p>}
    <Lifecycle collection="machines" entry={machine} write={write} />
    <MachineTrustPane machine={machine} revision={revision} write={write} />
    <h4 className="font-semibold">Associated Runtimes</h4>
    {history.phase === 'loading' && <p role="status">Loading Machine association history.</p>}
    {history.phase === 'error' && <p role="status">Unable to load Machine association history.</p>}
    {history.phase === 'ready' && <>
      {history.value.every(item => item.association.ended_at !== null) && <p>No current Runtime associations.</p>}
      <ul aria-label="Current Runtime associations">
        {history.value.filter(item => item.association.ended_at === null).map(({ association, runtime }) =>
          <li key={association.uid} className="break-all">
            {runtime.name} ({runtime.uid}) · {runtime.status.replaceAll('_', ' ')}
          </li>)}
      </ul>
      <h4 className="font-semibold">Machine association history</h4>
      {history.value.length === 0 && <p>No Machine association history.</p>}
      <ul aria-label="Machine association history">
        {history.value.map(({ association, runtime }) => <li key={association.uid} className="break-all">
          {runtime.name} ({runtime.uid}): {association.started_at}
          {association.ended_at ? ' to ' + association.ended_at + ' (' + association.close_reason?.replaceAll('_', ' ') + ')' : ' (current)'}
        </li>)}
      </ul>
    </>}
  </Record>;
}

export function RegistryView({ panel }: { panel: 'agents' | 'machines' }) {
  const [revision, refresh] = useState(0);
  const agents = useRegistryList('agents', revision, registry.agents);
  const machines = useRegistryList('machines', revision, registry.machines);
  const [agentUid, selectAgent] = useState<string | null>(null);
  const [machineUid, selectMachine] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  async function write(request: Request) {
    if (active.current) return false;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setNotice('');
    try {
      const result = await request(controller.signal);
      if (controller.signal.aborted) return false;
      const publicNotice = result && typeof result === 'object' && 'registryNotice' in result ? result.registryNotice : null;
      setNotice(typeof publicNotice === 'string' ? publicNotice : 'Registry change saved.');
      refresh(value => value + 1);
      return true;
    } catch (error) {
      if (controller.signal.aborted) return false;
      if (error instanceof LocalRequestError && error.code === 'owner_cancelled') {
        setNotice('Owner confirmation canceled.');
      } else {
        setNotice('Change not confirmed. Review the refreshed Registry state before trying again.');
        refresh(value => value + 1);
      }
      return false;
    } finally {
      if (active.current === controller) active.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  const agent = agents.phase === 'ready' ? agents.value.find(row => row.uid === agentUid) : undefined;
  const machine = machines.phase === 'ready' ? machines.value.find(row => row.uid === machineUid) : undefined;
  return <section className="space-y-5" aria-label="Agent Registry">
    <h1 className="text-3xl font-semibold">{panel === 'agents' ? 'Agent Registry' : 'Machines'}</h1>
    <p>Registration does not mean connected, authenticated or operational.</p>
    <fieldset disabled={busy} aria-busy={busy} className="space-y-4">
      <div className="flex gap-4">
        <button type="button" onClick={() => refresh(value => value + 1)}>Refresh Registry</button>
      </div>
      {panel === 'agents' ? <>
        <Inventory label="Agents" rows={agents} selected={agentUid} select={selectAgent} />
        <Registration label="Agent" submit={body => write(signal =>
          registry.register('agents', { name: body.name, description: body.description }, signal))} />
        {agent && <AgentDetail key={agent.uid} agent={agent} machines={machines} revision={revision} write={write} />}
      </> : <>
        <Inventory label="Machines" rows={machines} selected={machineUid} select={selectMachine} />
        <Registration label="Machine" machine submit={body => write(signal => registry.register('machines', body, signal))} />
        {machine && <MachineDetail key={machine.uid} machine={machine} write={write} revision={revision} />}
      </>}
    </fieldset>
    {(busy || notice) && <p role="status">{busy ? 'Waiting for Owner confirmation and Registry result.' : notice}</p>}
  </section>;
}
