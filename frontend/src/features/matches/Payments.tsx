import { t } from '../../shared/i18n'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import { almatyDate, displayDay, localTime, money } from '../../shared/almaty'
import { Feedback } from '../../shared/Feedback'
import { useResource } from '../../shared/useResource'
import { useSession } from '../accounts/Session'
import { BookingSkeleton } from '../bookings/BookingUI'
import { MatchBadge, MatchPagination, participationLabels, paymentLabels } from './MatchUI'
import { GameCards } from './PlayerGames'
import type { Game } from './PlayerGameForm'
import type { HistoryParticipation, ResultPage } from './types'
import { RoleNotice } from '../accounts/RoleNotice'

function PlayerGate({ children }: { children: React.ReactNode }) {
  const { session, retry } = useSession()
  if (session.status === 'loading') return <BookingSkeleton label={t("Checking your session…")} />
  if (session.status === 'error') return <Feedback page title={t("Session unavailable")} error><button className="button button-outline" onClick={retry}>{t("Try again")}</button></Feedback>
  if (session.status !== 'authenticated') return <Navigate to="/login" replace />
  if (!session.user.can_book && !session.user.has_history) return <Feedback page title={t("Player account required")} error><RoleNotice /><Link className="button button-outline" to="/profile">{t("My account")}</Link></Feedback>
  return children
}

/** Matches that players host, both joined and run by this player. */
function MyPlayerGames({ games }: { games: ReturnType<typeof useResource<{ games: Game[]; participations: Game[] }>> }) {
  const { result, retry } = games
  if (result.status === 'loading') return <p role="status">{t("Loading matches…")}</p>
  if (result.status === 'error') return <Feedback title={t("Could not load matches")} error>
    <p>{result.error.message}</p><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  return <>
    {result.data.participations.length > 0 && <section className="match-players"><h2>{t("Matches I joined")}</h2><GameCards games={result.data.participations} /></section>}
    {result.data.games.length > 0 && <section className="match-players"><h2>{t("My hosted matches")}</h2><GameCards games={result.data.games} /></section>}
  </>
}

function ParticipationContent() {
  const [params] = useSearchParams()
  const { result, retry } = useResource<ResultPage<HistoryParticipation>>(`/me/participations/?${params}`)
  const games = useResource<{ games: Game[]; participations: Game[] }>(params.has('status') ? null : '/me/player-games/')
  const hasGames = games.result.status === 'ready' && games.result.data.games.length + games.result.data.participations.length > 0
  return <section className="booking-shell match-page">
    <div className="booking-heading"><h1>{t("My matches")}</h1><p className="muted">{t("Track your places and group bookings.")}</p></div>
    <RoleNotice />
    <nav className="booking-tabs" aria-label={t("Participation filters")}>
      <Link to="/participations" aria-current={!params.has('status') ? 'page' : undefined}>{t("All")}</Link>
      {Object.entries(participationLabels).filter(([key]) => key !== 'PENDING_PAYMENT').map(([key, label]) => <Link key={key} to={`?status=${key}`} aria-current={params.get('status') === key ? 'page' : undefined}>{t(label)}</Link>)}
    </nav>
    {!params.has('status') && <MyPlayerGames games={games} />}
    {result.status === 'loading' && <BookingSkeleton label={t("Loading match history…")} compact />}
    {result.status === 'error' && <Feedback title={t("Could not load match history")} error><p>{result.error.message}</p><button className="button button-outline" onClick={retry}>{t("Try again")}</button></Feedback>}
    {result.status === 'ready' && (result.data.results.length ? <>
      <div className="booking-list">{result.data.results.map(entry => <article className="surface participation-card" key={entry.participation_id}>
        <div><div className="action-row"><MatchBadge status={entry.match_status} /><span className="pill">{t(participationLabels[entry.participation_status])}</span></div>
          <h2>{entry.match_title}</h2><p className="muted">{entry.facility_name} · {displayDay(almatyDate(new Date(entry.starts_at)))} · {localTime(entry.starts_at)} {t("Almaty time")}</p>
        </div>
        <div><strong>{entry.payment_status ? money(entry.amount_kzt ?? 0) : t("Free")}</strong>{entry.payment_status && <p className="muted">{t("Mock payment ·")} {t(paymentLabels[entry.payment_status])}</p>}</div>
        <div className="action-row">{entry.booking_id && <Link className="button button-primary" to={`/bookings/${entry.booking_id}`}>{t("Group booking")}</Link>}
          <Link className="button button-outline" to={`/matches/${entry.match_id}`}>{t("Match details")}</Link></div>
      </article>)}</div>
      <MatchPagination page={result.data} params={params} />
    </> : !hasGames && <Feedback title={t("No match participation to show")}><Link className="button button-primary" to="/matches">{t("Browse open matches")}</Link></Feedback>)}
  </section>
}

export function ParticipationPage() {
  return <PlayerGate><ParticipationContent /></PlayerGate>
}
