import { repoAccount } from './repoAccounts';
import { desktopFailure, desktopInvoke } from './desktopNative';
import { isExternalIdentity } from './externalIdentity';
import { desktopCommands, type DesktopGithubConfiguration as GithubConfiguration, type DesktopAuthorizationState as AuthorizationState,
  type DesktopAccountCandidate as Candidate, type DesktopAuthorizationCheck as AuthorizationCheck,
  type DesktopAccountRegistration as RegistrationResult } from './desktopContracts';
export type { DesktopGithubConfiguration as GithubConfiguration, DesktopAuthorizationState as AuthorizationState,
  DesktopAccountCandidate as Candidate, DesktopAuthorizationCheck as AuthorizationCheck,
  DesktopAccountRegistration as RegistrationResult } from './desktopContracts';

export class GithubApiError extends Error {
  constructor(public readonly status: number, message: string) { super(message); }
}
async function transport(command: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<unknown> {
  try { return await desktopInvoke(command, args, signal); }
  catch (error) {
    if (signal?.aborted) throw error;
    const failure = desktopFailure(error);
    const code = failure?.code;
    const specific: Record<string, string> = {
      metadata_conflict: 'Stored account type conflicts with GitHub. An explicit metadata correction is needed.',
      credential_cleanup: 'Protected credential cleanup requires attention. Registration was not confirmed.',
      busy: 'An operation is already in progress. Wait for its result.',
    };
    if (failure?.outcome_unknown) throw new GithubApiError(503, 'The result could not be confirmed. Check the stored account or reconnect before trying again.');
    const status = code === 'unknown_attempt' || code === 'inactive_attempt' ? 410
      : code === 'busy' ? 409 : code === 'invalid_input' ? 422 : 503;
    throw new GithubApiError(status, code && Object.hasOwn(specific, code) ? specific[code]
      : status === 410 ? 'The authorization attempt expired, was cancelled, or has already been used. Connect GitHub again.'
      : failure?.detail ?? 'The native Backend is unavailable.');
  }
}
function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new GithubApiError(502, 'The backend returned an invalid authorization response.');
  return value as Record<string, unknown>;
}
export async function githubConfiguration(signal?: AbortSignal): Promise<GithubConfiguration> {
  const value = object(await transport(desktopCommands.configuration, {}, signal));
  if (typeof value.configured !== 'boolean' || typeof value.can_start !== 'boolean' || typeof value.message !== 'string')
    throw new GithubApiError(502, 'The native Backend configuration is invalid.');
  return value as unknown as GithubConfiguration;
}
function state(value: unknown): AuthorizationState {
  const data = object(value);
  if (typeof data.attempt_id !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(data.attempt_id) || typeof data.status !== 'string' || !['pending', 'authorized', 'denied', 'expired', 'cancelled', 'failed', 'completed'].includes(data.status) || typeof data.message !== 'string' || typeof data.can_save !== 'boolean' || !Number.isSafeInteger(data.expires_in) || Number(data.expires_in) < 0 || Number(data.expires_in) > 900 || !Number.isSafeInteger(data.next_poll_in) || Number(data.next_poll_in) < 0 || (data.verification_uri !== null && data.verification_uri !== 'https://github.com/login/device') || (data.user_code !== null && typeof data.user_code !== 'string') || typeof data.installation_url !== 'string' || !/^https:\/\/github\.com\/apps\/[a-z0-9]+(?:-[a-z0-9]+)*\/installations\/new$/.test(data.installation_url)) throw new GithubApiError(502, 'The backend authorization state is invalid.');
  if (data.authorized_user !== null) { const user = object(data.authorized_user); if (!isExternalIdentity(user.id) || typeof user.login !== 'string') throw new GithubApiError(502, 'The backend user identity is invalid.'); }
  return data as unknown as AuthorizationState;
}
export async function startAuthorization(signal?: AbortSignal) { return state(await transport(desktopCommands.start, {}, signal)); }
export async function authorizationStatus(attempt: string, signal?: AbortSignal) { return state(await transport(desktopCommands.status, { attemptId: attempt }, signal)); }
export async function pollAuthorization(attempt: string, signal?: AbortSignal) { return state(await transport(desktopCommands.poll, { attemptId: attempt }, signal)); }
export async function cancelAuthorization(attempt: string) { return state(await transport(desktopCommands.cancel, { attemptId: attempt })); }
export async function eligibleAccounts(attempt: string, refresh = false, signal?: AbortSignal): Promise<Candidate[]> {
  const data = await transport(refresh ? desktopCommands.refreshCandidates : desktopCommands.candidates, { attemptId: attempt }, signal);
  if (!Array.isArray(data)) throw new GithubApiError(502, 'The backend candidate list is invalid.');
  return data.map(value => {
    const row = object(value);
    if (typeof row.candidate_id !== 'string' || !/^[A-Za-z0-9_-]{32}$/.test(row.candidate_id) || typeof row.login !== 'string' || (row.account_type !== 'user' && row.account_type !== 'organization') || (row.repo_account_uid !== null && typeof row.repo_account_uid !== 'string')) throw new GithubApiError(502, 'The backend candidate list is invalid.');
    return row as unknown as Candidate;
  });
}
export async function saveAccount(attempt: string, candidate: string, label: string, signal?: AbortSignal): Promise<RegistrationResult> {
  const data = object(await transport(desktopCommands.registerAccount, { attemptId: attempt, candidateId: candidate, label }, signal));
  if (typeof data.already_registered !== 'boolean' || typeof data.warning !== 'string') throw new GithubApiError(502, 'The backend registration result is invalid.');
  return { account: repoAccount(data.account), already_registered: data.already_registered, authorization: check(data.authorization), warning: data.warning };
}
function check(value: unknown): AuthorizationCheck {
  const data = object(value);
  if (typeof data.state !== 'string' || !['completed', 'attention', 'not_checked', 'unavailable'].includes(data.state) || typeof data.message !== 'string' || (data.checked_at !== null && (typeof data.checked_at !== 'number' || !Number.isFinite(data.checked_at)))) throw new GithubApiError(502, 'The backend authorization check is invalid.');
  return data as unknown as AuthorizationCheck;
}
export async function checkAuthorization(account: string, signal?: AbortSignal) {
  return check(await transport(desktopCommands.checkAuthorization, { repoAccountUid: account }, signal));
}
