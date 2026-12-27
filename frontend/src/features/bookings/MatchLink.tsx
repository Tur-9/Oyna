import { Link } from 'react-router-dom'
import { t } from '../../shared/i18n'
import { useResource } from '../../shared/useResource'
import { useSession } from '../accounts/Session'
import type { Booking } from './types'

/** Opens a match on a reservation, or leads to the one already on it. */
export function MatchLink({ booking }: { booking: Booking }) {
  const { session } = useSession()
  if (booking.status !== 'CONFIRMED') return null
  if (booking.player_game_id) return <Link className="button button-outline" to={`/player-games/${booking.player_game_id}`}>{t("View match")}</Link>
  if (!booking.can_open_match || session.status !== 'authenticated' || !session.user.can_book) return null
  return <Link className="button button-primary" to={`/player-games/host?booking=${booking.id}`}>{t("Open a match")}</Link>
}

/** The same button where only the reservation's id is known, right after paying for it. */
export function PaidMatchLink({ id }: { id: string }) {
  const { result } = useResource<Booking>(`/bookings/${encodeURIComponent(id)}/`)
  return result.status === 'ready' ? <MatchLink booking={result.data} /> : null
}
