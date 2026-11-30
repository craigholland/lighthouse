import { afterEach, describe, expect, it, vi } from 'vitest';
import { getProject, githubUrl, listProjects, ProjectApiError } from './projects';
import { alpha } from '../test/projects';

afterEach(() => vi.unstubAllGlobals());

describe('typed read-only Project API client', () => {
  it('retrieves and validates real-shaped lists using GET semantics', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify([alpha])));
    vi.stubGlobal('fetch', fetch);
    expect(await listProjects()).toEqual([alpha]);
    const [url, options] = fetch.mock.calls[0];
    expect(url).toMatch(/\/api\/projects$/);
    expect(options).not.toHaveProperty('method');
    expect(options.cache).toBe('no-store');
  });

  it('encodes the selected identifier in the detail request', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(alpha)));
    vi.stubGlobal('fetch', fetch);
    expect(await getProject('untrusted/id')).toEqual(alpha);
    expect(fetch.mock.calls[0][0]).toMatch(/untrusted%2Fid$/);
  });

  it.each([[404, 'not-found'], [503, 'database'], [500, 'unavailable'], [502, 'unavailable']])('handles HTTP %s without displaying an internal response body', async (status, kind) => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('private database path and traceback', { status: Number(status) })));
    await expect(listProjects()).rejects.toMatchObject({ kind });
    await expect(listProjects()).rejects.not.toThrow('private database');
  });

  it('maps a network failure to backend unavailable', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    await expect(listProjects()).rejects.toMatchObject({ kind: 'unavailable' });
  });

  it.each(['not json', '{}', '[{"uid":7}]'])('rejects an invalid response: %s', async response => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => new Response(response)));
    await expect(listProjects()).rejects.toBeInstanceOf(ProjectApiError);
    await expect(listProjects()).rejects.toMatchObject({ kind: 'invalid' });
  });

  it('does not relabel cancellation as a backend failure', async () => {
    const controller = new AbortController();
    controller.abort();
    const error = new DOMException('Aborted', 'AbortError');
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(error));
    await expect(listProjects(controller.signal)).rejects.toBe(error);
  });

  it.each(['9007199254740993', '9223372036854775807'])('retains exact decimal repository identity %s', async github_repository_id => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ ...alpha, github_repository_id }))));
    expect((await getProject(alpha.uid)).github_repository_id).toBe(github_repository_id);
  });

  it.each([9007199254740992, true, '0', '01', '-1', '1.0', '1e3', '9223372036854775808', ' 1', '1\n'])('rejects noncanonical or lossy repository identity %s', async github_repository_id => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ ...alpha, github_repository_id }))));
    await expect(getProject(alpha.uid)).rejects.toMatchObject({ kind: 'invalid' });
  });

  it('builds only GitHub URLs and rejects non owner/repository shapes', () => {
    expect(githubUrl('example/repo?x=#')).toBe('https://github.com/example/repo%3Fx%3D%23');
    expect(githubUrl('https://untrusted.example')).toBeNull();
    expect(githubUrl('/repo')).toBeNull();
  });
});
