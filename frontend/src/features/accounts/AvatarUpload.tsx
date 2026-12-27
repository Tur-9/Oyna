import { useState } from 'react'
import type { ChangeEvent } from 'react'
import { api, ApiError } from '../../shared/api'
import { t, validateMessage } from '../../shared/i18n'
import { useSession } from './Session'
import type { User } from './Session'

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

  function upload(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget
    const file = input.files?.[0]
    // The same file can be chosen again after a refusal.
    input.value = ''
    if (!file) return
    if (file.size > 2 * 1024 * 1024) return setError(t('Upload a JPG, PNG or WebP image up to 2 MB.'))
    const body = new FormData()
    body.set('file', file)
    void send('POST', body)
  }

  return <div className="avatar-upload">
    <span className="community-avatar">{user.avatar_url ? <img src={user.avatar_url} alt={t('Your profile photo')} /> : initials}</span>
    <div>
      <div className="action-row">
        <label className="button button-outline">
          {busy ? t('Saving…') : t(user.avatar_url ? 'Change photo' : 'Add photo')}
          <input type="file" className="sr-only" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={upload} />
        </label>
        {user.avatar_url && <button type="button" className="button button-outline" disabled={busy} onClick={() => void send('DELETE')}>{t('Remove photo')}</button>}
      </div>
      <p className="field-hint">{t('JPG, PNG or WebP up to 2 MB.')}</p>
      {error && <p className="message message-error" role="alert">{error}</p>}
    </div>
  </div>
}
