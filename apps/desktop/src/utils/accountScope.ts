export interface AccountOwnerLike {
  owner_entity_id?: string | null
  owner_entity_type?: string | null
  owner_name?: string | null
  account_name?: string | null
}

export function normalizeAccountNumber(value: unknown) {
  return String(value ?? '').replace(/[\s-]/g, '')
}

export interface AccountOwnerOption {
  key: string
  name: string
  entityType: string
  accountCount: number
}

export function accountOwnerKey(account: AccountOwnerLike) {
  return account.owner_entity_id ? `${account.owner_entity_type || 'person'}:${account.owner_entity_id}` : 'unassigned'
}

export function buildAccountOwnerOptions(accounts: AccountOwnerLike[]): AccountOwnerOption[] {
  const grouped = new Map<string, AccountOwnerOption>()
  for (const account of accounts) {
    const key = accountOwnerKey(account)
    const existing = grouped.get(key)
    if (existing) {
      existing.accountCount += 1
      continue
    }
    grouped.set(key, {
      key,
      name: key === 'unassigned' ? '所有人待识别' : account.owner_name || account.account_name || '名称待识别',
      entityType: key === 'unassigned' ? 'unassigned' : account.owner_entity_type || 'person',
      accountCount: 1,
    })
  }
  const typeOrder = (item: AccountOwnerOption) => item.entityType === 'person' ? 0 : item.entityType === 'company' ? 1 : 2
  return [...grouped.values()].sort((a, b) => typeOrder(a) - typeOrder(b) || a.name.localeCompare(b.name, 'zh-CN'))
}

export function groupAccountOwnerOptions(options: AccountOwnerOption[]) {
  return [
    { label: '人员', options: options.filter(item => item.entityType === 'person') },
    { label: '公司和单位', options: options.filter(item => item.entityType === 'company') },
    { label: '需要核实', options: options.filter(item => item.entityType === 'unassigned') },
  ].filter(group => group.options.length)
}

export function accountsForOwner<Account extends AccountOwnerLike>(accounts: Account[], ownerKey: string) {
  return accounts.filter(account => accountOwnerKey(account) === ownerKey)
}
