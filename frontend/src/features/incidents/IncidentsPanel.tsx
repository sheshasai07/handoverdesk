import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import type { ApiClient, Department, Incident, IncidentEvent, IncidentFilter, Supporter, User } from '../../api/client'
import { DepartmentPicker, EmptyState, formatDate, Notice, StatusBadge } from '../../components/Shared'

type Filters = { number: string; status: string; department: string; from: string; through: string }
type SupporterDraft = { type: 'internal' | 'external'; user_id: string; external_name: string; organization: string; contribution: string }

const emptyFilters: Filters = { number: '', status: '', department: '', from: '', through: '' }
const newSupporter = (): SupporterDraft => ({ type: 'internal', user_id: '', external_name: '', organization: '', contribution: '' })

function utcDay(value: string) { return value ? `${value}T00:00:00.000Z` : undefined }
function afterUtcDay(value: string) {
  if (!value) return undefined
  const next = new Date(`${value}T00:00:00.000Z`)
  next.setUTCDate(next.getUTCDate() + 1)
  return next.toISOString().replace(/\.\d{3}Z$/, '.000Z')
}

export function IncidentsPanel({
  client, me, departments, users, focusNumber,
}: {
  client: ApiClient
  me: User
  departments: Department[]
  users: User[]
  focusNumber: string | null
}) {
  const [mode, setMode] = useState<'browse' | 'create'>('browse')
  const [filters, setFilters] = useState<Filters>(emptyFilters)
  const [items, setItems] = useState<Incident[]>([])
  const [cursor, setCursor] = useState<string | null>(null)
  const [selected, setSelected] = useState<Incident | null>(null)
  const [events, setEvents] = useState<IncidentEvent[]>([])
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [newHeadline, setNewHeadline] = useState('')
  const [newDetails, setNewDetails] = useState('')
  const [newDepartments, setNewDepartments] = useState<string[]>([])
  const [editHeadline, setEditHeadline] = useState('')
  const [editDetails, setEditDetails] = useState('')
  const [editDepartments, setEditDepartments] = useState<string[]>([])
  const [editOwner, setEditOwner] = useState('')
  const [editTeam, setEditTeam] = useState<string[]>([])
  const [reason, setReason] = useState('')
  const [narrative, setNarrative] = useState('')
  const [supporters, setSupporters] = useState<SupporterDraft[]>([newSupporter()])
  const [action, setAction] = useState<'update' | 'claim' | 'close'>('update')

  useEffect(() => {
    let active = true
    client.searchIncidents({ limit: 25 }).then((page) => {
      if (active) { setItems(page.items); setCursor(page.next_cursor) }
    }).catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load incidents.') })
    return () => { active = false }
  }, [client])

  useEffect(() => {
    if (!focusNumber) return
    void openIncident(focusNumber)
    // Focus changes come from chat references; the client is stable during a session.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusNumber])

  useEffect(() => {
    if (!selected) return
    setEditHeadline(selected.headline)
    setEditDetails(selected.details)
    setEditDepartments(selected.department_codes)
    setEditOwner(selected.owner_user_id || '')
    setEditTeam(selected.status === 'open' ? [me.id] : selected.team_user_ids)
    setReason('')
    setNarrative('')
    setSupporters([{ ...newSupporter(), user_id: me.id }])
    setAction(selected.status === 'open' ? 'claim' : 'update')
  }, [selected, me.id])

  function toSearchFilters(source = filters): IncidentFilter {
    return {
      status: source.status || undefined,
      department_code: source.department || undefined,
      created_from: utcDay(source.from),
      created_to: afterUtcDay(source.through),
      limit: 25,
    }
  }

  async function loadItems(nextCursor?: string) {
    setLoading(true)
    setError('')
    try {
      const page = await client.searchIncidents({ ...toSearchFilters(), cursor: nextCursor })
      setItems((current) => nextCursor ? [...current, ...page.items] : page.items)
      setCursor(page.next_cursor)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not search incidents.')
    } finally {
      setLoading(false)
    }
  }

  async function openIncident(number: string) {
    setError('')
    setSuccess('')
    try {
      const [incident, audit] = await Promise.all([client.getIncident(number.trim()), client.getIncidentEvents(number.trim())])
      setSelected(incident)
      setEvents(audit)
      setMode('browse')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Incident not found.')
    }
  }

  async function complete(work: () => Promise<Incident>, message: string): Promise<Incident | null> {
    setBusy(true)
    setError('')
    setSuccess('')
    try {
      const incident = await work()
      setSelected(incident)
      setSuccess(message)
      void loadItems()
      client.getIncidentEvents(incident.incident_number).then(setEvents).catch(() => setEvents([]))
      return incident
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The change could not be saved.')
      return null
    } finally {
      setBusy(false)
    }
  }

  async function create(event: FormEvent) {
    event.preventDefault()
    if (!newDepartments.length) { setError('Choose at least one department.'); return }
    const created = await complete(() => client.createIncident({ headline: newHeadline.trim(), details: newDetails.trim(), department_codes: newDepartments }), 'Incident created and ready for assignment.')
    if (created) { setMode('browse'); setNewHeadline(''); setNewDetails(''); setNewDepartments([]) }
  }

  function claim(event: FormEvent) {
    event.preventDefault()
    if (!selected) return
    if (!editTeam.includes(me.id)) { setError('Include yourself in the incident team.'); return }
    void complete(() => client.claimIncident(selected.incident_number, { owner_user_id: me.id, team_user_ids: editTeam, version: selected.version }), 'Incident claimed by your team.')
  }

  function update(event: FormEvent) {
    event.preventDefault()
    if (!selected) return
    if (!reason.trim()) { setError('An update reason is required.'); return }
    if (!editDepartments.length) { setError('Choose at least one department.'); return }
    if (selected.status === 'in_progress' && (!editOwner || !editTeam.includes(editOwner))) { setError('The owner must be on the team.'); return }
    void complete(() => client.updateIncident(selected.incident_number, {
      version: selected.version,
      reason: reason.trim(),
      headline: editHeadline.trim(),
      details: editDetails.trim(),
      department_codes: editDepartments,
      ...(selected.status === 'in_progress' ? { owner_user_id: editOwner, team_user_ids: editTeam } : {}),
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
      <div className="page-heading"><div><span className="eyebrow">OPERATIONS / INCIDENTS</span><h1>Incident desk</h1><p>Capture the issue. Bring the right people together. Close the loop.</p></div><button className="button button-primary" type="button" onClick={() => { setMode(mode === 'create' ? 'browse' : 'create'); setError(''); setSuccess('') }}>{mode === 'create' ? '← Back to incidents' : '+ New incident'}</button></div>
      {error && <Notice message={error} />}
      {success && <Notice message={success} kind="success" />}
      {mode === 'create' ? (
        <div className="form-page-grid"><div className="surface form-card"><div className="card-heading"><div><span className="eyebrow">NEW RECORD</span><h2>Report an incident</h2></div><span className="step-pill">STEP 01 / CAPTURE</span></div><form onSubmit={create} className="stack-form"><label>Headline<input value={newHeadline} onChange={(event) => setNewHeadline(event.target.value)} placeholder="A short, clear title" required /></label><label>Details<textarea value={newDetails} onChange={(event) => setNewDetails(event.target.value)} placeholder="What happened? What is affected?" rows={7} required /></label><div className="field-group"><span className="field-label">Affected departments</span><DepartmentPicker departments={departments} selected={newDepartments} onChange={setNewDepartments} /></div><div className="form-actions"><button className="button button-primary" type="submit" disabled={busy}>{busy ? 'Creating…' : 'Create incident'} <span aria-hidden="true">↗</span></button></div></form></div><div className="side-note surface"><span className="note-icon">◎</span><h3>Start with the facts</h3><p>New incidents begin open and unassigned. Add every affected department now; ownership and the response team are added during claim.</p><div className="note-line" /><small>Every change is recorded in the audit timeline.</small></div></div>
      ) : (
        <div className="incidents-layout">
          <section className="incident-list-column">
            <div className="surface filter-card"><div className="card-heading compact"><h2>Find incidents</h2><span className="count-pill">{items.length} shown</span></div><form onSubmit={(event) => { event.preventDefault(); filters.number.trim() ? void openIncident(filters.number) : void loadItems() }} className="filter-grid"><label className="filter-full">Incident number<input value={filters.number} onChange={(event) => setFilters({ ...filters, number: event.target.value })} placeholder="INC-000123" /></label><label>Status<select value={filters.status} onChange={(event) => setFilters({ ...filters, status: event.target.value })}><option value="">All statuses</option><option value="open">Open</option><option value="in_progress">In progress</option><option value="completed">Completed</option></select></label><label>Department<select value={filters.department} onChange={(event) => setFilters({ ...filters, department: event.target.value })}><option value="">All departments</option>{departments.map((department) => <option key={department.code} value={department.code}>{department.name}</option>)}</select></label><label>From date<input type="date" value={filters.from} onChange={(event) => setFilters({ ...filters, from: event.target.value })} /></label><label>Through date<input type="date" value={filters.through} onChange={(event) => setFilters({ ...filters, through: event.target.value })} /></label><button className="button button-secondary filter-full" type="submit" disabled={loading}>{loading ? 'Searching…' : 'Search incidents'} <span aria-hidden="true">⌕</span></button></form></div>
            <div className="surface list-card"><div className="card-heading compact"><h2>Results</h2><span className="card-meta">NEWEST FIRST</span></div>{items.length === 0 ? <EmptyState title="No incidents found" detail="Try adjusting the filters or create the first record." /> : <div className="incident-rows">{items.map((item) => <button key={item.id} className={`incident-row ${selected?.id === item.id ? 'is-active' : ''}`} type="button" onClick={() => void openIncident(item.incident_number)}><span className="incident-row-top"><strong>{item.headline}</strong><StatusBadge status={item.status} /></span><span className="incident-row-bottom"><code>{item.incident_number}</code><span>{item.department_codes.join(' · ')}</span><time>{formatDate(item.created_at)}</time></span></button>)}</div>}{cursor && <button className="button button-ghost load-more" type="button" onClick={() => void loadItems(cursor)} disabled={loading}>Load more incidents ↓</button>}</div>
          </section>
          <section className="incident-detail-column">
            {!selected ? <div className="surface detail-placeholder"><span className="detail-orbit" aria-hidden="true">◇</span><h2>Select an incident</h2><p>Choose a result to see ownership, audit history, and next actions.</p></div> : <>
              <div className="surface detail-card"><div className="detail-top"><span className="eyebrow">INCIDENT / {selected.incident_number}</span><StatusBadge status={selected.status} /></div><h2>{selected.headline}</h2><p className="detail-description">{selected.details}</p><div className="tag-row">{selected.department_codes.map((code) => <span className="department-tag" key={code}>{code}</span>)}</div><div className="detail-facts"><div><small>OWNER</small><strong>{users.find((user) => user.id === selected.owner_user_id)?.display_name || selected.owner_user_id || 'Pending'}</strong></div><div><small>TEAM</small><strong>{selected.team_user_ids.length ? selected.team_user_ids.map((id) => users.find((user) => user.id === id)?.display_name || id).join(', ') : 'Not assigned'}</strong></div><div><small>CREATED</small><strong>{formatDate(selected.created_at)}</strong></div><div><small>VERSION</small><strong>v{selected.version}</strong></div></div>{selected.rca && <div className="rca-summary"><span className="eyebrow">ROOT CAUSE ANALYSIS</span><p>{selected.rca.narrative}</p><small>Completed {formatDate(selected.completed_at)} · {selected.supporters.length} supporter{selected.supporters.length === 1 ? '' : 's'}</small></div>}</div>
              {selected.status !== 'completed' && <div className="surface action-card"><div className="card-heading compact"><h2>Next action</h2><span className="card-meta">VERSION {selected.version}</span></div><div className="action-tabs">{selected.status === 'open' ? <><button className={action === 'claim' ? 'active' : ''} type="button" onClick={() => setAction('claim')}>Claim</button><button className={action === 'update' ? 'active' : ''} type="button" onClick={() => setAction('update')}>Update</button></> : <><button className={action === 'update' ? 'active' : ''} type="button" onClick={() => setAction('update')}>Update</button><button className={action === 'close' ? 'active' : ''} type="button" onClick={() => setAction('close')}>Close with RCA</button></>}</div>
                {action === 'claim' ? <form className="stack-form" onSubmit={claim}><p className="form-intro">Claim this incident as <strong>{me.display_name}</strong> and include at least one active team member.</p><div className="field-group"><span className="field-label">Response team</span><div className="check-list">{users.map((user) => <label key={user.id}><input type="checkbox" checked={editTeam.includes(user.id)} onChange={() => setEditTeam(editTeam.includes(user.id) ? editTeam.filter((id) => id !== user.id) : [...editTeam, user.id])} />{user.display_name}</label>)}</div></div><button className="button button-primary" type="submit" disabled={busy || !editTeam.includes(me.id)}>{busy ? 'Claiming…' : 'Claim incident'} ↗</button></form> : action === 'update' ? <form className="stack-form" onSubmit={update}><label>Headline<input value={editHeadline} onChange={(event) => setEditHeadline(event.target.value)} required /></label><label>Details<textarea value={editDetails} onChange={(event) => setEditDetails(event.target.value)} rows={4} required /></label><div className="field-group"><span className="field-label">Departments</span><DepartmentPicker departments={departments} selected={editDepartments} onChange={setEditDepartments} /></div>{selected.status === 'in_progress' && <><label>Owner<select value={editOwner} onChange={(event) => setEditOwner(event.target.value)}>{users.map((user) => <option value={user.id} key={user.id}>{user.display_name}</option>)}</select></label><div className="field-group"><span className="field-label">Team</span><div className="check-list">{users.map((user) => <label key={user.id}><input type="checkbox" checked={editTeam.includes(user.id)} onChange={() => setEditTeam(editTeam.includes(user.id) ? editTeam.filter((id) => id !== user.id) : [...editTeam, user.id])} />{user.display_name}</label>)}</div></div></>}<label>Reason for change <span className="required-mark">*</span><textarea value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Explain what changed and why" rows={3} required /></label><button className="button button-primary" type="submit" disabled={busy || !reason.trim()}>{busy ? 'Saving…' : 'Save update'} ↗</button></form> : <form className="stack-form" onSubmit={close}><label>Detailed RCA narrative<textarea value={narrative} onChange={(event) => setNarrative(event.target.value)} placeholder="Describe the root cause, impact, and resolution" rows={6} required /></label><div className="field-group"><div className="field-title-line"><span className="field-label">Supporters</span><button className="text-button" type="button" onClick={() => setSupporters([...supporters, newSupporter()])}>+ Add supporter</button></div>{supporters.map((person, index) => <div className="supporter-card" key={index}><div className="supporter-card-header"><strong>Supporter {index + 1}</strong><button type="button" className="text-button danger" onClick={() => setSupporters(supporters.filter((_, position) => position !== index))}>Remove</button></div><label>Type<select value={person.type} onChange={(event) => patchSupporter(index, { type: event.target.value as SupporterDraft['type'], user_id: '', external_name: '' })}><option value="internal">Team member</option><option value="external">External person</option></select></label>{person.type === 'internal' ? <label>Team member<select value={person.user_id} onChange={(event) => patchSupporter(index, { user_id: event.target.value })} required><option value="">Select a person</option>{users.map((user) => <option key={user.id} value={user.id}>{user.display_name}</option>)}</select></label> : <><label>Name<input value={person.external_name} onChange={(event) => patchSupporter(index, { external_name: event.target.value })} required /></label><label>Organization<input value={person.organization} onChange={(event) => patchSupporter(index, { organization: event.target.value })} /></label></>}<label>Contribution<input value={person.contribution} onChange={(event) => patchSupporter(index, { contribution: event.target.value })} placeholder="What did they help with?" /></label></div>)}</div><button className="button button-primary" type="submit" disabled={busy || !narrative.trim() || supporters.length === 0}>{busy ? 'Closing…' : 'Submit RCA & close'} ↗</button></form>}
              </div>}
              <div className="surface timeline-card"><div className="card-heading compact"><h2>Audit timeline</h2><span className="card-meta">{events.length} EVENTS</span></div><div className="timeline">{events.map((event) => <div className="timeline-item" key={event.id}><span className="timeline-marker" /><div><strong>{event.event_type.replaceAll('_', ' ')}</strong><p>{event.reason || `By ${event.actor_user_id}`}</p><small>{formatDate(event.occurred_at)}</small></div></div>)}</div></div>
            </>}
          </section>
        </div>
      )}
    </div>
  )
}
