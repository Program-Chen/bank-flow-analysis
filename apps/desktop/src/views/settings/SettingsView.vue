<template>
  <div class="section">
    <div class="header"><div><h2>{{ pageTitle('/settings') }}</h2></div><el-button type="primary" :loading="saving" @click="saveSettings">保存设置</el-button></div>
    <el-tabs v-model="activeTab" tab-position="left" class="settings-tabs">
      <el-tab-pane label="本地引擎" name="engines">
        <div class="settings-grid"><section class="settings-group"><h3>运行方式</h3><el-form label-position="top"><el-form-item label="数据存放位置"><el-input model-value="本机" disabled/></el-form-item><el-form-item label="OCR 引擎"><el-select v-model="settingsForm.ocr_engine"><el-option label="自动选择可用引擎" value="auto"/><el-option v-for="item in ocrEngines" :key="item.id" :label="`${item.name}${item.available?'':'（未安装）'}`" :value="item.id" :disabled="!item.available"/></el-select></el-form-item></el-form></section><section class="settings-group"><div class="group-head"><h3>本地自然语言模型</h3><el-switch v-model="settingsForm.ollama_enabled"/></div><el-form label-position="top"><el-form-item label="Ollama 地址"><el-input v-model="settingsForm.ollama_url"/></el-form-item><el-form-item label="模型名称"><el-input v-model="settingsForm.ollama_model"/></el-form-item><el-form-item><el-button :loading="checkingOllama" @click="testOllama">检测本地模型</el-button><el-tag v-if="ollamaStatus" :type="ollamaStatus.available?'success':'danger'">{{ ollamaStatus.available?'可用':'不可用' }}</el-tag></el-form-item></el-form></section></div>
      </el-tab-pane>
      <el-tab-pane label="识别与分析" name="analysis">
        <div class="settings-grid"><section class="settings-group"><h3>模板匹配</h3><el-form label-position="top"><el-form-item label="自动使用模板分数"><el-slider v-model="settingsForm.template_auto_threshold" :min="70" :max="100" show-input/></el-form-item><el-form-item label="进入重点校验分数"><el-slider v-model="settingsForm.template_review_threshold" :min="40" :max="90" show-input/></el-form-item></el-form></section><section class="settings-group"><h3>数据质量</h3><el-form label-position="top"><el-form-item label="低置信度复核阈值"><el-slider v-model="settingsForm.low_confidence_threshold" :min="0.5" :max="0.99" :step="0.01" show-input/></el-form-item><p class="muted">余额不连续仍始终进入人工复核，不受该阈值影响。</p></el-form></section></div>
        <section class="settings-group enhanced-settings"><div><h3>主体身份与职权增强分析</h3><p class="muted">初次启用建议先在测试项目验证。关闭全部开关后，风险分析恢复升级前行为。</p></div><div class="feature-switches"><label><span><strong>显示增强分析界面</strong><small>在风险线索和报告页面显示增强分析入口</small></span><el-switch v-model="settingsForm.enable_enhanced_result_ui"/></label><label><span><strong>启用主体增强扫描</strong><small>允许结合任职、职权、关系人和履职事项运行深度扫描</small></span><el-switch v-model="settingsForm.enable_subject_profile_enhanced_scan"/></label><label><span><strong>检查单位资金直接流向</strong><small>仅检查已核实任职单位账户流向本人、关系人或控制单位的较大金额交易</small></span><el-switch v-model="settingsForm.enable_organization_fund_fact_detector"/></label><label class="threshold-setting"><span><strong>单位资金最低检查金额</strong><small>低于该金额的交易不进入单位资金增强扫描</small></span><el-input-number v-model="settingsForm.organization_fund_fact_thresholds.minimum_amount" :min="1000" :max="10000000" :step="10000" controls-position="right"/></label><label><span><strong>复用专项资金检测</strong><small>将既有专项资金异常结果用于增强研判</small></span><el-switch v-model="settingsForm.enable_legacy_special_fund_adapter"/></label><label><span><strong>深挖专项资金后续流向</strong><small>从已确认的专项资金入账继续检查快速转出、部分回流和多人资金汇集</small></span><el-switch v-model="settingsForm.enable_special_fund_detail_detectors"/></label><label><span><strong>自动识别专项资金背景</strong><small>项目存在明确专项资金信息时自动启用相关场景</small></span><el-switch v-model="settingsForm.enable_special_fund_auto_activation"/></label><label><span><strong>合并重复线索</strong><small>同一批交易被多种规则命中时合并展示</small></span><el-switch v-model="settingsForm.enable_unified_clue_merge"/></label></div></section>
      </el-tab-pane>
      <el-tab-pane label="安全与数据" name="security">
        <div class="settings-grid"><section class="settings-group"><h3>敏感信息</h3><el-form label-position="top"><el-form-item label="默认脱敏显示"><el-switch v-model="settingsForm.mask_sensitive_data"/></el-form-item><el-form-item label="导出水印"><el-input v-model="settingsForm.export_watermark"/></el-form-item><el-form-item label="闲置锁定（分钟）"><el-input-number v-model="settingsForm.idle_lock_minutes" :min="5" :max="240"/></el-form-item></el-form></section><section class="settings-group"><h3>备份与恢复</h3><el-form label-position="top"><el-form-item label="默认备份路径"><el-input v-model="settingsForm.backup_path" placeholder="未设置时使用系统数据目录"/></el-form-item><p class="muted">备份应包含 SQLite、DuckDB、原始文件和模板库。</p></el-form></section></div>
      </el-tab-pane>
      <el-tab-pane label="账户识别库" name="bank-library">
        <div class="bank-library-head">
          <div><h3>银行账户识别库</h3><p class="muted">导入时自动核对账号、银行卡 BIN 和开户行号，人工纠正后对所有项目生效。</p></div>
          <div class="bank-library-actions"><el-button @click="recognizeVisible=true">测试账号</el-button><el-button type="primary" @click="openBankRule()">新增规则</el-button></div>
        </div>
        <el-alert type="info" :closable="false" show-icon title="银行卡 BIN 只能识别发卡机构，具体支行需以流水原文或开户行号为准。普通对公账号不会仅凭前几位自动猜测。"/>
        <div class="bank-library-summary"><span>精确账号 <strong>{{ bankCounts.account_exact||0 }}</strong></span><span>卡 BIN <strong>{{ bankCounts.card_bin||0 }}</strong></span><span>机构代码 <strong>{{ bankCounts.bank_code||0 }}</strong></span><span>已停用 <strong>{{ bankCounts.disabled||0 }}</strong></span></div>
        <div class="bank-library-toolbar">
          <el-input v-model="bankFilters.keyword" clearable placeholder="搜索账号、代码或银行" @keyup.enter="resetBankSearch"/>
          <el-select v-model="bankFilters.identifier_type" clearable placeholder="全部规则" @change="resetBankSearch"><el-option v-for="item in bankTypeOptions" :key="item.value" :label="item.label" :value="item.value"/></el-select>
          <el-select v-model="bankFilters.status" clearable placeholder="全部状态" @change="resetBankSearch"><el-option label="启用" value="active"/><el-option label="停用" value="disabled"/></el-select>
          <el-button @click="resetBankSearch">查询</el-button>
          <el-select v-model="bankApplyProject" clearable filterable placeholder="选择要重新识别的项目"><el-option v-for="item in projects" :key="item.id" :label="item.project_name" :value="item.id"/></el-select>
          <el-button :loading="bankApplying" :disabled="!bankApplyProject" @click="applyBankLibrary">重新识别已有流水</el-button>
        </div>
        <el-table v-loading="bankLoading" :data="bankEntries" stripe class="content-table bank-library-table" @row-click="openBankRule">
          <el-table-column label="规则类型" width="150"><template #default="{row}">{{ bankTypeName(row.identifier_type) }}</template></el-table-column>
          <el-table-column prop="identifier_value" label="识别值" min-width="190"/>
          <el-table-column prop="bank_name" label="银行机构" min-width="180"/>
          <el-table-column prop="bank_short_code" label="银行简称代码" width="130"><template #default="{row}">{{ row.bank_short_code || '—' }}</template></el-table-column>
          <el-table-column label="卡种" width="108"><template #default="{row}">{{ cardTypes[row.card_type] || '—' }}</template></el-table-column>
          <el-table-column label="卡号长度" width="98"><template #default="{row}">{{ row.card_number_length || '—' }}</template></el-table-column>
          <el-table-column prop="branch_name" label="具体支行" min-width="220"><template #default="{row}">{{ row.branch_name||'-' }}</template></el-table-column>
          <el-table-column label="可信度" width="100"><template #default="{row}">{{ Math.round(Number(row.confidence||0)*100) }}%</template></el-table-column>
          <el-table-column label="来源" width="125"><template #default="{row}">{{ bankSourceName(row.source_type) }}</template></el-table-column>
          <el-table-column prop="evidence_count" label="依据次数" width="100"/>
          <el-table-column label="状态" width="90"><template #default="{row}"><el-tag :type="row.status==='active'?'success':'info'">{{ row.status==='active'?'启用':'停用' }}</el-tag></template></el-table-column>
          <el-table-column label="操作" width="130" fixed="right"><template #default="{row}"><el-button link type="primary" @click.stop="openBankRule(row)">修改</el-button><el-button link type="danger" @click.stop="removeBankRule(row)">{{ row.source_type==='system_seed'?'停用':'删除' }}</el-button></template></el-table-column>
        </el-table>
        <el-pagination class="bank-pagination" background layout="total, prev, pager, next" :total="bankTotal" :page-size="bankPageSize" :current-page="bankPage" @current-change="changeBankPage"/>
        <el-dialog v-model="bankEditorVisible" :title="editingBankRule?'修改识别规则':'新增识别规则'" width="min(660px,94vw)" destroy-on-close>
          <el-alert v-if="bankForm.identifier_type==='account_prefix'" type="warning" :closable="false" title="普通银行账号前缀并非通用标准，只应根据本地银行明确规则添加。"/>
          <el-form label-position="top" class="bank-rule-form">
            <el-form-item label="规则类型">
              <el-select v-model="bankForm.identifier_type">
                <el-option v-for="item in bankTypeOptions" :key="item.value" :label="item.label" :value="item.value" />
              </el-select>
            </el-form-item>
            <el-form-item label="识别值"><el-input v-model="bankForm.identifier_value" placeholder="账号、BIN 或银行机构代码" /></el-form-item>
            <el-form-item label="银行机构"><el-input v-model="bankForm.bank_name" placeholder="例如中国建设银行" /></el-form-item>
            <el-form-item label="具体支行（可不填）"><el-input v-model="bankForm.branch_name" /></el-form-item>
            <template v-if="bankForm.identifier_type === 'card_bin'">
              <el-form-item label="银行简称代码"><el-input v-model="bankForm.bank_short_code" placeholder="例如 ICBC" /></el-form-item>
              <el-form-item label="卡种">
                <el-select v-model="bankForm.card_type" clearable>
                  <el-option v-for="(label, code) in cardTypes" :key="code" :label="label" :value="code" />
                </el-select>
              </el-form-item>
              <el-form-item label="卡号长度"><el-input-number v-model="bankForm.card_number_length" :min="15" :max="19" :step="1" /></el-form-item>
            </template>
            <el-form-item label="可信度"><el-slider v-model="bankConfidencePercent" :min="50" :max="100" show-input /></el-form-item>
            <el-form-item label="状态">
              <el-radio-group v-model="bankForm.status">
                <el-radio-button value="active">启用</el-radio-button>
                <el-radio-button value="disabled">停用</el-radio-button>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="备注"><el-input v-model="bankForm.notes" type="textarea" :rows="3" /></el-form-item>
          </el-form>
          <template #footer><el-button @click="bankEditorVisible=false">取消</el-button><el-button type="primary" :loading="bankSaving" @click="saveBankRule">保存规则</el-button></template>
        </el-dialog>
        <el-dialog v-model="recognizeVisible" title="测试银行账户识别" width="min(700px,94vw)" destroy-on-close>
          <el-form label-position="top" class="bank-test-form"><el-form-item label="银行账号"><el-input v-model="recognizeForm.account_number" clearable/></el-form-item><el-form-item label="银行卡号"><el-input v-model="recognizeForm.card_number" clearable/></el-form-item><el-form-item label="开户行号"><el-input v-model="recognizeForm.bank_code" clearable/></el-form-item><el-form-item label="材料中的开户行原文"><el-input v-model="recognizeForm.explicit_bank_name" clearable/></el-form-item></el-form>
          <el-button type="primary" :loading="recognizing" @click="testBankRecognition">开始识别</el-button>
          <div v-if="recognizeResult" class="recognize-result" :class="recognizeResult.status">
            <strong>{{ recognizeResult.display_name || recognitionStatusName(recognizeResult.status) }}</strong>
            <span v-if="recognizeResult.status === 'recognized'">{{ Math.round(recognizeResult.confidence * 100) }}%</span>
            <p>{{ recognizeResult.basis }}</p>
            <el-descriptions v-if="recognizeResult.card_bin" :column="2" border class="bank-card-details">
              <el-descriptions-item label="发卡银行">{{ recognizeResult.bank_name }}</el-descriptions-item>
              <el-descriptions-item label="银行简称代码">{{ recognizeResult.bank_short_code || '未收录' }}</el-descriptions-item>
              <el-descriptions-item label="卡种">{{ recognizeResult.card_type_name || '未确认' }}</el-descriptions-item>
              <el-descriptions-item label="命中 BIN">{{ recognizeResult.card_bin }}</el-descriptions-item>
              <el-descriptions-item label="卡号长度">{{ recognizeResult.card_number_length ? recognizeResult.card_number_length + ' 位' : '未收录' }}</el-descriptions-item>
            </el-descriptions>
            <ul v-if="recognizeResult.candidates.length > 1">
              <li v-for="(item, index) in recognizeResult.candidates" :key="index">
                {{ [item.branch_name || item.bank_name, item.bank_short_code, item.card_type_name, item.card_bin,
                  item.card_number_length ? item.card_number_length + ' 位' : null].filter(Boolean).join(' · ') }}
              </li>
            </ul>
          </div>
        </el-dialog>
      </el-tab-pane>
      <el-tab-pane label="任务中心" name="tasks">
        <el-alert title="当前版本默认离线运行。OCR、报告和批量处理任务均在本机执行。" type="info" :closable="false" />
        <el-table :data="tasks" stripe class="content-table"><el-table-column prop="task_type" label="类型" width="150"><template #default="{row}">{{ taskName(row.task_type) }}</template></el-table-column><el-table-column prop="status" label="状态" width="110"><template #default="{row}"><el-tag :type="row.status==='completed'?'success':row.status==='failed'||row.status==='cancelled'?'danger':'warning'">{{ taskStatus(row.status) }}</el-tag></template></el-table-column><el-table-column prop="progress" label="进度" width="90"><template #default="{row}">{{ row.progress }}%</template></el-table-column><el-table-column prop="message" label="说明" min-width="260"/><el-table-column prop="created_at" label="开始时间" width="190"><template #default="{row}">{{ formatLocalDateTime(row.created_at) }}</template></el-table-column><el-table-column prop="finished_at" label="结束时间" width="190"><template #default="{row}">{{ formatLocalDateTime(row.finished_at) }}</template></el-table-column><el-table-column label="操作" width="150"><template #default="{row}"><el-button v-if="row.can_cancel" link type="danger" @click="cancelTask(row)">取消</el-button><el-button v-if="row.can_retry" link type="primary" @click="retryTask(row)">重试</el-button><span v-if="!row.can_cancel&&!row.can_retry" class="muted">-</span></template></el-table-column></el-table>
      </el-tab-pane>
      <el-tab-pane label="模板管理" name="templates">
        <div class="template-toolbar"><el-select v-model="projectId" filterable placeholder="选择项目"><el-option v-for="item in projects" :key="item.id" :label="`${item.project_name}（${item.project_code}）`" :value="item.id"/></el-select><el-select v-model="sourceFileId" filterable placeholder="选择样本流水"><el-option v-for="item in files" :key="item.id" :label="item.original_filename" :value="item.id"/></el-select><el-button type="primary" :disabled="!selectedFile" @click="calibrationVisible=true">使用样本调整模板</el-button></div>
        <el-alert title="字段调整需要原始样本作为坐标依据。选择样本后打开校准器，确认结果会更新匹配到的模板或创建新模板。" type="info" :closable="false" />
        <el-table :data="templates" stripe class="content-table clickable-template-table" @row-click="openTemplateEditor">
          <el-table-column prop="template_name" label="模板名称" min-width="220"/><el-table-column prop="bank_name" label="银行" min-width="160"/><el-table-column prop="file_type" label="类型" width="90"/><el-table-column prop="template_version" label="版本" width="110"/>
          <el-table-column prop="field_mapping_json" label="标准字段数" width="125"><template #default="{row}">{{ mappingCount(row) }}</template></el-table-column><el-table-column prop="match_threshold" label="匹配阈值" width="110"/><el-table-column prop="updated_at" label="更新时间" width="190"><template #default="{row}">{{ formatLocalDateTime(row.updated_at) }}</template></el-table-column>
          <el-table-column label="操作" width="100" fixed="right"><template #default="{row}"><el-button link type="primary" @click.stop="openTemplateEditor(row)">修改</el-button></template></el-table-column>
        </el-table>
        <TemplateCalibrationDialog v-model="calibrationVisible" :project-id="projectId" :file="selectedFile" @confirmed="templateAdjusted" />
        <el-dialog v-model="templateEditorVisible" title="修改通用流水模板" width="min(920px,94vw)" destroy-on-close>
          <el-alert title="这里修改的模板对所有项目生效。标准字段用于告诉系统：银行原表头应当存到哪一列。" type="info" :closable="false"/>
          <el-form label-position="top" class="template-edit-form"><el-form-item label="模板名称"><el-input v-model="templateForm.template_name" maxlength="120"/></el-form-item><el-form-item label="银行名称"><el-input v-model="templateForm.bank_name"/></el-form-item><el-form-item label="版本"><el-input v-model="templateForm.template_version"/></el-form-item><el-form-item label="自动匹配阈值"><el-input-number v-model="templateForm.match_threshold" :min="0" :max="100" :step="1"/></el-form-item></el-form>
          <div class="mapping-heading"><div><strong>字段对应关系</strong><span>修改后，下次导入同类流水会直接使用</span></div><el-button @click="addMappingRow">新增对应关系</el-button></div>
          <el-table :data="templateMappingRows" border max-height="410" empty-text="当前模板还没有字段对应关系"><el-table-column label="标准字段" min-width="220"><template #default="{row}"><el-select v-model="row.field" filterable><el-option v-for="item in standardFieldOptions" :key="item.value" :label="item.label" :value="item.value"/></el-select></template></el-table-column><el-table-column label="银行原表头" min-width="220"><template #default="{row}"><el-input v-model="row.value" placeholder="例如：贷方发生额"/></template></el-table-column><el-table-column label="工作表/区域" min-width="170"><template #default="{row}"><el-input v-model="row.scope" placeholder="可不填"/></template></el-table-column><el-table-column label="操作" width="80"><template #default="{$index}"><el-button link type="danger" @click="templateMappingRows.splice($index,1)">删除</el-button></template></el-table-column></el-table>
          <template #footer><el-button @click="templateEditorVisible=false">取消</el-button><el-button type="primary" :loading="templateSaving" @click="saveTemplateEditor">保存模板</el-button></template>
        </el-dialog>
      </el-tab-pane>
      <el-tab-pane label="分析快照" name="snapshots">
        <div class="template-toolbar"><el-select v-model="projectId" filterable placeholder="选择项目"><el-option v-for="item in projects" :key="item.id" :label="`${item.project_name}（${item.project_code}）`" :value="item.id"/></el-select><el-button :disabled="!projectId" @click="loadSnapshots">刷新快照</el-button></div>
        <el-alert title="分析快照固化保存时的统计范围和结果，不会随着后续导入或修改自动变化，可用于前后对比和报告核查。" type="info" :closable="false" />
        <el-table :data="snapshots" stripe class="content-table"><el-table-column prop="snapshot_name" label="快照名称" min-width="220"/><el-table-column prop="snapshot_type" label="类型" width="110"/><el-table-column prop="scope.scope_type" label="分析范围" min-width="260"><template #default="{row}">{{ snapshotScope(row) }}</template></el-table-column><el-table-column prop="result.items.length" label="统计项目" width="110"><template #default="{row}">{{ snapshotCount(row) }}</template></el-table-column><el-table-column prop="created_at" label="保存时间" width="190"><template #default="{row}">{{ formatLocalDateTime(row.created_at) }}</template></el-table-column><el-table-column label="操作" width="90"><template #default="{row}"><el-button link type="danger" @click="removeSnapshot(row)">删除</el-button></template></el-table-column></el-table>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>
<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute } from 'vue-router'
import { applyBankIdentifiers, cancelBackgroundTask, checkOllama, createBankIdentifier, deleteAnalysisSnapshot, deleteBankIdentifier, fetchAnalysisSnapshots, fetchBackgroundTasks, fetchBankIdentifiers, fetchProjectFiles, fetchProjects, fetchSystemSettings, fetchTemplates, recognizeBankAccount, retryBackgroundTask, updateBankIdentifier, updateSystemSettings, updateTemplate } from '../../api/projects'
import { formatLocalDateTime } from '../../utils/datetime'
import TemplateCalibrationDialog from '../../components/TemplateCalibrationDialog.vue'
import type { BankRecognition, Project, SourceFile } from '../../types/project'
import { rememberProjectId, resolveProjectId } from '../../utils/projectSelection'
const route=useRoute();const activeTab=ref(String(route.query.tab||'engines'));const tasks=ref<any[]>([]);const templates=ref<any[]>([]);const snapshots=ref<any[]>([]);const projects=ref<Project[]>([]);const files=ref<SourceFile[]>([]);const projectId=ref('');const sourceFileId=ref('');const calibrationVisible=ref(false);const saving=ref(false);const checkingOllama=ref(false);const ollamaStatus=ref<any>(null);const ocrEngines=ref<any[]>([]);const settingsForm=ref<any>({ocr_engine:'auto',ollama_enabled:true,ollama_url:'http://127.0.0.1:11434',ollama_model:'qwen2.5:7b',template_auto_threshold:90,template_review_threshold:70,low_confidence_threshold:.8,mask_sensitive_data:true,export_watermark:'内部工作资料',backup_path:'',idle_lock_minutes:30,enable_subject_profile_enhanced_scan:false,enable_organization_fund_fact_detector:false,organization_fund_fact_thresholds:{minimum_amount:50000},enable_legacy_special_fund_adapter:false,enable_special_fund_detail_detectors:false,enable_unified_clue_merge:false,enable_special_fund_auto_activation:false,enable_enhanced_result_ui:false})
const templateEditorVisible=ref(false),templateSaving=ref(false),editingTemplate=ref<any>(null),templateMappingRows=ref<Array<{field:string;value:string;scope:string;original:any}>>([])
const templateForm=ref<any>({template_name:'',bank_name:'',template_version:'1.0',match_threshold:70})
const bankEntries=ref<any[]>([]),bankCounts=ref<Record<string,number>>({}),bankTotal=ref(0),bankPage=ref(1),bankPageSize=50,bankLoading=ref(false),bankApplying=ref(false),bankApplyProject=ref('')
const bankFilters=ref({keyword:'',identifier_type:'',status:''}),bankEditorVisible=ref(false),bankSaving=ref(false),editingBankRule=ref<any>(null)
const initialBankForm = {
  identifier_type: 'account_exact', identifier_value: '', bank_name: '', branch_name: '',
  bank_short_code: '', card_type: '', card_number_length: undefined as number | undefined,
  confidence: .98, status: 'active', notes: '',
}
const bankForm = ref({ ...initialBankForm })
const cardTypes: Record<string, string> = { DC: '借记卡', CC: '信用卡', SCC: '准贷记卡', PC: '预付费卡' }
const bankConfidencePercent=computed({get:()=>Math.round(Number(bankForm.value.confidence||0)*100),set:(value:number)=>bankForm.value.confidence=value/100})
const recognizeVisible=ref(false),recognizing=ref(false),recognizeResult=ref<BankRecognition|null>(null),recognizeForm=ref({account_number:'',card_number:'',bank_code:'',explicit_bank_name:''})
const bankTypeOptions=[{value:'account_exact',label:'精确账号'},{value:'card_bin',label:'银行卡 BIN'},{value:'bank_code',label:'开户行机构代码'},{value:'account_prefix',label:'人工账号前缀（谨慎）'}]
const standardFieldOptions=[['transaction_date','交易日期'],['transaction_time','交易时间'],['account_name','本方户名'],['account_number','本方账号'],['card_number','本方卡号'],['transaction_amount','交易金额'],['debit_credit_flag','借贷标志'],['income_amount','收入'],['expense_amount','支出'],['balance','余额'],['counterparty_name','交易对手'],['counterparty_account','对方账号'],['counterparty_bank','对方开户行'],['transaction_summary','摘要'],['transaction_channel','交易渠道'],['transaction_branch','交易网点'],['bank_serial_number','银行流水号']].map(([value,label])=>({value,label}))
const selectedFile=computed(()=>files.value.find(item=>item.id===sourceFileId.value)||null)
function taskName(value:string){return ({batch_parse:'批量解析',ocr:'OCR 识别',report_excel:'Excel 报告',report_word:'Word 报告',report_pdf:'PDF 报告'} as Record<string,string>)[value]||value}
function taskStatus(value:string){return ({running:'正在执行',completed:'已完成',failed:'执行失败',cancelled:'已取消'} as Record<string,string>)[value]||value}
function mappingCount(row:any){try{return Object.keys(JSON.parse(row.field_mapping_json||'{}')).length}catch{return 0}}
function bankTypeName(value:string){return bankTypeOptions.find(item=>item.value===value)?.label||value}
function bankSourceName(value:string){return ({system_seed:'系统基础库',manual:'人工维护',learned:'导入学习',historical_import:'历史材料'} as Record<string,string>)[value]||value}
function recognitionStatusName(value:string){return ({unrecognized:'暂未识别',ambiguous:'存在冲突，需要核对',recognized:'已识别'} as Record<string,string>)[value]||value}
async function loadBankLibrary(){bankLoading.value=true;try{const result=await fetchBankIdentifiers({...bankFilters.value,page:bankPage.value,page_size:bankPageSize});bankEntries.value=result.items||[];bankCounts.value=result.counts||{};bankTotal.value=Number(result.total||0)}finally{bankLoading.value=false}}
function resetBankSearch(){bankPage.value=1;void loadBankLibrary()}
function changeBankPage(value:number){bankPage.value=value;void loadBankLibrary()}
function openBankRule(row?: any) {
  editingBankRule.value = row || null
  bankForm.value = row ? {
    identifier_type: row.identifier_type,
    identifier_value: row.identifier_value,
    bank_name: row.bank_name,
    branch_name: row.branch_name || '',
    bank_short_code: row.bank_short_code || '',
    card_type: row.card_type || '',
    card_number_length: row.card_number_length || undefined,
    confidence: Number(row.confidence || .9),
    status: row.status || 'active',
    notes: row.notes || '',
  } : { ...initialBankForm }
  bankEditorVisible.value = true
}
async function saveBankRule(){if(!bankForm.value.identifier_value.trim()||!bankForm.value.bank_name.trim())return ElMessage.warning('请填写识别值和银行机构');bankSaving.value=true;try{if(editingBankRule.value)await updateBankIdentifier(editingBankRule.value.id,bankForm.value);else await createBankIdentifier(bankForm.value);bankEditorVisible.value=false;await loadBankLibrary();ElMessage.success('识别规则已保存')}catch(error:any){ElMessage.error(error?.response?.data?.detail||'规则保存失败')}finally{bankSaving.value=false}}
async function removeBankRule(row:any){try{await ElMessageBox.confirm(`${row.source_type==='system_seed'?'停用':'删除'}这条识别规则？`,'确认操作',{type:'warning'});await deleteBankIdentifier(row.id);await loadBankLibrary();ElMessage.success(row.source_type==='system_seed'?'规则已停用':'规则已删除')}catch(error){if(error!=='cancel'&&error!=='close')ElMessage.error('操作失败')}}
async function testBankRecognition(){recognizing.value=true;try{recognizeResult.value=await recognizeBankAccount(recognizeForm.value)}catch{ElMessage.error('账户识别失败')}finally{recognizing.value=false}}
async function applyBankLibrary(){if(!bankApplyProject.value)return;bankApplying.value=true;try{const result=await applyBankIdentifiers(bankApplyProject.value);ElMessage.success(`已更新本方 ${result.own_accounts_updated} 个、对方 ${result.counterparty_accounts_updated} 个账户${result.ambiguous_accounts?`；${result.ambiguous_accounts} 个冲突账号未自动修改`:''}`)}catch{ElMessage.error('重新识别失败')}finally{bankApplying.value=false}}
function jsonObject(value:any){try{return typeof value==='string'?JSON.parse(value||'{}'):(value||{})}catch{return{}}}
function openTemplateEditor(row:any){editingTemplate.value=row;templateForm.value={template_name:row.template_name||'',bank_name:row.bank_name||'',template_version:row.template_version||'1.0',match_threshold:Number(row.match_threshold||70)};const mapping=jsonObject(row.field_mapping_json);templateMappingRows.value=Object.entries(mapping).map(([field,cell]:[string,any])=>({field,value:String(cell?.value??cell??''),scope:String(cell?.scope||''),original:cell}));templateEditorVisible.value=true}
function addMappingRow(){templateMappingRows.value.push({field:'',value:'',scope:'',original:{}})}
async function saveTemplateEditor(){if(!editingTemplate.value)return;if(!templateForm.value.template_name.trim())return ElMessage.warning('请填写模板名称');const validRows=templateMappingRows.value.filter(row=>row.field&&row.value.trim());if(new Set(validRows.map(row=>row.field)).size!==validRows.length)return ElMessage.warning('同一标准字段不能重复设置');const fieldMapping=Object.fromEntries(validRows.map(row=>[row.field,{...(typeof row.original==='object'?row.original:{}),value:row.value.trim(),scope:row.scope.trim()||undefined}]));templateSaving.value=true;try{await updateTemplate(editingTemplate.value.id,{...templateForm.value,file_type:editingTemplate.value.file_type,export_channel:editingTemplate.value.export_channel,orientation:editingTemplate.value.orientation,page_size:editingTemplate.value.page_size,text_features:jsonObject(editingTemplate.value.text_features_json),header_features:{...jsonObject(editingTemplate.value.header_features_json),standard_fields:Object.keys(fieldMapping)},layout_features:jsonObject(editingTemplate.value.layout_features_json),structure_features:jsonObject(editingTemplate.value.structure_features_json),field_mapping:fieldMapping});templateEditorVisible.value=false;templates.value=await fetchTemplates();ElMessage.success('通用模板已更新')}catch{ElMessage.error('模板保存失败，请检查字段对应关系')}finally{templateSaving.value=false}}
async function loadFiles(){files.value=projectId.value?await fetchProjectFiles(projectId.value):[];sourceFileId.value=files.value[0]?.id||''}
async function loadSnapshots(){snapshots.value=projectId.value?await fetchAnalysisSnapshots(projectId.value):[]}
function snapshotScope(row:any){const scope=row.scope||{};const labels:any={project:'整个项目',person:'人员全部账户',account:'单个账户'};return `${labels[scope.scope_type]||scope.scope_type||'未记录'}${scope.scope_id?` · ${scope.scope_id}`:''}`}
function snapshotCount(row:any){return row.result?.items?.length??row.result?.fields?.length??0}
async function removeSnapshot(row:any){try{await ElMessageBox.confirm(`确认删除快照“${row.snapshot_name}”？`,'删除快照',{type:'warning'});await deleteAnalysisSnapshot(projectId.value,row.id);await loadSnapshots();ElMessage.success('分析快照已删除')}catch(error){if(error!=='cancel'&&error!=='close')ElMessage.error('删除快照失败')}}
async function load(){const [taskRows,templateRows,projectRows,systemSettings]=await Promise.all([fetchBackgroundTasks(),fetchTemplates(),fetchProjects(),fetchSystemSettings(),loadBankLibrary()]);tasks.value=taskRows;templates.value=templateRows;projects.value=projectRows;ocrEngines.value=systemSettings.ocr_engines||[];settingsForm.value={...settingsForm.value,...systemSettings};if(!projectId.value&&projects.value.length)projectId.value=resolveProjectId(projects.value,route.query.project_id);if(!bankApplyProject.value)bankApplyProject.value=projectId.value}
async function saveSettings(){saving.value=true;try{const updated=await updateSystemSettings(settingsForm.value);const adjustments=updated.dependency_adjustments||[];delete updated.dependency_adjustments;settingsForm.value=updated;if(adjustments.length)ElMessage.warning(`设置已保存；为保证功能可用，系统同时开启了 ${[...new Set(adjustments.map((item:any)=>settingDependencyLabel(item.setting)))].join('、')}`);else ElMessage.success('系统设置已保存')}catch{ElMessage.error('保存设置失败')}finally{saving.value=false}}
function settingDependencyLabel(value:string){return ({enable_enhanced_result_ui:'增强分析界面',enable_subject_profile_enhanced_scan:'主体增强扫描',enable_legacy_special_fund_adapter:'基础专项资金检测'} as Record<string,string>)[value]||value}
async function testOllama(){checkingOllama.value=true;try{ollamaStatus.value=await checkOllama();if(ollamaStatus.value.available)ElMessage.success(`已连接 Ollama，发现 ${ollamaStatus.value.models.length} 个模型`);else ElMessage.warning('未检测到可用的本地 Ollama')}finally{checkingOllama.value=false}}
async function cancelTask(row:any){try{await ElMessageBox.confirm('取消后已入库数据保留，未处理文件将停止。','取消任务',{type:'warning'});await cancelBackgroundTask(row.id);tasks.value=await fetchBackgroundTasks();ElMessage.success('任务已取消')}catch(error){if(error!=='cancel'&&error!=='close')ElMessage.error('取消失败')}}
async function retryTask(row:any){try{await retryBackgroundTask(row.id);tasks.value=await fetchBackgroundTasks();ElMessage.success('任务已重新启动')}catch{ElMessage.error('重试失败')}}
async function templateAdjusted(){ElMessage.success('模板调整已保存');await load()}
watch(()=>route.query.tab,value=>{if(typeof value==='string')activeTab.value=value})
watch(projectId,async value=>{rememberProjectId(value);await Promise.all([loadFiles(),loadSnapshots()])})
onMounted(load)
</script>
<style scoped>
@media(max-width:760px){.settings-group{padding:16px 0!important;border-left:0!important;border-right:0!important}.settings-grid{grid-template-columns:minmax(0,1fr)!important}.settings-tabs :deep(.el-tabs__content){overflow:visible}.feature-switches label{min-width:0}.feature-switches label>span{min-width:0}.template-toolbar .el-select{max-width:100%}}
.header{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:14px}.settings-tabs{min-height:calc(100vh - 170px);border-top:1px solid light-dark(#dce5ef, var(--app-border))}.settings-tabs :deep(.el-tabs__header){width:176px;margin-right:22px;padding-top:12px;position:sticky;top:0;align-self:flex-start}.settings-tabs :deep(.el-tabs__nav-wrap::after){display:none}.settings-tabs :deep(.el-tabs__item){height:44px;justify-content:flex-start;padding:0 18px!important;border-radius:4px;color:light-dark(#5b6d84, var(--app-muted))}.settings-tabs :deep(.el-tabs__item.is-active){background:light-dark(#eaf3fd, var(--app-subtle));color:light-dark(#2168ad, var(--app-link));font-weight:600}.settings-tabs :deep(.el-tabs__active-bar){display:none}.settings-tabs :deep(.el-tabs__content){min-width:0;padding-top:0}.settings-grid{display:grid;grid-template-columns:repeat(2,minmax(320px,1fr));gap:16px;padding-top:14px;max-width:1180px}.settings-group{padding:18px 20px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface))}.settings-group h3{margin:0 0 18px;font-size:16px}.group-head{display:flex;align-items:center;justify-content:space-between}.settings-group .el-select{width:100%}.settings-group .el-tag{margin-left:10px}.enhanced-settings{max-width:1138px;margin-top:16px}.enhanced-settings h3{margin-bottom:5px}.feature-switches{display:grid;grid-template-columns:1fr 1fr;gap:0 28px;margin-top:14px}.feature-switches label{display:flex;align-items:center;justify-content:space-between;gap:14px;min-height:60px;border-top:1px solid light-dark(#e3eaf2, var(--app-border))}.feature-switches span,.feature-switches strong,.feature-switches small{display:block}.feature-switches strong{color:light-dark(#314966, var(--app-link))}.feature-switches small{margin-top:3px;color:light-dark(#7c899a, var(--app-muted))}.content-table{margin-top:16px}.template-toolbar{display:flex;gap:10px;align-items:center;margin:14px 0;flex-wrap:wrap}.template-toolbar .el-select{width:310px}h2{margin:0 0 8px}@media(max-width:1000px){.settings-grid,.feature-switches{grid-template-columns:1fr}.settings-tabs{display:block}.settings-tabs :deep(.el-tabs__header){position:static;width:100%;margin:0}.settings-tabs :deep(.el-tabs__nav){display:flex;overflow-x:auto}.settings-tabs :deep(.el-tabs__item){flex:0 0 auto}}
.header{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:14px}.settings-tabs{min-height:calc(100vh - 170px);border-top:1px solid light-dark(#dce5ef, var(--app-border))}.settings-tabs :deep(.el-tabs__header){width:176px;margin-right:22px;padding-top:12px;position:sticky;top:0;align-self:flex-start}.settings-tabs :deep(.el-tabs__nav-wrap::after){display:none}.settings-tabs :deep(.el-tabs__item){height:44px;justify-content:flex-start;padding:0 18px!important;border-radius:4px;color:light-dark(#5b6d84, var(--app-muted))}.settings-tabs :deep(.el-tabs__item.is-active){background:light-dark(#eaf3fd, var(--app-subtle));color:light-dark(#2168ad, var(--app-link));font-weight:600}.settings-tabs :deep(.el-tabs__active-bar){display:none}.settings-tabs :deep(.el-tabs__content){min-width:0;padding-top:0}.settings-grid{display:grid;grid-template-columns:repeat(2,minmax(320px,1fr));gap:16px;padding-top:14px;max-width:1180px}.settings-group{padding:18px 20px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#fff, var(--app-surface))}.settings-group h3{margin:0 0 18px;font-size:16px}.group-head{display:flex;align-items:center;justify-content:space-between}.settings-group .el-select{width:100%}.settings-group .el-tag{margin-left:10px}.enhanced-settings{max-width:1138px;margin-top:16px}.enhanced-settings h3{margin-bottom:5px}.feature-switches{display:grid;grid-template-columns:1fr 1fr;gap:0 28px;margin-top:14px}.feature-switches label{display:flex;align-items:center;justify-content:space-between;gap:14px;min-height:60px;border-top:1px solid light-dark(#e3eaf2, var(--app-border))}.feature-switches span,.feature-switches strong,.feature-switches small{display:block}.feature-switches strong{color:light-dark(#314966, var(--app-link))}.feature-switches small{margin-top:3px;color:light-dark(#7c899a, var(--app-muted))}.threshold-setting :deep(.el-input-number){width:158px;flex:0 0 158px}.content-table{margin-top:16px}.template-toolbar{display:flex;gap:10px;align-items:center;margin:14px 0;flex-wrap:wrap}.template-toolbar .el-select{width:310px}h2{margin:0 0 8px}@media(max-width:1000px){.settings-grid,.feature-switches{grid-template-columns:1fr}.settings-tabs{display:block}.settings-tabs :deep(.el-tabs__header){position:static;width:100%;margin:0}.settings-tabs :deep(.el-tabs__nav){display:flex;overflow-x:auto}.settings-tabs :deep(.el-tabs__item){flex:0 0 auto}}
</style>
<style scoped>
.clickable-template-table :deep(.el-table__row){cursor:pointer}
.bank-card-details { margin-top: 12px; }
.template-edit-form{display:grid;grid-template-columns:2fr 1.4fr 1fr 1fr;gap:0 12px;margin-top:16px}
.template-edit-form :deep(.el-input-number),.template-edit-form :deep(.el-select){width:100%}
.mapping-heading{display:flex;align-items:center;justify-content:space-between;gap:16px;margin:8px 0 10px}
.mapping-heading strong,.mapping-heading span{display:block}.mapping-heading span{margin-top:4px;color:light-dark(#758398, var(--app-muted));font-size:12px}
@media(max-width:760px){.template-edit-form{grid-template-columns:1fr 1fr}}
.bank-library-head{display:flex;align-items:flex-start;justify-content:space-between;gap:18px;margin:14px 0}.bank-library-head h3{margin:0 0 6px}.bank-library-actions,.bank-library-toolbar{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.bank-library-summary{display:flex;border:1px solid light-dark(#dce5ef, var(--app-border));margin-top:14px;background:light-dark(#fff, var(--app-surface))}.bank-library-summary span{min-width:140px;padding:12px 16px;border-right:1px solid light-dark(#dce5ef, var(--app-border));color:light-dark(#66758a, var(--app-muted))}.bank-library-summary strong{display:block;margin-top:3px;color:light-dark(#1f3856, var(--app-link));font-size:18px}.bank-library-toolbar{margin:12px 0}.bank-library-toolbar .el-input{width:250px}.bank-library-toolbar .el-select{width:190px}.bank-library-toolbar .el-select:nth-last-of-type(1){width:280px}.bank-library-table :deep(.el-table__row){cursor:pointer}.bank-pagination{justify-content:flex-end;margin-top:14px}.bank-rule-form,.bank-test-form{display:grid;grid-template-columns:1fr 1fr;gap:0 14px;margin-top:14px}.bank-rule-form :deep(.el-select){width:100%}.recognize-result{margin-top:16px;padding:14px 16px;border-left:3px solid light-dark(#3f8dd8, var(--app-link));background:light-dark(#f3f8fe, var(--app-surface))}.recognize-result.ambiguous{border-color:light-dark(#d99a30, var(--app-warning));background:light-dark(#fff8eb, var(--app-warning-soft))}.recognize-result.unrecognized{border-color:light-dark(#8896a8, var(--app-muted));background:light-dark(#f5f7fa, var(--app-surface))}.recognize-result strong{font-size:16px}.recognize-result span{margin-left:12px;color:light-dark(#66758a, var(--app-muted))}.recognize-result p{margin:8px 0 0;color:light-dark(#52657d, var(--app-muted));line-height:1.6}
@media(max-width:760px){.bank-library-head{display:block}.bank-library-actions{margin-top:12px}.bank-library-summary{overflow-x:auto}.bank-rule-form,.bank-test-form{grid-template-columns:1fr}}
</style>
