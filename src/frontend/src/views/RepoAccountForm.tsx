import { useEffect, useRef, useState, type MouseEvent } from 'react';
import { isTauri } from '@tauri-apps/api/core';
import { openUrl } from '@tauri-apps/plugin-opener';
import { authorizationStatus, cancelAuthorization, eligibleAccounts, githubConfiguration, GithubApiError, pollAuthorization, saveAccount, startAuthorization, type AuthorizationState, type Candidate, type GithubConfiguration, type RegistrationResult } from '../api/github';

export function RepoAccountForm({ cancel, saved, viewAccount }: { cancel: (message?: string) => void; saved: (result: RegistrationResult) => void; viewAccount: (uid: string) => void }) {
  const [label, setLabel] = useState('');
  const labelInput = useRef<HTMLInputElement>(null);
  const [configuration, setConfiguration] = useState<GithubConfiguration | null>(null);
  const [flow, setFlow] = useState<AuthorizationState | null>(null);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [candidateState, setCandidateState] = useState<'idle' | 'loading' | 'ready' | 'error'>('idle');
  const [selection, select] = useState('');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [expiresAt, setExpiresAt] = useState(0);
  const [now, setNow] = useState(Date.now());
  const attempt = useRef<string | null>(null);
  const completed = useRef(false);
  const mounted = useRef(true);
  const request = useRef<AbortController | null>(null);
  const polling = useRef(false);
  const abandoned = useRef(false);
  const starting = useRef(false);

  useEffect(() => {
    mounted.current = true;
    labelInput.current?.focus();
    const controller = new AbortController();
    githubConfiguration(controller.signal).then(value => { if (!controller.signal.aborted) setConfiguration(value); }).catch(() => { if (!controller.signal.aborted) setError('GitHub connection setup could not be loaded. Reopen this form after checking the backend.'); });
    return () => {
      mounted.current = false;
      controller.abort();
      request.current?.abort();
      if (attempt.current && !completed.current) void cancelAuthorization(attempt.current).catch(() => {});
    };
  }, []);

  const remaining = flow ? Math.max(0, Math.ceil((expiresAt - now) / 1000)) : 0;
  function observe(value: AuthorizationState) {
    if (!mounted.current || attempt.current !== value.attempt_id) return;
    setFlow(value); setNow(Date.now()); setExpiresAt(Date.now() + value.expires_in * 1000);
  }
  useEffect(() => {
    if (!flow || !['pending', 'authorized'].includes(flow.status)) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [flow?.attempt_id, flow?.status]);

  async function refreshCandidates(refresh = false) {
    if (!attempt.current) return;
    setCandidates([]); setCandidateState('loading'); select(''); setBusy('candidates'); setError('');
    const id = attempt.current;
    const controller = new AbortController(); request.current = controller;
    try {
      const values = await eligibleAccounts(id, refresh, controller.signal);
      if (mounted.current && attempt.current === id && !controller.signal.aborted) { setCandidates(values); setCandidateState('ready'); }
    } catch (reason) { if (mounted.current && !controller.signal.aborted) { setError((reason as Error).message); setCandidateState('error'); } }
    finally { if (mounted.current) setBusy(''); }
  }
  useEffect(() => { if (flow?.status === 'authorized') void refreshCandidates(); }, [flow?.attempt_id, flow?.status]);

  async function poll() {
    if (!attempt.current || polling.current) return;
    polling.current = true;
    const controller = new AbortController(); request.current = controller; setError('');
    try { observe(await pollAuthorization(attempt.current, controller.signal)); }
    catch (reason) { if (mounted.current && !controller.signal.aborted) setError((reason as Error).message); }
    finally { polling.current = false; }
  }
  useEffect(() => {
    if (flow?.status !== 'pending' || error || remaining <= 0) return;
    const timer = setTimeout(() => { void poll(); }, Math.min(flow.next_poll_in, remaining) * 1000);
    return () => clearTimeout(timer);
  }, [flow, error, remaining <= 0]);

  async function connect() {
    request.current?.abort();
    abandoned.current = false;
    setBusy('starting'); setError(''); setFlow(null); setCandidateState('idle'); setCandidates([]); select('');
    const controller = new AbortController(); request.current = controller;
    try {
      const configuration = await githubConfiguration(controller.signal);
      if (!mounted.current || controller.signal.aborted) return;
      setConfiguration(configuration);
      if (!configuration.can_start) throw new Error('GitHub connection setup requires attention before starting authorization.');
      if (attempt.current) await discard(attempt.current);
      attempt.current = null;
      if (!mounted.current || abandoned.current || controller.signal.aborted) return;
      // Keep this bounded request alive solely to receive/cancel an issued ID
      // after Cancel/navigation. A lost transport still relies on server expiry.
      starting.current = true;
      const value = await startAuthorization();
      starting.current = false;
      if (!mounted.current || abandoned.current) { void discard(value.attempt_id).catch(() => {}); return; }
      attempt.current = value.attempt_id;
      observe(value);
    } catch (reason) { if (mounted.current && !controller.signal.aborted) setError((reason as Error).message); }
    finally { starting.current = false; if (mounted.current) setBusy(''); }
  }
  async function discard(id: string): Promise<AuthorizationState | null> {
    try { return await cancelAuthorization(id); }
    catch (reason) {
      if (reason instanceof GithubApiError && reason.status === 410) return null;
      if (reason instanceof GithubApiError && reason.status === 403) {
        await githubConfiguration();
        try { return await cancelAuthorization(id); }
        catch (retry) { if (retry instanceof GithubApiError && retry.status === 410) return null; throw retry; }
      }
      throw reason;
    }
  }
  async function abandon() {
    abandoned.current = true;
    request.current?.abort();
    let message: string | undefined = starting.current ? 'Authorization startup is still settling. The draft was discarded; any returned attempt will be cancelled.' : undefined;
    if (attempt.current) {
      try { const result = await discard(attempt.current); if (result?.status === 'completed') message = 'Save had already completed. The stored account list has been refreshed.'; }
      catch { message = 'Backend cancellation could not be confirmed. The local draft was discarded; the server attempt expires automatically.'; }
      attempt.current = null;
    }
    cancel(message);
  }
  async function save() {
    if (!attempt.current || !selection) return;
    setBusy('saving'); setError('');
    const controller = new AbortController(); request.current = controller;
    try {
      const result = await saveAccount(attempt.current, selection, label, controller.signal);
      completed.current = true;
      if (mounted.current) saved(result);
    } catch (reason) {
      if (mounted.current && !controller.signal.aborted) {
        setError((reason as Error).message);
        try {
          const status = await authorizationStatus(attempt.current);
          observe(status);
          if (status.status === 'completed') {
            const recovered = await saveAccount(attempt.current, selection, label, controller.signal);
            completed.current = true;
            if (mounted.current) { setError(''); saved(recovered); }
          }
        } catch { /* Preserve recovery context without reporting success. */ }
      }
    } finally { if (mounted.current) setBusy(''); }
  }
  const chosen = candidates.find(value => value.candidate_id === selection);
  const canSave = configuration?.can_start && flow?.status === 'authorized' && flow.can_save && candidateState === 'ready' && remaining > 0 && selection && !busy && !completed.current;

  function external(event: MouseEvent<HTMLAnchorElement>, url: string) {
    if (isTauri()) { event.preventDefault(); void openUrl(url).catch(() => setError('Could not open the system browser.')); }
  }
  return <section className="repo-account-view" aria-labelledby="add-repo-account-title">
    <p className="field-label">SETTINGS / REPO ACCOUNT</p>
    <h1 id="add-repo-account-title" className="mt-4 text-3xl font-semibold tracking-tight text-slate-100">Add Repo Account</h1>
    <p className="mt-3 text-sm text-slate-400">Authorize GitHub access, then choose one repository-owning account.</p>
    <form className="detail-card mt-6" aria-labelledby="add-repo-account-title" onSubmit={event => { event.preventDefault(); if (canSave) void save(); }}>
      <section className="account-form-section" aria-labelledby="provider-title">
        <h2 id="provider-title" className="field-label text-slate-400">PROVIDER</h2>
        <div className="provider-value"><span className="text-sm font-medium text-slate-200">GitHub</span><span className="coming-soon">FIXED PROVIDER</span></div>
      </section>
      <section className="account-form-section">
        <label htmlFor="account-label" className="block text-sm font-medium text-slate-200">Account label <span className="font-normal text-slate-400">(optional)</span></label>
        <input ref={labelInput} id="account-label" name="account-label" className="account-label-input" type="text" placeholder="Personal or Work" value={label} onChange={event => setLabel(event.target.value)} aria-describedby="account-label-help" autoComplete="off" disabled={busy === 'saving'} />
        <p id="account-label-help" className="mt-2 text-xs leading-5 text-slate-400">A display label only. GitHub account identity comes from verified GitHub responses.</p>
      </section>
      <section className="account-form-section" aria-labelledby="authorization-title">
        <h2 id="authorization-title" className="text-sm font-medium text-slate-200">GitHub authorization</h2>
        <p className="mt-3 text-sm leading-6 text-slate-400">Authorize as a GitHub user, then select an accessible individual or organization repository owner. These may be different accounts.</p>
        <button type="button" className={configuration?.can_start ? 'action-button mt-4' : 'disabled-button mt-4'} disabled={!configuration?.can_start || !!busy || flow?.status === 'pending' && remaining > 0} onClick={() => void connect()} aria-describedby="authorization-setup">{flow && (flow.status !== 'pending' || remaining <= 0) ? 'Connect GitHub again' : 'Connect GitHub'}</button>
        <p id="authorization-setup" className="mt-2 text-xs leading-5 text-slate-400">{configuration?.message || 'Loading GitHub connection configuration…'}</p>
        {busy === 'starting' && !flow && <p role="status" className="mt-4 text-sm text-slate-300">Starting GitHub authorization…</p>}
        {flow && <div className="authorization-state" role="status">
          <p>{remaining <= 0 && ['pending', 'authorized'].includes(flow.status) ? 'Authorization attempt expired. Connect GitHub again.' : flow.message}</p>
          {['pending', 'authorized'].includes(flow.status) && <p className="mt-2 text-xs text-slate-400">Expires in {remaining} seconds.</p>}
          {flow.status === 'pending' && remaining > 0 && flow.verification_uri === 'https://github.com/login/device' && <div className="mt-4">
            <p className="text-xs text-slate-400">Enter this code on GitHub:</p><p className="my-3 font-mono text-2xl tracking-widest text-teal-200">{flow.user_code}</p>
            <a className="repository-link mt-0" href={flow.verification_uri} target="_blank" rel="noopener noreferrer" onClick={event => external(event, flow.verification_uri!)}>Open GitHub in your browser</a><p className="mt-2 break-all text-xs text-slate-400">{flow.verification_uri}</p>
          </div>}
          {flow.authorized_user && <p className="mt-3 text-sm text-slate-300">Authorized user: {flow.authorized_user.login}</p>}
        </div>}
        {flow?.status === 'authorized' && remaining > 0 && <div className="mt-5">
          {candidateState === 'ready' && candidates.length ? <fieldset disabled={!!busy}><legend className="mb-3 text-sm font-medium text-slate-200">Select one repository owner</legend>{candidates.map(candidate => <label key={candidate.candidate_id} className="account-choice">
            <input type="radio" name="repo-owner" value={candidate.candidate_id} checked={selection === candidate.candidate_id} onChange={() => select(candidate.candidate_id)} />
            <span className="min-w-0"><span className="block break-words text-sm text-slate-200">{candidate.login}</span><span className="block text-xs text-slate-400">{candidate.account_type === 'user' ? 'Personal account' : 'Organization'}{candidate.repo_account_uid ? ' · Already registered' : ''}</span></span>
          </label>)}</fieldset> : <p className="text-sm leading-6 text-slate-300">{candidateState === 'error' ? 'Eligible accounts could not be loaded. Retry the account refresh; no empty result was confirmed.' : candidateState !== 'ready' ? 'Loading eligible accounts…' : 'No accessible Lighthouse GitHub App installations were found. User authorization alone does not grant repository access.'}</p>}
          {!candidates.length && candidateState === 'ready' && <a className="repository-link" href={flow.installation_url} target="_blank" rel="noopener noreferrer" onClick={event => external(event, flow.installation_url)}>Open GitHub App installation page</a>}
          <button type="button" className="cancel-button mt-4 block" disabled={!!busy} onClick={() => void refreshCandidates(true)}>Refresh eligible accounts</button>
          {chosen?.repo_account_uid && <div className="mt-4 text-xs leading-5 text-slate-400"><p>Already registered. Save Account will replace its authorization binding; stored login, type and label stay unchanged.</p><button type="button" className="mt-2 rounded text-teal-300 underline" disabled={!!busy} onClick={() => viewAccount(chosen.repo_account_uid!)}>View existing account</button></div>}
        </div>}
      </section>
      {error && <div role="alert" className="mt-4 text-sm leading-6 text-amber-300">{error}{flow?.status === 'pending' && remaining > 0 && <button type="button" className="cancel-button ml-3" onClick={() => void poll()}>Check again</button>}</div>}
      {flow?.status === 'completed' && !completed.current && <button type="button" className="action-button mt-4" disabled={!!busy} onClick={() => void save()}>Recover saved account</button>}
      <div className="pt-5">
        <p id="save-account-help" className="text-xs leading-5 text-slate-400">Save requires an unexpired authorization, one verified eligible owner, and protected credential storage. Account metadata alone does not establish ongoing authorization.</p>
        <div className="mt-5 flex justify-end gap-3"><button type="button" className="cancel-button" disabled={busy === 'saving'} onClick={() => void abandon()}>Cancel</button><button type="submit" className={canSave ? 'action-button' : 'disabled-button'} disabled={!canSave} aria-describedby="save-account-help">{busy === 'saving' ? 'Saving account…' : 'Save Account'}</button></div>
      </div>
    </form>
  </section>;
}
