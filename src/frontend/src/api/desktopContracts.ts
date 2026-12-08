/** Consumed MVP-11 native projections. Backend Services retain authority and workflow state. */
export type ProjectState = 'ACTIVE' | 'INACTIVE';
export type ProjectFilter = ProjectState | 'ALL';

export interface DesktopFailure {
  code: string;
  detail: string;
  outcome_unknown: boolean;
  retry_after: number | null;
}

export interface DesktopProject {
  uid: string;
  repo_account_uid: string;
  github_repository_id: string;
  github_repository: string;
  name: string;
  description: string;
  state: ProjectState;
}

export interface DesktopRepoAccount {
  uid: string;
  github_id: string;
  login: string;
  account_type: 'user' | 'organization';
  label: string;
}

export interface DesktopGithubConfiguration { configured: boolean; can_start: boolean; message: string }
export interface DesktopAuthorizationState {
  attempt_id: string;
  status: 'pending' | 'authorized' | 'denied' | 'expired' | 'cancelled' | 'failed' | 'completed';
  message: string;
  user_code: string | null;
  verification_uri: string | null;
  expires_in: number;
  next_poll_in: number;
  can_save: boolean;
  authorized_user: { id: string; login: string } | null;
  installation_url: string;
}
export interface DesktopAccountCandidate {
  candidate_id: string; login: string; account_type: 'user' | 'organization'; repo_account_uid: string | null;
}
export interface DesktopAuthorizationCheck {
  state: 'completed' | 'attention' | 'not_checked' | 'unavailable'; message: string; checked_at: number | null;
}
export interface DesktopAccountRegistration {
  account: DesktopRepoAccount; already_registered: boolean; authorization: DesktopAuthorizationCheck; warning: string;
}
export interface DesktopRepositorySelection {
  github_repository_id: string; github_owner_id: string; name: string; full_name: string;
  description: string; private: boolean; already_registered: boolean;
  project_uid: string | null; project_state: ProjectState | null;
}
export interface DesktopProjectRegistration {
  repo_account_uid: string; github_repository_id: string; name: string; description: string;
}

// Named commands only: no arbitrary-RPC or method-name passthrough.
export const desktopCommands = {
  listProjects: 'list_projects', getProject: 'get_project',
  listRepoAccounts: 'list_repo_accounts', getRepoAccount: 'get_repo_account',
  configuration: 'get_github_configuration', start: 'start_github_authorization',
  status: 'get_github_authorization', poll: 'poll_github_authorization', cancel: 'cancel_github_authorization',
  candidates: 'get_github_candidates', refreshCandidates: 'refresh_github_candidates',
  registerAccount: 'register_repo_account', checkAuthorization: 'check_repo_account_authorization',
  discover: 'discover_repositories', registerProject: 'register_project',
} as const;
