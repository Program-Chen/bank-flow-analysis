export const transactionStatusLabels: Record<string, string> = {
  auto_pass: '系统校验通过', reviewed: '人工已复核', needs_review: '待复核',
  verified: '已确认', pending: '待确认',
}

export function transactionStatusLabel(value: string | null | undefined): string {
  return value ? transactionStatusLabels[value] || value : '未识别'
}
