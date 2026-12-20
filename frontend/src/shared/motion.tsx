import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'

const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches

/** Adds `is-in` once the element enters the viewport. CSS decides how each kind moves; content is never hidden without JS. */
export function Reveal({ kind, className = '', children }: {
  kind: 'wipe' | 'rows' | 'lines'; className?: string; children: ReactNode
}) {
  const node = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const element = node.current
    if (!element || reduced() || !('IntersectionObserver' in window)) return
    element.classList.add('is-waiting')
    const observer = new IntersectionObserver(entries => {
      if (!entries.some(entry => entry.isIntersecting)) return
      element.classList.remove('is-waiting')
      element.classList.add('is-in')
      observer.disconnect()
    }, { rootMargin: '0px 0px -12% 0px' })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return <div ref={node} className={`reveal-${kind} ${className}`}>{children}</div>
}

type Key = { focus: number; length: number }

/** Corner-rounded route through the page gutters, with a centre circle wherever it crosses a section boundary. */
function buildRoute(width: number, height: number, boundaries: number[]) {
  const gutter = Math.max(8, Math.min(width * .022, 32))
  const right = width - gutter
  const corner = Math.min(34, gutter * 1.4 + 6)
  const circle = Math.min(26, width * .05)
  const start = width * .67
  let d = `M${start} 0V${corner}`
  let side: 'left' | 'right' = 'right'
  const first = corner * 2
  d += `Q${start} ${first} ${start + corner} ${first}H${right - corner}Q${right} ${first} ${right} ${first + corner}`
  const stops = [first]
  for (const y of boundaries) {
    const from = side === 'right' ? right : gutter
    const to = side === 'right' ? gutter : right
    const way = side === 'right' ? -1 : 1
    const mid = width / 2
    d += `V${y - corner}Q${from} ${y} ${from + way * corner} ${y}H${mid - way * circle}`
    d += `a${circle} ${circle} 0 1 ${way === 1 ? 1 : 0} ${way * circle * 2} 0a${circle} ${circle} 0 1 ${way === 1 ? 1 : 0} ${-way * circle * 2} 0`
    d += `H${to - way * corner}Q${to} ${y} ${to} ${y + corner}`
    stops.push(y)
    side = side === 'right' ? 'left' : 'right'
  }
  d += `V${height}`
  return { d, stops }
}

/**
 * Signature motion: one chalk line leaves the hero, is drawn by the rolling ball as the page scrolls
 * and turns every section boundary into a half-way line.
 */
export function PitchLine() {
  const svg = useRef<SVGSVGElement>(null)
  const ball = useRef<HTMLImageElement>(null)
  useEffect(() => {
    const element = svg.current
    const marker = ball.current
    const flow = element?.parentElement
    if (!element || !marker || !flow) return
    const [track, line] = element.querySelectorAll('path')
    const still = reduced()
    let keys: Key[] = []
    let total = 0
    let current = 0
    let frame = 0

    function lengthAt(focus: number) {
      if (!keys.length || focus <= keys[0].focus) return 0
      for (let index = 1; index < keys.length; index += 1) {
        const a = keys[index - 1], b = keys[index]
        if (focus <= b.focus) return a.length + (b.length - a.length) * (focus - a.focus) / Math.max(1, b.focus - a.focus)
      }
      return total
    }
    function place(length: number) {
      line.style.strokeDashoffset = String(total - length)
      const point = line.getPointAtLength(length)
      const radius = marker!.offsetWidth / 2
      marker!.style.transform = `translate(${point.x - radius}px, ${point.y - radius}px) rotate(${length / Math.max(1, radius)}rad)`
    }
    function step() {
      frame = 0
      const target = lengthAt(window.innerHeight * .62 - flow!.getBoundingClientRect().top)
      current += (target - current) * .16
      if (Math.abs(target - current) < .6) current = target
      place(current)
      if (current !== target) frame = requestAnimationFrame(step)
    }
    function schedule() { if (!frame && !still) frame = requestAnimationFrame(step) }
    function measure() {
      const box = flow!.getBoundingClientRect()
      const sections = [...flow!.querySelectorAll<HTMLElement>(':scope > section')]
      const boundaries = sections.slice(1).map(section => section.getBoundingClientRect().top - box.top)
      const route = buildRoute(box.width, box.height, boundaries)
      element!.setAttribute('viewBox', `0 0 ${box.width} ${box.height}`)
      for (const path of [track, line]) path.setAttribute('d', route.d)
      total = line.getTotalLength()
      line.style.strokeDasharray = String(total)
      // Horizontal runs have no height of their own, so each gets a band of scrolling to be drawn in.
      const samples = 900
      const heights = Array.from({ length: samples + 1 }, (_, index) => line.getPointAtLength(total * index / samples).y)
      const band = 170, arc = 130
      keys = [{ focus: 0, length: 0 }]
      for (const y of route.stops) {
        const near = y === route.stops[0] ? 60 : arc
        const begin = heights.findIndex(value => value >= y - near)
        const end = heights.length - 1 - [...heights].reverse().findIndex(value => value <= y + near)
        keys.push({ focus: y - band, length: total * Math.max(0, begin) / samples }, { focus: y + band, length: total * end / samples })
      }
      keys.push({ focus: box.height, length: total })
      keys = keys.filter((key, index) => !index || key.focus > 0).sort((a, b) => a.focus - b.focus)
      if (still) { line.style.strokeDashoffset = '0'; place(total * .5); line.style.strokeDashoffset = '0' } else { place(Math.min(current, total)); schedule() }
    }
    const observer = new ResizeObserver(measure)
    observer.observe(flow)
    window.addEventListener('scroll', schedule, { passive: true })
    measure()
    return () => { observer.disconnect(); window.removeEventListener('scroll', schedule); cancelAnimationFrame(frame) }
  }, [])
  return <>
    <svg ref={svg} className="pitch-line" aria-hidden="true" fill="none"><path className="pitch-line-track" /><path className="pitch-line-drawn" /></svg>
    <img ref={ball} className="pitch-line-ball" src="/art/photo/ball.webp" alt="" width="320" height="320" />
  </>
}
