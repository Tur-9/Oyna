import { almatyToday, shiftDay } from '../../shared/almaty'
import { formatDate, t } from '../../shared/i18n'

const part = (day: string, options: Intl.DateTimeFormatOptions) => formatDate(new Date(day + 'T12:00:00Z'), { ...options, timeZone: 'UTC' })

/** A week of days to tap, so nobody has to open a calendar for the usual case. */
export function DayStrip({ value, onChange, label, anyLabel, note }: {
  value: string
  onChange: (day: string) => void
  label: string
  anyLabel?: string
  /** A short line under the number; an empty string still keeps its place. */
  note?: (day: string) => string
}) {
  const today = almatyToday()
  const start = value > shiftDay(today, 6) ? shiftDay(value, -3) : today
  const days = Array.from({ length: 7 }, (_, index) => shiftDay(start, index))
  return <div className="day-strip" role="group" aria-label={label}>
    {anyLabel && <button type="button" className="day-any" aria-pressed={!value} onClick={() => onChange('')}>{anyLabel}</button>}
    {days.map(day => <button type="button" key={day} aria-pressed={value === day} onClick={() => onChange(day)}>
      <span>{day === today ? t("Today") : day === shiftDay(today, 1) ? t("Tomorrow") : part(day, { weekday: 'short' })}</span>
      <strong>{Number(day.slice(8))}</strong>
      <span className="sr-only">{part(day, { month: 'short' })}</span>
      {note && <span className="day-note">{note(day)}</span>}
    </button>)}
  </div>
}
