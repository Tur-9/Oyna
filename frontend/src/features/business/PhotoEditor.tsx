import { useState } from 'react'
import { api, ApiError } from '../../shared/api'
import { RequestError } from '../../shared/Form'
import { t, tf } from '../../shared/i18n'
import { VenueImage } from '../../shared/VenueImage'
import type { OwnedFacility } from '../facilities/types'

export async function uploadPhoto(venueId: string, file: File) {
  const body = new FormData()
  body.set('file', file)
  return api<OwnedFacility>(`/owner/facilities/${venueId}/photos/`, { body })
}

export function PhotoEditor({ venue, changed }: { venue: OwnedFacility; changed: () => void }) {
  const [images, setImages] = useState(venue.images)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiError | null>(null)

  async function run(action: () => Promise<OwnedFacility>) {
    if (busy) return
    setBusy(true)
    setFailure(null)
    try {
      setImages((await action()).images)
      changed()
    } catch (error) {
      if (!(error instanceof ApiError)) throw error
      setFailure(error)
    } finally {
      setBusy(false)
    }
  }
  const remove = (id: number) => api<OwnedFacility>(`/owner/facilities/${venue.id}/photos/${id}/`, { method: 'DELETE' })

  return <div className="span-all">
    <h3>{t("Photos")}</h3>
    <RequestError error={failure} />
    <div className="photo-editor">
      {images.map((image, index) => <figure key={image.id}>
        <VenueImage url={image.url} alt={image.alt_text} />
        <figcaption className="action-row">
          <label className="button button-outline">{t("Replace")}
            <input className="sr-only" type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} aria-label={tf("Replace photo {0}", index + 1)} onChange={event => {
              const file = event.currentTarget.files?.[0]
              event.currentTarget.value = ''
              // Upload first, so a refused file leaves the old photo in place.
              if (file) void run(async () => { await uploadPhoto(venue.id, file); return remove(image.id) })
            }} />
          </label>
          <button type="button" className="button button-danger-outline" disabled={busy} aria-label={tf("Delete photo {0}", index + 1)} onClick={() => void run(() => remove(image.id))}>{t("Delete")}</button>
        </figcaption>
      </figure>)}
    </div>
    <label className="button button-outline">{t("Add photo")}
      <input className="sr-only" type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} aria-label={t("Add photo")} onChange={event => {
        const file = event.currentTarget.files?.[0]
        event.currentTarget.value = ''
        if (file) void run(() => uploadPhoto(venue.id, file))
      }} />
    </label>
    <p className="field-hint">{t("JPG, PNG or WebP up to 2 MB.")}</p>
  </div>
}
