import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { almatyToday, localTime, money } from '../../shared/almaty'
import { Field, RequestError } from '../../shared/Form'
import { t, tf } from '../../shared/i18n'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import { formats, paymentMethods, type Game } from '../matches/PlayerGameForm'
import { BusinessLayout } from './Business'

type Calendar = { slots: { id: string; starts_at: string; ends_at: string; total_price_kzt: number; bookable: boolean }[] }

function OpenOwnMatch({ venueId }: { venueId: string }) {
  const navigate = useNavigate()
  const [day, setDay] = useState(almatyToday)
  const [slotId, selectSlot] = useState('')
  const [capacity, setCapacity] = useState(10)
  const [free, setFree] = useState(false)
  const venue = useResource<{ name: string }>(`/facilities/${venueId}/`)
  const calendar = useResource<Calendar>(day ? `/facilities/${venueId}/availability/?date=${day}` : null)
  const mutation = useMutation()
  const slots = calendar.result.status === 'ready' ? calendar.result.data.slots.filter(slot => slot.bookable) : []
  const slot = slots.find(item => item.id === slotId)
  const share = slot && capacity >= 2 ? Math.floor(slot.total_price_kzt / capacity) : null

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!slot) return
    const fields = new FormData(event.currentTarget)
    const response = await mutation.submit<Game>(`/owner/facilities/${venueId}/player-games/`, {
      slot_id: slot.id, expected_total_price_kzt: slot.total_price_kzt, title: String(fields.get('title')).trim(),
      capacity, game_format: String(fields.get('game_format')), free,
      payment_method: free ? 'CASH' : String(fields.get('payment_method')),
      host_plays: fields.has('host_plays'), invite_only: fields.has('invite_only'),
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
          onChange={event => { setDay(event.currentTarget.value); selectSlot('') }} />}</Field>
        <Field label={t("Available start time")}>{id => <select id={id} value={slotId} required disabled={!slots.length}
          onChange={event => selectSlot(event.currentTarget.value)}>
          <option value="">{t("Choose a time")}</option>
          {slots.map(item => <option key={item.id} value={item.id}>{localTime(item.starts_at)}–{localTime(item.ends_at)}</option>)}
        </select>}</Field>
        <Field label={t("Number of places")}>{id => <input id={id} type="number" min={2} max={30} required
          value={capacity || ''} onChange={event => setCapacity(Number(event.currentTarget.value))} />}</Field>
        <Field label={t("Football format")}>{id => <select id={id} name="game_format" defaultValue="5x5">
          {formats.map(format => <option key={format}>{format}</option>)}
        </select>}</Field>
      </div>
      {calendar.result.status === 'ready' && !slots.length && <p className="muted">{t("No free published times on this date.")}</p>}
      {calendar.result.status === 'error' && <RequestError error={calendar.result.error} />}
      <fieldset className="owner-match-price"><legend>{t("Price for players")}</legend>
        <label className="game-checkbox"><input type="radio" name="price" checked={!free} onChange={() => setFree(false)} />
          {share === null ? t("Usual price per place") : tf("Usual price per place: {0}", money(share))}</label>
        <label className="game-checkbox"><input type="radio" name="price" checked={free} onChange={() => setFree(true)} /> {t("Free")}</label>
      </fieldset>
      {!free && <Field label={t("Payment method")}>{id => <select id={id} name="payment_method" defaultValue="CASH">
        <option value="CASH">{t(paymentMethods.CASH)}</option>
        <option value="TRANSFER">{t(paymentMethods.TRANSFER)}</option>
        <option value="ONLINE">{t(paymentMethods.ONLINE)}</option>
      </select>}</Field>}
      <label className="game-checkbox"><input type="checkbox" name="host_plays" defaultChecked /> {t("I am playing too (my place is free)")}</label>
      <label className="game-checkbox"><input type="checkbox" name="invite_only" /> {t("Closed match: only people with the link")}</label>
      <Field label={t("Comment")}>{id => <textarea id={id} name="comment" maxLength={1500} />}</Field>
      <RequestError error={mutation.error} />
      <div className="action-row">
        <button type="submit" className="button button-primary" disabled={mutation.busy || !slot}>{t("Open a match")}</button>
        {mutation.error && <button type="button" className="button button-outline" onClick={() => { selectSlot(''); calendar.retry() }}>{t("Refresh available times")}</button>}
      </div>
    </form>
  </>
}

export function OwnerMatchPage() {
  const { id } = useParams()
  return <BusinessLayout role="OWNER">{id && <OpenOwnMatch key={id} venueId={encodeURIComponent(id)} />}</BusinessLayout>
}
