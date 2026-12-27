import { Link } from 'react-router-dom'
import { almatyDate, displayDay, localTime } from '../../shared/almaty'
import { t, tf } from '../../shared/i18n'
import type { LineupPlayer } from './types'

export type Place = (LineupPlayer & { tag?: string }) | null

function initials(name: string) {
  return name.trim().split(/\s+/).slice(0, 2).map(part => [...part][0] ?? '').join('').toUpperCase()
}

function PlaceRow({ place }: { place: Place }) {
  if (!place) return <li className="board-place is-free">
    <span className="board-avatar" aria-hidden="true">+</span><span className="board-name">{t("Free place")}</span>
  </li>
  const name = place.name || t("Private player")
  const tags = [place.you ? t("You") : '', place.tag ?? ''].filter(Boolean)
  return <li className={`board-place ${place.you ? 'is-you' : ''}`}>
    <span className="board-avatar" aria-hidden="true">
      {place.avatar_url ? <img src={place.avatar_url} alt="" loading="lazy" /> : initials(place.name) || '?'}
    </span>
    {place.profile_id ? <Link className="board-name" to={`/community/players/${place.profile_id}`}>{name}</Link>
      : <span className="board-name">{name}</span>}
    {tags.map(tag => <span className="pill" key={tag}>{tag}</span>)}
  </li>
}

/** Who is in the match: two sides facing each other, filled in the order places were taken. */
export function LineupBoard({ places, startsAt, venue, format, cover }: {
  places: Place[]; startsAt: string; venue: string; format: string; cover?: string | null
}) {
  const half = Math.ceil(places.length / 2)
  const sides = [places.slice(0, half), places.slice(half)]
  const taken = places.filter(Boolean).length
  return <section className="board" aria-label={t("Line-ups")}>
    <div className="board-head">
      {cover && <img src={cover} alt="" />}
      <p className="board-venue">{venue}</p>
      <p className="board-time">{localTime(startsAt)}</p>
      <p>{displayDay(almatyDate(new Date(startsAt)))} · {format}</p>
      <p className="board-count">{tf("{0} of {1} players", taken, places.length)}</p>
    </div>
    <div className="board-sides">{sides.map((side, index) => <div className="board-side" key={index}>
      <h2>{t(index ? "Team B" : "Team A")} <span>{side.filter(Boolean).length}/{side.length}</span></h2>
      <ol>{side.map((place, number) => <PlaceRow key={number} place={place} />)}</ol>
    </div>)}</div>
  </section>
}
