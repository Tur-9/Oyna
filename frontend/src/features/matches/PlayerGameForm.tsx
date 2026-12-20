import { useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { markSaved } from '../../app/unsaved'
import { almatyDate, almatyToday, localTime, money, utcFromLocal } from '../../shared/almaty'
import { Field, RequestError } from '../../shared/Form'
import { dateTime, t } from '../../shared/i18n'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import type { Calendar, Page } from '../facilities/types'

export const formats = ['3x3', '4x4', '5x5', '6x6', '7x7', '11x11']
export const fieldTypes = { INDOOR: 'Indoor', OUTDOOR: 'Outdoor' }
export const surfaces = { ARTIFICIAL_GRASS: 'Artificial grass', NATURAL_GRASS: 'Natural grass', HARD_COURT: 'Hard court' }
export const levels = { ANY: 'Any skill level', BEGINNER: 'Beginner', INTERMEDIATE: 'Intermediate', ADVANCED: 'Advanced' }
export const paymentMethods = { CASH: 'Cash', TRANSFER: 'Bank transfer', ONLINE: 'Online payment' }

export type SeatStatus = 'CONFIRMED' | 'PENDING' | 'RESERVE' | 'REMOVED' | 'LEFT'
export type Game = {
  id: string
  title: string
  facility_name: string
  facility_id: string
  starts_at: string
  ends_at: string
  duration_minutes: number
  capacity: number
  player_count: number
  free_count: number
  open: boolean
  state: 'OPEN' | 'FULL' | 'CLOSED' | 'CANCELLED' | 'IN_PROGRESS' | 'FINISHED'
  joined?: boolean
  host?: boolean
  can_manage?: boolean
  can_leave?: boolean
  seat_status?: SeatStatus
  booking_id?: string
  invite_code?: string | null
  roster?: { id: number; display_name: string; status: SeatStatus }[]
  game_format: string
  field_type: keyof typeof fieldTypes | ''
  surface: keyof typeof surfaces | ''
  skill: keyof typeof levels | ''
  competitive: boolean
  invite_only: boolean
  require_approval: boolean
  reserve_capacity: number
  reserve_count: number
  payment_method: keyof typeof paymentMethods
  automatic_split: boolean
  field_cost_kzt: number
  player_price_kzt: number
  host_share_kzt: number | null
  signup_deadline: string | null
  cancellation_deadline: string | null
  comment: string
}

export type ReservationChoice = {
  id: string
  facility_name: string
  starts_at: string
  total_price_kzt: number
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return <fieldset className="surface detail-panel game-form-group">
    <legend>{t(title)}</legend>
    {children}
  </fieldset>
}

function Choice({ label, name, values, initial }: {
  label: string; name: string; values: Record<string, string>; initial?: string
}) {
  return <Field label={t(label)}>{id => <select id={id} name={name} defaultValue={initial ?? ''}>
    <option value="">{t("Not specified")}</option>
    {Object.entries(values).map(([value, text]) => <option key={value} value={value}>{t(text)}</option>)}
  </select>}</Field>
}

const dateTimeLocal = (stamp: string | null | undefined) => stamp ? almatyDate(new Date(stamp)) + 'T' + localTime(stamp) : ''

function formDeadline(raw: FormDataEntryValue | null) {
  if (!raw) return null
  const [day, time] = String(raw).split('T')
  return utcFromLocal(day, time)
}

export function PlayerGameForm({ game, bookings = [], saved }: {
  game?: Game; bookings?: ReservationChoice[]; saved?: () => void
}) {
  const navigate = useNavigate()
  const [booking, selectBooking] = useState('')
  const [facility, selectFacility] = useState('')
  const [day, setDay] = useState(almatyToday)
  const [duration, setDuration] = useState(60)
  const [slotId, selectSlot] = useState('')
  const [capacity, setCapacity] = useState(game?.capacity ?? 10)
  const [automatic, setAutomatic] = useState(game?.automatic_split ?? true)
  const venues = useResource<Page>(game ? null : '/facilities/?listing=online&sport=football&page_size=100')
  const calendar = useResource<Calendar>(!game && !booking && facility && day ? `/facilities/${facility}/availability/?date=${day}` : null)
  const slots = calendar.result.status === 'ready' ? calendar.result.data.slots.filter(
    slot => slot.bookable && slot.duration_minutes === duration,
  ) : []
  const slot = slots.find(item => item.id === slotId)
  const existing = bookings.find(item => item.id === booking)
  const total = game?.field_cost_kzt ?? existing?.total_price_kzt ?? slot?.total_price_kzt
  const starts = game?.starts_at ?? existing?.starts_at ?? slot?.starts_at
  const share = total !== undefined && capacity >= 2 ? Math.floor(total / capacity) : null
  const mutation = useMutation()

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = new FormData(form)
    const changes = {
      title: fields.get('title'), capacity, game_format: fields.get('game_format'),
      field_type: fields.get('field_type'), surface: fields.get('surface'), skill: fields.get('skill'),
      competitive: fields.get('game_type') === 'competitive', invite_only: fields.get('privacy') === 'invite',
      require_approval: fields.has('require_approval'), reserve_capacity: Number(fields.get('reserve_capacity')),
      payment_method: fields.get('payment_method'), automatic_split: automatic,
      player_price_kzt: automatic ? 0 : Number(fields.get('player_price_kzt')),
      signup_deadline: formDeadline(fields.get('signup_deadline')),
      cancellation_deadline: formDeadline(fields.get('cancellation_deadline')),
      comment: fields.get('comment'),
    }
    if (!game && !existing && !slot) return
    const source = game ? {} : existing ? { booking_id: existing.id } :
      { slot_id: slot?.id, duration_minutes: duration, expected_total_price_kzt: slot?.total_price_kzt }
    const route = game ? `/player-games/${game.id}/` : '/me/player-games/'
    const response = await mutation.submit<Game>(route, { ...source, ...changes }, {
      method: game ? 'PATCH' : 'POST', idempotent: !game && !existing,
    })
    if (response) {
      markSaved(form)
      if (game) saved?.()
      else navigate(`/player-games/${response.data.id}`)
    }
  }

  return <form className="game-form" data-unsaved onSubmit={event => void submit(event)}>
    <Group title="Match details">
      <Field label={t("Match title")}>{id => <input id={id} name="title" required maxLength={100} defaultValue={game?.title} />}</Field>
      <div className="game-form-grid">
        <Field label={t("Football format")}>{id => <select id={id} name="game_format" defaultValue={game?.game_format ?? '5x5'}>
          {formats.map(format => <option key={format}>{format}</option>)}
        </select>}</Field>
        <Field label={t("Match type")}>{id => <select id={id} name="game_type" defaultValue={game?.competitive ? 'competitive' : 'friendly'}>
          <option value="friendly">{t("Friendly")}</option><option value="competitive">{t("Competitive")}</option>
        </select>}</Field>
        <Choice label="Field type" name="field_type" values={fieldTypes} initial={game?.field_type} />
        <Choice label="Playing surface" name="surface" values={surfaces} initial={game?.surface} />
        <Choice label="Skill level" name="skill" values={levels} initial={game?.skill} />
      </div>
      <Field label={t("Comment")}>{id => <textarea id={id} name="comment" maxLength={1500} defaultValue={game?.comment} />}</Field>
    </Group>
    <Group title="Venue and time">
      {game ? <p>{game.facility_name} · {dateTime(game.starts_at)} · {game.duration_minutes} {t("minutes")}</p> : <>
        {bookings.length > 0 && <Field label={t("Confirmed reservation")}>{id => <select id={id} value={booking}
          onChange={event => { selectBooking(event.currentTarget.value); selectSlot('') }}>
          <option value="">{t("Reserve a new time")}</option>
          {bookings.map(item => <option key={item.id} value={item.id}>{item.facility_name} · {dateTime(item.starts_at)}</option>)}
        </select>}</Field>}
        {!booking && <>
          <Field label={t("Football venue")}>{id => <select id={id} value={facility} required
            onChange={event => { selectFacility(event.currentTarget.value); selectSlot('') }}>
            <option value="">{t("Choose a venue")}</option>
            {venues.result.status === 'ready' && venues.result.data.results.map(venue =>
              <option key={venue.id} value={venue.id}>{venue.name} · {venue.address}</option>)}
          </select>}</Field>
          {venues.result.status === 'ready' && !venues.result.data.results.length &&
            <p className="muted">{t("No verified football venues offer online booking yet.")} <Link className="text-link" to="/facilities?sport=football">{t("Browse venues")}</Link></p>}
          {venues.result.status === 'error' && <RequestError error={venues.result.error} />}
          <div className="game-form-grid">
            <Field label={t("Date (Almaty)")}>{id => <input id={id} type="date" value={day} min={almatyToday()} required
              onChange={event => { setDay(event.currentTarget.value); selectSlot('') }} />}</Field>
            <Field label={t("Duration")}>{id => <select id={id} value={duration}
              onChange={event => { setDuration(Number(event.currentTarget.value)); selectSlot('') }}>
              {[60, 90, 120].map(minutes => <option key={minutes} value={minutes}>{minutes} {t("minutes")}</option>)}
            </select>}</Field>
          </div>
          <Field label={t("Available start time")}>{id => <select id={id} value={slotId} onChange={event => selectSlot(event.currentTarget.value)} required disabled={!slots.length}>
            <option value="">{t("Choose a time")}</option>
            {slots.map(item => <option key={item.id} value={item.id}>{localTime(item.starts_at)}–{localTime(item.ends_at)} · {money(item.total_price_kzt)}</option>)}
          </select>}</Field>
          {facility && calendar.result.status === 'ready' && !slots.length && <p className="muted">{t("No published times match this date and duration.")}</p>}
          {calendar.result.status === 'error' && <RequestError error={calendar.result.error} />}
        </>}
      </>}
    </Group>
    <Group title="Players and access">
      <div className="game-form-grid">
        <Field label={t("Player capacity including you")}>{id => <input id={id} type="number" min={2} max={30}
          value={capacity || ''} onChange={event => setCapacity(Number(event.currentTarget.value))} required />}</Field>
        <Field label={t("Reserve players")}>{id => <input id={id} name="reserve_capacity" type="number" min={0} max={30}
          defaultValue={game?.reserve_capacity ?? 0} required />}</Field>
        <Field label={t("Visibility")}>{id => <select id={id} name="privacy" defaultValue={game?.invite_only ? 'invite' : 'public'}>
          <option value="public">{t("Public")}</option><option value="invite">{t("Invitation link only")}</option>
        </select>}</Field>
      </div>
      <label className="game-checkbox"><input type="checkbox" name="require_approval" defaultChecked={game?.require_approval} /> {t("Approve join requests")}</label>
    </Group>
    <Group title="Cost and deadlines">
      {total !== undefined && <p>{t("Venue cost")} <strong>{money(total)}</strong></p>}
      <div className="game-form-grid">
        <Field label={t("Payment method")}>{id => <select id={id} name="payment_method" defaultValue={game?.payment_method ?? 'CASH'}>
          <option value="CASH">{t(paymentMethods.CASH)}</option>
          <option value="TRANSFER">{t(paymentMethods.TRANSFER)}</option>
          <option value="ONLINE" disabled>{t("Online payment unavailable")}</option>
        </select>}</Field>
        {!automatic && <Field label={t("Price per player (₸)")}>{id => <input id={id} name="player_price_kzt" type="number"
          min={0} max={total} defaultValue={game?.player_price_kzt ?? 0} required />}</Field>}
        <Field label={t("Signup deadline (Almaty)")}>{id => <input id={id} name="signup_deadline" type="datetime-local"
          max={dateTimeLocal(starts) || undefined} defaultValue={dateTimeLocal(game?.signup_deadline)} />}</Field>
        <Field label={t("Participation cancellation deadline (Almaty)")}>{id => <input id={id} name="cancellation_deadline" type="datetime-local"
          max={dateTimeLocal(starts) || undefined} defaultValue={dateTimeLocal(game?.cancellation_deadline)} />}</Field>
      </div>
      <label className="game-checkbox"><input type="checkbox" checked={automatic} onChange={event => setAutomatic(event.currentTarget.checked)} /> {t("Split the venue cost automatically")}</label>
      {automatic && share !== null && total !== undefined &&
        <p>{t("Per player")} <strong>{money(share)}</strong> · {t("Host share")} <strong>{money(total - share * (capacity - 1))}</strong></p>}
      <p className="muted">{t("Cash and transfers are arranged with the host. Oyna does not collect them.")}</p>
      <p className="muted">{t("Signup closes automatically at the deadline or at kickoff.")}</p>
    </Group>
    <RequestError error={mutation.error} />
    {slot && !game && <p className="muted">{t("Publishing reserves this time in your name. No online payment is collected.")}</p>}
    <div className="action-row">
      <button type="submit" className="button button-primary" disabled={mutation.busy || (!game && !existing && !slot)}>
        {t(game ? "Save match" : "Publish player match")}
      </button>
      {mutation.error && !game && !booking && <button type="button" className="button button-outline" onClick={() => { selectSlot(''); calendar.retry() }}>{t("Refresh available times")}</button>}
    </div>
  </form>
}
