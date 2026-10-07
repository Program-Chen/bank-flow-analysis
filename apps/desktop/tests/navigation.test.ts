import assert from 'node:assert/strict'
import { test } from 'node:test'
import { activeNavigationPath, navigationGroups, pageTitle } from '../src/utils/navigation.ts'
import { transactionStatusLabel } from '../src/utils/labels.ts'

test('navigation has unique paths and a single title for each workspace', () => {
  const items = navigationGroups.flatMap(group => [...group.items])
  assert.equal(items.length, 12)
  assert.equal(new Set(items.map(item => item.path)).size, items.length)
  for (const item of items) {
    assert.equal(pageTitle(item.path), item.title)
    assert.equal(activeNavigationPath(item.path), item.path)
  }
})

test('person detail and legacy entry keep the subject workspace active', () => {
  for (const path of ['/people', '/entities']) {
    assert.equal(activeNavigationPath(path), '/accounts')
    assert.equal(pageTitle(path), '人员档案')
  }
  assert.equal(pageTitle('/unknown'), '银行流水分析')
})

test('status labels translate known states without claiming unknown states passed', () => {
  assert.equal(transactionStatusLabel('auto_pass'), '系统校验通过')
  assert.equal(transactionStatusLabel('reviewed'), '人工已复核')
  assert.equal(transactionStatusLabel(null), '未识别')
  assert.equal(transactionStatusLabel('future_state'), 'future_state')
})
