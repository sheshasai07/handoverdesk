import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import type { ApiClient, ChatResponse } from '../../api/client'
import { Notice } from '../../components/Shared'

type Entry = { role: 'user' | 'assistant'; text: string; result?: ChatResponse; error?: boolean }

const suggestions = [
  'Show my recent incident work',
  'Find architecture docs for Backend',
  'Which incidents are still open?',
]

export function ChatPanel({
  client,
  onOpenIncident,
  onOpenDocument,
}: {
  client: ApiClient
  onOpenIncident: (number: string) => void
  onOpenDocument: (id: number) => void
}) {
  const [entries, setEntries] = useState<Entry[]>([])
  const [draft, setDraft] = useState('')
  const [allowActions, setAllowActions] = useState(false)
  const [busy, setBusy] = useState(false)
  const end = useRef<HTMLDivElement>(null)

  async function send(text: string) {
    const message = text.trim()
    if (!message || busy) return
    setEntries((current) => [...current, { role: 'user', text: message }])
    setDraft('')
    setBusy(true)
    const authorized = allowActions
    setAllowActions(false)
    try {
      const result = await client.chat(message, authorized)
      setEntries((current) => [...current, { role: 'assistant', text: result.answer, result }])
    } catch (cause) {
      setEntries((current) => [...current, { role: 'assistant', text: cause instanceof Error ? cause.message : 'The request failed.', error: true }])
    } finally {
      setBusy(false)
      window.setTimeout(() => end.current?.scrollIntoView({ behavior: 'smooth' }), 40)
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    void send(draft)
  }

  return (
    <div className="chat-page page-enter">
      <div className="page-heading chat-heading">
        <div><span className="eyebrow">SUPERVISOR / ASSISTANT</span><h1>Ask the workspace</h1><p>Explore your incidents and knowledge in plain language.</p></div>
        <div className="assistant-availability"><span className="live-dot" /> 8-agent crew ready</div>
      </div>
      <div className="chat-shell surface">
        <div className="chat-feed" aria-live="polite">
          {entries.length === 0 ? (
            <div className="chat-welcome">
              <div className="chat-orbit" aria-hidden="true"><span>✦</span></div>
              <h2>What would you like to know?</h2>
              <p>Find a handover, understand a trend, or locate the right technical note.</p>
              <div className="suggestion-row">
                {suggestions.map((suggestion) => <button key={suggestion} type="button" onClick={() => void send(suggestion)}>{suggestion}<span aria-hidden="true">↗</span></button>)}
              </div>
            </div>
          ) : entries.map((entry, index) => (
            <div className={`chat-message chat-message-${entry.role}`} key={`${index}-${entry.role}`}>
              <div className="message-avatar" aria-hidden="true">{entry.role === 'assistant' ? '✦' : 'You'}</div>
              <div className="message-body">
                <span className="message-author">{entry.role === 'assistant' ? 'HandOverDesk' : 'You'}</span>
                {entry.error ? <Notice message={entry.text} /> : <p>{entry.text}</p>}
                {entry.result && (
                  <>
                    {entry.result.actions.length > 0 && <div className="chat-receipts"><small>COMMITTED ACTIONS</small>{entry.result.actions.map((action, actionIndex) => <span className="receipt" key={actionIndex}>✓ {action.tool.replaceAll('_', ' ')} {action.incident_number || (action.document_id ? `DOC-${action.document_id}` : '')}</span>)}</div>}
                    {entry.result.references.length > 0 && <div className="chat-references"><small>REFERENCES</small>{entry.result.references.map((reference, referenceIndex) => reference.incident_number
                      ? <button key={referenceIndex} type="button" onClick={() => onOpenIncident(reference.incident_number!)}>{reference.incident_number} ↗</button>
                      : reference.document_id ? <button key={referenceIndex} type="button" onClick={() => onOpenDocument(reference.document_id!)}>DOC-{reference.document_id} ↗</button> : null)}</div>}
                    {entry.result.needs_input.length > 0 && <div className="missing-fields"><strong>More information needed</strong><span>{entry.result.needs_input.join(' · ')}</span></div>}
                  </>
                )}
              </div>
            </div>
          ))}
          {busy && <div className="chat-message chat-message-assistant"><div className="message-avatar">✦</div><div className="typing-dots" aria-label="Assistant is working"><i /><i /><i /></div></div>}
          <div ref={end} />
        </div>
        <div className="chat-composer">
          <form onSubmit={submit}>
            <label className="sr-only" htmlFor="chat-input">Message the assistant</label>
            <textarea id="chat-input" placeholder="Ask about incidents, teammates, or knowledge…" value={draft} onChange={(event) => setDraft(event.target.value)} rows={2} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void send(draft) } }} />
            <div className="composer-footer"><label className="action-toggle"><input type="checkbox" checked={allowActions} onChange={(event) => setAllowActions(event.target.checked)} /> Allow requested changes</label><button className="button button-primary" type="submit" disabled={busy || !draft.trim()}>Send <span aria-hidden="true">↑</span></button></div>
          </form>
          <span className="composer-note">Actions are off by default. Review any committed action shown in the response.</span>
        </div>
      </div>
    </div>
  )
}
