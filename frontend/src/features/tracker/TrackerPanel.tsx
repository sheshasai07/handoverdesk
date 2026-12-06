import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import type { ApiClient, Bucket, Department, PersonActivity, Summary, User } from '../../api/client'
import { EmptyState, Notice } from '../../components/Shared'

function monthOffset(base: Date, offset: number) {
  return new Date(Date.UTC(base.getUTCFullYear(), base.getUTCMonth() + offset, 1)).toISOString().slice(0, 7)
}
function monthStart(month: string) { return `${month}-01T00:00:00.000Z` }
function nextMonth(month: string) { return monthOffset(new Date(`${month}-01T00:00:00Z`), 1) + '-01T00:00:00.000Z' }
function monthLabel(value: string) {
  const date = new Date(`${value}-01T00:00:00Z`)
  return new Intl.DateTimeFormat(undefined, { month: 'short', year: 'numeric', timeZone: 'UTC' }).format(date)
}

const today = new Date()
const currentMonth = monthOffset(today, 0)

export function TrackerPanel({ client, me, departments, users }: { client: ApiClient; me: User; departments: Department[]; users: User[] }) {
  const [fromMonth, setFromMonth] = useState(monthOffset(today, -5))
  const [throughMonth, setThroughMonth] = useState(currentMonth)
  const [department, setDepartment] = useState('')
  const [person, setPerson] = useState(me.id)
  const [summary, setSummary] = useState<Summary | null>(null)
  const [history, setHistory] = useState<Bucket[]>([])
  const [activity, setActivity] = useState<PersonActivity | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function load(from = fromMonth, through = throughMonth, dept = department, userId = person) {
    if (from > through) { setError('The start month must be before the end month.'); return }
    setLoading(true)
    setError('')
    const start = monthStart(from)
    const end = nextMonth(through)
    try {
      if (me.role === 'admin') {
        const [nextSummary, nextHistory, nextActivity] = await Promise.all([
          client.summary(start, end, dept || undefined),
          client.timeseries(start, end, 'month', dept || undefined),
          client.personActivity(userId, start, end),
        ])
        setSummary(nextSummary)
        setHistory(nextHistory)
        setActivity(nextActivity)
      } else {
        setSummary(null)
        setHistory([])
        setActivity(await client.personActivity(me.id, start, end))
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load tracker data.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    const start = monthStart(monthOffset(today, -5))
    const end = nextMonth(currentMonth)
    const requests = me.role === 'admin'
      ? Promise.all([client.summary(start, end), client.timeseries(start, end, 'month'), client.personActivity(me.id, start, end)])
      : Promise.all([Promise.resolve(null), Promise.resolve([] as Bucket[]), client.personActivity(me.id, start, end)])
    requests.then(([nextSummary, nextHistory, nextActivity]) => {
      if (!active) return
      setSummary(nextSummary)
      setHistory(nextHistory)
      setActivity(nextActivity)
    }).catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load tracker data.') })
    return () => { active = false }
  }, [client, me.id, me.role])

  const chartMax = Math.max(1, ...history.flatMap((bucket) => [bucket.created, bucket.completed]))

  return (
    <div className="page-enter">
      <div className="page-heading"><div><span className="eyebrow">INSIGHTS / TRACKER</span><h1>Tracker dashboard</h1><p>See what arrived, what was resolved, and where your team helped.</p></div><div className="insight-period"><span className="live-dot" /> UTC REPORTING</div></div>
      {error && <Notice message={error} />}
      <div className="surface tracker-filter"><form onSubmit={(event: FormEvent) => { event.preventDefault(); void load() }}><label>From month<input type="month" value={fromMonth} onChange={(event) => setFromMonth(event.target.value)} required /></label><label>Through month<input type="month" value={throughMonth} onChange={(event) => setThroughMonth(event.target.value)} required /></label>{me.role === 'admin' && <><label>Department<select value={department} onChange={(event) => setDepartment(event.target.value)}><option value="">All departments</option>{departments.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label><label>Person<select value={person} onChange={(event) => setPerson(event.target.value)}>{users.map((user) => <option key={user.id} value={user.id}>{user.display_name}</option>)}</select></label></>}<button className="button button-primary" type="submit" disabled={loading}>{loading ? 'Loading…' : 'Update view'} ↗</button></form></div>
      {me.role !== 'admin' && <Notice kind="info" message="Personal activity is available here. Team-wide reporting is available to admins." />}
      <div className="stats-grid">
        {me.role === 'admin' && <><div className="stat-card stat-card-indigo"><span className="stat-icon">▣</span><small>REPORTED</small><strong>{summary?.created ?? '—'}</strong><span>incidents created</span></div><div className="stat-card stat-card-mint"><span className="stat-icon">✓</span><small>RESOLVED</small><strong>{summary?.completed ?? '—'}</strong><span>incidents completed</span></div><div className="stat-card stat-card-amber"><span className="stat-icon">◎</span><small>IN PROGRESS</small><strong>{summary?.by_status.in_progress ?? '—'}</strong><span>active ownership</span></div></>}
        <div className="stat-card stat-card-person"><span className="stat-icon">✦</span><small>{person === me.id ? 'YOUR CONTRIBUTIONS' : 'PERSON CONTRIBUTIONS'}</small><strong>{activity?.helped ?? '—'}</strong><span>incidents helped</span></div>
      </div>
      <div className="tracker-grid">
        {me.role === 'admin' && <div className="surface chart-card"><div className="card-heading"><div><span className="eyebrow">MONTHLY HISTORY</span><h2>Reported vs resolved</h2></div><div className="chart-legend"><span><i className="legend-created" /> Reported</span><span><i className="legend-completed" /> Resolved</span></div></div>{history.length ? <div className="bar-chart">{history.map((bucket) => <div className="bar-row" key={bucket.bucket}><span className="bar-label">{monthLabel(bucket.bucket)}</span><div className="bar-pair"><div className="bar-track"><div className="bar-fill bar-created" style={{ width: `${Math.max(3, bucket.created / chartMax * 100)}%` }} /><span>{bucket.created}</span></div><div className="bar-track"><div className="bar-fill bar-completed" style={{ width: `${Math.max(3, bucket.completed / chartMax * 100)}%` }} /><span>{bucket.completed}</span></div></div></div>)}</div> : <EmptyState title="No history yet" detail="Incidents in this date range will appear here." />}</div>}
        <div className="surface contribution-card"><div className="card-heading"><div><span className="eyebrow">PEOPLE / ACTIVITY</span><h2>{users.find((user) => user.id === (me.role === 'admin' ? person : me.id))?.display_name || me.display_name}</h2></div><span className="step-pill">{fromMonth} → {throughMonth}</span></div><p className="muted">Distinct incidents in the selected UTC period.</p><div className="contribution-list"><div><span className="contribution-glyph">↗</span><span>Assigned as owner</span><strong>{activity?.assigned ?? '—'}</strong></div><div><span className="contribution-glyph">◇</span><span>Helped on a team</span><strong>{activity?.helped ?? '—'}</strong></div><div><span className="contribution-glyph">✓</span><span>Resolved as owner</span><strong>{activity?.resolved ?? '—'}</strong></div></div><div className="contribution-foot">Team membership counts even when someone else owns the incident.</div></div>
      </div>
    </div>
  )
}
