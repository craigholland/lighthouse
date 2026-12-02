import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import OwnerGate from './OwnerGate';

const { invoke, listen, packaged } = vi.hoisted(() => ({ invoke: vi.fn(), listen: vi.fn(), packaged: vi.fn() }));
vi.mock('@tauri-apps/api/core', () => ({ invoke }));
vi.mock('@tauri-apps/api/event', () => ({ listen }));
vi.mock('./api/nativeTransport', () => ({ packagedDesktop: packaged }));
vi.mock('./App', () => ({ default: () => <div>Private Workspace</div> }));

beforeEach(() => { invoke.mockReset(); listen.mockReset().mockResolvedValue(() => {}); packaged.mockReset(); });
afterEach(cleanup);

describe('Owner desktop gate', () => {
  it('renders a locked browser preview and never starts Owner IPC or Workspace', () => {
    packaged.mockReturnValue(false);
    render(<OwnerGate />);
    expect(screen.getByText(/packaged Windows app/)).toBeInTheDocument();
    expect(screen.queryByText('Private Workspace')).toBeNull();
    expect(invoke).not.toHaveBeenCalled();
  });

  it('mounts private state only after explicit sign-in and discards it on lock', async () => {
    packaged.mockReturnValue(true);
    invoke.mockResolvedValueOnce('authenticated');
    render(<OwnerGate />);
    expect(invoke).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Sign in with Windows Hello' }));
    expect(await screen.findByText('Private Workspace')).toBeInTheDocument();
    expect(invoke).toHaveBeenCalledExactlyOnceWith('owner_login');
    fireEvent(window, new Event('lighthouse-owner-locked'));
    expect(screen.getByRole('heading', { name: 'Lighthouse is locked' })).toBeInTheDocument();
    expect(screen.queryByText('Private Workspace')).toBeNull();
  });

  it('does not reopen a locked Workspace on a late authentication reply', async () => {
    packaged.mockReturnValue(true);
    let response: (value: string) => void = () => {};
    invoke.mockReturnValueOnce(new Promise<string>(resolve => { response = resolve; }));
    render(<OwnerGate />);
    fireEvent.click(screen.getByRole('button', { name: 'Sign in with Windows Hello' }));
    fireEvent(window, new Event('lighthouse-owner-locked'));
    response('authenticated');
    expect(await screen.findByRole('button', { name: 'Sign in with Windows Hello' })).toBeInTheDocument();
    expect(screen.queryByText('Private Workspace')).toBeNull();
  });
});
