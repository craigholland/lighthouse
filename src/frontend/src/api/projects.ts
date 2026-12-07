import { isExternalIdentity } from './externalIdentity';
import { desktopFailure, desktopInvoke } from './desktopNative';
import { desktopCommands, type DesktopProject as Project, type ProjectFilter } from './desktopContracts';
export type { DesktopProject as Project } from './desktopContracts';

export class ProjectApiError extends Error {
  constructor(public readonly kind: 'unavailable' | 'database' | 'not-found' | 'invalid', message: string) {
    super(message);
  }
}

async function request(command: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<unknown> {
  try { return await desktopInvoke(command, args, signal); }
  catch (error) {
    if (signal?.aborted) throw error;
    if (desktopFailure(error)?.code === 'project_not_found') throw new ProjectApiError('not-found', 'This Project could not be found.');
    throw new ProjectApiError('unavailable', 'The native Backend could not load Project information.');
  }
}

export function project(value: unknown): Project {
  if (typeof value !== 'object' || value === null ||
      !['uid', 'repo_account_uid', 'github_repository_id', 'name', 'description', 'github_repository'].every(key => typeof (value as Record<string, unknown>)[key] === 'string')) {
    throw new ProjectApiError('invalid', 'The backend returned an invalid project response.');
  }
  const digits = (value as Record<string, string>).github_repository_id;
  const state = (value as Record<string, unknown>).state;
  if (!isExternalIdentity(digits) || (state !== 'ACTIVE' && state !== 'INACTIVE')) {
    throw new ProjectApiError('invalid', 'The backend returned an invalid project response.');
  }
  return value as Project;
}

export async function listProjects(signal?: AbortSignal, state: ProjectFilter = 'ACTIVE'): Promise<Project[]> {
  const result = await request(desktopCommands.listProjects, { state }, signal);
  if (!Array.isArray(result)) throw new ProjectApiError('invalid', 'The backend returned an invalid project list.');
  return result.map(project);
}

export async function getProject(uid: string, signal?: AbortSignal): Promise<Project> {
  return project(await request(desktopCommands.getProject, { projectUid: uid }, signal));
}

export function githubUrl(repository: string): string | null {
  const parts = repository.split('/');
  if (parts.length !== 2 || parts.some(part => !part)) return null;
  return `https://github.com/${parts.map(encodeURIComponent).join('/')}`;
}
