import { beforeEach, describe, expect, it, vi } from 'vitest';
import { invoke } from '@tauri-apps/api/core';
import { cancelAuthorization, eligibleAccounts, githubConfiguration, pollAuthorization, saveAccount, startAuthorization } from './github';
import { configured, pending, candidate, registration } from '../test/github';

vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn() }));
const ipc = vi.mocked(invoke);
beforeEach(() => { ipc.mockReset(); });

describe('native GitHub workflow', () => {
  it('uses named commands without browser credentials', async () => {
    ipc.mockResolvedValueOnce(configured).mockResolvedValue(pending);
    await expect(githubConfiguration()).resolves.toEqual(configured);
    await startAuthorization(); await pollAuthorization(pending.attempt_id); await cancelAuthorization(pending.attempt_id);
    expect(ipc.mock.calls).toEqual([
      ['get_github_configuration', {}], ['start_github_authorization', {}],
      ['poll_github_authorization', { attemptId: pending.attempt_id }],
      ['cancel_github_authorization', { attemptId: pending.attempt_id }],
    ]);
  });
  it('submits only the retained opaque selection and label', async () => {
    ipc.mockResolvedValueOnce([candidate]).mockResolvedValueOnce(registration);
    expect(await eligibleAccounts(pending.attempt_id)).toEqual([candidate]);
    expect(await saveAccount(pending.attempt_id, candidate.candidate_id, 'Work')).toEqual(registration);
    expect(ipc).toHaveBeenLastCalledWith('register_repo_account', { attemptId: pending.attempt_id, candidateId: candidate.candidate_id, label: 'Work' });
  });
  it.each([{ ...pending, verification_uri: 'https://untrusted.example' }, { ...pending, installation_url: 'https://github.com/apps/../settings' }, { ...pending, authorized_user: { id: 10, login: 'fixture' } }])('rejects unsafe public response fields', async value => {
    ipc.mockResolvedValue(value);
    await expect(startAuthorization()).rejects.toThrow(/invalid/);
  });
  it('does not retry a Save when native transport reports an unknown outcome', async () => {
    ipc.mockRejectedValue({ code: 'registration_uncertain', detail: 'hidden', outcome_unknown: true, retry_after: null });
    await expect(saveAccount(pending.attempt_id, candidate.candidate_id, 'Work')).rejects.toMatchObject({ message: expect.stringMatching(/could not be confirmed/) });
    expect(ipc).toHaveBeenCalledTimes(1);
  });
});
