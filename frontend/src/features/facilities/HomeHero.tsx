import type { MouseEvent } from 'react'
import { Link } from 'react-router-dom'
import { almatyDate, localTime, money } from '../../shared/almaty'
import { glideTo } from '../../shared/glide'
import { counted, formatDate, t } from '../../shared/i18n'
import { Photo } from '../../shared/Photo'
import { useResource } from '../../shared/useResource'
import type { Match, ResultPage } from '../matches/types'

function NextMatch() {
  const { result } = useResource<ResultPage<Match>>('/matches/?page_size=1')
  const match = result.status === 'ready' ? result.data.results[0] : undefined
  if (!match) return null
  const day = new Date(almatyDate(new Date(match.starts_at)) + 'T12:00:00Z')
  return <Link className="hero-next" to={`/matches/${match.id}`}>
    <span>{t("Next open match")}</span>
    <strong>{formatDate(day, { day: 'numeric', month: 'short', timeZone: 'UTC' })}, {localTime(match.starts_at)}</strong>
    <span>{match.facility_name}, {t(match.city)}</span>
    <span>{counted(match.remaining_places, 'places left', 'places left')} · {money(match.price_per_player_kzt)}</span>
  </Link>
}

/** Without motion, or in a new tab, the plain #start link does the job. */
function glideToStart(event: MouseEvent) {
  const start = document.getElementById('start')
  if (!start || event.metaKey || event.ctrlKey || event.shiftKey || matchMedia('(prefers-reduced-motion: reduce)').matches) return
  event.preventDefault()
  start.focus({ preventScroll: true })
  glideTo(start)
}

export function HomeHero() {
  return <section className="hero">
    <Photo name="hero" portrait="/art/photo/hero-m-900.webp" className="hero-image" priority />
    <div className="hero-lines" aria-hidden="true" />
    <div className="hero-inner">
      <div className="hero-main">
        <h1><span className="hero-line">{t("Find your pitch.")}</span> <span className="hero-line">{t("Play your rules.")}</span></h1>
        <div className="hero-aside">
          <p>{t("Book a pitch or join a match near you.")}</p>
          <div className="action-row">
            <Link className="button button-primary button-large" to="/facilities">{t("Find a venue")}</Link>
            <Link className="button button-glass button-large" to="/matches">{t("Join a match")}</Link>
          </div>
        </div>
      </div>
      <div className="hero-note hero-note-team">
        <span className="lineup" aria-hidden="true">{Array.from({ length: 10 }, (_, index) => <i key={index} className={index === 2 ? 'place-paid' : undefined} />)}</span>
        <h2>{t("No team?")}<br />{t("Play with us.")}</h2>
        <p>{t("Take one place in an open five-a-side match. The other nine are players like you.")}</p>
      </div>
      <div className="hero-note hero-note-how">
        <h2>{t("Three steps")}</h2>
        <p>{t("Choose a sport, pick a time, confirm. No online payment for a pitch.")}</p>
      </div>
      <a className="hero-play" href="#start" onClick={glideToStart}><span>{t("Let’s play")}</span><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M12 5v14m-6-6 6 6 6-6" /></svg></a>
      <NextMatch />
    </div>
  </section>
}

