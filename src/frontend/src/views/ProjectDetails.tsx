import { useEffect, useState } from 'react';
import { isTauri } from '@tauri-apps/api/core';
import { openUrl } from '@tauri-apps/plugin-opener';
import { getProject, githubUrl, ProjectApiError, type Project } from '../api/projects';
import { Icon } from '../components/Icon';
import { StatePanel } from '../components/StatePanel';
import { ProjectConversation } from './ProjectConversation';

type State = { status: 'loading' } | { status: 'ready'; project: Project } | { status: 'error'; error: Error };

export function ProjectDetails({ uid, viewAccount, onLifecycleChange }: { uid: string; viewAccount?: (uid: string) => void; onLifecycleChange?: () => void }) {
  const [state, setState] = useState<State>({ status: 'loading' });
  const [attempt, retry] = useState(0);
  const [linkError, setLinkError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setState({ status: 'loading' });
    setLinkError(false);
    getProject(uid, controller.signal).then(project => {
      if (!controller.signal.aborted) setState({ status: 'ready', project });
    }).catch(error => {
      if (!controller.signal.aborted) setState({ status: 'error', error });
    });
    return () => controller.abort();
  }, [uid, attempt]);

  if (state.status === 'loading') return <StatePanel title="Loading project…">Retrieving project information.</StatePanel>;
  if (state.status === 'error') return <StatePanel title={state.error instanceof ProjectApiError && state.error.kind === 'not-found' ? 'Project not found' : 'Unable to load project'} action={() => retry(value => value + 1)}>{state.error.message}</StatePanel>;

  const project = state.project;
  const repositoryUrl = githubUrl(project.github_repository);
  return <article className="project-details">
    <div className="mb-7 flex items-center gap-3 text-xs font-medium text-slate-500"><Icon name="projects" className="text-teal-400" /><span>PROJECT OVERVIEW</span></div>
    <h1 className="project-title">{project.name}</h1>
    <p className="mt-3 text-sm text-slate-400">Project information · {project.state === 'ACTIVE' ? 'Active' : 'Inactive'}</p>
    <section className="detail-card mt-9" aria-labelledby="description-heading">
      <h2 id="description-heading" className="field-label">DESCRIPTION</h2>
      <p className={`mt-4 whitespace-pre-wrap break-words text-sm leading-7 ${project.description ? 'text-slate-300' : 'text-slate-500'}`}>{project.description || 'No description provided.'}</p>
    </section>
    <div className="mt-5 grid gap-5 xl:grid-cols-2">
      <section className="detail-card" aria-labelledby="repository-heading">
        <h2 id="repository-heading" className="field-label">GITHUB REPOSITORY</h2>
        {repositoryUrl ? <a className="repository-link" href={repositoryUrl} target="_blank" rel="noopener noreferrer" onClick={event => {
          if (isTauri()) {
            event.preventDefault();
            void openUrl(repositoryUrl).catch(() => setLinkError(true));
          }
        }}><span className="break-all">{project.github_repository}</span><Icon name="external" className="shrink-0" /><span className="sr-only"> (opens in external browser)</span></a> : <p className="mt-4 text-sm text-slate-400">Repository link unavailable</p>}
        {linkError && <p role="alert" className="mt-3 text-xs text-amber-300">Could not open the external browser.</p>}
      </section>
      <section className="detail-card" aria-labelledby="id-heading"><h2 id="id-heading" className="field-label">PROJECT UUID</h2><p className="mt-4 break-all font-mono text-xs leading-6 text-slate-300">{project.uid}</p></section>
      <section className="detail-card" aria-labelledby="project-account-heading"><h2 id="project-account-heading" className="field-label">REPO ACCOUNT</h2><p className="mt-4 break-all font-mono text-xs leading-6 text-slate-300">{project.repo_account_uid}</p>{viewAccount && <button className="repository-link" onClick={() => viewAccount(project.repo_account_uid)}>View account details</button>}</section>
    </div>
    {isTauri()
      ? <ProjectConversation key={project.uid} projectUid={project.uid} onLifecycleChange={next => {
          if (next === project.state) return;
          setState(current => current.status === 'ready' && current.project.uid === project.uid
            ? { status: 'ready', project: { ...current.project, state: next } } : current);
          onLifecycleChange?.();
        }} />
      : <div className="mt-8 flex items-center gap-2 text-xs text-slate-500"><span className="size-1.5 rounded-full bg-teal-500/70" />You’re viewing this project in read-only mode.</div>}
  </article>;
}
