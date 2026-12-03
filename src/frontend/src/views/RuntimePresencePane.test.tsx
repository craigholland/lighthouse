import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { currentPresence, RuntimePresencePane } from './RuntimePresencePane';
import { currentIntegration, runtimeParticipation, runtimePresence, type RuntimeStatus } from '../api/runtimeStatus';

vi.mock('../api/runtimeStatus', () => ({
  runtimePresence:vi.fn(), runtimeParticipation:vi.fn(), currentIntegration:vi.fn(),
  capabilityManifest:vi.fn(), integrationHistory:vi.fn(), observationHistory:vi.fn(),
  revisionHistory:vi.fn(), verificationHistory:vi.fn(),
}));

const state: RuntimeStatus = {
  connection:'connected', leaseDeadline:100, accepted:'2026-12-03T00:00:00Z', lease:'2026-12-03T00:01:00Z',
  adopted:null, diagnostic:false,
  connector:{ value:'healthy', source:'adapter_observed', deadline:70 },
  context:{ value:'available', source:'adapter_observed', deadline:55 },
  execution:{ value:'busy', source:'adapter_observed', deadline:45 },
};

describe('Runtime presence evidence', () => {
  it('ages each observed dimension independently and never extends the backend lease', () => {
    expect(currentPresence(state, 44)).toEqual({ connection:'connected', connector:'healthy', context:'available', execution:'busy' });
    expect(currentPresence(state, 45)).toEqual({ connection:'connected', connector:'healthy', context:'available', execution:'unknown' });
    expect(currentPresence(state, 70)).toEqual({ connection:'connected', connector:'unknown', context:'unknown', execution:'unknown' });
    expect(currentPresence(state, 100)).toEqual({ connection:'unavailable until refreshed', connector:'unknown', context:'unknown', execution:'unknown' });
  });

  it('renders disconnected, owner participation, and no implicit work permission', async () => {
    vi.mocked(runtimePresence).mockResolvedValue({ ...state, connection:'disconnected', leaseDeadline:null });
    vi.mocked(runtimeParticipation).mockResolvedValue({ mode:'draining', changed:null });
    vi.mocked(currentIntegration).mockResolvedValue(null);
    render(<RuntimePresencePane uid="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" revision={0} />);
    expect(await screen.findByText('disconnected')).toBeVisible();
    expect(await screen.findByText('Owner participation: draining')).toBeVisible();
    expect(screen.queryByText('busy')).toBeNull();
    expect(screen.getByText('Observations do not assign work or certify capability.')).toBeVisible();
  });
});
