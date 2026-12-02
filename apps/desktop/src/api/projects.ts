import { apiClient } from './client'
import axios from 'axios'
import { RequestCache } from '../utils/requestCache'

const detailRequests = new RequestCache()
const versionRequests = new RequestCache()
const projectRevisions = new Map<string, number>()

function invalidateCacheKey(key: string): void {
  detailRequests.invalidate(candidate => candidate === key)
}

function cachedDetailRequest<T>(key: string, loader: () => Promise<T>, ttl = 60_000): Promise<T> {
  return detailRequests.get(key, loader, ttl)
}
export function clearProjectDetailCache(projectId: string): void {
  projectRevisions.set(projectId, (projectRevisions.get(projectId) ?? 0) + 1)
  detailRequests.invalidate(key => key.includes(`:${projectId}:`) || key === 'global:projects')
  versionRequests.invalidate(key => key === projectId)
}
function projectDataVersion(projectId: string): Promise<number> {
  return versionRequests.get(projectId, async () => {
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/state`)
    return Number(data.data_version ?? 0)
  }, 3000)
}
async function versionedDetailRequest<T>(projectId: string, key: string, loader: () => Promise<T>): Promise<T> {
  const revision = projectRevisions.get(projectId) ?? 0
  projectRevisions.set(projectId, revision)
  let version: number
  try {
    version = await projectDataVersion(projectId)
  } catch {
    // If freshness cannot be checked, load directly instead of caching under a guessed version.
    return loader()
  }
  if (revision !== projectRevisions.get(projectId)) return loader()
  return cachedDetailRequest(`${key}:v${version}`, loader)
}
import type {
  AccountMonthlyTrend,
  AccountSummary,
  CounterpartyRanking,
  FlowTraceResult,
  GraphEdge,
  MultiFlowTraceResult,
  ParseFileResult,
  Project,
  ProjectGraph,
  ReviewTask,
  RiskClue,
  RiskRunParams,
  SourceFile,
  SearchResult,
  TransactionPreview,
  TransactionAccount
} from '../types/project'
import type { AnalysisFieldCoverage, StatisticsRow, StatisticsScope } from '../types/project'

export async function fetchProjects(): Promise<Project[]> {
  return cachedDetailRequest('global:projects', async () => {
    const { data } = await apiClient.get<Project[]>('/projects')
    return data
  }, 30_000)
}

export async function createProject(payload: {
  project_name: string
  project_code: string
  description?: string
  investigation_start_date?: string
  investigation_end_date?: string
}): Promise<Project> {
  const { data } = await apiClient.post<Project>('/projects', payload)
  invalidateCacheKey('global:projects')
  return data
}

export async function updateProject(projectId: string, payload: {
  project_name?: string
  description?: string
  investigation_start_date?: string
  investigation_end_date?: string
  status?: string
}): Promise<Project> {
  const { data } = await apiClient.patch<Project>(`/projects/${projectId}`, payload)
  invalidateCacheKey('global:projects')
  clearProjectDetailCache(projectId)
  return data
}

export async function deleteProject(projectId: string): Promise<void> {
  await apiClient.delete(`/projects/${projectId}`)
  invalidateCacheKey('global:projects')
  clearProjectDetailCache(projectId)
}

export async function fetchProjectFiles(projectId: string): Promise<SourceFile[]> {
  return cachedDetailRequest(`project-files:${projectId}:list`, async () => {
    const { data } = await apiClient.get<SourceFile[]>(`/projects/${projectId}/files`)
    return data
  }, 10_000)
}

export async function fetchTemplatePreview(projectId: string, sourceFileId: string): Promise<any> {
  const { data } = await apiClient.get('/templates/preview', { params: { project_id: projectId, source_file_id: sourceFileId } })
  return data
}

export async function createTemplate(payload: Record<string, unknown>): Promise<any> {
  const { data } = await apiClient.post('/templates', payload)
  return data
}

export async function fetchTemplates(): Promise<any[]> { const { data } = await apiClient.get('/templates'); return data }
export async function updateTemplate(templateId: string, payload: Record<string, unknown>): Promise<any> { const { data } = await apiClient.put(`/templates/${templateId}`, payload); return data }

export async function matchTemplate(projectId: string, sourceFileId: string): Promise<any> {
  const { data } = await apiClient.get('/templates/match', { params: { project_id: projectId, source_file_id: sourceFileId } })
  return data
}

export async function parseEntityText(projectId: string, text: string): Promise<any> {
  const { data } = await apiClient.post(`/projects/${projectId}/entities/nlp/parse`, { text })
  return data
}

export async function confirmEntities(projectId: string, payload: Record<string, unknown>): Promise<any> {
  const { data } = await apiClient.post(`/projects/${projectId}/entities/nlp/confirm`, payload)
  clearProjectDetailCache(projectId)
  return data
}

export async function interpretNaturalQuery(projectId: string, text: string): Promise<any> {
  const { data } = await apiClient.post(`/projects/${projectId}/natural-query/interpret`, { text })
  return data
}

export async function executeNaturalQuery(projectId: string, conditions: Record<string, unknown>): Promise<any> {
  const { data } = await apiClient.post(`/projects/${projectId}/natural-query/execute`, { conditions })
  return data
}

export async function fetchManualTags(projectId: string, targetType?: string): Promise<any[]> {
  const { data } = await apiClient.get(`/projects/${projectId}/tags`, { params: targetType ? { target_type: targetType } : undefined })
  return data
}
export async function addManualTag(projectId: string, payload: Record<string, unknown>): Promise<any> {
  const { data } = await apiClient.post(`/projects/${projectId}/tags`, payload)
  clearProjectDetailCache(projectId)
  return data
}

export async function fetchBackgroundTasks(projectId?: string, limit = 50): Promise<any[]> {
  const { data } = await apiClient.get('/tasks', { params: { ...(projectId ? { project_id: projectId } : {}), limit } })
  return data
}
export async function cancelBackgroundTask(taskId:string):Promise<any>{const {data}=await apiClient.post(`/tasks/${taskId}/cancel`);return data}
export async function retryBackgroundTask(taskId:string):Promise<{task_id:string;status:string}>{const {data}=await apiClient.post(`/tasks/${taskId}/retry`);return data}
export async function fetchEntities(projectId: string, entityType: string): Promise<any[]> { const { data } = await apiClient.get(`/projects/${projectId}/entities`, { params: { entity_type: entityType } }); return data }
export async function fetchPersonInformationProfile(projectId: string, personId: string): Promise<any> { const { data } = await apiClient.get(`/projects/${projectId}/entities/persons/${personId}/profile`); return data }
export async function updatePersonProfile(projectId: string, personId: string, payload: Record<string, unknown>): Promise<any> { const { data } = await apiClient.put(`/projects/${projectId}/entities/persons/${personId}/profile`, payload); clearProjectDetailCache(projectId); return data }
export async function updateEntityRelation(projectId: string, relationId: string, payload: Record<string, unknown>): Promise<any> { const { data } = await apiClient.put(`/projects/${projectId}/entities/relations/${relationId}`, payload); clearProjectDetailCache(projectId); return data }
export async function fetchFileOwnerships(projectId: string, sourceFileId: string): Promise<any[]> { const { data } = await apiClient.get(`/projects/${projectId}/entities/file-ownerships`, { params: { source_file_id: sourceFileId } }); return data }
export async function updateAccountOwnership(projectId: string, accountId: string, payload: { decision?: 'confirm'|'reassign'|'exclude'|'unknown'; owner_entity_type?: string; owner_entity_id?: string; owner_name?: string; excluded_owner_entity_type?: string; excluded_owner_entity_id?: string; reason?: string; verification_status?: string; valid_from?: string; valid_to?: string; confidence?: number; source_text?: string }): Promise<any> { const { data } = await apiClient.put(`/projects/${projectId}/entities/accounts/${accountId}/ownership`, payload); clearProjectDetailCache(projectId); return data }
export async function fetchMergePreview(projectId: string, entityType: string, sourceId: string, targetId: string): Promise<any> { const { data } = await apiClient.get(`/projects/${projectId}/entities/merge-preview`, { params: { entity_type: entityType, source_id: sourceId, target_id: targetId } }); return data }
export async function mergeEntities(projectId: string, payload: Record<string, unknown>): Promise<any> { const { data } = await apiClient.post(`/projects/${projectId}/entities/merge`, payload); clearProjectDetailCache(projectId); return data }
export async function fetchMergeHistory(projectId: string): Promise<any[]> { const { data } = await apiClient.get(`/projects/${projectId}/entities/merge-history`); return data }
export async function undoEntityMerge(projectId: string, historyId: string): Promise<any> { const { data } = await apiClient.post(`/projects/${projectId}/entities/merge/${historyId}/undo`); clearProjectDetailCache(projectId); return data }

export async function uploadProjectFile(projectId: string, file: File): Promise<SourceFile> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await apiClient.post<SourceFile>(`/projects/${projectId}/files`, form)
  clearProjectDetailCache(projectId)
  return data
}

export async function uploadProjectFiles(projectId: string, files: File[]): Promise<{ total: number; success_count: number; duplicate_count: number; failed_count: number; archive_count: number; skipped_count: number; files: SourceFile[]; archives: SourceFile[]; errors: Array<{ filename: string; error: string }>; skipped: Array<{ filename: string; reason: string }> }> {
  const form = new FormData()
  files.forEach((file) => form.append('files', file))
  const { data } = await apiClient.post(`/projects/${projectId}/files/batch`, form)
  clearProjectDetailCache(projectId)
  return data
}

export async function deleteProjectFile(projectId: string, sourceFileId: string): Promise<{ transaction_count: number; risk_count: number }> {
  const { data } = await apiClient.delete(`/projects/${projectId}/files/${sourceFileId}`)
  clearProjectDetailCache(projectId)
  return data
}

export async function deleteProjectFilesBatch(projectId: string, sourceFileIds: string[]): Promise<{ deleted: string[]; failed: Array<{ source_file_id: string; error: string }>; deleted_count: number; failed_count: number; transaction_count: number; risk_count: number }> {
  const { data } = await apiClient.post(`/projects/${projectId}/files/batch-delete`, { source_file_ids: sourceFileIds })
  clearProjectDetailCache(projectId)
  return data
}

export async function openOriginalFile(projectId: string, sourceFileId: string): Promise<{ opened: boolean; original_filename: string }> {
  const { data } = await apiClient.post(`/projects/${projectId}/files/${sourceFileId}/open-original`)
  return data
}

export async function fetchOriginalFileInfo(projectId: string, sourceFileId: string): Promise<{ id: string; original_filename: string; file_type: string; file_sha256: string; file_size: number }> {
  const { data } = await apiClient.get(`/projects/${projectId}/files/${sourceFileId}/metadata`)
  return data
}

export async function fetchTransactionEvidence(projectId: string, transactionId: string): Promise<import('../types/project').TransactionEvidenceResult> {
  const { data } = await apiClient.get(`/projects/${projectId}/transactions/${transactionId}/evidence`)
  return data
}

export async function parseProjectFile(projectId: string, sourceFileId: string, templateId?: string): Promise<ParseFileResult> {
  const { data } = await apiClient.post<ParseFileResult>(`/projects/${projectId}/files/${sourceFileId}/parse`, { template_id: templateId || null })
  clearProjectDetailCache(projectId)
  return data
}

export async function startBatchParse(projectId: string, sourceFileIds?: string[]): Promise<{ task_id: string; status: string }> {
  const { data } = await apiClient.post(`/projects/${projectId}/files/batch-parse`, {
    source_file_ids: sourceFileIds?.length ? sourceFileIds : null
  })
  return data
}

export async function ocrProjectFile(projectId: string, sourceFileId: string): Promise<{ engine: string; page_count: number; average_confidence: number }> {
  const { data } = await apiClient.post(`/projects/${projectId}/files/${sourceFileId}/ocr`)
  clearProjectDetailCache(projectId)
  return data
}

export async function fetchTransactions(projectId: string, sourceFileId?: string): Promise<TransactionPreview[]> {
  const { data } = await apiClient.get<TransactionPreview[]>(`/projects/${projectId}/transactions`, {
    params: sourceFileId ? { source_file_id: sourceFileId } : undefined
  })
  return data
}

export async function browseTransactions(
  projectId: string,
  accountNumber: string,
  page = 1,
  pageSize = 50,
  keyword?: string,
  filters: { start_date?: string; end_date?: string; direction?: string; min_amount?: number; max_amount?: number; verification_status?: string } = {}
): Promise<{ items: TransactionPreview[]; total: number; page: number; page_size: number; summary: { income: string; expense: string; net: string; count: number } }> {
  const { data } = await apiClient.get<{ items: TransactionPreview[]; total: number; page: number; page_size: number; summary: { income: string; expense: string; net: string; count: number } }>(
    `/projects/${projectId}/transactions/browse`,
    { params: { account_number: accountNumber, page, page_size: pageSize, keyword: keyword || undefined, ...filters } }
  )
  return data
}

export async function fetchTransactionAccounts(projectId: string): Promise<TransactionAccount[]> {
  return versionedDetailRequest(projectId, `transaction-accounts:${projectId}:list`, async () => {
    const { data } = await apiClient.get<TransactionAccount[]>(`/projects/${projectId}/transactions/accounts`)
    return data
  })
}

export async function updateFundSource(projectId: string, transactionId: string, payload: { source_type: string; note?: string }): Promise<any> {
  const { data } = await apiClient.patch(`/projects/${projectId}/transactions/${transactionId}/fund-source`, payload)
  clearProjectDetailCache(projectId)
  return data
}

export async function fetchReviewTasks(projectId: string, status?: string, page = 1, pageSize = 50): Promise<{ items: ReviewTask[]; total: number; page: number; page_size: number }> {
  const { data } = await apiClient.get<{ items: ReviewTask[]; total: number; page: number; page_size: number }>(`/projects/${projectId}/review-tasks`, {
    params: { ...(status ? { status } : {}), page, page_size: pageSize }
  })
  return data
}

export async function updateReviewTask(
  projectId: string,
  taskId: string,
  payload: { status: string; conclusion?: string }
): Promise<ReviewTask> {
  const { data } = await apiClient.patch<ReviewTask>(`/projects/${projectId}/review-tasks/${taskId}`, payload)
  clearProjectDetailCache(projectId)
  return data
}

export async function correctReviewTask(
  projectId: string,
  taskId: string,
  payload: Partial<TransactionPreview>
): Promise<TransactionPreview> {
  const { data } = await apiClient.post<TransactionPreview>(
    `/projects/${projectId}/review-tasks/${taskId}/correct`,
    payload
  )
  clearProjectDetailCache(projectId)
  return data
}

export async function fetchAccountSummaries(projectId: string): Promise<AccountSummary[]> {
  return versionedDetailRequest(projectId, `account-summaries:${projectId}:list`, async () => {
    const { data } = await apiClient.get<AccountSummary[]>(`/projects/${projectId}/analysis/accounts`)
    return data
  })
}

export async function fetchPersonSummaries(projectId: string): Promise<any[]> {
  return versionedDetailRequest(projectId, `person-summaries:${projectId}:list`, async () => {
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/people`)
    return data
  })
}

export async function fetchPersonProfile(projectId: string, personId: string): Promise<any> {
  return versionedDetailRequest(projectId,`person-profile:${projectId}:${personId}`,async()=>{
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/people/profile`, { params: { person_id: personId } })
    return data
  })
}

export async function fetchOrganizationSummaries(projectId: string): Promise<any[]> {
  return versionedDetailRequest(projectId, `organization-summaries:${projectId}:list`, async () => {
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/organizations`)
    return data
  })
}

export async function fetchOrganizationProfile(projectId: string, organizationId: string): Promise<any> {
  return versionedDetailRequest(projectId, `organization-profile:${projectId}:${organizationId}`, async () => {
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/organizations/profile`, { params: { organization_id: organizationId } })
    return data
  })
}

export async function confirmPersonInternalTransfers(projectId: string, personId: string, transactionIds: string[]): Promise<{ updated_count: number }> {
  const { data } = await apiClient.post(`/projects/${projectId}/analysis/people/internal-transfers/confirm`, {
    person_id: personId,
    transaction_ids: transactionIds
  })
  clearProjectDetailCache(projectId)
  return data
}

export async function fetchAccountMonthlyTrend(projectId: string, accountNumber?: string): Promise<AccountMonthlyTrend[]> {
  const { data } = await apiClient.get<AccountMonthlyTrend[]>(`/projects/${projectId}/analysis/accounts/monthly-trend`, {
    params: accountNumber ? { account_number: accountNumber } : undefined
  })
  return data
}

export async function fetchAccountProfile(projectId: string, accountNumber: string): Promise<any> {
  return versionedDetailRequest(projectId,`account-profile:${projectId}:${accountNumber}`,async()=>{
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/accounts/profile`, { params: { account_number: accountNumber } })
    return data
  })
}

export async function fetchCounterpartyRankings(
  projectId: string,
  scopeType: 'person' | 'organization' | 'account',
  scopeId: string,
  includeUnknown = false,
  includeInternal = false,
  includePlatform = false
): Promise<CounterpartyRanking[]> {
  const key = `counterparty-rankings:${projectId}:${scopeType}:${scopeId}:${Number(includeUnknown)}:${Number(includeInternal)}:${Number(includePlatform)}`
  return versionedDetailRequest(projectId, key, async () => {
    const { data } = await apiClient.get<CounterpartyRanking[]>(`/projects/${projectId}/analysis/counterparties`, {
      params: { scope_type: scopeType, scope_id: scopeId, include_unknown: includeUnknown, include_internal: includeInternal, include_platform: includePlatform }
    })
    return data
  })
}

export async function fetchCounterpartyTransactions(
  projectId: string,
  scopeType: 'person' | 'organization' | 'account',
  scopeId: string,
  groupKey: string,
  limit = 300,
  offset = 0
): Promise<{ items: TransactionPreview[]; total: number; limit: number; offset: number }> {
  const cacheKey = `counterparty:${projectId}:${scopeType}:${scopeId}:${groupKey}:${limit}:${offset}`
  return versionedDetailRequest(projectId,cacheKey,async()=>{
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/counterparties/transactions`, {
      params: { scope_type: scopeType, scope_id: scopeId, group_key: groupKey, limit, offset }
    })
    return data
  })
}

export async function fetchStatisticsCatalog(projectId: string, scope: StatisticsScope): Promise<{ transaction_count: number; fields: AnalysisFieldCoverage[]; notice: string }> {
  const key = `statistics-catalog:${projectId}:${JSON.stringify(scope)}`
  return versionedDetailRequest(projectId, key, async () => {
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/statistics/catalog`, { params: scope })
    return data
  })
}

export async function fetchFieldStatistics(
  projectId: string,
  fieldKey: string,
  scope: StatisticsScope,
  includeUnknown = false,
  includeInternal = false,
  includePlatform = false
): Promise<{ field: { key: string; label: string; description: string }; items: StatisticsRow[]; summary: Record<string, string | number>; notice?: string }> {
  const key = `field-statistics:${projectId}:${fieldKey}:${JSON.stringify(scope)}:${Number(includeUnknown)}:${Number(includeInternal)}:${Number(includePlatform)}`
  return versionedDetailRequest(projectId, key, async () => {
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/statistics/fields`, {
      params: { field_key: fieldKey, ...scope, include_unknown: includeUnknown, include_internal: includeInternal, include_platform: includePlatform }
    })
    return data
  })
}

export async function fetchTimeStatistics(
  projectId: string,
  granularity: string,
  scope: StatisticsScope
): Promise<{ granularity: string; items: StatisticsRow[]; summary: Record<string, string | number>; notice?: string }> {
  const key = `time-statistics:${projectId}:${granularity}:${JSON.stringify(scope)}`
  return versionedDetailRequest(projectId, key, async () => {
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/statistics/time`, { params: { granularity, ...scope } })
    return data
  })
}

export async function fetchStatisticsDrilldown(
  projectId: string,
  params: StatisticsScope & { field_key?: string; value?: string; granularity?: string; limit?: number; offset?: number; include_unknown?: boolean; include_internal?: boolean; include_platform?: boolean }
): Promise<{ items: TransactionPreview[]; total: number; limit: number; offset: number }> {
  const { data } = await apiClient.get(`/projects/${projectId}/analysis/statistics/drilldown`, { params })
  return data
}

export async function fetchSavedAnalysisFilters(projectId: string, pageKey = 'statistics'): Promise<any[]> {
  const { data } = await apiClient.get(`/projects/${projectId}/analysis/workspace/filters`, { params: { page_key: pageKey } })
  return data
}

export async function saveAnalysisFilter(projectId: string, name: string, filter: Record<string, unknown>, pageKey = 'statistics'): Promise<any> {
  const { data } = await apiClient.post(`/projects/${projectId}/analysis/workspace/filters`, { page_key: pageKey, name, filter })
  return data
}

export async function deleteAnalysisFilter(projectId: string, filterId: string): Promise<void> {
  await apiClient.delete(`/projects/${projectId}/analysis/workspace/filters/${filterId}`)
}

export async function fetchAnalysisSnapshots(projectId: string, snapshotType?: string): Promise<any[]> {
  const { data } = await apiClient.get(`/projects/${projectId}/analysis/workspace/snapshots`, { params: snapshotType ? { snapshot_type: snapshotType } : undefined })
  return data
}
export async function fetchAnalysisState(projectId:string):Promise<any>{const {data}=await apiClient.get(`/projects/${projectId}/analysis/state`);return data}
export async function refreshProjectAnalysis(projectId:string):Promise<any>{const {data}=await apiClient.post(`/projects/${projectId}/analysis/refresh`);return data}

export async function saveAnalysisSnapshot(projectId: string, payload: { name: string; snapshot_type: string; scope: Record<string, unknown>; result: Record<string, unknown> }): Promise<any> {
  const { data } = await apiClient.post(`/projects/${projectId}/analysis/workspace/snapshots`, payload)
  return data
}

export async function deleteAnalysisSnapshot(projectId: string, snapshotId: string): Promise<void> {
  await apiClient.delete(`/projects/${projectId}/analysis/workspace/snapshots/${snapshotId}`)
}

export async function downloadStatistics(projectId: string, params: Record<string, unknown>): Promise<{ blob: Blob; filename?: string }> {
  const response = await apiClient.get(`/projects/${projectId}/analysis/statistics/export`, { params, responseType: 'blob' })
  const disposition = response.headers['content-disposition'] as string | undefined
  const match = disposition?.match(/filename="?([^";]+)"?/)
  return { blob: response.data, filename: match?.[1] }
}

export async function fetchRiskClues(projectId: string): Promise<RiskClue[]> {
  return versionedDetailRequest(projectId,`risk-clues:${projectId}:summary`,async()=>{
    const { data } = await apiClient.get<RiskClue[]>(`/projects/${projectId}/risks`, { params: { summary: true } })
    return data
  })
}

export async function fetchRiskClueDetail(projectId: string, riskId: string): Promise<RiskClue> {
  const { data } = await apiClient.get<RiskClue>(`/projects/${projectId}/risks/${riskId}`)
  return data
}

export async function fetchAlgorithmProfiles(projectId: string): Promise<import('../types/project').AlgorithmProfile[]> {
  return versionedDetailRequest(projectId, `algorithm-profiles:${projectId}:list`, async () => {
    const { data } = await apiClient.get(`/projects/${projectId}/risks/profiles`)
    return data
  })
}

export async function runRiskRules(projectId: string, params: RiskRunParams, options: import('../types/project').AnalysisRunOptions = {}): Promise<{
  risk_count: number
  quick_in_out_count: number
  scatter_in_out_count: number
  params: RiskRunParams
  analysis_mode?: import('../types/project').AnalysisMode
  enhancement_applied?: boolean
  enhanced_clues_count?: number
  special_fund_anomalies_count?: number
  enhanced_scan_status?: string
  enhanced_scan_reason?: string
}> {
  const { data } = await apiClient.post(`/projects/${projectId}/risks/run`, { ...params, ...options })
  clearProjectDetailCache(projectId)
  return data
}

export async function previewAnalysis(projectId: string, options: import('../types/project').AnalysisRunOptions): Promise<import('../types/project').AnalysisPreview> {
  const { data } = await apiClient.post(`/projects/${projectId}/analysis/preview`, options)
  return data
}

export async function fetchAnalysisConfigSnapshots(projectId: string, limit = 50): Promise<import('../types/project').AnalysisConfigSnapshot[]> {
  const { data } = await apiClient.get(`/projects/${projectId}/analysis/config-snapshots`, { params: { limit } })
  return data
}

export async function restoreAnalysisConfigSnapshot(projectId: string, snapshotId: string): Promise<import('../types/project').AnalysisConfigSnapshot> {
  const { data } = await apiClient.post(`/projects/${projectId}/analysis/config-snapshots/${snapshotId}/restore`)
  return data
}

export async function fetchSubjectEnhancedProfile(projectId: string, personId: string): Promise<import('../types/project').SubjectEnhancedProfile | null> {
  try {
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/subject-profiles/${personId}`)
    return data
  } catch (error) {
    if (axios.isAxiosError(error) && error.response?.status === 404) return null
    throw error
  }
}

export async function fetchSubjectProfileOptions(projectId: string): Promise<import('../types/project').SubjectProfileOptionCatalog> {
  const { data } = await apiClient.get(`/projects/${projectId}/analysis/subject-profile-options`)
  return data
}

export async function saveSubjectEnhancedProfile(projectId: string, personId: string, payload: import('../types/project').SubjectEnhancedProfile): Promise<import('../types/project').SubjectEnhancedProfile> {
  const { data } = await apiClient.put(`/projects/${projectId}/analysis/subject-profiles/${personId}`, payload)
  clearProjectDetailCache(projectId)
  return data
}

export async function fetchEnhancedClues(projectId: string): Promise<import('../types/project').EnhancedClue[]> {
  return versionedDetailRequest(projectId,`enhanced-clues:${projectId}:summary`,async()=>{
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/enhanced-clues`, { params: { summary: true } })
    return data
  })
}

export async function fetchEnhancedClueDetail(projectId: string, clueId: string): Promise<import('../types/project').EnhancedClue> {
  const { data } = await apiClient.get(`/projects/${projectId}/analysis/enhanced-clues/${clueId}`)
  return data
}

export async function fetchUnifiedClues(projectId: string): Promise<import('../types/project').UnifiedClue[]> {
  return versionedDetailRequest(projectId,`unified-clues:${projectId}:summary`,async()=>{
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/unified-clues`, { params: { summary: true } })
    return data
  })
}

export async function fetchUnifiedClueDetail(projectId: string, clueId: string): Promise<import('../types/project').UnifiedClue> {
  const { data } = await apiClient.get(`/projects/${projectId}/analysis/unified-clues/${clueId}`)
  return data
}

export async function fetchSpecialFundAnomalies(projectId: string): Promise<import('../types/project').SpecialFundAnomaly[]> {
  return versionedDetailRequest(projectId,`special-fund-anomalies:${projectId}:summary`,async()=>{
    const { data } = await apiClient.get(`/projects/${projectId}/analysis/special-fund-anomalies`, { params: { summary: true } })
    return data
  })
}

export async function fetchSpecialFundAnomalyDetail(projectId: string, anomalyId: string): Promise<import('../types/project').SpecialFundAnomaly> {
  const { data } = await apiClient.get(`/projects/${projectId}/analysis/special-fund-anomalies/${anomalyId}`)
  return data
}

export async function updateSpecialFundAnomalyReview(projectId: string, anomalyId: string, payload: { status: 'pending' | 'confirmed' | 'excluded' | 'explained'; conclusion?: string }): Promise<import('../types/project').SpecialFundAnomaly> {
  const { data } = await apiClient.patch(`/projects/${projectId}/analysis/special-fund-anomalies/${anomalyId}`, payload)
  clearProjectDetailCache(projectId)
  return data
}

export async function fetchSpecialFundContexts(projectId: string): Promise<import('../types/project').SpecialFundContext[]> {
  const { data } = await apiClient.get(`/projects/${projectId}/analysis/special-fund-contexts`)
  return data
}

export async function saveSpecialFundContext(projectId: string, payload: import('../types/project').SpecialFundContext): Promise<import('../types/project').SpecialFundContext> {
  const { data } = await apiClient.post(`/projects/${projectId}/analysis/special-fund-contexts`, payload)
  clearProjectDetailCache(projectId)
  return data
}

export async function deleteSpecialFundContext(projectId: string, contextId: string): Promise<void> {
  await apiClient.delete(`/projects/${projectId}/analysis/special-fund-contexts/${contextId}`)
  clearProjectDetailCache(projectId)
}

export async function updateEnhancedClueReview(projectId: string, clueId: string, payload: { status: 'pending' | 'confirmed' | 'excluded' | 'explained'; conclusion?: string }): Promise<import('../types/project').EnhancedClue> {
  const { data } = await apiClient.patch(`/projects/${projectId}/analysis/enhanced-clues/${clueId}`, payload)
  clearProjectDetailCache(projectId)
  return data
}

export async function updateRiskReview(projectId: string, riskId: string, payload: { status: string; conclusion?: string }): Promise<any> {
  const { data } = await apiClient.patch(`/projects/${projectId}/risks/${riskId}`, payload)
  clearProjectDetailCache(projectId)
  return data
}

export async function fetchIncomeTransactions(projectId: string): Promise<TransactionPreview[]> {
  const { data } = await apiClient.get<TransactionPreview[]>(`/projects/${projectId}/flows/income-transactions`)
  return data
}

export async function fetchFlowAccountTransactions(projectId: string, accountNumber: string, direction: 'source' | 'destination', minAmount = 1000): Promise<TransactionPreview[]> {
  const { data } = await apiClient.get(`/projects/${projectId}/flows/account-transactions`, { params: { account_number: accountNumber, direction, min_amount: minAmount, limit: 1000 } })
  return data
}

export async function traceInflow(projectId: string, transactionId: string, windowDays: number): Promise<import('../types/project').SourceTraceResult> {
  const { data } = await apiClient.get(`/projects/${projectId}/flows/trace-inflow/${transactionId}`, { params: { window_days: windowDays } })
  return data
}

export async function traceOutflow(
  projectId: string,
  transactionId: string,
  windowDays: number
): Promise<FlowTraceResult> {
  const { data } = await apiClient.get<FlowTraceResult>(`/projects/${projectId}/flows/trace-outflow/${transactionId}`, {
    params: { window_days: windowDays }
  })
  return data
}

export async function traceMultiLevel(
  projectId: string,
  transactionId: string,
  windowDays: number,
  maxDepth: number,
  direction: 'source' | 'destination' = 'destination'
): Promise<MultiFlowTraceResult> {
  const { data } = await apiClient.get<MultiFlowTraceResult>(`/projects/${projectId}/flows/trace-multi/${transactionId}`, {
    params: { window_days: windowDays, max_depth: maxDepth, direction }
  })
  return data
}

export async function fetchFlowRequestAccounts(projectId: string): Promise<import('../types/project').FlowRequestAccount[]> {
  const { data } = await apiClient.get(`/projects/${projectId}/flows/request-accounts`)
  return data
}

export async function addFlowRequestAccount(projectId: string, payload: import('../types/project').FlowRequestAccountPayload): Promise<import('../types/project').FlowRequestAccount> {
  const { data } = await apiClient.post(`/projects/${projectId}/flows/request-accounts`, payload)
  return data
}

export async function updateFlowRequestAccount(projectId: string, itemId: string, payload: { status: string; note?: string }): Promise<import('../types/project').FlowRequestAccount> {
  const { data } = await apiClient.patch(`/projects/${projectId}/flows/request-accounts/${itemId}`, payload)
  return data
}

export async function fetchProjectGraph(projectId: string, params: {
  min_amount?: number
  min_count?: number
  start_date?: string
  end_date?: string
  scope_type?: 'project' | 'person' | 'account'
  scope_id?: string
  include_unknown?: boolean
  include_platform?: boolean
  include_internal?: boolean
  max_edges?: number
  direction?: 'all' | 'income' | 'expense'
  public_fund_only?: boolean
}): Promise<ProjectGraph> {
  const normalizedParams=Object.fromEntries(Object.entries(params).filter(([,value])=>value!==undefined).sort(([left],[right])=>left.localeCompare(right)))
  const cacheKey=`project-graph:${projectId}:${JSON.stringify(normalizedParams)}`
  return versionedDetailRequest(projectId,cacheKey,async()=>{
    const { data } = await apiClient.get<ProjectGraph>(`/projects/${projectId}/graph`, {
      params: normalizedParams
    })
    return data
  })
}

export async function fetchGraphEdgeTransactions(
  projectId: string,
  edgeType: 'income' | 'expense' | 'both',
  transactionIds: string[]
): Promise<TransactionPreview[]> {
  const cacheKey = `edge:${projectId}:${edgeType}:${transactionIds.join(',')}`
  return versionedDetailRequest(projectId,cacheKey,async()=>{
    const params = new URLSearchParams()
    params.append('edge_type', edgeType)
    transactionIds.forEach(transactionId => params.append('transaction_ids', transactionId))
    const { data } = await apiClient.get<TransactionPreview[]>(`/projects/${projectId}/graph/edge-transactions`, { params })
    return data
  })
}

export async function fetchGraphRelationTransactions(
  projectId: string,
  edge: GraphEdge,
  startDate?: string,
  endDate?: string,
  loadAll = false,
): Promise<{items: TransactionPreview[]; total: number}> {
  const { data } = await apiClient.post<{items: TransactionPreview[]; total: number}>(`/projects/${projectId}/graph/relation-transactions`, {
    relation_node_id: edge.relation_node_id,
    source_accounts: edge.source_accounts,
    edge_type: edge.edge_type,
    start_date: startDate,
    end_date: endDate,
    limit: 500,
    load_all: loadAll,
  })
  return data
}

export async function downloadProjectReport(projectId: string, reportType: string, format = 'excel'): Promise<{ blob: Blob; filename?: string }> {
  const response = await apiClient.get(`/projects/${projectId}/reports/${format}`, {
    params: { report_type: reportType },
    responseType: 'blob'
  })
  const disposition = response.headers['content-disposition'] as string | undefined
  const match = disposition?.match(/filename="?([^";]+)"?/)
  return { blob: response.data, filename: match?.[1] }
}

export async function fetchReportHistory(projectId: string): Promise<any[]> {
  const { data } = await apiClient.get(`/projects/${projectId}/reports`)
  return data
}

export async function openGeneratedReport(projectId: string, filename: string): Promise<{ opened: boolean; filename: string }> {
  const { data } = await apiClient.post(`/projects/${projectId}/reports/open`, null, { params: { filename } })
  return data
}

export async function fetchSystemSettings(): Promise<any> {
  return cachedDetailRequest('global:settings', async () => {
    const { data } = await apiClient.get('/settings')
    return data
  }, 30_000)
}

export async function updateSystemSettings(payload: Record<string, unknown>): Promise<any> {
  const { data } = await apiClient.put('/settings', payload)
  invalidateCacheKey('global:settings')
  return data
}

export async function checkOllama(): Promise<any> {
  const { data } = await apiClient.get('/settings/ollama/check')
  return data
}

export async function fetchBankIdentifiers(params: Record<string, unknown> = {}): Promise<any> {
  const { data } = await apiClient.get('/bank-identifiers', { params })
  return data
}

export async function createBankIdentifier(payload: Record<string, unknown>): Promise<any> {
  const { data } = await apiClient.post('/bank-identifiers', payload)
  return data
}

export async function updateBankIdentifier(id: string, payload: Record<string, unknown>): Promise<any> {
  const { data } = await apiClient.put(`/bank-identifiers/${id}`, payload)
  return data
}

export async function deleteBankIdentifier(id: string): Promise<any> {
  const { data } = await apiClient.delete(`/bank-identifiers/${id}`)
  return data
}

export async function recognizeBankAccount(payload: Record<string, unknown>): Promise<import('../types/project').BankRecognition> {
  const { data } = await apiClient.post('/bank-identifiers/recognize', payload)
  return data
}

export async function applyBankIdentifiers(projectId?: string): Promise<any> {
  const { data } = await apiClient.post('/bank-identifiers/apply', null, { params: projectId ? { project_id: projectId } : {} })
  if (projectId) clearProjectDetailCache(projectId)
  else {
    detailRequests.invalidate(() => true)
    versionRequests.invalidate(() => true)
    for (const id of projectRevisions.keys()) projectRevisions.set(id, projectRevisions.get(id)! + 1)
  }
  return data
}

export async function searchProjectData(params: {
  keyword?: string
  project_id?: string
  start_date?: string
  end_date?: string
  min_amount?: number
  max_amount?: number
}): Promise<SearchResult> {
  const { data } = await apiClient.get<SearchResult>('/search', { params })
  return data
}
