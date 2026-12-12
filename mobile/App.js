import { useEffect, useMemo, useRef, useState, createContext, useContext } from "react";
import { StatusBar } from "expo-status-bar";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";
import {
  Alert,
  Animated,
  Dimensions,
  Image,
  Linking,
  PanResponder,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  useColorScheme,
  View,
} from "react-native";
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
import { BrokerOpenButton, BrokerPicker } from "./BrokerControls";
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
  getUpdates,
  getUserInterests,
  likeCompany,
  loadSessionToken,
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
import { SWIPE_DISTANCE_FRACTION, swipeDecision } from "./swipeDecision";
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
  APPEARANCE,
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
  sparklineSegments,
  sparklineSeries,
  sparklineStroke,
  storedThemeMode,
} from "./theme";
import {
  SOCIAL_COPY,
  profileFromSession,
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

const HERO_BANDS = 8;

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

function createStyles(colors, appearance) {
  const night = appearance === "night";
  return StyleSheet.create({
    screen: { flex: 1, backgroundColor: colors.canvas },
    topBar: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      paddingHorizontal: 16,
      paddingTop: 4,
      paddingBottom: 8,
      gap: 12,
    },
    brandBlock: { flex: 1, minWidth: 0 },
    brand: { fontSize: 22, fontWeight: "700", color: colors.text },
    tagline: { fontSize: 12, color: colors.secondary, marginTop: 2 },
    headerActions: { flexDirection: "row", alignItems: "center", gap: 8, flexShrink: 0 },
    alertsEntry: {
      borderWidth: 1,
      borderColor: colors.switchBorder,
      borderRadius: 999,
      paddingHorizontal: 10,
      paddingVertical: 4,
      backgroundColor: "transparent",
    },
    alertsEntryText: { fontSize: 12, fontWeight: "700", color: colors.secondary },
    switcher: {
      flexDirection: "row",
      alignItems: "center",
      backgroundColor: colors.switchBg,
      borderColor: colors.switchBorder,
      borderWidth: 1,
      borderRadius: 999,
      padding: 2,
    },
    switchBtn: { borderRadius: 999, paddingHorizontal: 8, paddingVertical: 4 },
    switchBtnOn: { backgroundColor: colors.switchActiveBg },
    switchText: { fontSize: 12, color: colors.switchInactive, fontWeight: "600" },
    switchTextOn: { color: colors.switchActiveText, fontWeight: "700" },
    scroll: { flex: 1 },
    content: { paddingHorizontal: 16, paddingBottom: 28 },
    menuButton: {
      width: 40,
      height: 40,
      borderRadius: 12,
      borderWidth: 1,
      borderColor: colors.tabbarBorder,
      alignItems: "center",
      justifyContent: "center",
      marginRight: 8,
    },
    menuGlyph: { fontSize: 20, color: colors.text, fontWeight: "700", lineHeight: 24 },
    sidebarRoot: { ...StyleSheet.absoluteFillObject, zIndex: 30 },
    sidebarBackdrop: { ...StyleSheet.absoluteFillObject, backgroundColor: "rgba(0,0,0,0.45)" },
    sidebar: {
      position: "absolute",
      top: 0,
      bottom: 0,
      left: 0,
      width: 280,
      maxWidth: "86%",
      backgroundColor: colors.canvas,
      borderRightWidth: 1,
      borderRightColor: colors.tabbarBorder,
      paddingTop: 16,
      paddingHorizontal: 12,
      paddingBottom: 24,
    },
    sidebarItem: { borderRadius: 12, paddingVertical: 14, paddingHorizontal: 14, marginBottom: 4 },
    sidebarItemOn: { backgroundColor: colors.card },
    sidebarItemText: { fontSize: 16, fontWeight: "600", color: colors.text },
    sidebarItemTextOn: { color: colors.activeTab, fontWeight: "700" },
    segment: {
      flexDirection: "row",
      alignItems: "center",
      backgroundColor: colors.switchBg,
      borderColor: colors.switchBorder,
      borderWidth: 1,
      borderRadius: 999,
      padding: 2,
      marginTop: 8,
      marginBottom: 8,
    },
    segmentBtn: { flex: 1, borderRadius: 999, paddingVertical: 8, alignItems: "center" },
    profileLabel: { fontSize: 16, fontWeight: "700", color: colors.text, marginTop: 18, marginBottom: 8 },
    newsHeadline: { fontSize: 15, lineHeight: 21, fontWeight: "700", color: colors.text },
    newsMeta: { fontSize: 13, lineHeight: 18, color: colors.muted, marginTop: 4 },
    newsSummary: { fontSize: 15, lineHeight: 21, color: colors.text, marginTop: 6 },
    heading: { fontSize: 22, fontWeight: "700", color: colors.text, marginTop: 12, marginBottom: 8 },
    sectionLabel: { fontSize: 22, fontWeight: "700", color: colors.text, marginTop: 16 },
    body: { fontSize: 16, color: colors.text, lineHeight: 22 },
    subtitle: { fontSize: 16, color: colors.secondary, marginBottom: 8 },
    banner: { marginVertical: 8, fontSize: 16, color: colors.text },
    error: { color: colors.error, fontWeight: "700", fontSize: 16, marginVertical: 8 },
    state: { marginTop: 8 },
    interestGrid: {
      flexDirection: "row",
      flexWrap: "wrap",
      marginTop: 4,
      marginBottom: 8,
    },
    interestCell: { width: "50%", padding: 5 },
    choice: {
      flexGrow: 1,
      minHeight: 52,
      borderWidth: 2,
      borderRadius: 999,
      paddingVertical: 12,
      paddingHorizontal: 10,
      alignItems: "center",
      justifyContent: "center",
    },
    choiceText: { fontSize: 15, fontWeight: "600", lineHeight: 20, color: colors.text, textAlign: "center" },
    deck: { marginTop: 4 },
    peek: {
      height: 15,
      marginHorizontal: 18,
      borderTopLeftRadius: 14,
      borderTopRightRadius: 14,
      backgroundColor: colors.deckPeek,
    },
    cardShell: {
      borderRadius: 26,
      overflow: "hidden",
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      shadowColor: "#1A1714",
      shadowOpacity: night ? 0 : 0.08,
      shadowRadius: 14,
      shadowOffset: { width: 0, height: 8 },
      elevation: night ? 0 : 2,
    },
    hero: { position: "relative", overflow: "hidden" },
    heroContent: { padding: 18 },
    heroTop: { flexDirection: "row", alignItems: "center", gap: 8 },
    monogram: {
      width: 34,
      height: 34,
      borderRadius: 11,
      backgroundColor: "rgba(255,255,255,0.22)",
      alignItems: "center",
      justifyContent: "center",
    },
    monogramText: { color: "#FFFFFF", fontSize: 16, fontWeight: "700" },
    logoBadge: {
      backgroundColor: "#FFFFFF",
      borderRadius: 11,
      width: 36,
      height: 36,
      padding: 4,
      overflow: "hidden",
      alignItems: "center",
      justifyContent: "center",
    },
    logoImage: { width: 28, height: 28 },
    kicker: { color: "#FFFFFF", fontSize: 12, fontWeight: "700", flexShrink: 1 },
    pricePill: {
      marginLeft: "auto",
      maxWidth: "48%",
      backgroundColor: "rgba(0,0,0,0.24)",
      borderRadius: 999,
      paddingHorizontal: 8,
      paddingVertical: 4,
    },
    pricePillText: { fontSize: 11, fontWeight: "700" },
    heroMain: { flexDirection: "row", alignItems: "flex-start", marginTop: 14 },
    heroCopy: { flex: 1, minWidth: 0 },
    heroName: { color: "#FFFFFF", fontSize: 26, fontWeight: "700", lineHeight: 30 },
    heroDesc: { color: "rgba(255,255,255,0.92)", fontSize: 12.5, lineHeight: 17, marginTop: 4 },
    spark: {
      marginLeft: 10,
      backgroundColor: "rgba(0,0,0,0.22)",
      borderRadius: 14,
      paddingHorizontal: 8,
      paddingTop: 6,
      paddingBottom: 8,
    },
    sparkLabel: { color: "rgba(255,255,255,0.8)", fontSize: 9, fontWeight: "700", letterSpacing: 0.6, marginBottom: 4 },
    sparkPlot: { width: 88, height: 36 },
    bodyPad: { padding: 14, gap: 10 },
    info: { borderWidth: 1, borderRadius: 14, paddingHorizontal: 12, paddingVertical: 10 },
    infoFill: { flex: 1, minWidth: 0 },
    infoKicker: { fontSize: 11, fontWeight: "700", marginBottom: 4 },
    infoText: { fontSize: 14, lineHeight: 19 },
    split: { flexDirection: "row", gap: 10 },
    since: { alignSelf: "flex-start", borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4 },
    sinceText: { fontSize: 12, fontWeight: "700" },
    whyFooter: { alignItems: "center", paddingTop: 2 },
    whyLabel: { color: colors.secondary, fontSize: 12, fontWeight: "700", textAlign: "center" },
    whyLine: { color: colors.text, fontSize: 14, lineHeight: 19, textAlign: "center", marginTop: 4 },
    because: { color: colors.secondary, fontSize: 13, lineHeight: 18, textAlign: "center", marginTop: 4 },
    pillBadges: {
      flexDirection: "row",
      flexWrap: "wrap",
      justifyContent: "center",
      gap: 6,
      marginTop: 8,
    },
    pillBadge: {
      flexDirection: "row",
      alignItems: "center",
      gap: 4,
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.canvas,
      borderRadius: 999,
      paddingHorizontal: 8,
      paddingVertical: 3,
    },
    pillBadgeText: { color: colors.text, fontSize: 12, fontWeight: "600" },
    pillBadgeTextCompact: { fontSize: 11 },
    themeChip: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      borderRadius: 999,
      paddingHorizontal: 12,
      paddingVertical: 8,
      marginRight: 8,
    },
    themeChipOn: {
      borderWidth: 2,
      borderColor: colors.likeBg,
      backgroundColor: colors.moneyBg,
    },
    themeChipText: { color: colors.text, fontSize: 14, fontWeight: "600" },
    categorySearch: {
      flex: 1,
      minHeight: 44,
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      color: colors.text,
      borderRadius: 999,
      paddingHorizontal: 14,
      fontSize: 16,
    },
    detail: { fontSize: 15, lineHeight: 21, color: colors.text },
    circles: { flexDirection: "row", justifyContent: "center", alignItems: "center", gap: 28, marginTop: 16 },
    passBtn: {
      width: 54,
      height: 54,
      borderRadius: 27,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: colors.passBg,
      borderWidth: 1,
      borderColor: colors.passBorder,
    },
    likeBtn: {
      width: 54,
      height: 54,
      borderRadius: 27,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: colors.likeBg,
      shadowColor: "#EA580C",
      shadowOpacity: 0.35,
      shadowRadius: 8,
      shadowOffset: { width: 0, height: 4 },
      elevation: 4,
    },
    passGlyph: { color: colors.passText, fontSize: 22, fontWeight: "700" },
    likeGlyph: { color: colors.likeText, fontSize: 22 },
    card: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      borderRadius: 16,
      backgroundColor: colors.card,
      padding: 16,
      marginTop: 16,
    },
    company: { fontSize: 18, fontWeight: "700", color: colors.text },
    row: { marginVertical: 8, fontSize: 16, color: colors.text },
    bold: { fontWeight: "700" },
    link: { color: colors.link, textDecorationLine: "underline" },
    helper: { marginVertical: 8, fontSize: 13, fontStyle: "italic", color: colors.secondary },
    alertCard: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      borderLeftWidth: 4,
      borderLeftColor: colors.likeBg,
      borderRadius: 16,
      backgroundColor: colors.card,
      padding: 16,
      marginTop: 16,
    },
    alertLabel: { fontSize: 13, fontWeight: "700", color: colors.likeBg, marginBottom: 8 },
    unseen: { fontWeight: "700" },
    actions: { flexDirection: "row", gap: 8, marginTop: 8 },
    actionBtn: {
      minWidth: 0,
      borderRadius: 10,
      paddingVertical: 10,
      paddingHorizontal: 8,
      alignItems: "center",
      marginTop: 8,
    },
    actionFill: { flex: 1 },
    primaryBtn: { backgroundColor: colors.likeBg },
    secondaryBtn: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.cardBorder },
    primaryBtnText: { color: "#FFFFFF", fontSize: 16, fontWeight: "700" },
    secondaryBtnText: { color: colors.text, fontSize: 16 },
    disabled: { opacity: 0.55 },
    reset: { alignSelf: "center", marginTop: 20, paddingVertical: 8 },
    resetText: { color: colors.secondary, fontSize: 13, fontWeight: "600" },
  });
}

const ThemeContext = createContext({
  appearance: "day",
  colors: APPEARANCE.day,
  styles: createStyles(APPEARANCE.day, "day"),
  userInterests: [],
  pillCatalog: mergePillCatalog(null),
});

function useTheme() {
  return useContext(ThemeContext);
}

function NewsBlock({ card, onLinkError }) {
  const { styles } = useTheme();
  if (card.news_status === "none") {
    return (
      <Text style={styles.detail}>
        {card.news_message || "No recent news about this company yet."}
      </Text>
    );
  }
  const news = newsViewModel(card);
  if (!news) {
    return (
      <Text style={styles.detail}>
        <Text style={styles.bold}>Latest news:</Text> not available
      </Text>
    );
  }
  const body = (
    <View>
      <Text style={styles.newsHeadline}>{news.headline}</Text>
      {news.meta ? <Text style={styles.newsMeta}>{news.meta}</Text> : null}
      {news.summary ? <Text style={styles.newsSummary}>{news.summary}</Text> : null}
    </View>
  );
  if (!news.url) return body;
  return (
    <Pressable
      accessibilityRole="link"
      onPress={() => {
        Linking.openURL(news.url).catch(() => {
          if (onLinkError) onLinkError("Couldn't open that link. Try again.");
        });
      }}
    >
      {body}
    </Pressable>
  );
}

function WhyFooter({ card, maxBadges = 3, compact = false }) {
  const { styles, pillCatalog } = useTheme();
  const because = becauseLikedText(card);
  const badges = getMatchedPillBadges(card, pillCatalog, maxBadges);
  const overflow = badges.overflow || 0;
  return (
    <View style={styles.whyFooter}>
      <Text style={styles.whyLabel}>Why you're seeing this</Text>
      {badges.length || overflow ? (
        <View style={styles.pillBadges}>
          {badges.map((badge) => (
            <View key={badge.slug} style={styles.pillBadge}>
              <Text style={[styles.pillBadgeText, compact ? styles.pillBadgeTextCompact : null]}>
                {badge.emoji ? `${badge.emoji} ` : ""}{badge.label}
              </Text>
            </View>
          ))}
          {overflow > 0 ? (
            <View style={styles.pillBadge}>
              <Text style={[styles.pillBadgeText, compact ? styles.pillBadgeTextCompact : null]}>+{overflow}</Text>
            </View>
          ) : null}
        </View>
      ) : null}
      {card.why_line ? <Text style={styles.whyLine}>{card.why_line}</Text> : null}
      {because ? <Text style={styles.because}>{because}</Text> : null}
    </View>
  );
}

function InfoBox({ kind, kicker, body, fill }) {
  const { colors, styles } = useTheme();
  const palette = kind === "good"
    ? { bg: colors.goodBg, border: colors.goodBorder, kicker: colors.goodKicker, text: colors.goodText }
    : kind === "watch"
      ? { bg: colors.watchBg, border: colors.watchBorder, kicker: colors.watchKicker, text: colors.watchText }
      : { bg: colors.moneyBg, border: colors.moneyBorder, kicker: colors.moneyKicker, text: colors.moneyText };
  return (
    <View style={[styles.info, fill ? styles.infoFill : null, { backgroundColor: palette.bg, borderColor: palette.border }]}>
      <Text style={[styles.infoKicker, { color: palette.kicker }]}>{kicker}</Text>
      <Text style={[styles.infoText, { color: palette.text }]}>{body}</Text>
    </View>
  );
}

function HeroBanner({ from, to, children }) {
  const { styles } = useTheme();
  const bands = [];
  for (let index = 0; index < HERO_BANDS; index += 1) {
    bands.push(
      <View
        key={index}
        pointerEvents="none"
        style={{
          position: "absolute",
          top: 0,
          bottom: 0,
          left: `${(index / HERO_BANDS) * 100}%`,
          width: `${100 / HERO_BANDS + 1.5}%`,
          backgroundColor: mixHex(from, to, index / (HERO_BANDS - 1)),
        }}
      />
    );
  }
  return (
    <View style={styles.hero}>
      {bands}
      <View style={styles.heroContent}>{children}</View>
    </View>
  );
}

function MiniSparkline({ card }) {
  const { appearance, styles } = useTheme();
  const series = sparklineSeries(card && card.sparkline_points);
  if (!series) return null;
  const stroke = sparklineStroke(appearance, series.direction);
  const { segments } = sparklineSegments(series, 88, 36);
  return (
    <View style={styles.spark}>
      <Text style={styles.sparkLabel}>1M TREND</Text>
      <View style={styles.sparkPlot}>
        {segments.map((segment, index) => (
          <View
            key={index}
            style={{
              position: "absolute",
              width: segment.length,
              height: 2,
              borderRadius: 1,
              backgroundColor: stroke,
              left: segment.x - segment.length / 2,
              top: segment.y - 1,
              transform: [{ rotate: `${segment.angle}rad` }],
            }}
          />
        ))}
      </View>
    </View>
  );
}

function logoAlt(card) {
  const name = companyLabel(card);
  return name ? `${name} logo` : "";
}

function CompanyMark({ card }) {
  const { styles } = useTheme();
  const [failed, setFailed] = useState(null);
  const src = companyLogoSrc(card, failed);
  if (!src) {
    return (
      <View style={styles.monogram}>
        <Text style={styles.monogramText}>{monogramLetter(card)}</Text>
      </View>
    );
  }
  const ticker = card && typeof card.ticker === "string" ? card.ticker : "";
  return (
    <View style={styles.logoBadge}>
      <Image
        source={{ uri: src }}
        accessibilityLabel={logoAlt(card) || undefined}
        resizeMode="contain"
        onError={() => setFailed({ ticker, url: src })}
        style={styles.logoImage}
      />
    </View>
  );
}

function SinceLiked({ card }) {
  const { appearance, styles } = useTheme();
  const model = sinceLikedModel(card);
  if (!model) return null;
  const colors = sinceLikedColors(appearance, model.tone);
  return (
    <View style={[styles.since, { backgroundColor: colors.bg }]}>
      <Text style={[styles.sinceText, { color: colors.text }]}>{model.text}</Text>
    </View>
  );
}

function CompanyCard({ card, showNews, showQuarter = true, onLinkError, compactBadges = false, children }) {
  const { appearance, colors, styles, userInterests } = useTheme();
  const price = priceLine(card);
  const gradient = categoryGradient(primaryCategory(card, userInterests), appearance);
  const money = filledText(card.how_they_make_money);
  const bull = filledText(card.bull_case);
  const bear = filledText(card.bear_case);
  const description = filledText(card.short_description);
  return (
    <View style={styles.cardShell}>
      <HeroBanner from={gradient.from} to={gradient.to}>
        <View style={styles.heroTop}>
          <CompanyMark card={card} />
          <Text style={styles.kicker} numberOfLines={2}>{categoryKicker(card, userInterests)}</Text>
          {price ? (
            <View style={styles.pricePill}>
              <Text style={[styles.pricePillText, { color: priceChangeColor(appearance, card.price_change_percent) }]}>
                {price}
              </Text>
            </View>
          ) : null}
        </View>
        <View style={styles.heroMain}>
          <View style={styles.heroCopy}>
            <Text style={styles.heroName}>{companyLabel(card)}</Text>
            {description ? <Text style={styles.heroDesc}>{description}</Text> : null}
          </View>
          <MiniSparkline card={card} />
        </View>
      </HeroBanner>
      <View style={[styles.bodyPad, { backgroundColor: colors.card }]}>
        <SinceLiked card={card} />
        {money ? <InfoBox kind="money" kicker="How they make money" body={money} /> : null}
        {bull || bear ? (
          <View style={bull && bear ? styles.split : null}>
            {bull ? <InfoBox kind="good" kicker="Good sign" body={bull} fill={Boolean(bear)} /> : null}
            {bear ? <InfoBox kind="watch" kicker="Watch out" body={bear} fill={Boolean(bull)} /> : null}
          </View>
        ) : null}
        {showNews ? <NewsBlock card={card} onLinkError={onLinkError} /> : null}
        {showNews && showQuarter ? (
          <Text style={styles.detail}>{card.quarterly_summary || "Latest quarter: not available"}</Text>
        ) : null}
        {showNews && showQuarter ? (
          <Text style={styles.detail}>{card.quarter_label || "Last quarter: not available"}</Text>
        ) : null}
        <WhyFooter card={card} maxBadges={compactBadges ? 2 : 3} compact={compactBadges} />
        {children}
      </View>
    </View>
  );
}

function SwipeableCard({ busy, onSwipe, onSwipeStart, onSwipeEnd, children }) {
  const pan = useRef(new Animated.ValueXY()).current;
  const onSwipeRef = useRef(onSwipe);
  const onSwipeStartRef = useRef(onSwipeStart);
  const onSwipeEndRef = useRef(onSwipeEnd);
  const busyRef = useRef(busy);
  const locked = useRef(false);
  const cardWidth = useRef(0);
  const [measuredWidth, setMeasuredWidth] = useState(0);
  const scrollHeld = useRef(false);
  const granted = useRef(false);
  onSwipeRef.current = onSwipe;
  onSwipeStartRef.current = onSwipeStart;
  onSwipeEndRef.current = onSwipeEnd;
  busyRef.current = busy;

  function holdScroll() {
    if (scrollHeld.current) return;
    scrollHeld.current = true;
    onSwipeStartRef.current?.();
  }

  function releaseScroll() {
    if (!scrollHeld.current) return;
    scrollHeld.current = false;
    onSwipeEndRef.current?.();
  }

  useEffect(() => {
    return () => {
      if (!scrollHeld.current) return;
      scrollHeld.current = false;
      onSwipeEndRef.current?.();
    };
  }, []);

  function springBack() {
    Animated.spring(pan, {
      toValue: { x: 0, y: 0 },
      useNativeDriver: false,
    }).start();
  }

  function settle(gesture) {
    granted.current = false;
    releaseScroll();
    if (locked.current) return;
    const width = cardWidth.current > 0 ? cardWidth.current : Dimensions.get("window").width;
    // Claim already required |dx| > |dy|. A finger that drifts vertical after
    // that still commits when the distance or flick test passes.
    const action = swipeDecision(gesture.dx, gesture.vx, width);
    let toX = 0;
    if (action === "like") toX = 500;
    else if (action === "dislike") toX = -500;
    if (!action || busyRef.current) {
      springBack();
      return;
    }
    locked.current = true;
    Animated.timing(pan, {
      toValue: { x: toX, y: 0 },
      duration: 160,
      useNativeDriver: false,
    }).start(() => {
      // Leave a successful swipe off-screen. Putting the card back at center
      // here paints the old company for a frame before the next card mounts.
      Promise.resolve()
        .then(() => onSwipeRef.current(action))
        .then((ok) => {
          locked.current = false;
          if (ok === false) springBack();
        })
        .catch(() => {
          locked.current = false;
          springBack();
        });
    });
  }

  const responder = useRef(
    PanResponder.create({
      onMoveShouldSetPanResponderCapture: (_, gesture) => {
        if (busyRef.current || locked.current) {
          releaseScroll();
          return false;
        }
        const horizontal = Math.abs(gesture.dx) > 12 && Math.abs(gesture.dx) > Math.abs(gesture.dy);
        if (horizontal) holdScroll();
        else if (!granted.current) releaseScroll();
        return horizontal;
      },
      onPanResponderGrant: () => {
        granted.current = true;
        holdScroll();
      },
      onPanResponderReject: () => {
        granted.current = false;
        releaseScroll();
      },
      // The card sits in a ScrollView. Once a horizontal swipe has started,
      // keep the responder. scrollEnabled is also turned off until this gesture ends.
      onPanResponderTerminationRequest: () => false,
      onPanResponderMove: (_, gesture) => {
        if (busyRef.current || locked.current) {
          releaseScroll();
          return;
        }
        pan.setValue({ x: gesture.dx, y: gesture.dy * 0.2 });
      },
      onPanResponderRelease: (_, gesture) => {
        settle(gesture);
      },
      onPanResponderTerminate: (_, gesture) => {
        settle(gesture);
      },
    })
  ).current;

  const layoutWidth = measuredWidth > 0 ? measuredWidth : Dimensions.get("window").width;
  const swipeLine = layoutWidth * SWIPE_DISTANCE_FRACTION;
  // ±10 degrees when the finger reaches the commit line (25% of the card).
  const tilt = pan.x.interpolate({
    inputRange: [-swipeLine, 0, swipeLine],
    outputRange: ["-10deg", "0deg", "10deg"],
    extrapolate: "clamp",
  });

  return (
    <Animated.View
      onLayout={(event) => {
        const next = event.nativeEvent.layout.width;
        cardWidth.current = next;
        setMeasuredWidth((prev) => (prev === next ? prev : next));
      }}
      style={{
        transform: [
          { translateX: pan.x },
          { translateY: pan.y },
          { rotate: tilt },
        ],
      }}
      {...responder.panHandlers}
    >
      {children}
    </Animated.View>
  );
}

export default function App() {
  const systemScheme = useColorScheme();
  const [ready, setReady] = useState(false);
  const [screen, setScreen] = useState("onboarding");
  const [userId, setUserId] = useState("");
  const [themeMode, setThemeMode] = useState("auto");
  const [userInterests, setUserInterests] = useState([]);
  const [brokerId, setBrokerId] = useState(normalizeBrokerId(null));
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
  const [scrollEnabled, setScrollEnabled] = useState(true);
  const swipeScrollRef = useRef(null);
  const [error, setError] = useState("");
  const [liveQuotes, setLiveQuotes] = useState("off");
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [unliking, setUnliking] = useState("");
  const [socialProfile, setSocialProfile] = useState(null);
  const [accountStatus, setAccountStatus] = useState("anonymous");
  const [shareStock, setShareStock] = useState(null);
  const [shareProblem, setShareProblem] = useState("");
  const [sessionEpoch, setSessionEpoch] = useState(0);
  const socialLoad = useRef(0);
  const swipeLock = useRef(false);
  const appearance = resolveAppearance(themeMode, systemScheme);
  const colors = APPEARANCE[appearance];
  const styles = useMemo(() => createStyles(colors, appearance), [colors, appearance]);
  const themeValue = useMemo(
    () => ({ appearance, colors, styles, userInterests, pillCatalog }),
    [appearance, colors, styles, userInterests, pillCatalog]
  );

  function chooseTheme(mode) {
    const next = storedThemeMode(mode);
    setThemeMode(next);
    AsyncStorage.setItem(THEME_STORAGE_KEY, next).catch(() => {});
  }

  function chooseBroker(id) {
    const next = normalizeBrokerId(id);
    setBrokerId(next);
    AsyncStorage.setItem(BROKER_STORAGE_KEY, next).catch(() => {});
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

  function setSwipeScrollEnabled(enabled) {
    const view = swipeScrollRef.current;
    if (view != null && typeof view.setNativeProps === "function") {
      view.setNativeProps({ scrollEnabled: enabled });
    } else {
      // This ScrollView class keeps setNativeProps on the native node.
      const native = view?.getNativeScrollRef?.() ?? null;
      native?.setNativeProps?.({ scrollEnabled: enabled });
    }
    setScrollEnabled(enabled);
  }

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      AsyncStorage.getItem(USER_KEY),
      AsyncStorage.getItem(THEME_STORAGE_KEY),
      AsyncStorage.getItem(INTERESTS_STORAGE_KEY),
      AsyncStorage.getItem(BROKER_STORAGE_KEY),
      loadSessionToken(),
    ])
      .then(([stored, theme, interests, broker]) => {
        if (cancelled) return;
        setThemeMode(storedThemeMode(theme));
        setUserInterests(parseStoredInterests(interests));
        setBrokerId(normalizeBrokerId(broker));
        if (!stored) return;
        setUserId(stored);
        setScreen("swipe");
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || "Couldn't load your saved picks. You can start again.");
      })
      .finally(() => {
        if (!cancelled) setReady(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!ready) return undefined;
    let cancelled = false;
    getHealth()
      .then((health) => {
        if (!cancelled) setLiveQuotes(liveQuoteMode(health));
      })
      .catch(() => {
        if (cancelled) return;
        setLiveQuotes("off");
      });
    return () => {
      cancelled = true;
    };
  }, [ready, screen]);

  useEffect(() => {
    if (!ready) return undefined;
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
          AsyncStorage.setItem(USER_KEY, profile.user_id).catch(() => {});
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
  }, [ready, sessionEpoch]);

  useEffect(() => {
    if (!ready || screen !== "swipe" || !userId) return undefined;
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
  }, [ready, screen, userId, reloadKey]);

  useEffect(() => {
    if (!ready) return undefined;
    let cancelled = false;
    getInterestPills()
      .then((data) => {
        if (!cancelled) setPillCatalog(mergePillCatalog(data));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [ready]);

  useEffect(() => {
    if (!ready || screen !== "categories" || !userId) return undefined;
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
  }, [ready, screen, userId, reloadKey, collectionsReloadKey, categoryGroup, categoryPill]);

  useEffect(() => {
    if (!ready || screen !== "matches" || !userId) return undefined;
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
  }, [ready, screen, userId, reloadKey]);

  useEffect(() => {
    if (!ready || !userId) return undefined;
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
  }, [ready, userId]);

  useEffect(() => {
    if (!ready || screen !== "profile" || !userId) return undefined;
    draftDirty.current = false;
    let cancelled = false;
    setInterestDraft(expandLegacyInterestsToPills(userInterests, pillCatalog));
    getUserInterests(userId)
      .then((data) => {
        if (cancelled || draftDirty.current) return;
        const next = interestsForPicker(data, pillCatalog);
        setInterestDraft(next);
        setUserInterests(next);
        AsyncStorage.setItem(INTERESTS_STORAGE_KEY, JSON.stringify(next)).catch(() => {});
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [ready, screen, userId]);

  useEffect(() => {
    if (!ready || screen !== "matches" || matchesPane !== "updates" || !userId) return undefined;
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
          nextHelpers = await claimHelperFlags(userId, nextAlerts, AsyncStorage);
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
  }, [ready, screen, matchesPane, userId, reloadKey]);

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

  async function forgetUser(message) {
    await clearSessionToken();
    socialLoad.current += 1;
    setSocialProfile(null);
    setAccountStatus("anonymous");
    setShareStock(null);
    setShareProblem("");
    await AsyncStorage.removeItem(USER_KEY);
    await AsyncStorage.removeItem(INTERESTS_STORAGE_KEY);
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
      await AsyncStorage.setItem(USER_KEY, result.user_id);
      await AsyncStorage.setItem(INTERESTS_STORAGE_KEY, JSON.stringify(stored));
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
      await AsyncStorage.setItem(INTERESTS_STORAGE_KEY, JSON.stringify(stored));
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
      AsyncStorage.setItem(USER_KEY, profile.user_id).catch(() => {});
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
    if (!current || busy || swipeLock.current) return false;
    swipeLock.current = true;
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
      swipeScrollRef.current?.scrollTo({ y: 0, animated: true });
      return true;
    } catch (err) {
      setSwipeScrollEnabled(true);
      setError(err.message);
      return false;
    } finally {
      swipeLock.current = false;
      setBusy(false);
    }
  }

  function askReset() {
    Alert.alert("Start over?", "This clears your interests and likes.", [
      { text: "Cancel", style: "cancel" },
      { text: "Start over", onPress: () => forgetUser("") },
    ]);
  }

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

  const showBanner = showLiveDataBanner({ screen, card: current, matches });
  const childPills = categoryPillChoices(pillCatalog, categoryQuery, categoryGroup);
  const screenLoadError = screen === "matches"
    ? ((matchesPane === "updates" ? loadErrorScreen === "updates" : loadErrorScreen === "matches") ? loadError : "")
    : (loadErrorScreen === screen ? loadError : "");

  return (
    <ThemeContext.Provider value={themeValue}>
      <SafeAreaProvider>
        <SafeAreaView style={styles.screen} edges={["top", "bottom", "left", "right"]}>
          <StatusBar style={appearance === "night" ? "light" : "dark"} />
          <View style={styles.topBar}>
            {userId ? (
              <Pressable
                onPress={() => setMenuOpen(true)}
                style={styles.menuButton}
                accessibilityRole="button"
                accessibilityLabel="Open menu"
                accessibilityState={{ expanded: menuOpen }}
              >
                <Text style={styles.menuGlyph}>☰</Text>
              </Pressable>
            ) : null}
            <View style={styles.brandBlock}>
              <Text style={styles.brand}>fun(d)</Text>
              <Text style={styles.tagline}>better information, simply</Text>
            </View>
          </View>
          <ScrollView
            ref={swipeScrollRef}
            style={styles.scroll}
            scrollEnabled={scrollEnabled}
            keyboardShouldPersistTaps="handled"
            contentContainerStyle={styles.content}
          >
            {showBanner ? <Text style={styles.banner}>{LIVE_DATA_BANNER}</Text> : null}
            {error ? <Text style={styles.error}>{error}</Text> : null}

            {ready && screen === "onboarding" ? (
              <View>
                <Text style={styles.heading}>What are you into?</Text>
                <Text style={styles.subtitle}>Pick one or more. You can change these later in Profile.</Text>
                <InterestPillPicker groups={pillCatalog} selected={picked} onChange={setPicked} colors={colors} />
                <Action label="Start" primary onPress={start} disabled={busy} />
              </View>
            ) : null}

            {ready && screen === "swipe" ? (
              <View>
                <Text style={styles.heading}>Swipe</Text>
                {loading && !current ? <Text style={styles.body}>Loading companies...</Text> : null}
                {!loading && screenLoadError ? (
                  <View style={styles.state}>
                    <Text style={styles.body}>{screenLoadError}</Text>
                    <Action label="Try again" primary onPress={retryLoad} />
                  </View>
                ) : null}
                {!loading && !screenLoadError && !current ? (
                  <View style={styles.state}>
                    <Text style={styles.body}>No more companies right now for the interests you picked. Open Matches, or start over to pick different ones.</Text>
                    <View style={styles.actions}>
                      <Action label="Open Matches" primary fill onPress={() => openScreen("matches")} />
                      <Action label="Start over" fill onPress={askReset} />
                    </View>
                  </View>
                ) : null}
                {current && !screenLoadError ? (
                  <View style={styles.deck}>
                    {queue.length > 1 ? <View style={styles.peek} /> : null}
                    <SwipeableCard
                      key={current.ticker}
                      busy={busy}
                      onSwipe={swipe}
                      onSwipeStart={() => setSwipeScrollEnabled(false)}
                      onSwipeEnd={() => setSwipeScrollEnabled(true)}
                    >
                      <CompanyCard card={current} showNews onLinkError={setError} />
                    </SwipeableCard>
                    <Action label="Share" onPress={() => openShare(current)} />
                    <View style={styles.circles}>
                      <Pressable
                        style={[styles.passBtn, busy ? styles.disabled : null]}
                        onPress={() => swipe("dislike")}
                        disabled={busy}
                        accessibilityRole="button"
                        accessibilityLabel="Pass"
                      >
                        <Text style={styles.passGlyph}>✕</Text>
                      </Pressable>
                      <Pressable
                        style={[styles.likeBtn, busy ? styles.disabled : null]}
                        onPress={() => swipe("like")}
                        disabled={busy}
                        accessibilityRole="button"
                        accessibilityLabel="Like"
                      >
                        <Text style={styles.likeGlyph}>♥</Text>
                      </Pressable>
                    </View>
                  </View>
                ) : null}
              </View>
            ) : null}

            {ready && screen === "categories" ? (
              <View>
                <Text style={styles.heading}>Categories</Text>
                <View style={{ flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 8 }}>
                  <TextInput
                    value={categoryQuery}
                    onChangeText={setCategoryQuery}
                    placeholder="Search interests..."
                    placeholderTextColor={colors.muted}
                    accessibilityLabel="Search interests"
                    autoCorrect={false}
                    autoCapitalize="none"
                    style={styles.categorySearch}
                  />
                  {categoryQuery ? (
                    <Pressable onPress={() => setCategoryQuery("")} accessibilityRole="button" accessibilityLabel="Clear search">
                      <Text style={{ color: colors.secondary, fontWeight: "700" }}>Clear</Text>
                    </Pressable>
                  ) : null}
                </View>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingVertical: 4 }}>
                  <Pressable
                    onPress={() => {
                      setCategoryGroup("");
                      setCategoryPill("");
                    }}
                    accessibilityRole="button"
                    accessibilityState={{ selected: !categoryGroup && !categoryPill }}
                    style={[styles.themeChip, !categoryGroup && !categoryPill ? styles.themeChipOn : null]}
                  >
                    <Text style={styles.themeChipText}>All</Text>
                  </Pressable>
                  {CANONICAL_INTERESTS.map((interest) => {
                    const group = groupsOf(pillCatalog).find((item) => item.slug === interest.id);
                    const on = categoryGroup === interest.id && !categoryPill;
                    return (
                      <Pressable
                        key={interest.id}
                        onPress={() => {
                          setCategoryGroup(interest.id);
                          setCategoryPill("");
                        }}
                        accessibilityRole="button"
                        accessibilityState={{ selected: on }}
                        style={[styles.themeChip, on ? styles.themeChipOn : null]}
                      >
                        <Text style={styles.themeChipText}>
                          {group && group.emoji ? `${group.emoji} ` : ""}{group ? group.label : interest.label}
                        </Text>
                      </Pressable>
                    );
                  })}
                </ScrollView>
                {childPills.length > 0 ? (
                  <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingVertical: 4 }}>
                    {childPills.map((pill) => {
                      const on = categoryPill === pill.slug;
                      return (
                        <Pressable
                          key={pill.slug}
                          onPress={() => {
                            if (on) {
                              setCategoryPill("");
                              return;
                            }
                            setCategoryPill(pill.slug);
                            if (pill.group) setCategoryGroup(pill.group);
                          }}
                          accessibilityRole="button"
                          accessibilityState={{ selected: on }}
                          style={[styles.themeChip, on ? styles.themeChipOn : null]}
                        >
                          <Text style={styles.themeChipText}>
                            {pill.emoji ? `${pill.emoji} ` : ""}{pill.label}
                          </Text>
                        </Pressable>
                      );
                    })}
                  </ScrollView>
                ) : null}
                <CollectionsSection
                  data={collections}
                  loading={collectionsLoading}
                  error={collectionsError}
                  cardsError={false}
                  onRetry={retryCollections}
                  styles={styles}
                  onLinkError={setError}
                />
              </View>
            ) : null}

            {ready && userId ? (
              <View style={screen === "discover" ? undefined : { display: "none" }}>
                <DiscoverScreen
                  userId={userId}
                  appearance={appearance}
                  brokerId={brokerId}
                  onLinkError={setError}
                  active={screen === "discover"}
                  likedTickers={matches.map((match) => match.ticker)}
                  onLiked={onDiscoverLiked}
                  onShare={openShare}
                  renderCard={(card) => (
                    <CompanyCard card={card} showNews onLinkError={setError} />
                  )}
                />
              </View>
            ) : null}

            {ready && screen === "matches" ? (
              <View>
                <Text style={styles.heading}>Matches</Text>
                <View style={styles.segment} accessibilityRole="tablist">
                  <Pressable
                    onPress={() => setMatchesPane("saved")}
                    style={[styles.segmentBtn, matchesPane === "saved" ? styles.switchBtnOn : null]}
                    accessibilityRole="button"
                    accessibilityState={{ selected: matchesPane === "saved" }}
                  >
                    <Text style={[styles.switchText, matchesPane === "saved" ? styles.switchTextOn : null]}>Saved</Text>
                  </Pressable>
                  <Pressable
                    onPress={() => setMatchesPane("updates")}
                    style={[styles.segmentBtn, matchesPane === "updates" ? styles.switchBtnOn : null]}
                    accessibilityRole="button"
                    accessibilityState={{ selected: matchesPane === "updates" }}
                  >
                    <Text style={[styles.switchText, matchesPane === "updates" ? styles.switchTextOn : null]}>
                      {updatesNavLabel(unseenCount)}
                    </Text>
                  </Pressable>
                </View>
                {matchesPane === "saved" ? (
                  <View>
                    <BrokerPicker brokerId={brokerId} appearance={appearance} onChange={chooseBroker} />
                    {loading ? <Text style={styles.body}>Loading matches...</Text> : null}
                    {!loading && screenLoadError ? (
                      <View style={styles.state}>
                        <Text style={styles.body}>{screenLoadError}</Text>
                        <Action label="Try again" primary onPress={retryLoad} />
                      </View>
                    ) : null}
                    {!loading && !screenLoadError && matches.length === 0 ? (
                      <View style={styles.state}>
                        <Text style={styles.body}>No matches yet. Swipe right or press Like to save a company here.</Text>
                        <Action label="Start swiping" primary onPress={() => openScreen("swipe")} />
                      </View>
                    ) : null}
                    {!screenLoadError ? matches.map((match) => (
                      <View key={match.ticker} style={{ marginTop: 16 }}>
                        <CompanyCard
                          card={match}
                          showNews={Boolean(match && (match.news_status === "none" || newsViewModel(match)))}
                          showQuarter={false}
                          onLinkError={setError}
                          compactBadges
                        >
                          <Action label="Share" onPress={() => openShare(match)} />
                          <BrokerOpenButton
                            brokerId={brokerId}
                            ticker={match.ticker}
                            appearance={appearance}
                            onError={setError}
                          />
                          <Action
                            label="Unlike"
                            onPress={() => unlikeMatch(match.ticker)}
                            disabled={unliking === match.ticker}
                          />
                        </CompanyCard>
                      </View>
                    )) : null}
                  </View>
                ) : (
                  <View>
                    {updatesLoading ? <Text style={styles.body}>Loading updates...</Text> : null}
                    {!updatesLoading && screenLoadError ? (
                      <View style={styles.state}>
                        <Text style={styles.body}>{screenLoadError}</Text>
                        <Action label="Try again" primary onPress={retryLoad} />
                      </View>
                    ) : null}
                    {!updatesLoading && !screenLoadError ? (
                      <UpdatesFeed
                        updates={updates}
                        alerts={alerts}
                        hasLikes={hasLikes}
                        digest={digest}
                        filings={filings}
                        helpers={helpers}
                        styles={styles}
                        onLinkError={setError}
                        emptyAction={{ label: "Start swiping", onPress: () => openScreen("swipe") }}
                      />
                    ) : null}
                  </View>
                )}
              </View>
            ) : null}

            {ready && screen === "social" ? (
              <SocialScreen
                status={accountStatus}
                profile={socialProfile}
                brokerId={brokerId}
                appearance={appearance}
                onOpenProfile={() => openScreen("profile")}
                onShare={openShare}
                onRetry={() => setSessionEpoch((value) => value + 1)}
                onLinkError={setError}
              />
            ) : null}

            {ready && screen === "profile" ? (
              <View>
                <Text style={styles.heading}>Profile</Text>
                <AccountCard
                  userId={userId}
                  profile={socialProfile}
                  status={accountStatus}
                  appearance={appearance}
                  onClaimed={(result) => acceptSocialSession(result, false)}
                  onSignedIn={(result) => acceptSocialSession(result, true)}
                  onSignedOut={onSignedOut}
                  onProfile={setSocialProfile}
                  onRetry={() => setSessionEpoch((value) => value + 1)}
                />
                <Text style={styles.profileLabel}>Interests</Text>
                <Text style={styles.subtitle}>These are the interests in your deck. Save to update the companies you see.</Text>
                <InterestPillPicker groups={pillCatalog} selected={interestDraft} onChange={updateDraft} colors={colors} />
                <Action label="Save interests" primary onPress={saveInterests} disabled={busy} />
                <Text style={styles.profileLabel}>Appearance</Text>
                <ThemeSwitcher mode={themeMode} onChange={chooseTheme} />
                <Text style={styles.profileLabel}>Calm Alerts</Text>
                <Pressable
                  onPress={() => setAlertsOpen(true)}
                  style={styles.alertsEntry}
                  accessibilityRole="button"
                  accessibilityLabel={ALERTS_ENTRY_LABEL}
                  hitSlop={8}
                >
                  <Text style={styles.alertsEntryText}>{ALERTS_ENTRY_LABEL}</Text>
                </Pressable>
                <Text style={styles.profileLabel}>Preferred Broker</Text>
                <BrokerPicker brokerId={brokerId} appearance={appearance} onChange={chooseBroker} />
                <Pressable style={styles.reset} onPress={askReset} accessibilityRole="button">
                  <Text style={styles.resetText}>Start over</Text>
                </Pressable>
              </View>
            ) : null}
          </ScrollView>
          {ready && userId && menuOpen ? (
            <View style={styles.sidebarRoot}>
              <Pressable
                style={styles.sidebarBackdrop}
                onPress={() => setMenuOpen(false)}
                accessibilityRole="button"
                accessibilityLabel="Close menu"
              />
              <View style={styles.sidebar}>
                <SidebarButton label="Swipe" selected={screen === "swipe"} onPress={() => openScreen("swipe")} />
                <SidebarButton label="Discover" selected={screen === "discover"} onPress={() => openScreen("discover")} />
                <SidebarButton label="Categories" selected={screen === "categories"} onPress={() => openScreen("categories")} />
                <SidebarButton label="Matches" selected={screen === "matches"} onPress={() => openScreen("matches")} />
                <SidebarButton label={SOCIAL_COPY.screenTitle} selected={screen === "social"} onPress={() => openScreen("social")} />
                <SidebarButton label="Profile" selected={screen === "profile"} onPress={() => openScreen("profile")} />
              </View>
            </View>
          ) : null}
          <ShareSheet
            stock={shareStock}
            problem={shareProblem}
            signedIn={accountStatus === "ready" && Boolean(socialProfile && socialProfile.handle)}
            appearance={appearance}
            onClose={closeShare}
            onOpenProfile={openProfileFromShare}
          />
          <CalmAlerts
            open={alertsOpen}
            userId={userId}
            appearance={appearance}
            onClose={() => setAlertsOpen(false)}
          />
        </SafeAreaView>
      </SafeAreaProvider>
    </ThemeContext.Provider>
  );
}

function ThemeSwitcher({ mode, onChange }) {
  const { styles } = useTheme();
  return (
    <View style={styles.switcher} accessibilityRole="tablist">
      {THEME_OPTIONS.map((option) => {
        const selected = mode === option.id;
        return (
          <Pressable
            key={option.id}
            onPress={() => onChange(option.id)}
            style={[styles.switchBtn, selected ? styles.switchBtnOn : null]}
            accessibilityRole="button"
            accessibilityState={{ selected }}
          >
            <Text style={[styles.switchText, selected ? styles.switchTextOn : null]}>{option.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

function SidebarButton({ label, selected, onPress }) {
  const { styles } = useTheme();
  return (
    <Pressable
      style={[styles.sidebarItem, selected ? styles.sidebarItemOn : null]}
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected }}
    >
      <Text style={[styles.sidebarItemText, selected ? styles.sidebarItemTextOn : null]}>{label}</Text>
    </Pressable>
  );
}

function Action({ label, onPress, disabled, primary, fill }) {
  const { styles } = useTheme();
  return (
    <Pressable
      style={[
        styles.actionBtn,
        fill ? styles.actionFill : null,
        primary ? styles.primaryBtn : styles.secondaryBtn,
        disabled ? styles.disabled : null,
      ]}
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
    >
      <Text style={primary ? styles.primaryBtnText : styles.secondaryBtnText} numberOfLines={1}>
        {label}
      </Text>
    </Pressable>
  );
}
