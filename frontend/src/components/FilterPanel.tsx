import { useMemo, useState } from 'react';

interface FilterPanelProps {
  availableStatuses: string[];
  availableStates: string[];
  selectedStatuses: string[];
  selectedStates: string[];
  limit: number;
  debug: boolean;
  onToggleStatus: (status: string) => void;
  onToggleState: (state: string) => void;
  onLimitChange: (limit: number) => void;
  onDebugChange: (debug: boolean) => void;
  onClearFilters: () => void;
  hasActiveFilters: boolean;
}

export function FilterPanel({
  availableStatuses,
  availableStates,
  selectedStatuses,
  selectedStates,
  limit,
  debug,
  onToggleStatus,
  onToggleState,
  onLimitChange,
  onDebugChange,
  onClearFilters,
  hasActiveFilters,
}: FilterPanelProps) {
  const [stateSearch, setStateSearch] = useState('');

  const filteredStates = useMemo(() => {
    const term = stateSearch.trim().toLowerCase();
    if (!term) return availableStates;
    return availableStates.filter((s) => s.toLowerCase().includes(term));
  }, [availableStates, stateSearch]);

  return (
    <div className="filter-panel" aria-label="Search filters">
      <div className="filter-panel-header">
        <span className="filter-heading">Filter Options</span>
        {hasActiveFilters && (
          <button type="button" className="link-button" onClick={onClearFilters}>
            Clear all filters
          </button>
        )}
      </div>

      <div className="filter-grid">
        {/* Status multi-select */}
        <fieldset className="filter-group">
          <legend className="filter-label">
            Company Status
            {selectedStatuses.length > 0 && (
              <span className="filter-count">{selectedStatuses.length}</span>
            )}
          </legend>
          <div className="checkbox-list">
            {availableStatuses.map((status) => {
              const checked = selectedStatuses.includes(status);
              return (
                <label key={status} className={`checkbox-item ${checked ? 'is-checked' : ''}`}>
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => onToggleStatus(status)}
                  />
                  <span>{status}</span>
                </label>
              );
            })}
            {availableStatuses.length === 0 && (
              <span className="muted-note">Loading statuses…</span>
            )}
          </div>
        </fieldset>

        {/* State searchable multi-select */}
        <fieldset className="filter-group filter-group-state">
          <legend className="filter-label">
            State / Jurisdiction
            {selectedStates.length > 0 && (
              <span className="filter-count">{selectedStates.length}</span>
            )}
          </legend>
          <input
            type="text"
            className="state-search-input"
            placeholder="Filter states (e.g. Maharashtra)…"
            value={stateSearch}
            onChange={(e) => setStateSearch(e.target.value)}
            aria-label="Filter states list"
          />
          <div className="state-checkbox-list">
            {filteredStates.map((st) => {
              const checked = selectedStates.includes(st);
              return (
                <label key={st} className={`checkbox-item ${checked ? 'is-checked' : ''}`}>
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => onToggleState(st)}
                  />
                  <span>{st}</span>
                </label>
              );
            })}
            {availableStates.length > 0 && filteredStates.length === 0 && (
              <span className="muted-note">No matching states</span>
            )}
            {availableStates.length === 0 && (
              <span className="muted-note">Loading states…</span>
            )}
          </div>
        </fieldset>

        {/* Options: Limit + Debug */}
        <fieldset className="filter-group filter-group-options">
          <legend className="filter-label">Result Settings</legend>
          <div className="option-row">
            <label htmlFor="limit-select" className="option-label">
              Max results
            </label>
            <select
              id="limit-select"
              className="select-input"
              value={limit}
              onChange={(e) => onLimitChange(Number(e.target.value))}
            >
              <option value={10}>10</option>
              <option value={20}>20</option>
              <option value={50}>50</option>
            </select>
          </div>
          <label className="checkbox-item debug-toggle">
            <input
              type="checkbox"
              checked={debug}
              onChange={(e) => onDebugChange(e.target.checked)}
            />
            <span>Show score breakdown (debug)</span>
          </label>
        </fieldset>
      </div>
    </div>
  );
}
