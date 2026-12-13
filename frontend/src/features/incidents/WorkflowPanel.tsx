import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import type { ApiClient, Department, Incident, IncidentSummary, IncidentEvent, IncidentFilter, Supporter, User } from '../../api/client'
import { DepartmentPicker, EmptyState, formatDate, Notice, StatusBadge } from '../../components/Shared'
import { assignmentDraft, userName } from './assignment'

type Filters = { query: string; number: string; status: string; department: string; from: string; through: string }
type SupporterDraft = { type: 'internal' | 'external'; user_id: string; external_name: string; organization: string; contribution: string }

const emptyFilters: Filters = { query: '', number: '', status: '', department: '', from: '', through: '' }
const newSupporter = (): SupporterDraft => ({ type: 'internal', user_id: '', external_name: '', organization: '', contribution: '' })

function utcDay(value: string) { return value ? `${value}T00:00:00.000Z` : undefined }
function afterUtcDay(value: string) {
  if (!value) return undefined
  const next = new Date(`${value}T00:00:00.000Z`)
  next.setUTCDate(next.getUTCDate() + 1)
  return next.toISOString().replace(/\.\d{3}Z$/, '.000Z')
}

export function WorkflowPanel({
  client, me, departments, users, module, focusNumber,
}: {
  client: ApiClient
  me: User
  departments: Department[]
  users: User[]
  module: 'retrieval' | 'assignment' | 'rca' | 'updates'
  focusNumber?: string | null
}) {
  const [filters, setFilters] = useState<Filters>(emptyFilters)
  const [appliedFilters, setAppliedFilters] = useState<Filters>(emptyFilters)
  const filtered = Object.values(appliedFilters).some(Boolean)
  const [items, setItems] = useState<IncidentSummary[]>([])
  const [cursor, setCursor] = useState<string | null>(null)
  const [selected, setSelected] = useState<Incident | null>(null)
  const detailRequest = useRef(0)
  const detailAbort = useRef<AbortController | null>(null)
  const detailPanel = useRef<HTMLElement | null>(null)
  const [openingNumber, setOpeningNumber] = useState('')
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState('')
  const [eventsLoading, setEventsLoading] = useState(false)
  const [events, setEvents] = useState<IncidentEvent[]>([])
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [editPriority, setEditPriority] = useState<1 | 2 | 3>(2)
  const [editStatus, setEditStatus] = useState<'open' | 'assigned' | 'pending'>('open')
  const [editHeadline, setEditHeadline] = useState('')
  const [editDetails, setEditDetails] = useState('')
  const [editDepartments, setEditDepartments] = useState<string[]>([])
  const [editOwner, setEditOwner] = useState('')
  const [claimOwner, setClaimOwner] = useState('')
  const [editTeam, setEditTeam] = useState<string[]>([])
  const [reason, setReason] = useState('')
  const [narrative, setNarrative] = useState('')
  const [supporters, setSupporters] = useState<SupporterDraft[]>([newSupporter()])
  const action = module === 'assignment' ? 'claim' : module === 'rca' ? 'close' : 'update'
  const headings = { retrieval: ['Incident retrieval', 'INCIDENT SEARCH'], assignment: ['Incident assignment', 'OWNER & TEAM'], rca: ['Root cause analysis', 'RCA & RESOLUTION'], updates: ['Update incident', 'INCIDENT DETAILS'] }
  const canChange = Boolean(selected && (module === 'assignment' ? !selected.owner_user_id : module === 'rca' ? Boolean(selected.owner_user_id) && (me.role === 'admin' || selected.owner_user_id === me.id) : me.role === 'admin' || selected.owner_user_id === me.id || (module === 'updates' && !selected.owner_user_id && selected.created_by === me.id)))

  useEffect(() => () => { detailRequest.current += 1; detailAbort.current?.abort() }, [])
  useEffect(() => { if (focusNumber) void openIncident(focusNumber) }, [focusNumber, client, module])

  useEffect(() => {
    let active = true
    client.searchIncidents({ limit: 25 }, module).then((page) => {
      if (active) { setItems(page.items); setCursor(page.next_cursor) }
    }).catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load incidents.') }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [client, module])

  useEffect(() => {
    if (!selected) return
    setEditPriority(selected.priority)
    setEditStatus(selected.status === 'completed' ? 'assigned' : selected.status)
    setEditHeadline(selected.headline)
    setEditDetails(selected.details)
    setEditDepartments(selected.department_codes)
    setEditOwner(selected.owner_user_id || '')
    const assignment = assignmentDraft(selected)
    setClaimOwner(assignment.owner)
    setEditTeam(assignment.team)
    setReason('')
    setNarrative('')
    setSupporters([{ ...newSupporter(), user_id: me.id }])
  }, [selected, me.id])

  function toSearchFilters(source = filters): IncidentFilter {
    return {
      query: source.query.trim() || undefined,
      status: source.status || undefined,
      department_code: source.department || undefined,
      created_from: utcDay(source.from),
      created_to: afterUtcDay(source.through),
      limit: 25,
    }
  }

  async function loadItems(nextCursor?: string, source: Filters = nextCursor ? appliedFilters : filters) {
    setLoading(true)
    setError('')
    try {
      if (source.number.trim()) {
        const incident = await openIncident(source.number.trim())
        if (incident) { setItems([incident]); setCursor(null); setAppliedFilters({ ...emptyFilters, number: source.number.trim() }) }
        return
      }
      const page = await client.searchIncidents({ ...toSearchFilters(source), cursor: nextCursor }, module)
      setItems((current) => nextCursor ? [...current, ...page.items] : page.items)
      setCursor(page.next_cursor)
      if (!nextCursor) setAppliedFilters({ ...source })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not search incidents.')
    } finally {
      setLoading(false)
    }
  }

  function showAll() {
    detailRequest.current += 1
    detailAbort.current?.abort(); setOpeningNumber(''); setDetailLoading(false); setDetailError('')
    setFilters(emptyFilters); setSelected(null); setEvents([]); setEventsLoading(false)
    void loadItems(undefined, emptyFilters)
  }

  async function openIncident(number: string): Promise<Incident | null> {
    const request = ++detailRequest.current
    detailAbort.current?.abort()
    const abort = new AbortController(); detailAbort.current = abort
    setOpeningNumber(number); setSelected(null); setDetailLoading(true); setDetailError('')
    setError(''); setSuccess(''); setEvents([]); setEventsLoading(true)
    if (window.matchMedia('(max-width: 760px)').matches) detailPanel.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
    try {
      const incident = await client.getIncident(number.trim(), module, abort.signal)
      if (request !== detailRequest.current) return null
      setSelected(incident)
      client.getIncidentEvents(incident.incident_number, module, abort.signal).then((audit) => { if (request === detailRequest.current) setEvents(audit) }).catch(() => { if (request === detailRequest.current) setEvents([]) }).finally(() => { if (request === detailRequest.current) setEventsLoading(false) })
      return incident
    } catch (cause) {
      if (request === detailRequest.current && !abort.signal.aborted) { setEventsLoading(false); setDetailError(cause instanceof Error ? cause.message : 'Incident not found.') }
      return null
    } finally {
      if (request === detailRequest.current) setDetailLoading(false)
    }
  }

  async function complete(work: () => Promise<Incident>, message: string): Promise<Incident | null> {
    const request = ++detailRequest.current
    detailAbort.current?.abort()
    setBusy(true)
    setEventsLoading(false)
    setError('')
    setSuccess('')
    try {
      const incident = await work()
      if (request === detailRequest.current) setSelected(incident)
      setSuccess(message)
      void loadItems(undefined, appliedFilters)
      client.getIncidentEvents(incident.incident_number, module).then((audit) => { if (request === detailRequest.current) setEvents(audit) }).catch(() => { if (request === detailRequest.current) setEvents([]) })
      return incident
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The change could not be saved.')
      return null
    } finally {
      setBusy(false)
    }
  }

  function claim(event: FormEvent) {
    event.preventDefault()
    if (!selected) return
    if (!claimOwner) { setError('Select the person responsible for resolving this incident.'); return }
    if (!editTeam.includes(claimOwner)) { setError('Include the assigned owner in the incident team.'); return }
    void complete(() => client.claimIncident(selected.incident_number, { owner_user_id: claimOwner, team_user_ids: editTeam, version: selected.version }), `Incident assigned to ${userName(claimOwner, users)} and the selected resolution team.`)
  }

  function update(event: FormEvent) {
    event.preventDefault()
    if (!selected) return
    if (!reason.trim()) { setError('An update reason is required.'); return }
    if (!editDepartments.length) { setError('Choose at least one department.'); return }
    if (Boolean(selected.owner_user_id) && (!editOwner || !editTeam.includes(editOwner))) { setError('The owner must be on the team.'); return }
    void complete(() => client.updateIncident(selected.incident_number, {
      version: selected.version,
      reason: reason.trim(),
      priority: editPriority,
      ...(editStatus !== selected.status ? { status: editStatus } : {}),
      headline: editHeadline.trim(),
      details: editDetails.trim(),
      department_codes: editDepartments,
      ...(Boolean(selected.owner_user_id) ? { owner_user_id: editOwner, team_user_ids: editTeam } : {}),
    }), 'Incident updated with an audit reason.')
  }

  function close(event: FormEvent) {
    event.preventDefault()
    if (!selected || !supporters.length) { setError('Add at least one RCA supporter.'); return }
    const clean: Supporter[] = supporters.map((person) => person.type === 'internal'
      ? { user_id: person.user_id, contribution: person.contribution || undefined }
      : { external_name: person.external_name.trim(), organization: person.organization.trim() || undefined, contribution: person.contribution.trim() || undefined })
    if (clean.some((person) => !person.user_id && !person.external_name)) { setError('Complete every supporter.'); return }
    void complete(() => client.closeIncident(selected.incident_number, { version: selected.version, narrative: narrative.trim(), supporters: clean }), 'RCA submitted. Incident completed.')
  }

  function patchSupporter(index: number, patch: Partial<SupporterDraft>) {
    setSupporters((current) => current.map((person, position) => position === index ? { ...person, ...patch } : person))
  }

  return (
    <div className="page-enter">
      <div className="page-heading"><div><span className="eyebrow">{headings[module][1]}</span><h1>{headings[module][0]}</h1><p>{module === 'retrieval' ? 'Search all incidents by description, date, department, status, or number.' : module === 'assignment' ? 'Assign the people responsible for resolving an incident and see who is working on it.' : module === 'updates' ? 'Edit incident details or change the resolution owner with an audit reason.' : 'Select an incident and complete this section’s form.'}</p></div></div>
      {error && <Notice message={error} />}
      {success && <Notice message={success} kind="success" />}
        <div className="incidents-layout">
          <section className="incident-list-column">
            <div className="surface filter-card"><div className="card-heading compact"><h2>{filtered ? 'Filtered incidents' : 'All incidents'}</h2><button className="button button-ghost" type="button" disabled={loading} onClick={showAll}>{filtered ? 'Show all / reset' : 'Refresh all'}</button></div><details className="browse-filters"><summary>Search and filter incidents</summary><form onSubmit={(event) => { event.preventDefault(); void loadItems() }} className="filter-grid"><label className="filter-full">Short description<input value={filters.query} onChange={(event) => setFilters({ ...filters, query: event.target.value })} placeholder="Match part of the incident description" /></label><label className="filter-full">Incident number<input value={filters.number} onChange={(event) => setFilters({ ...filters, number: event.target.value })} placeholder="INC-000123" /></label><label>Status<select value={filters.status} onChange={(event) => setFilters({ ...filters, status: event.target.value })}><option value="">All statuses</option><option value="open">Open</option><option value="assigned">Assigned</option><option value="pending">Pending</option><option value="completed">Completed</option></select></label><label>Department<select value={filters.department} onChange={(event) => setFilters({ ...filters, department: event.target.value })}><option value="">All departments</option>{departments.map((department) => <option key={department.code} value={department.code}>{department.name}</option>)}</select></label><label>From date<input type="date" value={filters.from} onChange={(event) => setFilters({ ...filters, from: event.target.value })} /></label><label>Through date<input type="date" value={filters.through} onChange={(event) => setFilters({ ...filters, through: event.target.value })} /></label><button className="button button-secondary filter-full" type="submit" disabled={loading}>{loading ? 'Searching…' : 'Search incidents'} <span aria-hidden="true">⌕</span></button></form></details></div>
            <div className="surface list-card"><div className="card-heading compact"><h2>Incidents</h2><span className="card-meta">NEWEST FIRST</span></div>{loading && items.length === 0 ? <p className="list-loading" role="status">Loading incidents…</p> : items.length === 0 ? <EmptyState title={filtered ? 'No matching incidents' : 'No incidents yet'} detail={filtered ? 'Use Show all / reset to browse all incidents.' : 'Created incidents appear here automatically.'} /> : <div className="incident-rows">{items.map((item) => <button key={item.id} className={`incident-row ${openingNumber === item.incident_number || selected?.id === item.id ? 'is-active' : ''}`} type="button" disabled={busy} aria-label={`Open ${item.incident_number}: ${item.headline}`} onClick={() => void openIncident(item.incident_number)}><span className="incident-row-top"><strong>{item.headline}</strong><StatusBadge status={item.status} /></span><span className="incident-row-bottom"><code>{item.incident_number}</code><span>{item.department_codes.join(' · ')}</span><time>{formatDate(item.created_at)}</time></span>{module === 'assignment' && <span className="incident-row-bottom"><span>Assigned to: {userName(item.owner_user_id, users)}</span><span>Resolution team: {item.team_user_ids.map((id) => userName(id, users)).join(', ') || 'Not assigned'}</span></span>}</button>)}</div>}{cursor && <button className="button button-ghost load-more" type="button" onClick={() => void loadItems(cursor)} disabled={loading}>Load more incidents ↓</button>}</div>
          </section>
          <section className="incident-detail-column" ref={detailPanel} aria-busy={detailLoading}>
            {detailLoading ? <div className="surface detail-placeholder" role="status"><h2>Opening {openingNumber}…</h2><p>Loading incident details. You can select another incident while this loads.</p></div> : detailError ? <div className="surface detail-placeholder"><h2>Could not open {openingNumber}</h2><Notice message={detailError} /><button className="button button-secondary" type="button" onClick={() => void openIncident(openingNumber)}>Retry opening incident</button></div> : !selected ? <div className="surface detail-placeholder"><span className="detail-orbit" aria-hidden="true">◇</span><h2>Select an incident</h2><p>Choose a result to see ownership, audit history, and next actions.</p></div> : <>
              {module === 'assignment' && <section className="surface detail-card"><div className="card-heading"><h2>Resolution assignment</h2><StatusBadge status={selected.status} /></div><dl className="incident-facts"><div><dt>Assigned to resolve</dt><dd>{userName(selected.owner_user_id, users)}</dd></div><div><dt>People working on this incident</dt><dd>{selected.team_user_ids.map((id) => userName(id, users)).join(', ') || 'Not assigned'}</dd></div>{selected.assigned_at && <div><dt>Assigned on</dt><dd>{formatDate(selected.assigned_at)}</dd></div>}</dl>{selected.owner_user_id && selected.status !== 'completed' && <Notice kind="info" message="To change the resolution owner or incident details, use Update incident." />}</section>}
              <div className="surface detail-card"><div className="detail-top"><span className="eyebrow">INCIDENT / {selected.incident_number}</span><StatusBadge status={selected.status} /></div><h2>{selected.headline}</h2><p className="detail-description">{selected.details}</p><div className="tag-row">{selected.department_codes.map((code) => <span className="department-tag" key={code}>{code}</span>)}</div><div className="detail-facts"><div><small>PRIORITY</small><strong>{selected.priority} — {selected.priority === 1 ? 'High' : selected.priority === 2 ? 'Medium' : 'Low'}</strong></div><div><small>REPORTED BY</small><strong>{selected.submitted_by_username}</strong></div><div><small>RESOLUTION OWNER</small><strong>{users.find((user) => user.id === selected.owner_user_id)?.display_name || selected.owner_user_id || 'Not assigned'}</strong></div><div><small>RESOLUTION TEAM</small><strong>{selected.team_user_ids.length ? selected.team_user_ids.map((id) => users.find((user) => user.id === id)?.display_name || id).join(', ') : 'Not assigned'}</strong></div><div><small>CREATED</small><strong>{formatDate(selected.created_at)}</strong></div><div><small>VERSION</small><strong>v{selected.version}</strong></div></div>{selected.rca && <div className="rca-summary"><span className="eyebrow">ROOT CAUSE ANALYSIS</span><p>{selected.rca.narrative}</p><small>Completed {formatDate(selected.completed_at)} · {selected.supporters.length} supporter{selected.supporters.length === 1 ? '' : 's'}</small></div>}</div>
              {module !== 'retrieval' && selected.status !== 'completed' && (module !== 'assignment' || !selected.owner_user_id) && <div className="surface action-card"><div className="card-heading compact"><h2>{module === 'assignment' ? 'Assign resolution work' : module === 'updates' ? 'Edit incident / change owner' : 'Submit RCA'}</h2><span className="card-meta">VERSION {selected.version}</span></div>{!canChange && <Notice kind="info" message={module === 'assignment' ? 'This incident already has an owner. Ownership changes use the Update incident section.' : module === 'rca' && !selected.owner_user_id ? 'Assign this incident to a resolution owner before submitting its RCA.' : 'Only the owner, admin, or submitter of an unassigned incident can make this change.'} />}<fieldset className="module-fields" disabled={busy || !canChange}>
                {action === 'claim' ? <form className="stack-form" onSubmit={claim}><p className="form-intro">Choose who will resolve this incident and select the people working with them.</p><label>Resolution assignee<select value={claimOwner} required onChange={(event) => { const id = event.target.value; setClaimOwner(id); setEditTeam((current) => current.includes(id) ? current : [...current, id]) }}><option value="">Select a person to resolve this incident</option>{users.map((user) => <option value={user.id} key={user.id}>{user.display_name}</option>)}</select></label><div className="field-group"><span className="field-label">Resolution team</span><div className="check-list">{users.map((user) => <label key={user.id}><input type="checkbox" checked={editTeam.includes(user.id)} onChange={() => setEditTeam(editTeam.includes(user.id) ? editTeam.filter((id) => id !== user.id) : [...editTeam, user.id])} />{user.display_name}</label>)}</div></div><button className="button button-primary" type="submit" disabled={busy || !claimOwner || !editTeam.includes(claimOwner)}>{busy ? 'Assigning…' : 'Assign incident'} ↗</button></form> : action === 'update' ? <form className="stack-form" onSubmit={update}><label>Headline<input value={editHeadline} onChange={(event) => setEditHeadline(event.target.value)} required /></label><label>Details<textarea value={editDetails} onChange={(event) => setEditDetails(event.target.value)} rows={4} required /></label><div className="field-group"><span className="field-label">Departments</span><DepartmentPicker departments={departments} selected={editDepartments} onChange={setEditDepartments} /></div>{Boolean(selected.owner_user_id) && <><label>Resolution owner<select value={editOwner} onChange={(event) => { const id = event.target.value; setEditOwner(id); setEditTeam((current) => current.includes(id) ? current : [...current, id]) }}>{users.map((user) => <option value={user.id} key={user.id}>{user.display_name}</option>)}</select></label><div className="field-group"><span className="field-label">Team</span><div className="check-list">{users.map((user) => <label key={user.id}><input type="checkbox" checked={editTeam.includes(user.id)} onChange={() => setEditTeam(editTeam.includes(user.id) ? editTeam.filter((id) => id !== user.id) : [...editTeam, user.id])} />{user.display_name}</label>)}</div></div></>}<div className="two-fields"><label>Priority<select value={editPriority} onChange={(event) => setEditPriority(Number(event.target.value) as 1 | 2 | 3)}><option value="1">1 — High</option><option value="2">2 — Medium</option><option value="3">3 — Low</option></select></label><label>Status<select disabled={me.role !== 'admin' && selected.owner_user_id !== me.id && !(selected.owner_user_id === null && selected.created_by === me.id)} value={editStatus} onChange={(event) => setEditStatus(event.target.value as 'open' | 'assigned' | 'pending')}><option value={selected.owner_user_id ? 'assigned' : 'open'}>{selected.owner_user_id ? 'Assigned' : 'Open'}</option><option value="pending">Pending</option></select></label></div><label>Reason for change <span className="required-mark">*</span><textarea value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Explain what changed and why" rows={3} required /></label><button className="button button-primary" type="submit" disabled={busy || !reason.trim()}>{busy ? 'Saving…' : 'Save update'} ↗</button></form> : <form className="stack-form" onSubmit={close}><label>Detailed RCA narrative<textarea value={narrative} onChange={(event) => setNarrative(event.target.value)} placeholder="Describe the root cause, impact, and resolution" rows={6} required /></label><div className="field-group"><div className="field-title-line"><span className="field-label">Supporters</span><button className="text-button" type="button" onClick={() => setSupporters([...supporters, newSupporter()])}>+ Add supporter</button></div>{supporters.map((person, index) => <div className="supporter-card" key={index}><div className="supporter-card-header"><strong>Supporter {index + 1}</strong><button type="button" className="text-button danger" onClick={() => setSupporters(supporters.filter((_, position) => position !== index))}>Remove</button></div><label>Type<select value={person.type} onChange={(event) => patchSupporter(index, { type: event.target.value as SupporterDraft['type'], user_id: '', external_name: '' })}><option value="internal">Team member</option><option value="external">External person</option></select></label>{person.type === 'internal' ? <label>Team member<select value={person.user_id} onChange={(event) => patchSupporter(index, { user_id: event.target.value })} required><option value="">Select a person</option>{users.map((user) => <option key={user.id} value={user.id}>{user.display_name}</option>)}</select></label> : <><label>Name<input value={person.external_name} onChange={(event) => patchSupporter(index, { external_name: event.target.value })} required /></label><label>Organization<input value={person.organization} onChange={(event) => patchSupporter(index, { organization: event.target.value })} /></label></>}<label>Contribution<input value={person.contribution} onChange={(event) => patchSupporter(index, { contribution: event.target.value })} placeholder="What did they help with?" /></label></div>)}</div><button className="button button-primary" type="submit" disabled={busy || !narrative.trim() || supporters.length === 0}>{busy ? 'Closing…' : 'Submit RCA & close'} ↗</button></form>}
              </fieldset></div>}
              <div className="surface timeline-card"><div className="card-heading compact"><h2>Audit timeline</h2><span className="card-meta">{eventsLoading ? 'LOADING…' : `${events.length} EVENTS`}</span></div><div className="timeline">{events.map((event) => <div className="timeline-item" key={event.id}><span className="timeline-marker" /><div><strong>{event.event_type.replaceAll('_', ' ')}</strong><p>{event.reason || `By ${event.actor_user_id}`}</p><small>{formatDate(event.occurred_at)}</small></div></div>)}</div></div>
            </>}
          </section>
        </div>
    </div>
  )
}
