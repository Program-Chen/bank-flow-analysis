<template>
  <div class="section profile-page">
    <div class="header">
      <div><h2>{{ pageTitle('/accounts') }}</h2></div>
      <el-button :icon="Refresh" :disabled="!projectId" :loading="loading" @click="loadData">刷新</el-button>
    </div>

    <div class="control-band">
      <el-form inline><el-form-item label="项目"><el-select v-model="projectId" filterable @change="loadData"><el-option v-for="project in projects" :key="project.id" :label="`${project.project_name}（${project.project_code}）`" :value="project.id" /></el-select></el-form-item></el-form>
    </div>

    <el-tabs v-model="activeView">
      <el-tab-pane label="人员" name="person">
        <div class="stats-grid"><Metric label="已识别人员" :value="String(people.length)" /><Metric label="关联账户" :value="String(totalAccounts)" /><Metric label="人员对外流入" :value="money(totalExternalIncome)" tone="income" /><Metric label="人员对外流出" :value="money(totalExternalExpense)" tone="expense" /></div>
        <div class="subject-workspace">
          <aside class="subject-selector">
            <div class="selector-heading"><div><h4>账户所有人</h4><span>{{ filteredPeople.length }} 人</span></div><small>按资金规模排序</small></div>
            <el-input v-model="personKeyword" :prefix-icon="Search" clearable placeholder="搜索姓名" />
            <div class="selector-list" v-loading="loading">
              <button v-for="row in filteredPeople" :key="row.person_id" type="button" :class="{ active: personProfile?.person?.id === row.person_id }" @click="selectPerson(row)">
                <span class="selector-name"><strong>{{ row.person_name }}</strong><em>{{ row.account_count }} 个账户</em></span>
                <span>{{ Number(row.transaction_count || 0).toLocaleString('zh-CN') }} 笔 · 最近 {{ row.end_date || '-' }}</span>
                <small><b class="income-text">入 {{ compactMoney(row.external_income) }}</b><b class="expense-text">出 {{ compactMoney(row.external_expense) }}</b></small>
                <i v-if="row.verified_account_count !== row.account_count">{{ row.account_count-row.verified_account_count }} 个账户待确认</i>
              </button>
              <el-empty v-if="!loading && !filteredPeople.length" description="没有符合条件的人员" :image-size="48" />
            </div>
          </aside>
          <main class="subject-detail">
        <div v-if="personProfile?.exists" class="profile" v-loading="profileLoading">
          <div class="profile-title">
            <div><span class="detail-eyebrow">当前研判人员</span><h3>{{ personProfile.person.person_name }}</h3><p>{{ personIdentityLine }} · 全部关联账户覆盖 {{ personProfile.start_date || '-' }} 至 {{ personProfile.end_date || '-' }}</p></div>
            <div class="roles"><el-tooltip v-for="role in personProfile.roles" :key="role.label" :content="role.basis"><el-tag :type="role.label === '待人工研判' ? 'info' : 'warning'">{{ role.label }}</el-tag></el-tooltip></div>
          </div>
          <el-alert :title="personProfile.coverage_notice" type="info" :closable="false" show-icon />
          <el-tabs v-model="personSection" class="profile-section-tabs">
            <el-tab-pane label="人员信息" name="identity" />
            <el-tab-pane label="资金总览" name="overview" />
            <el-tab-pane label="收支与对象" name="cashflow" />
            <el-tab-pane label="行为与风险" name="risk" />
          </el-tabs>

          <section v-if="personSection === 'identity'" class="identity-workspace">
            <div class="identity-heading"><div><h4>身份、职业与案件角色</h4><p>人员信息用于解释资金性质和账户控制关系，不因系统推断自动变成案件事实。</p></div><div><el-button @click="openPersonEditor">编辑人员信息</el-button><el-button type="primary" plain @click="openSmartIntake">智能补充信息</el-button></div></div>
            <div class="identity-grid">
              <div><span>姓名与别名</span><strong>{{ personInfo?.person?.person_name||personProfile.person.person_name }}</strong><small>{{ aliasesLine }}</small></div>
              <div><span>案件角色</span><strong>{{ personInfo?.person?.case_role||personInfo?.person?.role_tag||'待补充' }}</strong><small>{{ informationNatureLabel(personInfo?.person?.information_attribute) }}</small></div>
              <div><span>工作单位及职务</span><strong>{{ employmentLine }}</strong><small>{{ personInfo?.person?.occupation||'职业信息待补充' }}</small></div>
              <div><span>资金角色</span><strong>{{ personInfo?.person?.fund_role||'待研判' }}</strong><small>须结合账户行为和材料人工确认</small></div>
              <div><span>身份证号</span><strong>{{ personInfo?.person?.id_card_no||'待补充' }}</strong><small>用于同名人员消歧</small></div>
              <div><span>联系电话</span><strong>{{ personInfo?.person?.phone||'待补充' }}</strong><small>可关联账户预留信息</small></div>
              <div><span>关联账户</span><strong>{{ personInfo?.summary?.account_count||personProfile.accounts.length }} 个</strong><small>其中 {{ personInfo?.summary?.pending_count||pendingAccounts }} 项待核实</small></div>
              <div><span>信息核实状态</span><strong>{{ personInfo?.person?.verification_status==='verified'?'已核实':'待核实' }}</strong><small>{{ personInfo?.information_sources?.length||0 }} 条信息依据</small></div>
            </div>
            <div class="identity-columns">
              <section><h4>经济能力说明</h4><p>{{ personInfo?.person?.economic_profile||'尚未记录工资、经营、投资、资产或负债情况。补充后可用于判断资金规模是否明显偏离正常经济能力。' }}</p></section>
              <section><h4>主要信息依据</h4><div v-if="personInfo?.information_sources?.length" class="source-lines"><div v-for="(source,index) in personInfo.information_sources.slice(0,5)" :key="index"><b>{{ source.source_type }}</b><span>{{ source.source_text }}</span></div></div><p v-else>暂无原始材料依据，请通过人员信息维护或自然语言录入补充。</p></section>
            </div>
          </section>

          <section v-if="personSection === 'overview'" class="profile-section">
            <h4>人员整体资金规模</h4>
            <div class="profile-metrics"><Metric label="全部流入" :value="money(personProfile.total_income)" tone="income" /><Metric label="全部流出" :value="money(personProfile.total_expense)" tone="expense" /><Metric label="对外流入" :value="money(personProfile.external_income)" tone="income" /><Metric label="对外流出" :value="money(personProfile.external_expense)" tone="expense" /><Metric label="内部划转收入" :value="money(personProfile.internal_income)" /><Metric label="内部划转支出" :value="money(personProfile.internal_expense)" /><Metric label="对外净流入" :value="money(personProfile.net_external)" /><Metric label="外部交易对象" :value="String(personProfile.counterparty_count)" /></div>
          </section>

          <section class="split">
            <div v-if="personSection === 'overview'" class="profile-section wide-section">
              <div class="section-title"><div><h4>关联账户总览</h4><p>点击账户核对归属</p></div><span>{{ pendingAccounts }} 个待确认</span></div>
              <el-table :data="personProfile.accounts" size="small" max-height="330" highlight-current-row @row-click="openAccountConfirm">
                <el-table-column prop="account_number" label="账号" min-width="170" />
                <el-table-column prop="bank_name" label="银行" min-width="110" />
                <el-table-column prop="account_type_label" label="类型" min-width="120" />
                <el-table-column prop="transaction_count" label="笔数" width="72" />
                <el-table-column prop="verification_status" label="归属" width="118"><template #default="{row}"><el-button link :type="row.verification_status === 'verified' ? 'success' : row.verification_status === 'rejected' ? 'danger' : 'warning'" @click.stop="openAccountConfirm(row)">{{ ownershipLabel(row.verification_status) }}</el-button></template></el-table-column>
                <el-table-column width="40"><template #default><el-icon><ArrowRight /></el-icon></template></el-table-column>
              </el-table>
            </div>
            <div v-if="personSection === 'cashflow'" class="profile-section wide-section">
              <div class="section-title"><div><h4>收支分类</h4><p>收入和支出分别判断，点击查看原始流水</p></div></div>
              <el-table :data="personProfile.cashflow_categories" size="small" max-height="330" highlight-current-row @row-click="openCategoryDetail">
                <el-table-column prop="category" label="资金类别" min-width="180" />
                <el-table-column prop="income" label="收入" width="110"><template #default="{row}"><span class="income-text">{{ money(row.income) }}</span></template></el-table-column>
                <el-table-column prop="expense" label="支出" width="110"><template #default="{row}"><span class="expense-text">{{ money(row.expense) }}</span></template></el-table-column>
                <el-table-column prop="count" label="笔数" width="65" />
                <el-table-column prop="basis" label="主要依据" min-width="125" show-overflow-tooltip />
                <el-table-column width="40"><template #default><el-icon><ArrowRight /></el-icon></template></el-table-column>
              </el-table>
            </div>
          </section>

          <section class="split">
            <div v-if="personSection === 'cashflow'" class="profile-section wide-section">
              <div class="section-title"><div><h4>重点外部交易对象</h4><p>同一对象的多个账号已合并，点击查看全部往来</p></div></div>
              <el-table :data="personProfile.counterparties" size="small" max-height="350" highlight-current-row @row-click="openCounterpartyDetail">
                <el-table-column prop="counterparty_name" label="交易对象" min-width="150" />
                <el-table-column prop="counterparty_accounts" label="账号" width="90"><template #default="{row}">{{ row.counterparty_accounts?.length || 0 }} 个</template></el-table-column>
                <el-table-column prop="transaction_count" label="笔数" width="65" />
                <el-table-column prop="income_amount" label="从对方转入" width="115"><template #default="{row}"><span class="income-text">{{ money(row.income_amount) }}</span></template></el-table-column>
                <el-table-column prop="expense_amount" label="向对方转出" width="115"><template #default="{row}"><span class="expense-text">{{ money(row.expense_amount) }}</span></template></el-table-column>
                <el-table-column width="40"><template #default><el-icon><ArrowRight /></el-icon></template></el-table-column>
              </el-table>
            </div>
            <div v-if="personSection === 'risk'" class="profile-section wide-section">
              <div class="section-title"><div><h4>交易行为与风险</h4><p>这里是统计提示，不是案件定性；点击查看含义和依据</p></div></div>
              <div class="behavior">
                <button type="button" @click="openBehavior('internal_transfer')"><span>内部账户互转</span><strong>{{ personProfile.internal_transfer_count }} 笔</strong><small>已从对外收支剔除</small><el-icon><ArrowRight /></el-icon></button>
                <button type="button" @click="openBehavior('possible_internal_transfer')"><span>同名但账号不完整</span><strong>{{ personProfile.possible_internal_transfer_count || 0 }} 笔</strong><small>需要人工核对账号</small><el-icon><ArrowRight /></el-icon></button>
                <button type="button" @click="openBehavior('top_hour')"><span>最常交易时段</span><strong>{{ topHour }}</strong><small>仅描述使用习惯</small><el-icon><ArrowRight /></el-icon></button>
                <button type="button" @click="openBehavior('pending_accounts')"><span>账户归属待确认</span><strong>{{ pendingAccounts }} 个</strong><small>先确认再形成结论</small><el-icon><ArrowRight /></el-icon></button>
              </div>
              <div class="risk-list">
                <button v-for="risk in personProfile.risks" :key="`${risk.rule_code}-${risk.explanation}`" type="button" @click="openRiskDetail(risk)">
                  <el-tag :type="risk.risk_level === 'high' ? 'danger' : 'warning'">{{ risk.rule_name }}</el-tag>
                  <span>{{ risk.explanation }}</span><small>{{ risk.transaction_ids?.length || 0 }} 笔证据流水 · 点击查看</small><el-icon><ArrowRight /></el-icon>
                </button>
                <el-empty v-if="!personProfile.risks.length" description="当前没有达到规则条件的风险提示" :image-size="48" />
              </div>
            </div>
          </section>

          <section v-if="personSection === 'risk'" class="profile-section conclusion"><h4>系统分析摘要</h4><p>{{ personProfile.conclusion }}</p><p class="muted">该摘要仅用于辅助梳理，不构成确定性案件结论。</p></section>
        </div>
        <el-empty v-else-if="!loading" description="选择一名账户所有人查看资金画像" />
          </main>
        </div>
      </el-tab-pane>

      <el-tab-pane label="单位与机构" name="organization">
        <div class="stats-grid"><Metric label="单位组织" :value="String(organizations.length)" /><Metric label="对公账户" :value="String(totalOrganizationAccounts)" /><Metric label="组织对外流入" :value="money(totalOrganizationIncome)" tone="income" /><Metric label="组织对外流出" :value="money(totalOrganizationExpense)" tone="expense" /></div>
        <div class="subject-workspace">
          <aside class="subject-selector">
            <div class="selector-heading"><div><h4>单位组织</h4><span>{{ filteredOrganizations.length }} 个</span></div><small>企业、政府及集体</small></div>
            <el-input v-model="organizationKeyword" :prefix-icon="Search" clearable placeholder="搜索单位名称" />
            <div class="selector-list" v-loading="loading">
              <button v-for="row in filteredOrganizations" :key="row.organization_id" type="button" :class="{ active: organizationProfile?.organization?.id === row.organization_id }" @click="selectOrganization(row)">
                <span class="selector-name"><strong>{{ row.organization_name }}</strong><em>{{ row.account_count }} 个账户</em></span>
                <span>{{ organizationTypeLabel(row.organization_type) }} · {{ Number(row.transaction_count || 0).toLocaleString('zh-CN') }} 笔</span>
                <small><b class="income-text">入 {{ compactMoney(row.external_income) }}</b><b class="expense-text">出 {{ compactMoney(row.external_expense) }}</b></small>
                <i v-if="row.pending_transaction_count">{{ Number(row.pending_transaction_count).toLocaleString('zh-CN') }} 笔流水待复核</i>
              </button>
              <el-empty v-if="!loading && !filteredOrganizations.length" description="没有符合条件的单位组织" :image-size="48" />
            </div>
          </aside>
          <main class="subject-detail">
        <div v-if="organizationProfile?.exists" class="profile" v-loading="profileLoading">
          <div class="profile-title"><div><span class="detail-eyebrow">当前研判单位组织</span><h3>{{ organizationProfile.organization.company_name }}</h3><p>{{ organizationProfile.organization_type_label }} · 全部对公账户覆盖 {{ organizationProfile.start_date || '-' }} 至 {{ organizationProfile.end_date || '-' }}</p></div><div class="roles"><el-tag>{{ organizationProfile.organization_type_label }}</el-tag><el-tag v-if="organizationProfile.organization.verification_status!=='verified'" type="warning">主体信息待核实</el-tag></div></div>
            <el-alert :title="organizationProfile.coverage_notice" type="warning" :closable="false" show-icon />
            <el-alert v-if="organizationProfile.pending_transaction_count" :title="`当前画像包含 ${Number(organizationProfile.pending_transaction_count).toLocaleString('zh-CN')} 笔待复核流水，供临时研判使用；形成结论前应完成复核。`" type="info" :closable="false" show-icon />
          <section class="organization-identity">
            <div><span>统一社会信用代码</span><strong>{{ organizationProfile.organization.credit_code || '待补充' }}</strong></div>
            <div><span>法定代表人或负责人</span><strong>{{ organizationProfile.organization.legal_representative || '待补充' }}</strong></div>
            <div><span>实际控制人</span><strong>{{ organizationProfile.organization.actual_controller || '待核实' }}</strong></div>
            <div><span>主管部门</span><strong>{{ organizationProfile.organization.supervising_department || '待补充' }}</strong></div>
          </section>
          <section class="profile-section"><h4>单位组织整体资金规模</h4><div class="profile-metrics"><Metric label="全部流入" :value="money(organizationProfile.total_income)" tone="income"/><Metric label="全部流出" :value="money(organizationProfile.total_expense)" tone="expense"/><Metric label="对外流入" :value="money(organizationProfile.external_income)" tone="income"/><Metric label="对外流出" :value="money(organizationProfile.external_expense)" tone="expense"/><Metric label="内部划转收入" :value="money(organizationProfile.internal_income)"/><Metric label="内部划转支出" :value="money(organizationProfile.internal_expense)"/><Metric label="对外净流入" :value="money(organizationProfile.net_external)"/><Metric label="外部交易对象" :value="String(organizationProfile.counterparty_count)"/></div></section>
          <section class="split">
            <div class="profile-section"><div class="section-title"><div><h4>对公账户总览</h4><p>点击账户核实单位归属</p></div></div><el-table :data="organizationProfile.accounts" size="small" max-height="340" @row-click="openAccountConfirm"><el-table-column prop="account_number" label="账号" min-width="180"/><el-table-column prop="bank_name" label="银行" min-width="130"/><el-table-column prop="account_type_label" label="账户类型" min-width="150"/><el-table-column prop="transaction_count" label="笔数" width="90"/><el-table-column prop="verification_status" label="归属状态" width="125"><template #default="{row}"><el-button link :type="row.verification_status==='verified'?'success':'warning'" @click.stop="openAccountConfirm(row)">{{ ownershipLabel(row.verification_status) }}</el-button></template></el-table-column></el-table></div>
            <div class="profile-section"><div class="section-title"><div><h4>对公收支分类</h4><p>区分经营、财政、集体及内部划转</p></div></div><el-table :data="organizationProfile.cashflow_categories" size="small" max-height="340" @row-click="openCategoryDetail"><el-table-column prop="category" label="资金类别" min-width="200"/><el-table-column prop="income" label="收入" width="125"><template #default="{row}"><span class="income-text">{{ money(row.income) }}</span></template></el-table-column><el-table-column prop="expense" label="支出" width="125"><template #default="{row}"><span class="expense-text">{{ money(row.expense) }}</span></template></el-table-column><el-table-column prop="count" label="笔数" width="90"/><el-table-column prop="basis" label="主要依据" min-width="150"/></el-table></div>
          </section>
          <section class="split">
            <div class="profile-section"><div class="section-title"><div><h4>重点外部交易对象</h4><p>按该组织全部账户合并统计</p></div></div><el-table :data="organizationProfile.counterparties" size="small" max-height="350" @row-click="openOrganizationCounterpartyDetail"><el-table-column prop="counterparty_name" label="交易对象" min-width="180"/><el-table-column prop="transaction_count" label="笔数" width="90"/><el-table-column prop="income_amount" label="转入" width="125"/><el-table-column prop="expense_amount" label="转出" width="125"/></el-table></div>
            <div class="profile-section"><div class="section-title"><div><h4>需要核查的交易特征</h4><p>组织性质本身不代表异常，须结合审批、合同和实际用途</p></div></div><div class="risk-list"><button v-for="risk in organizationProfile.risks" :key="`${risk.rule_code}-${risk.explanation}`" type="button" @click="openRiskDetail(risk)"><el-tag :type="risk.risk_level==='high'?'danger':'warning'">{{ risk.rule_name }}</el-tag><span>{{ risk.explanation }}</span><small>{{ risk.transaction_ids?.length||0 }} 笔证据流水</small><el-icon><ArrowRight/></el-icon></button><el-empty v-if="!organizationProfile.risks.length" description="当前没有达到规则条件的核查提示" :image-size="48"/></div></div>
          </section>
          <section class="profile-section conclusion"><h4>系统分析摘要</h4><p>{{ organizationProfile.conclusion }}</p><p class="muted">政府、集体和企业账户均按单位资金口径分析，不与自然人资金混合。</p></section>
        </div>
        <el-empty v-else-if="!loading" description="选择一个单位组织查看全部对公账户资金画像" />
          </main>
        </div>
      </el-tab-pane>

      <el-tab-pane label="单账户明细" name="account">
        <div class="account-workspace">
          <div class="account-tools">
            <el-input v-model="accountKeyword" clearable placeholder="搜索所有人、户名、账号或银行"/>
            <el-select v-model="accountOwner" clearable placeholder="全部账户所有人"><el-option v-for="owner in accountOwners" :key="owner" :label="owner" :value="owner"/></el-select>
            <el-select v-model="accountOwnershipStatus" clearable placeholder="全部核实状态"><el-option label="已核实" value="verified"/><el-option label="待核实" value="pending"/><el-option label="已排除" value="rejected"/></el-select>
            <span>共 {{ filteredAccounts.length }} 个账户</span>
          </div>
          <div class="account-summary-strip">
            <Metric label="账户数量" :value="String(filteredAccounts.length)"/>
            <Metric label="累计流入" :value="money(filteredAccountTotals.income)" tone="income"/>
            <Metric label="累计流出" :value="money(filteredAccountTotals.expense)" tone="expense"/>
            <Metric label="交易笔数" :value="filteredAccountTotals.count.toLocaleString('zh-CN')"/>
          </div>
          <el-table :data="filteredAccounts" stripe v-loading="loading" highlight-current-row height="440" empty-text="没有符合条件的账户" @row-click="selectAccount">
            <el-table-column label="账户信息" min-width="300" fixed><template #default="{row}"><div class="account-identity"><strong>{{ row.account_number }}</strong><span>{{ row.bank_name||'银行未识别' }} · {{ row.account_type_label||'类型待确认' }}</span></div></template></el-table-column>
            <el-table-column label="账户所有人" min-width="170" sortable sort-by="owner_name"><template #default="{row}"><div class="owner-cell"><strong>{{ row.owner_name||row.account_name||'待识别' }}</strong><el-tag size="small" :type="row.ownership_status==='verified'?'success':row.ownership_status==='rejected'?'danger':'warning'">{{ accountOwnershipLabel(row.ownership_status) }}</el-tag></div></template></el-table-column>
            <el-table-column label="流水期间" min-width="190" sortable sort-by="start_date"><template #default="{row}"><div class="date-cell"><span>{{ row.start_date||'-' }}</span><small>至</small><span>{{ row.end_date||'-' }}</span></div></template></el-table-column>
            <el-table-column prop="total_income" label="流入" width="145" align="right" sortable><template #default="{row}"><span class="income-text amount-text">{{ money(row.total_income) }}</span></template></el-table-column>
            <el-table-column prop="total_expense" label="流出" width="145" align="right" sortable><template #default="{row}"><span class="expense-text amount-text">{{ money(row.total_expense) }}</span></template></el-table-column>
            <el-table-column prop="net_income" label="净流入" width="145" align="right" sortable><template #default="{row}"><span class="amount-text" :class="Number(row.net_income)>=0?'income-text':'expense-text'">{{ money(row.net_income) }}</span></template></el-table-column>
            <el-table-column prop="transaction_count" label="笔数" width="100" align="right" sortable><template #default="{row}">{{ Number(row.transaction_count||0).toLocaleString('zh-CN') }}</template></el-table-column>
            <el-table-column width="46"><template #default><el-icon><ArrowRight/></el-icon></template></el-table-column>
          </el-table>
        </div>
        <div v-if="accountProfile?.exists" class="account-detail profile" v-loading="profileLoading">
          <div class="profile-title"><div><span class="detail-eyebrow">当前账户</span><h3>{{ accountProfile.account_name || '未识别户名' }}</h3><p>{{ accountProfile.account_number }} · {{ accountProfile.bank_name || '银行未识别' }}</p></div><el-button type="primary" plain @click="openSelectedAccountOwnership">核对账户归属</el-button></div>
          <div class="profile-metrics"><Metric label="累计流入" :value="money(accountProfile.total_income)" tone="income"/><Metric label="累计流出" :value="money(accountProfile.total_expense)" tone="expense"/><Metric label="最新余额" :value="money(accountProfile.latest_balance)"/><Metric label="交易对手数" :value="String(accountProfile.counterparty_count)"/></div>
          <section class="account-conclusion"><h4>账户摘要</h4><p>{{ accountProfile.conclusion }}</p><small>点击上方账户清单可切换查看，所有结论均以当前项目已导入流水为范围。</small></section>
        </div>
      </el-tab-pane>
    </el-tabs>

    <AccountOwnershipDialog v-model="accountConfirmVisible" :project-id="projectId" :account="accountTarget" :proposed-owner="ownershipProposal" @updated="ownershipUpdated" />

    <el-drawer v-model="personEditorVisible" size="min(760px, 90vw)" title="编辑人员信息" class="app-detail-drawer">
      <el-form :model="personEditForm" label-position="top" class="person-edit-form">
        <el-form-item label="姓名"><el-input v-model="personEditForm.person_name"/></el-form-item><el-form-item label="别名、曾用名"><el-input v-model="personEditForm.aliasesText" placeholder="使用逗号分隔"/></el-form-item>
        <el-form-item label="身份证号"><el-input v-model="personEditForm.id_card_no"/></el-form-item><el-form-item label="联系电话"><el-input v-model="personEditForm.phone"/></el-form-item>
        <el-form-item label="工作单位"><el-input v-model="personEditForm.work_unit"/></el-form-item><el-form-item label="职务"><el-input v-model="personEditForm.job_title"/></el-form-item>
        <el-form-item label="案件角色"><el-input v-model="personEditForm.case_role" placeholder="如：被调查人、关联人员、财务人员"/></el-form-item><el-form-item label="资金角色"><el-input v-model="personEditForm.fund_role" placeholder="如：资金接收人、代收人、中转人"/></el-form-item>
        <el-form-item label="核实状态"><el-select v-model="personEditForm.verification_status"><el-option label="待核实" value="pending"/><el-option label="已核实" value="verified"/><el-option label="信息冲突" value="conflict"/></el-select></el-form-item><el-form-item label="信息属性"><el-select v-model="personEditForm.information_attribute"><el-option label="客观资料" value="fact"/><el-option label="办案判断" value="judgment"/><el-option label="系统推断" value="inference"/></el-select></el-form-item>
        <el-form-item label="经济能力说明" class="span-2"><el-input v-model="personEditForm.economic_profile" type="textarea" :rows="4"/></el-form-item><el-form-item label="信息来源及原文依据" class="span-2"><el-input v-model="personEditForm.source_text" type="textarea" :rows="4"/></el-form-item>
      </el-form>
      <template #footer><el-button @click="personEditorVisible=false">取消</el-button><el-button type="primary" :loading="personSaving" @click="savePersonInfo">保存人员信息</el-button></template>
    </el-drawer>

    <el-drawer v-model="detailVisible" :title="detailTitle" size="76%" class="app-detail-drawer" destroy-on-close>
      <div class="drawer-scroll-body">
      <div class="detail-intro"><p>{{ detailDescription }}</p><el-tag v-if="detailBasis" effect="plain">{{ detailBasis }}</el-tag></div>
      <div v-if="detailMeta.length" class="detail-meta"><div v-for="item in detailMeta" :key="item.label"><span>{{ item.label }}</span><strong>{{ item.value }}</strong></div></div>
      <div v-if="detailConfirmMode" class="detail-confirm-bar">
        <div><strong>人工确认本人账户划转</strong><span>勾选核实无误的流水，确认后将从人员对外收支中剔除。</span></div>
        <el-button type="primary" :disabled="!detailSelectedIds.length" :loading="detailConfirming" @click="confirmSelectedInternalTransfers">确认所选 {{ detailSelectedIds.length }} 笔</el-button>
      </div>
      <h4 v-if="detailTransactions.length || detailLoading || detailEvidenceExpected">相关原始流水</h4>
      <div v-if="detailTransactions.length" class="detail-count">共载入 {{ detailTransactions.length }} 笔；每笔保留原始文件、页码和行号。</div>
      <el-table :data="detailTransactions" border stripe height="520" v-loading="detailLoading" empty-text="当前项目中没有可展示的证据流水" @selection-change="handleDetailSelection" @row-click="openEvidence">
        <el-table-column v-if="detailConfirmMode" type="selection" width="48" fixed />
        <el-table-column prop="transaction_date" label="日期" width="112" fixed sortable/><el-table-column prop="transaction_time" label="时间" width="95"/><el-table-column prop="account_name" label="本方户名" min-width="135"/><el-table-column prop="account_number" label="本方账号" min-width="180"/><el-table-column prop="income_amount" label="收入" width="125"><template #default="{row}"><span class="income-text">{{ money(row.income_amount) }}</span></template></el-table-column><el-table-column prop="expense_amount" label="支出" width="125"><template #default="{row}"><span class="expense-text">{{ money(row.expense_amount) }}</span></template></el-table-column><el-table-column prop="counterparty_name" label="交易对手" min-width="150"/><el-table-column prop="counterparty_account" label="对方账号" min-width="180"/><el-table-column prop="transaction_summary" label="摘要" min-width="220" show-overflow-tooltip/><el-table-column prop="source_row" label="原始定位" width="190"><template #default="{row}">文件 {{ shortId(row.source_file_id) }} · 页 {{ row.source_page || '-' }} · 行 {{ row.source_row || '-' }}</template></el-table-column>
      </el-table>
      </div>
    </el-drawer>
    <TransactionEvidenceDrawer v-model="evidenceVisible" :project-id="projectId" :transaction="evidenceTransaction"/>
  </div>
</template>

<script setup lang="ts">
import { pageTitle } from '../../utils/navigation'
import { RequestSequence } from '../../utils/requestCache'
import { computed, onMounted, reactive, ref } from 'vue'
import Metric from '../../components/MetricValue.vue'
import { ElMessage } from 'element-plus'
import { ArrowRight, RefreshCw as Refresh, Search } from '@lucide/vue'
import { useRoute, useRouter } from 'vue-router'
import { confirmPersonInternalTransfers, fetchAccountProfile, fetchAccountSummaries, fetchCounterpartyTransactions, fetchGraphEdgeTransactions, fetchOrganizationProfile, fetchOrganizationSummaries, fetchPersonInformationProfile, fetchPersonProfile, fetchPersonSummaries, fetchProjects, updatePersonProfile } from '../../api/projects'
import type { AccountSummary, Project, TransactionPreview } from '../../types/project'
import TransactionEvidenceDrawer from '../../components/TransactionEvidenceDrawer.vue'
import AccountOwnershipDialog from '../../components/AccountOwnershipDialog.vue'
import { rememberProjectId, resolveProjectId } from '../../utils/projectSelection'
import { apiErrorText, formatAmount as money } from '../../utils/display'

const route = useRoute()
const router = useRouter()
const projects = ref<Project[]>([]); const projectId = ref(''); const activeView = ref('person'); const loading = ref(false); const profileLoading = ref(false)
const personSection = ref('identity')
const people = ref<any[]>([]); const organizations = ref<any[]>([]); const accounts = ref<AccountSummary[]>([]); const personProfile = ref<any>(null); const organizationProfile = ref<any>(null); const accountProfile = ref<any>(null)
const personInfo=ref<any>(null);const personEditorVisible=ref(false);const personSaving=ref(false);const personEditForm=reactive<any>({})
const selectedAccountSummary = ref<AccountSummary | null>(null); const accountKeyword = ref(''); const accountOwner = ref(''); const accountOwnershipStatus = ref('')
const personKeyword = ref(''); const organizationKeyword = ref('')
const accountConfirmVisible = ref(false); const accountTarget = ref<any>(null)
const detailVisible = ref(false); const detailLoading = ref(false); const detailTitle = ref(''); const detailDescription = ref(''); const detailBasis = ref(''); const detailTransactions = ref<TransactionPreview[]>([]); const detailMeta = ref<Array<{label:string;value:string}>>([])
const evidenceVisible=ref(false);const evidenceTransaction=ref<TransactionPreview|null>(null)
function openEvidence(row:TransactionPreview){evidenceTransaction.value=row;evidenceVisible.value=true}
const detailEvidenceExpected = ref(false)
const detailConfirmMode = ref(false); const detailConfirming = ref(false); const detailSelectedIds = ref<string[]>([])

const totalAccounts = computed(() => people.value.reduce((sum, item) => sum + Number(item.account_count || 0), 0))
const totalExternalIncome = computed(() => people.value.reduce((sum, item) => sum + Number(item.external_income || 0), 0))
const totalExternalExpense = computed(() => people.value.reduce((sum, item) => sum + Number(item.external_expense || 0), 0))
const totalOrganizationAccounts = computed(() => organizations.value.reduce((sum, item) => sum + Number(item.account_count || 0), 0))
const totalOrganizationIncome = computed(() => organizations.value.reduce((sum, item) => sum + Number(item.external_income || 0), 0))
const totalOrganizationExpense = computed(() => organizations.value.reduce((sum, item) => sum + Number(item.external_expense || 0), 0))
const filteredPeople = computed(() => { const keyword=personKeyword.value.trim().toLowerCase(); return people.value.filter(item=>!keyword||String(item.person_name||'').toLowerCase().includes(keyword)) })
const filteredOrganizations = computed(() => { const keyword=organizationKeyword.value.trim().toLowerCase(); return organizations.value.filter(item=>!keyword||String(item.organization_name||'').toLowerCase().includes(keyword)) })
const pendingAccounts = computed(() => (personProfile.value?.accounts || []).filter((item: any) => item.verification_status !== 'verified').length)
const topHour = computed(() => { const rows = personProfile.value?.hour_distribution || []; if (!rows.length) return '-'; const top = [...rows].sort((a: any,b: any) => b.count - a.count)[0]; return `${top.hour}时（${top.count}笔）` })
const aliasesLine=computed(()=>{const aliases=personInfo.value?.person?.aliases||[];return aliases.length?`别名：${aliases.join('、')}`:'暂无别名'})
const employmentLine=computed(()=>[personInfo.value?.person?.work_unit,personInfo.value?.person?.job_title].filter(Boolean).join(' · ')||'待补充')
const personIdentityLine=computed(()=>[personInfo.value?.person?.case_role||personInfo.value?.person?.role_tag,employmentLine.value].filter(value=>value&&value!=='待补充').join(' · ')||'人员信息待补充')
const accountOwners = computed(() => [...new Set(accounts.value.map(item => item.owner_name || item.account_name || '待识别'))].sort())
const filteredAccounts = computed(() => accounts.value.filter(item => {
  const keyword = accountKeyword.value.trim().toLowerCase()
  const owner = item.owner_name || item.account_name || '待识别'
  return (!keyword || [owner,item.account_name,item.account_number,item.bank_name,item.account_type_label].some(value => String(value||'').toLowerCase().includes(keyword)))
    && (!accountOwner.value || owner === accountOwner.value)
    && (!accountOwnershipStatus.value || item.ownership_status === accountOwnershipStatus.value)
}))
const filteredAccountTotals = computed(() => filteredAccounts.value.reduce((total,item) => ({income:total.income+Number(item.total_income||0),expense:total.expense+Number(item.total_expense||0),count:total.count+Number(item.transaction_count||0)}), {income:0,expense:0,count:0}))
const ownershipProposal = computed(() => {
  if (activeView.value === 'organization' && organizationProfile.value?.organization) return { entity_type: 'company', id: organizationProfile.value.organization.id, name: organizationProfile.value.organization.company_name }
  if (activeView.value === 'person' && personProfile.value?.person) return { entity_type: 'person', id: personProfile.value.person.id, name: personProfile.value.person.person_name }
  return null
})

function compactMoney(value: string | number | null | undefined) { const amount=Number(value||0); if(Math.abs(amount)>=100000000)return `${(amount/100000000).toFixed(2)}亿`; if(Math.abs(amount)>=10000)return `${(amount/10000).toFixed(1)}万`; return money(amount) }
function shortId(value?: string) { return value ? value.slice(0, 8) : '-' }
async function loadProjects() { projects.value = await fetchProjects(); if (projects.value.length) { projectId.value = resolveProjectId(projects.value, route.query.project_id); await loadData() } }
const summaryRequests = new RequestSequence()
const profileRequests = new RequestSequence()
async function loadData() {
  if (!projectId.value) return
  const request = summaryRequests.begin()
  profileRequests.begin()
  const project = projectId.value
  rememberProjectId(project)
  loading.value = true
  try {
    const [personRows, organizationRows, accountRows] = await Promise.all([fetchPersonSummaries(project), fetchOrganizationSummaries(project), fetchAccountSummaries(project)])
    if (!summaryRequests.isCurrent(request)) return
    people.value = personRows; organizations.value = organizationRows; accounts.value = accountRows
    personProfile.value = null; organizationProfile.value = null; personInfo.value = null; accountProfile.value = null
    if (people.value.length) await selectPerson(people.value[0])
    else if (organizations.value.length) { activeView.value = 'organization'; await selectOrganization(organizations.value[0]) }
  } catch (error) { if (summaryRequests.isCurrent(request)) showError(error, '加载主体综合研判信息失败') }
  finally { if (summaryRequests.isCurrent(request)) loading.value = false }
}
async function selectPerson(row: any) {
  const request = profileRequests.begin()
  profileLoading.value = true; personSection.value = 'identity'
  try {
    const [profile, information] = await Promise.all([fetchPersonProfile(projectId.value, row.person_id), fetchPersonInformationProfile(projectId.value, row.person_id)])
    if (!profileRequests.isCurrent(request)) return
    personProfile.value = profile; personInfo.value = information
  } catch (error) { if (profileRequests.isCurrent(request)) showError(error, '加载人员综合研判信息失败') }
  finally { if (profileRequests.isCurrent(request)) profileLoading.value = false }
}
async function selectOrganization(row: any) {
  const request = profileRequests.begin()
  profileLoading.value = true
  try {
    const profile = await fetchOrganizationProfile(projectId.value, row.organization_id)
    if (profileRequests.isCurrent(request)) organizationProfile.value = profile
  } catch (error) { if (profileRequests.isCurrent(request)) showError(error, '加载单位组织资金画像失败') }
  finally { if (profileRequests.isCurrent(request)) profileLoading.value = false }
}
async function selectAccount(row: AccountSummary) {
  const request = profileRequests.begin()
  selectedAccountSummary.value = row; profileLoading.value = true
  try {
    const profile = await fetchAccountProfile(projectId.value, row.account_number)
    if (profileRequests.isCurrent(request)) accountProfile.value = profile
  } catch (error) { if (profileRequests.isCurrent(request)) showError(error, '加载账户详情失败') }
  finally { if (profileRequests.isCurrent(request)) profileLoading.value = false }
}
function accountOwnershipLabel(status?:string){return status==='verified'?'已核实':status==='rejected'?'已排除':status==='unresolved'?'待识别':'待核实'}
function openSelectedAccountOwnership(){if(!selectedAccountSummary.value)return;accountTarget.value=selectedAccountSummary.value;accountConfirmVisible.value=true}

function openAccountConfirm(row: any) { accountTarget.value = row; accountConfirmVisible.value = true }
function ownershipLabel(status:string){return status==='verified'?'已确认，可修改':status==='rejected'?'已排除，重新核实':status==='unresolved'?'所有人待识别':'点击核实'}
async function ownershipUpdated(){
  const personId=personProfile.value?.person?.id
  const organizationId=organizationProfile.value?.organization?.id
  const accountNumber=selectedAccountSummary.value?.account_number
  const [personRows,organizationRows,accountRows]=await Promise.all([fetchPersonSummaries(projectId.value),fetchOrganizationSummaries(projectId.value),fetchAccountSummaries(projectId.value)])
  people.value=personRows;organizations.value=organizationRows;accounts.value=accountRows
  if(personId)[personProfile.value,personInfo.value]=await Promise.all([fetchPersonProfile(projectId.value,personId),fetchPersonInformationProfile(projectId.value,personId)])
  if(organizationId)organizationProfile.value=await fetchOrganizationProfile(projectId.value,organizationId)
  if(accountNumber){selectedAccountSummary.value=accounts.value.find(item=>item.account_number===accountNumber)||null;accountProfile.value=await fetchAccountProfile(projectId.value,accountNumber)}
}
function organizationTypeLabel(value?:string){return ({company:'企业',government:'政府或财政单位',collective:'村集体或基层组织',institution:'事业单位',social_organization:'社会组织'} as Record<string,string>)[value||'']||'其他单位组织'}
function informationNatureLabel(value?:string){return ({fact:'客观资料或明确事实',judgment:'办案人员判断',inference:'系统推断，待核实'} as Record<string,string>)[value||'']||'信息属性待核实'}
function openPersonEditor(){if(!personInfo.value)return;Object.assign(personEditForm,personInfo.value.person,{aliasesText:(personInfo.value.person.aliases||[]).join('、')});personEditorVisible.value=true}
async function savePersonInfo(){if(!personInfo.value?.person?.id)return;personSaving.value=true;try{personInfo.value=await updatePersonProfile(projectId.value,personInfo.value.person.id,{...personEditForm,aliases:personEditForm.aliasesText});personEditorVisible.value=false;people.value=await fetchPersonSummaries(projectId.value);ElMessage.success('人员信息已保存，并已用于当前资金研判')}catch(error){showError(error,'保存人员信息失败')}finally{personSaving.value=false}}
function openSmartIntake(){if(!personProfile.value?.person)return;router.push({path:'/people',query:{text:`人员：${personProfile.value.person.person_name}。请补充其身份、职业、案件角色、关联公司、使用账户、人员关系和资金角色。`}})}

function prepareDetail(title: string, description: string, basis = '') { detailTitle.value = title; detailDescription.value = description; detailBasis.value = basis; detailTransactions.value = []; detailMeta.value = []; detailEvidenceExpected.value = false; detailConfirmMode.value = false; detailSelectedIds.value = []; detailVisible.value = true }
async function openCategoryDetail(row: any) {
  prepareDetail(`收支分类：${row.category}`, `该分类收入 ${money(row.income)} 元、支出 ${money(row.expense)} 元，共涉及 ${row.count} 笔流水。`, `主要判断依据：${row.basis}`)
  detailMeta.value = [{label:'收入笔数',value:`${row.income_count || 0} 笔`},{label:'支出笔数',value:`${row.expense_count || 0} 笔`},{label:'分类状态',value:row.category.includes('待核实') || row.category.includes('未分类') ? '需要人工核实' : '系统初步分类'}]
  detailConfirmMode.value = row.category.includes('疑似本人账户划转')
  await loadEvidence(row.transaction_ids || [])
}
async function openCounterpartyDetail(row: any) {
  prepareDetail(`交易对象：${row.counterparty_name}`, `${row.merge_basis}。涉及 ${row.counterparty_accounts?.length || 0} 个对方账号、${row.source_accounts?.length || 0} 个本方账号。`, `对象合并可信度：${Math.round(Number(row.merge_confidence || 0) * 100)}%`)
  detailMeta.value = [{label:'往来笔数',value:`${row.transaction_count} 笔`},{label:'从对方转入',value:`${money(row.income_amount)} 元`},{label:'向对方转出',value:`${money(row.expense_amount)} 元`},{label:'往来期间',value:`${row.first_transaction_date || '-'} 至 ${row.last_transaction_date || '-'}`}]
  detailLoading.value = true
  try { const result = await fetchCounterpartyTransactions(projectId.value, 'person', personProfile.value.person.id, row.group_key); detailTransactions.value = result.items } catch (error) { showError(error, '加载交易对象明细失败') } finally { detailLoading.value = false }
}
async function openOrganizationCounterpartyDetail(row: any) {
  const organization = organizationProfile.value?.organization
  if (!organization) return
  prepareDetail(`交易对象：${row.counterparty_name}`, `${organization.company_name}通过全部对公账户与该对象发生 ${row.transaction_count} 笔往来。`, `对象合并可信度：${Math.round(Number(row.merge_confidence || 0) * 100)}%`)
  detailMeta.value = [{label:'往来笔数',value:`${row.transaction_count} 笔`},{label:'从对方转入',value:`${money(row.income_amount)} 元`},{label:'向对方转出',value:`${money(row.expense_amount)} 元`},{label:'往来期间',value:`${row.first_transaction_date || '-'} 至 ${row.last_transaction_date || '-'}`}]
  detailLoading.value = true
  try { const result = await fetchCounterpartyTransactions(projectId.value, 'organization', organization.id, row.group_key); detailTransactions.value = result.items } catch (error) { showError(error, '加载单位组织交易对象明细失败') } finally { detailLoading.value = false }
}
async function openRiskDetail(risk: any) {
  prepareDetail(`风险提示：${risk.rule_name}`, risk.explanation, `系统判断把握：${Math.round(Number(risk.confidence || 0) * 100)}%，仅作为核查提示`)
  detailMeta.value = Object.entries(risk.detail || {}).filter(([key]) => key !== 'trigger').slice(0, 6).map(([key,value]) => ({ label: detailLabel(key), value: Array.isArray(value) ? value.join('、') : String(value ?? '-') }))
  await loadEvidence(risk.transaction_ids || [])
}
function handleDetailSelection(rows: TransactionPreview[]) { detailSelectedIds.value = rows.map(row => row.transaction_id).filter(Boolean) }
async function confirmSelectedInternalTransfers() {
  if (!personProfile.value?.person?.id || !detailSelectedIds.value.length) return
  detailConfirming.value = true
  try {
    const result = await confirmPersonInternalTransfers(projectId.value, personProfile.value.person.id, detailSelectedIds.value)
    ElMessage.success(`已确认 ${result.updated_count} 笔本人账户内部划转`)
    const personId = personProfile.value.person.id
    personProfile.value = await fetchPersonProfile(projectId.value, personId)
    people.value = await fetchPersonSummaries(projectId.value)
    detailVisible.value = false
  } catch (error) { showError(error, '确认本人账户划转失败') } finally { detailConfirming.value = false }
}
async function openBehavior(kind: 'internal_transfer' | 'possible_internal_transfer' | 'top_hour' | 'pending_accounts') {
  const common = { label: '使用原则', value: '统计特征不等于违法异常，需要结合身份、业务和原始凭证判断' }
  let ids: string[] = []
  if (kind === 'internal_transfer') {
    prepareDetail('内部账户互转', `已确认的本人账户之间共有 ${personProfile.value.internal_transfer_count} 笔互转。这部分金额已从对外收支中剔除，避免重复统计。`, '依据：对方账号属于该人员的关联账户')
    ids = personProfile.value.behavior_transaction_ids?.internal_transfer || []
    detailMeta.value = [{ label: '互转笔数', value: `${personProfile.value.internal_transfer_count} 笔` }, { label: '统计处理', value: '不计入对外收入和对外支出' }, common]
  } else if (kind === 'possible_internal_transfer') {
    const count = personProfile.value.possible_internal_transfer_count || 0
    prepareDetail('同名但账号不完整', `共有 ${count} 笔交易的对方姓名与本人相同，但账号信息不足，系统没有自动当作内部划转。`, '依据：姓名一致，但对方账号无法核对')
    ids = personProfile.value.behavior_transaction_ids?.possible_internal_transfer || []
    detailMeta.value = [{ label: '待核对流水', value: `${count} 笔` }, { label: '处理状态', value: '未从对外收支中剔除' }, common]
  } else if (kind === 'top_hour') {
    const rows = personProfile.value.hour_distribution || []
    const top = [...rows].sort((a: any, b: any) => b.count - a.count)[0]
    prepareDetail('最常交易时段', `在当前已导入流水中，交易最集中的小时为 ${topHour.value}。高频时段本身不是风险，只用于理解账户使用习惯。`, '依据：按交易时间的小时汇总')
    ids = top ? personProfile.value.behavior_transaction_ids?.[`hour:${top.hour}`] || [] : []
    detailMeta.value = [{ label: '集中时段', value: top ? `${top.hour}时` : '无有效时间' }, { label: '交易笔数', value: `${top?.count || 0} 笔` }, { label: '交易金额', value: `${money(top?.amount)} 元` }, common]
  } else {
    const pending = (personProfile.value.accounts || []).filter((item: any) => item.verification_status !== 'verified')
    prepareDetail('账户归属待确认', `当前有 ${pending.length} 个账户由系统根据流水户名自动关联，但尚未由办案人员确认。请在“关联账户总览”中点击账户逐个核对。`, '账户归属核对事项，不对应单笔风险流水')
    detailMeta.value = [
      { label: '待确认账户', value: `${pending.length} 个` },
      { label: '账号清单', value: pending.map((item: any) => item.account_number).join('、') || '无' },
      common,
    ]
  }
  detailEvidenceExpected.value = kind !== 'pending_accounts'
  await loadEvidence(ids)
}
async function loadEvidence(ids: string[]) { if (!ids.length) return; detailLoading.value = true; try { detailTransactions.value = await fetchGraphEdgeTransactions(projectId.value, 'both', ids.slice(0, 500)) } catch (error) { showError(error, '加载证据流水失败') } finally { detailLoading.value = false } }
function detailLabel(key: string) { return ({transaction_count:'涉及笔数',total_amount:'涉及金额',first_date:'开始日期',last_date:'结束日期',date:'发生日期',window_days:'时间范围',out_amount:'转出金额',income_amount:'转入金额',matched_keywords:'识别词语',notice:'说明'} as Record<string,string>)[key] || key }
function showError(error: unknown, fallback: string) { ElMessage.error(apiErrorText(error,fallback)) }
onMounted(loadProjects)
</script>

<style scoped>
.profile-page{min-width:1050px}.header,.profile-title{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:16px}.header h2,.profile-title h3,h4{margin:0 0 7px}.control-band{padding:12px 15px 4px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#f7f9fc, var(--app-surface));margin-bottom:12px}.control-band .el-select{width:330px}.stats-grid,.profile-metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:16px}.metric{border:1px solid light-dark(#dfe7f1, var(--app-border));background:light-dark(#fff, var(--app-surface));padding:13px 15px;border-radius:6px}.metric span{display:block;color:light-dark(#748198, var(--app-muted));font-size:13px;margin-bottom:6px}.metric strong{color:light-dark(#203b63, var(--app-link));font-size:19px}.metric.income strong,.income-text{color:light-dark(#14855c, var(--app-accent))}.metric.expense strong,.expense-text{color:light-dark(#d3554b, var(--app-negative))}.pending{color:light-dark(#b57918, var(--app-warning));font-size:12px}.profile{margin-top:20px;border-top:1px solid light-dark(#dfe7f1, var(--app-border));padding-top:18px}.profile-title p{color:light-dark(#748198, var(--app-muted));margin:0}.roles{display:flex;gap:7px;flex-wrap:wrap}.profile-section{border:1px solid light-dark(#e0e8f1, var(--app-border));background:light-dark(#fff, var(--app-surface));padding:15px;margin-top:13px}.split{display:grid;grid-template-columns:1fr 1fr;gap:13px}.section-title{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:9px}.section-title h4{margin-bottom:3px}.section-title p{margin:0;color:light-dark(#7b8798, var(--app-muted));font-size:12px}.section-title>span{color:light-dark(#b57918, var(--app-warning));font-size:12px}:deep(.profile-section .el-table__row){cursor:pointer}.behavior{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;margin-bottom:12px}.behavior button{position:relative;text-align:left;padding:11px 32px 11px 11px;border:1px solid light-dark(#e0e8f1, var(--app-border));background:light-dark(#f8fafc, var(--app-surface));color:light-dark(#263e5d, var(--app-link));cursor:pointer}.behavior button:hover,.risk-list button:hover{border-color:light-dark(#8fb7df, var(--app-border));background:light-dark(#f3f8fd, var(--app-surface))}.behavior span,.behavior strong,.behavior small{display:block}.behavior span{font-size:12px;color:light-dark(#66778d, var(--app-muted))}.behavior strong{margin-top:4px}.behavior small{margin-top:3px;color:light-dark(#8a96a6, var(--app-muted))}.behavior .el-icon,.risk-list .el-icon{position:absolute;right:10px;top:50%;transform:translateY(-50%);color:light-dark(#7d92aa, var(--app-muted))}.risk-list button{position:relative;width:100%;display:grid;grid-template-columns:auto minmax(0,1fr);gap:5px 9px;text-align:left;padding:9px 34px 9px 8px;border:0;border-bottom:1px solid light-dark(#e8edf3, var(--app-border));background:light-dark(#fff, var(--app-surface));cursor:pointer}.risk-list button>span{font-size:12px;line-height:1.45;color:light-dark(#52647a, var(--app-muted))}.risk-list button>small{grid-column:2;color:light-dark(#8190a2, var(--app-muted))}.conclusion p{line-height:1.8;margin:0 0 9px}.dialog-notice{margin-top:14px}.detail-intro{padding:12px 14px;border-left:4px solid light-dark(#4e82bb, var(--app-link));background:light-dark(#f4f8fc, var(--app-surface))}.detail-intro p{margin:0 0 8px;line-height:1.7}.detail-meta{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid light-dark(#dfe7f1, var(--app-border));margin-top:14px}.detail-meta>div{padding:10px 12px;border-right:1px solid light-dark(#e5ebf2, var(--app-border))}.detail-meta span,.detail-meta strong{display:block}.detail-meta span{font-size:12px;color:light-dark(#77869a, var(--app-muted))}.detail-meta strong{margin-top:5px;color:light-dark(#273f5d, var(--app-link));overflow-wrap:anywhere}.detail-count{color:light-dark(#748198, var(--app-muted));margin-bottom:8px;font-size:13px}@media(max-width:1100px){.stats-grid,.profile-metrics{grid-template-columns:repeat(2,1fr)}.split{grid-template-columns:1fr}.detail-meta{grid-template-columns:repeat(2,1fr)}}
.detail-confirm-bar{display:flex;align-items:center;justify-content:space-between;gap:16px;margin:14px 0;padding:12px 14px;border:1px solid light-dark(#b9d4ee, var(--app-border));background:light-dark(#f2f7fc, var(--app-surface))}.detail-confirm-bar strong,.detail-confirm-bar span{display:block}.detail-confirm-bar strong{color:light-dark(#24496f, var(--app-link))}.detail-confirm-bar span{margin-top:4px;color:light-dark(#6f8094, var(--app-muted));font-size:12px}
.profile-section-tabs{margin-top:10px}.profile-section-tabs :deep(.el-tabs__header){margin-bottom:0}.profile-section-tabs :deep(.el-tabs__content){display:none}.wide-section{grid-column:1/-1}
.account-workspace{margin-top:12px}.account-tools{display:grid;grid-template-columns:minmax(260px,420px) 220px 170px 1fr;align-items:center;gap:10px;padding:12px 14px;border:1px solid light-dark(#dce5ef, var(--app-border));background:light-dark(#f7f9fc, var(--app-surface))}.account-tools>span{justify-self:end;color:light-dark(#748198, var(--app-muted));font-size:13px}.account-summary-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:12px 0}.account-identity,.owner-cell{display:grid;gap:5px}.account-identity strong{color:light-dark(#244564, var(--app-link));font-family:ui-monospace,SFMono-Regular,Menlo,monospace}.account-identity span,.date-cell small{color:light-dark(#7c899a, var(--app-muted));font-size:12px}.owner-cell{grid-template-columns:minmax(0,1fr) auto;align-items:center}.owner-cell strong{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.date-cell{display:flex;align-items:center;gap:7px}.amount-text{font-variant-numeric:tabular-nums;font-weight:650}.account-workspace :deep(.el-table__row){cursor:pointer}.account-workspace :deep(.el-table__cell){padding:10px 0}.account-detail{margin-top:18px}.detail-eyebrow{display:block;margin-bottom:4px;color:light-dark(#1768b2, var(--app-link));font-size:12px;font-weight:700}.account-conclusion{padding:15px 16px;border-left:3px solid light-dark(#4c83bb, var(--app-link));background:light-dark(#f5f8fc, var(--app-surface))}.account-conclusion p{margin:0 0 8px;line-height:1.75}.account-conclusion small{color:light-dark(#7c899a, var(--app-muted))}
.account-identity span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.identity-workspace{margin-top:13px}.identity-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;padding-bottom:12px;border-bottom:1px solid light-dark(#dce5ef, var(--app-border))}.identity-heading h4{margin-bottom:4px}.identity-heading p{margin:0;color:light-dark(#758398, var(--app-muted));font-size:12px}.identity-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin-top:12px;border:1px solid light-dark(#dce5ef, var(--app-border))}.identity-grid>div{min-width:0;padding:13px 15px;border-right:1px solid light-dark(#e3e9f1, var(--app-border));border-bottom:1px solid light-dark(#e3e9f1, var(--app-border))}.identity-grid>div:nth-child(4n){border-right:0}.identity-grid>div:nth-last-child(-n+4){border-bottom:0}.identity-grid span,.identity-grid strong,.identity-grid small{display:block}.identity-grid span{color:light-dark(#758398, var(--app-muted));font-size:12px}.identity-grid strong{margin-top:5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:light-dark(#263f5d, var(--app-link))}.identity-grid small{margin-top:5px;color:light-dark(#8a96a5, var(--app-muted));line-height:1.35}.identity-columns{display:grid;grid-template-columns:1fr 1fr;gap:13px;margin-top:13px}.identity-columns>section{padding:15px;border:1px solid light-dark(#dfe7f1, var(--app-border));background:light-dark(#fff, var(--app-surface))}.identity-columns p{margin:0;color:light-dark(#5d6e83, var(--app-muted));line-height:1.75}.source-lines{display:grid;gap:8px}.source-lines>div{display:grid;grid-template-columns:100px minmax(0,1fr);gap:10px;padding-bottom:7px;border-bottom:1px solid light-dark(#edf1f5, var(--app-border))}.source-lines b{color:light-dark(#344c69, var(--app-link))}.source-lines span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:light-dark(#6c7b90, var(--app-muted))}.person-edit-form{display:grid;grid-template-columns:1fr 1fr;gap:0 14px;padding:0 4px}.person-edit-form .span-2{grid-column:1/-1}.person-edit-form :deep(.el-select){width:100%}
.organization-identity{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin-top:13px;border:1px solid light-dark(#dce5ef, var(--app-border))}.organization-identity>div{min-width:0;padding:13px 15px;border-right:1px solid light-dark(#e3e9f1, var(--app-border))}.organization-identity>div:last-child{border-right:0}.organization-identity span,.organization-identity strong{display:block}.organization-identity span{color:light-dark(#758398, var(--app-muted));font-size:12px}.organization-identity strong{margin-top:6px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:light-dark(#263f5d, var(--app-link))}
.subject-workspace{display:grid;grid-template-columns:240px minmax(0,1fr);gap:18px;align-items:start}.subject-selector{position:sticky;top:68px;min-width:0;border-right:1px solid light-dark(#dde6ef, var(--app-border));padding-right:17px}.selector-heading{display:flex;align-items:flex-end;justify-content:space-between;margin-bottom:10px}.selector-heading>div{display:flex;align-items:baseline;gap:9px}.selector-heading h4{margin:0}.selector-heading span,.selector-heading small{color:light-dark(#758398, var(--app-muted));font-size:12px}.selector-list{max-height:calc(100vh - 286px);min-height:360px;margin-top:10px;overflow:auto;border-top:1px solid light-dark(#e1e8f0, var(--app-border))}.selector-list>button{display:block;width:100%;padding:12px 10px;border:0;border-bottom:1px solid light-dark(#e5ebf2, var(--app-border));background:light-dark(#fff, var(--app-surface));color:light-dark(#344a65, var(--app-link));text-align:left;cursor:pointer;transition:background-color .15s,border-color .15s}.selector-list>button:hover{background:light-dark(#f5f8fc, var(--app-surface))}.selector-list>button.active{background:light-dark(#edf5fd, var(--app-surface));border-left:3px solid light-dark(#2f7fc4, var(--app-link));padding-left:7px}.selector-list span,.selector-list small,.selector-list i{display:block}.selector-name{display:flex!important;align-items:flex-start;justify-content:space-between;gap:8px}.selector-name strong{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:light-dark(#203d60, var(--app-link))}.selector-name em{flex:none;padding:2px 5px;background:light-dark(#eef3f8, var(--app-subtle));color:light-dark(#5e7188, var(--app-muted));font-size:11px;font-style:normal}.selector-list>button>span:nth-child(2){margin-top:5px;color:light-dark(#758398, var(--app-muted));font-size:12px}.selector-list small{display:flex!important;gap:12px;margin-top:7px;font-size:12px}.selector-list small b{font-weight:600}.selector-list i{margin-top:6px;color:light-dark(#b57918, var(--app-warning));font-size:11px;font-style:normal}.subject-detail{min-width:0}.subject-detail>.profile{margin-top:0;padding-top:0;border-top:0}.subject-detail>.el-empty{padding-top:120px}
@media(max-width:1200px){.account-tools,.identity-columns{grid-template-columns:1fr 1fr}.account-tools>span{justify-self:start}.account-summary-strip,.identity-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.identity-grid>div:nth-child(2n){border-right:0}.identity-grid>div:nth-last-child(-n+4){border-bottom:1px solid light-dark(#e3e9f1, var(--app-border))}.identity-grid>div:nth-last-child(-n+2){border-bottom:0}}
@media(max-width:1000px){.subject-workspace{grid-template-columns:1fr}.subject-selector{position:static;border-right:0;border-bottom:1px solid light-dark(#dde6ef, var(--app-border));padding:0 0 14px}.selector-list{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 10px;max-height:260px;min-height:0}.selector-list>button{border-left:1px solid light-dark(#e5ebf2, var(--app-border))}.selector-list>button.active{border-left:3px solid light-dark(#2f7fc4, var(--app-link))}.subject-detail>.profile{padding-top:4px}}
@media(max-width:900px){.selector-list{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>
<style scoped>
.profile-page{min-width:0!important}
.control-band{border-left:0;border-right:0;background:light-dark(#f5f7f6, var(--app-surface))}
.profile-section{border:0;border-top:1px solid light-dark(#e1e7e3, var(--app-border));padding:16px 0}
.identity-columns>section{border:0;border-top:1px solid light-dark(#e1e7e3, var(--app-border));padding:16px 0}
.selector-list{min-height:200px}
@media(max-width:760px){
  .control-band .el-select{width:100%}
  .control-band :deep(.el-form-item__content){min-width:0}
  .account-tools,.identity-columns,.person-edit-form{grid-template-columns:minmax(0,1fr)}
  .profile-title,.identity-heading,.detail-confirm-bar{flex-wrap:wrap;gap:12px}
  .stats-grid,.profile-metrics,.account-summary-strip{gap:8px}
  .metric{padding:12px 10px;min-width:0}
  .metric strong{font-size:16px;overflow-wrap:anywhere}
  .organization-identity{grid-template-columns:repeat(2,minmax(0,1fr))}
  .subject-selector{padding-bottom:12px}
  .selector-list{max-height:180px;min-height:0}
  .selector-heading>small{display:none}
}
@media(max-width:420px){.selector-list{grid-template-columns:1fr}}
</style>
