import { t } from '../../shared/i18n'
import { useSession } from './Session'

/** Why this account cannot book or play here. Renders nothing for accounts that can. */
export function RoleNotice() {
  const { session } = useSession()
  if (session.status !== 'authenticated' || session.user.can_play) return null
  return <p className="message" role="status">{session.user.role === 'ADMIN'
    ? t("An admin account is for checks and moderation. It cannot book venues or play matches.")
    : t("An organizer account runs tournaments. It cannot book venues or play matches. To play, sign in with a player account.")}</p>
}
