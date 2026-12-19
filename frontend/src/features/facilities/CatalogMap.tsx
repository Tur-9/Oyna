import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Feedback, LocationPin } from '../../shared/Feedback'
import { RequestError } from '../../shared/Form'
import { t, tf } from '../../shared/i18n'
import { useResource } from '../../shared/useResource'
import { VenueImage } from '../../shared/VenueImage'
import { MapCanvas } from './MapCanvas'
import { searchKeys } from './Search'
import type { Facility, Page } from './types'

type LocatedVenue = Facility & { latitude: number; longitude: number }

function LocatedVenues({ venues, count, params }: { venues: LocatedVenue[]; count: number; params: URLSearchParams }) {
  const [selectedId, select] = useState(venues[0].id)
  const selected = venues.find(venue => venue.id === selectedId) ?? venues[0]
  const date = params.get('date')
  const detailUrl = `/facilities/${selected.id}${date ? `?date=${encodeURIComponent(date)}` : ''}`
  const directions = new URLSearchParams({ api: '1', destination: `${selected.latitude},${selected.longitude}` })
  return <div className="venue-map-layout">
    <MapCanvas pins={venues} selectedId={selected.id} onSelect={select} />
    <div className="surface venue-map-sidebar">
      <article className="venue-map-summary">
        {selected.cover_photo_url && <VenueImage url={selected.cover_photo_url} />}
        <div className="venue-map-summary-content">
          <h3>{selected.name}</h3>
          <p className="venue-address"><LocationPin /> <span>{t(selected.city.name)} · {selected.address}</span></p>
          <div className="action-row">
            <Link className="button button-forest" to={detailUrl} state={{ catalogBack: `/facilities?${params}` }}>{t("View venue")}</Link>
            <a className="button button-outline" href={`https://www.google.com/maps/dir/?${directions}`} target="_blank" rel="noopener noreferrer">{t("Get directions")}</a>
          </div>
        </div>
      </article>
      <div className="venue-map-results">
        <h3>{tf("{0} venues on the map", venues.length)}</h3>
        {count > venues.length && <p className="muted">{t("Apply filters to see more venues in a specific area.")}</p>}
        <ul>
          {venues.map(venue => <li key={venue.id}>
            <button type="button" className="venue-map-result" onClick={() => select(venue.id)} aria-pressed={selected.id === venue.id}>
              <LocationPin /><span><strong>{venue.name}</strong><small>{venue.address}</small></span>
            </button>
          </li>)}
        </ul>
      </div>
    </div>
  </div>
}

export default function CatalogMap({ params, listUrl }: { params: URLSearchParams; listUrl: string }) {
  const query = new URLSearchParams({ located: 'true', page_size: '100' })
  for (const key of searchKeys) {
    const value = params.get(key)
    if (value) query.set(key, value)
  }
  const { result, retry } = useResource<Page>(`/facilities/?${query}`)
  if (result.status === 'loading') return <p className="muted" role="status">{t("Loading map…")}</p>
  if (result.status === 'error') return <Feedback title={t("Could not load venues")} error>
    <RequestError error={result.error} />
    <button type="button" className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  const venues = result.data.results.filter((venue): venue is LocatedVenue =>
    venue.latitude !== null && venue.longitude !== null && !venue.is_sample,
  )
  if (venues.length === 0) return <Feedback title={t("No matching venues with a map location")}>
    <Link className="button button-outline" to={listUrl}>{t("Show venue list")}</Link>
  </Feedback>
  return <LocatedVenues key={query.toString()} venues={venues} count={result.data.count} params={params} />
}
