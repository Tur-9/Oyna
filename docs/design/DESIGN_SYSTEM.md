# OYNA 3.0 — Design system

Status: implemented in `frontend/src/styles/` and `frontend/src/shared/`. Business rules come from `Oyna_Engineering/ARCHITECTURE.md` and `API_CONTRACT.md`. `index.html` in this folder is the historical v1 prototype and no longer shows the current look.

## 1. Art direction

Cinematic football, edited like a sports magazine. One photograph carries a screen; type is large and tight; interface chrome is thin. Public pages sell the game, working pages (checkout, calendar, tables) stay quiet and dense.

Rules:

- Lime marks an action, an active state or availability. It is never decoration on a section.
- A section gets its own composition. Do not repeat a row of equal cards down a page.
- No label above a heading unless it carries data, such as a request type.
- The first-time visitor decides one thing at a time: what to play, when, then confirm. Anything most people never need sits behind one button.
- Home page headings share one vertical gradient over the whole heading, all lines together (`--fade-top` to `--fade-bottom`); the gradient never uses lime. Everywhere else text is solid.
- Translucency is limited to the header, the bottom bar, the next-match widget, the round Play button and the second hero button. No emoji icons.
- Photographs are illustrative. The venue page says so, and members are shown by initials, never by a stranger's portrait.
- No invented ratings, counts or reviews.

## 2. Tokens (`styles/tokens.css`)

| Token | Light | Dark | Purpose |
|---|---|---|---|
| `--bg` | #F5F5F7 | #000000 | Page |
| `--surface` | #FFFFFF | #1C1C1E | Fields, panels, dialogs |
| `--sunken` | #E8E8ED | #161618 | Unavailable slots, empty tracks |
| `--text` | #1D1D1F | #F5F5F7 | Text |
| `--muted` | #5F5F65 | #A1A1A8 | Secondary text |
| `--border` | #DCDCE1 | #38383A | Rules |
| `--field-border` | #7C7C82 | #8E8E93 | Control outlines, at least 3:1 on every surface |
| `--lime` | #D0FA32 | #D0FA32 | Primary action, active, available. Always with dark text |
| `--strong` / `--on-strong` | #1D1D1F / #F5F5F7 | #F5F5F7 / #0B0B0C | Secondary action |
| `--night-green` | #18271C | #18271C | Pitch, photo placeholder |
| `--focus` | #3F5D12 | #D0FA32 | Focus ring |
| `--danger`, `--warning` | #A12A1E, #6F4A00 | #FFB4A8, #F3D58C | Each has a matching `-bg` |

The brief's muted grey #8D958B does not reach WCAG AA on either text background, so text uses the darker and lighter values above.

**Type.** San Francisco on Apple devices through the system font; Inter Tight Variable everywhere else and for the wordmark (Latin, Cyrillic, Kazakh, ₸), self-hosted, licence in `frontend/public/inter-tight-license.txt`. Sizes are fluid: `--step-hero` 50–140 px, `--step-5` 44–104, `--step-4` 38–68, `--step-3` 28–38, `--step-2` 22–26, `--step-1` 19, body 16, small 13. Headings weigh 650 with negative tracking. Times, prices and tables use tabular numbers.

**Space.** `--space-1` to `--space-10` (4, 8, 12, 16, 20, 24, 32, 40, 48, 64); `--gutter` 16–64, `--section` 88–176, container 1680.

**Raw values.** Component styles contain no hex colours: photo scrims use `--night-aNN` and `--chalk-aNN`, text uses `--step-*` or `--text-s/m/l`, corners use `--radius*`. Headings also carry a `vw` cap so they stay on screen at 200% text size.

**Shape.** iOS-like grouping: cards and panels 28 px, photographs 22, controls 12, menus, tabs and calls to action a full pill. Cards are white (or #1C1C1E) on a neutral grey (or black) page and have no border; only dialogs, the bottom bar and the mobile selection bar float. Card rules live in `styles/cards.css`.

**Motion.** `--fast` 180 ms for controls, `--medium` 520 for components, `--slow` 1100 for the hero; `--ease` and `--ease-out`.

## 3. Layout

| Width | Behaviour |
|---|---|
| above 1180 | Header with full labels, 12-column catalogue with a repeating 8+4 / 4+4+4 / 4+8 rhythm, sticky availability panel |
| 769–1180 | Short header labels below 1060, two-column catalogue with a wide card every fifth |
| up to 768 | Navigation becomes a floating bottom bar, filters collapse, single-column booking |
| up to 600 | Panels run edge to edge, the chosen slot stays pinned above the bottom bar, the pitch stands upright |

Checked at 1920, 1440, 1280, 1024, 768, 430, 390 and 360 px. Pages never scroll sideways; tables and tab rows scroll inside their own region.

## 4. Motion

- **Signature: the pitch line** (`PitchLine` in `shared/motion.tsx`). A chalk line leaves the hero and is drawn by a rolling ball as the home page scrolls. Every section boundary becomes a half-way line with a centre circle. Used on the home page only.
- Hero: the photo settles, two headline lines rise from their masks, then the copy slides in.
- Page changes run through `app/SmoothNavigation.tsx` (View Transitions, 460 ms): opening a detail moves forward, returning moves backward, menu sections rise, filters cross-fade. Header and bottom bar stay put. Off with reduced motion.
- `Reveal kind="wipe"` uncovers photographs; `Reveal kind="rows"` slides list rows in. Nothing fades in, so text is never below contrast.
- Community and closing headlines drift sideways with scroll, above 700 px only, using CSS scroll timelines where supported.
- With `prefers-reduced-motion` all movement is off and the line is shown complete.

## 5. Components

Shared: `Photo` (responsive decorative photograph), `VenueImage` (venue picture with fallback), `Arrow`, `Reveal`, `PitchLine`, `Field`, `Feedback`.

- `HomeHero`: the player in the centre, headline and two actions on the left, the nearest open match (live data) on the right, a round Play button leading to the finder.
- `QuickStart`: city, day, then one tap on a sport opens the filtered catalogue.
- `DayStrip`: seven days to tap; the date field stays for anything later. `BookingSteps`: time, check, booked.
- Segmented control (`segmented`, `booking-tabs`) and `chips` for one choice among a few.
- Button: `button-primary` (one per view), `button-forest` (solid, secondary), `button-outline`, `button-ghost` (on photographs), `button-danger`, `text-link`, `round-link`. Every one has hover, pressed, focus and disabled states; pending actions change their label and block a second submit.
- Venue card: photo/fallback, sport/type, sample/verification status (separate), name, city/address, price per hour, details CTA. Never fabricate ratings; show only after R2 verified review data.
- Match card: location, time/date, 5 vs 5, held count, paid count, remaining capacity, per-player price, cutoff. Distinguish pending holds from paid places. Do not label a match confirmed before server says CONFIRMED.
- Calendar: AVAILABLE, BOOKED, OWNER_BLOCK, MATCH_HOLD, PAST; disabled unavailable cells, visible text status, timezone label, price and duration. Selection is not a reservation.
- Form: field label, inline field error, summary error, loading submit, accessible confirmation. Avoid putting validation only in placeholder. Show live quote and ask to reconfirm price changes.
- Feedback: persistent error banner for action failures, transient success toast, skeleton/empty/network-error variants, retry with same idempotency key where applicable. Use aria-live for alerts in actual application.
- Dialog: title, specific outcome, safe cancel, clear primary action; focus containment and restore trigger on close in production. No card fields in mock flow.
- Workspace: role-specific nav, metric cards, calendar matrix, dense readable tables, filters, pagination, and status badges. R2 financial numbers derived from server data, not fixed demo figures.

## 6. Screen inventory and story traceability

| Screen | Route proposal | Release/story | Main UI / action |
|---|---|---|---|
| Home | / | R1 US-02,10 | Quick start by city, day and sport, real football venues, open matches, owner CTA |
| Catalog | /facilities | R1 US-02,03 | Search, city/sport/max price, pagination, no-results |
| Facility detail | /facilities/:id | R1 US-04,05 | Gallery, description, address, date/slot grid |
| Login / register | /login, /register | R1 US-01 | Player, organizer and pending venue owner registration. Staff accounts are provisioned separately. |
| Player matches | /player-games | Player matches | Publish a match from a confirmed private reservation or join a match |
| Tournaments | /tournaments | Tournaments | Browse and enter approved events. Organizers request published slots and venue owners review those requests. |
| Profile | /profile | R1 session summary; R2 editable profile | Identity, role, logout; optional preference edits in R2 |
| Reservation review | /facilities/:id/reserve | R1 US-06,07 | Date/time/duration/price, confirm, handle conflict or price change |
| My bookings | /bookings | R1 US-08,06 | Upcoming/history/cancelled; own private and eligible group bookings |
| Matches | /matches | R1 US-10,11 | City/date filters, capacity and cutoff, per-person price |
| Match detail | /matches/:id | R1 US-11,12 | Held/paid count, join/leave, confirm or expire state |
| Mock checkout | /matches/:id/payment | R1 US-12 | Explicit mock banner, amount, success/failure simulation, no card fields |
| Owner workspace | /owner | R1 US-09; analytics R2 | Operational overview, pending approval state; analytics gated |
| Owner facilities | /owner/facilities | R1 US-09 | Own venues, draft creation, edit, submit for review |
| Owner schedule | /owner/calendar | R1 US-09,05,07 | Create/edit slot, manual block, release own block, conflict response |
| Owner bookings | /owner/bookings | R1 US-09 | Filter own venue bookings, read-only protected claims |
| Owner matches | /owner/matches | R1 US-10 | Publish on a free slot, total price divisible by 10, cutoff before start |
| Admin owners / venues | /admin/owners, /admin/facilities | R1 US-09 | Approval/rejection queues, reason, owner approval before venue approval |
| Teams / players | /community | R2 | Search skill, sport, city and availability; invite or apply |
| Pricing | /owner/pricing | R2 | Effective date/time bands, peak/off-peak rules, price preview; existing quotes preserved |
| Analytics | /owner/analytics | R2 | Date/venue filters; occupancy, recovered slots, revenue and commission |
| Reviews | /facilities/:id/reviews | R2 | Verified completed booking eligibility, report/moderation |
| Notifications | /notifications | R2 | Read/unread, event links, preferences |
| Transactions/moderation | /admin/transactions, /admin/moderation | R2 enhanced admin | Mock ledger read view, reports and reasoned decisions; no real payouts |
| Map view | /facilities?view=map | R2 optional candidate | Real authorized coordinates/provider only, accessible list fallback; no invented map pins |
| Error states | all | R1/R2 | 401/403, 404, 409, 429, 5xx, empty/loading and offline |

The prototype demonstrates selected R1 screens and lightweight R2 concept views; it does not implement every route or server-side rule. Full map, translations, real pictures, production accessibility and R2 functionality are implementation work.

## 7. Core flow acceptance for design

**Private booking:** browse > filter > detail > date > available slot > review > server confirmation > My bookings. At 409 SLOT_CONFLICT clear selection and refetch availability, never show a success state. At PRICE_CHANGED render fresh quote and require explicit confirmation. Cancellation at exactly 2 hours before start allowed; later disabled with reason based on server `can_cancel`. R1 private reservation does not require online payment.

**Open match:** browse > match detail > join (pending place) > mock checkout > successful payment > show paid/held separately. Only 10 active paid participants before cutoff create a group booking. Failed payment releases pending place. Incomplete match expires and refunds simulated paid amounts once. Repeated event does not create duplicate UI entries. Group booking cannot be cancelled as private. Use server times, not browser countdown as final authority.

**Owner:** pending account can save draft but cannot publish a schedule or match. Approved owner + approved venue can manage slots, block free intervals, publish 60-minute match with total divisible by 10. Show clear conflict instead of silently overwriting. Existing reservations stay visible even if listing hidden. Review status changes require actual API.

**Admin:** authorized role only. Review owner and venue separately; reason on rejection, explicit confirmation. No trust in client role selector in final application. Use object-level checks. R2 moderation stays separate from R1 approval.

## 8. Handoff to implementation

- `index.html` is reference only; implement React + TypeScript components instead of copying its global state and inline onclick handlers. `frontend/src/shared/ui`, `features/{auth,facilities,bookings,matches,owner,admin}`.
- Connect shared API client to `/api/v1/` using sessions/CSRF and contract error codes. Use URL query filters and server timezone Asia/Almaty. Use integer KZT and server snapshots.
- Implement English first (matches coursework), then Russian/Kazakh translations with local format and font glyph verification; no fake translation toggle. Desktop and mobile QA at 390, 768, 1024, 1440 px; keyboard navigation and contrast check.
- For development use fictional sample accounts and venues. Replace fallback pitch art with verified/licensed photos and alt text; if photo missing, use fallback. Never claim a demo listing is a real partner.
- For R2 retain the full roadmap: team/player matching, refined split payment, flexible pricing, analytics, reviews, notifications, additional sports/cities and enhanced moderation. Estimate stories and capacity before committing. Real payment remains outside R1.

## Stage, sheet and widgets (December 2026)

- **Canvas**: cool mist (`--bg` `#eef0f4`, light `--glow` spots). White surfaces carry `--shadow-card`; in the dark theme they are told apart by colour, without a shadow.
- **Stage** (`.stage`, home quick start): one large 3D object, white sport cards beside it, a frosted widget with the next open match, and the week underneath. Every number comes from the API. If a filter returns more than one page of results, counts are hidden instead of guessed.
- **Photographs**: always inside a rounded card (`.photo-head`, `.photo-card`, hero, final call), never across the full window. Text on them sits on dark glass (`.glass-note`).
- **Highlighted metric**: the first analytics tile is inverted (`--strong`), the rest stay white.
- Glass is used for floating widgets, the header and the phone bar only.

### One style for every page

1. Canvas, then a tinted panel (`.stage`, `--radius-stage`), then white cards (`--radius`), then photographs (`--radius-photo`).
2. Headings use `--weight-head`; section titles use `--step-5`. The gradient stays on the home page.
3. Lime: the main action, the chosen day or time, free places. The current tab or menu item is dark (`--strong`).
4. Header menu, city switch, tabs and owner menu are the same capsule control.
5. Dark is an accent: the hero and the final call on the home page, photo heads elsewhere.
6. The footer is the last panel of the page.
