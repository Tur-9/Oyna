import { useState } from 'react'
import { t, validateMessage } from '../../shared/i18n'
import { Field } from '../../shared/Form'
import { businessLabels } from './types'
import type { VerificationRequest } from './types'

/** The application fields, shared by registration and the verification page. */
export function ApplicationFields({ kind, initial, errors = {} }: {
  kind: 'ORGANIZER' | 'OWNER'; initial?: VerificationRequest; errors?: Record<string, string[] | undefined>
}) {
  const [business, setBusiness] = useState<string>(initial?.business_type || 'INDIVIDUAL')
  const company = kind === 'OWNER' && business !== 'INDIVIDUAL'
  function input(name: string, label: string, props: React.ComponentProps<'input'> = {}) {
    return <Field label={label}>{id => <>
      <input id={id} name={name} aria-invalid={errors[name] ? true : undefined} {...props} />
      {errors[name] && <span className="field-error">{errors[name].map(validateMessage).join(' ')}</span>}
    </>}</Field>
  }
  return <>
    {input('first_name', 'First name', { required: true, maxLength: 60, autoComplete: 'given-name', defaultValue: initial?.first_name })}
    {input('last_name', 'Last name', { required: true, maxLength: 60, autoComplete: 'family-name', defaultValue: initial?.last_name })}
    {input('phone', 'Phone number', { required: true, type: 'tel', maxLength: 30, autoComplete: 'tel', placeholder: '+7 700 000 00 00', defaultValue: initial?.phone })}
    {kind === 'OWNER' && <Field label="Business type">{id =>
      <select id={id} name="business_type" value={business} onChange={event => setBusiness(event.currentTarget.value)}>
        {Object.entries(businessLabels).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
      </select>}</Field>}
    {company && <>
      {input('organization_name', 'Company or business name', { required: true, maxLength: 120, defaultValue: initial?.organization_name })}
      {input('business_id', 'BIN or IIN (12 digits)', { required: true, inputMode: 'numeric', pattern: '[0-9]{12}', maxLength: 12, defaultValue: initial?.business_id })}
      {input('legal_address', 'Legal address', { required: true, maxLength: 200, defaultValue: initial?.legal_address })}
    </>}
    {kind === 'ORGANIZER' && input('organization_name', 'Team or organization name (optional)', { maxLength: 120, defaultValue: initial?.organization_name })}
    {input('links', kind === 'OWNER' ? 'Website or Instagram (optional)' : 'Social media links (optional)', { maxLength: 300, defaultValue: initial?.links })}
    <label className="check-row span-all"><input type="checkbox" name="consent" required />
      {t("I consent to Oyna collecting and processing this personal data to verify my account.")}</label>
    {errors.consent && <span className="field-error">{errors.consent.map(validateMessage).join(' ')}</span>}
  </>
}
