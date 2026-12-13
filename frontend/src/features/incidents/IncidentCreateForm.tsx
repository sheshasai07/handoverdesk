import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import type { Department, IncidentCreateInput } from '../../api/client'
import { Notice } from '../../components/Shared'

export function IncidentCreateForm({ departments, busy, onSubmit, requestId }: {
  departments: Department[]; busy: boolean; onSubmit: (data: IncidentCreateInput) => void | Promise<void>; requestId?: string
}) {
  const [headline, setHeadline] = useState('')
  const [details, setDetails] = useState('')
  const [selected, setSelected] = useState<string[]>([])
  const [custom, setCustom] = useState<string[]>([])
  const [customName, setCustomName] = useState('')
  const [addingCustom, setAddingCustom] = useState(false)
  const [priority, setPriority] = useState('')
  const [error, setError] = useState('')
  const [submissionId] = useState(() => requestId || crypto.randomUUID())
  const submitting = useRef(false)
  const disabled = busy

  function addCustom() {
    const name = customName.trim()
    if (name && !custom.some((item) => item.toLowerCase() === name.toLowerCase())) setCustom([...custom, name])
    setCustomName('')
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (disabled || submitting.current) return
    const names = [...new Set([...custom, ...(customName.trim() ? [customName.trim()] : [])])]
    if (!selected.length && !names.length) { setError('Choose at least one responsible department.'); return }
    if (!priority) { setError('Choose a priority.'); return }
    if (!headline.trim() || !details.trim()) { setError('Enter both the incident description and detailed description.'); return }
    if (names.length > 10) { setError('Add at most 10 custom departments.'); return }
    setError(''); submitting.current = true
    try { await onSubmit({ headline: headline.trim(), details: details.trim(), department_codes: selected, custom_departments: names, priority: Number(priority) as 1 | 2 | 3, request_id: submissionId }) }
    finally { submitting.current = false }
  }

  return (
    <form className="stack-form incident-create-form" onSubmit={(event) => void submit(event)}>
      <h3>New incident</h3>
      <label>Departments responsible<select value="" disabled={disabled} onChange={(event) => { const value = event.target.value; if (value === '__custom__') setAddingCustom(true); else if (value && !selected.includes(value)) setSelected([...selected, value]) }}><option value="">Select a department to add</option>{departments.map((department) => <option key={department.code} value={department.code}>{department.name}</option>)}<option value="__custom__">Custom department…</option></select></label>
      <small>Add one or more departments.</small>
      <div className="incident-department-tags">{selected.map((code) => <button className="department-tag" type="button" disabled={disabled} key={code} onClick={() => setSelected(selected.filter((item) => item !== code))}>{departments.find((item) => item.code === code)?.name || code} ×</button>)}{custom.map((name) => <button className="department-tag" type="button" disabled={disabled} key={name} onClick={() => setCustom(custom.filter((item) => item !== name))}>{name} ×</button>)}</div>
      {addingCustom && <div className="custom-department-input"><label>Custom department name<input value={customName} disabled={disabled} maxLength={80} onChange={(event) => setCustomName(event.target.value)} placeholder="For example, Customer Success" /></label><button type="button" className="button button-secondary" disabled={disabled || !customName.trim() || custom.length >= 10} onClick={addCustom}>Add</button></div>}
      <label>Incident description<textarea value={headline} disabled={disabled} onChange={(event) => setHeadline(event.target.value)} rows={2} maxLength={300} placeholder="Briefly describe the incident" required /></label>
      <label>Detailed issue description<textarea value={details} disabled={disabled} onChange={(event) => setDetails(event.target.value)} rows={5} maxLength={30000} placeholder="What happened, what is affected, and any supporting details" required /></label>
      <label>Priority<select value={priority} disabled={disabled} onChange={(event) => setPriority(event.target.value)} required><option value="">Select priority</option><option value="1">1 — High criticality</option><option value="2">2 — Medium criticality</option><option value="3">3 — Low criticality</option></select></label>
      {error && <Notice message={error} />}
      <button type="submit" className="button button-primary" disabled={disabled}>{busy ? 'Creating incident…' : 'Submit incident'}</button>
      <small>Submitting creates an open incident under your signed-in username.</small>
    </form>
  )
}
