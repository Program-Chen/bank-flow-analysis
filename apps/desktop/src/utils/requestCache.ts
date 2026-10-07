interface CacheEntry {
  expiresAt: number
  data: unknown
}

export class RequestSequence {
  private version = 0

  begin(): number { return ++this.version }
  isCurrent(version: number): boolean { return version === this.version }
}

export class RequestCache {
  private entries = new Map<string, CacheEntry>()
  private pending = new Map<string, Promise<unknown>>()
  private maxEntries: number

  constructor(maxEntries = 80) {
    this.maxEntries = maxEntries
  }

  get<T>(key: string, loader: () => Promise<T>, ttl = 60_000): Promise<T> {
    const cached = this.entries.get(key)
    if (cached && Date.now() < cached.expiresAt) return Promise.resolve(cached.data as T)
    const pending = this.pending.get(key)
    if (pending) return pending as Promise<T>

    const request: Promise<T> = Promise.resolve().then(loader).then(data => {
      // Invalidated requests must not repopulate the cache or remove their successors.
      if (this.pending.get(key) === request) {
        const now = Date.now()
        for (const [entryKey, entry] of this.entries) {
          if (entry.expiresAt <= now) this.entries.delete(entryKey)
        }
        this.entries.delete(key)
        while (this.entries.size >= this.maxEntries) {
          this.entries.delete(this.entries.keys().next().value!)
        }
        this.entries.set(key, { data, expiresAt: now + ttl })
      }
      return data
    }).finally(() => {
      if (this.pending.get(key) === request) this.pending.delete(key)
    })
    this.pending.set(key, request)
    return request
  }

  invalidate(matches: (key: string) => boolean): void {
    for (const key of this.entries.keys()) if (matches(key)) this.entries.delete(key)
    for (const key of this.pending.keys()) if (matches(key)) this.pending.delete(key)
  }
}
