import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import type { Department, KnowledgeUploadInput, User } from '../../api/client'
import { DepartmentPicker, Notice } from '../../components/Shared'

export function KnowledgeUploadForm({ me, departments, busy, onSubmit, onCancel }: {
  me: User; departments: Department[]; busy: boolean; onSubmit: (data: KnowledgeUploadInput) => Promise<void>; onCancel: () => void
}) {
  const [name, setName] = useState('')
  const [author, setAuthor] = useState('')
  const [selected, setSelected] = useState<string[]>([])
  const [file, setFile] = useState<File | null>(null)
  const [error, setError] = useState('')
  const submitting = useRef(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (busy || submitting.current) return
    if (!name.trim() || !author.trim() || !selected.length || !file) { setError('Enter the KB name, author, department, and a document.'); return }
    if (!file.size || file.size > 5 * 1024 * 1024) { setError('Choose a nonempty document no larger than 5 MB.'); return }
    if (!/\.(pdf|docx|txt|md|csv|json|log)$/i.test(file.name)) { setError('Choose PDF, DOCX, or a supported text document.'); return }
    submitting.current = true; setError('')
    try {
      const bytes = new Uint8Array(await file.arrayBuffer())
      let binary = ''
      for (let start = 0; start < bytes.length; start += 32768) binary += String.fromCharCode(...bytes.subarray(start, start + 32768))
      await onSubmit({ kb_name: name.trim(), written_by: author.trim(), department_codes: selected, filename: file.name, data: btoa(binary) })
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not read the document.') }
    finally { submitting.current = false }
  }

  return <section className="surface form-card"><div className="card-heading"><h2>Upload knowledge base</h2><span className="step-pill">ADMIN</span></div><form className="stack-form" onSubmit={(event) => void submit(event)}>
    <label>Knowledge base name<input value={name} onChange={(event) => setName(event.target.value)} maxLength={300} required disabled={busy} /></label>
    <label>Document<input type="file" accept=".pdf,.docx,.txt,.md,.csv,.json,.log" onChange={(event) => setFile(event.target.files?.[0] || null)} required disabled={busy} /><small>PDF, DOCX, TXT, MD, CSV, JSON, LOG · up to 5 MB. Original files are stored and previewed directly.</small></label>
    <div className="field-group"><span className="field-label">Department</span><fieldset className="module-fields" disabled={busy}><DepartmentPicker departments={departments} selected={selected} onChange={setSelected} /></fieldset></div>
    <label>Written by<input value={author} onChange={(event) => setAuthor(event.target.value)} maxLength={200} required disabled={busy} placeholder="Document author's name" /></label>
    <label>Submitted by<input value={`${me.display_name} (${me.id})`} readOnly /></label>
    <label>Submission date and time<input value="Recorded automatically when uploaded" readOnly /></label>
    {error && <Notice message={error} />}
    <div className="module-button-row"><button className="button button-primary" type="submit" disabled={busy}>{busy ? 'Uploading document…' : 'Upload knowledge base'}</button><button className="button button-ghost" type="button" disabled={busy} onClick={onCancel}>Cancel</button></div>
  </form></section>
}
