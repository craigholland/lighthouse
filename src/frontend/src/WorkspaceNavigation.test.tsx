import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { getProject, listProjects, type Project } from './api/projects';
import { alpha, beta } from './test/projects';
import { listRepoAccounts } from './api/repoAccounts';
import { githubConfiguration } from './api/github';
import { unconfigured } from './test/github';

vi.mock('./api/projects', async importOriginal => ({
  ...await importOriginal<typeof import('./api/projects')>(), listProjects: vi.fn(), getProject: vi.fn(),
}));
vi.mock('./api/repoAccounts', async importOriginal => ({
  ...await importOriginal<typeof import('./api/repoAccounts')>(), listRepoAccounts: vi.fn(),
}));
vi.mock('./api/github', async importOriginal => ({ ...await importOriginal<typeof import('./api/github')>(), githubConfiguration: vi.fn() }));

const list = vi.mocked(listProjects);
const get = vi.mocked(getProject);

beforeEach(() => {
  vi.resetAllMocks();
  list.mockResolvedValue([alpha, beta]);
  get.mockImplementation(async id => id === alpha.uid ? alpha : beta);
  vi.mocked(listRepoAccounts).mockResolvedValue([]);
  vi.mocked(githubConfiguration).mockResolvedValue(unconfigured);
});
afterEach(() => vi.unstubAllGlobals());

async function start() {
  render(<App />);
  await screen.findByRole('heading', { name: alpha.name });
}

async function openRepoAccount(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: 'Settings' }));
  await user.click(screen.getByRole('button', { name: 'Repo Account' }));
}

async function openForm(user: ReturnType<typeof userEvent.setup>) {
  await openRepoAccount(user);
  await user.click(screen.getByRole('button', { name: 'Add Repo Account' }));
}

describe('Workspace accordion', () => {
  it('starts with only Projects expanded and the existing initial Project selected', async () => {
    await start();
    for (const section of ['Projects', 'Agents', 'Settings']) {
      const button = screen.getByRole('button', { name: section });
      expect(button).toHaveAttribute('aria-expanded', section === 'Projects' ? 'true' : 'false');
      const panel = document.getElementById(button.getAttribute('aria-controls')!);
      expect(panel).toBeInTheDocument();
      if (section === 'Projects') expect(panel).toBeVisible();
      else expect(panel).not.toBeVisible();
    }
    expect(screen.getByRole('button', { name: alpha.name })).toHaveAttribute('aria-current', 'page');
  });

  it('allows one expanded section at a time and updates the main view', async () => {
    const user = userEvent.setup();
    await start();
    for (const [section, heading] of [['Settings', 'Settings'], ['Agents', 'Agent Registry'], ['Projects', 'Explore your projects']]) {
      await user.click(screen.getByRole('button', { name: section }));
      for (const name of ['Projects', 'Agents', 'Settings']) {
        expect(screen.getByRole('button', { name })).toHaveAttribute('aria-expanded', name === section ? 'true' : 'false');
      }
      expect(within(screen.getByRole('main')).getByRole('heading', { name: heading, level: section === 'Projects' ? 2 : 1 })).toBeVisible();
    }
  });

  it('collapses an expanded heading without opening another section or refetching', async () => {
    const user = userEvent.setup();
    await start();
    await user.click(screen.getByRole('button', { name: 'Projects' }));
    for (const name of ['Projects', 'Agents', 'Settings']) expect(screen.getByRole('button', { name })).toHaveAttribute('aria-expanded', 'false');
    expect(screen.getByRole('button', { name: alpha.name, hidden: true })).not.toBeVisible();
    expect(screen.queryByRole('button', { name: alpha.name })).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: alpha.name })).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Projects' }));
    expect(screen.getByRole('button', { name: alpha.name })).toBeVisible();
    expect(list).toHaveBeenCalledTimes(1);
    expect(get).toHaveBeenCalledTimes(1);
  });

  it('does not reopen navigation or change the selected section when a pending list completes', async () => {
    let finish!: (projects: Project[]) => void;
    list.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole('button', { name: 'Projects' }));
    await act(async () => finish([alpha]));
    expect(await screen.findByRole('heading', { name: alpha.name })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Projects' })).toHaveAttribute('aria-expanded', 'false');
  });

  it('reveals the independently collapsible Repo Account subsection and truthful empty state', async () => {
    const user = userEvent.setup();
    await start();
    await user.click(screen.getByRole('button', { name: 'Settings' }));
    const repo = screen.getByRole('button', { name: 'Repo Account' });
    expect(repo).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('button', { name: 'Add Repo Account' })).not.toBeInTheDocument();
    await user.click(repo);
    expect(repo).toHaveAttribute('aria-expanded', 'true');
    expect(repo).toHaveAttribute('aria-current', 'page');
    const navigation = screen.getByRole('group', { name: 'Repo Account navigation' });
    expect(within(navigation).getByText('No accounts registered')).toBeVisible();
    expect(within(navigation).getAllByRole('button')).toHaveLength(1);
    expect(within(screen.getByRole('main')).getByRole('heading', { level: 1, name: 'Repo Account' })).toBeVisible();
    await user.click(repo);
    expect(repo).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('button', { name: 'Add Repo Account' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Settings' })).toHaveAttribute('aria-expanded', 'true');
  });

  it('hides every nested destination when its parent closes, while preserving independent nested state', async () => {
    const user = userEvent.setup();
    await start();
    await openRepoAccount(user);
    await user.click(screen.getByRole('button', { name: 'Agents' }));
    expect(screen.queryByRole('button', { name: 'Repo Account' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add Repo Account' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Settings' }));
    expect(screen.getByRole('button', { name: 'Repo Account' })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('button', { name: 'Add Repo Account' })).toBeVisible();
  });

  it('returns to the existing Project Explorer without reloading its list', async () => {
    const user = userEvent.setup();
    await start();
    await openRepoAccount(user);
    await user.click(screen.getByRole('button', { name: 'Agents' }));
    await user.click(screen.getByRole('button', { name: 'Projects' }));
    expect(list).toHaveBeenCalledTimes(1);
    expect(get).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole('button', { name: beta.name }));
    expect(await screen.findByRole('heading', { name: beta.name })).toBeVisible();
    expect(get).toHaveBeenLastCalledWith(beta.uid, expect.any(AbortSignal));
    expect(list).toHaveBeenCalledTimes(1);
  });

  it('uses Enter and Space, skipping collapsed controls in the tab order', async () => {
    const user = userEvent.setup();
    await start();
    await user.click(screen.getByRole('button', { name: 'Projects' }));
    await user.tab();
    expect(screen.getByRole('button', { name: 'Agents' })).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(screen.getByRole('button', { name: 'Agents' })).toHaveAttribute('aria-expanded', 'true');
    await user.tab();
    expect(screen.getByRole('button', { name: 'Agent Registry' })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole('button', { name: 'Machines' })).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(screen.getByRole('heading', { name: 'Machines', level: 1 })).toBeVisible();
    await user.tab();
    expect(screen.getByRole('button', { name: 'Settings' })).toHaveFocus();
    await user.keyboard(' ');
    expect(screen.getByRole('button', { name: 'Settings' })).toHaveAttribute('aria-expanded', 'true');
    await user.tab();
    expect(screen.getByRole('button', { name: 'Repo Account' })).toHaveFocus();
    await user.keyboard('{Enter}');
    await user.tab();
    expect(screen.getByRole('button', { name: 'Add Repo Account' })).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(screen.getByRole('textbox', { name: /Account label/ })).toHaveFocus();
  });
});

describe('Add Repo Account presentation', () => {
  it('opens a main-content form with the sidebar visible and GitHub fixed', async () => {
    const user = userEvent.setup();
    await start();
    await openForm(user);
    const form = screen.getByRole('form', { name: 'Add Repo Account' });
    expect(form).toBeVisible();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('complementary', { name: 'Workspace' })).toBeVisible();
    expect(within(form).getByText('GitHub', { exact: true })).toBeVisible();
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();
    expect(within(form).getAllByRole('textbox')).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Add Repo Account' })).toHaveAttribute('aria-current', 'page');
  });

  it('keeps the optional display label in ordinary editable local state', async () => {
    const user = userEvent.setup();
    await start();
    await openForm(user);
    const input = screen.getByRole('textbox', { name: /Account label/ });
    expect(input).not.toBeRequired();
    expect(input).toHaveFocus();
    await user.type(input, 'Personal / Work');
    expect(input).toHaveValue('Personal / Work');
    expect(input).toHaveAccessibleDescription(/display label only/);
  });

  it('cannot authorize or save when GitHub setup is unavailable', async () => {
    const user = userEvent.setup();
    await start();
    const network = vi.fn();
    vi.stubGlobal('fetch', network);
    await openForm(user);
    const connect = screen.getByRole('button', { name: 'Connect GitHub' });
    const save = screen.getByRole('button', { name: 'Save Account' });
    expect(connect).toBeDisabled();
    expect(save).toBeDisabled();
    expect(connect).toHaveAccessibleDescription(/not configured/);
    expect(save).toHaveAccessibleDescription(/unexpired authorization/);
    await user.click(connect);
    await user.click(save);
    await user.type(screen.getByRole('textbox', { name: /Account label/ }), 'Work{Enter}');
    expect(network).not.toHaveBeenCalled();
    expect(list).toHaveBeenCalledTimes(1);
    expect(get).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('form', { name: 'Add Repo Account' })).toBeVisible();
  });

  it('Cancel returns to the overview, restores navigation focus and discards the draft', async () => {
    const user = userEvent.setup();
    await start();
    await openForm(user);
    await user.type(screen.getByRole('textbox', { name: /Account label/ }), 'Unsaved work');
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(within(screen.getByRole('main')).getByRole('heading', { level: 1, name: 'Repo Account' })).toBeVisible();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Repo Account' })).toHaveFocus());
    await user.click(screen.getByRole('button', { name: 'Add Repo Account' }));
    expect(screen.getByRole('textbox', { name: /Account label/ })).toHaveValue('');
  });

  it('preserves a visible form draft when only its navigation heading is collapsed', async () => {
    const user = userEvent.setup();
    await start();
    await openForm(user);
    await user.type(screen.getByRole('textbox', { name: /Account label/ }), 'Draft');
    await user.click(screen.getByRole('button', { name: 'Settings' }));
    expect(screen.queryByRole('button', { name: 'Add Repo Account' })).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: /Account label/ })).toHaveValue('Draft');
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.getByRole('button', { name: 'Settings' })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('button', { name: 'Repo Account' })).toHaveFocus();
  });

  it('discards a draft on navigation away and never fabricates a registered account', async () => {
    const user = userEvent.setup();
    await start();
    await openForm(user);
    await user.type(screen.getByRole('textbox', { name: /Account label/ }), 'Not registered');
    await user.click(screen.getByRole('button', { name: 'Agents' }));
    await user.click(screen.getByRole('button', { name: 'Settings' }));
    const navigation = screen.getByRole('group', { name: 'Repo Account navigation' });
    expect(within(navigation).getByText('No accounts registered')).toBeVisible();
    expect(within(navigation).queryByText('Not registered')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Add Repo Account' }));
    expect(screen.getByRole('textbox', { name: /Account label/ })).toHaveValue('');
  });
});
