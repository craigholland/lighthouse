import { useEffect, useState, type ReactNode } from 'react';
import {
  capabilityManifest, currentIntegration, integrationHistory, observationHistory, revisionHistory,
  runtimeParticipation, runtimePresence, verificationHistory, type RuntimeStatus, type PrefilledClaim,
} from '../api/runtimeStatus';
import { label, useRuntimeEvidence } from './runtimeEvidence';
import { CapabilityForms, IntegrationForm, ParticipationForm } from './CapabilityForms';

type Page<T> = { rows: T[]; before: string | null };

function History<T extends { uid: string }>({ title, target, revision, read, render }: {
  title: string; target: string; revision: number;
  read: (uid: string, before: string | null, signal: AbortSignal) => Promise<Page<T>>;
  render: (row: T) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [cursor, setCursor] = useState<string | null>(null);
  const data = useRuntimeEvidence(open ? target + ':' + (cursor ?? 'head') : null, revision,
    signal => read(target, cursor, signal));
  return <details onToggle={event => { setOpen(event.currentTarget.open); if (!event.currentTarget.open) setCursor(null); }}>
    <summary>{title}</summary>
    {data.phase === 'loading' && <p role="status">Loading history.</p>}
    {data.phase === 'error' && <p role="status">History is unavailable.</p>}
    {data.phase === 'ready' && <>
      {data.value.rows.length === 0 && <p>No recorded entries.</p>}
      <ul aria-label={title}>{data.value.rows.map(row => <li key={row.uid}>{render(row)}</li>)}</ul>
      {cursor && <button type="button" onClick={() => setCursor(null)}>Most recent</button>}
      {data.value.before && <button type="button" onClick={() => setCursor(data.value.before)}>Older entries</button>}
    </>}
  </details>;
}

/** Do not promote any old connection or independent sample after a server bound. */
export function currentPresence(value: RuntimeStatus, now: number) {
  const connection = value.connection === 'connected' && (value.leaseDeadline === null || now >= value.leaseDeadline)
    ? 'unavailable until refreshed' : label(value.connection);
  const sample = (dimension: RuntimeStatus['connector'] | RuntimeStatus['context'] | RuntimeStatus['execution']) =>
    connection !== 'connected' || (dimension.deadline !== null && now >= dimension.deadline)
      ? 'unknown' : label(dimension.value);
  return { connection, connector:sample(value.connector), context:sample(value.context), execution:sample(value.execution) };
}

function useEvidenceClock(data: RuntimeStatus | null) {
  const [, setTick] = useState(0);
  useEffect(() => {
    if (!data) return;
    const deadlines = [data.leaseDeadline, data.connector.deadline, data.context.deadline, data.execution.deadline, data.proposalDeadline];
    const schedule = deadlines.filter((value): value is number => value !== null && value > performance.now());
    const timers = schedule.map(until => window.setTimeout(() => setTick(tick => tick+1), Math.max(1, Math.ceil(until-performance.now()))));
    const refreshClock = () => setTick(tick => tick+1);
    document.addEventListener('visibilitychange', refreshClock);
    return () => {
      timers.forEach(timer => window.clearTimeout(timer));
      document.removeEventListener('visibilitychange', refreshClock);
    };
  }, [data]);
  return performance.now();
}

export function CapabilityReadPanel({ subject, uid, revision, proposals }: { subject: 'agents' | 'runtimes'; uid: string; revision: number; proposals?: PrefilledClaim[] }) {
  const [refresh, setRefresh] = useState(0);
  const manifest = useRuntimeEvidence(uid + ':' + revision, refresh, signal => capabilityManifest(subject, uid, signal));
  return <section aria-label="Capability declarations" className="space-y-2">
    <h4 className="font-semibold">{subject === 'agents' ? 'Agent capability declarations' : 'Runtime capability declarations'}</h4>
    <p>Declarations and accepted results do not grant access or imply availability.</p>
    {manifest.phase === 'loading' && <p role="status">Loading capabilities.</p>}
    {manifest.phase === 'error' && <p role="status">Capabilities are unavailable.</p>}
    {manifest.phase === 'ready' && (manifest.value ? <div key={manifest.value.revision}>
      <p>Published revision {manifest.value.ordinal} ({manifest.value.confirmed ? 'confirmed in this authority epoch' : 'historical; not reconfirmed'}).</p>
      <p className="break-all">Revision {manifest.value.revision}; SHA-256 {manifest.value.digest}</p>
      <ul aria-label="Declared capabilities">{manifest.value.claims.map(claim =>
        <li key={claim.name}>{claim.name} · {claim.kind} · {claim.description} · Source: {claim.source}</li>)}</ul>
      {manifest.value.claims.length === 0 && <p>No claims in this revision.</p>}
      <History title="Manifest revision history" target={manifest.value.uid} revision={revision} read={revisionHistory}
        render={row => <>Revision {row.ordinal}, recorded {row.recorded} · {row.digest}</>} />
      <History title="Evidence for this revision" target={manifest.value.revision} revision={revision} read={verificationHistory}
        render={row => <div className="break-all">{row.capability} · {row.kind} · {label(row.profile)} · {label(row.label)}
          <p>{row.outcome ? 'Recorded outcome: ' + row.outcome : 'Acceptance withdrawn'} · Recorded {row.recorded}
          {row.tested && ' · Tested ' + row.tested}</p>
          {row.reference && <p>Producer {row.producer}; verifier {row.verifier}; evidence {row.reference} · {row.evidence}</p>}
          <p>Accepting Owner: {row.owner}</p>
        </div>} />
    </div> : <p>No published manifest.</p>)}
    {manifest.phase === 'ready' && <CapabilityForms key={manifest.value?.revision ?? uid} subject={subject}
      uid={uid} revision={manifest.value?.revision ?? null} ordinal={manifest.value?.ordinal ?? 0}
      document={manifest.value?.document ?? {version:1,claims:[]}} proposals={proposals} changed={() => setRefresh(n => n+1)} />}
  </section>;
}

export function RuntimePresencePane({ uid, revision }: { uid: string; revision: number }) {
  const [reload, setReload] = useState(0);
  const snapshot = useRuntimeEvidence(uid + ':' + revision, reload, signal => runtimePresence(uid, signal));
  const mode = useRuntimeEvidence(uid + ':' + revision, reload, signal => runtimeParticipation(uid, signal));
  const integration = useRuntimeEvidence(uid + ':' + revision, reload, signal => currentIntegration(uid, signal));
  const value = snapshot.phase === 'ready' ? snapshot.value : null;
  const at = useEvidenceClock(value);
  const projected = value && currentPresence(value, at);
  return <section aria-label="Runtime presence" className="space-y-2">
    <h4 className="font-semibold">Runtime presence</h4>
    <p>Observations do not assign work or certify capability.</p>
    <button type="button" onClick={() => setReload(x => x+1)}>Refresh Runtime presence</button>
    {snapshot.phase === 'loading' && <p role="status">Loading Runtime presence.</p>}
    {snapshot.phase === 'error' && <p role="status">Runtime presence is unavailable.</p>}
    {value && projected && <dl>
      <dt>Connection</dt><dd>{projected.connection}</dd>
      <dt>Connector health</dt><dd>{projected.connector}{projected.connector !== 'unknown' && value.connector.source && ' (' + label(value.connector.source) + ')'}</dd>
      <dt>Context availability</dt><dd>{projected.context}{projected.context !== 'unknown' && value.context.source && ' (' + label(value.context.source) + ')'}</dd>
      <dt>Operational state</dt><dd>{projected.execution}{projected.execution !== 'unknown' && value.execution.source && ' (' + label(value.execution.source) + ')'}</dd>
      <dt>Last accepted heartbeat</dt><dd>{value.accepted ?? 'None'}</dd>
      <dt>Last reported lease end</dt><dd>{value.lease ?? 'Unknown'}</dd>
      <dt>Last observed adopted revision</dt><dd>{value.adopted ?? 'Unknown'}</dd>
    </dl>}
    {value?.diagnostic && <p>Four or more heartbeat intervals elapsed. This is diagnostic only.</p>}
    <p>Owner participation: {mode.phase === 'ready' ? mode.value.mode : 'unavailable'}</p>
    {mode.phase === 'ready' && <ParticipationForm uid={uid} mode={mode.value.mode} version={mode.value.version}
      changed={() => setReload(n => n+1)} />}
    {integration.phase === 'ready' && <p className="break-all">{integration.value
      ? 'Integration: ' + integration.value.adapter + ' ' + integration.value.version + ' · Environment ' +
        integration.value.environment + ' · Context ' + integration.value.context : 'No current integration binding.'}</p>}
    {integration.phase === 'ready' && <IntegrationForm key={integration.value?.uid ?? uid} uid={uid}
      current={integration.value} changed={() => setReload(n => n+1)} />}
    <History title="Integration history" target={uid} revision={revision} read={integrationHistory}
      render={row => <>{row.adapter} {row.version} · {row.boundAt} {row.closedAt ? ' to ' + row.closedAt : ' (open)'}</>} />
    <CapabilityReadPanel subject="runtimes" uid={uid} revision={revision}
      proposals={value?.proposalDeadline != null && at<value.proposalDeadline ? value.proposals : []} />
    <History title="Historical observation changes" target={uid} revision={revision} read={observationHistory}
      render={row => <>{row.recorded}: {label(row.connector)}, {label(row.context)}, {label(row.execution)}</>} />
  </section>;
}
