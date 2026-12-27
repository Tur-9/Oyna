import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { api, ApiError } from '../../shared/api'
import { Feedback } from '../../shared/Feedback'
import { Field, RequestError } from '../../shared/Form'
import { dateTime, t, tf } from '../../shared/i18n'
import { useResource } from '../../shared/useResource'
import { useSession } from '../accounts/Session'
import type { User } from '../accounts/Session'
import type { OwnedFacility } from '../facilities/types'
import { applicationFrom } from './application'
import { ApplicationFields } from './Fields'
import { businessLabels, documentLabels, kindLabels, statusLabels } from './types'
import type { DocumentKind, VerificationRequest, VerificationStatus } from './types'

export function VerificationPill({ status }: { status: VerificationStatus }) {
  const tone = status === 'APPROVED' ? '' : status === 'REJECTED' ? 'pill-rejected' : 'pill-pending'
  return <span className={`pill ${tone}`}>{t(statusLabels[status])}</span>
}

const unlocked = {
  ORGANIZER: 'Verification lets you request tournament slots and shows a Verified badge.',
  OWNER: 'Verification lets you publish venue times, accept reservations and shows a Verified badge.',
  FACILITY: 'Verification publishes this facility in the public catalog.',
}

function useAction(done: () => void) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  async function run(task: () => Promise<unknown>) {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await task()
      done()
    } catch (failure) {
      setError(failure instanceof ApiError ? failure : new ApiError(0, { code: 'ACTION_FAILED', message: 'Try again shortly.' }))
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, run }
}

export function SubmittedDetails({ row }: { row: VerificationRequest }) {
  const details: [string, string | undefined][] = [
    ['First name', row.first_name], ['Last name', row.last_name], ['Phone number', row.phone],
    ['Business type', row.business_type && t(businessLabels[row.business_type])],
    ['Company or business name', row.organization_name], ['BIN or IIN', row.business_id],
    ['Legal address', row.legal_address], ['Links', row.links],
    ['Facility', row.facility ? `${row.facility.name}, ${row.facility.address}` : ''],
  ]
  return <dl className="profile-details">{details.filter(([, value]) => value).map(([label, value]) =>
    <div key={label}><dt>{t(label)}</dt><dd>{value}</dd></div>)}</dl>
}

function ApplicationForm({ kind, initial, done }: { kind: 'ORGANIZER' | 'OWNER'; initial?: VerificationRequest; done: () => void }) {
  const { busy, error, run } = useAction(done)
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const details = applicationFrom(new FormData(event.currentTarget))
    void run(() => api('/verification/requests/', { body: { kind, details } }))
  }
  return <form onSubmit={submit}>
    <RequestError error={error} />
    <fieldset disabled={busy} className="editor-grid" aria-label={t("Verification details")}>
      <ApplicationFields kind={kind} initial={initial} errors={error?.fields} />
      <div className="span-all"><button className="button button-primary" type="submit">
        {busy ? t("Saving…") : initial ? t("Correct and resubmit") : t("Submit for verification")}</button></div>
    </fieldset>
  </form>
}

function Documents({ row, done }: { row: VerificationRequest; done: () => void }) {
  const { busy, error, run } = useAction(done)
  const locked = row.status === 'APPROVED'
  const offered: DocumentKind[] = row.kind === 'FACILITY' ? ['FACILITY_RIGHT']
    : row.kind === 'ORGANIZER' ? ['IDENTITY']
      : row.business_type === 'INDIVIDUAL' ? ['IDENTITY'] : ['IDENTITY', 'BUSINESS_REGISTRATION']
  function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    void run(async () => {
      await api(`/verification/requests/${row.id}/documents/`, { body: new FormData(form) })
      form.reset()
    })
  }
  return <div>
    <h3>{t("Documents")}</h3>
    <RequestError error={error} />
    {row.missing_documents.length > 0 && <p className="message" role="status">
      {t("Upload the required documents:")} {row.missing_documents.map(kind => t(documentLabels[kind])).join(', ')}</p>}
    {row.kind === 'ORGANIZER' && !row.documents.length && <p className="muted">{t("An identity document is only needed if an administrator asks for it.")}</p>}
    <ul>{row.documents.map(document => <li key={document.id}>
      {t(documentLabels[document.kind])}: {document.filename}{' '}
      {!locked && <button type="button" className="text-link" disabled={busy}
        onClick={() => void run(() => api(`/verification/requests/${row.id}/documents/${document.id}/`, { method: 'DELETE' }))}>{t("Delete")}</button>}
    </li>)}</ul>
    {!locked && <form onSubmit={upload}><fieldset disabled={busy} className="editor-grid" aria-label={t("Upload a document")}>
      <Field label="Document type">{id => <select id={id} name="kind">
        {offered.map(kind => <option key={kind} value={kind}>{t(documentLabels[kind])}</option>)}
      </select>}</Field>
      <Field label="File" help="PDF, JPG or PNG, up to 2 MB.">{id => <input id={id} name="file" type="file" accept=".pdf,.jpg,.jpeg,.png" required />}</Field>
      <div className="span-all"><button className="button button-outline" type="submit">{busy ? t("Saving…") : t("Upload")}</button></div>
    </fieldset></form>}
  </div>
}

function RequestCard({ row, done }: { row: VerificationRequest; done: () => void }) {
  const [editing, setEditing] = useState(false)
  const resubmit = useAction(done)
  const returned = row.status === 'REJECTED' || row.status === 'REVISION_REQUIRED'
  return <section className="surface workspace-panel">
    <div className="section-heading">
      <h2>{t(kindLabels[row.kind])}{row.facility && `: ${row.facility.name}`}</h2>
      <VerificationPill status={row.status} />
    </div>
    {row.admin_comment && <p className={`message ${row.status === 'REJECTED' ? 'message-error' : ''}`} role="status">
      <strong>{t("Administrator comment")}:</strong> {row.admin_comment}</p>}
    <p className="muted">{t(unlocked[row.kind])}</p>
    <p className="muted">{tf("Updated {0}", dateTime(row.updated_at))}</p>
    <SubmittedDetails row={row} />
    <Documents row={row} done={done} />
    {row.status !== 'APPROVED' && row.kind !== 'FACILITY' && (editing
      ? <ApplicationForm kind={row.kind} initial={row} done={() => { setEditing(false); done() }} />
      : <button type="button" className="button button-outline" onClick={() => setEditing(true)}>{t("Edit my information")}</button>)}
    {returned && row.facility && <>
      <RequestError error={resubmit.error} />
      <p className="muted">{t("After correcting the documents, send the request again.")}</p>
      <button type="button" className="button button-primary" disabled={resubmit.busy}
        onClick={() => void resubmit.run(() => api('/verification/requests/', {
          body: { kind: 'FACILITY', details: { facility_id: row.facility?.id, consent: true } },
        }))}>{t("Submit again")}</button>
    </>}
  </section>
}

function FacilityClaims({ rows, done }: { rows: VerificationRequest[]; done: () => void }) {
  const venues = useResource<OwnedFacility[]>('/owner/facilities/')
  const { busy, error, run } = useAction(done)
  if (venues.result.status !== 'ready') return null
  const open = venues.result.data.filter(venue => !rows.some(row => row.facility?.id === venue.id))
  return <section className="surface workspace-panel">
    <h2>{t("Right to manage your facilities")}</h2>
    <p className="muted">{t("Each facility is checked separately. Add the facility, then attach proof of ownership, lease or authorization.")}</p>
    <RequestError error={error} />
    {!venues.result.data.length && <Link className="button button-outline" to="/owner/facilities">{t("Add a facility")}</Link>}
    {open.map(venue => <form key={venue.id} onSubmit={event => {
      event.preventDefault()
      void run(() => api('/verification/requests/', { body: { kind: 'FACILITY', details: { facility_id: venue.id, consent: true } } }))
    }}>
      <label className="check-row"><input type="checkbox" required />{tf("I confirm that I may manage {0} and consent to the check.", venue.name)}</label>
      <button type="submit" className="button button-primary" disabled={busy}>{t("Start facility verification")}</button>
    </form>)}
  </section>
}

function Content({ user }: { user: User }) {
  const { setUser } = useSession()
  const { result, retry } = useResource<VerificationRequest[]>('/verification/requests/')
  const [applying, setApplying] = useState<'ORGANIZER' | 'OWNER' | null>(null)
  function done() {
    setApplying(null)
    retry()
    api<User>('/auth/me/').then(setUser, () => undefined)
  }
  if (result.status === 'loading') return <Feedback title={t("Loading verification records…")} />
  if (result.status === 'error') return <Feedback title={t("Could not load your verification")} error>
    <p>{result.error.message}</p><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  const rows = result.data
  const available = ([['OWNER', user.owner_status], ['ORGANIZER', user.organizer_status]] as const)
    .filter(([kind, status]) => status !== 'APPROVED' && !rows.some(row => row.kind === kind))
    .map(([kind]) => kind)
  return <>
    {available.map(kind => <section className="surface workspace-panel" key={kind}>
      <h2>{t(kind === 'OWNER' ? "Become a venue owner" : "Become an organizer")}</h2>
      <p className="muted">{t(unlocked[kind])}</p>
      {applying === kind ? <ApplicationForm kind={kind} done={done} />
        : <button type="button" className="button button-outline" onClick={() => setApplying(kind)}>{t("Start verification")}</button>}
    </section>)}
    {rows.map(row => <RequestCard key={row.id} row={row} done={done} />)}
    {user.owner_status && <FacilityClaims rows={rows} done={done} />}
  </>
}

export function VerificationPage() {
  const { session, retry } = useSession()
  if (session.status === 'loading') return <Feedback title={t("Checking your session…")} />
  if (session.status === 'error') return <Feedback page title={t("Session unavailable")} error>
    <p>{session.message}</p><button className="button button-outline" onClick={retry}>{t("Try again")}</button>
  </Feedback>
  if (session.status !== 'authenticated') return <Navigate to="/login" replace />
  if (session.user.role === 'ADMIN') return <Navigate to="/admin/verification" replace />
  return <section className="booking-shell">
    <h1>{t("Verification")}</h1>
    <p className="muted">{t("Only administrators can see your documents and business identifiers.")}</p>
    <Content user={session.user} />
  </section>
}
