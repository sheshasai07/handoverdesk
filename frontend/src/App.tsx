import { useEffect, useMemo, useState } from 'react'
import { ApiClient, ApiError } from './api/client'
import type { Department, User } from './api/client'
import { BrandMark, initials, Notice } from './components/Shared'
import { LoginScreen } from './components/LoginScreen'
import { CreationPanel } from './features/incidents/CreationPanel'
import { WorkflowPanel } from './features/incidents/WorkflowPanel'
import { TrackerPanel } from './features/tracker/TrackerPanel'
import { KnowledgePanel } from './features/knowledge/KnowledgePanel'
import { AdminPanel } from './features/admin/AdminPanel'
import { ChatPanel } from './features/chat/ChatPanel'
import { clearChatSession } from './features/chat/session'

type Tab = 'chat' | 'creation' | 'retrieval' | 'assignment' | 'rca' | 'updates' | 'tracker' | 'knowledge' | 'admin'
type Session = { user: User; token: string | null }

const baseUrl = import.meta.env.VITE_API_BASE_URL || ''
const tokenKey = 'handoverdesk.access_token'

const tabs: Array<{ id: Tab; label: string; glyph: string; description: string }> = [
  { id: 'chat', label: 'Chat', glyph: '✦', description: 'Ask the Supervisor and specialists' },
  { id: 'creation', label: 'Incident creation', glyph: '＋', description: 'Create and view your submissions' },
  { id: 'retrieval', label: 'Incident retrieval', glyph: '⌕', description: 'Search all incidents' },
  { id: 'assignment', label: 'Incident assignment', glyph: '↗', description: 'Assign an owner and team' },
  { id: 'rca', label: 'Root cause analysis', glyph: '◎', description: 'Submit RCA and complete work' },
  { id: 'updates', label: 'Update incident', glyph: '✎', description: 'Update with an audit reason' },
  { id: 'tracker', label: 'Tracker', glyph: '◫', description: 'Track progress and activity' },
  { id: 'knowledge', label: 'Knowledge', glyph: '◇', description: 'Read and share documents' },
  { id: 'admin', label: 'Database access', glyph: '▤', description: 'Inspect application tables' },
]

export default function App() {
  const [session, setSession] = useState<Session | null>(null)
  const [checking, setChecking] = useState(true)
  const [tab, setTab] = useState<Tab>('chat')
  const [focusIncident, setFocusIncident] = useState<string | null>(null)
  const [focusDocument, setFocusDocument] = useState<number | null>(null)
  const [departments, setDepartments] = useState<Department[]>([])
  const [users, setUsers] = useState<User[]>([])
  const [metaError, setMetaError] = useState('')

  const client = useMemo(() => new ApiClient(baseUrl, () => session?.token ?? null), [session?.token])

  useEffect(() => {
    const saved = window.sessionStorage.getItem(tokenKey)
    if (!saved) { clearChatSession(); setChecking(false); return }
    new ApiClient(baseUrl, () => saved).me()
      .then((user) => setSession({ user, token: saved }))
      .catch(() => { window.sessionStorage.removeItem(tokenKey); clearChatSession() })
      .finally(() => setChecking(false))
  }, [])

  useEffect(() => {
    if (!session) return
    Promise.all([client.departments(), client.users()])
      .then(([nextDepartments, nextUsers]) => { setDepartments(nextDepartments); setUsers(nextUsers); setMetaError('') })
      .catch((cause) => { if (cause instanceof ApiError && cause.status === 401) logout(); else setMetaError(cause instanceof Error ? cause.message : 'Could not load workspace data.') })
  }, [client, session])

  useEffect(() => {
    if (session && session.user.role !== 'admin' && tab === 'admin') setTab('creation')
  }, [session?.user.role, tab])

  function login(user: User, token: string | null) {
    clearChatSession()
    if (token) window.sessionStorage.setItem(tokenKey, token)
    else window.sessionStorage.removeItem(tokenKey)
    setSession({ user, token })
  }

  function logout() {
    clearChatSession()
    window.sessionStorage.removeItem(tokenKey)
    setSession(null)
    setTab('chat')
    setFocusIncident(null); setFocusDocument(null)
    setUsers([])
    setDepartments([])
  }

  useEffect(() => {
    if (!session?.token) return
    try {
      const payload = JSON.parse(atob(session.token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')))
      const remaining = Number(payload.exp) * 1000 - Date.now()
      if (!Number.isFinite(remaining) || remaining <= 0) { logout(); return }
      const timer = window.setTimeout(logout, remaining)
      return () => window.clearTimeout(timer)
    } catch { logout() }
  }, [session?.token])

  function refreshDepartments() { void client.departments().then(setDepartments).catch(() => undefined) }

  if (checking) return <div className="boot-screen"><BrandMark large /><span>Opening workspace…</span></div>
  if (!session) return <LoginScreen baseUrl={baseUrl} onLogin={login} />

  return (
    <div className="workspace">
      <aside className="sidebar">
        <div className="sidebar-brand"><BrandMark /><div><strong>HandOverDesk</strong><small>INCIDENT WORKSPACE</small></div></div>
        <div className="sidebar-section-label">WORKSPACE</div>
        <nav className="side-nav" aria-label="Main navigation">
          {tabs.filter((item) => item.id !== 'admin' || session.user.role === 'admin').map((item) => <button key={item.id} className={`nav-item ${tab === item.id ? 'active' : ''}`} type="button" onClick={() => setTab(item.id)} aria-current={tab === item.id ? 'page' : undefined}><span className="nav-glyph">{item.glyph}</span><span className="nav-copy"><strong>{item.label}</strong><small>{item.description}</small></span><span className="nav-arrow">↗</span></button>)}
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
          <div hidden={tab !== 'chat'}><ChatPanel key={session.user.id} client={client} owner={session.user.id} onIncident={(number) => { setFocusIncident(number); setTab('retrieval') }} onDocument={(id) => { setFocusDocument(id); setTab('knowledge') }} onChanged={refreshDepartments} onUnauthorized={logout} /></div>
          {tab === 'creation' && <CreationPanel client={client} departments={departments} onCreated={refreshDepartments} />}
          {(['retrieval','assignment','rca','updates'] as const).some((module) => module === tab) && <WorkflowPanel key={tab} module={tab as 'retrieval' | 'assignment' | 'rca' | 'updates'} client={client} me={session.user} departments={departments} users={users} focusNumber={tab === 'retrieval' ? focusIncident : null} />}
          {tab === 'tracker' && <TrackerPanel client={client} me={session.user} departments={departments} users={users} />}
          {tab === 'knowledge' && <KnowledgePanel client={client} me={session.user} departments={departments} focusId={focusDocument} />}
          {tab === 'admin' && session.user.role === 'admin' && <AdminPanel client={client} />}
        </main>
      </div>
    </div>
  )
}
