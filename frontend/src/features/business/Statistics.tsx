import { money } from '../../shared/almaty'
import { Feedback } from '../../shared/Feedback'
import { t } from '../../shared/i18n'
import { useResource } from '../../shared/useResource'

type Total = { count: number; value: number }
type Counts = { upcoming: number; completed: number; cancelled: number; value: number }
type Stats = Counts & {
  facilities_total: number
  facilities_active: number
  online: Total
  manual: Total
  manual_online: Total
  manual_offline: Total
  demo: Total
  own_matches: number
  facilities: (Counts & { id: string; name: string })[]
}

export function Statistics() {
  const { result, retry } = useResource<Stats>('/owner/stats/')
  if (result.status === 'loading') return <p role="status" className="muted">{t("Loading statistics…")}</p>
  if (result.status === 'error') return <Feedback title={t("Could not load statistics")} error>
    <button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  const data = result.data
  return <section className="surface workspace-panel" aria-labelledby="statistics-title">
    <h2 id="statistics-title">{t("Booking statistics")}</h2>
    <p className="message">{t("Booking amounts include demo checkouts and hand-entered prices. They are not revenue.")}</p>
    <div className="metric-grid metric-grid-reservations stats-grid">
      {([
        ['Total fields', data.facilities_total], ['Active fields', data.facilities_active],
        ['Upcoming bookings', data.upcoming], ['Completed bookings', data.completed],
        ['Cancelled bookings', data.cancelled], ['Total booking value', money(data.value)],
        ['Demo payments (not income)', `${data.demo.count} · ${money(data.demo.value)}`],
        ['Your own matches (not income)', data.own_matches],
      ] as const).map(([label, value]) => <div className="surface metric" key={label}><span>{t(label)}</span><strong>{value}</strong></div>)}
    </div>
    <div className="table-region" role="region" aria-label={t("Bookings by source")} tabIndex={0}>
      <table>
        <thead><tr><th scope="col">{t("Booking source")}</th><th scope="col">{t("Bookings")}</th><th scope="col">{t("Booking value")}</th></tr></thead>
        <tbody>{([
          ['Online through Oyna', data.online], ['Added by you: online', data.manual_online], ['Added by you: offline', data.manual_offline],
        ] as const).map(([label, total]) => <tr key={label}><th scope="row">{t(label)}</th><td>{total.count}</td><td>{money(total.value)}</td></tr>)}</tbody>
      </table>
    </div>
    <div className="table-region" role="region" aria-label={t("Statistics by field")} tabIndex={0}>
      <table>
        <thead><tr><th scope="col">{t("Field")}</th><th scope="col">{t("Upcoming")}</th><th scope="col">{t("Completed")}</th><th scope="col">{t("Cancelled")}</th><th scope="col">{t("Booking value")}</th></tr></thead>
        <tbody>{data.facilities.map(row => <tr key={row.id}><th scope="row">{row.name}</th><td>{row.upcoming}</td><td>{row.completed}</td><td>{row.cancelled}</td><td>{money(row.value)}</td></tr>)}</tbody>
      </table>
    </div>
  </section>
}
