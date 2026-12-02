import type { AuthorizationState, Candidate, GithubConfiguration, RegistrationResult } from '../api/github';
import { personal } from './repoAccounts';

export const unconfigured: GithubConfiguration & { csrf_token: string } = { configured: false, can_start: false, message: 'GitHub is not configured. Operator setup is required.', csrf_token: 's'.repeat(43) };
export const configured: typeof unconfigured = { ...unconfigured, configured: true, can_start: true, message: 'Ready to connect GitHub.' };
export const pending: AuthorizationState = { attempt_id: 'a'.repeat(43), status: 'pending', message: 'Complete authorization on GitHub.', user_code: 'ABCD-EFGH', verification_uri: 'https://github.com/login/device', expires_in: 900, next_poll_in: 1, can_save: false, authorized_user: null, installation_url: 'https://github.com/apps/synthetic-lighthouse/installations/new' };
export const authorized: AuthorizationState = { ...pending, status: 'authorized', message: 'Authorization completed. Select one repository owner.', user_code: null, verification_uri: null, can_save: true, authorized_user: { id: '10', login: 'synthetic-authorizer' } };
export const candidate: Candidate = { candidate_id: 'c'.repeat(32), login: 'synthetic-user', account_type: 'user', repo_account_uid: null };
export const registration: RegistrationResult = { account: personal, already_registered: false, authorization: { state: 'completed', message: 'Authorization completed: selected account saved with protected credentials.', checked_at: 100000 }, warning: '' };
