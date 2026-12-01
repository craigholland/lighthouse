import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { getProject, listProjects } from './api/projects';
import { getRepoAccount, listRepoAccounts, RepoAccountApiError, type RepoAccount } from './api/repoAccounts';
import { alpha } from './test/projects';
import { organization, personal } from './test/repoAccounts';
import { githubConfiguration } from './api/github';
import { unconfigured } from './test/github';

vi.mock('./api/projects', async importOriginal => ({ ...await importOriginal<typeof import('./api/projects')>(), listProjects: vi.fn(), getProject: vi.fn() }));
vi.mock('./api/repoAccounts', async importOriginal => ({ ...await importOriginal<typeof import('./api/repoAccounts')>(), listRepoAccounts: vi.fn(), getRepoAccount: vi.fn() }));
vi.mock('./api/github', async importOriginal => ({ ...await importOriginal<typeof import('./api/github')>(), githubConfiguration: vi.fn() }));

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(listProjects).mockResolvedValue([alpha]);
  vi.mocked(getProject).mockResolvedValue(alpha);
  vi.mocked(listRepoAccounts).mockResolvedValue([personal, organization]);
  vi.mocked(getRepoAccount).mockImplementation(async id => id === personal.uid ? personal : organization);
  vi.mocked(githubConfiguration).mockResolvedValue(unconfigured);
});
afterEach(() => vi.unstubAllGlobals());

async function start() {
  render(<App />);
  await screen.findByRole('heading', { name: alpha.name });
}
async function openAccounts(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: 'Settings' }));
  await user.click(screen.getByRole('button', { name: 'Repo Account' }));
}

describe('stored Repo Accounts', () => {
  it('loads on first expansion and renders persisted labels with login fallback', async () => {
    const user = userEvent.setup();
    await start();
    expect(listRepoAccounts).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Settings' }));
    expect(listRepoAccounts).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Repo Account' }));
    const navigation = screen.getByRole('group', { name: 'Repo Account navigation' });
    expect(await within(navigation).findByRole('button', { name: personal.label })).toBeVisible();
    expect(within(navigation).getByRole('button', { name: organization.login })).toBeVisible();
    expect(within(navigation).getByRole('button', { name: 'Add Repo Account' })).toBeVisible();
    expect(within(screen.getByRole('main')).getByRole('heading', { name: '2 accounts registered' })).toBeVisible();
    expect(screen.queryByText('No accounts registered')).not.toBeInTheDocument();
  });

  it('selects actual detail records and displays both identities and account types', async () => {
    const user = userEvent.setup();
    await start();
    await openAccounts(user);
    await user.click(await screen.findByRole('button', { name: personal.label }));
    expect(await screen.findByRole('heading', { name: personal.label })).toBeVisible();
    expect(getRepoAccount).toHaveBeenCalledWith(personal.uid, expect.any(AbortSignal));
    const main = screen.getByRole('main');
    for (const value of [personal.login, personal.github_id, personal.uid, 'Individual']) expect(within(main).getByText(value)).toBeVisible();
    expect(within(main).getByText(/does not establish active GitHub authorization/)).toBeVisible();
    expect(within(main).queryByText(/^(Connected|Verified|Authorized)$/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: personal.label })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('button', { name: 'Repo Account' })).not.toHaveAttribute('aria-current');
    await user.click(screen.getByRole('button', { name: organization.login }));
    expect(await screen.findByRole('heading', { name: organization.login })).toBeVisible();
    expect(within(main).getByText('Organization')).toBeVisible();
    expect(within(main).getByText(organization.github_id)).toBeVisible();
    expect(within(main).queryByText(personal.uid)).not.toBeInTheDocument();
  });

  it('shows a truthful empty state only after a successful empty list', async () => {
    vi.mocked(listRepoAccounts).mockResolvedValue([]);
    const user = userEvent.setup();
    await start();
    await openAccounts(user);
    expect(await within(screen.getByRole('main')).findByRole('heading', { name: 'No accounts registered' })).toBeVisible();
    expect(within(screen.getByRole('group', { name: 'Repo Account navigation' })).getByText('No accounts registered')).toBeVisible();
  });

  it('shows loading and does not navigate away when a pending list completes', async () => {
    let finish!: (accounts: RepoAccount[]) => void;
    vi.mocked(listRepoAccounts).mockReturnValue(new Promise(resolve => { finish = resolve; }));
    const user = userEvent.setup();
    await start();
    await openAccounts(user);
    expect(screen.getByRole('heading', { name: 'Loading Repo Accounts…' })).toBeVisible();
    expect(screen.queryByText('No accounts registered')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Agents' }));
    await act(async () => finish([personal]));
    expect(screen.getByRole('heading', { level: 1, name: 'Agent Registry' })).toBeVisible();
    expect(screen.queryByRole('button', { name: personal.label })).not.toBeInTheDocument();
  });

  it('keeps schema/backend failure distinct from empty and supports explicit retry', async () => {
    vi.mocked(listRepoAccounts).mockRejectedValueOnce(new RepoAccountApiError('database', 'Account schema unavailable.'));
    const user = userEvent.setup();
    await start();
    await openAccounts(user);
    expect(await screen.findByRole('heading', { name: 'Unable to load Repo Accounts' })).toBeVisible();
    expect(screen.getByText('Accounts unavailable')).toBeVisible();
    expect(screen.queryByText('No accounts registered')).not.toBeInTheDocument();
    await user.click(within(screen.getByRole('main')).getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('button', { name: personal.label })).toBeVisible();
    expect(listRepoAccounts).toHaveBeenCalledTimes(2);
  });

  it('preserves account detail and cached list through folds without reloading Projects', async () => {
    const user = userEvent.setup();
    await start();
    await openAccounts(user);
    await user.click(await screen.findByRole('button', { name: personal.label }));
    await screen.findByRole('heading', { name: personal.label });
    await user.click(screen.getByRole('button', { name: 'Settings' }));
    expect(screen.queryByRole('button', { name: personal.label })).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: personal.label })).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Settings' }));
    expect(screen.getByRole('button', { name: personal.label })).toBeVisible();
    expect(listRepoAccounts).toHaveBeenCalledTimes(1);
    expect(getRepoAccount).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole('button', { name: 'Projects' }));
    await user.click(screen.getByRole('button', { name: alpha.name }));
    expect(await screen.findByRole('heading', { name: alpha.name })).toBeVisible();
    expect(listProjects).toHaveBeenCalledTimes(1);
  });

  it('keeps authorization and UI saving disabled when GitHub is unconfigured despite stored accounts', async () => {
    const user = userEvent.setup();
    await start();
    await openAccounts(user);
    await screen.findByRole('button', { name: personal.label });
    const network = vi.fn();
    vi.stubGlobal('fetch', network);
    await user.click(screen.getByRole('button', { name: 'Add Repo Account' }));
    await user.type(screen.getByRole('textbox', { name: /Account label/ }), 'Unsaved{Enter}');
    for (const name of ['Connect GitHub', 'Save Account']) {
      const button = screen.getByRole('button', { name });
      expect(button).toBeDisabled();
      await user.click(button);
    }
    expect(network).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.getByRole('button', { name: 'Repo Account' })).toHaveFocus();
    expect(screen.getByRole('button', { name: personal.label })).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Add Repo Account' }));
    expect(screen.getByRole('textbox', { name: /Account label/ })).toHaveValue('');
  });

  it('hides old details while loading, ignores late results and supports not-found retry', async () => {
    let finish!: (account: RepoAccount) => void;
    vi.mocked(getRepoAccount).mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
    vi.mocked(getRepoAccount).mockRejectedValueOnce(new RepoAccountApiError('not-found', 'Account no longer exists.'));
    const user = userEvent.setup();
    await start();
    await openAccounts(user);
    await user.click(await screen.findByRole('button', { name: personal.label }));
    expect(screen.getByRole('heading', { name: 'Loading Repo Account…' })).toBeVisible();
    await user.click(screen.getByRole('button', { name: organization.login }));
    expect(await screen.findByRole('heading', { name: 'Repo Account not found' })).toBeVisible();
    await act(async () => finish(personal));
    expect(screen.queryByRole('heading', { name: personal.label })).not.toBeInTheDocument();
    await user.click(within(screen.getByRole('main')).getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('heading', { name: organization.login })).toBeVisible();
    await waitFor(() => expect(screen.getByText(organization.github_id)).toBeVisible());
  });
});
