import type { Project } from '../api/projects';

export const alpha: Project = { uid: '00000000-0000-4000-8000-000000000001', repo_account_uid: '00000000-0000-4000-8000-000000000003', github_repository_id: '9007199254740993', name: 'Aster', description: 'A test project description.', state: 'ACTIVE', github_repository: 'example/aster' };
export const beta: Project = { uid: '00000000-0000-4000-8000-000000000002', repo_account_uid: alpha.repo_account_uid, github_repository_id: '9223372036854775807', name: 'Beacon', description: 'Another test project.', state: 'ACTIVE', github_repository: 'example/beacon' };
