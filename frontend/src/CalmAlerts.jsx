import { useEffect, useRef, useState } from "react";
import {
  ALERT_TYPE_OPTIONS,
  CALM_ALERTS_HELP,
  CALM_ALERTS_TITLE,
  CLOSE_LABEL,
  PREFERENCES_LOADING_NOTE,
  PREFERENCES_UNAVAILABLE_NOTE,
  QUIET_END_LABEL,
  QUIET_END_PRESETS,
  QUIET_HOURS_TITLE,
  QUIET_START_LABEL,
  QUIET_START_PRESETS,
  TRY_AGAIN_LABEL,
  calmCapNote,
  normalizePreferences,
  pushDeliveryNote,
  quietHourChoices,
  quietHoursSummary,
  timezoneLine,
} from "./alertsView";
import {
  getNotificationPreferences,
  putNotificationPreferences,
  registerPushToken,
} from "./api";

export default function CalmAlerts({ open, userId, onClose }) {
  const [prefs, setPrefs] = useState(() => normalizePreferences(null));
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [status, setStatus] = useState("");
  const [reload, setReload] = useState(0);
  const saveSeq = useRef(0);

  useEffect(() => {
    if (!open) return undefined;
    function onKey(event) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = previous;
    };
  }, [open, onClose]);

  useEffect(() => {
    if (!open || !userId) return undefined;
    let cancelled = false;
    setLoading(true);
    setUnavailable(false);
    setStatus("");
    registerPushToken(userId, "").catch(() => {});
    getNotificationPreferences(userId)
      .then((data) => {
        if (cancelled) return;
        setPrefs(normalizePreferences(data));
        setUnavailable(false);
        setStatus("");
      })
      .catch(() => {
        if (cancelled) return;
        setPrefs(normalizePreferences(null));
        setUnavailable(true);
        setStatus(PREFERENCES_UNAVAILABLE_NOTE);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, userId, reload]);

  async function update(patch) {
    if (!userId || loading || saving || unavailable) return;
    const previous = prefs;
    const seq = saveSeq.current + 1;
    saveSeq.current = seq;
    setPrefs(normalizePreferences({ ...previous, ...patch }));
    setSaving(true);
    setStatus("");
    try {
      const saved = await putNotificationPreferences(userId, patch);
      if (saveSeq.current !== seq) return;
      setPrefs(normalizePreferences({ ...previous, ...saved }));
      setUnavailable(false);
    } catch (err) {
      if (saveSeq.current !== seq) return;
      setPrefs(previous);
      setStatus(PREFERENCES_UNAVAILABLE_NOTE);
      if (!err || err.network || err.status === 404) setUnavailable(true);
    } finally {
      if (saveSeq.current === seq) setSaving(false);
    }
  }

  if (!open) return null;

  const locked = loading || saving || unavailable || !userId;
  const typesDimmed = locked || prefs.enabled !== true;
  const note = loading ? PREFERENCES_LOADING_NOTE : status;
  const startChoices = quietHourChoices(QUIET_START_PRESETS, prefs.quiet_hours_start);
  const endChoices = quietHourChoices(QUIET_END_PRESETS, prefs.quiet_hours_end);

  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div
        className="sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="calm-alerts-title"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="sheet-head">
          <h2 id="calm-alerts-title" className="sheet-title">{CALM_ALERTS_TITLE}</h2>
          <button type="button" className="sheet-close" onClick={onClose}>{CLOSE_LABEL}</button>
        </div>

        {note ? <p className="status-note" role="status">{note}</p> : null}

        <button
          type="button"
          className={prefs.enabled ? "pref-row on" : "pref-row"}
          role="switch"
          aria-checked={prefs.enabled === true}
          disabled={locked}
          onClick={() => update({ enabled: prefs.enabled !== true })}
        >
          <span>
            <span className="pref-label">{CALM_ALERTS_TITLE}</span>
            <span className="pref-help">{CALM_ALERTS_HELP}</span>
          </span>
          <span className="knob-track" aria-hidden="true"><span className="knob" /></span>
        </button>

        {ALERT_TYPE_OPTIONS.map((option) => {
          const on = prefs[option.key] === true;
          return (
            <button
              key={option.key}
              type="button"
              className={on ? "pref-row on" : "pref-row"}
              role="switch"
              aria-checked={on}
              disabled={typesDimmed}
              onClick={() => update({ [option.key]: !on })}
            >
              <span className="pref-label">{option.label}</span>
              <span className="knob-track" aria-hidden="true"><span className="knob" /></span>
            </button>
          );
        })}

        <div className="quiet-block">
          <h3 className="quiet-title">{QUIET_HOURS_TITLE}</h3>
          <p className="quiet-help">{quietHoursSummary(prefs.quiet_hours_start, prefs.quiet_hours_end)}</p>
          <p className="quiet-label">{QUIET_START_LABEL}</p>
          <div className="pill-row">
            {startChoices.map((choice) => (
              <button
                key={choice.value}
                type="button"
                className={choice.value === prefs.quiet_hours_start ? "pill on" : "pill"}
                aria-pressed={choice.value === prefs.quiet_hours_start}
                disabled={locked}
                onClick={() => {
                  if (choice.value !== prefs.quiet_hours_start) update({ quiet_hours_start: choice.value });
                }}
              >
                {choice.label}
              </button>
            ))}
          </div>
          <p className="quiet-label">{QUIET_END_LABEL}</p>
          <div className="pill-row">
            {endChoices.map((choice) => (
              <button
                key={choice.value}
                type="button"
                className={choice.value === prefs.quiet_hours_end ? "pill on" : "pill"}
                aria-pressed={choice.value === prefs.quiet_hours_end}
                disabled={locked}
                onClick={() => {
                  if (choice.value !== prefs.quiet_hours_end) update({ quiet_hours_end: choice.value });
                }}
              >
                {choice.label}
              </button>
            ))}
          </div>
          <p className="quiet-help">{timezoneLine(prefs.timezone)}</p>
        </div>

        <p className="calm-note">{calmCapNote(prefs.max_per_day)}</p>
        <p className="calm-note">{pushDeliveryNote(prefs.has_push_token)}</p>

        {unavailable ? (
          <button
            type="button"
            className="primary sheet-retry"
            onClick={() => setReload((value) => value + 1)}
            disabled={saving}
          >
            {TRY_AGAIN_LABEL}
          </button>
        ) : null}
      </div>
    </div>
  );
}
