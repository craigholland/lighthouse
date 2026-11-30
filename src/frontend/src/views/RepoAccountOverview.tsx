import { Icon } from '../components/Icon';

export function RepoAccountOverview() {
  return <section className="placeholder-view" aria-labelledby="repo-account-title">
    <p className="field-label">SETTINGS</p>
    <h1 id="repo-account-title" className="mt-4 text-3xl font-semibold tracking-tight text-slate-100">Repo Account</h1>
    <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-400">
      Register GitHub repository-owning accounts with Lighthouse. A Repo Account
      can be an individual GitHub account or an organization; the person who
      authorizes access may be different from the repository owner.
    </p>
    <div className="placeholder-card">
      <span className="placeholder-icon"><Icon name="projects" /></span>
      <h2 className="text-lg font-medium text-slate-200">No accounts registered</h2>
      <p className="mt-3 max-w-md text-sm leading-6 text-slate-400">
        Open Add Repo Account in the Workspace sidebar to view the registration
        form. Registration and GitHub authorization are not available yet.
      </p>
    </div>
  </section>;
}
