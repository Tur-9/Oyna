export type MatchStatus = 'OPEN' | 'CONFIRMED' | 'EXPIRED'
export type ParticipationStatus = 'PENDING_PAYMENT' | 'PAID' | 'RELEASED'
export type PaymentStatus = 'SUCCESS' | 'REFUNDED'

export type LineupPlayer = { name: string; avatar_url: string; profile_id: string | null; you: boolean }
export type Match = {
  own?: boolean; players?: (LineupPlayer & { seat: number })[]
  id: string; title: string; facility_id: string; facility_name: string; city: string; is_sample: boolean
  starts_at: string; ends_at: string; cutoff_at: string; server_now: string; status: MatchStatus
  capacity: number; minimum_players: number; player_count: number; remaining_places: number
  accepting_joins: boolean; total_price_kzt: number; needs_review?: boolean
}
export type Participation = {
  participation_id: string; participation_status: ParticipationStatus; match_id: string; match_status: MatchStatus
  can_leave: boolean; player_count: number; booking_id?: string; joined_at: string; released_at: string | null
  // Only places bought before joining became free.
  payment_status?: PaymentStatus; amount_kzt?: number
}
export type HistoryParticipation = Participation & { match_title: string; facility_name: string; starts_at: string }
export type ResultPage<T> = { count: number; next: string | null; previous: string | null; results: T[] }
