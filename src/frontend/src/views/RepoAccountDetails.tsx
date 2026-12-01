import { useEffect, useState } from 'react';
import { getRepoAccount, RepoAccountApiError, type RepoAccount } from '../api/repoAccounts';
import { StatePanel } from '../components/StatePanel';
import { AuthorizationPanel } from './AuthorizationPanel';
import type { AuthorizationCheck } from '../api/github';

type State = { status: 'loading' } | { status: 'ready'; account: RepoAccount } | { status: 'error'; error: Error };

export function RepoAccountDetails({ uid, initialAuthorization, reconnect }: { uid: string; initialAuthorization?: AuthorizationCheck; reconnect: () => void }) {
  const [state, setState] = useState<State>({ status: 'loading' });
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setState({ status: 'loading' });
    getRepoAccount(uid, controller.signal).then(account => {
      if (!controller.signal.aborted) setState({ status: 'ready', account });
    }).catch(error => {
      if (!controller.signal.aborted) setState({ status: 'error', error });
    });
    return () => controller.abort();
  }, [uid, attempt]);

  if (state.status === 'loading') return <StatePanel title="Loading Repo Account…">Retrieving stored account information.</StatePanel>;
  if (state.status === 'error') return <StatePanel title={state.error instanceof RepoAccountApiError && state.error.kind === 'not-found' ? 'Repo Account not found' : 'Unable to load Repo Account'} action={() => retry(value => value + 1)}>{state.error.message}</StatePanel>;

  const account = state.account;
  return <article className="project-details">
    <p className="field-label">SETTINGS / REPO ACCOUNT</p>
    <h1 className="project-title mt-4">{account.label || account.login}</h1>
    <p className="mt-3 text-sm text-slate-400">Stored GitHub repository-owner metadata</p>
    <div className="detail-card mt-7 border-amber-700/30 text-sm leading-6 text-slate-300">Stored account metadata does not establish active GitHub authorization. Use the authorization check below to verify current access.</div>
    <dl className="detail-card mt-5 grid gap-6 sm:grid-cols-2">
      {account.label && <div><dt className="field-label">DISPLAY LABEL</dt><dd className="mt-3 break-words text-sm">{account.label}</dd></div>}
      <div><dt className="field-label">GITHUB LOGIN</dt><dd className="mt-3 break-words text-sm">{account.login}</dd></div>
      <div><dt className="field-label">ACCOUNT TYPE</dt><dd className="mt-3 text-sm">{account.account_type === 'user' ? 'Individual' : 'Organization'}</dd></div>
      <div><dt className="field-label">GITHUB NUMERIC ACCOUNT ID</dt><dd className="mt-3 break-all font-mono text-xs leading-6">{account.github_id}</dd></div>
      <div><dt className="field-label">LIGHTHOUSE RECORD UUID</dt><dd className="mt-3 break-all font-mono text-xs leading-6">{account.uid}</dd></div>
    </dl>
    <AuthorizationPanel uid={uid} initial={initialAuthorization} reconnect={reconnect} />
  </article>;
}
