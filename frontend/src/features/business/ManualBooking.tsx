import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { almatyDate, almatyToday, localTime, utcFromLocal } from '../../shared/almaty'
import { api, ApiError } from '../../shared/api'
import { Field, RequestError } from '../../shared/Form'
import { t } from '../../shared/i18n'
import type { OwnerBooking } from '../bookings/types'
import type { OwnedFacility } from '../facilities/types'

export function ManualBookingForm({ venues, booking, initialVenue, done, close }: {
  venues: OwnedFacility[]; booking: OwnerBooking | null; initialVenue: string | null; done: (message: string) => void; close: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiError | null>(null)
  const request = useRef<{ payload: string; key: string } | null>(null)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setFailure(null)
    const form = new FormData(event.currentTarget)
    const value = (name: string) => String(form.get(name) ?? '')
    try {
      const body = {
        starts_at: utcFromLocal(value('date'), value('start')), ends_at: utcFromLocal(value('date'), value('end')),
        customer_name: value('customer_name'), customer_phone: value('customer_phone'),
        price_kzt: Number(value('price')), comment: value('comment'), source: value('source'),
      }
      if (booking) {
        await api(`/owner/bookings/${booking.id}/`, { method: 'PATCH', body })
      } else {
        const payload = JSON.stringify([value('facility'), body])
        if (request.current?.payload !== payload) request.current = { payload, key: crypto.randomUUID() }
        await api(`/owner/facilities/${value('facility')}/manual-bookings/`, { body, idempotencyKey: request.current.key })
      }
      done(booking ? 'Booking updated.' : 'Booking added. The time is now unavailable to players.')
    } catch (error) {
      if (!(error instanceof ApiError)) throw error
      setFailure(error)
    } finally {
      setBusy(false)
    }
  }

  return <div className="inline-editor">
    <h3>{t(booking ? 'Edit booking' : 'Add booking')}</h3>
    <RequestError error={failure} />
    <form data-unsaved="" onSubmit={submit}>
      <fieldset disabled={busy} className="editor-grid" aria-label={t("Booking details")}>
        <Field label={t("Facility")}>{id => <select id={id} name="facility" disabled={Boolean(booking)} defaultValue={booking?.facility_id ?? initialVenue ?? venues[0]?.id}>
          {venues.map(venue => <option key={venue.id} value={venue.id}>{venue.name}</option>)}
        </select>}</Field>
        <Field label={t("Reservation date")}>{id => <input id={id} name="date" type="date" required min={almatyToday()} defaultValue={booking ? almatyDate(new Date(booking.starts_at)) : almatyToday()} />}</Field>
        <Field label={t("Start time")}>{id => <input id={id} name="start" type="time" required defaultValue={booking ? localTime(booking.starts_at) : ''} />}</Field>
        <Field label={t("End time")}>{id => <input id={id} name="end" type="time" required defaultValue={booking ? localTime(booking.ends_at) : ''} />}</Field>
        <Field label={t("Customer name")}>{id => <input id={id} name="customer_name" required maxLength={80} defaultValue={booking?.customer_name} />}</Field>
        <Field label={t("Customer phone (optional)")}>{id => <input id={id} name="customer_phone" type="tel" maxLength={32} pattern="[0-9+\(\) \-]*" defaultValue={booking?.customer_phone} />}</Field>
        <Field label={t("Price (₸)")}>{id => <input id={id} name="price" type="number" required min="0" max="2147483647" defaultValue={booking?.total_price_kzt} />}</Field>
        <Field label={t("Booking source")}>{id => <select id={id} name="source" defaultValue={booking?.source ?? 'OFFLINE'}>
          <option value="OFFLINE">{t("Offline")}</option><option value="ONLINE">{t("Online")}</option>
        </select>}</Field>
        <div className="span-all"><Field label={t("Comment (optional)")}>{id => <input id={id} name="comment" maxLength={500} defaultValue={booking?.comment} />}</Field></div>
        <div className="span-all action-row">
          <button className="button button-primary" type="submit">{busy ? t("Saving…") : t("Save booking")}</button>
          <button className="button button-outline" type="button" onClick={close}>{t("Cancel")}</button>
        </div>
      </fieldset>
    </form>
  </div>
}
