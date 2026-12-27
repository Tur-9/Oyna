import { useResource } from '../../shared/useResource'
import { useSession } from '../accounts/Session'
import type { OwnedFacility } from './types'

/** Whether the signed-in account runs this venue. The server refuses such a booking either way. */
export function useOwnVenue(id: string | undefined): 'checking' | 'own' | 'other' {
  const { session } = useSession()
  const owner = session.status === 'authenticated' && session.user.owner_status !== null
  const { result } = useResource<OwnedFacility[]>(owner ? '/owner/facilities/' : null)
  if (session.status === 'loading' || (owner && result.status === 'loading')) return 'checking'
  return owner && result.status === 'ready' && result.data.some(venue => venue.id === id) ? 'own' : 'other'
}
