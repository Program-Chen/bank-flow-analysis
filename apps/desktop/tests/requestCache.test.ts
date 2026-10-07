import assert from 'node:assert/strict'
import { test } from 'node:test'
import { RequestCache, RequestSequence } from '../src/utils/requestCache.ts'

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: Error) => void
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}

test('latest selection keeps its result when an older request completes later', async () => {
  const sequence = new RequestSequence()
  const old = deferred<string>()
  const current = deferred<string>()
  let visible = ''
  async function load(data: Promise<string>) {
    const request = sequence.begin()
    const result = await data
    if (sequence.isCurrent(request)) visible = result
  }
  const first = load(old.promise)
  const second = load(current.promise)
  current.resolve('selected person')
  await second
  old.resolve('initial person')
  await first
  assert.equal(visible, 'selected person')
})

test('new project invalidates pending profiles without affecting other sequences', () => {
  const profiles = new RequestSequence()
  const summaries = new RequestSequence()
  const profile = profiles.begin()
  const summary = summaries.begin()
  profiles.begin()
  assert.equal(profiles.isCurrent(profile), false)
  assert.equal(summaries.isCurrent(summary), true)
})

test('shares in-flight requests and completed results', async () => {
  const cache = new RequestCache()
  const data = deferred<number>()
  let calls = 0
  const loader = () => { calls += 1; return data.promise }
  const first = cache.get('key', loader)
  assert.equal(cache.get('key', loader), first)
  data.resolve(42)
  assert.equal(await first, 42)
  assert.equal(await cache.get('key', loader), 42)
  assert.equal(calls, 1)
})

test('invalidated old completion cannot remove or overwrite a new request', async () => {
  const cache = new RequestCache()
  const old = deferred<string>()
  const current = deferred<string>()
  const first = cache.get('key', () => old.promise)
  cache.invalidate(key => key === 'key')
  const second = cache.get('key', () => current.promise)
  old.resolve('stale')
  assert.equal(await first, 'stale')
  assert.equal(cache.get('key', async () => 'incorrect third request'), second)
  current.resolve('fresh')
  assert.equal(await second, 'fresh')
  assert.equal(await cache.get('key', async () => 'incorrect reload'), 'fresh')
})

test('invalidation is scoped and does not discard other projects', async () => {
  const cache = new RequestCache()
  const other = deferred<string>()
  const pending = cache.get('project:b:detail', () => other.promise)
  cache.invalidate(key => key.includes(':a:'))
  other.resolve('other project')
  await pending
  assert.equal(await cache.get('project:b:detail', async () => 'incorrect reload'), 'other project')
})

test('failed requests are not cached and can be retried', async () => {
  const cache = new RequestCache()
  await assert.rejects(cache.get('key', async () => { throw new Error('network') }), /network/)
  assert.equal(await cache.get('key', async () => 42), 42)
})

test('expiration and capacity bound retained data', async () => {
  const cache = new RequestCache(1)
  await cache.get('expired', async () => 1, 0)
  assert.equal(await cache.get('expired', async () => 2), 2)
  await cache.get('other', async () => 3)
  assert.equal(await cache.get('expired', async () => 4), 4)
})
