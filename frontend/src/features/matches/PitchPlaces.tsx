import { useState, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import { t } from '../../shared/i18n'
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

const marks = { paid: '✓', held: '…', joined: '✓' }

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
  const spots = [...formation(half), ...formation(places.length - half).map(([x, y, tallX, tallY]) => [100 - x, y, tallX, 100 - tallY])]
  const player = chosen === null ? null : places[chosen]
  return <>
    <div className={`match-places match-pitch ${half > 7 ? 'is-crowded' : ''}`} role="group" aria-label={label}>
      {places.map((place, index) => {
        const [x, y, tallX, tallY] = spots[index]
        const style = { '--x': `${x}%`, '--y': `${y}%`, '--tall-x': `${tallX}%`, '--tall-y': `${tallY}%`, animationDelay: `${index * 40}ms` } as CSSProperties
        if (!place) return <span key={index} className="match-place place-free" style={style}><span aria-hidden="true">+</span><span className="sr-only">{t("Free place")}</span></span>
        return <button type="button" key={index} style={style} className={`match-place place-${place.state === 'held' ? 'held' : 'paid'}`}
          aria-pressed={chosen === index} title={playerName(place)} onClick={() => setChosen(chosen === index ? null : index)}>
          <span aria-hidden="true">{marks[place.state]}</span>
          <span className="sr-only">{playerName(place)}. {playerNotes(place)}</span>
        </button>
      })}
    </div>
    {player && <p className="pitch-caption" role="status">
      {player.avatar_url && <img src={player.avatar_url} alt="" />}
      {player.profile_id ? <Link className="text-link" to={`/community/players/${player.profile_id}`}>{playerName(player)}</Link> : <strong>{playerName(player)}</strong>}
      {playerNotes(player) && <span className="muted">{playerNotes(player)}</span>}
    </p>}
  </>
}
