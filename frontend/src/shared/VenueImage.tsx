// Seed records point at bundled artwork paths. Those paths resolve to generic sport photographs;
// anything an owner supplies is shown untouched, and a venue without a cover gets neutral pitch markings.
const fallback = '/art/no-photo.svg'
const court = /^\/art\/court-(badminton|basketball|padel|tennis|volleyball)\.(?:png|webp)$/
const pitch = /^\/art\/pitch-([2-4])\.svg$/
const scene = /^\/art\/photo\/(aerial|cage|court5)-(\d+)\.webp$/
const sceneWidths: Record<string, [number, number]> = { aerial: [900, 1600], cage: [960, 1920], court5: [960, 1920] }
const footballScenes = ['/art/pitch-2.svg', '/art/photo/aerial-900.webp', '/art/pitch-3.svg', '/art/photo/cage-960.webp', '/art/pitch-4.svg', '/art/photo/court5-960.webp']

/** The venue's own cover or, without one, a picture of its sport. The same venue always gets the same picture. */
export function coverFor(venue: { id: string; cover_photo_url: string | null; sports: { slug: string }[] }) {
  if (venue.cover_photo_url) return venue.cover_photo_url
  const slugs = venue.sports.map(sport => sport.slug)
  if (slugs.includes('football')) {
    const sum = [...venue.id].reduce((total, char) => total + char.charCodeAt(0), 0)
    return footballScenes[sum % footballScenes.length]
  }
  return slugs.map(slug => `/art/court-${slug}.webp`).find(url => court.test(url)) ?? null
}

function resolveArtwork(url: string) {
  const sport = court.exec(url)
  if (sport) return { src: `/art/court-${sport[1]}.webp`, large: `/art/photo/court-${sport[1]}-1280.webp`, widths: [640, 1280] }
  const football = pitch.exec(url)
  if (football) return { src: `/art/photo/pitch-${football[1]}-640.webp`, large: `/art/photo/pitch-${football[1]}-1280.webp`, widths: [640, 1280] }
  const shot = scene.exec(url)
  if (shot) return { src: url, large: `/art/photo/${shot[1]}-${sceneWidths[shot[1]][1]}.webp`, widths: sceneWidths[shot[1]] }
  return { src: url, large: null, widths: [640, 1280] }
}

/** True when the picture shows the sport in general rather than the venue itself. */
export const isIllustrative = (url: string | null | undefined) => Boolean(url && (court.test(url) || pitch.test(url) || scene.test(url)))

export function VenueImage({ url, alt = '', className, priority = false, large = false }: {
  url?: string | null
  alt?: string
  className?: string
  priority?: boolean
  large?: boolean
}) {
  const source = url && url !== '/art/pitch-1.svg' ? url : fallback
  const artwork = resolveArtwork(source)
  return <img className={className} src={large && artwork.large ? artwork.large : artwork.src} alt={alt} width="640" height="360"
    srcSet={!large && artwork.large ? `${artwork.src} ${artwork.widths[0]}w, ${artwork.large} ${artwork.widths[1]}w` : undefined} sizes={!large && artwork.large ? '640px' : undefined}
    loading={priority ? 'eager' : 'lazy'} decoding="async" fetchPriority={priority ? 'high' : undefined}
    onError={event => {
      const image = event.currentTarget
      const failed = image.getAttribute('src')
      image.removeAttribute('srcset')
      if (failed !== fallback) image.src = failed === artwork.src || failed === source ? fallback : source
    }} />
}
