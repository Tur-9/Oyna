export type Taxonomy = { slug: string; name: string }
export type Lookup = Taxonomy & { id: number }
// The server decides which sports are played by teams and which have a match format.
export type Sport = Lookup & { team_sport: boolean; has_formats: boolean }
export type Facility = {
  id: string
  name: string
  city: Taxonomy
  sports: Taxonomy[]
  address: string
  hourly_price_kzt: number | null
  cover_photo_url: string | null
  is_sample: boolean
  online_booking: boolean
  demo_booking: boolean
  has_operator: boolean
  demo_price: boolean
  rating: { average: number | null; count: number; demo: boolean }
  latitude: number | null
  longitude: number | null
}
export type FacilityPhoto = {
  url: string
  alt_text: string
  credit: { author: string; source_url: string; license: string; license_url: string } | null
}
export type Detail = Facility & {
  description: string
  photos: FacilityPhoto[]
  amenities: string[]
  opens_at: string | null
  closes_at: string | null
  field_type: '' | 'OUTDOOR' | 'INDOOR' | 'COVERED'
  surface: '' | 'ARTIFICIAL' | 'NATURAL' | 'PARQUET' | 'RUBBER' | 'HARD' | 'OTHER'
  length_m: number | null
  width_m: number | null
  game_formats: string[]
  max_players: number | null
  has_changing_rooms: boolean
  has_showers: boolean
  has_lighting: boolean
  has_parking: boolean
  slot_minutes: number
  working_days: number[]
  closed_dates: string[]
  bookings_enabled: boolean
  auto_schedule: boolean
}

export const fieldTypes = { OUTDOOR: 'Outdoor', INDOOR: 'Indoor', COVERED: 'Covered' }
export const surfaces = {
  ARTIFICIAL: 'Artificial turf', NATURAL: 'Natural grass', PARQUET: 'Parquet', RUBBER: 'Rubber',
  HARD: 'Hard court', OTHER: 'Other surface',
}
export const amenityFlags = [
  ['has_changing_rooms', 'Changing rooms'], ['has_showers', 'Showers'],
  ['has_lighting', 'Lighting'], ['has_parking', 'Parking'],
] as const
export type Status = 'PENDING' | 'APPROVED' | 'REJECTED' | 'REVISION_REQUIRED'
export type OwnedFacility = Detail & {
  hourly_price_kzt: number
  opens_at: string
  closes_at: string
  city_id: number
  sport_ids: number[]
  is_active: boolean
  verification_status: Status
  review_reason: string
  upcoming_bookings: number
  images: { id: number; url: string; alt_text: string }[]
}
export type SlotState = 'AVAILABLE' | 'BOOKED' | 'OWNER_BLOCK' | 'MATCH_HOLD' | 'PAYMENT_HOLD' | 'PAST' | 'UNAVAILABLE'
export const stateLabels: Record<SlotState, string> = {
  AVAILABLE: 'Available',
  BOOKED: 'Reserved',
  OWNER_BLOCK: 'Blocked',
  MATCH_HOLD: 'Match hold',
  PAYMENT_HOLD: 'Temporarily reserved',
  PAST: 'Past',
  UNAVAILABLE: 'Withdrawn',
}
export type Slot = {
  id: string
  starts_at: string
  ends_at: string
  duration_minutes: number
  total_price_kzt: number
  peak?: boolean
  availability: SlotState
  bookable: boolean
}
export type OwnerSlot = Slot & { is_published: boolean; price_override_kzt: number | null }
export type Block = { id: string; starts_at: string; ends_at: string; slot_id: string | null; reason: string }
export type Calendar<T extends Slot = Slot> = { facility_id: string; date: string; timezone: string; slots: T[] }
export type OwnerCalendar = Calendar<OwnerSlot> & { blocks: Block[] }
export type Page = { count: number; results: Facility[]; next: string | null; previous: string | null }

export const gameFormats = ['3v3', '5v5', '7v7', '11v11']
