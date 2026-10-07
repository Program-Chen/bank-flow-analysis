import axios from 'axios'

export function formatAmount(value: string | number | null | undefined) {
  const amount = Number(value || 0)
  return Number.isFinite(amount)
    ? amount.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : String(value ?? '')
}

export function formatMoney(value: string | number | null | undefined) {
  return `${formatAmount(value)} 元`
}

export function apiErrorText(error: unknown, fallback: string) {
  return axios.isAxiosError(error) ? error.response?.data?.detail || fallback : fallback
}
