import { useRef, useState } from 'react'
import type { FormEvent, PointerEvent } from 'react'
import { ApiClient, ApiError } from '../api/client'
import type { User } from '../api/client'
import { BrandMark, Notice } from './Shared'

export function LoginScreen({
  baseUrl,
  onLogin,
}: {
  baseUrl: string
  onLogin: (user: User, token: string | null) => void
}) {
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const card = useRef<HTMLDivElement>(null)

  async function authenticate(value: string | null) {
    setBusy(true)
    setError('')
    try {
      const user = await new ApiClient(baseUrl, () => value).me()
      onLogin(user, value)
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Could not sign in. Please try again.')
    } finally {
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
    if (token.trim()) void authenticate(token.trim())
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
            <p>Sign in with an access token issued for your account.</p>
            <form onSubmit={submit}>
              <label htmlFor="access-token">Access token</label>
              <input
                id="access-token"
                type="password"
                autoComplete="off"
                placeholder="Paste your bearer token"
                value={token}
                onChange={(event) => setToken(event.target.value)}
                required
              />
              <button className="button button-primary login-submit" type="submit" disabled={busy}>{busy ? 'Connecting…' : 'Enter workspace'}<span aria-hidden="true">↗</span></button>
            </form>
            {import.meta.env.DEV && <><div className="login-divider"><span>or</span></div>
            <button className="button button-ghost dev-button" type="button" onClick={() => void authenticate(null)} disabled={busy}>Continue with local development session</button></>}
            {error && <Notice message={error} />}
            <div className="login-foot">Encrypted session · Your token stays in this browser tab</div>
          </div>
          <div className="float-label float-label-bottom" aria-hidden="true"><span className="float-line" /> Built for the next shift</div>
        </div>
      </div>
    </div>
  )
}
