import { t, tf, validateMessage } from '../../shared/i18n'
import { FacilityReviewLink } from '../reviews/FacilityReviewLink'
import { MatchPreview } from '../matches/Discovery'
import { lazy, Suspense, useId, useState } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { calendarDay, money } from '../../shared/almaty'
import { Feedback, LocationPin } from '../../shared/Feedback'
import { useResource } from '../../shared/useResource'
import { BookingSteps } from '../bookings/BookingSteps'
import { DateControl, SlotStatus, SlotTime } from './Calendar'
import { DayStrip } from './DayStrip'
import { VenueRate, VenueRating } from './Facilities'
import { coverFor, isIllustrative, VenueImage } from '../../shared/VenueImage'
import { DemoNotice } from '../bookings/DemoNotice'
import { amenityFlags, fieldTypes, surfaces } from './types'
import { MAX_SLOTS, slotRun } from './slots'
import type { Slot, Calendar, Detail, Sport } from './types'
import { useOwnVenue } from './useOwnVenue'
import { RoleNotice } from '../accounts/RoleNotice'
import { useSession } from '../accounts/Session'

const MapCanvas = lazy(() => import('./MapCanvas').then(module => ({ default: module.MapCanvas })))

export function Gallery({ detail }: { detail: Detail }) {
  const [index, setIndex] = useState(0)
  const photos = detail.photos.length ? detail.photos : [{ url: coverFor(detail), alt_text: '', credit: null }]
  const photo = photos[index] ?? photos[0]
  return <div className="gallery" role="group" aria-label={t("Venue gallery")}>
    <div className="gallery-main">
      <VenueImage key={photo.url} url={photo.url} alt={detail.is_sample ? t(photo.alt_text) : photo.alt_text} priority large />
      {isIllustrative(photo.url) && <span className="gallery-note">{t("Illustrative photo")}</span>}
      {photos.length > 1 && <span className="gallery-count" aria-live="polite">{index + 1} / {photos.length}</span>}
    </div>
    {photo.credit && <p className="venue-photo-credit">
      {photo.alt_text} {' · '}{t("Photo by")} <a href={photo.credit.source_url} target="_blank" rel="noopener noreferrer">{photo.credit.author}</a>
      {' · '}<a href={photo.credit.license_url} target="_blank" rel="noopener noreferrer">{photo.credit.license}</a>
    </p>}
    {photos.length > 1 && <div className="gallery-strip">
      {photos.map((item, number) => <button key={number} className="gallery-thumb" type="button" onClick={() => setIndex(number)} aria-label={tf("Show image {0}: {1}", number + 1, detail.is_sample ? t(item.alt_text) : item.alt_text)} aria-pressed={index === number}>
        <VenueImage url={item.url} />
      </button>)}
    </div>}
  </div>
}

function Location({ detail }: { detail: Detail }) {
  const [mapVisible, setMapVisible] = useState(false)
  const mapId = useId()
  const latitude = detail.latitude
  const longitude = detail.longitude
  const hasCoordinates = !detail.is_sample && latitude !== null && longitude !== null
  return <section className="surface detail-panel location-panel">
    <h2>{t("Location")}</h2>
    <p className="muted"><LocationPin /> {detail.address} · {t(detail.city.name)}</p>
    {hasCoordinates ? <>
      <div className="action-row">
        <button type="button" className="button button-outline" aria-expanded={mapVisible} aria-controls={mapId}
          onClick={() => setMapVisible(visible => !visible)}>{t(mapVisible ? "Hide map" : "Show map")}</button>
        <a className="text-link" href={`https://www.openstreetmap.org/?mlat=${latitude}&mlon=${longitude}#map=16/${latitude}/${longitude}`} target="_blank" rel="noopener noreferrer">{t("Open map (new tab)")}</a>
      </div>
      <div id={mapId} className="venue-location-map" hidden={!mapVisible}>
        {mapVisible && <Suspense fallback={<p role="status" className="muted">{t("Loading map…")}</p>}>
          <MapCanvas pins={[{ id: detail.id, name: detail.name, latitude, longitude }]} selectedId={detail.id} />
        </Suspense>}
      </div>
    </> : <p className="muted">{t("Map coordinates unavailable")}</p>}
  </section>
}

function Characteristics({ venue }: { venue: Detail }) {
  const rows: [string, string][] = []
  if (venue.field_type) rows.push(['Field type', t(fieldTypes[venue.field_type])])
  if (venue.surface) rows.push(['Surface', t(surfaces[venue.surface])])
  if (venue.length_m && venue.width_m) rows.push(['Dimensions', `${venue.length_m} × ${venue.width_m} ${t("m")}`])
  const sports = useResource<Sport[]>('/sports/')
  const formats = sports.result.status === 'ready' && sports.result.data.some(sport => sport.has_formats && venue.sports.some(own => own.slug === sport.slug))
  if (formats && venue.game_formats.length) rows.push(['Game format', venue.game_formats.join(', ')])
  if (venue.max_players) rows.push(['Maximum players', String(venue.max_players)])
  const extras = amenityFlags.filter(([flag]) => venue[flag]).map(([, label]) => t(label))
  if (extras.length) rows.push(['Facilities on site', extras.join(', ')])
  if (!rows.length) return null
  return <>
    <h3>{t("Field characteristics")}</h3>
    <dl className="booking-facts">{rows.map(([label, value]) => <div key={label}><dt>{t(label)}</dt><dd>{value}</dd></div>)}</dl>
  </>
}

// Tapping next to the run extends it, tapping either end shrinks it, anything else starts over.
function toggle(chosen: Slot[], slot: Slot): string[] {
  const ids = chosen.map(item => item.id)
  if (ids[0] === slot.id) return ids.slice(1)
  if (ids[ids.length - 1] === slot.id) return ids.slice(0, -1)
  if (chosen.length && chosen.length < MAX_SLOTS) {
    if (chosen[chosen.length - 1].ends_at === slot.starts_at) return [...ids, slot.id]
    if (slot.ends_at === chosen[0].starts_at) return [slot.id, ...ids]
  }
  return [slot.id]
}

function Schedule({ id, date }: { id: string; date: string }) {
  const { session } = useSession()
  // Organizers and admins may look at the times but not take them.
  const viewOnly = session.status === 'authenticated' && !session.user.can_play
  // Polling shows other people's holds and bookings without reloading the page.
  const { result, retry } = useResource<Calendar>(`/facilities/${id}/availability/?date=${encodeURIComponent(date)}`, 5000)
  const [selected, select] = useState<string[]>([])
  if (result.status === 'loading') return <p className="schedule-notice muted" role="status">{t("Loading times…")}</p>
  if (result.status === 'error') return <Feedback title={t("Schedule unavailable")} error>
    <p>{Object.values(result.error.fields).flat().map(validateMessage).join(' ') || result.error.message}</p>
    <button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  const slots = result.data.slots
  // Keeps the leading run that is still free, in case someone else takes an hour meanwhile.
  const chosen = slotRun(slots, selected[0], selected.length)
  const first = chosen[0]
  const last = chosen[chosen.length - 1]
  const hours = chosen.reduce((sum, slot) => sum + slot.duration_minutes, 0)
  const total = chosen.reduce((sum, slot) => sum + slot.total_price_kzt, 0)
  if (!slots.length) return <p className="schedule-notice muted" role="status">{t("No published times for this date. Try another day.")}</p>
  return <>
    {viewOnly ? <RoleNotice /> : <p className="muted">{t("For several hours, tap neighbouring times one after another.")}</p>}
    <div className="slot-grid" aria-label={t("Published times")}>
      {slots.map(slot => <button key={slot.id} type="button" className="slot-choice" disabled={viewOnly || !slot.bookable} aria-pressed={chosen.includes(slot)} onClick={() => select(toggle(chosen, slot))}>
        <strong><SlotTime slot={slot} /></strong><SlotStatus state={slot.availability} />
      </button>)}
    </div>
    {first && <div className="selection-card" role="status">
      <strong><SlotTime slot={{ starts_at: first.starts_at, ends_at: last.ends_at }} /> · {money(total)}</strong>
      <p>{hours} {t("minutes selected.")}</p>
      <Link className="button button-primary" to={`/facilities/${id}/reserve?date=${date}&slot=${first.id}${chosen.length > 1 ? `&count=${chosen.length}` : ''}`}>{t("Review reservation")}</Link>
    </div>}
  </>
}

function ManageVenue({ id }: { id: string }) {
  return <section className="surface detail-panel availability-panel" aria-labelledby="availability-title">
    <div className="availability-head"><h2 id="availability-title">{t("This is your venue")}</h2></div>
    <p className="muted">{t("You cannot book your own venue. Add an offline booking in your workspace.")}</p>
    <div className="action-row">
      <Link className="button button-primary" to={`/owner/facilities?edit=${id}`}>{t("Edit")}</Link>
      <Link className="button button-outline" to={`/owner/bookings?facility_id=${id}`}>{t("Manage bookings")}</Link>
      <Link className="button button-outline" to={`/owner/calendar?facility=${id}`}>{t("Calendar")}</Link>
      <Link className="button button-outline" to={`/owner/pricing?venue=${id}`}>{t("Pricing")}</Link>
    </div>
  </section>
}

export function FacilityDetailPage() {
  const { id } = useParams()
  const { state } = useLocation()
  const [params, setParams] = useSearchParams()
  const date = calendarDay(params.get('date'))
  const { result, retry } = useResource<Detail>(id ? `/facilities/${encodeURIComponent(id)}/` : null)
  const ownership = useOwnVenue(id)
  if (result.status === 'loading') return <div className="detail-loading" role="status">
    <p>{t("Loading venue…")}</p><div className="skeleton" aria-hidden="true"><div /><span /><span /></div>
  </div>
  if (result.status === 'error') return <Feedback page title={result.error.status === 404 ? t("Venue not found") : t("Venue unavailable")} error>
    <p>{result.error.status === 404 ? t("This venue may have been moved or unpublished.") : result.error.message}</p>
    {result.error.status !== 404 && <button className="button button-outline" onClick={retry}>{t("Try again")}</button>}
    <Link className="button button-outline" to="/facilities">{t("Back to venues")}</Link>
  </Feedback>
  const venue = result.data
  const catalogBack = typeof state?.catalogBack === 'string' && state.catalogBack.startsWith('/facilities?')
    ? state.catalogBack : '/facilities'
  const chooseDay = (day: string) => setParams({ date: day }, { state })
  return <div className="facility-detail">
    <Link className="text-link back-link" to={catalogBack}>{t("All venues")}</Link>
    <div className="detail-heading">
      <div>
        <h1>{venue.name}</h1>
        <div className="detail-tags">{venue.sports.map(sport => <span className="pill" key={sport.slug}>{t(sport.name)}</span>)}{venue.is_sample && <span className="pill pill-pending">{t("Sample venue")}</span>}</div>
        <p className="venue-address"><LocationPin /> {t(venue.city.name)} · {venue.address}</p>
        <VenueRating venue={venue} />
      </div>
      <div><VenueRate venue={venue} />{venue.demo_price && <small className="muted">{t("Demo price set by Oyna for testing")}</small>}</div>
    </div>
    <div className="detail-grid">
      <Gallery key={venue.id} detail={venue} />
      {ownership === 'own' ? <ManageVenue id={venue.id} /> : <section className="surface detail-panel availability-panel" aria-labelledby="availability-title">
        <div className="availability-head"><h2 id="availability-title">{t("Book on Oyna")}</h2>
          {venue.opens_at && venue.closes_at && <p className="muted">{t("Daily hours ·")} {venue.opens_at}–{venue.closes_at}</p>}</div>
        {ownership === 'checking' ? <p className="schedule-notice muted" role="status">{t("Loading times…")}</p> : !venue.online_booking ? <>
          <p>{t("This venue has not published any time slots on Oyna yet.")}</p>
          <Link className="button button-outline" to="/facilities?listing=online">{t("Find other bookable venues")}</Link>
        </> : <>
          {venue.demo_booking && <DemoNotice />}
          <BookingSteps current={1} />
          <DayStrip value={date} onChange={chooseDay} label={t("Day")} />
          <DateControl date={date} onChange={chooseDay} />
          <Schedule key={`${venue.id}-${date}`} id={venue.id} date={date} />
        </>}
      </section>}
      <div className="detail-flow">
        <section className="surface detail-panel">
          <h2>{t("About the venue")}</h2>
          <p className="muted preserve-lines">{t(venue.description || "A venue description has not been provided.")}</p>
          <Characteristics venue={venue} />
          <h3>{t("Amenities")}</h3>
          {venue.amenities.length
            ? <ul className="amenities">{venue.amenities.map((amenity, index) => <li key={index}>{amenity}</li>)}</ul>
            : <p className="muted">{t("Amenities have not been listed.")}</p>}
        </section>
        <Location detail={venue} />
        {(venue.has_operator || venue.demo_booking) && <FacilityReviewLink id={venue.id} reportable={venue.has_operator} demo={venue.rating?.demo} />}
        {venue.has_operator && venue.sports.some(sport => sport.slug === 'football') && <MatchPreview facilityId={venue.id} />}
      </div>
    </div>
  </div>
}
