import { afterEach, describe, expect, it, vi } from 'vitest';
import { getRepoAccount, listRepoAccounts, RepoAccountApiError } from './repoAccounts';
import { accountJson, organization, personal } from '../test/repoAccounts';

afterEach(() => vi.unstubAllGlobals());

describe('typed read-only Repo Account client', () => {
  it('reads a real-shaped list with exact large integer identity and GET/no-store semantics', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(`[${accountJson(personal)},${accountJson(organization)}]`));
    vi.stubGlobal('fetch', fetch);
    const signal = new AbortController().signal;
    expect(await listRepoAccounts(signal)).toEqual([personal, organization]);
    const [url, options] = fetch.mock.calls[0];
    expect(url).toMatch(/\/api\/repo-accounts$/);
    expect(options).toMatchObject({ signal, cache: 'no-store' });
    expect(options).not.toHaveProperty('method');
  });

  it('retrieves details and encodes the selected UUID path component', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(accountJson(personal)));
    vi.stubGlobal('fetch', fetch);
    expect(await getRepoAccount('untrusted/id')).toEqual(personal);
    expect(fetch.mock.calls[0][0]).toMatch(/untrusted%2Fid$/);
  });

  it('keeps a valid empty list distinct from unavailable storage', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('[]')));
    expect(await listRepoAccounts()).toEqual([]);
  });

  it.each([[404, 'not-found'], [503, 'database'], [500, 'unavailable']])('sanitizes HTTP %s errors', async (status, kind) => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('private path / traceback', { status: Number(status) })));
    await expect(listRepoAccounts()).rejects.toMatchObject({ kind });
    await expect(listRepoAccounts()).rejects.not.toThrow('private path');
  });

  it('maps network failure and preserves cancellation', async () => {
    const error = new TypeError('Failed to fetch');
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(error));
    await expect(listRepoAccounts()).rejects.toMatchObject({ kind: 'unavailable' });
    const controller = new AbortController();
    controller.abort();
    await expect(listRepoAccounts(controller.signal)).rejects.toBe(error);
  });

  it.each(['not json', '{}', '[null]', '[{"uid":7}]', `[${JSON.stringify(personal)}]`, `[${accountJson(personal).replace('9007199254740993', '0')}]`, `[${accountJson(personal).replace('"user"', '["user"]')}]`])('rejects invalid records instead of fabricating them: %s', async body => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => new Response(body)));
    await expect(listRepoAccounts()).rejects.toBeInstanceOf(RepoAccountApiError);
    await expect(listRepoAccounts()).rejects.toMatchObject({ kind: 'invalid' });
  });
});
