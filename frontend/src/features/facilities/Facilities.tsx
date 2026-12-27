import { counted, numberLocale, t, tf } from '../../shared/i18n'
import { HomeCommunity } from '../community/HomeCommunity'
import { MatchPreview } from '../matches/Discovery'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { money } from '../../shared/almaty'
import { Feedback, LocationPin } from '../../shared/Feedback'
import { RequestError } from '../../shared/Form'
import { useResource } from '../../shared/useResource'
import { HomeHero } from './HomeHero'
import { QuickStart } from './QuickStart'
import { extraKeys, phone, Search, searchKeys } from './Search'
import type { Facility, Page, Sport } from './types'

import { Arrow } from '../../shared/Arrow'
import { PitchLine, Reveal } from '../../shared/motion'
import { Photo } from '../../shared/Photo'
import { coverFor, isIllustrative, VenueImage } from '../../shared/VenueImage'

const CatalogMap = lazy(() => import('./CatalogMap'))

export function VenueRate({ venue }: { venue: Facility }) {
  return <p className="venue-price">
    {venue.hourly_price_kzt === null
      ? <span>{t("Ask the venue for prices")}</span>
      : <>{money(venue.hourly_price_kzt)} <span>{t("base / hour")}</span></>}
  </p>
}

export function VenueRating({ venue }: { venue: Facility }) {
  // A catalog page cached before ratings existed has none.
  if (!venue.rating) return null
  const { average, count, demo } = venue.rating
  if (average === null) return <p className="venue-rating muted">{t("No reviews yet")}</p>
  return <p className="venue-rating">
    <strong>★ {new Intl.NumberFormat(numberLocale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(average)}</strong>
    <span className="muted">{counted(count, 'review', 'reviews')}</span>
    {demo && <span className="pill pill-pending">{t("DEMO")}</span>}
  </p>
}

function FacilityCard({ venue, date, priority, catalogBack, featured = false }: { venue: Facility; date: string | null; priority: boolean; catalogBack?: string; featured?: boolean }) {
  const to = `/facilities/${venue.id}${date ? `?date=${encodeURIComponent(date)}` : ''}`
  const cover = coverFor(venue)
  const football = venue.sports.some(sport => sport.slug === 'football')
  return (
    <article className={`venue-card ${featured ? 'venue-card-featured' : ''}`}>
      <Link to={to} state={{ catalogBack }} tabIndex={-1} aria-hidden="true" className="venue-image">
        <VenueImage url={cover} priority={priority} large={featured} />
        {!venue.is_sample && isIllustrative(cover) && <span className="gallery-note">{t("Illustrative photo")}</span>}
      </Link>
      <div className="venue-body">
        <div className="venue-title">
          <h3>{venue.name}</h3>
          <Link className="round-link" to={to} state={{ catalogBack }} aria-label={tf(football ? "View pitch: {0}" : "View venue: {0}", venue.name)}><Arrow /></Link>
        </div>
        <VenueRate venue={venue} />
        <VenueRating venue={venue} />
        <p className="venue-address"><LocationPin /> <span>{t(venue.city.name)} · {venue.address}</span></p>
        <p className="venue-meta"><span>{venue.sports.map(sport => t(sport.name)).join(' · ')}</span>
          {venue.is_sample && <span className="sample-tag">{t("Sample venue")}</span>}</p>
      </div>
    </article>
  )
}

function VenueList({ params, featured = false }: { params: URLSearchParams; featured?: boolean }) {
  const candidate = Number(params.get('page') ?? '1')
  const page = Number.isSafeInteger(candidate) && candidate > 0 ? candidate : 1
  const search = new URLSearchParams()
  for (const key of searchKeys) {
    const value = params.get(key)
    if (value) search.set(key, value)
  }
  search.set('page', String(page))
  // The home page leads with football; every other sport is one tap away in the sport list above.
  if (featured) search.set('sport', 'football')
  const { result, retry } = useResource<Page>(`/facilities/?${search}`)
  const filtered = searchKeys.some((key) => params.has(key) && key !== 'sort')
  function pageLink(index: number) {
    const query = new URLSearchParams(params)
    if (index === 1) query.delete('page')
    else query.set('page', String(index))
    return `/facilities${query.size ? '?' + query : ''}`
  }
  if (result.status === 'error') {
    return (
      <Feedback title={t("Could not load venues")} error>
        {result.error.status === 400 ? <RequestError error={result.error} /> : <p>{result.error.message}</p>}
        {result.error.status !== 400 && <button className="button button-outline" onClick={retry}>{t("Try again")}</button>}
        {filtered && <Link className="button button-outline" to="/facilities">{t("Clear filters")}</Link>}
        {page > 1 && <Link className="button button-outline" to={pageLink(1)}>{t("First page")}</Link>}
      </Feedback>
    )
  }
  if (result.status === 'loading') {
    return (
      <div role="status">
        <span className="sr-only">{t("Loading venues…")}</span>
        <div className={featured ? "venue-stage" : "venue-grid"} aria-hidden="true">
          {[1, 2, 3].map((item) => <div className="skeleton" key={item}><div /><span /><span /></div>)}
        </div>
      </div>
    )
  }
  const { next, previous, count } = result.data
  // The home page shows three venues; those with a photograph of their own come first.
  const ownPhoto = (venue: Facility) => Boolean(venue.cover_photo_url && !isIllustrative(venue.cover_photo_url))
  const results = featured
    ? [...result.data.results].sort((a, b) => Number(ownPhoto(b)) - Number(ownPhoto(a))).slice(0, 3)
    : result.data.results
  if (results.length === 0) {
    return <Feedback title={t("No venues to show")}>
      <p>{filtered ? t("No venues match these filters. Try a different date, price, or search term.") : t("There are no published facilities at the moment. Check back later.")}</p>
      {filtered && <Link className="button button-outline" to="/facilities">{t("Clear filters")}</Link>}
    </Feedback>
  }
  return (
    <>
      {!featured && <p className="result-count" role="status">{counted(count, 'venue', 'venues')}</p>}
      {featured
        ? <Reveal kind="wipe" className="venue-stage">{results.map(venue => <FacilityCard key={venue.id} venue={venue} date={null} priority={false} featured />)}</Reveal>
        : <div className="venue-grid">{results.map((venue, index) => <FacilityCard key={venue.id} venue={venue} date={params.get('date')} priority={index < 2} catalogBack={pageLink(page)} />)}</div>}
      {!featured && (previous || next) && <nav className="pagination" aria-label={t("Catalog pages")}>
        {previous && <Link className="button button-outline" to={pageLink(page - 1)}>{t("Previous")}</Link>}
        <span>{t("Page")} {page}</span>
        {next && <Link className="button button-outline" to={pageLink(page + 1)}>{t("Next")}</Link>}
      </nav>}
    </>
  )
}

export function CatalogPage() {
  const [params] = useSearchParams()
  const sports = useResource<Sport[]>('/sports/?listed=true')
  const location = useLocation()
  const results = useRef<HTMLElement>(null)
  const mapView = params.get('view') === 'map'
  const listParams = new URLSearchParams(params)
  listParams.delete('view')
  const listUrl = `/facilities${listParams.size ? `?${listParams}` : ''}`
  const mapParams = new URLSearchParams(listParams)
  mapParams.delete('page')
  mapParams.set('view', 'map')
  useEffect(() => {
    if (location.state?.focusCatalogResults && window.matchMedia('(max-width: 768px)').matches) {
      results.current?.focus({ preventScroll: true })
    }
  }, [location])
  const [expanded, setExpanded] = useState(() => extraKeys.some(key => params.has(key)) && !phone())
  const formKey = JSON.stringify(searchKeys.map(key => params.get(key)))
  return (
    <section className="catalog">
      <header className="photo-head photo-head-catalog">
        <Photo name="street" className="photo-head-image" priority />
        <div className="photo-head-copy"><h1>{t("Sports venues")}</h1>
          <p>{t("Compare sports venues, hourly prices and available times.")}</p></div>
      </header>
      <SportChips params={params} sports={sports} />
      <Search key={formKey} params={params} sports={sports} expanded={expanded} setExpanded={setExpanded} />
      <section ref={results} tabIndex={-1} aria-labelledby="catalog-venue-heading" className="catalog-results">
        <h2 id="catalog-venue-heading" className="sr-only">{t("Venue results")}</h2>
        <nav className="booking-tabs venue-view-switch" aria-label={t("Catalog view")}>
          <Link to={listUrl} aria-current={mapView ? undefined : 'page'}>{t("List")}</Link>
          <Link to={`/facilities?${mapParams}`} aria-current={mapView ? 'page' : undefined}>{t("Map")}</Link>
        </nav>
        {mapView
          ? <Suspense fallback={<p className="muted" role="status">{t("Loading map…")}</p>}><CatalogMap params={params} listUrl={listUrl} /></Suspense>
          : <VenueList params={params} />}
      </section>
      {!mapView && (!params.get('sport') || params.get('sport') === 'football') && <MatchPreview />}
    </section>
  )
}

export function HomePage({ showOwnerCta }: { showOwnerCta: boolean }) {
  const params = new URLSearchParams()
  return (
    <div className="home bleed">
      <HomeHero />
      <div className="home-flow">
        <PitchLine />
        <section className="home-section home-venues" aria-labelledby="home-venues-title">
          <div className="home-inner">
            <QuickStart />
            <div className="section-heading">
              <h2 id="home-venues-title">{t("Football pitches")}</h2>
              <Link className="text-link" to="/facilities">{t("All venues")}<Arrow diagonal /></Link>
            </div>
            <VenueList params={params} featured />
          </div>
        </section>
        <section className="home-section home-matches">
          <div className="home-inner">
            <MatchPreview stage />
          </div>
        </section>
        <HomeCommunity />
      </div>
      <section className="final-call">
        <Photo name="floodlight" className="final-call-image" />
        <div className="final-call-copy">
          <h2><span>{t("Stop watching.")}</span> <span>{t("Time to play.")}</span></h2>
          <div className="action-row">
            <Link className="button button-primary button-large" to="/facilities?listing=online">{t("Book a pitch")}<Arrow /></Link>
            <Link className="button button-ghost button-large" to="/community/players">{t("Find teammates")}</Link>
          </div>
        </div>
      </section>
      {showOwnerCta && <section className="owner-cta">
        <div><h2>{t("Own a sports venue?")}</h2><p>{t("Create an Oyna venue owner account.")}</p></div>
        <Link className="button button-forest" to="/register?role=owner">{t("Create owner account")}<Arrow /></Link>
      </section>}
    </div>
  )
}

function SportChips({ params, sports }: { params: URLSearchParams; sports: ReturnType<typeof useResource<Sport[]>> }) {
  if (sports.result.status === 'error') return null
  // Keeps its height while loading, so the search below does not jump.
  if (sports.result.status === 'loading') return <div className="chips chips-loading" aria-hidden="true" />
  const current = params.get('sport') ?? ''
  const link = (sport: string) => {
    const query = new URLSearchParams(params)
    query.delete('page')
    if (sport) query.set('sport', sport)
    else query.delete('sport')
    if (sport && sports.result.status === 'ready' && !sports.result.data.some(item => 'has_formats' in item && item.slug === sport && item.has_formats)) query.delete('game_format')
    return query.size ? `/facilities?${query}` : '/facilities'
  }
  return <nav className="chips" aria-label={t('Browse sports')}>
    <Link to={link('')} aria-current={current ? undefined : 'true'}>{t("All sports")}</Link>
    {sports.result.data.map(sport => <Link key={sport.slug} to={link(sport.slug)} aria-current={current === sport.slug ? 'true' : undefined}>{t(sport.name)}</Link>)}
  </nav>
}
