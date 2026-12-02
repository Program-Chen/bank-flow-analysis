export interface Project {
  id: string
  project_name: string
  project_code: string
  description?: string
  investigation_start_date?: string
  investigation_end_date?: string
  status: string
  created_at: string
  updated_at: string
  source_file_count?: number
  transaction_count?: number
  pending_review_count?: number
  risk_clue_count?: number
  last_activity_at?: string
}

export interface SourceFile {
  id: string
  project_id: string
  original_filename: string
  file_type: string
  file_sha256: string
  file_size: number
  import_status: string
  document_type: string
  parse_error?: string
  parsed_at?: string
  applied_template_id?: string
  duplicate: boolean
  transaction_count: number
  created_at: string
}

export interface ParseFileResult {
  source_file_id: string
  file_type: string
  transaction_count: number
  review_count: number
  row_error_count: number
  import_status: string
  learned_template_id?: string
  analysis_transaction_count?: number
  cross_file_duplicate_count: number
  dedupe_result?: {
    duplicate_count: number
    canonical_transaction_count: number
    affected_source_file_ids: string[]
  }
  flow_request_sync?: {
    updated_count: number
    items: Array<Record<string, unknown>>
  }
}

export interface CardBinDetails {
  bank_name: string | null
  bank_short_code: string | null
  card_type: string | null
  card_type_name: string | null
  card_bin: string | null
  card_number_length: number | null
}

export interface BankRecognition extends CardBinDetails {
  status: 'recognized' | 'ambiguous' | 'unrecognized'
  display_name: string | null
  confidence: number
  basis: string
  candidates: Array<Partial<CardBinDetails> & { branch_name?: string | null }>
}

export interface TransactionEvidenceLocation {
  source_file_id: string
  source_page?: number
  source_row?: number
  original_filename: string
  source_file_status?: string
  is_analysis_primary: boolean
  match_basis: string
  match_confidence: number
}

export interface TransactionEvidenceResult {
  bank_recognition?: BankRecognition
  counterparty_bank_recognition?: BankRecognition
  transaction_id: string
  analysis_record_count: number
  source_evidence_count: number
  duplicate_source_count: number
  locations: TransactionEvidenceLocation[]
}

export interface TransactionPreview {
  transaction_id: string
  source_file_id: string
  source_filename?: string
  source_page?: number
  source_row?: number
  account_name?: string
  account_number?: string
  card_number?: string
  account_id_number?: string
  bank_name?: string
  bank_recognition_status?: string
  bank_recognition_confidence?: number
  bank_recognition_basis?: string
  transaction_date?: string
  income_amount?: string
  expense_amount?: string
  balance?: string
  counterparty_name?: string
  counterparty_account?: string
  counterparty_card_number?: string
  counterparty_id_number?: string
  original_counterparty_name?: string
  original_counterparty_account?: string
  original_counterparty_bank?: string
  transaction_summary?: string
  counterparty_bank?: string
  transaction_time?: string
  transaction_type?: string
  counterparty_bank_code?: string
  operator_name?: string
  subject_number?: string
  transaction_code?: string
  transaction_channel?: string
  transaction_branch?: string
  transaction_location?: string
  terminal_number?: string
  ip_address?: string
  mac_address?: string
  memo1?: string
  memo2?: string
  weekday_name?: string
  day_type?: string
  transaction_category?: string
  channel_category?: string
  internal_transfer_status?: string
  internal_transfer_reason?: string
  internal_transfer_confidence?: number
  extraction_confidence: number
  verification_status: string
  manually_modified?: boolean
  direct_source_type?: string
  direct_source_subtype?: string
  fund_nature?: string
  final_source?: string
  source_trace_status?: string
  source_confidence?: number
  source_basis?: string
  source_rule_code?: string
  source_manual_type?: string
  source_manual_note?: string
  source_review_status?: string
  direct_destination_type?: string
  direct_destination_subtype?: string
  fund_use_nature?: string
  final_destination?: string
  destination_trace_status?: string
  destination_confidence?: number
  destination_basis?: string
  destination_rule_code?: string
  risk_level?: 'critical' | 'high' | 'medium' | 'low'
  risk_rules?: string[]
  risk_count?: number
  attributed_amount?: string
  attribution_ratio?: number
  attribution_method?: string
  public_fund_tags?: string[]
}

export interface TransactionAccount {
  account_id?: string
  account_number: string
  account_name?: string
  card_number?: string
  bank_name?: string
  transaction_count: number
  start_date?: string
  end_date?: string
  total_income: string
  total_expense: string
  source_file_count: number
  account_type?: string
  account_type_label?: string
  account_type_confidence?: number
  account_type_basis?: string
  owner_name?: string
  ownership_status?: string
  owner_entity_type?: string
  owner_entity_id?: string
}

export interface AnalysisFieldCoverage {
  key: string
  label: string
  category: string
  description: string
  filled_count: number
  missing_count: number
  coverage: number
  available: boolean
}

export interface StatisticsRow {
  value: string
  transaction_count: number
  income_amount: string
  expense_amount: string
  net_amount: string
  max_amount: string
  first_date?: string
  last_date?: string
}

export interface StatisticsScope {
  scope_type: 'project' | 'person' | 'account'
  scope_id?: string
  start_date?: string
  end_date?: string
  direction?: string
}

export interface ReviewTask {
  id: string
  project_id: string
  source_file_id?: string
  transaction_id?: string
  issue_type: string
  issue_detail?: string
  issue_title?: string
  issue_summary?: string
  review_suggestion?: string
  technical_detail?: string
  confidence?: number
  status: string
  reviewed_by?: string
  reviewed_at?: string
  created_at: string
  original_filename?: string
  transaction?: TransactionPreview & {
    original_raw_text?: string
  }
}

export interface AccountSummary {
  account_id?: string
  account_number: string
  account_name?: string
  bank_name?: string
  start_date?: string
  end_date?: string
  total_income: string
  total_expense: string
  net_income: string
  transaction_count: number
  active_days: number
  max_income: string
  max_expense: string
  account_type?: string
  account_type_label?: string
  account_type_confidence?: number
  account_type_basis?: string
  ownership_status?: string
  owner_entity_type?: string
  owner_entity_id?: string
  owner_name?: string
}

export interface AccountMonthlyTrend {
  month: string
  income: string
  expense: string
  transaction_count: number
}

export interface CounterpartyRanking {
  group_key: string
  counterparty_name: string
  counterparty_account?: string
  counterparty_bank?: string
  transaction_count: number
  income_amount: string
  expense_amount: string
  net_amount: string
  first_transaction_date?: string
  last_transaction_date?: string
  max_transaction_amount: string
  common_summary?: string
  common_summaries: Array<{ text: string; count: number }>
  total_amount: string
  direction: 'income' | 'expense' | 'both'
  object_type: 'identified' | 'organization' | 'merchant' | 'platform' | 'channel' | 'unknown' | 'internal' | 'same_owner'
  name_source: 'original' | 'summary' | 'unknown'
  is_internal: boolean
  entity_id?: string
  merge_basis: string
  merge_confidence: number
  counterparty_accounts: Array<{ account: string; bank?: string; count: number; income: string; expense: string }>
  source_accounts: Array<{ account: string; count: number }>
}

export interface RiskRunParams {
  quick_in_out_min_amount: number
  quick_in_out_window_days: number
  quick_in_out_out_ratio: number
  supporting_transfer_min_amount?: number
  scatter_min_in_count: number
  scatter_total_income: number
  scatter_window_days: number
  scatter_out_ratio: number
  integer_min_amount: number
  integer_min_count: number
  periodic_min_count: number
  periodic_tolerance: number
  dormant_days: number
  sudden_active_min_count: number
  split_threshold?: number
  split_min_count?: number
  zero_balance_threshold?: number
  batch_counterparty_min_count?: number
  same_day_cash_min_amount?: number
  robust_z_threshold?: number
  fan_counterparty_min_count?: number
  fan_window_days?: number
  return_flow_min_amount?: number
  return_flow_window_days?: number
  return_flow_ratio?: number
}

export type AnalysisMode = 'DEFAULT_ANALYSIS' | 'SUBJECT_PROFILE_ENHANCED'

export interface EnhancementOptions {
  graph_depth?: number
  trace_window_days?: number
  include_related_persons?: boolean
  include_controlled_companies?: boolean
}

export interface AnalysisRunOptions {
  analysis_mode?: AnalysisMode
  main_subject_id?: string | null
  scenario_scope?: 'ALL_APPLICABLE' | 'SPECIAL_FUND_ONLY'
  enable_special_fund_context?: boolean
  enhancement_options?: EnhancementOptions | null
}

export interface ScenarioAssessment {
  scenario_id: string
  scenario_family: string
  name: string
  status: 'APPLICABLE' | 'INSUFFICIENT_DATA' | 'NOT_APPLICABLE'
  reason: string
  matched_authority_tags: string[]
  matched_resource_tags: string[]
  matched_fund_types: string[]
  incompatible_fund_types: string[]
  accepted_fund_types: string[]
  missing_requirements: string[]
  warnings: string[]
  graph_depth: number
  fund_context_status: string
}

export interface AnalysisPreview {
  analysis_mode: AnalysisMode
  scenario_scope: string
  mode_available: boolean
  mode_unavailable_reason: string
  default_rules_count: number
  special_fund_scenarios_count: number
  enhanced_scenarios_count: number
  main_subject_profile_complete: boolean
  missing_profile_fields: string[]
  special_fund_context_available: boolean
  special_fund_context_status: string
  special_fund_context_reason: string
  special_fund_programs: Array<Record<string, unknown>>
  related_persons_count: number
  controlled_accounts_count: number
  controlled_companies_count: number
  graph_depth: number
  subject_enhanced_profile_present: boolean
  subject_enhanced_profile?: SubjectEnhancedProfile | null
  scenario_assessments: ScenarioAssessment[]
  feature_flags: Record<string, boolean>
  config_versions: Record<string, unknown>
}

export interface AnalysisConfigSnapshot {
  id: string
  project_id: string
  analysis_job_id?: string | null
  analysis_mode: AnalysisMode
  main_subject_id?: string | null
  scenario_scope: string
  enable_special_fund_context: boolean
  enhancement_options: Record<string, unknown>
  feature_flags: Record<string, boolean>
  risk_params: Record<string, unknown>
  config_versions: Record<string, unknown>
  compatibility_source?: string | null
  run_status: string
  result_summary: Record<string, unknown>
  durations: Record<string, number>
  completed_at?: string | null
  created_at: string
}

export interface SubjectEnhancedProfile {
  id?: string
  person_id?: string
  profile_version?: number
  subject_type: string
  legal_status_tags?: string[]
  organization_id?: string | null
  organization_type?: string | null
  organization_ownership_type?: string | null
  position_name?: string | null
  position_level?: string | null
  appointment_source?: string | null
  role_start_date?: string | null
  role_end_date?: string | null
  public_duty_status?: string | null
  public_duty_confidence?: number | null
  verification_status?: string
  related_person_ids?: string[]
  controlled_account_ids?: string[]
  controlled_company_ids?: string[]
  authorities?: Array<Record<string, unknown>>
  resources?: Array<Record<string, unknown>>
  duty_events?: Array<Record<string, unknown>>
  complete?: boolean
  missing_fields?: string[]
  [key: string]: unknown
}

export interface SubjectProfileOption {
  value: string
  label: string
}

export interface SubjectProfileOptionGroup {
  label: string
  options: SubjectProfileOption[]
}

export interface SubjectProfileOptionCatalog {
  subject_types: SubjectProfileOption[]
  authority_groups: SubjectProfileOptionGroup[]
  resource_groups: SubjectProfileOptionGroup[]
}

export interface EnhancedClue {
  id: string
  project_id: string
  analysis_config_snapshot_id: string
  main_subject_id: string
  subject_profile_id?: string
  subject_profile_version?: number
  scenario_id: string
  scenario_version?: string
  title: string
  output_label: string
  priority_score: number
  original_priority_score?: number
  adjusted_priority_score?: number
  manual_counterevidence_penalty?: number
  manual_counterevidence?: Array<Record<string, unknown>>
  existing_base_score: number
  enhanced_score: number
  flow_anomaly_score?: number
  fund_nature_confidence?: number
  authority_relevance_score?: number
  event_correlation_score?: number
  relationship_score?: number
  legal_applicability_confidence?: number
  evidence_completeness_score?: number
  data_quality_score?: number
  enhancement_applied: boolean
  enhancement_reasons: string[]
  authority_context: Array<Record<string, unknown>>
  fund_nature_context: Record<string, unknown>
  duty_event_context: Array<Record<string, unknown>>
  transactions: string[]
  transaction_count?: number
  fund_paths: Array<Record<string, unknown>>
  fund_path_count?: number
  related_entities: Array<Record<string, unknown>>
  supporting_facts: Array<Record<string, unknown>>
  counterevidence: Array<Record<string, unknown>>
  missing_elements: string[]
  normal_explanations: string[]
  source_engines: string[]
  source_rule_ids: string[]
  legacy_result_ids: string[]
  review_status: string
  review_conclusion?: string | null
  created_at: string
  result_origin?: string
}

export interface SpecialFundAnomaly {
  id: string
  project_id: string
  analysis_config_snapshot_id?: string | null
  legacy_result_id: string
  legacy_rule_id: string
  legacy_rule_name: string
  legacy_algorithm_version: string
  scenario_id: string
  anomaly_type: string
  title: string
  description: string
  risk_level: string
  confidence: number
  total_amount: number
  transaction_count: number
  involved_accounts: string[]
  involved_counterparties: string[]
  involved_transactions: string[]
  involved_transaction_count?: number
  linked_default_rule_ids: string[]
  legacy_thresholds: Record<string, unknown>
  supporting_facts: Array<Record<string, unknown>>
  raw_legacy_result: Record<string, unknown>
  context_status: string
  result_origin: string
  source_engine: string
  review_status: string
  review_conclusion?: string | null
  original_priority_score?: number
  review_priority_score?: number
  manual_counterevidence_penalty?: number
  manual_counterevidence?: Array<Record<string, unknown>>
  counterevidence?: Array<Record<string, unknown>>
  normal_explanation_candidates?: string[]
  missing_elements?: string[]
  evidence_completeness_score?: number
  special_fund_program_id?: string | null
  special_fund_program_name?: string | null
  fund_context_confidence: number
  fund_context_reasons: string[]
  created_at: string
}

export interface UnifiedClueSource {
  source_type: 'default' | 'special_fund' | 'enhanced'
  id: string
  title: string
  priority_score: number
  original_priority_score: number
  manual_counterevidence_penalty: number
  manual_counterevidence: Array<Record<string, unknown>>
  risk_level: string
  confidence: number
  review_status: string
  review_conclusion?: string | null
  analysis_config_snapshot_id?: string | null
  rule_code?: string | null
  source_engines: string[]
  transactions: string[]
  accounts: string[]
  counterparties: string[]
  why: string[]
  data_quality_score?: number | null
  evidence_completeness_score?: number | null
  quality_warnings: string[]
  missing_elements: string[]
}

export interface UnifiedClue {
  id: string
  title: string
  primary_source_type: 'default' | 'special_fund' | 'enhanced'
  priority_score: number
  original_priority_score: number
  manual_counterevidence_penalty: number
  manual_counterevidence: Array<Record<string, unknown>>
  risk_level: string
  confidence: number
  review_status: string
  source_count: number
  source_engines: string[]
  quality_limited: boolean
  quality_warnings: string[]
  data_quality_score?: number | null
  evidence_completeness_score?: number | null
  transactions: string[]
  transaction_count?: number
  accounts: string[]
  account_count?: number
  counterparties: string[]
  why: string[]
  analysis_config_snapshot_ids: string[]
  sources: UnifiedClueSource[]
}

export interface SpecialFundContext {
  id?: string
  project_id?: string
  fund_program_name: string
  fund_program_id?: string | null
  fund_type: string
  fund_policy_id?: string | null
  fund_policy_version?: string | null
  fund_source?: string | null
  fund_purpose?: string | null
  restricted_use?: string | null
  allocation_batch_id?: string | null
  allocation_amount?: number | null
  allocation_date?: string | null
  disbursement_account_id?: string | null
  receiving_account_id?: string | null
  beneficiary_person_id?: string | null
  beneficiary_company_id?: string | null
  beneficiary_qualification?: string | null
  application_id?: string | null
  approved_amount?: number | null
  paid_amount?: number | null
  payment_date?: string | null
  project_name?: string | null
  fund_project_id?: string | null
  acceptance_event_id?: string | null
  contract_id?: string | null
  invoice_ids?: string[]
  reviewer_ids?: string[]
  approver_ids?: string[]
  handler_ids?: string[]
  source_document_ids?: string[]
  data_completeness?: number | null
  calculated_data_completeness?: number | null
  completeness_items?: Array<{label:string;weight:number;complete:boolean}>
  calculate_completeness?: boolean
  verification_status?: string
  created_at?: string
  updated_at?: string
}

export interface AlgorithmProfile {
  account_id?: string
  account_name?: string
  owner_name?: string
  owner_entity_type?: string
  owner_entity_id?: string
  ownership_status?: string
  account_number: string
  transaction_count: number
  active_days: number
  total_income: string
  total_expense: string
  median_amount: number
  mad_amount: number
  inflow_counterparties: number
  outflow_counterparties: number
  rapid_out_ratio: number
  graph_in_degree: number
  graph_out_degree: number
  graph_betweenness: number
  rule_risk_score: number
  behavior_risk_score: number
  graph_risk_score: number
  temporal_risk_score: number
  data_quality_score: number
  fused_risk_score: number
  risk_level: string
  explanation: Array<{ dimension: string; score: number; reason: string }>
}

export interface RiskClue {
  id: string
  project_id: string
  rule_code: string
  rule_name: string
  risk_level: string
  confidence: number
  involved_accounts: string[]
  involved_counterparties: string[]
  involved_transactions: string[]
  involved_transaction_count?: number
  rule_params: RiskRunParams
  calculation_detail: Record<string, unknown>
  review_status: string
  review_conclusion?: string
  created_at: string
}

export interface FlowTraceResult {
  source_transaction: TransactionPreview
  window_days: number
  outflows: TransactionPreview[]
  covered_amount: string
  source_amount: string
  covered_ratio: number
  attributed_amount: string
  unallocated_amount: string
  attribution_notice: string
  blind_spot_notice: string
}

export interface SourceTraceResult {
  target_transaction: TransactionPreview
  window_days: number
  inflows: Array<TransactionPreview & { attributed_amount: string; attribution_ratio: number; public_fund_tags?: string[] }>
  target_amount: string
  attributed_amount: string
  unallocated_amount: string
  covered_ratio: number
  public_fund_tags: string[]
  attribution_notice: string
  blind_spot_notice: string
}

export interface MultiFlowPath {
  level: number
  transaction_ids: string[]
  account_chain: string[]
  outflow?: TransactionPreview
  inflow?: TransactionPreview
  amount: string
  next_account_tracked: boolean
  account_field_conflict?: boolean
  stop_reason?: string
}

export interface MultiFlowTraceResult {
  source_transaction?: TransactionPreview
  target_transaction?: TransactionPreview
  window_days: number
  max_depth: number
  paths: MultiFlowPath[]
  first_level_amount: string
  source_amount: string
  first_level_ratio: number
  blind_spot_notice: string
  cycles?: Array<{ account_chain: string[]; transaction_ids: string[]; amount: string; message: string }>
  direction?: 'source' | 'destination'
  untracked_accounts?: Array<{
    account_number: string
    card_number?: string
    account_name?: string
    bank_name?: string
    level: number
    source_transaction_id?: string
    reason: string
    requestable?: boolean
  }>
}

export interface FlowRequestAccount {
  id: string
  project_id: string
  account_number: string
  account_name?: string
  bank_name?: string
  trace_direction: 'source' | 'destination' | 'unknown'
  reason?: string
  source_transaction_id?: string
  status: 'pending' | 'obtained' | 'imported' | 'excluded'
  note?: string
  imported_account_number?: string
  imported_card_number?: string
  imported_source_file_id?: string
  imported_source_filename?: string
  imported_transaction_count?: number
  imported_at?: string
  created_at: string
  updated_at: string
}

export interface FlowRequestAccountPayload {
  account_number: string
  account_name?: string
  bank_name?: string
  trace_direction?: 'source' | 'destination' | 'unknown'
  reason?: string
  source_transaction_id?: string
}

export interface GraphNode {
  id: string
  label: string
  node_type: string
  display_name: string
  properties: Record<string, unknown>
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  edge_type: 'income' | 'expense' | 'both' | 'ownership'
  amount: string
  transaction_count: number
  income_amount: string
  expense_amount: string
  income_count: number
  expense_count: number
  first_date?: string
  last_date?: string
  transaction_ids: string[]
  importance: number
  public_fund_tags: string[]
  counterparty_accounts: string[]
  source_accounts: string[]
  relation_node_id?: string
  detail_truncated: boolean
}

export interface ProjectGraph {
  nodes: GraphNode[]
  edges: GraphEdge[]
  blind_spot_notice: string
  summary: {
    scope_label: string
    source_transaction_count: number
    candidate_relation_count: number
    visible_relation_count: number
    hidden_relation_count: number
    noise: Record<string, number>
  }
}

export interface SearchTransactionResult extends TransactionPreview {
  result_type: 'transaction'
  project_id: string
  project_name: string
  project_code: string
  source_filename: string
}

export interface SearchProjectResult extends Project {
  result_type: 'project'
}

export interface SearchResult {
  total: number
  items: Array<SearchTransactionResult | SearchProjectResult>
}
