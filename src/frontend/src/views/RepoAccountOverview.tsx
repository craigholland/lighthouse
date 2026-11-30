import { Icon } from '../components/Icon';
import { StatePanel } from '../components/StatePanel';
import type { RepoAccountListState } from '../components/RepoAccountNavigation';

export function RepoAccountOverview({ state, retry }: { state: RepoAccountListState; retry: () => void }) {
  return <section className="placeholder-view" aria-labelledby="repo-account-title">
    <p className="field-label">SETTINGS</p>
    <h1 id="repo-account-title" className="mt-4 text-3xl font-semibold tracking-tight text-slate-100">Repo Account</h1>
    <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-400">
      Register GitHub repository-owning accounts with Lighthouse. A Repo Account
      can be an individual GitHub account or an organization; the person who
      authorizes access may be different from the repository owner.
    </p>
    {(state.status === 'idle' || state.status === 'loading') ? <div className="mt-7"><StatePanel title="Loading Repo Accounts…">Retrieving stored account metadata.</StatePanel></div> :
      state.status === 'error' ? <div className="mt-7"><StatePanel title="Unable to load Repo Accounts" action={retry}>{state.error.message}</StatePanel></div> :
    <div className="placeholder-card">
      <span className="placeholder-icon"><Icon name="projects" /></span>
      <h2 className="text-lg font-medium text-slate-200">{state.accounts.length ? `${state.accounts.length} ${state.accounts.length === 1 ? 'account' : 'accounts'} registered` : 'No accounts registered'}</h2>
      <p className="mt-3 max-w-md text-sm leading-6 text-slate-400">
        {state.accounts.length ? 'Select a stored account in the Workspace sidebar to view its metadata. A stored record does not establish active GitHub authorization.' : 'Open Add Repo Account in the Workspace sidebar to view the registration form. UI registration and GitHub authorization are not available yet.'}
      </p>
    </div>}
  </section>;
}
