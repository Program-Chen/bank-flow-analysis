export interface BatchFailure<T> {
  item: T
  error: unknown
}

export interface BatchResult<T> {
  succeeded: T[]
  failed: BatchFailure<T>[]
}

export async function runBatch<T>(
  items: readonly T[],
  worker: (item: T) => Promise<unknown>,
  concurrency = 4
): Promise<BatchResult<T>> {
  const succeeded: T[] = []
  const failed: BatchFailure<T>[] = []
  let cursor = 0

  async function consume() {
    while (cursor < items.length) {
      const item = items[cursor]
      cursor += 1
      try {
        await worker(item)
        succeeded.push(item)
      } catch (error) {
        failed.push({ item, error })
      }
    }
  }

  const workerCount = Math.min(Math.max(1, concurrency), items.length)
  await Promise.all(Array.from({ length: workerCount }, () => consume()))
  return { succeeded, failed }
}
