// Pass 4 Owner metadata only; the renderer has no direct HTTP fallback.
import { LocalRequestError, localRequest, type PendingOwnerOperation } from './localSession';

const invalid = (): never => { throw new LocalRequestError(502); };
const object = (value: unknown): Record<string, unknown> =>
  value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : invalid();
const text = (value: unknown, max = 240): string =>
  typeof value === 'string' && value.length <= max ? value : invalid();
const id = (value: unknown): string => {
  const str = text(value, 36);
  return /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(str) ? str : invalid();
};
const stamp = (value: unknown) => {
  const str = text(value, 48);
  return /(?:Z|[+-][0-9]{2}:[0-9]{2})$/.test(str) && Number.isFinite(Date.parse(str)) ? str : invalid();
};
const nullable = <T,>(value: unknown, parse: (raw: unknown) => T) => value == null ? null : parse(value);
const oneOf = <T extends string>(value: unknown, choices: readonly T[]): T =>
  choices.includes(value as T) ? value as T : invalid();
const positive = (value: unknown) => typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : invalid();
const digest = (value: unknown): string => {
  const str = text(value, 64);
  return /^[0-9a-f]{64}$/.test(str) ? str : invalid();
};

async function read(path: string, signal: AbortSignal): Promise<unknown> {
  const encoded = await localRequest(path, signal);
  try { return JSON.parse(encoded); } catch { return invalid(); }
}

function deadline(value: unknown, measuredAt: number, started: number) {
  const until = nullable(value, stamp);
  return until === null ? null : started + Math.min(60_000, Math.max(0, Date.parse(until) - measuredAt));
}

function dimension<T extends string>(value: unknown, states: readonly T[], measuredAt: number, started: number) {
  const row = object(value);
  return { value:oneOf(row.value, states), source:nullable(row.source, raw => text(raw, 32)),
    deadline:deadline(row.valid_until, measuredAt, started) };
}

export interface PrefilledClaim {
  name:string; kind:'agent'|'integration'; source_kind:'adapter'|'agent';
  description:string; implementation_source:string; sample_uid:string;
}

function prefilled(row: Record<string, unknown>): PrefilledClaim[] {
  if (row.proposal_sample_uid == null) return [];
  const sample = id(row.proposal_sample_uid);
  if (!Array.isArray(row.capability_proposals) || row.capability_proposals.length>8) return invalid();
  return row.capability_proposals.map(raw => {
    const candidate = object(raw);
    const name = text(candidate.name,96), version = text(candidate.version,96);
    const kind = oneOf(candidate.kind,['agent','integration'] as const);
    return {
      name, kind, source_kind:oneOf(candidate.source,['adapter','agent'] as const),
      description:'Observed ' + kind + ' proposal ' + name + ' (' + version + ').',
      implementation_source:'sha256:' + digest(candidate.digest), sample_uid:sample,
    };
  }).filter(item => /^[a-z][a-z0-9_]{0,63}$/.test(item.name));
}

export type RuntimeStatus = Awaited<ReturnType<typeof runtimePresence>>;

export async function runtimePresence(uid: string, signal: AbortSignal) {
  const started = performance.now();
  const row = object(await read('/runtimes/' + id(uid) + '/presence', signal));
  if (id(row.runtime_uid) !== uid) return invalid();
  const measuredAt = Date.parse(stamp(row.server_time));
  const connection = oneOf(row.connection, ['connected','session_expired','disconnected'] as const);
  const leaseDeadline = deadline(row.valid_until, measuredAt, started);
  if (connection === 'connected' && leaseDeadline === null) return invalid();
  return {
    connection, leaseDeadline, accepted:nullable(row.last_accepted_at, stamp), lease:nullable(row.lease_expires_at, stamp),
    adopted:nullable(row.adopted_manifest_uid, id), diagnostic:row.missed_heartbeat_diagnostic === true,
    proposals:prefilled(row), proposalDeadline:deadline(row.proposal_valid_until,measuredAt,started),
    connector:dimension(row.connector_health, ['healthy','degraded','integration_failure','unknown'], measuredAt, started),
    context:dimension(row.context_availability, ['available','unavailable','unknown'], measuredAt, started),
    execution:dimension(row.operational_state, ['idle','busy','awaiting_input','paused','unknown'], measuredAt, started),
  };
}

export async function runtimeParticipation(uid: string, signal: AbortSignal) {
  const row = object(await read('/runtimes/' + id(uid) + '/participation-mode', signal));
  return { mode:oneOf(row.mode, ['normal','draining'] as const), changed:nullable(row.changed_at, stamp),
    version:positive(row.version), operation:nullable(row.owner_operation_uid,id) };
}

function binding(value: unknown, uid: string) {
  const row = object(value);
  if (id(row.runtime_uid) !== uid) return invalid();
  const selection = object(row.selection);
  return { uid:id(row.uid), adapter:text(selection.adapter_id, 96), version:text(selection.adapter_version, 96),
    context:text(selection.context_id, 256), environment:id(selection.environment_uid),
    protocol:digest(selection.protocol_profile_digest), configuration:digest(selection.configuration_fingerprint),
    boundAt:stamp(row.bound_at), closedAt:nullable(row.closed_at, stamp) };
}

export async function currentIntegration(uid: string, signal: AbortSignal) {
  const row = await read('/runtimes/' + id(uid) + '/integration', signal);
  return row === null ? null : binding(row, uid);
}

async function page<T>(path: string, cursor: string | null, signal: AbortSignal, parse: (row: unknown) => T) {
  const row = object(await read(path + (cursor ? '?before=' + id(cursor) : ''), signal));
  if (!Array.isArray(row.items) || row.items.length > 128) return invalid();
  return { rows:row.items.map(parse), before:nullable(row.before, id) };
}

export const integrationHistory = (uid: string, cursor: string | null, signal: AbortSignal) =>
  page('/runtimes/' + id(uid) + '/integration-history', cursor, signal, row => binding(row, uid));
export const observationHistory = (uid: string, cursor: string | null, signal: AbortSignal) =>
  page('/runtimes/' + id(uid) + '/observations', cursor, signal, value => {
    const row = object(value), snapshot = object(row.snapshot);
    return { uid:id(row.uid), integration:id(row.integration_uid), recorded:stamp(row.recorded_at),
      connector:text(object(snapshot.connector_health).value, 32), context:text(object(snapshot.context_availability).value, 32),
      execution:text(object(snapshot.operational_state).value, 32) };
  });

export async function capabilityManifest(subject: 'agents' | 'runtimes', uid: string, signal: AbortSignal) {
  let value: unknown;
  try { value = await read('/' + subject + '/' + id(uid) + '/capability-manifest', signal); }
  catch (error) { if (error instanceof LocalRequestError && error.status === 404) return null; throw error; }
  const row = object(value), document = object(row.document);
  if ((subject === 'agents' ? id(row.agent_uid) !== uid || row.runtime_uid !== null : id(row.runtime_uid) !== uid)
      || !Array.isArray(document.claims) || document.claims.length > 16 || typeof row.confirmed !== 'boolean') return invalid();
  return { uid:id(row.manifest_uid), revision:id(row.revision_uid), digest:digest(row.document_digest), ordinal:positive(row.high_water),
    confirmed:row.confirmed, document, claims:document.claims.map(value => {
      const claim = object(value);
      return { name:text(claim.name,64), kind:oneOf(claim.kind,['agent','integration'] as const),
        source:text(claim.implementation_source,128), description:text(claim.description) };
    }) };
}

export const revisionHistory = (uid: string, cursor: string | null, signal: AbortSignal) =>
  page('/capability-manifests/' + id(uid) + '/revisions', cursor, signal, value => {
    const row = object(value);
    return { uid:id(row.uid), ordinal:positive(row.ordinal), digest:digest(row.digest), recorded:stamp(row.recorded_at) };
  });
export const verificationHistory = (uid: string, cursor: string | null, signal: AbortSignal) =>
  page('/capability-manifest-revisions/' + id(uid) + '/verifications', cursor, signal, value => {
    const row = object(value), report = row.report === null ? null : object(row.report);
    return { uid:id(row.uid), label:text(row.applicability,32), kind:text(row.claim_kind,32), capability:text(row.capability,64),
      profile:text(row.profile,64), tested:nullable(row.tested_at,stamp), recorded:stamp(row.recorded_at),
      owner:id(row.owner_uid), reference:report && text(report.reference,128), evidence:report && digest(report.evidence_digest),
      producer:report && text(report.producer,96), verifier:report && text(report.verifier,96), outcome:nullable(row.outcome, raw => text(raw,32)) };
  });

export const bindIntegration = (uid: string, before: string | null, selection: object, signal: AbortSignal) =>
  localRequest('/runtimes/' + id(uid) + '/integration', signal, { expected_integration_uid:before === null ? null : id(before), selection });
export const changeParticipation = (uid: string, version: number, mode: 'normal' | 'draining', signal: AbortSignal) =>
  localRequest('/runtimes/' + id(uid) + '/participation-mode', signal, { expected_version:String(positive(version)), mode });
export const publishManifest = (subject: 'agents'|'runtimes', uid: string, previous: string|null, ordinal: number, document: object, signal: AbortSignal) =>
  localRequest('/' + subject + '/' + id(uid) + '/capability-manifest', signal,
    { expected_revision_uid:previous === null ? null : id(previous), expected_high_water:String(positive(ordinal)), document });
export const acceptVerification = (revision: string, previous: string|null, report: object, signal: AbortSignal) =>
  localRequest('/capability-manifest-revisions/' + id(revision) + '/verifications', signal,
    { expected_verification_uid:previous === null ? null : id(previous), report });
export const withdrawVerification = (revision: string, previous: string, reason: string, signal: AbortSignal) =>
  localRequest('/capability-manifest-revisions/' + id(revision) + '/verifications/withdrawal', signal,
    { expected_verification_uid:id(previous), reason:text(reason) });

export async function reconcileCapability(operation: PendingOwnerOperation, runtimeUid: string, signal: AbortSignal): Promise<boolean> {
  if (operation.kind === 'participation') {
    const mode = await runtimeParticipation(runtimeUid, signal);
    return mode.operation === operation.uid;
  }
  const collection = operation.kind === 'manifest' ? '/capability-manifest-operations/' :
    operation.kind === 'integration' ? '/runtime-integration-operations/' : '/capability-verification-operations/';
  try {
    const row = object(await read(collection + id(operation.uid), signal));
    return operation.kind === 'integration'
      ? id(row.owner_operation_uid) === operation.uid && id(row.runtime_uid) === runtimeUid
      : id(row.operation_uid) === operation.uid;
  } catch (error) {
    if (error instanceof LocalRequestError && error.status === 404) return false;
    throw error;
  }
}
