# Dispatcher modes

The Company work-agent editor stores a default period (today, tomorrow, or the next
seven days) and a dispatcher output mode. Existing agents retain today/all unless
edited. Changing the period from the run card still overrides the default for
that run. The description is a label, not instructions to a model.

**Compare modes** previews both lists from one read-only Company snapshot before
saving. It uses the selected access scope and timezone. Both counts are exact;
up to eight matching items per list link to existing records. Conflict means
two overlapping confirmed bookings assigned to the same employee. Adjacent
appointments do not overlap; a booking from outside the report period may still
conflict with one inside it. This is not a calendar availability check.

Preview is owner-only, performs no booking/task/data writes, and does not count
as agent usage. Published staff-scoped agents continue to use only the runner's
assignments. There are no new dependencies, worker, model call, or payment changes.
