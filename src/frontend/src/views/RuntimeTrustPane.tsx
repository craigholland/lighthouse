import { useState } from 'react';
import {
  runtimeTrust, type OperationEvidence, type RuntimeEvidence, type TransitionEvidence,
} from '../api/runtimeTrust';
import type { Association, Machine, Runtime } from '../api/registry';
import { RuntimeCredentialForm } from './RuntimeCredentialForm';
import { elapsed, label, useRuntimeEvidence, type Evidence, type RegistryWrite } from './runtimeEvidence';

export function RuntimeTrustPane({ runtime, records, machines, snapshot, activeParent, revision, write }: {
  runtime: Runtime; records: Association[] | null; machines: Machine[]; snapshot: Evidence<RuntimeEvidence>;
  activeParent: boolean; revision: number; write: RegistryWrite;
}) {
  return <section aria-label="Runtime authentication" className="space-y-3">
    <h4 className="font-semibold">Runtime authentication</h4>
    <p>Authentication is not evidence that the Runtime is operational or available for work.</p>
    {snapshot.phase === 'loading' && <p role="status">Loading Runtime authentication evidence.</p>}
    {snapshot.phase === 'error' && <p role="status">Runtime authentication evidence is unavailable.</p>}
    {snapshot.phase === 'ready' && <>
      <p>Observed at <time dateTime={snapshot.value.observed_at}>{snapshot.value.observed_at}</time>.
        Showing up to 128 recent items per section.</p>
      {activeParent && records && <RuntimeCredentialForm runtime={runtime} records={records} machines={machines}
        evidence={snapshot.value} revision={revision} write={write} />}
      <RuntimePublicHistory item={snapshot.value} revision={revision} write={write}
        nameOf={uid => machines.find(machine => machine.uid === uid)?.name ?? uid} />
    </>}
  </section>;
}

function RuntimePublicHistory({ item, revision, write, nameOf }: {
  item: RuntimeEvidence; revision: number; write: RegistryWrite; nameOf: (uid: string) => string;
}) {
  const live = item.sessions.find(row => row.current && !elapsed(row.lease_expires_at));
  const active = item.keys.find(row => row.state === 'active');
  return <div className="space-y-3">
    <p>{live ? 'Authenticated Session active' : active ? 'Enrolled; no current authenticated Session' : 'No active authentication key'}</p>
    <details>
      <summary>Enrollment authorizations ({item.authorizations.length})</summary>
      <ul aria-label="Enrollment authorization history" className="space-y-2">
        {item.authorizations.map(row => {
          const status = row.revoked_at ? 'revoked' : row.consumed_at ? 'consumed' : elapsed(row.expires_at) ? 'expired' : 'issued';
          const settled = item.operations.some(operation => operation.authorization_uid === row.uid && operation.outcome !== null);
          return <li key={row.uid} className="break-all">
            <p>{row.purpose} authorization {row.uid}: {status}; expires {row.expires_at}</p>
            <p>{nameOf(row.machine_uid)}; certificate {row.machine_certificate_uid}</p>
            {!row.revoked_at && !elapsed(row.expires_at) && !settled && <button type="button" className="registration-button"
              onClick={() => void write(signal => runtimeTrust.revokeAuthorization(row.uid, signal))}>Revoke authorization</button>}
          </li>;
        })}
      </ul>
    </details>
    <details open={active !== undefined}>
      <summary>Authentication keys ({item.keys.length})</summary>
      <ul aria-label="Authentication key history" className="space-y-2">
        {item.keys.map(row => <li key={row.uid} className="break-all">
          <p>{row.state}: {row.uid} ({row.algorithm}, epoch {row.authority_epoch})</p>
          <p><code>{row.fingerprint}</code></p>
          {row.state !== 'revoked' && <button type="button" className="registration-button"
            onClick={() => void write(signal => runtimeTrust.revokeKey(row.uid, signal))}>Revoke authentication key</button>}
        </li>)}
      </ul>
    </details>
    <details open={live !== undefined}>
      <summary>Session history ({item.sessions.length})</summary>
      <ul aria-label="Session history" className="space-y-2">
        {item.sessions.map(row => <li key={row.uid} className="break-all">
          <p>Session {row.uid}: {row.terminated_at ? 'Ended (' + label(row.termination_reason ?? 'unknown') + ')' :
            elapsed(row.lease_expires_at) ? 'Expired' : row.current ? 'Current authenticated lease' : 'Not presently eligible'}.</p>
          <p>Expires {row.lease_expires_at}; epoch {row.authority_epoch}; fence {row.fence_counter}.</p>
          <p>Machine {nameOf(row.machine_uid)}; association {row.association_uid}; certificate {row.machine_certificate_uid};
            key {row.authentication_key_uid}.</p>
        </li>)}
      </ul>
    </details>
    <details open={item.transitions.some(row => row.state === 'proven')}>
      <summary>Key rotations and migrations ({item.transitions.length})</summary>
      <ul aria-label="Key transition history" className="space-y-2">
        {item.transitions.map(data => <TransitionReceipt key={data.uid} data={data} nameOf={nameOf} revision={revision} write={write} />)}
      </ul>
    </details>
    <details open={item.operations.some(canApprove)}>
      <summary>Authentication operations ({item.operations.length})</summary>
      <ul aria-label="Authentication operations" className="space-y-2">
        {item.operations.map(data => <OperationReceipt key={data.uid} data={data} revision={revision} write={write} />)}
      </ul>
    </details>
    <details>
      <summary>Authentication audit ({item.audit.length})</summary>
      <ul aria-label="Sanitized authentication audit" className="space-y-1">{item.audit.map(row =>
        <li key={row.uid}>{row.at}: {label(row.event)}; {label(row.outcome)} ({label(row.reason)})</li>)}</ul>
    </details>
  </div>;
}

function canApprove(row: OperationEvidence) {
  return row.purpose === 'session_replace' && !!row.verified_at && row.outcome === null &&
    row.approval_expires_at === null && !elapsed(row.proposal_expires_at);
}

function OperationReceipt({ data, revision, write }: {
  data: OperationEvidence; revision: number; write: RegistryWrite;
}) {
  const [open, setOpen] = useState(false);
  const exact = useRuntimeEvidence(open ? data.uid : null, revision, signal => runtimeTrust.operation(data.uid, signal));
  const operation = exact.phase === 'ready' && exact.value.runtime_uid === data.runtime_uid ? exact.value : data;
  return <li className="break-all">
    <p>{label(operation.purpose)} {operation.uid}: {operation.outcome ?? 'pending'}.</p>
    {operation.result_session_uid && <p>Original result Session: {operation.result_session_uid}</p>}
    {!!operation.approval_expires_at && <p>Replacement approval expires {operation.approval_expires_at}.</p>}
    <button type="button" className="registration-button" aria-pressed={open}
      onClick={() => setOpen(value => !value)}>Inspect original operation</button>{' '}
    {canApprove(operation) && <button type="button" className="registration-button"
      onClick={() => void write(signal => runtimeTrust.approveReplacement(operation.uid, signal))}>Review Session replacement</button>}
    {exact.phase === 'loading' && <p role="status">Loading original operation.</p>}
    {exact.phase === 'error' && <p role="status">Original operation not confirmed. Do not replay a mutation to recover it.</p>}
    {exact.phase === 'ready' && <p>Original proposal expires {operation.proposal_expires_at}.</p>}
  </li>;
}

function TransitionReceipt({ data, revision, write, nameOf }: {
  data: TransitionEvidence; revision: number; write: RegistryWrite; nameOf: (uid: string) => string;
}) {
  const [open, setOpen] = useState(false);
  const exact = useRuntimeEvidence(open ? data.uid : null, revision, signal => runtimeTrust.transition(data.uid, signal));
  const transition = exact.phase === 'ready' && exact.value.runtime_uid === data.runtime_uid ? exact.value : data;
  const outstanding = transition.state === 'prepared' || transition.state === 'proven';
  return <li className="break-all">
    <p>{label(transition.kind)} {transition.uid}: {transition.state}; destination {nameOf(transition.machine_uid)}.</p>
    <p>Reason: {transition.reason}. Preparation expires {transition.expires_at}.</p>
    {transition.candidate_key_uid && <p>Candidate key: {transition.candidate_key_uid}</p>}
    {transition.result_association_uid && <p>Result association: {transition.result_association_uid}</p>}
    <div className="flex flex-wrap gap-2">
      <button type="button" className="registration-button" aria-pressed={open}
        onClick={() => setOpen(value => !value)}>Inspect transition receipt</button>
      {outstanding && <button type="button" className="registration-button"
        onClick={() => void write(signal => runtimeTrust.transitionAction(transition.uid, 'cancel', signal))}>Cancel transition</button>}
      {transition.state === 'proven' && !elapsed(transition.expires_at) && <button type="button" className="registration-button"
        onClick={() => void write(signal => runtimeTrust.transitionAction(transition.uid, 'activate', signal))}>Activate proven transition</button>}
    </div>
    {exact.phase === 'loading' && <p role="status">Loading exact transition receipt.</p>}
    {exact.phase === 'error' && <p role="status">Transition receipt not confirmed. Do not repeat activation blindly.</p>}
    {exact.phase === 'ready' && <p>Original transition state: {transition.state}.</p>}
  </li>;
}
