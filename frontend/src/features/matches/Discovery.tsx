import { counted, t, validateMessage } from '../../shared/i18n'
import type { FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { almatyDate, almatyToday, displayDay, localTime, money } from '../../shared/almaty'
import { Arrow } from '../../shared/Arrow'
import { Feedback } from '../../shared/Feedback'
import { Field } from '../../shared/Form'
import { Reveal } from '../../shared/motion'
import { Photo } from '../../shared/Photo'
import { useResource } from '../../shared/useResource'
import { BookingSkeleton } from '../bookings/BookingUI'
import { useSession } from '../accounts/Session'
import { Lineup, MatchCard, MatchPagination, SandboxNotice } from './MatchUI'
import { GameCards } from './PlayerGames'
import { formats } from './PlayerGameForm'
import type { Game } from './PlayerGameForm'
import type { Match, ResultPage } from './types'
import { RoleNotice } from '../accounts/RoleNotice'

export function MatchPreview({ facilityId, stage = false }: { facilityId?: string; stage?: boolean }) {
  const suffix = facilityId ? `&facility_id=${facilityId}` : ''
  const { result } = useResource<ResultPage<Match>>(`/matches/?page_size=3${suffix}`)
  return <section className={`match-preview ${stage ? 'match-preview-stage' : ''}`}>
    <div className="section-heading"><h2>{t("Open matches")}</h2>
      <Link className="text-link" to={`/matches${facilityId ? `?facility_id=${facilityId}` : ''}`}>{t("Browse matches")}<Arrow diagonal /></Link>
    </div>
    <div className={stage ? 'stage match-preview-body' : undefined}>
      {stage && <div className="photo-card">
        <Photo name="aerial" sizes="(max-width: 900px) 100vw, 50vw" />
        <p className="glass-note">{t("Short of players? Take a place in a five-a-side match. It goes ahead when all ten places are paid.")}</p>
      </div>}
      {result.status === 'loading' && <p className="sr-only" role="status">{t("Loading open matches…")}</p>}
      {result.status === 'ready' && result.data.results.length > 0 && <Reveal kind="rows" className="fixture-list">
        {result.data.results.map(match => <Link to={`/matches/${match.id}`} key={match.id} className="fixture">
          <span className="fixture-time"><strong>{localTime(match.starts_at)}</strong><span>{displayDay(almatyDate(new Date(match.starts_at)))}</span></span>
          <span className="fixture-name"><strong>{match.title}</strong><span>{match.facility_name} · {t("5 vs 5")}</span></span>
          <span className="fixture-fill"><Lineup match={match} /><span>{counted(match.remaining_places, 'places left', 'places left')}</span></span>
          <span className="fixture-price"><strong>{money(match.price_per_player_kzt)}</strong> <span>{t("/ player")}</span></span>
          <span className="round-link" aria-hidden="true"><Arrow /></span>
        </Link>)}
      </Reveal>}
      {result.status === 'ready' && !result.data.results.length && <p className="match-preview-empty">{t("No open matches")} {facilityId ? t("at this venue") : t("are currently listed")}.</p>}
    </div>
  </section>
}

export function DiscoveryPage() {
  const [params, setParams] = useSearchParams()
  const { session } = useSession()
  const player = session.status === 'authenticated' && session.user.can_book
  const query = new URLSearchParams(params)
  query.delete('city') // Old links may carry a city, which no longer has a control to clear it.
  const { result, retry } = useResource<ResultPage<Match>>(`/matches/?${query}`)
  const gameQuery = new URLSearchParams(query)
  gameQuery.delete('page')
  const games = useResource<Game[]>(`/player-games/?${gameQuery}`, 15000)
  const empty = result.status === 'ready' && games.result.status === 'ready' &&
    !result.data.results.length && !games.result.data.length
  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const next = new URLSearchParams()
    for (const [key, value] of new FormData(event.currentTarget)) if (value) next.set(key, String(value))
    if (params.has('facility_id')) next.set('facility_id', params.get('facility_id')!)
    setParams(next)
  }
  return <section className="match-page">
    <header className="photo-head photo-head-matches">
      <Photo name="cage" className="photo-head-image" priority />
      <div className="photo-head-copy"><h1>{t("Open matches")}</h1>
        <p>{t("Find a football match and reserve a place for yourself.")}</p>
        {(player || session.status === 'anonymous') && <Link className="button button-outline host-match" to="/player-games/host">
          <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round"><path d="M12 5v14M5 12h14" /></svg>
          {t("Host a match")}</Link>}</div>
    </header>
    <RoleNotice />
    <SandboxNotice />
    <form className="search-panel match-filter" onSubmit={filter} aria-label={t("Filter open matches")} key={params.toString()}>
      <Field label={t("Football format")}>{id => <select id={id} name="game_format" defaultValue={params.get('game_format') ?? ''}>
        <option value="">{t("Any format")}</option>
        {formats.map(format => <option key={format}>{format}</option>)}
      </select>}</Field>
      <Field label={t("Match date (Almaty)")}>{id => <input id={id} name="date" type="date" min={almatyToday()} defaultValue={params.get('date') ?? ''} />}</Field>
      <div className="action-row">
        <Link className="button button-outline" to="/matches" onClick={event => event.currentTarget.closest('form')?.reset()}>{t("Reset")}</Link>
        <button className="button button-forest" type="submit">{t("Apply filters")}</button>
      </div>
    </form>
    {result.status === 'loading' && <BookingSkeleton label={t("Loading open matches…")} />}
    {result.status === 'error' && <Feedback title={t("Could not load matches")} error>
      <p>{Object.values(result.error.fields).flat().map(validateMessage).join(' ') || result.error.message}</p>
      <button className="button button-outline" onClick={retry}>{t("Try again")}</button><Link className="button button-outline" to="/matches">{t("Clear filters")}</Link>
    </Feedback>}
    {result.status === 'ready' && result.data.results.length > 0 && <>
      <p className="result-count" role="status">{counted(result.data.count, 'match', 'matches')}</p>
      <div className="match-grid">{result.data.results.map(match => <MatchCard key={match.id} match={match} />)}</div>
      <MatchPagination page={result.data} params={params} />
    </>}
    {games.result.status === 'error' && <Feedback title={t("Could not load matches")} error>
      <button className="button button-outline" onClick={games.retry}>{t("Try again")}</button>
    </Feedback>}
    {games.result.status === 'ready' && games.result.data.length > 0 && <section className="match-players" aria-labelledby="player-matches">
      <h2 id="player-matches">{t("Player matches")}</h2>
      <GameCards games={games.result.data} />
    </section>}
    {empty && <Feedback title={t("No open matches found")}><p>{t("Try a different date or format.")}</p>
      <Link className="button button-outline" to="/matches">{t("Clear filters")}</Link>
    </Feedback>}
  </section>
}
