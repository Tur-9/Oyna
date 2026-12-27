import { t, tf } from '../../shared/i18n'
import type { Match, ResultPage } from '../matches/types'
import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { almatyToday, calendarDay, localTime, money, utcFromLocal } from '../../shared/almaty'
import { api, ApiError } from '../../shared/api'
import { Feedback } from '../../shared/Feedback'
import { Field, RequestError } from '../../shared/Form'
import { useResource } from '../../shared/useResource'
import { leaveSafely } from '../../app/unsaved'
import { OpsDialog } from '../operations/Controls'
import type { BookingPage } from '../bookings/types'
import { useSession } from '../accounts/Session'
import { DateControl, SlotStatus, SlotTime } from '../facilities/Calendar'
import type { Sport, OwnedFacility, OwnerCalendar, OwnerSlot } from '../facilities/types'
import { VenueImage } from '../../shared/VenueImage'
import { fieldTypes } from '../facilities/types'
import { BusinessLayout, ReviewStatus } from './Business'
import { FieldSettings, fieldSettingsFrom } from './FieldSettings'
import { PhotoEditor, uploadPhoto } from './PhotoEditor'
import { Statistics } from './Statistics'

const ownerPath = '/owner/facilities/'
function messageError(error: unknown) {
  return error instanceof ApiError ? error : new ApiError(0, { code: 'ACTION_FAILED', message: 'Check your input and try again.' })
}

type PeakRule = { peak: boolean; enabled: boolean; start_minute: number; end_minute: number; hourly_price_kzt: number }

// A time input cannot show 24:00.
const clock = (minutes: number) => [Math.floor(Math.min(minutes, 1439) / 60), Math.min(minutes, 1439) % 60]
  .map(part => String(part).padStart(2, '0')).join(':')

function FacilityForm({ venue, done, cancel, changed }: {
  venue: OwnedFacility | null; done: (message: string) => void; cancel: () => void; changed: () => void
}) {
  const options = useResource<{ demo_booking: boolean }>('/booking-payments/options/')
  const sports = useResource<Sport[]>('/sports/')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiError | null>(null)
  // Null until a box is touched: the saved choice, or the first sport for a new venue, applies.
  const [picked, setPicked] = useState<number[] | null>(null)
  const pricing = useResource<{ rules: PeakRule[] }>(venue ? ownerPath + venue.id + '/pricing/' : null)
  const current = pricing.result.status === 'ready' ? pricing.result.data.rules.find(rule => rule.peak && rule.enabled) : undefined
  // Null until the box is touched: the saved choice applies.
  const [peakTouched, setPeak] = useState<boolean | null>(null)
  const peak = peakTouched ?? Boolean(current)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const form = new FormData(event.currentTarget)
    const value = (name: string) => String(form.get(name) ?? '')
    const minutes = (name: string) => value(name).split(':').reduce((sum, part) => sum * 60 + Number(part), 0)
    const peakChoice = peak ? {
      enabled: true, start_minute: minutes('peak_from'), end_minute: minutes('peak_until'), hourly_price_kzt: Number(value('peak_price')),
    } : { enabled: false }
    // Sent only when changed, so single days adjusted under Prices survive other edits here.
    const peakChanged = current
      ? !peakChoice.enabled || peakChoice.start_minute !== current.start_minute || peakChoice.end_minute !== current.end_minute
        || peakChoice.hourly_price_kzt !== current.hourly_price_kzt
      : peakChoice.enabled
    setBusy(true)
    setFailure(null)
    try {
      const saved = await api<OwnedFacility>(venue ? ownerPath + venue.id + '/' : ownerPath, {
        method: venue ? 'PATCH' : 'POST',
        body: {
          name: value('name'), address: value('address'), description: value('description'),
          sport_ids: form.getAll('sport').map(Number),
          hourly_price_kzt: Number(value('price')),
          opens_at: value('opens'), closes_at: value('closes'),
          amenities: value('amenities').split(',').map(item => item.trim()).filter(Boolean),
          latitude: value('lat') || null, longitude: value('lng') || null,
          is_active: form.has('active'), ...fieldSettingsFrom(form),
        },
      })
      const files = form.getAll('photo').filter((file): file is File => file instanceof File && file.size > 0)
      let refused = false
      for (const file of files) {
        // The field is already saved, so a refused photo must not lead to creating it twice.
        try { await uploadPhoto(saved.id, file) } catch { refused = true }
      }
      let unpriced = false
      if (peakChanged) {
        try { await api(ownerPath + saved.id + '/pricing/peak/', { method: 'PUT', body: peakChoice }) } catch { unpriced = true }
      }
      done(unpriced ? 'Field saved, but the peak price was not. Open Edit and try again.'
        : refused ? 'Field saved, but a photo was not accepted. Open Edit to add it.'
        : venue ? 'Facility details saved.'
          : saved.verification_status === 'APPROVED' ? 'Field added to the catalog.' : 'Facility draft created for review.')
    } catch (error) {
      setFailure(messageError(error))
    } finally {
      setBusy(false)
    }
  }
  const lookupError = sports.result.status === 'error'
  const sportOptions = sports.result.status === 'ready' ? sports.result.data : null
  const ready = sportOptions !== null && options.result.status !== 'loading' && (!venue || pricing.result.status !== 'loading')
  const demo = options.result.status === 'ready' && options.result.data.demo_booking
  const chosen = picked ?? venue?.sport_ids ?? sportOptions?.slice(0, 1).map(sport => sport.id) ?? []
  const formats = sportOptions?.some(sport => sport.has_formats && chosen.includes(sport.id)) ?? false
  return <section className="surface workspace-panel form-panel" aria-labelledby="facility-form-title">
    <h2 id="facility-form-title">{venue ? tf("Edit {0}", venue.name) : t("New facility")}</h2>
    <p className="muted">{t("New venues and changes to approved listings go through verification.")}</p>
    <RequestError error={failure} />
    {lookupError && <Feedback title={t("Sport options unavailable")} error>
      <button className="button button-outline" onClick={sports.retry}>{t("Retry options")}</button>
    </Feedback>}
    {!ready && !lookupError && <p role="status">{t("Loading sport options…")}</p>}
    {ready && <form data-unsaved="" onSubmit={submit}>
      <fieldset disabled={busy} className="editor-grid" aria-label={t("Facility details")}>
        <Field label={t("Venue name")}>{id => <input id={id} name="name" required maxLength={120} defaultValue={venue?.name} />}</Field>
        <Field label={t("Address")}>{id => <input id={id} name="address" required maxLength={200} defaultValue={venue?.address} />}</Field>
        <Field label={t("Hourly price (₸)")}>{id => <input id={id} name="price" required type="number" min="1" max="2147483647" defaultValue={venue?.hourly_price_kzt} />}</Field>
        <label className="span-all check-control"><input type="checkbox" checked={peak} disabled={pricing.result.status === 'error'}
          onChange={event => setPeak(event.target.checked)} /> {t("Different price in peak hours")}</label>
        {peak && <>
          <Field label={t("Peak from")}>{id => <input id={id} name="peak_from" type="time" required defaultValue={clock(current?.start_minute ?? 17 * 60)} />}</Field>
          <Field label={t("Peak until")}>{id => <input id={id} name="peak_until" type="time" required defaultValue={clock(current?.end_minute ?? 22 * 60)} />}</Field>
          <Field label={t("Peak price per hour (₸)")}>{id => <input id={id} name="peak_price" type="number" required min="1" max="2147483647" defaultValue={current?.hourly_price_kzt} />}</Field>
        </>}
        <Field label={t("Opening time")}>{id => <input id={id} name="opens" type="time" required defaultValue={venue?.opens_at ?? '09:00'} />}</Field>
        <Field label={t("Closing time")}>{id => <input id={id} name="closes" type="time" required defaultValue={venue?.closes_at ?? '22:00'} />}</Field>
        <div className="span-all">
          <fieldset className="sports-options"><legend>{t("Sports")}</legend>
            {sportOptions.map(sport => <label key={sport.id}><input type="checkbox" name="sport" value={sport.id} checked={chosen.includes(sport.id)} onChange={event => setPicked(event.target.checked ? [...chosen, sport.id] : chosen.filter(id => id !== sport.id))} /> {t(sport.name)}</label>)}
          </fieldset>
        </div>
        <div className="span-all"><Field label={t("Description")}>{id => <textarea id={id} name="description" rows={3} maxLength={5000} defaultValue={venue?.description} />}</Field></div>
        <div className="span-all"><Field label={t("Amenities")} help={t("Separate amenities with commas.")}>{id => <input id={id} name="amenities" maxLength={600} defaultValue={venue?.amenities.join(', ')} />}</Field></div>
        <Field label={t("Latitude (optional)")}>{id => <input id={id} name="lat" type="number" step="0.000001" min="-90" max="90" defaultValue={venue?.latitude ?? ''} />}</Field>
        <Field label={t("Longitude (optional)")}>{id => <input id={id} name="lng" type="number" step="0.000001" min="-180" max="180" defaultValue={venue?.longitude ?? ''} />}</Field>
        <FieldSettings venue={venue} autoByDefault={demo} formats={formats} />
        {venue ? <PhotoEditor venue={venue} changed={changed} />
          : <div className="span-all"><Field label={t("Photos")} help={t("JPG, PNG or WebP up to 2 MB.")}>{id => <input id={id} name="photo" type="file" multiple accept="image/jpeg,image/png,image/webp" />}</Field></div>}
        <label className="span-all check-control"><input name="active" type="checkbox" defaultChecked={venue?.is_active ?? true} /> {t("Active facility")}</label>
        <div className="span-all action-row">
          <button className="button button-primary" type="submit">{busy ? t("Saving…") : t("Save facility")}</button>
          <button className="button button-outline" type="button" onClick={cancel}>{t("Cancel")}</button>
        </div>
      </fieldset>
    </form>}
  </section>
}

function FieldCards({ venues, edit }: { venues: OwnedFacility[]; edit: (venue: OwnedFacility) => void }) {
  if (!venues.length) return <p className="schedule-notice muted">{t("You haven’t added any facilities yet.")}</p>
  return <div className="booking-list">{venues.map(venue => <article className="booking-card" key={venue.id}>
    <VenueImage className="booking-card-image" url={venue.cover_photo_url} />
    <div className="booking-card-main">
      <div className="flex flex-wrap gap-2">
        <ReviewStatus status={venue.verification_status} />
        <span className={`pill ${venue.is_active ? '' : 'pill-rejected'}`}>{t(venue.is_active ? "Active" : "Inactive")}</span>
        {!venue.bookings_enabled && <span className="pill pill-pending">{t("Bookings paused")}</span>}
      </div>
      <h3>{venue.name}</h3>
      <p className="muted">{t(venue.city.name)} · {venue.is_sample ? t("Sample venue") : venue.address}</p>
      <p>{money(venue.hourly_price_kzt)} {t("base / hour")} · {venue.field_type ? t(fieldTypes[venue.field_type]) : venue.sports.map(sport => t(sport.name)).join(', ')}</p>
      <p>{t("Upcoming bookings:")} <strong>{venue.upcoming_bookings}</strong></p>
      {venue.review_reason && <p className="muted">{venue.review_reason}</p>}
    </div>
    <div className="booking-card-action">
      <button className="button button-outline" type="button" aria-label={tf("Edit {0}", venue.name)} onClick={() => edit(venue)}>{t("Edit")}</button>
      <Link className="button button-outline" to={`/owner/bookings?facility_id=${venue.id}`} aria-label={tf("Manage bookings for {0}", venue.name)}>{t("Manage bookings")}</Link>
      {venue.verification_status === 'APPROVED' && venue.is_active && !venue.is_sample && venue.sports.some(sport => sport.slug === 'football') &&
        <Link className="button button-outline" to={`/owner/facilities/${venue.id}/match`} aria-label={tf("Open a match at {0}", venue.name)}>{t("Open a match")}</Link>}
      <Link className="text-link table-link" to={`/owner/calendar?facility=${venue.id}`} aria-label={tf("Schedule for {0}", venue.name)}>{t("Schedule")}</Link>
    </div>
  </article>)}</div>
}

function SlotEditor({ venue, date, entry, done, close }: {
  venue: OwnedFacility; date: string; entry: OwnerSlot | 'slot' | 'block'; done: (message: string) => void; close: () => void;
}) {
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiError | null>(null)
  const request = useRef<{ payload: string; key: string } | null>(null)
  const isBlock = entry === 'block'
  const existing = typeof entry === 'object' ? entry : null
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setFailure(null)
    const form = new FormData(event.currentTarget)
    const start = String(form.get('start'))
    const end = String(form.get('end'))
    try {
      const interval = { starts_at: utcFromLocal(date, start), ends_at: utcFromLocal(date, end) }
      const price = form.get('override')
      const body = isBlock ? { ...interval, reason: String(form.get('reason')) }
        : { ...interval, price_override_kzt: price ? Number(price) : null, ...(existing ? { is_published: form.has('published') } : {}) }
      let idempotencyKey: string | undefined
      if (isBlock) {
        const payload = JSON.stringify(body)
        if (request.current?.payload !== payload) request.current = { payload, key: crypto.randomUUID() }
        idempotencyKey = request.current.key
      }
      const path = existing ? `/owner/slots/${existing.id}/` : `${ownerPath}${venue.id}/${isBlock ? 'blocks' : 'slots'}/`
      await api(path, { body, method: existing ? 'PATCH' : 'POST', idempotencyKey })
      done(isBlock ? 'Time blocked.' : existing ? 'Slot updated.' : 'Slot published.')
    } catch (error) {
      setFailure(messageError(error))
    } finally {
      setBusy(false)
    }
  }
  return <div className="inline-editor">
    <h3>{isBlock ? t("Block time") : existing ? t("Edit slot") : t("Publish a slot")}</h3>
    <RequestError error={failure} />
    <form data-unsaved="" onSubmit={submit}>
      <fieldset disabled={busy} className="editor-grid" aria-label={isBlock ? t("Manual block") : t("Slot details")}>
        <Field label={t("Start time")}>{id => <input id={id} name="start" type="time" required defaultValue={existing ? localTime(existing.starts_at) : venue.opens_at} />}</Field>
        <Field label={t("End time")}>{id => <input id={id} name="end" type="time" required defaultValue={existing ? localTime(existing.ends_at) : undefined} />}</Field>
        <div className="span-all">{isBlock
          ? <Field label={t("Block reason (optional)")}>{id => <input id={id} name="reason" maxLength={240} />}</Field>
          : <Field label={t("Hourly price override (optional)")}>{id => <input id={id} name="override" type="number" min="1" max="2147483647" defaultValue={existing?.price_override_kzt ?? ''} />}</Field>}</div>
        {existing && <label className="span-all check-control"><input type="checkbox" name="published" defaultChecked={existing.is_published} /> {t("Published")}</label>}
        <div className="span-all action-row">
          <button className="button button-primary" type="submit">{busy ? t("Saving…") : isBlock ? t("Save block") : t("Save slot")}</button>
          <button className="button button-outline" type="button" onClick={close}>{t("Cancel")}</button>
        </div>
      </fieldset>
    </form>
  </div>
}

function VenueSchedule({ venues, approved }: { venues: OwnedFacility[]; approved: boolean }) {
  const [query, setQuery] = useSearchParams()
  const venue = venues.find(item => item.id === query.get('facility')) ?? venues[0]
  const date = calendarDay(query.get('date') ?? almatyToday())
  const { result, retry } = useResource<OwnerCalendar>(venue ? `${ownerPath}${venue.id}/schedule/?date=${encodeURIComponent(date)}` : null)
  const [editor, setEditor] = useState<{ scope: string; entry: OwnerSlot | 'slot' | 'block' } | null>(null)
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiError | null>(null)
  const [releasing, setReleasing] = useState<OwnerCalendar['blocks'][number] | null>(null)
  if (!venue) return <Feedback title={t("Add a facility to schedule it")}><Link to="/owner/facilities" className="button button-primary">{t("Go to facilities")}</Link></Feedback>
  const scope = venue.id + date
  const activeEditor = editor?.scope === scope ? editor.entry : null
  const canManage = approved && venue.is_active && venue.verification_status === 'APPROVED'

  function done(message: string) {
    setEditor(null)
    setNotice(message)
    retry()
  }

  async function release(id: string) {
    if (busy) return
    setBusy(true)
    setFailure(null)
    try {
      await api(`/owner/blocks/${id}/`, { method: 'DELETE' })
      done('Block released.')
    } catch (error) {
      setFailure(messageError(error))
    } finally {
      setReleasing(null)
      setBusy(false)
    }
  }

  function select(venueId: string, day: string) {
    leaveSafely(() => {
      setEditor(null)
      setFailure(null)
      setNotice('')
      setQuery({ facility: venueId, date: day })
    })
  }

  return <section className="surface workspace-panel schedule-panel">
    <div className="section-heading"><div><h2>{t("Facility schedule")}</h2><p className="muted">{t("Almaty time · Hours")} {venue.opens_at}–{venue.closes_at}</p></div><ReviewStatus status={venue.verification_status} /></div>
    <div className="schedule-controls">
      <Field label={t("Facility")}>{id => <select id={id} value={venue.id} onChange={event => select(event.currentTarget.value, date)}>
        {venues.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
      </select>}</Field>
      <DateControl date={date} onChange={day => select(venue.id, day)} />
    </div>
    {canManage ? <div className="action-row">
      <button className="button button-primary" type="button" onClick={() => leaveSafely(() => setEditor({ scope, entry: 'slot' }))}>{t("Add slot")}</button>
      <button className="button button-outline" type="button" onClick={() => leaveSafely(() => setEditor({ scope, entry: 'block' }))}>{t("Block time")}</button>
    </div> : <p className="message">{t("An approved owner and an active, approved facility are required to publish slots or add blocks.")}</p>}
    {canManage && activeEditor && <SlotEditor key={scope + (typeof activeEditor === 'object' ? activeEditor.id : activeEditor)} venue={venue} date={date} entry={activeEditor} done={done} close={() => setEditor(null)} />}
    {notice && <p className="message" role="status">{t(notice)}</p>}
    <RequestError error={failure} />
    {result.status === 'loading' && <p className="schedule-notice muted" role="status">{t("Loading schedule…")}</p>}
    {result.status === 'error' && <Feedback title={t("Could not load schedule")} error><p>{result.error.message}</p><button className="button button-outline" onClick={retry}>{t("Try again")}</button></Feedback>}
    {result.status === 'ready' && <>
      {result.data.slots.length > 0 ? <div className="table-region schedule-table" role="region" aria-label={t("Schedule table")} tabIndex={0}>
        <table>
          <thead><tr><th scope="col">{t("Time")}</th><th scope="col">{t("Status")}</th><th scope="col">{t("Slot price")}</th>{canManage && <th scope="col">{t("Action")}</th>}</tr></thead>
          <tbody>{result.data.slots.map(slot => <tr key={slot.id}>
            <th scope="row"><SlotTime slot={slot} /></th><td><SlotStatus state={slot.availability} /></td><td>{money(slot.total_price_kzt)}</td>
            {canManage && <td>{['AVAILABLE', 'UNAVAILABLE'].includes(slot.availability)
              ? <button className="button button-outline" type="button" aria-label={tf("Edit slot {0}", localTime(slot.starts_at))} onClick={() => leaveSafely(() => setEditor({ scope, entry: slot }))}>{t("Edit")}</button>
              : <span className="muted">—</span>}</td>}
          </tr>)}</tbody>
        </table>
      </div> : <p className="schedule-notice muted">{t("No slots on this date.")}</p>}
      {result.data.blocks.length > 0 && <section className="block-list" aria-label={t("Manual blocks")}>
        <h3>{t("Manual blocks")}</h3>
        {result.data.blocks.map(block => <div key={block.id}>
          <span><strong><SlotTime slot={block} /></strong>{block.reason && <small>{block.reason}</small>}</span>
          {approved && <button className="button button-outline" type="button" onClick={() => setReleasing(block)} disabled={busy}>{t("Release block")}</button>}
        </div>)}
      </section>}
    </>}
    {releasing && <OpsDialog title={t("Release this block?")} close={() => setReleasing(null)} pending={busy}>
      <p><strong><SlotTime slot={releasing} /></strong>{releasing.reason && <> · {releasing.reason}</>}</p>
      <p className="muted">{t("Players will be able to book this time again.")}</p>
      <div className="action-row dialog-actions">
        <button type="button" className="button button-outline" data-dialog-initial disabled={busy} onClick={() => setReleasing(null)}>{t("Keep block")}</button>
        <button type="button" className="button button-danger" disabled={busy} onClick={() => release(releasing.id)}>{t("Confirm release")}</button>
      </div>
    </OpsDialog>}
  </section>
}

function OwnerContent() {
  const { session, retry: refreshSession } = useSession()
  const { pathname } = useLocation()
  const { result, retry } = useResource<OwnedFacility[]>(ownerPath)
  // Photo changes keep the editor open, so they reload the cards only when it closes.
  const stale = useRef(false)
  const refresh = () => { stale.current = true }
  const [editing, setEditing] = useState<OwnedFacility | 'new' | null>(null)
  const [notice, setNotice] = useState('')
  // The venue page links here with ?edit=<id> to open that venue's form at once.
  const [query, setQuery] = useSearchParams()
  const linked = result.status === 'ready' ? result.data.find(venue => venue.id === query.get('edit')) : undefined
  const open = editing ?? linked ?? null
  function close() {
    setEditing(null)
    if (query.has('edit')) setQuery({}, { replace: true })
  }
  const approved = session.status === 'authenticated' && session.user.owner_status === 'APPROVED'
  const isCalendar = pathname === '/owner/calendar'
  const isFacilities = pathname === '/owner/facilities'
  const title = isCalendar ? 'Calendar' : isFacilities ? 'My fields' : 'Overview'
  const overview = approved && !isCalendar && !isFacilities
  const reservations = useResource<BookingPage>(overview ? '/owner/bookings/?period=upcoming&page_size=1' : null)
  const openMatches = useResource<ResultPage<Match>>(overview ? '/owner/matches/?status=OPEN&page_size=1' : null)
  const requests = useResource<{ id: string }[]>(overview ? '/owner/tournaments/?pending=1' : null)
  const waiting = requests.result.status === 'ready' ? requests.result.data.length : 0

  return <>
    <div className="page-intro business-intro"><h1>{t(title)}</h1>
      <p className="muted">{isCalendar ? t("Publish times, adjust available slots and manage offline blocks.") : t("Manage your venues, verification and schedules.")}</p></div>
    {session.status === 'authenticated' && session.user.owner_status && !approved && <div className="message verification-banner">
      <div><ReviewStatus status={session.user.owner_status} /> <span>{t("Owner verification is required for scheduling. You can still prepare facility drafts.")}</span></div>
      <Link className="button button-primary" to="/verification">{t("Verification")}</Link>
      <button className="button button-outline" type="button" onClick={refreshSession}>{t("Refresh status")}</button>
    </div>}
    {notice && <p className="message" role="status">{t(notice)}</p>}
    {waiting > 0 && <div className="message verification-banner">
      <span>{tf("Tournament requests waiting for your answer: {0}", waiting)}</span>
      <Link className="button button-primary" to="/owner/tournaments">{t("Review requests")}</Link>
    </div>}
    {result.status === 'loading' && <Feedback title={t("Loading your facilities…")} />}
    {result.status === 'error' && <Feedback title={t("Could not load your facilities")} error>
      <p>{result.error.message}</p><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
    </Feedback>}
    {result.status === 'ready' && (isCalendar ? <VenueSchedule venues={result.data} approved={approved} /> : <>
      {!isFacilities && <div className={`metric-grid ${approved ? 'metric-grid-reservations' : ''}`}>
        {([
          ['Total facilities', result.data.length],
          ['Live venues', approved ? result.data.filter(item => item.is_active && item.verification_status === 'APPROVED').length : 0],
          ['Pending review', result.data.filter(item => item.verification_status === 'PENDING').length],
        ] as const).map(([label, value]) => <div className="surface metric" key={label}><span>{t(label)}</span><strong>{value}</strong></div>)}
        {approved && <Link className="surface metric metric-link" to="/owner/bookings">
          <span>{t("Upcoming reservations")}</span>
          <strong>{reservations.result.status === 'ready' ? reservations.result.data.count : '—'}</strong>
          {reservations.result.status === 'error' && <small>{t("Count unavailable")}</small>}
        </Link>}
        {approved && <Link className="surface metric metric-link" to="/owner/matches">
          <span>{t("Open matches")}</span>
          <strong>{openMatches.result.status === 'ready' ? openMatches.result.data.count : '—'}</strong>
          {openMatches.result.status === 'error' && <small>{t("Count unavailable")}</small>}
        </Link>}
      </div>}
      <section className="surface workspace-panel">
        <div className="section-heading"><h2>{t("My fields")}</h2><button className="button button-primary" onClick={() => leaveSafely(() => { setNotice(''); setEditing('new') })}>{t("Add field")}</button></div>
        {open && <FacilityForm key={open === 'new' ? 'new' : open.id} venue={open === 'new' ? null : open} cancel={() => { close(); if (stale.current) { stale.current = false; retry() } }} changed={refresh} done={message => {
          setNotice(message); close(); retry()
        }} />}
        <FieldCards venues={result.data} edit={venue => leaveSafely(() => setEditing(venue))} />
      </section>
      {!isFacilities && approved && <Statistics />}
    </>)}
  </>
}

export function OwnerPage() {
  const { pathname } = useLocation()
  return <BusinessLayout role="OWNER"><OwnerContent key={pathname} /></BusinessLayout>
}
