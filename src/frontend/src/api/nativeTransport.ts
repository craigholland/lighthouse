// Translate existing local client calls into a finite, native-owned operation set.
import { invoke, isTauri } from '@tauri-apps/api/core';

type Payload = Record<string, unknown>;
export interface NativeResponse { status: number; body: string; retryAfter: number | null }

function actionFor(path: string, body?: object): Payload {
  const fields = body as Payload | undefined;
  const registry = registryAction(path, fields);
  if (registry) return { kind: 'registry', request: registry };
  const runtime = pass4Read(path, fields) ?? pass4Write(path, fields) ?? runtimeAction(path, fields);
  if (runtime) return { kind: 'runtime', request: runtime };
  if (path === '/github/configuration' && !body) return { kind: 'configuration' };
  if (path === '/projects') {
    if (!body) return { kind: 'list_projects' };
    return { kind: 'save_project', github_repository_id: fields?.github_repository_id, repo_account_uid: fields?.repo_account_uid, name: fields?.name, description: fields?.description };
  }
  if (path === '/repo-accounts' && !body) return { kind: 'list_accounts' };
  if (path === '/github/authorizations' && body) return { kind: 'start_authorization' };
  const project = /^\/projects\/([^/]+)$/.exec(path);
  if (project && !body) return { kind: 'get_project', uid: project[1] };
  const account = /^\/repo-accounts\/([^/]+)(\/authorization\/check|\/repositories)?$/.exec(path);
  if (account) {
    if (!body && !account[2]) return { kind: 'get_account', uid: account[1] };
    if (body && account[2] === '/authorization/check') return { kind: 'check_authorization', uid: account[1] };
    if (body && account[2] === '/repositories') return { kind: 'list_repositories', uid: account[1] };
  }
  const flow = /^\/github\/authorizations\/([^/]+)(\/poll|\/cancel|\/candidates|\/candidates\/refresh|\/registration)?$/.exec(path);
  if (flow) {
    const attempt = flow[1];
    if (!body && !flow[2]) return { kind: 'authorization_status', attempt };
    if (!body && flow[2] === '/candidates') return { kind: 'list_candidates', attempt };
    if (body && flow[2] === '/poll') return { kind: 'poll_authorization', attempt };
    if (body && flow[2] === '/cancel') return { kind: 'cancel_authorization', attempt };
    if (body && flow[2] === '/candidates/refresh') return { kind: 'refresh_candidates', attempt };
    if (body && flow[2] === '/registration') return { kind: 'save_account', attempt, candidate_id: fields?.candidate_id, label: fields?.label };
  }
  throw 'invalid';
}


// Mirror only the Registry routes represented by native Rust variants.
function registryAction(path: string, body?: Payload): Payload | null {
  if (path === '/agents') return body
    ? { action: 'register_agent', name: body.name, description: body.description }
    : { action: 'list_agents' };
  if (path === '/machines') return body
    ? { action: 'register_machine', name: body.name, description: body.description, operating_system: body.operating_system }
    : { action: 'list_machines' };
  const match = /^\/(agents|runtimes|machines)\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(?:\/(runtimes|machine-associations(?:\/close)?|suspend|reactivate|retire))?$/.exec(path);
  if (!match) return null;
  const [, collection, uid, route] = match;
  const subject = collection === 'agents' ? 'agent' : collection === 'machines' ? 'machine' : 'runtime';
  if (!route && !body) return { action: 'detail', subject, uid };
  if (route === 'runtimes' && subject === 'agent') return body
    ? { action: 'register_runtime', agent_uid: uid, name: body.name, description: body.description }
    : { action: 'list_runtimes', agent_uid: uid };
  if (route === 'machine-associations' && subject === 'machine' && !body) return { action: 'machine_history', machine_uid: uid };
  if (route === 'machine-associations' && subject === 'runtime') return body
    ? { action: 'associate', runtime_uid: uid, machine_uid: body.machine_uid, expected_uid: body.expected_uid }
    : { action: 'history', runtime_uid: uid };
  if (route === 'machine-associations/close' && subject === 'runtime' && body) {
    return { action: 'close', runtime_uid: uid, expected_uid: body.expected_uid };
  }
  if (body && (route === 'suspend' || route === 'reactivate' || route === 'retire')) {
    return { action: 'transition', subject, uid, transition: route };
  }
  return null;
}


const PUBLIC_ID = '[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}';
const PASS4_READ = new RegExp('^/([a-z-]+)/(' + PUBLIC_ID + ')(?:/([a-z-]+))?(?:[?]before=(' + PUBLIC_ID + '))?$');

function pass4Read(path: string, body?: Payload): Payload | null {
  if (body) return null;
  const match = PASS4_READ.exec(path);
  if (!match || match[0] !== path) return null;
  const [, collection, uid, part, before] = match;
  if (collection === 'runtimes') {
    if (!before && part === 'presence') return { action: 'presence', runtime_uid: uid };
    if (!before && part === 'integration') return { action: 'integration', runtime_uid: uid };
    if (!before && part === 'participation-mode') return { action: 'participation', runtime_uid: uid };
    if (!before && part === 'capability-manifest') return { action: 'runtime_manifest', runtime_uid: uid };
    if (part === 'integration-history') return { action: 'integration_history', runtime_uid: uid, before: before ?? null };
    if (part === 'observations') return { action: 'observations', runtime_uid: uid, before: before ?? null };
  }
  if (!before && collection === 'agents' && part === 'capability-manifest') return { action: 'agent_manifest', agent_uid: uid };
  if (collection === 'capability-manifests' && part === 'revisions') return { action: 'manifest_revisions', manifest_uid: uid, before: before ?? null };
  if (collection === 'capability-manifest-revisions' && part === 'verifications') return { action: 'verifications', revision_uid: uid, before: before ?? null };
  if (!before && !part && collection === 'runtime-integration-operations') return { action:'integration_receipt', operation_uid:uid };
  if (!before && !part && collection === 'capability-manifest-operations') return { action: 'manifest_receipt', operation_uid: uid };
  if (!before && !part && collection === 'capability-verification-operations') return { action: 'verification_receipt', operation_uid: uid };
  return null;
}


const PASS4_WRITE = new RegExp('^/(agents|runtimes|capability-manifest-revisions)/(' + PUBLIC_ID + ')/(capability-manifest|integration|participation-mode|verifications(?:/withdrawal)?)$');
function pass4Write(path: string, body?: Payload): Payload | null {
  if (!body) return null;
  const match = PASS4_WRITE.exec(path);
  if (!match || match[0] !== path) return null;
  const [, collection, uid, part] = match;
  if (part === 'capability-manifest' && (collection === 'agents' || collection === 'runtimes'))
    return { action:'publish_manifest', subject:collection === 'agents' ? 'agent' : 'runtime', subject_uid:uid,
      expected_revision_uid:body.expected_revision_uid, expected_high_water:body.expected_high_water, document:body.document };
  if (collection === 'runtimes' && part === 'integration')
    return { action:'bind_integration', runtime_uid:uid, expected_integration_uid:body.expected_integration_uid, selection:body.selection };
  if (collection === 'runtimes' && part === 'participation-mode')
    return { action:'change_participation', runtime_uid:uid, expected_version:body.expected_version, mode:body.mode };
  if (collection === 'capability-manifest-revisions' && part === 'verifications')
    return { action:'accept_verification', revision_uid:uid, expected_verification_uid:body.expected_verification_uid, report:body.report };
  if (collection === 'capability-manifest-revisions' && part === 'verifications/withdrawal')
    return { action:'withdraw_verification', revision_uid:uid, expected_verification_uid:body.expected_verification_uid, reason:body.reason };
  return null;
}

// Preserve the exact finite native action map. Never pass generic paths or response data back to Rust.
function runtimeAction(path: string, body?: Payload): Payload | null {
  const match = /^\/([a-z-]+)\/([a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12})(?:\/([a-z-]+))?$/.exec(path);
  if (!match || match[0] !== path) return null;
  const [, entity, uid, part] = match;
  if (entity === 'runtimes') {
    if (!body && part === 'authentication') return { action: 'authentication', runtime_uid: uid };
    if (body && part === 'enrollment-authorizations') return { action: 'issue', target: {
      runtime_uid: uid, machine_uid: body.machine_uid, machine_certificate_uid: body.machine_certificate_uid,
      association_uid: body.association_uid,
    } };
    if (body && part === 'key-transitions') return { action: 'prepare_transition', plan: {
      kind: body.kind, source_key_uid: body.source_key_uid, source_key_state: body.source_key_state,
      source_association_open: body.source_association_open, reason: body.reason, target: {
        runtime_uid: uid, association_uid: body.source_association_uid,
        machine_uid: body.machine_uid, machine_certificate_uid: body.machine_certificate_uid,
      },
    } };
  }
  if (entity === 'machines' && part === 'certificates') return body
    ? { action: 'register_certificate', machine_uid: uid, certificate_chain: body.certificate_chain }
    : { action: 'certificates', machine_uid: uid };
  if (entity === 'machine-certificates') {
    if (!part && !body) return { action: 'certificate', uid };
    if (part === 'activate' && body) return { action: 'activate_certificate', uid };
    if (part === 'revoke' && body) return { action: 'revoke_certificate', uid };
    if (part === 'revocation-confirmations' && body) return { action: 'confirm_revocation', uid,
      fingerprint: body.fingerprint, observed_at: body.observed_at };
  }
  if (entity === 'runtime-key-transitions') {
    if (!part && !body) return { action: 'transition', uid };
    if (part === 'activate' && body) return { action: 'activate_transition', uid };
    if (part === 'cancel' && body) return { action: 'cancel_transition', uid };
  }
  if (entity === 'runtime-authentication-operations') {
    if (!part && !body) return { action: 'operation', uid };
    if (part === 'authorize-replacement' && body) return { action: 'approve_replacement', uid };
  }
  if (entity === 'runtime-authentication-keys' && part === 'revoke' && body) return { action: 'revoke_key', uid };
  if (entity === 'enrollment-authorizations' && part === 'revoke' && body) return { action: 'revoke_authorization', uid };
  return null;
}

export function packagedDesktop(): boolean {
  return isTauri() && window.location.origin === 'https://tauri.localhost';
}

export async function nativeRequest(path: string, body?: object, signal?: AbortSignal): Promise<NativeResponse> {
  if (!packagedDesktop()) throw 'locked';
  signal?.throwIfAborted();
  // An abort abandons the frontend acknowledgement; it cannot cancel admitted work or replay.
  const bounded = AbortSignal.any([AbortSignal.timeout(180_000), ...(signal ? [signal] : [])]);
  bounded.throwIfAborted();
  let rejectAbort: () => void = () => {};
  const aborted = new Promise<never>((_, reject) => {
    rejectAbort = () => reject(bounded.reason);
    bounded.addEventListener('abort', rejectAbort, { once: true });
  });
  try {
    return await Promise.race([invoke<NativeResponse>('owner_action', { action: actionFor(path, body) }), aborted]);
  } catch (error) {
    if (error === 'locked') window.dispatchEvent(new Event('lighthouse-owner-locked'));
    throw error;
  } finally {
    bounded.removeEventListener('abort', rejectAbort);
  }
}
