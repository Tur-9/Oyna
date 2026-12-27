export type VerificationStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'REVISION_REQUIRED'
export type VerificationKind = 'ORGANIZER' | 'OWNER' | 'FACILITY'
export type DocumentKind = 'IDENTITY' | 'BUSINESS_REGISTRATION' | 'FACILITY_RIGHT'
export type VerificationRequest = {
  id: string
  kind: VerificationKind
  status: VerificationStatus
  revision: number
  first_name: string
  last_name: string
  phone: string
  organization_name: string
  links: string
  business_type: '' | 'INDIVIDUAL' | 'IE' | 'LLP'
  business_id: string
  legal_address: string
  facility: { id: string; name: string; address: string } | null
  admin_comment: string
  created_at: string
  updated_at: string
  decided_at: string | null
  documents: { id: string; kind: DocumentKind; filename: string; size: number; uploaded_at: string }[]
  missing_documents: DocumentKind[]
}
export const kindLabels: Record<VerificationKind, string> = {
  ORGANIZER: 'Organizer', OWNER: 'Venue owner', FACILITY: 'Right to manage a facility',
}
export const statusLabels: Record<VerificationStatus, string> = {
  PENDING: 'Pending review', APPROVED: 'Approved', REJECTED: 'Rejected', REVISION_REQUIRED: 'Revision required',
}
export const documentLabels: Record<DocumentKind, string> = {
  IDENTITY: 'Identity document', BUSINESS_REGISTRATION: 'Business registration document',
  FACILITY_RIGHT: 'Proof of ownership, lease or authorization',
}
export const businessLabels = { INDIVIDUAL: 'Individual', IE: 'Individual entrepreneur (IE)', LLP: 'Limited liability partnership (LLP)' }
