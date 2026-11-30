import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { alpha } from '../test/projects';

let api: typeof import('./projectRegistration');
const configuration = { configured: true, can_start: true, message: 'Ready', csrf_token: 'c'.repeat(43) };
const row = { github_repository_id: '9007199254740993', github_owner_id: '9223372036854775807', name: 'alpha_repo', full_name: 'synthetic/alpha_repo', description: '', private: true, already_registered: false, project_uid: null };
const input = { repo_account_uid: alpha.repo_account_uid, github_repository_id: alpha.github_repository_id, name: alpha.name, description: alpha.description };
const json = (value: unknown, status = 200, headers?: HeadersInit) => new Response(JSON.stringify(value), { status, headers });
beforeEach(async () => { vi.resetModules(); api = await import('./projectRegistration'); });
afterEach(() => vi.unstubAllGlobals());

describe('protected Project transport', () => {
  it('shares the existing CSRF cache with GitHub and uses bounded no-store POSTs', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(json(configuration)).mockResolvedValueOnce(json({ repositories: [row] })).mockResolvedValueOnce(json(alpha, 201));
    vi.stubGlobal('fetch', fetch);
    await (await import('./github')).githubConfiguration();
    expect(await api.discoverRepositories('account/uid')).toEqual([row]);
    expect(await api.registerProject(input)).toEqual(alpha);
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(fetch.mock.calls[1][0]).toMatch(/repo-accounts\/account%2Fuid\/repositories$/);
    for (const [, options] of fetch.mock.calls.slice(1)) {
      expect(options).toMatchObject({ method: 'POST', cache: 'no-store', headers: { 'X-Lighthouse-CSRF': configuration.csrf_token, 'Content-Type': 'application/json' } });
      expect(options.signal).toBeInstanceOf(AbortSignal);
    }
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({});
    expect(JSON.parse(fetch.mock.calls[2][1].body)).toEqual(input);
  });

  it.each(['9007199254740993', '9223372036854775807'])('preserves repository identity %s in discovery, Save and returned model', async id => {
    const saved = { ...alpha, github_repository_id: id };
    const fetch = vi.fn().mockResolvedValueOnce(json(configuration)).mockResolvedValueOnce(json({ repositories: [{ ...row, github_repository_id: id }] })).mockResolvedValueOnce(json(saved, 201));
    vi.stubGlobal('fetch', fetch);
    const rows = await api.discoverRepositories(input.repo_account_uid);
    const result = await api.registerProject({ ...input, github_repository_id: rows[0].github_repository_id });
    expect(result.github_repository_id).toBe(id);
    expect(JSON.parse(fetch.mock.calls[2][1].body).github_repository_id).toBe(id);
  });

  it.each([null, {}, { repositories: [null] }, { repositories: [{ ...row, github_repository_id: 9007199254740992 }] }, { repositories: [{ ...row, github_owner_id: '9223372036854775808' }] }, { repositories: [{ ...row, github_repository_id: '1\n' }] }, { repositories: [{ ...row, private: 'false' }] }, { repositories: [{ ...row, already_registered: true }] }, { repositories: [row, row] }])('rejects invalid or incomplete selection responses', async value => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(json(configuration)).mockResolvedValueOnce(json(value)));
    await expect(api.discoverRepositories(input.repo_account_uid)).rejects.toMatchObject({ code: 'invalid_response', uncertain: false });
  });

  it.each(['authorization_missing', 'reconnect', 'authorization_unusable', 'repository_inaccessible', 'repository_archived', 'duplicate_repository', 'provider_unavailable', 'provider_invalid_response', 'credential_store', 'credential_storage_unavailable'])('translates known failure %s without exposing server text', async code => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(json(configuration)).mockResolvedValueOnce(json({ code, detail: 'private-secret-path' }, 409)));
    await expect(api.registerProject(input)).rejects.toMatchObject({ code, uncertain: false });
  });

  it('reports backoff but never retries automatically', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(json(configuration)).mockResolvedValueOnce(json({ code: 'provider_rate_limited', detail: 'secret' }, 503, { 'Retry-After': '120' }));
    vi.stubGlobal('fetch', fetch);
    await expect(api.discoverRepositories(input.repo_account_uid)).rejects.toMatchObject({ code: 'provider_rate_limited', retryAfter: 120 });
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it.each([json({ code: 'storage_unavailable', detail: 'secret' }, 503), new Response('private malformed success'), json({ ...alpha, github_repository_id: '999' }, 201), new Response('private server exception', { status: 500 })])('holds ambiguous Save acknowledgements for reconciliation', async response => {
    const fetch = vi.fn().mockResolvedValueOnce(json(configuration)).mockResolvedValueOnce(response);
    vi.stubGlobal('fetch', fetch);
    await expect(api.registerProject(input)).rejects.toMatchObject({ uncertain: true });
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('distinguishes uncertain network Save from a discovery failure', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(json(configuration)).mockRejectedValue(new TypeError('private-network-error'));
    vi.stubGlobal('fetch', fetch);
    await expect(api.discoverRepositories(input.repo_account_uid)).rejects.toMatchObject({ code: 'network', uncertain: false });
    await expect(api.registerProject(input)).rejects.toMatchObject({ code: 'network', uncertain: true });
  });

  it('invalidates stale CSRF and reboots only on a later explicit action', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(json(configuration)).mockResolvedValueOnce(json({}, 403)).mockResolvedValueOnce(json({ ...configuration, csrf_token: 'd'.repeat(43) })).mockResolvedValueOnce(json({ repositories: [] }));
    vi.stubGlobal('fetch', fetch);
    await expect(api.discoverRepositories(input.repo_account_uid)).rejects.toMatchObject({ code: 'session' });
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(await api.discoverRepositories(input.repo_account_uid)).toEqual([]);
    expect(fetch.mock.calls[3][1].headers['X-Lighthouse-CSRF']).toBe('d'.repeat(43));
  });

  it('preserves caller cancellation and never exposes the cancellation error', async () => {
    const controller = new AbortController();
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(json(configuration)).mockImplementationOnce(async (_path, options) => { controller.abort(); throw options.signal.reason; }));
    await expect(api.discoverRepositories(input.repo_account_uid, controller.signal)).rejects.toBeDefined();
    expect(controller.signal.aborted).toBe(true);
  });
  it('rejects malformed outbound identities before any request', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    for (const id of ['01', '9223372036854775808', '1\n']) await expect(api.registerProject({ ...input, github_repository_id: id })).rejects.toMatchObject({ code: 'invalid_request', uncertain: false });
    await expect(api.registerProject({ ...input, repo_account_uid: 'not-a-uuid' })).rejects.toMatchObject({ code: 'invalid_request' });
    expect(fetch).not.toHaveBeenCalled();
  });
  it('never renders unknown error codes as text or inherited object properties', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(json(configuration)).mockResolvedValueOnce(json({ code: 'constructor', detail: 'private-token' }, 503)));
    try { await api.registerProject(input); throw new Error('Expected rejection'); }
    catch (error) { expect(error).toMatchObject({ code: 'unavailable', uncertain: true }); expect(String(error)).not.toMatch(/private-token|function Object/); }
  });
  it('accepts authoritative Python-normalized names without JavaScript trim assumptions', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(json(configuration)).mockResolvedValueOnce(json({ ...alpha, name: 'Desk' }, 201)));
    expect(await api.registerProject({ ...input, name: '\u0085Desk\u0085' })).toMatchObject({ name: 'Desk' });
  });
  it('matches Python 3.15 whitespace for nonblank interaction checks without normalizing the payload', () => {
    expect(api.hasProjectNameText('\u0085\u001c\u3000')).toBe(false);
    expect(api.hasProjectNameText('\ufeff')).toBe(true);
    expect(api.hasProjectNameText('\u0085Desk\u0085')).toBe(true);
  });
});
