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

// Tapping next to the run extends it, tapping either end shrinks it, anything else starts over.
export function toggleRun(chosen: Slot[], slot: Slot): string[] {
  const ids = chosen.map(item => item.id)
  if (ids[0] === slot.id) return ids.slice(1)
  if (ids[ids.length - 1] === slot.id) return ids.slice(0, -1)
  if (chosen.length && chosen.length < MAX_SLOTS) {
    if (chosen[chosen.length - 1].ends_at === slot.starts_at) return [...ids, slot.id]
    if (slot.ends_at === chosen[0].starts_at) return [slot.id, ...ids]
  }
  return [slot.id]
}
