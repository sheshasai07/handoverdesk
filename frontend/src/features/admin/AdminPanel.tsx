import { useEffect, useState } from 'react'
import type { AdminTable, AdminTablePage, ApiClient } from '../../api/client'
import { Notice } from '../../components/Shared'

function TableCell({ value }: { value: unknown }) {
  const text = value === null ? '—' : typeof value === 'object' ? JSON.stringify(value) : String(value)
  return text.length > 300 ? <details className="admin-cell-detail"><summary>{text.slice(0, 180)}…</summary><pre>{text}</pre></details> : <>{text}</>
}

export function AdminPanel({ client }: { client: ApiClient }) {
  const [tables, setTables] = useState<AdminTable[]>([])
  const [selected, setSelected] = useState('incidents')
  const [page, setPage] = useState<AdminTablePage | null>(null)
  const [offset, setOffset] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { let active = true; client.adminTables().then((value) => { if (active) setTables(value) }).catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load tables.') }); return () => { active = false } }, [client])
  useEffect(() => {
    let active = true; setBusy(true); setError('')
    client.adminTable(selected, offset).then((value) => { if (active) setPage(value) }).catch((cause) => { if (active) { setPage(null); setError(cause instanceof Error ? cause.message : 'Could not load table.') } }).finally(() => { if (active) setBusy(false) })
    return () => { active = false }
  }, [client, selected, offset, refresh])
  return <div className="page-enter"><div className="page-heading"><div><span className="eyebrow">ADMIN / DATA MONITOR</span><h1>Workspace monitor</h1><p>Inspect incidents, users, departments, RCA records, and audit history.</p></div><button className="button button-secondary" type="button" disabled={busy} onClick={() => setRefresh((value) => value + 1)}>Refresh</button></div>{error && <Notice message={error} />}<section className="surface admin-monitor"><div className="admin-table-toolbar"><label>Application table<select value={selected} onChange={(event) => { setSelected(event.target.value); setOffset(0) }}>{tables.map((table) => <option value={table.name} key={table.name}>{table.label}</option>)}</select></label><span>{busy ? 'Loading…' : `${page?.total ?? 0} records`} · Read-only</span></div><div className="admin-table-scroll" aria-busy={busy}>{busy && !page && <p role="status">Loading table records…</p>}{page && <table><thead><tr>{page.columns.map((column) => <th key={column}>{column.replaceAll('_', ' ')}</th>)}</tr></thead><tbody>{page.items.map((item, index) => <tr key={String(item.id ?? `${offset}-${index}`)}>{page.columns.map((column) => <td key={column}><TableCell value={item[column]} /></td>)}</tr>)}</tbody></table>}{!busy && page?.items.length === 0 && <p>No records in this table.</p>}</div><div className="admin-table-pagination"><button className="button button-ghost" type="button" disabled={busy || offset === 0} onClick={() => setOffset(Math.max(0, offset - 25))}>Previous</button><span>{page && page.total ? `${offset + 1}–${Math.min(offset + 25, page.total)} of ${page.total}` : '0 records'}</span><button className="button button-ghost" type="button" disabled={busy || !page || offset + 25 >= page.total} onClick={() => setOffset(offset + 25)}>Next</button></div></section></div>
}
