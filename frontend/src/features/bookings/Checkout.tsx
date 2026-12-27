import { BookingSteps } from './BookingSteps'
import { DemoNotice } from './DemoNotice'
import { t } from '../../shared/i18n'
import { useRef, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { calendarDay, money } from '../../shared/almaty'
import { api, ApiError } from '../../shared/api'
import { Feedback, LocationPin } from '../../shared/Feedback'
import { useResource } from '../../shared/useResource'
import { useSession } from '../accounts/Session'
import { MAX_SLOTS, slotRun } from '../facilities/slots'
import { useOwnVenue } from '../facilities/useOwnVenue'
import type { Calendar, Detail, Slot } from '../facilities/types'
import { BookingPhoto, BookingSkeleton, BookingTime } from './BookingUI'
import type { Booking } from './types'
import { RoleNotice } from '../accounts/RoleNotice'

function Review({ venue, slot, count, back, refresh, loading }: { venue: Detail; slot: Slot | undefined; count: number; back: string; refresh: () => void; loading: boolean }) {
  const { session } = useSession()
  const location = useLocation()
  const navigate = useNavigate()
  const pendingRef = useRef(false)
  const key = useRef<{ price: number; key: string } | null>(null)
  const [pending, setPending] = useState(false)
  const [failure, setFailure] = useState<ApiError | null>(null)
  const [updatedPrice, setUpdatedPrice] = useState<number | null>(null)
  const { result: paymentOptions } = useResource<{ halyk_sandbox: boolean }>('/booking-payments/options/')
  const total = updatedPrice ?? slot?.total_price_kzt ?? 0
  const returnTo = location.pathname + location.search

  const demo = venue.demo_booking
  const canBook = session.status === 'authenticated' && session.user.can_book

  async function reserve(sandbox = false) {
    if (!slot?.bookable || pendingRef.current) return
    pendingRef.current = true
    setPending(true)
    setFailure(null)
    if (key.current?.price !== total) key.current = { price: total, key: crypto.randomUUID() }
    try {
      const path = sandbox ? '/booking-payments/' : demo ? '/demo-checkouts/' : '/bookings/'
      const booking = await api<Booking>(path, {
        body: { slot_id: slot.id, ...(count > 1 && { slot_count: count }), expected_total_price_kzt: total }, idempotencyKey: key.current.key,
      })
      const next = sandbox ? '/booking-payment/' : demo ? '/demo-checkout/' : '/bookings/'
      navigate(next + booking.id, { replace: true, state: { confirmed: !sandbox && !demo } })
    } catch (error) {
      if (!(error instanceof ApiError)) throw error
      setFailure(error)
      if (error.code === 'PRICE_CHANGED') {
        const amount = Number(error.fields.total_price_kzt?.[0])
        if (Number.isSafeInteger(amount) && amount >= 0) setUpdatedPrice(amount)
      } else if (error.status === 409 || error.status === 404 || error.status === 400) {
        setUpdatedPrice(null)
        refresh()
      }
    } finally {
      pendingRef.current = false
      setPending(false)
    }
  }

  if (loading) return <BookingSkeleton label={t("Refreshing availability…")} />
  if (!slot?.bookable) return <Feedback title={t("This time is unavailable")} error>
    <p>{failure?.message ?? t("Choose another time from the current facility calendar.")}</p>
    <Link className="button button-primary" to={back}>{t("See updated availability")}</Link>
    {canBook && <Link className="button button-outline" to="/bookings">{t("My bookings")}</Link>}
  </Feedback>

  return <div className="checkout-grid">
    <section className="surface checkout-venue" aria-label={t("Selected facility")}>
      <BookingPhoto url={venue.cover_photo_url} className="checkout-image" />
      <div className="checkout-venue-body">
        <div className="flex flex-wrap gap-2">
          <span className="pill">{t("Private reservation")}</span>
          {venue.is_sample && <span className="pill pill-pending">{t("Sample venue")}</span>}
        </div>
        <h2>{venue.name}</h2>
        <p className="venue-address"><LocationPin /> <span>{t(venue.city.name)} · {venue.address}</span></p>
        <dl className="booking-facts">
          <div><dt>{t("Date and time")}</dt><dd><BookingTime slot={slot} year /></dd></div>
          <div><dt>{t("Duration")}</dt><dd>{slot.duration_minutes} {t("minutes")}</dd></div>
          <div><dt>{t("Timezone")}</dt><dd>{t("Asia/Almaty")}</dd></div>
        </dl>
      </div>
    </section>
    <section className="surface checkout-summary" aria-labelledby="summary-title">
      <h2 id="summary-title">{t("Booking summary")}</h2>
      <div className="checkout-line"><span>{slot.duration_minutes}{t("-minute venue reservation")}</span><strong>{money(total)}</strong></div>
      <div className="checkout-total"><span>{t("Total")}</span><strong>{money(total)}</strong></div>
      {demo ? <DemoNotice /> : <p className="muted">{t("No online payment is collected. Cancel at least two hours before the start.")}</p>}
      {updatedPrice !== null && <p className="muted">{t("Previous quote")} {money(slot.total_price_kzt)}</p>}
      {failure && <p role="alert" className={`message ${failure.code === 'PRICE_CHANGED' ? '' : 'message-error'}`}>{failure.message}</p>}
      {session.status === 'anonymous' && <div className="action-row">
        <Link to="/login" state={{ returnTo }} className="button button-primary">{t("Sign in to reserve")}</Link>
        <Link to="/register" state={{ returnTo }} className="button button-outline">{t("Create an account")}</Link>
      </div>}
      {canBook && <>
        <button type="button" className="button button-primary" disabled={pending} onClick={() => void reserve()}>
          {pending ? t("Confirming…") : updatedPrice !== null ? t("Confirm updated price") : demo ? t("Proceed to demo payment") : t("Confirm reservation")}
        </button>
        {!venue.is_sample && paymentOptions.status === 'ready' && paymentOptions.data.halyk_sandbox &&
          <button type="button" className="button button-outline" disabled={pending} onClick={() => void reserve(true)}>
            {t("Pay in the Halyk sandbox")}
          </button>}
      </>}
      <RoleNotice />
      {session.status === 'authenticated' && session.user.can_play && !session.user.can_book && <p className="message">{t("A Player account is required to reserve a venue.")}</p>}
      {session.status === 'loading' && <p role="status" className="muted">{t("Checking your session…")}</p>}
      {session.status === 'error' && <Link to="/login" state={{ returnTo }} className="button button-outline">{t("Open sign-in")}</Link>}
      <Link className="text-link checkout-back" to={back}>{t("Choose another time")}</Link>
    </section>
  </div>
}

// The chosen run shown as one period. Missing hours make the whole choice unavailable.
function joined(slots: Slot[], id: string, count: number): Slot | undefined {
  const run = slotRun(slots, id, count)
  if (run.length !== count) return undefined
  return {
    ...run[0], ends_at: run[count - 1].ends_at,
    duration_minutes: run.reduce((sum, item) => sum + item.duration_minutes, 0),
    total_price_kzt: run.reduce((sum, item) => sum + item.total_price_kzt, 0),
  }
}

function CheckoutForSlot({ id, date, slotId, count }: { id: string; date: string; slotId: string; count: number }) {
  const venue = useResource<Detail>(`/facilities/${encodeURIComponent(id)}/`)
  const availability = useResource<Calendar>(`/facilities/${encodeURIComponent(id)}/availability/?date=${date}`, 5000)
  const back = `/facilities/${encodeURIComponent(id)}?date=${date}`
  const ownership = useOwnVenue(id)
  const unavailable = venue.result.status === 'error' || availability.result.status === 'error'
  const facility = venue.result.status === 'ready' ? venue.result.data : null
  // The venue page offers the owner the management actions instead.
  if (ownership === 'own') return <Navigate to={back} replace />
  return <section className="booking-shell">
    <Link className="text-link back-link" to={back}>{t("Back to availability")}</Link>
    <div className="booking-heading">
      <BookingSteps current={2} />
      <h1>{t("Review your reservation")}</h1>
    </div>
    {unavailable && <Feedback title={t("Could not load the reservation")} error>
      <button className="button button-outline" onClick={() => { venue.retry(); availability.retry() }}>{t("Try again")}</button>
      <Link className="button button-outline" to={back}>{t("Back to venue")}</Link>
    </Feedback>}
    {!unavailable && (!facility || ownership === 'checking') && <BookingSkeleton label={t("Loading reservation…")} />}
    {!unavailable && facility && ownership !== 'checking' &&
      <Review venue={facility} count={count} back={back} refresh={availability.retry} loading={availability.result.status === 'loading'}
        slot={availability.result.status === 'ready' ? joined(availability.result.data.slots, slotId, count) : undefined} />}
  </section>
}

export function CheckoutPage() {
  const { id } = useParams()
  const [query] = useSearchParams()
  const date = calendarDay(query.get('date'))
  const slotId = query.get('slot')
  const count = Math.min(Math.max(Math.trunc(Number(query.get('count'))) || 1, 1), MAX_SLOTS)
  if (!id || !slotId || query.get('date') !== date) return <Feedback title={t("Choose a time to reserve")}>
    <p>{t("Pick an available slot in the facility calendar.")}</p>
    <Link className="button button-primary" to={id ? `/facilities/${encodeURIComponent(id)}?date=${date}` : '/facilities'}>{t("Find an available time")}</Link>
  </Feedback>
  return <CheckoutForSlot key={id + date + slotId + count} id={id} date={date} slotId={slotId} count={count} />
}
