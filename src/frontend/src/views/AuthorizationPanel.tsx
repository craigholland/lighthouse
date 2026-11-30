import { useEffect, useState } from 'react';
import { checkAuthorization, type AuthorizationCheck } from '../api/github';

export function AuthorizationPanel({ uid, initial, reconnect }: { uid: string; initial?: AuthorizationCheck; reconnect: () => void }) {
  const [state, setState] = useState<AuthorizationCheck>(initial || { state: 'not_checked', message: 'Authorization not checked. Stored metadata alone does not establish GitHub access.', checked_at: null });
  const [busy, setBusy] = useState(false);
  const [request, setRequest] = useState<AbortController | null>(null);
  useEffect(() => () => request?.abort(), [request]);
  async function check() {
    const controller = new AbortController(); setRequest(controller); setBusy(true);
    try { const value = await checkAuthorization(uid, controller.signal); if (!controller.signal.aborted) setState(value); }
    catch { if (!controller.signal.aborted) setState({ state: 'unavailable', message: 'Authorization could not be checked. Check the backend and GitHub setup, then retry.', checked_at: null }); }
    finally { if (!controller.signal.aborted) setBusy(false); }
  }
  return <section className="detail-card mt-5" aria-labelledby="connection-heading">
    <h2 id="connection-heading" className="field-label">GITHUB AUTHORIZATION</h2>
    <p role="status" className="mt-3 text-sm leading-6 text-slate-300">{busy ? 'Checking GitHub authorization…' : state.message}</p>
    {state.checked_at !== null && <p className="mt-2 text-xs text-slate-400">Last successful check: {new Date(state.checked_at * 1000).toLocaleString()}</p>}
    <div className="mt-4 flex flex-wrap gap-3"><button type="button" className="action-button" disabled={busy} onClick={() => void check()}>Check authorization</button><button type="button" className="cancel-button" disabled={busy} onClick={reconnect}>Reconnect GitHub</button></div>
  </section>;
}
