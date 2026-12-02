import { LocalRequestError, localRequest } from './localSession';

export type RegistryStatus = 'active' | 'suspended' | 'retired';
export type Transition = 'suspend' | 'reactivate' | 'retire';
export type Collection = 'agents' | 'runtimes' | 'machines';
export interface Identity { uid: string; name: string; description: string; status: RegistryStatus }
export interface Runtime extends Omit<Identity, 'status'> { agent_uid: string; status: RegistryStatus | 'pending_enrollment' }
export interface Machine extends Identity { operating_system: string; registered_at: string; retired_at: string | null }
export interface Association {
  uid: string; runtime_uid: string; machine_uid: string; started_at: string;
  ended_at: string | null; close_reason: 'explicit' | 'reassigned' | 'runtime_retired' | 'machine_retired' | 'recovery' | null;
}

export interface MachineAssociation { association: Association; runtime: Runtime }

const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
const status = new Set(['active', 'suspended', 'retired']);

function id(value: unknown): string {
  if (typeof value !== 'string' || !uuid.test(value) || value === '00000000-0000-0000-0000-000000000000') {
    throw new LocalRequestError(502);
  }
  return value;
}

function row(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new LocalRequestError(502);
  return value as Record<string, unknown>;
}

function string(value: unknown): string {
  if (typeof value !== 'string') throw new LocalRequestError(502);
  return value;
}

function identity(value: unknown) {
  const fields = row(value);
  return { uid: id(fields.uid), name: string(fields.name), description: string(fields.description), status: string(fields.status) };
}

function agent(value: unknown): Identity {
  const result = identity(value);
  if (!status.has(result.status)) throw new LocalRequestError(502);
  return { ...result, status: result.status as RegistryStatus };
}

function runtime(value: unknown): Runtime {
  const result = identity(value);
  if (!status.has(result.status) && result.status !== 'pending_enrollment') throw new LocalRequestError(502);
  return { ...result, status: result.status as Runtime['status'], agent_uid: id(row(value).agent_uid) };
}

function machine(value: unknown): Machine {
  const data = row(value);
  return { ...agent(value), operating_system: string(data.operating_system),
    registered_at: string(data.registered_at), retired_at: data.retired_at === null ? null : string(data.retired_at) };
}

function association(value: unknown): Association {
  const entry = row(value);
  const ended = entry.ended_at === null ? null : string(entry.ended_at);
  const reason = entry.close_reason === null ? null : string(entry.close_reason);
  if ((ended === null) !== (reason === null)
      || (reason !== null && !['explicit', 'reassigned', 'runtime_retired', 'machine_retired', 'recovery'].includes(reason))) {
    throw new LocalRequestError(502);
  }
  return { uid: id(entry.uid), runtime_uid: id(entry.runtime_uid), machine_uid: id(entry.machine_uid),
    started_at: string(entry.started_at), ended_at: ended, close_reason: reason as Association['close_reason'] };
}

async function list<T>(path: string, parse: (input: unknown) => T, signal: AbortSignal): Promise<T[]> {
  const result: unknown = JSON.parse(await localRequest(path, signal));
  if (!Array.isArray(result)) throw new LocalRequestError(502);
  return result.map(parse);
}

export const registry = {
  agents: (signal: AbortSignal) => list('/agents', agent, signal),
  machines: (signal: AbortSignal) => list('/machines', machine, signal),
  runtimes: (uid: string, signal: AbortSignal) => list('/agents/' + id(uid) + '/runtimes', runtime, signal),
  history: (uid: string, signal: AbortSignal) => list('/runtimes/' + id(uid) + '/machine-associations', association, signal),
  machineHistory: (uid: string, signal: AbortSignal) => list('/machines/' + id(uid) + '/machine-associations', value => {
    const data = row(value);
    const interval = association(data.association);
    const identity = runtime(data.runtime);
    if (interval.machine_uid !== uid || interval.runtime_uid !== identity.uid) throw new LocalRequestError(502);
    return { association: interval, runtime: identity };
  }, signal),
  register: (collection: 'agents' | 'machines', body: { name: string; description: string; operating_system?: string }, signal: AbortSignal) =>
    localRequest('/' + collection, signal, body),
  registerRuntime: (uid: string, body: { name: string; description: string }, signal: AbortSignal) =>
    localRequest('/agents/' + id(uid) + '/runtimes', signal, body),
  transition: (collection: Collection, uid: string, next: Transition, signal: AbortSignal) =>
    localRequest('/' + collection + '/' + id(uid) + '/' + next, signal, {}),
  associate: (runtimeUid: string, machineUid: string, expectedUid: string | null, signal: AbortSignal) =>
    localRequest('/runtimes/' + id(runtimeUid) + '/machine-associations', signal,
      { machine_uid: id(machineUid), expected_uid: expectedUid === null ? null : id(expectedUid) }),
  close: (runtimeUid: string, expectedUid: string, signal: AbortSignal) =>
    localRequest('/runtimes/' + id(runtimeUid) + '/machine-associations/close', signal, { expected_uid: id(expectedUid) }),
};
