import { Icon } from '../components/Icon';

const content = {
  add: { icon: 'plus', eyebrow: 'PROJECTS', title: 'Add Project', description: 'Project creation will be available in the next milestone.' },
  agents: { icon: 'agents', eyebrow: 'WORKSPACE', title: 'Agent Registry', description: 'Agent registration and management will be available here in a future milestone.' },
  settings: { icon: 'settings', eyebrow: 'WORKSPACE', title: 'Settings', description: 'Open Repo Account in the Workspace sidebar to explore GitHub repository-owning account registration. Authorization and registration are not available yet.' },
} as const;

export function Placeholder({ kind }: { kind: keyof typeof content }) {
  const view = content[kind];
  return <section className="placeholder-view">
    <p className="field-label">{view.eyebrow}</p><h1 className="mt-4 text-3xl font-semibold tracking-tight text-slate-100">{view.title}</h1>
    <div className="placeholder-card"><span className="placeholder-icon"><Icon name={view.icon} /></span>{kind !== 'settings' && <span className="coming-soon">COMING SOON</span>}<h2 className="mt-6 text-lg font-medium text-slate-200">{kind === 'settings' ? 'Repo Account' : view.title}</h2><p className="mt-3 max-w-md text-sm leading-6 text-slate-400">{view.description}</p></div>
  </section>;
}
