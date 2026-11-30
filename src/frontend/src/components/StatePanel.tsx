import { Icon } from './Icon';

export function StatePanel({ title, children, action }: { title: string; children: React.ReactNode; action?: () => void }) {
  return <section className="state-panel" aria-live="polite">
    <div className="state-icon"><Icon name="projects" /></div>
    <h2 className="text-xl font-semibold text-slate-100">{title}</h2>
    <div className="mt-3 max-w-md text-sm leading-6 text-slate-400">{children}</div>
    {action && <button className="action-button mt-6" onClick={action}>Retry</button>}
  </section>;
}
