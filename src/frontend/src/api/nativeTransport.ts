// Translate existing local client calls into a finite, native-owned operation set.
import { invoke, isTauri } from '@tauri-apps/api/core';

type Payload = Record<string, unknown>;
export interface NativeResponse { status: number; body: string; retryAfter: number | null }

function actionFor(path: string, body?: object): Payload {
  const fields = body as Payload | undefined;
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
