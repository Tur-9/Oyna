// Seed records point at bundled artwork paths. Those paths resolve to generic sport photographs;
// anything an owner supplies is shown untouched, and a venue without a cover gets neutral pitch markings.
const fallback = '/art/no-photo.svg'
const court = /^\/art\/court-(badminton|basketball|padel|tennis|volleyball)\.(?:png|webp)$/
const pitch = /^\/art\/pitch-([1-4])\.svg$/

function resolveArtwork(url: string) {
  const sport = court.exec(url)
  if (sport) return { src: `/art/court-${sport[1]}.webp`, large: `/art/photo/court-${sport[1]}-1280.webp` }
  const football = pitch.exec(url)
  if (football) return { src: `/art/photo/pitch-${football[1]}-640.webp`, large: `/art/photo/pitch-${football[1]}-1280.webp` }
  return { src: url, large: null }
}

/** True when the picture shows the sport in general rather than the venue itself. */
export const isIllustrative = (url: string | null | undefined) => Boolean(url && (court.test(url) || pitch.test(url)))

export function VenueImage({ url, alt = '', className, priority = false, large = false }: {
  url?: string | null
  alt?: string
  className?: string
  priority?: boolean
  large?: boolean
}) {
  const source = url || fallback
  const artwork = resolveArtwork(source)
  return <img className={className} src={large && artwork.large ? artwork.large : artwork.src} alt={alt} width="640" height="360"
    srcSet={!large && artwork.large ? `${artwork.src} 640w, ${artwork.large} 1280w` : undefined} sizes={!large && artwork.large ? '640px' : undefined}
    loading={priority ? 'eager' : 'lazy'} decoding="async" fetchPriority={priority ? 'high' : undefined}
    onError={event => {
      const image = event.currentTarget
      const failed = image.getAttribute('src')
      image.removeAttribute('srcset')
      if (failed !== fallback) image.src = failed === artwork.src || failed === source ? fallback : source
    }} />
}
