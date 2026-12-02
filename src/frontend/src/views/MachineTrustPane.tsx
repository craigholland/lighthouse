import { useState, type FormEvent } from 'react';
import { runtimeTrust, type Certificate } from '../api/runtimeTrust';
import type { Machine } from '../api/registry';
import { elapsed, useRuntimeEvidence, type RegistryWrite } from './runtimeEvidence';

export function MachineTrustPane({ machine, revision, write }: {
  machine: Machine; revision: number; write: RegistryWrite;
}) {
  const certificates = useRuntimeEvidence(machine.uid, revision, signal => runtimeTrust.certificates(machine.uid, signal));
  const [showImport, setShowImport] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const pem = String(new FormData(event.currentTarget).get('certificate_chain') ?? '').trim();
    if (!pem.startsWith('-----BEGIN CERTIFICATE-----') || pem.includes('PRIVATE KEY')) return;
    if (await write(signal => runtimeTrust.importCertificate(machine.uid, pem, signal))) setShowImport(false);
  }
  return <section aria-label="Machine certificate history" className="space-y-3">
    <h4 className="font-semibold">Machine certificates</h4>
    <p>Registration, Caddy admission and application authorization are separate. This page does not provision PKI or reload Caddy.</p>
    {machine.status === 'active' && (showImport ?
      <form aria-label="Register public Machine certificate" onSubmit={submit} className="space-y-2">
        <label className="block">Public PEM certificate chain
          <textarea className="registration-label" name="certificate_chain" required maxLength={30_000} autoFocus />
        </label>
        <button className="registration-button" type="submit">Register public certificate</button>{' '}
        <button type="button" onClick={() => setShowImport(false)}>Cancel</button>
      </form> : <button className="registration-button" type="button" onClick={() => setShowImport(true)}>Add public certificate</button>)}
    {certificates.phase === 'loading' && <p role="status">Loading Machine certificate evidence.</p>}
    {certificates.phase === 'error' && <p role="status">Machine certificate evidence is unavailable.</p>}
    {certificates.phase === 'ready' && (certificates.value.length ?
      <ul className="space-y-2" aria-label="Registered certificates">{certificates.value.map(certificate =>
        <CertificateRow key={certificate.uid} certificate={certificate} machineActive={machine.status === 'active'} write={write} />)}</ul>
      : <p>No application certificate registered.</p>)}
  </section>;
}

function CertificateRow({ certificate, machineActive, write }: {
  certificate: Certificate; machineActive: boolean; write: RegistryWrite;
}) {
  const [recording, setRecording] = useState(false);
  const expired = elapsed(certificate.not_after);
  const timeValid = !expired && elapsed(certificate.not_before);
  const canActivate = machineActive && certificate.state === 'registered' && !!certificate.observed_at && timeValid;
  async function record(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const observed = String(fields.get('observed_at') ?? '');
    if (fields.get('rejected') !== 'on' || !observed.endsWith('Z') || !Number.isFinite(Date.parse(observed))) return;
    if (await write(signal => runtimeTrust.confirmRevocation(certificate.uid, certificate.fingerprint, observed, signal))) {
      setRecording(false);
    }
  }
  return <li className="space-y-2 border-t border-current/20 pt-2 break-all">
    <p><strong>Certificate {certificate.serial}</strong> ({certificate.uid})</p>
    <dl>
      <dt>Leaf fingerprint</dt><dd><code>{certificate.fingerprint}</code></dd>
      <dt>Issuer fingerprint</dt><dd><code>{certificate.issuer_fingerprint}</code></dd>
      <dt>Validity</dt><dd>{certificate.not_before} to {certificate.not_after}{expired ? ' (expired)' : ''}</dd>
      <dt>Application</dt><dd>{certificate.state === 'revoked' ? 'Revoked' :
        certificate.state === 'active' && timeValid && machineActive ? 'Application-authorized' : 'Not currently authorized'}</dd>
      <dt>Registered</dt><dd>{certificate.registered_at}</dd>
      <dt>Caddy admission evidence</dt>
      <dd>{certificate.observed_at ? 'Positive probe observed ' + certificate.observed_at : 'No positive probe observed'}</dd>
      <dt>External revocation evidence</dt>
      <dd>{certificate.network_revocation_observed_at
        ? 'Owner reported a fresh TLS rejection at ' + certificate.network_revocation_observed_at
        : 'External fresh TLS rejection not recorded'}</dd>
    </dl>
    <div className="flex flex-wrap gap-2">
      {canActivate && <button className="registration-button" type="button"
        onClick={() => void write(signal => runtimeTrust.certificateAction(certificate.uid, 'activate', signal))}>Activate certificate</button>}
      {certificate.state !== 'revoked' && <button className="registration-button" type="button"
        onClick={() => void write(signal => runtimeTrust.certificateAction(certificate.uid, 'revoke', signal))}>Revoke application authority</button>}
      {certificate.state === 'revoked' && !certificate.network_revocation_observed_at && !recording &&
        <button type="button" className="registration-button" onClick={() => setRecording(true)}>Record external TLS rejection</button>}
    </div>
    {recording && <form aria-label="External TLS rejection evidence" onSubmit={record} className="space-y-2">
      <p>Record a fresh rejection you verified independently using this exact leaf. This action does not test the connection.</p>
      <label className="block">Observed at (ISO UTC)
        <input className="registration-label" name="observed_at" placeholder="2026-12-02T17:00:00Z"
          required maxLength={64} pattern=".*Z" />
      </label>
      <label className="block"><input type="checkbox" name="rejected" required /> I observed the fresh connection rejected.</label>
      <button className="registration-button" type="submit">Record observation</button>{' '}
      <button type="button" onClick={() => setRecording(false)}>Cancel</button>
    </form>}
  </li>;
}
