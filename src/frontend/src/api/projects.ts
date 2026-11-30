import { isExternalIdentity } from './externalIdentity';

export interface Project {
  uid: string;
  repo_account_uid: string;
  // New API external IDs use canonical decimal strings, never JavaScript numbers.
  github_repository_id: string;
  name: string;
  description: string;
  github_repository: string;
}

export class ProjectApiError extends Error {
  constructor(public readonly kind: 'unavailable' | 'database' | 'not-found' | 'invalid', message: string) {
    super(message);
  }
}

// Dev/preview use Vite's loopback proxy. Built desktop assets use the same
// explicitly documented backend port; no remote backend discovery is performed.
const base = import.meta.env.DEV ? '/api' : 'http://127.0.0.1:8000/api';

async function request(path: string, signal?: AbortSignal): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(`${base}${path}`, { signal: AbortSignal.any([AbortSignal.timeout(75_000), ...(signal ? [signal] : [])]), cache: 'no-store' });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ProjectApiError('unavailable', 'Cannot reach the Lighthouse backend. Check that it is running, then retry.');
  }
  if (response.status === 404) throw new ProjectApiError('not-found', 'This project could not be found. It may have been removed.');
  if (response.status === 503) throw new ProjectApiError('database', 'The project database is unavailable or invalid. Check the selected database, then retry.');
  if (!response.ok) throw new ProjectApiError('unavailable', 'The backend could not load project information. Please retry.');
  try {
    return await response.json();
  } catch {
    throw new ProjectApiError('invalid', 'The backend returned an invalid project response.');
  }
}

export function project(value: unknown): Project {
  if (typeof value !== 'object' || value === null ||
      !['uid', 'repo_account_uid', 'github_repository_id', 'name', 'description', 'github_repository'].every(key => typeof (value as Record<string, unknown>)[key] === 'string')) {
    throw new ProjectApiError('invalid', 'The backend returned an invalid project response.');
  }
  const digits = (value as Record<string, string>).github_repository_id;
  if (!isExternalIdentity(digits)) {
    throw new ProjectApiError('invalid', 'The backend returned an invalid project response.');
  }
  return value as Project;
}

export async function listProjects(signal?: AbortSignal): Promise<Project[]> {
  const result = await request('/projects', signal);
  if (!Array.isArray(result)) throw new ProjectApiError('invalid', 'The backend returned an invalid project list.');
  return result.map(project);
}

export async function getProject(uid: string, signal?: AbortSignal): Promise<Project> {
  return project(await request(`/projects/${encodeURIComponent(uid)}`, signal));
}

export function githubUrl(repository: string): string | null {
  const parts = repository.split('/');
  if (parts.length !== 2 || parts.some(part => !part)) return null;
  return `https://github.com/${parts.map(encodeURIComponent).join('/')}`;
}
