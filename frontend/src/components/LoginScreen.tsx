import { useRef, useState } from 'react'
import type { FormEvent, PointerEvent } from 'react'
import { ApiClient, ApiError } from '../api/client'
import type { User } from '../api/client'
import { BrandMark, Notice } from './Shared'

const demoAccounts = [
  { username: 'aarav.mehta', name: 'Aarav Mehta', label: 'Demo admin' },
  { username: 'maya.rao', name: 'Maya Rao', label: 'Demo user' },
]

export function LoginScreen({
  baseUrl,
  onLogin,
}: {
  baseUrl: string
  onLogin: (user: User, token: string) => void
}) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const card = useRef<HTMLDivElement>(null)
  const signingIn = useRef(false)

  async function authenticate(loginUsername = username.trim(), loginPassword = password) {
    if (signingIn.current) return
    signingIn.current = true
    setBusy(true)
    setError('')
    try {
      const session = await new ApiClient(baseUrl).login(loginUsername, loginPassword)
      setPassword('')
      onLogin(session.user, session.access_token)
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Could not sign in. Please try again.')
    } finally {
      signingIn.current = false
      setBusy(false)
    }
  }

  function tilt(event: PointerEvent<HTMLDivElement>) {
    if (event.pointerType === 'touch' || !card.current) return
    const bounds = card.current.getBoundingClientRect()
    const x = (event.clientX - bounds.left) / bounds.width - 0.5
    const y = (event.clientY - bounds.top) / bounds.height - 0.5
    card.current.style.setProperty('--tilt-x', `${-y * 7}deg`)
    card.current.style.setProperty('--tilt-y', `${x * 9}deg`)
  }

  function resetTilt() {
    card.current?.style.setProperty('--tilt-x', '0deg')
    card.current?.style.setProperty('--tilt-y', '0deg')
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (username.trim() && password && !busy) void authenticate()
  }

  return (
    <div className="login-page">
      <div className="login-grid" aria-hidden="true" />
      <div className="login-orb login-orb-one" aria-hidden="true" />
      <div className="login-orb login-orb-two" aria-hidden="true" />
      <div className="login-layout">
        <div className="login-story">
          <div className="login-eyebrow"><span className="signal-pulse" /> Incident intelligence workspace</div>
          <BrandMark large />
          <h1>Every handover,<br /><em>under control.</em></h1>
          <p>Bring incidents, root causes, people, and engineering knowledge into one clear operating picture.</p>
          <div className="login-metrics" aria-hidden="true">
            <span><b>01</b> Capture</span><span><b>02</b> Resolve</span><span><b>03</b> Learn</span>
          </div>
        </div>
        <div className="login-stage" onPointerMove={tilt} onPointerLeave={resetTilt}>
          <div className="stage-ring stage-ring-one" aria-hidden="true" />
          <div className="stage-ring stage-ring-two" aria-hidden="true" />
          <div className="float-label float-label-top" aria-hidden="true"><span className="live-dot" /> Live workspace</div>
          <div className="login-card" ref={card}>
            <div className="login-card-top"><span className="mini-icon">H</span><span>HANDOVERDESK / ACCESS</span></div>
            <h2>Welcome back</h2>
            <p>Sign in with your username or email and password.</p>
            <form onSubmit={submit}>
              <label htmlFor="username">Username or email</label>
              <input
                id="username"
                type="text"
                autoComplete="username"
                placeholder="Enter your username or email"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                maxLength={254}
                disabled={busy}
                autoCapitalize="none"
                spellCheck={false}
                required
              />
              <label htmlFor="password">Password</label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                placeholder="Enter your password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                maxLength={1024}
                disabled={busy}
                required
              />
              <button className="button button-primary login-submit" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}<span aria-hidden="true">↗</span></button>
            </form>
            <div className="login-demo-accounts">
              <p>Explore the demo</p>
              <div className="login-demo-buttons">
                {demoAccounts.map((account) => <button className="button button-ghost demo-login-button" key={account.username} type="button" disabled={busy} aria-label={`Sign in as ${account.label.toLowerCase()}, ${account.name}`} onClick={() => void authenticate(account.username, 'welcome@1')}><strong>{account.label}</strong><span>{account.name}</span></button>)}
              </div>
            </div>
            {error && <Notice message={error} />}
            <div className="login-foot">Your session stays in this browser tab</div>
          </div>
          <div className="float-label float-label-bottom" aria-hidden="true"><span className="float-line" /> Built for the next shift</div>
        </div>
      </div>
    </div>
  )
}
