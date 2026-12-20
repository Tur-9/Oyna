import { lazy } from 'react'
import type { ComponentType } from 'react'

const loaders: (() => Promise<unknown>)[] = []

/** A lazy page that opens without a loading flash once its code has been fetched ahead of time. */
export function lazyPage<Props extends object>(load: () => Promise<ComponentType<Props>>) {
  let ready: { default: ComponentType<Props> } | undefined
  const fetchPage = () => load().then(page => (ready = { default: page }))
  loaders.push(fetchPage)
  return lazy(() => ready
    // React reads an already settled thenable at once, without showing the fallback
    ? { then: (resolve: (page: typeof ready) => void) => resolve(ready) } as unknown as Promise<{ default: ComponentType<Props> }>
    : fetchPage())
}

/** Fetch the remaining pages while the browser is idle. A failed fetch is retried when the page is opened. */
export function warmPages() {
  if ((navigator as { connection?: { saveData?: boolean } }).connection?.saveData) return () => undefined
  const timer = setTimeout(() => loaders.forEach(load => load().catch(() => undefined)), 1500)
  return () => clearTimeout(timer)
}
