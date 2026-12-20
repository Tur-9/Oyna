import type { FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Feedback } from '../../shared/Feedback'
import { Field, RequestError } from '../../shared/Form'
import { dateTime, t, tf } from '../../shared/i18n'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import { useSession } from '../accounts/Session'
import { PlayerAccess } from '../bookings/History'

type Game = {
  id: string
  title: string
  facility_name: string
  facility_id: string
  starts_at: string
  capacity: number
  player_count: number
  open: boolean
  joined?: boolean
  host?: boolean
}

function GameCards({ games }: { games: Game[] }) {
  if (!games.length) return <p className="muted">{t("No player matches to show.")}</p>
  return <div className="venue-grid">{games.map(game => <article key={game.id} className="surface detail-panel">
    <h3><Link className="text-link" to={`/player-games/${game.id}`}>{game.title}</Link></h3>
    <p>{game.facility_name} · {dateTime(game.starts_at)}</p>
    <p className="muted">{tf("{0} of {1} players", game.player_count, game.capacity)}</p>
  </article>)}</div>
}

export function PlayerGamesPage() {
  const { session } = useSession()
  const { result, retry } = useResource<Game[]>('/player-games/')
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
  const navigate = useNavigate()
  const { result, retry } = useResource<{
    games: Game[]
    bookings: { id: string; facility_name: string; starts_at: string }[]
  }>('/me/player-games/')
  const mutation = useMutation()

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    const response = await mutation.submit<Game>('/me/player-games/', {
      booking_id: fields.get('booking'), title: fields.get('title'), capacity: Number(fields.get('capacity')),
    })
    if (response) navigate(`/player-games/${response.data.id}`)
  }

  if (result.status === 'loading') return <Feedback title={t("Loading matches…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load matches")} error>
    <RequestError error={result.error} /><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  return <section className="booking-shell">
    <h1>{t("Host a match")}</h1>
    {result.data.bookings.length ? <form className="surface detail-panel auth-form" onSubmit={event => void create(event)}>
      <p>{t("Use a confirmed reservation you made. Joining does not collect money.")}</p>
      <Field label={t("Confirmed reservation")}>{id => <select id={id} name="booking" required>
        {result.data.bookings.map(booking => <option key={booking.id} value={booking.id}>
          {booking.facility_name} · {dateTime(booking.starts_at)}
        </option>)}
      </select>}</Field>
      <Field label={t("Match title")}>{id => <input id={id} name="title" required maxLength={100} />}</Field>
      <Field label={t("Player capacity including you")}>{id => <input id={id} name="capacity" type="number" defaultValue={10} min={2} max={30} required />}</Field>
      <button type="submit" className="button button-primary" disabled={mutation.busy}>{t("Publish player match")}</button>
      <RequestError error={mutation.error} />
    </form> : <p className="muted">{t("Make a confirmed reservation to host a match.")} <Link className="text-link" to="/facilities?listing=online">{t("Find a venue")}</Link></p>}
    <h2>{t("My hosted matches")}</h2>
    <GameCards games={result.data.games} />
  </section>
}

export function HostPlayerGamePage() {
  return <PlayerAccess><HostWorkspace /></PlayerAccess>
}

export function PlayerGameDetailPage() {
  const { id } = useParams()
  const { session } = useSession()
  const endpoint = `/player-games/${id}/`
  const { result, retry } = useResource<Game>(endpoint)
  const mutation = useMutation()
  async function act(action: string) { if (await mutation.submit(endpoint + action + '/', {})) retry() }
  if (result.status === 'loading') return <Feedback title={t("Loading matches…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load matches")} error>
    <RequestError error={result.error} /><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  const game = result.data
  return <section className="booking-shell">
    <Link className="text-link" to="/player-games">{t("Player matches")}</Link>
    <div className="surface detail-panel">
      <h1>{game.title}</h1>
      <p><Link className="text-link" to={`/facilities/${game.facility_id}`}>{game.facility_name}</Link> · {dateTime(game.starts_at)}</p>
      <p>{tf("{0} of {1} players", game.player_count, game.capacity)}</p>
      <p>{game.open ? t("Joining does not collect money.") : t("This player match is closed.")}</p>
      {game.open && session.status === 'anonymous' && <Link className="button button-outline" to="/login" state={{ returnTo: `/player-games/${id}` }}>{t("Sign in")}</Link>}
      {session.status === 'authenticated' && session.user.role === 'PLAYER' && game.open && (
        <button type="button" className="button button-primary" disabled={mutation.busy} onClick={() => void act(game.host ? 'cancel' : game.joined ? 'leave' : 'join')}>
          {t(game.host ? "Cancel player match" : game.joined ? "Leave match" : "Join match")}
        </button>
      )}
      <RequestError error={mutation.error} />
    </div>
  </section>
}
