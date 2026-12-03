import { useEffect, useRef, useState, type FormEvent } from 'react';
import { LocalRequestError, type PendingOwnerOperation } from '../api/localSession';
import {
  acceptVerification, bindIntegration, changeParticipation, currentIntegration, publishManifest, reconcileCapability, withdrawVerification, type PrefilledClaim,
} from '../api/runtimeStatus';

function useOperation(target: string, changed: () => void) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [pending, setPending] = useState<PendingOwnerOperation | null>(null);
  const running = useRef<AbortController | null>(null);
  useEffect(() => () => running.current?.abort(), []);
  async function submit(request: (signal: AbortSignal) => Promise<unknown>) {
    if (running.current || pending) return;
    const control = new AbortController();
    running.current = control;
    setBusy(true);
    setMessage('');
    try {
      await request(control.signal);
      if (!control.signal.aborted) { setMessage('Recorded.'); changed(); }
    } catch (error) {
      if (control.signal.aborted) return;
      if (error instanceof LocalRequestError && error.operation) {
        setPending(error.operation);
        setMessage('The result is unconfirmed. Read the receipt instead of submitting again.');
      } else setMessage(error instanceof LocalRequestError && error.code === 'owner_cancelled' ? 'Cancelled.' : 'The change was not confirmed.');
    } finally {
      running.current = null;
      if (!control.signal.aborted) setBusy(false);
    }
  }
  async function check() {
    if (!pending || running.current) return;
    const control = new AbortController();
    running.current = control;
    setBusy(true);
    try {
      const found = await reconcileCapability(pending, target, control.signal);
      if (control.signal.aborted) return;
      setMessage(found ? 'The operation was recorded.' : 'No matching committed receipt is visible yet.');
      if (found) { setPending(null); changed(); }
    } catch {
      if (!control.signal.aborted) setMessage('The receipt cannot currently be read.');
    } finally {
      running.current = null;
      if (!control.signal.aborted) setBusy(false);
    }
  }
  return { submit, blocked:busy || pending !== null, feedback:<>
    {message && <p role="status">{message}</p>}
    {pending && <><p>Operation UUID: {pending.uid}</p>
      <button type="button" disabled={busy} onClick={() => void check()}>Check operation receipt</button></>}
  </> };
}

function publicObject(raw: string): object {
  const val: unknown = JSON.parse(raw);
  if (!val || typeof val !== 'object' || Array.isArray(val)) throw new Error('invalid');
  return val;
}

export function ParticipationForm({ uid, version, mode, changed }: {
  uid: string; version: number; mode: 'normal'|'draining'; changed: () => void;
}) {
  const operation = useOperation(uid, changed);
  const choice = mode === 'normal' ? 'draining' : 'normal';
  return <div>{operation.feedback}
    <button type="button" disabled={operation.blocked}
      onClick={() => void operation.submit(signal => changeParticipation(uid, version, choice, signal))}>
      {choice === 'draining' ? 'Set draining…' : 'Set normal…'}</button>
  </div>;
}

export function CapabilityForms({ subject, uid, revision, ordinal, document, proposals = [], changed }: {
  subject:'agents'|'runtimes'; uid:string; revision:string|null; ordinal:number;
  document: object; proposals?: PrefilledClaim[]; changed: () => void;
}) {
  const operation = useOperation(uid, changed);
  const [documentText, setDocument] = useState(JSON.stringify(document, null, 2));
  const [report, setReport] = useState('');
  const [prior, setPrior] = useState('');
  const [reason, setReason] = useState('');
  const [invalid, setInvalid] = useState(false);
  function publish(event: FormEvent) {
    event.preventDefault();
    try {
      const contents = publicObject(documentText);
      setInvalid(false);
      void operation.submit(signal => publishManifest(subject, uid, revision, ordinal, contents, signal));
    } catch { setInvalid(true); }
  }
  function accept(event: FormEvent) {
    event.preventDefault();
    if (!revision) return;
    try {
      const contents = publicObject(report);
      setInvalid(false);
      void operation.submit(signal => acceptVerification(revision, prior || null, contents, signal));
    } catch { setInvalid(true); }
  }
  function prefill(proposal: PrefilledClaim) {
    try {
      const draft = publicObject(documentText) as { version?:unknown; claims?: Array<{name?:unknown}> };
      if (draft.version !== 1 || !Array.isArray(draft.claims)) throw new Error('invalid');
      setDocument(JSON.stringify({...draft,claims:[...draft.claims.filter(claim => claim.name !== proposal.name),proposal]},null,2));
      setInvalid(false);
    } catch { setInvalid(true); }
  }
  return <details>
    <summary>Owner capability changes</summary>
    <p>These changes need a separate native confirmation. Use public data only.</p>
    {operation.feedback}
    {invalid && <p role="status">Enter a valid JSON object.</p>}
    {!!proposals.length && <ul aria-label="Fresh observed proposals">{proposals.map(proposal =>
      <li key={proposal.kind+':'+proposal.name}><button type="button" disabled={operation.blocked} onClick={() => prefill(proposal)}>
        Prefill {proposal.name} ({proposal.source_kind} reported)</button></li>)}</ul>}
    <form onSubmit={publish}>
      <label className="block">Capability document JSON
        <textarea className="block" value={documentText} onChange={event => setDocument(event.target.value)} maxLength={16000} />
      </label>
      <button type="submit" disabled={operation.blocked}>Review manifest publication…</button>
    </form>
    {revision && <>
      <label className="block">Expected current result UUID
        <input value={prior} onChange={event => setPrior(event.target.value)} maxLength={36} />
      </label>
      <form onSubmit={accept}>
        <label className="block">Public verification report JSON
          <textarea className="block" value={report} onChange={event => setReport(event.target.value)} maxLength={3600} />
        </label>
        <button type="submit" disabled={operation.blocked || !report.trim()}>Review verification acceptance…</button>
      </form>
      <label className="block">Withdrawal reason
        <input value={reason} onChange={event => setReason(event.target.value)} maxLength={240} />
      </label>
      <button type="button" disabled={operation.blocked || prior.length !== 36 || !reason.trim()}
        onClick={() => void operation.submit(signal => withdrawVerification(revision, prior, reason, signal))}>
        Review withdrawal…</button>
    </>}
  </details>;
}

export function IntegrationForm({ uid, current, changed }: {
  uid:string; current:Awaited<ReturnType<typeof currentIntegration>>; changed:() => void;
}) {
  const operation = useOperation(uid, changed);
  const [fields, setFields] = useState({
    adapter_id:current?.adapter ?? '', adapter_version:current?.version ?? '', environment_uid:current?.environment ?? '',
    context_id:current?.context ?? '', protocol_profile_digest:current?.protocol ?? '', configuration_fingerprint:current?.configuration ?? '',
  });
  const labels = {
    adapter_id:'Adapter ID', adapter_version:'Adapter version', environment_uid:'Environment UUID',
    context_id:'Public context ID', protocol_profile_digest:'Protocol profile SHA-256', configuration_fingerprint:'Configuration SHA-256',
  } as const;
  return <details>
    <summary>Owner integration binding</summary>
    <p>Choose one known context. Saving does not discover or start a provider or Agent.</p>
    {operation.feedback}
    <form onSubmit={event => {
      event.preventDefault();
      void operation.submit(signal => bindIntegration(uid,current?.uid ?? null,fields,signal));
    }}>
      {(Object.keys(labels) as Array<keyof typeof labels>).map(field => <label key={field} className="block">
        {labels[field]} <input value={fields[field]} required maxLength={field === 'context_id' ? 256 : 96}
          onChange={event => setFields({ ...fields, [field]:event.target.value })} />
      </label>)}
      <button type="submit" disabled={operation.blocked}>Review integration binding…</button>
    </form>
  </details>;
}
