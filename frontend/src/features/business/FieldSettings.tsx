import { Field } from '../../shared/Form'
import { formatDate, t } from '../../shared/i18n'
import { amenityFlags, fieldTypes, surfaces } from '../facilities/types'
import type { OwnedFacility } from '../facilities/types'
import { gameFormats } from '../facilities/types'

// 2024-01-01 was a Monday, which is day 0 on the server.
const weekday = (day: number) => formatDate(new Date(Date.UTC(2024, 0, 1 + day, 12)), { weekday: 'short', timeZone: 'UTC' })

export function fieldSettingsFrom(form: FormData) {
  const value = (name: string) => String(form.get(name) ?? '')
  const optionalNumber = (name: string) => value(name) ? Number(value(name)) : null
  return {
    field_type: value('field_type'), surface: value('surface'),
    length_m: optionalNumber('length_m'), width_m: optionalNumber('width_m'),
    game_formats: form.getAll('game_format').map(String),
    max_players: optionalNumber('max_players'),
    ...Object.fromEntries(amenityFlags.map(([flag]) => [flag, form.has(flag)])),
    slot_minutes: Number(value('slot_minutes')),
    working_days: form.getAll('working_day').map(Number),
    closed_dates: value('closed_dates').split(/[\s,]+/).filter(Boolean),
    bookings_enabled: form.has('bookings_enabled'),
    auto_schedule: form.has('auto_schedule'),
  }
}

export function FieldSettings({ venue, autoByDefault, formats }: { venue: OwnedFacility | null; autoByDefault: boolean; formats: boolean }) {
  return <>
    <Field label={t("Field type")}>{id => <select id={id} name="field_type" defaultValue={venue?.field_type ?? ''}>
      <option value="">{t("Not specified")}</option>
      {Object.entries(fieldTypes).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
    </select>}</Field>
    <Field label={t("Surface")}>{id => <select id={id} name="surface" defaultValue={venue?.surface ?? ''}>
      <option value="">{t("Not specified")}</option>
      {Object.entries(surfaces).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
    </select>}</Field>
    <Field label={t("Length (m)")}>{id => <input id={id} name="length_m" type="number" min="1" max="300" defaultValue={venue?.length_m ?? ''} />}</Field>
    <Field label={t("Width (m)")}>{id => <input id={id} name="width_m" type="number" min="1" max="200" defaultValue={venue?.width_m ?? ''} />}</Field>
    <Field label={t("Maximum players")}>{id => <input id={id} name="max_players" type="number" min="1" max="200" defaultValue={venue?.max_players ?? ''} />}</Field>
    {formats && <fieldset className="sports-options span-all"><legend>{t("Football format")}</legend>
      {gameFormats.map(format => <label key={format}><input type="checkbox" name="game_format" value={format} defaultChecked={venue?.game_formats.includes(format)} /> {format}</label>)}
    </fieldset>}
    <fieldset className="sports-options span-all"><legend>{t("Facilities on site")}</legend>
      {amenityFlags.map(([flag, label]) => <label key={flag}><input type="checkbox" name={flag} defaultChecked={venue?.[flag]} /> {t(label)}</label>)}
    </fieldset>
    <Field label={t("Time slot length")}>{id => <select id={id} name="slot_minutes" defaultValue={venue?.slot_minutes ?? 60}>
      {[30, 60, 90, 120].map(minutes => <option key={minutes} value={minutes}>{minutes} {t("minutes")}</option>)}
    </select>}</Field>
    <Field label={t("Closed dates")} help={t("Dates as YYYY-MM-DD, separated by commas.")}>{id => <input id={id} name="closed_dates" defaultValue={venue?.closed_dates.join(', ')} />}</Field>
    <fieldset className="sports-options span-all"><legend>{t("Working days")}</legend>
      {[0, 1, 2, 3, 4, 5, 6].map(day => <label key={day}><input type="checkbox" name="working_day" value={day} defaultChecked={venue ? venue.working_days.includes(day) : true} /> {weekday(day)}</label>)}
    </fieldset>
    <label className="span-all check-control"><input name="auto_schedule" type="checkbox" defaultChecked={venue ? venue.auto_schedule : autoByDefault} /> {t("Create time slots automatically from the working hours")}</label>
    <label className="span-all check-control"><input name="bookings_enabled" type="checkbox" defaultChecked={venue?.bookings_enabled ?? true} /> {t("Accept bookings")}</label>
  </>
}
