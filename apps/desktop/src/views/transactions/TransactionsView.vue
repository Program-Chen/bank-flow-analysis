<template>
  <div class="section transactions-page">
    <div class="header">
      <div>
        <h2>{{ pageTitle('/transactions') }}</h2>
      </div>
      <el-button :icon="RefreshCw" :disabled="!projectId || !accountNumber" @click="loadTransactions">刷新</el-button>
    </div>

    <el-form class="toolbar" label-width="90px" @submit.prevent>
      <div class="primary-filters">
      <el-form-item label="项目">
        <el-select v-model="projectId" placeholder="请选择项目" filterable @change="loadAccounts">
          <el-option v-for="project in projects" :key="project.id" :label="`${project.project_name}（${project.project_code}）`" :value="project.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="账户所有人">
        <el-select v-model="ownerKey" placeholder="先选择人员" filterable @change="handleOwnerChange">
          <el-option-group v-for="group in ownerOptionGroups" :key="group.label" :label="group.label">
            <el-option v-for="owner in group.options" :key="owner.key" :label="`${owner.name}（${owner.accountCount}个账户）`" :value="owner.key" />
          </el-option-group>
        </el-select>
      </el-form-item>
      <el-form-item label="银行账户">
        <el-select v-model="accountNumber" placeholder="请选择银行账户" filterable @change="handleAccountChange">
          <el-option v-for="account in ownerAccounts" :key="account.account_number" :label="`${account.bank_name || '银行未识别'} · ${account.account_number} · ${account.account_type_label || '类型待确认'}（${account.transaction_count}笔）`" :value="account.account_number" />
        </el-select>
      </el-form-item>
      <el-form-item label="搜索">
        <el-input v-model="keyword" clearable placeholder="账号、交易对手、摘要或开户行" @keyup.enter="resetAndLoad" />
      </el-form-item>
      <el-form-item class="primary-actions">
        <el-button type="primary" :icon="Search" @click="resetAndLoad">查询</el-button>
        <el-button :icon="ListFilter" :aria-expanded="advancedVisible" :class="{ 'is-filtering': advancedFilterCount > 0 }" @click="advancedVisible = !advancedVisible">
          高级筛选<span v-if="advancedFilterCount" class="filter-count">{{ advancedFilterCount }}</span>
        </el-button>
      </el-form-item>
      </div>
      <el-collapse-transition>
      <div v-show="advancedVisible" class="advanced-filters">
      <el-form-item label="日期">
        <DateRangeField v-model="dateRange" />
      </el-form-item>
      <el-form-item label="方向">
        <el-select v-model="direction" clearable placeholder="全部方向" class="small-select">
          <el-option label="收入" value="income" />
          <el-option label="支出" value="expense" />
        </el-select>
      </el-form-item>
      <el-form-item label="金额">
        <div class="amount-range"><el-input v-model="minAmount" clearable placeholder="最低" /><span>至</span><el-input v-model="maxAmount" clearable placeholder="最高" /></div>
      </el-form-item>
      <el-form-item label="状态">
        <el-select v-model="verificationStatus" clearable placeholder="全部状态" class="small-select">
          <el-option v-for="status in ['auto_pass', 'reviewed', 'needs_review']" :key="status" :label="transactionStatusLabel(status)" :value="status" />
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-button :disabled="!hasActiveFilters" @click="clearAllFilters">清除全部条件</el-button>
      </el-form-item>
      </div>
      </el-collapse-transition>
    </el-form>

    <div class="file-summary" v-if="selectedAccount">
      当前账户：{{ selectedAccount.account_name || '未识别户名' }} · {{ selectedAccount.account_number }}<span v-if="selectedAccount.bank_name"> · {{ selectedAccount.bank_name }}</span> · {{ selectedAccount.account_type_label || '账户类型待确认' }}，覆盖 {{ selectedAccount.start_date || '-' }} 至 {{ selectedAccount.end_date || '-' }}，共 {{ total }} 笔
      <el-button link :type="selectedAccount.ownership_status === 'verified' ? 'success' : selectedAccount.ownership_status === 'rejected' ? 'danger' : 'warning'" @click="openOwnership">{{ ownershipLabel(selectedAccount.ownership_status) }}</el-button>
    </div>
    <div class="stats-grid">
      <div class="stat"><span>筛选交易次数</span><strong>{{ filteredSummary.count }}</strong></div>
      <div class="stat income"><span>收入合计</span><strong>{{ formatAmount(filteredSummary.income) }}</strong></div>
      <div class="stat expense"><span>支出合计</span><strong>{{ formatAmount(filteredSummary.expense) }}</strong></div>
      <div class="stat"><span>净流入</span><strong>{{ formatAmount(filteredSummary.net) }}</strong></div>
    </div>

    <div v-if="columnFilterCount" class="active-column-filter-bar">
      <span>当前有 {{ columnFilterCount }} 列筛选正在生效，候选清单会随其他条件联动更新。</span>
      <el-button link type="primary" @click="clearColumnFilters">只清除列筛选</el-button>
    </div>
    <el-segmented v-if="compact" v-model="compactView" :options="compactViews" aria-label="流水显示方式" class="transaction-view-switch" />
    <div v-if="compact && compactView === 'list'" v-loading="loading" class="transaction-list">
      <el-empty v-if="!renderedTransactions.length" :description="transactionEmptyText" :image-size="56" />
      <ul v-else aria-label="交易列表">
        <li v-for="row in renderedTransactions" :key="row.transaction_id">
          <button type="button" class="transaction-card" @click="openTransactionDetail(row)">
            <strong>{{ row.counterparty_name || '交易对手未识别' }}</strong>
            <span class="transaction-date">{{ row.transaction_date || '日期待确认' }} {{ row.transaction_time }}</span>
            <span v-if="row.transaction_summary" class="transaction-description">{{ row.transaction_summary }}</span>
            <span v-if="Number(row.income_amount) > 0" class="transaction-income">收入 {{ formatAmount(row.income_amount) }}</span>
            <span v-if="Number(row.expense_amount) > 0" class="transaction-expense">支出 {{ formatAmount(row.expense_amount) }}</span>
            <span class="transaction-status">{{ transactionStatusLabel(row.verification_status) }}</span>
          </button>
        </li>
      </ul>
      <el-button v-if="renderedTransactions.length < filteredTransactions.length" class="transaction-more" @click="renderLimit += 100">显示更多流水</el-button>
    </div>
    <el-table v-else :data="renderedTransactions" stripe :max-height="compact ? 'min(56dvh, 460px)' : transactionTableHeight" v-loading="loading" :empty-text="transactionEmptyText" :row-class-name="transactionRowClass" @scroll="handleTableScroll" @row-click="openTransactionDetail">
      <el-table-column prop="transaction_date" width="130"><template #header><TableColumnFilter mode="select" label="交易日期" :load-options="() => columnOptions('transaction_date')" v-model="columnFilters.transaction_date" /></template></el-table-column>
      <el-table-column prop="transaction_time" width="115"><template #header><TableColumnFilter mode="select" label="交易时间" :load-options="() => columnOptions('transaction_time')" v-model="columnFilters.transaction_time" /></template></el-table-column>
      <el-table-column prop="account_name" min-width="180"><template #header><TableColumnFilter mode="select" label="本方户名" :load-options="() => columnOptions('account_name')" v-model="columnFilters.account_name" /></template></el-table-column>
      <el-table-column prop="account_number" min-width="184" show-overflow-tooltip><template #header><TableColumnFilter mode="select" label="本方账号" :load-options="() => columnOptions('account_number')" v-model="columnFilters.account_number" /></template></el-table-column>
      <el-table-column prop="income_amount" align="right" width="130" sortable :sort-method="sortNumber('income_amount')"><template #header><TableColumnFilter label="收入" mode="number" :load-options="() => numericColumnOptions('income_amount')" v-model="columnFilters.income_amount" /></template><template #default="{ row }">{{ row.income_amount == null ? "—" : formatAmount(row.income_amount) }}</template></el-table-column>
      <el-table-column prop="expense_amount" align="right" width="130" sortable :sort-method="sortNumber('expense_amount')"><template #header><TableColumnFilter label="支出" mode="number" :load-options="() => numericColumnOptions('expense_amount')" v-model="columnFilters.expense_amount" /></template><template #default="{ row }">{{ row.expense_amount == null ? "—" : formatAmount(row.expense_amount) }}</template></el-table-column>
      <el-table-column prop="balance" align="right" width="140" sortable :sort-method="sortNumber('balance')"><template #header><TableColumnFilter label="余额" mode="number" :load-options="() => numericColumnOptions('balance')" v-model="columnFilters.balance" /></template><template #default="{ row }">{{ row.balance == null ? "—" : formatAmount(row.balance) }}</template></el-table-column>
      <el-table-column prop="counterparty_name" min-width="160"><template #header><TableColumnFilter mode="select" label="交易对手" :load-options="() => columnOptions('counterparty_name')" v-model="columnFilters.counterparty_name" /></template><template #default="{ row }"><el-link v-if="row.counterparty_name" type="primary" :underline="false" @click.stop="openEntityBuilder(row)">{{ row.counterparty_name }}</el-link><span v-else>-</span></template></el-table-column>
      <el-table-column prop="counterparty_account" min-width="180"><template #header><TableColumnFilter mode="select" label="交易对手账号" :load-options="() => columnOptions('counterparty_account')" v-model="columnFilters.counterparty_account" /></template></el-table-column>
      <el-table-column prop="counterparty_bank" min-width="220"><template #header><TableColumnFilter mode="select" label="对方开户行" :load-options="() => columnOptions('counterparty_bank')" v-model="columnFilters.counterparty_bank" /></template></el-table-column>
      <el-table-column prop="direct_source_type" min-width="190"><template #header><TableColumnFilter mode="select" label="资金来源" :load-options="() => columnOptions('direct_source_type')" v-model="columnFilters.direct_source_type" /></template><template #default="{ row }"><el-button v-if="Number(row.income_amount || 0) > 0" link type="primary" class="source-cell" @click.stop="openSourceDialog(row)"><span>{{ row.direct_source_type || '来源待识别' }}</span><small>{{ row.direct_source_subtype || '' }}</small></el-button><span v-else>-</span></template></el-table-column>
      <el-table-column prop="fund_nature" min-width="150"><template #header><TableColumnFilter mode="select" label="资金性质" :load-options="() => columnOptions('fund_nature')" v-model="columnFilters.fund_nature" /></template></el-table-column>
      <el-table-column prop="source_trace_status" width="130"><template #header><TableColumnFilter mode="select" label="来源穿透" :load-options="() => columnOptions('source_trace_status')" v-model="columnFilters.source_trace_status" /></template></el-table-column>
      <el-table-column prop="source_confidence" width="105" label="来源可信度"><template #default="{ row }">{{ Number(row.income_amount || 0) > 0 && row.source_confidence != null ? `${Math.round(row.source_confidence * 100)}%` : '-' }}</template></el-table-column>
      <el-table-column prop="direct_destination_type" min-width="190"><template #header><TableColumnFilter mode="select" label="资金去向" :load-options="() => columnOptions('direct_destination_type')" v-model="columnFilters.direct_destination_type" /></template><template #default="{ row }"><div v-if="Number(row.expense_amount || 0) > 0" class="destination-cell"><span>{{ row.direct_destination_type || '去向待识别' }}</span><small>{{ row.direct_destination_subtype || '' }}</small></div><span v-else>-</span></template></el-table-column>
      <el-table-column prop="fund_use_nature" min-width="160"><template #header><TableColumnFilter mode="select" label="资金用途" :load-options="() => columnOptions('fund_use_nature')" v-model="columnFilters.fund_use_nature" /></template></el-table-column>
      <el-table-column prop="destination_trace_status" width="130"><template #header><TableColumnFilter mode="select" label="去向穿透" :load-options="() => columnOptions('destination_trace_status')" v-model="columnFilters.destination_trace_status" /></template></el-table-column>
      <el-table-column prop="risk_level" min-width="170"><template #header><TableColumnFilter mode="select" label="风险标记" :load-options="() => columnOptions('risk_level')" v-model="columnFilters.risk_level" /></template><template #default="{ row }"><el-tooltip v-if="row.risk_count" :content="row.risk_rules.join('、')" placement="top"><el-tag :type="riskTagType(row.risk_level)" effect="light">{{ riskLevelLabel(row.risk_level) }} · {{ row.risk_count }}条规则</el-tag></el-tooltip><span v-else>-</span></template></el-table-column>
      <el-table-column prop="transaction_summary" min-width="180" show-overflow-tooltip><template #header><TableColumnFilter mode="select" label="摘要" :load-options="() => columnOptions('transaction_summary')" v-model="columnFilters.transaction_summary" /></template></el-table-column>
      <el-table-column prop="verification_status" width="140"><template #header><TableColumnFilter mode="select" label="状态" :load-options="() => columnOptions('verification_status')" v-model="columnFilters.verification_status" /></template><template #default="{ row }">{{ transactionStatusLabel(row.verification_status) }}</template></el-table-column>
    </el-table>

    <div class="table-footer">
      <span v-if="isHydrating" class="loading-more">正在后台补齐当前账户流水：{{ transactions.length }} / {{ total }} 笔</span>
      <span v-else>账户流水已加载 {{ transactions.length }} / {{ total }} 笔 · 筛选后 {{ filteredTransactions.length }} 笔</span>
      <span v-if="renderedTransactions.length < filteredTransactions.length"> · 当前显示 {{ renderedTransactions.length }} 笔</span>
    </div>

    <el-dialog v-model="sourceDialogVisible" title="资金来源识别与人工备注" width="560px">
      <div v-if="sourceTarget" class="source-detail"><p><strong>系统识别：</strong>{{ sourceTarget.direct_source_type }} / {{ sourceTarget.direct_source_subtype }}</p><p><strong>资金性质：</strong>{{ sourceTarget.fund_nature }}</p><p><strong>最终来源：</strong>{{ sourceTarget.final_source }}</p><p><strong>穿透状态：</strong>{{ sourceTarget.source_trace_status }}</p><p><strong>识别依据：</strong>{{ sourceTarget.source_basis }}</p></div>
      <el-form label-width="92px"><el-form-item label="人工来源"><el-select v-model="manualSourceType" filterable allow-create default-first-option placeholder="选择或输入确认后的资金来源"><el-option v-for="item in sourceTypeOptions" :key="item" :label="item" :value="item" /></el-select></el-form-item><el-form-item label="来源备注"><el-input v-model="manualSourceNote" type="textarea" :rows="3" placeholder="填写合同、关系、上游流水或其他核实依据" /></el-form-item></el-form>
      <template #footer><el-button @click="sourceDialogVisible=false">取消</el-button><el-button type="primary" :loading="savingSource" @click="saveFundSource">确认来源</el-button></template>
    </el-dialog>

    <el-dialog v-model="entityDialogVisible" title="交易对手信息建档" width="min(980px, 94vw)" class="entity-intake-dialog" destroy-on-close>
      <div class="intake-evidence">
        <div class="intake-evidence-head"><div><strong>当前流水提供的资料</strong><span>这些内容会作为信息来源保留</span></div><el-tag type="info" effect="plain">银行流水</el-tag></div>
        <dl v-if="entityTarget">
          <div><dt>交易对手</dt><dd>{{ entityTarget.counterparty_name || '未识别' }}</dd></div>
          <div><dt>对方账号</dt><dd>{{ entityTarget.counterparty_account || '未提供' }}</dd></div>
          <div><dt>开户行</dt><dd>{{ entityTarget.counterparty_bank || '未提供' }}</dd></div>
          <div><dt>原始定位</dt><dd>{{ entityTarget.transaction_date || '-' }} · 第 {{ entityTarget.source_row || '-' }} 行</dd></div>
        </dl>
      </div>

      <div class="subject-kind-row">
        <div><strong>这是谁的信息</strong><span>先确认主体类型，可避免把政府单位或公司误识别成人员</span></div>
        <el-segmented v-model="entitySubjectType" :options="entitySubjectOptions" @change="applyEntitySubjectType" />
      </div>

      <label class="intake-label">信息原文</label>
      <el-input v-model="entityDraft" type="textarea" :rows="4" maxlength="2000" show-word-limit placeholder="可继续补充身份、单位、职务、账户用途及与案件的关系" />
      <div class="dialog-actions"><span>解析结果不会直接成为已核实事实，确认后可在“人员信息”中继续完善。</span><el-button type="primary" :loading="entityParsing" :disabled="!entityDraft.trim()" @click="parseCounterparty">提取并核对</el-button></div>

      <div v-if="entityResult" class="entity-result">
        <div class="entity-result-head">
          <div><strong>待入库内容</strong><span>可直接修改；不应入库的项目选择“排除”或点击移除</span></div>
          <div class="entity-counts"><span>人员 {{ entityResult.people.length }}</span><span>单位 {{ entityResult.companies.length }}</span><span>账户 {{ entityResult.accounts.length }}</span><span>关系 {{ entityResult.relations.length + entityResult.clues.length }}</span></div>
        </div>
        <el-alert v-if="entityResult.candidates.length" type="warning" :closable="false" show-icon>
          <template #title>发现 {{ entityResult.candidates.length }} 个可能已存在的主体，入库时不会重复新建同名对象</template>
          <div class="candidate-lines"><span v-for="(candidate,index) in entityResult.candidates" :key="index">{{ candidate.source_name }}：{{ candidate.reason }}（{{ Math.round(Number(candidate.score || 0) * 100) }}%）</span></div>
        </el-alert>
        <el-tabs v-model="entityActiveTab" class="entity-tabs">
          <el-tab-pane label="人员" name="people">
            <div v-for="(item,index) in entityResult.people" :key="index" class="intake-record">
              <div class="record-title"><strong>人员 {{ index + 1 }}</strong><el-button link type="danger" @click="removeEntityItem('people',index)">移除</el-button></div>
              <div class="record-grid">
                <label><span>姓名</span><el-input v-model="item.name" /></label>
                <label><span>案件角色</span><el-input v-model="item.case_role" placeholder="关联人员、经办人等" /></label>
                <label><span>工作单位</span><el-input v-model="item.work_unit" /></label>
                <label><span>资金角色</span><el-input v-model="item.fund_role" placeholder="收款人、代收人等" /></label>
                <label><span>信息属性</span><el-select v-model="item.attribute"><el-option v-for="option in informationAttributeOptions" :key="option.value" :label="option.label" :value="option.value" /></el-select></label>
                <label><span>核实状态</span><el-select v-model="item.verification_status"><el-option v-for="option in entityStatusOptions" :key="option.value" :label="option.label" :value="option.value" /></el-select></label>
              </div>
            </div>
            <el-empty v-if="!entityResult.people.length" description="未提取到人员信息" :image-size="55" />
          </el-tab-pane>
          <el-tab-pane label="单位组织" name="companies">
            <div v-for="(item,index) in entityResult.companies" :key="index" class="intake-record">
              <div class="record-title"><strong>单位组织 {{ index + 1 }}</strong><el-button link type="danger" @click="removeEntityItem('companies',index)">移除</el-button></div>
              <div class="record-grid">
                <label class="span-2"><span>单位全称</span><el-input v-model="item.name" /></label>
                <label><span>单位类型</span><el-select v-model="item.organization_type"><el-option v-for="option in organizationTypeOptions" :key="option.value" :label="option.label" :value="option.value" /></el-select></label>
                <label><span>主管部门</span><el-input v-model="item.supervising_department" /></label>
                <label><span>案件角色</span><el-input v-model="item.case_role" placeholder="资金拨付单位、交易对手等" /></label>
                <label><span>核实状态</span><el-select v-model="item.verification_status"><el-option v-for="option in entityStatusOptions" :key="option.value" :label="option.label" :value="option.value" /></el-select></label>
              </div>
            </div>
            <el-empty v-if="!entityResult.companies.length" description="未提取到单位组织信息" :image-size="55" />
          </el-tab-pane>
          <el-tab-pane label="账户" name="accounts">
            <div v-for="(item,index) in entityResult.accounts" :key="index" class="intake-record">
              <div class="record-title"><strong>银行账户 {{ index + 1 }}</strong><el-button link type="danger" @click="removeEntityItem('accounts',index)">移除</el-button></div>
              <div class="record-grid">
                <label><span>开户名称</span><el-input v-model="item.account_name" /></label>
                <label><span>银行账号</span><el-input v-model="item.account_number" /></label>
                <label><span>开户银行</span><el-input v-model="item.bank_name" /></label>
                <label><span>账户类型</span><el-input v-model="item.account_type" /></label>
                <label><span>拟关联主体</span><el-input v-model="item.owner_name" /></label>
                <label><span>归属状态</span><el-select v-model="item.verification_status"><el-option v-for="option in entityStatusOptions" :key="option.value" :label="option.label" :value="option.value" /></el-select></label>
              </div>
            </div>
            <el-empty v-if="!entityResult.accounts.length" description="未提取到银行账户" :image-size="55" />
          </el-tab-pane>
          <el-tab-pane label="关系与线索" name="relations">
            <div v-for="(item,index) in entityResult.relations" :key="`relation-${index}`" class="intake-record">
              <div class="record-title"><strong>主体关系 {{ index + 1 }}</strong><el-button link type="danger" @click="removeEntityItem('relations',index)">移除</el-button></div>
              <div class="record-grid"><label><span>主体</span><el-input v-model="item.subject" /></label><label><span>关系</span><el-input v-model="item.relation_type" /></label><label><span>对象</span><el-input v-model="item.target" /></label><label><span>开始日期</span><el-date-picker v-model="item.valid_from" type="date" value-format="YYYY-MM-DD" clearable /></label><label><span>结束日期</span><el-date-picker v-model="item.valid_to" type="date" value-format="YYYY-MM-DD" clearable /></label><label><span>核实状态</span><el-select v-model="item.verification_status"><el-option v-for="option in entityStatusOptions" :key="option.value" :label="option.label" :value="option.value" /></el-select></label></div>
            </div>
            <div v-for="(item,index) in entityResult.clues" :key="`clue-${index}`" class="intake-record clue-record"><div class="record-title"><strong>待核实线索 {{ index + 1 }}</strong><el-button link type="danger" @click="removeEntityItem('clues',index)">移除</el-button></div><el-input v-model="item.description" type="textarea" :rows="2" /></div>
            <el-empty v-if="!entityResult.relations.length && !entityResult.clues.length" description="未提取到关系或线索" :image-size="55" />
          </el-tab-pane>
        </el-tabs>
      </div>
      <template #footer><el-button @click="entityDialogVisible = false">取消</el-button><el-button type="success" :disabled="!entityBatchId || !entityEntryCount" :loading="entityConfirming" @click="confirmCounterparty">确认并写入人员信息</el-button></template>
    </el-dialog>

    <TransactionEvidenceDrawer v-model="transactionDetailVisible" :project-id="projectId" :transaction="selectedTransaction" />
    <AccountOwnershipDialog v-model="ownershipVisible" :project-id="projectId" :account="selectedAccount" @updated="ownershipUpdated" />
  </div>
</template>

<script setup lang="ts">
import { ListFilter, RefreshCw, Search } from '@lucide/vue'
import { pageTitle } from '../../utils/navigation'
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRoute } from 'vue-router'
import { browseTransactions, confirmEntities, fetchProjects, fetchTransactionAccounts, parseEntityText, updateFundSource } from '../../api/projects'
import type { Project, TransactionAccount, TransactionPreview } from '../../types/project'
import AccountOwnershipDialog from '../../components/AccountOwnershipDialog.vue'
import DateRangeField from '../../components/DateRangeField.vue'
import TableColumnFilter from '../../components/TableColumnFilter.vue'
import TransactionEvidenceDrawer from '../../components/TransactionEvidenceDrawer.vue'
import { accountOwnerKey, accountsForOwner, buildAccountOwnerOptions, groupAccountOwnerOptions } from '../../utils/accountScope'
import { apiErrorText, formatAmount } from '../../utils/display'
import { useCompactViewport } from '../../utils/useCompactViewport'
import { transactionStatusLabel } from '../../utils/labels'
import { rememberProjectId, resolveProjectId } from '../../utils/projectSelection'
import { buildTableFilterOptions, filterTableRows, hasTableFilterValue } from '../../utils/tableFilters'

const projects = ref<Project[]>([])
const route = useRoute()
const accounts = ref<TransactionAccount[]>([])
const projectId = ref('')
const ownerKey = ref('')
const accountNumber = ref('')
const keyword = ref('')
const dateRange = ref<string[]>([])
const direction = ref('')
const minAmount = ref('')
const maxAmount = ref('')
const verificationStatus = ref('')
const advancedVisible = ref(false)
const transactions = ref<TransactionPreview[]>([])
const currentPage = ref(1)
const pageSize = ref(2000)
const total = ref(0)
const loading = ref(false)
const isHydrating = ref(false)
let loadRequestId = 0
const renderLimit = ref(100)
const compact = useCompactViewport()
const compactView = ref<'list' | 'table'>('list')
const compactViews = [{ label: '列表', value: 'list' }, { label: '完整表格', value: 'table' }]
const summary = ref({ income: '0', expense: '0', net: '0', count: 0 })
const entityDialogVisible = ref(false)
const entityDraft = ref('')
const entityResult = ref<any | null>(null)
const entityBatchId = ref('')
const entityParsing = ref(false)
const entityConfirming = ref(false)
const entityTarget = ref<TransactionPreview | null>(null)
const entitySubjectType = ref<'person' | 'company' | 'unknown'>('unknown')
const entityActiveTab = ref('people')
const entitySubjectOptions = [{ label: '人员', value: 'person' }, { label: '单位组织', value: 'company' }, { label: '暂不判断', value: 'unknown' }]
const entityStatusOptions = [{ label: '待核实', value: 'pending' }, { label: '已核实', value: 'verified' }, { label: '排除', value: 'rejected' }]
const informationAttributeOptions = [{ label: '客观资料', value: 'fact' }, { label: '办案判断', value: 'judgment' }, { label: '系统推断', value: 'inference' }]
const organizationTypeOptions = [{ label: '企业', value: 'company' }, { label: '政府及财政单位', value: 'government' }, { label: '村集体或基层组织', value: 'collective' }, { label: '事业单位', value: 'institution' }, { label: '社会组织', value: 'social_organization' }, { label: '其他组织', value: 'other' }]
const organizationSuffixes = ['有限责任公司','股份有限公司','有限公司','股份经济合作社','合作社','人民政府','村民委员会','居民委员会','委员会','财政局','财政所','管理局','事业单位','银行','支行','分行','信用社','联社','农商行','中心','医院','学校','研究院','协会','学会','基金会','社区','村','公司','集团','事务所','商店','厂']
const entityEntryCount = computed(() => entityResult.value ? ['people','companies','accounts','relations','clues'].reduce((sum,key) => sum + (entityResult.value[key] || []).filter((item:any) => item.verification_status !== 'rejected').length, 0) : 0)
const columnFilters = ref<Record<string, any>>({ transaction_date: '', transaction_time: '', account_name: '', account_number: '', income_amount: {}, expense_amount: {}, balance: {}, counterparty_name: '', counterparty_account: '', counterparty_bank: '', direct_source_type: '', fund_nature: '', source_trace_status: '', direct_destination_type: '', fund_use_nature: '', destination_trace_status: '', risk_level: '', transaction_summary: '', verification_status: '' })
const hasActiveFilters=computed(()=>!!keyword.value||dateRange.value.length>0||!!direction.value||!!minAmount.value||!!maxAmount.value||!!verificationStatus.value||Object.values(columnFilters.value).some(hasTableFilterValue))
const advancedFilterCount=computed(()=>[dateRange.value.length>0,direction.value,minAmount.value,maxAmount.value,verificationStatus.value].filter(Boolean).length)
const transactionTableHeight=computed(()=>advancedVisible.value?'max(220px, calc(100dvh - 472px))':'max(220px, calc(100dvh - 394px))')
const sourceDialogVisible = ref(false); const sourceTarget = ref<TransactionPreview | null>(null); const manualSourceType = ref(''); const manualSourceNote = ref(''); const savingSource = ref(false)
const transactionDetailVisible = ref(false); const selectedTransaction = ref<TransactionPreview | null>(null)
const sourceTypeOptions = ['现金存入','本人账户转入','微信提现/结算','支付宝提现/结算','工资收入','劳务收入','报销款','经营收入','借款融资','理财赎回','退款返还','保险赔付','政府社保','家庭往来','他人转账','企业或组织转入','来源不明']

function openEntityBuilder(row: TransactionPreview) {
  entityTarget.value = row
  const parts = [`交易对手：${row.counterparty_name || ''}`]
  if (row.counterparty_account) parts.push(`账号：${row.counterparty_account}`)
  if (row.counterparty_bank) parts.push(`开户行：${row.counterparty_bank}`)
  if (row.transaction_summary) parts.push(`摘要：${row.transaction_summary}`)
  entityDraft.value = parts.join('，')
  entityResult.value = null
  entityBatchId.value = ''
  entitySubjectType.value = organizationSuffixes.some(suffix => String(row.counterparty_name || '').endsWith(suffix)) ? 'company' : row.counterparty_name ? 'person' : 'unknown'
  entityActiveTab.value = entitySubjectType.value === 'company' ? 'companies' : 'people'
  entityDialogVisible.value = true
}

function normalizeEntityResult(value:any) {
  const result = value && typeof value === 'object' ? value : {}
  for (const key of ['people','companies','accounts','relations','clues','candidates']) if (!Array.isArray(result[key])) result[key] = []
  return result
}
function inferredOrganizationType(name:string) {
  if (/(人民政府|财政|管理局|委员会|政府)/.test(name)) return 'government'
  if (/(村|社区|合作社)/.test(name)) return 'collective'
  if (/(学校|医院|研究院|事业单位)/.test(name)) return 'institution'
  if (/(协会|学会|基金会|社会团体)/.test(name)) return 'social_organization'
  if (/(公司|集团|事务所|商店|厂|银行|支行|分行|信用社|联社|农商行)/.test(name)) return 'company'
  return 'other'
}
function applyEntitySubjectType() {
  if (!entityResult.value || !entityTarget.value) return
  const name = String(entityTarget.value.counterparty_name || '').trim()
  if (!name || entitySubjectType.value === 'unknown') return
  if (entitySubjectType.value === 'company') {
    entityResult.value.people = entityResult.value.people.filter((item:any) => item.name !== name)
    if (!entityResult.value.companies.some((item:any) => item.name === name)) entityResult.value.companies.unshift({ name, organization_type: inferredOrganizationType(name), attribute: 'fact', confidence: .95, verification_status: 'pending', source_text: `当前流水交易对手：${name}` })
    entityActiveTab.value = 'companies'
  } else {
    entityResult.value.companies = entityResult.value.companies.filter((item:any) => item.name !== name)
    if (!entityResult.value.people.some((item:any) => item.name === name)) entityResult.value.people.unshift({ name, attribute: 'fact', confidence: .9, verification_status: 'pending', source_text: `当前流水交易对手：${name}` })
    entityActiveTab.value = 'people'
  }
  for (const account of entityResult.value.accounts) {
    account.account_name ||= name
    account.owner_name = name
    account.owner_entity_type = entitySubjectType.value
    account.account_type ||= entitySubjectType.value === 'company' ? '对公账户' : '个人账户'
  }
}
function removeEntityItem(group:string,index:number) { entityResult.value?.[group]?.splice(index,1) }
async function parseCounterparty() {
  if (!entityDraft.value.trim()) return
  entityParsing.value = true
  try {
    const data = await parseEntityText(projectId.value, entityDraft.value)
    entityResult.value = normalizeEntityResult(data.result)
    entityBatchId.value = data.batch_id
    applyEntitySubjectType()
    ElMessage.success('信息已提取，请核对后入库')
  } catch (error) { ElMessage.error(apiErrorText(error,'解析失败')) } finally { entityParsing.value = false }
}
async function confirmCounterparty() {
  if (!entityResult.value || !entityBatchId.value) return
  entityConfirming.value = true
  try {
    const result = await confirmEntities(projectId.value, { batch_id: entityBatchId.value, result: entityResult.value })
    ElMessage.success(`已写入人员信息：人员 ${result.inserted.people}、单位 ${result.inserted.companies}、账户 ${result.inserted.accounts}、关系 ${result.inserted.relations}`)
    entityDialogVisible.value = false
  } catch (error) { ElMessage.error(apiErrorText(error,'入库失败')) } finally { entityConfirming.value = false }
}
function transactionRowsForOptions(excludedKey: string) {
  return filterTableRows(transactions.value, columnFilters.value, { excludedKey })
}
const filteredTransactions = computed(() => filterTableRows(transactions.value, columnFilters.value))
const hasColumnFilters = computed(() => Object.values(columnFilters.value).some(hasTableFilterValue))
const columnFilterCount = computed(() => Object.values(columnFilters.value).filter(hasTableFilterValue).length)
const transactionEmptyText = computed(() => !accountNumber.value
  ? '请先选择账户所有人和银行账户'
  : hasActiveFilters.value ? '没有符合当前条件的流水，请调整条件或清除筛选' : '当前账户没有可浏览的流水')
const filteredSummary = computed(() => {
  if (!hasColumnFilters.value) return summary.value
  const income = filteredTransactions.value.reduce((sum, item) => sum + Number(item.income_amount || 0), 0)
  const expense = filteredTransactions.value.reduce((sum, item) => sum + Number(item.expense_amount || 0), 0)
  return { count: filteredTransactions.value.length, income: income.toFixed(2), expense: expense.toFixed(2), net: (income - expense).toFixed(2) }
})
const renderedTransactions = computed(() => filteredTransactions.value.slice(0, renderLimit.value))

function handleTableScroll({ scrollTop }: { scrollTop: number }) {
  // Element Plus 普通表格一次渲染万级行会阻塞主线程，接近底部时分批追加。
  const estimatedBottom = renderLimit.value * 48 - 900
  if (scrollTop >= estimatedBottom && renderLimit.value < filteredTransactions.value.length) {
    renderLimit.value = Math.min(renderLimit.value + 100, filteredTransactions.value.length)
  }
}

function columnOptions(key: keyof TransactionPreview) {
  return buildTableFilterOptions(transactionRowsForOptions(String(key)), String(key), {
    limit: 300,
    label: value => key === 'verification_status' ? transactionStatusLabel(value) : value,
  })
}
function numericColumnOptions(key: keyof TransactionPreview) {
  return buildTableFilterOptions(transactionRowsForOptions(String(key)), String(key), {
    mode: 'number',
    label: value => Number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
  })
}
function sortNumber(key:keyof TransactionPreview){return (a:TransactionPreview,b:TransactionPreview)=>Number(a[key]||0)-Number(b[key]||0)}

const selectedAccount = computed(() => accounts.value.find((account) => account.account_number === accountNumber.value))
const ownerOptions=computed(()=>buildAccountOwnerOptions(accounts.value))
const ownerOptionGroups=computed(()=>groupAccountOwnerOptions(ownerOptions.value))
const ownerAccounts=computed(()=>accountsForOwner(accounts.value,ownerKey.value))
const ownershipVisible=ref(false)
function ownershipLabel(status?:string){return status==='verified'?'归属已确认，可修改':status==='rejected'?'错误归属已排除':status==='unresolved'?'所有人待识别':'归属待核实，点击处理'}
function openOwnership(){if(!selectedAccount.value?.account_id)return ElMessage.warning('该账户尚未建立账户档案');ownershipVisible.value=true}
async function ownershipUpdated(){const current=accountNumber.value;accounts.value=await fetchTransactionAccounts(projectId.value);const account=accounts.value.find(item=>item.account_number===current);ownerKey.value=account?accountOwnerKey(account):ownerOptions.value[0]?.key || '';accountNumber.value=account?.account_number || ownerAccounts.value[0]?.account_number || '';await loadTransactions()}

async function loadProjects() {
  projects.value = await fetchProjects()
  if (projects.value.length) {
    projectId.value = resolveProjectId(projects.value, route.query.project_id)
    await loadAccounts()
  }
}

async function loadAccounts() {
  if (!projectId.value) return
  rememberProjectId(projectId.value)
  accounts.value = await fetchTransactionAccounts(projectId.value)
  ownerKey.value = ownerOptions.value[0]?.key || ''
  accountNumber.value = ownerAccounts.value[0]?.account_number || ''
  currentPage.value = 1
  renderLimit.value = 100
  await loadTransactions()
}

function handleOwnerChange() {
  accountNumber.value = ownerAccounts.value[0]?.account_number || ''
  currentPage.value = 1
  renderLimit.value = 100
  loadTransactions()
}

function handleAccountChange() {
  currentPage.value = 1
  renderLimit.value = 100
  loadTransactions()
}

function resetAndLoad() {
  currentPage.value = 1
  renderLimit.value = 100
  loadTransactions()
}
function clearColumnFilters(){for(const key of Object.keys(columnFilters.value))columnFilters.value[key]=['income_amount','expense_amount','balance'].includes(key)?{}:''}
function clearAllFilters(){keyword.value='';dateRange.value=[];direction.value='';minAmount.value='';maxAmount.value='';verificationStatus.value='';clearColumnFilters();resetAndLoad()}

function transactionRowClass({ row }: { row: TransactionPreview }) { return row.risk_level ? `risk-row risk-row-${row.risk_level}` : '' }
function openTransactionDetail(row: TransactionPreview) { selectedTransaction.value = row; transactionDetailVisible.value = true }
function riskLevelLabel(level?: string) { return ({ critical: '优先核查', high: '重点核查', medium: '需要核查', low: '信息提示' } as Record<string, string>)[level || ''] || '待核查' }
function riskTagType(level?: string) { return level === 'critical' || level === 'high' ? 'danger' : level === 'medium' ? 'warning' : 'info' }


function handleSizeChange() {
  currentPage.value = 1
  loadTransactions()
}

async function loadTransactions() {
  const requestId = ++loadRequestId
  if (!projectId.value || !accountNumber.value) {
    loading.value = false
    isHydrating.value = false
    transactions.value = []
    total.value = 0
    summary.value = { income: '0', expense: '0', net: '0', count: 0 }
    return
  }
  loading.value = true
  isHydrating.value = false
  renderLimit.value = 100
  try {
    const accountAtRequest = accountNumber.value
    const options = {
      start_date: dateRange.value[0], end_date: dateRange.value[1], direction: direction.value || undefined,
      min_amount: minAmount.value ? Number(minAmount.value) : undefined,
      max_amount: maxAmount.value ? Number(maxAmount.value) : undefined,
      verification_status: verificationStatus.value || undefined,
    }
    const result = await browseTransactions(projectId.value, accountAtRequest, 1, pageSize.value, keyword.value, options)
    if (requestId !== loadRequestId) return
    transactions.value = result.items
    total.value = result.total
    summary.value = result.summary || { income: '0', expense: '0', net: '0', count: result.total }
    if (result.items.length < result.total) void hydrateRemainingTransactions(requestId, accountAtRequest, options, result.total)
  } catch (error) {
    if (requestId === loadRequestId) ElMessage.error(apiErrorText(error,'加载流水失败'))
  } finally {
    if (requestId === loadRequestId) loading.value = false
  }
}

async function hydrateRemainingTransactions(requestId:number, account:string, options:Record<string,unknown>, expectedTotal:number) {
  isHydrating.value = true
  const requestedProject = projectId.value
  const requestedKeyword = keyword.value
  const requestedPageSize = pageSize.value
  try {
    const pages = Math.ceil(expectedTotal / requestedPageSize)
    for (let page = 2; page <= pages; page += 1) {
      if (requestId !== loadRequestId) return
      const result = await browseTransactions(requestedProject, account, page, requestedPageSize, requestedKeyword, options)
      if (requestId !== loadRequestId || account !== accountNumber.value) return
      transactions.value.push(...result.items)
    }
  } catch (error) {
    if (requestId === loadRequestId) ElMessage.warning('部分历史流水后台加载失败，可点击刷新继续加载')
  } finally {
    if (requestId === loadRequestId) isHydrating.value = false
  }
}

function openSourceDialog(row: TransactionPreview) { sourceTarget.value = row; manualSourceType.value = row.source_manual_type || row.direct_source_type || ''; manualSourceNote.value = row.source_manual_note || ''; sourceDialogVisible.value = true }
async function saveFundSource() { if (!sourceTarget.value || !manualSourceType.value.trim()) { ElMessage.warning('请选择或填写资金来源'); return }; savingSource.value = true; try { await updateFundSource(projectId.value, sourceTarget.value.transaction_id, { source_type: manualSourceType.value.trim(), note: manualSourceNote.value.trim() || undefined }); ElMessage.success('资金来源已人工确认'); sourceDialogVisible.value = false; await loadTransactions() } catch (error) { ElMessage.error(apiErrorText(error,'保存资金来源失败')) } finally { savingSource.value = false } }

onMounted(loadProjects)
</script>

<style scoped>
.transactions-page > .header { align-items: center; }
.header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 18px; }
.toolbar { margin-bottom: 8px; padding: 12px 14px 2px; border: 1px solid var(--app-border); border-radius: var(--app-radius); background: var(--app-surface); box-shadow: var(--app-shadow); }
.primary-filters, .advanced-filters { display: flex; flex-wrap: wrap; gap: 0 12px; }
.primary-filters { align-items: flex-start; }
.primary-filters :deep(.el-form-item), .advanced-filters :deep(.el-form-item) { flex: 0 0 auto; }
.toolbar :deep(.el-form-item__label) { white-space: nowrap; word-break: keep-all; }
.advanced-filters { margin: 0 -14px; padding: 12px 14px 0; border-top: 1px solid light-dark(#e2e9f1, var(--app-border)); background: light-dark(#fff, var(--app-surface)); }
.primary-actions { margin-left: auto; }
.toolbar .el-select { width: 280px; }
.toolbar .el-input { width: 250px; }
.toolbar .small-select { width: 150px; }
.filter-count { display: inline-flex; align-items: center; justify-content: center; min-width: 18px; height: 18px; margin-left: 5px; padding: 0 5px; border-radius: 9px; background: var(--app-accent); color: var(--app-on-accent); font-size: 11px; }
.is-filtering { border-color: light-dark(#89b4df, var(--app-border)); color: light-dark(#2168ad, var(--app-link)); background: light-dark(#eef6ff, var(--app-surface)); }
.amount-range { display: flex; align-items: center; gap: 6px; }
.amount-range .el-input { width: 105px; }
.file-summary { color: var(--app-muted); margin: 14px 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.active-column-filter-bar{display:flex;align-items:center;justify-content:space-between;gap:16px;margin:0 0 8px;padding:8px 12px;border-left:3px solid light-dark(#4b83c2, var(--app-link));background:light-dark(#f2f7fd, var(--app-surface));color:light-dark(#536b86, var(--app-link));font-size:12px}
.stats-grid { display: grid; grid-template-columns: repeat(4, minmax(150px, 1fr)); gap: 12px; margin: 14px 0; }
.stat { border: 1px solid var(--app-border); border-radius: var(--app-radius); padding: 14px 16px; background: var(--app-surface); box-shadow: var(--app-shadow); }
.stat span { display: block; color: light-dark(#7b8798, var(--app-muted)); font-size: 13px; margin-bottom: 6px; }
.stat strong { color: var(--app-text); font-size: 22px; font-variant-numeric: tabular-nums; }
.stat.income strong { color: light-dark(#16845b, var(--app-positive)); }
.stat.expense strong { color: light-dark(#d05b52, var(--app-negative)); }
.filter-header { width:100%; min-width:0; display:flex; align-items:center; gap:5px; color:light-dark(#34445b, var(--app-text)); font-weight:600; }
.filter-sort-trigger { min-width:0; flex:1; display:flex; align-items:center; gap:5px; padding:3px 0; border:0; background:transparent; color:inherit; font:inherit; font-weight:600; text-align:left; cursor:pointer; }
:deep(svg.sort-icon) { width:13px; height:13px; flex:0 0 13px; color:light-dark(#a2afbf, var(--app-muted)); }
.filter-sort-trigger:hover { color:light-dark(#2468ad, var(--app-link)); }
:deep(.filter-icon-wrap) { display: inline-flex; align-items: center; justify-content: center; width: 22px; height: 22px; flex: 0 0 22px; padding:0; border: 1px solid light-dark(#cbd6e5, var(--app-border)); border-radius: 5px; background: light-dark(#fff, var(--app-surface)); color:light-dark(#75869c, var(--app-muted)); cursor:pointer; }
:deep(svg.filter-icon) { display: block; width: 13px !important; height: 13px !important; min-width: 13px; min-height: 13px; flex: 0 0 13px; color: light-dark(#91a0b5, var(--app-muted)); transition: color .15s ease, transform .15s ease; }
.filter-icon-wrap:hover .filter-icon,.filter-icon-wrap.active .filter-icon { color: light-dark(#1677ff, var(--app-link)); }
.filter-icon-wrap:hover,.filter-icon-wrap.active { border-color: light-dark(#8dbbff, var(--app-border)); background: light-dark(#f2f7ff, var(--app-surface)); }
:deep(.el-table th) { background: light-dark(#f6f8fb, var(--app-surface)); color: light-dark(#34445b, var(--app-text)); }
:deep(.el-table th .cell) { padding: 3px 8px; height: 32px; line-height: 32px; }
:deep(.el-popover) { border-radius: 8px; box-shadow: 0 8px 24px rgb(0 0 0 / 24%); }
.table-footer { color: light-dark(#7b8798, var(--app-muted)); font-size: 13px; padding: 10px 0 4px; }
.loading-more { color:light-dark(#2468ad, var(--app-link)); font-weight:600; }
.dialog-actions { display: flex; align-items:center; justify-content:space-between; gap:16px; padding: 12px 0; }.dialog-actions>span{color:light-dark(#748399, var(--app-muted));font-size:12px;line-height:1.5}
.intake-evidence{margin-bottom:16px;border:1px solid light-dark(#dce6f0, var(--app-border));background:light-dark(#f8fbfe, var(--app-surface))}.intake-evidence-head{display:flex;align-items:center;justify-content:space-between;padding:12px 14px;border-bottom:1px solid light-dark(#e2e9f1, var(--app-border))}.intake-evidence-head strong,.intake-evidence-head span{display:block}.intake-evidence-head strong{color:light-dark(#263f5f, var(--app-link))}.intake-evidence-head span{margin-top:3px;color:light-dark(#7b899b, var(--app-muted));font-size:12px}.intake-evidence dl{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));margin:0}.intake-evidence dl>div{display:grid;grid-template-columns:86px minmax(0,1fr);padding:10px 14px;border-right:1px solid light-dark(#e5ebf2, var(--app-border));border-bottom:1px solid light-dark(#e5ebf2, var(--app-border))}.intake-evidence dl>div:nth-child(2n){border-right:0}.intake-evidence dl>div:nth-last-child(-n+2){border-bottom:0}.intake-evidence dt{color:light-dark(#7b899b, var(--app-muted))}.intake-evidence dd{min-width:0;margin:0;color:light-dark(#2e425e, var(--app-link));overflow-wrap:anywhere}.subject-kind-row{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:14px}.subject-kind-row strong,.subject-kind-row span{display:block}.subject-kind-row strong{color:light-dark(#263f5f, var(--app-link))}.subject-kind-row span{margin-top:4px;color:light-dark(#7b899b, var(--app-muted));font-size:12px}.intake-label{display:block;margin-bottom:7px;color:light-dark(#586a81, var(--app-muted));font-size:13px;font-weight:600}
.entity-result { margin-top:4px;border-top:1px solid light-dark(#dce5ef, var(--app-border));padding-top:14px; }.entity-result-head{display:flex;align-items:flex-start;justify-content:space-between;gap:18px;margin-bottom:12px}.entity-result-head strong,.entity-result-head>div>span{display:block}.entity-result-head strong{color:light-dark(#233d5d, var(--app-link))}.entity-result-head>div>span{margin-top:4px;color:light-dark(#7b899b, var(--app-muted));font-size:12px}.entity-counts{display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end}.entity-counts span{padding:4px 7px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#f7f9fc, var(--app-surface));color:light-dark(#5e7189, var(--app-muted))!important}.candidate-lines{display:grid;gap:4px;margin-top:5px;font-size:12px}.entity-tabs{margin-top:12px}.entity-tabs:deep(.el-tabs__content){max-height:360px;overflow:auto;padding-right:4px}.intake-record{padding:12px 0 15px;border-bottom:1px solid light-dark(#e3eaf2, var(--app-border))}.intake-record:first-child{padding-top:2px}.record-title{display:flex;align-items:center;justify-content:space-between;margin-bottom:9px}.record-title strong{color:light-dark(#2b4666, var(--app-link));font-size:13px}.record-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.record-grid label>span{display:block;margin-bottom:5px;color:light-dark(#77869a, var(--app-muted));font-size:12px}.record-grid .span-2{grid-column:span 2}.record-grid :deep(.el-select),.record-grid :deep(.el-date-editor){width:100%}.clue-record{padding-right:4px}
.source-cell { height:auto; padding:0; text-align:left; }.source-cell span,.source-cell small,.destination-cell span,.destination-cell small { display:block; }.source-cell small,.destination-cell small { color:light-dark(#7b8798, var(--app-muted)); margin-top:3px; }.source-detail { background:light-dark(#f6f9fd, var(--app-surface)); padding:12px 14px; margin-bottom:16px; }.source-detail p { margin:5px 0; line-height:1.5; }
:deep(.el-table .risk-row-low > td.el-table__cell) { background: light-dark(#f2f7ff, var(--app-surface)) !important; }
:deep(.el-table .risk-row-medium > td.el-table__cell) { background: light-dark(#fff8e8, var(--app-warning-soft)) !important; }
:deep(.el-table .risk-row-high > td.el-table__cell) { background: light-dark(#fff0f0, var(--app-danger-soft)) !important; }
:deep(.el-table .risk-row-critical > td.el-table__cell) { background: light-dark(#ffe5e5, var(--app-danger-soft)) !important; }
:deep(.el-table .risk-row-low > td.el-table__cell:first-child) { box-shadow: inset 3px 0 0 light-dark(#7ba7d9, var(--app-link)); }
:deep(.el-table .risk-row-medium > td.el-table__cell:first-child) { box-shadow: inset 3px 0 0 light-dark(#e3a23a, var(--app-warning)); }
:deep(.el-table .risk-row-high > td.el-table__cell:first-child),
:deep(.el-table .risk-row-critical > td.el-table__cell:first-child) { box-shadow: inset 3px 0 0 light-dark(#e05454, var(--app-negative)); }
h2 { margin: 0 0 10px; }
:deep(.el-table__row){cursor:pointer}.detail-heading{display:flex;justify-content:space-between;align-items:center;padding-bottom:14px;border-bottom:1px solid light-dark(#e3eaf3, var(--app-border))}.detail-heading strong{font-size:17px;color:light-dark(#243b5a, var(--app-link))}.detail-income{color:light-dark(#16845b, var(--app-positive));font-weight:700}.detail-expense{color:light-dark(#d05b52, var(--app-negative));font-weight:700}.basis{margin-left:10px;color:light-dark(#748198, var(--app-muted));font-size:13px}h4{margin:22px 0 9px;color:light-dark(#2a405f, var(--app-link))}
.trace-entry{display:flex;align-items:center;justify-content:space-between;gap:18px;margin-top:16px;padding:13px 14px;border:1px solid light-dark(#cfe0f2, var(--app-border));background:light-dark(#f5f9fe, var(--app-surface))}.trace-entry strong,.trace-entry span{display:block}.trace-entry span{margin-top:4px;color:light-dark(#718096, var(--app-muted));font-size:12px}.trace-toolbar{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:13px}.trace-toolbar strong,.trace-toolbar span{display:block}.trace-toolbar>div>span{margin-top:4px;color:light-dark(#718096, var(--app-muted));font-size:13px}.trace-window{display:flex;align-items:center;gap:10px}.trace-window>span{margin:0;color:light-dark(#5f7087, var(--app-muted))}.trace-layout{display:grid;grid-template-columns:minmax(0,1fr) 210px minmax(0,1fr);gap:16px;align-items:start;min-height:330px;margin-top:16px}.trace-side{border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fafcff, var(--app-surface));min-height:330px;padding:14px}.trace-section-title{display:flex;align-items:baseline;justify-content:space-between;padding-bottom:10px;border-bottom:1px solid light-dark(#e4eaf2, var(--app-border))}.trace-section-title span{font-weight:700;color:light-dark(#27405f, var(--app-link))}.trace-section-title small{color:light-dark(#7b8798, var(--app-muted))}.trace-path-card{margin-top:10px;padding:11px 12px;border:1px solid light-dark(#dfe7f1, var(--app-border));border-left:3px solid light-dark(#648dbb, var(--app-link));background:light-dark(#fff, var(--app-surface))}.source-side .trace-path-card{border-left-color:light-dark(#2b9270, var(--app-accent))}.destination-side .trace-path-card{border-left-color:light-dark(#4e7fbd, var(--app-link))}.trace-path-card>div{display:flex;justify-content:space-between;gap:8px}.trace-path-card b{color:light-dark(#263d5a, var(--app-link))}.trace-path-card small{color:light-dark(#7b8798, var(--app-muted));overflow-wrap:anywhere}.trace-path-card strong{display:block;margin-top:8px;color:light-dark(#254c78, var(--app-link))}.trace-path-card p{margin:5px 0 0;color:light-dark(#7b8798, var(--app-muted));font-size:12px}.trace-path-card.direct{background:light-dark(#f5f9fe, var(--app-surface))}.trace-current{align-self:center;text-align:center;padding:24px 14px;border:1px solid light-dark(#cbd9e8, var(--app-border));background:light-dark(#fff, var(--app-surface))}.trace-current span,.trace-current b,.trace-current small,.trace-current strong{display:block}.trace-current span{font-size:12px;color:light-dark(#718096, var(--app-muted))}.trace-current b{margin-top:10px;color:light-dark(#213b5d, var(--app-link))}.trace-current small{margin-top:5px;color:light-dark(#7c899a, var(--app-muted));overflow-wrap:anywhere}.trace-current strong{font-size:20px;margin-top:16px}.trace-current p{margin:11px 0 0;color:light-dark(#718096, var(--app-muted));font-size:12px;line-height:1.5}.trace-summary{display:flex;gap:12px;margin-top:14px}.trace-summary>div{flex:1;padding:11px 13px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#f7f9fc, var(--app-surface))}.trace-summary span,.trace-summary small{display:block;color:light-dark(#718096, var(--app-muted))}.trace-summary strong{display:block;margin:4px 0;color:light-dark(#234b78, var(--app-link));font-size:20px}
@media (max-width: 900px) { .stats-grid { grid-template-columns: repeat(2, 1fr); }.intake-evidence dl,.record-grid{grid-template-columns:1fr}.intake-evidence dl>div{border-right:0}.intake-evidence dl>div:nth-last-child(-n+2){border-bottom:1px solid light-dark(#e5ebf2, var(--app-border))}.intake-evidence dl>div:last-child{border-bottom:0}.record-grid .span-2{grid-column:auto}.subject-kind-row,.entity-result-head{align-items:stretch;flex-direction:column}.entity-counts{justify-content:flex-start} }
.transaction-view-switch { margin-bottom: 10px; }
.transaction-list ul { display: grid; gap: 8px; padding: 0; margin: 0; list-style: none; }
.transaction-card { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 5px 10px; width: 100%; padding: 12px; border: 1px solid light-dark(#dce5e1, var(--app-border)); border-radius: 4px; background: light-dark(#fff, var(--app-surface)); color: inherit; font: inherit; text-align: left; overflow-wrap: anywhere; cursor: pointer; }
.transaction-card strong { grid-column: 1; }
.transaction-date, .transaction-description, .transaction-status { grid-column: 1 / -1; color: light-dark(#586b63, var(--app-muted)); font-size: 13px; }
.transaction-income, .transaction-expense { grid-column: 2; grid-row: 1; text-align: right; font-weight: 650; font-variant-numeric: tabular-nums; }
.transaction-income { color: light-dark(#16724f, var(--app-positive)); }
.transaction-expense { color: light-dark(#a9443e, var(--app-negative)); }
.transaction-income + .transaction-expense { grid-row: 2; }
.transaction-more { width: 100%; min-height: 44px; margin-top: 10px; }
@media (max-width: 800px) {
  .primary-filters, .advanced-filters { display: block; }
  .toolbar :deep(.el-form-item) { width: 100%; }
  .toolbar :deep(.el-form-item__label) { justify-content: flex-start; width: 74px !important; }
  .toolbar .el-select, .toolbar .el-input { width: 100%; min-width: 0; }
  .primary-actions { margin-left: 0; }
  .primary-actions :deep(.el-form-item__content) { margin-left: 0 !important; gap: 8px; }
  .primary-actions .el-button { min-height: 40px; margin-left: 0; }
  .amount-range { min-width: 0; }
  .file-summary { white-space: normal; overflow-wrap: anywhere; }
  .stats-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .stat { padding: 12px 10px; min-width: 0; }
  .stat strong { font-size: 16px; overflow-wrap: anywhere; }
  .active-column-filter-bar, .trace-entry, .trace-toolbar, .trace-summary { flex-wrap: wrap; }
  .trace-layout { grid-template-columns: minmax(0, 1fr); }
}
</style>
