import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { almatyDate, almatyToday, localTime, money, shiftDay } from '../../shared/almaty'
import { Feedback } from '../../shared/Feedback'
import { Field, RequestError } from '../../shared/Form'
import { PrivateGate } from '../../shared/PrivateGate'
import { dateTime, t, tf } from '../../shared/i18n'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import { coverFor, isIllustrative, VenueImage } from '../../shared/VenueImage'
import { useSession, isPlayerRole } from '../accounts/Session'
import { BusinessLayout } from '../business/Business'
import { Gallery } from '../facilities/FacilityDetail'
import { amenityFlags, fieldTypes, surfaces } from '../facilities/types'
import type { Detail, Sport } from '../facilities/types'
import { SandboxNotice } from '../matches/MatchUI'
import { formats } from '../matches/PlayerGameForm'
import { OpsDialog } from '../operations/Controls'

type Tournament = {
  id: string
  name: string
  description: string
  facility_name: string
  organizer_verified: boolean
  facility_id: string
  sport: string
  sport_name: string
  starts_at: string
  ends_at: string
  upcoming: boolean
  state: keyof typeof statuses
  capacity: number
  entry_count: number
  by_teams: boolean
  min_players: number
  entry_fee_kzt: number
  is_private: boolean
  // A private tournament without its password: only the name, sport and state are sent.
  locked?: boolean
  paid_kzt?: number
  game_format: string
  teams?: { id: string; name: string; player_count: number; missing?: number }[]
  my_teams?: { id: string; name: string; registered: boolean; outdated: boolean; paid_kzt: number }[]
  joined?: boolean
  can_manage?: boolean
  can_review?: boolean
  can_edit?: boolean
  organizer_name?: string
  registrants?: string[]
}
type HostVenue = { id: string; name: string; own: boolean; opens_at: string; closes_at: string; sports: { slug: string; name: string }[] }
const statuses = {
  PENDING: 'Awaiting venue approval', OPEN: 'Registration open',
  CLOSED: 'Registration closed', CANCELLED: 'Cancelled',
} as const

function days(row: Tournament) {
  const first = dateTime(row.starts_at, { dateStyle: 'medium' })
  const last = dateTime(row.ends_at, { dateStyle: 'medium' })
  return `${first === last ? first : `${first} – ${last}`} · ${tf("Starts at {0}", localTime(row.starts_at))}`
}

const filled = (row: Tournament) => tf(row.by_teams ? "{0} of {1} teams" : "{0} of {1} players", row.entry_count, row.capacity)
const kind = (row: Tournament) => [t(row.sport_name), row.game_format].filter(Boolean).join(' · ')
const fee = (row: Tournament) => row.entry_fee_kzt
  ? tf(row.by_teams ? "Entry fee {0} per team" : "Entry fee {0}", money(row.entry_fee_kzt)) : t("Free entry")

function TournamentCards({ endpoint }: { endpoint: string }) {
  const { result, retry } = useResource<Tournament[]>(endpoint)
  if (result.status === 'loading') return <Feedback title={t("Loading tournaments…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load tournaments")} error>
    <RequestError error={result.error} /><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  if (!result.data.length) return <p className="muted">{t("No tournaments to show.")}</p>
  return <div className="venue-grid">{result.data.map(tournament => tournament.locked ? <article key={tournament.id} className="surface detail-panel tournament-panel">
    <span className="pill">🔒 {t("By password")}</span>
    <h3><Link className="text-link" to={`/tournaments/${tournament.id}`}>{tournament.name}</Link></h3>
    <p>{t(tournament.sport_name)}</p>
    <Link className="button button-outline" to={`/tournaments/${tournament.id}`}>{t("Enter with password")}</Link>
  </article> : <article key={tournament.id} className="surface detail-panel tournament-panel">
    <div className="detail-tags"><span className="pill">{t(statuses[tournament.state])}</span>
      {tournament.is_private && <span className="pill">🔒 {t("By password")}</span>}</div>
    <h3><Link className="text-link" to={`/tournaments/${tournament.id}`}>{tournament.name}</Link></h3>
    <p>{kind(tournament)} · {tournament.facility_name}</p>
    <p className="muted">{days(tournament)} · {filled(tournament)} · {fee(tournament)}</p>
    <Link className="button button-outline" to={`/tournaments/${tournament.id}`}>{t("View tournament")}</Link>
  </article>)}</div>
}

const seen = (row: Tournament) => ({ venue_id: row.facility_id, sport: row.sport, starts_at: row.starts_at, ends_at: row.ends_at })

function RequestCard({ row, reviewed }: { row: Tournament; reviewed: () => void }) {
  const mutation = useMutation()
  async function act(action: string) { if (await mutation.submit(`/tournaments/${row.id}/${action}/`, action === 'approve' ? seen(row) : {})) reviewed() }
  return <article className="surface detail-panel tournament-panel">
    <h3><Link className="text-link" to={`/tournaments/${row.id}`}>{row.name}</Link></h3>
    <p>{tf("Organizer: {0}", row.organizer_name)}</p>
    <p>{kind(row)} · {row.facility_name}</p>
    <p className="muted">{days(row)} · {filled(row)} · {fee(row)}{row.is_private && ` · 🔒 ${t("By password")}`}</p>
    <div className="action-row">
      <button type="button" className="button button-primary" disabled={mutation.busy} onClick={() => void act('approve')}>{t("Approve and reserve days")}</button>
      <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void act('cancel')}>{t("Decline request")}</button>
    </div>
    <RequestError error={mutation.error} />
  </article>
}

export function TournamentsPage() {
  const { session } = useSession()
  const [params, setParams] = useSearchParams()
  const user = session.status === 'authenticated' ? session.user : null
  const isOwner = Boolean(user?.owner_status)
  const requests = useResource<Tournament[]>(isOwner ? '/owner/tournaments/?pending=1' : null)
  const showRequests = isOwner && params.get('tab') === 'requests'
  const pending = requests.result.status === 'ready' ? requests.result.data : []
  return <section>
    <div className="section-heading"><h1>{t("Tournaments")}</h1>
      {user && (user.organizer_status || user.owner_status) &&
        <Link className="button button-primary" to={user.owner_status ? '/owner/tournaments' : '/organizer/tournaments'}>{t("Create tournament")}</Link>}
      {session.status === 'anonymous' && <Link className="text-link" to="/register?role=organizer">{t("Register as an organizer")}</Link>}
    </div>
    {isOwner && <div className="segmented tournament-tabs">
      <button type="button" aria-pressed={!showRequests} onClick={() => setParams({})}>{t("All tournaments")}</button>
      <button type="button" aria-pressed={showRequests} onClick={() => setParams({ tab: 'requests' })}>{t("Venue requests")}{pending.length > 0 && ` (${pending.length})`}</button>
    </div>}
    {!showRequests && <TournamentCards endpoint="/tournaments/" />}
    {showRequests && requests.result.status === 'loading' && <Feedback title={t("Loading tournaments…")} />}
    {showRequests && requests.result.status === 'error' && <Feedback title={t("Could not load tournaments")} error>
      <RequestError error={requests.result.error} /><button className="button button-outline" onClick={requests.retry}>{t("Try again")}</button>
    </Feedback>}
    {showRequests && requests.result.status === 'ready' && (pending.length
      ? <div className="venue-grid">{pending.map(row => <RequestCard key={row.id} row={row} reviewed={requests.retry} />)}</div>
      : <p className="muted">{t("No requests from organizers.")}</p>)}
  </section>
}

function TournamentForm({ saved, existing }: { saved: () => void; existing?: Tournament }) {
  const venues = useResource<HostVenue[]>('/tournaments/venues/')
  const [facilityId, selectFacility] = useState(existing?.facility_id ?? '')
  const tomorrow = shiftDay(almatyToday(), 1)
  const [first, setFirst] = useState(existing ? almatyDate(new Date(existing.starts_at)) : tomorrow)
  const [last, setLast] = useState(existing ? almatyDate(new Date(existing.ends_at)) : tomorrow)
  const mutation = useMutation()
  const selected = venues.result.status === 'ready' ? venues.result.data.find(venue => venue.id === facilityId) : undefined
  const sports = useResource<Sport[]>('/sports/')
  const all = sports.result.status === 'ready' ? sports.result.data : []
  const others = all.filter(sport => !selected?.sports.some(own => own.slug === sport.slug))
  const [picked, setSport] = useState(existing?.sport ?? '')
  const [byTeams, setByTeams] = useState(existing?.by_teams ?? false)
  // The choice survives a change of venue; before any choice the venue's own first sport applies.
  const sport = picked || selected?.sports[0]?.slug || ''
  const rules = all.find(item => item.slug === sport)
  const teams = Boolean(rules?.team_sport) && byTeams
  const [paid, setPaid] = useState(Boolean(existing?.entry_fee_kzt))
  const [hidden, setHidden] = useState(existing?.is_private ?? false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    const form = event.currentTarget
    const values = {
      name: fields.get('name'), description: fields.get('description'), sport,
      by_teams: teams, game_format: rules?.has_formats ? String(fields.get('game_format') ?? '') : '',
      entry_fee_kzt: paid ? Number(fields.get('entry_fee_kzt')) : 0,
      is_private: hidden, password: hidden && fields.get('password') ? String(fields.get('password')) : undefined,
      venue_id: facilityId, start_date: first, end_date: last, start_time: fields.get('start_time'), capacity: Number(fields.get('capacity')),
    }
    if (existing) {
      if (await mutation.submit(`/tournaments/${existing.id}/`, values, { method: 'PATCH' })) saved()
    } else if (await mutation.submit('/organizer/tournaments/', values, { notice: selected?.own ? 'Tournament created.' : 'Venue approval requested.' })) {
      form.reset()
      selectFacility('')
      saved()
    }
  }

  // The selects take their starting values when first drawn, so an edit waits for the lists.
  if (existing && (venues.result.status === 'loading' || sports.result.status === 'loading')) return <Feedback title={t("Loading tournaments…")} />
  return <form className="surface detail-panel tournament-panel auth-form" onSubmit={event => void submit(event)}>
    <h2>{t(existing ? "Edit tournament" : "Create tournament")}</h2>
    <p>{t(selected?.own ? "A tournament on your own venue is published right away." : existing ? "Changing the venue, days or sport releases the reserved days and sends the tournament back to the venue owner for approval." : "Your tournament is public after the venue owner approves the days.")}</p>
    {venues.result.status === 'error' && <RequestError error={venues.result.error} />}
    {sports.result.status === 'error' && <><RequestError error={sports.result.error} />
      <button type="button" className="text-link" onClick={sports.retry}>{t("Retry sport list")}</button></>}
    {venues.result.status === 'ready' && !venues.result.data.length &&
      <p className="muted">{t("No verified venues accept tournaments yet.")}</p>}
    <Field label={t("Venue")}>{id => <select id={id} value={facilityId} onChange={event => selectFacility(event.currentTarget.value)} required>
      <option value="">{t("Choose a venue")}</option>
      {venues.result.status === 'ready' && venues.result.data.map(venue => <option key={venue.id} value={venue.id}>{venue.name}</option>)}
    </select>}</Field>
    <Field label={t("Sport")}>{id => <select id={id} name="sport" value={sport} onChange={event => setSport(event.currentTarget.value)} required disabled={!selected}>
      {selected && <>
        {existing && !selected.sports.some(own => own.slug === existing.sport) && !others.some(sport => sport.slug === existing.sport) &&
          <option value={existing.sport}>{t(existing.sport_name)}</option>}
        <optgroup label={t("Sports at this venue")}>{selected.sports.map(sport => <option key={sport.slug} value={sport.slug}>{t(sport.name)}</option>)}</optgroup>
        {others.length > 0 && <optgroup label={t("Other sports")}>{others.map(sport => <option key={sport.slug} value={sport.slug}>{t(sport.name)}</option>)}</optgroup>}
      </>}
    </select>}</Field>
    {selected && rules?.has_formats && <Field label={t("Football format")}>{id => <select id={id} name="game_format" defaultValue={existing?.game_format ?? '5x5'}>
      <option value="">{t("Not specified")}</option>
      {formats.map(format => <option key={format}>{format}</option>)}
    </select>}</Field>}
    {selected && rules?.team_sport && <Field label={t("Who registers")}>{id => <select id={id} value={byTeams ? 'teams' : 'players'} onChange={event => setByTeams(event.currentTarget.value === 'teams')}>
      <option value="players">{t("Single players")}</option>
      <option value="teams">{t("Teams")}</option>
    </select>}</Field>}
    <Field label={t("First day")}>{id => <input id={id} type="date" min={existing && first < tomorrow ? first : tomorrow} required value={first} onChange={event => {
      const value = event.currentTarget.value
      setFirst(value)
      if (value > last) setLast(value)
    }} />}</Field>
    <Field label={t("Last day")} help="The venue is booked for these days in full, up to 14 days.">{id => <input id={id} type="date" min={first} max={first ? shiftDay(first, 13) : undefined} required value={last} onChange={event => setLast(event.currentTarget.value)} />}</Field>
    <Field label={t("Tournament start time")} help="Play begins at this time on the first day.">{id => <input id={id} key={facilityId} name="start_time" type="time" required defaultValue={existing ? localTime(existing.starts_at) : selected?.opens_at ?? '10:00'} min={selected?.opens_at} max={selected?.closes_at} />}</Field>
    <Field label={t("Tournament name")}>{id => <input id={id} name="name" required maxLength={120} defaultValue={existing?.name} />}</Field>
    <Field label={t("Description")}>{id => <textarea id={id} name="description" maxLength={1500} defaultValue={existing?.description} />}</Field>
    <Field label={t(teams ? "Number of teams" : "Player capacity")}>{id => <input id={id} key={String(teams)} name="capacity" type="number" min={Math.max(2, existing?.entry_count ?? 0)} max="128" defaultValue={existing && existing.by_teams === teams ? existing.capacity : teams ? 8 : 16} required />}</Field>
    <Field label={t("Participation")}>{id => <select id={id} value={paid ? 'paid' : 'free'} onChange={event => setPaid(event.currentTarget.value === 'paid')}>
      <option value="free">{t("Free")}</option>
      <option value="paid">{t("Paid")}</option>
    </select>}</Field>
    {paid && <Field label={t(teams ? "Entry fee per team, ₸" : "Entry fee, ₸")} help="Collected with a mock payment. No real money is charged.">{id => <input id={id} name="entry_fee_kzt" type="number" min="1" max="1000000" required defaultValue={existing?.entry_fee_kzt || undefined} />}</Field>}
    <Field label={t("Access")}>{id => <select id={id} value={hidden ? 'private' : 'public'} onChange={event => setHidden(event.currentTarget.value === 'private')}>
      <option value="public">{t("Open to everyone")}</option>
      <option value="private">{t("Private, by password")}</option>
    </select>}</Field>
    {hidden && <Field label={t(existing?.is_private ? "New password" : "Password")} help={existing?.is_private ? "Leave empty to keep the current password." : "At least 6 characters. Share it with those you invite."}>{id => <input id={id} name="password" type="text" autoComplete="off" minLength={6} maxLength={64} required={!existing?.is_private} />}</Field>}
    <button className="button button-primary" type="submit" disabled={!selected || sports.result.status !== 'ready' || mutation.busy}>{t(existing ? "Save changes" : selected?.own ? "Create tournament" : "Request venue approval")}</button>
    {mutation.notice && <p role="status">{mutation.notice}</p>}
    <RequestError error={mutation.error} />
  </form>
}

function HostTournaments({ onCreated }: { onCreated?: () => void }) {
  const { session } = useSession()
  const [revision, refresh] = useState(0)
  if (session.status !== 'authenticated') return null
  const approved = [session.user.organizer_status, session.user.owner_status].includes('APPROVED')
  return <>
    {approved
      ? <TournamentForm saved={() => { refresh(value => value + 1); onCreated?.() }} />
      : <div className="message verification-banner"><span>{t("Complete verification to create tournaments.")}</span>
        <Link className="button button-primary" to="/verification">{t("Verification")}</Link></div>}
    <h2>{t("My tournaments")}</h2>
    <TournamentCards key={revision} endpoint="/organizer/tournaments/" />
  </>
}

export function OrganizerTournamentsPage() {
  const { session } = useSession()
  if (session.status === 'loading') return <Feedback title={t("Checking your session…")} />
  if (session.status !== 'authenticated' || !(session.user.organizer_status || session.user.owner_status)) return <Feedback title={t("Organizer account required")}>
    <Link className="button button-outline" to="/register?role=organizer">{t("Register as an organizer")}</Link>
  </Feedback>
  return <section className="booking-shell">
    <h1>{t("Manage tournaments")}</h1>
    <HostTournaments />
  </section>
}

/** Requests waiting for this owner come first, above the long creation form. */
function PendingRequests({ reviewed }: { reviewed: () => void }) {
  const requests = useResource<Tournament[]>('/owner/tournaments/?pending=1')
  if (requests.result.status !== 'ready' || !requests.result.data.length) return null
  return <>
    <h2>{t("Venue requests")} ({requests.result.data.length})</h2>
    <div className="venue-grid">{requests.result.data.map(row => <RequestCard key={row.id} row={row} reviewed={() => { requests.retry(); reviewed() }} />)}</div>
  </>
}

export function OwnerTournamentsPage() {
  const [revision, refresh] = useState(0)
  const { session } = useSession()
  return <BusinessLayout role="OWNER">
    <h1>{t("Tournaments")}</h1>
    {session.status === 'authenticated' && session.user.owner_status === 'APPROVED' &&
      <PendingRequests reviewed={() => refresh(value => value + 1)} />}
    <HostTournaments onCreated={() => refresh(value => value + 1)} />
    <h2>{t("At my venues")}</h2>
    <TournamentCards key={revision} endpoint="/owner/tournaments/" />
  </BusinessLayout>
}

function TournamentVenue({ venue }: { venue: Detail }) {
  const facts: [string, string][] = []
  if (venue.opens_at && venue.closes_at) facts.push(['Working hours', `${venue.opens_at}–${venue.closes_at}`])
  if (venue.field_type) facts.push(['Field type', t(fieldTypes[venue.field_type])])
  if (venue.surface) facts.push(['Surface', t(surfaces[venue.surface])])
  const extras = [...amenityFlags.filter(([flag]) => venue[flag]).map(([, label]) => t(label)), ...venue.amenities]
  return <section className="surface tournament-block" aria-labelledby="tournament-venue">
    <h2 id="tournament-venue">{t("Venue")}</h2>
    <h3><Link className="text-link" to={`/facilities/${venue.id}`}>{venue.name}</Link></h3>
    <p className="muted">{venue.address}</p>
    <Gallery key={venue.id} detail={venue} />
    {facts.length > 0 && <dl className="booking-facts">{facts.map(([label, value]) => <div key={label}><dt>{t(label)}</dt><dd>{value}</dd></div>)}</dl>}
    {extras.length > 0 && <ul className="amenities">{extras.map((extra, index) => <li key={index}>{extra}</li>)}</ul>}
    {venue.latitude !== null && venue.longitude !== null &&
      <a className="text-link" href={`https://www.openstreetmap.org/?mlat=${venue.latitude}&mlon=${venue.longitude}#map=16/${venue.latitude}/${venue.longitude}`} target="_blank" rel="noopener noreferrer">{t("Open map (new tab)")}</a>}
  </section>
}

export function TournamentDetailPage() {
  const { id } = useParams()
  const location = useLocation()
  const { session } = useSession()
  const mayPlay = session.status === 'authenticated' && session.user.can_play
  const endpoint = `/tournaments/${id}/`
  const { result, retry } = useResource<Tournament>(endpoint)
  const facility = useResource<Detail>(result.status === 'ready' && !result.data.locked ? `/facilities/${result.data.facility_id}/` : null)
  const [editing, setEditing] = useState(false)
  const mutation = useMutation()
  const [paying, setPaying] = useState<{ action: 'join' | 'join-team'; team?: string } | null>(null)
  async function act(action: string, team?: string, payment?: { outcome: 'success' | 'failure'; amount_kzt: number }) {
    const body = action === 'approve' && result.status === 'ready' ? seen(result.data) : { ...(team && { team_id: team }), ...payment }
    // The page is out of date after these, so it is read again.
    const failed = ({ code }: { code: string }) => {
      if (code === 'PRICE_CHANGED' || code === 'PASSWORD_REQUIRED') { setPaying(null); retry() }
    }
    if (await mutation.submit(endpoint + action + '/', body, { failed })) { setPaying(null); retry() }
  }
  if (result.status === 'loading') return <Feedback title={t("Loading tournaments…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load tournaments")} error>
    <RequestError error={result.error} /><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  const row = result.data
  if (row.locked) return <div className="tournament-page">
    <Link className="text-link back-link" to="/tournaments">{t("All tournaments")}</Link>
    <section className="surface tournament-block">
      <span className="pill">🔒 {t("By password")}</span>
      <h1>{row.name}</h1>
      <p className="muted">{t(row.sport_name)} · {t(statuses[row.state])}</p>
      {session.status === 'authenticated' && <PrivateGate endpoint={endpoint + 'unlock/'} opened={retry} />}
      {session.status === 'anonymous' && <Link className="button button-primary" to="/login" state={{ returnTo: location.pathname }}>{t("Sign in")}</Link>}
    </section>
  </div>
  const register = (action: 'join' | 'join-team', team?: string) => {
    if (row.entry_fee_kzt) setPaying({ action, team })
    else void act(action, team)
  }
  const paidByMe = row.paid_kzt || row.my_teams?.reduce((sum, team) => sum + team.paid_kzt, 0)
  const upcoming = row.upcoming
  const venue = facility.result.status === 'ready' ? facility.result.data : undefined
  const cover = venue ? venue.photos[0]?.url ?? coverFor(venue) : null
  const first = dateTime(row.starts_at, { dateStyle: 'long' })
  const last = dateTime(row.ends_at, { dateStyle: 'long' })
  return <div className="tournament-page">
    <Link className="text-link back-link" to="/tournaments">{t("All tournaments")}</Link>
    <header className="tournament-hero">
      {facility.result.status !== 'loading' && <VenueImage key={cover} url={cover} priority large />}
      {isIllustrative(cover) && <span className="gallery-note">{t("Illustrative photo")}</span>}
      <div className="tournament-hero-copy">
        <div className="detail-tags">
          <span className="pill">{t(statuses[row.state])}</span>
          <span className="pill">{kind(row)}</span>
          {row.organizer_verified && <span className="pill">✓ {t("Verified organizer")}</span>}
        </div>
        <h1>{row.name}</h1>
        <p>{days(row)} · {row.facility_name}</p>
      </div>
    </header>
    <div className="tournament-layout">
      <aside className="surface tournament-block tournament-aside">
        <dl className="tournament-facts">
          <div><dt>{t("Dates")}</dt><dd>{first === last ? first : `${first} – ${last}`}</dd></div>
          <div><dt>{t("Start")}</dt><dd>{localTime(row.starts_at)}</dd></div>
          <div><dt>{t("Organizer")}</dt><dd>{row.organizer_name}</dd></div>
          <div><dt>{t("Participation")}</dt><dd>{fee(row)}</dd></div>
          {row.is_private && <div><dt>{t("Access")}</dt><dd>🔒 {t("Private, by password")}</dd></div>}
          {row.game_format && <div><dt>{t("Football format")}</dt><dd>{row.game_format}</dd></div>}
          <div><dt>{t(row.by_teams ? "Teams" : "Players")}</dt><dd>{filled(row)}</dd>
            <progress max={row.capacity} value={row.entry_count} aria-label={t(row.by_teams ? "Teams" : "Players")} /></div>
        </dl>
        {Boolean(paidByMe) && <p className="message" role="status">{tf(row.state === 'CANCELLED' ? "Mock payment of {0} returned." : "Mock payment of {0} received.", money(paidByMe ?? 0))}</p>}
        <div className="action-row">
          {row.state === 'OPEN' && upcoming && session.status === 'anonymous' && <Link className="button button-primary" to="/login" state={{ returnTo: location.pathname }}>{t("Sign in")}</Link>}
          {row.state === 'OPEN' && upcoming && !row.by_teams && session.status === 'authenticated' && isPlayerRole(session.user.role) && (row.joined || (session.user.can_play && !row.can_manage)) &&
            <button type="button" className="button button-primary" disabled={mutation.busy} onClick={() => { if (row.joined) void act('leave'); else register('join') }}>{t(row.joined ? "Withdraw entry" : "Enter tournament")}</button>}
          {!row.by_teams && row.joined && row.state === 'PENDING' && upcoming && <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void act('leave')}>{t("Withdraw entry")}</button>}
          {upcoming && row.my_teams?.filter(team => team.registered ? row.state === 'OPEN' || row.state === 'PENDING' : mayPlay && !row.can_manage && row.state === 'OPEN' && !row.joined).map(team =>
            <button key={team.id} type="button" className={`button ${team.registered ? 'button-outline' : 'button-primary'}`} disabled={mutation.busy} onClick={() => { if (team.registered) void act('leave-team', team.id); else register('join-team', team.id) }}>
              {tf(team.registered ? "Withdraw {0}" : "Register {0}", team.name)}</button>)}
          {mayPlay && upcoming && row.state === 'OPEN' && row.my_teams?.filter(team => team.outdated).map(team =>
            <button key={team.id} type="button" className="button button-primary" disabled={mutation.busy} onClick={() => void act('join-team', team.id)}>
              {tf("Update roster of {0}", team.name)}</button>)}
          {row.by_teams && upcoming && row.joined && <p className="muted">{t("You are entered with your team.")}</p>}
          {row.by_teams && upcoming && row.state === 'OPEN' && !row.joined && !row.can_manage && row.my_teams?.length === 0 && mayPlay && session.status === 'authenticated' && isPlayerRole(session.user.role) &&
            <Link className="button button-outline" to="/community/teams/new">{t("Create a team")}</Link>}
          {row.can_manage && !row.joined && mayPlay && upcoming && row.state === 'OPEN' &&
            <p className="muted">{t("You organize this tournament, so you cannot take part in it.")}</p>}
          {row.can_review && row.state === 'PENDING' && upcoming && <button type="button" className="button button-primary" disabled={mutation.busy} onClick={() => void act('approve')}>{t("Approve and reserve days")}</button>}
          {row.can_edit && <button type="button" className="button button-outline" aria-expanded={editing} onClick={() => setEditing(open => !open)}>{t(editing ? "Close editing" : "Edit tournament")}</button>}
          {row.can_manage && row.state === 'OPEN' && <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void act('close')}>{t("Close registration")}</button>}
          {(row.can_manage || row.can_review) && row.state !== 'CANCELLED' && upcoming && <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void act('cancel')}>{t("Cancel tournament")}</button>}
        </div>
        {!paying && <RequestError error={mutation.error} />}
      </aside>
      {paying && <OpsDialog title={t("Mock payment checkout")} close={() => setPaying(null)} pending={mutation.busy}>
        <SandboxNotice />
        <p>{row.name} · <strong>{fee(row)}</strong></p>
        <p className="muted">{t("A withdrawn entry or a cancelled tournament returns the mock payment.")}</p>
        <RequestError error={mutation.error} />
        <div className="action-row game-review-actions">
          <button type="button" className="button button-primary" data-dialog-initial disabled={mutation.busy}
            onClick={() => void act(paying.action, paying.team, { outcome: 'success', amount_kzt: row.entry_fee_kzt })}>{tf("Pay {0}", money(row.entry_fee_kzt))}</button>
          <button type="button" className="button button-outline" disabled={mutation.busy}
            onClick={() => void act(paying.action, paying.team, { outcome: 'failure', amount_kzt: row.entry_fee_kzt })}>{t("Simulate failure")}</button>
          <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => setPaying(null)}>{t("Cancel")}</button>
        </div>
      </OpsDialog>}
      <div className="tournament-main">
        {editing && row.can_edit && <TournamentForm existing={row} saved={() => { setEditing(false); retry() }} />}
        <section className="surface tournament-block">
          <h2>{t("About the tournament")}</h2>
          <p className="muted preserve-lines">{row.description || t("The organizer has not added a description.")}</p>
        </section>
        {row.by_teams && <section className="surface tournament-block">
          <h2>{t("Teams")}</h2>
          {row.teams?.length
            ? <ul className="amenities">{row.teams.map(team => <li key={team.id}><Link className="text-link" to={`/community/teams/${team.id}`}>{team.name}</Link> · {tf("Players: {0}", team.player_count)}{Boolean(team.missing) && <> · <strong>{tf("Short of players: {0}", team.missing ?? 0)}</strong></>}</li>)}</ul>
            : <p className="muted">{t("No teams have registered yet.")}</p>}
          {row.min_players > 0 && <p className="muted">{tf("Minimum players in a team: {0}", row.min_players)}</p>}
          <p className="muted">{t("The team captain registers the whole team.")} {t("The organizer sees the names of its players.")}</p>
        </section>}
        {venue && <TournamentVenue venue={venue} />}
        {row.can_manage && <section className="surface tournament-block">
          <h2>{t("Registered players")}</h2>
          {row.registrants?.length
            ? <ul className="amenities">{row.registrants.map((name, index) => <li key={index}>{name}</li>)}</ul>
            : <p className="muted">{t("No players have registered yet.")}</p>}
        </section>}
      </div>
    </div>
  </div>
}
