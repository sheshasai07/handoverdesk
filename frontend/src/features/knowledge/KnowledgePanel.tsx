import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import type { ApiClient, Department, KnowledgeDocument, KnowledgeFilter, User } from '../../api/client'
import { DepartmentPicker, EmptyState, formatDate, Notice } from '../../components/Shared'

type Kind = KnowledgeDocument['kind']
const kindNames: Record<Kind, string> = { technical_doc: 'Technical doc', architecture: 'Architecture', library: 'Library' }

function safeUrl(value: string | null) {
  if (!value) return null
  try {
    const url = new URL(value)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null
  } catch { return null }
}

export function KnowledgePanel({ client, me, departments, focusId }: { client: ApiClient; me: User; departments: Department[]; focusId: number | null }) {
  const [query, setQuery] = useState('')
  const [kind, setKind] = useState('')
  const [module, setModule] = useState('')
  const [department, setDepartment] = useState('')
  const [items, setItems] = useState<KnowledgeDocument[]>([])
  const [cursor, setCursor] = useState<string | null>(null)
  const [selected, setSelected] = useState<KnowledgeDocument | null>(null)
  const [adding, setAdding] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [newKind, setNewKind] = useState<Kind>('technical_doc')
  const [newModule, setNewModule] = useState('')
  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const [sourceUrl, setSourceUrl] = useState('')
  const [versionLabel, setVersionLabel] = useState('')
  const [docDepartments, setDocDepartments] = useState<string[]>([])

  useEffect(() => {
    let active = true
    client.searchKnowledge({ limit: 25 }).then((page) => {
      if (active) { setItems(page.items); setCursor(page.next_cursor) }
    }).catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load knowledge documents.') })
    return () => { active = false }
  }, [client])

  useEffect(() => {
    if (!focusId) return
    void openDocument(focusId)
    // Chat references select a document when the Knowledge tab opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusId])

  function filters(): KnowledgeFilter {
    return { query: query.trim() || undefined, kind: kind || undefined, module: module.trim() || undefined, department_code: department || undefined, limit: 25 }
  }

  async function search(nextCursor?: string) {
    setBusy(true)
    setError('')
    try {
      const page = await client.searchKnowledge({ ...filters(), cursor: nextCursor })
      setItems((current) => nextCursor ? [...current, ...page.items] : page.items)
      setCursor(page.next_cursor)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Search failed.')
    } finally {
      setBusy(false)
    }
  }

  async function openDocument(id: number) {
    setError('')
    try { setSelected(await client.getKnowledgeDocument(id)); setAdding(false) }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Document unavailable.') }
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    if (!docDepartments.length) { setError('Choose at least one department.'); return }
    setBusy(true)
    setError('')
    setSuccess('')
    try {
      const document = await client.addKnowledge({ kind: newKind, module: newModule.trim(), title: title.trim(), body: body.trim(), department_codes: docDepartments, source_url: sourceUrl.trim() || undefined, version_label: versionLabel.trim() || undefined })
      setSelected(document)
      setAdding(false)
      setSuccess('Document added to the knowledge base and indexed for search.')
      setTitle(''); setBody(''); setSourceUrl(''); setVersionLabel(''); setNewModule(''); setDocDepartments([])
      void search()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not add document.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page-enter">
      <div className="page-heading"><div><span className="eyebrow">ENGINEERING / KNOWLEDGE</span><h1>Knowledge base</h1><p>Find the documentation behind a decision, fix, or module.</p></div>{me.role === 'admin' && <button className="button button-primary" type="button" onClick={() => { setAdding(!adding); setError(''); setSuccess('') }}>{adding ? '← Back to library' : '+ Add document'}</button>}</div>
      {error && <Notice message={error} />}
      {success && <Notice message={success} kind="success" />}
      {adding ? <div className="form-page-grid"><div className="surface form-card"><div className="card-heading"><div><span className="eyebrow">KNOWLEDGE / NEW</span><h2>Add a document</h2></div><span className="step-pill">ADMIN ACCESS</span></div><form className="stack-form" onSubmit={(event) => void save(event)}><div className="two-fields"><label>Kind<select value={newKind} onChange={(event) => setNewKind(event.target.value as Kind)}>{Object.entries(kindNames).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label><label>Module<input value={newModule} onChange={(event) => setNewModule(event.target.value)} placeholder="e.g. Authentication" required /></label></div><label>Title<input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Clear, searchable title" required /></label><label>Body<textarea value={body} onChange={(event) => setBody(event.target.value)} rows={10} placeholder="Technical context, steps, decisions, and references" required /></label><div className="two-fields"><label>Source URL <small>(optional)</small><input type="url" value={sourceUrl} onChange={(event) => setSourceUrl(event.target.value)} placeholder="https://…" /></label><label>Version <small>(optional)</small><input value={versionLabel} onChange={(event) => setVersionLabel(event.target.value)} placeholder="v1.0" /></label></div><div className="field-group"><span className="field-label">Departments</span><DepartmentPicker departments={departments} selected={docDepartments} onChange={setDocDepartments} /></div><button className="button button-primary" type="submit" disabled={busy}>{busy ? 'Adding…' : 'Add to knowledge base'} ↗</button></form></div><div className="side-note surface"><span className="note-icon">◇</span><h3>Make it discoverable</h3><p>Titles, modules, and body text are indexed for full-text search. Choose departments to help teammates filter the catalog.</p><div className="note-line" /><small>Only administrators can add or edit knowledge documents.</small></div></div> : <div className="knowledge-layout"><section className="knowledge-list-column"><div className="surface filter-card"><div className="card-heading compact"><h2>Search library</h2><span className="count-pill">FTS5</span></div><form className="filter-grid" onSubmit={(event) => { event.preventDefault(); void search() }}><label className="filter-full">Search terms<input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search titles, modules, and body" /></label><label>Kind<select value={kind} onChange={(event) => setKind(event.target.value)}><option value="">All kinds</option>{Object.entries(kindNames).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label><label>Department<select value={department} onChange={(event) => setDepartment(event.target.value)}><option value="">All departments</option>{departments.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label><label className="filter-full">Module<input value={module} onChange={(event) => setModule(event.target.value)} placeholder="Exact module name" /></label><button className="button button-secondary filter-full" type="submit" disabled={busy}>{busy ? 'Searching…' : 'Search documents'} <span aria-hidden="true">⌕</span></button></form></div><div className="surface list-card"><div className="card-heading compact"><h2>Documents</h2><span className="card-meta">{items.length} SHOWN</span></div>{items.length ? <div className="knowledge-rows">{items.map((document) => <button className={`knowledge-row ${selected?.id === document.id ? 'is-active' : ''}`} key={document.id} type="button" onClick={() => void openDocument(document.id)}><span className="doc-kind">{kindNames[document.kind]}</span><strong>{document.title}</strong><p>{document.body.slice(0, 120)}{document.body.length > 120 ? '…' : ''}</p><span className="knowledge-row-foot">{document.module} <i>·</i> {document.department_codes.join(', ')}</span></button>)}</div> : <EmptyState title="No documents found" detail="Try a broader search or a different department." />}{cursor && <button className="button button-ghost load-more" type="button" onClick={() => void search(cursor)} disabled={busy}>Load more documents ↓</button>}</div></section><section className="knowledge-detail-column">{selected ? <div className="surface document-card"><div className="document-banner"><span className="doc-kind">{kindNames[selected.kind]}</span><span>DOC-{selected.id.toString().padStart(4, '0')}</span></div><h2>{selected.title}</h2><div className="document-meta"><span>{selected.module}</span><span>Updated {formatDate(selected.updated_at)}</span>{selected.version_label && <span>{selected.version_label}</span>}</div><div className="tag-row">{selected.department_codes.map((code) => <span className="department-tag" key={code}>{code}</span>)}</div><div className="document-body">{selected.body}</div>{safeUrl(selected.source_url) && <a className="source-link" href={safeUrl(selected.source_url)!} target="_blank" rel="noopener noreferrer">Open source document ↗</a>}</div> : <div className="surface detail-placeholder"><span className="detail-orbit" aria-hidden="true">◇</span><h2>Open a document</h2><p>Search the catalog and select a result to read the full text.</p></div>}</section></div>}
    </div>
  )
}
