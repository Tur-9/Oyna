import { t, validateMessage } from '../../shared/i18n'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../../shared/api'
import { Arrow } from '../../shared/Arrow'
import { Feedback } from '../../shared/Feedback'
import { Photo } from '../../shared/Photo'
import { RequestError } from '../../shared/Form'
import { useMutation } from '../../shared/useMutation'
import { leaveSafely, markSaved } from '../../app/unsaved'
import { AuthField } from './AuthField'
import { AvatarUpload } from './AvatarUpload'
import { CodeForm } from './CodeForms'
import type { CodeRequest } from './CodeForms'
import { roleLabels, useSession } from './Session'
import type { User } from './Session'
import { applicationFrom } from '../verification/application'
import { ApplicationFields } from '../verification/Fields'
import { statusLabels } from '../verification/types'

export function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const isRegister = mode === 'register'
  const navigate = useNavigate()
  const location = useLocation()
  const [params] = useSearchParams()
  const { session, setUser, retry } = useSession()
  const [pending, setPending] = useState(false)
  const submitting = useRef(false)
  const form = useRef<HTMLFormElement>(null)
  const [error, setError] = useState<ApiError | null>(null)
  useEffect(() => {
    if (error) form.current?.querySelector<HTMLElement>('[aria-invalid="true"], [name="password"]')?.focus()
  }, [error])
  const registration = location.state?.registration as { email: string } | undefined
  const requestedRole = params.get('role')
  const initialRole = requestedRole === 'owner' ? 'OWNER' : requestedRole === 'organizer' ? 'ORGANIZER' : 'PLAYER'
  const [role, setRole] = useState<'PLAYER' | 'OWNER' | 'ORGANIZER'>(initialRole)

  const requested = location.state?.returnTo
  const destination = typeof requested === 'string' && (
    /^\/facilities\/[a-f\d-]{36}\/reserve\?/.test(requested) ||
    /^\/(?:matches|community\/teams)\/[a-f\d-]{36}$/.test(requested) ||
    /^\/tournaments(?:\/[a-f\d-]{36})?$/.test(requested) ||
    /^\/(?:player-games|booking-payment)(?:\/[a-f\d-]{36})?$/.test(requested) ||
    /^\/player-games\/[a-f\d-]{36}\?invite=[a-f\d-]{36}$/.test(requested) ||
    requested === '/player-games/host' ||
    /^\/bookings(?:\/[a-f\d-]{36})?(?:\?|$)/.test(requested) ||
    requested === '/notifications' || requested.startsWith('/notifications?')
  ) ? requested : '/profile'


  if (session.status === 'authenticated') return <Navigate to={destination} replace />

  // Kept in history state, so reloading the tab after opening the mail app does not lose it.
  const verify = isRegister ? location.state?.verify as CodeRequest | undefined : undefined
  const signIn = (email: string) => navigate('/login', { replace: true, state: { registration: { email }, returnTo: destination } })

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting.current) return
    submitting.current = true
    const data = new FormData(event.currentTarget)
    let body: Record<string, unknown> = Object.fromEntries(data)
    if (isRegister) {
      body = { display_name: data.get('display_name'), email: data.get('email'), password: data.get('password'), role }
      if (role !== 'PLAYER') body.verification = applicationFrom(data)
    }
    setPending(true)
    setError(null)
    try {
      const user = await api<User & Partial<CodeRequest>>(`/auth/${mode}/`, { body })
      if (isRegister && user.verification_id) {
        navigate(location.pathname + location.search, { replace: true, state: { verify: { verification_id: user.verification_id, email: user.email }, returnTo: destination } })
      } else if (isRegister) {
        signIn(user.email)
      } else {
        setUser(user)
        navigate(destination, { replace: true })
      }
    } catch (failure) {
      if (failure instanceof ApiError) setError(failure)
      else setError(new ApiError(0, { code: 'UNKNOWN_ERROR', message: 'Try again shortly.' }))
    } finally {
      submitting.current = false
      setPending(false)
    }
  }

  return (
    <section className="auth-layout">
      <aside className="auth-art" aria-hidden="true">
        <Photo name="walk" sizes="(max-width: 900px) 100vw, 50vw" priority />
        <p>{t("Find your pitch.")}<br />{t("Play your rules.")}</p>
      </aside>
      {verify ? <div className="auth-panel">
        <h1>{t("Confirm your email")}</h1>
        <CodeForm request={verify} path="/auth/register" submitLabel="Create account" done={() => signIn(verify.email)} />
        <p className="muted account-alternative">
          <Link className="text-link" to="/register" replace state={{ returnTo: destination }}>{t("Start again")}</Link>
        </p>
      </div> : <div className="auth-panel">
        <h1>{isRegister ? t("Create your account") : t("Welcome back")}</h1>
        <p className="muted">{isRegister ? t("Join Oyna as a player, organizer, or venue owner.") : t("Sign in to your Oyna account.")}</p>
        {session.status === 'error' && (
          <div role="alert" className="message message-error">
            {session.message} <button className="text-link" type="button" onClick={retry}>{t("Retry session")}</button>
          </div>
        )}
        {!isRegister && registration && <div className="message" role="status">{t("Account created. Sign in to continue.")}</div>}
        {!isRegister && location.state?.passwordChanged && <div className="message" role="status">{t("Password changed. Sign in with the new one.")}</div>}
        <form className="auth-form" ref={form} onSubmit={submit}>
          {error && (
            <div className="message message-error" role="alert">
              {error.message} {error.fields.non_field_errors?.map(validateMessage).join(' ')}
            </div>
          )}
          <fieldset disabled={pending || session.status === 'loading'} className="auth-fields" aria-label={t("Account details")}>
            {isRegister && <AuthField label={t("Display name")} name="display_name" autoComplete="nickname" required maxLength={80} errors={error?.fields.display_name} />}
            <AuthField label={t("Email address")} name="email" type="email" autoComplete="email" spellCheck={false} required maxLength={254} defaultValue={registration?.email} errors={error?.fields.email} />
            {isRegister && (
              <div className="field">
                <label htmlFor="account-role">{t("Account type")}</label>
                <select id="account-role" name="role" aria-describedby="role-hint" aria-invalid={error?.fields.role?.length ? true : undefined} value={role} onChange={event => setRole(event.currentTarget.value as typeof role)}>
                  <option value="PLAYER">{t("Player")}</option>
                  <option value="OWNER">{t("Venue owner")}</option>
                  <option value="ORGANIZER">{t("Tournament organizer")}</option>
                </select>
                <p className={error?.fields.role ? 'field-error' : 'field-hint'} id="role-hint">
                  {error?.fields.role?.map(validateMessage).join(' ') ?? t("Venue owners and organizers are verified by an administrator.")}
                </p>
              </div>
            )}
            {isRegister && role !== 'PLAYER' && <>
              <p className="field-hint">{t("Sign in after registration to upload documents and follow your verification.")}</p>
              {error && Object.keys(error.fields).includes('verification') && <p className="field-error">{t("Check the information you entered.")}</p>}
              <ApplicationFields key={role} kind={role} />
            </>}
            <AuthField label={t("Password")} name="password" type="password" required autoComplete={isRegister ? 'new-password' : 'current-password'} minLength={isRegister ? 12 : undefined} maxLength={128} hint={isRegister ? 'Use at least 12 characters.' : undefined} errors={error?.fields.password} />
            <button className="button button-primary w-full" type="submit">
              {pending ? (isRegister ? t("Creating account…") : t("Signing in…")) : (isRegister ? t("Create account") : t("Sign in"))}
            </button>
          </fieldset>
        </form>
        {!isRegister && <p className="muted account-alternative"><Link className="text-link" to="/reset-password">{t("Forgot your password?")}</Link></p>}
        <p className="muted account-alternative">
          {isRegister ? t("Already have an account?") : t("New to Oyna?")}{' '}
          <Link className="text-link" to={isRegister ? '/login' : '/register'} state={{ returnTo: destination }}>
            {isRegister ? t("Sign in") : t("Create an account")}
          </Link>
        </p>
      </div>}
    </section>
  )
}

export function PasswordResetPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { session } = useSession()
  const request = useMutation()
  const sent = location.state?.verify as CodeRequest | undefined

  if (session.status === 'authenticated') return <Navigate to="/profile" replace />

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const email = new FormData(event.currentTarget).get('email')
    const result = await request.submit<CodeRequest>('/auth/password-reset/', { email })
    if (result) navigate('/reset-password', { replace: true, state: { verify: result.data } })
  }

  return (
    <section className="auth-layout">
      <aside className="auth-art" aria-hidden="true">
        <Photo name="walk" sizes="(max-width: 900px) 100vw, 50vw" priority />
        <p>{t("Find your pitch.")}<br />{t("Play your rules.")}</p>
      </aside>
      <div className="auth-panel">
        <h1>{t("Reset your password")}</h1>
        {sent
          ? <CodeForm request={sent} path="/auth/password-reset" submitLabel="Change password" withPassword done={() => navigate('/login', { replace: true, state: { passwordChanged: true } })} />
          : <>
            <p className="muted">{t("We will email you a code to set a new password.")}</p>
            <form className="auth-form" onSubmit={submit}>
              <RequestError error={request.error} />
              <fieldset disabled={request.busy} className="auth-fields" aria-label={t("Reset your password")}>
                <AuthField label={t("Email address")} name="email" type="email" autoComplete="email" spellCheck={false} required maxLength={254} />
                <button className="button button-primary w-full" type="submit">{t("Send code")}</button>
              </fieldset>
            </form>
          </>}
        <p className="muted account-alternative"><Link className="text-link" to="/login" replace>{t("Back to sign in")}</Link></p>
      </div>
    </section>
  )
}

function AccountEditor({ user, close }: { user: User; close: () => void }) {
  const { setUser } = useSession()
  const details = useMutation()
  const password = useMutation()
  const verified = [user.owner_status, user.organizer_status].includes('APPROVED')

  async function saveDetails(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    const saved = await details.submit<User>('/auth/me/', {
      display_name: data.get('display_name'), email: data.get('email'), current_password: data.get('current_password'),
    }, { method: 'PATCH', notice: 'Account saved.' })
    if (!saved) return
    setUser(saved.data)
    form.querySelector<HTMLInputElement>('[name="current_password"]')!.value = ''
    markSaved(form)
  }

  async function savePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    if (await password.submit('/auth/password/', Object.fromEntries(new FormData(form)), { notice: 'Password changed.' })) form.reset()
  }

  return <section className="surface workspace-panel form-panel" aria-labelledby="account-editor-title">
    <h2 id="account-editor-title">{t("Edit account")}</h2>
    {(user.owner_status || user.organizer_status) && <p className="muted">{t("The name, phone and business details you submitted for verification do not change here.")}</p>}
    <RequestError error={details.error} />
    {details.notice && <p className="message" role="status">{details.notice}</p>}
    <form data-unsaved="" onSubmit={saveDetails}>
      <fieldset disabled={details.busy} className="editor-grid" aria-label={t("Account details")}>
        <AuthField label={t("Display name")} name="display_name" autoComplete="nickname" required maxLength={80} defaultValue={user.display_name} readOnly={verified} hint={verified ? 'The name cannot be changed after verification.' : undefined} />
        <AuthField label={t("Email address")} name="email" type="email" autoComplete="email" spellCheck={false} required maxLength={254} defaultValue={user.email} />
        <div className="span-all"><AuthField label={t("Current password")} name="current_password" type="password" autoComplete="current-password" maxLength={128} hint="Needed only to change the email." /></div>
        <div className="span-all action-row">
          <button className="button button-primary" type="submit">{details.busy ? t("Saving…") : t("Save account")}</button>
          <button className="button button-outline" type="button" onClick={() => leaveSafely(close)}>{t("Close")}</button>
        </div>
      </fieldset>
    </form>
    <h3>{t("Change password")}</h3>
    <RequestError error={password.error} />
    {password.notice && <p className="message" role="status">{password.notice}</p>}
    <form data-unsaved="" onSubmit={savePassword}>
      <fieldset disabled={password.busy} className="editor-grid" aria-label={t("Change password")}>
        <AuthField label={t("Current password")} name="current_password" type="password" autoComplete="current-password" required maxLength={128} />
        <AuthField label={t("New password")} name="new_password" type="password" autoComplete="new-password" required minLength={12} maxLength={128} hint="Use at least 12 characters." />
        <div className="span-all action-row">
          <button className="button button-outline" type="submit">{password.busy ? t("Saving…") : t("Change password")}</button>
        </div>
      </fieldset>
    </form>
  </section>
}

export function ProfilePage() {
  const { session, setUser, retry } = useSession()
  const navigate = useNavigate()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(false)

  async function signOut() {
    setPending(true)
    setError('')
    try {
      await api<void>('/auth/logout/', { body: {} })
    } catch (failure) {
      if (!(failure instanceof ApiError && failure.status === 401)) {
        setError(failure instanceof Error ? failure.message : 'Try again shortly.')
        setPending(false)
        return
      }
    }
    setUser(null)
    navigate('/login', { replace: true })
  }

  if (session.status === 'loading') return <Feedback title={t("Checking your session…")} />
  if (session.status === 'error') return (
    <Feedback page title={t("Session unavailable")} error>
      <p>{session.message}</p>
      <button className="button button-outline" onClick={retry}>{t("Try again")}</button>
    </Feedback>
  )
  if (session.status !== 'authenticated') return <Navigate to="/login" replace />

  const { user } = session
  return (
    <section className={`profile-layout ${user.role === 'PLAYER' ? 'profile-player' : ''}`}>
      {user.role !== 'PLAYER' && (
        <aside className="workspace">
          <span className="eyebrow">{user.role === 'OWNER' ? t("OYNA BUSINESS") : user.role === 'ORGANIZER' ? t("Tournaments") : t("OYNA ADMIN")}</span>
          <span className="workspace-current">{t("Account overview")}</span>
        </aside>
      )}
      <div className="profile-content">
        <h1>{user.role === 'PLAYER' ? t("My account") : t("Account overview")}</h1>
        <div className="profile-card">
          {user.role === 'PLAYER' && <Photo name="corner" className="profile-photo" sizes="(max-width: 700px) 100vw, 40vw" />}
          <AvatarUpload />
          <div className="profile-name">
            <h2>{user.display_name}</h2>
            <span className="pill">{t(roleLabels[user.role])}</span>
            {[user.owner_status, user.organizer_status].includes('APPROVED') && <span className="pill">✓ {t("Verified")}</span>}
          </div>
          <dl className="profile-details">
            <div><dt>{t("Email address")}</dt><dd>{user.email}</dd></div>
            {([['Owner verification', user.owner_status], ['Organizer verification', user.organizer_status]] as const).map(([label, status]) => status && (
              <div key={label}>
                <dt>{t(label)}</dt>
                <dd><span className={`pill ${status === 'APPROVED' ? '' : status === 'REJECTED' ? 'pill-rejected' : 'pill-pending'}`}>
                  {t(statusLabels[status])}
                </span></dd>
              </div>
            ))}
          </dl>
          {error && <p className="message message-error" role="alert">{error}</p>}
          <div className="profile-actions">
            {user.owner_status && <Link className="button button-primary" to="/owner">{t("Open Oyna Business")}</Link>}
            {user.organizer_status && <Link className="button button-primary" to="/organizer/tournaments">{t("Manage tournaments")}</Link>}
            {user.role === 'ADMIN' && <Link className="button button-primary" to="/admin/owners">{t("Open review queues")}</Link>}
            {user.role === 'PLAYER' && user.can_play && <><Link className="button button-primary" to="/facilities">{t("Explore pitches")}<Arrow /></Link>
              <nav className="profile-links" aria-label={t("My account")}><Link to="/bookings">{t("My bookings")}<Arrow /></Link><Link to="/participations">{t("My matches")}<Arrow /></Link>
                <Link to="/community/profile">{t("My player profile")}<Arrow /></Link></nav></>}
            {((user.role !== 'PLAYER' && user.can_book) || user.has_history) && <nav className="profile-links" aria-label={t("Playing")}><Link to="/bookings">{t("My bookings")}<Arrow /></Link><Link to="/participations">{t("My matches")}<Arrow /></Link>
              {user.role === 'OWNER' && user.can_play && <Link to="/community/profile">{t("My player profile")}<Arrow /></Link>}
              {!user.can_play && <Link to="/community/requests">{t("Invitations & applications")}<Arrow /></Link>}</nav>}
            {user.role !== 'ADMIN' && <Link className="button button-outline" to="/verification">{t("Verification")}</Link>}
            {!editing && <button className="button button-outline" type="button" onClick={() => setEditing(true)}>{t("Edit account")}</button>}
            <button className="button button-outline" onClick={signOut} disabled={pending}>{pending ? t("Signing out…") : t("Sign out")}</button>
          </div>
        </div>
        {editing && <AccountEditor key={user.id} user={user} close={() => setEditing(false)} />}
      </div>
    </section>
  )
}
