import { Link, useSearchParams } from 'react-router-dom'
import { almatyDate, almatyToday, displayDay, localTime } from '../../shared/almaty'
import { Arrow } from '../../shared/Arrow'
import { Reveal } from '../../shared/motion'
import { counted, t } from '../../shared/i18n'
import { useResource } from '../../shared/useResource'
import { Lineup } from '../matches/MatchUI'
import type { Match, ResultPage } from '../matches/types'
import { DayStrip } from './DayStrip'
import type { Facility, Lookup } from './types'

const order = ['football', 'padel', 'basketball', 'tennis', 'volleyball', 'badminton']
const rank = (slug: string) => { const index = order.indexOf(slug); return index < 0 ? order.length : index }
const matchDay = (match: Match) => almatyDate(new Date(match.starts_at))

/** City and day are optional; tapping a sport is the whole search. */
export function QuickStart() {
  const sports = useResource<Lookup[]>('/sports/')
  const cities = useResource<Lookup[]>('/cities/')
  const [params, setParams] = useSearchParams()
  const known = params.get('city') ?? ''
  const city = cities.result.status === 'ready' && !cities.result.data.some(item => item.slug === known) ? '' : known
  const wanted = params.get('date') ?? ''
  const day = /^\d{4}-\d{2}-\d{2}$/.test(wanted) && wanted >= almatyToday() ? wanted : ''
  const choose = (key: 'city' | 'date', value: string) => setParams(previous => {
    const next = new URLSearchParams(previous)
    if (value) next.set(key, value)
    else next.delete(key)
    return next
  }, { replace: true, preventScrollReset: true })
  const place = new URLSearchParams()
  if (city) place.set('city', city)
  const when = new URLSearchParams(place)
  if (day) when.set('date', day)
  const venues = useResource<ResultPage<Facility>>(`/facilities/?page_size=100&${when}`).result
  const matches = useResource<ResultPage<Match>>(`/matches/?page_size=100&${place}`).result

  // Counts come from one page of results; if a filter ever returns more than that, no number is shown.
  const all = venues.status === 'ready' && !venues.data.next ? venues.data.results : undefined
  const count = (sport: string) => all ? counted(all.filter(venue => venue.sports.some(item => item.slug === sport)).length, 'venue', 'venues') : ''
  const open = matches.status === 'ready' && !matches.data.next ? matches.data.results : undefined
  const perDay = (date: string) => {
    const total = open?.filter(match => matchDay(match) === date).length
    return total ? counted(total, 'match', 'matches') : ''
  }
  const next = matches.status === 'ready' ? matches.data.results.find(match => !day || matchDay(match) === day) : undefined
  const link = (sport: string) => {
    const query = new URLSearchParams(when)
    query.set('sport', sport)
    return `/facilities?${query}`
  }
  return <div className="quick" id="start" tabIndex={-1}>
    <div className="quick-head">
      <h2 id="quick-title"><span className="text-gradient">{t("What do we play?")}</span></h2>
      <div className="segmented" role="group" aria-label={t("Where do we play?")}>
        <button type="button" aria-pressed={!city} onClick={() => choose('city', '')}>{t("All cities")}</button>
        {cities.result.status === 'ready' && cities.result.data.map(item =>
          <button type="button" key={item.slug} aria-pressed={city === item.slug} onClick={() => choose('city', item.slug)}>{t(item.name)}</button>)}
      </div>
    </div>
    {sports.result.status === 'error' && <p className="message message-error" role="alert">{t("Filter options could not load.")} <button type="button" className="text-link" onClick={sports.retry}>{t("Retry options")}</button></p>}
    <Reveal kind="lines" className="stage">
      <nav className="sport-tiles" aria-label={t('Browse sports')}>
        {sports.result.status === 'ready' && [...sports.result.data].sort((a, b) => rank(a.slug) - rank(b.slug)).map(sport => sport.slug === 'football'
          ? <Link key={sport.slug} to={link(sport.slug)} className="sport-football">
              <span className="sport-name">{t(sport.name)}</span>
              <span className="sport-count">{count(sport.slug)}</span>
              <img src="/art/photo/ball-720.webp" alt="" width="720" height="720" loading="lazy" decoding="async" />
              <span className="round-link" aria-hidden="true"><Arrow /></span>
            </Link>
          : <Link key={sport.slug} to={link(sport.slug)} className="sport-tile">
              {order.includes(sport.slug) && <img src={`/art/photo/court-${sport.slug}-1280.webp`} alt="" width="1280" height="800" loading="lazy" decoding="async" />}
              <span className="sport-name">{t(sport.name)}</span>
              <span className="sport-count">{count(sport.slug)}</span>
            </Link>)}
      </nav>
      {next
        ? <Link className="stage-widget" to={`/matches/${next.id}`}>
            <span>{t("Open match")}</span>
            <strong>{localTime(next.starts_at)}</strong>
            <span>{displayDay(matchDay(next))}</span>
            <Lineup match={next} />
            <span>{counted(next.remaining_places, 'places left', 'places left')}</span>
          </Link>
        : matches.status === 'ready' && <p className="stage-widget"><span>{t("No open matches")}</span></p>}
      <DayStrip value={day} onChange={value => choose('date', value)} label={t("Day")} anyLabel={t("Any day")} note={perDay} />
    </Reveal>
  </div>
}
