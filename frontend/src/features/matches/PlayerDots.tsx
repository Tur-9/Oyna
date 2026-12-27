import type { CSSProperties } from 'react'
import { tf } from '../../shared/i18n'
import type { Game } from './PlayerGameForm'

/** One circle for every place, in two rows like two teams: taken places are lit, free ones are outlined. */
export function PlayerDots({ game, large = false }: { game: Game; large?: boolean }) {
  return <div className={`player-dots ${large ? 'player-dots-large' : ''}`} role="img"
    style={{ '--columns': Math.ceil(game.capacity / 2) } as CSSProperties}
    aria-label={tf("{0} of {1} players", game.player_count, game.capacity)}>
    {Array.from({ length: game.capacity }, (_, index) => {
      const taken = index < game.player_count
      const picture = taken ? game.players[index]?.avatar_url : ''
      return <span key={index} className={taken ? 'player-dot is-taken' : 'player-dot'}>
        {picture && <img src={picture} alt="" loading="lazy" />}
      </span>
    })}
  </div>
}
