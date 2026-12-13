import { useEffect, useRef, useState } from 'react'
import type { ApiClient, Department, Incident, IncidentCreateInput, IncidentSummary, Page } from '../../api/client'
import { EmptyState, formatDate, Notice, StatusBadge } from '../../components/Shared'
import { IncidentCreateForm } from './IncidentCreateForm'
import { IncidentDetails } from './IncidentDetails'

export function CreationPanel({ client, departments, onCreated }: { client: ApiClient; departments: Department[]; onCreated: () => void }) {
  const [page, setPage] = useState<Page<IncidentSummary>>({ items: [], next_cursor: null })
  const [selected, setSelected] = useState<Incident | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [formKey, setFormKey] = useState(0)
  const [query, setQuery] = useState('')
  const [activeQuery, setActiveQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [opening, setOpening] = useState('')
  const [detailError, setDetailError] = useState('')
  const [detailLoading, setDetailLoading] = useState(false)
  const detailAbort = useRef<AbortController | null>(null)
  const detailPanel = useRef<HTMLElement | null>(null)
  useEffect(() => () => detailAbort.current?.abort(), [])

  useEffect(() => {
    let active = true
    client.searchIncidents({ limit: 25 }, 'creation').then((value) => { if (active) setPage(value) }).catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load your submissions.') }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [client])

  async function create(data: IncidentCreateInput) {
    detailAbort.current?.abort(); setDetailLoading(false); setDetailError(''); setOpening('')
    setBusy(true); setError(''); setSuccess('')
    try {
      const incident = await client.createIncident(data)
      setSelected(incident); setSuccess(`Created ${incident.incident_number}. All saved details are shown on the right.`); setFormKey((value) => value + 1); setQuery(''); setActiveQuery(''); onCreated()
      try { setPage(await client.searchIncidents({ limit: 25 }, 'creation')) }
      catch { setPage((current) => ({ ...current, items: [incident, ...current.items.filter((item) => item.id !== incident.id)] })) }
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not create the incident.') }
    finally { setBusy(false) }
  }

  async function browse(search = '') {
    setLoading(true); setError('')
    try { setPage(await client.searchIncidents({ limit:25, query:search.trim() || undefined }, 'creation')); setActiveQuery(search.trim()) }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load your submissions.') }
    finally { setLoading(false) }
  }

  async function openIncident(number: string) {
    detailAbort.current?.abort()
    const abort = new AbortController(); detailAbort.current = abort
    setOpening(number); setDetailLoading(true); setDetailError(''); setSelected(null); setError(''); setSuccess('')
    if (window.matchMedia('(max-width: 1000px)').matches) detailPanel.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
    try { const incident = await client.getIncident(number, 'creation', abort.signal); if (!abort.signal.aborted) setSelected(incident) }
    catch (cause) { if (!abort.signal.aborted) setDetailError(cause instanceof Error ? cause.message : 'Could not load incident details.') }
    finally { if (!abort.signal.aborted) setDetailLoading(false) }
  }

  async function more() {
    if (!page.next_cursor) return
    setBusy(true)
    try { const next = await client.searchIncidents({ limit: 25, cursor: page.next_cursor, query: activeQuery || undefined }, 'creation'); setPage((current) => ({ items: [...current.items, ...next.items], next_cursor: next.next_cursor })) }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load more submissions.') }
    finally { setBusy(false) }
  }

  return <div className="page-enter"><div className="page-heading"><div><span className="eyebrow">YOUR SUBMISSIONS</span><h1>Incident creation</h1><p>Create a new incident and review your own submissions.</p></div></div>
    {error && <Notice message={error} />}{success && <Notice kind="success" message={success} />}
    <div className="module-grid"><div className="module-stack"><section className="surface form-card"><IncidentCreateForm key={formKey} departments={departments} busy={busy} onSubmit={create} /></section>
      <section className="surface list-card"><div className="card-heading"><h2>Incidents I created</h2><button className="button button-ghost" type="button" disabled={loading} onClick={() => { setQuery(''); void browse() }}>Show all my incidents</button></div><details className="browse-filters"><summary>Search my submissions</summary><form className="stack-form" onSubmit={(event) => { event.preventDefault(); void browse(query) }}><label>Short description<input value={query} onChange={(event) => setQuery(event.target.value)} maxLength={300} /></label><button className="button button-secondary" type="submit" disabled={loading}>Search my incidents</button></form></details>{loading && !page.items.length ? <p className="list-loading" role="status">Loading your submissions…</p> : page.items.length ? <div className="incident-rows">{page.items.map((incident) => <button type="button" className={`incident-row ${opening === incident.incident_number || selected?.id === incident.id ? 'is-active' : ''}`} key={incident.id} disabled={busy} onClick={() => void openIncident(incident.incident_number)}><span className="incident-row-top"><strong>{incident.headline}</strong><StatusBadge status={incident.status} /></span><span className="incident-row-bottom"><code>{incident.incident_number}</code><time>{formatDate(incident.created_at)}</time></span></button>)}</div> : <EmptyState title="No submissions yet" detail="Your created incidents will appear here." />}{page.next_cursor && <button type="button" className="button button-ghost" disabled={busy} onClick={() => void more()}>Load more submissions</button>}</section>
    </div><section className="surface detail-card module-result" ref={detailPanel} aria-busy={detailLoading}>{detailLoading ? <div role="status"><h2>Opening {opening}…</h2><p>Loading incident details.</p></div> : detailError ? <><Notice message={detailError} /><button type="button" className="button button-secondary" onClick={() => void openIncident(opening)}>Retry opening incident</button></> : selected ? <IncidentDetails incident={selected} /> : <EmptyState title="Saved incident details" detail="Submit the form or select one of your created incidents to see all its details here." />}</section></div>
  </div>
}
