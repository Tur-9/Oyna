import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { almatyToday } from '../../shared/almaty'
import { Field, RequestError } from '../../shared/Form'
import { t } from '../../shared/i18n'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import { HourPicker, pickedRun } from '../facilities/HourPicker'
import type { Calendar } from '../facilities/types'
import { AccessFields, accessFields, formats, type Game } from '../matches/PlayerGameForm'
import { BusinessLayout } from './Business'

function OpenOwnMatch({ venueId }: { venueId: string }) {
  const navigate = useNavigate()
  const [day, setDay] = useState(almatyToday)
  const [picked, pick] = useState<string[]>([])
  const [capacity, setCapacity] = useState(10)
  const venue = useResource<{ name: string }>(`/facilities/${venueId}/`)
  const calendar = useResource<Calendar>(day ? `/facilities/${venueId}/availability/?date=${day}` : null)
  const mutation = useMutation()
  const slots = calendar.result.status === 'ready' ? calendar.result.data.slots : []
  const chosen = pickedRun(slots, picked)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!chosen) return
    const fields = new FormData(event.currentTarget)
    const response = await mutation.submit<Game>(`/owner/facilities/${venueId}/player-games/`, {
      slot_id: chosen.slot_id, slot_count: chosen.run.length, expected_total_price_kzt: chosen.total_price_kzt, title: String(fields.get('title')).trim(),
      capacity, game_format: String(fields.get('game_format')),
      host_plays: fields.has('host_plays'), ...accessFields(fields),
      comment: String(fields.get('comment')).trim(),
    }, { idempotent: true })
    if (response) navigate(`/player-games/${response.data.id}`)
  }

  return <>
    <Link className="text-link back-link" to="/owner/facilities">{t("My fields")}</Link>
    <div className="page-intro business-intro"><h1>{t("Open a match")}</h1>
      <p className="muted">{venue.result.status === 'ready' && `${venue.result.data.name} · `}{t("The field is yours, so you pay nothing for it. The time is taken as soon as you publish.")}</p>
    </div>
    <form className="surface detail-panel game-form-fields owner-match-form" onSubmit={event => void submit(event)}>
      <Field label={t("Match title")}>{id => <input id={id} name="title" required maxLength={100} />}</Field>
      <div className="game-form-grid">
        <Field label={t("Date (Almaty)")}>{id => <input id={id} type="date" value={day} min={almatyToday()} required
          onChange={event => { setDay(event.currentTarget.value); pick([]) }} />}</Field>
        <Field label={t("Number of places")}>{id => <input id={id} type="number" min={2} max={30} required
          value={capacity || ''} onChange={event => setCapacity(Number(event.currentTarget.value))} />}</Field>
        <Field label={t("Football format")}>{id => <select id={id} name="game_format" defaultValue="5x5">
          {formats.map(format => <option key={format}>{format}</option>)}
        </select>}</Field>
      </div>
      {slots.some(slot => slot.bookable) && <HourPicker slots={slots} picked={picked} pick={pick} />}
      {calendar.result.status === 'ready' && !slots.some(slot => slot.bookable) && <p className="muted">{t("No free published times on this date.")}</p>}
      {calendar.result.status === 'error' && <RequestError error={calendar.result.error} />}
      <p className="muted">{t("Players join for free.")}</p>
      <label className="game-checkbox"><input type="checkbox" name="host_plays" defaultChecked /> {t("I am playing too")}</label>
      <div className="game-form-grid"><AccessFields /></div>
      <Field label={t("Comment")}>{id => <textarea id={id} name="comment" maxLength={1500} />}</Field>
      <RequestError error={mutation.error} />
      <div className="action-row">
        <button type="submit" className="button button-primary" disabled={mutation.busy || !chosen}>{t("Open a match")}</button>
        {mutation.error && <button type="button" className="button button-outline" onClick={() => { pick([]); calendar.retry() }}>{t("Refresh available times")}</button>}
      </div>
    </form>
  </>
}

export function OwnerMatchPage() {
  const { id } = useParams()
  return <BusinessLayout role="OWNER">{id && <OpenOwnMatch key={id} venueId={encodeURIComponent(id)} />}</BusinessLayout>
}
