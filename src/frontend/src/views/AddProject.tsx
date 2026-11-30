import { useEffect, useRef } from 'react';
import { RepositoryChoices } from '../components/RepositoryChoices';
import type { useProjectRegistration } from '../hooks/useProjectRegistration';

export function AddProject({ workflow: w, cancel, addAccount, reviewAccount, viewProject }: { workflow: ReturnType<typeof useProjectRegistration>; cancel: () => void; addAccount: () => void; reviewAccount: (uid: string) => void; viewProject: (uid: string) => void }) {
  const heading = useRef<HTMLHeadingElement>(null);
  const errorPanel = useRef<HTMLDivElement>(null);
  const recoveryPanel = useRef<HTMLDivElement>(null);
  const confirmedPanel = useRef<HTMLDivElement>(null);
  useEffect(() => heading.current?.focus(), []);
  const error = w.submission.status === 'failed' ? w.submission.error : w.selection.repositories.status === 'error' ? w.selection.repositories.error : null;
  const authorizationProblem = error && ['authorization_missing', 'reconnect', 'authorization_unusable', 'credential_store', 'credential_storage_unavailable', 'unconfigured'].includes(error.code);
  const pending = w.submission;
  useEffect(() => { if (error) errorPanel.current?.focus(); }, [error]);
  useEffect(() => { if (pending.status === 'uncertain') recoveryPanel.current?.focus(); }, [pending.status]);
  useEffect(() => { if (pending.status === 'registered' && pending.workspace === 'failed') confirmedPanel.current?.focus(); }, [pending]);
  return <section className="repo-account-view add-project-view" aria-labelledby="add-project-title">
    <p className="text-xs text-slate-500 mb-3">PROJECTS</p>
    <h1 ref={heading} tabIndex={-1} id="add-project-title" className="project-title">Add Project</h1>
    <p className="mt-3 text-sm text-slate-400">Choose an accessible GitHub repository. Registration changes only this local workspace.</p>
    {pending.status === 'registered' ? <div ref={confirmedPanel} tabIndex={-1} role="status" className="detail-card mt-7">
      <h2 className="text-lg text-teal-200">{pending.origin === 'created' ? 'Project registered successfully' : 'An existing Project was found'}</h2>
      <p className="mt-3 text-sm text-slate-300">{pending.project.name}</p>
      {pending.origin === 'existing' && <p className="mt-3 text-sm text-slate-400">Stored data confirms this repository is registered. It does not establish which request created it.</p>}
      {pending.workspace === 'loading' ? <p className="mt-3">Refreshing the Workspace…</p> : <><p className="mt-3 text-amber-300">Registration is confirmed, but the Workspace list could not be refreshed.</p><button className="action-button mt-4" onClick={() => void w.retryWorkspace()}>Retry Workspace refresh</button></>}
    </div> : <form className="detail-card project-registration-form mt-7" onSubmit={event => { event.preventDefault(); void w.save(); }} aria-label="Add Project">
      <div className="project-form-body">
      <fieldset disabled={w.held}>
        <legend className="field-label">REPO ACCOUNT</legend>
        {w.accounts.status === 'loading' || w.accounts.status === 'idle' ? <p role="status" className="mt-4 text-sm">Loading Repo Accounts…</p> : w.accounts.status === 'error' ? <div role="alert" className="mt-4"><p>Repo Accounts could not be loaded.</p><button type="button" className="action-button mt-3" onClick={() => void w.loadAccounts()}>Retry accounts</button></div> : !w.accounts.rows.length ? <div className="mt-4"><p>Register a Repo Account before adding a Project.</p><button type="button" className="action-button mt-4" onClick={addAccount}>Add Repo Account</button></div> : <>
          <label htmlFor="project-account" className="sr-only">Repo Account</label>
          <select id="project-account" className="account-label-input" value={w.selection.accountUid} onChange={event => w.chooseAccount(event.target.value)}>
            <option value="">Choose a Repo Account</option>
            {w.accounts.rows.map(account => <option key={account.uid} value={account.uid}>{account.label || account.login} — {account.login} ({account.account_type === 'user' ? 'Individual' : 'Organization'})</option>)}
          </select>
          <p className="mt-3 text-xs text-slate-500">Stored account metadata is not proof of access. Repository discovery checks current GitHub authorization.</p>
        </>}
      </fieldset>
      {w.selection.accountUid && <section className="account-form-section mt-4" aria-labelledby="repository-title">
        <div className="flex flex-wrap items-center justify-between gap-3"><h2 id="repository-title" className="field-label">GITHUB REPOSITORY</h2><button type="button" className="cancel-button" disabled={w.held || w.selection.repositories.status === 'loading'} onClick={() => void w.refresh()}>Refresh repositories</button></div>
        {w.selection.repositories.status === 'loading' && <p role="status" className="mt-4 text-sm text-slate-400">Loading repositories…</p>}
        {w.selection.repositories.status === 'ready' && <RepositoryChoices rows={w.selection.repositories.rows} accountUid={w.selection.accountUid} selectedId={w.selection.draft?.repositoryId ?? null} disabled={w.held} choose={w.chooseRepository} viewProject={viewProject} />}
      </section>}
      {error && <div ref={errorPanel} tabIndex={-1} role="alert" className="mt-5 text-sm text-amber-300"><p>{error.message}</p>{error.retryAfter && <p>Wait at least {error.retryAfter} seconds before retrying.</p>}{authorizationProblem && w.selection.accountUid && <button type="button" className="cancel-button mt-3" disabled={w.busy} onClick={() => reviewAccount(w.selection.accountUid)}>Review account authorization</button>}</div>}
      {w.selection.notice && <p role="status" className="mt-4 text-sm text-amber-300">{w.selection.notice}</p>}
      {w.selection.draft && <fieldset disabled={w.held} className="account-form-section" aria-label="Project metadata">
        <label className="field-label block" htmlFor="project-name">PROJECT NAME</label><input id="project-name" className="account-label-input" value={w.selection.draft.name} onChange={event => w.edit('name', event.target.value)} required />
        <label className="field-label block mt-5" htmlFor="project-description">PROJECT DESCRIPTION</label><textarea id="project-description" className="account-label-input min-h-28" value={w.selection.draft.description} onChange={event => w.edit('description', event.target.value)} />
      </fieldset>}
      {(pending.status === 'uncertain' || pending.status === 'reconciling') && <div ref={recoveryPanel} tabIndex={-1} role="alert" className="authorization-state">
        <h2 className="font-semibold text-amber-200">Save outcome is uncertain</h2><p className="mt-2">The earlier Save may still complete. Cancelling a browser request does not undo registration. Check stored Projects before considering another attempt.</p>
        {pending.status === 'reconciling' ? <p role="status" className="mt-3">Checking registered Projects…</p> : <>
          {pending.resolution === 'absent' && <p className="mt-3">No Project for this repository is visible yet. The earlier request could still finish.</p>}
          {pending.resolution === 'unavailable' && <p className="mt-3">Registered Projects could not be checked. No Save was retried.</p>}
          <button type="button" className="action-button mt-4" onClick={() => void w.reconcile()}>Check registered Projects</button>
          {pending.resolution === 'absent' && <button type="button" className="cancel-button mt-4 ml-3" onClick={w.beginNewAttempt}>Prepare a new attempt</button>}
        </>}
      </div>}
      {pending.status === 'saving' && <p role="status" className="text-sm text-slate-400 mt-4">Registering the Project. Navigation is paused until its result is known.</p>}
      </div>
      <div className="project-form-actions"><button type="button" className="cancel-button" disabled={w.busy} onClick={cancel}>{pending.status === 'uncertain' ? 'Return to Projects' : 'Cancel'}</button><button type="submit" className="action-button" disabled={!w.canSave}>{pending.status === 'saving' ? 'Saving Project…' : 'Save Project'}</button></div>
    </form>}
  </section>;
}
