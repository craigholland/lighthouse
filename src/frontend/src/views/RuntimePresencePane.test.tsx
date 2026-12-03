import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { currentPresence, RuntimePresencePane } from './RuntimePresencePane';
import { changeParticipation, currentIntegration, reconcileCapability, runtimeParticipation, runtimePresence, type RuntimeStatus } from '../api/runtimeStatus';

import { LocalRequestError } from '../api/localSession';

vi.mock('../api/runtimeStatus', () => ({
  runtimePresence:vi.fn(), runtimeParticipation:vi.fn(), currentIntegration:vi.fn(),
  capabilityManifest:vi.fn(async () => null), integrationHistory:vi.fn(), observationHistory:vi.fn(),
  revisionHistory:vi.fn(), verificationHistory:vi.fn(), changeParticipation:vi.fn(), reconcileCapability:vi.fn(),
}));

const state: RuntimeStatus = {
  connection:'connected', leaseDeadline:100, accepted:'2026-12-03T00:00:00Z', lease:'2026-12-03T00:01:00Z',
  adopted:null, diagnostic:false, proposals:[], proposalDeadline:null,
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

  it('reconciles an unconfirmed change with a receipt read and does not retransmit it', async () => {
    const uid = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
    const operation = {uid:'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',kind:'participation' as const};
    vi.mocked(runtimePresence).mockResolvedValue({...state, connection:'disconnected', leaseDeadline:null});
    vi.mocked(runtimeParticipation).mockResolvedValue({mode:'normal', changed:null, version:0, operation:null});
    vi.mocked(currentIntegration).mockResolvedValue(null);
    vi.mocked(changeParticipation).mockRejectedValueOnce(new LocalRequestError(503,'owner_operation_unconfirmed',null,operation));
    vi.mocked(reconcileCapability).mockResolvedValueOnce(false);
    render(<RuntimePresencePane uid={uid} revision={0} />);
    fireEvent.click(await screen.findByRole('button',{name:'Set draining…'}));
    await screen.findByText(/Read the receipt instead/);
    expect(screen.getByRole('button',{name:'Set draining…'})).toBeDisabled();
    fireEvent.click(screen.getByRole('button',{name:'Check operation receipt'}));
    await screen.findByText(/No matching committed receipt/);
    expect(reconcileCapability).toHaveBeenCalledExactlyOnceWith(operation, uid, expect.any(AbortSignal));
    expect(changeParticipation).toHaveBeenCalledExactlyOnceWith(uid, 0, 'draining', expect.any(AbortSignal));
  });

  it('renders disconnected, owner participation, and no implicit work permission', async () => {
    vi.mocked(runtimePresence).mockResolvedValue({ ...state, connection:'disconnected', leaseDeadline:null });
    vi.mocked(runtimeParticipation).mockResolvedValue({ mode:'draining', changed:null, version:1, operation:null });
    vi.mocked(currentIntegration).mockResolvedValue(null);
    render(<RuntimePresencePane uid="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" revision={0} />);
    expect(await screen.findByText('disconnected')).toBeVisible();
    expect(await screen.findByText('Owner participation: draining')).toBeVisible();
    expect(screen.queryByText('busy')).toBeNull();
    expect(screen.getByText('Observations do not assign work or certify capability.')).toBeVisible();
  });
});
