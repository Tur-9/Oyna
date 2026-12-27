import { useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { markSaved } from '../../app/unsaved'
import { almatyDate, almatyToday, localTime, money, utcFromLocal } from '../../shared/almaty'
import { Field, RequestError } from '../../shared/Form'
import { dateTime, t, tf } from '../../shared/i18n'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import type { Calendar, Page } from '../facilities/types'
import { OpsDialog } from '../operations/Controls'

import type { LineupPlayer } from './types'

export const formats = ['3x3', '4x4', '5x5', '6x6', '7x7', '11x11']
export const fieldTypes = { INDOOR: 'Indoor', OUTDOOR: 'Outdoor' }
export const surfaces = { ARTIFICIAL_GRASS: 'Artificial grass', NATURAL_GRASS: 'Natural grass', HARD_COURT: 'Hard court' }
export const levels = { ANY: 'Any skill level', BEGINNER: 'Beginner', INTERMEDIATE: 'Intermediate', ADVANCED: 'Advanced' }
export const paymentMethods = { CASH: 'Cash', TRANSFER: 'Bank transfer', ONLINE: 'Online (mock payment)' }

export type SeatStatus = 'CONFIRMED' | 'PENDING' | 'RESERVE' | 'REMOVED' | 'LEFT'
export type JoinAction = 'JOIN' | 'RESERVE' | 'REQUEST' | 'REQUEST_RESERVE'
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
  host_plays: boolean
  own_venue: boolean
  players: (LineupPlayer & { place: number; host: boolean })[]
  can_move?: boolean
  can_invite?: boolean
  free_count: number
  open: boolean
  join_action: JoinAction | null
  state: 'OPEN' | 'FULL' | 'CLOSED' | 'CANCELLED' | 'IN_PROGRESS' | 'FINISHED'
  joined?: boolean
  host?: boolean
  can_manage?: boolean
  can_leave?: boolean
  can_reopen?: boolean
  seat_status?: SeatStatus
  seat_payment?: 'PAID' | 'REFUNDED' | null
  seat_paid_kzt?: number | null
  booking_id?: string
  invite_code?: string | null
  roster?: { id: number; display_name: string; status: SeatStatus; can_approve: boolean; paid: boolean }[]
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
  ends_at: string
  total_price_kzt: number
}

function Group({ title, children, initiallyOpen }: { title: string; children: ReactNode; initiallyOpen?: boolean }) {
  return <details className="surface detail-panel game-form-group" open={initiallyOpen}>
    <summary>{t(title)}</summary>
    <div className="game-form-fields">{children}</div>
  </details>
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

function matchFields(fields: FormData, capacity: number, automatic: boolean) {
  return {
    title: String(fields.get('title') ?? '').trim(), capacity, game_format: String(fields.get('game_format')),
    field_type: String(fields.get('field_type')), surface: String(fields.get('surface')), skill: String(fields.get('skill')),
    competitive: fields.get('game_type') === 'competitive', invite_only: fields.get('privacy') === 'invite',
    require_approval: fields.has('require_approval'), reserve_capacity: Number(fields.get('reserve_capacity')),
    payment_method: String(fields.get('payment_method')), automatic_split: automatic,
    player_price_kzt: automatic ? 0 : Number(fields.get('player_price_kzt')),
    signup_deadline: formDeadline(fields.get('signup_deadline')),
    cancellation_deadline: formDeadline(fields.get('cancellation_deadline')),
    comment: String(fields.get('comment') ?? '').trim(),
  }
}

type MatchReview = {
  fields: ReturnType<typeof matchFields>
  source: { booking_id: string } | { slot_id: string; duration_minutes: number; expected_total_price_kzt: number }
  venue: string
  starts: string
  ends: string
  total: number
}

function optionsLabel(options: Record<string, string>, value: string) {
  return value && options[value] ? t(options[value]) : ''
}

function ReviewCard({ review, demoBooking }: { review: MatchReview; demoBooking: boolean }) {
  const { fields, total } = review
  const stake = fields.automatic_split ? Math.floor(total / fields.capacity) : fields.player_price_kzt
  return <div className="game-review">
    <h3>{fields.title}</h3>
    <p>{[fields.game_format, t(fields.competitive ? "Competitive" : "Friendly"), optionsLabel(fieldTypes, fields.field_type),
      optionsLabel(surfaces, fields.surface), optionsLabel(levels, fields.skill)].filter(Boolean).join(' · ')}</p>
    <dl className="booking-facts">
      <div><dt>{t("Venue and time")}</dt><dd>{review.venue} · {dateTime(review.starts)}–{localTime(review.ends)}</dd></div>
      <div><dt>{t("Free places")}</dt><dd>{fields.capacity - 1} / {fields.capacity}</dd></div>
      <div><dt>{t("Reserve players")}</dt><dd>{fields.reserve_capacity}</dd></div>
      <div><dt>{t("Visibility")}</dt><dd>{t(fields.invite_only ? "Invitation link only" : "Public")}</dd></div>
      <div><dt>{t("Venue cost")}</dt><dd>{money(total)}</dd></div>
      <div><dt>{t("Per player")}</dt><dd>{money(stake)} · {optionsLabel(paymentMethods, fields.payment_method)}</dd></div>
      {fields.automatic_split && <div><dt>{t("Host share")}</dt><dd>{money(total - stake * (fields.capacity - 1))}</dd></div>}
      <div><dt>{t("Signup deadline (Almaty)")}</dt><dd>{fields.signup_deadline ? dateTime(fields.signup_deadline) : t("At kickoff")}</dd></div>
      <div><dt>{t("Participation cancellation deadline (Almaty)")}</dt><dd>{fields.cancellation_deadline ? dateTime(fields.cancellation_deadline) : t("At kickoff")}</dd></div>
    </dl>
    {fields.require_approval && <p>{t("Players need your approval to join.")}</p>}
    {fields.comment && <p className="preserve-lines">{fields.comment}</p>}
    <p className="muted">{!('slot_id' in review.source) ? t("Your confirmed reservation will be used for this match.") :
      demoBooking ? t("Publishing pays for the field with a mock payment and reserves it in your name. No real money is charged.") :
        t("Publishing reserves this time in your name. No online payment is collected.")}</p>
  </div>
}

export function PlayerGameForm({ game, bookings = [], saved, mockPayments = true, demoBooking = false }: {
  game?: Game; bookings?: ReservationChoice[]; saved?: () => void; mockPayments?: boolean; demoBooking?: boolean
}) {
  const navigate = useNavigate()
  const [booking, selectBooking] = useState('')
  const [facility, selectFacility] = useState('')
  const [day, setDay] = useState(almatyToday)
  const [duration, setDuration] = useState(60)
  const [slotId, selectSlot] = useState('')
  const [capacity, setCapacity] = useState(game?.capacity ?? 10)
  const [automatic, setAutomatic] = useState(game?.automatic_split ?? true)
  // Nothing was paid for the owner's own field, so there is no cost to split.
  const ownVenue = game?.own_venue ?? false
  const formNode = useRef<HTMLFormElement>(null)
  const [review, setReview] = useState<MatchReview | null>(null)
  const venues = useResource<Page>(game ? null : '/facilities/?listing=online&sport=football&page_size=100')
  const calendar = useResource<Calendar>(!game && !booking && facility && day ? `/facilities/${facility}/availability/?date=${day}` : null)
  const slots = calendar.result.status === 'ready' ? calendar.result.data.slots.filter(
    slot => slot.bookable && slot.duration_minutes === duration,
  ) : []
  const slot = slots.find(item => item.id === slotId)
  const existing = bookings.find(item => item.id === booking)
  const selectedVenue = venues.result.status === 'ready' ? venues.result.data.results.find(item => item.id === facility) : undefined
  const total = game?.field_cost_kzt ?? existing?.total_price_kzt ?? slot?.total_price_kzt
  const starts = game?.starts_at ?? existing?.starts_at ?? slot?.starts_at
  const share = total !== undefined && capacity >= 2 ? Math.floor(total / capacity) : null
  const mutation = useMutation()

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = matchFields(new FormData(form), capacity, automatic)
    if (game) {
      if (await mutation.submit<Game>(`/player-games/${game.id}/`, fields, { method: 'PATCH' })) {
        markSaved(form)
        saved?.()
      }
    } else if (existing) {
      setReview({ fields, source: { booking_id: existing.id }, venue: existing.facility_name,
        starts: existing.starts_at, ends: existing.ends_at, total: existing.total_price_kzt })
    } else if (slot && selectedVenue) {
      setReview({ fields, source: { slot_id: slot.id, duration_minutes: duration, expected_total_price_kzt: slot.total_price_kzt },
        venue: selectedVenue.name, starts: slot.starts_at, ends: slot.ends_at, total: slot.total_price_kzt })
    }
  }

  async function publish() {
    if (!review) return
    const response = await mutation.submit<Game>('/me/player-games/', { ...review.source, ...review.fields }, {
      idempotent: 'slot_id' in review.source,
    })
    if (!response) return
    if (formNode.current) markSaved(formNode.current)
    navigate(`/player-games/${response.data.id}`)
  }

  return <><form ref={formNode} className="game-form" data-unsaved onSubmit={event => void submit(event)} onInvalidCapture={event => {
    const group = (event.target as HTMLElement).closest('details')
    if (group) group.open = true
  }}>
    <Group title="Match details" initiallyOpen>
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
    <Group title="Venue and time" initiallyOpen>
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
        <Field label={t(game && !game.host_plays ? "Number of places" : "Player capacity including you")}>{id => <input id={id} type="number" min={2} max={30}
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
      {total !== undefined && !ownVenue && <p>{t("Venue cost")} <strong>{money(total)}</strong></p>}
      <div className="game-form-grid">
        <Field label={t("Payment method")}>{id => <select id={id} name="payment_method" defaultValue={game?.payment_method ?? (mockPayments ? 'ONLINE' : 'CASH')}>
          <option value="CASH">{t(paymentMethods.CASH)}</option>
          <option value="TRANSFER">{t(paymentMethods.TRANSFER)}</option>
          <option value="ONLINE" disabled={!mockPayments}>{t(paymentMethods.ONLINE)}</option>
        </select>}</Field>
        {!automatic && !ownVenue && <Field label={t("Price per player (₸)")}>{id => <input id={id} name="player_price_kzt" type="number"
          min={0} max={total} defaultValue={game?.player_price_kzt ?? 0} required />}</Field>}
        {ownVenue && share !== null && <Field label={t("Price for players")}>{id => <select id={id} name="player_price_kzt"
          defaultValue={game?.player_price_kzt ? share : 0}>
          <option value={share}>{tf("Usual price per place: {0}", money(share))}</option><option value={0}>{t("Free")}</option>
        </select>}</Field>}
        <Field label={t("Signup deadline (Almaty)")}>{id => <input id={id} name="signup_deadline" type="datetime-local"
          max={dateTimeLocal(starts) || undefined} defaultValue={dateTimeLocal(game?.signup_deadline)} />}</Field>
        <Field label={t("Participation cancellation deadline (Almaty)")}>{id => <input id={id} name="cancellation_deadline" type="datetime-local"
          max={dateTimeLocal(starts) || undefined} defaultValue={dateTimeLocal(game?.cancellation_deadline)} />}</Field>
      </div>
      {!ownVenue && <label className="game-checkbox"><input type="checkbox" checked={automatic} onChange={event => setAutomatic(event.currentTarget.checked)} /> {t("Split the venue cost automatically")}</label>}
      {automatic && share !== null && total !== undefined &&
        <p>{t("Per player")} <strong>{money(share)}</strong> · {t("Host share")} <strong>{money(total - share * (capacity - 1))}</strong></p>}
      <p className="muted">{t("Cash and transfers are arranged with the host. Oyna does not collect them.")}</p>
      <p className="muted">{t("Online places are paid with a mock payment. No real money is charged.")}</p>
      <p className="muted">{t("Registration closes when all places are filled, at the deadline, or at kickoff.")}</p>
    </Group>
    {!review && <RequestError error={mutation.error} />}
    <div className="action-row">
      <button type="submit" className="button button-primary" disabled={mutation.busy || (!game && !existing && !slot)}>
        {t(game ? "Save match" : "Preview match")}
      </button>
      {mutation.error && !game && !booking && <button type="button" className="button button-outline" onClick={() => { selectSlot(''); calendar.retry() }}>{t("Refresh available times")}</button>}
    </div>
  </form>
    {review && <OpsDialog title={t("Match preview")} close={() => setReview(null)} pending={mutation.busy}>
      <ReviewCard review={review} demoBooking={demoBooking} />
      <RequestError error={mutation.error} />
      <div className="action-row game-review-actions">
        <button type="button" className="button button-outline" data-dialog-initial disabled={mutation.busy}
          onClick={() => setReview(null)}>{t("Back to editing")}</button>
        <button type="button" className="button button-primary" disabled={mutation.busy}
          onClick={() => void publish()}>{demoBooking && 'slot_id' in review.source ? tf("Pay {0} and publish", money(review.total)) : t("Publish player match")}</button>
      </div>
    </OpsDialog>}
  </>
}
