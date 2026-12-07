import { isTauri } from '@tauri-apps/api/core';
import { NodeSettings } from './views/NodeSettings';
import { useEffect, useRef, useState } from 'react';
import { listProjects, type Project } from './api/projects';
import type { ProjectState } from './api/desktopContracts';
import { Workspace, sectionFor, type Section, type View } from './components/Workspace';
import { StatePanel } from './components/StatePanel';
import { ProjectDetails } from './views/ProjectDetails';
import { Placeholder } from './views/Placeholder';
import { AgentRegistry } from './views/AgentRegistry';
import { RepoAccountOverview } from './views/RepoAccountOverview';
import { RepoAccountForm } from './views/RepoAccountForm';
import { listRepoAccounts } from './api/repoAccounts';
import type { RepoAccountListState } from './components/RepoAccountNavigation';
import { RepoAccountDetails } from './views/RepoAccountDetails';
import type { RegistrationResult } from './api/github';
import { useProjectRegistration } from './hooks/useProjectRegistration';
import { AddProject } from './views/AddProject';

type ListState = { status: 'loading' } | { status: 'ready'; projects: Project[] } | { status: 'error'; error: Error };

export default function App() {
  const [view, select] = useState<View>({ kind: 'projects' });
  const [expanded, setExpanded] = useState<Section | null>('projects');
  const [repoExpanded, setRepoExpanded] = useState(false);
  const [accountsRequested, requestAccounts] = useState(false);
  const [accounts, setAccounts] = useState<RepoAccountListState>({ status: 'idle' });
  const [accountAttempt, retryAccounts] = useState(0);
  const [registration, setRegistration] = useState<RegistrationResult | null>(null);
  const [workflowNotice, setWorkflowNotice] = useState('');
  const repoAccountButton = useRef<HTMLButtonElement>(null);
  const projectsButton = useRef<HTMLButtonElement>(null);
  const main = useRef<HTMLElement>(null);
  const projectListRequest = useRef<AbortController | null>(null);
  const [projectNotice, setProjectNotice] = useState<{ uid: string; message: string } | null>(null);
  const previousView = useRef(view.kind);
  const [list, setList] = useState<ListState>({ status: 'loading' });
  const [attempt, retry] = useState(0);
  const [projectFilter, setProjectFilter] = useState<ProjectState>('ACTIVE');
  useEffect(() => {
    if (previousView.current === 'add-repo-account' && view.kind === 'repo-account') repoAccountButton.current?.focus();
    if (previousView.current === 'add' && view.kind === 'projects') projectsButton.current?.focus();
    if (previousView.current === 'add' && view.kind === 'project') main.current?.focus();
    previousView.current = view.kind;
  }, [view.kind]);
  useEffect(() => {
    const controller = new AbortController();
    projectListRequest.current?.abort(); projectListRequest.current = controller;
    setList({ status: 'loading' });
    listProjects(controller.signal, projectFilter).then(projects => {
      if (controller.signal.aborted) return;
      setList({ status: 'ready', projects });
      select(current => current.kind === 'projects' && projectFilter === 'ACTIVE' && projects.length ? { kind: 'project', uid: projects[0].uid } : current);
    }).catch(error => {
      if (!controller.signal.aborted) setList({ status: 'error', error });
    });
    return () => controller.abort();
  }, [attempt, projectFilter]);
  useEffect(() => {
    if (!accountsRequested) return;
    const controller = new AbortController();
    setAccounts({ status: 'loading' });
    listRepoAccounts(controller.signal).then(accounts => {
      if (!controller.signal.aborted) setAccounts({ status: 'ready', accounts });
    }).catch(error => {
      if (!controller.signal.aborted) setAccounts({ status: 'error', error });
    });
    return () => controller.abort();
  }, [accountsRequested, accountAttempt]);
  useEffect(() => () => projectListRequest.current?.abort(), []);
  const projectWorkflow = useProjectRegistration(view.kind === 'add', projectSaved);

  async function projectSaved(project: Project, origin: 'created' | 'existing') {
    projectListRequest.current?.abort();
    const controller = new AbortController(); projectListRequest.current = controller;
    setProjectNotice({ uid: project.uid, message: origin === 'created' ? 'Project registered successfully.' : 'Stored Project found. The earlier Save was not retried.' });
    setList({ status: 'loading' });
    try {
      const projects = await listProjects(controller.signal, project.state);
      if (controller.signal.aborted) throw new Error('Superseded Workspace refresh');
      if (!projects.some(row => row.uid === project.uid)) throw new Error('Registered Project is not visible in this Workspace result');
      setList({ status: 'ready', projects }); setExpanded('projects');
      setProjectFilter(project.state);
      select({ kind: 'project', uid: project.uid });
    } catch (error) {
      if (!controller.signal.aborted) setList({ status: 'error', error: new Error('The Workspace list could not be refreshed. Retry to load registered Projects.') });
      throw error;
    }
  }

  function toggleSection(section: Section) {
    if (projectWorkflow.busy) return;
    if (expanded === section) {
      setExpanded(null);
      return;
    }
    setExpanded(section);
    if (sectionFor(view) !== section) navigate({ kind: section });
  }

  function toggleRepoAccount() {
    if (projectWorkflow.busy) return;
    requestAccounts(true);
    setRepoExpanded(current => !current);
    navigate({ kind: 'repo-account' });
  }

  function cancelRepoAccount(message = '') {
    setWorkflowNotice(message);
    if (message) retryAccounts(value => value + 1);
    setExpanded('settings');
    setRepoExpanded(true);
    select({ kind: 'repo-account' });
  }

  function registered(result: RegistrationResult) {
    setWorkflowNotice('');
    setRegistration(result);
    requestAccounts(true);
    retryAccounts(value => value + 1);
    setExpanded('settings'); setRepoExpanded(true);
    select({ kind: 'account', uid: result.account.uid });
  }
  function navigate(next: View) { if (projectWorkflow.busy) return; setRegistration(null); setWorkflowNotice(''); setProjectNotice(null); select(next); }
  function reconnect() { setRegistration(null); setWorkflowNotice(''); setExpanded('settings'); setRepoExpanded(true); select({ kind: 'add-repo-account' }); }
  function openAccount(uid?: string) { if (projectWorkflow.busy) return; setExpanded('settings'); setRepoExpanded(true); requestAccounts(true); navigate(uid ? { kind: 'account', uid } : { kind: 'add-repo-account' }); }
  function openProject(uid: string) { setExpanded('projects'); navigate({ kind: 'project', uid }); }

  const label = view.kind === 'project' ? 'Project details' : view.kind === 'account' ? 'Repo Account details' : { projects: 'Projects', add: 'Add Project', agents: 'Agents', settings: 'Settings', 'repo-account': 'Repo Account', 'add-repo-account': 'Add Repo Account' }[view.kind];
  const reloadAccounts = () => retryAccounts(value => value + 1);
  return <div className="app-shell">
    <a className="skip-link" href="#main-content">Skip to content</a>
    <Workspace projectFilter={projectFilter} setProjectFilter={setProjectFilter} projects={list.status === 'ready' ? list.projects : []} loading={list.status === 'loading'} failed={list.status === 'error'} view={view} select={navigate} expanded={expanded} repoExpanded={repoExpanded} toggleSection={toggleSection} toggleRepoAccount={toggleRepoAccount} repoAccountRef={repoAccountButton} projectsRef={projectsButton} disabled={projectWorkflow.busy} accounts={accounts} retryAccounts={reloadAccounts} />
    <div className="flex min-w-0 flex-1 flex-col">
      <header className="content-header"><span className="text-slate-500">Workspace</span><span className="text-slate-700">/</span><span className="text-slate-300">{label}</span><span className="read-only-badge">{view.kind === 'add' ? 'PROJECT REGISTRATION' : view.kind === 'add-repo-account' ? 'ACCOUNT REGISTRATION' : view.kind === 'account' ? 'ACCOUNT AUTHORIZATION' : view.kind === 'agents' ? 'REGISTRY' : 'READ ONLY'}</span></header>
      <main ref={main} id="main-content" tabIndex={-1} className="main-content" aria-label={label}>
        {projectWorkflow.submission.status === 'uncertain' && view.kind !== 'add' && <p role="status" className="registration-feedback">A Project Save has an unconfirmed result. <button className="underline" onClick={() => { setExpanded('projects'); navigate({ kind: 'add' }); }}>Reopen Add Project to check stored Projects</button>.</p>}
        {view.kind === 'repo-account' && workflowNotice && <p role="status" className="detail-card mb-5 text-sm leading-6 text-amber-300">{workflowNotice}</p>}
        {view.kind === 'project' ? <>{projectNotice?.uid === view.uid && <p role="status" className="registration-feedback">{projectNotice.message}</p>}<ProjectDetails key={view.uid} uid={view.uid} viewAccount={openAccount} onLifecycleChange={() => retry(value => value + 1)} /></> :
          view.kind === 'add' ? <AddProject workflow={projectWorkflow} cancel={() => { setExpanded('projects'); navigate({ kind: 'projects' }); }} addAccount={() => openAccount()} reviewAccount={openAccount} viewProject={openProject} /> :
          view.kind === 'account' ? <>{registration?.account.uid === view.uid && <p role="status" className="registration-feedback">{registration.already_registered ? 'Already registered. Authorization updated; existing metadata preserved.' : 'Repo Account registered successfully.'} {registration.warning}</p>}<RepoAccountDetails key={view.uid} uid={view.uid} initialAuthorization={registration?.account.uid === view.uid ? registration.authorization : undefined} reconnect={reconnect} /></> :
          view.kind === 'repo-account' ? <RepoAccountOverview state={accounts} retry={reloadAccounts} /> :
          view.kind === 'add-repo-account' ? <RepoAccountForm cancel={cancelRepoAccount} saved={registered} viewAccount={uid => navigate({ kind: 'account', uid })} /> :
          view.kind === 'agents' ? <AgentRegistry /> :
          view.kind === 'settings' && isTauri() ? <><Placeholder kind="settings" /><NodeSettings /></> :
          view.kind !== 'projects' ? <Placeholder kind={view.kind} /> :
          list.status === 'loading' ? <StatePanel title="Loading workspace…">Retrieving your projects.</StatePanel> :
          list.status === 'error' ? <StatePanel title="Unable to load projects" action={() => retry(value => value + 1)}>{list.error.message}</StatePanel> :
          <StatePanel title={list.projects.length ? 'Explore your projects' : 'No projects registered'}>{list.projects.length ? 'Select a project in the Workspace sidebar to view its information.' : 'Choose Add Project in the Workspace sidebar to register a GitHub repository.'}</StatePanel>}
      </main>
    </div>
  </div>;
}
