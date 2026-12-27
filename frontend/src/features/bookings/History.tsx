import { BookingSteps } from './BookingSteps'
import { language, t, tf } from '../../shared/i18n'
import { useId, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, Navigate, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { money } from '../../shared/almaty'
import { api, ApiError } from '../../shared/api'
import { Feedback, LocationPin } from '../../shared/Feedback'
import { useResource } from '../../shared/useResource'
import { useSession } from '../accounts/Session'
import { BookingPhoto, BookingSkeleton, BookingStatus, BookingTime, CancellationDeadline, periodLabels } from './BookingUI'
import { DemoNotice } from './DemoNotice'
import type { Booking, BookingPage, Period } from './types'
import { RoleNotice } from '../accounts/RoleNotice'

export function periodFrom(value: string | null): Period {
  return value === 'completed' || value === 'cancelled' ? value : 'upcoming'
}

export function BookingPagination({ params, result }: { params: URLSearchParams; result: Pick<BookingPage, 'next' | 'previous'> }) {
  if (!result.next && !result.previous) return null
  const page = Number(params.get('page') ?? '1')
  const target = (value: number) => {
    const updated = new URLSearchParams(params)
    if (value === 1) updated.delete('page')
    else updated.set('page', String(value))
    return '?' + updated
  }
  return <nav className="pagination" aria-label={t("Booking pages")}>
    {result.previous && <Link className="button button-outline" to={target(page - 1)}>{t("Previous")}</Link>}
    <span>{t("Page")} {page}</span>
    {result.next && <Link className="button button-outline" to={target(page + 1)}>{t("Next")}</Link>}
  </nav>
}

/** `history` also lets in an account that can no longer book but has earlier records to see or cancel. */
export function PlayerAccess({ children, history = false }: { children: ReactNode; history?: boolean }) {
  const { session, retry } = useSession()
  const location = useLocation()
  if (session.status === 'loading') return <BookingSkeleton label={t("Checking your session…")} />
  if (session.status === 'error') return <Feedback page title={t("Session unavailable")} error>
    <p>{session.message}</p><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  if (session.status !== 'authenticated') return <Navigate to="/login" replace state={{ returnTo: location.pathname + location.search }} />
  if (!session.user.can_book && !(history && session.user.has_history)) return <Feedback page title={t("Player account required")} error>
    <RoleNotice />
    <Link className="button button-outline" to="/profile">{t("My account")}</Link>
  </Feedback>
  return children
}

// Only players write reviews, and only once the booked time has ended.
function ReviewLink({ booking }: { booking: Booking }) {
  const { session } = useSession()
  if (session.status !== 'authenticated' || session.user.role !== 'PLAYER' || booking.status !== 'CONFIRMED') return null
  if (booking.period !== 'completed') return <p className="muted">{t("You can write a review once this time has ended.")}</p>
  return <Link className="button button-primary" to={`/facilities/${booking.facility_id}/reviews`}>{t("Write a review")}</Link>
}

function BookingCard({ booking }: { booking: Booking }) {
  return <article className="surface booking-card">
    <BookingPhoto className="booking-card-image" url={booking.facility.is_sample ? null : booking.facility.cover_photo_url} />
    <div className="booking-card-main">
      <div className="flex flex-wrap gap-2">
        <BookingStatus booking={booking} />
        {booking.type === 'GROUP' && <span className="pill">{t("Group booking")}</span>}
        {booking.facility.is_sample && <span className="pill pill-pending">{t("Sample venue")}</span>}
        {booking.is_demo && <span className="pill pill-pending">{t("DEMO")}</span>}
      </div>
      <h2>{booking.facility.name}</h2>
      <p className="venue-address"><LocationPin /> <span>{t(booking.facility.city)} · {booking.facility.address}</span></p>
      <p className="booking-card-time"><BookingTime slot={booking} year /> <span>{t("Almaty time")}</span></p>
    </div>
    <div className="booking-card-action">
      <strong>{money(booking.total_price_kzt)}</strong>
      <Link className="button button-outline" to={`/bookings/${booking.id}`}>{t("View reservation")}</Link>
      {booking.period === 'completed' && <ReviewLink booking={booking} />}
    </div>
  </article>
}

function HistoryContent() {
  const { session } = useSession()
  const [params] = useSearchParams()
  const period = periodFrom(params.get('period'))
  const query = new URLSearchParams({ period })
  if (params.has('page')) query.set('page', params.get('page')!)
  const { result, retry } = useResource<BookingPage>(`/bookings/?${query}`)
  return <section className="booking-shell">
    <div className="booking-heading">
      <div className="booking-history-link action-row"><Link className="text-link" to="/participations">{t("My matches")}</Link><Link className="text-link" to="/splits">{t("My booking splits")}</Link></div>
      <h1>{t("My bookings")}</h1>
      <p className="muted">{t("Review your private and group reservations.")}</p>
    </div>
    <RoleNotice />
    <nav className="booking-tabs" aria-label={t("Booking history filters")}>
      {(Object.keys(periodLabels) as Period[]).map(item => <Link to={item === 'upcoming' ? '/bookings' : `?period=${item}`} key={item}
        aria-current={period === item ? 'page' : undefined}>{t(periodLabels[item])}</Link>)}
    </nav>
    {result.status === 'loading' && <BookingSkeleton label={t("Loading reservations…")} compact />}
    {result.status === 'error' && <Feedback title={t("Could not load bookings")} error>
      <p>{result.error.message}</p><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
      {params.has('page') && <Link className="button button-outline" to={`?period=${period}`}>{t("First page")}</Link>}
    </Feedback>}
    {result.status === 'ready' && (result.data.results.length ? <>
      <div className="booking-list">{result.data.results.map(booking => <BookingCard key={booking.id} booking={booking} />)}</div>
      <BookingPagination params={params} result={result.data} />
    </> : <Feedback title={tf("No {0} reservations", (language() === 'en' ? period : t(periodLabels[period])))}>
      {period === 'upcoming' && session.status === 'authenticated' && session.user.can_book && <Link to="/facilities" className="button button-primary">{t("Find a venue")}</Link>}
    </Feedback>)}
  </section>
}

export function BookingsPage() {
  return <PlayerAccess history><HistoryContent /></PlayerAccess>
}

function ReservationDetails({ initial, confirmed }: { initial: Booking; confirmed: boolean }) {
  const { session } = useSession()
  // Splits are a player feature, even though any account can hold a demo booking.
  const isPlayer = session.status === 'authenticated' && session.user.role === 'PLAYER' && session.user.can_play
  const [booking, setBooking] = useState(initial)
  const [pending, setPending] = useState(false)
  const [failure, setFailure] = useState<ApiError | null>(null)
  const [notice, setNotice] = useState(confirmed && initial.status === 'CONFIRMED' ? 'Reservation confirmed.' : '')
  const [deadlinePassed, setDeadlinePassed] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const successFocus = useRef<HTMLHeadingElement>(null)
  const submitLock = useRef(false)
  const cancellationKey = useRef<string | null>(null)
  const titleId = useId()
  const bodyId = useId()
  const eligible = booking.can_cancel && !deadlinePassed

  async function cancel() {
    if (submitLock.current) return
    submitLock.current = true
    cancellationKey.current ??= crypto.randomUUID()
    setPending(true)
    setFailure(null)
    try {
      const updated = await api<Booking>(`/bookings/${booking.id}/cancel/`, { body: {}, idempotencyKey: cancellationKey.current })
      dialog.current?.close()
      setBooking(updated)
      setNotice('Reservation cancelled. Your hold on the time has been released.')
      requestAnimationFrame(() => successFocus.current?.focus())
    } catch (error) {
      if (!(error instanceof ApiError)) throw error
      setFailure(error)
      if (error.code === 'CANCELLATION_TOO_LATE') {
        setDeadlinePassed(true)
        dialog.current?.close()
        requestAnimationFrame(() => successFocus.current?.focus())
      }
    } finally {
      submitLock.current = false
      setPending(false)
    }
  }
  const heading = notice && notice.startsWith('Reservation confirmed') && booking.status === 'CONFIRMED'
    ? 'Reservation confirmed' : 'Reservation details'

  return <section className="booking-shell">
    <Link className="text-link back-link" to={booking.period === 'upcoming' ? '/bookings' : `/bookings?period=${booking.period}`}>{t("Back to my bookings")}</Link>
    <div className="booking-heading">
      {heading === 'Reservation confirmed' && <BookingSteps current={3} />}
      <h1 tabIndex={-1} ref={successFocus}>{t(heading)}</h1>
      {notice && notice !== 'Reservation confirmed.' && <p className="message" role="status">{t(notice)}</p>}
      {deadlinePassed && failure && <p className="message message-error" role="alert">{failure.message}</p>}
    </div>
    <div className="checkout-grid">
      <section className="surface checkout-venue" aria-label={t("Reserved facility")}>
        <BookingPhoto className="checkout-image" url={booking.facility.is_sample ? null : booking.facility.cover_photo_url} />
        <div className="checkout-venue-body">
          <div className="flex flex-wrap gap-2">
            <BookingStatus booking={booking} />
        {booking.type === 'GROUP' && <span className="pill">{t("Group booking")}</span>}
            {booking.facility.is_sample && <span className="pill pill-pending">{t("Sample venue")}</span>}
            {booking.is_demo && <span className="pill pill-pending">{t("DEMO")}</span>}
          </div>
          <h2>{booking.facility.name}</h2>
          <p className="venue-address"><LocationPin /> <span>{t(booking.facility.city)} · {booking.facility.address}</span></p>
          <dl className="booking-facts">
            <div><dt>{t("Date and time")}</dt><dd><BookingTime slot={booking} year /></dd></div>
            <div><dt>{t("Duration")}</dt><dd>{booking.duration_minutes} {t("minutes")}</dd></div>
            <div><dt>{t("Timezone")}</dt><dd>{t("Asia/Almaty")}</dd></div>
          </dl>
        </div>
      </section>
      <section className="surface checkout-summary" aria-label={t("Reservation summary")}>
        <h2>{t("Reservation summary")}</h2>
        {booking.is_demo && <DemoNotice />}
        <div className="checkout-total"><span>{t("Agreed total")}</span><strong>{money(booking.total_price_kzt)}</strong></div>
        {booking.period === 'upcoming' && booking.type === 'PRIVATE' && <p className="muted">
          {eligible && booking.cancel_until ? <>{t("Cancel until")} <CancellationDeadline timestamp={booking.cancel_until} />.</> : t("The two-hour cancellation deadline has passed.")}
        </p>}
        <ReviewLink booking={booking} />
        {booking.cancelled_at && <p className="muted">{t("Cancelled on")} <CancellationDeadline timestamp={booking.cancelled_at} />.</p>}
        {eligible && <button type="button" className="button button-danger-outline" onClick={() => {
          setFailure(null)
          dialog.current?.showModal()
        }}>{t("Cancel reservation")}</button>}
        {booking.match_id && <><p className="muted">{t("Individual cancellation is unavailable for confirmed group bookings.")}</p>
          <Link className="button button-primary" to={`/matches/${booking.match_id}`}>{t("View match")}</Link></>}
        {booking.split_payment_enabled && isPlayer && <Link className="button button-outline" to={`/bookings/${booking.id}/split`}>{t("Split payment")}</Link>}
        <Link className="button button-outline" to="/bookings">{t("My bookings")}</Link>
      </section>
    </div>
    <dialog ref={dialog} className="booking-dialog" aria-labelledby={titleId} aria-describedby={bodyId} onCancel={event => {
      if (pending) event.preventDefault()
    }}>
      <h2 id={titleId}>{t("Cancel this reservation?")}</h2>
      <p id={bodyId} className="muted">{t("Your time at")} {booking.facility.name} {t("will be released. The cancelled reservation will stay in your history. Paid mock shares will be refunded.")}</p>
      {failure && !deadlinePassed && <p className="message message-error" role="alert">{failure.message}</p>}
      <div className="action-row dialog-actions">
        <button type="button" className="button button-outline" autoFocus onClick={() => dialog.current?.close()} disabled={pending}>{t("Keep reservation")}</button>
        <button type="button" className="button button-danger" onClick={cancel} disabled={pending}>{pending ? t("Cancelling…") : t("Confirm cancellation")}</button>
      </div>
    </dialog>
  </section>
}

function DetailContent({ id }: { id: string }) {
  const { result, retry } = useResource<Booking>(`/bookings/${encodeURIComponent(id)}/`)
  const { state } = useLocation()
  if (result.status === 'loading') return <BookingSkeleton label={t("Loading reservation…")} />
  if (result.status === 'error') return <Feedback page title={result.error.status === 404 ? t("Reservation not found") : t("Could not load the reservation")} error>
    {result.error.status !== 404 && <button className="button button-outline" onClick={retry}>{t("Try again")}</button>}
    <Link className="button button-outline" to="/bookings">{t("My bookings")}</Link>
  </Feedback>
  return <ReservationDetails initial={result.data} confirmed={state?.confirmed === true} />
}

export function BookingDetailsPage() {
  const { id } = useParams()
  return <PlayerAccess history>{id && <DetailContent key={id} id={id} />}</PlayerAccess>
}
