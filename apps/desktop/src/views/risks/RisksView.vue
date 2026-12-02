<template>
  <div class="section">
    <div class="header">
      <div>
        <h2>{{ pageTitle('/risks') }}</h2>
        <p class="muted">线索不等于结论，需结合原始流水和业务材料核查。</p>
      </div>
      <div class="header-actions"><el-button :disabled="!projectId" @click="openAnalysisHistory">分析记录</el-button><el-button :disabled="!projectId" @click="loadRisks">刷新</el-button></div>
    </div>

    <el-form label-width="150px" class="toolbar">
      <el-form-item label="项目">
        <el-select v-model="projectId" placeholder="请选择项目" filterable @change="loadRisks">
          <el-option
            v-for="project in projects"
            :key="project.id"
            :label="`${project.project_name}（${project.project_code}）`"
            :value="project.id"
          />
        </el-select>
      </el-form-item>
    </el-form>

    <section v-if="enhancedUiEnabled" class="analysis-mode-panel">
      <div class="mode-heading">
        <div><h3>分析方式</h3></div>
        <el-segmented v-model="analysisMode" :options="analysisModeOptions" @change="analysisModeChanged" />
      </div>
      <div v-if="analysisMode==='SUBJECT_PROFILE_ENHANCED'" class="enhanced-controls">
        <el-form-item label="主要对象">
          <el-select v-model="mainSubjectId" filterable placeholder="请选择主要对象" @change="subjectChanged"><el-option v-for="item in people" :key="item.person_id" :label="`${item.person_name}（${item.account_count || 0}个账户）`" :value="item.person_id" /></el-select>
        </el-form-item>
        <el-form-item label="资金查找范围">
          <el-select v-model="enhancementOptions.graph_depth"><el-option v-for="depth in [2,3,4,5]" :key="depth" :label="`最多查找 ${depth} 层`" :value="depth" /></el-select>
        </el-form-item>
        <el-form-item label="前后时间范围">
          <el-select v-model="enhancementOptions.trace_window_days"><el-option label="7天" :value="7" /><el-option label="30天" :value="30" /><el-option label="90天" :value="90" /></el-select>
        </el-form-item>
        <div class="enhanced-actions">
          <el-button :disabled="!mainSubjectId" @click="openSubjectProfile">确认身份与职权</el-button>
          <el-button @click="specialFundContextVisible=true">管理专项资金背景</el-button>
          <el-button :loading="previewLoading" :disabled="!mainSubjectId" @click="loadAnalysisPreview">检查分析范围</el-button>
          <el-button type="primary" :loading="running" :disabled="!canRunEnhanced" @click="runRules">运行增强分析</el-button>
        </div>
      </div>
      <div v-if="analysisMode==='SUBJECT_PROFILE_ENHANCED' && analysisPreview" class="preview-strip">
        <div><span>主体信息</span><strong :class="analysisPreview.main_subject_profile_complete?'ok-text':'warning-text'">{{ analysisPreview.main_subject_profile_complete?'可以使用':'需要补充' }}</strong></div>
        <div><span>重点关系人</span><strong>{{ analysisPreview.related_persons_count }} 人</strong></div>
        <div><span>控制账户</span><strong>{{ analysisPreview.controlled_accounts_count }} 个</strong></div>
        <div><span>专项资金背景</span><strong>{{ analysisPreview.special_fund_context_available?'已发现':'暂未发现' }}</strong></div>
        <div><span>可运行重点场景</span><strong>{{ analysisPreview.enhanced_scenarios_count }} 个</strong></div>
        <el-alert v-if="!analysisPreview.main_subject_profile_complete" type="warning" :closable="false" :title="previewProblemText" />
      </div>
      <div v-if="analysisMode==='SUBJECT_PROFILE_ENHANCED' && analysisPreview?.scenario_assessments?.length" class="scenario-assessment-panel">
        <div class="scenario-assessment-heading">
          <strong>本次增强扫描场景</strong>
          <span>系统根据主体身份、有效职权和已导入资金信息判断</span>
        </div>
        <div v-for="item in analysisPreview.scenario_assessments" :key="item.scenario_id" class="scenario-assessment-row">
          <div class="scenario-assessment-main">
            <div>
              <strong>{{ item.name }}</strong>
              <el-tag size="small" :type="scenarioStatusTag(item.status)">{{ scenarioStatusLabel(item.status) }}</el-tag>
            </div>
            <p>{{ item.reason }}</p>
          </div>
          <div class="scenario-assessment-evidence">
            <span v-if="item.matched_authority_tags.length">已匹配职权：{{ item.matched_authority_tags.map(profileFieldLabel).join('、') }}</span>
            <span v-if="item.matched_resource_tags.length">已匹配管理资源：{{ item.matched_resource_tags.map(profileFieldLabel).join('、') }}</span>
            <span v-if="item.matched_fund_types.length">适用资金：{{ item.matched_fund_types.map(fundTypeLabel).join('、') }}</span>
            <span v-if="item.incompatible_fund_types.length" class="warning-text">不适用资金：{{ item.incompatible_fund_types.map(fundTypeLabel).join('、') }}</span>
            <span v-if="!item.matched_fund_types.length && item.accepted_fund_types.length" class="muted">本场景可分析：{{ item.accepted_fund_types.map(fundTypeLabel).join('、') }}</span>
            <span v-if="item.missing_requirements.length" class="warning-text">还缺：{{ item.missing_requirements.map(profileFieldLabel).join('、') }}</span>
            <span v-for="warning in item.warnings" :key="warning" class="muted">{{ warning }}</span>
          </div>
        </div>
      </div>
    </section>

    <el-collapse class="rule-panel"><el-collapse-item title="规则参数" name="rules">
      <el-form :model="params" label-width="180px">
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="快进快出最小入账">
              <el-input-number v-model="params.quick_in_out_min_amount" :min="0" :step="10000" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="整数金额最小值">
              <el-input-number v-model="params.integer_min_amount" :min="0" :step="10000" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="整数金额最少笔数">
              <el-input-number v-model="params.integer_min_count" :min="2" :max="50" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="固定金额最少笔数">
              <el-input-number v-model="params.periodic_min_count" :min="2" :max="50" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="沉寂天数">
              <el-input-number v-model="params.dormant_days" :min="30" :max="3650" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="突然活跃最少笔数">
              <el-input-number v-model="params.sudden_active_min_count" :min="2" :max="50" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="快进快出窗口天数">
              <el-input-number v-model="params.quick_in_out_window_days" :min="1" :max="30" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="快进快出转出比例">
              <el-input-number v-model="params.quick_in_out_out_ratio" :min="0.1" :max="1" :step="0.1" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="分散转入最少笔数">
              <el-input-number v-model="params.scatter_min_in_count" :min="2" :max="50" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="分散转入总额">
              <el-input-number v-model="params.scatter_total_income" :min="0" :step="10000" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="分散转入窗口天数">
              <el-input-number v-model="params.scatter_window_days" :min="1" :max="60" />
            </el-form-item>
          </el-col>
          <el-col :span="8"><el-form-item label="金额偏离日常程度"><el-input-number v-model="params.robust_z_threshold" :min="2" :max="20" :step="0.5" /></el-form-item></el-col>
          <el-col :span="8"><el-form-item label="多人转入/转出人数"><el-input-number v-model="params.fan_counterparty_min_count" :min="3" :max="100" /></el-form-item></el-col>
          <el-col :span="8"><el-form-item label="资金回流窗口天数"><el-input-number v-model="params.return_flow_window_days" :min="1" :max="90" /></el-form-item></el-col>
        </el-row>
      </el-form>
      <el-button v-if="analysisMode==='DEFAULT_ANALYSIS'" type="primary" :loading="running" :disabled="!projectId" @click="runRules">运行默认分析</el-button>
    </el-collapse-item></el-collapse>

    <section class="profile-section">
      <div class="subheader"><div><h3>账户核查优先顺序</h3><p class="muted">综合考虑已触发规则、金额变化、转出速度和账户联系；分数仅用于安排查看顺序。</p></div></div>
      <div class="profile-overview">
        <div><span>参与排序账户</span><strong>{{ profiles.length }}</strong></div>
        <div><span>优先核查</span><strong class="danger-text">{{ priorityProfileCount }}</strong></div>
        <div><span>归属待确认</span><strong class="warning-text">{{ pendingOwnershipCount }}</strong></div>
        <div><span>平均数据质量</span><strong>{{ averageDataQuality }}%</strong></div>
      </div>
      <div class="profile-toolbar"><el-input v-model="profileKeyword" clearable placeholder="搜索账户所有人或账号"/><el-select v-model="profileLevel" clearable placeholder="全部核查等级"><el-option label="优先核查" value="high"/><el-option label="需要核查" value="medium"/><el-option label="辅助观察" value="low"/></el-select><span>当前显示 {{ filteredProfiles.length }} 个账户</span></div>
      <el-table :data="pagedProfiles" stripe max-height="470" empty-text="运行规则后生成账户核查顺序" :row-class-name="profileRowClass">
        <el-table-column label="核查账户" min-width="280" fixed><template #default="{row}"><div class="profile-account"><div><strong>{{ row.owner_name || row.account_name || '所有人待确认' }}</strong><el-tag v-if="row.ownership_status==='verified'" size="small" type="success">归属已核实</el-tag><el-button v-else link type="warning" @click.stop="openOwnership(row)">核实账户归属</el-button></div><span>{{ row.account_number }}</span><small>转入 {{ row.inflow_counterparties||0 }} 个对象 · 转出 {{ row.outflow_counterparties||0 }} 个对象</small></div></template></el-table-column>
        <el-table-column label="核查优先级" width="150" align="center" sortable sort-by="fused_risk_score"><template #default="{row}"><div class="priority-score"><strong>{{ score(row.fused_risk_score) }}</strong><el-tag :type="riskTag(row.risk_level)">{{ profileRiskLabel(row.risk_level) }}</el-tag><small>仅用于排序</small></div></template></el-table-column>
        <el-table-column label="评分构成" min-width="430"><template #default="{row}"><div class="score-grid"><div v-for="item in profileScoreParts(row)" :key="item.label"><span>{{ item.label }}</span><el-progress :percentage="item.value" :stroke-width="7" :show-text="false"/><strong>{{ item.value.toFixed(0) }}</strong></div></div><div class="quality-line">数据质量 {{ score(row.data_quality_score) }} 分；数据不完整时不直接形成高确定性判断。</div></template></el-table-column>
        <el-table-column label="为什么需要核查" min-width="390"><template #default="{row}"><ul class="reason-list"><li v-for="item in row.explanation.slice(0,3)" :key="`${item.dimension}-${item.reason}`"><b>{{ dimensionLabel(item.dimension) }}</b><span>{{ naturalReason(item.reason) }}</span></li></ul><div v-if="!row.explanation?.length" class="muted">暂无可解释依据，请重新运行规则。</div></template></el-table-column>
      </el-table>
      <el-pagination v-if="filteredProfiles.length" v-model:current-page="profilePage" v-model:page-size="profilePageSize" class="result-pagination" :page-sizes="[50,100,200]" :total="filteredProfiles.length" layout="total, sizes, prev, pager, next" />
    </section>

    <div v-if="enhancedUiEnabled" class="result-switch"><div><h3>线索结果</h3><span>合并查看用于减少跨引擎重复；默认规则、专项资金事实和主体增强原始结果仍可分别查看和核查。</span></div><div class="result-switch-actions"><el-segmented v-model="resultView" :options="resultViewOptions"/><el-select v-if="resultView!=='limitations'" v-model="resultStatus" class="result-status-select"><el-option v-for="item in resultStatusOptions" :key="item.value" :label="item.label" :value="item.value"/></el-select></div></div>
    <el-table v-if="resultView==='unified'" :data="pagedUnifiedClues" stripe v-loading="loading || resultLoading" height="566" empty-text="当前状态下没有可合并展示的线索" @row-click="openUnifiedClue">
      <el-table-column label="统一线索" min-width="300" fixed><template #default="{row}"><div class="clue-summary"><div><strong>{{ row.title }}</strong><el-tag size="small" :type="riskTag(row.risk_level)">优先 {{ score(row.priority_score) }}</el-tag></div><span>{{ row.source_count }} 个检测来源 · 不重复叠加分数</span></div></template></el-table-column>
      <el-table-column label="来源" min-width="250"><template #default="{row}"><div class="source-tags"><el-tag v-for="source in row.sources" :key="`${source.source_type}-${source.id}`" size="small" effect="plain">{{ unifiedSourceTypeLabel(source.source_type) }}</el-tag></div></template></el-table-column>
      <el-table-column label="为什么需要核查" min-width="420"><template #default="{row}"><div class="clue-reason"><strong>{{ row.why?.[0] || '多个检测来源指向同一批交易' }}</strong><span>{{ row.why?.slice(1,3).join('；') || '点击查看各来源的原始依据和核查状态。' }}</span></div></template></el-table-column>
      <el-table-column label="涉及范围" width="190"><template #default="{row}"><div class="clue-scope"><strong>{{ row.transaction_count ?? row.transactions.length }} 笔交易</strong><span>{{ row.account_count ?? row.accounts.length }} 个账户</span></div></template></el-table-column>
      <el-table-column label="整体核查状态" width="140" align="center"><template #default="{row}"><el-tag :type="enhancedStatusTag(row.review_status)">{{ enhancedStatusLabel(row.review_status) }}</el-tag></template></el-table-column>
      <el-table-column label="操作" width="120" fixed="right"><template #default><el-button link type="primary">查看全部依据</el-button></template></el-table-column>
    </el-table>
    <el-pagination v-if="resultView==='unified'&&filteredUnifiedClues.length" v-model:current-page="resultPage" v-model:page-size="resultPageSize" class="result-pagination" :page-sizes="[50,100,200]" :total="filteredUnifiedClues.length" layout="total, sizes, prev, pager, next" />
    <div v-if="resultView==='default'" class="risk-toolbar">
      <el-segmented v-model="riskFilter" :options="riskFilterOptions" @change="clearRiskSelection"/>
      <span v-if="!selectedRisks.length" class="muted">低等级规律默认放入辅助观察，不挤占重点核查顺序。</span>
      <div v-else class="risk-batch-actions"><strong>已选 {{ selectedRisks.length }} 条</strong><el-button type="success" :loading="batchReviewing" @click="batchMarkRisks('reviewed')">批量确认</el-button><el-button plain :loading="batchReviewing" @click="batchMarkRisks('excluded')">批量排除</el-button><el-button text @click="clearRiskSelection">取消选择</el-button></div>
    </div>
    <el-table v-if="resultView==='default'" ref="riskTableRef" :data="pagedRisks" stripe v-loading="loading || resultLoading" height="520" empty-text="当前没有符合条件的风险线索" @row-click="openRiskEvidence" @selection-change="selectedRisks = $event">
      <el-table-column type="selection" width="48" />
      <el-table-column label="线索概要" min-width="260" fixed><template #default="{row}"><div class="clue-summary"><div><strong>{{ row.rule_name }}</strong><el-tag size="small" :type="riskTag(row.risk_level)">{{ riskLabel(row.risk_level) }}等级</el-tag></div><span>系统判断把握 {{ Math.round(Number(row.confidence||0)*100) }}%</span></div></template></el-table-column>
      <el-table-column label="涉及范围" min-width="260"><template #default="{row}"><div class="clue-scope"><strong>{{ row.involved_transaction_count ?? row.involved_transactions.length }} 笔交易</strong><span>{{ accountScopeText(row.involved_accounts) }}</span></div></template></el-table-column>
      <el-table-column label="为什么需要核查" min-width="470"><template #default="{row}"><div class="clue-reason"><strong>{{ row.calculation_detail.trigger||'达到规则设定的核查条件' }}</strong><span>{{ detailLine(row)||'请结合原始交易和业务材料核对。' }}</span><small v-if="row.calculation_detail.notice">{{ row.calculation_detail.notice }}</small></div></template></el-table-column>
      <el-table-column label="核查状态" width="120" align="center" sortable sort-by="review_status"><template #default="{row}"><el-tag :type="row.review_status==='reviewed'?'success':row.review_status==='excluded'?'info':'warning'">{{ reviewStatusLabel(row.review_status) }}</el-tag></template></el-table-column>
      <el-table-column prop="created_at" label="生成时间" width="170" sortable><template #default="{row}">{{ formatLocalDateTime(row.created_at) }}</template></el-table-column>
      <el-table-column label="操作" width="210" fixed="right"><template #default="{row}"><template v-if="row.review_status==='pending'"><el-button link type="success" @click.stop="markRisk(row,'reviewed')">确认线索</el-button><el-button link type="info" @click.stop="markRisk(row,'excluded')">排除</el-button></template><el-button v-else link type="primary" @click.stop="markRisk(row,'pending')">重新核查</el-button></template></el-table-column>
    </el-table>
    <el-pagination v-if="resultView==='default'&&filteredRisks.length" v-model:current-page="resultPage" v-model:page-size="resultPageSize" class="result-pagination" :page-sizes="[50,100,200]" :total="filteredRisks.length" layout="total, sizes, prev, pager, next" />
    <el-table v-if="resultView==='enhanced'" :data="pagedEnhancedClues" stripe v-loading="loading || resultLoading" height="566" empty-text="当前状态下没有主体增强线索" @row-click="openEnhancedClue">
      <el-table-column label="增强线索" min-width="280" fixed><template #default="{row}"><div class="clue-summary"><div><strong>{{ row.output_label || row.title }}</strong><el-tag size="small" type="danger">优先 {{ score(row.adjusted_priority_score ?? row.priority_score) }}</el-tag></div><span>{{ subjectName(row.main_subject_id) }} · {{ scenarioLabel(row.scenario_id) }}<template v-if="Number(row.manual_counterevidence_penalty||0)>0"> · 已按人工解释下调 {{ score(row.manual_counterevidence_penalty) }}</template></span></div></template></el-table-column>
      <el-table-column label="为什么排在前面" min-width="400"><template #default="{row}"><div class="clue-reason"><strong>{{ row.enhancement_reasons?.[0] || '主体身份、资金背景和关系路径共同命中' }}</strong><span>{{ row.enhancement_reasons?.slice(1,3).join('；') || '点击查看完整支持依据和正常解释。' }}</span></div></template></el-table-column>
      <el-table-column label="涉及范围" width="180"><template #default="{row}"><div class="clue-scope"><strong>{{ row.transaction_count ?? row.transactions?.length ?? 0 }} 笔交易</strong><span>{{ row.fund_path_count ?? row.fund_paths?.length ?? 0 }} 条资金路径</span></div></template></el-table-column>
      <el-table-column label="分数变化" width="170" align="center"><template #default="{row}"><div class="score-change"><span>原 {{ score(row.existing_base_score) }}</span><strong>+{{ score(row.enhanced_score) }}</strong></div></template></el-table-column>
      <el-table-column label="核查状态" width="120" align="center"><template #default="{row}"><el-tag :type="enhancedStatusTag(row.review_status)">{{ enhancedStatusLabel(row.review_status) }}</el-tag></template></el-table-column>
      <el-table-column label="操作" width="210" fixed="right"><template #default="{row}"><template v-if="row.review_status==='pending'"><el-button link type="success" @click.stop="reviewEnhanced(row,'confirmed')">确认线索</el-button><el-button link @click.stop="reviewEnhanced(row,'explained')">记录解释</el-button><el-button link type="info" @click.stop="reviewEnhanced(row,'excluded')">排除</el-button></template><el-button v-else link type="primary" @click.stop="reviewEnhanced(row,'pending')">重新核查</el-button></template></el-table-column>
    </el-table>
    <el-pagination v-if="resultView==='enhanced'&&filteredEnhancedClues.length" v-model:current-page="resultPage" v-model:page-size="resultPageSize" class="result-pagination" :page-sizes="[50,100,200]" :total="filteredEnhancedClues.length" layout="total, sizes, prev, pager, next" />
    <el-table v-if="resultView==='specialFund'" :data="pagedSpecialFundAnomalies" stripe v-loading="loading || resultLoading" height="566" empty-text="当前状态下没有专项资金异常事实" @row-click="openSpecialFundAnomaly">
      <el-table-column label="专项资金事实" min-width="300" fixed><template #default="{row}"><div class="clue-summary"><div><strong>{{ row.title }}</strong><el-tag size="small" :type="riskTag(row.risk_level)">{{ riskLabel(row.risk_level) }}等级</el-tag></div><span>{{ specialFundTypeLabel(row.anomaly_type) }} · 判断把握 {{ Math.round(Number(row.confidence||0)*100) }}%<template v-if="Number(row.manual_counterevidence_penalty||0)>0"> · 人工解释后优先 {{ score(row.review_priority_score) }}</template></span></div></template></el-table-column>
      <el-table-column label="系统发现了什么" min-width="470"><template #default="{row}"><div class="clue-reason"><strong>{{ row.description }}</strong><span>该结果只用于确定核查范围，不代表已经认定资金用途违法或异常。</span></div></template></el-table-column>
      <el-table-column label="涉及资金" width="160" align="right"><template #default="{row}"><strong class="fund-amount">{{ money(row.total_amount) }} 元</strong></template></el-table-column>
      <el-table-column label="涉及范围" width="180"><template #default="{row}"><div class="clue-scope"><strong>{{ row.involved_transaction_count ?? row.transaction_count ?? row.involved_transactions?.length ?? 0 }} 笔交易</strong><span>{{ row.involved_accounts?.length || 0 }} 个账户</span></div></template></el-table-column>
      <el-table-column label="对应专项项目" min-width="240"><template #default="{row}"><div class="clue-scope"><strong>{{ row.special_fund_program_name || '项目待核对' }}</strong><span v-if="row.special_fund_program_id">匹配把握 {{ Math.round(Number(row.fund_context_confidence||0)*100) }}%</span><span v-else>当前依据不足，未自动关联</span></div></template></el-table-column>
      <el-table-column label="检测来源" min-width="210"><template #default="{row}"><div class="clue-scope"><strong>{{ sourceEngineLabel(row.source_engine) }}</strong><span>规则 {{ row.legacy_rule_id }}</span></div></template></el-table-column>
      <el-table-column label="核查状态" width="120" align="center"><template #default="{row}"><el-tag :type="enhancedStatusTag(row.review_status)">{{ enhancedStatusLabel(row.review_status) }}</el-tag></template></el-table-column>
      <el-table-column prop="created_at" label="生成时间" width="170"><template #default="{row}">{{ formatLocalDateTime(row.created_at) }}</template></el-table-column>
      <el-table-column label="操作" width="210" fixed="right"><template #default="{row}"><template v-if="row.review_status==='pending'"><el-button link type="success" @click.stop="reviewSpecialFund(row,'confirmed')">继续核查</el-button><el-button link @click.stop="reviewSpecialFund(row,'explained')">记录解释</el-button><el-button link type="info" @click.stop="reviewSpecialFund(row,'excluded')">排除</el-button></template><el-button v-else link type="primary" @click.stop="reviewSpecialFund(row,'pending')">重新核查</el-button></template></el-table-column>
    </el-table>
    <el-pagination v-if="resultView==='specialFund'&&filteredSpecialFundAnomalies.length" v-model:current-page="resultPage" v-model:page-size="resultPageSize" class="result-pagination" :page-sizes="[50,100,200]" :total="filteredSpecialFundAnomalies.length" layout="total, sizes, prev, pager, next" />
    <section v-if="resultView==='limitations'" class="analysis-limitations">
      <div v-if="analysisLimitations.length" class="limitation-list">
        <article v-for="item in analysisLimitations" :key="item.key"><div class="limitation-icon">!</div><div><h4>{{ item.title }}</h4><p>{{ item.reason }}</p><span>{{ item.effect }}</span></div><el-button v-if="item.action" @click="handleLimitationAction(item.action)">{{ item.actionLabel }}</el-button></article>
      </div>
      <el-empty v-else description="当前预览没有发现阻止深度分析的资料缺口" />
    </section>
    <AccountOwnershipDialog v-model="ownershipVisible" :project-id="projectId" :account="ownershipTarget" @updated="ownershipUpdated" />
    <SubjectEnhancedProfileDialog v-model="subjectProfileVisible" :project-id="projectId" :person="selectedSubject" :people="people" @saved="subjectProfileSaved" />
    <SpecialFundContextDialog v-model="specialFundContextVisible" :project-id="projectId" :suggestions="analysisPreview?.special_fund_programs||[]" @changed="specialFundContextChanged" />
    <el-drawer v-model="analysisHistoryVisible" size="min(1040px, 92vw)" title="分析记录" class="app-detail-drawer">
      <div class="history-intro"><strong>每次运行使用的方式、主要对象、结果数量和耗时均独立保存</strong><span>记录用于复核当时的分析口径；历史结果不会因为后来修改设置而被覆盖。</span></div>
      <el-table :data="analysisSnapshots" stripe border height="calc(100vh - 190px)" v-loading="analysisHistoryLoading" empty-text="当前项目还没有分析记录">
        <el-table-column prop="created_at" label="开始时间" width="170"><template #default="{row}">{{ formatLocalDateTime(row.created_at) }}</template></el-table-column>
        <el-table-column label="分析方式" min-width="190"><template #default="{row}"><div class="history-mode"><strong>{{ analysisModeLabel(row.analysis_mode) }}</strong><span>{{ row.main_subject_id?subjectName(row.main_subject_id):'未指定主要对象' }}</span></div></template></el-table-column>
        <el-table-column label="结果摘要" min-width="260"><template #default="{row}"><div class="history-result"><span>默认线索 {{ Number(row.result_summary?.risk_count||0) }} 条</span><span>专项资金事实 {{ Number(row.result_summary?.special_fund_anomalies_count||0) }} 条</span><span>主体增强 {{ Number(row.result_summary?.enhanced_clues_count||0) }} 条</span></div></template></el-table-column>
        <el-table-column label="运行耗时" width="150" align="right"><template #default="{row}">
          <el-popover trigger="hover" placement="left" :width="300">
            <template #reference><el-button link type="primary"><strong>{{ durationText(row.durations?.total_duration) }}</strong></el-button></template>
            <div class="history-duration-detail">
              <strong>本次分析各阶段耗时</strong>
              <div><span>默认规则</span><b>{{ durationDetailText(row.durations?.default_analysis_duration) }}</b></div>
              <div><span>专项资金检测</span><b>{{ durationDetailText(row.durations?.special_fund_duration) }}</b></div>
              <div><span>主体增强</span><b>{{ durationDetailText(row.durations?.profile_enhancement_duration) }}</b></div>
              <div><span>多层资金查找</span><b>{{ durationDetailText(row.durations?.graph_trace_duration) }}</b></div>
              <div><span>结果合并</span><b>{{ durationDetailText(row.durations?.result_merge_duration) }}</b></div>
            </div>
          </el-popover>
        </template></el-table-column>
        <el-table-column label="状态" width="120" align="center"><template #default="{row}"><el-tag :type="analysisRunStatusTag(row.run_status)">{{ analysisRunStatusLabel(row.run_status) }}</el-tag><div v-if="row.run_status==='FAILED'" class="history-failure">{{ analysisStageLabel(row.result_summary?.failed_stage) }}</div></template></el-table-column>
        <el-table-column label="运行口径" min-width="300"><template #default="{row}"><div class="history-config"><span>资金查找 {{ Number(row.enhancement_options?.graph_depth||0)||'-' }} 层，前后 {{ Number(row.enhancement_options?.trace_window_days||0)||'-' }} 天</span><span v-if="organizationMinimumAmount(row)">单位资金最低检查金额 {{ money(organizationMinimumAmount(row)) }} 元</span><span>场景范围 {{ row.scenario_scope }}；配置 {{ shortVersion(row.config_versions?.risk_params_sha256) }}</span></div></template></el-table-column>
        <el-table-column label="操作" width="120" fixed="right"><template #default="{row}"><el-button link type="primary" @click="restoreAnalysisSnapshot(row)">使用此口径</el-button></template></el-table-column>
      </el-table>
      <el-alert class="history-note" type="info" :closable="false" title="使用历史口径只会恢复页面上的分析方式、规则参数和查找范围，不会自动运行，也不会修改系统级功能开关。"/>
    </el-drawer>
    <el-drawer v-model="riskDetailVisible" size="min(1040px, 88vw)" :with-header="false" class="app-detail-drawer">
      <div v-if="selectedRisk" class="risk-detail">
        <div class="risk-detail-head"><div><span>风险核查线索</span><h3>{{ selectedRisk.rule_name }}</h3><p>系统仅提示需要核对的交易特征，不代表违法违纪结论。</p></div><el-button @click="riskDetailVisible=false">关闭</el-button></div>
        <div class="risk-detail-metrics"><div><span>核查等级</span><strong>{{ riskLabel(selectedRisk.risk_level) }}</strong></div><div><span>判断把握</span><strong>{{ Math.round(Number(selectedRisk.confidence||0)*100) }}%</strong></div><div><span>涉及交易</span><strong>{{ selectedRisk.involved_transactions.length }} 笔</strong></div><div><span>核查状态</span><strong>{{ reviewStatusLabel(selectedRisk.review_status) }}</strong></div></div>
        <section class="risk-explanation"><h4>为什么提示核查</h4><p>{{ selectedRisk.calculation_detail.trigger||'达到规则设定的核查条件。' }}</p><p class="muted">{{ detailLine(selectedRisk) }}</p><el-alert v-if="selectedRisk.calculation_detail.notice" :title="String(selectedRisk.calculation_detail.notice)" type="info" :closable="false"/></section>
        <div class="detail-actions"><div><strong>相关原始流水</strong><span>点击任一流水，可继续查看完整字段和原始证据。</span></div><div v-if="selectedRisk.review_status==='pending'"><el-button type="success" @click="markRisk(selectedRisk,'reviewed')">确认线索</el-button><el-button @click="markRisk(selectedRisk,'excluded')">排除线索</el-button></div><el-button v-else type="primary" plain @click="markRisk(selectedRisk,'pending')">重新进入核查</el-button></div>
        <el-table :data="riskTransactions" stripe border height="500" v-loading="riskDetailLoading" empty-text="当前线索没有可展示的交易记录" @row-click="openEvidence"><el-table-column prop="transaction_date" label="日期" width="112" fixed/><el-table-column prop="transaction_time" label="时间" width="90"/><el-table-column prop="account_name" label="本方户名" min-width="130"/><el-table-column prop="account_number" label="本方账号" min-width="180"/><el-table-column prop="income_amount" label="收入" width="125"><template #default="{row}"><span class="income-value">{{ money(row.income_amount) }}</span></template></el-table-column><el-table-column prop="expense_amount" label="支出" width="125"><template #default="{row}"><span class="expense-value">{{ money(row.expense_amount) }}</span></template></el-table-column><el-table-column prop="counterparty_name" label="交易对手" min-width="150"/><el-table-column prop="transaction_summary" label="摘要" min-width="220" show-overflow-tooltip/></el-table>
      </div>
    </el-drawer>
    <el-drawer v-model="unifiedDetailVisible" size="min(1120px, 92vw)" :with-header="false" class="app-detail-drawer">
      <div v-if="selectedUnifiedClue" class="risk-detail enhanced-detail">
        <div class="risk-detail-head"><div><span>跨引擎合并查看</span><h3>{{ selectedUnifiedClue.title }}</h3><p>这里把指向同一批交易的检测结果放在一起查看。原始结果和人工核查状态没有被合并或覆盖。</p></div><el-button @click="unifiedDetailVisible=false">关闭</el-button></div>
        <el-alert v-if="selectedUnifiedClue.quality_limited" class="enhanced-quality-warning" type="warning" :closable="false" show-icon title="部分检测来源的证据基础不足" :description="selectedUnifiedClue.quality_warnings.join('；')" />
        <div class="risk-detail-metrics"><div><span>当前核查优先级</span><strong>{{ score(selectedUnifiedClue.priority_score) }}</strong></div><div><span>系统原始优先级</span><strong>{{ score(selectedUnifiedClue.original_priority_score) }}</strong></div><div><span>检测来源</span><strong>{{ selectedUnifiedClue.source_count }} 个</strong></div><div><span>涉及交易</span><strong>{{ selectedUnifiedClue.transactions.length }} 笔</strong></div><div><span>整体状态</span><strong>{{ enhancedStatusLabel(selectedUnifiedClue.review_status) }}</strong></div></div>
        <section class="evidence-section"><h4>各检测来源</h4><div class="unified-source-list"><article v-for="source in selectedUnifiedClue.sources" :key="`${source.source_type}-${source.id}`"><div><el-tag size="small" effect="plain">{{ unifiedSourceTypeLabel(source.source_type) }}</el-tag><strong>{{ source.title }}</strong><span>{{ enhancedStatusLabel(source.review_status) }} · 优先 {{ score(source.priority_score) }} · 判断把握 {{ Math.round(Number(source.confidence||0)*100) }}% · {{ source.transactions.length }} 笔交易</span><small>{{ source.why?.[0] || '当前来源未保存单独说明' }}<template v-if="source.review_conclusion"> · 人工说明：{{ source.review_conclusion }}</template><template v-if="source.analysis_config_snapshot_id"> · 分析记录 {{ shortVersion(source.analysis_config_snapshot_id) }}</template></small><small v-if="source.quality_warnings?.length" class="source-quality-warning">{{ source.quality_warnings.join('；') }}</small></div><el-button type="primary" link @click="openUnifiedSource(source)">查看原线索</el-button></article></div></section>
        <section class="evidence-section"><h4>合并依据</h4><ul><li v-for="item in selectedUnifiedClue.why" :key="item">{{ item }}</li></ul></section>
        <div class="detail-actions"><div><strong>相关原始流水</strong><span>点击任一行查看完整字段、原始证据和资金前后流向。</span></div></div>
        <el-table :data="unifiedTransactions" stripe border height="420" v-loading="unifiedDetailLoading" empty-text="当前统一线索没有可展示的交易记录" @row-click="openEvidence"><el-table-column prop="transaction_date" label="日期" width="112" fixed/><el-table-column prop="transaction_time" label="时间" width="90"/><el-table-column prop="account_name" label="本方户名" min-width="130"/><el-table-column prop="account_number" label="本方账号" min-width="180"/><el-table-column prop="income_amount" label="收入" width="125"><template #default="{row}"><span class="income-value">{{ money(row.income_amount) }}</span></template></el-table-column><el-table-column prop="expense_amount" label="支出" width="125"><template #default="{row}"><span class="expense-value">{{ money(row.expense_amount) }}</span></template></el-table-column><el-table-column prop="counterparty_name" label="交易对手" min-width="160"/><el-table-column prop="transaction_summary" label="摘要" min-width="220" show-overflow-tooltip/></el-table>
      </div>
    </el-drawer>
    <el-drawer v-model="enhancedDetailVisible" size="min(1120px, 92vw)" :with-header="false" class="app-detail-drawer">
      <div v-if="selectedEnhancedClue" class="risk-detail enhanced-detail">
        <div class="risk-detail-head"><div><span>主体增强重点线索</span><h3>{{ selectedEnhancedClue.output_label || selectedEnhancedClue.title }}</h3><p>这是核查顺序建议。是否存在问题，仍需结合合同、审批、验收和资金实际用途判断。</p></div><el-button @click="enhancedDetailVisible=false">关闭</el-button></div>
        <el-alert v-if="enhancedQualityWarning(selectedEnhancedClue)" class="enhanced-quality-warning" type="warning" :closable="false" show-icon title="当前证据基础不足，不能直接形成结论" :description="enhancedQualityWarning(selectedEnhancedClue)" />
        <div class="risk-detail-metrics"><div><span>当前核查优先级</span><strong>{{ score(selectedEnhancedClue.adjusted_priority_score ?? selectedEnhancedClue.priority_score) }}</strong></div><div><span>系统原始优先级</span><strong>{{ score(selectedEnhancedClue.original_priority_score ?? selectedEnhancedClue.priority_score) }}</strong></div><div><span>原规则分</span><strong>{{ score(selectedEnhancedClue.existing_base_score) }}</strong></div><div><span>身份背景加分</span><strong>+{{ score(selectedEnhancedClue.enhanced_score) }}</strong></div><div><span>核查状态</span><strong>{{ enhancedStatusLabel(selectedEnhancedClue.review_status) }}</strong></div></div>
        <section class="enhanced-score-evidence"><div><span>流转异常程度</span><el-progress :percentage="clampedScore(selectedEnhancedClue.flow_anomaly_score)" :stroke-width="7" :show-text="false"/><strong>{{ evidenceStrength(selectedEnhancedClue.flow_anomaly_score) }}</strong></div><div><span>资金性质判断把握</span><el-progress :percentage="clampedScore(selectedEnhancedClue.fund_nature_confidence)" :stroke-width="7" :show-text="false"/><strong>{{ evidenceStrength(selectedEnhancedClue.fund_nature_confidence) }}</strong></div><div><span>职权依据</span><el-progress :percentage="clampedScore(selectedEnhancedClue.authority_relevance_score)" :stroke-width="7" :show-text="false"/><strong>{{ evidenceStrength(selectedEnhancedClue.authority_relevance_score) }}</strong></div><div><span>履职事项关联</span><el-progress :percentage="clampedScore(selectedEnhancedClue.event_correlation_score)" :stroke-width="7" :show-text="false"/><strong>{{ evidenceStrength(selectedEnhancedClue.event_correlation_score) }}</strong></div><div><span>账户与人员关系</span><el-progress :percentage="clampedScore(selectedEnhancedClue.relationship_score)" :stroke-width="7" :show-text="false"/><strong>{{ evidenceStrength(selectedEnhancedClue.relationship_score) }}</strong></div><div><span>主体身份适用</span><el-progress :percentage="clampedScore(selectedEnhancedClue.legal_applicability_confidence)" :stroke-width="7" :show-text="false"/><strong>{{ evidenceStrength(selectedEnhancedClue.legal_applicability_confidence) }}</strong></div><div><span>材料覆盖程度</span><el-progress :percentage="clampedScore(selectedEnhancedClue.evidence_completeness_score)" :stroke-width="7" :show-text="false"/><strong>{{ score(selectedEnhancedClue.evidence_completeness_score||0) }} 分</strong></div><div><span>原始流水质量</span><el-progress :percentage="clampedScore(selectedEnhancedClue.data_quality_score)" :stroke-width="7" :show-text="false"/><strong>{{ score(selectedEnhancedClue.data_quality_score||0) }} 分</strong></div></section>
        <section class="analysis-source-section">
          <div class="analysis-source-heading"><div><h4>这条线索是怎么形成的</h4><p>保留本次使用的分析方式、规则和画像版本，便于以后按原口径复核。</p></div><el-tag effect="plain">{{ scenarioLabel(selectedEnhancedClue.scenario_id) }}</el-tag></div>
          <dl>
            <div><dt>检测来源</dt><dd><el-tag v-for="item in selectedEnhancedClue.source_engines" :key="item" size="small" effect="plain">{{ sourceEngineLabel(item) }}</el-tag></dd></div>
            <div><dt>来源规则</dt><dd>{{ selectedEnhancedClue.source_rule_ids?.length ? selectedEnhancedClue.source_rule_ids.join('、') : '没有单独规则编号' }}</dd></div>
            <div><dt>主体画像</dt><dd>第 {{ selectedEnhancedClue.subject_profile_version || 1 }} 版</dd></div>
            <div><dt>场景版本</dt><dd>{{ selectedEnhancedClue.scenario_version || '1.0.0' }}</dd></div>
            <div><dt>分析记录</dt><dd>{{ selectedEnhancedClue.analysis_config_snapshot_id }}</dd></div>
          </dl>
        </section>
        <section v-if="selectedEnhancedClue.fund_paths?.length" class="enhanced-path-section">
          <div class="enhanced-path-heading"><div><h4>这笔钱经过了哪些账户</h4><p>路径只覆盖当前项目已经导入的流水，点击下方原始流水可继续核对。</p></div><span>{{ selectedEnhancedClue.fund_paths.length }} 条</span></div>
          <article v-for="(path,index) in selectedEnhancedClue.fund_paths" :key="pathKey(path,index)">
            <div class="enhanced-path-title"><strong>{{ pathLevelText(path) }}</strong><b>{{ money(pathAmount(path)) }} 元</b></div>
            <p>{{ pathChainText(path) }}</p>
            <small>{{ pathTransactionCount(path) }} 笔流水<template v-if="pathStopReason(path)"> · 查找到这里停止：{{ pathStopReason(path) }}</template></small>
          </article>
        </section>
        <section v-if="selectedEnhancedClue.duty_event_context?.length" class="duty-event-section">
          <div class="duty-event-heading"><div><h4>关联到哪些履职事项</h4><p>这里只列出与本条资金路径实际匹配的事项，并说明匹配原因。</p></div><span>{{ selectedEnhancedClue.duty_event_context.length }} 项</span></div>
          <article v-for="item in selectedEnhancedClue.duty_event_context" :key="String(item.id)">
            <div class="duty-event-title"><strong>{{ item.event_name || profileFieldLabel(String(item.event_type||'')) || '未命名履职事项' }}</strong><el-tag size="small" :type="item.verification_status==='verified'?'success':'warning'">{{ item.verification_status==='verified'?'已核实':'待核实' }}</el-tag></div>
            <dl><div><dt>事项时间</dt><dd>{{ dutyEventPeriod(item) }}</dd></div><div><dt>关联范围</dt><dd>{{ Array.isArray(item.matched_scope)&&item.matched_scope.length?item.matched_scope.join('、'):'根据时间、项目或合同关联' }}</dd></div><div><dt>项目与合同</dt><dd>{{ [item.project_name,item.contract_id].filter(Boolean).join(' · ') || '待补充' }}</dd></div><div><dt>信息来源</dt><dd>{{ informationNatureLabel(String(item.information_nature||'')) }}</dd></div><div><dt>验收或拨付依据</dt><dd>{{ item.acceptance_reference || '待补充' }}</dd></div><div><dt>来源材料</dt><dd>{{ Array.isArray(item.source_document_ids)&&item.source_document_ids.length?item.source_document_ids.join('、'):'待补充' }}</dd></div><div><dt>依据说明</dt><dd>{{ item.source_text || '待补充' }}</dd></div></dl>
            <div class="duty-event-match"><span>关联程度 {{ Math.round(Number(item.correlation_score||0)) }}%</span><p>{{ Array.isArray(item.correlation_reasons)&&item.correlation_reasons.length?item.correlation_reasons.join('；'):'系统尚未保存具体关联理由' }}</p></div>
          </article>
        </section>
        <section class="evidence-section"><h4>为什么需要优先核查</h4><ul><li v-for="item in selectedEnhancedClue.supporting_facts" :key="factText(item)">{{ factText(item) }}</li></ul></section>
        <div class="evidence-columns"><section><h4>已经核实的正常解释</h4><ul v-if="selectedEnhancedClue.counterevidence?.length"><li v-for="item in selectedEnhancedClue.counterevidence" :key="factText(item)">{{ factText(item) }}</li></ul><p v-else class="muted">尚未录入可以降低线索优先级的已核实解释。</p><template v-if="selectedEnhancedClue.normal_explanations?.length"><h4 class="candidate-heading">可以优先核对的正常解释</h4><p class="muted">下列内容只是核查方向，尚未证实，不会自动降低核查顺序。</p><ul><li v-for="item in selectedEnhancedClue.normal_explanations" :key="item">{{ item }}</li></ul></template><p v-if="Number(selectedEnhancedClue.manual_counterevidence_penalty||0)>0" class="counterevidence-note">人工解释已使当前核查优先级下调 {{ score(Number(selectedEnhancedClue.manual_counterevidence_penalty||0)) }} 分；系统原始分和异常事实没有改写。</p></section><section><h4>还需要补充什么</h4><ul v-if="selectedEnhancedClue.missing_elements?.length"><li v-for="item in selectedEnhancedClue.missing_elements" :key="item">{{ item }}</li></ul><p v-else class="muted">当前场景要求的主要材料已经关联。</p></section></div>
        <div class="detail-actions"><div><strong>相关原始流水</strong><span>点击任一行查看完整字段、原始证据和资金前后流向。</span></div><div v-if="selectedEnhancedClue.review_status==='pending'"><el-button type="success" @click="reviewEnhanced(selectedEnhancedClue,'confirmed')">确认线索</el-button><el-button @click="reviewEnhanced(selectedEnhancedClue,'explained')">记录已核实解释</el-button><el-button @click="reviewEnhanced(selectedEnhancedClue,'excluded')">排除线索</el-button></div><el-button v-else type="primary" plain @click="reviewEnhanced(selectedEnhancedClue,'pending')">重新进入核查</el-button></div>
        <el-table :data="enhancedTransactions" stripe border height="420" v-loading="enhancedDetailLoading" empty-text="当前线索没有可展示的交易记录" @row-click="openEvidence"><el-table-column prop="transaction_date" label="日期" width="112" fixed/><el-table-column prop="transaction_time" label="时间" width="90"/><el-table-column prop="account_name" label="本方户名" min-width="130"/><el-table-column prop="account_number" label="本方账号" min-width="180"/><el-table-column prop="income_amount" label="收入" width="125"><template #default="{row}"><span class="income-value">{{ money(row.income_amount) }}</span></template></el-table-column><el-table-column prop="expense_amount" label="支出" width="125"><template #default="{row}"><span class="expense-value">{{ money(row.expense_amount) }}</span></template></el-table-column><el-table-column prop="counterparty_name" label="交易对手" min-width="160"/><el-table-column prop="transaction_summary" label="摘要" min-width="220" show-overflow-tooltip/></el-table>
      </div>
    </el-drawer>
    <el-drawer v-model="specialFundDetailVisible" size="min(1120px, 92vw)" :with-header="false" class="app-detail-drawer">
      <div v-if="selectedSpecialFundAnomaly" class="risk-detail enhanced-detail">
        <div class="risk-detail-head"><div><span>专项资金异常事实</span><h3>{{ selectedSpecialFundAnomaly.title }}</h3><p>这里说明资金流转中实际检测到的现象，不作违法违纪结论。</p></div><el-button @click="specialFundDetailVisible=false">关闭</el-button></div>
        <div class="risk-detail-metrics"><div><span>涉及资金</span><strong>{{ money(selectedSpecialFundAnomaly.total_amount) }} 元</strong></div><div><span>涉及交易</span><strong>{{ selectedSpecialFundAnomaly.involved_transactions.length }} 笔</strong></div><div><span>判断把握</span><strong>{{ Math.round(Number(selectedSpecialFundAnomaly.confidence||0)*100) }}%</strong></div><div><span>当前核查优先级</span><strong>{{ score(selectedSpecialFundAnomaly.review_priority_score ?? Number(selectedSpecialFundAnomaly.confidence||0)*100) }}</strong></div><div><span>核查状态</span><strong>{{ enhancedStatusLabel(selectedSpecialFundAnomaly.review_status) }}</strong></div></div>
        <section class="evidence-section"><h4>系统发现了什么</h4><p>{{ selectedSpecialFundAnomaly.description }}</p><ul v-if="selectedSpecialFundAnomaly.supporting_facts?.length"><li v-for="item in selectedSpecialFundAnomaly.supporting_facts" :key="factText(item)">{{ factText(item) }}</li></ul></section>
        <section v-if="selectedSpecialFundAnomaly.counterevidence?.length" class="evidence-section"><h4>已记录的正常解释</h4><ul><li v-for="item in selectedSpecialFundAnomaly.counterevidence" :key="factText(item)">{{ factText(item) }}</li></ul><p class="counterevidence-note">该说明已降低当前核查顺序，但没有改写系统检测到的资金事实。</p></section>
        <div class="evidence-columns"><section><h4>对应专项资金项目</h4><p><strong>{{ selectedSpecialFundAnomaly.special_fund_program_name || '项目待核对' }}</strong></p><template v-if="selectedSpecialFundAnomaly.special_fund_program_id"><p class="muted">匹配把握 {{ Math.round(Number(selectedSpecialFundAnomaly.fund_context_confidence||0)*100) }}% · 背景资料完整度 {{ score(selectedSpecialFundAnomaly.evidence_completeness_score||0) }}</p><ul><li v-for="reason in selectedSpecialFundAnomaly.fund_context_reasons" :key="reason">{{ reason }}</li></ul></template><p v-else class="muted">现有账户、日期、金额和资金来源信息不足，系统没有强行关联项目。</p></section><section><h4>还缺哪些材料</h4><ul v-if="selectedSpecialFundAnomaly.missing_elements?.length"><li v-for="item in selectedSpecialFundAnomaly.missing_elements" :key="item">{{ item }}</li></ul><p v-else class="muted">当前登记信息已覆盖主要核对字段，仍需查看原件确认真实性。</p></section></div>
        <section class="evidence-section"><h4>可以优先核对的正常解释</h4><p class="muted">下列内容只是核查方向，不代表已经证实。</p><ul><li v-for="item in selectedSpecialFundAnomaly.normal_explanation_candidates||[]" :key="item">{{ item }}</li></ul></section>
        <section class="evidence-section account-section"><h4>涉及账户</h4><p>{{ selectedSpecialFundAnomaly.involved_accounts.join('、') || '账户信息待补充' }}</p></section>
        <div class="detail-actions"><div><strong>相关原始流水</strong><span>点击任一行查看完整字段、原始证据和资金前后流向。</span></div><div v-if="selectedSpecialFundAnomaly.review_status==='pending'"><el-button type="success" @click="reviewSpecialFund(selectedSpecialFundAnomaly,'confirmed')">继续核查</el-button><el-button @click="reviewSpecialFund(selectedSpecialFundAnomaly,'explained')">记录已核实解释</el-button><el-button @click="reviewSpecialFund(selectedSpecialFundAnomaly,'excluded')">排除</el-button></div><el-button v-else type="primary" plain @click="reviewSpecialFund(selectedSpecialFundAnomaly,'pending')">重新进入核查</el-button></div>
        <el-table :data="specialFundTransactions" stripe border height="430" v-loading="specialFundDetailLoading" empty-text="当前事实没有可展示的交易记录" @row-click="openEvidence"><el-table-column prop="transaction_date" label="日期" width="112" fixed/><el-table-column prop="transaction_time" label="时间" width="90"/><el-table-column prop="account_name" label="本方户名" min-width="130"/><el-table-column prop="account_number" label="本方账号" min-width="180"/><el-table-column prop="income_amount" label="收入" width="125"><template #default="{row}"><span class="income-value">{{ money(row.income_amount) }}</span></template></el-table-column><el-table-column prop="expense_amount" label="支出" width="125"><template #default="{row}"><span class="expense-value">{{ money(row.expense_amount) }}</span></template></el-table-column><el-table-column prop="counterparty_name" label="交易对手" min-width="160"/><el-table-column prop="transaction_summary" label="摘要" min-width="220" show-overflow-tooltip/></el-table>
      </div>
    </el-drawer>
    <TransactionEvidenceDrawer v-model="evidenceVisible" :project-id="projectId" :transaction="evidenceTransaction"/>
  </div>
</template>

<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { fetchAlgorithmProfiles, fetchAnalysisConfigSnapshots, fetchEnhancedClueDetail, fetchEnhancedClues, fetchGraphEdgeTransactions, fetchPersonSummaries, fetchProjects, fetchRiskClueDetail, fetchRiskClues, fetchSpecialFundAnomalies, fetchSpecialFundAnomalyDetail, fetchSubjectProfileOptions, fetchSystemSettings, fetchUnifiedClueDetail, fetchUnifiedClues, previewAnalysis, restoreAnalysisConfigSnapshot, runRiskRules, updateEnhancedClueReview, updateRiskReview, updateSpecialFundAnomalyReview } from '../../api/projects'
import { formatLocalDateTime } from '../../utils/datetime'
import type { AlgorithmProfile, AnalysisConfigSnapshot, AnalysisMode, AnalysisPreview, EnhancedClue, Project, RiskClue, RiskRunParams, SpecialFundAnomaly, SubjectProfileOptionCatalog, UnifiedClue, UnifiedClueSource } from '../../types/project'
import AccountOwnershipDialog from '../../components/AccountOwnershipDialog.vue'
import TransactionEvidenceDrawer from '../../components/TransactionEvidenceDrawer.vue'
import SubjectEnhancedProfileDialog from '../../components/SubjectEnhancedProfileDialog.vue'
import SpecialFundContextDialog from '../../components/SpecialFundContextDialog.vue'
import type { TransactionPreview } from '../../types/project'
import { runBatch } from '../../utils/batch'
import { rememberProjectId, resolveProjectId } from '../../utils/projectSelection'
import { apiErrorText, formatAmount as money } from '../../utils/display'

const route = useRoute()

const projects = ref<Project[]>([])
const projectId = ref('')
const risks = ref<RiskClue[]>([])
const profiles = ref<AlgorithmProfile[]>([])
const enhancedClues = ref<EnhancedClue[]>([])
const specialFundAnomalies = ref<SpecialFundAnomaly[]>([])
const unifiedClues = ref<UnifiedClue[]>([])
const people = ref<any[]>([])
const systemSettings = ref<any>({})
const profileOptionCatalog=ref<SubjectProfileOptionCatalog>({subject_types:[],authority_groups:[],resource_groups:[]})
const loading = ref(false)
const running = ref(false)
const batchReviewing = ref(false)
const riskTableRef = ref()
const selectedRisks = ref<RiskClue[]>([])
const profileKeyword=ref('');const profileLevel=ref('')
const profilePage=ref(1),profilePageSize=ref(50)
const ownershipVisible=ref(false);const ownershipTarget=ref<any>(null)
const riskDetailVisible=ref(false);const riskDetailLoading=ref(false);const selectedRisk=ref<RiskClue|null>(null);const riskTransactions=ref<TransactionPreview[]>([])
const evidenceVisible=ref(false);const evidenceTransaction=ref<TransactionPreview|null>(null)
const analysisMode=ref<AnalysisMode>('DEFAULT_ANALYSIS'),mainSubjectId=ref(''),analysisPreview=ref<AnalysisPreview|null>(null),previewLoading=ref(false),subjectProfileVisible=ref(false)
const specialFundContextVisible=ref(false)
const analysisHistoryVisible=ref(false),analysisHistoryLoading=ref(false),analysisSnapshots=ref<AnalysisConfigSnapshot[]>([])
const enhancementOptions=reactive({graph_depth:4,trace_window_days:30,include_related_persons:true,include_controlled_companies:true})
const resultView=ref<'unified'|'default'|'enhanced'|'specialFund'|'limitations'>('default')
const resultStatus=ref<'active'|'confirmed'|'explained'|'excluded'|'partially_reviewed'|'all'>('active')
const resultPage=ref(1),resultPageSize=ref(50)
const enhancedDetailVisible=ref(false),enhancedDetailLoading=ref(false),selectedEnhancedClue=ref<EnhancedClue|null>(null),enhancedTransactions=ref<TransactionPreview[]>([])
const specialFundDetailVisible=ref(false),specialFundDetailLoading=ref(false),selectedSpecialFundAnomaly=ref<SpecialFundAnomaly|null>(null),specialFundTransactions=ref<TransactionPreview[]>([])
const unifiedDetailVisible=ref(false),unifiedDetailLoading=ref(false),selectedUnifiedClue=ref<UnifiedClue|null>(null),unifiedTransactions=ref<TransactionPreview[]>([])
const resultViewInitialized=ref(false)
const resultLoading=ref(false)
const loadedResultViews=ref<Set<string>>(new Set())
const loadedResultProjectId=ref('')
const pendingResultLoads=new Map<string,Promise<void>>()
const enhancedUiEnabled=computed(()=>Boolean(systemSettings.value.enable_enhanced_result_ui))
const unifiedMergeEnabled=computed(()=>enhancedUiEnabled.value&&Boolean(systemSettings.value.enable_unified_clue_merge))
const selectedSubject=computed(()=>people.value.find(item=>item.person_id===mainSubjectId.value)||null)
const canRunEnhanced=computed(()=>Boolean(projectId.value&&mainSubjectId.value&&analysisPreview.value?.mode_available&&analysisPreview.value?.main_subject_profile_complete&&Number(analysisPreview.value?.enhanced_scenarios_count||0)>0))
const previewProblemText=computed(()=>analysisPreview.value?`还不能运行增强分析：${analysisPreview.value.missing_profile_fields.map(profileFieldLabel).join('；')}`:'')
const analysisModeOptions=[{label:'默认综合分析',value:'DEFAULT_ANALYSIS'},{label:'主体身份与职权增强分析',value:'SUBJECT_PROFILE_ENHANCED'}]
const resultStatusOptions=[{label:'当前待核查',value:'active'},{label:'已确认',value:'confirmed'},{label:'已有核实解释',value:'explained'},{label:'已排除',value:'excluded'},{label:'部分已核查',value:'partially_reviewed'},{label:'全部状态',value:'all'}]
const analysisLimitations=computed(()=>{
  const preview=analysisPreview.value
  if(!preview)return []
  const items:Array<{key:string;title:string;reason:string;effect:string;action?:'profile'|'specialFund';actionLabel?:string}>=[]
  if(!preview.main_subject_profile_complete)items.push({key:'profile',title:'主要对象信息还不完整',reason:previewProblemText.value.replace('还不能运行增强分析：','')||'任职、职权或有效时间尚未确认。',effect:'主体身份相关场景不会运行，也不会据此调整核查顺序。',action:'profile',actionLabel:'补充身份与职权'})
  if(preview.special_fund_context_status==='NOT_APPLICABLE')items.push({key:'special-none',title:'尚未登记专项资金背景',reason:preview.special_fund_context_reason||'当前项目没有可用的专项资金项目或拨付批次。',effect:'专项资金深度检测不会运行；默认综合分析不受影响。',action:'specialFund',actionLabel:'登记专项资金背景'})
  else if(preview.special_fund_context_status==='INSUFFICIENT_DATA')items.push({key:'special-incomplete',title:'专项资金背景资料不足',reason:preview.special_fund_context_reason||'已有项目记录，但核实状态或资料完整度不足。',effect:'系统只能保留基础资金事实，不能可靠关联审批、拨付和受益资格。',action:'specialFund',actionLabel:'完善专项资金背景'})
  if(preview.main_subject_profile_complete&&preview.enhanced_scenarios_count===0){
    const needsFundContext=!preview.special_fund_context_available
    const fundTypeMismatch=Boolean(preview.scenario_assessments?.[0]?.incompatible_fund_types?.length)
    items.push({key:'scenario',title:'没有可运行的主体增强场景',reason:preview.scenario_assessments?.[0]?.reason||preview.mode_unavailable_reason||'主体类型、职权与现有资金背景没有形成可适用的组合。',effect:'本次仍可运行默认综合分析，但不会生成主体增强重点线索。',action:needsFundContext||fundTypeMismatch?'specialFund':'profile',actionLabel:needsFundContext?'补充专项资金背景':fundTypeMismatch?'核对资金类型':'核对身份与职权'})
  }
  return items
})
function resultOptionLabel(label:string,view:string,count:number){return loadedResultViews.value.has(view)?`${label} ${count}`:label}
const resultViewOptions=computed(()=>[...(unifiedMergeEnabled.value?[{label:resultOptionLabel('合并查看','unified',unifiedClues.value.length),value:'unified'}]:[]),{label:resultOptionLabel('主体增强重点','enhanced',enhancedClues.value.length),value:'enhanced'},{label:resultOptionLabel('专项资金事实','specialFund',specialFundAnomalies.value.length),value:'specialFund'},{label:resultOptionLabel('默认规则线索','default',risks.value.length),value:'default'},...(analysisLimitations.value.length?[{label:`未深度分析 ${analysisLimitations.value.length}`,value:'limitations'}]:[])])
function statusMatches(status:string,kind:'default'|'extended'){
  if(resultStatus.value==='all')return true
  if(resultStatus.value==='active')return status==='pending'
  if(resultStatus.value==='confirmed')return kind==='default'?status==='reviewed':status==='confirmed'
  return status===resultStatus.value
}
const filteredUnifiedClues=computed(()=>unifiedClues.value.filter(item=>statusMatches(item.review_status,'extended')))
const filteredEnhancedClues=computed(()=>enhancedClues.value.filter(item=>statusMatches(item.review_status,'extended')).sort((left,right)=>Number(right.adjusted_priority_score??right.priority_score)-Number(left.adjusted_priority_score??left.priority_score)))
const filteredSpecialFundAnomalies=computed(()=>specialFundAnomalies.value.filter(item=>statusMatches(item.review_status,'extended')).sort((left,right)=>Number(right.review_priority_score??Number(right.confidence||0)*100)-Number(left.review_priority_score??Number(left.confidence||0)*100)))
function resultPageSlice<T>(items:T[]){const start=(resultPage.value-1)*resultPageSize.value;return items.slice(start,start+resultPageSize.value)}
const pagedUnifiedClues=computed(()=>resultPageSlice(filteredUnifiedClues.value))
const pagedEnhancedClues=computed(()=>resultPageSlice(filteredEnhancedClues.value))
const pagedSpecialFundAnomalies=computed(()=>resultPageSlice(filteredSpecialFundAnomalies.value))
function handleLimitationAction(action:'profile'|'specialFund'){if(action==='profile')openSubjectProfile();else specialFundContextVisible.value=true}
async function openAnalysisHistory(){if(!projectId.value)return;analysisHistoryVisible.value=true;analysisHistoryLoading.value=true;try{analysisSnapshots.value=await fetchAnalysisConfigSnapshots(projectId.value,100)}catch(error){showError(error,'加载分析记录失败')}finally{analysisHistoryLoading.value=false}}
function analysisModeLabel(value:AnalysisMode){return value==='SUBJECT_PROFILE_ENHANCED'?'主体身份与职权增强分析':'默认综合分析'}
function scenarioStatusLabel(value:string){return ({APPLICABLE:'可以运行',INSUFFICIENT_DATA:'资料不足',NOT_APPLICABLE:'当前不适用'} as Record<string,string>)[value]||value}
function scenarioStatusTag(value:string){return value==='APPLICABLE'?'success':value==='INSUFFICIENT_DATA'?'warning':'info'}
function analysisRunStatusLabel(value:string){return ({COMPLETED:'已完成',FAILED:'运行失败',RUNNING:'运行中'} as Record<string,string>)[value]||value}
function analysisRunStatusTag(value:string){return value==='COMPLETED'?'success':value==='FAILED'?'danger':'warning'}
function analysisStageLabel(value:unknown){return ({DEFAULT_ANALYSIS:'默认分析阶段',SPECIAL_FUND_ANALYSIS:'专项资金阶段',PROFILE_ENHANCEMENT:'主体增强阶段'} as Record<string,string>)[String(value||'')]||'失败阶段待核对'}
function durationText(value:unknown){const seconds=Number(value||0);if(seconds<1)return`${Math.round(seconds*1000)} 毫秒`;if(seconds<60)return`${seconds.toFixed(2)} 秒`;return`${Math.floor(seconds/60)}分${Math.round(seconds%60)}秒`}
function durationDetailText(value:unknown){return value===undefined||value===null?'历史记录未保存':durationText(value)}
function shortVersion(value:unknown){const text=String(value||'未记录');return text.length>12?`${text.slice(0,12)}…`:text}
function organizationMinimumAmount(row:any){return Number(row?.config_versions?.organization_fund_fact_policy?.minimum_amount||0)}
async function restoreAnalysisSnapshot(row:AnalysisConfigSnapshot){
  try{
    const snapshot=await restoreAnalysisConfigSnapshot(projectId.value,row.id)
    analysisMode.value=snapshot.analysis_mode
    if(snapshot.main_subject_id&&people.value.some(item=>item.person_id===snapshot.main_subject_id))mainSubjectId.value=snapshot.main_subject_id
    else if(snapshot.analysis_mode==='SUBJECT_PROFILE_ENHANCED')mainSubjectId.value=''
    Object.assign(params,snapshot.risk_params||{})
    Object.assign(enhancementOptions,snapshot.enhancement_options||{})
    analysisPreview.value=null
    analysisHistoryVisible.value=false
    if(analysisMode.value==='SUBJECT_PROFILE_ENHANCED'&&mainSubjectId.value)await loadAnalysisPreview()
    ElMessage.success('已恢复此次分析口径，请核对后再运行')
  }catch(error){showError(error,'恢复分析口径失败')}
}
function openOwnership(row:any){if(!row.account_id)return ElMessage.warning('该账户尚未建立账户档案');ownershipTarget.value=row;ownershipVisible.value=true}
async function ownershipUpdated(){await loadRisks()}
const riskFilter=ref('attention')
const filteredRisks=computed(()=>{
  const byLevel=riskFilter.value==='all'?risks.value:riskFilter.value==='observation'?risks.value.filter(x=>x.risk_level==='low'):risks.value.filter(x=>x.risk_level!=='low')
  return byLevel.filter(item=>statusMatches(item.review_status,'default'))
})
const pagedRisks=computed(()=>resultPageSlice(filteredRisks.value))
watch([resultView,resultStatus,riskFilter,resultPageSize],()=>{resultPage.value=1;clearRiskSelection()})
watch(resultView,(view)=>{if(view!=='limitations'&&projectId.value)void loadResultView(view)})
const riskFilterOptions=computed(()=>[{label:`待核查 ${risks.value.filter(x=>x.risk_level!=='low').length}`,value:'attention'},{label:`辅助观察 ${risks.value.filter(x=>x.risk_level==='low').length}`,value:'observation'},{label:`全部 ${risks.value.length}`,value:'all'}])
const priorityProfileCount=computed(()=>profiles.value.filter(item=>item.risk_level==='critical'||item.risk_level==='high').length)
const pendingOwnershipCount=computed(()=>profiles.value.filter(item=>item.ownership_status!=='verified').length)
const averageDataQuality=computed(()=>profiles.value.length?Math.round(profiles.value.reduce((sum,item)=>sum+Number(item.data_quality_score||0),0)/profiles.value.length):0)
const filteredProfiles=computed(()=>profiles.value.filter(item=>{
  const keyword=profileKeyword.value.trim().toLowerCase()
  const level=profileLevel.value
  const levelMatch=!level||(level==='high'?(item.risk_level==='critical'||item.risk_level==='high'):item.risk_level===level)
  return levelMatch&&(!keyword||[item.owner_name,item.account_name,item.account_number].some(value=>String(value||'').toLowerCase().includes(keyword)))
}))
const pagedProfiles=computed(()=>{const start=(profilePage.value-1)*profilePageSize.value;return filteredProfiles.value.slice(start,start+profilePageSize.value)})
watch([profileKeyword,profileLevel,profilePageSize],()=>{profilePage.value=1})
const params = reactive<RiskRunParams>({
  quick_in_out_min_amount: 50000,
  quick_in_out_window_days: 3,
  quick_in_out_out_ratio: 0.8,
  scatter_min_in_count: 3,
  scatter_total_income: 50000,
  scatter_window_days: 7,
  scatter_out_ratio: 0.8,
  integer_min_amount: 10000,
  integer_min_count: 3,
  periodic_min_count: 3,
  periodic_tolerance: 0.01,
  dormant_days: 90,
  sudden_active_min_count: 3
  ,robust_z_threshold: 4.5
  ,fan_counterparty_min_count: 5
  ,return_flow_window_days: 7
})

async function loadProjects() {
  ;[projects.value,systemSettings.value]=await Promise.all([fetchProjects(),fetchSystemSettings()])
  if (projects.value.length) {
    projectId.value = resolveProjectId(projects.value, route.query.project_id)
    profileOptionCatalog.value=await fetchSubjectProfileOptions(projectId.value).catch(()=>({subject_types:[],authority_groups:[],resource_groups:[]}))
    await loadRisks()
  }
}

async function loadRisks() {
  if (!projectId.value) return
  rememberProjectId(projectId.value)
  loading.value = true
  try {
    if(loadedResultProjectId.value!==projectId.value){
      loadedResultProjectId.value=projectId.value
      loadedResultViews.value=new Set()
      risks.value=[];enhancedClues.value=[];specialFundAnomalies.value=[];unifiedClues.value=[]
    }
    if(!resultViewInitialized.value){resultView.value=unifiedMergeEnabled.value?'unified':'default';resultViewInitialized.value=true}
    ;[profiles.value, people.value] = await Promise.all([fetchAlgorithmProfiles(projectId.value),fetchPersonSummaries(projectId.value)])
    await loadResultView(resultView.value,true)
    resultPage.value=1
    if(mainSubjectId.value&&!people.value.some(item=>item.person_id===mainSubjectId.value))mainSubjectId.value=''
  } catch (error) {
    showError(error, '加载风险线索失败')
  } finally {
    loading.value = false
  }
}

async function loadResultView(view:typeof resultView.value,force=false):Promise<void>{
  if(!projectId.value||view==='limitations')return
  if(!force&&loadedResultProjectId.value===projectId.value&&loadedResultViews.value.has(view))return
  const key=`${projectId.value}:${view}`
  const pending=pendingResultLoads.get(key)
  if(pending)return pending
  const request=(async()=>{
    resultLoading.value=true
    if(view==='default')risks.value=await fetchRiskClues(projectId.value)
    else if(view==='enhanced')enhancedClues.value=enhancedUiEnabled.value?await fetchEnhancedClues(projectId.value):[]
    else if(view==='specialFund')specialFundAnomalies.value=enhancedUiEnabled.value?await fetchSpecialFundAnomalies(projectId.value):[]
    else if(view==='unified')unifiedClues.value=unifiedMergeEnabled.value?await fetchUnifiedClues(projectId.value):[]
    loadedResultViews.value=new Set([...loadedResultViews.value,view])
  })().finally(()=>{pendingResultLoads.delete(key);resultLoading.value=false})
  pendingResultLoads.set(key,request)
  return request
}

async function markRisk(row: RiskClue, status: string) {
  let conclusion=status==='reviewed'?'人工确认需要继续核查':''
  if(status==='excluded'){
    try{const result=await ElMessageBox.prompt('请填写排除依据，例如已核实的合同、借款、退款、工资、报销或本人账户互转事实。新增证据出现后，系统仍会重新提示核查。','排除当前线索',{confirmButtonText:'保存排除依据',cancelButtonText:'取消',inputType:'textarea',inputValidator:(value)=>Boolean(String(value||'').trim())||'请填写具体排除依据'});conclusion=result.value.trim()}catch{return}
  }
  try { await updateRiskReview(projectId.value, row.id, { status, conclusion }); if(selectedRisk.value?.id===row.id)selectedRisk.value={...selectedRisk.value,review_status:status,review_conclusion:conclusion};await loadRisks();ElMessage.success(status==='pending'?'已重新加入待核查':status==='excluded'?'已保存排除依据':'已确认线索') }
  catch (error) { showError(error, '更新核查状态失败') }
}

function clearRiskSelection() {
  riskTableRef.value?.clearSelection()
  selectedRisks.value = []
}

async function batchMarkRisks(status: 'reviewed' | 'excluded') {
  const targets = selectedRisks.value.filter((risk) => risk.review_status !== status)
  if (!targets.length) return ElMessage.info('所选线索已经是该状态')
  const action = status === 'reviewed' ? '确认' : '排除'
  let exclusionReason=''
  try {
    await ElMessageBox.confirm(
      `确定批量${action}所选 ${targets.length} 条风险线索吗？该操作只更新人工核查状态，不会改变原始流水。`,
      `批量${action}风险线索`,
      { type: status === 'reviewed' ? 'info' : 'warning', confirmButtonText: `确认${action}`, cancelButtonText: '取消' }
    )
    if(status==='excluded'){
      const result=await ElMessageBox.prompt('请填写适用于所选线索的共同排除依据。新增证据出现后，系统仍会重新提示核查。','填写批量排除依据',{confirmButtonText:'保存并排除',cancelButtonText:'取消',inputType:'textarea',inputValidator:(value)=>Boolean(String(value||'').trim())||'请填写具体排除依据'})
      exclusionReason=result.value.trim()
    }
  } catch { return }

  batchReviewing.value = true
  try {
    const conclusion = status === 'excluded' ? exclusionReason : '人工批量确认'
    const result = await runBatch(targets, (risk) => updateRiskReview(projectId.value, risk.id, { status, conclusion }), 5)
    clearRiskSelection()
    await loadRisks()
    if (result.failed.length) ElMessage.warning(`已${action} ${result.succeeded.length} 条，${result.failed.length} 条处理失败`)
    else ElMessage.success(`已批量${action} ${result.succeeded.length} 条风险线索`)
  } finally {
    batchReviewing.value = false
  }
}

async function runRules() {
  if (!projectId.value) return
  running.value = true
  try {
    const options=analysisMode.value==='SUBJECT_PROFILE_ENHANCED'?{analysis_mode:analysisMode.value,main_subject_id:mainSubjectId.value,scenario_scope:'ALL_APPLICABLE' as const,enable_special_fund_context:true,enhancement_options:{...enhancementOptions}}:{analysis_mode:'DEFAULT_ANALYSIS' as const}
    const result = await runRiskRules(projectId.value, params,options)
    if(analysisMode.value==='SUBJECT_PROFILE_ENHANCED'){
      ElMessage.success(`默认规则生成 ${result.risk_count} 条，主体增强形成 ${result.enhanced_clues_count||0} 条重点线索`)
      resultView.value='enhanced'
    }else ElMessage.success(`已生成 ${result.risk_count} 条风险线索`)
    await loadRisks()
  } catch (error) {
    showError(error, '运行规则失败')
  } finally {
    running.value = false
  }
}

function analysisModeChanged(){analysisPreview.value=null;if(analysisMode.value==='DEFAULT_ANALYSIS')resultView.value='default';else if(mainSubjectId.value)void loadAnalysisPreview()}
function subjectChanged(){analysisPreview.value=null;if(mainSubjectId.value)void loadAnalysisPreview()}
function openSubjectProfile(){if(!selectedSubject.value)return ElMessage.warning('请先选择主要对象');subjectProfileVisible.value=true}
async function subjectProfileSaved(){await loadAnalysisPreview()}
async function specialFundContextChanged(){analysisPreview.value=null;if(mainSubjectId.value)await loadAnalysisPreview()}
async function loadAnalysisPreview(){
  if(!projectId.value||!mainSubjectId.value)return
  previewLoading.value=true
  try{analysisPreview.value=await previewAnalysis(projectId.value,{analysis_mode:'SUBJECT_PROFILE_ENHANCED',main_subject_id:mainSubjectId.value,scenario_scope:'ALL_APPLICABLE',enable_special_fund_context:true,enhancement_options:{...enhancementOptions}});if(!analysisPreview.value.mode_available)ElMessage.warning(analysisPreview.value.mode_unavailable_reason)}
  catch(error){showError(error,'检查增强分析范围失败')}
  finally{previewLoading.value=false}
}

async function openEnhancedClue(row:EnhancedClue){selectedEnhancedClue.value=row;enhancedTransactions.value=[];enhancedDetailVisible.value=true;enhancedDetailLoading.value=true;try{const detail=await fetchEnhancedClueDetail(projectId.value,row.id);selectedEnhancedClue.value=detail;if(detail.transactions?.length)enhancedTransactions.value=await fetchGraphEdgeTransactions(projectId.value,'both',detail.transactions.slice(0,500))}catch(error){showError(error,'加载增强线索的完整依据失败')}finally{enhancedDetailLoading.value=false}}
async function openSpecialFundAnomaly(row:SpecialFundAnomaly){selectedSpecialFundAnomaly.value=row;specialFundTransactions.value=[];specialFundDetailVisible.value=true;specialFundDetailLoading.value=true;try{const detail=await fetchSpecialFundAnomalyDetail(projectId.value,row.id);selectedSpecialFundAnomaly.value=detail;if(detail.involved_transactions?.length)specialFundTransactions.value=await fetchGraphEdgeTransactions(projectId.value,'both',detail.involved_transactions.slice(0,500))}catch(error){showError(error,'加载专项资金完整依据失败')}finally{specialFundDetailLoading.value=false}}
async function openUnifiedClue(row:UnifiedClue){selectedUnifiedClue.value=row;unifiedTransactions.value=[];unifiedDetailVisible.value=true;unifiedDetailLoading.value=true;try{const detail=await fetchUnifiedClueDetail(projectId.value,row.id);selectedUnifiedClue.value=detail;if(detail.transactions?.length)unifiedTransactions.value=await fetchGraphEdgeTransactions(projectId.value,'both',detail.transactions.slice(0,500))}catch(error){showError(error,'加载合并线索的完整依据失败')}finally{unifiedDetailLoading.value=false}}
async function openUnifiedSource(source:UnifiedClueSource){
  if(source.source_type==='default'){
    await loadResultView('default')
    const row=risks.value.find(item=>item.id===source.id)
    if(row){unifiedDetailVisible.value=false;return void openRiskEvidence(row)}
  }else if(source.source_type==='special_fund'){
    await loadResultView('specialFund')
    const row=specialFundAnomalies.value.find(item=>item.id===source.id)
    if(row){unifiedDetailVisible.value=false;return void openSpecialFundAnomaly(row)}
  }else if(source.source_type==='enhanced'){
    await loadResultView('enhanced')
    const row=enhancedClues.value.find(item=>item.id===source.id)
    if(row){unifiedDetailVisible.value=false;return void openEnhancedClue(row)}
  }
  ElMessage.warning('该原始线索已不在当前分析快照中，合并摘要仍保留在当前窗口；重新运行分析后可再查看原线索')
}
async function reviewSpecialFund(row:SpecialFundAnomaly,status:'pending'|'confirmed'|'excluded'|'explained'){
  if(status==='pending'){
    try{const updated=await updateSpecialFundAnomalyReview(projectId.value,row.id,{status});const index=specialFundAnomalies.value.findIndex(item=>item.id===row.id);if(index>=0)specialFundAnomalies.value[index]=updated;if(selectedSpecialFundAnomaly.value?.id===row.id)selectedSpecialFundAnomaly.value=updated;await refreshUnifiedResults();ElMessage.success('已重新进入核查')}catch(error){showError(error,'重新打开专项资金核查失败')}
    return
  }
  let conclusion='人工确认需要继续核查'
  if(status!=='confirmed'){
    try{const result=await ElMessageBox.prompt(status==='explained'?'请输入已经核实、可以解释这类资金流转的事实和材料。尚未核实的说法请保留在待核对解释中，不要在这里确认。':'请输入排除依据，避免以后重复核查。',status==='explained'?'记录已核实解释':'排除专项资金事实',{confirmButtonText:'保存',cancelButtonText:'取消',inputType:'textarea',inputValidator:(value)=>Boolean(String(value||'').trim())||'请填写具体依据'});conclusion=result.value.trim()}catch{return}
  }
  try{const updated=await updateSpecialFundAnomalyReview(projectId.value,row.id,{status,conclusion});const index=specialFundAnomalies.value.findIndex(item=>item.id===row.id);if(index>=0)specialFundAnomalies.value[index]=updated;if(selectedSpecialFundAnomaly.value?.id===row.id)selectedSpecialFundAnomaly.value=updated;await refreshUnifiedResults();ElMessage.success('专项资金核查状态已保存')}catch(error){showError(error,'更新专项资金核查状态失败')}
}
async function reviewEnhanced(row:EnhancedClue,status:'pending'|'confirmed'|'excluded'|'explained'){
  if(status==='pending'){
    try{const updated=await updateEnhancedClueReview(projectId.value,row.id,{status});const index=enhancedClues.value.findIndex(item=>item.id===row.id);if(index>=0)enhancedClues.value[index]=updated;if(selectedEnhancedClue.value?.id===row.id)selectedEnhancedClue.value=updated;await refreshUnifiedResults();ElMessage.success('已重新进入核查')}catch(error){showError(error,'重新打开增强线索失败')}
    return
  }
  let conclusion=''
  if(status!=='confirmed'){
    try{const action=status==='explained'?'记录已核实解释':'排除线索';const result=await ElMessageBox.prompt(status==='explained'?'请输入已经核实、可以解释该资金往来的事实和材料。尚未核实的说法请保留在待核对解释中，不要在这里确认。':'请输入排除依据，避免以后重复核查。',action,{confirmButtonText:'保存',cancelButtonText:'取消',inputType:'textarea',inputValidator:(value)=>Boolean(String(value||'').trim())||'请填写具体依据'});conclusion=result.value.trim()}catch{return}
  }else conclusion='人工确认需要继续核查'
  try{const updated=await updateEnhancedClueReview(projectId.value,row.id,{status,conclusion});const index=enhancedClues.value.findIndex(item=>item.id===row.id);if(index>=0)enhancedClues.value[index]=updated;if(selectedEnhancedClue.value?.id===row.id)selectedEnhancedClue.value=updated;await refreshUnifiedResults();ElMessage.success('核查状态已保存')}catch(error){showError(error,'更新增强线索失败')}
}

async function refreshUnifiedResults(){if(unifiedMergeEnabled.value){unifiedClues.value=await fetchUnifiedClues(projectId.value);loadedResultViews.value=new Set([...loadedResultViews.value,'unified'])}}

function detailLine(row: RiskClue) {
  const detail = row.calculation_detail
  const parts: string[] = []
  if (detail.income_amount !== undefined) parts.push(`入账 ${Number(detail.income_amount).toLocaleString('zh-CN')} 元`)
  if (detail.out_amount !== undefined) parts.push(`转出 ${Number(detail.out_amount).toLocaleString('zh-CN')} 元`)
  if (detail.payer_count !== undefined) parts.push(`${detail.payer_count} 个不同付款方`)
  if (detail.window_days !== undefined) parts.push(`${detail.window_days} 天内`)
  if (detail.notice) parts.push(String(detail.notice))
  return parts.join('，')
}
function accountScopeText(accounts:string[]){if(!accounts?.length)return'账户信息待补充';return accounts.length===1?accounts[0]:`${accounts[0]} 等 ${accounts.length} 个账户`}
async function openRiskEvidence(row:RiskClue){selectedRisk.value=row;riskTransactions.value=[];riskDetailVisible.value=true;riskDetailLoading.value=true;try{const detail=await fetchRiskClueDetail(projectId.value,row.id);selectedRisk.value=detail;if(detail.involved_transactions?.length)riskTransactions.value=await fetchGraphEdgeTransactions(projectId.value,'both',detail.involved_transactions.slice(0,500))}catch(error){showError(error,'加载风险线索的完整依据失败')}finally{riskDetailLoading.value=false}}
function openEvidence(row:TransactionPreview){evidenceTransaction.value=row;evidenceVisible.value=true}

function riskLabel(level: string) { return ({ critical: '极高', high: '高', medium: '中', low: '低' } as Record<string,string>)[level] || level }
function riskTag(level: string) { return level === 'critical' || level === 'high' ? 'danger' : level === 'medium' ? 'warning' : 'info' }
function reviewStatusLabel(status: string) { return ({ pending: '待核查', reviewed: '已确认', excluded: '已排除' } as Record<string,string>)[status] || status }
function score(value: number | string) { return Number(value || 0).toFixed(1) }
function clampedScore(value:number|undefined){return Math.max(0,Math.min(100,Number(value||0)))}
function evidenceStrength(value:number|undefined){const amount=clampedScore(value);return amount>=85?'依据较充分':amount>=60?'有一定依据':amount>=30?'依据偏弱':'需要补充核实'}
function enhancedQualityWarning(row:EnhancedClue){
  const saved=(row.missing_elements||[]).filter(item=>['原始流水质量','材料覆盖不足','只能作为待核线索','不能作为确定性结论'].some(marker=>String(item).includes(marker)))
  if(saved.length)return [...new Set(saved)].join(' ')
  const weights=systemSettings.value.enhanced_score_weights||{}
  const evidenceThreshold=Number(weights.evidence_warning_threshold??60)
  const dataThreshold=Number(weights.transaction_quality_warning_threshold??70)
  const warnings:string[]=[]
  if(Number(row.data_quality_score||0)<dataThreshold)warnings.push(`原始流水质量为 ${score(row.data_quality_score||0)} 分，只能作为待核线索，请先核对原始文件、交易金额、账号和交易对手。`)
  if(Number(row.evidence_completeness_score||0)<evidenceThreshold)warnings.push(`材料覆盖程度为 ${score(row.evidence_completeness_score||0)} 分，请先补齐职权、关系、履职事项或专项资金依据。`)
  return warnings.join(' ')
}
function profileRiskLabel(level:string){return level==='critical'||level==='high'?'优先核查':level==='medium'?'需要核查':'辅助观察'}
function profileScoreParts(row:AlgorithmProfile){return [{label:'规则命中',value:Number(row.rule_risk_score||0)},{label:'金额变化',value:Number(row.behavior_risk_score||0)},{label:'转出速度',value:Number(row.temporal_risk_score||0)},{label:'账户联系',value:Number(row.graph_risk_score||0)}].map(item=>({...item,value:Math.max(0,Math.min(100,item.value))}))}
function dimensionLabel(value:string){return ({规则:'规则命中',金额变化:'金额变化',转出速度:'转出速度',账户联系:'账户联系',数据质量:'数据质量'} as Record<string,string>)[value]||value}
function naturalReason(value:string){return String(value||'').replace(/程度0\.0000/g,'程度较低').replace(/程度1\.0000/g,'程度较高')}
function profileRowClass({row}:{row:AlgorithmProfile}){return row.risk_level==='critical'||row.risk_level==='high'?'priority-row':row.risk_level==='medium'?'attention-row':''}
function profileFieldLabel(value:string){const fixed=({main_subject_id:'未选择主要对象',main_subject_not_found:'主要对象不存在',subject_enhanced_profile:'尚未确认任职身份和职权','主体任职时间与项目调查期间不重合':'任职时间与调查期间不重合','缺少职务':'缺少具体职务','缺少调查期间有效职权':'缺少调查期间有效职权'} as Record<string,string>)[value];if(fixed)return fixed;const options=[...profileOptionCatalog.value.subject_types,...profileOptionCatalog.value.authority_groups.flatMap(group=>group.options),...profileOptionCatalog.value.resource_groups.flatMap(group=>group.options)];return options.find(item=>item.value===value)?.label||value}
function subjectName(id:string){return people.value.find(item=>item.person_id===id)?.person_name||'主要对象'}
function scenarioLabel(value:string){return ({GOVERNMENT_PROJECT_FUND_TO_RELATED_ACCOUNT:'工程或专项资金流向关系人',SOE_FUNDS_TO_RELATED_ACCOUNT:'国企项目或单位资金流向关联账户',PUBLIC_INSTITUTION_FUNDS_TO_RELATED_ACCOUNT:'事业单位项目、采购或专项资金流向关联账户',NON_STATE_ENTERPRISE_RESTRICTED_FUNDS_TO_RELATED_ACCOUNT:'企业项目或受限用途资金流向关联账户',VILLAGE_GOVERNMENT_ASSIST_FUND_TO_RELATED_ACCOUNT:'协助政府管理资金流向关联账户',VILLAGE_COLLECTIVE_FUND_TO_RELATED_ACCOUNT:'村集体资金流向关联账户',VILLAGE_PUBLIC_COLLECTIVE_FUND_TO_RELATED_ACCOUNT:'村级公共或集体资金流向关联账户'} as Record<string,string>)[value]||value}
function fundTypeLabel(value:string){return ({LAND_COMPENSATION:'征地补偿资金',RELIEF_FUNDS:'救济资金',DISASTER_RELIEF:'救灾资金',SOCIAL_ASSISTANCE:'社会救助资金',SUBSIDY_FUNDS:'补贴资金',AGRICULTURAL_SUBSIDY:'农业补贴',RURAL_REVITALIZATION:'乡村振兴资金',POVERTY_ALLEVIATION:'扶贫资金',PROJECT_CONSTRUCTION_FUNDS:'工程建设资金',RESEARCH_FUNDS:'科研经费',EDUCATION_FUNDS:'教育资金',MEDICAL_FUNDS:'医疗资金',SOCIAL_SECURITY_FUNDS:'社会保障资金',STATE_ASSET_OPERATION_FUNDS:'国有资产运营资金',SOE_PROJECT_FUNDS:'国企项目资金',COLLECTIVE_FUNDS:'集体资金',OTHER_SPECIAL_FUNDS:'其他专项资金'} as Record<string,string>)[value]||value}
function specialFundTypeLabel(value:string){return ({SPECIAL_FUND_CONTEXT_IDENTIFIED:'资金性质已识别',SPECIAL_FUND_FAST_OUT:'入账后短期转出',SPECIAL_FUND_RETURN_FLOW:'转出后部分回流',SPECIAL_FUND_CONCENTRATION:'多个账户资金汇集'} as Record<string,string>)[value]||value}
function sourceEngineLabel(value:string){return ({EXISTING_DEFAULT_ENGINE:'默认流水规则',LEGACY_SPECIAL_FUND_ENGINE:'原专项资金规则',SPECIAL_FUND_DETAIL_ENGINE:'专项资金后续流向检测',ORGANIZATION_FUND_FACT_ENGINE:'任职单位资金事实检测',PROFILE_ENHANCED_ENGINE:'主体身份与职权增强分析',GRAPH_ENGINE:'多层资金流向查找',RULE_ENGINE:'规则检测',MANUAL:'人工补充'} as Record<string,string>)[value]||value}
function pathLevelText(path:any){const level=Math.max(1,Number(path?.level||1));return level===1?'任职单位直接付款':`付款后继续查到第 ${level} 层`}
function pathChainText(path:any){const chain=Array.isArray(path?.account_chain)?path.account_chain.filter(Boolean):[];return chain.length?chain.join(' → '):'账户路径待核对'}
function pathKey(path:any,index:number){return `${index}-${Array.isArray(path?.transaction_ids)?path.transaction_ids.join('-'):''}`}
function pathAmount(path:any){return path?.amount as string|number|undefined}
function pathTransactionCount(path:any){return Array.isArray(path?.transaction_ids)?path.transaction_ids.length:0}
function pathStopReason(path:any){return String(path?.stop_reason||'')}
function unifiedSourceTypeLabel(value:string){return ({default:'默认规则',special_fund:'专项资金事实',enhanced:'主体增强'} as Record<string,string>)[value]||value}
function enhancedStatusLabel(value:string){return ({pending:'待核查',reviewed:'已确认',confirmed:'已确认',excluded:'已排除',explained:'已有核实解释',partially_reviewed:'部分已核查'} as Record<string,string>)[value]||value}
function enhancedStatusTag(value:string){return value==='confirmed'||value==='reviewed'?'success':value==='excluded'?'info':value==='explained'||value==='partially_reviewed'?'warning':'danger'}
function dutyEventPeriod(item:any){if(item?.event_date||item?.event_end_date)return `${item.event_date||'开始待核对'}至${item.event_end_date||item.event_date||'结束待核对'}`;return '时间待核对'}
function informationNatureLabel(value:string){return ({objective_record:'客观材料',case_assessment:'办案判断',statement:'人员陈述',system_inference:'系统提示'} as Record<string,string>)[value]||'来源类型待核对'}
function factText(item:any){
  const base=String(item?.description||item?.fact||item?.text||item?.reason||item?.source_text||Object.values(item||{}).filter(value=>typeof value==='string').join('；')||'已关联一项核查依据')
  if(item?.fact_type==='SUBJECT_RELATIONSHIP'){
    const period=item.valid_from||item.valid_to?`${item.valid_from||'起始待核对'}至${item.valid_to||'结束待核对'}`:'有效时间待核对'
    return `${base}；${period}${item.source_text?`；依据：${item.source_text}`:''}`
  }
  if(item?.fact_type==='ACCOUNT_OWNERSHIP'){
    const evidence=Array.isArray(item.ownership_evidence)?item.ownership_evidence:[]
    const details=evidence.slice(0,3).map((entry:any)=>{
      const period=entry.valid_from||entry.valid_to?`${entry.valid_from||'起始待核对'}至${entry.valid_to||'结束待核对'}`:'有效时间待核对'
      return `${period}${entry.source_text?`，依据：${entry.source_text}`:''}`
    })
    return details.length?`${base}；${details.join('；')}`:base
  }
  if(item?.fact_type==='SUBJECT_AUTHORITY'){
    const evidence=[...(Array.isArray(item.authority_evidence)?item.authority_evidence:[]),...(Array.isArray(item.resource_evidence)?item.resource_evidence:[])]
    const details=evidence.map((entry:any)=>{
      const label=profileFieldLabel(entry.authority_tag||entry.resource_tag||'职权或管理资源')
      const period=entry.valid_from||entry.valid_to?`${entry.valid_from||'起始待核对'}至${entry.valid_to||'结束待核对'}`:'有效时间待核对'
      const status=({verified:'已核实',pending:'待核实',system_inference:'系统提示',excluded:'已排除'} as Record<string,string>)[entry.verification_status]||'待核实'
      const confidence=Number.isFinite(Number(entry.confidence))?`，可信度${Math.round(Number(entry.confidence)*100)}%`:''
      const source=entry.source_text||entry.source_id
      return `${label}（${period}，${status}${confidence}${source?`，依据：${source}`:'，依据待补充'}）`
    })
    return details.length?`${base}；${details.join('；')}`:base
  }
  if(item?.fact_type==='DUTY_EVENT'){
    const events=Array.isArray(item.event_evidence)?item.event_evidence:[]
    const details=events.map((event:any)=>{
      const values=[dutyEventPeriod(event),event.project_name?`项目：${event.project_name}`:'',event.contract_id?`合同：${event.contract_id}`:'',event.acceptance_reference?`验收或拨付依据：${event.acceptance_reference}`:'',Array.isArray(event.source_document_ids)&&event.source_document_ids.length?`来源材料：${event.source_document_ids.join('、')}`:'',Array.isArray(event.correlation_reasons)&&event.correlation_reasons.length?`关联理由：${event.correlation_reasons.join('、')}`:''].filter(Boolean)
      return `${event.event_name||profileFieldLabel(event.event_type)||'履职事项'}（${values.join('，')}）`
    })
    return details.length?`${base}；${details.join('；')}`:base
  }
  return base
}

function showError(error: unknown, fallback: string) {
  ElMessage.error(apiErrorText(error,fallback))
}

onMounted(loadProjects)
</script>

<style scoped>
@media(max-width:760px){.enhanced-controls,.profile-toolbar{grid-template-columns:minmax(0,1fr)!important}.enhanced-actions{flex-wrap:wrap;white-space:normal!important}.preview-strip{grid-template-columns:repeat(2,minmax(0,1fr))!important}.preview-strip>div{min-width:0}.risk-detail-metrics,.enhanced-score-evidence{grid-template-columns:minmax(0,1fr)!important}.rule-grid{grid-template-columns:minmax(0,1fr)!important}}
.header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 20px;
}
.header-actions{display:flex;align-items:center;gap:8px}

.toolbar {
  max-width: 720px;
  margin-bottom: 20px;
}

.analysis-mode-panel{margin-bottom:18px;padding:15px 16px;border:1px solid light-dark(#d8e5f2, var(--app-border));background:light-dark(#f8fbff, var(--app-surface))}.mode-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:24px}.mode-heading h3{margin:0 0 5px}.mode-heading p{max-width:860px;margin:0;color:light-dark(#68798e, var(--app-muted));font-size:13px;line-height:1.55}.enhanced-controls{display:grid;grid-template-columns:minmax(260px,1.5fr) 180px 180px auto;gap:12px;align-items:end;margin-top:15px;padding-top:14px;border-top:1px solid light-dark(#dbe6f1, var(--app-border))}.enhanced-controls .el-form-item{margin:0}.enhanced-controls :deep(.el-form-item__label){padding-bottom:5px}.enhanced-controls :deep(.el-select){width:100%}.enhanced-actions{display:flex;align-items:center;justify-content:flex-end;gap:8px;white-space:nowrap}.preview-strip{display:grid;grid-template-columns:repeat(5,minmax(120px,1fr));margin-top:14px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface))}.preview-strip>div{padding:10px 13px;border-right:1px solid light-dark(#dce5ef, var(--app-border))}.preview-strip>div:nth-child(5){border-right:0}.preview-strip span,.preview-strip strong{display:block}.preview-strip span{color:light-dark(#77869a, var(--app-muted));font-size:12px}.preview-strip strong{margin-top:4px;color:light-dark(#254563, var(--app-link))}.preview-strip .el-alert{grid-column:1/-1;border-radius:0}.ok-text{color:light-dark(#16845b, var(--app-positive))!important}
.scenario-assessment-panel{margin-top:10px;border-top:1px solid light-dark(#dce5ef, var(--app-border));border-bottom:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface))}.scenario-assessment-heading{display:flex;align-items:baseline;gap:12px;padding:10px 13px;background:light-dark(#f5f8fc, var(--app-surface))}.scenario-assessment-heading span{color:light-dark(#77869a, var(--app-muted));font-size:12px}.scenario-assessment-row{display:grid;grid-template-columns:minmax(280px,.8fr) minmax(420px,1.2fr);gap:20px;padding:12px 13px;border-top:1px solid light-dark(#e4ebf2, var(--app-border))}.scenario-assessment-main>div{display:flex;align-items:center;gap:9px}.scenario-assessment-main p{margin:5px 0 0;color:light-dark(#5f7085, var(--app-muted));font-size:13px;line-height:1.5}.scenario-assessment-evidence{display:flex;flex-direction:column;gap:4px;font-size:12px;line-height:1.45}

.rule-panel {border:1px solid light-dark(#dce7f5, var(--app-border));margin-bottom:18px;background:light-dark(#f8fbff, var(--app-surface))}.rule-panel :deep(.el-collapse-item__header){padding:0 16px;background:light-dark(#f8fbff, var(--app-surface))}.rule-panel :deep(.el-collapse-item__content){padding:14px 16px 16px}
.profile-section { margin-bottom: 22px; }
.result-switch{display:flex;align-items:center;justify-content:space-between;gap:20px;margin:4px 0 12px;padding-top:14px;border-top:1px solid light-dark(#dce5ef, var(--app-border))}.result-switch h3{margin:0 0 4px}.result-switch span{color:light-dark(#748198, var(--app-muted));font-size:12px}.result-switch-actions{display:flex;align-items:center;justify-content:flex-end;gap:10px;flex-wrap:wrap}.result-status-select{width:150px}.score-change{display:flex;align-items:center;justify-content:center;gap:8px}.score-change span{color:light-dark(#728096, var(--app-muted))}.score-change strong{color:light-dark(#c35252, var(--app-negative))}.enhanced-detail .evidence-section{margin:14px 0;padding:14px 16px;border-left:3px solid light-dark(#cf8a2c, var(--app-warning));background:light-dark(#fff9ef, var(--app-warning-soft))}.evidence-section h4,.evidence-columns h4{margin:0 0 9px}.evidence-section ul,.evidence-columns ul{margin:0;padding-left:20px;line-height:1.75;color:light-dark(#425873, var(--app-link))}.evidence-columns{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:12px 0}.evidence-columns section{padding:14px 16px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface))}
.result-pagination{justify-content:flex-end;padding:12px 4px 2px}
.enhanced-detail .risk-detail-metrics{grid-template-columns:repeat(5,1fr)}.counterevidence-note{margin-top:10px!important;padding:9px 11px;border-left:2px solid light-dark(#4d8fc8, var(--app-link));background:light-dark(#f2f7fd, var(--app-surface));color:light-dark(#536b84, var(--app-link))!important;font-size:12px}
.candidate-heading{margin-top:16px!important;padding-top:12px;border-top:1px solid light-dark(#dce5ef, var(--app-border))}
.enhanced-quality-warning{margin:14px 0 0}
.enhanced-score-evidence{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));margin:12px 0;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#f8fafc, var(--app-surface))}.enhanced-score-evidence>div{display:grid;grid-template-columns:minmax(0,1fr) 88px;align-items:center;gap:7px 12px;padding:12px 14px;border-right:1px solid light-dark(#dce5ef, var(--app-border));border-bottom:1px solid light-dark(#dce5ef, var(--app-border))}.enhanced-score-evidence>div:nth-child(3n){border-right:0}.enhanced-score-evidence>div:nth-last-child(-n+3){border-bottom:0}.enhanced-score-evidence span{grid-column:1/-1;color:light-dark(#64758a, var(--app-muted));font-size:12px}.enhanced-score-evidence strong{color:light-dark(#365673, var(--app-link));font-size:12px;text-align:right}.enhanced-score-evidence :deep(.el-progress){min-width:0}
.analysis-source-section{margin:12px 0;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#f8fafc, var(--app-surface))}.analysis-source-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;padding:12px 14px;border-bottom:1px solid light-dark(#dce5ef, var(--app-border))}.analysis-source-heading h4{margin:0 0 4px}.analysis-source-heading p{margin:0;color:light-dark(#728096, var(--app-muted));font-size:12px}.analysis-source-section dl{display:grid;grid-template-columns:1.4fr 1.6fr .7fr .7fr 1.4fr;margin:0}.analysis-source-section dl>div{min-width:0;padding:11px 13px;border-right:1px solid light-dark(#dce5ef, var(--app-border))}.analysis-source-section dl>div:last-child{border-right:0}.analysis-source-section dt{margin-bottom:6px;color:light-dark(#7b8899, var(--app-muted));font-size:12px}.analysis-source-section dd{display:flex;flex-wrap:wrap;gap:5px;margin:0;overflow-wrap:anywhere;color:light-dark(#314b69, var(--app-link));font-size:12px;line-height:1.55}
.duty-event-section{margin:12px 0;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface))}.duty-event-heading{display:flex;align-items:flex-start;justify-content:space-between;padding:12px 14px;background:light-dark(#f6f9fc, var(--app-surface))}.duty-event-heading h4{margin:0 0 4px}.duty-event-heading p{margin:0;color:light-dark(#728096, var(--app-muted));font-size:12px}.duty-event-heading>span{color:light-dark(#496987, var(--app-link));font-size:12px;font-weight:700}.duty-event-section article{padding:12px 14px;border-top:1px solid light-dark(#dce5ef, var(--app-border))}.duty-event-title{display:flex;align-items:center;gap:8px;margin-bottom:10px;color:light-dark(#2d4867, var(--app-link))}.duty-event-section article dl{display:grid;grid-template-columns:1fr 1.3fr 1.2fr 1fr;margin:0}.duty-event-section article dl>div{min-width:0;padding-right:14px}.duty-event-section dt{margin-bottom:4px;color:light-dark(#7b8899, var(--app-muted));font-size:11px}.duty-event-section dd{margin:0;overflow-wrap:anywhere;color:light-dark(#405873, var(--app-link));font-size:12px;line-height:1.5}.duty-event-match{display:grid;grid-template-columns:120px minmax(0,1fr);gap:12px;margin-top:10px;padding-top:9px;border-top:1px dashed light-dark(#dce5ef, var(--app-border))}.duty-event-match span{color:light-dark(#2e6799, var(--app-link));font-size:12px;font-weight:700}.duty-event-match p{margin:0;color:light-dark(#64758a, var(--app-muted));font-size:12px;line-height:1.55}
.enhanced-path-section{margin:12px 0;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface))}.enhanced-path-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;padding:12px 14px;background:light-dark(#f6f9fc, var(--app-surface))}.enhanced-path-heading h4{margin:0 0 4px}.enhanced-path-heading p{margin:0;color:light-dark(#728096, var(--app-muted));font-size:12px}.enhanced-path-heading>span{color:light-dark(#496987, var(--app-link));font-size:12px;font-weight:700}.enhanced-path-section article{padding:12px 14px;border-top:1px solid light-dark(#dce5ef, var(--app-border))}.enhanced-path-title{display:flex;align-items:center;justify-content:space-between;gap:14px;color:light-dark(#2d4867, var(--app-link))}.enhanced-path-title b{color:light-dark(#137d5d, var(--app-accent))}.enhanced-path-section article p{margin:8px 0 4px;overflow-wrap:anywhere;color:light-dark(#405873, var(--app-link));line-height:1.55}.enhanced-path-section article small{color:light-dark(#748198, var(--app-muted))}
.analysis-limitations{min-height:360px;padding:16px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#f8fafc, var(--app-surface))}.limitation-list{display:grid;gap:10px}.limitation-list article{display:grid;grid-template-columns:34px minmax(0,1fr) auto;align-items:center;gap:14px;padding:16px;border:1px solid light-dark(#e1e7ee, var(--app-border));background:light-dark(#fff, var(--app-surface))}.limitation-icon{display:grid;place-items:center;width:30px;height:30px;border:1px solid light-dark(#e3b46d, var(--app-warning));border-radius:50%;color:light-dark(#a6660e, var(--app-warning));font-weight:700;background:light-dark(#fff8ec, var(--app-warning-soft))}.limitation-list h4{margin:0 0 5px;color:light-dark(#30455e, var(--app-link))}.limitation-list p{margin:0 0 5px;color:light-dark(#596b80, var(--app-muted))}.limitation-list span{color:light-dark(#8793a1, var(--app-muted));font-size:12px}
.history-intro{display:grid;gap:5px;margin-bottom:14px;padding:13px 15px;border-left:3px solid light-dark(#4d8fc8, var(--app-link));background:light-dark(#f1f7fd, var(--app-surface))}.history-intro strong{color:light-dark(#2d4b69, var(--app-link))}.history-intro span,.history-mode span,.history-result span,.history-config span{color:light-dark(#738296, var(--app-muted));font-size:12px}.history-mode,.history-result,.history-config{display:grid;gap:5px}.history-mode strong{color:light-dark(#294867, var(--app-link))}.history-result{grid-template-columns:repeat(3,max-content);gap:5px 14px}.history-config span{line-height:1.45}
.history-duration-detail{display:grid;gap:8px}.history-duration-detail>strong{color:light-dark(#284a69, var(--app-link));margin-bottom:2px}.history-duration-detail>div{display:flex;justify-content:space-between;gap:18px;padding-top:7px;border-top:1px solid light-dark(#edf1f5, var(--app-border))}.history-duration-detail span{color:light-dark(#6f7f91, var(--app-muted))}.history-duration-detail b{color:light-dark(#2d465e, var(--app-link));font-weight:600}
.history-note{margin-top:12px}
.history-failure{margin-top:4px;color:light-dark(#c45656, var(--app-negative));font-size:11px}
.risk-toolbar{display:flex;align-items:center;gap:16px;margin:0 0 12px;min-height:34px}.risk-toolbar .muted{font-size:12px}.risk-batch-actions{display:flex;align-items:center;gap:8px;margin-left:auto}.risk-batch-actions strong{color:light-dark(#315f8e, var(--app-link));font-size:13px}
.subheader { display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:10px; }
.subheader p { margin:0; }
.profile-overview{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:12px 0;border:1px solid light-dark(#dce5ef, var(--app-border))}.profile-overview>div{padding:13px 15px;border-right:1px solid light-dark(#dce5ef, var(--app-border))}.profile-overview>div:last-child{border-right:0}.profile-overview span,.profile-overview strong{display:block}.profile-overview span{color:light-dark(#748198, var(--app-muted));font-size:12px}.profile-overview strong{margin-top:5px;color:light-dark(#203d61, var(--app-link));font-size:20px}.danger-text{color:light-dark(#c74f4f, var(--app-negative))!important}.warning-text{color:light-dark(#b57517, var(--app-warning))!important}.profile-toolbar{display:grid;grid-template-columns:minmax(260px,420px) 180px 1fr;align-items:center;gap:10px;margin-bottom:12px}.profile-toolbar>span{justify-self:end;color:light-dark(#748198, var(--app-muted));font-size:13px}.profile-account{display:grid;gap:5px}.profile-account>div{display:flex;align-items:center;gap:8px;min-width:0}.profile-account strong{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:light-dark(#233f60, var(--app-link))}.profile-account>span{color:light-dark(#53677f, var(--app-muted));font-family:ui-monospace,SFMono-Regular,Menlo,monospace}.profile-account small{color:light-dark(#8390a1, var(--app-muted))}.priority-score{display:grid;justify-items:center;gap:6px}.priority-score>strong{font-size:23px;color:light-dark(#234d79, var(--app-link));font-variant-numeric:tabular-nums}.priority-score small{color:light-dark(#8793a2, var(--app-muted))}.score-grid{display:grid;grid-template-columns:1fr 1fr;gap:9px 18px}.score-grid>div{display:grid;grid-template-columns:70px minmax(80px,1fr) 30px;align-items:center;gap:8px}.score-grid span{color:light-dark(#5f7086, var(--app-muted));font-size:12px}.score-grid strong{text-align:right;color:light-dark(#334b68, var(--app-link));font-size:12px;font-variant-numeric:tabular-nums}.quality-line{margin-top:10px;color:light-dark(#7c899a, var(--app-muted));font-size:12px}.reason-list{display:grid;gap:8px;margin:0;padding:0;list-style:none}.reason-list li{display:grid;grid-template-columns:72px minmax(0,1fr);gap:8px;line-height:1.45}.reason-list b{color:light-dark(#314966, var(--app-link));font-size:12px}.reason-list span{color:light-dark(#68778b, var(--app-muted));font-size:12px}.profile-section :deep(.el-table__row.priority-row>td){background:light-dark(#fff5f5, var(--app-surface))}.profile-section :deep(.el-table__row.attention-row>td){background:light-dark(#fffaf0, var(--app-warning-soft))}.profile-section :deep(.el-table__body tr:hover>td){background:light-dark(#f2f7fd, var(--app-surface))!important}
.clue-summary,.clue-scope,.clue-reason{display:grid;gap:5px}.clue-summary>div{display:flex;align-items:center;gap:8px}.clue-summary strong{color:light-dark(#263f5d, var(--app-link))}.clue-summary>span,.clue-scope span,.clue-reason span,.clue-reason small{color:light-dark(#758398, var(--app-muted));font-size:12px}.clue-scope strong{color:light-dark(#304b6b, var(--app-link))}.clue-scope span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}.clue-reason strong{color:light-dark(#405873, var(--app-link));line-height:1.45}.clue-reason span,.clue-reason small{line-height:1.45}.risk-toolbar+ .el-table :deep(.el-table__row){cursor:pointer}.risk-toolbar+ .el-table :deep(.el-table__cell){padding:10px 0}.risk-detail{padding:0 22px 28px}.risk-detail-head{position:sticky;z-index:2;top:0;display:flex;align-items:flex-start;justify-content:space-between;padding:20px 0 15px;border-bottom:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface))}.risk-detail-head>div>span{color:light-dark(#1768b2, var(--app-link));font-size:12px;font-weight:700}.risk-detail-head h3{margin:4px 0 5px}.risk-detail-head p{margin:0;color:light-dark(#748198, var(--app-muted))}.risk-detail-metrics{display:grid;grid-template-columns:repeat(4,1fr);margin:14px 0;border:1px solid light-dark(#dce5ef, var(--app-border))}.risk-detail-metrics>div{padding:12px 14px;border-right:1px solid light-dark(#dce5ef, var(--app-border))}.risk-detail-metrics>div:last-child{border-right:0}.risk-detail-metrics span,.risk-detail-metrics strong{display:block}.risk-detail-metrics span{color:light-dark(#7b8899, var(--app-muted));font-size:12px}.risk-detail-metrics strong{margin-top:5px;color:light-dark(#254665, var(--app-link));font-size:18px}.risk-explanation{padding:14px 16px;border-left:3px solid light-dark(#d29a39, var(--app-warning));background:light-dark(#fff9ef, var(--app-warning-soft))}.risk-explanation h4{margin:0 0 8px}.risk-explanation p{margin:5px 0;line-height:1.65}.risk-explanation .el-alert{margin-top:10px}.detail-actions{display:flex;align-items:center;justify-content:space-between;margin:18px 0 10px}.detail-actions strong,.detail-actions span{display:block}.detail-actions span{margin-top:4px;color:light-dark(#748198, var(--app-muted));font-size:12px}.risk-detail :deep(.el-table__row){cursor:pointer}.income-value{color:light-dark(#16845b, var(--app-positive));font-weight:650}.expense-value{color:light-dark(#d05b52, var(--app-negative));font-weight:650}
.fund-amount{color:light-dark(#b54e48, var(--app-negative));font-variant-numeric:tabular-nums}
.source-tags{display:flex;flex-wrap:wrap;gap:6px}
.unified-source-list{display:grid;gap:8px}
.unified-source-list article{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 12px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface))}
.unified-source-list article>div{display:grid;grid-template-columns:max-content minmax(0,1fr);align-items:center;gap:4px 9px;min-width:0}
.unified-source-list article strong{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:light-dark(#304b6b, var(--app-link))}
.unified-source-list article span,.unified-source-list article small{grid-column:2;color:light-dark(#7b8899, var(--app-muted));font-size:12px;line-height:1.5}
.unified-source-list article small{color:light-dark(#5d7087, var(--app-muted))}
.unified-source-list article .source-quality-warning{color:light-dark(#a66713, var(--app-warning))}

h2,
h3 {
  margin: 0 0 12px;
}
@media(max-width:1200px){.enhanced-controls{grid-template-columns:1fr 1fr}.enhanced-actions{justify-content:flex-start}.preview-strip{grid-template-columns:repeat(3,1fr)}.scenario-assessment-row{grid-template-columns:1fr}}
@media(max-width:1100px){.profile-overview,.risk-detail-metrics,.enhanced-detail .risk-detail-metrics,.enhanced-score-evidence{grid-template-columns:repeat(2,1fr)}.analysis-source-section dl{grid-template-columns:repeat(2,1fr)}.analysis-source-section dl>div{border-bottom:1px solid light-dark(#dce5ef, var(--app-border))}.duty-event-section article dl{grid-template-columns:repeat(2,1fr);gap:10px}.profile-toolbar{grid-template-columns:1fr 1fr}.profile-toolbar>span{justify-self:start}.score-grid{grid-template-columns:1fr}.mode-heading,.result-switch{align-items:stretch;flex-direction:column}.evidence-columns{grid-template-columns:1fr}}
</style>
