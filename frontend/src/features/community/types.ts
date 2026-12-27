import { t } from '../../shared/i18n'
export type Page<T> = { count: number; next: string | null; previous: string | null; results: T[] }
export const levels = ['BEGINNER', 'INTERMEDIATE', 'ADVANCED'] as const
export type Level = (typeof levels)[number]
export const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
export const periods = ['morning', 'afternoon', 'evening']
// Positions by sport slug. A sport that is not listed has none. Keep in step with the backend.
const sportPositions: Record<string, string[]> = {
  football: ['goalkeeper', 'defender', 'midfielder', 'forward'],
  futsal: ['goalkeeper', 'defender', 'winger', 'pivot'],
  basketball: ['point_guard', 'shooting_guard', 'small_forward', 'power_forward', 'center'],
  volleyball: ['setter', 'outside_hitter', 'opposite', 'middle_blocker', 'libero'],
  'beach-volleyball': ['blocker', 'court_defender'],
  handball: ['goalkeeper', 'winger', 'backcourt', 'pivot'],
  hockey: ['goalkeeper', 'defender', 'forward'],
  floorball: ['goalkeeper', 'defender', 'forward'],
  rugby: ['rugby_forward', 'rugby_back'],
}

export function positionsFor(sports: string[]) {
  const found = [...new Set(sports.flatMap(sport => sportPositions[sport] ?? []))]
  return found.length ? [...found, 'flexible'] : found
}
export type Preferences = { level: Level | ''; positions: string[]; availability: string[] }
export type PlayerStub = { id: string | null; display_name: string; avatar: string; avatar_url?: string; is_sample: boolean }
export type Profile = Preferences & PlayerStub & {
  id: string
  verified?: boolean
  city: string | null
  sports: string[]
  about: string
  is_public: boolean
  show_details: boolean
}
export type Team = Preferences & {
  id: string
  name: string
  description: string
  city?: string
  sport: string
  recruiting: boolean
  is_sample: boolean
  member_count: number
}
export type TeamRole = 'CAPTAIN' | 'MEMBER'
export type TeamDetail = Team & { my_role: TeamRole | null; my_pending_request: 'APPLICATION' | 'INVITATION' | null; members: (PlayerStub & { role: TeamRole; mine: boolean })[] }
export type TeamRequest = {
  id: string; team_name: string; team_id: string; player: PlayerStub; outgoing: boolean
  kind: 'INVITATION' | 'APPLICATION'; status: 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'WITHDRAWN'
}
export type Membership = { team_id: string; team_name: string; role: TeamRole; joined_at: string; left_at: string | null }
export type Recommendation = {
  player: Profile; score: number; breakdown: Record<string, number>; weights: Record<string, number>; reasons: Record<string, string>
}
export const human = (value: string) => t(value.toLowerCase().replaceAll('_', ' ').replace(/^./, char => char.toUpperCase()))
export const taxonomy = (slug: string) => slug.split('-').map(human).join(' ')
