# Company: industry workflows

Small service teams are the first audience. The native Company record, membership and audit store remains the source of truth. The industry stage and checklist record what a person confirmed; they are not proof of delivery, revenue, investment, attendance or deployment.

| Company template | First workflow | Candidate for the next pilot |
|---|---|---|
| Generic | Agree result → check and accept | Recurring assignments |
| Florist | Confirm order → assemble → hand over | Ingredient/stock reservation and ready-for-dispatch list |
| Cleaning | Confirm visit → assign crew → accept site | Recurring visits and substitution |
| Car wash | Book → work on bay → check → hand back | Capacity by bay, not just staff |
| Venture | Screen → diligence → record decision | Private deal workspaces and manual approval trail |
| Retail | Order → pick → dispatch → hand over | Inventory ledger, reservations and CSV preview |
| Beauty | Book → prepare → perform → close | Service buffers and capacity by chair |
| Repair | Confirm → diagnose → repair/check → hand back | Parts list and estimate approval |
| Logistics | Confirm pickup → load → transit → hand over | Manual stop sequencing and delivery confirmation |
| Agency | Brief → produce → approve → hand over | Versioned deliverable approvals |
| Courses | Plan → prepare → teach → record result | Recurring classes and role-scoped attendance |
| Software | Scope → build → check → record outcome | Real two-account PR-to-release pilot |

References checked for fit; no code copied or package installed by this change:

- [Kanboard, MIT](https://github.com/kanboard/kanboard/blob/main/LICENSE): grouped task/stage interaction. Keep the current Company board and permissions instead of running its PHP app.
- [FullCalendar Standard, MIT](https://github.com/fullcalendar/fullcalendar/blob/main/LICENSE.md): portable calendar views; do not assume commercial rights to premium scheduler packages. Existing Company overlap checks remain authoritative.
- [Papa Parse, MIT](https://github.com/mholt/PapaParse/blob/master/LICENSE): preview client-side CSV for inventory or orders; require bounded input, a field mapping preview and explicit import confirmation.
- [Medusa core](https://github.com/medusajs/medusa): inventory reservation and fulfillment patterns. Core MIT, enterprise code has separate terms. No second backend to deploy.
- [GraphHopper, Apache-2.0](https://github.com/graphhopper/graphhopper/blob/master/LICENSE.txt): future road routing only if a logistics pilot needs it. Hosted APIs, deployment compute, and map-data terms are separate.
- [Ajv, MIT](https://github.com/ajv-validator/ajv): optional JSON Schema validator if user-defined workflow templates become a feature; built-in templates do not need it.

Pilot gate: two accounts pass the daily workflow, only assigned editors and managers change existing operational cards, viewer never sees industry fields, and a final manually confirmed industry stage requires every checklist item with no blocker. No model calls, third-party requests, or additional processes are required by the industry panel.
