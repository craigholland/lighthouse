import { desktopFailure, desktopInvoke } from './desktopNative';
import { desktopCommands, type DesktopRepoAccount as RepoAccount } from './desktopContracts';
import { isExternalIdentity } from './externalIdentity';
export type { DesktopRepoAccount as RepoAccount } from './desktopContracts';

export class RepoAccountApiError extends Error {
  constructor(public readonly kind: 'unavailable' | 'database' | 'not-found' | 'invalid', message: string) {
    super(message);
  }
}

const invalid = () => new RepoAccountApiError('invalid', 'The native Backend returned an invalid Repo Account response.');

async function request(command: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<unknown> {
  try { return await desktopInvoke(command, args, signal); }
  catch (error) {
    if (signal?.aborted) throw error;
    if (desktopFailure(error)?.code === 'account_not_found') throw new RepoAccountApiError('not-found', 'This Repo Account could not be found.');
    throw new RepoAccountApiError('unavailable', 'The native Backend could not load Repo Account information.');
  }
}

export function repoAccount(value: unknown): RepoAccount {
  if (typeof value !== 'object' || value === null) throw invalid();
  const row = value as Record<string, unknown>;
  if (!['uid', 'login', 'label'].every(key => typeof row[key] === 'string') ||
      !isExternalIdentity(row.github_id) ||
      (row.account_type !== 'user' && row.account_type !== 'organization')) throw invalid();
  return row as unknown as RepoAccount;
}

export async function listRepoAccounts(signal?: AbortSignal): Promise<RepoAccount[]> {
  const result = await request(desktopCommands.listRepoAccounts, {}, signal);
  if (!Array.isArray(result)) throw invalid();
  return result.map(repoAccount);
}

export async function getRepoAccount(uid: string, signal?: AbortSignal): Promise<RepoAccount> {
  return repoAccount(await request(desktopCommands.getRepoAccount, { repoAccountUid: uid }, signal));
}
