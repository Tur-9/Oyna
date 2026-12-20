import { useState } from 'react'
import { LocationPin } from './Feedback'
import { t } from './i18n'

const courtArtwork = /^\/art\/court-(badminton|basketball|padel|tennis|volleyball)\.png$/

export function VenueImage({ url, alt = '', className, priority = false }: {
  url?: string | null
  alt?: string
  className?: string
  priority?: boolean
}) {
  const [brokenSource, setBrokenSource] = useState<string | null>(null)
  if (!url || brokenSource === url) return <div className={`${className ?? ''} venue-photo-placeholder`}>
    <LocationPin /><span>{t("Venue photo unavailable")}</span>
  </div>

  const optimized = courtArtwork.test(url) ? url.replace(/\.png$/, '.webp') : url
  return <img className={className} src={optimized} alt={alt} width="640" height="360"
    loading={priority ? 'eager' : 'lazy'} decoding="async" fetchPriority={priority ? 'high' : undefined}
    onError={event => {
      const failed = event.currentTarget.getAttribute('src')
      if (failed === optimized && optimized !== url) event.currentTarget.src = url
      else setBrokenSource(url)
    }} />
}
