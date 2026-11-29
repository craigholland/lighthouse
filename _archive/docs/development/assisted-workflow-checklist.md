# Assisted workflow checklist

Use this checklist for the manual handoffs in the [assisted interim release](interim-release.md).
It does not activate a project, authorize execution, or replace the
[work intake contract](work-intake.md).

## 1. Craig hands off authorized work

Codex supplies the bounded assignment and applicable evidence requirements.
Craig verifies the assignment is ready and relays it to the existing Dot.
For a revision, verify the open PR and its full current head before sending
the handoff. Replace every placeholder below with the actual approved value.

```text
Assignment: <owner/repository>#<issue-number>
Operation: <initial implementation | same-PR revision>
Revision target (when applicable): <PR URL> @ <full current head SHA>
Authorized scope: <durable assignment link and bounded change>
Verification: <exact commands or governing contract link>
```

### Fictional same-PR revision example

Illustration only. Every value below is fictional and grants no authority.

```text
Assignment: example/assisted-demo#4
Operation: same-PR revision
Revision target: https://github.com/example/assisted-demo/pull/7 @ aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
Authorized scope: https://github.com/example/assisted-demo/issues/4 — clarify the glossary definition only.
Verification: follow the fictional Issue's documentation check; report the tested head and result.
```

The handoff is a human message, not a receiver claim, verification receipt,
or work order. Use a work-order marker only if the ledger actually issued one
under the governing process. Missing authority or contradictory scope means stop.

## 2. Dot implements and reports the exact head

- Verify repository, assignment, baseline, scope and, for a revision, the
  expected PR/head. Stop and ask Craig about drift, another writer or a
  competing PR.
- Use Dot's isolated checkout and App only. Run the checks the assignment and
  [verification contract](verification-contract.md#selecting-applicable-checks)
  require. Report checked SHA, commands, exit results and gaps.
- Open one linked PR to the authorized base or update the same PR for a
  revision. Report the PR and full resulting head to Craig. Author checks
  are not independent review or CI.

## 3. Codex reviews and, if needed, Craig relays a revision

- Independently review the exact current head under Codex's own identity.
  Record the reviewing actor, method, head, disposition and actual GitHub
  review reference. Keep independent verification evidence separate.
- A real finding or separately Craig-approved benign scope change can prompt
  a same-PR revision. Craig relays the exact assignment/head to Dot. Repeat
  checks and obtain current-head review; an old approval does not cover a new
  head. If there is no finding, do not invent one for the demonstration.

### Where the production T07 runner fits

For T09, at least one review in the demonstrated sequence must actually use
the production T07 foreground runner and yield an independently matched
exact-head GitHub review receipt with confirmed owned cleanup. Ordinary
independent Codex reviews may cover additional steps; identify the method.
Neither an ordinary review nor the earlier accepted T07 proof meets this
sequence's runner-use requirement. No particular verdict is prescribed.

1. **Prepare:** Codex uses the existing
   [foreground runner procedure](review-runner.md) to bind the exact work,
   current head, input snapshot and private settings. Preparation grants no
   permission to run.
2. **Authorize and run:** Craig separately approves the exact proposed
   execution. Only the authorized Lead operator runs that one case. A head
   or input change invalidates the prepared selection. No earlier approval
   or consumed case permits another run.
3. **Verify and accept:** Confirm owned cleanup and independently match the
   GitHub receipt to the exact review, actor, PR/head, event and body/marker.
   Report actual results and limits. A held run or unconfirmed receipt does
   not pass the T09 criterion. Craig's acceptance is a separate decision.

## 4. Craig decides whether to merge

- Check the actual current head, independent review and task-specific
  verification before asking Craig for a merge decision. A verified APPROVE
  is not independent verification.
- Use the [read-only status interface](runtime-bindings.md#inert-operator-status)
  only to report what the ledger actually observed. A missing-verification
  or observation hold is not awaiting-owner or complete. A manual handoff
  awaiting Craig's decision is not a record of either ledger state.
- Craig alone performs the merge. Codex verifies the actual GitHub merge
  actor, reviewed head and resulting commit, not a test-merge SHA or a
  closed Issue. Codex reports eligible next work; Dot does not begin it
  until Craig's actual merge and next manual handoff.

## Evidence for the Issue #12 report

- Durable assignment, captured scope and who manually passed each handoff.
- Repository, linked PR, implementer, base and each exact proposed/revised head.
- Exact-head reviews, runner receipt and cleanup evidence, with independent
  verification identified separately and checked against the actual head.
- Confirmed merge actor/commit, observed ledger status, next-work eligibility
  and whether implementation waited for the merge and handoff.
- Which earlier safeguards were reused and their limits. State that this was
  assisted and automatic delivery remains deferred; leave outcomes blank
  until observed.

## Stop rather than retry

Missing authority, drift, contradictory or future-dated receipt timing,
uncertainty or unconfirmed cleanup means hold and report the concrete blocker.
Do not relax a gate, infer a verdict, reset a claim, edit frozen evidence,
or start another model or review POST. Use the runner contract's lookup-only
recovery only when its exact prerequisites and authorization apply. A timeout
or label change does not release uncertain work.
