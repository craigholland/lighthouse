import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { listProjects, getProject } from './api/projects';
import { listRepoAccounts, getRepoAccount } from './api/repoAccounts';
import { discoverRepositories, registerProject, ProjectRegistrationError, type RepositorySelection } from './api/projectRegistration';
import { personal, organization } from './test/repoAccounts';
import { alpha } from './test/projects';

vi.mock('./api/projects', async original => ({ ...await original<typeof import('./api/projects')>(), listProjects: vi.fn(), getProject: vi.fn() }));
vi.mock('./api/repoAccounts', async original => ({ ...await original<typeof import('./api/repoAccounts')>(), listRepoAccounts: vi.fn(), getRepoAccount: vi.fn() }));
vi.mock('./api/projectRegistration', async original => ({ ...await original<typeof import('./api/projectRegistration')>(), discoverRepositories: vi.fn(), registerProject: vi.fn() }));
const repositories: RepositorySelection[] = [
  { github_repository_id: '9007199254740993', github_owner_id: personal.github_id, name: 'alpha_repo', full_name: 'synthetic-user/alpha_repo', description: 'Original description', private: false, already_registered: false, project_uid: null, project_state: null },
  { github_repository_id: '9223372036854775807', github_owner_id: personal.github_id, name: 'beta_private', full_name: 'synthetic-user/beta_private', description: '', private: true, already_registered: false, project_uid: null, project_state: null },
  { github_repository_id: '222', github_owner_id: personal.github_id, name: 'gamma_registered', full_name: 'synthetic-user/gamma_registered', description: 'Registered description', private: false, already_registered: true, project_uid: alpha.uid, project_state: 'ACTIVE' },
];
const persisted = { ...alpha, uid: '00000000-0000-4000-8000-000000000099', repo_account_uid: personal.uid, github_repository_id: repositories[0].github_repository_id, github_repository: repositories[0].full_name, name: 'alpha_repo', description: 'Original description' };
const discover = vi.mocked(discoverRepositories), save = vi.mocked(registerProject), list = vi.mocked(listProjects), accounts = vi.mocked(listRepoAccounts);
function deferred<T>() { let resolve!: (value: T) => void; let reject!: (error: unknown) => void; const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; }); return { promise, resolve, reject }; }
beforeEach(() => {
  vi.resetAllMocks();
  list.mockResolvedValue([]); accounts.mockResolvedValue([personal]);
  discover.mockResolvedValue(repositories);
  save.mockResolvedValue(persisted);
  vi.mocked(getProject).mockResolvedValue(persisted);
  vi.mocked(getRepoAccount).mockResolvedValue(personal);
});
async function enter() {
  const user = userEvent.setup(); render(<App />);
  await user.click(screen.getByRole('button', { name: 'Add Project' }));
  return user;
}
async function choose() {
  const user = await enter();
  await user.click(await screen.findByRole('radio', { name: /^alpha_repo/ }));
  return user;
}

describe('Add Project workflow', () => {
  it('auto-selects one account, preserves backend order, shows public/private and disables registered choices', async () => {
    await enter();
    const radios = await screen.findAllByRole('radio');
    expect(screen.getByRole('combobox', { name: 'Repo Account' })).toHaveValue(personal.uid);
    expect(discover.mock.calls[0][0]).toBe(personal.uid);
    expect(radios.map(row => (row as HTMLInputElement).value)).toEqual(repositories.map(row => row.github_repository_id));
    expect(radios[2]).toBeDisabled();
    expect(screen.getByText('Private')).toBeInTheDocument(); expect(screen.getAllByText(/Public/)).toHaveLength(2);
    expect(screen.getByRole('button', { name: 'Save Project' })).toBeDisabled();
  });
  it('requires explicit selection among multiple labeled/personal/organization accounts', async () => {
    accounts.mockResolvedValue([personal, organization]); const user = await enter();
    const select = await screen.findByRole('combobox', { name: 'Repo Account' });
    expect(select).toHaveValue(''); expect(discover).not.toHaveBeenCalled();
    expect(screen.getByRole('option', { name: /Synthetic Personal.*Individual/ })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /synthetic-organization.*Organization/ })).toBeInTheDocument();
    await user.selectOptions(select, organization.uid);
    await screen.findAllByRole('radio'); expect(discover.mock.calls[0][0]).toBe(organization.uid);
  });
  it('shows no-account guidance and navigates to existing Add Repo Account', async () => {
    accounts.mockResolvedValue([]); const user = await enter();
    await user.click(await screen.findByRole('button', { name: 'Add Repo Account' }));
    expect(await screen.findByRole('heading', { name: 'Add Repo Account' })).toBeInTheDocument();
    expect(discover).not.toHaveBeenCalled();
  });
  it('separates account loading/failure/retry from an empty account list', async () => {
    const pending = deferred<typeof personal[]>(); accounts.mockReturnValueOnce(pending.promise);
    const user = await enter(); expect(screen.getByText('Loading Repo Accounts…')).toBeInTheDocument();
    await act(async () => pending.reject(new Error('private path')));
    expect(screen.getByText('Repo Accounts could not be loaded.')).toBeInTheDocument();
    expect(screen.queryByText('private path')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry accounts' }));
    await screen.findAllByRole('radio');
  });
  it('searches names case-insensitively without network traffic and preserves edited drafts', async () => {
    const user = await choose();
    const name = screen.getByLabelText('PROJECT NAME'); expect(name).toHaveValue('alpha_repo');
    await user.clear(name); await user.type(name, 'User edited name');
    await user.clear(screen.getByLabelText('PROJECT DESCRIPTION')); await user.type(screen.getByLabelText('PROJECT DESCRIPTION'), 'Edited description');
    await user.type(screen.getByRole('searchbox'), 'BETA');
    expect(screen.getAllByRole('radio')).toHaveLength(1);
    expect(screen.getByLabelText('PROJECT NAME')).toHaveValue('User edited name');
    await user.clear(screen.getByRole('searchbox')); await user.type(screen.getByRole('searchbox'), 'not-a-match');
    expect(screen.getByText('No repositories match this search.')).toBeInTheDocument();
    await user.clear(screen.getByRole('searchbox'));
    expect(screen.getByRole('radio', { name: /^alpha_repo/ })).toBeChecked();
    expect(screen.getByLabelText('PROJECT DESCRIPTION')).toHaveValue('Edited description');
    expect(discover).toHaveBeenCalledTimes(1); expect(save).not.toHaveBeenCalled();
  });
  it('initializes a new metadata draft only when another repository is selected', async () => {
    const user = await choose();
    await user.type(screen.getByLabelText('PROJECT NAME'), ' edited');
    await user.click(screen.getByRole('radio', { name: /^beta_private/ }));
    expect(screen.getByLabelText('PROJECT NAME')).toHaveValue('beta_private');
    expect(screen.getByLabelText('PROJECT DESCRIPTION')).toHaveValue('');
    expect(screen.getByRole('button', { name: 'Save Project' })).toBeEnabled();
    await user.clear(screen.getByLabelText('PROJECT NAME')); await user.type(screen.getByLabelText('PROJECT NAME'), '   ');
    expect(screen.getByRole('button', { name: 'Save Project' })).toBeDisabled();
  });
  it('refresh preserves exact selected identity and user edits across a rename', async () => {
    const user = await choose(); await user.type(screen.getByLabelText('PROJECT NAME'), ' local');
    discover.mockResolvedValueOnce([{ ...repositories[0], name: 'renamed', full_name: 'new-login/renamed' }]);
    await user.click(screen.getByRole('button', { name: 'Refresh repositories' }));
    expect(await screen.findByRole('radio', { name: /^renamed/ })).toBeChecked();
    expect(screen.getByLabelText('PROJECT NAME')).toHaveValue('alpha_repo local');
    expect(screen.getByLabelText('PROJECT DESCRIPTION')).toHaveValue('Original description');
  });
  it.each(['missing', 'registered'])('refresh clears a selection that became %s without choosing a replacement', async kind => {
    const user = await choose();
    discover.mockResolvedValueOnce(kind === 'missing' ? [repositories[1]] : [{ ...repositories[0], already_registered: true, project_uid: alpha.uid, project_state: 'ACTIVE' }]);
    await user.click(screen.getByRole('button', { name: 'Refresh repositories' }));
    await screen.findByText(/selected repository is no longer eligible/);
    expect(screen.queryByLabelText('PROJECT NAME')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save Project' })).toBeDisabled();
    expect(screen.getAllByRole('radio').every(row => !(row as HTMLInputElement).checked)).toBe(true);
  });
  it('clears incompatible drafts on account change and ignores out-of-order discovery', async () => {
    accounts.mockResolvedValue([personal, organization]); const first = deferred<RepositorySelection[]>(); discover.mockReturnValueOnce(first.promise);
    const user = await enter(); const select = await screen.findByRole('combobox', { name: 'Repo Account' });
    await user.selectOptions(select, personal.uid); const oldSignal = discover.mock.calls[0][1]!;
    await user.selectOptions(select, organization.uid);
    await screen.findAllByRole('radio'); await user.click(screen.getByRole('radio', { name: /^beta_private/ }));
    await user.type(screen.getByLabelText('PROJECT NAME'), ' organization draft');
    await act(async () => first.resolve([{ ...repositories[0], name: 'late old result' }]));
    expect(oldSignal.aborted).toBe(true); expect(screen.queryByText('late old result')).not.toBeInTheDocument();
    await user.selectOptions(select, personal.uid);
    await screen.findAllByRole('radio'); expect(screen.queryByLabelText('PROJECT NAME')).not.toBeInTheDocument();
  });
  it('distinguishes successful empty, no remaining eligible choices and provider failures', async () => {
    discover.mockResolvedValueOnce([]); const user = await enter();
    expect(await screen.findByText(/No accessible unarchived repositories/)).toBeInTheDocument();
    discover.mockResolvedValueOnce([repositories[2]]);
    await user.click(screen.getByRole('button', { name: 'Refresh repositories' }));
    await screen.findByText(/All available repositories are already registered/);
    discover.mockRejectedValueOnce(new ProjectRegistrationError('provider_unavailable', 'GitHub is unavailable.'));
    await user.click(screen.getByRole('button', { name: 'Refresh repositories' }));
    await screen.findByText('GitHub is unavailable.');
    expect(screen.queryByText(/No accessible unarchived/)).not.toBeInTheDocument();
  });
  it('offers existing account authorization recovery without an independent auth implementation', async () => {
    discover.mockRejectedValue(new ProjectRegistrationError('reconnect', 'Review GitHub access.'));
    const user = await enter(); await user.click(await screen.findByRole('button', { name: 'Review account authorization' }));
    expect(await screen.findByText('Stored GitHub repository-owner metadata')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reconnect GitHub' })).toBeInTheDocument();
    expect(save).not.toHaveBeenCalled();
  });
  it('shows rate-limit delay without automatic retry and safely retains edited data', async () => {
    const user = await choose(); await user.type(screen.getByLabelText('PROJECT NAME'), ' retained');
    save.mockRejectedValueOnce(new ProjectRegistrationError('provider_rate_limited', 'GitHub is rate limited.', false, 120));
    await user.click(screen.getByRole('button', { name: 'Save Project' }));
    await screen.findByText('Wait at least 120 seconds before retrying.');
    expect(screen.getByRole('alert')).toHaveFocus();
    expect(screen.getByLabelText('PROJECT NAME')).toHaveValue('alpha_repo retained');
    expect(save).toHaveBeenCalledTimes(1);
  });
  it('submits exact identity and edited text, refreshes Workspace, selects persisted uid and focuses details', async () => {
    const user = await choose(); await user.clear(screen.getByLabelText('PROJECT NAME')); await user.type(screen.getByLabelText('PROJECT NAME'), 'Chosen name');
    const saved = { ...persisted, name: 'Chosen name', github_repository: 'renamed-owner/renamed' };
    save.mockResolvedValueOnce(saved); list.mockResolvedValue([saved]); vi.mocked(getProject).mockResolvedValue(saved);
    await user.click(screen.getByRole('button', { name: 'Save Project' }));
    expect(await screen.findByRole('heading', { name: 'Chosen name' })).toBeInTheDocument();
    expect(save.mock.calls[0][0]).toEqual({ repo_account_uid: personal.uid, github_repository_id: '9007199254740993', name: 'Chosen name', description: 'Original description' });
    expect(screen.getByRole('button', { name: 'Chosen name' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByText('Project registered successfully.')).toBeInTheDocument();
    expect(screen.getByText('renamed-owner/renamed')).toBeInTheDocument();
    expect(screen.getByText(saved.uid)).toBeInTheDocument(); expect(screen.getByRole('main')).toHaveFocus();
    expect(save).toHaveBeenCalledTimes(1);
  });
  it('locks repeated Save, Cancel, account choices and navigation while Save is admitted', async () => {
    const pending = deferred<typeof persisted>(); save.mockReturnValueOnce(pending.promise);
    const user = await choose(); await user.click(screen.getByRole('button', { name: 'Save Project' }));
    expect(screen.getByRole('button', { name: 'Saving Project…' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Agents' })).toBeDisabled();
    expect(screen.getByRole('combobox', { name: 'Repo Account' })).toBeDisabled(); expect(screen.getByLabelText('PROJECT NAME')).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Agents' })); expect(save).toHaveBeenCalledTimes(1);
    save.mockRejectedValueOnce(new ProjectRegistrationError('provider_unavailable', 'Try later.'));
    await act(async () => pending.reject(new ProjectRegistrationError('provider_unavailable', 'Try later.')));
    expect(screen.getByRole('button', { name: 'Agents' })).toBeEnabled();
  });
  it('distinguishes created Project from failed Workspace refresh and retries only GET', async () => {
    const user = await choose(); list.mockRejectedValueOnce(new Error('private list failure'));
    await user.click(screen.getByRole('button', { name: 'Save Project' }));
    await screen.findByText('Registration is confirmed, but the Workspace list could not be refreshed.');
    expect(screen.getByText('Registration is confirmed, but the Workspace list could not be refreshed.').closest('[role="status"]')).toHaveFocus();
    expect(screen.queryByText('private list failure')).not.toBeInTheDocument();
    list.mockResolvedValue([persisted]); await user.click(screen.getByRole('button', { name: 'Retry Workspace refresh' }));
    await screen.findByRole('heading', { name: persisted.name }); expect(save).toHaveBeenCalledTimes(1);
  });
  it('refreshes duplicate registration status and allows opening the existing Project', async () => {
    const user = await choose();
    save.mockRejectedValueOnce(new ProjectRegistrationError('duplicate_repository', 'This repository is already registered.'));
    discover.mockResolvedValueOnce([{ ...repositories[0], already_registered: true, project_uid: persisted.uid }]);
    await user.click(screen.getByRole('button', { name: 'Save Project' }));
    await waitFor(() => expect(discover).toHaveBeenCalledTimes(2));
    const link = await screen.findByRole('button', { name: 'View Project for alpha_repo' });
    expect(screen.getByRole('radio')).toBeDisabled(); await user.click(link);
    await screen.findByRole('heading', { name: persisted.name }); expect(save).toHaveBeenCalledTimes(1);
  });
  it.each(['repository_archived', 'repository_inaccessible'])('invalidates a selected repository on Save rejection %s', async code => {
    const user = await choose(); save.mockRejectedValueOnce(new ProjectRegistrationError(code, 'Choose another repository.'));
    await user.click(screen.getByRole('button', { name: 'Save Project' }));
    await waitFor(() => expect(screen.queryByLabelText('PROJECT NAME')).not.toBeInTheDocument());
    expect(screen.getByRole('button', { name: 'Save Project' })).toBeDisabled();
  });
  it('holds uncertain Save across navigation and reconciles actual storage without another POST', async () => {
    const user = await choose(); save.mockRejectedValueOnce(new ProjectRegistrationError('network', 'Unknown result.', true));
    await user.click(screen.getByRole('button', { name: 'Save Project' })); await screen.findByText('Save outcome is uncertain');
    expect(screen.getByText('Save outcome is uncertain').closest('[role="alert"]')).toHaveFocus();
    expect(screen.getByRole('button', { name: 'Save Project' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Return to Projects' }));
    await user.click(screen.getByRole('button', { name: /Reopen Add Project to check/ }));
    await screen.findByText('Save outcome is uncertain'); list.mockResolvedValue([persisted]);
    await user.click(screen.getByRole('button', { name: 'Check registered Projects' }));
    await screen.findByRole('heading', { name: persisted.name });
    expect(screen.getByText('Stored Project found. The earlier Save was not retried.')).toBeInTheDocument(); expect(save).toHaveBeenCalledTimes(1);
  });
  it('never retries uncertain persistence after failed/absent reconciliation without an explicit new attempt', async () => {
    const user = await choose(); save.mockRejectedValueOnce(new ProjectRegistrationError('storage_unavailable', 'Unknown result.', true));
    await user.click(screen.getByRole('button', { name: 'Save Project' })); await screen.findByText('Save outcome is uncertain');
    list.mockRejectedValueOnce(new Error('private storage'));
    await user.click(screen.getByRole('button', { name: 'Check registered Projects' }));
    await screen.findByText('Registered Projects could not be checked. No Save was retried.');
    expect(screen.queryByRole('button', { name: 'Prepare a new attempt' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Check registered Projects' }));
    await screen.findByText(/No Project for this repository is visible yet/);
    expect(save).toHaveBeenCalledTimes(1); expect(screen.getByRole('button', { name: 'Save Project' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Prepare a new attempt' }));
    await screen.findByRole('radio', { name: /^alpha_repo/ }); expect(screen.getByLabelText('PROJECT NAME')).toHaveValue('alpha_repo');
    expect(save).toHaveBeenCalledTimes(1);
  });
  it('Cancel aborts discovery, discards the draft and restores focus; late results do not change the view', async () => {
    const pending = deferred<RepositorySelection[]>(); discover.mockReturnValueOnce(pending.promise); const user = await enter();
    await waitFor(() => expect(discover).toHaveBeenCalledTimes(1)); const signal = discover.mock.calls[0][1]!;
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.getByRole('button', { name: 'Projects' })).toHaveFocus(); expect(signal.aborted).toBe(true);
    await act(async () => pending.resolve(repositories)); expect(screen.queryByRole('radio')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Add Project' })); await screen.findAllByRole('radio');
    expect(screen.queryByLabelText('PROJECT NAME')).not.toBeInTheDocument(); expect(save).not.toHaveBeenCalled();
  });
  it('folding the current accordion preserves the draft without duplicate discovery', async () => {
    const user = await choose(); await user.type(screen.getByLabelText('PROJECT NAME'), ' kept');
    await user.click(screen.getByRole('button', { name: 'Projects' }));
    expect(screen.getByLabelText('PROJECT NAME')).toHaveValue('alpha_repo kept');
    await user.click(screen.getByRole('button', { name: 'Projects' }));
    expect(discover).toHaveBeenCalledTimes(1); expect(save).not.toHaveBeenCalled();
  });
  it('Enter in search filters results without implicitly saving a selected Project', async () => {
    const user = await choose(); await user.type(screen.getByRole('searchbox'), 'alpha{Enter}');
    expect(screen.getByRole('radio', { name: /^alpha_repo/ })).toBeChecked();
    expect(save).not.toHaveBeenCalled();
  });
  it('retains signed-64-bit identity through search, radio selection and Save', async () => {
    const user = await enter(); await screen.findAllByRole('radio');
    await user.type(screen.getByRole('searchbox'), 'BETA');
    await user.click(screen.getByRole('radio', { name: /^beta_private/ }));
    const saved = { ...persisted, github_repository_id: '9223372036854775807', github_repository: repositories[1].full_name, name: 'beta_private', description: '' };
    save.mockResolvedValueOnce(saved); list.mockResolvedValue([saved]); vi.mocked(getProject).mockResolvedValue(saved);
    await user.click(screen.getByRole('button', { name: 'Save Project' }));
    await screen.findByRole('heading', { name: 'beta_private' });
    expect(save.mock.calls[0][0].github_repository_id).toBe('9223372036854775807');
  });
  it('keeps edits made while an explicit refresh is still pending', async () => {
    const user = await choose(); const pending = deferred<RepositorySelection[]>(); discover.mockReturnValueOnce(pending.promise);
    await user.click(screen.getByRole('button', { name: 'Refresh repositories' }));
    await user.type(screen.getByLabelText('PROJECT DESCRIPTION'), ' typed during refresh');
    await act(async () => pending.resolve(repositories));
    expect(screen.getByLabelText('PROJECT DESCRIPTION')).toHaveValue('Original description typed during refresh');
    expect(screen.getByRole('radio', { name: /^alpha_repo/ })).toBeChecked();
  });
  it('supports keyboard account/search/radio interaction and skips disabled registered controls', async () => {
    const user = await enter(); await screen.findAllByRole('radio');
    expect(screen.getByRole('heading', { name: 'Add Project' })).toHaveFocus();
    await user.tab(); expect(screen.getByRole('combobox', { name: 'Repo Account' })).toHaveFocus();
    await user.tab(); expect(screen.getByRole('button', { name: 'Refresh repositories' })).toHaveFocus();
    await user.tab(); expect(screen.getByRole('searchbox')).toHaveFocus();
    await user.tab(); expect(screen.getByRole('radio', { name: /^alpha_repo/ })).toHaveFocus();
    await user.keyboard(' '); expect(screen.getByRole('radio', { name: /^alpha_repo/ })).toBeChecked();
    await user.keyboard('{ArrowDown}'); expect(screen.getByRole('radio', { name: /^beta_private/ })).toBeChecked();
    await user.tab(); expect(screen.getByRole('button', { name: /View Project for gamma/ })).toHaveFocus();
    await user.tab(); expect(screen.getByLabelText('PROJECT NAME')).toHaveFocus();
  });
  it('ordinary navigation discards the unsaved draft without issuing Save', async () => {
    const user = await choose(); await user.type(screen.getByLabelText('PROJECT NAME'), ' discarded');
    await user.click(screen.getByRole('button', { name: 'Agents' })); await user.click(screen.getByRole('button', { name: 'Projects' }));
    await user.click(screen.getByRole('button', { name: 'Add Project' })); await screen.findAllByRole('radio');
    expect(screen.queryByLabelText('PROJECT NAME')).not.toBeInTheDocument(); expect(save).not.toHaveBeenCalled();
  });
  it('uses backend-compatible nonblank rules while preserving the original name for Save', async () => {
    const user = await choose(); const name = screen.getByLabelText('PROJECT NAME');
    await user.clear(name); await user.type(name, '\u0085\u001c');
    expect(screen.getByRole('button', { name: 'Save Project' })).toBeDisabled();
    await user.clear(name); await user.type(name, '\ufeff');
    expect(screen.getByRole('button', { name: 'Save Project' })).toBeEnabled();
  });
});
