import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchFilters, fetchReady, searchCompanies } from './api/client';
import { DustHologramTitle } from './components/DustHologramTitle';
import { FilterPanel } from './components/FilterPanel';
import { GuidanceBanner } from './components/GuidanceBanner';
import { IndiaLowPolyMap } from './components/IndiaLowPolyMap';
import { LowPolyBackground } from './components/LowPolyBackground';
import { ResultCard } from './components/ResultCard';
import type { CompanyResultItem, ReadyResponse, SearchResponse } from './types/api';
import './App.css';

const MAX_NORMALIZED_LENGTH = 120;
const HISTORY_STORAGE_KEY = 'filesure_recent_queries_v1';
const THEME_STORAGE_KEY = 'filesure_theme_v1';
const MAX_HISTORY_ITEMS = 6;

const EXAMPLE_QUERIES: { label: string; value: string }[] = [
  { label: 'Current name', value: 'Bluepeak Chemicals Private Limited' },
  { label: 'Former name', value: 'Everline Foods Pvt Ltd' },
  { label: 'Typo / fuzzy', value: 'Chandka Textils' },
  { label: 'Exact CIN', value: 'U26441RJ1988PLC100137' },
];

function readInitialUrlState() {
  const params = new URLSearchParams(window.location.search);
  const q = params.get('q') ?? '';
  const statuses = params.getAll('status');
  const states = params.getAll('state');
  const rawLimit = Number(params.get('limit') ?? '20');
  const limit = [10, 20, 50].includes(rawLimit) ? rawLimit : 20;
  const debug = params.get('debug') === 'true';
  return { q, statuses, states, limit, debug };
}

function loadHistory(): string[] {
  try {
    const raw = window.localStorage.getItem(HISTORY_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

export default function App() {
  const initial = readInitialUrlState();

  // Search inputs & filters
  const [query, setQuery] = useState(initial.q);
  const [selectedStatuses, setSelectedStatuses] = useState<string[]>(initial.statuses);
  const [selectedStates, setSelectedStates] = useState<string[]>(initial.states);
  const [limit, setLimit] = useState<number>(initial.limit);
  const [debug, setDebug] = useState<boolean>(initial.debug);
  const [liveSearch, setLiveSearch] = useState<boolean>(true);
  const [filtersOpen, setFiltersOpen] = useState<boolean>(true);
  const [showDiagnostics, setShowDiagnostics] = useState<boolean>(false);

  // Backend metadata
  const [availableStatuses, setAvailableStatuses] = useState<string[]>([]);
  const [availableStates, setAvailableStates] = useState<string[]>([]);
  const [readyInfo, setReadyInfo] = useState<ReadyResponse | null>(null);
  const [backendStatus, setBackendStatus] = useState<'checking' | 'online' | 'offline'>('checking');

  // Search results state
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [selectedCompany, setSelectedCompany] = useState<CompanyResultItem | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<string[]>(() => loadHistory());

  // Theme (Light ivory default, Dark charcoal + luminescent dust holograms)
  const [darkMode, setDarkMode] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(THEME_STORAGE_KEY) === 'dark';
    } catch {
      return false;
    }
  });

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', darkMode ? 'dark' : 'light');
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, darkMode ? 'dark' : 'light');
    } catch {
      // Ignore storage error
    }
  }, [darkMode]);

  // Scroll transition progress (0 = top hero, 1 = scrolled cleanly into search workspace)
  const [scrollProgress, setScrollProgress] = useState<number>(0);

  const searchSectionRef = useRef<HTMLElement | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const activeAbortRef = useRef<AbortController | null>(null);
  const hasMountedSearchRef = useRef<boolean>(false);

  // Continuous bidirectional scroll progress for seamless dust dispersal <-> search fade
  useEffect(() => {
    let rafId = 0;
    const updateScroll = () => {
      const transitionSpan = Math.max(window.innerHeight * 0.85, 420);
      const progress = Math.min(Math.max(window.scrollY / transitionSpan, 0), 1);
      setScrollProgress(progress);
      rafId = 0;
    };

    const onScroll = () => {
      if (!rafId) {
        rafId = window.requestAnimationFrame(updateScroll);
      }
    };

    updateScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll, { passive: true });
    return () => {
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onScroll);
      if (rafId) window.cancelAnimationFrame(rafId);
    };
  }, []);

  // Load backend readiness + filter options once on mount
  useEffect(() => {
    const controller = new AbortController();

    fetchReady(controller.signal)
      .then((info) => {
        setReadyInfo(info);
        setBackendStatus('online');
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setBackendStatus('offline');
        }
      });

    fetchFilters(controller.signal)
      .then((filters) => {
        setAvailableStatuses(filters.statuses);
        setAvailableStates(filters.states);
      })
      .catch(() => {
        // Fallback handled by offline status indicator
      });

    return () => controller.abort();
  }, []);

  // Sync URL query params
  useEffect(() => {
    const params = new URLSearchParams();
    if (query.trim().length > 0) params.set('q', query.trim());
    for (const s of selectedStatuses) params.append('status', s);
    for (const st of selectedStates) params.append('state', st);
    if (limit !== 20) params.set('limit', String(limit));
    if (debug) params.set('debug', 'true');

    const next = params.toString();
    const newUrl = next ? `${window.location.pathname}?${next}` : window.location.pathname;
    window.history.replaceState(null, '', newUrl);
  }, [query, selectedStatuses, selectedStates, limit, debug]);

  const scrollToSearch = useCallback((focusInput = true) => {
    const targetY = Math.max(window.innerHeight * 0.9, 520);
    window.scrollTo({ top: targetY, behavior: 'smooth' });
    if (focusInput) {
      window.setTimeout(() => {
        searchInputRef.current?.focus({ preventScroll: true });
      }, 480);
    }
  }, []);

  // If URL already had a query on initial load, scroll directly to search workspace
  useEffect(() => {
    if (initial.q.trim().length > 0) {
      window.setTimeout(() => scrollToSearch(false), 80);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Keyboard shortcuts: '/' focuses search, 'Escape' blurs
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const isTyping =
        target?.tagName === 'INPUT' ||
        target?.tagName === 'TEXTAREA' ||
        target?.tagName === 'SELECT';

      if (event.key === '/' && !isTyping) {
        event.preventDefault();
        scrollToSearch(true);
      } else if (event.key === 'Escape' && document.activeElement === searchInputRef.current) {
        searchInputRef.current?.blur();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [scrollToSearch]);

  const pushHistory = useCallback((qValue: string) => {
    const trimmed = qValue.trim();
    if (!trimmed) return;
    setHistory((prev) => {
      const next = [trimmed, ...prev.filter((item) => item.toLowerCase() !== trimmed.toLowerCase())].slice(
        0,
        MAX_HISTORY_ITEMS
      );
      try {
        window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // Ignore storage quota errors
      }
      return next;
    });
  }, []);

  const executeSearch = useCallback(
    async (
      qOverride?: string,
      options?: { saveHistory?: boolean }
    ) => {
      const qValue = qOverride !== undefined ? qOverride : query;
      if (activeAbortRef.current) {
        activeAbortRef.current.abort();
      }
      const controller = new AbortController();
      activeAbortRef.current = controller;

      setLoading(true);
      setError(null);

      try {
        const result = await searchCompanies(
          {
            q: qValue,
            statuses: selectedStatuses,
            states: selectedStates,
            limit,
            debug,
          },
          controller.signal
        );
        setResponse(result);
        setBackendStatus('online');
        // Keep map synced if selected company is still in results, otherwise clear cleanly
        setSelectedCompany((prev) => {
          if (!prev) return null;
          const stillPresent = [...result.results, ...result.suggestions].find(
            (r) => r.company_number === prev.company_number
          );
          return stillPresent ?? null;
        });
        if (options?.saveHistory && qValue.trim().length > 0 && result.results.length > 0) {
          pushHistory(qValue);
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        const message = err instanceof Error ? err.message : 'Unable to reach search API';
        setError(message);
        setBackendStatus('offline');
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [query, selectedStatuses, selectedStates, limit, debug, pushHistory]
  );

  // Debounced live search when query or filters change
  useEffect(() => {
    if (!hasMountedSearchRef.current) {
      hasMountedSearchRef.current = true;
      if (initial.q.trim().length > 0) {
        void executeSearch(initial.q, { saveHistory: false });
      }
      return;
    }

    if (!liveSearch) return;
    if (query.trim().length === 0 && selectedStatuses.length === 0 && selectedStates.length === 0) {
      setResponse(null);
      setSelectedCompany(null);
      setError(null);
      return;
    }

    const timer = window.setTimeout(() => {
      void executeSearch(query, { saveHistory: false });
    }, 280);

    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, selectedStatuses, selectedStates, limit, debug, liveSearch]);

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    void executeSearch(query, { saveHistory: true });
  };

  const handleQuickSearch = (nextQuery: string) => {
    setQuery(nextQuery);
    void executeSearch(nextQuery, { saveHistory: true });
    scrollToSearch(false);
  };

  const toggleStatus = (status: string) => {
    setSelectedStatuses((prev) =>
      prev.includes(status) ? prev.filter((item) => item !== status) : [...prev, status]
    );
  };

  const toggleState = (stateName: string) => {
    setSelectedStates((prev) =>
      prev.includes(stateName) ? prev.filter((item) => item !== stateName) : [...prev, stateName]
    );
  };

  const clearFilters = () => {
    setSelectedStatuses([]);
    setSelectedStates([]);
    setLimit(20);
    setDebug(false);
  };

  const clearHistory = () => {
    setHistory([]);
    try {
      window.localStorage.removeItem(HISTORY_STORAGE_KEY);
    } catch {
      // Ignore
    }
  };

  // Coordinated easing curves for bidirectional transition
  // Hero dust disperses smoothly across 0.0 -> 0.85
  const disperseProgress = Math.min(scrollProgress / 0.85, 1);
  // Hero supporting text fades out smoothly across 0.0 -> 0.42
  const heroCopyOpacity = Math.max(0, 1 - scrollProgress / 0.42);
  const heroCopyLift = scrollProgress * 36;
  // Search area fades in smoothly across 0.34 -> 0.88 (and fades out in reverse)
  const searchReveal = Math.min(Math.max((scrollProgress - 0.34) / 0.54, 0), 1);
  const searchEased = searchReveal * searchReveal * (3 - 2 * searchReveal);

  const activeFilterCount = selectedStatuses.length + selectedStates.length;
  const hasActiveFilters = activeFilterCount > 0 || limit !== 20 || debug;
  const isOverLimit = query.length > MAX_NORMALIZED_LENGTH;

  return (
    <div className="app-shell">
      {/* Subtle translucent low-poly geometric background mesh */}
      <LowPolyBackground scrollProgress={scrollProgress} darkMode={darkMode} />

      {/* Full-viewport interactive dust hologram canvas (zero bounding-box clipping) */}
      <div
        className="hologram-viewport-layer"
        style={{
          visibility: scrollProgress >= 0.99 ? 'hidden' : 'visible',
        }}
        aria-hidden="true"
      >
        <DustHologramTitle disperseProgress={disperseProgress} darkMode={darkMode} />
      </div>

      {/* Fixed Top Bar: solid brand mark (top-left) + dark mode switch (top-right) */}
      <header className={`compact-header ${searchEased > 0.45 ? 'is-scrolled' : ''}`}>
        <div className="compact-header-inner">
          <button
            type="button"
            className="brand-link"
            onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
            aria-label="FILESURE home"
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              className="brand-lens-icon"
              aria-hidden="true"
            >
              <circle cx="10.5" cy="10.5" r="6.5" fill="currentColor" />
              <circle cx="10.5" cy="10.5" r="3.6" fill="var(--ivory)" />
              <circle cx="9.2" cy="9.2" r="1.1" fill="var(--orange-500)" />
              <path
                d="M15.6 15.6L20.5 20.5"
                stroke="currentColor"
                strokeWidth="3.2"
                strokeLinecap="round"
              />
            </svg>
            <span className="brand-wordmark">FILESURE</span>
          </button>

          <div className="header-right-controls">
            <div className="api-status-pill header-api-pill" data-status={backendStatus}>
              <span className="status-dot" aria-hidden="true" />
              {backendStatus === 'online' && readyInfo
                ? `${readyInfo.row_count.toLocaleString('en-IN')} indexed`
                : backendStatus === 'offline'
                  ? 'API Offline'
                  : 'Connecting…'}
            </div>

            <button
              type="button"
              className="theme-toggle-btn"
              onClick={() => setDarkMode((prev) => !prev)}
              aria-pressed={darkMode}
              aria-label={darkMode ? 'Switch to light mode' : 'Switch to dark mode'}
              title={darkMode ? 'Switch to light mode' : 'Switch to dark mode'}
            >
              {darkMode ? (
                <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path d="M12 18a6 6 0 1 0 0-12 6 6 0 0 0 0 12Z" />
                  <path
                    d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                  />
                </svg>
              ) : (
                <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path d="M21 12.79A9 9 0 1 1 11.21 3a7 7 0 0 0 9.79 9.79Z" />
                </svg>
              )}
              <span>{darkMode ? 'Light' : 'Dark'}</span>
            </button>
          </div>
        </div>
      </header>

      {/* Fixed Interactive Dust Hologram Hero Layer (seamless bidirectional dispersal) */}
      <section
        className="hero-fixed-layer"
        style={{
          pointerEvents: scrollProgress < 0.48 ? 'auto' : 'none',
          visibility: scrollProgress >= 0.99 ? 'hidden' : 'visible',
        }}
        aria-label="Hero"
      >
        {/* Subtle holographic grid / scanline atmosphere */}
        <div
          className="hero-atmosphere"
          style={{ opacity: Math.max(0, 1 - scrollProgress * 1.15) }}
          aria-hidden="true"
        />

        <div className="hero-stage-content">
          <div className="hero-left-column">
            <div
              className="hero-top-meta"
              style={{
                opacity: heroCopyOpacity,
                transform: `translateY(${-heroCopyLift * 0.5}px)`,
              }}
            >
              <span className="hero-tag">Indian Company Registry Search</span>
              <span className="hero-meta-divider" aria-hidden="true" />
              <span className="api-status-pill" data-status={backendStatus}>
                <span className="status-dot" aria-hidden="true" />
                {backendStatus === 'online' && readyInfo
                  ? `${readyInfo.row_count.toLocaleString('en-IN')} indexed`
                  : backendStatus === 'offline'
                    ? 'Backend unreachable'
                    : 'Checking API…'}
              </span>
            </div>

            <div className="hologram-title-spacer">
              <h1 className="sr-only">FILESURE-Company search</h1>
            </div>

            <p
              className="hero-subtitle"
              style={{
                opacity: heroCopyOpacity,
                transform: `translateY(${heroCopyLift * 0.35}px)`,
              }}
            >
              Search Indian companies by current name, former name, misspelled name, or 21-character CIN.
            </p>

            <div
              className="hero-actions"
              style={{
                opacity: heroCopyOpacity,
                transform: `translateY(${heroCopyLift * 0.5}px)`,
              }}
            >
              <button
                type="button"
                className="primary-cta"
                onClick={() => scrollToSearch(true)}
              >
                Start searching
                <span aria-hidden="true">↓</span>
              </button>
              <span className="scroll-hint">Move cursor across the title · Scroll to enter search</span>
            </div>
          </div>

          {/* Open right-hand column reserved for low-poly hero artwork */}
          <div className="hero-right-slot" aria-hidden="true" />
        </div>
      </section>

      {/* Scroll spacer creating the seamless transition runway */}
      <div className="hero-scroll-runway" aria-hidden="true" />

      {/* Seamless Search & Filter Workspace (fades in as dust disperses, fades out scrolling up) */}
      <main
        ref={searchSectionRef}
        id="search"
        className={`search-workspace ${selectedCompany ? 'has-map-open' : ''}`}
        style={{
          opacity: searchEased,
          transform: `translateY(${(1 - searchEased) * 32}px)`,
          pointerEvents: searchEased > 0.25 ? 'auto' : 'none',
        }}
      >
        <div className="workspace-split-shell">
          <div className="workspace-inner">
          {/* Search bar container */}
          <div className="sticky-search-bar">
            <form className="search-form" onSubmit={handleSubmit} role="search">
              <div className="search-input-wrapper">
                <input
                  ref={searchInputRef}
                  type="text"
                  className="search-input"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Enter company name, old name, or 21-character CIN (press / to focus)…"
                  aria-label="Search companies by name, old name, or CIN"
                  autoComplete="off"
                  spellCheck={false}
                />

                {query.length > 0 && (
                  <button
                    type="button"
                    className="clear-input-button"
                    onClick={() => {
                      setQuery('');
                      setResponse(null);
                      setSelectedCompany(null);
                      setError(null);
                      searchInputRef.current?.focus();
                    }}
                    aria-label="Clear search query"
                  >
                    Clear
                  </button>
                )}

                <button type="submit" className="search-submit-button" disabled={loading}>
                  {loading ? 'Searching…' : 'Search'}
                </button>
              </div>

              <div className="search-toolbar">
                <div className="toolbar-left">
                  <button
                    type="button"
                    className={`toolbar-toggle ${filtersOpen ? 'is-active' : ''}`}
                    onClick={() => setFiltersOpen((prev) => !prev)}
                    aria-expanded={filtersOpen}
                  >
                    Filters{activeFilterCount > 0 ? ` (${activeFilterCount})` : ''}
                  </button>

                  <label className="inline-toggle">
                    <input
                      type="checkbox"
                      checked={liveSearch}
                      onChange={(e) => setLiveSearch(e.target.checked)}
                    />
                    <span>Live search</span>
                  </label>
                </div>

                <div className="toolbar-right">
                  <span
                    className={`char-counter ${isOverLimit ? 'is-over' : ''}`}
                    title="Queries over 120 normalized characters are word-boundary truncated by the backend (DP5)"
                  >
                    {query.length} / {MAX_NORMALIZED_LENGTH}
                    {isOverLimit ? ' (will truncate)' : ''}
                  </span>
                </div>
              </div>
            </form>

            {/* Active filter chips */}
            {activeFilterCount > 0 && (
              <div className="active-filters-bar" aria-label="Active filters">
                {selectedStatuses.map((status) => (
                  <button
                    key={`status-${status}`}
                    type="button"
                    className="active-chip"
                    onClick={() => toggleStatus(status)}
                  >
                    Status: {status} ×
                  </button>
                ))}
                {selectedStates.map((st) => (
                  <button
                    key={`state-${st}`}
                    type="button"
                    className="active-chip"
                    onClick={() => toggleState(st)}
                  >
                    State: {st} ×
                  </button>
                ))}
                <button type="button" className="link-button" onClick={clearFilters}>
                  Reset all
                </button>
              </div>
            )}

            {/* Collapsible Filter Panel */}
            {filtersOpen && (
              <FilterPanel
                availableStatuses={availableStatuses}
                availableStates={availableStates}
                selectedStatuses={selectedStatuses}
                selectedStates={selectedStates}
                limit={limit}
                debug={debug}
                onToggleStatus={toggleStatus}
                onToggleState={toggleState}
                onLimitChange={setLimit}
                onDebugChange={setDebug}
                onClearFilters={clearFilters}
                hasActiveFilters={hasActiveFilters}
              />
            )}
          </div>

          {/* Quick examples & Recent history */}
          <div className="discovery-strip">
            <div className="chip-group">
              <span className="chip-group-label">Examples:</span>
              {EXAMPLE_QUERIES.map((ex) => (
                <button
                  key={ex.value}
                  type="button"
                  className="chip-button"
                  onClick={() => handleQuickSearch(ex.value)}
                >
                  <strong>{ex.label}:</strong> {ex.value}
                </button>
              ))}
            </div>

            {history.length > 0 && (
              <div className="chip-group history-group">
                <span className="chip-group-label">Recent:</span>
                {history.map((item) => (
                  <button
                    key={item}
                    type="button"
                    className="chip-button chip-history"
                    onClick={() => handleQuickSearch(item)}
                  >
                    {item}
                  </button>
                ))}
                <button type="button" className="link-button" onClick={clearHistory}>
                  Clear history
                </button>
              </div>
            )}
          </div>

          {/* Error Banner */}
          {error && (
            <div className="error-banner" role="alert">
              <div>
                <strong>Search failed:</strong> {error}
              </div>
              <button
                type="button"
                className="secondary-button"
                onClick={() => void executeSearch(query)}
              >
                Retry
              </button>
            </div>
          )}

          {/* Truncation Warning Banner (DP5) */}
          {response?.truncated && (
            <div className="warning-banner" role="status">
              <strong>Query truncated:</strong> Input had {response.original_length} characters;
              searched first {response.max_length} characters:{' '}
              <code>{response.executed_query}</code>
            </div>
          )}

          {/* Results Meta Summary Bar */}
          {response && (
            <div className="results-summary-bar">
              <div className="summary-primary">
                <strong>{response.meta.total_results}</strong>{' '}
                {response.meta.total_results === 1 ? 'result' : 'results'}
                {response.meta.total_suggestions > 0 && (
                  <>
                    {' '}
                    · <strong>{response.meta.total_suggestions}</strong> suggestions
                  </>
                )}
                {response.executed_query && (
                  <span className="summary-query">
                    {' '}
                    for <code>{response.executed_query}</code>
                  </span>
                )}
              </div>

              <div className="summary-meta">
                <span>Type: <code>{response.query_type}</code></span>
                <span>State: <code>{response.query_state}</code></span>
                <span>{response.meta.latency_ms.toFixed(1)} ms</span>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => setShowDiagnostics((prev) => !prev)}
                >
                  {showDiagnostics ? 'Hide diagnostics' : 'Diagnostics'}
                </button>
              </div>
            </div>
          )}

          {/* Optional Retrieval Diagnostics */}
          {response && showDiagnostics && (
            <div className="diagnostics-panel">
              <div>
                <span className="meta-key">DB Version:</span>{' '}
                <code>{response.meta.db_version}</code>
              </div>
              <div className="diagnostics-channels">
                {Object.entries(response.meta.channel_counts).map(([channel, count]) => (
                  <span key={channel} className="diag-pill">
                    <code>{channel}</code>: {count}
                    {response.meta.caps_hit[channel] ? ' (cap hit)' : ''}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* UI Guidance Banner */}
          {response?.ui_guidance && (
            <GuidanceBanner
              guidance={response.ui_guidance}
              onSelectExample={handleQuickSearch}
            />
          )}

          {/* Primary Results */}
          {loading && !response && (
            <div className="state-placeholder">Searching company registry…</div>
          )}

          {response && response.results.length > 0 && (
            <section className="results-section" aria-label="Search results">
              <div className="editorial-section-head">
                <h2 className="section-heading">Results</h2>
                <span className="section-column-hint">Status</span>
                <span className="section-column-hint">Confidence</span>
              </div>
              <div className="results-list editorial-list">
                {response.results.map((item) => (
                  <ResultCard
                    key={`${item.company_number}-${item.matched_field}`}
                    item={item}
                    isSelected={selectedCompany?.company_number === item.company_number}
                    onSelect={(clicked) =>
                      setSelectedCompany((prev) =>
                        prev?.company_number === clicked.company_number ? null : clicked
                      )
                    }
                    onQuickSearch={handleQuickSearch}
                  />
                ))}
              </div>
            </section>
          )}

          {/* Suggestions ("Did you mean...") */}
          {response && response.suggestions.length > 0 && (
            <section className="results-section suggestions-section" aria-label="Suggestions">
              <div className="editorial-section-head">
                <h2 className="section-heading">Did you mean…</h2>
                <span className="section-column-hint">Status</span>
                <span className="section-column-hint">Confidence</span>
              </div>
              <div className="results-list editorial-list">
                {response.suggestions.map((item) => (
                  <ResultCard
                    key={`sug-${item.company_number}-${item.matched_field}`}
                    item={item}
                    isSuggestion
                    isSelected={selectedCompany?.company_number === item.company_number}
                    onSelect={(clicked) =>
                      setSelectedCompany((prev) =>
                        prev?.company_number === clicked.company_number ? null : clicked
                      )
                    }
                    onQuickSearch={handleQuickSearch}
                  />
                ))}
              </div>
            </section>
          )}

          {/* Initial Empty Workspace Prompt */}
          {!response && !loading && !error && (
            <div className="state-placeholder">
              Enter a company name, former name, or CIN above — or click one of the example queries
              to explore the registry.
            </div>
          )}
          </div>

          {/* Desktop-only slide-in Low-Poly India Map Panel */}
          <div className="map-column" aria-hidden={!selectedCompany}>
            {selectedCompany && (
              <IndiaLowPolyMap
                company={selectedCompany}
                darkMode={darkMode}
                onClose={() => setSelectedCompany(null)}
                onSearchByCin={handleQuickSearch}
              />
            )}
          </div>
        </div>
      </main>

      <footer
        className="app-footer"
        style={{ opacity: searchEased > 0.15 ? 1 : 0 }}
      >
        <div className="footer-inner">
          <span className="footer-brand">FILESURE · Company Search</span>
          <div className="footer-links">
            <a
              href="https://www.linkedin.com/in/kaushik-ponnaboina/"
              target="_blank"
              rel="noreferrer"
              className="footer-link"
            >
              LinkedIn: linkedin.com/in/kaushik-ponnaboina
            </a>
            <span className="meta-sep" aria-hidden="true">·</span>
            <a href="mailto:ponnaboinakaushik@gmail.com" className="footer-link">
              Mail: ponnaboinakaushik@gmail.com
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
