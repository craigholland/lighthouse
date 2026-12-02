import { localRequest, LocalRequestError } from './localSession';
export interface RepoAccount {
  uid: string;
  // Decimal text preserves the API's integer token beyond JavaScript's safe range.
  github_id: string;
  login: string;
  account_type: 'user' | 'organization';
  label: string;
}

export class RepoAccountApiError extends Error {
  constructor(public readonly kind: 'unavailable' | 'database' | 'not-found' | 'invalid', message: string) {
    super(message);
  }
}

const invalid = () => new RepoAccountApiError('invalid', 'The backend returned an invalid Repo Account response.');

async function request(path: string, signal?: AbortSignal): Promise<unknown> {
  let response: string;
  try {
    response = await localRequest(path, signal);
  } catch (error) {
    if (signal?.aborted) throw error;
    if (error instanceof LocalRequestError && error.status === 404) throw new RepoAccountApiError('not-found', 'This Repo Account could not be found.');
    if (error instanceof LocalRequestError && error.status === 503) throw new RepoAccountApiError('database', 'The Repo Account database is unavailable or invalid. Check that its schema has been explicitly initialized, then retry.');
    if (error instanceof LocalRequestError && error.status > 0) throw new RepoAccountApiError('unavailable', 'The backend could not load Repo Account information. Please retry.');
    throw new RepoAccountApiError('unavailable', 'Cannot reach the Lighthouse backend. Check that it is running, then retry.');
  }
  try {
    return parseRepoAccountJson(response);
  } catch (error) {
    if (signal?.aborted) throw error;
    throw invalid();
  }
}

export function parseRepoAccountJson(text: string): unknown {
  return JSON.parse(text, (key: string, value: unknown, context?: { source?: string }) => {
      if (key !== 'github_id') return value;
      if (typeof value !== 'number' || !Number.isInteger(value) || value <= 0) throw invalid();
      // Modern WebView2/Node expose the original numeric token. Older engines
      // may read safe IDs, but must fail rather than round a larger identity.
      const digits = context?.source ?? (Number.isSafeInteger(value) ? String(value) : '');
      if (!/^[1-9]\d*$/.test(digits)) throw invalid();
      return digits;
  });
}

export function repoAccount(value: unknown): RepoAccount {
  if (typeof value !== 'object' || value === null) throw invalid();
  const row = value as Record<string, unknown>;
  if (!['uid', 'login', 'label'].every(key => typeof row[key] === 'string') ||
      typeof row.github_id !== 'string' || !/^[1-9]\d*$/.test(row.github_id) ||
      (row.account_type !== 'user' && row.account_type !== 'organization')) throw invalid();
  return row as unknown as RepoAccount;
}

export async function listRepoAccounts(signal?: AbortSignal): Promise<RepoAccount[]> {
  const result = await request('/repo-accounts', signal);
  if (!Array.isArray(result)) throw invalid();
  return result.map(repoAccount);
}

export async function getRepoAccount(uid: string, signal?: AbortSignal): Promise<RepoAccount> {
  return repoAccount(await request(`/repo-accounts/${encodeURIComponent(uid)}`, signal));
}
