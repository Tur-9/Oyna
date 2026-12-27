import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { almatyToday, localTime, shiftDay } from '../../shared/almaty'
import { Feedback } from '../../shared/Feedback'
import { Field, RequestError } from '../../shared/Form'
import { dateTime, t, tf } from '../../shared/i18n'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import { useSession } from '../accounts/Session'
import { BusinessLayout } from '../business/Business'

type Tournament = {
  id: string
  name: string
  description: string
  facility_name: string
  organizer_verified: boolean
  facility_id: string
  sport_name: string
  starts_at: string
  ends_at: string
  upcoming: boolean
  state: keyof typeof statuses
  capacity: number
  entry_count: number
  joined?: boolean
  can_manage?: boolean
  can_review?: boolean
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

function TournamentCards({ endpoint }: { endpoint: string }) {
  const { result, retry } = useResource<Tournament[]>(endpoint)
  if (result.status === 'loading') return <Feedback title={t("Loading tournaments…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load tournaments")} error>
    <RequestError error={result.error} /><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  if (!result.data.length) return <p className="muted">{t("No tournaments to show.")}</p>
  return <div className="venue-grid">{result.data.map(tournament => <article key={tournament.id} className="surface detail-panel tournament-panel">
    <span className="pill">{t(statuses[tournament.state])}</span>
    <h3><Link className="text-link" to={`/tournaments/${tournament.id}`}>{tournament.name}</Link></h3>
    <p>{t(tournament.sport_name)} · {tournament.facility_name}</p>
    <p className="muted">{days(tournament)} · {tf("{0} of {1} players", tournament.entry_count, tournament.capacity)}</p>
  </article>)}</div>
}

function RequestCard({ row, reviewed }: { row: Tournament; reviewed: () => void }) {
  const mutation = useMutation()
  async function act(action: string) { if (await mutation.submit(`/tournaments/${row.id}/${action}/`, {})) reviewed() }
  return <article className="surface detail-panel tournament-panel">
    <h3><Link className="text-link" to={`/tournaments/${row.id}`}>{row.name}</Link></h3>
    <p>{tf("Organizer: {0}", row.organizer_name)}</p>
    <p>{t(row.sport_name)} · {row.facility_name}</p>
    <p className="muted">{days(row)} · {tf("{0} of {1} players", row.entry_count, row.capacity)}</p>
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

function TournamentForm({ created }: { created: () => void }) {
  const venues = useResource<HostVenue[]>('/tournaments/venues/')
  const [facilityId, selectFacility] = useState('')
  const tomorrow = shiftDay(almatyToday(), 1)
  const [first, setFirst] = useState(tomorrow)
  const [last, setLast] = useState(tomorrow)
  const mutation = useMutation()
  const selected = venues.result.status === 'ready' ? venues.result.data.find(venue => venue.id === facilityId) : undefined
  const sports = useResource<{ slug: string; name: string }[]>('/sports/')
  const others = sports.result.status === 'ready'
    ? sports.result.data.filter(sport => !selected?.sports.some(own => own.slug === sport.slug)) : []

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    const form = event.currentTarget
    if (await mutation.submit('/organizer/tournaments/', {
      name: fields.get('name'), description: fields.get('description'), sport: fields.get('sport'),
      venue_id: facilityId, start_date: first, end_date: last, start_time: fields.get('start_time'), capacity: Number(fields.get('capacity')),
    }, { notice: selected?.own ? 'Tournament created.' : 'Venue approval requested.' })) {
      form.reset()
      selectFacility('')
      created()
    }
  }

  return <form className="surface detail-panel tournament-panel auth-form" onSubmit={event => void submit(event)}>
    <h2>{t("Create tournament")}</h2>
    <p>{t(selected?.own ? "A tournament on your own venue is published right away." : "Your tournament is public after the venue owner approves the days.")}</p>
    {venues.result.status === 'error' && <RequestError error={venues.result.error} />}
    {venues.result.status === 'ready' && !venues.result.data.length &&
      <p className="muted">{t("No verified venues accept tournaments yet.")}</p>}
    <Field label={t("Venue")}>{id => <select id={id} value={facilityId} onChange={event => selectFacility(event.currentTarget.value)} required>
      <option value="">{t("Choose a venue")}</option>
      {venues.result.status === 'ready' && venues.result.data.map(venue => <option key={venue.id} value={venue.id}>{venue.name}</option>)}
    </select>}</Field>
    <Field label={t("Sport")}>{id => <select id={id} key={facilityId} name="sport" required disabled={!selected}>
      {selected && <>
        <optgroup label={t("Sports at this venue")}>{selected.sports.map(sport => <option key={sport.slug} value={sport.slug}>{t(sport.name)}</option>)}</optgroup>
        {others.length > 0 && <optgroup label={t("Other sports")}>{others.map(sport => <option key={sport.slug} value={sport.slug}>{t(sport.name)}</option>)}</optgroup>}
      </>}
    </select>}</Field>
    <Field label={t("First day")}>{id => <input id={id} type="date" min={tomorrow} required value={first} onChange={event => {
      const value = event.currentTarget.value
      setFirst(value)
      if (value > last) setLast(value)
    }} />}</Field>
    <Field label={t("Last day")} help="The venue is booked for these days in full, up to 14 days.">{id => <input id={id} type="date" min={first} max={first ? shiftDay(first, 13) : undefined} required value={last} onChange={event => setLast(event.currentTarget.value)} />}</Field>
    <Field label={t("Tournament start time")} help="Play begins at this time on the first day.">{id => <input id={id} key={facilityId} name="start_time" type="time" required defaultValue={selected?.opens_at ?? '10:00'} min={selected?.opens_at} max={selected?.closes_at} />}</Field>
    <Field label={t("Tournament name")}>{id => <input id={id} name="name" required maxLength={120} />}</Field>
    <Field label={t("Description")}>{id => <textarea id={id} name="description" maxLength={1500} />}</Field>
    <Field label={t("Player capacity")}>{id => <input id={id} name="capacity" type="number" min="2" max="128" defaultValue="16" required />}</Field>
    <button className="button button-primary" type="submit" disabled={!selected || mutation.busy}>{t(selected?.own ? "Create tournament" : "Request venue approval")}</button>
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
      ? <TournamentForm created={() => { refresh(value => value + 1); onCreated?.() }} />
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

export function OwnerTournamentsPage() {
  const [revision, refresh] = useState(0)
  return <BusinessLayout role="OWNER">
    <h1>{t("Tournaments")}</h1>
    <HostTournaments onCreated={() => refresh(value => value + 1)} />
    <h2>{t("At my venues")}</h2>
    <TournamentCards key={revision} endpoint="/owner/tournaments/" />
  </BusinessLayout>
}

export function TournamentDetailPage() {
  const { id } = useParams()
  const location = useLocation()
  const { session } = useSession()
  const endpoint = `/tournaments/${id}/`
  const { result, retry } = useResource<Tournament>(endpoint)
  const mutation = useMutation()
  async function act(action: string) { if (await mutation.submit(endpoint + action + '/', {})) retry() }
  if (result.status === 'loading') return <Feedback title={t("Loading tournaments…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load tournaments")} error>
    <RequestError error={result.error} /><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  const row = result.data
  const upcoming = row.upcoming
  return <section className="booking-shell">
    <Link className="text-link" to="/tournaments">{t("Tournaments")}</Link>
    <div className="surface detail-panel tournament-panel">
      <span className="pill">{t(statuses[row.state])}</span>
      <h1>{row.name}</h1>
      {row.organizer_verified && <span className="pill">✓ {t("Verified organizer")}</span>}
      <p><Link className="text-link" to={`/facilities/${row.facility_id}`}>{row.facility_name}</Link> · {t(row.sport_name)} · {days(row)}</p>
      <p>{tf("{0} of {1} players", row.entry_count, row.capacity)}</p>
      {row.description && <p className="preserve-lines">{row.description}</p>}
      <div className="action-row">
        {row.can_review && row.state === 'PENDING' && upcoming && <button type="button" className="button button-primary" disabled={mutation.busy} onClick={() => void act('approve')}>{t("Approve and reserve days")}</button>}
        {row.can_manage && row.state === 'OPEN' && <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void act('close')}>{t("Close registration")}</button>}
        {(row.can_manage || row.can_review) && row.state !== 'CANCELLED' && upcoming && <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void act('cancel')}>{t("Cancel tournament")}</button>}
        {row.state === 'OPEN' && upcoming && session.status === 'anonymous' && <Link className="button button-outline" to="/login" state={{ returnTo: location.pathname }}>{t("Sign in")}</Link>}
        {row.state === 'OPEN' && upcoming && session.status === 'authenticated' && session.user.role === 'PLAYER' &&
          <button type="button" className="button button-primary" disabled={mutation.busy} onClick={() => void act(row.joined ? 'leave' : 'join')}>{t(row.joined ? "Withdraw entry" : "Enter tournament")}</button>}
      </div>
      <RequestError error={mutation.error} />
      {row.can_manage && <><h2>{t("Registered players")}</h2><ul>{row.registrants?.map((name, index) => <li key={index}>{name}</li>)}</ul></>}
    </div>
  </section>
}
