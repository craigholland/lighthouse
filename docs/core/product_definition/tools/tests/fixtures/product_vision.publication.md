# Key Desk

## Vision

Key Desk aims to end a small but recurring problem at a volunteer-run desk: starting a shift without knowing who has the key. It will keep a simple, trustworthy record of every handoff, so the volunteer taking over always knows whom to ask, and nobody has to call the previous shift to find out.

Over time, Key Desk is meant to make shared-key handoffs understandable across every shift at the library and, where the evidence supports it, across its branches.

## How it works

A handoff becomes uncertain in the gap between offering a key and someone actually taking it, and Key Desk is built around that gap. When a volunteer offers the key, the handoff appears as pending and the previous holder stays on screen. Only when the person taking the key confirms receipt does the display change. An offer alone never changes the displayed holder, even if the person offering it walks away before anyone confirms.

That rule is the one thing every future version must keep: **Key Desk never shows someone as holding a key they haven’t confirmed receiving.**

What happens if Key Desk is unavailable? The paper register stays at the desk, and volunteers use it exactly as they do today.

## Growth

**First, a staffed-desk pilot.** Key Desk will start at a single staffed desk, with the paper register available throughout. The pilot will show whether volunteers can name the holder without a call; the [pilot scope](mvp_scope.publication.md) describes it in full.

**Next, learning about unstaffed handoffs.** A later stage may observe a handoff at a desk with no staff on hand, to learn what a safe extension would need. Nothing unstaffed will be released until that evidence exists.

**Later, other branches.** Other library branches may adopt the same approach, each with its own decision about scope and risk.

## Opportunity

Paper registers are dependable, and they keep working through an outage. What they can’t show is whether a key that was handed over actually arrived. By separating an offer from a confirmed receipt, Key Desk will settle the one question every incoming volunteer asks, and it will keep paper as the fallback rather than replace it.

## Still open

Whether an unstaffed branch can rely on the same fallback is undecided, and the pilot still has to show that volunteers read the display correctly.

## Recorded decision

<!-- pd:decisions -->
- Product direction · Make the last acknowledged key handoff visible across library shifts. (confirmed by Owner)

<details><summary>Records and sources</summary>

- `product_vision.product_vision.vision_statement` · Fictional library lead, January 12 decision: one staffed pilot desk, paper fallback, three correct handoffs

<!-- records-sha256:797d9e57329a668c6a0062bd45e2f020d5ed09d735a9a28dc07ed10d7725b8ca -->
</details>
<!-- /pd -->

## Records

<!-- pd:revision mvp_scope -->
Based on: Opportunity (updated 2026-01-12) · Product Vision (updated 2026-01-12) · MVP Scope (updated 2026-01-12)
<!-- opportunity.json · KEYDESK-1 · 2026-01-12T12:00:00Z · sha256:7aa8554e1be63f7526caeee0ad789e3f6b863783ffcb87b7f4da084360de2cf2 -->
<!-- product_vision.json · KEYDESK-2 · 2026-01-12T12:00:00Z · sha256:2c22d631d0d08fd11b8e671e477bc89b8654bd392a1afbb8639a188e7ea88f97 -->
<!-- mvp_scope.json · KEYDESK-3 · 2026-01-12T12:00:00Z · sha256:9d2bb1207fcaefbe31224fe720c5f91d64410bbc93178d03a7a2921c0bebb512 -->
<!-- /pd -->
