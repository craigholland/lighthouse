import { parseRepoAccountJson, repoAccount, type RepoAccount } from './repoAccounts';
import { LocalRequestError, localRequest, sessionConfiguration } from './localSession';

export interface GithubConfiguration { configured: boolean; can_start: boolean; message: string }
export interface AuthorizationState {
  attempt_id: string;
  status: 'pending' | 'authorized' | 'denied' | 'expired' | 'cancelled' | 'failed' | 'completed';
  message: string; user_code: string | null; verification_uri: string | null;
  expires_in: number; next_poll_in: number; can_save: boolean;
  authorized_user: { id: string; login: string } | null; installation_url: string;
}
export interface Candidate { candidate_id: string; login: string; account_type: 'user' | 'organization'; repo_account_uid: string | null }
export interface AuthorizationCheck { state: 'completed' | 'attention' | 'not_checked' | 'unavailable'; message: string; checked_at: number | null }
export interface RegistrationResult { account: RepoAccount; already_registered: boolean; authorization: AuthorizationCheck; warning: string }
export class GithubApiError extends Error {
  constructor(public readonly status: number, message: string) { super(message); }
}
async function transport(path: string, signal?: AbortSignal, body?: object): Promise<unknown> {
  try {
    return parseRepoAccountJson(await localRequest(path, signal, body));
  } catch (error) {
    if (signal?.aborted) throw error;
    if (!(error instanceof LocalRequestError)) throw new GithubApiError(502, 'The backend returned an invalid authorization response.');
    const specific: Record<string, string> = {
      metadata_conflict: 'Stored account type conflicts with GitHub. An explicit metadata correction is needed before registration can complete.',
      registration_uncertain: 'Save could not be confirmed. This attempt is closed; check the stored account or reconnect before trying again.',
      credential_cleanup: 'Protected credential cleanup requires attention. Registration was not confirmed.',
      owner_cancelled: 'The Owner cancelled this action. Nothing was submitted.',
      busy: 'An operation is already in progress. Wait for its result.',
    };
    const messages: Record<number, string> = {
      403: 'The local session could not be validated. Reopen the form and try again.',
      409: 'Authorization or account evidence changed. Refresh eligible accounts or connect again.',
      410: 'The authorization attempt expired, was cancelled, or has already been used. Connect GitHub again.',
      413: 'The request is too large. Shorten the optional account label.',
      422: 'The registration request is invalid. Select an eligible account again.',
      503: 'GitHub, protected credential storage, or the selected database is unavailable. Registration was not confirmed. Retry after checking setup.',
    };
    throw new GithubApiError(error.status, error.code && Object.hasOwn(specific, error.code) && specific[error.code] || messages[error.status] || (error.status === 0 ? 'Cannot reach the Lighthouse backend. Retry when it is available.' : 'The GitHub operation could not be completed.'));
  }
}
function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new GithubApiError(502, 'The backend returned an invalid authorization response.');
  return value as Record<string, unknown>;
}
export async function githubConfiguration(signal?: AbortSignal): Promise<GithubConfiguration> {
  try { return await sessionConfiguration(signal); }
  catch (error) { if (signal?.aborted) throw error; throw new GithubApiError(error instanceof LocalRequestError ? error.status : 502, 'The backend configuration is unavailable or invalid.'); }
}
function state(value: unknown): AuthorizationState {
  const data = object(value);
  if (typeof data.attempt_id !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(data.attempt_id) || typeof data.status !== 'string' || !['pending', 'authorized', 'denied', 'expired', 'cancelled', 'failed', 'completed'].includes(data.status) || typeof data.message !== 'string' || typeof data.can_save !== 'boolean' || !Number.isSafeInteger(data.expires_in) || Number(data.expires_in) < 0 || Number(data.expires_in) > 900 || !Number.isSafeInteger(data.next_poll_in) || Number(data.next_poll_in) < 0 || (data.verification_uri !== null && data.verification_uri !== 'https://github.com/login/device') || (data.user_code !== null && typeof data.user_code !== 'string') || typeof data.installation_url !== 'string' || !/^https:\/\/github\.com\/apps\/[a-z0-9]+(?:-[a-z0-9]+)*\/installations\/new$/.test(data.installation_url)) throw new GithubApiError(502, 'The backend authorization state is invalid.');
  if (data.authorized_user !== null) { const user = object(data.authorized_user); if (typeof user.id !== 'string' || typeof user.login !== 'string') throw new GithubApiError(502, 'The backend user identity is invalid.'); }
  return data as unknown as AuthorizationState;
}
const attemptPath = (attempt: string) => `/github/authorizations/${encodeURIComponent(attempt)}`;
export async function startAuthorization(signal?: AbortSignal) { return state(await transport('/github/authorizations', signal, {})); }
export async function authorizationStatus(attempt: string, signal?: AbortSignal) { return state(await transport(attemptPath(attempt), signal)); }
export async function pollAuthorization(attempt: string, signal?: AbortSignal) { return state(await transport(`${attemptPath(attempt)}/poll`, signal, {})); }
export async function cancelAuthorization(attempt: string) { return state(await transport(`${attemptPath(attempt)}/cancel`, AbortSignal.timeout(5000), {})); }
export async function eligibleAccounts(attempt: string, refresh = false, signal?: AbortSignal): Promise<Candidate[]> {
  const data = object(await transport(`${attemptPath(attempt)}/candidates${refresh ? '/refresh' : ''}`, signal, refresh ? {} : undefined));
  if (!Array.isArray(data.candidates)) throw new GithubApiError(502, 'The backend candidate list is invalid.');
  return data.candidates.map(value => {
    const row = object(value);
    if (typeof row.candidate_id !== 'string' || !/^[A-Za-z0-9_-]{32}$/.test(row.candidate_id) || typeof row.login !== 'string' || (row.account_type !== 'user' && row.account_type !== 'organization') || (row.repo_account_uid !== null && typeof row.repo_account_uid !== 'string')) throw new GithubApiError(502, 'The backend candidate list is invalid.');
    return row as unknown as Candidate;
  });
}
export async function saveAccount(attempt: string, candidate: string, label: string, signal?: AbortSignal): Promise<RegistrationResult> {
  const data = object(await transport(`${attemptPath(attempt)}/registration`, signal, { candidate_id: candidate, label }));
  if (typeof data.already_registered !== 'boolean' || typeof data.warning !== 'string') throw new GithubApiError(502, 'The backend registration result is invalid.');
  return { account: repoAccount(data.account), already_registered: data.already_registered, authorization: check(data.authorization), warning: data.warning };
}
function check(value: unknown): AuthorizationCheck {
  const data = object(value);
  if (typeof data.state !== 'string' || !['completed', 'attention', 'not_checked', 'unavailable'].includes(data.state) || typeof data.message !== 'string' || (data.checked_at !== null && (typeof data.checked_at !== 'number' || !Number.isFinite(data.checked_at)))) throw new GithubApiError(502, 'The backend authorization check is invalid.');
  return data as unknown as AuthorizationCheck;
}
export async function checkAuthorization(account: string, signal?: AbortSignal) {
  await githubConfiguration(signal);
  return check(await transport(`/repo-accounts/${encodeURIComponent(account)}/authorization/check`, signal, {}));
}
