import type { RepoAccount } from '../api/repoAccounts';

export type RepoAccountListState = { status: 'idle' } | { status: 'loading' } | { status: 'ready'; accounts: RepoAccount[] } | { status: 'error'; error: Error };

export function RepoAccountNavigation({ state, selectedUid, select, retry }: {
  state: RepoAccountListState; selectedUid: string | null; select: (uid: string) => void; retry: () => void;
}) {
  return <div className="repo-account-list" aria-label="Repo Account list" aria-busy={state.status === 'idle' || state.status === 'loading'}>
    {(state.status === 'idle' || state.status === 'loading') && <p role="status" className="px-2 py-3 text-xs leading-5 text-slate-400">Loading accounts…</p>}
    {state.status === 'error' && <div className="px-2 py-3 text-xs leading-5 text-amber-300"><p>Accounts unavailable</p><button className="mt-2 rounded px-2 py-1 underline" onClick={retry}>Retry accounts</button></div>}
    {state.status === 'ready' && (state.accounts.length ? <ul>{state.accounts.map(account => <li key={account.uid}>
      <button className="project-button account-button" aria-current={selectedUid === account.uid ? 'page' : undefined} title={account.label || account.login} onClick={() => select(account.uid)}>
        <span className="project-bullet" aria-hidden="true" /><span className="truncate">{account.label || account.login}</span>
      </button>
    </li>)}</ul> : <p className="px-2 py-3 text-xs leading-5 text-slate-400">No accounts registered</p>)}
  </div>;
}
