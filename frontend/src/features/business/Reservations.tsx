import { t } from '../../shared/i18n'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { leaveSafely } from '../../app/unsaved'
import { api, ApiError } from '../../shared/api'
import { OpsDialog } from '../operations/Controls'
import { ManualBookingForm } from './ManualBooking'
import { Link, useSearchParams } from 'react-router-dom'
import { money } from '../../shared/almaty'
import { Feedback } from '../../shared/Feedback'
import { Field, RequestError } from '../../shared/Form'
import { useResource } from '../../shared/useResource'
import { useSession } from '../accounts/Session'
import { BookingSkeleton, BookingStatus, BookingTime, periodLabels } from '../bookings/BookingUI'
import { BookingPagination } from '../bookings/History'
import type { BookingPage, OwnerBooking, Period } from '../bookings/types'
import type { OwnedFacility } from '../facilities/types'
import { BusinessLayout } from './Business'

function OwnerReservationList() {
  const venues = useResource<OwnedFacility[]>('/owner/facilities/')
  const [params, setParams] = useSearchParams()
  const query = new URLSearchParams(params)
  if (!query.has('period')) query.set('period', 'upcoming')
  const { result, retry } = useResource<BookingPage<OwnerBooking>>(`/owner/bookings/?${query}`, 15000)
  const [editor, setEditor] = useState<OwnerBooking | 'new' | null>(null)
  const [cancelling, setCancelling] = useState<OwnerBooking | null>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [failure, setFailure] = useState<ApiError | null>(null)

  function done(message: string) {
    setEditor(null)
    setNotice(message)
    retry()
  }

  async function cancelBooking(booking: OwnerBooking) {
    if (busy) return
    setBusy(true)
    setFailure(null)
    try {
      await api(`/owner/bookings/${booking.id}/cancel/`, { body: {} })
      done('Booking cancelled. The time is available again.')
    } catch (error) {
      if (!(error instanceof ApiError)) throw error
      setFailure(error)
    } finally {
      setCancelling(null)
      setBusy(false)
    }
  }

  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new URLSearchParams()
    for (const [key, value] of new FormData(event.currentTarget)) if (value) data.set(key, String(value))
    setParams(data)
  }

  return <>
    <div className="page-intro business-intro"><h1>{t("Manage bookings")}</h1>
      <p className="muted">{t("Private and group reservations at your facilities.")}</p>
    </div>
    <section className="surface workspace-panel">
      <div className="action-row">
        <button type="button" className="button button-primary" disabled={venues.result.status !== 'ready' || !venues.result.data.length} onClick={() => leaveSafely(() => { setNotice(''); setEditor('new') })}>{t("Add booking")}</button>
      </div>
      {editor && venues.result.status === 'ready' && <ManualBookingForm key={editor === 'new' ? 'new' : editor.id} venues={venues.result.data}
        booking={editor === 'new' ? null : editor} initialVenue={params.get('facility_id')} done={done} close={() => setEditor(null)} />}
      {notice && <p className="message" role="status">{t(notice)}</p>}
      <RequestError error={failure} />
      <form className="owner-booking-filter" onSubmit={filter} aria-label={t("Filter reservations")} key={params.toString()}>
        <Field label={t("Facility")}>{id => <select id={id} name="facility_id" defaultValue={params.get('facility_id') ?? ''} key={venues.result.status}>
          <option value="">{t("All facilities")}</option>
          {venues.result.status === 'ready' && venues.result.data.map(venue => <option value={venue.id} key={venue.id}>{venue.name}</option>)}
        </select>}</Field>
        <Field label={t("Reservation date")}>{id => <input id={id} name="date" type="date" defaultValue={params.get('date') ?? ''} />}</Field>
        <Field label={t("Reservation history")}>{id => <select id={id} name="period" defaultValue={query.get('period') ?? 'upcoming'}>
          {(Object.keys(periodLabels) as Period[]).map(period => <option key={period} value={period}>{t(periodLabels[period])}</option>)}
        </select>}</Field>
        <button type="submit" className="button button-forest">{t("Apply filters")}</button>
      </form>
      {result.status === 'loading' && <BookingSkeleton label={t("Loading facility reservations…")} compact />}
      {result.status === 'error' && <Feedback title={t("Could not load facility reservations")} error>
        <p>{result.error.message}</p><button type="button" className="button button-outline" onClick={retry}>{t("Try again")}</button>
        <button type="button" className="button button-outline" onClick={() => setParams({})}>{t("Reset filters")}</button>
      </Feedback>}
      {result.status === 'ready' && (result.data.results.length ? <>
        <div className="table-region" role="region" aria-label={t("Facility reservations table")} tabIndex={0}>
          <table><thead><tr><th scope="col">{t("Facility")}</th><th scope="col">{t("Player")}</th><th scope="col">{t("Almaty time")}</th><th scope="col">{t("Total")}</th><th scope="col">{t("Status")}</th><th scope="col">{t("Actions")}</th></tr></thead>
            <tbody>{result.data.results.map(booking => <tr key={booking.id}>
              <th scope="row">{booking.facility.name}</th>
              <td>{booking.type === 'MANUAL' ? booking.customer_name : booking.player_display_name ?? t("Group · 10 players")}
                <small>{booking.own_match ? booking.player_game_id ? <Link className="text-link" to={`/player-games/${booking.player_game_id}`}>{t("Your own match")}</Link> : t("Your own match") : booking.type === 'MANUAL' ? t(booking.source === 'ONLINE' ? "Added by you: online" : "Added by you: offline") : booking.is_demo ? t("Online demo booking") : t("Online through Oyna")}</small>
                {booking.customer_phone && <small>{booking.customer_phone}</small>}{booking.comment && <small>{booking.comment}</small>}</td>
              <td><BookingTime slot={booking} /></td><td>{money(booking.total_price_kzt)}</td>
              <td><BookingStatus booking={booking} /></td>
              <td><div className="action-row nowrap">
                {booking.can_edit && <button type="button" className="button button-outline" onClick={() => leaveSafely(() => { setNotice(''); setEditor(booking) })}>{t("Edit")}</button>}
                {booking.can_owner_cancel && <button type="button" className="button button-danger-outline" onClick={() => { setFailure(null); setCancelling(booking) }}>{t("Cancel booking")}</button>}
              </div></td>
            </tr>)}</tbody>
          </table>
        </div>
        <BookingPagination params={params} result={result.data} />
      </> : <p className="schedule-notice muted">{t("No reservations match these filters.")}</p>)}
      {cancelling && <OpsDialog title={t("Cancel this booking?")} close={() => setCancelling(null)} pending={busy}>
        <p><strong>{cancelling.facility.name}</strong> · <BookingTime slot={cancelling} /></p>
        <p className="muted">{t("The time becomes available again and the record stays in the history. A player who booked it is notified.")}</p>
        <div className="action-row dialog-actions">
          <button type="button" className="button button-outline" data-dialog-initial disabled={busy} onClick={() => setCancelling(null)}>{t("Keep booking")}</button>
          <button type="button" className="button button-danger" disabled={busy} onClick={() => void cancelBooking(cancelling)}>{t("Cancel booking")}</button>
        </div>
      </OpsDialog>}
    </section>
  </>
}

function ApprovedReservations() {
  const { session } = useSession()
  return session.status === 'authenticated' && session.user.owner_status === 'APPROVED'
    ? <OwnerReservationList />
    : <Feedback title={t("Owner verification required")}><p>{t("Approved owners can view reservations for their facilities.")}</p></Feedback>
}

export function OwnerReservationsPage() {
  return <BusinessLayout role="OWNER"><ApprovedReservations /></BusinessLayout>
}
