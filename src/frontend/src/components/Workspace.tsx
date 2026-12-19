import { version } from '../../src-tauri/tauri.conf.json';
import type { ProjectState } from '../api/desktopContracts';
import type { Project } from '../api/projects';
import type { Ref } from 'react';
import { Icon } from './Icon';
import { RepoAccountNavigation, type RepoAccountListState } from './RepoAccountNavigation';

export type Section = 'projects' | 'agents' | 'settings';
export type View = { kind: 'projects' | 'add' | 'agents' | 'settings' | 'repo-account' | 'add-repo-account' } | { kind: 'project' | 'account'; uid: string };

export function sectionFor(view: View): Section {
  if (view.kind === 'agents') return 'agents';
  if (view.kind === 'settings' || view.kind === 'repo-account' || view.kind === 'add-repo-account' || view.kind === 'account') return 'settings';
  return 'projects';
}

export function Workspace({ projectFilter, setProjectFilter, projects, loading, failed, view, select, expanded, repoExpanded, toggleSection, toggleRepoAccount, repoAccountRef, projectsRef, disabled = false, accounts, retryAccounts }: {
  projectFilter?: ProjectState; setProjectFilter?: (state: ProjectState) => void;
  projects: Project[]; loading: boolean; failed: boolean; view: View; select: (view: View) => void;
  expanded: Section | null; repoExpanded: boolean; toggleSection: (section: Section) => void;
  toggleRepoAccount: () => void; repoAccountRef: Ref<HTMLButtonElement>;
  projectsRef?: Ref<HTMLButtonElement>; disabled?: boolean;
  accounts: RepoAccountListState; retryAccounts: () => void;
}) {
  const active = sectionFor(view);
  return <aside className="workspace" aria-label="Workspace">
    <div className="brand"><span className="brand-mark"><Icon name="beacon" /></span><div><span className="brand-name">LIGHTHOUSE</span><span className="brand-subtitle">A place for your projects</span></div></div>
    <div className="px-6 pb-5 pt-8 text-[10px] font-semibold tracking-[.18em] text-slate-500">WORKSPACE</div>
    <nav className="flex min-h-0 flex-1 flex-col" aria-label="Workspace navigation">
      <fieldset disabled={disabled} className="contents">
      <h2 className="accordion-heading">
        <button ref={projectsRef} id="projects-heading" className="nav-button w-full" data-active={active === 'projects'} aria-current={view.kind === 'projects' ? 'page' : undefined} aria-expanded={expanded === 'projects'} aria-controls="workspace-projects" onClick={() => toggleSection('projects')}>
          <Icon name="projects" /><span className="flex-1 text-left">Projects</span>
          <span className="nav-count" aria-hidden="true">{loading ? '…' : failed ? '!' : projects.length}</span>
          <Icon name="chevron" className={`accordion-chevron ${expanded === 'projects' ? 'rotate-90' : ''}`} />
        </button>
      </h2>
      <div id="workspace-projects" className="workspace-panel projects-panel" role="region" aria-labelledby="projects-heading" hidden={expanded !== 'projects'}>
      {setProjectFilter && <label className="px-5 py-2 text-xs text-slate-400">Show Projects{' '}
        <select value={projectFilter} onChange={event => setProjectFilter(event.target.value === 'INACTIVE' ? 'INACTIVE' : 'ACTIVE')}>
          <option value="ACTIVE">Active</option><option value="INACTIVE">Inactive</option>
        </select></label>}
      <div className="project-list" aria-label="Project list" aria-busy={loading}>
        {loading && <p className="px-5 py-3 text-xs text-slate-500" role="status">Loading projects…</p>}
        {failed && <p className="px-5 py-3 text-xs text-amber-300">Projects unavailable</p>}
        {!loading && !failed && projects.length === 0 && <p className="px-5 py-3 text-xs text-slate-500">No projects yet</p>}
        <ul>{projects.map(project => <li key={project.uid}>
          <button className="project-button" aria-current={view.kind === 'project' && view.uid === project.uid ? 'page' : undefined} onClick={() => select({ kind: 'project', uid: project.uid })} title={project.name}>
            <span className="project-bullet" aria-hidden="true" /><span className="truncate">{project.name}</span>
          </button>
        </li>)}</ul>
      </div>
      <button className="nav-button add-button" aria-current={view.kind === 'add' ? 'page' : undefined} onClick={() => select({ kind: 'add' })}><Icon name="plus" /><span>Add Project</span></button>
      </div>
      <h2 className="accordion-heading secondary-heading">
        <button id="agents-heading" className="nav-button w-full" data-active={active === 'agents'} aria-current={view.kind === 'agents' ? 'page' : undefined} aria-expanded={expanded === 'agents'} aria-controls="workspace-agents" onClick={() => toggleSection('agents')}>
          <Icon name="agents" /><span className="flex-1 text-left">Agents</span>
          <Icon name="chevron" className={`accordion-chevron ${expanded === 'agents' ? 'rotate-90' : ''}`} />
        </button>
      </h2>
      <div id="workspace-agents" className="workspace-panel" role="region" aria-labelledby="agents-heading" hidden={expanded !== 'agents'} />
      <h2 className="accordion-heading mt-1">
        <button id="settings-heading" className="nav-button w-full" data-active={active === 'settings'} aria-current={view.kind === 'settings' ? 'page' : undefined} aria-expanded={expanded === 'settings'} aria-controls="workspace-settings" onClick={() => toggleSection('settings')}>
          <Icon name="settings" /><span className="flex-1 text-left">Settings</span>
          <Icon name="chevron" className={`accordion-chevron ${expanded === 'settings' ? 'rotate-90' : ''}`} />
        </button>
      </h2>
      <div id="workspace-settings" className="workspace-panel settings-panel" role="region" aria-labelledby="settings-heading" hidden={expanded !== 'settings'}>
        <h3>
          <button ref={repoAccountRef} id="repo-account-heading" className="nav-button w-full" aria-current={view.kind === 'repo-account' ? 'page' : undefined} aria-expanded={repoExpanded} aria-controls="workspace-repo-account" onClick={toggleRepoAccount}>
            <span className="flex-1 text-left">Repo Account</span>
            <Icon name="chevron" className={`accordion-chevron ${repoExpanded ? 'rotate-90' : ''}`} />
          </button>
        </h3>
        <div id="workspace-repo-account" className="workspace-panel repo-account-children" role="group" aria-label="Repo Account navigation" hidden={!repoExpanded}>
          <RepoAccountNavigation state={accounts} selectedUid={view.kind === 'account' ? view.uid : null} select={uid => select({ kind: 'account', uid })} retry={retryAccounts} />
          <button className="nav-button repo-add-button" aria-current={view.kind === 'add-repo-account' ? 'page' : undefined} onClick={() => select({ kind: 'add-repo-account' })}>
            <Icon name="plus" className="size-4 shrink-0" /><span>Add Repo Account</span>
          </button>
        </div>
      </div>
      </fieldset>
    </nav>
    <div className="workspace-footer"><span className="size-1.5 rounded-full bg-teal-400" />Local workspace<span className="ml-auto text-slate-600">{version}</span></div>
  </aside>;
}
