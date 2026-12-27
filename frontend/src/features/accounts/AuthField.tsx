import { t, validateMessage } from '../../shared/i18n'
import { useId, useState } from 'react'
import type { ComponentProps } from 'react'

export function AuthField({ label, errors, hint, ...props }: ComponentProps<'input'> & {
  label: string
  errors?: string[]
  hint?: string
}) {
  const id = useId()
  const [shown, setShown] = useState(false)
  const isPassword = props.type === 'password'
  const feedbackId = errors?.length || hint ? `${id}-feedback` : undefined
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className={isPassword ? 'password-field' : undefined}>
        <input {...props} type={isPassword && shown ? 'text' : props.type} id={id} aria-invalid={errors?.length ? true : undefined} aria-describedby={feedbackId} />
        {isPassword && <button className="icon-button password-toggle" type="button" aria-pressed={shown} aria-controls={id} aria-label={t("Show password")} onClick={() => setShown(value => !value)}>
          <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
            <path d="M2 12s3.600-7 10-7 10 7 10 7-3.600 7-10 7S2 12 2 12Z" /><circle cx="12" cy="12" r="3" />{shown && <path d="M4 20 20 4" />}
          </svg>
        </button>}
      </div>
      {errors?.length
        ? <div className="field-error" id={feedbackId}>{errors.map(validateMessage).join(' ')}</div>
        : hint && <div className="field-hint" id={feedbackId}>{t(hint)}</div>}
    </div>
  )
}
