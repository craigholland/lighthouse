// Test fixture only: exercise the preexisting mock HTTP/CSRF expectations, never imported by the app.
export interface LocalConfiguration { configured: boolean; can_start: boolean; message: string; csrf_token: string }
export class LocalRequestError extends Error {
  constructor(public readonly status: number, public readonly code: string | null = null, public readonly retryAfter: number | null = null) {
    super('The local request could not be confirmed.');
  }
}
const base = '/api';
let csrf: string | null = null;
let mockedFetch: typeof fetch | undefined;

export async function localRequest(path: string, signal?: AbortSignal, body?: object, bootstrap = false): Promise<string> {
  if (!bootstrap && csrf === null) await sessionConfiguration(signal);
  const boundedSignal = AbortSignal.any([AbortSignal.timeout(75_000), ...(signal ? [signal] : [])]);
  try {
    const response = await fetch(`${base}${path}`, { method: body === undefined ? 'GET' : 'POST', signal: boundedSignal, cache: 'no-store', headers: { ...(csrf && !bootstrap ? { 'X-Lighthouse-CSRF': csrf } : {}), ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}) }, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
    if (!response.ok) {
      if (response.status === 403) csrf = null; // Rebootstrap on the next explicit action; never replay a POST.
      let code: unknown;
      try { code = (await response.json()).code; } catch { /* Never expose response bodies. */ }
      const retry = response.headers.get('Retry-After') ?? '';
      throw new LocalRequestError(response.status, typeof code === 'string' ? code : null, /^[1-9][0-9]{0,8}$/.test(retry) ? Number(retry) : null);
    }
    return await response.text();
  } catch (error) {
    if (signal?.aborted) throw error;
    if (error instanceof LocalRequestError) throw error;
    throw new LocalRequestError(0);
  }
}

export async function sessionConfiguration(signal?: AbortSignal): Promise<LocalConfiguration> {
  let data: unknown;
  try { data = JSON.parse(await localRequest('/github/configuration', signal, undefined, true)); }
  catch (error) { if (error instanceof LocalRequestError || signal?.aborted) throw error; throw new LocalRequestError(502); }
  if (!data || typeof data !== 'object') throw new LocalRequestError(502);
  const row = data as Record<string, unknown>;
  if (typeof row.configured !== 'boolean' || typeof row.can_start !== 'boolean' || typeof row.message !== 'string' || typeof row.csrf_token !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(row.csrf_token) || row.csrf_token.length !== 43) throw new LocalRequestError(502);
  csrf = row.csrf_token;
  return row as unknown as LocalConfiguration;
}


// Adapter for mocked fetch fixtures that predate the native IPC transport.
export async function fixtureRequest(path: string, body?: object, signal?: AbortSignal) {
  if (mockedFetch !== fetch) { mockedFetch = fetch; csrf = null; }
  if ((path === '/projects' || path.startsWith('/projects/') || path === '/repo-accounts' ||
      /^\/repo-accounts\/[^/]+$/.test(path)) && !body) {
    const response = await fetch(base + path, { signal, cache: 'no-store' });
    return { status: response.status, body: await response.text(), retryAfter: null };
  }
  try {
    const response = path === '/github/configuration'
      ? JSON.stringify(await sessionConfiguration(signal))
      : await localRequest(path, signal, body);
    return { status: 200, body: response, retryAfter: null };
  } catch (error) {
    if (error instanceof LocalRequestError)
      return { status: error.status, body: JSON.stringify({ code: error.code }), retryAfter: error.retryAfter };
    throw error;
  }
}
