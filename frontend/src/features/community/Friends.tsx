import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Feedback } from '../../shared/Feedback'
import { t } from '../../shared/i18n'
import { ResourcePanel } from '../../shared/ResourcePanel'
import { useMutation } from '../../shared/useMutation'
import { useResource } from '../../shared/useResource'
import { isPlayerRole, useSession } from '../accounts/Session'
import { PlayerAccess } from '../bookings/History'
import { Avatar, CommunityShell, MutationFeedback } from './CommunityUI'
import type { PlayerStub } from './types'

type Friendship = { id: string; status: 'FRIENDS' | 'INCOMING' | 'OUTGOING' }
type Friend = Friendship & { player: PlayerStub }

function Person({ player }: { player: PlayerStub }) {
  return <div className="community-card-identity">
    <Avatar player={player} />
    {player.id ? <Link className="text-link" to={`/community/players/${player.id}`}>{player.display_name}</Link> : <strong>{t(player.display_name)}</strong>}
  </div>
}

function FriendsContent() {
  const resource = useResource<Friend[]>('/community/friends/', 15000)
  const mutation = useMutation()
  async function act(row: Friend, action: 'accept' | 'remove') {
    await mutation.submit(`/community/friends/${row.id}/${action}/`, {})
    resource.retry()
  }
  const sections: [Friend['status'], string][] = [['INCOMING', 'Friend requests'], ['FRIENDS', 'My friends'], ['OUTGOING', 'Sent requests']]
  return <>
    <h1>{t("Friends")}</h1>
    <p className="muted">{t("Add a player from their profile, then invite them to your matches.")} <Link className="text-link" to="/community/players">{t("Find players")}</Link></p>
    <MutationFeedback {...mutation} />
    <ResourcePanel resource={resource} label={t("friends")}>{rows => rows.length ? <>
      {sections.map(([status, title]) => {
        const group = rows.filter(row => row.status === status)
        return group.length > 0 && <section key={status} className="surface community-section">
          <h2>{t(title)}</h2>
          <ul className="friend-list">{group.map(row => <li key={row.id}>
            <Person player={row.player} />
            <div className="action-row">
              {status === 'INCOMING' && <button type="button" className="button button-primary" disabled={mutation.busy}
                onClick={() => void act(row, 'accept')}>{t("Accept")}</button>}
              <button type="button" className="button button-outline" disabled={mutation.busy} onClick={() => void act(row, 'remove')}>
                {t(status === 'INCOMING' ? "Decline" : status === 'OUTGOING' ? "Cancel request" : "Remove friend")}</button>
            </div>
          </li>)}</ul>
        </section>
      })}
    </> : <Feedback title={t("No friends yet")} />}</ResourcePanel>
  </>
}

export function FriendsPage() {
  return <PlayerAccess><CommunityShell><FriendsContent /></CommunityShell></PlayerAccess>
}

function FriendActions({ id }: { id: string }) {
  const resource = useResource<{ friendship: Friendship | null }>(`/community/players/${id}/friend/`)
  const mutation = useMutation()
  if (resource.result.status !== 'ready') return null
  const friendship = resource.result.data.friendship
  async function send(path: string) {
    await mutation.submit(path, {})
    resource.retry()
  }
  const busy = mutation.busy
  return <div className="friend-actions">
    <div className="action-row">
      {!friendship && <button type="button" className="button button-primary" disabled={busy}
        onClick={() => void send(`/community/players/${id}/friend/`)}>{t("Add friend")}</button>}
      {friendship?.status === 'INCOMING' && <button type="button" className="button button-primary" disabled={busy}
        onClick={() => void send(`/community/friends/${friendship.id}/accept/`)}>{t("Accept friend request")}</button>}
      {friendship?.status === 'FRIENDS' && <span className="pill">✓ {t("Friends")}</span>}
      {friendship?.status === 'OUTGOING' && <span className="pill pill-pending">{t("Friend request sent")}</span>}
      {friendship && <button type="button" className="button button-outline" disabled={busy}
        onClick={() => void send(`/community/friends/${friendship.id}/remove/`)}>
        {t(friendship.status === 'INCOMING' ? "Decline" : friendship.status === 'OUTGOING' ? "Cancel request" : "Remove friend")}</button>}
    </div>
    <MutationFeedback {...mutation} />
  </div>
}

export function FriendButton({ id }: { id: string }) {
  const { session } = useSession()
  if (session.status !== 'authenticated' || !isPlayerRole(session.user.role) || !session.user.can_play || session.user.id === id) return null
  return <FriendActions id={id} />
}

function InviteList({ endpoint, playing }: { endpoint: string; playing: (string | null)[] }) {
  const resource = useResource<Friend[]>('/community/friends/')
  const mutation = useMutation()
  const [invited, setInvited] = useState<string[]>([])
  if (resource.result.status !== 'ready') return null
  const friends = resource.result.data.filter(row => row.status === 'FRIENDS' && row.player.id && !playing.includes(row.player.id))
  return <section className="surface detail-panel invite-friends">
    <h2>{t("Invite friends")}</h2>
    {friends.length ? <ul className="friend-list">{friends.map(row => <li key={row.id}>
      <Person player={row.player} />
      <button type="button" className="button button-outline" disabled={mutation.busy || invited.includes(row.id)} onClick={async () => {
        if (await mutation.submit(endpoint, { player_id: row.player.id })) setInvited(previous => [...previous, row.id])
      }}>{t(invited.includes(row.id) ? "Invited" : "Invite")}</button>
    </li>)}</ul> : <p className="muted">{t("No friends left to invite.")} <Link className="text-link" to="/community/friends">{t("Friends")}</Link></p>}
    <MutationFeedback {...mutation} />
  </section>
}

export function InviteFriends(props: { endpoint: string; playing: (string | null)[] }) {
  const { session } = useSession()
  return session.status === 'authenticated' && isPlayerRole(session.user.role) && session.user.can_play ? <InviteList {...props} /> : null
}
