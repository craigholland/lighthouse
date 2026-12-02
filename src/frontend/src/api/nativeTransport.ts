// Translate existing local client calls into a finite, native-owned operation set.
import { invoke, isTauri } from '@tauri-apps/api/core';

type Payload = Record<string, unknown>;
export interface NativeResponse { status: number; body: string; retryAfter: number | null }

function actionFor(path: string, body?: object): Payload {
  const fields = body as Payload | undefined;
  const registry = registryAction(path, fields);
  if (registry) return { kind: 'registry', request: registry };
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
