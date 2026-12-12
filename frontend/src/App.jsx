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
import InterestPillPicker from "./InterestPillPicker";
import { collectionsAfterFailure } from "./collectionsView";
import { newsViewModel } from "./newsView";
import UpdatesFeed from "./UpdatesFeed";
import {
  clearSessionToken,
  dislikeCompany,
  getCards,
  getCollections,
  getHealth,
  getInterestPills,
  getMatches,
  getSessionToken,
  getShareStock,
  getUpdates,
  getUserInterests,
  likeCompany,
  markAlertsSeen,
  onboard,
  socialMe,
  unlikeCompany,
  updateUserInterests,
} from "./api";
import { AccountCard, ShareSheet, SocialScreen } from "./Social";
import {
  LIVE_DATA_BANNER,
  becauseLikedText,
  companyLogoSrc,
  nextQueueAfterLike,
  priceLine,
  showLiveDataBanner,
} from "./cardText";
import {
  categoryPillChoices,
  expandLegacyInterestsToPills,
  getMatchedPillBadges,
  groupsOf,
  interestsForPicker,
  mergePillCatalog,
  normalizeInterestSelection,
} from "./interestPills";
import {
  CANONICAL_INTERESTS,
  INTERESTS_STORAGE_KEY,
  THEME_STORAGE_KEY,
  categoryGradient,
  categoryKicker,
  filledText,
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
import {
  SOCIAL_COPY,
  profileFromSession,
  readShareTicker,
  socialFailure,
  stockPreviewFrom,
} from "./socialView";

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
  const news = newsViewModel(card);
  if (!news) {
    return <p className="row"><b>Latest news:</b> not available</p>;
  }
  const body = (
    <>
      <p className="news-headline"><b>{news.headline}</b></p>
      {news.meta ? <p className="news-meta">{news.meta}</p> : null}
      {news.summary ? <p className="news-summary">{news.summary}</p> : null}
    </>
  );
  if (!news.url) return <div className="news-block">{body}</div>;
  return (
    <a className="news-block" href={news.url} target="_blank" rel="noopener noreferrer">
      {body}
    </a>
  );
}

function WhyFooter({ card, catalog, maxBadges = 3, compact = false }) {
  const because = becauseLikedText(card);
  const badges = getMatchedPillBadges(card, catalog, maxBadges);
  const overflow = badges.overflow || 0;
  return (
    <div className="why-footer">
      <div className="why-label">Why you're seeing this</div>
      {badges.length || overflow ? (
        <div className={compact ? "pill-badges compact" : "pill-badges"}>
          {badges.map((badge) => (
            <span key={badge.slug} className="pill-badge">
              {badge.emoji ? <span aria-hidden="true">{badge.emoji}</span> : null}
              <span>{badge.label}</span>
            </span>
          ))}
          {overflow > 0 ? <span className="pill-badge">+{overflow}</span> : null}
        </div>
      ) : null}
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

export function CompanyCard({
  card,
  showNews,
  showQuarter = true,
  children,
  appearance = "day",
  userInterests = [],
  pillCatalog,
  compactBadges = false,
}) {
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
        {showNews && showQuarter ? (
          <p className="row">{card.quarterly_summary || "Latest quarter: not available"}</p>
        ) : null}
        {showNews && showQuarter ? (
          <p className="row">{card.quarter_label || "Last quarter: not available"}</p>
        ) : null}
        <WhyFooter
          card={card}
          catalog={pillCatalog}
          maxBadges={compactBadges ? 2 : 3}
          compact={compactBadges}
        />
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
  const [menuOpen, setMenuOpen] = useState(false);
  const [matchesPane, setMatchesPane] = useState("saved");
  const [interestDraft, setInterestDraft] = useState([]);
  const [picked, setPicked] = useState([]);
  const [pillCatalog, setPillCatalog] = useState(() => mergePillCatalog(null));
  const [categoryQuery, setCategoryQuery] = useState("");
  const [categoryGroup, setCategoryGroup] = useState("");
  const [categoryPill, setCategoryPill] = useState("");
  const draftDirty = useRef(false);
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
  const [updatesLoading, setUpdatesLoading] = useState(false);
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
  const [socialProfile, setSocialProfile] = useState(null);
  const [accountStatus, setAccountStatus] = useState("anonymous");
  const [shareStock, setShareStock] = useState(null);
  const [shareProblem, setShareProblem] = useState("");
  const [sessionEpoch, setSessionEpoch] = useState(0);
  const socialLoad = useRef(0);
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
    const id = socialLoad.current + 1;
    socialLoad.current = id;
    let cancelled = false;
    if (!getSessionToken()) {
      setSocialProfile(null);
      setAccountStatus("anonymous");
      return undefined;
    }
    setAccountStatus((current) => (current === "ready" ? current : "loading"));
    socialMe()
      .then((data) => {
        if (cancelled || id !== socialLoad.current) return;
        const profile = profileFromSession(data);
        if (!profile) {
          clearSessionToken();
          setSocialProfile(null);
          setAccountStatus("anonymous");
          return;
        }
        setSocialProfile(profile);
        setAccountStatus("ready");
        if (profile.user_id && profile.user_id !== userIdRef.current) {
          writeStored(USER_KEY, profile.user_id);
          setUserId(profile.user_id);
        }
      })
      .catch((err) => {
        if (cancelled || id !== socialLoad.current) return;
        if (err && (err.status === 401 || err.status === 404)) {
          clearSessionToken();
          setSocialProfile(null);
          setAccountStatus("anonymous");
          return;
        }
        setAccountStatus("unavailable");
      });
    return () => {
      cancelled = true;
    };
  }, [sessionEpoch]);

  useEffect(() => {
    if (typeof window === "undefined") return undefined;
    const ticker = readShareTicker(window.location.href);
    if (!ticker) return undefined;
    let cancelled = false;
    getShareStock(ticker)
      .then((data) => {
        if (cancelled) return;
        const preview = stockPreviewFrom(data);
        if (preview) {
          setShareProblem("");
          setShareStock(preview);
        } else {
          setShareProblem("That shared stock isn't available.");
        }
      })
      .catch((err) => {
        if (!cancelled) setShareProblem(socialFailure(err).message);
      });
    return () => {
      cancelled = true;
    };
  }, []);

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
    let cancelled = false;
    getInterestPills()
      .then((data) => {
        if (!cancelled) setPillCatalog(mergePillCatalog(data));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (screen !== "categories" || !userId) return undefined;
    let cancelled = false;
    setCollectionsLoading(true);
    setCollectionsError(false);
    const pending = categoryPill
      ? getCollections({ userId, pill: categoryPill })
      : categoryGroup
        ? getCollections({ userId, interest: categoryGroup })
        : getCollections(userId);
    pending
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
  }, [screen, userId, reloadKey, collectionsReloadKey, categoryGroup, categoryPill]);

  useEffect(() => {
    if (screen !== "profile" || !userId) return undefined;
    draftDirty.current = false;
    let cancelled = false;
    setInterestDraft(expandLegacyInterestsToPills(userInterests, pillCatalog));
    getUserInterests(userId)
      .then((data) => {
        if (cancelled || draftDirty.current) return;
        const next = interestsForPicker(data, pillCatalog);
        setInterestDraft(next);
        setUserInterests(next);
        writeStored(INTERESTS_STORAGE_KEY, JSON.stringify(next));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [screen, userId]);

  useEffect(() => {
    if (!menuOpen) return undefined;
    function onKey(event) {
      if (event.key === "Escape") setMenuOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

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
    if (screen !== "matches" || matchesPane !== "updates" || !userId) return undefined;
    const fetchId = ++updatesFetchId.current;
    let cancelled = false;
    const latest = () => fetchId === updatesFetchId.current && userIdRef.current === userId;
    setUpdatesLoading(true);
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
        if (!cancelled && latest()) setUpdatesLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [screen, matchesPane, userId, reloadKey]);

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
    clearSessionToken();
    socialLoad.current += 1;
    setSocialProfile(null);
    setAccountStatus("anonymous");
    setShareStock(null);
    setShareProblem("");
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
    setInterestDraft([]);
    setCategoryQuery("");
    setCategoryGroup("");
    setCategoryPill("");
    draftDirty.current = false;
    setConfirmReset(false);
    setAlertsOpen(false);
    setMenuOpen(false);
    setMatchesPane("saved");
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

  function sameInterests(left, right) {
    if (!Array.isArray(left) || !Array.isArray(right) || left.length !== right.length) return false;
    const chosen = new Set(right);
    return left.every((id) => chosen.has(id));
  }

  async function beginWithInterests(interests, nextScreen) {
    const next = normalizeInterestSelection(interests, pillCatalog);
    if (next.length === 0) {
      setError("Pick at least one interest.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await onboard(next);
      const saved = interestsForPicker(result, pillCatalog);
      const stored = saved.length ? saved : next;
      localStorage.setItem(USER_KEY, result.user_id);
      writeStored(INTERESTS_STORAGE_KEY, JSON.stringify(stored));
      setAlerts([]);
      setDigest(null);
      setFilings(null);
      setUpdates([]);
      setUnseenCount(0);
      setHasLikes(null);
      setHelpers({ price: false, earnings: false });
      setMatches([]);
      setUserId(result.user_id);
      setUserInterests(stored);
      setInterestDraft(stored);
      setQueue([]);
      setScreen(nextScreen);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function start() {
    beginWithInterests(picked, "swipe");
  }

  function updateDraft(next) {
    draftDirty.current = true;
    setInterestDraft(next);
  }

  async function saveInterests() {
    const next = normalizeInterestSelection(interestDraft, pillCatalog);
    if (next.length === 0) {
      setError("Pick at least one interest.");
      return;
    }
    const current = expandLegacyInterestsToPills(userInterests, pillCatalog);
    if (sameInterests(next, current)) return;
    setBusy(true);
    setError("");
    try {
      const result = await updateUserInterests(userId, next);
      const saved = interestsForPicker(result, pillCatalog);
      const stored = saved.length ? saved : next;
      writeStored(INTERESTS_STORAGE_KEY, JSON.stringify(stored));
      setUserInterests(stored);
      setInterestDraft(stored);
      draftDirty.current = false;
      setQueue([]);
      setReloadKey((value) => value + 1);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function openScreen(next) {
    setScreen(next);
    setMenuOpen(false);
    setError("");
  }

  function acceptSocialSession(result, refresh) {
    socialLoad.current += 1;
    const profile = profileFromSession(result);
    if (!profile) {
      setSocialProfile(null);
      setAccountStatus("anonymous");
      return;
    }
    setSocialProfile(profile);
    setAccountStatus("ready");
    if (profile.user_id) {
      const same = profile.user_id === userIdRef.current;
      writeStored(USER_KEY, profile.user_id);
      if (!same) setUserId(profile.user_id);
      if (refresh || !same) setReloadKey((value) => value + 1);
    } else if (refresh) {
      setReloadKey((value) => value + 1);
    }
  }

  function onSignedOut() {
    socialLoad.current += 1;
    setSocialProfile(null);
    setAccountStatus("anonymous");
    setShareStock(null);
  }

  function openShare(card) {
    const preview = stockPreviewFrom(card);
    if (!preview) return;
    setShareProblem("");
    setShareStock(preview);
  }

  function closeShare() {
    setShareStock(null);
    setShareProblem("");
  }

  function openProfileFromShare() {
    closeShare();
    openScreen("profile");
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
  const childPills = categoryPillChoices(pillCatalog, categoryQuery, categoryGroup);
  const screenLoadError = screen === "matches"
    ? ((matchesPane === "updates" ? loadErrorScreen === "updates" : loadErrorScreen === "matches") ? loadError : "")
    : (loadErrorScreen === screen ? loadError : "");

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
        <div className="top-lead">
          {userId ? (
            <button
              type="button"
              className="menu-button"
              aria-label="Open menu"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen(true)}
            >
              ☰
            </button>
          ) : null}
          <div>
            <h1 className="brand">fun(d)</h1>
            <p className="tagline">better information, simply</p>
          </div>
        </div>
      </header>

      {userId && menuOpen ? (
        <div className="sidebar-root">
          <button
            type="button"
            className="sidebar-backdrop"
            aria-label="Close menu"
            onClick={() => setMenuOpen(false)}
          />
          <nav className="sidebar" aria-label="Main">
            <button
              type="button"
              className={screen === "swipe" ? "active" : ""}
              onClick={() => openScreen("swipe")}
            >
              Swipe
            </button>
            <button
              type="button"
              className={screen === "discover" ? "active" : ""}
              onClick={() => openScreen("discover")}
            >
              Discover
            </button>
            <button
              type="button"
              className={screen === "categories" ? "active" : ""}
              onClick={() => openScreen("categories")}
            >
              Categories
            </button>
            <button
              type="button"
              className={screen === "matches" ? "active" : ""}
              onClick={() => openScreen("matches")}
            >
              Matches
            </button>
            <button
              type="button"
              className={screen === "social" ? "active" : ""}
              onClick={() => openScreen("social")}
            >
              {SOCIAL_COPY.screenTitle}
            </button>
            <button
              type="button"
              className={screen === "profile" ? "active" : ""}
              onClick={() => openScreen("profile")}
            >
              Profile
            </button>
          </nav>
        </div>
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
          <p className="subtitle">Pick one or more. You can change these later in Profile.</p>
          <InterestPillPicker groups={pillCatalog} selected={picked} onChange={setPicked} />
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
                <button type="button" className="primary" onClick={() => openScreen("matches")}>Open Matches</button>
                <button type="button" onClick={() => setConfirmReset(true)}>Start over</button>
              </div>
            </div>
          ) : null}
          {current && !screenLoadError ? (
            <div className="deck">
              {queue.length > 1 ? <div className="deck-peek" /> : null}
              <CompanyCard
                card={current}
                showNews
                appearance={appearance}
                userInterests={userInterests}
                pillCatalog={pillCatalog}
              />
              <button type="button" className="share-btn" onClick={() => openShare(current)}>Share</button>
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
        </section>
      ) : null}

      {screen === "categories" ? (
        <section>
          <h2>Categories</h2>
          <div className="pill-search">
            <input
              type="search"
              value={categoryQuery}
              onChange={(event) => setCategoryQuery(event.target.value)}
              placeholder="Search interests..."
              aria-label="Search interests"
            />
            {categoryQuery ? (
              <button type="button" className="pill-search-clear" aria-label="Clear search" onClick={() => setCategoryQuery("")}>
                Clear
              </button>
            ) : null}
          </div>
          <div className="theme-scroller" role="tablist" aria-label="Theme groups">
            <button
              type="button"
              className={!categoryGroup && !categoryPill ? "theme-chip on" : "theme-chip"}
              aria-pressed={!categoryGroup && !categoryPill}
              onClick={() => {
                setCategoryGroup("");
                setCategoryPill("");
              }}
            >
              All
            </button>
            {CANONICAL_INTERESTS.map((interest) => {
              const group = groupsOf(pillCatalog).find((item) => item.slug === interest.id);
              const on = categoryGroup === interest.id && !categoryPill;
              return (
                <button
                  key={interest.id}
                  type="button"
                  className={on ? "theme-chip on" : "theme-chip"}
                  aria-pressed={on}
                  onClick={() => {
                    setCategoryGroup(interest.id);
                    setCategoryPill("");
                  }}
                >
                  {group && group.emoji ? `${group.emoji} ` : ""}{group ? group.label : interest.label}
                </button>
              );
            })}
          </div>
          {childPills.length > 0 ? (
            <div className="theme-scroller" aria-label="Interest pills">
              {childPills.map((pill) => {
                const on = categoryPill === pill.slug;
                return (
                  <button
                    key={pill.slug}
                    type="button"
                    className={on ? "pill-chip on" : "pill-chip"}
                    aria-pressed={on}
                    onClick={() => {
                      if (on) {
                        setCategoryPill("");
                        return;
                      }
                      setCategoryPill(pill.slug);
                      if (pill.group) setCategoryGroup(pill.group);
                    }}
                  >
                    {pill.emoji ? <span aria-hidden="true">{pill.emoji}</span> : null}
                    <span>{pill.label}</span>
                  </button>
                );
              })}
            </div>
          ) : null}
          <CollectionsSection
            data={collections}
            loading={collectionsLoading}
            error={collectionsError}
            cardsError={false}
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
            onShare={openShare}
            renderCard={(card) => (
              <CompanyCard
                card={card}
                showNews
                appearance={appearance}
                userInterests={userInterests}
                pillCatalog={pillCatalog}
              />
            )}
          />
        </div>
      ) : null}

      {screen === "matches" ? (
        <section className="matches">
          <h2>Matches</h2>
          <div className="switcher segment" role="tablist" aria-label="Matches">
            <button
              type="button"
              className={matchesPane === "saved" ? "active" : ""}
              aria-pressed={matchesPane === "saved"}
              onClick={() => setMatchesPane("saved")}
            >
              Saved
            </button>
            <button
              type="button"
              className={matchesPane === "updates" ? "active" : ""}
              aria-pressed={matchesPane === "updates"}
              onClick={() => setMatchesPane("updates")}
            >
              {updatesNavLabel(unseenCount)}
            </button>
          </div>
          {matchesPane === "saved" ? (
            <>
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
                  <button type="button" className="primary" onClick={() => openScreen("swipe")}>Start swiping</button>
                </div>
              ) : null}
              {!screenLoadError ? matches.map((match) => (
                <CompanyCard
                  card={match}
                  showNews={Boolean(match && (match.news_status === "none" || newsViewModel(match)))}
                  showQuarter={false}
                  key={match.ticker}
                  appearance={appearance}
                  userInterests={userInterests}
                  pillCatalog={pillCatalog}
                  compactBadges
                >
                  <button type="button" className="share-btn" onClick={() => openShare(match)}>Share</button>
                  <BrokerOpenLink brokerId={brokerId} ticker={match.ticker} />
                  <button
                    type="button"
                    onClick={() => unlikeMatch(match.ticker)}
                    disabled={unliking === match.ticker}
                  >
                    Unlike
                  </button>
                </CompanyCard>
              )) : null}
            </>
          ) : (
            <>
              {updatesLoading ? <p>Loading updates...</p> : null}
              {!updatesLoading && screenLoadError ? (
                <div className="state">
                  <p>{screenLoadError}</p>
                  <button type="button" className="primary" onClick={retryLoad}>Try again</button>
                </div>
              ) : null}
              {!updatesLoading && !screenLoadError ? (
                <UpdatesFeed
                  updates={updates}
                  alerts={alerts}
                  hasLikes={hasLikes}
                  digest={digest}
                  filings={filings}
                  helpers={helpers}
                  emptyAction={{ label: "Start swiping", onClick: () => openScreen("swipe") }}
                />
              ) : null}
            </>
          )}
        </section>
      ) : null}

      {screen === "social" ? (
        <SocialScreen
          status={accountStatus}
          profile={socialProfile}
          brokerId={brokerId}
          appearance={appearance}
          onOpenProfile={() => openScreen("profile")}
          onShare={openShare}
          onRetry={() => setSessionEpoch((value) => value + 1)}
        />
      ) : null}

      {screen === "profile" ? (
        <section className="profile">
          <h2>Profile</h2>
          <AccountCard
            userId={userId}
            profile={socialProfile}
            status={accountStatus}
            onClaimed={(result) => acceptSocialSession(result, false)}
            onSignedIn={(result) => acceptSocialSession(result, true)}
            onSignedOut={onSignedOut}
            onProfile={setSocialProfile}
            onRetry={() => setSessionEpoch((value) => value + 1)}
          />
          <h3 className="profile-label">Interests</h3>
          <p className="subtitle">These are the interests in your deck. Save to update the companies you see.</p>
          <InterestPillPicker groups={pillCatalog} selected={interestDraft} onChange={updateDraft} />
          <button type="button" className="primary" onClick={saveInterests} disabled={busy}>
            Save interests
          </button>
          <h3 className="profile-label">Appearance</h3>
          <ThemeSwitcher mode={themeMode} onChange={chooseTheme} />
          <h3 className="profile-label">Calm Alerts</h3>
          <button type="button" className="alerts-entry" onClick={() => setAlertsOpen(true)}>
            {ALERTS_ENTRY_LABEL}
          </button>
          <h3 className="profile-label">Preferred Broker</h3>
          <BrokerPicker brokerId={brokerId} onChange={chooseBroker} />
          <div className="reset-row">
            <button type="button" className="texty" onClick={() => setConfirmReset(true)}>Start over</button>
          </div>
        </section>
      ) : null}
      <ShareSheet
        stock={shareStock}
        problem={shareProblem}
        signedIn={accountStatus === "ready" && Boolean(socialProfile && socialProfile.handle)}
        appearance={appearance}
        onClose={closeShare}
        onOpenProfile={openProfileFromShare}
      />
      <CalmAlerts open={alertsOpen} userId={userId} onClose={() => setAlertsOpen(false)} />
    </main>
  );
}
