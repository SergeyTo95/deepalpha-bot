# Company agent decisions

Enabled manager-scoped agents can prepare decisions from their allowed work areas.
Dispatch considers confirmed overlapping bookings, checks same-day working hours,
existing confirmed bookings and timezone, and proposes a later slot for the same
person or the original time with an available colleague. It cannot infer external
availability. An administrator sees before/after and confirms each change.
Tasks do not edit the source: a manager can accept a follow-up for an overdue
or blocked task, editing its title, assignee and deadline before creation.
Declining does not modify tasks or bookings.

The confirmation rechecks source revision, present conflict, shift, availability,
membership, scope and proposal expiry under the company lock. One proposal
cannot be applied twice. The journal only exposes management-scope changes to
managers and owners. It retains at most 80 proposals per company and displays
counts from that retained history for up to 30 days. Proposals expire after 30
minutes. No model, external messages, maps or new services.
