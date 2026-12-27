import { useEffect, useRef, useState } from 'react'
import { PaidMatchLink } from './MatchLink'
import type { FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { money } from '../../shared/almaty'
import { api, ApiError } from '../../shared/api'
import { Feedback, LocationPin } from '../../shared/Feedback'
import { RequestError } from '../../shared/Form'
import { dateTime, t } from '../../shared/i18n'
import { useResource } from '../../shared/useResource'
import { BookingSteps } from './BookingSteps'
import { BookingSkeleton, BookingTime } from './BookingUI'
import { DemoNotice } from './DemoNotice'
import { PlayerAccess } from './History'
import type { DemoCheckout } from './types'
import { useSession } from '../accounts/Session'
import { RoleNotice } from '../accounts/RoleNotice'

const methodNames: Record<string, string> = { DEMO_CARD: 'Demo bank card', DEMO_KASPI: 'Demo Kaspi' }
const outcomes: Record<DemoCheckout['state'], string> = {
  HELD: 'Waiting for demo payment',
  PAID: 'Demo payment successful. Your test booking is confirmed.',
  FAILED: 'Demo payment failed. The time has been released.',
  EXPIRED: 'The reservation expired. The time has been released.',
  CANCELLED: 'Checkout cancelled. The time has been released.',
  REFUNDED: 'The booking was cancelled and the demo payment refunded.',
}

function Countdown({ checkout, expired }: { checkout: DemoCheckout; expired: () => void }) {
  // Count from the server's clock so a wrong device clock cannot change the deadline.
  const [left, setLeft] = useState(() => Math.max(0, Math.round((Date.parse(checkout.expires_at) - Date.parse(checkout.server_time)) / 1000)))
  const done = useRef(expired)
  useEffect(() => {
    const deadline = performance.now() + (Date.parse(checkout.expires_at) - Date.parse(checkout.server_time))
    const timer = window.setInterval(() => {
      const seconds = Math.max(0, Math.round((deadline - performance.now()) / 1000))
      setLeft(seconds)
      if (!seconds) {
        window.clearInterval(timer)
        done.current()
      }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [checkout.expires_at, checkout.server_time])
  return <p className="muted" role="timer">{t("Time is held for you:")} <strong>{Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}</strong></p>
}

function Panel({ initial, reload }: { initial: DemoCheckout; reload: () => void }) {
  const [checkout, setCheckout] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiError | null>(null)
  const key = useRef<{ signature: string; value: string } | null>(null)
  const held = checkout.state === 'HELD'
  const { session: viewer } = useSession()
  const mayPay = viewer.status === 'authenticated' && viewer.user.can_book

  async function send(path: string, body: object, idempotencyKey?: string) {
    if (busy) return
    setBusy(true)
    setFailure(null)
    try {
      setCheckout(await api<DemoCheckout>(`/demo-checkouts/${checkout.id}/${path}/`, { body, idempotencyKey }))
    } catch (error) {
      if (!(error instanceof ApiError)) throw error
      setFailure(error)
      if (error.status === 409) reload()
    } finally {
      setBusy(false)
    }
  }

  function pay(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const body = { method: String(form.get('method')), outcome: String(form.get('outcome')) }
    const signature = JSON.stringify(body)
    if (key.current?.signature !== signature) key.current = { signature, value: crypto.randomUUID() }
    void send('pay', body, key.current.value)
  }

  return <section className="booking-shell">
    <div className="booking-heading">
      <BookingSteps current={checkout.state === 'PAID' ? 3 : 2} />
      <h1>{t(checkout.state === 'PAID' ? 'Booking confirmation' : 'Demo payment')}</h1>
    </div>
    <DemoNotice />
    <div className="checkout-grid">
      <section className="surface checkout-venue">
        <div className="checkout-venue-body">
          <h2>{checkout.facility_name}</h2>
          <p className="venue-address"><LocationPin /> <span>{checkout.facility_address}</span></p>
          <dl className="booking-facts">
            <div><dt>{t("Date and time")}</dt><dd><BookingTime slot={checkout} year /></dd></div>
            <div><dt>{t("Timezone")}</dt><dd>{t("Asia/Almaty")}</dd></div>
          </dl>
        </div>
      </section>
      <section className="surface checkout-summary">
        <div className="checkout-total"><span>{t("Demo total")}</span><strong>{money(checkout.amount_kzt)}</strong></div>
        <p role="status" className={`message ${['FAILED', 'EXPIRED'].includes(checkout.state) ? 'message-error' : ''}`}>{t(outcomes[checkout.state])}</p>
        <RequestError error={failure} />
        {held && !mayPay && <>
          <RoleNotice />
          <button className="button button-outline" type="button" disabled={busy} onClick={() => void send('cancel', {})}>{t("Release this time")}</button>
        </>}
        {held && mayPay && <>
          <Countdown checkout={checkout} expired={reload} />
          <form onSubmit={pay}>
            <fieldset disabled={busy} className="editor-grid">
              <fieldset className="sports-options span-all"><legend>{t("Demo payment method")}</legend>
                {checkout.methods.map((method, index) => <label key={method}><input type="radio" name="method" value={method} defaultChecked={!index} /> {t(methodNames[method] ?? method)}</label>)}
              </fieldset>
              <fieldset className="sports-options span-all"><legend>{t("Simulate result")}</legend>
                <label><input type="radio" name="outcome" value="success" defaultChecked /> {t("Successful payment")}</label>
                <label><input type="radio" name="outcome" value="failure" /> {t("Declined payment")}</label>
              </fieldset>
              <div className="span-all action-row">
                <button className="button button-primary" type="submit">{busy ? t("Confirming…") : t("Confirm demo payment")}</button>
                <button className="button button-outline" type="button" onClick={() => void send('cancel', {})}>{t("Release this time")}</button>
              </div>
            </fieldset>
          </form>
        </>}
        {checkout.attempts.map(attempt => <p className="muted" key={attempt.id}>
          {dateTime(attempt.created_at)} · {t(methodNames[attempt.method] ?? attempt.method)} · {t(attempt.status === 'SUCCEEDED' ? 'Successful payment' : 'Declined payment')} · {attempt.reference}
        </p>)}
        {checkout.booking_id && <PaidMatchLink id={checkout.booking_id} />}
        {checkout.booking_id && <Link className="button button-primary" to={`/bookings/${checkout.booking_id}`}>{t("View reservation")}</Link>}
        {!held && <Link className="button button-outline" to={`/facilities/${checkout.facility_id}`}>{t("Back to venue")}</Link>}
        <Link className="text-link checkout-back" to="/bookings">{t("My bookings")}</Link>
      </section>
    </div>
  </section>
}

function Content({ id }: { id: string }) {
  const { result, retry } = useResource<DemoCheckout>(`/demo-checkouts/${encodeURIComponent(id)}/`)
  if (result.status === 'loading') return <BookingSkeleton label={t("Loading payment…")} />
  if (result.status === 'error') return <Feedback page title={t("Could not load payment")} error>
    <button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  return <Panel key={result.data.state} initial={result.data} reload={retry} />
}

export function DemoCheckoutPage() {
  const { id } = useParams()
  return <PlayerAccess history>{id && <Content key={id} id={id} />}</PlayerAccess>
}
