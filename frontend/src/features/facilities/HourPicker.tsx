import { localTime, money } from '../../shared/almaty'
import { t } from '../../shared/i18n'
import { SlotPrice, SlotStatus, SlotTime } from './Calendar'
import { slotRun, toggleRun } from './slots'
import type { Slot } from './types'

/** The chosen hours as one period, or nothing while no hour is chosen. */
export function pickedRun(slots: Slot[], picked: string[]) {
  // Keeps the leading run that is still free, in case someone else takes an hour meanwhile.
  const run = slotRun(slots, picked[0], picked.length)
  if (!run.length) return undefined
  return {
    run, slot_id: run[0].id, starts_at: run[0].starts_at, ends_at: run[run.length - 1].ends_at,
    total_price_kzt: run.reduce((sum, slot) => sum + slot.total_price_kzt, 0),
    minutes: run.reduce((sum, slot) => sum + slot.duration_minutes, 0),
  }
}

/** One hour or several neighbouring ones, chosen the way a reservation is. */
export function HourPicker({ slots, picked, pick }: { slots: Slot[]; picked: string[]; pick: (ids: string[]) => void }) {
  const chosen = pickedRun(slots, picked)
  return <>
    <p className="muted">{t("For several hours, tap neighbouring times one after another.")}</p>
    <div className="slot-grid" role="group" aria-label={t("Published times")}>
      {slots.map(slot => <button key={slot.id} type="button" className="slot-choice" disabled={!slot.bookable}
        aria-pressed={Boolean(chosen?.run.includes(slot))} onClick={() => pick(toggleRun(chosen?.run ?? [], slot))}>
        <strong><SlotTime slot={slot} /></strong><SlotPrice slot={slot} /><SlotStatus state={slot.availability} />
      </button>)}
    </div>
    {chosen && <p role="status"><strong>{localTime(chosen.starts_at)}–{localTime(chosen.ends_at)} · {money(chosen.total_price_kzt)}</strong> · {chosen.minutes} {t("minutes selected.")}</p>}
  </>
}
