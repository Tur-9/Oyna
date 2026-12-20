import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { OpsDialog } from '../features/operations/Controls'
import { t } from '../shared/i18n'
import { hasUnsaved, leaveSafely, noteHistoryIndex, onAsk, watchForms } from './unsaved'

/** Asks before a link, the browser's "back" or closing the tab would discard a half-filled form. */
export function UnsavedGuard() {
  const location = useLocation()
  const [action, setAction] = useState<{ run: () => void } | null>(null)
  useEffect(noteHistoryIndex, [location])

  useEffect(() => {
    let passClick = false
    onAsk(run => setAction({ run }))
    const unwatch = watchForms()

    function click(event: MouseEvent) {
      if (passClick || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
      const link = event.target instanceof Element && event.target.closest<HTMLAnchorElement>('a[href]')
      if (!link || link.target || link.origin !== window.location.origin) return
      if (link.pathname === window.location.pathname && link.search === window.location.search) return
      if (!hasUnsaved()) return
      event.preventDefault()
      event.stopPropagation()
      leaveSafely(() => {
        passClick = true
        link.click()
        passClick = false
      })
    }
    function unload(event: BeforeUnloadEvent) {
      if (hasUnsaved()) event.preventDefault()
    }
    document.addEventListener('click', click, true)
    window.addEventListener('beforeunload', unload)
    return () => {
      onAsk(null)
      unwatch()
      document.removeEventListener('click', click, true)
      window.removeEventListener('beforeunload', unload)
    }
  }, [])

  if (!action) return null
  return <OpsDialog title={t("Leave without saving?")} close={() => setAction(null)} pending={false}>
    <p className="muted">{t("Your changes on this page will be lost.")}</p>
    <div className="action-row dialog-actions">
      <button type="button" className="button button-outline" data-dialog-initial onClick={() => setAction(null)}>{t("Keep editing")}</button>
      <button type="button" className="button button-danger" onClick={() => { setAction(null); action.run() }}>{t("Leave without saving")}</button>
    </div>
  </OpsDialog>
}
