import { t, tf, validateMessage } from '../../shared/i18n'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { api, ApiError } from '../../shared/api'
import { AuthField } from './AuthField'

export type CodeRequest = { verification_id: string; email: string }

/** The step after an email was asked for: type the six digits, or ask for them again. */
export function CodeForm({ request, path, submitLabel, withPassword, done }: {
  request: CodeRequest
  path: '/auth/register' | '/auth/password-reset'
  submitLabel: string
  withPassword?: boolean
  done: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  const [resent, setResent] = useState(false)

  async function run(endpoint: string, body: object, after: () => void) {
    setBusy(true)
    setError(null)
    setResent(false)
    try {
      await api(`${path}/${endpoint}/`, { body })
      after()
    } catch (failure) {
      setError(failure instanceof ApiError ? failure : new ApiError(0, { code: 'UNKNOWN_ERROR', message: 'Try again shortly.' }))
    } finally {
      setBusy(false)
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    void run('confirm', { ...data, verification_id: request.verification_id }, done)
  }

  return <>
    <p className="muted">{tf(withPassword ? "If an account exists for {0}, we sent a six digit code to it." : "We sent a six digit code to {0}.", request.email)} {t("Check the spam folder too.")}</p>
    <form className="auth-form" onSubmit={submit}>
      {error && <div className="message message-error" role="alert">{error.message} {Object.entries(error.fields).filter(([name]) => name !== 'code' && name !== 'new_password').flatMap(([, messages]) => messages).map(validateMessage).join(' ')}</div>}
      {resent && <div className="message" role="status">{t("A new code is on its way.")}</div>}
      <fieldset disabled={busy} className="auth-fields" aria-label={t("Confirmation code")}>
        <AuthField label={t("Confirmation code")} name="code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required errors={error?.fields.code} />
        {withPassword && <AuthField label={t("New password")} name="new_password" type="password" autoComplete="new-password" required minLength={12} maxLength={128} hint="Use at least 12 characters." errors={error?.fields.new_password} />}
        <button className="button button-primary w-full" type="submit">{t(submitLabel)}</button>
      </fieldset>
    </form>
    <p className="muted account-alternative">
      <button className="text-link" type="button" disabled={busy} onClick={() => void run('resend', { verification_id: request.verification_id }, () => setResent(true))}>{t("Send the code again")}</button>
    </p>
  </>
}
