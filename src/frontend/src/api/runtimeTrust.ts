// Public Runtime evidence and typed actions through the packaged native bridge only.
import { LocalRequestError, localRequest } from './localSession';

const invalid = (): never => { throw new LocalRequestError(502); };
const id = (value: unknown): string => typeof value === 'string' && value.length === 36
  && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value) ? value : invalid();
const str = (value: unknown): string => typeof value === 'string' ? value : invalid();
const instant = (value: unknown): string => {
  const result = str(value);
  return /(?:Z|[+-][0-9]{2}:[0-9]{2})$/.test(result) && Number.isFinite(Date.parse(result)) ? result : invalid();
};
const optional = <T,>(value: unknown, parse: (raw: unknown) => T): T | null =>
  value === null ? null : parse(value);
function choice<T extends string>(input: unknown, values: readonly T[]): T {
  return values.includes(input as T) ? input as T : invalid();
}
function object(input: unknown): Record<string, unknown> {
  return !!input && typeof input === 'object' && !Array.isArray(input) ? input as Record<string, unknown> : invalid();
}
function recent<T>(input: unknown, parse: (raw: unknown) => T): T[] {
  return Array.isArray(input) && input.length <= 128 ? input.map(parse) : invalid();
}
function fingerprint(value: unknown): string {
  return typeof value === 'string' && value.length === 64 && /^[0-9a-f]{64}$/.test(value) ? value : invalid();
}
function counter(value: unknown): string {
  if (typeof value !== 'number' || !Number.isInteger(value) || value < 0) return invalid();
  // Unbounded u64 commitments are read natively for approvals, not round-tripped through JS.
  return Number.isSafeInteger(value) ? String(value) : 'See native confirmation for the exact value';
}

function certificate(raw: unknown) {
  const row = object(raw);
  return { uid: id(row.uid), machine_uid: id(row.machine_uid), fingerprint: fingerprint(row.fingerprint),
    issuer_fingerprint: fingerprint(row.issuer_fingerprint), serial: str(row.serial),
    state: choice(row.state, ['registered', 'active', 'revoked'] as const),
    registered_at: instant(row.registered_at), not_before: instant(row.not_before), not_after: instant(row.not_after),
    observed_at: optional(row.observed_at, instant), activated_at: optional(row.activated_at, instant),
    revoked_at: optional(row.revoked_at, instant), network_revocation_observed_at: optional(row.network_revocation_observed_at, instant) };
}
export type Certificate = ReturnType<typeof certificate>;

function authorization(raw: unknown) {
  const row = object(raw);
  return { uid: id(row.uid), purpose: choice(row.purpose, ['initial', 'transition'] as const),
    machine_uid: id(row.machine_uid), machine_certificate_uid: id(row.machine_certificate_uid),
    expires_at: instant(row.expires_at), consumed_at: optional(row.consumed_at, instant),
    revoked_at: optional(row.revoked_at, instant) };
}

function key(raw: unknown) {
  const row = object(raw);
  return { uid: id(row.uid), fingerprint: fingerprint(row.fingerprint), algorithm: str(row.algorithm),
    state: choice(row.state, ['candidate', 'active', 'revoked'] as const),
    authority_epoch: counter(row.authority_epoch) };
}

function session(raw: unknown) {
  const row = object(raw);
  if (typeof row.current !== 'boolean') return invalid();
  return { uid: id(row.uid), current: row.current, machine_uid: id(row.machine_uid),
    machine_certificate_uid: id(row.machine_certificate_uid), authentication_key_uid: id(row.authentication_key_uid),
    association_uid: id(row.association_uid), lease_expires_at: instant(row.lease_expires_at),
    terminated_at: optional(row.terminated_at, instant), termination_reason: optional(row.termination_reason, str),
    fence_counter: counter(row.fence_counter), authority_epoch: counter(row.authority_epoch) };
}

function operation(raw: unknown) {
  const row = object(raw);
  return { uid: id(row.uid), runtime_uid: id(row.runtime_uid), purpose: str(row.purpose),
    verified_at: optional(row.verified_at, instant), approval_expires_at: optional(row.approval_expires_at, instant),
    proposal_expires_at: instant(row.proposal_expires_at), outcome: optional(row.outcome, str),
    result_session_uid: optional(row.result_session_uid, id), authorization_uid: optional(row.authorization_uid, id) };
}
export type OperationEvidence = ReturnType<typeof operation>;

function transition(raw: unknown) {
  const row = object(raw);
  return { uid: id(row.uid), runtime_uid: id(row.runtime_uid), machine_uid: id(row.machine_uid),
    kind: choice(row.kind, ['rotate', 'migrate', 'force_migrate'] as const),
    state: choice(row.state, ['prepared', 'proven', 'activated', 'cancelled', 'expired'] as const),
    candidate_key_uid: optional(row.candidate_key_uid, id), result_association_uid: optional(row.result_association_uid, id),
    reason: str(row.reason), expires_at: instant(row.expires_at) };
}
export type TransitionEvidence = ReturnType<typeof transition>;

function auth(raw: unknown) {
  const row = object(raw);
  return { runtime_uid: id(row.runtime_uid), observed_at: instant(row.observed_at), authority_epoch: counter(row.authority_epoch),
    lifecycle: str(row.lifecycle), authorizations: recent(row.authorizations, authorization), keys: recent(row.keys, key),
    sessions: recent(row.sessions, session), operations: recent(row.operations, operation),
    transitions: recent(row.transitions, transition), audit: recent(row.audit, value => {
      const event = object(value);
      return { uid: id(event.uid), at: instant(event.at), event: str(event.event), outcome: str(event.outcome),
        reason: str(event.reason) };
    }) };
}
export type RuntimeEvidence = ReturnType<typeof auth>;

function issuance(raw: unknown) {
  // Deliberately project only the native public receipt. Never bind an arbitrary response object to UI state.
  const row = object(raw);
  return { uid: id(row.uid), expires_at: instant(row.expires_at),
    transition_uid: optional(row.transition_uid, id),
    clipboard_status: choice(row.clipboard_status, ['copied', 'discarded', 'failed', 'expired'] as const) };
}
export type IssuanceReceipt = ReturnType<typeof issuance>;

async function response<T>(path: string, parse: (value: unknown) => T, signal: AbortSignal, body?: object): Promise<T> {
  const raw = await localRequest(path, signal, body);
  try { return parse(JSON.parse(raw)); } catch { return invalid(); }
}

export interface EnrollmentTarget {
  machine_uid: string;
  machine_certificate_uid: string;
  association_uid: string;
}

export interface TransitionPlan {
  kind: TransitionEvidence['kind'];
  machine_uid: string;
  machine_certificate_uid: string;
  source_key_uid: string | null;
  source_key_state: 'active' | 'revoked' | null;
  source_association_uid: string | null;
  source_association_open: boolean | null;
  reason: string;
}

export const runtimeTrust = {
  authentication: (uid: string, signal: AbortSignal) =>
    response('/runtimes/' + id(uid) + '/authentication', value => {
      const parsed = auth(value);
      return parsed.runtime_uid === uid ? parsed : invalid();
    }, signal),
  certificates: (machineUid: string, signal: AbortSignal) =>
    response('/machines/' + id(machineUid) + '/certificates', value => recent(value, raw => {
      const parsed = certificate(raw);
      return parsed.machine_uid === machineUid ? parsed : invalid();
    }), signal),
  operation: (uid: string, signal: AbortSignal) =>
    response('/runtime-authentication-operations/' + id(uid), raw => {
      const parsed = operation(raw);
      return parsed.uid === uid ? parsed : invalid();
    }, signal),
  transition: (uid: string, signal: AbortSignal) =>
    response('/runtime-key-transitions/' + id(uid), raw => {
      const parsed = transition(raw);
      return parsed.uid === uid ? parsed : invalid();
    }, signal),
  issue: (runtimeUid: string, target: EnrollmentTarget, signal: AbortSignal) =>
    response('/runtimes/' + id(runtimeUid) + '/enrollment-authorizations', issuance, signal, target),
  prepare: (runtimeUid: string, plan: TransitionPlan, signal: AbortSignal) =>
    response('/runtimes/' + id(runtimeUid) + '/key-transitions', issuance, signal, plan),
  importCertificate: (machineUid: string, pem: string, signal: AbortSignal) =>
    localRequest('/machines/' + id(machineUid) + '/certificates', signal, { certificate_chain: pem }),
  certificateAction: (uid: string, action: 'activate' | 'revoke', signal: AbortSignal) =>
    localRequest('/machine-certificates/' + id(uid) + '/' + action, signal, {}),
  confirmRevocation: (uid: string, exactFingerprint: string, observedAt: string, signal: AbortSignal) =>
    localRequest('/machine-certificates/' + id(uid) + '/revocation-confirmations', signal,
      { fingerprint: fingerprint(exactFingerprint), observed_at: instant(observedAt) }),
  revokeAuthorization: (uid: string, signal: AbortSignal) =>
    localRequest('/enrollment-authorizations/' + id(uid) + '/revoke', signal, {}),
  revokeKey: (uid: string, signal: AbortSignal) =>
    localRequest('/runtime-authentication-keys/' + id(uid) + '/revoke', signal, {}),
  transitionAction: (uid: string, action: 'activate' | 'cancel', signal: AbortSignal) =>
    localRequest('/runtime-key-transitions/' + id(uid) + '/' + action, signal, {}),
  approveReplacement: (uid: string, signal: AbortSignal) =>
    localRequest('/runtime-authentication-operations/' + id(uid) + '/authorize-replacement', signal, {}),
};
