import type { Project } from '../api/projects';
import { Icon } from './Icon';

export type View = { kind: 'projects' | 'add' | 'agents' | 'settings' } | { kind: 'project'; id: string };

export function Workspace({ projects, loading, failed, view, select }: {
  projects: Project[]; loading: boolean; failed: boolean; view: View; select: (view: View) => void;
}) {
  return <aside className="workspace" aria-label="Workspace">
    <div className="brand"><span className="brand-mark"><Icon name="beacon" /></span><div><span className="brand-name">LIGHTHOUSE</span><span className="brand-subtitle">A place for your projects</span></div></div>
    <div className="px-6 pb-5 pt-8 text-[10px] font-semibold tracking-[.18em] text-slate-500">WORKSPACE</div>
    <nav className="flex min-h-0 flex-1 flex-col" aria-label="Workspace navigation">
      <button className="nav-button mx-3" aria-current={view.kind === 'projects' ? 'page' : undefined} onClick={() => select({ kind: 'projects' })}>
        <Icon name="projects" /><span className="flex-1 text-left">Projects</span><span className="nav-count">{loading ? '…' : failed ? '!' : projects.length}</span>
      </button>
      <div className="project-list" aria-label="Project list" aria-busy={loading}>
        {loading && <p className="px-5 py-3 text-xs text-slate-500" role="status">Loading projects…</p>}
        {failed && <p className="px-5 py-3 text-xs text-amber-300">Projects unavailable</p>}
        {!loading && !failed && projects.length === 0 && <p className="px-5 py-3 text-xs text-slate-500">No projects yet</p>}
        <ul>{projects.map(project => <li key={project.id}>
          <button className="project-button" aria-current={view.kind === 'project' && view.id === project.id ? 'page' : undefined} onClick={() => select({ kind: 'project', id: project.id })} title={project.name}>
            <span className="project-bullet" aria-hidden="true" /><span className="truncate">{project.name}</span>
          </button>
        </li>)}</ul>
      </div>
      <button className="nav-button add-button" aria-current={view.kind === 'add' ? 'page' : undefined} onClick={() => select({ kind: 'add' })}><Icon name="plus" /><span>Add Project</span></button>
      <div className="secondary-nav">
        <button className="nav-button" aria-current={view.kind === 'agents' ? 'page' : undefined} onClick={() => select({ kind: 'agents' })}><Icon name="agents" /><span>Agents</span></button>
        <button className="nav-button" aria-current={view.kind === 'settings' ? 'page' : undefined} onClick={() => select({ kind: 'settings' })}><Icon name="settings" /><span>Settings</span></button>
      </div>
    </nav>
    <div className="workspace-footer"><span className="size-1.5 rounded-full bg-teal-400" />Read-only workspace<span className="ml-auto text-slate-600">0.1</span></div>
  </aside>;
}
