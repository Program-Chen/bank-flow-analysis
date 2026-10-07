import { createRouter, createWebHistory } from 'vue-router'
import MainLayout from '../layouts/MainLayout.vue'

const ProjectList = () => import('../views/projects/ProjectList.vue')
const ImportView = () => import('../views/imports/ImportView.vue')
const AccountsView = () => import('../views/accounts/AccountsView.vue')
const CounterpartiesView = () => import('../views/counterparties/CounterpartiesView.vue')
const RisksView = () => import('../views/risks/RisksView.vue')
const GraphView = () => import('../views/graph/GraphView.vue')
const EntitiesView = () => import('../views/entities/EntitiesView.vue')
const ReportsView = () => import('../views/reports/ReportsView.vue')
const SettingsView = () => import('../views/settings/SettingsView.vue')
const SearchView = () => import('../views/search/SearchView.vue')
const TransactionsView = () => import('../views/transactions/TransactionsView.vue')
const StatisticsView = () => import('../views/statistics/StatisticsView.vue')
const FlowRequestsView = () => import('../views/requests/FlowRequestsView.vue')

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      component: MainLayout,
      children: [
        { path: '', redirect: '/projects' },
        { path: 'projects', component: ProjectList },
        { path: 'imports', component: ImportView },
        { path: 'review', redirect: '/imports?tab=review' },
        { path: 'transactions', component: TransactionsView },
        { path: 'statistics', component: StatisticsView },
        { path: 'accounts', component: AccountsView },
        { path: 'counterparties', component: CounterpartiesView },
        { path: 'risks', component: RisksView },
        { path: 'flows', redirect: '/transactions' },
        { path: 'graph', component: GraphView },
        { path: 'flow-requests', component: FlowRequestsView },
        { path: 'people', component: EntitiesView },
        { path: 'entities', redirect: route => ({ path: '/people', query: route.query }) },
        { path: 'reports', component: ReportsView },
        { path: 'search', component: SearchView },
        { path: 'settings', component: SettingsView }
      ]
    }
  ]
})

const projectScopedPaths = new Set([
  '/imports',
  '/transactions',
  '/statistics',
  '/accounts',
  '/counterparties',
  '/risks',
  '/graph',
  '/flow-requests',
  '/people',
  '/reports',
])

router.beforeEach((to) => {
  if (!projectScopedPaths.has(to.path) || typeof to.query.project_id === 'string') return true
  const projectId = localStorage.getItem('active_project_id') || ''
  if (!projectId) return true
  return { path: to.path, query: { ...to.query, project_id: projectId }, hash: to.hash, replace: true }
})

export default router
