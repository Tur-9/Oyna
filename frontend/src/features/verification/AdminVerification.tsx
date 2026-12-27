import { useState } from 'react'
import type { FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../../shared/api'
import { Feedback } from '../../shared/Feedback'
import { Field, RequestError } from '../../shared/Form'
import { dateTime, t, tf } from '../../shared/i18n'
import { useResource } from '../../shared/useResource'
import { BusinessLayout } from '../business/Business'
import type { Page } from '../community/types'
import { PageLinks } from '../operations/Controls'
import { documentLabels, kindLabels, statusLabels } from './types'
import type { VerificationRequest } from './types'
import { SubmittedDetails, VerificationPill } from './Verification'

type Row = VerificationRequest & {
  applicant: { id: string; display_name: string; email: string }
  decided_by: string | null
  history: { previous: VerificationRequest['status'] | ''; current: VerificationRequest['status'] | ''; reason: string; actor: string; created_at: string }[]
}

function Review({ row, close, done }: { row: Row; close: () => void; done: () => void }) {
  const [decision, setDecision] = useState('APPROVED')
  const [pending, setPending] = useState(false)
  const [failure, setFailure] = useState<ApiError | null>(null)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const reason = String(new FormData(event.currentTarget).get('reason'))
    setPending(true)
    setFailure(null)
    try {
      await api(`/admin/verification/${row.id}/decision/`, { body: { decision, reason, revision: row.revision } })
      done()
    } catch (error) {
      setFailure(error instanceof ApiError ? error : new ApiError(0, { code: 'ACTION_FAILED', message: 'The decision could not be saved.' }))
    } finally {
      setPending(false)
    }
  }
  return <div className="inline-editor admin-editor">
    <h3>{t(kindLabels[row.kind])}: {row.applicant.display_name} ({row.applicant.email})</h3>
    <SubmittedDetails row={row} />
    <h3>{t("Documents")}</h3>
    {!row.documents.length && <p className="muted">{t("No documents uploaded.")}</p>}
    <ul>{row.documents.map(document => <li key={document.id}>{t(documentLabels[document.kind])}:{' '}
      <a className="text-link" href={`/api/v1/admin/verification/${row.id}/documents/${document.id}/`} download>{document.filename}</a></li>)}</ul>
    {row.missing_documents.length > 0 && <p className="message">
      {t("Upload the required documents:")} {row.missing_documents.map(kind => t(documentLabels[kind])).join(', ')}</p>}
    <h3>{t("Status history")}</h3>
    <ul>{row.history.map((item, index) => <li key={index}>{dateTime(item.created_at)} · {item.actor} · {item.current ? t(statusLabels[item.current]) : item.reason}{item.current && item.reason ? ` · ${item.reason}` : ''}</li>)}</ul>
    <RequestError error={failure} />
    <form onSubmit={submit}><fieldset disabled={pending} className="editor-grid" aria-label={t("Review details")}>
      <Field label="Decision">{id => <select id={id} value={decision} onChange={event => setDecision(event.currentTarget.value)}>
        <option value="APPROVED">{t("Approve")}</option>
        <option value="REVISION_REQUIRED">{t("Request more information")}</option>
        <option value="REJECTED">{t("Reject")}</option>
      </select>}</Field>
      <div className="span-all"><Field label="Comment">{id => <textarea id={id} name="reason" maxLength={500} required={decision !== 'APPROVED'} rows={2} />}</Field></div>
      <div className="span-all action-row">
        <button type="submit" className="button button-primary">{pending ? t("Saving…") : t("Confirm decision")}</button>
        <button type="button" className="button button-outline" onClick={close}>{t("Cancel")}</button>
      </div>
    </fieldset></form>
  </div>
}

function Queue() {
  const [query, setQuery] = useSearchParams()
  const filters = new URLSearchParams({ page_size: '20' })
  for (const key of ['status', 'kind', 'q', 'page']) { const value = query.get(key); if (value) filters.set(key, value) }
  const { result, retry } = useResource<Page<Row>>(`/admin/verification/?${filters}`)
  const [target, setTarget] = useState<Row | null>(null)
  function filter(name: string, value: string) {
    setTarget(null)
    setQuery(old => { old.delete('page'); if (value) old.set(name, value); else old.delete(name); return old })
  }
  return <>
    <div className="page-intro business-intro"><h1>{t("Verification requests")}</h1>
      <p className="muted">{t("Check the person, the business and the right to manage each facility.")}</p></div>
    <section className="surface workspace-panel">
      <div className="editor-grid">
        <Field label="Verification status">{id => <select id={id} value={query.get('status') ?? ''} onChange={event => filter('status', event.currentTarget.value)}>
          <option value="">{t("All statuses")}</option>
          {Object.entries(statusLabels).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
        </select>}</Field>
        <Field label="Verification type">{id => <select id={id} value={query.get('kind') ?? ''} onChange={event => filter('kind', event.currentTarget.value)}>
          <option value="">{t("All types")}</option>
          {Object.entries(kindLabels).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
        </select>}</Field>
      </div>
      <form className="ops-filters admin-queue-filter" key={query.get('q') ?? ''} onSubmit={event => {
        event.preventDefault()
        filter('q', String(new FormData(event.currentTarget).get('q') ?? '').trim())
      }}>
        <Field label="Search records">{id => <input id={id} name="q" defaultValue={query.get('q') ?? ''} maxLength={120} />}</Field>
        <button type="submit" className="button button-outline">{t("Search")}</button>
      </form>
      {target && <Review key={target.id} row={target} close={() => setTarget(null)} done={() => { setTarget(null); retry() }} />}
      {result.status === 'loading' && <p role="status">{t("Loading verification records…")}</p>}
      {result.status === 'error' && <Feedback title={t("Could not load review queue")} error>
        <p>{result.error.message}</p><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
      </Feedback>}
      {result.status === 'ready' && (result.data.results.length === 0 ? <p className="schedule-notice muted">{t("No records match this status.")}</p> :
        <div className="table-region" tabIndex={0} role="region" aria-label={t("Verification queue")}>
          <table><thead><tr><th scope="col">{t("Applicant")}</th><th scope="col">{t("Verification")}</th><th scope="col">{t("Action")}</th></tr></thead>
            <tbody>{result.data.results.map(row => <tr key={row.id}>
              <th scope="row">{row.applicant.display_name}<small>{row.applicant.email}</small></th>
              <td><VerificationPill status={row.status} /><small>{t(kindLabels[row.kind])}{row.facility && `: ${row.facility.name}`}</small></td>
              <td><button className="button button-outline" type="button" aria-label={tf("Review {0}", row.applicant.display_name)} onClick={() => setTarget(row)}>{t("Review")}</button></td>
            </tr>)}</tbody>
          </table>
        </div>)}
      {result.status === 'ready' && <PageLinks value={result.data} query={query} />}
    </section>
  </>
}

export function AdminVerificationPage() {
  return <BusinessLayout role="ADMIN"><Queue /></BusinessLayout>
}
