import { invoke } from '@tauri-apps/api/core';
import type { DesktopFailure } from './desktopContracts';

export function desktopFailure(value: unknown): DesktopFailure | null {
  if (!value || typeof value !== 'object') return null;
  const { code, detail, outcome_unknown, retry_after } = value as Partial<DesktopFailure>;
  if (typeof code !== 'string' || typeof detail !== 'string' || typeof outcome_unknown !== 'boolean' ||
      (retry_after !== null && (typeof retry_after !== 'number' || !Number.isSafeInteger(retry_after) || retry_after < 1))) return null;
  return { code, detail, outcome_unknown, retry_after };
}

/** Abort guards presentation only; the native operation has its own finite deadline. */
export async function desktopInvoke(command: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<unknown> {
  signal?.throwIfAborted();
  const value = await invoke(command, args);
  signal?.throwIfAborted();
  return value;
}
