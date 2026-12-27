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
import { VenueRate } from './Facilities'
import { coverFor, isIllustrative, VenueImage } from '../../shared/VenueImage'
import { DemoNotice } from '../bookings/DemoNotice'
import { amenityFlags, fieldTypes, surfaces } from './types'
import type { Calendar, Detail } from './types'

const MapCanvas = lazy(() => import('./MapCanvas').then(module => ({ default: module.MapCanvas })))

function Gallery({ detail }: { detail: Detail }) {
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
  if (venue.game_formats.length) rows.push(['Game format', venue.game_formats.join(', ')])
  if (venue.max_players) rows.push(['Maximum players', String(venue.max_players)])
  const extras = amenityFlags.filter(([flag]) => venue[flag]).map(([, label]) => t(label))
  if (extras.length) rows.push(['Facilities on site', extras.join(', ')])
  if (!rows.length) return null
  return <>
    <h3>{t("Field characteristics")}</h3>
    <dl className="booking-facts">{rows.map(([label, value]) => <div key={label}><dt>{t(label)}</dt><dd>{value}</dd></div>)}</dl>
  </>
}

function Schedule({ id, date }: { id: string; date: string }) {
  // Polling shows other people's holds and bookings without reloading the page.
  const { result, retry } = useResource<Calendar>(`/facilities/${id}/availability/?date=${encodeURIComponent(date)}`, 5000)
  const [selected, select] = useState<string | null>(null)
  if (result.status === 'loading') return <p className="schedule-notice muted" role="status">{t("Loading times…")}</p>
  if (result.status === 'error') return <Feedback title={t("Schedule unavailable")} error>
    <p>{Object.values(result.error.fields).flat().map(validateMessage).join(' ') || result.error.message}</p>
    <button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  const slots = result.data.slots
  const selection = slots.find(slot => slot.id === selected && slot.bookable)
  if (!slots.length) return <p className="schedule-notice muted" role="status">{t("No published times for this date. Try another day.")}</p>
  return <>
    <div className="slot-grid" aria-label={t("Published times")}>
      {slots.map(slot => <button key={slot.id} type="button" className="slot-choice" disabled={!slot.bookable} aria-pressed={selection?.id === slot.id} onClick={() => select(slot.id === selected ? null : slot.id)}>
        <strong><SlotTime slot={slot} /></strong><SlotStatus state={slot.availability} />
      </button>)}
    </div>
    {selection && <div className="selection-card" role="status">
      <strong><SlotTime slot={selection} /> · {money(selection.total_price_kzt)}</strong>
      <p>{selection.duration_minutes} {t("minutes selected.")}</p>
      <Link className="button button-primary" to={`/facilities/${id}/reserve?date=${date}&slot=${selection.id}`}>{t("Review reservation")}</Link>
    </div>}
  </>
}

export function FacilityDetailPage() {
  const { id } = useParams()
  const { state } = useLocation()
  const [params, setParams] = useSearchParams()
  const date = calendarDay(params.get('date'))
  const { result, retry } = useResource<Detail>(id ? `/facilities/${encodeURIComponent(id)}/` : null)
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
      </div>
      <div><VenueRate venue={venue} />{venue.demo_price && <small className="muted">{t("Demo price set by Oyna for testing")}</small>}</div>
    </div>
    <div className="detail-grid">
      <Gallery key={venue.id} detail={venue} />
      <section className="surface detail-panel availability-panel" aria-labelledby="availability-title">
        <div className="availability-head"><h2 id="availability-title">{t("Book on Oyna")}</h2>
          {venue.opens_at && venue.closes_at && <p className="muted">{t("Daily hours ·")} {venue.opens_at}–{venue.closes_at}</p>}</div>
        {!venue.online_booking ? <>
          <p>{t("This venue has not published any time slots on Oyna yet.")}</p>
          <Link className="button button-outline" to="/facilities?listing=online">{t("Find other bookable venues")}</Link>
        </> : <>
          {venue.demo_booking && <DemoNotice />}
          <BookingSteps current={1} />
          <DayStrip value={date} onChange={chooseDay} label={t("Day")} />
          <DateControl date={date} onChange={chooseDay} />
          <Schedule key={`${venue.id}-${date}`} id={venue.id} date={date} />
        </>}
      </section>
      <div className="detail-flow">
        <section className="surface detail-panel">
          <h2>{t("About the venue")}</h2>
          <p className="muted preserve-lines">{venue.description || t("A venue description has not been provided.")}</p>
          <Characteristics venue={venue} />
          <h3>{t("Amenities")}</h3>
          {venue.amenities.length
            ? <ul className="amenities">{venue.amenities.map((amenity, index) => <li key={index}>{amenity}</li>)}</ul>
            : <p className="muted">{t("Amenities have not been listed.")}</p>}
          {venue.source_note && <p className="muted">{venue.source_note}</p>}
          {!venue.online_booking && venue.source_url && <a className="text-link" href={venue.source_url} target="_blank" rel="noopener noreferrer">{t("Venue website (new tab)")}</a>}
        </section>
        <Location detail={venue} />
        {venue.has_operator && <FacilityReviewLink id={venue.id} />}
        {venue.has_operator && venue.sports.some(sport => sport.slug === 'football') && <MatchPreview facilityId={venue.id} />}
      </div>
    </div>
  </div>
}
