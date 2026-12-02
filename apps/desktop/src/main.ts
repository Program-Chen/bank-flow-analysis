import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import '@fontsource-variable/public-sans'
import './assets/styles.css'
import EnhancedTable from './components/EnhancedTable'
import EnhancedTableColumn from './components/EnhancedTableColumn'

const app = createApp(App).use(createPinia()).use(router).use(ElementPlus)
// Element Plus 已全局注册表格。在组件表中精准替换，避免二次注册警告。
;(app as any)._context.components.ElTable = EnhancedTable
;(app as any)._context.components.ElTableColumn = EnhancedTableColumn
app.mount('#app')
