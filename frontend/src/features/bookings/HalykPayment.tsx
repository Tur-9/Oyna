import { Link, useParams } from 'react-router-dom'
import { money } from '../../shared/almaty'
import { Feedback } from '../../shared/Feedback'
import { RequestError } from '../../shared/Form'
import { dateTime, t } from '../../shared/i18n'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import { PlayerAccess } from './History'

type Payment = {
  id: string
  state: keyof typeof statuses
  amount_kzt: number
  held_until: string
  booking_id: string | null
}
const statuses = {
  PENDING: 'Awaiting payment', PAID: 'Payment verified', FAILED: 'Payment expired or failed',
  REVIEW: 'Payment needs review', REFUND_PENDING: 'Refund pending', REFUNDED: 'Refunded',
} as const

function Checkout({ id }: { id: string }) {
  const endpoint = `/booking-payments/${id}/`
  const { result, retry } = useResource<Payment>(endpoint, 6000)
  const mutation = useMutation()

  async function launch() {
    const response = await mutation.submit<{ checkout_url: string }>(endpoint + 'launch/', {})
    if (response) window.location.assign(response.data.checkout_url)
  }

  async function refresh() {
    if (await mutation.submit(endpoint + 'refresh/', {})) retry()
  }

  if (result.status === 'loading') return <Feedback title={t("Loading payment…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load payment")} error>
    <RequestError error={result.error} />
    <button type="button" className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  const payment = result.data
  return <section className="booking-shell">
    <header className="booking-heading"><h1>{t("Halyk sandbox checkout")}</h1></header>
    <section className="surface checkout-summary">
      <p>{t("Use only Halyk sandbox test cards. No real payment is collected.")}</p>
      <div className="checkout-total"><span>{t("Total")}</span><strong>{money(payment.amount_kzt)}</strong></div>
      <p role="status">{t(statuses[payment.state])}</p>
      {payment.state === 'PENDING' && <>
        <p className="muted">{t("Slot held until")} {dateTime(payment.held_until)}</p>
        <button type="button" className="button button-primary" disabled={mutation.busy} onClick={() => void launch()}>{t("Open Halyk checkout")}</button>
        <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void refresh()}>{t("Check payment status")}</button>
      </>}
      {payment.state === 'REFUND_PENDING' && <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void refresh()}>{t("Check payment status")}</button>}
      {payment.booking_id && <Link className="button button-outline" to={`/bookings/${payment.booking_id}`}>{t("View reservation")}</Link>}
      <RequestError error={mutation.error} />
    </section>
  </section>
}

export default function HalykPaymentPage() {
  const { id } = useParams()
  return <PlayerAccess>{id && <Checkout id={id} />}</PlayerAccess>
}
