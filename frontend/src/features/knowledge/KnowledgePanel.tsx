import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import type { ApiClient, Department, KnowledgeDocument, KnowledgeFilter, KnowledgeUploadInput, User } from '../../api/client'
import { DepartmentPicker, EmptyState, formatDate, Notice } from '../../components/Shared'
import { KnowledgeUploadForm } from './KnowledgeUploadForm'
import { DocumentPreview } from './DocumentPreview'

type Kind = KnowledgeDocument['kind']
const kindNames: Record<Kind, string> = { technical_doc: 'Technical doc', architecture: 'Architecture', library: 'Library' }
const emptyFilters = { query: '', kind: '', module: '', department: '' }
function safeUrl(value: string | null) {
  try { const url = new URL(value || ''); return ['https:', 'http:'].includes(url.protocol) ? url.href : null }
  catch { return null }
}

export function KnowledgePanel({ client, me, departments, focusId }: { client: ApiClient; me: User; departments: Department[]; focusId: number | null }) {
  const [draft, setDraft] = useState(emptyFilters)
  const [active, setActive] = useState<KnowledgeFilter>({ limit: 25 })
  const [items, setItems] = useState<KnowledgeDocument[]>([])
  const [cursor, setCursor] = useState<string | null>(null)
  const [selected, setSelected] = useState<KnowledgeDocument | null>(null)
  const [mode, setMode] = useState<'browse' | 'write' | 'upload'>('browse')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [requestName, setRequestName] = useState('')
  const [newKind, setNewKind] = useState<Kind>('technical_doc')
  const [newModule, setNewModule] = useState('')
  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const [sourceUrl, setSourceUrl] = useState('')
  const [versionLabel, setVersionLabel] = useState('')
  const [docDepartments, setDocDepartments] = useState<string[]>([])

  useEffect(() => {
    let live = true
    setLoading(true)
    client.searchKnowledge({ limit: 25 }).then((page) => { if (live) { setItems(page.items); setCursor(page.next_cursor); if (!focusId) setSelected(page.items[0] || null) } })
      .catch((cause) => { if (live) setError(cause instanceof Error ? cause.message : 'Could not load documents.') })
      .finally(() => { if (live) setLoading(false) })
    return () => { live = false }
  }, [client])

  useEffect(() => {
    if (!focusId) return
    let live = true
    client.getKnowledgeDocument(focusId).then((doc) => { if (live) setSelected(doc) }).catch((cause) => { if (live) setError(cause instanceof Error ? cause.message : 'Document unavailable.') })
    return () => { live = false }
  }, [client, focusId])

  async function load(filters: KnowledgeFilter = active, nextCursor?: string) {
    setLoading(true); setError('')
    try {
      const page = await client.searchKnowledge({ ...filters, cursor: nextCursor })
      setItems((current) => nextCursor ? [...current, ...page.items] : page.items)
      setCursor(page.next_cursor)
      if (!nextCursor) { setActive(filters); setSelected(page.items[0] || null) }
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load documents.') }
    finally { setLoading(false) }
  }

  function showAll() { setDraft(emptyFilters); void load({ limit: 25 }) }
  function search(event: FormEvent) {
    event.preventDefault()
    void load({ query: draft.query.trim() || undefined, kind: draft.kind || undefined, module: draft.module.trim() || undefined, department_code: draft.department || undefined, limit: 25 })
  }
  async function openDocument(id: number) {
    setError('')
    try { setSelected(await client.getKnowledgeDocument(id)) }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Document unavailable.') }
  }
  async function requestDocument(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError('')
    const match = /^DOC-(\d+)$/i.exec(requestName.trim())
    try { setSelected(await client.requestKnowledge(match ? { document_id: Number(match[1]) } : { title: requestName.trim() })); setRequestName('') }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Document not found.') }
    finally { setBusy(false) }
  }
  async function upload(data: KnowledgeUploadInput) {
    setBusy(true); setError(''); setSuccess('')
    try {
      const doc = await client.uploadKnowledge(data)
      setSelected(doc); setMode('browse'); setDraft(emptyFilters); setSuccess(`Uploaded ${doc.kb_name}. The original document is saved and ready to preview.`)
      await load({ limit: 25 }); setSelected(doc)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Upload failed.') }
    finally { setBusy(false) }
  }
  async function save(event: FormEvent) {
    event.preventDefault()
    if (!docDepartments.length) { setError('Choose at least one department.'); return }
    setBusy(true); setError(''); setSuccess('')
    try {
      const doc = await client.addKnowledge({ kind: newKind, module: newModule.trim(), title: title.trim(), body: body.trim(), department_codes: docDepartments, source_url: sourceUrl.trim() || undefined, version_label: versionLabel.trim() || undefined })
      setMode('browse'); setDraft(emptyFilters); setSuccess('Document saved and indexed.'); setTitle(''); setBody(''); setNewModule(''); setDocDepartments([]); setSourceUrl(''); setVersionLabel('')
      await load({ limit: 25 }); setSelected(doc)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not save the document.') }
    finally { setBusy(false) }
  }
  async function download() {
    if (!selected?.attachment) return
    setBusy(true); setError('')
    try {
      const blob = await client.downloadKnowledgeFile(selected.id)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a'); link.href = url; link.download = selected.attachment.filename; document.body.appendChild(link); link.click(); link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not download the document.') }
    finally { setBusy(false) }
  }
  const filtered = Boolean(active.query || active.kind || active.module || active.department_code)

  return <div className="page-enter">
    <div className="page-heading"><div><span className="eyebrow">TEAM DOCUMENTS</span><h1>Knowledge base</h1><p>Browse all documents, or narrow the list with search and filters.</p></div><div className="module-button-row"><button className="button button-secondary" type="button" disabled={busy} onClick={() => setMode(mode === 'write' ? 'browse' : 'write')}>+ Write document</button>{me.role === 'admin' && <button className="button button-primary" type="button" disabled={busy} onClick={() => setMode(mode === 'upload' ? 'browse' : 'upload')}>+ Upload KB</button>}</div></div>
    {error && <Notice message={error} />}{success && <Notice message={success} kind="success" />}
    <div className="knowledge-layout"><section className="knowledge-list-column">
      {mode === 'upload' && me.role === 'admin' && <KnowledgeUploadForm me={me} departments={departments} busy={busy} onSubmit={upload} onCancel={() => setMode('browse')} />}
      {mode === 'write' && <section className="surface form-card"><div className="card-heading"><h2>Write a document</h2></div><form className="stack-form" onSubmit={(event) => void save(event)}><div className="two-fields"><label>Kind<select value={newKind} onChange={(event) => setNewKind(event.target.value as Kind)}>{Object.entries(kindNames).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label><label>Module<input value={newModule} onChange={(event) => setNewModule(event.target.value)} required /></label></div><label>Name<input value={title} onChange={(event) => setTitle(event.target.value)} required /></label><label>Body<textarea value={body} onChange={(event) => setBody(event.target.value)} rows={8} required /></label><div className="two-fields"><label>Source URL<input type="url" value={sourceUrl} onChange={(event) => setSourceUrl(event.target.value)} /></label><label>Version<input value={versionLabel} onChange={(event) => setVersionLabel(event.target.value)} /></label></div><DepartmentPicker departments={departments} selected={docDepartments} onChange={setDocDepartments} /><div className="module-button-row"><button className="button button-primary" disabled={busy} type="submit">Save document</button><button className="button button-ghost" type="button" onClick={() => setMode('browse')}>Cancel</button></div></form></section>}
      <section className="surface filter-card"><div className="card-heading compact"><h2>{filtered ? 'Filtered documents' : 'All documents'}</h2><button className="button button-ghost" type="button" disabled={loading} onClick={showAll}>{filtered ? 'Show all / reset' : 'Refresh all'}</button></div><details className="browse-filters"><summary>Search and filter documents</summary><form className="filter-grid" onSubmit={search}><label className="filter-full">Search words<input value={draft.query} onChange={(event) => setDraft({ ...draft, query: event.target.value })} placeholder="KB name, file name, or written note content" /></label><label>Kind<select value={draft.kind} onChange={(event) => setDraft({ ...draft, kind: event.target.value })}><option value="">All kinds</option>{Object.entries(kindNames).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label><label>Department<select value={draft.department} onChange={(event) => setDraft({ ...draft, department: event.target.value })}><option value="">All departments</option>{departments.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label><label className="filter-full">Module<input value={draft.module} onChange={(event) => setDraft({ ...draft, module: event.target.value })} /></label><button className="button button-secondary filter-full" disabled={loading} type="submit">Search documents</button></form><form className="stack-form document-lookup" onSubmit={(event) => void requestDocument(event)}><label>Open a DOC-ID or exact title<input value={requestName} onChange={(event) => setRequestName(event.target.value)} required maxLength={500} placeholder="DOC-12 or exact title" /></label><button className="button button-ghost" type="submit" disabled={busy}>Open document</button></form></details></section>
      <section className="surface list-card"><div className="card-heading compact"><h2>Documents</h2><span className="card-meta">{loading ? 'LOADING…' : `${items.length} SHOWN`}</span></div>{loading && !items.length ? <p className="list-loading" role="status">Loading documents…</p> : items.length ? <div className="knowledge-rows">{items.map((doc) => <button type="button" key={doc.id} className={`knowledge-row ${selected?.id === doc.id ? 'is-active' : ''}`} onClick={() => void openDocument(doc.id)}><span className="doc-kind">{doc.attachment ? doc.attachment.filename.split('.').pop()?.toUpperCase() : kindNames[doc.kind]}</span><strong>{doc.kb_name || doc.title}</strong>{doc.attachment ? <p>{doc.attachment.filename}</p> : <p>{doc.body.slice(0, 120)}{doc.body.length > 120 ? '…' : ''}</p>}<span className="knowledge-row-foot">{doc.department_codes.join(', ')} · Written by {doc.written_by}</span><small>Submitted {formatDate(doc.submitted_at)}</small></button>)}</div> : <EmptyState title={filtered ? 'No matching documents' : 'No documents uploaded yet'} detail={filtered ? 'Use Show all / reset to browse the catalog.' : 'Admins can upload a KB document, or add a written document.'} />}{cursor && <button className="button button-ghost load-more" type="button" disabled={loading} onClick={() => void load(active, cursor)}>Load more documents</button>}</section>
    </section><section className="knowledge-detail-column">{selected ? <div className="surface document-card"><div className="document-banner"><span className="doc-kind">{kindNames[selected.kind]}</span><span>DOC-{selected.id}</span></div><h2>{selected.kb_name || selected.title}</h2><dl className="incident-facts"><div><dt>Written by</dt><dd>{selected.written_by}</dd></div><div><dt>Submitted by</dt><dd>{selected.submitted_by_name} ({selected.submitted_by})</dd></div><div><dt>Submission date and time</dt><dd>{formatDate(selected.submitted_at)}</dd></div><div><dt>Department</dt><dd>{selected.department_codes.join(', ')}</dd></div>{selected.attachment && <div><dt>Uploaded document</dt><dd>{selected.attachment.filename} · {(selected.attachment.size_bytes / 1024).toFixed(1)} KB</dd></div>}</dl>{selected.attachment && <button className="button button-secondary" type="button" disabled={busy} onClick={() => void download()}>Download original document</button>}<div className="document-meta"><span>{selected.module}</span><span>Updated {formatDate(selected.updated_at)}</span>{selected.version_label && <span>{selected.version_label}</span>}</div><>{selected.attachment ? <DocumentPreview key={selected.id} client={client} documentId={selected.id} attachment={selected.attachment} /> : <div className="document-body">{selected.body}</div>}</>{safeUrl(selected.source_url) && <a className="source-link" href={safeUrl(selected.source_url)!} target="_blank" rel="noopener noreferrer">Open source document ↗</a>}</div> : <div className="surface detail-placeholder"><h2>Select a document</h2><p>Choose a document from the list to see its details.</p></div>}</section></div>
  </div>
}
