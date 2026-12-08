import { beforeEach, describe, expect, it, vi } from 'vitest';
import { invoke } from '@tauri-apps/api/core';
import { getRepoAccount, listRepoAccounts } from './repoAccounts';
import { organization, personal } from '../test/repoAccounts';

vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn() }));
const ipc = vi.mocked(invoke);
beforeEach(() => { ipc.mockReset(); });

describe('native Repo Account reads', () => {
  it('retains exact decimals and uses only named commands', async () => {
    ipc.mockResolvedValueOnce([personal, organization]).mockResolvedValueOnce(personal);
    expect(await listRepoAccounts()).toEqual([personal, organization]);
    expect(await getRepoAccount(personal.uid)).toEqual(personal);
    expect(ipc.mock.calls).toEqual([['list_repo_accounts', {}], ['get_repo_account', { repoAccountUid: personal.uid }]]);
  });
  it('keeps empty success distinct from failed or malformed responses', async () => {
    ipc.mockResolvedValueOnce([]).mockRejectedValueOnce(new Error('private path')).mockResolvedValueOnce([{ ...personal, github_id: 9007199254740992 }]);
    await expect(listRepoAccounts()).resolves.toEqual([]);
    await expect(listRepoAccounts()).rejects.toMatchObject({ kind: 'unavailable' });
    await expect(listRepoAccounts()).rejects.toMatchObject({ kind: 'invalid' });
  });
});
