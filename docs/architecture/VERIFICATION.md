# Account and facility verification

`apps.verification` holds applications of three kinds: `ORGANIZER`, `OWNER` (the person and their business) and `FACILITY` (the right to manage one venue). Statuses are `PENDING`, `APPROVED`, `REJECTED` and `REVISION_REQUIRED`. History is written to the operations audit log.

## Roles

`User.role` stays the primary account type. A non-null `owner_status` or `organizer_status` grants that role in addition to it, so one account can hold several. Only `APPROVED` unlocks publishing venue times (owner) and creating tournaments (organizer or owner). A tournament books whole days, one to fourteen, from opening time on the first to closing time on the last. A facility appears in the catalog only after its own claim is approved.

## Required documents

| Kind | Required before approval |
| --- | --- |
| Organizer | none; an administrator can ask for an identity document with `REVISION_REQUIRED` |
| Owner | identity document; business registration for IE and LLP |
| Facility | proof of ownership, lease or authorization |

Changing the name, address or city of an approved facility returns its claim to `REVISION_REQUIRED`.

## API

| Method and path | Who | Purpose |
| --- | --- | --- |
| `GET, POST /api/v1/verification/requests/` | signed-in user | own applications; post `{kind, details}` to submit or resubmit |
| `POST /api/v1/verification/requests/{id}/documents/` | applicant | multipart `kind`, `file` |
| `DELETE /api/v1/verification/requests/{id}/documents/{doc}/` | applicant | remove before approval |
| `GET /api/v1/admin/verification/?status=&kind=&q=` | admin | queue |
| `GET /api/v1/admin/verification/{id}/` | admin | details and history |
| `POST /api/v1/admin/verification/{id}/decision/` | admin | `{decision, reason}` |
| `GET, DELETE /api/v1/admin/verification/{id}/documents/{doc}/` | admin | download (logged) or delete |

Registration with role `OWNER` or `ORGANIZER` requires the same `details` object in `verification`.

## Personal data

- Documents are PDF, JPG or PNG up to 2 MB, five per application, checked by content, encrypted with Fernet and stored in PostgreSQL. No public file URL exists and only administrators can download them.
- The key is derived from `OYNA_DOCUMENT_KEY`, or `DJANGO_SECRET_KEY` when unset. Changing it makes stored documents unreadable.
- Consent time is recorded with each submission.
- **Open legal item:** Law of the Republic of Kazakhstan No. 94-V, article 12, requires personal data to be stored in Kazakhstan. The Render and Neon deployment is in Frankfurt. Do not collect real identity documents there until storage moves and a lawyer has reviewed the consent text and retention period. There is no automatic deletion after a retention period yet.
