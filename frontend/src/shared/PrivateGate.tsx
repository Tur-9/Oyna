import type { FormEvent } from 'react'
import { Field, RequestError } from './Form'
import { t } from './i18n'
import { useMutation } from './useMutation'

/** The password form of a private tournament or match. */
export function PrivateGate({ endpoint, opened }: { endpoint: string; opened: () => void }) {
  const mutation = useMutation()
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const password = new FormData(event.currentTarget).get('password')
    if (await mutation.submit(endpoint, { password })) opened()
  }
  return <form className="auth-form" onSubmit={event => void submit(event)}>
    <Field label={t("Password")}>{id => <input id={id} name="password" type="password" autoComplete="off" required maxLength={64} />}</Field>
    <button type="submit" className="button button-primary" disabled={mutation.busy}>{t("Enter")}</button>
    <RequestError error={mutation.error} />
  </form>
}
