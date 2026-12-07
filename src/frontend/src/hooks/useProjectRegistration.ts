import { useEffect, useRef, useState } from 'react';
import { listRepoAccounts, type RepoAccount } from '../api/repoAccounts';
import { listProjects, type Project } from '../api/projects';
import { discoverRepositories, registerProject, hasProjectNameText, ProjectRegistrationError, type ProjectRegistrationInput, type RepositorySelection } from '../api/projectRegistration';

type Accounts = { status: 'idle' } | { status: 'loading' } | { status: 'ready'; rows: RepoAccount[] } | { status: 'error' };
type Repositories = { status: 'idle' | 'loading' } | { status: 'ready'; rows: RepositorySelection[] } | { status: 'error'; error: ProjectRegistrationError };
type Draft = { repositoryId: string; name: string; description: string };
type Selection = { accountUid: string; repositories: Repositories; draft: Draft | null; notice: string };
type Submission = { status: 'idle' } | { status: 'failed'; error: ProjectRegistrationError }
  | { status: 'saving'; input: ProjectRegistrationInput }
  | { status: 'uncertain'; input: ProjectRegistrationInput; error: ProjectRegistrationError; resolution: 'unchecked' | 'absent' | 'unavailable' }
  | { status: 'reconciling'; input: ProjectRegistrationInput; error: ProjectRegistrationError }
  | { status: 'registered'; project: Project; origin: 'created' | 'existing'; workspace: 'loading' | 'failed' };
const emptySelection = (): Selection => ({ accountUid: '', repositories: { status: 'idle' }, draft: null, notice: '' });
const safeError = (error: unknown) => error instanceof ProjectRegistrationError ? error : new ProjectRegistrationError('unavailable', 'Repository information could not be loaded. Try again after the connection recovers.');

// App-lifetime workflow ownership retains an uncertain Save across ordinary navigation.
// Controllers identify request generations; they are not competing selected identities.
export function useProjectRegistration(active: boolean, onSaved: (project: Project, origin: 'created' | 'existing') => Promise<void>) {
  const [accounts, setAccounts] = useState<Accounts>({ status: 'idle' });
  const [selection, setSelection] = useState<Selection>(emptySelection);
  const [submission, setSubmission] = useState<Submission>({ status: 'idle' });
  const submissionRef = useRef<Submission>(submission); // Synchronous admission guard, also read on re-entry.
  const accountsRequest = useRef<AbortController | null>(null);
  const repositoryRequest = useRef<AbortController | null>(null);
  const saveRequest = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const savedCallback = useRef(onSaved);
  savedCallback.current = onSaved;
  function transition(next: Submission) { submissionRef.current = next; setSubmission(next); }

  async function refresh(accountUid = selection.accountUid) {
    if (!accountUid) return;
    repositoryRequest.current?.abort();
    const controller = new AbortController(); repositoryRequest.current = controller;
    setSelection(current => ({ ...current, repositories: { status: 'loading' } }));
    try {
      const rows = await discoverRepositories(accountUid, controller.signal);
      if (!mounted.current || controller.signal.aborted || repositoryRequest.current !== controller) return;
      setSelection(current => {
        const retained = current.draft && rows.some(row => row.github_repository_id === current.draft!.repositoryId && !row.already_registered);
        return { ...current, repositories: { status: 'ready', rows }, draft: retained ? current.draft : null, notice: current.draft && !retained ? 'The selected repository is no longer eligible. Choose another repository; no replacement was selected.' : current.notice };
      });
    } catch (error) {
      if (!mounted.current || controller.signal.aborted || repositoryRequest.current !== controller) return;
      setSelection(current => ({ ...current, repositories: { status: 'error', error: safeError(error) } }));
    }
  }
  function chooseAccount(uid: string) {
    repositoryRequest.current?.abort();
    setSelection({ ...emptySelection(), accountUid: uid });
    transition({ status: 'idle' });
    if (uid) void refresh(uid);
  }
  async function loadAccounts() {
    accountsRequest.current?.abort();
    const controller = new AbortController(); accountsRequest.current = controller;
    setAccounts({ status: 'loading' });
    try {
      const rows = await listRepoAccounts(controller.signal);
      if (!mounted.current || controller.signal.aborted) return;
      setAccounts({ status: 'ready', rows });
      const pending = submissionRef.current;
      if (pending.status === 'uncertain') {
        if (rows.some(row => row.uid === pending.input.repo_account_uid)) {
          setSelection({ ...emptySelection(), accountUid: pending.input.repo_account_uid, draft: { repositoryId: pending.input.github_repository_id, name: pending.input.name, description: pending.input.description } });
          void refresh(pending.input.repo_account_uid);
        }
      } else if (rows.length === 1) chooseAccount(rows[0].uid);
    } catch {
      if (mounted.current && !controller.signal.aborted) setAccounts({ status: 'error' });
    }
  }
  useEffect(() => {
    if (active) void loadAccounts();
    else {
      accountsRequest.current?.abort(); repositoryRequest.current?.abort();
      setSelection(emptySelection());
      if (submissionRef.current.status !== 'uncertain') transition({ status: 'idle' });
    }
    return () => { accountsRequest.current?.abort(); repositoryRequest.current?.abort(); };
  }, [active]);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; accountsRequest.current?.abort(); repositoryRequest.current?.abort(); saveRequest.current?.abort(); };
  }, []);

  const rows = selection.repositories.status === 'ready' ? selection.repositories.rows : [];
  const selected = rows.find(row => row.github_repository_id === selection.draft?.repositoryId);
  const busy = submission.status === 'saving' || submission.status === 'reconciling' || submission.status === 'registered' && submission.workspace === 'loading';
  const held = busy || submission.status === 'uncertain' || submission.status === 'registered';
  const canSave = !held && accounts.status === 'ready' && accounts.rows.some(row => row.uid === selection.accountUid) && selected !== undefined && !selected.already_registered && !!selection.draft && hasProjectNameText(selection.draft.name);
  function chooseRepository(id: string) {
    if (held) return;
    const row = rows.find(row => row.github_repository_id === id && !row.already_registered);
    if (!row || selection.draft?.repositoryId === id) return;
    setSelection(current => ({ ...current, draft: { repositoryId: id, name: row.name, description: row.description }, notice: '' }));
    transition({ status: 'idle' });
  }
  function edit(field: 'name' | 'description', value: string) {
    if (!held) setSelection(current => ({ ...current, draft: current.draft ? { ...current.draft, [field]: value } : null }));
  }
  async function finish(project: Project, origin: 'created' | 'existing') {
    transition({ status: 'registered', project, origin, workspace: 'loading' });
    setSelection(current => ({ ...current, draft: null }));
    try { await savedCallback.current(project, origin); }
    catch { if (mounted.current) transition({ status: 'registered', project, origin, workspace: 'failed' }); }
  }
  async function save() {
    if (!canSave || submissionRef.current.status === 'saving' || !selection.draft) return;
    const input = { repo_account_uid: selection.accountUid, github_repository_id: selection.draft.repositoryId, name: selection.draft.name, description: selection.draft.description };
    const controller = new AbortController(); saveRequest.current = controller;
    transition({ status: 'saving', input });
    try {
      const result = await registerProject(input, controller.signal);
      if (mounted.current && !controller.signal.aborted) await finish(result, 'created');
    } catch (error) {
      if (!mounted.current || controller.signal.aborted) return;
      const failure = safeError(error);
      if (failure.uncertain) transition({ status: 'uncertain', input, error: failure, resolution: 'unchecked' });
      else {
        transition({ status: 'failed', error: failure });
        if (['repository_inaccessible', 'repository_archived'].includes(failure.code)) setSelection(current => ({ ...current, draft: null, repositories: { status: 'error', error: failure }, notice: '' }));
        if (failure.code === 'duplicate_repository') void refresh(input.repo_account_uid);
      }
    }
  }
  async function reconcile() {
    const pending = submissionRef.current;
    if (pending.status !== 'uncertain') return;
    transition({ status: 'reconciling', input: pending.input, error: pending.error });
    const controller = new AbortController(); saveRequest.current = controller;
    try {
      const projects = await listProjects(controller.signal, 'ALL');
      if (!mounted.current || controller.signal.aborted) return;
      const found = projects.find(row => row.github_repository_id === pending.input.github_repository_id);
      if (found) await finish(found, 'existing'); // Do not attribute a competing write to this request.
      else transition({ ...pending, resolution: 'absent' });
    } catch {
      if (mounted.current && !controller.signal.aborted) transition({ ...pending, resolution: 'unavailable' });
    }
  }
  function beginNewAttempt() {
    const pending = submissionRef.current;
    if (pending.status !== 'uncertain' || pending.resolution !== 'absent') return;
    transition({ status: 'idle' });
    setSelection(current => ({ ...current, accountUid: pending.input.repo_account_uid, draft: { repositoryId: pending.input.github_repository_id, name: pending.input.name, description: pending.input.description }, notice: 'The earlier Save may still finish. A new Save will recheck access and reject an existing registration.' }));
    void refresh(pending.input.repo_account_uid);
  }
  return { accounts, selection, submission, busy, held, canSave, selected, chooseAccount, chooseRepository, edit, refresh, loadAccounts, save, reconcile, beginNewAttempt, retryWorkspace: () => submission.status === 'registered' && finish(submission.project, submission.origin) };
}
