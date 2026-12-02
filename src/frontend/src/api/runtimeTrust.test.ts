import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { invoke, isTauri } from '@tauri-apps/api/core';
import { nativeRequest } from './nativeTransport';
import { runtimeTrust } from './runtimeTrust';

vi.unmock('./nativeTransport');
vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn(), isTauri: vi.fn() }));
const runtime = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const machine = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const leaf = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const original = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';

describe('native-only Runtime request transport', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(isTauri).mockReturnValue(true);
    vi.stubGlobal('window', { location: { origin: 'https://tauri.localhost' }, dispatchEvent: vi.fn() });
  });
  afterEach(() => vi.unstubAllGlobals());

  it('sends finite native Runtime intents without WebView-owned replacement proposal bytes', async () => {
    vi.mocked(invoke).mockResolvedValue({ status: 200, body: '{}', retryAfter: null });
    await runtimeTrust.approveReplacement(original, new AbortController().signal);
    expect(invoke).toHaveBeenCalledExactlyOnceWith('owner_action', { action: {
      kind: 'runtime', request: { action: 'approve_replacement', uid: original },
    } });
    await expect(nativeRequest('/runtime-authentication-operations/' + original + '/authorize-replacement?alias=1', {}))
      .rejects.toBe('invalid');
    await expect(nativeRequest('/runtime/v1/sessions', {})).rejects.toBe('invalid');
    await expect(nativeRequest('/runtimes/' + runtime + '/authentication\n')).rejects.toBe('invalid');
    expect(invoke).toHaveBeenCalledTimes(1);
  });

  it('projects only nonsecret native receipt data into the WebView result', async () => {
    vi.mocked(invoke).mockResolvedValue({
      status: 200, retryAfter: null, body: JSON.stringify({
        uid: original, expires_at: '2099-12-02T00:00:00Z', transition_uid: null,
        clipboard_status: 'copied', credential: 'synthetic extra not part of the public receipt',
      }),
    });
    const result = await runtimeTrust.issue(runtime, {
      machine_uid: machine, machine_certificate_uid: leaf, association_uid: original,
    }, new AbortController().signal);
    expect(result).toEqual({ uid: original, expires_at: '2099-12-02T00:00:00Z', transition_uid: null, clipboard_status: 'copied' });
    expect(invoke).toHaveBeenCalledWith('owner_action', { action: { kind: 'runtime', request: {
      action: 'issue', target: {
        runtime_uid: runtime, machine_uid: machine, machine_certificate_uid: leaf, association_uid: original,
      },
    } } });
  });

  it('refuses ordinary browser execution with no HTTP fallback', async () => {
    vi.mocked(isTauri).mockReturnValue(false);
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    await expect(runtimeTrust.authentication(runtime, new AbortController().signal)).rejects.toMatchObject({ status: 401 });
    expect(invoke).not.toHaveBeenCalled();
    expect(fetch).not.toHaveBeenCalled();
  });
});
