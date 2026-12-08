import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { RepoAccountForm } from './views/RepoAccountForm';
import { AuthorizationPanel } from './views/AuthorizationPanel';
import { authorizationStatus, cancelAuthorization, checkAuthorization, eligibleAccounts, githubConfiguration, GithubApiError, pollAuthorization, saveAccount, startAuthorization, type AuthorizationState } from './api/github';
import { listProjects, getProject } from './api/projects';
import { listRepoAccounts, getRepoAccount } from './api/repoAccounts';
import { configured, unconfigured, pending, authorized, candidate, registration } from './test/github';
import { alpha } from './test/projects';
import { personal } from './test/repoAccounts';

vi.mock('./api/github', async importOriginal => ({ ...await importOriginal<typeof import('./api/github')>(), githubConfiguration: vi.fn(), startAuthorization: vi.fn(), pollAuthorization: vi.fn(), cancelAuthorization: vi.fn(), eligibleAccounts: vi.fn(), saveAccount: vi.fn(), authorizationStatus: vi.fn(), checkAuthorization: vi.fn() }));
vi.mock('./api/projects', async importOriginal => ({ ...await importOriginal<typeof import('./api/projects')>(), listProjects: vi.fn(), getProject: vi.fn() }));
vi.mock('./api/repoAccounts', async importOriginal => ({ ...await importOriginal<typeof import('./api/repoAccounts')>(), listRepoAccounts: vi.fn(), getRepoAccount: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers(); vi.resetAllMocks();
  vi.mocked(githubConfiguration).mockResolvedValue(configured);
  vi.mocked(startAuthorization).mockResolvedValue(pending);
  vi.mocked(pollAuthorization).mockResolvedValue(authorized);
  vi.mocked(authorizationStatus).mockResolvedValue(authorized);
  vi.mocked(cancelAuthorization).mockResolvedValue({ ...pending, status: 'cancelled' });
  vi.mocked(eligibleAccounts).mockResolvedValue([candidate]);
  vi.mocked(saveAccount).mockResolvedValue(registration);
  vi.mocked(listProjects).mockResolvedValue([alpha]); vi.mocked(getProject).mockResolvedValue(alpha);
  vi.mocked(listRepoAccounts).mockResolvedValue([]); vi.mocked(getRepoAccount).mockResolvedValue(personal);
});
afterEach(() => { vi.useRealTimers(); });
// These state-machine checks advance the clock explicitly. Synchronous DOM
// events avoid Testing Library's real-timer microtask drain under fake timers;
// existing user-event tests still cover ordinary typing and keyboard activation.
const user = () => ({
  click: async (element: Element) => { await act(async () => { fireEvent.click(element); }); },
  type: async (element: Element, value: string) => { await act(async () => { fireEvent.change(element, { target: { value } }); }); },
});
async function tick(milliseconds = 1000) { await act(async () => { await vi.advanceTimersByTimeAsync(milliseconds); }); }
async function form() {
  const props = { cancel: vi.fn(), saved: vi.fn(), viewAccount: vi.fn() };
  render(<RepoAccountForm {...props} />); await act(async () => {});
  return props;
}
async function authorize(u: ReturnType<typeof user>) {
  await u.click(screen.getByRole('button', { name: 'Connect GitHub' })); await tick();
}

describe('GitHub registration form', () => {
  it('keeps Connect/Save disabled with helpful setup when unconfigured', async () => {
    vi.mocked(githubConfiguration).mockResolvedValue(unconfigured);
    await form();
    expect(screen.getByRole('button', { name: 'Connect GitHub' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Save Account' })).toBeDisabled();
    expect(screen.getByText(/Operator setup/)).toBeVisible();
  });
  it('shows real-flow verification instructions and bounded polling without secrets', async () => {
    const u = user(); await form();
    await u.click(screen.getByRole('button', { name: 'Connect GitHub' }));
    expect(screen.getByText('ABCD-EFGH')).toBeVisible();
    expect(screen.getByRole('link', { name: /Open GitHub in your browser/ })).toHaveAttribute('href', 'https://github.com/login/device');
    expect(pollAuthorization).not.toHaveBeenCalled();
    await tick();
    expect(pollAuthorization).toHaveBeenCalledTimes(1);
    expect(screen.getByText('Authorized user: synthetic-authorizer')).toBeVisible();
    expect(screen.queryByText(/fixture-(access|refresh)/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save Account' })).toBeDisabled();
  });
  it('requires one explicit eligible selection and preserves the optional label', async () => {
    const u = user(), props = await form();
    await u.type(screen.getByRole('textbox', { name: /Account label/ }), 'Work');
    await authorize(u);
    const radio = screen.getByRole('radio', { name: /synthetic-user/ });
    expect(radio).not.toBeChecked();
    await u.click(radio);
    expect(screen.getByRole('button', { name: 'Save Account' })).toBeEnabled();
    await u.click(screen.getByRole('button', { name: 'Save Account' }));
    expect(saveAccount).toHaveBeenCalledWith(pending.attempt_id, candidate.candidate_id, 'Work', expect.any(AbortSignal));
    expect(props.saved).toHaveBeenCalledWith(registration);
  });
  it('Cancel calls the backend and returns without saving', async () => {
    const u = user(), props = await form();
    await u.click(screen.getByRole('button', { name: 'Connect GitHub' }));
    await u.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(cancelAuthorization).toHaveBeenCalledWith(pending.attempt_id);
    expect(props.cancel).toHaveBeenCalledTimes(1); expect(saveAccount).not.toHaveBeenCalled();
  });
  it.each(['denied', 'expired', 'failed', 'cancelled'] as const)('does not enable Save after %s', async status => {
    vi.mocked(pollAuthorization).mockResolvedValue({ ...authorized, status, can_save: false, message: 'Fixture authorization ended.' });
    const u = user(); await form(); await authorize(u);
    expect(screen.getByText('Fixture authorization ended.')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Save Account' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Connect GitHub again' })).toBeEnabled();
  });
  it('offers verified installation navigation and explicit refresh when no installations exist', async () => {
    vi.mocked(eligibleAccounts).mockResolvedValueOnce([]);
    const u = user(); await form(); await authorize(u);
    expect(screen.getByText(/User authorization alone does not grant repository access/)).toBeVisible();
    expect(screen.getByRole('link', { name: /installation page/ })).toHaveAttribute('href', authorized.installation_url);
    await u.click(screen.getByRole('button', { name: 'Refresh eligible accounts' }));
    expect(eligibleAccounts).toHaveBeenLastCalledWith(pending.attempt_id, true, expect.any(AbortSignal));
    expect(screen.getByRole('radio', { name: /synthetic-user/ })).not.toBeChecked();
  });
  it('indicates duplicates and offers the existing record without saving', async () => {
    vi.mocked(eligibleAccounts).mockResolvedValue([{ ...candidate, repo_account_uid: personal.uid }]);
    const u = user(), props = await form(); await authorize(u);
    await u.click(screen.getByRole('radio', { name: /synthetic-user/ }));
    expect(screen.getByText(/Already registered. Save Account will replace/)).toBeVisible();
    await u.click(screen.getByRole('button', { name: 'View existing account' }));
    expect(props.viewAccount).toHaveBeenCalledWith(personal.uid); expect(saveAccount).not.toHaveBeenCalled();
  });
  it('disables Save at expiry and retains label/selection on recoverable save failure', async () => {
    vi.mocked(saveAccount).mockRejectedValueOnce(new Error('Fixture storage failure'));
    vi.mocked(authorizationStatus).mockResolvedValue({ ...authorized, expires_in: 2 });
    const u = user(); await form(); await authorize(u);
    await u.type(screen.getByRole('textbox', { name: /Account label/ }), 'Keep label');
    await u.click(screen.getByRole('radio', { name: /synthetic-user/ }));
    await u.click(screen.getByRole('button', { name: 'Save Account' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Fixture storage failure');
    expect(screen.getByRole('textbox', { name: /Account label/ })).toHaveValue('Keep label');
    await tick(2100);
    expect(screen.getByRole('button', { name: 'Save Account' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Connect GitHub again' })).toBeEnabled();
  });
  it('unmount cancels the backend attempt and stops local polling', async () => {
    const u = user(); const rendered = render(<RepoAccountForm cancel={vi.fn()} saved={vi.fn()} viewAccount={vi.fn()} />); await act(async () => {});
    await u.click(screen.getByRole('button', { name: 'Connect GitHub' }));
    rendered.unmount(); await tick(2000);
    expect(cancelAuthorization).toHaveBeenCalledWith(pending.attempt_id); expect(pollAuthorization).not.toHaveBeenCalled();
  });
  it('reconnects and cancels when an old attempt has already expired on the server', async () => {
    const u = user(), props = await form(); await authorize(u);
    vi.mocked(cancelAuthorization).mockRejectedValue(new GithubApiError(410, 'Expired'));
    await u.click(screen.getByRole('button', { name: 'Connect GitHub again' }));
    expect(startAuthorization).toHaveBeenCalledTimes(2);
    await u.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(props.cancel).toHaveBeenCalled();
  });
  it('does not turn candidate failures or failed reconnects into an empty-installation success', async () => {
    vi.mocked(eligibleAccounts).mockRejectedValueOnce(new Error('Fixture GitHub unavailable'));
    const u = user(); await form(); await authorize(u);
    expect(screen.getByText(/Eligible accounts could not be loaded/)).toBeVisible();
    expect(screen.queryByText(/No accessible Lighthouse/)).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /installation page/ })).not.toBeInTheDocument();
    vi.mocked(startAuthorization).mockRejectedValueOnce(new Error('Fixture start unavailable'));
    await u.click(screen.getByRole('button', { name: 'Connect GitHub again' }));
    expect(screen.queryByText(/No accessible Lighthouse/)).not.toBeInTheDocument();
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
  });
  it('reads completed status after a lost response without replaying Save', async () => {
    vi.mocked(saveAccount).mockRejectedValueOnce(new Error('Fixture acknowledgement lost'));
    vi.mocked(authorizationStatus).mockResolvedValue({ ...authorized, status: 'completed', can_save: false });
    const u = user(), props = await form(); await authorize(u);
    await u.click(screen.getByRole('radio', { name: /synthetic-user/ }));
    await u.click(screen.getByRole('button', { name: 'Save Account' }));
    expect(saveAccount).toHaveBeenCalledTimes(1);
    expect(props.saved).not.toHaveBeenCalled();
    expect(props.cancel).toHaveBeenCalledWith(expect.stringMatching(/confirms Save completed/));
  });
  it('discards the local draft and reports unconfirmed cancellation if the backend is unavailable', async () => {
    const u = user(), props = await form(); await authorize(u);
    vi.mocked(cancelAuthorization).mockRejectedValue(new Error('Fixture offline'));
    await u.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(props.cancel).toHaveBeenCalledWith(expect.stringMatching(/could not be confirmed/));
  });
  it('cancels a late start ID after the user has already abandoned the form', async () => {
    let finish!: (value: AuthorizationState) => void;
    vi.mocked(startAuthorization).mockReturnValue(new Promise(resolve => { finish = resolve; }));
    const u = user(), props = await form();
    await u.click(screen.getByRole('button', { name: 'Connect GitHub' }));
    await u.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(props.cancel).toHaveBeenCalledWith(expect.stringMatching(/startup is still settling/));
    await act(async () => finish(pending));
    expect(cancelAuthorization).toHaveBeenCalledWith(pending.attempt_id);
    expect(screen.queryByText('ABCD-EFGH')).not.toBeInTheDocument();
    expect(pollAuthorization).not.toHaveBeenCalled();
  });
});

describe('registration integration and truthful connection checks', () => {
  it('refreshes account navigation, selects saved details and revises the read-only badge', async () => {
    const u = user(); render(<App />); await act(async () => {});
    await u.click(screen.getByRole('button', { name: 'Settings' })); await u.click(screen.getByRole('button', { name: 'Repo Account' })); await u.click(screen.getByRole('button', { name: 'Add Repo Account' }));
    expect(screen.getByText('ACCOUNT REGISTRATION')).toBeVisible();
    await authorize(u); await u.click(screen.getByRole('radio', { name: /synthetic-user/ }));
    vi.mocked(listRepoAccounts).mockResolvedValue([personal]);
    await u.click(screen.getByRole('button', { name: 'Save Account' })); await act(async () => {});
    expect(screen.getByRole('heading', { name: personal.label })).toBeVisible();
    expect(screen.getByRole('button', { name: personal.label })).toHaveAttribute('aria-current', 'page');
    expect(listRepoAccounts).toHaveBeenCalledTimes(2);
    expect(screen.getByRole('button', { name: 'Settings' })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText(/Repo Account registered successfully/)).toBeVisible();
    expect(listProjects).toHaveBeenCalledTimes(1);
  });
  it('does not infer health from stored rows and reports current check outcomes', async () => {
    const u = user(); render(<AuthorizationPanel uid={personal.uid} reconnect={vi.fn()} />);
    expect(screen.getByText(/Authorization not checked/)).toBeVisible(); expect(checkAuthorization).not.toHaveBeenCalled();
    vi.mocked(checkAuthorization).mockResolvedValueOnce({ state: 'attention', message: 'Authorization requires attention.', checked_at: null });
    await u.click(screen.getByRole('button', { name: 'Check authorization' }));
    expect(screen.getByRole('status')).toHaveTextContent('Authorization requires attention.');
    vi.mocked(checkAuthorization).mockResolvedValueOnce(registration.authorization);
    await u.click(screen.getByRole('button', { name: 'Check authorization' }));
    expect(screen.getByRole('status')).toHaveTextContent(/Authorization completed/);
    expect(screen.getByText(/Last successful check/)).toBeVisible();
  });
});
