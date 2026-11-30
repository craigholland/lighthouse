// New external IDs stay decimal text through selection, transport and rendering.
export function isExternalIdentity(value: unknown): value is string {
  return typeof value === 'string' && /^[1-9][0-9]{0,18}$/.test(value) && value.trim() === value && (value.length < 19 || value <= '9223372036854775807');
}

export function isCanonicalUid(value: unknown): value is string {
  return typeof value === 'string' && value.length === 36 && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value);
}
