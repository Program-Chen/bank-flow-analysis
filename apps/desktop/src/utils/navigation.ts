export const navigationGroups = [
  { label: '项目与材料', items: [
    { path: '/projects', title: '项目管理', icon: 'FolderOpened' },
    { path: '/imports', title: '材料导入', icon: 'UploadFilled' },
    { path: '/transactions', title: '流水明细', icon: 'Tickets' },
  ] },
  { label: '分析与核查', items: [
    { path: '/statistics', title: '统计分析', icon: 'DataAnalysis' },
    { path: '/accounts', title: '人员与机构', icon: 'User' },
    { path: '/counterparties', title: '交易对手', icon: 'Connection' },
    { path: '/risks', title: '核查线索', icon: 'Warning' },
    { path: '/graph', title: '资金关系图', icon: 'Share' },
    { path: '/flow-requests', title: '调取清单', icon: 'List' },
  ] },
  { label: '报告与工具', items: [
    { path: '/reports', title: '分析报告', icon: 'DocumentChecked' },
    { path: '/search', title: '全文检索', icon: 'Search' },
    { path: '/settings', title: '系统设置', icon: 'Setting' },
  ] },
] as const

const titles: Record<string, string> = Object.fromEntries(
  navigationGroups.flatMap(group => group.items.map(item => [item.path, item.title])),
)

export function pageTitle(path: string): string {
  if (path === '/people' || path === '/entities') return '人员档案'
  return titles[path] || '银行流水分析'
}

export function activeNavigationPath(path: string): string {
  return path === '/people' || path === '/entities' ? '/accounts' : path
}
