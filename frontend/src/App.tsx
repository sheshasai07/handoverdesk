import { useEffect, useMemo, useState } from 'react'
import { ApiClient } from './api/client'
import type { Department, User } from './api/client'
import { BrandMark, initials, Notice } from './components/Shared'
import { LoginScreen } from './components/LoginScreen'
import { ChatPanel } from './features/chat/ChatPanel'
import { IncidentsPanel } from './features/incidents/IncidentsPanel'
import { TrackerPanel } from './features/tracker/TrackerPanel'
import { KnowledgePanel } from './features/knowledge/KnowledgePanel'

type Tab = 'chat' | 'incidents' | 'tracker' | 'knowledge'
type Session = { user: User; token: string | null }

const baseUrl = import.meta.env.VITE_API_BASE_URL || ''
const tokenKey = 'handoverdesk.access_token'

const tabs: Array<{ id: Tab; label: string; glyph: string; description: string }> = [
  { id: 'chat', label: 'Chat', glyph: '✦', description: 'Ask the crew' },
  { id: 'incidents', label: 'Incidents', glyph: '▣', description: 'Track the work' },
  { id: 'tracker', label: 'Tracker', glyph: '◫', description: 'Read the signal' },
  { id: 'knowledge', label: 'Knowledge', glyph: '◇', description: 'Find the answer' },
]

export default function App() {
  const [session, setSession] = useState<Session | null>(null)
  const [checking, setChecking] = useState(true)
  const [tab, setTab] = useState<Tab>('chat')
  const [departments, setDepartments] = useState<Department[]>([])
  const [users, setUsers] = useState<User[]>([])
  const [metaError, setMetaError] = useState('')
  const [focusIncident, setFocusIncident] = useState<string | null>(null)
  const [focusDocument, setFocusDocument] = useState<number | null>(null)

  const client = useMemo(() => new ApiClient(baseUrl, () => session?.token ?? null), [session?.token])

  useEffect(() => {
    const saved = window.sessionStorage.getItem(tokenKey)
    if (!saved) { setChecking(false); return }
    new ApiClient(baseUrl, () => saved).me()
      .then((user) => setSession({ user, token: saved }))
      .catch(() => window.sessionStorage.removeItem(tokenKey))
      .finally(() => setChecking(false))
  }, [])

  useEffect(() => {
    if (!session) return
    Promise.all([client.departments(), client.users()])
      .then(([nextDepartments, nextUsers]) => { setDepartments(nextDepartments); setUsers(nextUsers); setMetaError('') })
      .catch((cause) => setMetaError(cause instanceof Error ? cause.message : 'Could not load workspace data.'))
  }, [client, session])

  function login(user: User, token: string | null) {
    if (token) window.sessionStorage.setItem(tokenKey, token)
    else window.sessionStorage.removeItem(tokenKey)
    setSession({ user, token })
  }

  function logout() {
    window.sessionStorage.removeItem(tokenKey)
    setSession(null)
    setTab('chat')
    setUsers([])
    setDepartments([])
  }

  if (checking) return <div className="boot-screen"><BrandMark large /><span>Opening workspace…</span></div>
  if (!session) return <LoginScreen baseUrl={baseUrl} onLogin={login} />

  return (
    <div className="workspace">
      <aside className="sidebar">
        <div className="sidebar-brand"><BrandMark /><div><strong>HandOverDesk</strong><small>INCIDENT WORKSPACE</small></div></div>
        <div className="sidebar-section-label">WORKSPACE</div>
        <nav className="side-nav" aria-label="Main navigation">
          {tabs.map((item) => <button key={item.id} className={`nav-item ${tab === item.id ? 'active' : ''}`} type="button" onClick={() => setTab(item.id)} aria-current={tab === item.id ? 'page' : undefined}><span className="nav-glyph">{item.glyph}</span><span className="nav-copy"><strong>{item.label}</strong><small>{item.description}</small></span><span className="nav-arrow">↗</span></button>)}
        </nav>
        <div className="sidebar-bottom">
          <div className="system-card"><span className="system-dot" /><div><strong>Workspace ready</strong><small>Ready for your next shift</small></div></div>
          <button className="profile-button" type="button" onClick={logout} title="Sign out"><span className="avatar">{initials(session.user.display_name)}</span><span><strong>{session.user.display_name}</strong><small>{session.user.role === 'admin' ? 'Administrator' : 'Team member'}</small></span><span className="profile-exit">↗</span></button>
        </div>
      </aside>
      <div className="main-column">
        <header className="topbar"><div className="breadcrumb">WORKSPACE <span>/</span> <strong>{tabs.find((item) => item.id === tab)?.label}</strong></div><div className="topbar-right"><span className="topbar-live"><span className="live-dot" /> LIVE OPERATIONS</span><span className="topbar-avatar">{initials(session.user.display_name)}</span></div></header>
        <main className="page-content">
          {metaError && <Notice message={metaError} />}
          <div hidden={tab !== 'chat'}><ChatPanel client={client} onOpenIncident={(number) => { setFocusIncident(number); setTab('incidents') }} onOpenDocument={(id) => { setFocusDocument(id); setTab('knowledge') }} /></div>
          {tab === 'incidents' && <IncidentsPanel client={client} me={session.user} departments={departments} users={users} focusNumber={focusIncident} />}
          {tab === 'tracker' && <TrackerPanel client={client} me={session.user} departments={departments} users={users} />}
          {tab === 'knowledge' && <KnowledgePanel client={client} me={session.user} departments={departments} focusId={focusDocument} />}
        </main>
      </div>
    </div>
  )
}
