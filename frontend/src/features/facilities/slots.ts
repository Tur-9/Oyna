import type { Slot } from './types'

export const MAX_SLOTS = 12

/** The back-to-back bookable slots starting at `id`, at most `count` of them. */
export function slotRun(slots: Slot[], id: string | undefined, count: number): Slot[] {
  const run: Slot[] = []
  let next = slots.find(slot => slot.id === id)
  while (next?.bookable && run.length < Math.min(count, MAX_SLOTS)) {
    run.push(next)
    const end: string = next.ends_at
    next = slots.find(slot => slot.starts_at === end)
  }
  return run
}
