// 与 Python 生成器产出的 data/*.json 字段一一对应，改字段必须同步两端。

export interface RangeInfo {
  since: number | null
  until: number | null
}

export interface OverviewItem {
  session_id: string
  name: string
  type: 'group' | 'dm'
  msg_count: number
  member_count: number | null
  last_active: number | null
  top_topic_words: string[]
}

export interface BuildMeta {
  built_at: string
  label: string
  session_count: number
  total_messages: number
  warnings: string[]
}

export interface WordTf {
  word: string
  tf: number
}

export interface MemberRow {
  name: string
  msg_count: number
  char_count: number
  days_active: number
  top_words: WordTf[]
  links_shared: number
  files_shared: number
  from_merged: boolean
}

export interface TopicWord {
  word: string
  tfidf: number
  sample_msg_ids: string[]
}

export interface Bigram {
  phrase: string
  count: number
}

export interface Pair {
  from: string
  to: string
  count: number
}

export interface QuoteCandidate {
  text: string
  sender: string
  ts: number
  score: number
  quoted_count: number
}

export interface ShareRow {
  sender: string
  ts: number
  url?: string
  title?: string
  name?: string
}

export interface Shares {
  links: ShareRow[]
  files: ShareRow[]
  miniprograms: ShareRow[]
}

export interface GroupPack {
  session_id: string
  name: string
  range: RangeInfo
  members: MemberRow[]
  activity_heatmap: number[][]
  hourly_trend: { ts: number; count: number }[]
  topics: { top_words: TopicWord[]; bigrams: Bigram[] }
  interactions: { at_pairs: Pair[]; quote_pairs: Pair[] }
  quotes_candidates: QuoteCandidate[]
  shares: Shares
  msg_type_dist: { type: string; count: number }[]
  merged_expanded_count: number
}

export interface SideRow {
  who: 'me' | 'other'
  name: string
  msg_count: number
  char_count: number
  top_words: { word: string; tf: number; count: number }[]
}

export interface DmPack {
  session_id: string
  name: string
  range: RangeInfo
  sides: SideRow[]
  hourly_trend: { ts: number; count: number }[]
  activity_heatmap: number[][]
  shares: Shares
}

export interface InsightIndexEntry {
  file: string
  title: string
  session: string
  themes: Record<string, string[]>
  created_at: string
}

export interface InsightDoc {
  title: string
  session: string
  session_id?: string
  themes: Record<string, string[]>
  created_at: string
}
