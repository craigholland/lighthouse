import type { RepoAccount } from '../api/repoAccounts';

export const personal: RepoAccount = {
  uid: '00000000-0000-4000-8000-000000000001', github_id: '9007199254740993',
  login: 'synthetic-user', account_type: 'user', label: 'Synthetic Personal',
};
export const organization: RepoAccount = {
  uid: '00000000-0000-4000-8000-000000000002', github_id: '9223372036854775807',
  login: 'synthetic-organization', account_type: 'organization', label: '',
};

// Production API IDs are JSON integers, not quoted display strings.
export function accountJson(account: RepoAccount): string {
  return JSON.stringify(account).replace(`"github_id":"${account.github_id}"`, `"github_id":${account.github_id}`);
}
