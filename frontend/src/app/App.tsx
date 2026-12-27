import { CommunityPage } from '../features/community/Discovery'
import { DiscoveryPage } from '../features/matches/Discovery'
import { MatchDetailPage } from '../features/matches/MatchDetail'
import { ParticipationPage, PaymentPage } from '../features/matches/Payments'
import { Component, Suspense, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { AuthPage, PasswordResetPage, ProfilePage } from '../features/accounts/AccountPages'
import { roleLabels, useSession } from '../features/accounts/Session'
import { CheckoutPage } from '../features/bookings/Checkout'
import { FacilityDetailPage } from '../features/facilities/FacilityDetail'
import { CatalogPage, HomePage } from '../features/facilities/Facilities'
import { InboxLink } from '../features/operations/InboxLink'
import { changeLanguage, language, t, tf } from '../shared/i18n'
import type { Language } from '../shared/i18n'
import { Feedback } from '../shared/Feedback'
import { lazyPage, warmPages } from './lazyPage'
import { leaveSafely } from './unsaved'
import { UnsavedGuard } from './UnsavedGuard'


const BookingDetailsPage = lazyPage(() => import('../features/bookings/History').then(module => module.BookingDetailsPage))
const BookingsPage = lazyPage(() => import('../features/bookings/History').then(module => module.BookingsPage))
const OwnerReservationsPage = lazyPage(() => import('../features/business/Reservations').then(module => module.OwnerReservationsPage))
const AdminPage = lazyPage(() => import('../features/business/Admin').then(module => module.AdminPage))
const VerificationPage = lazyPage(() => import('../features/verification/Verification').then(module => module.VerificationPage))
const AdminVerificationPage = lazyPage(() => import('../features/verification/AdminVerification').then(module => module.AdminVerificationPage))
const OwnerPage = lazyPage(() => import('../features/business/Owner').then(module => module.OwnerPage))
const AnalyticsPage = lazyPage(() => import('../features/operations/Analytics').then(module => module.AnalyticsPage))
const AdminOverviewPage = lazyPage(() => import('../features/operations/AdminWorkspace').then(module => module.AdminOverviewPage))
const AdminRecordsPage = lazyPage(() => import('../features/operations/AdminWorkspace').then(module => module.AdminRecordsPage))
const ReviewsPage = lazyPage(() => import('../features/reviews/Reviews').then(module => module.ReviewsPage))
const OwnerMatchesPage = lazyPage(() => import('../features/matches/OwnerMatches').then(module => module.OwnerMatchesPage))
const PlayerGameDetailPage = lazyPage(() => import('../features/matches/PlayerGames').then(module => module.PlayerGameDetailPage))
const HostPlayerGamePage = lazyPage(() => import('../features/matches/PlayerGames').then(module => module.HostPlayerGamePage))
const TournamentsPage = lazyPage(() => import('../features/tournaments/Tournaments').then(module => module.TournamentsPage))
const TournamentDetailPage = lazyPage(() => import('../features/tournaments/Tournaments').then(module => module.TournamentDetailPage))
const OrganizerTournamentsPage = lazyPage(() => import('../features/tournaments/Tournaments').then(module => module.OrganizerTournamentsPage))
const OwnerTournamentsPage = lazyPage(() => import('../features/tournaments/Tournaments').then(module => module.OwnerTournamentsPage))
const DemoCheckoutPage = lazyPage(() => import('../features/bookings/DemoCheckout').then(module => module.DemoCheckoutPage))
const HalykPaymentPage = lazyPage(() => import('../features/bookings/HalykPayment').then(module => module.default))
const PricingPage = lazyPage(() => import('../features/pricing/Pricing').then(module => module.PricingPage))
const ConfigureSplitPage = lazyPage(() => import('../features/splits/Splits').then(module => module.ConfigureSplitPage))
const SplitDetailPage = lazyPage(() => import('../features/splits/Splits').then(module => module.SplitDetailPage))
const SplitJoinPage = lazyPage(() => import('../features/splits/Splits').then(module => module.SplitJoinPage))
const SplitsPage = lazyPage(() => import('../features/splits/Splits').then(module => module.SplitsPage))
const OwnerMatchPage = lazyPage(() => import('../features/business/OwnerMatch').then(module => module.OwnerMatchPage))
const PlayerProfilePage = lazyPage(() => import('../features/community/Details').then(module => module.PlayerProfilePage))
const TeamDetailsPage = lazyPage(() => import('../features/community/Details').then(module => module.TeamDetailsPage))
const TeamRequestsPage = lazyPage(() => import('../features/community/Details').then(module => module.TeamRequestsPage))
const FriendsPage = lazyPage(() => import('../features/community/Friends').then(module => module.FriendsPage))
const ProfileEditorPage = lazyPage(() => import('../features/community/Edit').then(module => module.ProfileEditorPage))
const TeamEditorPage = lazyPage(() => import('../features/community/Edit').then(module => module.TeamEditorPage))
const NotificationsPage = lazyPage(() => import('../features/operations/Notifications').then(module => module.NotificationsPage))


type Theme = 'light' | 'dark'

function initialTheme(): Theme {
  try {
    const saved = localStorage.getItem('oyna-theme')
    if (saved === 'light' || saved === 'dark') return saved
  } catch {
    // The toggle remains available when browser storage is blocked.
  }
  return matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

function ThemeIcon({ theme }: { theme: Theme }) {
  return (
    <svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
      {theme === 'light'
        ? <path d="M20.8 14a9 9 0 0 1-10.7-10.7A9 9 0 1 0 20.8 14Z" />
        : <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5" /></>}
    </svg>
  )
}

const navIcons = {
  home: 'M4 11 12 4l8 7v9h-5v-6H9v6H4z',
  venues: 'M3 5h18v14H3zM12 5v14M12 9.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5ZM3 9h3v6H3M21 9h-3v6h3',
  matches: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 5 3.8 2.8-1.4 4.4H9.6l-1.4-4.4zM12 3v5M20.6 9.5l-4.8 1.3M17.5 19l-3.1-3.8M6.5 19l3.1-3.8M3.4 9.5l4.8 1.3',
  community: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Zm-6.5 9c.4-4 3-6 6.5-6s6.1 2 6.5 6M16 4.3a3.5 3.5 0 0 1 0 6.4M18 14.6c2 .8 3.200 2.700 3.500 5.400',
  tournaments: 'M8 3h8v5a4 4 0 0 1-8 0zm0 2H4v2a4 4 0 0 0 4 4m8-6h4v2a4 4 0 0 1-4 4m-4 1v6m-4 2h8',
  bookings: 'M4 6h16v14H4zM4 10h16M8 3v5M16 3v5M8.500 15l2.500 2.300 4.500-4.600',
  workspace: 'M4 20V10M10 20V4M16 20v-8M21 20H3',
  profile: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-8 9c.5-4.500 3.600-6.500 8-6.500s7.500 2 8 6.500',
} as const

// On phones the same navigation becomes a bottom bar, so each item carries a short visible label as well.
function NavItem({ to, icon, label, short, end }: { to: string; icon: keyof typeof navIcons; label: string; short: string; end?: boolean }) {
  return <NavLink to={to} end={end}>
    <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round"><path d={navIcons[icon]} /></svg>
    <span className="nav-full">{label}</span><span className="nav-short" aria-hidden="true">{short}</span>
  </NavLink>
}

const titles: Record<string, string> = {
  '/': 'Find your pitch',
  '/facilities': 'Sports venues',
  '/register': 'Create your account',
  '/login': 'Sign in',
  '/reset-password': 'Reset your password',
  '/profile': 'My account',
  '/verification': 'Verification',
  '/admin/verification': 'Verification requests',
  '/owner': 'Oyna Business',
  '/owner/facilities': 'Your facilities',
  '/owner/calendar': 'Facility schedule',
  '/owner/bookings': 'Facility reservations',
  '/bookings': 'My bookings',
  '/matches': 'Open matches',
  '/player-games/host': 'Host a match',
  '/tournaments': 'Tournaments',
  '/organizer/tournaments': 'Manage tournaments',
  '/owner/tournaments': 'Tournaments',
  '/community/players': 'Find players',
  '/community/teams': 'Find teams',
  '/community/teams/new': 'Create a team',
  '/community/profile': 'My player profile',
  '/community/requests': 'Invitations and applications',
  '/community/friends': 'Friends',
  '/splits': 'My booking splits',
  '/owner/pricing': 'Facility pricing',
  '/owner/matches': 'Open match management',
  '/participations': 'My matches',
  '/admin': 'Platform overview',
  '/owner/analytics': 'Analytics',
  '/admin/analytics': 'Platform analytics',
  '/notifications': 'Notifications',
  '/admin/users': 'User management',
  '/admin/reviews': 'Review moderation',
  '/admin/reports': 'Complaints and reports',
  '/admin/bookings': 'Booking inspection',
  '/admin/match-payments': 'Match mock payments',
  '/admin/split-payments': 'Split mock payments',
  '/admin/audit': 'Audit log',
  '/admin/player-matches': 'Player matches',
  '/admin/tournaments': 'Tournament moderation',
  '/admin/teams': 'Team moderation',
  '/admin/owners': 'Owner verification',
  '/admin/facilities': 'Facility verification',
}

const routeTitles: [RegExp, string][] = [
  [/^\/owner\/facilities\/[^/]+\/match$/, 'Open a match'],
  [/^\/community\/players\/[^/]+$/, 'Player profile'],
  [/^\/community\/teams\/[^/]+\/edit$/, 'Edit team'],
  [/^\/community\/teams\/[^/]+$/, 'Team profile'],
  [/^\/splits\/join\/[^/]+$/, 'Invitation to split a booking'],
  [/^\/splits\/[^/]+$/, 'Booking split'],
  [/^\/bookings\/[^/]+\/split$/, 'Split this booking'],
  [/^\/bookings\/[^/]+$/, 'Reservation details'],
  [/^\/matches\/[^/]+$/, 'Match details'],
  [/^\/player-games\/[^/]+$/, 'Match details'],
  [/^\/tournaments\/[^/]+$/, 'Tournament details'],
  [/^\/demo-checkout\/[^/]+$/, 'Demo payment'],
  [/^\/booking-payment\/[^/]+$/, 'Halyk sandbox checkout'],
  [/^\/payments\/[^/]+$/, 'Mock payment'],
  [/^\/facilities\/[^/]+\/reserve$/, 'Review reservation'],
  [/^\/facilities\/[^/]+\/reviews$/, 'Facility reviews'],
  [/^\/facilities\/[^/]+$/, 'Venue details'],
]

class RouteErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (this.state.failed) {
      return <Feedback title={t("Could not load this page")} error>
        <button className="button button-outline" onClick={() => window.location.reload()}>{t("Reload page")}</button>
      </Feedback>
    }
    return this.props.children
  }
}

export function App() {
  const [theme, setTheme] = useState(initialTheme)
  const [lang, setLang] = useState(language)
  const { session } = useSession()
  const location = useLocation()
  const pathname = location.pathname.replace(/\/+$/, '') || '/'
  const priorRoute = useRef(pathname)
  const main = useRef<HTMLElement>(null)
  const [scrolled, setScrolled] = useState(false)
  const user = session.status === 'authenticated' ? session.user : null

  useEffect(() => {
    const root = document.documentElement
    // Colours switch at once: cross-fading every surface would pass through unreadable contrast.
    root.classList.add('theme-switching')
    root.dataset.theme = theme
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#000000' : '#EEF0F4')
    void root.offsetHeight
    const frame = requestAnimationFrame(() => root.classList.remove('theme-switching'))
    return () => cancelAnimationFrame(frame)
  }, [theme])

  useEffect(warmPages, [])

  useEffect(() => {
    const update = () => setScrolled(window.scrollY > 32)
    update()
    window.addEventListener('scroll', update, { passive: true })
    return () => window.removeEventListener('scroll', update)
  }, [])

  useEffect(() => {
    document.documentElement.lang = lang
    document.title = `${t(titles[pathname] ?? routeTitles.find(([pattern]) => pattern.test(pathname))?.[1] ?? 'Page not found')} | Oyna`
    if (priorRoute.current !== pathname) {
      main.current?.focus({ preventScroll: true })
      window.scrollTo(0, 0)
      priorRoute.current = pathname
    }
  }, [pathname, lang])

  function toggleTheme() {
    const next = theme === 'light' ? 'dark' : 'light'
    setTheme(next)
    try {
      localStorage.setItem('oyna-theme', next)
    } catch {
      // The selected theme still applies to the current page.
    }
  }

  if (location.pathname !== pathname) {
    return <Navigate to={{ pathname, search: location.search, hash: location.hash }} state={location.state} replace />
  }

  return (
    <>
      <UnsavedGuard />
      <a href="#main-content" className="skip-link">{t("Skip to content")}</a>
      <div className="shell">
        <header className="site-header" data-scrolled={scrolled}>
          <Link to="/" className="brand" translate="no" aria-label={t("Oyna home")}>{t("oyna")}<span>.</span></Link>
          <nav className="site-nav" aria-label={t("Main navigation")}>
            <NavItem to="/" end icon="home" label={t("Home")} short={t("Home")} />
            <NavItem to="/facilities" icon="venues" label={t("Find a venue")} short={t("Venues")} />
            <NavItem to="/matches" icon="matches" label={t("Open matches")} short={t("Matches")} />
            <NavItem to="/tournaments" icon="tournaments" label={t("Tournaments")} short={t("Tournaments")} />
            <NavItem to="/community" icon="community" label={t("Community")} short={t("Teams")} />
            {user?.can_book && <NavItem to="/bookings" icon="bookings" label={t("My bookings")} short={t("Bookings")} />}
            {user?.owner_status && <NavItem to="/owner" icon="workspace" label={t("Workspace")} short={t("Panel")} />}
            {user?.organizer_status && !user.owner_status && <NavItem to="/organizer/tournaments" icon="workspace" label={t("Manage tournaments")} short={t("Panel")} />}
            {user?.role === 'ADMIN' && <NavItem to="/admin" icon="workspace" label={t("Admin")} short={t("Panel")} />}
            {user && <NavItem to="/profile" icon="profile" label={user.role === 'PLAYER' ? t("My account") : tf("{0} account", t(roleLabels[user.role]))} short={t("Profile")} />}
          </nav>
          <div className="header-actions">
            {user && <InboxLink key={user.id} />}
            <select className="language-select" aria-label={t('Language')} value={lang} onChange={event => {
              const value = event.target.value as Language
              leaveSafely(() => {
                changeLanguage(value)
                setLang(value)
              })
            }}>
              <option value="en" lang="en">{t("EN")}</option><option value="ru" lang="ru">{t("RU")}</option><option value="kk" lang="kk">ҚАЗ</option>
            </select>
            <button className="icon-button theme-toggle" type="button" onClick={toggleTheme} aria-label={tf("Switch to {0} theme", t(theme === 'light' ? 'dark' : 'light'))}>
              <ThemeIcon theme={theme} />
            </button>
            {!user && session.status !== 'loading' && <NavLink className="button header-login" to="/login">{t("Sign in")}</NavLink>}
          </div>
        </header>
        <main id="main-content" ref={main} tabIndex={-1}>
          <RouteErrorBoundary key={pathname + lang}><div className="page"><Suspense fallback={<Feedback title={t("Loading page…")} />}><Routes key={lang}>
            <Route path="/" element={<HomePage showOwnerCta={session.status === 'anonymous'} />} />
            <Route path="/facilities" element={<CatalogPage />} />
            <Route path="/facilities/:id" element={<FacilityDetailPage />} />
            <Route path="/facilities/:id/reserve" element={<CheckoutPage />} />
            <Route path="/facilities/:id/reviews" element={<ReviewsPage />} />
            <Route path="/notifications" element={<NotificationsPage />} />
            <Route path="/owner/analytics" element={<AnalyticsPage />} />
            <Route path="/admin" element={<AdminOverviewPage />} />
            <Route path="/admin/analytics" element={<AnalyticsPage admin />} />
            <Route path="/admin/:segment" element={<AdminRecordsPage />} />
            <Route path="/bookings" element={<BookingsPage />} />
            <Route path="/demo-checkout/:id" element={<DemoCheckoutPage />} />
            <Route path="/booking-payment/:id" element={<HalykPaymentPage />} />
            <Route path="/bookings/:id/split" element={<ConfigureSplitPage />} />
            <Route path="/splits" element={<SplitsPage />} />
            <Route path="/splits/join/:code" element={<SplitJoinPage />} />
            <Route path="/splits/:id" element={<SplitDetailPage />} />
            <Route path="/community" element={<Navigate to="/community/players" replace />} />
            <Route path="/community/players" element={<CommunityPage kind="players" />} />
            <Route path="/community/players/:id" element={<PlayerProfilePage />} />
            <Route path="/community/profile" element={<ProfileEditorPage />} />
            <Route path="/community/teams" element={<CommunityPage kind="teams" />} />
            <Route path="/community/teams/new" element={<TeamEditorPage />} />
            <Route path="/community/teams/:id" element={<TeamDetailsPage />} />
            <Route path="/community/teams/:id/edit" element={<TeamEditorPage />} />
            <Route path="/community/requests" element={<TeamRequestsPage />} />
            <Route path="/community/friends" element={<FriendsPage />} />
            <Route path="/owner/pricing" element={<PricingPage />} />
            <Route path="/matches" element={<DiscoveryPage />} />
            <Route path="/matches/:id" element={<MatchDetailPage />} />
            <Route path="/player-games" element={<Navigate to="/matches" replace />} />
            <Route path="/player-games/host" element={<HostPlayerGamePage />} />
            <Route path="/player-games/:id" element={<PlayerGameDetailPage />} />
            <Route path="/tournaments" element={<TournamentsPage />} />
            <Route path="/tournaments/:id" element={<TournamentDetailPage />} />
            <Route path="/organizer/tournaments" element={<OrganizerTournamentsPage />} />
            <Route path="/owner/tournaments" element={<OwnerTournamentsPage />} />
            <Route path="/payments/:id" element={<PaymentPage />} />
            <Route path="/participations" element={<ParticipationPage />} />
            <Route path="/owner/matches" element={<OwnerMatchesPage />} />
            <Route path="/bookings/:id" element={<BookingDetailsPage />} />
            <Route path="/owner" element={<OwnerPage />} />
            <Route path="/owner/facilities" element={<OwnerPage />} />
            <Route path="/owner/facilities/:id/match" element={<OwnerMatchPage />} />
            <Route path="/owner/calendar" element={<OwnerPage />} />
            <Route path="/owner/bookings" element={<OwnerReservationsPage />} />
            <Route path="/admin/owners" element={<AdminPage />} />
            <Route path="/admin/facilities" element={<AdminPage />} />
            <Route path="/login" element={<AuthPage key="login" mode="login" />} />
            <Route path="/reset-password" element={<PasswordResetPage />} />
            <Route path="/register" element={<AuthPage key="register" mode="register" />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/verification" element={<VerificationPage />} />
            <Route path="/admin/verification" element={<AdminVerificationPage />} />
            <Route path="*" element={
              <section className="feedback">
                <h1>{t("Page not found")}</h1>
                <Link className="button button-primary" to="/">{t("Back to home")}</Link>
              </section>
            } />
          </Routes></Suspense></div></RouteErrorBoundary>
        </main>
        <footer className="site-footer">
          <div className="footer-line">
            <span className="footer-tagline">{t("Find your pitch.")} {t("Play your rules.")}</span>
            <span>{t("Kazakhstan")}</span>
          </div>
          <span className="footer-wordmark" translate="no" aria-hidden="true">oyna<i>.</i></span>
        </footer>
      </div>
    </>
  )
}
