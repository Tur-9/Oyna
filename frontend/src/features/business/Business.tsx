import { t } from '../../shared/i18n'
import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'
import { Link, Navigate, NavLink, useLocation } from 'react-router-dom'
import { useSession } from '../accounts/Session'
import { Feedback } from '../../shared/Feedback'
import type { Status } from '../facilities/types'

const labels = { APPROVED: 'Approved', PENDING: 'Pending review', REJECTED: 'Rejected', REVISION_REQUIRED: 'Revision required' }

export function ReviewStatus({ status }: { status: Status }) {
  return <span className={`pill ${status === 'PENDING' || status === 'REVISION_REQUIRED' ? 'pill-pending' : status === 'REJECTED' ? 'pill-rejected' : ''}`}>{t(labels[status])}</span>
}

export function BusinessLayout({ role, children }: { role: 'OWNER' | 'ADMIN'; children: ReactNode }) {
  const { session, retry } = useSession()
  const { pathname } = useLocation()
  const workspaceNav = useRef<HTMLElement>(null)
  useEffect(() => {
    const media = window.matchMedia('(max-width: 768px)')
    function revealActivePage() {
      const nav = workspaceNav.current
      const active = nav?.querySelector('[aria-current="page"]')
      if (nav && active && nav.scrollWidth > nav.clientWidth) {
        const rail = nav.getBoundingClientRect()
        const item = active.getBoundingClientRect()
        if (item.left < rail.left || item.right > rail.right) nav.scrollLeft += item.left - rail.left - 4
      }
    }
    revealActivePage()
    media.addEventListener('change', revealActivePage)
    return () => media.removeEventListener('change', revealActivePage)
  }, [pathname, session.status])
  if (session.status === 'loading') return <Feedback title={t("Checking your session…")} />
  if (session.status === 'error') return <Feedback page title={t("Session unavailable")} error>
    <p>{session.message}</p><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  if (session.status !== 'authenticated') return <Navigate to="/login" replace />
  if (role === 'OWNER' ? !session.user.owner_status : session.user.role !== role) return <Feedback page title={t("Access restricted")} error>
    <p>{role === 'OWNER' ? t("This workspace requires a venue owner account.") : t("This workspace requires an admin account.")}</p>
    <Link to="/profile" className="button button-outline">{t("My account")}</Link>
  </Feedback>
  const links = role === 'OWNER'
    ? [['/owner', 'Overview'], ['/owner/facilities', 'My fields'], ['/owner/calendar', 'Calendar'], ['/owner/bookings', 'Manage bookings'], ['/owner/matches', 'Open matches'], ['/owner/tournaments', 'Tournaments'], ['/owner/pricing', 'Pricing'], ['/owner/analytics', 'Analytics']]
    : [['/admin', 'Overview'], ['/admin/users', 'Users'], ['/admin/verification', 'Verification'], ['/admin/owners', 'Owners'], ['/admin/facilities', 'Facilities'],
      ['/admin/bookings', 'Bookings'], ['/admin/reviews', 'Reviews'], ['/admin/reports', 'Reports'],
      ['/admin/player-matches', 'Player matches'], ['/admin/tournaments', 'Tournaments'], ['/admin/teams', 'Teams'],
      ['/admin/match-payments', 'Match payments'], ['/admin/split-payments', 'Split payments'], ['/admin/audit', 'Audit log'],
      ['/admin/analytics', 'Analytics']]
  return <div className="business-layout">
    <aside className="workspace business-nav">
      <div className="business-brand"><Link className="brand" translate="no" to="/">{t("oyna")}<span>.</span></Link><strong>{role === 'OWNER' ? t("BUSINESS") : t("ADMIN")}</strong></div>
      <nav ref={workspaceNav} aria-label={role === 'OWNER' ? t("Business workspace") : t("Admin workspace")}>
        {links.map(([path, label]) => <NavLink to={path} end key={path} aria-current={pathname === path ? 'page' : undefined}>{t(label)}</NavLink>)}
      </nav>
    </aside>
    <div className="business-main">{children}</div>
  </div>
}
