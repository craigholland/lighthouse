import { beforeEach, describe, expect, it, vi } from 'vitest';
import { invoke } from '@tauri-apps/api/core';
import { discoverRepositories, hasProjectNameText, registerProject } from './projectRegistration';
import { alpha } from '../test/projects';

vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn() }));
const ipc = vi.mocked(invoke);
beforeEach(() => { ipc.mockReset(); });
const row = { github_repository_id: alpha.github_repository_id, github_owner_id: '9223372036854775807', name: 'alpha_repo', full_name: 'synthetic/alpha_repo', description: '', private: true, already_registered: false, project_uid: null, project_state: null };
const input = { repo_account_uid: alpha.repo_account_uid, github_repository_id: alpha.github_repository_id, name: alpha.name, description: alpha.description };

describe('native Project registration', () => {
  it('preserves exact repository identity and submits only the selected inputs', async () => {
    ipc.mockResolvedValueOnce([row]).mockResolvedValueOnce(alpha);
    expect(await discoverRepositories(input.repo_account_uid)).toEqual([row]);
    expect(await registerProject(input)).toEqual(alpha);
    expect(ipc.mock.calls).toEqual([
      ['discover_repositories', { repoAccountUid: input.repo_account_uid }], ['register_project', { input }],
    ]);
  });
  it('exposes inactive discovery as the same registered Project, not another Save candidate', async () => {
    const inactive = { ...row, already_registered: true, project_uid: alpha.uid, project_state: 'INACTIVE' };
    ipc.mockResolvedValueOnce([inactive]).mockResolvedValueOnce([{ ...inactive, project_state: null }]);
    expect(await discoverRepositories(input.repo_account_uid)).toEqual([inactive]);
    await expect(discoverRepositories(input.repo_account_uid)).rejects.toMatchObject({ code: 'invalid_response' });
  });
  it('preserves unknown Save and definite busy separately, with no automatic replay', async () => {
    const nativeFailure = { detail: 'fixed', retry_after: null };
    ipc.mockRejectedValueOnce({ ...nativeFailure, code: 'unavailable', outcome_unknown: true })
      .mockRejectedValueOnce({ ...nativeFailure, code: 'busy', outcome_unknown: false });
    await expect(registerProject(input)).rejects.toMatchObject({ uncertain: true });
    await expect(registerProject(input)).rejects.toMatchObject({ code: 'busy', uncertain: false });
    expect(ipc).toHaveBeenCalledTimes(2);
  });
  it('retains provider backoff and does not resubmit a mismatched result', async () => {
    ipc.mockRejectedValueOnce({ code: 'provider_rate_limited', detail: 'fixed', outcome_unknown: false, retry_after: 120 })
      .mockResolvedValueOnce({ ...alpha, github_repository_id: '999' });
    await expect(discoverRepositories(input.repo_account_uid)).rejects.toMatchObject({ retryAfter: 120 });
    await expect(registerProject(input)).rejects.toMatchObject({ uncertain: true });
    expect(ipc).toHaveBeenCalledTimes(2);
  });
  it('rejects a noncanonical ID before IPC and preserves Python whitespace behavior', async () => {
    await expect(registerProject({ ...input, github_repository_id: '01' })).rejects.toMatchObject({ code: 'invalid_request' });
    expect(ipc).not.toHaveBeenCalled();
    expect(hasProjectNameText('\u0085\u001c\u3000')).toBe(false);
    expect(hasProjectNameText('\ufeff')).toBe(true);
  });
});
