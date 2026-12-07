import { useEffect, useState } from 'react';
import type { RepositorySelection } from '../api/projectRegistration';

export function RepositoryChoices({ rows, accountUid, selectedId, disabled, choose, viewProject }: { rows: RepositorySelection[]; accountUid: string; selectedId: string | null; disabled: boolean; choose: (id: string) => void; viewProject: (uid: string) => void }) {
  const [search, setSearch] = useState('');
  useEffect(() => setSearch(''), [accountUid]);
  const visible = rows.filter(row => row.name.toLowerCase().includes(search.toLowerCase()));
  return <>
    <label htmlFor="repository-search" className="field-label block mt-5">SEARCH REPOSITORIES</label>
    <input id="repository-search" type="search" className="account-label-input" placeholder="Search by repository name" value={search} onChange={event => setSearch(event.target.value)} onKeyDown={event => { if (event.key === 'Enter') event.preventDefault(); }} disabled={disabled} />
    {!rows.length ? <p role="status" className="mt-4 text-sm text-slate-400">No accessible unarchived repositories were found for this account.</p> : <>
      {rows.every(row => row.already_registered) && <p role="status" className="mt-4 text-sm text-slate-400">All available repositories are already registered. You can open their Projects below.</p>}
      <fieldset className="repository-choices" disabled={disabled}>
        <legend className="sr-only">Choose a GitHub repository</legend>
        {!visible.length && <p role="status" className="p-4 text-sm text-slate-400">No repositories match this search.</p>}
        {visible.map(row => <div key={row.github_repository_id} className="repository-choice" data-selected={selectedId === row.github_repository_id}>
          <label className="flex min-w-0 flex-1 gap-3 items-start">
            <input className="mt-1 shrink-0 accent-teal-400" type="radio" name="repository" value={row.github_repository_id} checked={selectedId === row.github_repository_id} disabled={disabled || row.already_registered} onChange={() => choose(row.github_repository_id)} />
            <span className="min-w-0"><span className="block break-all text-sm font-medium text-slate-200">{row.name}</span><span className="block break-all text-xs text-slate-400 mt-1">{row.full_name}</span>{row.description && <span className="block break-words text-xs text-slate-400 mt-2">{row.description}</span>}<span className="block text-xs text-slate-500 mt-2">{row.private ? 'Private' : 'Public'}{row.project_state === 'INACTIVE' ? ' · Registered, inactive' : row.already_registered ? ' · Already registered' : ''}</span></span>
          </label>
          {row.project_uid && <button type="button" aria-label={`View Project for ${row.name}`} className="text-xs text-teal-300 underline underline-offset-4 shrink-0" disabled={disabled} onClick={() => viewProject(row.project_uid!)}>{row.project_state === 'INACTIVE' ? 'View inactive Project' : 'View Project'}</button>}
        </div>)}
      </fieldset>
    </>}
  </>;
}
