import { beforeEach, describe, expect, it, vi } from 'vitest';
import { invoke } from '@tauri-apps/api/core';
import { getProject, githubUrl, listProjects } from './projects';
import { alpha } from '../test/projects';

vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn() }));
const ipc = vi.mocked(invoke);
beforeEach(() => { ipc.mockReset(); });

describe('native Project reads', () => {
  it('defaults the workspace to ACTIVE and keeps ALL explicit for readback', async () => {
    ipc.mockResolvedValue([alpha]);
    expect(await listProjects()).toEqual([alpha]);
    await listProjects(undefined, 'ALL');
    expect(ipc.mock.calls).toEqual([['list_projects', { state: 'ACTIVE' }], ['list_projects', { state: 'ALL' }]]);
  });
  it('returns an inactive UID lookup with the original exact repository ID', async () => {
    ipc.mockResolvedValue({ ...alpha, state: 'INACTIVE' });
    expect(await getProject(alpha.uid)).toMatchObject({ state: 'INACTIVE', github_repository_id: '9007199254740993' });
    expect(ipc).toHaveBeenCalledWith('get_project', { projectUid: alpha.uid });
  });
  it.each([9007199254740992, '0', '01', '1e3', '9223372036854775808'])('rejects noncanonical identity %s', async id => {
    ipc.mockResolvedValue({ ...alpha, github_repository_id: id });
    await expect(getProject(alpha.uid)).rejects.toMatchObject({ kind: 'invalid' });
  });
  it('distinguishes absence from backend failure and never dispatches an aborted read', async () => {
    ipc.mockRejectedValueOnce({ code: 'project_not_found', detail: 'missing', outcome_unknown: false, retry_after: null });
    await expect(getProject(alpha.uid)).rejects.toMatchObject({ kind: 'not-found' });
    ipc.mockRejectedValueOnce(new Error('private path'));
    await expect(listProjects()).rejects.toMatchObject({ kind: 'unavailable' });
    const controller = new AbortController(); controller.abort();
    await expect(listProjects(controller.signal)).rejects.toBe(controller.signal.reason);
    expect(ipc).toHaveBeenCalledTimes(2);
  });
  it('builds only Github owner/repository links', () => {
    expect(githubUrl('example/repo?x=#')).toBe('https://github.com/example/repo%3Fx%3D%23');
    expect(githubUrl('https://untrusted.example')).toBeNull();
  });
});
