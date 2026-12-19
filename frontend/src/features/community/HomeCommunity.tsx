import { Link } from 'react-router-dom'
import { Arrow } from '../../shared/Arrow'
import { t } from '../../shared/i18n'
import { Reveal } from '../../shared/motion'
import { Photo } from '../../shared/Photo'
import { useResource } from '../../shared/useResource'
import { human, taxonomy } from './types'
import type { Page, Team } from './types'

export function HomeCommunity() {
  const { result } = useResource<Page<Team>>('/community/teams/?page_size=4')
  const teams = result.status === 'ready' ? result.data.results.slice(0, 4) : []
  return <section className="home-section home-community" aria-label={t("Community")}>
    <div className="home-inner">
      <div className="section-heading"><h2 className="community-words"><span>{t("Gather.")}</span> <span>{t("Play.")}</span> <span>{t("Repeat.")}</span></h2></div>
      <div className="stage community-stage">
        <div className="community-side">
          {teams.length > 0 && <Reveal kind="rows" className="team-sheet">{teams.map(team => <Link key={team.id} to={`/community/teams/${team.id}`}>
            <strong>{team.name}</strong>
            <span>{taxonomy(team.city)} · {taxonomy(team.sport)}{team.level ? ` · ${human(team.level)}` : ''}</span>
            <span className={team.recruiting ? 'is-recruiting' : ''}>{team.recruiting ? t("Recruiting") : t("Applications closed")}</span>
          </Link>)}</Reveal>}
          <div className="action-row">
            <Link className="button button-forest button-large" to="/community/teams">{t("Find a team")}<Arrow /></Link>
            <Link className="button button-white button-large" to="/community/profile">{t("Create a player profile")}</Link>
          </div>
        </div>
        <div className="photo-card">
          <Photo name="huddle" sizes="(max-width: 900px) 100vw, 60vw" />
          <p className="glass-note">{t("Pick a team by city, level and free evenings, or publish your player profile so captains can invite you.")}</p>
        </div>
      </div>
    </div>
  </section>
}
