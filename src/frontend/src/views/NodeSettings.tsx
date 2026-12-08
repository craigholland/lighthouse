import { useEffect, useRef, useState } from 'react';
import { getNodeStatus, setNodeMode, type NodeMode, type NodeStatus } from '../api/nodeAdministration';

export function NodeSettings() {
  const [status, setStatus] = useState<NodeStatus>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const pending = useRef(false);

  useEffect(() => {
    let current = true;
    getNodeStatus()
      .then(value => { if (current) setStatus(value); })
      .catch(() => { if (current) setError('Node status is unavailable. Process state is unknown.'); })
      .finally(() => { if (current) setBusy(false); });
    return () => { current = false; };
  }, []);

  async function update(mode?: NodeMode) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      setStatus(await (mode ? setNodeMode(mode) : getNodeStatus()));
    } catch {
      setStatus(undefined);
      setError(mode
        ? 'Mode change unconfirmed. Refresh Node status before retrying.'
        : 'Node status is unavailable. Process state is unknown.');
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  return <section className="detail-card mt-5 space-y-3" aria-label="Node operation">
    <h2>Node operation</h2>
    <p>These controls pause or enable participation. Use Compose to start or stop the Node.</p>
    <p>Desired mode: {status?.desired_mode ?? 'Unavailable'}</p>
    {status && <>
      <p>Readiness: {status.ready ? 'Ready' : 'Not ready'}. {status.detail}</p>
      <p>PostgreSQL: {status.postgres_ready ? 'Ready' : 'Not verified'}; Redis: {status.redis_ready ? 'Ready' : 'Not verified'}; interfaces: {status.interfaces_ready ? 'Ready' : 'Not verified'}.</p>
    </>}
    {error && <p role="alert">{error}</p>}
    <button type="button" disabled={busy} onClick={() => void update()}>Refresh Node status</button>{' '}
    {status?.desired_mode && <button type="button" disabled={busy}
      onClick={() => void update(status.desired_mode === 'ENABLED' ? 'SUSPENDED' : 'ENABLED')}>
      {status.desired_mode === 'ENABLED' ? 'Suspend Node participation' : 'Enable Node participation'}
    </button>}
  </section>;
}
