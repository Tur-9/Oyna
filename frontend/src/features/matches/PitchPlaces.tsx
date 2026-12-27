import { useState, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import { t, tf } from '../../shared/i18n'
import type { LineupPlayer } from './types'

export type PitchPlace = (LineupPlayer & { state: 'paid' | 'held' | 'joined'; host?: boolean }) | null

// Where each side stands, as percentages: keeper first, then back to front.
// [x, y] on the horizontal pitch, then [x, y] on the upright one used on phones.
const FIVES = [[11, 50, 50, 11], [24, 24, 22, 23], [24, 76, 78, 23], [39, 34, 32, 39], [39, 66, 68, 39]]

function formation(size: number) {
  if (size === 5) return FIVES
  const outfield = size - 1
  if (!outfield) return [FIVES[0]]
  const columns = outfield <= 2 ? 1 : outfield <= 8 ? 2 : 3
  const spots = [FIVES[0]]
  for (let column = 0, placed = 0; column < columns; column++) {
    const count = Math.ceil((outfield - placed) / (columns - column))
    const x = columns === 1 ? 31 : 23 + column * (20 / (columns - 1))
    for (let row = 0; row < count; row++) {
      const y = (row + .5) * 100 / count
      spots.push([x, y, y, x])
    }
    placed += count
  }
  return spots
}

// The position of each spot on one side, read from how far up the pitch it stands.
function positions(side: number[][]) {
  const lines = [...new Set(side.slice(1).map(([x]) => x))].sort((a, b) => a - b)
  return side.map(([x], index) => {
    if (!index) return 'Goalkeeper'
    if (lines.length < 2) return 'Field player'
    return x === lines[0] ? 'Defender' : x === lines[lines.length - 1] ? 'Forward' : 'Midfielder'
  })
}

function playerName(place: NonNullable<PitchPlace>) {
  return place.name || t("Private player")
}

function initials(place: NonNullable<PitchPlace>) {
  return place.name.trim().split(/\s+/).slice(0, 2).map(part => [...part][0]).join('').toUpperCase() || '?'
}

function playerNotes(place: NonNullable<PitchPlace>) {
  return [place.you ? t("You") : '', place.host ? t("Organizer") : '',
    place.state === 'paid' ? t("Paid") : place.state === 'held' ? t("Held") : ''].filter(Boolean).join(' · ')
}

/** What the viewer may do with a free spot: join there, or move there. */
export type PlacePick = { label: string; busy: boolean; run: (place: number) => void }

/** The pitch with one circle for each place. Choosing a circle says who stands there, or offers the free spot. */
export function PitchPlaces({ places, label, pick }: { places: PitchPlace[]; label: string; pick?: PlacePick }) {
  const [chosen, setChosen] = useState<number | null>(null)
  const half = Math.ceil(places.length / 2)
  const first = formation(half)
  const second = formation(places.length - half)
  const spots = [...first, ...second.map(([x, y, tallX, tallY]) => [100 - x, y, tallX, 100 - tallY])]
  const roles = [...positions(first), ...positions(second)]
  const spotName = (index: number) => `${tf("Team {0}", index < half ? 'A' : 'B')} · ${t(roles[index])}`
  // The match may have shrunk since the spot was chosen.
  const spot = chosen !== null && chosen < places.length ? chosen : null
  const player = spot === null ? null : places[spot]
  const free = spot !== null && !player && pick ? spot : null
  const toggle = (index: number) => setChosen(chosen === index ? null : index)
  return <>
    <div className={`match-places match-pitch ${half > 7 ? 'is-crowded' : ''}`} role="group" aria-label={label}>
      {places.map((place, index) => {
        const [x, y, tallX, tallY] = spots[index]
        const style = { '--x': `${x}%`, '--y': `${y}%`, '--tall-x': `${tallX}%`, '--tall-y': `${tallY}%`, animationDelay: `${index * 40}ms` } as CSSProperties
        if (!place) {
          const content = <><span aria-hidden="true">+</span><span className="sr-only">{t("Free place")}. {spotName(index)}</span></>
          return pick
            ? <button type="button" key={index} style={style} className="match-place place-free" title={spotName(index)}
              aria-pressed={chosen === index} onClick={() => toggle(index)}>{content}</button>
            : <span key={index} className="match-place place-free" style={style} title={spotName(index)}>{content}</span>
        }
        return <button type="button" key={index} style={style} className={`match-place place-${place.state === 'held' ? 'held' : 'paid'}`}
          aria-pressed={chosen === index} title={playerName(place)} onClick={() => toggle(index)}>
          {place.avatar_url ? <img src={place.avatar_url} alt="" /> : <span aria-hidden="true">{initials(place)}</span>}
          <span className="sr-only">{playerName(place)}. {spotName(index)}. {playerNotes(place)}</span>
        </button>
      })}
    </div>
    {pick && free === null && !player && <p className="muted">{t("Choose a free spot on the pitch.")}</p>}
    {free !== null && pick && <div className="pitch-caption" role="status">
      <strong>{spotName(free)}</strong>
      <button type="button" className="button button-primary" disabled={pick.busy}
        onClick={() => { pick.run(free + 1); setChosen(null) }}>{pick.label}</button>
    </div>}
    {player && spot !== null && <p className="pitch-caption" role="status">
      {player.avatar_url && <img src={player.avatar_url} alt="" />}
      {player.profile_id ? <Link className="text-link" to={`/community/players/${player.profile_id}`}>{playerName(player)}</Link> : <strong>{playerName(player)}</strong>}
      <span className="muted">{[spotName(spot), playerNotes(player)].filter(Boolean).join(' · ')}</span>
    </p>}
  </>
}
