import { useState } from "react";
import {
  filterPillGroups,
  groupsOf,
  isGroupFullySelected,
  toggleGroupPills,
  togglePill,
} from "./interestPills";

export default function InterestPillPicker({ groups, selected, onChange }) {
  const [query, setQuery] = useState("");
  const list = groupsOf(groups);
  const visible = filterPillGroups(list, query);
  const chosen = Array.isArray(selected) ? selected : [];
  const total = list.reduce((sum, group) => sum + (Array.isArray(group.pills) ? group.pills.length : 0), 0);

  return (
    <div className="pill-picker">
      <div className="pill-picker-head">
        <span className="pill-count" aria-live="polite">{chosen.length} selected</span>
      </div>
      <div className="pill-search">
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={`Search ${total} interests...`}
          aria-label={`Search ${total} interests`}
        />
        {query ? (
          <button type="button" className="pill-search-clear" aria-label="Clear search" onClick={() => setQuery("")}>
            Clear
          </button>
        ) : null}
      </div>
      <div className="pill-groups">
        {visible.map((group) => {
          const pills = Array.isArray(group.pills) ? group.pills : [];
          const selectedInGroup = pills.filter((pill) => chosen.includes(pill.slug)).length;
          const full = isGroupFullySelected(chosen, group);
          return (
            <section key={group.slug} className="pill-group" aria-label={group.label}>
              <div className="pill-group-head">
                <h3>
                  {group.emoji ? <span className="pill-group-emoji" aria-hidden="true">{group.emoji}</span> : null}
                  <span>{group.label}</span>
                  <span className="pill-group-count">{selectedInGroup}/{pills.length}</span>
                </h3>
                <button
                  type="button"
                  className="texty"
                  aria-label={full ? `Clear ${group.label}` : `Select all ${group.label}`}
                  onClick={() => onChange(toggleGroupPills(chosen, group))}
                >
                  {full ? "Clear" : "Select all"}
                </button>
              </div>
              <div className="pill-wrap">
                {pills.map((pill) => {
                  const on = chosen.includes(pill.slug);
                  const count = Number(pill.stock_count);
                  return (
                    <button
                      key={pill.slug}
                      type="button"
                      className={on ? "pill-chip on" : "pill-chip"}
                      aria-pressed={on}
                      onClick={() => onChange(togglePill(chosen, pill.slug))}
                    >
                      {pill.emoji ? <span aria-hidden="true">{pill.emoji}</span> : null}
                      <span>{pill.label}</span>
                      {count > 0 ? <span className="pill-stock">{count}</span> : null}
                    </button>
                  );
                })}
              </div>
            </section>
          );
        })}
        {visible.length === 0 ? <p className="pill-empty">No interests match that search.</p> : null}
      </div>
    </div>
  );
}
