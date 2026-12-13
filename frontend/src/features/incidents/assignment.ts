import type { Incident, User } from '../../api/client'

export function assignmentDraft(incident: Pick<Incident, 'owner_user_id' | 'team_user_ids'>) {
  return { owner: incident.owner_user_id || '', team: [...incident.team_user_ids] }
}

export function userName(id: string | null, users: User[]) {
  return id ? users.find((user) => user.id === id)?.display_name || id : 'Not assigned'
}
