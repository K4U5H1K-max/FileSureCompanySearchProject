export type QueryState =
  | 'ok'
  | 'truncated'
  | 'empty'
  | 'invalid_characters'
  | 'no_results'
  | 'low_confidence_suggestions';

export type MatchedField = 'company_number' | 'name' | 'old_name';

export interface HighlightSpan {
  start: number;
  end: number;
}

export interface FiltersApplied {
  status: string[];
  state: string[];
}

export interface UIGuidance {
  title: string;
  message: string;
  hints: string[];
  examples: string[];
}

export interface CompanyResultItem {
  company_number: string;
  name: string;
  old_name: string | null;
  state: string;
  status: string;
  status_tone: string;
  incorporated: string;
  incorporated_year: number;
  paid_up_capital_inr: number;
  capital_display: string;
  similarity_score: number;
  matched_field: MatchedField;
  match_type: string;
  match_badge: string;
  former_name_note: string | null;
  is_verified_identity: boolean;
  highlight_spans: HighlightSpan[];
  score_breakdown: Record<string, number>;
}

export interface SearchMeta {
  latency_ms: number;
  total_results: number;
  total_suggestions: number;
  limit: number;
  db_version: string;
  channel_counts: Record<string, number>;
  caps_hit: Record<string, boolean>;
}

export interface SearchResponse {
  original_query: string;
  executed_query: string;
  query_type: string;
  query_state: QueryState;
  truncated: boolean;
  original_length: number;
  max_length: number;
  filters_applied: FiltersApplied;
  ui_guidance: UIGuidance | null;
  results: CompanyResultItem[];
  suggestions: CompanyResultItem[];
  meta: SearchMeta;
}

export interface FiltersResponse {
  statuses: string[];
  states: string[];
}

export interface ReadyResponse {
  status: string;
  db_filename: string;
  version: string;
  row_count: number;
  sqlite_version: string;
  trigram_tokenizer: boolean;
}

export interface SearchParams {
  q: string;
  statuses: string[];
  states: string[];
  limit: number;
  debug: boolean;
}
