import { useState, type FormEvent } from 'react';
import {
  runtimeTrust, type RuntimeEvidence, type TransitionPlan,
} from '../api/runtimeTrust';
import type { Association, Machine, Runtime } from '../api/registry';
import { elapsed, useRuntimeEvidence, type RegistryWrite } from './runtimeEvidence';

type Intent = 'initial' | TransitionPlan['kind'];

export function RuntimeCredentialForm({ runtime, records, machines, evidence, revision, write }: {
  runtime: Runtime; records: Association[]; machines: Machine[]; evidence: RuntimeEvidence; revision: number;
  write: RegistryWrite;
}) {
  const current = records.find(row => row.ended_at === null);
  const activeKey = evidence.keys.find(row => row.state === 'active');
  const [intent, setIntent] = useState<Intent | ''>('');
  const [machineChoice, setMachineChoice] = useState('');
  const [certificate, setCertificate] = useState('');
  const [keyChoice, setKeyChoice] = useState('');
  const [intervalChoice, setIntervalChoice] = useState('');
  const [reason, setReason] = useState('');
  const forced = intent === 'force_migrate';
  const sourceInterval = forced ? records.find(row => row.uid === intervalChoice) : current;
  const sourceKey = forced ? evidence.keys.find(row => row.uid === keyChoice) : activeKey;
  const fixedMachine = intent === 'initial' || intent === 'rotate' ? current?.machine_uid : undefined;
  const candidates = machines.filter(row => row.status === 'active' &&
    (fixedMachine ? row.uid === fixedMachine : row.uid !== sourceInterval?.machine_uid));
  const selected = candidates.find(row => row.uid === machineChoice);
  const certs = useRuntimeEvidence(selected?.uid ?? null, revision,
    signal => runtimeTrust.certificates(selected!.uid, signal));
  const leaves = certs.phase === 'ready' ? certs.value.filter(row => row.state === 'active' &&
    elapsed(row.not_before) && !elapsed(row.not_after)) : [];
  const leaf = leaves.find(row => row.uid === certificate);
  const initial = intent === 'initial';
  const pending = evidence.transitions.some(row => (row.state === 'prepared' || row.state === 'proven') && !elapsed(row.expires_at));
  const initialPending = evidence.authorizations.some(row => row.purpose === 'initial' && !row.revoked_at &&
    !elapsed(row.expires_at) && (!row.consumed_at || evidence.operations.some(operation =>
      operation.authorization_uid === row.uid && operation.outcome === null)));
  const availableKinds: Intent[] = [];
  if (!pending && !initialPending) {
    if (runtime.status === 'pending_enrollment' && current && !activeKey) availableKinds.push('initial');
    if (runtime.status === 'active' && current && activeKey) availableKinds.push('rotate', 'migrate');
    if (runtime.status === 'active' || runtime.status === 'pending_enrollment') availableKinds.push('force_migrate');
  }
  const sourcesReady = !forced || (activeKey ? keyChoice === activeKey.uid : keyChoice === 'none' || sourceKey?.state === 'revoked') &&
    (current ? intervalChoice === current.uid : intervalChoice === 'none' || !!sourceInterval?.ended_at);
  const ready = !!intent && availableKinds.includes(intent) && !!selected && !!leaf && sourcesReady &&
    (initial ? !!current : !!reason.trim());

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!ready || !intent || !selected || !leaf || selected.uid !== leaf.machine_uid) return;
    const target = { machine_uid: selected.uid, machine_certificate_uid: leaf.uid };
    if (intent === 'initial' && !current) return;
    const saved = await write(async signal => {
      const receipt = intent === 'initial'
        ? await runtimeTrust.issue(runtime.uid, { ...target, association_uid: current!.uid }, signal)
        : await runtimeTrust.prepare(runtime.uid, {
          ...target, kind: intent, source_key_uid: sourceKey?.uid ?? null,
          source_key_state: sourceKey?.state === 'active' || sourceKey?.state === 'revoked' ? sourceKey.state : null,
          source_association_uid: sourceInterval?.uid ?? null,
          source_association_open: sourceInterval ? sourceInterval.ended_at === null : null, reason: reason.trim(),
        }, signal);
      const clipboard = receipt.clipboard_status === 'copied'
        ? 'Copied in the native window.' : 'Not copied. It cannot be retrieved; revoke and reissue if needed.';
      return { registryNotice: 'Authorization ' + receipt.uid + ' expires at ' + receipt.expires_at + '. ' + clipboard };
    });
    if (saved) {
      setIntent(''); setMachineChoice(''); setCertificate(''); setKeyChoice(''); setIntervalChoice(''); setReason('');
    }
  }
  if (availableKinds.length === 0) return null;
  const labels: Record<Intent,string> = { initial: 'Initial enrollment', rotate: 'Rotate key on current Machine',
    migrate: 'Migrate to another Machine', force_migrate: 'Force migration with explicit source evidence' };

  return <form aria-label="Runtime credential and transition" onSubmit={submit} className="space-y-2">
    <label className="block">Runtime credential action
      <select className="registration-label" value={intent} onChange={event => {
        setIntent(event.target.value as Intent | ''); setMachineChoice(''); setCertificate('');
        setKeyChoice(''); setIntervalChoice(''); setReason('');
      }}>
        <option value="">Choose an action</option>
        {availableKinds.map(kind => <option key={kind} value={kind}>{labels[kind]}</option>)}
      </select>
    </label>
    {forced && <>
      <p>Forced migration does not stop an old physical process. It retires prior Lighthouse authority when the new proof is activated.</p>
      <label className="block">Expected source key
        <select className="registration-label" value={keyChoice} onChange={event => setKeyChoice(event.target.value)} required>
          <option value="">Choose the observed source key state</option>
          {!activeKey && <option value="none">No current key</option>}
          {(activeKey ? [activeKey] : evidence.keys.filter(row => row.state === 'revoked')).map(row =>
            <option key={row.uid} value={row.uid}>{row.state}: {row.uid}</option>)}
        </select>
      </label>
      <label className="block">Expected source association
        <select className="registration-label" value={intervalChoice} onChange={event => {
          setIntervalChoice(event.target.value); setMachineChoice(''); setCertificate('');
        }} required>
          <option value="">Choose the observed association state</option>
          {!current && <option value="none">No current association</option>}
          {(current ? [current] : records.filter(row => !!row.ended_at)).map(row =>
            <option key={row.uid} value={row.uid}>{row.ended_at ? 'Closed' : 'Current'}: {row.uid}</option>)}
        </select>
      </label>
    </>}
    {intent && <>
      <label className="block">Destination Machine
        <select className="registration-label" value={machineChoice} onChange={event => {
          setMachineChoice(event.target.value); setCertificate('');
        }} required>
          <option value="">Choose a destination Machine</option>
          {candidates.map(row => <option key={row.uid} value={row.uid}>{row.name} ({row.uid})</option>)}
        </select>
      </label>
      {certs.phase === 'loading' && <p role="status">Loading destination certificate evidence.</p>}
      {certs.phase === 'error' && <p role="status">Unable to confirm destination certificate evidence.</p>}
      {certs.phase === 'ready' && <label className="block">Destination certificate
        <select className="registration-label" value={certificate} onChange={event => setCertificate(event.target.value)} required>
          <option value="">Choose an application-authorized certificate</option>
          {leaves.map(row => <option key={row.uid} value={row.uid}>{row.serial}: {row.fingerprint}</option>)}
        </select>
      </label>}
      {!initial && <label className="block">Transition reason
        <input className="registration-label" value={reason} onChange={event => setReason(event.target.value)} required maxLength={512} />
      </label>}
      <button className="registration-button" type="submit" disabled={!ready}>
        {initial ? 'Issue one-time authorization' : 'Prepare key transition'}
      </button>
    </>}
  </form>;
}
