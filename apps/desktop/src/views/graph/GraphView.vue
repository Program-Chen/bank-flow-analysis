<template>
  <div class="section graph-page">
    <div class="header">
      <div>
        <h2>{{ pageTitle('/graph') }}</h2>
        <p class="muted">{{ graph?.summary.scope_label || '选择分析范围' }}</p>
      </div>
      <div class="header-actions">
        <el-tooltip content="导出高清图片"><el-button :icon="Download" circle aria-label="导出高清图片" :disabled="!graph?.nodes.length" @click="exportGraph" /></el-tooltip>
        <el-button :icon="Refresh" :loading="loading" :disabled="!projectId || (scopeType !== 'project' && !scopeId)" @click="loadGraph">更新图谱</el-button>
      </div>
    </div>

    <div class="control-band">
      <el-form inline>
        <el-form-item label="项目">
          <el-select v-model="projectId" filterable @change="handleProjectChange">
            <el-option v-for="project in projects" :key="project.id" :label="`${project.project_name}（${project.project_code}）`" :value="project.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="分析范围"><el-segmented v-model="scopeType" :options="scopeOptions" @change="handleScopeChange" /></el-form-item>
        <el-form-item v-if="scopeType === 'person'" label="人员">
          <el-select v-model="scopeId" filterable @change="loadGraph"><el-option v-for="person in people" :key="person.person_id" :label="`${person.person_name}（${person.account_count}个账户）`" :value="person.person_id" /></el-select>
        </el-form-item>
        <el-form-item v-else-if="scopeType === 'account'" label="银行账户">
          <el-select v-model="scopeId" filterable @change="loadGraph"><el-option v-for="account in accounts" :key="account.account_number" :label="`${account.owner_name || account.account_name || '未识别户名'} · ${account.account_number}`" :value="account.account_number" /></el-select>
        </el-form-item>
        <el-form-item label="最小金额"><el-input-number v-model="minAmount" :min="0" :step="10000" :controls="false" /></el-form-item>
        <el-form-item label="最少次数"><el-input-number v-model="minCount" :min="1" :max="999" :controls="false" /></el-form-item>
        <el-form-item label="最多关系"><el-input-number v-model="maxEdges" :min="10" :max="300" :step="10" :controls="false" /></el-form-item>
        <el-form-item label="资金方向"><el-segmented v-model="direction" :options="directionOptions" /></el-form-item>
        <el-form-item label="交易日期"><DateRangeField v-model="dateRange" start-placeholder="开始" end-placeholder="结束" /></el-form-item>
      </el-form>
      <div class="noise-switches">
        <span>补充显示</span>
        <el-checkbox v-model="includeInternal">本人账户内部划转</el-checkbox>
        <el-checkbox v-model="includePlatform">支付/现金渠道</el-checkbox>
        <el-checkbox v-model="includeUnknown">未识别对象</el-checkbox>
        <el-checkbox v-model="publicFundOnly">只看专项/集体资金</el-checkbox>
        <el-button type="primary" @click="loadGraph">应用条件</el-button>
      </div>
    </div>

    <el-alert v-if="graph" :title="graph.blind_spot_notice" type="info" show-icon :closable="false" class="notice" />

    <div v-if="graph" class="metrics">
      <div><span>图中关系</span><strong>{{ transactionEdges.length }}</strong></div>
      <div><span>图中对象</span><strong>{{ graph.nodes.length }}</strong></div>
      <div><span>已隐藏杂音交易</span><strong>{{ noiseTotal.toLocaleString('zh-CN') }}</strong></div>
      <div><span>因数量上限收起</span><strong>{{ graph.summary.hidden_relation_count }}</strong></div>
      <div><span>专项/集体资金关系</span><strong class="public-value">{{ publicFundEdgeCount }}</strong></div>
    </div>

    <div class="graph-workspace">
      <div class="graph-stage">
        <div class="canvas-actions">
          <el-tooltip content="显示全部"><el-button :icon="FullScreen" circle aria-label="显示全部" @click="fitGraph" /></el-tooltip>
          <el-tooltip content="清除高亮"><el-button :icon="RefreshLeft" circle aria-label="清除高亮" @click="clearHighlight" /></el-tooltip>
        </div>
        <div class="legend">
          <span><i class="person-dot" />人员</span><span><i class="account-dot" />账户</span><span><i class="object-dot" />交易对象</span><span><i class="public-line" />专项/集体资金</span>
        </div>
        <div ref="graphEl" class="graph-canvas" v-loading="loading" />
        <el-empty v-if="!loading && graph && !graph.edges.length" class="graph-empty" description="当前条件下没有有效资金关系" />
      </div>

      <aside class="inspector">
        <template v-if="selectedEdge">
          <div class="inspector-heading"><span>资金关系</span><el-tag :type="selectedEdge.edge_type === 'income' ? 'success' : selectedEdge.edge_type === 'expense' ? 'danger' : 'info'">{{ edgeDirection(selectedEdge) }}</el-tag></div>
          <template v-if="selectedEdge.edge_type === 'ownership'">
            <p class="empty-detail">该连线表示人员与名下账户的归属关系，不计入资金往来。</p>
          </template>
          <template v-else>
            <div v-if="selectedEdge.public_fund_tags.length" class="public-warning"><strong>专项/集体资金重点关系</strong><span>{{ selectedEdge.public_fund_tags.join('、') }}</span></div>
            <dl>
              <div><dt>累计金额</dt><dd>{{ money(selectedEdge.amount) }}</dd></div>
              <div><dt>交易次数</dt><dd>{{ selectedEdge.transaction_count }} 笔</dd></div>
              <div><dt>对方转入</dt><dd>{{ selectedEdge.income_count }} 笔 · {{ money(selectedEdge.income_amount) }}</dd></div>
              <div><dt>向对方转出</dt><dd>{{ selectedEdge.expense_count }} 笔 · {{ money(selectedEdge.expense_amount) }}</dd></div>
              <div><dt>往来期间</dt><dd>{{ selectedEdge.first_date || '-' }} 至 {{ selectedEdge.last_date || '-' }}</dd></div>
              <div><dt>涉及本人账户</dt><dd>{{ selectedEdge.source_accounts.length ? `${selectedEdge.source_accounts.length} 个` : '未提供' }}</dd></div>
              <div><dt>对方账号</dt><dd>{{ selectedEdge.counterparty_accounts.length ? `${selectedEdge.counterparty_accounts.length} 个` : '未提供' }}</dd></div>
            </dl>
            <el-button type="primary" class="detail-button" @click="openTransactions">查看对应流水</el-button>
          </template>
        </template>
        <template v-else-if="selectedNode">
          <div class="inspector-heading"><span>对象信息</span><el-tag>{{ nodeTypeLabel(selectedNode.node_type) }}</el-tag></div>
          <h3>{{ selectedNode.display_name }}</h3>
          <dl>
            <div><dt>交易笔数</dt><dd>{{ selectedNodeStats.transactions }} 笔</dd></div>
            <div><dt>涉及连线</dt><dd>{{ selectedNodeStats.relations }} 条</dd></div>
            <div><dt>相关金额</dt><dd>{{ money(selectedNodeStats.amount) }}</dd></div>
            <div v-for="(value, key) in visibleNodeProperties" :key="key"><dt>{{ propertyLabel(key) }}</dt><dd>{{ value || '-' }}</dd></div>
          </dl>
        </template>
        <template v-else>
          <div class="inspector-heading"><span>当前图谱</span></div>
          <dl v-if="graph">
            <div><dt>分析范围</dt><dd>{{ graph.summary.scope_label }}</dd></div>
            <div><dt>有效流水</dt><dd>{{ graph.summary.source_transaction_count.toLocaleString('zh-CN') }} 笔</dd></div>
            <div><dt>符合条件关系</dt><dd>{{ graph.summary.candidate_relation_count }} 条</dd></div>
            <div><dt>当前显示</dt><dd>{{ graph.summary.visible_relation_count }} 条</dd></div>
          </dl>
          <div v-if="topEdges.length" class="relation-list">
            <h4>重点资金关系</h4>
            <button v-for="edge in topEdges" :key="edge.id" type="button" @click="selectEdge(edge)">
              <span><i :class="edge.edge_type" />{{ relationPeerLabel(edge) }}</span>
              <strong>{{ money(edge.amount) }}</strong>
              <small>{{ edgeDirection(edge) }} · {{ edge.transaction_count }} 笔</small>
            </button>
          </div>
        </template>
      </aside>
    </div>

    <el-dialog v-model="transactionsVisible" title="关系对应流水" width="min(1240px, 94vw)">
      <div class="dialog-summary relation-dialog-summary">
        <span>当前已加载 {{ edgeTransactions.length }} / {{ edgeTransactionsTotal }} 笔，累计金额 {{ money(selectedEdge?.amount || 0) }}。点击任意一笔可查看这笔钱从哪里来、后来去了哪里。</span>
        <el-button v-if="edgeTransactions.length < edgeTransactionsTotal" type="primary" plain :loading="transactionsLoading" @click="loadAllEdgeTransactions">加载全部 {{ edgeTransactionsTotal }} 笔</el-button>
      </div>
      <el-table :data="edgeTransactions" stripe border max-height="590" v-loading="transactionsLoading" highlight-current-row class="clickable-table" @row-click="openEvidence">
        <el-table-column prop="transaction_date" label="交易日期" width="112" sortable />
        <el-table-column prop="transaction_time" label="时间" width="95" sortable />
        <el-table-column prop="direction_text" label="方向" width="90"><template #default="scope">{{ scope.row.direction_text }}</template></el-table-column>
        <el-table-column prop="income_amount" label="收入" width="125" sortable />
        <el-table-column prop="expense_amount" label="支出" width="125" sortable />
        <el-table-column prop="account_name" label="本方户名" min-width="140" sortable />
        <el-table-column prop="account_number" label="本方账号" min-width="180" sortable />
        <el-table-column prop="counterparty_name" label="交易对手" min-width="160" sortable />
        <el-table-column prop="counterparty_account" label="对方账号" min-width="180" sortable />
        <el-table-column prop="transaction_summary" label="摘要" min-width="220" show-overflow-tooltip />
        <el-table-column prop="source_row" label="原始定位" width="190"><template #default="scope">文件 {{ shortId(scope.row.source_file_id) }} · 页 {{ scope.row.source_page || '-' }} · 行 {{ scope.row.source_row || '-' }}</template></el-table-column>
        <el-table-column label="详情与证据" width="108" fixed="right"><template #default="scope"><el-button link type="primary" @click.stop="openEvidence(scope.row)">查看</el-button></template></el-table-column>
      </el-table>
    </el-dialog>
    <TransactionEvidenceDrawer v-model="evidenceVisible" :project-id="projectId" :transaction="evidenceTransaction"/>

    <el-dialog v-model="flowVisible" title="本笔流水的资金来源和去向" width="min(1180px, 94vw)" append-to-body destroy-on-close>
      <template v-if="flowTransaction">
        <div class="trace-toolbar">
          <div><strong>{{ flowTransaction.transaction_date }} {{ flowTransaction.transaction_time || '' }} · {{ flowTransaction.account_name || '未识别户名' }}</strong><span>本笔金额 {{ money(transactionAmount(flowTransaction)) }}</span></div>
          <div class="trace-window"><span>查找时间范围</span><el-segmented v-model="flowWindowDays" :options="flowWindowOptions" @change="loadTransactionFlow" /></div>
        </div>
        <el-alert title="结果只覆盖当前项目已经导入的账户和流水。账户内资金混合时，时间先后只能用于提示可能路径，不能单独作为最终认定依据。" type="info" :closable="false" show-icon />
        <div class="trace-layout" v-loading="flowLoading">
          <section class="trace-side source-side">
            <div class="trace-section-title"><span>资金来源</span><small>这笔钱可能从哪里来</small></div>
            <div v-if="Number(flowTransaction.income_amount || 0) > 0" class="trace-path direct">
              <div><b>{{ flowTransaction.counterparty_name || '付款方未识别' }}</b><small>{{ flowTransaction.counterparty_account || '对方账号未提供' }}</small></div>
              <strong>{{ money(flowTransaction.income_amount || 0) }}</strong><p>银行流水直接记录的付款方</p>
            </div>
            <div v-for="item in sourceTrace?.inflows || []" :key="item.transaction_id" class="trace-path">
              <div><b>{{ item.counterparty_name || '上游付款方未识别' }}</b><small>{{ item.counterparty_account || '对方账号未提供' }}</small></div>
              <strong>{{ money(item.attributed_amount || item.income_amount || 0) }}</strong><p>{{ item.transaction_date }} {{ item.transaction_time || '' }} · 可能用于本笔支出</p>
            </div>
            <el-empty v-if="!flowLoading && Number(flowTransaction.income_amount || 0) <= 0 && !(sourceTrace?.inflows || []).length" description="当前时间范围内未找到可说明来源的入账" :image-size="54" />
          </section>
          <section class="trace-current">
            <span>本笔流水</span><b>{{ flowTransaction.account_name || '未识别户名' }}</b><small>{{ flowTransaction.account_number || '账号未识别' }}</small>
            <strong :class="Number(flowTransaction.income_amount || 0) > 0 ? 'income-text' : 'expense-text'">{{ Number(flowTransaction.income_amount || 0) > 0 ? '+' : '-' }}{{ money(transactionAmount(flowTransaction)) }}</strong>
            <p>{{ flowTransaction.transaction_summary || '无交易摘要' }}</p>
          </section>
          <section class="trace-side destination-side">
            <div class="trace-section-title"><span>资金去向</span><small>这笔钱后来可能去了哪里</small></div>
            <div v-if="Number(flowTransaction.expense_amount || 0) > 0" class="trace-path direct">
              <div><b>{{ flowTransaction.counterparty_name || '收款方未识别' }}</b><small>{{ flowTransaction.counterparty_account || '对方账号未提供' }}</small></div>
              <strong>{{ money(flowTransaction.expense_amount || 0) }}</strong><p>银行流水直接记录的收款方</p>
            </div>
            <div v-for="item in destinationTrace?.outflows || []" :key="item.transaction_id" class="trace-path">
              <div><b>{{ item.counterparty_name || '后续收款方未识别' }}</b><small>{{ item.counterparty_account || '对方账号未提供' }}</small></div>
              <strong>{{ money(item.attributed_amount || item.expense_amount || 0) }}</strong><p>{{ item.transaction_date }} {{ item.transaction_time || '' }} · 收款后可能转往该处</p>
            </div>
            <el-empty v-if="!flowLoading && Number(flowTransaction.expense_amount || 0) <= 0 && !(destinationTrace?.outflows || []).length" description="当前时间范围内未找到有实际说明价值的后续转出" :image-size="54" />
          </section>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import cytoscape, { type Core } from 'cytoscape'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Download, Maximize as FullScreen, RefreshCw as Refresh, RotateCcw as RefreshLeft } from '@lucide/vue'
import { fetchGraphEdgeTransactions, fetchGraphRelationTransactions, fetchPersonSummaries, fetchProjectGraph, fetchProjects, fetchTransactionAccounts, traceInflow, traceOutflow } from '../../api/projects'
import type { FlowTraceResult, GraphEdge, GraphNode, Project, ProjectGraph, SourceTraceResult, TransactionAccount, TransactionPreview } from '../../types/project'
import TransactionEvidenceDrawer from '../../components/TransactionEvidenceDrawer.vue'
import DateRangeField from '../../components/DateRangeField.vue'
import { rememberProjectId, resolveProjectId } from '../../utils/projectSelection'
import { apiErrorText, formatMoney as money } from '../../utils/display'

const route = useRoute()

const projects = ref<Project[]>([])
const accounts = ref<TransactionAccount[]>([])
const people = ref<any[]>([])
const projectId = ref('')
const scopeType = ref<'person' | 'account' | 'project'>('person')
const scopeId = ref('')
const minAmount = ref(10000)
const minCount = ref(3)
const maxEdges = ref(30)
const direction = ref<'all' | 'income' | 'expense'>('all')
const publicFundOnly = ref(false)
const dateRange = ref<string[]>([])
const includeUnknown = ref(false)
const includePlatform = ref(false)
const includeInternal = ref(false)
const graph = ref<ProjectGraph | null>(null)
const loading = ref(false)
const graphEl = ref<HTMLElement | null>(null)
const selectedEdge = ref<GraphEdge | null>(null)
const selectedNode = ref<GraphNode | null>(null)
const transactionsVisible = ref(false)
const transactionsLoading = ref(false)
const edgeTransactions = ref<TransactionPreview[]>([])
const edgeTransactionsTotal = ref(0)
const evidenceVisible=ref(false);const evidenceTransaction=ref<TransactionPreview|null>(null)
function openEvidence(row:TransactionPreview){evidenceTransaction.value=row;evidenceVisible.value=true}
const flowVisible = ref(false)
const flowLoading = ref(false)
const flowTransaction = ref<TransactionPreview | null>(null)
const flowWindowDays = ref(3)
const sourceTrace = ref<SourceTraceResult | null>(null)
const destinationTrace = ref<FlowTraceResult | null>(null)
let cy: Core | null = null

const scopeOptions = [{ label: '人员全部账户', value: 'person' }, { label: '单个账户', value: 'account' }, { label: '整个项目', value: 'project' }]
const directionOptions = [{ label: '全部', value: 'all' }, { label: '只看转入', value: 'income' }, { label: '只看转出', value: 'expense' }]
const flowWindowOptions = [{ label: '24小时', value: 1 }, { label: '3天', value: 3 }, { label: '7天', value: 7 }, { label: '30天', value: 30 }]
const transactionEdges = computed(() => graph.value?.edges.filter(edge => edge.edge_type !== 'ownership') || [])
const publicFundEdgeCount = computed(() => transactionEdges.value.filter(edge => edge.public_fund_tags.length).length)
const noiseTotal = computed(() => Object.values(graph.value?.summary.noise || {}).reduce((sum, value) => sum + Number(value || 0), 0))
const visibleNodeProperties = computed(() => Object.fromEntries(Object.entries(selectedNode.value?.properties || {}).filter(([, value]) => value !== '' && value != null)))
const selectedNodeStats = computed(() => {
  if (!selectedNode.value || !graph.value) return { relations: 0, transactions: 0, amount: 0 }
  const edges = transactionEdges.value.filter(edge => edge.source === selectedNode.value?.id || edge.target === selectedNode.value?.id)
  return {
    relations: edges.length,
    transactions: edges.reduce((sum, edge) => sum + Number(edge.transaction_count || 0), 0),
    amount: edges.reduce((sum, edge) => sum + Number(edge.amount || 0), 0),
  }
})
const topEdges = computed(() => [...transactionEdges.value]
  .sort((left, right) => Number(Boolean(right.public_fund_tags.length)) - Number(Boolean(left.public_fund_tags.length)) || right.importance - left.importance || Number(right.amount) - Number(left.amount))
  .slice(0, 10))

async function loadProjects() {
  projects.value = await fetchProjects()
  projectId.value = resolveProjectId(projects.value, route.query.project_id)
  await handleProjectChange()
}

async function handleProjectChange() {
  if (!projectId.value) return
  rememberProjectId(projectId.value)
  ;[accounts.value, people.value] = await Promise.all([fetchTransactionAccounts(projectId.value), fetchPersonSummaries(projectId.value)])
  scopeType.value = people.value.length ? 'person' : accounts.value.length ? 'account' : 'project'
  scopeId.value = scopeType.value === 'person' ? people.value[0]?.person_id || '' : scopeType.value === 'account' ? accounts.value[0]?.account_number || '' : ''
  await loadGraph()
}

function handleScopeChange() {
  scopeId.value = scopeType.value === 'person' ? people.value[0]?.person_id || '' : scopeType.value === 'account' ? accounts.value[0]?.account_number || '' : ''
  loadGraph()
}

async function loadGraph() {
  if (!projectId.value || (scopeType.value !== 'project' && !scopeId.value)) return
  loading.value = true; selectedEdge.value = null; selectedNode.value = null
  try {
    graph.value = await fetchProjectGraph(projectId.value, {
      scope_type: scopeType.value, scope_id: scopeType.value === 'project' ? undefined : scopeId.value,
      min_amount: minAmount.value, min_count: minCount.value, max_edges: maxEdges.value,
      start_date: dateRange.value?.[0], end_date: dateRange.value?.[1],
      include_unknown: includeUnknown.value, include_platform: includePlatform.value, include_internal: includeInternal.value,
      direction: direction.value, public_fund_only: publicFundOnly.value,
    })
    await nextTick(); renderGraph()
  } catch (error) { showError(error, '加载关系图谱失败') } finally { loading.value = false }
}

async function openTransactions() {
  if (!projectId.value || !selectedEdge.value || selectedEdge.value.edge_type === 'ownership') return
  transactionsVisible.value = true
  await loadEdgeTransactions(false)
}

async function loadEdgeTransactions(loadAll: boolean) {
  if (!projectId.value || !selectedEdge.value || selectedEdge.value.edge_type === 'ownership') return
  transactionsLoading.value = true
  try {
    let rows: TransactionPreview[] = []
    if (selectedEdge.value.relation_node_id && selectedEdge.value.source_accounts.length) {
      const result = await fetchGraphRelationTransactions(projectId.value, selectedEdge.value, dateRange.value?.[0], dateRange.value?.[1], loadAll)
      rows = result.items
      edgeTransactionsTotal.value = result.total
    } else {
      rows = await fetchGraphEdgeTransactions(projectId.value, selectedEdge.value.edge_type, selectedEdge.value.transaction_ids)
      edgeTransactionsTotal.value = Number(selectedEdge.value.transaction_count || rows.length)
    }
    edgeTransactions.value = rows.map(row => ({ ...row, direction_text: Number(row.income_amount || 0) > 0 ? '转入' : '转出' })) as TransactionPreview[]
  }
  catch (error) { showError(error, '加载交易明细失败') } finally { transactionsLoading.value = false }
}

async function loadAllEdgeTransactions() { await loadEdgeTransactions(true) }

async function openTransactionFlow(row: TransactionPreview) {
  flowTransaction.value = row
  flowVisible.value = true
  await loadTransactionFlow()
}

async function loadTransactionFlow() {
  if (!projectId.value || !flowTransaction.value) return
  flowLoading.value = true; sourceTrace.value = null; destinationTrace.value = null
  try {
    const jobs: Promise<void>[] = []
    if (Number(flowTransaction.value.expense_amount || 0) > 0) jobs.push(traceInflow(projectId.value, flowTransaction.value.transaction_id, flowWindowDays.value).then(result => { sourceTrace.value = result }))
    if (Number(flowTransaction.value.income_amount || 0) > 0) jobs.push(traceOutflow(projectId.value, flowTransaction.value.transaction_id, flowWindowDays.value).then(result => { destinationTrace.value = result }))
    await Promise.all(jobs)
  } catch (error) { showError(error, '加载本笔资金前后流向失败') }
  finally { flowLoading.value = false }
}

function graphSurface() {
  return getComputedStyle(document.documentElement).getPropertyValue('--app-surface').trim()
}

function graphStyles() {
  const theme = getComputedStyle(graphEl.value ?? document.documentElement)
  const color = (token: string) => theme.getPropertyValue('--app-' + token).trim()
  const labelText = color('text')
  const labelSurface = color('surface')
  const selection = color('accent')
  return [
    { selector: 'node', style: { 'background-color': color('chart-object'), label: 'data(label)', color: labelText, 'font-family': theme.fontFamily, 'font-size': '11px', 'font-weight': '600', 'text-valign': 'bottom', 'text-margin-y': '7px', 'text-wrap': 'wrap', 'text-max-width': '145px', 'text-background-color': labelSurface, 'text-background-opacity': .9, 'text-background-padding': '3px', width: 38, height: 38, 'border-width': 2, 'border-color': labelSurface } },
    { selector: 'node[nodeType = "person"]', style: { 'background-color': color('chart-person'), width: 62, height: 62, 'font-size': '13px', 'font-weight': 'bold' } },
    { selector: 'node[nodeType = "account"]', style: { 'background-color': color('chart-account'), shape: 'round-rectangle', width: 48, height: 34 } },
    { selector: 'node[nodeType = "organization"]', style: { 'background-color': color('chart-object'), shape: 'round-rectangle', width: 48, height: 34 } },
    { selector: 'node[nodeType = "merchant"]', style: { 'background-color': color('violet'), shape: 'round-rectangle', width: 48, height: 34 } },
    { selector: 'node[nodeType = "identified"]', style: { 'background-color': color('positive') } },
    { selector: 'edge', style: { width: 'mapData(importance, 0, 100, 1.2, 5)', 'line-color': color('chart-income'), 'target-arrow-color': color('chart-income'), 'target-arrow-shape': 'triangle', 'arrow-scale': .8, 'curve-style': 'bezier', opacity: .58, label: '', 'font-size': '10px', 'font-family': theme.fontFamily, color: labelText, 'text-background-color': labelSurface, 'text-background-opacity': .94, 'text-background-padding': '4px' } },
    { selector: 'edge[edgeType = "expense"]', style: { 'line-color': color('negative'), 'target-arrow-color': color('negative') } },
    { selector: 'edge[edgeType = "both"]', style: { 'line-color': color('violet'), 'target-arrow-color': color('violet'), 'source-arrow-color': color('violet'), 'source-arrow-shape': 'triangle' } },
    { selector: 'edge[edgeType = "ownership"]', style: { width: 1.5, 'line-style': 'dashed', 'line-color': color('muted'), 'target-arrow-shape': 'none', opacity: .7 } },
    { selector: 'edge[publicFund = "yes"]', style: { width: 7, 'line-color': color('warning'), 'target-arrow-color': color('warning'), opacity: 1 } },
    { selector: 'edge:selected', style: { width: 7, label: 'data(label)', 'line-color': selection, 'target-arrow-color': selection, 'source-arrow-color': selection, 'z-index': 20 } },
    { selector: 'node:selected', style: { label: 'data(fullLabel)', 'border-color': selection, 'border-width': 4, 'z-index': 40 } },
    { selector: '.faded', style: { opacity: .12, 'text-opacity': 0 } },
    { selector: '.focused', style: { opacity: 1, 'text-opacity': 1, 'z-index': 30 } },
  ] as any
}

function renderGraph() {
  if (!graphEl.value || !graph.value) return
  cy?.destroy()
  const edgeById = new Map(graph.value.edges.map(edge => [edge.id, edge]))
  const nodeById = new Map(graph.value.nodes.map(node => [node.id, node]))
  const nodeImportance = new Map<string, number>()
  const publicNodes = new Set<string>()
  graph.value.edges.forEach(edge => {
    nodeImportance.set(edge.source, Math.max(nodeImportance.get(edge.source) || 0, edge.importance))
    nodeImportance.set(edge.target, Math.max(nodeImportance.get(edge.target) || 0, edge.importance))
    if (edge.public_fund_tags.length) { publicNodes.add(edge.source); publicNodes.add(edge.target) }
  })
  const labelledNodes = new Set(
    [...graph.value.nodes]
      .sort((left, right) => (nodeImportance.get(right.id) || 0) - (nodeImportance.get(left.id) || 0))
      .slice(0, graph.value.nodes.length <= 36 ? graph.value.nodes.length : 24)
      .map(node => node.id),
  )
  graph.value.nodes.forEach(node => {
    if (node.node_type === 'person' || publicNodes.has(node.id)) labelledNodes.add(node.id)
  })
  const presetPositions = buildDirectionalPositions(graph.value.nodes, graph.value.edges)
  cy = cytoscape({
    container: graphEl.value,
    elements: [
      ...graph.value.nodes.map(node => ({ data: { id: node.id, fullLabel: node.label, label: labelledNodes.has(node.id) ? compactLabel(node.label) : '', nodeType: node.node_type, importance: nodeImportance.get(node.id) || 0 }, position: presetPositions?.[node.id] })),
      ...graph.value.edges.map(edge => ({ data: { id: edge.id, source: edge.source, target: edge.target, label: edge.edge_type === 'ownership' ? '名下账户' : `${money(edge.amount)} · ${edge.transaction_count}笔`, edgeType: edge.edge_type, importance: edge.importance, publicFund: edge.public_fund_tags.length ? 'yes' : 'no' } })),
    ],
    style: graphStyles(),
    layout: presetPositions
      ? { name: 'preset', animate: false, fit: true, padding: 64 }
      : { name: 'cose', animate: false, fit: true, padding: 64, idealEdgeLength: 125, nodeRepulsion: 12000, numIter: 900 },
  })
  cy.on('tap', 'edge', event => { selectedEdge.value = edgeById.get(event.target.id()) || null; selectedNode.value = null; focusElement(event.target) })
  cy.on('tap', 'node', event => { selectedNode.value = nodeById.get(event.target.id()) || null; selectedEdge.value = null; focusElement(event.target) })
  cy.on('tap', event => { if (event.target === cy) clearHighlight() })
}

function buildDirectionalPositions(nodes: GraphNode[], edges: GraphEdge[]) {
  if (!graphEl.value || !scopeId.value || !['person', 'account'].includes(scopeType.value)) return null
  const cleanAccount = String(scopeId.value).replace(/[\s-]/g, '')
  const focusId = scopeType.value === 'person' ? `person:${scopeId.value}` : `account:${cleanAccount}`
  if (!nodes.some(node => node.id === focusId)) return null
  const width = Math.max(graphEl.value.clientWidth, 900)
  const height = Math.max(graphEl.value.clientHeight, 620)
  const incoming = new Set<string>()
  const outgoing = new Set<string>()
  edges.forEach(edge => {
    if (edge.target === focusId && edge.source !== focusId) incoming.add(edge.source)
    if (edge.source === focusId && edge.target !== focusId) outgoing.add(edge.target)
  })
  const shared = new Set([...incoming].filter(id => outgoing.has(id)))
  shared.forEach(id => { incoming.delete(id); outgoing.delete(id) })
  const positions: Record<string, { x: number; y: number }> = { [focusId]: { x: width / 2, y: height / 2 } }
  placeLane([...incoming], 'left', positions, width, height)
  placeLane([...outgoing], 'right', positions, width, height)
  const sharedIds = [...shared]
  sharedIds.forEach((id, index) => {
    positions[id] = { x: width / 2 + (index - (sharedIds.length - 1) / 2) * 150, y: 76 }
  })
  const remaining = nodes.filter(node => !positions[node.id])
  remaining.forEach((node, index) => {
    positions[node.id] = { x: width / 2 + (index - (remaining.length - 1) / 2) * 120, y: height - 70 }
  })
  return positions
}

function placeLane(ids: string[], side: 'left' | 'right', positions: Record<string, { x: number; y: number }>, width: number, height: number) {
  if (!ids.length) return
  const rowsPerColumn = Math.max(6, Math.floor((height - 150) / 66))
  const columns = Math.ceil(ids.length / rowsPerColumn)
  ids.forEach((id, index) => {
    const column = Math.floor(index / rowsPerColumn)
    const row = index % rowsPerColumn
    const rowsInColumn = Math.min(rowsPerColumn, ids.length - column * rowsPerColumn)
    const inner = width / 2 - 205
    const outer = 105
    const xOffset = columns === 1 ? inner : outer + (inner - outer) * (column / (columns - 1))
    positions[id] = {
      x: side === 'left' ? xOffset : width - xOffset,
      y: 105 + row * ((height - 190) / Math.max(rowsInColumn - 1, 1)),
    }
  })
}

function focusElement(element: any) { if (!cy) return; cy.elements().addClass('faded'); element.closedNeighborhood().removeClass('faded').addClass('focused') }
function clearHighlight() { if (!cy) return; cy.elements().removeClass('faded focused'); cy.$(':selected').unselect(); selectedEdge.value = null; selectedNode.value = null }
function fitGraph() { cy?.fit(undefined, 42) }
function selectEdge(edge: GraphEdge) { if (!cy) return; const element = cy.getElementById(edge.id); element.select(); selectedEdge.value = edge; selectedNode.value = null; focusElement(element) }
function exportGraph() { if (!cy || !projectId.value) return; const link = document.createElement('a'); link.href = cy.png({ full: true, bg: graphSurface(), scale: 2 }); link.download = `关系图谱-${projectId.value}.png`; link.click(); ElMessage.success('图谱图片已导出') }
function edgeDirection(edge: GraphEdge) { return edge.edge_type === 'income' ? '对方转入' : edge.edge_type === 'expense' ? '向对方转出' : edge.edge_type === 'both' ? '双向往来' : '账户归属' }
function relationPeerLabel(edge: GraphEdge) { const nodes = new Map(graph.value?.nodes.map(node => [node.id, node.display_name]) || []); const cleanAccount = String(scopeId.value).replace(/[\s-]/g, ''); const focusId = scopeType.value === 'person' ? `person:${scopeId.value}` : `account:${cleanAccount}`; return nodes.get(edge.source === focusId ? edge.target : edge.source) || '未识别对象' }
function compactLabel(value: string) { return String(value || '').split('\n').map(part => part.length > 13 ? `${part.slice(0, 12)}…` : part).join('\n') }
function nodeTypeLabel(type: string) { return ({ person: '人员', account: '银行账户', organization: '单位/机构', merchant: '商户', identified: '交易对象', platform: '支付渠道', unknown: '未识别对象' } as Record<string, string>)[type] || '交易对象' }
function propertyLabel(key: string | number) { const value = String(key); return ({ account_number: '账号', bank_name: '开户行', owner_name: '账户所有人', counterparty_account: '对方账号', counterparty_bank: '对方开户行', merge_basis: '对象合并依据', merge_confidence: '合并可信度' } as Record<string, string>)[value] || value }
function transactionAmount(row: TransactionPreview) { return Math.max(Number(row.income_amount || 0), Number(row.expense_amount || 0)) }
function shortId(value?: string) { return value ? value.slice(0, 8) : '-' }
function showError(error: unknown, fallback: string) { ElMessage.error(apiErrorText(error,fallback)) }

onMounted(loadProjects)
onBeforeUnmount(() => cy?.destroy())
</script>

<style scoped>
.graph-page{min-width:1060px}.header{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:14px}.header h2{margin:0 0 5px}.header-actions{display:flex;gap:8px}.control-band{padding:13px 16px 10px;border:1px solid light-dark(#dbe5f0, var(--app-border));background:light-dark(#f7f9fc, var(--app-surface));margin-bottom:10px}.control-band .el-form-item{margin-bottom:9px}.control-band .el-select{width:280px}.control-band .el-input-number{width:125px}.control-band .el-date-editor{width:250px}.noise-switches{display:flex;align-items:center;gap:20px;padding-top:8px;border-top:1px solid light-dark(#e2e8f0, var(--app-border))}.noise-switches>span{font-size:12px;color:light-dark(#718096, var(--app-muted))}.noise-switches .el-button{margin-left:auto}.notice{margin-bottom:10px}.metrics{display:grid;grid-template-columns:repeat(5,1fr);border:1px solid light-dark(#dbe5f0, var(--app-border));margin-bottom:10px}.metrics>div{padding:10px 14px;border-right:1px solid light-dark(#e4eaf1, var(--app-border))}.metrics>div:last-child{border-right:0}.metrics span{display:block;font-size:12px;color:light-dark(#718096, var(--app-muted));margin-bottom:4px}.metrics strong{font-size:19px;color:light-dark(#263e5c, var(--app-link))}.metrics .public-value{color:light-dark(#b57605, var(--app-warning))}.graph-workspace{display:grid;grid-template-columns:minmax(0,1fr) 330px;border:1px solid var(--app-border);border-radius:var(--app-radius);overflow:hidden;min-height:650px}.graph-stage{position:relative;min-width:0;background:light-dark(#fbfcfe, var(--app-surface))}.graph-canvas{height:650px;background-image:linear-gradient(light-dark(#eef3f8, var(--app-subtle)) 1px,transparent 1px),linear-gradient(90deg,light-dark(#eef3f8, var(--app-subtle)) 1px,transparent 1px);background-size:28px 28px}.canvas-actions{position:absolute;z-index:3;top:12px;right:12px;display:flex;gap:6px}.legend{position:absolute;z-index:3;left:14px;top:14px;display:flex;gap:15px;padding:7px 10px;border-radius:var(--app-radius);background:color-mix(in srgb, var(--app-surface) 92%, transparent);border:1px solid light-dark(#dfe7f0, var(--app-border));font-size:12px;color:light-dark(#617187, var(--app-muted))}.legend span{display:flex;align-items:center;gap:5px}.legend i{width:10px;height:10px;border-radius:50%;display:inline-block}.person-dot{background:var(--app-chart-person)}.account-dot{background:var(--app-chart-account)}.object-dot{background:var(--app-chart-object)}.legend .public-line{width:18px;height:0;border-radius:0;border-top:4px solid var(--app-warning)}.graph-empty{position:absolute;inset:100px 20px 20px;z-index:2;background:light-dark(#fbfcfe, var(--app-surface))}.inspector{border-left:1px solid light-dark(#d9e3ee, var(--app-border));padding:16px 18px;background:light-dark(#fff, var(--app-surface));overflow:auto}.inspector-heading{display:flex;align-items:center;justify-content:space-between;padding-bottom:12px;border-bottom:1px solid light-dark(#e6ebf1, var(--app-border));margin-bottom:14px;font-weight:700;color:light-dark(#263b57, var(--app-link))}.inspector h3{font-size:17px;margin:0 0 14px;overflow-wrap:anywhere}.inspector dl{margin:0}.inspector dl>div{display:grid;grid-template-columns:92px minmax(0,1fr);gap:10px;padding:9px 0;border-bottom:1px solid light-dark(#edf1f5, var(--app-border))}.inspector dt{color:light-dark(#718096, var(--app-muted))}.inspector dd{margin:0;text-align:right;color:light-dark(#2d405a, var(--app-text));overflow-wrap:anywhere}.relation-list{margin-top:18px}.relation-list h4{margin:0 0 8px;font-size:14px;color:light-dark(#2d405a, var(--app-text))}.relation-list button{width:100%;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:3px 8px;text-align:left;padding:9px 7px;border:0;border-bottom:1px solid light-dark(#edf1f5, var(--app-border));background:light-dark(#fff, var(--app-surface));color:light-dark(#40546d, var(--app-muted));cursor:pointer}.relation-list button:hover{background:var(--app-subtle)}.relation-list span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.relation-list i{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:6px;background:var(--app-chart-income)}.relation-list i.expense{background:var(--app-negative)}.relation-list strong{font-size:12px;color:light-dark(#233d5d, var(--app-link))}.relation-list small{grid-column:1/-1;color:light-dark(#8491a3, var(--app-muted))}.public-warning{padding:11px 12px;border-left:4px solid light-dark(#d99a21, var(--app-warning));background:light-dark(#fff7e6, var(--app-warning-soft));margin-bottom:12px}.public-warning strong,.public-warning span{display:block}.public-warning span{margin-top:4px;color:light-dark(#7b622d, var(--app-warning));font-size:12px}.empty-detail{color:light-dark(#718096, var(--app-muted));line-height:1.7}.detail-button{width:100%;margin-top:16px}.dialog-summary{padding:9px 12px;margin-bottom:10px;border-left:3px solid light-dark(#4d82bd, var(--app-link));background:light-dark(#f3f7fc, var(--app-surface));color:light-dark(#586d85, var(--app-muted))}@media(max-width:1250px){.metrics{grid-template-columns:repeat(3,1fr)}.graph-workspace{grid-template-columns:minmax(0,1fr) 290px}.noise-switches{flex-wrap:wrap}}
.clickable-table :deep(.el-table__body tr){cursor:pointer}.trace-toolbar{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:13px}.trace-toolbar strong,.trace-toolbar span{display:block}.trace-toolbar>div>span{margin-top:4px;color:light-dark(#718096, var(--app-muted));font-size:13px}.trace-window{display:flex;align-items:center;gap:10px}.trace-window>span{margin:0;color:light-dark(#5f7087, var(--app-muted))}.trace-layout{display:grid;grid-template-columns:minmax(0,1fr) 210px minmax(0,1fr);gap:16px;align-items:start;min-height:330px;margin-top:16px}.trace-side{border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fafcff, var(--app-surface));min-height:330px;padding:14px}.trace-section-title{display:flex;align-items:baseline;justify-content:space-between;padding-bottom:10px;border-bottom:1px solid light-dark(#e4eaf2, var(--app-border))}.trace-section-title span{font-weight:700;color:light-dark(#27405f, var(--app-link))}.trace-section-title small{color:light-dark(#7b8798, var(--app-muted))}.trace-path{margin-top:10px;padding:11px 12px;border:1px solid light-dark(#dfe7f1, var(--app-border));border-left:3px solid light-dark(#648dbb, var(--app-link));background:light-dark(#fff, var(--app-surface))}.source-side .trace-path{border-left-color:light-dark(#2b9270, var(--app-accent))}.destination-side .trace-path{border-left-color:light-dark(#4e7fbd, var(--app-link))}.trace-path>div{display:flex;justify-content:space-between;gap:8px}.trace-path small{color:light-dark(#7b8798, var(--app-muted));overflow-wrap:anywhere}.trace-path strong{display:block;margin-top:8px;color:light-dark(#254c78, var(--app-link))}.trace-path p{margin:5px 0 0;color:light-dark(#7b8798, var(--app-muted));font-size:12px}.trace-path.direct{background:light-dark(#f5f9fe, var(--app-surface))}.trace-current{align-self:center;text-align:center;padding:24px 14px;border:1px solid light-dark(#cbd9e8, var(--app-border));background:light-dark(#fff, var(--app-surface))}.trace-current span,.trace-current b,.trace-current small,.trace-current strong{display:block}.trace-current span{font-size:12px;color:light-dark(#718096, var(--app-muted))}.trace-current b{margin-top:10px;color:light-dark(#213b5d, var(--app-link))}.trace-current small{margin-top:5px;color:light-dark(#7c899a, var(--app-muted));overflow-wrap:anywhere}.trace-current strong{font-size:20px;margin-top:16px}.trace-current p{margin:11px 0 0;color:light-dark(#718096, var(--app-muted));font-size:12px;line-height:1.5}.income-text{color:light-dark(#168561, var(--app-accent))}.expense-text{color:light-dark(#c8504c, var(--app-negative))}@media(max-width:1250px){.trace-layout{grid-template-columns:1fr}.trace-current{order:-1}.trace-toolbar{align-items:flex-start;flex-direction:column}}
</style>
<style scoped>
.graph-page{min-width:0!important}
.relation-dialog-summary{display:flex;align-items:center;justify-content:space-between;gap:16px}
.relation-dialog-summary>span{min-width:0;line-height:1.55}
.relation-dialog-summary>.el-button{flex:none}
@media(max-width:760px){.relation-dialog-summary{align-items:flex-start;flex-direction:column}}
</style>
