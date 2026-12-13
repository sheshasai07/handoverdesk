import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from '../../api/client'
import type { ApiClient, ChatAttachment, ChatEvent } from '../../api/client'
import { Notice } from '../../components/Shared'
import { historyFor, loadTurns, saveTurns } from './session'
import type { Turn } from './session'

const accept = '.png,.jpg,.jpeg,.webp,.gif,.wav,.mp3,.pdf,.txt,.md,.csv,.json,.log'
async function attachment(file: File): Promise<ChatAttachment> {
  const extension = file.name.split('.').pop()?.toLowerCase() || ''
  const kind = ['png','jpg','jpeg','webp','gif'].includes(extension) ? 'image' : ['wav','mp3'].includes(extension) ? 'audio' : 'file'
  if (!accept.split(',').includes(`.${extension}`)) throw new Error('Choose an image, WAV/MP3 audio, PDF, or text file. Video is not supported.')
  if (!file.size || file.size > 5 * 1024 * 1024) throw new Error('Each attachment must be nonempty and at most 5 MB.')
  const data = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1])
    reader.onerror = () => reject(new Error('Could not read the attachment.'))
    reader.readAsDataURL(file)
  })
  return { kind, filename: file.name, data }
}

export function ChatPanel({ client, owner, onIncident, onDocument, onChanged, onUnauthorized }: {
  client: ApiClient; owner: string; onIncident: (number: string) => void; onDocument: (id: number) => void; onChanged: () => void; onUnauthorized: () => void
}) {
  const [turns, setTurns] = useState<Turn[]>(() => loadTurns(owner))
  const [message, setMessage] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [allowChanges, setAllowChanges] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [trace, setTrace] = useState<ChatEvent[]>([])
  const [draft, setDraft] = useState('')
  const controller = useRef<AbortController | null>(null)
  const mounted = useRef(true)
  const bottom = useRef<HTMLDivElement>(null)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; controller.current?.abort() } }, [])
  useEffect(() => { bottom.current?.scrollIntoView({ block: 'nearest' }) }, [turns, draft])

  async function send(event: FormEvent) {
    event.preventDefault()
    const prompt = message.trim()
    if (!prompt || busy) return
    const abort = new AbortController(); controller.current = abort
    setBusy(true); setError(''); setTrace([]); setDraft('')
    let pending: Turn[] = turns
    let resultReceived = false
    try {
      if (files.length > 4 || files.reduce((sum, file) => sum + file.size, 0) > 10 * 1024 * 1024) throw new Error('Attach up to four files, totaling at most 10 MB.')
      const attachments = await Promise.all(files.map(attachment))
      if (!mounted.current) return
      pending = [...turns, { id: crypto.randomUUID(), role: 'user', content: prompt, attachments: files.map((file) => file.name) }]
      setTurns(pending); setMessage(''); setFiles([])
      await client.streamChat({ message: prompt, history: historyFor(turns), attachments, allow_mutations: allowChanges }, (update) => {
        if (!mounted.current || abort.signal.aborted) return
        if (update.type === 'trace') setTrace((current) => [...current.slice(-199), update])
        if (update.type === 'answer_start') setDraft('')
        if (update.type === 'delta') setDraft((current) => current + (update.text || ''))
        if (update.type === 'result' && update.result) {
          resultReceived = true
          const completed: Turn[] = [...pending, { id: crypto.randomUUID(), role: 'assistant', content: update.result.answer, result: update.result }]
          setTurns(completed); saveTurns(owner, completed); setDraft('')
          if (update.result.actions.length) { setAllowChanges(false); onChanged() }
        }
      }, abort.signal)
    } catch (cause) {
      if (!mounted.current) return
      if (cause instanceof ApiError && cause.status === 401) { onUnauthorized(); return }
      const notice = abort.signal.aborted ? 'Stopped. A change already committed by a tool may still be saved; check the relevant section before retrying.' : cause instanceof Error ? cause.message : 'Could not complete the request.'
      setError(notice)
      if (pending !== turns && !resultReceived) {
        const failed: Turn[] = [...pending, { id: crypto.randomUUID(), role: 'assistant', content: notice, failed: true }]
        setTurns(failed); saveTurns(owner, failed)
      }
    } finally { if (mounted.current) { setBusy(false); setDraft(''); controller.current = null } }
  }

  function reset() { if (busy) return; setTurns([]); setTrace([]); setError(''); setDraft(''); saveTurns(owner, []) }
  return <div className="page-enter">
    <div className="page-heading"><div><span className="eyebrow">SUPERVISOR & SPECIALISTS</span><h1>Team assistant</h1><p>Talk through incidents, work tracking, RCA, and related knowledge.</p></div><button type="button" className="button button-secondary" disabled={busy} onClick={reset}>New conversation</button></div>
    <div className="chat-layout">
      <section className="chat-conversation" aria-label="Conversation">
        <div className="chat-messages" aria-live="polite">
          {!turns.length && <div className="chat-welcome"><h2>How can I help your team?</h2><p>Create an incident, find ongoing work, assign a resolver, or explore an RCA.</p><div className="chat-suggestions">{['Help me create an incident', 'Show open incidents', 'What can you help me with?'].map((prompt) => <button type="button" key={prompt} disabled={busy} onClick={() => setMessage(prompt)}>{prompt}</button>)}</div><small>Conversation history stays in this signed-in browser session.</small></div>}
          {turns.map((turn) => <article key={turn.id} className={`chat-message chat-${turn.role} ${turn.failed ? 'chat-failed' : ''}`}><strong>{turn.role === 'user' ? 'You' : 'Team assistant'}</strong><div className="chat-text">{turn.content}</div>{turn.attachments?.length ? <small>Attachments: {turn.attachments.join(', ')}</small> : null}{turn.result && <>
            {turn.result.needs_input.length > 0 && <p className="chat-followup">To continue: {turn.result.needs_input.join(' · ')}</p>}
            {!!turn.result.references.length && <div className="chat-references">{turn.result.references.map((ref, i) => ref.incident_number ? <button key={i} type="button" onClick={() => onIncident(ref.incident_number!)}>Open {ref.incident_number} ↗</button> : ref.document_id ? <button key={i} type="button" onClick={() => onDocument(ref.document_id!)}>Open document {ref.document_id} ↗</button> : null)}</div>}
          </>}</article>)}
          {busy && <article className="chat-message chat-assistant"><strong>Team assistant</strong><div className="chat-text">{draft || 'Working on your request…'}</div></article>}
          <div ref={bottom} />
        </div>
        {error && <Notice message={error} />}
        <form className="chat-composer" onSubmit={send}>
          <label className="sr-only" htmlFor="chat-message">Your message</label><textarea id="chat-message" value={message} onChange={(event) => setMessage(event.target.value)} maxLength={16000} rows={3} placeholder="Ask about your team's incidents or describe an issue…" disabled={busy} required />
          <div className="chat-composer-options"><label className="chat-file">Attach files<input type="file" multiple accept={accept} disabled={busy} onChange={(event) => { setFiles(Array.from(event.target.files || [])); event.target.value = '' }} /></label><label className="chat-authorize"><input type="checkbox" checked={allowChanges} disabled={busy} onChange={(event) => setAllowChanges(event.target.checked)} />Allow requested changes</label>{busy ? <button type="button" className="button button-secondary" onClick={() => controller.current?.abort()}>Stop</button> : <button type="submit" className="button button-primary" disabled={!message.trim()}>Send ↗</button>}</div>
          {files.length > 0 && <div className="chat-selected-files">{files.map((file, i) => <button type="button" key={i} disabled={busy} onClick={() => setFiles((current) => current.filter((_, index) => index !== i))}>{file.name} ×</button>)}</div>}
          <small>Images, WAV/MP3 audio, PDF, or text files · 5 MB each · 10 MB total</small>
        </form>
      </section>
      <aside className="chat-trace" aria-label="Live agent activity"><div className="chat-trace-heading"><span className={busy ? 'live-dot' : 'system-dot'} /><h2>Live agent activity</h2></div><p>Actual agent responses and tool calls for your latest request.</p>{!trace.length && <div className="chat-trace-empty">Activity appears here when you send a message.</div>}<div className="chat-trace-list">{trace.map((item, i) => <article className="chat-trace-event" key={i}><strong>{item.agent}</strong><small>{item.stage?.replace(/_/g, ' ')}{item.target ? ` → ${item.target}` : ''}</small><p>{item.message || item.status}</p>{(item.input !== undefined || item.output !== undefined) && <details><summary>View {item.input !== undefined ? 'tool input' : 'output'}</summary><pre>{typeof (item.input ?? item.output) === 'string' ? String(item.input ?? item.output) : JSON.stringify(item.input ?? item.output, null, 2)}</pre></details>}</article>)}</div></aside>
    </div>
  </div>
}
