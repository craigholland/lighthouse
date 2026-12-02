import { useEffect, useRef, useState } from 'react';

export type RegistryWrite = (request: (signal: AbortSignal) => Promise<unknown>) => Promise<boolean>;
export type Evidence<T> = { phase: 'idle' | 'loading' | 'error' } | { phase: 'ready'; value: T };

/** Ignore late results after identity/revision changes and while the workspace is locked. */
export function useRuntimeEvidence<T>(uid: string | null, revision: number, read: (signal: AbortSignal) => Promise<T>): Evidence<T> {
  const [snapshot, setSnapshot] = useState<{ key: string; data: Evidence<T> } | null>(null);
  const current = useRef(read);
  current.current = read;
  const token = uid === null ? null : uid + ':' + revision;
  useEffect(() => {
    if (token === null) return;
    const control = new AbortController();
    current.current(control.signal).then(value => {
      if (!control.signal.aborted) setSnapshot({ key: token, data: { phase: 'ready', value } });
    }).catch(() => {
      if (!control.signal.aborted) setSnapshot({ key: token, data: { phase: 'error' } });
    });
    return () => control.abort();
  }, [token]);
  if (token === null) return { phase: 'idle' };
  return snapshot?.key === token ? snapshot.data : { phase: 'loading' };
}

export const label = (value: string) => value.replaceAll('_', ' ');
export const elapsed = (value: string) => Date.parse(value) <= Date.now();
