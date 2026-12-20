import { t } from './i18n'
import type { ReactNode } from 'react'

export function Feedback({ title, children, error = false, page = false }: {
  title: string
  children?: ReactNode
  error?: boolean
  /** The message is the whole page, so its title is the page heading */
  page?: boolean
}) {
  const Heading = page ? 'h1' : 'h2'
  return (
    <div className={`feedback ${error ? 'feedback-error' : ''}`} role={error ? 'alert' : 'status'}>
      <Heading>{t(title)}</Heading>
      {children}
    </div>
  )
}

export function LocationPin() {
  return (
    <svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
      <path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z" />
      <circle cx="12" cy="10" r="2.5" />
    </svg>
  )
}
