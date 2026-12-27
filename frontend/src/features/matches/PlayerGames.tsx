import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { localTime, money } from '../../shared/almaty'
import { Feedback } from '../../shared/Feedback'
import { RequestError } from '../../shared/Form'
import { dateTime, t, tf } from '../../shared/i18n'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import { useSession } from '../accounts/Session'
import { PlayerAccess } from '../bookings/History'
import { fieldTypes, levels, paymentMethods, PlayerGameForm, surfaces } from './PlayerGameForm'
import type { Game, JoinAction, ReservationChoice, SeatStatus } from './PlayerGameForm'

const gameStates: Record<Game['state'], string> = {
  OPEN: 'Registration open', FULL: 'Full', CLOSED: 'Registration closed', CANCELLED: 'Cancelled',
  IN_PROGRESS: 'In progress', FINISHED: 'Finished',
}
const seatStates: Record<SeatStatus, string> = {
  CONFIRMED: 'Confirmed', PENDING: 'Pending approval', RESERVE: 'Reserve player', REMOVED: 'Removed by host', LEFT: 'Left',
}
const joinLabels: Record<JoinAction, string> = {
  JOIN: 'Join match', RESERVE: 'Join reserve list', REQUEST: 'Request to join', REQUEST_RESERVE: 'Request a reserve place',
}

function GameCards({ games }: { games: Game[] }) {
  if (!games.length) return <p className="muted">{t("No player matches to show.")}</p>
  return <div className="venue-grid">{games.map(game => <article key={game.id} className="surface detail-panel game-card">
    <span className="pill">{t(gameStates[game.state])}</span>
    <h3><Link className="text-link" to={`/player-games/${game.id}`}>{game.title}</Link></h3>
    <p>{game.facility_name} · {dateTime(game.starts_at)} · {game.game_format}</p>
    <p className="muted">{tf("{0} of {1} players", game.player_count, game.capacity)} · {money(game.player_price_kzt)}</p>
  </article>)}</div>
}

export function PlayerGamesPage() {
  const { session } = useSession()
  const { result, retry } = useResource<Game[]>('/player-games/', 15000)
  return <section>
    <div className="section-heading">
      <h1>{t("Player matches")}</h1>
      {session.status === 'authenticated' && session.user.role === 'PLAYER' &&
        <Link className="button button-primary" to="/player-games/host">{t("Host a match")}</Link>}
    </div>
    {result.status === 'loading' && <p role="status">{t("Loading matches…")}</p>}
    {result.status === 'error' && <Feedback title={t("Could not load matches")} error>
      <RequestError error={result.error} /><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
    </Feedback>}
    {result.status === 'ready' && <GameCards games={result.data} />}
  </section>
}

function HostWorkspace() {
  const { result, retry } = useResource<{
    games: Game[]; participations: Game[]; bookings: ReservationChoice[]
  }>('/me/player-games/')
  if (result.status === 'loading') return <Feedback title={t("Loading matches…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load matches")} error>
    <RequestError error={result.error} /><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  return <section className="booking-shell game-workspace">
    <h1>{t("Host a match")}</h1>
    <PlayerGameForm bookings={result.data.bookings} />
    <h2>{t("My hosted matches")}</h2>
    <GameCards games={result.data.games} />
    <h2>{t("Matches I joined")}</h2>
    <GameCards games={result.data.participations} />
  </section>
}

export function HostPlayerGamePage() {
  return <PlayerAccess><HostWorkspace /></PlayerAccess>
}

function MatchManagement({ game, act, busy }: {
  game: Game; act: (action: string, body?: object) => Promise<void>; busy: boolean
}) {
  const [confirm, setConfirm] = useState(false)
  const invite = new URL(`/player-games/${game.id}`, window.location.origin)
  if (game.invite_code) invite.searchParams.set('invite', game.invite_code)
  return <>
    {game.invite_code && <FieldInvite value={invite.href} />}
    {game.roster?.length ? <ul className="game-roster">{game.roster.map(seat =>
      <li key={seat.id}>
        <span><strong>{seat.display_name}</strong> <span className="muted">{t(seatStates[seat.status])}</span></span>
        {game.can_manage && <div className="action-row">
          {seat.status === 'PENDING' &&
            <button type="button" className="button button-outline" disabled={busy || !seat.can_approve}
              onClick={() => void act('approve', { seat_id: seat.id })}>{t("Approve player")}</button>}
          <button type="button" className="button button-outline" disabled={busy}
            onClick={() => void act('remove', { seat_id: seat.id })}>{t("Remove player")}</button>
        </div>}
      </li>)}</ul> : <p className="muted">{t("No players have requested a place yet.")}</p>}
    {game.can_manage && <div className="action-row">
      <button type="button" className="button button-outline" disabled={busy || (!game.open && !game.can_reopen)}
        onClick={() => void act(game.open ? 'close' : 'reopen')}>{t(game.open ? "Close registration" : "Reopen registration")}</button>
      <button type="button" className="button button-outline" disabled={busy} onClick={() => setConfirm(!confirm)}>{t("Cancel player match")}</button>
    </div>}
    {game.can_manage && !game.open && !game.can_reopen && <p className="muted">{t("Edit the signup deadline before reopening registration.")}</p>}
    {confirm && game.can_manage && <div className="message">
      <p>{t("Cancel the match for participants? You can manage the venue reservation separately.")}</p>
      <button type="button" className="button button-danger" disabled={busy} onClick={() => void act('cancel')}>{t("Confirm match cancellation")}</button>
    </div>}
    {game.booking_id && <Link className="text-link" to={`/bookings/${game.booking_id}`}>{t("View reservation")}</Link>}
  </>
}

function FieldInvite({ value }: { value: string }) {
  const [copied, setCopied] = useState(false)
  return <div className="game-invite">
    <label>{t("Invitation link")}<input readOnly type="url" value={value} onFocus={event => event.currentTarget.select()} /></label>
    <button type="button" className="button button-outline" onClick={() => {
      void navigator.clipboard?.writeText(value).then(() => setCopied(true), () => setCopied(false))
    }}>{t(copied ? "Copied" : "Copy invitation link")}</button>
  </div>
}

export function PlayerGameDetailPage() {
  const { id } = useParams()
  const [params] = useSearchParams()
  const invite = params.get('invite')
  const query = invite ? '?' + new URLSearchParams({ invite }) : ''
  const { session } = useSession()
  const endpoint = `/player-games/${id}/`
  const [editing, setEditing] = useState(false)
  const { result, retry } = useResource<Game>(endpoint + query, editing ? 0 : 8000)
  const mutation = useMutation()
  async function act(action: string, body = {}) {
    if (await mutation.submit(endpoint + action + '/' + query, body)) retry()
  }
  if (result.status === 'loading') return <Feedback title={t("Loading matches…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load matches")} error>
    <RequestError error={result.error} /><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  const game = result.data
  const joinLabel = game.join_action ? joinLabels[game.join_action] : null
  const seat = game.seat_status
  const hasSeat = seat === 'CONFIRMED' || seat === 'RESERVE' || seat === 'PENDING'
  return <section className="booking-shell game-workspace">
    <Link className="text-link" to="/player-games">{t("Player matches")}</Link>
    <div className="surface detail-panel game-details">
      <span className="pill">{t(gameStates[game.state])}</span>
      <h1>{game.title}</h1>
      <p><Link className="text-link" to={`/facilities/${game.facility_id}`}>{game.facility_name}</Link> · {dateTime(game.starts_at)}–{localTime(game.ends_at)}</p>
      <p>{[game.game_format, t(game.competitive ? "Competitive" : "Friendly"), game.field_type && t(fieldTypes[game.field_type]),
        game.surface && t(surfaces[game.surface]), game.skill && t(levels[game.skill])].filter(Boolean).join(' · ')}</p>
      <dl className="booking-facts">
        <div><dt>{t("Players")}</dt><dd>{tf("{0} of {1} players", game.player_count, game.capacity)}</dd></div>
        <div><dt>{t("Free places")}</dt><dd>{game.free_count}</dd></div>
        <div><dt>{t("Reserve players")}</dt><dd>{game.reserve_count} / {game.reserve_capacity}</dd></div>
        <div><dt>{t("Venue cost")}</dt><dd>{money(game.field_cost_kzt)}</dd></div>
        <div><dt>{t("Per player")}</dt><dd>{money(game.player_price_kzt)} · {t(paymentMethods[game.payment_method])}</dd></div>
        {game.signup_deadline && <div><dt>{t("Signup deadline (Almaty)")}</dt><dd>{dateTime(game.signup_deadline)}</dd></div>}
        {game.cancellation_deadline && <div><dt>{t("Participation cancellation deadline (Almaty)")}</dt><dd>{dateTime(game.cancellation_deadline)}</dd></div>}
      </dl>
      {game.host_share_kzt !== null && game.host && <p>{t("Host share")} {money(game.host_share_kzt)}</p>}
      {game.comment && <p className="preserve-lines">{game.comment}</p>}
      {game.state === 'FULL' && <p className="muted">{t(
        game.reserve_count < game.reserve_capacity ? "Regular places are full. Reserve places are available." :
          "Registration is closed because all places are filled.",
      )}</p>}
      {game.open && <p className="muted">{t("Cash and transfers are arranged with the host. Oyna does not collect them.")}</p>}
      {seat && seat !== 'LEFT' && <p role="status">{t(seatStates[seat])}</p>}
      {joinLabel && session.status === 'anonymous' && <Link className="button button-outline" to="/login" state={{ returnTo: `/player-games/${id}${query}` }}>{t("Sign in")}</Link>}
      {session.status === 'authenticated' && session.user.role === 'PLAYER' && !game.host &&
        (hasSeat || joinLabel) && (
          <button type="button" className="button button-primary" disabled={mutation.busy || (hasSeat && !game.can_leave)}
            onClick={() => void act(hasSeat ? 'leave' : 'join')}>
            {hasSeat ? t("Leave match") : joinLabel && t(joinLabel)}
          </button>
        )}
      {game.host && <MatchManagement game={game} act={act} busy={mutation.busy} />}
      <RequestError error={mutation.error} />
    </div>
    {game.can_manage && <button type="button" className="button button-outline"
      onClick={() => setEditing(!editing)}>{t(editing ? "Close editor" : "Edit match")}</button>}
    {game.can_manage && editing && <PlayerGameForm game={game} saved={() => { setEditing(false); retry() }} />}
  </section>
}
