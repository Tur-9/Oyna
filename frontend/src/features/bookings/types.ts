export type Period = 'upcoming' | 'completed' | 'cancelled'
export type BookingVenue = {
  name: string
  address: string
  city: string
  cover_photo_url: string | null
  is_sample: boolean
}
export type Booking = {
  id: string
  type: 'PRIVATE' | 'GROUP' | 'MANUAL'
  is_demo: boolean
  match_id: string | null
  status: 'CONFIRMED' | 'CANCELLED'
  period: Period
  facility_id: string
  slot_id: string | null
  starts_at: string
  ends_at: string
  duration_minutes: number
  total_price_kzt: number
  can_cancel: boolean
  cancel_until: string | null
  created_at: string
  cancelled_at: string | null
  facility: BookingVenue
  // Only on the player's own reservations.
  player_game_id?: string | null
  can_open_match?: boolean
}
export type OwnerBooking = Booking & {
  player_display_name: string | null
  own_match?: boolean
  player_game_id?: string | null
  source: 'ONLINE' | 'OFFLINE'
  customer_name: string
  customer_phone: string
  comment: string
  can_edit: boolean
  can_owner_cancel: boolean
}
export type DemoCheckout = {
  id: string
  state: 'HELD' | 'PAID' | 'FAILED' | 'EXPIRED' | 'CANCELLED' | 'REFUNDED'
  amount_kzt: number
  expires_at: string
  server_time: string
  booking_id: string | null
  facility_id: string
  facility_name: string
  facility_address: string
  starts_at: string
  ends_at: string
  methods: string[]
  attempts: { id: string; method: string; status: 'SUCCEEDED' | 'FAILED'; reference: string; failure_reason: string; created_at: string }[]
}
export type BookingPage<T extends Booking = Booking> = {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}
