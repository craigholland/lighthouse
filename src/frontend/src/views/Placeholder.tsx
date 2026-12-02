import { Icon } from '../components/Icon';

export function Placeholder() {
  return <section className="placeholder-view">
    <p className="field-label">WORKSPACE</p><h1 className="mt-4 text-3xl font-semibold tracking-tight text-slate-100">Settings</h1>
    <div className="placeholder-card"><span className="placeholder-icon"><Icon name="settings" /></span>
      <h2 className="mt-6 text-lg font-medium text-slate-200">Repo Account</h2>
      <p className="mt-3 max-w-md text-sm leading-6 text-slate-400">Open Repo Account in the Workspace sidebar to view stored GitHub repository owners, or choose Add Repo Account to authorize and register one owner.</p>
    </div>
  </section>;
}
