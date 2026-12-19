import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { version } from '../package.json';
import App from './App';
import { getProject, listProjects, ProjectApiError, type Project } from './api/projects';
import { alpha, beta } from './test/projects';

vi.mock('./api/projects', async importOriginal => ({
  ...await importOriginal<typeof import('./api/projects')>(), listProjects: vi.fn(), getProject: vi.fn(),
}));
const list = vi.mocked(listProjects);
const get = vi.mocked(getProject);

beforeEach(() => {
  vi.resetAllMocks();
  list.mockResolvedValue([alpha, beta]);
  get.mockImplementation(async id => id === alpha.uid ? alpha : beta);
});

describe('Workspace', () => {
  it('shows the packaged workspace version in the sidebar', async () => {
    render(<App />);
    await screen.findByRole('heading', { name: alpha.name });
    expect(screen.getByRole('complementary', { name: 'Workspace' })).toHaveTextContent(version);
  });

  it('loads the project list and displays persisted project details', async () => {
    render(<App />);
    expect(await screen.findByRole('heading', { name: alpha.name })).toBeInTheDocument();
    expect(screen.getByRole('complementary', { name: 'Workspace' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: alpha.name })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByText(alpha.description)).toBeInTheDocument();
    expect(screen.getByText(alpha.uid)).toBeInTheDocument();
  });

  it('selects another project and updates selection, details, and external link', async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole('heading', { name: alpha.name });
    await user.click(screen.getByRole('button', { name: beta.name }));
    expect(await screen.findByRole('heading', { name: beta.name })).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith(beta.uid, expect.any(AbortSignal));
    expect(screen.getByRole('button', { name: beta.name })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('button', { name: alpha.name })).not.toHaveAttribute('aria-current');
    expect(screen.getByRole('link', { name: /example\/beacon/ })).toHaveAttribute('href', 'https://github.com/example/beacon');
  });

  it('keeps the sidebar while navigating every placeholder without forms', async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole('heading', { name: alpha.name });
    for (const [button, title] of [['Agents', 'Agent Registry'], ['Settings', 'Settings']]) {
      await user.click(screen.getByRole('button', { name: button }));
      expect(screen.getByRole('heading', { level: 1, name: title })).toBeInTheDocument();
      expect(screen.getByRole('complementary', { name: 'Workspace' })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: alpha.name, hidden: true })).not.toBeVisible();
      expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    }
    await user.click(screen.getByRole('button', { name: 'Projects' }));
    await user.click(screen.getByRole('button', { name: 'Add Project' }));
    expect(screen.getByRole('heading', { level: 1, name: 'Add Project' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: alpha.name })).toBeVisible();
  });

  it('shows the true empty state and leaves Add Project available', async () => {
    list.mockResolvedValue([]);
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'No projects registered' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add Project' })).toBeInTheDocument();
    expect(screen.queryByText('Projects unavailable')).not.toBeInTheDocument();
  });

  it('shows loading and allows navigation while the list is pending', async () => {
    let finish!: (projects: Project[]) => void;
    list.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    const user = userEvent.setup();
    render(<App />);
    expect(screen.getByRole('heading', { name: 'Loading workspace…' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Agents' }));
    await act(async () => finish([alpha]));
    expect(screen.getByRole('heading', { level: 1, name: 'Agent Registry' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: alpha.name, hidden: true })).not.toBeVisible();
  });

  it('distinguishes backend failure from an empty list and can retry', async () => {
    list.mockRejectedValueOnce(new ProjectApiError('unavailable', 'Cannot reach the Lighthouse backend.'));
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Unable to load projects' })).toBeInTheDocument();
    expect(screen.getByText('Cannot reach the Lighthouse backend.')).toBeInTheDocument();
    expect(screen.queryByText('No projects registered')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('heading', { name: alpha.name })).toBeInTheDocument();
  });

  it('shows database failure honestly', async () => {
    list.mockRejectedValue(new ProjectApiError('database', 'The project database is unavailable or invalid.'));
    render(<App />);
    expect(await screen.findByText('The project database is unavailable or invalid.')).toBeInTheDocument();
    expect(screen.queryByText('No projects registered')).not.toBeInTheDocument();
  });

  it('shows a distinct project-not-found state', async () => {
    get.mockRejectedValue(new ProjectApiError('not-found', 'This project could not be found.'));
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Project not found' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });

  it('does not retain old details while another project is loading', async () => {
    get.mockImplementation(id => id === alpha.uid ? Promise.resolve(alpha) : new Promise(() => {}));
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole('heading', { name: alpha.name });
    await user.click(screen.getByRole('button', { name: beta.name }));
    expect(screen.getByRole('heading', { name: 'Loading project…' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: alpha.name })).not.toBeInTheDocument();
  });

  it('renders untrusted project text as text and confines links to HTTPS GitHub', async () => {
    const unsafe = { ...alpha, name: '<img src=x onerror=alert(1)>', description: '<script>alert(1)</script>', github_repository: 'javascript:alert(1)/repo' };
    list.mockResolvedValue([unsafe]);
    get.mockResolvedValue(unsafe);
    const { container } = render(<App />);
    expect(await screen.findByRole('heading', { name: unsafe.name })).toBeInTheDocument();
    expect(screen.getByText(unsafe.description)).toBeInTheDocument();
    expect(container.querySelector('img, script')).toBeNull();
    const link = screen.getByRole('link', { name: /javascript:alert/ });
    const url = new URL(link.getAttribute('href')!);
    expect(url.protocol).toBe('https:');
    expect(url.hostname).toBe('github.com');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('supports keyboard project navigation through native buttons', async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole('heading', { name: alpha.name });
    await user.tab(); // Skip to content.
    await user.tab(); // Projects.
    await user.tab(); // Project state filter.
    await user.tab(); // Aster.
    await user.tab(); // Beacon.
    expect(screen.getByRole('button', { name: beta.name })).toHaveFocus();
    await user.keyboard('{Enter}');
    await waitFor(() => expect(screen.getByRole('heading', { name: beta.name })).toBeInTheDocument());
  });
});
