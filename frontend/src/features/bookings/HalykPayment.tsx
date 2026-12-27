import { useState } from 'react'
import { PaidMatchLink } from './MatchLink'
import { Link, useParams } from 'react-router-dom'
import { money } from '../../shared/almaty'
import { Feedback } from '../../shared/Feedback'
import { RequestError } from '../../shared/Form'
import { dateTime, t } from '../../shared/i18n'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import { PlayerAccess } from './History'
import { useSession } from '../accounts/Session'

type Payment = {
  id: string
  state: keyof typeof statuses
  amount_kzt: number
  held_until: string
  booking_id: string | null
  checkout_mode: 'INVOICE' | 'WIDGET'
}
type Widget = {
  showPaymentWidget: (parameters: Record<string, unknown>, onClose: () => void) => void
}
type Launch = { checkout_url?: string; widget?: Record<string, unknown> }
const sdkUrl = 'https://test-epay.epayment.kz/payform/payment-api.js'
let widgetScript: Promise<Widget> | undefined

function loadWidget() {
  if (!widgetScript) {
    widgetScript = new Promise<Widget>((resolve, reject) => {
      const sdk = document.createElement('script')
      sdk.src = sdkUrl
      sdk.referrerPolicy = 'no-referrer'
      sdk.onload = () => {
        const host = window as Window & { halyk?: Widget }
        if (typeof host.halyk?.showPaymentWidget === 'function') resolve(host.halyk)
        else { sdk.remove(); reject(new Error('Halyk widget unavailable')) }
      }
      sdk.onerror = () => { sdk.remove(); reject(new Error('Could not load the Halyk SDK')) }
      document.head.appendChild(sdk)
    }).catch(error => {
      widgetScript = undefined
      throw error
    })
  }
  return widgetScript
}
const statuses = {
  PENDING: 'Awaiting payment', PAID: 'Payment verified', FAILED: 'Payment expired or failed',
  REVIEW: 'Payment needs review', REFUND_PENDING: 'Refund pending', REFUNDED: 'Refunded',
} as const

function Checkout({ id }: { id: string }) {
  const endpoint = `/booking-payments/${id}/`
  const { result, retry } = useResource<Payment>(endpoint, 6000)
  const mutation = useMutation()
  const [opening, setOpening] = useState(false)
  const [widgetFailure, setWidgetFailure] = useState(false)
  const { session: viewer } = useSession()

  async function launch(mode: Payment['checkout_mode']) {
    setOpening(true)
    setWidgetFailure(false)
    try {
      const bank = mode === 'WIDGET' ? await loadWidget() : null
      const response = await mutation.submit<Launch>(endpoint + 'launch/', {})
      if (bank && response?.data.widget) {
        bank.showPaymentWidget(response.data.widget, () => { void refresh() })
      } else if (mode === 'INVOICE' && response?.data.checkout_url) {
        window.location.assign(response.data.checkout_url)
      }
    } catch {
      setWidgetFailure(true)
    } finally {
      setOpening(false)
    }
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
      {payment.state === 'PENDING' && viewer.status === 'authenticated' && viewer.user.can_book && <>
        <p className="muted">{t("Slot held until")} {dateTime(payment.held_until)}</p>
        {payment.checkout_mode === 'WIDGET' && <p className="muted">{t("The slot stays protected while the bank checks an unfinished payment.")}</p>}
        <button type="button" className="button button-primary" disabled={mutation.busy || opening} onClick={() => void launch(payment.checkout_mode)}>
          {t(payment.checkout_mode === 'WIDGET' ? "Open the bank payment window" : "Open Halyk checkout")}
        </button>
        <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void refresh()}>{t("Check payment status")}</button>
      </>}
      {payment.state === 'REFUND_PENDING' && <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void refresh()}>{t("Check payment status")}</button>}
      {payment.state === 'REVIEW' && payment.checkout_mode === 'WIDGET' && <>
        <p className="muted">{t("The slot stays protected while the bank checks an unfinished payment.")}</p>
        <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void refresh()}>{t("Check payment status")}</button>
      </>}
      {payment.booking_id && <PaidMatchLink id={payment.booking_id} />}
      {payment.booking_id && <Link className="button button-outline" to={`/bookings/${payment.booking_id}`}>{t("View reservation")}</Link>}
      <RequestError error={mutation.error} />
      {widgetFailure && <p className="message message-error" role="alert">{t("Could not open the Halyk payment window.")}</p>}
    </section>
  </section>
}

export default function HalykPaymentPage() {
  const { id } = useParams()
  return <PlayerAccess history>{id && <Checkout id={id} />}</PlayerAccess>
}
