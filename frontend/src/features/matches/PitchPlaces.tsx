import { useState, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import { t, tf } from '../../shared/i18n'
import type { LineupPlayer } from './types'

export type PitchPlace = (LineupPlayer & { state: 'paid' | 'held' | 'joined'; host?: boolean }) | null

// Where each side stands on a horizontal pitch, as percentages: keeper first, then back to front.
const FIVES = [[11, 50], [24, 24], [24, 76], [39, 34], [39, 66]]

function formation(size: number) {
  if (size === 5) return FIVES
  const outfield = size - 1
  if (!outfield) return [FIVES[0]]
  const columns = outfield <= 2 ? 1 : outfield <= 8 ? 2 : 3
  const spots = [FIVES[0]]
  for (let column = 0, placed = 0; column < columns; column++) {
    const count = Math.ceil((outfield - placed) / (columns - column))
    const x = columns === 1 ? 31 : 23 + column * (20 / (columns - 1))
    for (let row = 0; row < count; row++) spots.push([x, (row + .5) * 100 / count])
    placed += count
  }
  return spots
}

const marks = { paid: '✓', held: '…', joined: '✓' }

function initials(name: string) {
  return name.trim().split(/\s+/).slice(0, 2).map(part => [...part][0] ?? '').join('').toUpperCase()
}

function playerName(place: NonNullable<PitchPlace>) {
  return place.name || t("Private player")
}

function playerNotes(place: NonNullable<PitchPlace>) {
  return [place.you ? t("You") : '', place.host ? t("Organizer") : '',
    place.state === 'paid' ? t("Paid") : place.state === 'held' ? t("Held") : ''].filter(Boolean).join(' · ')
}

/** The pitch with one circle for each place. Choosing a taken circle says who stands there. */
export function PitchPlaces({ places, label }: { places: PitchPlace[]; label: string }) {
  const [chosen, setChosen] = useState<number | null>(null)
  const half = Math.ceil(places.length / 2)
  const spots = [...formation(half), ...formation(places.length - half).map(([x, y]) => [100 - x, y])]
  const player = chosen === null ? null : places[chosen]
  return <>
    <div className={`match-places match-pitch ${half > 7 ? 'is-crowded' : ''}`} role="group" aria-label={label}>
      {places.map((place, index) => {
        const style = { '--x': `${spots[index][0]}%`, '--y': `${spots[index][1]}%`, animationDelay: `${index * 30}ms` } as CSSProperties
        if (!place) return <span key={index} className="match-place place-free" style={style}><span aria-hidden="true">+</span><span className="sr-only">{t("Free place")}</span></span>
        return <button type="button" key={index} style={style} className={`match-place place-${place.state} ${place.you ? 'is-you' : ''}`}
          aria-pressed={chosen === index} title={playerName(place)}
          onClick={() => setChosen(chosen === index ? null : index)}>
          {place.avatar_url ? <img src={place.avatar_url} alt="" /> : <span aria-hidden="true">{initials(place.name) || marks[place.state]}</span>}
          <span className="sr-only">{playerName(place)}. {playerNotes(place)}</span>
          {(place.avatar_url || place.name) && <span className="place-mark" aria-hidden="true">{marks[place.state]}</span>}
        </button>
      })}
    </div>
    {places.some(Boolean) && <p className="pitch-caption" role="status">{player
      ? <>{player.profile_id ? <Link className="text-link" to={`/community/players/${player.profile_id}`}>{playerName(player)}</Link> : <strong>{playerName(player)}</strong>}
        {playerNotes(player) && <span className="muted">{playerNotes(player)}</span>}</>
      : <span className="muted">{tf("Tap a player to see who it is. Joined: {0}", places.filter(Boolean).length)}</span>}</p>}
  </>
}
