import type { Incident, IncidentEvent } from '../../api/client'
import { formatDate, StatusBadge } from '../../components/Shared'

export function IncidentDetails({ incident, events = [] }: { incident: Incident; events?: IncidentEvent[] }) {
  return <><div className="detail-top"><span className="eyebrow">{incident.incident_number}</span><StatusBadge status={incident.status} /></div>
    <h2>{incident.headline}</h2><p className="detail-description">{incident.details}</p>
    <dl className="incident-facts"><div><dt>Responsible departments</dt><dd>{incident.department_names.join(', ')}</dd></div><div><dt>Priority</dt><dd>{incident.priority} — {incident.priority === 1 ? 'High' : incident.priority === 2 ? 'Medium' : 'Low'} criticality</dd></div><div><dt>Submitted by</dt><dd>{incident.submitted_by_name} ({incident.submitted_by_username})</dd></div><div><dt>Created</dt><dd>{formatDate(incident.created_at)}</dd></div><div><dt>Last updated</dt><dd>{formatDate(incident.updated_at)}</dd></div><div><dt>Owner</dt><dd>{incident.owner_user_id || 'Not assigned'}</dd></div><div><dt>Response team</dt><dd>{incident.team_user_ids.join(', ') || 'Not assigned'}</dd></div><div><dt>Version</dt><dd>{incident.version}</dd></div>{incident.completed_at && <div><dt>Completed</dt><dd>{formatDate(incident.completed_at)}</dd></div>}</dl>
    {incident.rca && <div className="rca-summary"><span className="eyebrow">ROOT CAUSE ANALYSIS</span><p>{incident.rca.narrative}</p><small>By {incident.rca.submitted_by} · {incident.supporters.length} supporters</small></div>}
    {events.length > 0 && <div className="module-timeline"><h3>Activity history</h3><div className="timeline">{events.map((event) => <div className="timeline-item" key={event.id}><span className="timeline-marker" /><div><strong>{event.event_type.replaceAll('_', ' ')}</strong><p>{event.reason || `By ${event.actor_user_id}`}</p><small>{formatDate(event.occurred_at)}</small></div></div>)}</div></div>}
  </>
}
