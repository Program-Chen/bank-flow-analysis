import type { Project } from '../types/project'

const ACTIVE_PROJECT_KEY = 'active_project_id'

export function rememberProjectId(projectId?: string): string {
  const value = projectId?.trim() || ''
  if (value) {
    localStorage.setItem(ACTIVE_PROJECT_KEY, value)
    if (typeof window !== 'undefined') {
      try {
        const url = new URL(window.location.href)
        if (url.searchParams.get('project_id') !== value) {
          url.searchParams.set('project_id', value)
          window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`)
        }
      } catch {
        // Some desktop webviews may not expose a replaceable URL during startup.
      }
    }
  }
  return value
}

export function resolveProjectId(projects: Project[], queryProjectId?: unknown): string {
  const queryId = typeof queryProjectId === 'string' ? queryProjectId : ''
  const savedId = localStorage.getItem(ACTIVE_PROJECT_KEY) || ''
  const selected = [queryId, savedId].find((id) => projects.some((project) => project.id === id)) || projects[0]?.id || ''
  return rememberProjectId(selected)
}
