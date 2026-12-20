/**
 * Forms marked with `data-unsaved` are compared with the state they had when the person first touched them.
 * `data-unsaved="changed"` marks work that lives outside form fields.
 */
const before = new WeakMap<HTMLFormElement, string>()

const snapshot = (form: HTMLFormElement) => JSON.stringify([...form.elements].map(field =>
  field instanceof HTMLInputElement && (field.type === 'checkbox' || field.type === 'radio') ? field.checked
    : field instanceof HTMLInputElement || field instanceof HTMLSelectElement || field instanceof HTMLTextAreaElement ? field.value
      : null))

function remember(event: Event) {
  const form = event.target instanceof Element && event.target.closest<HTMLFormElement>('form[data-unsaved]')
  if (form && !before.has(form)) before.set(form, snapshot(form))
}
// Safari does not focus a checkbox on click, hence the second event.
export function watchForms() {
  document.addEventListener('focusin', remember, true)
  document.addEventListener('pointerdown', remember, true)
  return () => {
    document.removeEventListener('focusin', remember, true)
    document.removeEventListener('pointerdown', remember, true)
  }
}

/** Call after a successful save of a form that stays on screen. */
export const markSaved = (form: HTMLFormElement) => { before.set(form, snapshot(form)) }

export const hasUnsaved = () => [...document.querySelectorAll<HTMLFormElement>('form[data-unsaved]')].some(form =>
  form.dataset.unsaved === 'changed' || (before.has(form) && before.get(form) !== snapshot(form)))

let ask: ((proceed: () => void) => void) | null = null
export const onAsk = (handler: typeof ask) => { ask = handler }

/** Runs the action at once, or after a confirmation when it would discard unsaved changes. */
export function leaveSafely(action: () => void) {
  if (ask && hasUnsaved()) ask(action)
  else action()
}

const historyIndex = () => Number(window.history.state?.idx ?? 0)
let index = 0
export const noteHistoryIndex = () => { index = historyIndex() }

let passing = false
let restoring = false
// Window listeners run in the order they were added, so this one is added on import, before the router's own.
window.addEventListener('popstate', event => {
  if (restoring) {
    restoring = false
    event.stopImmediatePropagation()
    return
  }
  const delta = Number(event.state?.idx ?? 0) - index
  if (passing || !delta || !ask || !hasUnsaved()) {
    passing = false
    return
  }
  // The address has already changed: put it back, then ask.
  event.stopImmediatePropagation()
  restoring = true
  window.history.go(-delta)
  ask(() => {
    passing = true
    window.history.go(delta)
  })
})
