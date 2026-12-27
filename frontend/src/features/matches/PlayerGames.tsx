import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { almatyDate, displayDay, localTime, money } from '../../shared/almaty'
import { Feedback } from '../../shared/Feedback'
import { RequestError } from '../../shared/Form'
import { counted, dateTime, t, tf } from '../../shared/i18n'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import { OpsDialog } from '../operations/Controls'
import { Countdown, MatchCutoff, SandboxNotice, useMatchClock } from './MatchUI'
import { useSession } from '../accounts/Session'
import { PlayerAccess } from '../bookings/History'
import { PitchPlaces } from './PitchPlaces'
import { InviteFriends } from '../community/Friends'
import { PlayerDots } from './PlayerDots'
import { fieldTypes, levels, paymentMethods, PlayerGameForm, surfaces } from './PlayerGameForm'
import type { Game, JoinAction, ReservationChoice, SeatStatus } from './PlayerGameForm'
import { RoleNotice } from '../accounts/RoleNotice'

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

export function GameCards({ games }: { games: Game[] }) {
  if (!games.length) return <p className="muted">{t("No player matches to show.")}</p>
  return <div className="venue-grid">{games.map(game => <article key={game.id} className="surface game-card">
    <div className="game-card-top">
      <div className="game-card-when"><strong>{localTime(game.starts_at)}</strong><span>{displayDay(almatyDate(new Date(game.starts_at)))}</span></div>
      <span className={`pill ${game.state === 'OPEN' ? '' : 'pill-pending'}`}>{t(gameStates[game.state])}</span>
    </div>
    <div>
      <h3><Link to={`/player-games/${game.id}`}>{game.title}</Link></h3>
      <p className="muted">{game.facility_name} · {game.game_format}</p>
    </div>
    <PlayerDots game={game} />
    <div className="game-card-foot">
      <span>{tf("{0} of {1} players", game.player_count, game.capacity)}</span>
      <strong>{money(game.player_price_kzt)}</strong>
    </div>
  </article>)}</div>
}

function HostWorkspace() {
  const { result, retry } = useResource<{
    games: Game[]; participations: Game[]; bookings: ReservationChoice[]; mock_payments: boolean; demo_booking: boolean
  }>('/me/player-games/')
  if (result.status === 'loading') return <Feedback title={t("Loading matches…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load matches")} error>
    <RequestError error={result.error} /><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  return <section className="booking-shell game-workspace">
    <h1>{t("Host a match")}</h1>
    <PlayerGameForm bookings={result.data.bookings} mockPayments={result.data.mock_payments} demoBooking={result.data.demo_booking} />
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
  const { session: viewer } = useSession()
  const mayPlay = viewer.status === 'authenticated' && viewer.user.can_play
  const invite = new URL(`/player-games/${game.id}`, window.location.origin)
  if (game.invite_code) invite.searchParams.set('invite', game.invite_code)
  return <>
    {game.invite_code && <FieldInvite value={invite.href} />}
    {game.roster?.length ? <ul className="game-roster">{game.roster.map(seat =>
      <li key={seat.id}>
        <span><strong>{seat.display_name}</strong> <span className="muted">{t(seatStates[seat.status])}{seat.paid && ` · ${t("Paid")}`}</span></span>
        {game.can_manage && <div className="action-row">
          {seat.status === 'PENDING' && mayPlay &&
            <button type="button" className="button button-outline" disabled={busy || !seat.can_approve}
              onClick={() => void act('approve', { seat_id: seat.id })}>{t("Approve player")}</button>}
          <button type="button" className="button button-outline" disabled={busy}
            onClick={() => void act('remove', { seat_id: seat.id })}>{t("Remove player")}</button>
        </div>}
      </li>)}</ul> : <p className="muted">{t("No players have requested a place yet.")}</p>}
    {game.can_manage && <div className="action-row">
      {(game.open || mayPlay) && <button type="button" className="button button-outline" disabled={busy || (!game.open && !game.can_reopen)}
        onClick={() => void act(game.open ? 'close' : 'reopen')}>{t(game.open ? "Close registration" : "Reopen registration")}</button>}
      <button type="button" className="button button-outline" disabled={busy} onClick={() => setConfirm(!confirm)}>{t("Cancel player match")}</button>
    </div>}
    {game.can_manage && mayPlay && !game.open && !game.can_reopen && <p className="muted">{t("Edit the signup deadline before reopening registration.")}</p>}
    {confirm && game.can_manage && <div className="message">
      <p>{t(game.own_venue ? "Cancel the match for participants? The time on your field becomes free again." : "Cancel the match for participants? You can manage the venue reservation separately.")}</p>
      <button type="button" className="button button-danger" disabled={busy} onClick={() => void act('cancel')}>{t("Confirm match cancellation")}</button>
    </div>}
    {game.booking_id && <Link className="text-link" to={game.own_venue ? `/owner/bookings?facility_id=${game.facility_id}` : `/bookings/${game.booking_id}`}>{t("View reservation")}</Link>}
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
  const [paying, setPaying] = useState(false)
  // The spot chosen on the pitch, kept while the place is being paid for.
  const [place, setPlace] = useState<number>()
  const now = useMatchClock(undefined)
  async function act(action: string, body = {}) {
    if (await mutation.submit(endpoint + action + '/' + query, body)) setPaying(false)
    // Read again after a refusal too: somebody may have taken the spot.
    retry()
  }
  if (result.status === 'loading') return <Feedback title={t("Loading matches…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load matches")} error>
    <RequestError error={result.error} /><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  const game = result.data
  const spotTaken = place !== undefined && game.players.some(item => item.place === place)
  const joinLabel = game.join_action ? joinLabels[game.join_action] : null
  const seat = game.seat_status
  const hasSeat = seat === 'CONFIRMED' || seat === 'RESERVE' || seat === 'PENDING'
  const paidOnline = game.payment_method === 'ONLINE' && game.player_price_kzt > 0
  const cutoff = game.signup_deadline ?? game.starts_at
  const canJoinHere = session.status === 'authenticated' && session.user.can_book && !game.host && !hasSeat && game.join_action === 'JOIN'
  const pick = game.can_move ? { label: t("Move here"), busy: mutation.busy, run: (spot: number) => void act('place', { place: spot }) }
    : canJoinHere ? { label: t("Join here"), busy: mutation.busy, run: (spot: number) => {
      if (!paidOnline) return void act('join', { place: spot })
      setPlace(spot)
      setPaying(true)
    } } : undefined
  return <section className="booking-shell game-workspace">
    <Link className="text-link back-link" to="/matches">{t("All open matches")}</Link>
    <div className="booking-heading">
      <div className="action-row"><span className="pill">{t(gameStates[game.state])}</span>
        <span className="pill">{[game.game_format, t(game.competitive ? "Competitive" : "Friendly"), game.field_type && t(fieldTypes[game.field_type]),
          game.surface && t(surfaces[game.surface]), game.skill && t(levels[game.skill])].filter(Boolean).join(' · ')}</span></div>
      <h1>{game.title}</h1>
      <p className="muted">{dateTime(game.starts_at)}–{localTime(game.ends_at)} · {game.facility_name}</p>
    </div>
    {paidOnline && <SandboxNotice />}
    <div className="checkout-grid match-detail-grid">
      <section className="surface detail-panel match-pitch-panel">
        <div className="section-heading"><h2>{t("Player places")}</h2><span className="pill">{tf("{0}-player match", game.capacity)}</span></div>
        <PitchPlaces label={tf("{0} of {1} players", game.players.length, game.capacity)} pick={pick}
          places={Array.from({ length: game.capacity }, (_, index) => {
            const found = game.players.find(item => item.place === index + 1)
            return found ? { ...found, state: 'joined' } : null
          })} />
        <ul className="match-legend"><li><span className="legend-paid" /> {t("Joined")}</li><li><span className="legend-free">+</span> {t("Unallocated")}</li></ul>
        <div className="match-card-line"><strong>{tf("{0} of {1} players", game.players.length, game.capacity)}</strong><span className="muted">{counted(game.free_count, 'places left', 'places left')}</span></div>
        <progress className="match-progress" aria-label={tf("{0} of {1} players", game.players.length, game.capacity)} max={game.capacity} value={game.players.length} />
        <Link className="text-link table-link" to={`/facilities/${game.facility_id}`}>{game.facility_name}</Link>
      </section>
      <section className="surface checkout-summary" aria-label={t("Your place")}>
        <h2>{t("Your place")}</h2>
        <div className="checkout-line"><span>{t("Per player")}</span><strong>{money(game.player_price_kzt)}</strong></div>
        <div className="match-cutoff">
          <span className="eyebrow">{t("REGISTRATION CUTOFF")}</span>
          {game.open && <Countdown cutoff={cutoff} now={now} />}
          <small className="muted"><MatchCutoff instant={cutoff} /></small>
        </div>
        {game.state === 'FULL' && <p className="muted">{t(
          game.reserve_count < game.reserve_capacity ? "Regular places are full. Reserve places are available." :
            "Registration is closed because all places are filled.",
        )}</p>}
        {game.open && <p className="muted">{t(paidOnline ? "You pay for your place with a mock payment when you join. No real money is charged." :
          "Cash and transfers are arranged with the host. Oyna does not collect them.")}</p>}
        {game.seat_payment && <p className="message" role="status">{tf(game.seat_payment === 'PAID' ? "Mock payment of {0} received." : "Mock payment of {0} returned.", money(game.seat_paid_kzt ?? 0))}</p>}
        {seat && seat !== 'LEFT' && <p className="message" role="status">{t(seatStates[seat])}</p>}
        <RoleNotice />
        {joinLabel && session.status === 'anonymous' && <Link className="button button-primary" to="/login" state={{ returnTo: `/player-games/${id}${query}` }}>{t("Sign in to join")}</Link>}
        {session.status === 'authenticated' && !game.host &&
          (hasSeat || (session.user.can_book && joinLabel)) && (
            <button type="button" className={`button ${hasSeat ? 'button-outline' : 'button-primary'}`} disabled={mutation.busy || (hasSeat && !game.can_leave)}
              onClick={() => {
                setPlace(undefined)
                if (!hasSeat && paidOnline) setPaying(true)
                else void act(hasSeat ? 'leave' : 'join')
              }}>
              {hasSeat ? t("Leave match") : joinLabel && t(joinLabel)}
            </button>
          )}
        {(!paying || spotTaken) && <RequestError error={mutation.error} />}
      </section>
    </div>
    {game.can_invite && <InviteFriends endpoint={`${endpoint}invite/`} playing={game.players.map(item => item.profile_id)} />}
    <div className="surface detail-panel game-details">
      <dl className="booking-facts">
        <div><dt>{t("Reserve players")}</dt><dd>{game.reserve_count} / {game.reserve_capacity}</dd></div>
        {!game.own_venue && <div><dt>{t("Venue cost")}</dt><dd>{money(game.field_cost_kzt)}</dd></div>}
        <div><dt>{t("Payment method")}</dt><dd>{t(paymentMethods[game.payment_method])}</dd></div>
        {game.signup_deadline && <div><dt>{t("Signup deadline (Almaty)")}</dt><dd>{dateTime(game.signup_deadline)}</dd></div>}
        {game.cancellation_deadline && <div><dt>{t("Participation cancellation deadline (Almaty)")}</dt><dd>{dateTime(game.cancellation_deadline)}</dd></div>}
      </dl>
      {game.host_share_kzt !== null && game.host && <p>{t("Host share")} {money(game.host_share_kzt)}</p>}
      {game.comment && <p className="preserve-lines">{game.comment}</p>}
      {game.host && <MatchManagement game={game} act={act} busy={mutation.busy} />}
    </div>
    {paying && !spotTaken && <OpsDialog title={t("Mock payment checkout")} close={() => setPaying(false)} pending={mutation.busy}>
      <SandboxNotice />
      <p>{game.title} · {t("Per player")} <strong>{money(game.player_price_kzt)}</strong></p>
      <RequestError error={mutation.error} />
      <div className="action-row game-review-actions">
        <button type="button" className="button button-primary" data-dialog-initial disabled={mutation.busy}
          onClick={() => void act('join', { outcome: 'success', amount_kzt: game.player_price_kzt, place })}>{tf("Pay {0}", money(game.player_price_kzt))}</button>
        <button type="button" className="button button-outline" disabled={mutation.busy}
          onClick={() => void act('join', { outcome: 'failure', amount_kzt: game.player_price_kzt, place })}>{t("Simulate failure")}</button>
        <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => setPaying(false)}>{t("Cancel")}</button>
      </div>
    </OpsDialog>}
    {game.can_manage && session.status === 'authenticated' && session.user.can_play && <button type="button" className="button button-outline"
      onClick={() => setEditing(!editing)}>{t(editing ? "Close editor" : "Edit match")}</button>}
    {game.can_manage && editing && <PlayerGameForm game={game} saved={() => { setEditing(false); retry() }} />}
  </section>
}
