import { counted, formatDate, t } from '../../shared/i18n'
import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { Arrow } from '../../shared/Arrow'
import { Photo } from '../../shared/Photo'
import type { PhotoName } from '../../shared/Photo'
import { RequestError } from '../../shared/Form'
import { useResource } from '../../shared/useResource'
import { useSession, isPlayerRole } from '../accounts/Session'
import type { Sport } from '../facilities/types'
import { days, human, periods, positionsFor, taxonomy } from './types'
import type { Preferences, Profile, PlayerStub, Team } from './types'
import { RoleNotice } from '../accounts/RoleNotice'

export function useTaxonomy() {
  return { sports: useResource<Sport[]>('/sports/') }
}

export function CommunityNav() {
  const { session } = useSession()
  const player = session.status === 'authenticated' && isPlayerRole(session.user.role) && (session.user.can_play || session.user.has_history)
  const { pathname } = useLocation()
  const tabs = useRef<HTMLElement>(null)
  useEffect(() => {
    const current = tabs.current?.querySelector<HTMLElement>('[aria-current="page"]')
    if (tabs.current && current) tabs.current.scrollLeft = current.offsetLeft - tabs.current.offsetLeft - 16
  }, [pathname, player])
  return <nav ref={tabs} className="booking-tabs community-tabs" aria-label={t("Community navigation")}>
    <NavLink to="/community/players">{t("Players")}</NavLink>
    <NavLink to="/community/teams">{t("Teams")}</NavLink>
    {player && <>
      <NavLink to="/community/friends">{t("Friends")}</NavLink>
      <NavLink to="/community/requests">{t("Invitations & applications")}</NavLink>
      {session.status === 'authenticated' && session.user.can_play && <NavLink to="/community/profile">{t("My player profile")}</NavLink>}
    </>}
  </nav>
}

export function CommunityShell({ children, head }: { children: ReactNode; head?: ReactNode }) {
  return <section className="booking-shell community-shell">{head}<CommunityNav /><RoleNotice />{children}</section>
}

export function CommunityHeading({ photo, title, children }: { photo: PhotoName; title: string; children?: ReactNode }) {
  return <header className={`photo-head photo-head-${photo}`}>
    <Photo name={photo} className="photo-head-image" priority />
    <div className="photo-head-copy"><h1>{title}</h1>{children}</div>
  </header>
}

export function Avatar({ player, large = false }: { player: PlayerStub; large?: boolean }) {
  const initials = player.display_name.trim().split(/\s+/).slice(0, 2).map(part => [...part][0]).join('').toUpperCase()
  return <span className={`community-avatar avatar-${player.avatar} ${large ? 'avatar-large' : ''}`} aria-hidden="true">
    {player.avatar_url ? <img src={player.avatar_url} alt="" loading="lazy" /> : initials}
  </span>
}

export function PlayerCard({ player }: { player: Profile }) {
  return <article className="community-card player-card">
    <div className="community-card-identity">
      <Avatar player={player} />
      <div><h2>{player.display_name}</h2><p className="muted">{[player.level && human(player.level)].filter(Boolean).join(' · ') || t("Player")}</p></div>
    </div>
    <div className="community-tags">
      {player.is_sample && <span className="pill pill-pending">{t("Demo profile")}</span>}
      {player.sports.map(sport => <span className="pill" key={sport}>{taxonomy(sport)}</span>)}
    </div>
    {player.about && <p className="community-clamp">{player.about}</p>}
    <Link className="text-link" to={`/community/players/${player.id}`}>{t("View profile")}<span className="sr-only"> {t("for")} {player.display_name}</span><Arrow /></Link>
  </article>
}

export function TeamCard({ team }: { team: Team }) {
  return <article className="community-card team-card">
    <div className="community-card-identity">
      <span className="team-crest" aria-hidden="true">{team.name.split(/\s+/).slice(0, 2).map(part => [...part][0]).join('').toUpperCase()}</span>
      <div><h2>{team.name}</h2><p className="muted">{taxonomy(team.sport)}</p></div>
    </div>
    <div className="community-tags">
      <span className={`pill ${team.recruiting ? '' : 'pill-pending'}`}>{team.recruiting ? t("Recruiting") : t("Applications closed")}</span>
      {team.is_sample && <span className="pill pill-pending">{t("Demo team")}</span>}
    </div>
    {team.description && <p className="community-clamp">{team.description}</p>}
    <p className="muted">{counted(team.member_count, 'member', 'members')}{team.level ? ` · ${human(team.level)}` : ''}</p>
    <Link className="text-link" to={`/community/teams/${team.id}`}>{t("View team")}<span className="sr-only"> {team.name}</span><Arrow /></Link>
  </article>
}

// 5 January 2026 is a Monday.
const shortDay = (index: number) => formatDate(new Date(Date.UTC(2026, 0, 5 + index)), { weekday: 'short', timeZone: 'UTC' })

export function PreferenceSummary({ preferences, sports }: { preferences: Preferences; sports: string[] }) {
  // Without a chosen sport, show whatever was saved. A sport without positions has no such row.
  const relevant = positionsFor(sports)
  const positions = sports.length ? preferences.positions.filter(position => relevant.includes(position)) : preferences.positions
  return <dl className="community-facts">
    <div><dt>{t("Playing level")}</dt><dd>{preferences.level ? human(preferences.level) : t("Unspecified")}</dd></div>
    {(!sports.length || relevant.length > 0) &&
      <div><dt>{t("Positions")}</dt><dd>{positions.map(human).join(', ') || t("Unspecified")}</dd></div>}
    <div><dt>{t("Weekly availability")}</dt><dd>{preferences.availability.length ? <ul className="community-tags">
      {days.map((day, index) => {
        const selected = periods.filter(period => preferences.availability.includes(`${index}-${period}`))
        return selected.length ? <li className="pill" key={day}>{shortDay(index)} · {selected.map(human).join(', ')}</li> : null
      })}
    </ul> : t("Unspecified")}</dd></div>
  </dl>
}

export function MutationFeedback({ error, notice }: { error: Parameters<typeof RequestError>[0]['error']; notice: string }) {
  return <><RequestError error={error} />{notice && <p className="message" role="status">{t(notice)}</p>}</>
}
