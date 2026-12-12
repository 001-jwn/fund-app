import { useEffect, useRef, useState } from "react";
import {
  alertsFrom,
  claimHelperFlags,
  companyLabel,
  digestSectionFrom,
  unseenCountFrom,
  updatesFrom,
  updatesNavLabel,
} from "./alertView";
import { ALERTS_ENTRY_LABEL } from "./alertsView";
import CalmAlerts from "./CalmAlerts";
import { BrokerOpenLink, BrokerPicker } from "./BrokerControls";
import { BROKER_STORAGE_KEY, normalizeBrokerId } from "./brokers";
import CollectionsSection from "./Collections";
import DiscoverScreen from "./Discover";
import { collectionsAfterFailure, safeNewsUrl } from "./collectionsView";
import UpdatesFeed from "./UpdatesFeed";
import {
  dislikeCompany,
  getCards,
  getCollections,
  getHealth,
  getMatches,
  getUpdates,
  likeCompany,
  markAlertsSeen,
  onboard,
  unlikeCompany,
} from "./api";
import {
  LIVE_DATA_BANNER,
  becauseLikedText,
  companyLogoSrc,
  nextQueueAfterLike,
  priceLine,
  showLiveDataBanner,
} from "./cardText";
import {
  CANONICAL_INTERESTS,
  INTERESTS_STORAGE_KEY,
  THEME_STORAGE_KEY,
  categoryGradient,
  categoryKicker,
  filledText,
  mixHex,
  monogramLetter,
  parseStoredInterests,
  priceChangeColor,
  primaryCategory,
  resolveAppearance,
  sinceLikedColors,
  sinceLikedModel,
  sparklinePolyline,
  sparklineSeries,
  sparklineStroke,
  storedThemeMode,
} from "./theme";

const USER_KEY = "fund_user_id";
const SESSION_MISSING = "We couldn't find your saved picks. Please choose your interests again.";
const LOAD_ERROR = {
  swipe: "Couldn't load companies. Try again.",
  matches: "Couldn't load your matches. Try again.",
  updates: "Couldn't load your updates. Try again.",
};

const THEME_OPTIONS = [
  { id: "auto", label: "Auto" },
  { id: "day", label: "Day" },
  { id: "night", label: "Night" },
];

function readStored(key) {
  try {
    return localStorage.getItem(key);
  } catch (_err) {
    return null;
  }
}

function writeStored(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch (_err) {
    // The choice still applies for this visit.
  }
}

function currentSystemScheme() {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return null;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function loadErrorMessage(screenName, err) {
  if (err && (err.network || err.specific) && err.message) return err.message;
  return LOAD_ERROR[screenName] || LOAD_ERROR.updates;
}

function liveQuoteMode(health) {
  if (!health || typeof health !== "object") return "off";
  for (const [key, value] of Object.entries(health)) {
    if (key === "status") continue;
    if (value === "on" || value === "off") return value;
  }
  return "off";
}

function NewsBlock({ card }) {
  if (card.news_status === "none") {
    return <p className="row">{card.news_message || "No recent news about this company yet."}</p>;
  }
  if (!card.news_available || !card.latest_news_headline) {
    return <p className="row"><b>Latest news:</b> not available</p>;
  }
  const url = safeNewsUrl(card.latest_news_url || card.news_url);
  return (
    <div className="row">
      <p>
        <b>Latest news:</b>{" "}
        {url ? (
          <a href={url} target="_blank" rel="noopener noreferrer">{card.latest_news_headline}</a>
        ) : (
          card.latest_news_headline
        )}
      </p>
      {card.latest_news_summary ? <p>{card.latest_news_summary}</p> : null}
      {card.news_date_label ? <p>{card.news_date_label}</p> : null}
    </div>
  );
}

function WhyFooter({ card }) {
  const because = becauseLikedText(card);
  return (
    <div className="why-footer">
      <div className="why-label">Why you're seeing this</div>
      {card.why_line ? <p className="why-line">{card.why_line}</p> : null}
      {because ? <p className="because">{because}</p> : null}
    </div>
  );
}

function InfoBox({ kind, kicker, body }) {
  return (
    <div className={`info info-${kind}`}>
      <div className="info-kicker">{kicker}</div>
      <p className="info-text">{body}</p>
    </div>
  );
}

function MiniSparkline({ card, appearance }) {
  const series = sparklineSeries(card && card.sparkline_points);
  if (!series) return null;
  const stroke = sparklineStroke(appearance, series.direction);
  const points = sparklinePolyline(series, 88, 36);
  return (
    <div className="spark">
      <div className="spark-label">1M TREND</div>
      <svg className="spark-svg" width="88" height="36" viewBox="0 0 88 36" aria-hidden="true">
        <polyline
          points={points}
          fill="none"
          stroke={stroke}
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </div>
  );
}

const LOGO_BADGE = {
  backgroundColor: "#FFFFFF",
  borderRadius: 11,
  width: 36,
  height: 36,
  padding: 4,
  overflow: "hidden",
  alignItems: "center",
  justifyContent: "center",
  display: "flex",
  flexShrink: 0,
};

function logoAlt(card) {
  const name = companyLabel(card);
  return name ? `${name} logo` : "";
}

function CompanyMark({ card }) {
  const [failed, setFailed] = useState(null);
  const src = companyLogoSrc(card, failed);
  if (!src) {
    return <div className="monogram" aria-hidden="true">{monogramLetter(card)}</div>;
  }
  const ticker = card && typeof card.ticker === "string" ? card.ticker : "";
  return (
    <div className="logo-badge" style={LOGO_BADGE}>
      <img
        src={src}
        alt={logoAlt(card)}
        onError={() => setFailed({ ticker, url: src })}
        style={{ width: "100%", height: "100%", objectFit: "contain" }}
      />
    </div>
  );
}

function SinceLiked({ card, appearance }) {
  const model = sinceLikedModel(card);
  if (!model) return null;
  const colors = sinceLikedColors(appearance, model.tone);
  return (
    <p className="since" style={{ background: colors.bg, color: colors.text }}>{model.text}</p>
  );
}

export function CompanyCard({ card, showNews, children, appearance = "day", userInterests = [] }) {
  const price = priceLine(card);
  const category = primaryCategory(card, userInterests);
  const gradient = categoryGradient(category, appearance);
  const money = filledText(card.how_they_make_money);
  const bull = filledText(card.bull_case);
  const bear = filledText(card.bear_case);
  const description = filledText(card.short_description);
  return (
    <article className="deck-card">
      <div
        className="hero"
        style={{ background: `linear-gradient(145deg, ${gradient.from} 0%, ${gradient.to} 100%)` }}
      >
        <div className="hero-top">
          <CompanyMark card={card} />
          <div className="kicker">{categoryKicker(card, userInterests)}</div>
          {price ? (
            <div className="price-pill" style={{ color: priceChangeColor(appearance, card.price_change_percent) }}>
              {price}
            </div>
          ) : null}
        </div>
        <div className="hero-main">
          <div className="hero-copy">
            <h3 className="hero-name">{companyLabel(card)}</h3>
            {description ? <p className="hero-desc">{description}</p> : null}
          </div>
          <MiniSparkline card={card} appearance={appearance} />
        </div>
      </div>
      <div className="card-body">
        <SinceLiked card={card} appearance={appearance} />
        {money ? <InfoBox kind="money" kicker="How they make money" body={money} /> : null}
        {bull || bear ? (
          <div className={bull && bear ? "split" : undefined}>
            {bull ? <InfoBox kind="good" kicker="Good sign" body={bull} /> : null}
            {bear ? <InfoBox kind="watch" kicker="Watch out" body={bear} /> : null}
          </div>
        ) : null}
        {showNews ? <NewsBlock card={card} /> : null}
        {showNews ? (
          <p className="row">{card.quarterly_summary || "Latest quarter: not available"}</p>
        ) : null}
        {showNews ? (
          <p className="row">{card.quarter_label || "Last quarter: not available"}</p>
        ) : null}
        <WhyFooter card={card} />
        {children}
      </div>
    </article>
  );
}

function ThemeSwitcher({ mode, onChange }) {
  return (
    <div className="switcher" role="group" aria-label="Appearance">
      {THEME_OPTIONS.map((option) => (
        <button
          key={option.id}
          type="button"
          className={mode === option.id ? "active" : ""}
          aria-pressed={mode === option.id}
          onClick={() => onChange(option.id)}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export default function App() {
  const [screen, setScreen] = useState(() =>
    readStored(USER_KEY) ? "swipe" : "onboarding"
  );
  const [userId, setUserId] = useState(() => readStored(USER_KEY) || "");
  const [themeMode, setThemeMode] = useState(() => storedThemeMode(readStored(THEME_STORAGE_KEY)));
  const [systemScheme, setSystemScheme] = useState(currentSystemScheme);
  const [userInterests, setUserInterests] = useState(() => parseStoredInterests(readStored(INTERESTS_STORAGE_KEY)));
  const [brokerId, setBrokerId] = useState(() => normalizeBrokerId(readStored(BROKER_STORAGE_KEY)));
  const [picked, setPicked] = useState([]);
  const [queue, setQueue] = useState([]);
  const [matches, setMatches] = useState([]);
  const [updates, setUpdates] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [digest, setDigest] = useState(null);
  const [filings, setFilings] = useState(null);
  const [unseenCount, setUnseenCount] = useState(0);
  const [hasLikes, setHasLikes] = useState(null);
  const [helpers, setHelpers] = useState({ price: false, earnings: false });
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [loadErrorScreen, setLoadErrorScreen] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [collections, setCollections] = useState(null);
  const [collectionsLoading, setCollectionsLoading] = useState(false);
  const [collectionsError, setCollectionsError] = useState(false);
  const [collectionsReloadKey, setCollectionsReloadKey] = useState(0);
  const updatesFetchId = useRef(0);
  const userIdRef = useRef(userId);
  userIdRef.current = userId;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [liveQuotes, setLiveQuotes] = useState("off");
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [unliking, setUnliking] = useState("");
  const appearance = resolveAppearance(themeMode, systemScheme);

  function chooseTheme(mode) {
    const next = storedThemeMode(mode);
    setThemeMode(next);
    writeStored(THEME_STORAGE_KEY, next);
  }

  function chooseBroker(id) {
    const next = normalizeBrokerId(id);
    setBrokerId(next);
    writeStored(BROKER_STORAGE_KEY, next);
  }

  function retryLoad() {
    setLoadError("");
    setLoadErrorScreen("");
    setError("");
    setReloadKey((value) => value + 1);
  }

  function retryCollections() {
    setCollectionsError(false);
    setCollectionsReloadKey((value) => value + 1);
  }

  function failLoad(which, err) {
    setLoadError(loadErrorMessage(which, err));
    setLoadErrorScreen(which);
  }

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return undefined;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => setSystemScheme(media.matches ? "dark" : "light");
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, []);

  useEffect(() => {
    if (typeof document === "undefined") return undefined;
    document.documentElement.dataset.theme = appearance;
    document.documentElement.style.colorScheme = appearance === "night" ? "dark" : "light";
    return undefined;
  }, [appearance]);

  useEffect(() => {
    let cancelled = false;
    getHealth()
      .then((health) => {
        if (!cancelled) setLiveQuotes(liveQuoteMode(health));
      })
      .catch(() => {
        if (!cancelled) setLiveQuotes("off");
      });
    return () => {
      cancelled = true;
    };
  }, [screen]);

  useEffect(() => {
    if (screen !== "swipe" || !userId) return undefined;
    let cancelled = false;
    setLoading(true);
    setLoadError("");
    setLoadErrorScreen("");
    setError("");
    getCards(userId, 10)
      .then((data) => {
        if (!cancelled) setQueue(data.cards || []);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err.status === 404) {
          forgetUser(SESSION_MISSING);
        } else {
          failLoad("swipe", err);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [screen, userId, reloadKey]);

  useEffect(() => {
    if (screen !== "swipe" || !userId) return undefined;
    let cancelled = false;
    setCollectionsLoading(true);
    setCollectionsError(false);
    getCollections(userId)
      .then((data) => {
        if (!cancelled) setCollections(data);
      })
      .catch((err) => {
        if (cancelled) return;
        const next = collectionsAfterFailure(err);
        if (next.data) setCollections(next.data);
        setCollectionsError(next.error);
      })
      .finally(() => {
        if (!cancelled) setCollectionsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [screen, userId, reloadKey, collectionsReloadKey]);

  useEffect(() => {
    if (screen !== "matches" || !userId) return undefined;
    let cancelled = false;
    setLoading(true);
    setLoadError("");
    setLoadErrorScreen("");
    setError("");
    getMatches(userId)
      .then((data) => {
        if (!cancelled) setMatches(data.matches || []);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err.status === 404) {
          forgetUser(SESSION_MISSING);
        } else {
          failLoad("matches", err);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [screen, userId, reloadKey]);

  useEffect(() => {
    if (!userId) return undefined;
    const fetchId = ++updatesFetchId.current;
    let cancelled = false;
    getUpdates(userId)
      .then((data) => {
        if (cancelled || fetchId !== updatesFetchId.current || userIdRef.current !== userId) return;
        setUnseenCount(unseenCountFrom(data));
      })
      .catch((err) => {
        if (cancelled || fetchId !== updatesFetchId.current || userIdRef.current !== userId) return;
        if (err.status === 404) {
          forgetUser(SESSION_MISSING);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [userId]);

  useEffect(() => {
    if (screen !== "updates" || !userId) return undefined;
    const fetchId = ++updatesFetchId.current;
    let cancelled = false;
    const latest = () => fetchId === updatesFetchId.current && userIdRef.current === userId;
    setLoading(true);
    setLoadError("");
    setLoadErrorScreen("");
    setError("");
    (async () => {
      try {
        const data = await getUpdates(userId);
        if (!latest()) return;
        const nextUpdates = updatesFrom(data);
        const nextAlerts = alertsFrom(data);
        const unseen = unseenCountFrom(data);
        let likes = nextUpdates.length > 0 || nextAlerts.length > 0 ? true : null;
        if (likes === null && digestSectionFrom(data, true)) likes = true;
        if (likes === null) {
          try {
            const matchData = await getMatches(userId);
            if (!latest()) return;
            likes = Array.isArray(matchData.matches) && matchData.matches.length > 0;
          } catch (err) {
            if (!latest()) return;
            if (err.status === 404) {
              forgetUser(SESSION_MISSING);
              return;
            }
            failLoad("updates", err);
            return;
          }
        }
        let nextHelpers = { price: false, earnings: false };
        if (!cancelled) {
          nextHelpers = await claimHelperFlags(userId, nextAlerts, localStorage);
        }
        if (!latest()) return;
        setUpdates(nextUpdates);
        setAlerts(nextAlerts);
        setDigest(digestSectionFrom(data, likes));
        setFilings(data ? data.filings : null);
        setHasLikes(likes);
        setHelpers(nextHelpers);
        setUnseenCount(unseen);
        if (unseen > 0 && !cancelled) {
          try {
            const seen = await markAlertsSeen(userId);
            if (!latest()) return;
            setUnseenCount(unseenCountFrom(seen));
          } catch (err) {
            if (!latest()) return;
            if (err.status === 404) {
              forgetUser(SESSION_MISSING);
              return;
            }
            setError(err.message || "Couldn't update your alerts. Try again.");
          }
        }
      } catch (err) {
        if (!latest()) return;
        if (err.status === 404) {
          forgetUser(SESSION_MISSING);
        } else {
          failLoad("updates", err);
        }
      } finally {
        if (!cancelled && latest()) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [screen, userId, reloadKey]);

  const current = queue[0];

  useEffect(() => {
    if (screen !== "swipe" || !userId || liveQuotes !== "on" || !current) return undefined;
    const newsSettled = current.news_available || current.news_status === "none";
    if (current.price_available && newsSettled && current.logo_url) return undefined;
    const ticker = current.ticker;
    const timer = setInterval(() => {
      getCards(userId, 10)
        .then((data) => {
          const fresh = (data.cards || []).find((card) => card.ticker === ticker);
          if (!fresh) return;
          setQueue((prev) => prev.map((card) => (card.ticker === ticker ? fresh : card)));
        })
        .catch(() => {});
    }, 8000);
    return () => clearInterval(timer);
  }, [screen, userId, liveQuotes, current]);

  function forgetUser(message) {
    localStorage.removeItem(USER_KEY);
    localStorage.removeItem(INTERESTS_STORAGE_KEY);
    setUserId("");
    setUserInterests([]);
    setQueue([]);
    setMatches([]);
    setUpdates([]);
    setAlerts([]);
    setDigest(null);
    setFilings(null);
    setUnseenCount(0);
    setHasLikes(null);
    setHelpers({ price: false, earnings: false });
    setLoading(false);
    setLoadError("");
    setLoadErrorScreen("");
    setCollections(null);
    setCollectionsLoading(false);
    setCollectionsError(false);
    setPicked([]);
    setConfirmReset(false);
    setAlertsOpen(false);
    setScreen("onboarding");
    setError(message || "");
  }

  async function unlikeMatch(ticker) {
    if (!ticker || unliking) return;
    setUnliking(ticker);
    setError("");
    try {
      await unlikeCompany(userId, ticker);
      setMatches((prev) => prev.filter((match) => match.ticker !== ticker));
    } catch (err) {
      setError(err.message || "Couldn't remove that company. Try again.");
    } finally {
      setUnliking("");
    }
  }

  function toggleInterest(id) {
    setPicked((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]));
  }

  async function start() {
    if (picked.length === 0) {
      setError("Pick at least one interest.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await onboard(picked);
      localStorage.setItem(USER_KEY, result.user_id);
      writeStored(INTERESTS_STORAGE_KEY, JSON.stringify(picked));
      setAlerts([]);
      setDigest(null);
      setFilings(null);
      setUnseenCount(0);
      setHasLikes(null);
      setHelpers({ price: false, earnings: false });
      setUserId(result.user_id);
      setUserInterests(picked);
      setQueue([]);
      setScreen("swipe");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function swipe(action) {
    if (!current || busy) return false;
    const queueNow = queue;
    const ticker = current.ticker;
    setBusy(true);
    setError("");
    try {
      if (action === "like") {
        await likeCompany(userId, ticker);
        try {
          const data = await getCards(userId, 10);
          setQueue(nextQueueAfterLike(queueNow, ticker, data.cards));
        } catch (err) {
          setQueue(queueNow.filter((card) => card.ticker !== ticker));
          throw err;
        }
      } else {
        await dislikeCompany(userId, ticker);
        setCollectionsReloadKey((value) => value + 1);
        const rest = queueNow.slice(1);
        if (rest.length < 3) {
          const data = await getCards(userId, 10);
          const seen = new Set(rest.map((card) => card.ticker));
          const extra = (data.cards || []).filter((card) => !seen.has(card.ticker));
          setQueue(rest.concat(extra));
        } else {
          setQueue(rest);
        }
      }
      if (typeof window !== "undefined") {
        window.scrollTo?.({ top: 0, behavior: "smooth" });
      }
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  const showBanner = showLiveDataBanner({ screen, card: current, matches });
  const screenLoadError = loadErrorScreen === screen ? loadError : "";

  async function onDiscoverLiked(card) {
    const ticker = card && card.ticker;
    if (ticker) {
      setMatches((prev) => (
        prev.some((match) => match.ticker === ticker) ? prev : [{ ...card }, ...prev]
      ));
      setQueue((prev) => prev.filter((item) => item.ticker !== ticker));
    }
    try {
      const data = await getMatches(userId);
      setMatches(data.matches || []);
    } catch (err) {
      if (err && err.status === 404) forgetUser(SESSION_MISSING);
    }
  }

  return (
    <main>
      <header className="topbar">
        <div>
          <h1 className="brand">fun(d)</h1>
          <p className="tagline">better information, simply</p>
        </div>
        <div className="top-actions">
          {userId ? (
            <button type="button" className="alerts-entry" onClick={() => setAlertsOpen(true)}>
              {ALERTS_ENTRY_LABEL}
            </button>
          ) : null}
          <ThemeSwitcher mode={themeMode} onChange={chooseTheme} />
        </div>
      </header>

      {userId ? (
        <nav className="tabbar">
          <button
            type="button"
            className={screen === "swipe" ? "active" : ""}
            onClick={() => setScreen("swipe")}
          >
            Swipe
          </button>
          <button
            type="button"
            className={screen === "discover" ? "active" : ""}
            onClick={() => setScreen("discover")}
          >
            Discover
          </button>
          <button
            type="button"
            className={screen === "matches" ? "active" : ""}
            onClick={() => setScreen("matches")}
          >
            Matches
          </button>
          <button
            type="button"
            className={screen === "updates" ? "active" : ""}
            onClick={() => setScreen("updates")}
          >
            {updatesNavLabel(unseenCount)}
          </button>
        </nav>
      ) : null}

      {confirmReset ? (
        <div className="confirm">
          <p>Start over? This clears your interests and likes.</p>
          <div className="actions">
            <button type="button" className="primary" onClick={() => forgetUser("")}>Start over</button>
            <button type="button" onClick={() => setConfirmReset(false)}>Cancel</button>
          </div>
        </div>
      ) : null}

      {showBanner ? <p className="banner">{LIVE_DATA_BANNER}</p> : null}

      {error ? <p className="error">{error}</p> : null}

      {screen === "onboarding" ? (
        <section>
          <h2>What are you into?</h2>
          <p className="subtitle">Pick one or more. You can change this later by starting over.</p>
          <div className="interest-grid">
            {CANONICAL_INTERESTS.map((interest) => {
              const selected = picked.includes(interest.id);
              const accent = categoryGradient(interest.id, appearance).accent;
              const chip = selected
                ? {
                    borderColor: accent,
                    background: mixHex(
                      appearance === "night" ? "#111318" : "#FFFFFF",
                      accent,
                      appearance === "night" ? 0.34 : 0.16,
                    ),
                  }
                : undefined;
              return (
                <label key={interest.id} className="interest" style={chip}>
                  <input
                    type="checkbox"
                    checked={selected}
                    onChange={() => toggleInterest(interest.id)}
                  />
                  <span>{interest.label}</span>
                </label>
              );
            })}
          </div>
          <button type="button" className="primary" onClick={start} disabled={busy}>
            Start
          </button>
        </section>
      ) : null}

      {screen === "swipe" ? (
        <section>
          <h2>Swipe</h2>
          {loading && !current ? <p>Loading companies...</p> : null}
          {!loading && screenLoadError ? (
            <div className="state">
              <p>{screenLoadError}</p>
              <button type="button" className="primary" onClick={retryLoad}>Try again</button>
            </div>
          ) : null}
          {!loading && !screenLoadError && !current ? (
            <div className="state">
              <p>No more companies right now for the interests you picked. Open Matches, or start over to pick different ones.</p>
              <div className="actions">
                <button type="button" className="primary" onClick={() => setScreen("matches")}>Open Matches</button>
                <button type="button" onClick={() => setConfirmReset(true)}>Start over</button>
              </div>
            </div>
          ) : null}
          {current && !screenLoadError ? (
            <div className="deck">
              {queue.length > 1 ? <div className="deck-peek" /> : null}
              <CompanyCard card={current} showNews appearance={appearance} userInterests={userInterests} />
              <div className="swipe-actions">
                <button
                  type="button"
                  className="circle pass"
                  aria-label="Pass"
                  onClick={() => swipe("dislike")}
                  disabled={busy}
                >
                  ✕
                </button>
                <button
                  type="button"
                  className="circle like"
                  aria-label="Like"
                  onClick={() => swipe("like")}
                  disabled={busy}
                >
                  ♥
                </button>
              </div>
            </div>
          ) : null}
          <CollectionsSection
            data={collections}
            loading={collectionsLoading}
            error={collectionsError}
            cardsError={Boolean(screenLoadError)}
            onRetry={retryCollections}
          />
        </section>
      ) : null}

      {userId ? (
        <div hidden={screen !== "discover"}>
          <DiscoverScreen
            userId={userId}
            appearance={appearance}
            brokerId={brokerId}
            likedTickers={matches.map((match) => match.ticker)}
            onLiked={onDiscoverLiked}
            renderCard={(card) => (
              <CompanyCard
                card={card}
                showNews
                appearance={appearance}
                userInterests={userInterests}
              />
            )}
          />
        </div>
      ) : null}

      {screen === "matches" ? (
        <section className="matches">
          <h2>Matches</h2>
          <BrokerPicker brokerId={brokerId} onChange={chooseBroker} />
          {loading ? <p>Loading matches...</p> : null}
          {!loading && screenLoadError ? (
            <div className="state">
              <p>{screenLoadError}</p>
              <button type="button" className="primary" onClick={retryLoad}>Try again</button>
            </div>
          ) : null}
          {!loading && !screenLoadError && matches.length === 0 ? (
            <div className="state">
              <p>No matches yet. Swipe right or press Like to save a company here.</p>
              <button type="button" className="primary" onClick={() => setScreen("swipe")}>Start swiping</button>
            </div>
          ) : null}
          {!screenLoadError ? matches.map((match) => (
            <CompanyCard
              card={match}
              showNews={false}
              key={match.ticker}
              appearance={appearance}
              userInterests={userInterests}
            >
              <BrokerOpenLink brokerId={brokerId} ticker={match.ticker} />
              <button
                type="button"
                onClick={() => unlikeMatch(match.ticker)}
                disabled={unliking === match.ticker}
              >
                Remove
              </button>
            </CompanyCard>
          )) : null}
        </section>
      ) : null}

      {screen === "updates" ? (
        <section>
          <h2>Updates</h2>
          {loading ? <p>Loading updates...</p> : null}
          {!loading && screenLoadError ? (
            <div className="state">
              <p>{screenLoadError}</p>
              <button type="button" className="primary" onClick={retryLoad}>Try again</button>
            </div>
          ) : null}
          {!loading && !screenLoadError ? (
            <UpdatesFeed
              updates={updates}
              alerts={alerts}
              hasLikes={hasLikes}
              digest={digest}
              filings={filings}
              helpers={helpers}
              emptyAction={{ label: "Start swiping", onClick: () => setScreen("swipe") }}
            />
          ) : null}
        </section>
      ) : null}

      {userId ? (
        <div className="reset-row">
          <button type="button" className="texty" onClick={() => setConfirmReset(true)}>Start over</button>
        </div>
      ) : null}
      <CalmAlerts open={alertsOpen} userId={userId} onClose={() => setAlertsOpen(false)} />
    </main>
  );
}
