import { useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { Route, Routes, useLocation, useNavigationType } from 'react-router-dom'

/** True when `path` is a page inside `section`; from home only a detail page counts, not a menu section. */
const inside = (path: string, section: string) => section === '/'
  ? path.split('/').length > 2
  : path.startsWith(`${section}/`)

type Place = { pathname: string }
function direction(from: Place, to: Place, pop: boolean) {
  if (from.pathname === to.pathname) return 'fade'
  if (pop || inside(from.pathname, to.pathname)) return 'back'
  return inside(to.pathname, from.pathname) ? 'forward' : 'rise'
}

/** Hold the old picture briefly while the next page loads its data, so that it arrives complete and not as a skeleton. */
async function settled() {
  const deadline = performance.now() + 300
  while (performance.now() < deadline && document.querySelector('main :is(.skeleton, .booking-skeleton)')) {
    await new Promise(resolve => setTimeout(resolve, 25))
  }
}

/**
 * Every link, button and browser "back" goes through here: the app below sees the new address
 * only inside a view transition. Opening a detail moves forward, returning moves backward, menu sections rise.
 */
export function SmoothNavigation({ children }: { children: ReactNode }) {
  const live = useLocation()
  const type = useNavigationType()
  const [shown, setShown] = useState(live)
  const latest = useRef(live)
  const swapping = useRef(false)

  useLayoutEffect(() => {
    const from = latest.current
    if (from === live) return
    latest.current = live
    const samePlace = from.pathname === live.pathname && from.search === live.search
    // A choice made on the page is only noted in the address.
    const quiet = from.pathname === live.pathname && type === 'REPLACE'
    // A redirect met while the next page is being prepared joins the transition already under way.
    if (samePlace || quiet || swapping.current || !document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setShown(live)
      return
    }
    const root = document.documentElement
    root.dataset.move = direction(from, live, type === 'POP')
    const transition = document.startViewTransition(async () => {
      swapping.current = true
      try {
        flushSync(() => setShown(latest.current))
        await settled()
      } finally {
        swapping.current = false
      }
    })
    const mine = String(performance.now())
    root.dataset.moving = mine
    // A newer navigation may skip this animation; the page itself has still changed.
    transition.ready.catch(() => undefined)
    transition.finished.catch(() => undefined).finally(() => {
      if (root.dataset.moving !== mine) return
      delete root.dataset.move
      delete root.dataset.moving
    })
  }, [live, type])

  return <Routes location={shown}><Route path="*" element={children} /></Routes>
}
