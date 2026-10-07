import assert from 'node:assert/strict'
import { test } from 'node:test'
import { buildTableFilterOptions, filterTableRows, matchesNumericFilter } from '../src/utils/tableFilters.ts'

test('empty values never match numeric zero', () => {
  for (const value of [null, undefined, '', ' ', 'not a number']) {
    assert.equal(matchesNumericFilter(value, { operator: 'eq', value: 0 }), false)
  }
  assert.equal(matchesNumericFilter('0.00', { operator: 'eq', value: 0 }), true)
})

test('range accepts independent bounds, zero bounds and reversed bounds', () => {
  assert.equal(matchesNumericFilter(5, { operator: 'between', value: 10 }), false)
  assert.equal(matchesNumericFilter(15, { operator: 'between', value: 10 }), true)
  assert.equal(matchesNumericFilter(5, { operator: 'between', value2: 10 }), true)
  assert.equal(matchesNumericFilter(15, { operator: 'between', value2: 10 }), false)
  assert.equal(matchesNumericFilter(-1, { operator: 'between', value: 0 }), false)
  assert.equal(matchesNumericFilter(1, { operator: 'between', value2: 0 }), false)
  assert.equal(matchesNumericFilter(15, { operator: 'between', value: 20, value2: 10 }), true)
})

test('comparison and selected amounts intersect', () => {
  for (const [operator, value, expected] of [
    ['gt', 10, false], ['gte', 10, true], ['lt', 10, false], ['lte', 10, true], ['eq', 10, true],
  ] as const) {
    assert.equal(matchesNumericFilter(value, { operator, value: 10 }), expected)
  }
  assert.equal(matchesNumericFilter('1,000.01', { values: ['1000.01'] }), true)
  assert.equal(matchesNumericFilter(10, { operator: 'gt', value: 0, values: ['20'] }), false)
  assert.equal(matchesNumericFilter(0, { min: 0, max: 5 }), true)
})

test('filter options respect all other column filters', () => {
  const rows = [{ name: '甲', income: 10 }, { name: '乙', income: 0 }, { name: '丙', income: -10 }]
  const available = filterTableRows(rows, { income: { operator: 'gt', value: 0 }, name: ['乙'] }, { excludedKey: 'name' })
  assert.deepEqual(buildTableFilterOptions(available, 'name'), [{ value: '甲', label: '甲', count: 1 }])
  assert.deepEqual(filterTableRows(rows, { income: { operator: 'gt', value: 0 }, name: ['乙'] }), [])
})

test('custom resolver null is intentional and is not replaced with raw data', () => {
  const options = { valueResolver: () => null }
  assert.deepEqual(filterTableRows([{ income: 5 }], { income: { operator: 'gt', value: 0 } }, options), [])
  assert.deepEqual(buildTableFilterOptions([{ income: 5 }], 'income', { ...options, mode: 'number', includeBlank: true }), [])
})

test('inactive filters return original data; nested paths and date ranges still work', () => {
  const rows = [{ account: { name: '甲' }, date: '2026-07-01' }, { account: { name: '乙' }, date: '2026-07-05' }]
  assert.equal(filterTableRows(rows, { 'account.name': [], date: [] }), rows)
  assert.deepEqual(filterTableRows(rows, { 'account.name': ['甲'], date: ['2026-07-01', '2026-07-02'] }, { modes: { date: 'date' } }), [rows[0]])
})
