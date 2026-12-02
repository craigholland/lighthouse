import { isCanonicalUid, isExternalIdentity } from './externalIdentity';
import { LocalRequestError, localRequest } from './localSession';
import { project, type Project } from './projects';

export interface RepositorySelection {
  github_repository_id: string; github_owner_id: string; name: string; full_name: string;
  description: string; private: boolean; already_registered: boolean; project_uid: string | null;
}
export interface ProjectRegistrationInput { repo_account_uid: string; github_repository_id: string; name: string; description: string }
// Interaction-only nonblank check mirrors Python 3.15 str.isspace, including
// U+0085/control separators and excluding JS trim's U+FEFF. Send original text;
// only the backend normalizes the persisted name.
export function hasProjectNameText(value: string): boolean {
  return /[^\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/u.test(value);
}
export class ProjectRegistrationError extends Error {
  constructor(public readonly code: string, message: string, public readonly uncertain = false, public readonly retryAfter: number | null = null) { super(message); }
}
const messages: Record<string, string> = {
  owner_cancelled: 'The Owner cancelled this action. Nothing was submitted.',
  account_not_found: 'This Repo Account is no longer available. Choose another account.',
  authorization_missing: 'Connect GitHub for this Repo Account before choosing a repository.',
  reconnect: 'GitHub access changed or expired. Review this account’s authorization.',
  authorization_unusable: 'GitHub access could not be verified. Review this account’s authorization.',
  unconfigured: 'GitHub connection setup is unavailable. Review Repo Account settings.',
  repository_inaccessible: 'This repository is no longer accessible through the selected account. Refresh and choose an eligible repository.',
  repository_archived: 'This repository is now archived. Choose another repository.',
  duplicate_repository: 'This repository is already registered as a Project. Refresh to view its registration.',
  provider_rate_limited: 'GitHub is rate limited. Wait before refreshing or saving again.',
  provider_unavailable: 'GitHub is unavailable. Your draft is retained; try again after it recovers.',
  provider_invalid_response: 'GitHub repository access could not be verified. Refresh after the provider recovers.',
  credential_store: 'Protected GitHub access is unavailable. Review Repo Account settings.',
  credential_storage_unavailable: 'Protected GitHub access could not be read. Review Repo Account settings.',
  storage_unavailable: 'Storage could not confirm the result. Check registered Projects before considering another Save.',
};
function failure(error: unknown, saving: boolean): ProjectRegistrationError {
  if (!(error instanceof LocalRequestError)) return new ProjectRegistrationError('invalid_response', 'The backend returned an invalid Project response. Check Projects before saving again.', saving);
  const code = error.code && Object.hasOwn(messages, error.code) ? error.code : error.status === 403 ? 'session' : [400, 413, 415, 422].includes(error.status) ? 'invalid_request' : error.status === 0 ? 'network' : 'unavailable';
  const fallback = code === 'session' ? 'The local session changed. Try the action again.' : code === 'invalid_request' ? 'The request is invalid or too large. Check the Project fields.' : 'Cannot confirm the backend result. Check Projects and try again after it recovers.';
  return new ProjectRegistrationError(code, messages[code] ?? fallback, saving && (code === 'storage_unavailable' || code === 'network' || code === 'unavailable'), error.retryAfter);
}
async function request<T>(path: string, body: object, validate: (value: unknown) => T, saving: boolean, signal?: AbortSignal): Promise<T> {
  try { return validate(JSON.parse(await localRequest(path, signal, body))); }
  catch (error) { if (signal?.aborted) throw error; throw failure(error, saving); }
}
export function discoverRepositories(accountUid: string, signal?: AbortSignal): Promise<RepositorySelection[]> {
  return request(`/repo-accounts/${encodeURIComponent(accountUid)}/repositories`, {}, value => {
    const rows = (value as { repositories?: unknown } | null)?.repositories;
    if (!Array.isArray(rows)) throw new Error('Invalid selection collection');
    const seen = new Set<string>();
    return rows.map(value => {
      if (!value || typeof value !== 'object') throw new Error('Invalid selection');
      const row = value as Record<string, unknown>;
      if (!isExternalIdentity(row.github_repository_id) || !isExternalIdentity(row.github_owner_id) || !['name', 'full_name', 'description'].every(key => typeof row[key] === 'string') || typeof row.private !== 'boolean' || typeof row.already_registered !== 'boolean' || (row.project_uid !== null && !isCanonicalUid(row.project_uid)) || (row.already_registered !== (row.project_uid !== null)) || seen.has(row.github_repository_id)) throw new Error('Invalid selection');
      seen.add(row.github_repository_id);
      return row as unknown as RepositorySelection;
    });
  }, false, signal);
}
export function registerProject(input: ProjectRegistrationInput, signal?: AbortSignal): Promise<Project> {
  if (!isCanonicalUid(input.repo_account_uid) || !isExternalIdentity(input.github_repository_id)) return Promise.reject(new ProjectRegistrationError('invalid_request', 'Choose a valid account and repository before saving.'));
  // Explicit field construction prevents presentation-only full names from entering Save.
  return request('/projects', { repo_account_uid: input.repo_account_uid, github_repository_id: input.github_repository_id, name: input.name, description: input.description }, value => {
    const saved = project(value);
    if (!isCanonicalUid(saved.uid) || saved.repo_account_uid !== input.repo_account_uid || saved.github_repository_id !== input.github_repository_id || saved.description !== input.description) throw new Error('Inconsistent persisted result');
    return saved;
  }, true, signal);
}
