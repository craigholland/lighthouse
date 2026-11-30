import { useEffect, useRef, useState } from 'react';
import { listProjects, type Project } from './api/projects';
import { Workspace, sectionFor, type Section, type View } from './components/Workspace';
import { StatePanel } from './components/StatePanel';
import { ProjectDetails } from './views/ProjectDetails';
import { Placeholder } from './views/Placeholder';
import { RepoAccountOverview } from './views/RepoAccountOverview';
import { RepoAccountForm } from './views/RepoAccountForm';

type ListState = { status: 'loading' } | { status: 'ready'; projects: Project[] } | { status: 'error'; error: Error };

export default function App() {
  const [view, select] = useState<View>({ kind: 'projects' });
  const [expanded, setExpanded] = useState<Section | null>('projects');
  const [repoExpanded, setRepoExpanded] = useState(false);
  const repoAccountButton = useRef<HTMLButtonElement>(null);
  const previousView = useRef(view.kind);
  const [list, setList] = useState<ListState>({ status: 'loading' });
  const [attempt, retry] = useState(0);
  useEffect(() => {
    if (previousView.current === 'add-repo-account' && view.kind === 'repo-account') repoAccountButton.current?.focus();
    previousView.current = view.kind;
  }, [view.kind]);
  useEffect(() => {
    const controller = new AbortController();
    setList({ status: 'loading' });
    listProjects(controller.signal).then(projects => {
      if (controller.signal.aborted) return;
      setList({ status: 'ready', projects });
      select(current => current.kind === 'projects' && projects.length ? { kind: 'project', id: projects[0].id } : current);
    }).catch(error => {
      if (!controller.signal.aborted) setList({ status: 'error', error });
    });
    return () => controller.abort();
  }, [attempt]);

  function toggleSection(section: Section) {
    if (expanded === section) {
      setExpanded(null);
      return;
    }
    setExpanded(section);
    if (sectionFor(view) !== section) select({ kind: section });
  }

  function toggleRepoAccount() {
    setRepoExpanded(current => !current);
    select({ kind: 'repo-account' });
  }

  function cancelRepoAccount() {
    setExpanded('settings');
    setRepoExpanded(true);
    select({ kind: 'repo-account' });
  }

  const label = view.kind === 'project' ? 'Project details' : { projects: 'Projects', add: 'Add Project', agents: 'Agents', settings: 'Settings', 'repo-account': 'Repo Account', 'add-repo-account': 'Add Repo Account' }[view.kind];
  return <div className="app-shell">
    <a className="skip-link" href="#main-content">Skip to content</a>
    <Workspace projects={list.status === 'ready' ? list.projects : []} loading={list.status === 'loading'} failed={list.status === 'error'} view={view} select={select} expanded={expanded} repoExpanded={repoExpanded} toggleSection={toggleSection} toggleRepoAccount={toggleRepoAccount} repoAccountRef={repoAccountButton} />
    <div className="flex min-w-0 flex-1 flex-col">
      <header className="content-header"><span className="text-slate-500">Workspace</span><span className="text-slate-700">/</span><span className="text-slate-300">{label}</span><span className="read-only-badge">READ ONLY</span></header>
      <main id="main-content" tabIndex={-1} className="main-content" aria-label={label}>
        {view.kind === 'project' ? <ProjectDetails key={view.id} id={view.id} /> :
          view.kind === 'repo-account' ? <RepoAccountOverview /> :
          view.kind === 'add-repo-account' ? <RepoAccountForm cancel={cancelRepoAccount} /> :
          view.kind !== 'projects' ? <Placeholder kind={view.kind} /> :
          list.status === 'loading' ? <StatePanel title="Loading workspace…">Retrieving your projects.</StatePanel> :
          list.status === 'error' ? <StatePanel title="Unable to load projects" action={() => retry(value => value + 1)}>{list.error.message}</StatePanel> :
          <StatePanel title={list.projects.length ? 'Explore your projects' : 'No projects registered'}>{list.projects.length ? 'Select a project in the Workspace sidebar to view its information.' : 'This workspace does not contain any projects yet. Project creation will be available in a future milestone.'}</StatePanel>}
      </main>
    </div>
  </div>;
}
