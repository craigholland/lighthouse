# Assess the opportunity

Start with the Owner’s objective, the people affected and their current workaround. Establish why the problem matters, what the Product could change, and which observation or source supports that account. Separate value to the audience, value to the Owner and any commercial potential. A personal or internal Product can be worth pursuing on the Owner’s own terms.

Compare with the real alternative, including doing nothing. Ask the Owner where the researched alternatives fall short. That answer often defines what makes this Product different. Investigate plausible analogues, effort, feasibility, dependencies, adoption and ongoing operation in proportion to the investment. Label estimates and their limits. Explain why this opportunity is credible now, who would have to contribute, and what could change the recommendation. For a prototype, record what was actually built, observed or still needs investigation. If nothing exists yet and no prototype decision has been made, leave `prototype_poc_status` open and say so in its summary.

Use a stable record for each consequential risk, assumption and outstanding question. A risk describes exposure and possible response. Include exposure beyond the build, such as rights to third-party content, user safety or operating cost, when the Owner’s ambition makes it material, even if the first release avoids it. A high-importance assumption that needs testing should be traceable to the Validation Plan, or its missing coverage should be explained. For a question, identify why it matters and who or what can resolve it.

## Risk decisions

`owner_accepted.value` is true for explicit acceptance of this exposure, false for explicit refusal and null while open. Every non-null decision needs a nonblank, Owner-confirmed `owner_acceptance_scope` that identifies the extent and conditions, with an attributable source. Record investigation or mitigation in `potential_response`. “Investigate outage recovery” settles an action while leaving risk acceptance open. Keep the decision, scope, standing and sources together when reporting it. A historical 0.2.0 record has only its original value and unstructured context.

## Opportunity checkpoint

Present the CPO’s reasoned recommendation to proceed, reframe or stop, then record the Owner’s actual choice and rationale. At review-ready or completed stages the recommendation must be an assessment. An explicit `undecided` differs from a question the Owner has yet to consider. Keep qualifications and disagreements visible. Confirm the Owner’s objectives, audience priorities, intended audience value and sustainability approach at their own decision points. Link the assessment when downstream work starts.
