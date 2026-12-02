import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cancelAuthorization, eligibleAccounts, githubConfiguration, pollAuthorization, saveAccount, startAuthorization } from './github';
import { configured, pending, candidate, registration } from '../test/github';
import { accountJson, personal } from '../test/repoAccounts';

const network = vi.fn();
beforeEach(async () => {
  vi.stubGlobal('fetch', network); network.mockReset();
  network.mockResolvedValueOnce(new Response(JSON.stringify(configured)));
  await githubConfiguration(); network.mockClear();
});
afterEach(() => vi.unstubAllGlobals());

describe('GitHub local API client', () => {
  it('obtains configuration without persisting or sending a prior CSRF token', async () => {
    network.mockResolvedValueOnce(new Response(JSON.stringify(configured)));
    expect(await githubConfiguration()).toEqual({
      configured: configured.configured, can_start: configured.can_start, message: configured.message,
    });
    expect(network.mock.calls[0][1]).toMatchObject({ method: 'GET', cache: 'no-store', headers: {} });
    expect(localStorage.length).toBe(0); expect(sessionStorage.length).toBe(0);
  });
  it('starts and polls through protected JSON POST with no credentials in the browser request', async () => {
    network.mockImplementation(async () => new Response(JSON.stringify(pending)));
    await startAuthorization(); await pollAuthorization(pending.attempt_id); await cancelAuthorization(pending.attempt_id);
    for (const [, options] of network.mock.calls) {
      expect(options).toMatchObject({ method: 'POST', cache: 'no-store', body: '{}', headers: { 'Content-Type': 'application/json', 'X-Lighthouse-CSRF': configured.csrf_token } });
      expect(options.headers).not.toHaveProperty('Authorization');
    }
  });
  it('reads candidates with CSRF and submits only opaque selection plus label', async () => {
    network.mockResolvedValueOnce(new Response(JSON.stringify({ candidates: [candidate] })));
    expect(await eligibleAccounts(pending.attempt_id)).toEqual([candidate]);
    expect(network.mock.calls[0][1].method).toBe('GET');
    const response = JSON.stringify(registration).replace(JSON.stringify(personal), accountJson(personal));
    network.mockResolvedValueOnce(new Response(response));
    expect(await saveAccount(pending.attempt_id, candidate.candidate_id, 'Work')).toEqual(registration);
    expect(JSON.parse(network.mock.calls[1][1].body)).toEqual({ candidate_id: candidate.candidate_id, label: 'Work' });
  });
  it('rejects unsafe verification and installation URLs', async () => {
    for (const value of [{ ...pending, verification_uri: 'https://untrusted.example' }, { ...pending, installation_url: 'https://github.com/apps/../settings' }, { ...pending, authorized_user: { id: 10, login: 'fixture' } }]) {
      network.mockResolvedValueOnce(new Response(JSON.stringify(value)));
      await expect(startAuthorization()).rejects.toThrow(/invalid/);
    }
  });
  it('sanitizes errors instead of exposing raw provider/credential response text', async () => {
    network.mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'fixture-private-access-token' }), { status: 503 }));
    await expect(startAuthorization()).rejects.not.toThrow('fixture-private-access-token');
    network.mockResolvedValueOnce(new Response(JSON.stringify({ code: 'metadata_conflict', detail: 'fixture-private' }), { status: 409 }));
    await expect(startAuthorization()).rejects.toThrow(/Stored account type conflicts/);
  });
  it('preserves cancellation and maps invalid JSON/network errors', async () => {
    network.mockResolvedValueOnce(new Response('not JSON'));
    await expect(startAuthorization()).rejects.toThrow(/invalid/);
    network.mockRejectedValueOnce(new TypeError('fixture-private'));
    await expect(startAuthorization()).rejects.toThrow(/Cannot reach/);
    const controller = new AbortController(); controller.abort();
    const error = new DOMException('Aborted', 'AbortError'); network.mockRejectedValueOnce(error);
    await expect(startAuthorization(controller.signal)).rejects.toBe(error);
  });
});
