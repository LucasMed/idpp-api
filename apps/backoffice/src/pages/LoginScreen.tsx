import { useState, type FormEvent } from 'react'

export default function LoginScreen({
  error,
  notice,
  onLogin,
}: {
  error: string
  notice: string
  onLogin: (username: string, password: string) => Promise<void>
}) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitting(true)
    await onLogin(username, password)
    setSubmitting(false)
  }

  return (
    <main className="login-screen">
      <section className="login-card">
        <a className="brand-lockup login-brand" href="#/dashboard">
          <span className="brand-mark">I</span>
          <span><strong>IDPP</strong><small>OPERATIONS</small></span>
        </a>
        <p className="eyebrow">SECURE WORKSPACE</p>
        <h1>Welcome back</h1>
        <p className="muted">Sign in to manage invoice intake and review.</p>
        <form className="login-form" onSubmit={submit}>
          <label><span>Username</span><input autoComplete="username" onChange={(event) => setUsername(event.target.value)} required value={username} /></label>
          <label><span>Password</span><input autoComplete="current-password" onChange={(event) => setPassword(event.target.value)} required type="password" value={password} /></label>
          {error && <div className="notice notice-error" role="alert">{error}</div>}
          {notice && <div className="notice notice-success" role="status">{notice}</div>}
          <button className="button button-primary button-full" disabled={submitting} type="submit">
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
        <small className="login-footnote">Access is managed by your IDPP administrator.</small>
      </section>
      <div className="login-decoration" aria-hidden="true"><span>01</span><span>DOCUMENT INTAKE</span><div /></div>
    </main>
  )
}
