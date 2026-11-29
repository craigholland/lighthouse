---
title: "Lighthouse Offline Configuration"
created_date: 2026-11-26
update_date: 2026-11-28
status: APPROVED
---

# Offline configuration

Call `lighthouse.configuration.load_configuration(service_path, project_paths)`
with explicit path objects. It reads only those TOML files and returns immutable
typed settings and profiles in input order. It never opens workspaces, resolves
credential references, contacts a provider, or runs verification commands.

- [Shared service](../../config/examples/service.toml): `version = 1` is required.
  The only supported safety settings are `max_active_work = 1`,
  `independent_review = true` and `human_merge = true`, also their defaults.
- [Alpha](../../profiles/examples/alpha.toml) and [Beta](../../profiles/examples/beta.toml)
  show the project fields: version, project slug, repository, source-control
  adapter identifier (`github` in v1), `credential_ref`, distinct numeric
  `actors`, separate `workspaces` and required `verification`.
  `active` defaults to false and cannot be true. No profile enables execution.
- Optional `branches` defaults to development/main. Optional `labels` maps ready,
  blocked, high, normal and low to the default names in the
  [intake contract](work-intake.md). Duplicate mapped labels are rejected.
- Workspaces are drive-absolute Windows paths; slash, case and dot segments are
  compared lexically. Equal and nested paths are rejected across registrations.
  These registration/isolation checks are lexical; split review also verifies\n  the review checkout's Git root and canonical origin before reading its objects.
  Repositories are unique case-insensitively; project slugs are unique.
- Verification requires a repository-relative `directory` and nonempty string
  `commands` list. Commands are data, never execution authority here. Secret
  references are opaque `ref:` aliases, not secret values.
- Unknown fields, invalid TOML, unsupported policy/version and invalid values
  raise `ConfigurationError` with fixed labels, not raw values or paths.
  All examples are synthetic. Keep private profiles and bindings out of Git.

## Repository definition and machine binding

Choose the format explicitly through the local profile version. Keep a legacy
full-local v1 profile when no repository definition is configured: an incidental
file will not switch modes, and the legacy canonical fingerprint is unchanged.

| Source | Owns | Must not contain |
| --- | --- | --- |
| Tracked `.lighthouse/project.toml` (v1) | Project slug and repository, adapter, numeric actors, verification directory/commands, optional branches/labels | Workspaces, credentials, service safeguards, runtime or activation authority |
| Private local registration (v2) | Expected slug/repository, credential reference, implementation/review workspaces, approved definition commit/digest; optional inactive flag only | Actor, branch, label or verification overrides |
| Private service and per-run settings | Existing shared safeguards and exact workflow/runtime/operator bindings | Repository-set authorization or cross-layer overrides |

See the synthetic [portable definition](../../profiles/examples/gamma-project.toml)
and [local v2 binding](../../profiles/examples/gamma-binding.toml). The repository
tracks its own portable file at `.lighthouse/project.toml`; each installation
keeps the local binding out of Git. The example commit is illustrative only.
Project/repository must match in both files. Different machines may retain
distinct local workspaces and opaque credential references for the same project
policy. They are still distinct local bindings for admission, not substitutes
for an existing captured binding.

### Establish or refresh the approved definition

An operator selects a reviewed, Craig-merged integration commit containing the
fixed tracked regular file, calculates the SHA-256 of its exact UTF-8 Git blob
bytes (not the working-tree copy), and records both full commit and digest in
the private binding. Lighthouse does not infer approval or refresh a pin. A new
authorized config change follows the same process and does not rewrite work
already bound under the former fingerprint.

Split review re-reads the approved file from local immutable Git objects
without fetching. The trusted definition commit must be an ancestor of or
equal to the exact selected base, whose definition bytes must still match the
approved digest. Fresh GitHub base and head observations are required before
effects. The size cap remains 64 KiB per config; missing, non-regular,
non-UTF-8 or mismatched inputs hold. A PR's proposed file is code-review evidence
and cannot govern that PR. Private paths and credential aliases are never put
into worker evidence. This is not repository discovery, deployment or activation.

Use the [Issue template](../../.github/ISSUE_TEMPLATE/implementation.md) and
[PR template](../../.github/PULL_REQUEST_TEMPLATE.md) for work intake. Neither
grants readiness; see the intake contract for the bootstrap work-order exception.

The [T07 review runner](review-runner.md) explicitly composes one private
per-run packet with these validated inactive definitions. None of the public
profile examples is an operational packet or authorizes provider access.

At an admission boundary capture `profile_fingerprint(service, profile)` in
the accepted binding. The versioned canonical representation hashes normalized
policy data, not the syntactic TOML, private credential values or its filename.
A profile slug names a definition; it does not attest its contents. Split v2
hashes the same resolved policy and local bindings along with the approved Git
commit/digest. Byte changes to the repository definition require a renewed
approved digest; local TOML formatting alone does not change semantic identity.
