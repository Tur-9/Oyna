import { useState } from 'react'
import type { ChangeEvent } from 'react'
import { api, ApiError } from '../../shared/api'
import { t, validateMessage } from '../../shared/i18n'
import { useSession } from './Session'
import type { User } from './Session'

/** A small square copy, turned the right way up and without the camera's metadata. */
async function prepared(file: File) {
  const image = await createImageBitmap(file, { imageOrientation: 'from-image' })
  const side = Math.min(image.width, image.height)
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = Math.min(side, 512)
  canvas.getContext('2d')!.drawImage(image, (image.width - side) / 2, (image.height - side) / 2, side, side, 0, 0, canvas.width, canvas.height)
  image.close()
  return new Promise<Blob>((resolve, reject) =>
    canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('empty image')), 'image/webp', 0.9))
}

export function AvatarUpload() {
  const { session, setUser } = useSession()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (session.status !== 'authenticated') return null
  const { user } = session
  const initials = user.display_name.trim().split(/\s+/).slice(0, 2).map(part => [...part][0]).join('').toUpperCase()

  async function send(method: 'POST' | 'DELETE', body?: FormData) {
    setBusy(true)
    setError('')
    try {
      setUser(await api<User>('/auth/avatar/', { method, body }))
    } catch (failure) {
      if (failure instanceof ApiError) setError(failure.fields.file?.map(validateMessage).join(' ') || failure.message)
      else setError(t('Try again shortly.'))
    } finally {
      setBusy(false)
    }
  }

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget
    const file = input.files?.[0]
    // The same file can be chosen again after a refusal.
    input.value = ''
    if (!file) return
    const body = new FormData()
    try {
      // Large phone photos are fine: only the small copy is sent.
      body.set('file', await prepared(file), 'avatar')
    } catch {
      return setError(t('Upload a JPG, PNG or WebP image up to 2 MB.'))
    }
    await send('POST', body)
  }

  return <div className="avatar-upload">
    <span className="community-avatar">{user.avatar_url ? <img src={user.avatar_url} alt={t('Your profile photo')} /> : initials}</span>
    <div>
      <div className="action-row">
        <label className="button button-outline">
          {busy ? t('Saving…') : t(user.avatar_url ? 'Change photo' : 'Add photo')}
          <input type="file" className="sr-only" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={event => void upload(event)} />
        </label>
        {user.avatar_url && <button type="button" className="button button-outline" disabled={busy} onClick={() => void send('DELETE')}>{t('Remove photo')}</button>}
      </div>
      <p className="field-hint">{t('JPG, PNG or WebP up to 2 MB.')}</p>
      {error && <p className="message message-error" role="alert">{error}</p>}
    </div>
  </div>
}
