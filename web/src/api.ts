import type {
  BuildMeta,
  DmPack,
  GroupPack,
  InsightDoc,
  InsightIndexEntry,
  OverviewItem,
} from './types'

async function fetchJson<T>(url: string): Promise<T | null> {
  try {
    const r = await fetch(url)
    if (!r.ok) return null
    return (await r.json()) as T
  } catch {
    return null
  }
}

async function fetchText(url: string): Promise<string | null> {
  try {
    const r = await fetch(url)
    if (!r.ok) return null
    return await r.text()
  } catch {
    return null
  }
}

export const fetchOverview = () => fetchJson<OverviewItem[]>('/data/overview.json')
export const fetchBuildMeta = () => fetchJson<BuildMeta>('/data/build_meta.json')
export const fetchGroupPack = (id: string) =>
  fetchJson<GroupPack>(`/data/group_${id}.json`)
export const fetchDmPack = (id: string) => fetchJson<DmPack>(`/data/dm_${id}.json`)
export const fetchInsightIndex = () =>
  fetchJson<InsightIndexEntry[]>('/insights/index.json')
export const fetchInsightDoc = (slug: string) =>
  fetchJson<InsightDoc>(`/insights/${slug}.json`)
export const fetchInsightMarkdown = (slug: string) =>
  fetchText(`/insights/${slug}.md`)
