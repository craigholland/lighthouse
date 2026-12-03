// Narrow local requests via the packaged native bridge. No HTTP/browser fallback.
import { nativeRequest } from './nativeTransport';

export interface LocalConfiguration { configured: boolean; can_start: boolean; message: string }
export interface PendingOwnerOperation { uid: string; kind: "manifest" | "verification" | "participation" | "integration" }
export class LocalRequestError extends Error {
  constructor(public readonly status: number, public readonly code: string | null = null, public readonly retryAfter: number | null = null, public readonly operation: PendingOwnerOperation | null = null) {
    super('The local request could not be confirmed.');
  }
}

export async function localRequest(path: string, signal?: AbortSignal, body?: object): Promise<string> {
  try {
    const response = await nativeRequest(path, body, signal);
    if (response.status < 200 || response.status >= 300) {
      let code: unknown;
      let pending: PendingOwnerOperation | null = null;
      try {
        const value = JSON.parse(response.body);
        code = value.code;
        if (code === 'owner_operation_unconfirmed' && typeof value.operation_uid === 'string' &&
            /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(value.operation_uid) &&
            ['manifest','verification','participation','integration'].includes(value.receipt_kind))
          pending = { uid:value.operation_uid, kind:value.receipt_kind };
      } catch { /* No raw errors. */ }
      throw new LocalRequestError(response.status, typeof code === 'string' ? code : null, response.retryAfter, pending);
    }
    return response.body;
  } catch (error) {
    if (signal?.aborted || error instanceof LocalRequestError) throw error;
    if (error === 'cancelled') throw new LocalRequestError(403, 'owner_cancelled');
    if (error === 'locked') throw new LocalRequestError(401);
    if (error === 'invalid') throw new LocalRequestError(422);
    if (error === 'unavailable') throw new LocalRequestError(503);
    throw new LocalRequestError(0);
  }
}

export async function sessionConfiguration(signal?: AbortSignal): Promise<LocalConfiguration> {
  let data: unknown;
  try { data = JSON.parse(await localRequest('/github/configuration', signal)); }
  catch (error) { if (error instanceof LocalRequestError || signal?.aborted) throw error; throw new LocalRequestError(502); }
  if (!data || typeof data !== 'object') throw new LocalRequestError(502);
  const row = data as Record<string, unknown>;
  if (typeof row.configured !== 'boolean' || typeof row.can_start !== 'boolean' || typeof row.message !== 'string') throw new LocalRequestError(502);
  return { configured: row.configured, can_start: row.can_start, message: row.message };
}
