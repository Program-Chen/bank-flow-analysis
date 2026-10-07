/**
 * 数据库时间统一以 UTC 保存；界面始终按运行本机的时区展示。
 * SQLite 的 CURRENT_TIMESTAMP 不带时区标记，因此需明确按 UTC 解析。
 */
export function formatLocalDateTime(value?: string | null): string {
  if (!value) return '-'
  const normalized = value.includes('T') ? value : value.replace(' ', 'T')
  const hasTimezone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(normalized)
  const date = new Date(hasTimezone ? normalized : `${normalized}Z`)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat(undefined, {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false
  }).format(date)
}
