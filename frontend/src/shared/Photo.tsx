// Licensed editorial photography. Sources and licences are listed in public/art/photo/CREDITS.md.
const library = {
  hero: [[1280, 958], [1920, 1437]],
  floodlight: [[960, 600], [1920, 1200]],
  aerial: [[900, 557], [1600, 990]],
  huddle: [[800, 533], [1400, 933]],
  cage: [[960, 543], [1920, 1086]],
  court5: [[960, 543], [1920, 1086]],
  keeper: [[960, 640], [1920, 1280]],
  street: [[960, 505], [1920, 1011]],
  walk: [[640, 889], [1100, 1528]],
  corner: [[600, 750], [1000, 1250]],
  nightgoal: [[640, 800], [1100, 1375]],
} as const

export type PhotoName = keyof typeof library

/** Decorative photograph: it sets a mood and never stands for a specific venue or person, so alt stays empty. */
export function Photo({ name, sizes = '100vw', className, priority = false, portrait }: {
  name: PhotoName
  sizes?: string
  className?: string
  priority?: boolean
  portrait?: string
}) {
  const variants = library[name]
  const [width, height] = variants[variants.length - 1]
  const image = <img className={portrait ? undefined : className} alt="" width={width} height={height} sizes={sizes}
    src={`/art/photo/${name}-${variants[0][0]}.webp`}
    srcSet={variants.map(([size]) => `/art/photo/${name}-${size}.webp ${size}w`).join(', ')}
    loading={priority ? 'eager' : 'lazy'} decoding="async" fetchPriority={priority ? 'high' : undefined} />
  return portrait
    ? <picture className={className}><source media="(max-width: 700px)" srcSet={portrait} width="900" height="1406" />{image}</picture>
    : image
}
