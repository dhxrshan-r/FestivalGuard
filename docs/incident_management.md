# Incident Management

Lifecycle: `Open → Acknowledged → Assigned → In Progress → Resolved → Closed`,
with `Dismissed` as the false-positive exit (reason required, preserved in history).

| Transition | Endpoint | Permission | Notes |
|---|---|---|---|
| Acknowledge | `POST /api/incidents/{id}/acknowledge` | `acknowledge_incident` (all roles) | Only from Open |
| Assign | `POST /api/incidents/{id}/assign` | `assign_incident` (Admin/Operator) | Volunteer usernames typical; sets Assigned |
| In Progress / generic status | `POST /api/incidents/{id}/status` | role-checked per target status | Timestamps recorded per transition |
| Resolve | `POST /api/incidents/{id}/resolve` | `resolve_incident` (all roles) | Resolution notes stored |
| Dismiss (false positive) | `POST /api/incidents/{id}/dismiss` | `assign_incident` | Reason stored; record retained |
| Escalate notify | `POST /api/incidents/{id}/notify` | `send_notifications` | Re-dispatches configured channels |

Visibility: Admins/Operators see all incidents; Field Volunteers only see rows
assigned to their username (enforced in `GET /api/incidents`, backend-side).
Each incident carries measurements/evidence, snapshot path (relative under
`outputs/snapshots/`, served only via authenticated app routes), recommended
action and response-time aggregates (`acknowledged_at`/`resolved_at`).
AI alerts are *potential* events — creating/confirming an incident response is
always a human decision; nothing is auto-dispatched.
