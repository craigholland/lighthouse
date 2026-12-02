import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

afterEach(cleanup);

vi.mock('../api/nativeTransport', async () => ({
  nativeRequest: (await import('./fixtureTransport')).fixtureRequest,
  packagedDesktop: () => false,
}));
