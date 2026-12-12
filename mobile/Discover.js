import { useEffect, useMemo, useRef, useState } from "react";
import { CameraView, useCameraPermissions } from "expo-camera";
import { Image, Linking, Modal, Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { BrokerOpenButton } from "./BrokerControls";
import { discoverBarcode, discoverSearch, likeCompany } from "./api";
import { DEFAULT_BROKER_ID, isPublicDiscoverMatch } from "./brokers";
import { stockPreviewFrom } from "./socialView";
import { PRICE_UNAVAILABLE, priceLine, safeLogoUrl } from "./cardText";
import {
  DISCOVER_COPY,
  barcodeResultModel,
  barcodeValidationMessage,
  blankQueryMessage,
  discoverErrorMessage,
  discoverLikeHints,
  normalizeBarcode,
  searchResultModel,
} from "./discoverView";
import { APPEARANCE, priceChangeColor } from "./theme";

const COPY = DISCOVER_COPY;

function badgeColors(colors, state) {
  if (state === "catalog_public") return { bg: colors.moneyBg, text: colors.moneyKicker };
  if (state === "other_public") return { bg: colors.goodBg, text: colors.goodKicker };
  if (state === "private") return { bg: colors.card, text: colors.secondary, border: colors.cardBorder };
  return { bg: colors.watchBg, text: colors.watchKicker };
}

function createStyles(colors) {
  return StyleSheet.create({
    block: { marginTop: 4 },
    title: { fontSize: 22, fontWeight: "700", color: colors.text, marginTop: 12, marginBottom: 8 },
    subtitle: { fontSize: 16, color: colors.secondary, marginBottom: 8, lineHeight: 22 },
    label: { fontSize: 13, fontWeight: "700", color: colors.secondary, marginBottom: 6, marginTop: 8 },
    row: { flexDirection: "row", gap: 8, alignItems: "center" },
    input: {
      flex: 1,
      minWidth: 0,
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      color: colors.text,
      borderRadius: 10,
      paddingHorizontal: 12,
      paddingVertical: 10,
      fontSize: 16,
    },
    primary: {
      backgroundColor: colors.likeBg,
      borderRadius: 10,
      paddingVertical: 10,
      paddingHorizontal: 12,
      alignItems: "center",
      marginTop: 8,
    },
    primaryText: { color: colors.likeText, fontSize: 16, fontWeight: "700" },
    quiet: {
      backgroundColor: colors.card,
      borderWidth: 1,
      borderColor: colors.cardBorder,
      borderRadius: 10,
      paddingVertical: 10,
      paddingHorizontal: 12,
      alignItems: "center",
      marginTop: 8,
    },
    quietText: { color: colors.text, fontSize: 16, fontWeight: "600" },
    liked: {
      backgroundColor: colors.goodBg,
      borderWidth: 1,
      borderColor: colors.goodBorder,
      borderRadius: 10,
      paddingVertical: 10,
      paddingHorizontal: 12,
      alignItems: "center",
      marginTop: 8,
    },
    likedText: { color: colors.goodKicker, fontSize: 16, fontWeight: "700" },
    inlineBtn: { borderRadius: 10, paddingVertical: 10, paddingHorizontal: 12, alignItems: "center" },
    chips: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginBottom: 8 },
    chip: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      borderRadius: 999,
      paddingHorizontal: 12,
      paddingVertical: 6,
    },
    chipText: { color: colors.text, fontSize: 13, fontWeight: "600" },
    linkBtn: { alignSelf: "flex-start", paddingVertical: 8 },
    linkText: { color: colors.link, fontSize: 16, fontWeight: "700" },
    panel: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      borderRadius: 16,
      padding: 12,
      marginTop: 4,
      marginBottom: 8,
    },
    helper: { color: colors.secondary, fontSize: 13, marginTop: 8, lineHeight: 18 },
    body: { color: colors.text, fontSize: 16, lineHeight: 22, marginTop: 8 },
    error: { color: colors.error, fontWeight: "700", fontSize: 16, marginTop: 8 },
    result: { marginTop: 16 },
    badge: { alignSelf: "flex-start", borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4 },
    badgeText: { fontSize: 12, fontWeight: "700" },
    ownership: { color: colors.text, fontSize: 16, fontWeight: "700", lineHeight: 22, marginTop: 8 },
    discoverHead: {
      flexDirection: "row",
      alignItems: "flex-start",
      gap: 10,
      marginTop: 8,
      marginBottom: 8,
    },
    discoverHeadCopy: { flex: 1, minWidth: 0 },
    headTitle: { color: colors.text, fontSize: 16, fontWeight: "700", lineHeight: 22 },
    discoverMonogram: {
      width: 36,
      height: 36,
      borderRadius: 11,
      backgroundColor: "#FFFFFF",
      borderWidth: 1,
      borderColor: colors.cardBorder,
      alignItems: "center",
      justifyContent: "center",
    },
    discoverMonogramText: { color: "#1A1714", fontSize: 16, fontWeight: "700" },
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
    discoverQuote: { marginTop: 4, fontSize: 13, fontWeight: "700", lineHeight: 18 },
    scanned: { color: colors.secondary, fontSize: 14, marginTop: 4 },
    callout: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.switchBg,
      borderRadius: 14,
      padding: 12,
      marginTop: 10,
    },
    calloutTitle: { color: colors.text, fontSize: 14, fontWeight: "700", marginBottom: 4 },
    calloutBody: { color: colors.secondary, fontSize: 14, lineHeight: 20 },
    cardGap: { marginTop: 10 },
    actions: { flexDirection: "row", gap: 8, marginTop: 4 },
    actionFill: { flex: 1 },
    modal: { flex: 1, backgroundColor: colors.canvas },
    modalTitle: { fontSize: 22, fontWeight: "700", color: colors.text, paddingHorizontal: 16, paddingTop: 8 },
    cameraWrap: {
      flex: 1,
      margin: 16,
      borderRadius: 24,
      overflow: "hidden",
      backgroundColor: "#000000",
    },
    camera: { flex: 1 },
    finder: {
      position: "absolute",
      left: "10%",
      right: "10%",
      top: "28%",
      height: "28%",
      borderWidth: 2,
      borderColor: "#FFFFFF",
      borderRadius: 16,
    },
    hint: { color: colors.secondary, fontSize: 14, lineHeight: 20, paddingHorizontal: 16 },
    modalActions: { flexDirection: "row", gap: 8, padding: 16 },
  });
}

function textOf(value) {
  return typeof value === "string" ? value.trim() : "";
}

function hasOwn(obj, key) {
  return Object.prototype.hasOwnProperty.call(obj, key);
}

function discoverMarkName(result) {
  if (!result || typeof result !== "object") return "";
  return textOf(result.brand_name)
    || textOf(result.brandName)
    || textOf(result.parent_name)
    || textOf(result.parentName);
}

function discoverMonogramLetter(result) {
  const letter = discoverMarkName(result).charAt(0).toUpperCase();
  return letter || "?";
}

// http(s) only. A failed load is remembered per brand and URL, so a new
// brand or a new URL is tried again and unsafe schemes stay on the monogram.
function discoverLogoSrc(result, failed) {
  const safe = safeLogoUrl(result && result.logo_url);
  if (!safe) return "";
  const brand = discoverMarkName(result);
  if (
    failed
    && typeof failed === "object"
    && failed.url === safe
    && failed.brand === brand
  ) {
    return "";
  }
  return safe;
}

function resolveDiscoverSource(item, raw) {
  const extra = item && typeof item === "object" ? item : {};
  const source = raw && typeof raw === "object" ? raw : {};
  return {
    state: textOf(extra.state) || textOf(source.state),
    logo_url: hasOwn(source, "logo_url") ? source.logo_url : extra.logo_url,
    brand_name: textOf(source.brand_name) || textOf(extra.brand_name) || textOf(extra.brandName),
    parent_name: textOf(source.parent_name) || textOf(extra.parent_name) || textOf(extra.parentName),
    ticker: textOf(source.ticker) || textOf(extra.ticker),
    current_price: hasOwn(source, "current_price") ? source.current_price : extra.current_price,
    price_change_percent: hasOwn(source, "price_change_percent")
      ? source.price_change_percent
      : extra.price_change_percent,
  };
}

function discoverQuoteText(result) {
  if (!result || result.state !== "other_public") return "";
  if (result.current_price == null || result.price_change_percent == null) return "";
  const line = priceLine({
    current_price: result.current_price,
    price_change_percent: result.price_change_percent,
  });
  if (!line || line === PRICE_UNAVAILABLE) return "";
  return line;
}

// Night uses the deck's price colors. Day's price yellow is for the dark
// hero, so the cream canvas uses the since-liked up/down ink instead.
function discoverQuoteColor(appearance, percent) {
  const down = typeof percent === "number" && Number.isFinite(percent) && percent < 0;
  if (appearance === "night") return priceChangeColor("night", percent);
  return down ? APPEARANCE.day.sinceDownText : APPEARANCE.day.sinceUpText;
}

function payloadResults(payload, origin) {
  if (!payload || typeof payload !== "object") return [];
  if (origin === "barcode") {
    return payload.result && typeof payload.result === "object" ? [payload.result] : [];
  }
  return Array.isArray(payload.results) ? payload.results : [];
}

function CompanyMark({ result, failed = null, styles }) {
  const [errored, setErrored] = useState(null);
  const broken = errored || failed;
  const src = discoverLogoSrc(result, broken);
  const brand = discoverMarkName(result);
  if (!src) {
    return (
      <View style={styles.discoverMonogram}>
        <Text style={styles.discoverMonogramText}>{discoverMonogramLetter(result)}</Text>
      </View>
    );
  }
  return (
    <View style={styles.logoBadge}>
      <Image
        source={{ uri: src }}
        accessibilityLabel={brand ? `${brand} logo` : undefined}
        resizeMode="contain"
        onError={() => setErrored({ brand, url: src })}
        style={styles.logoImage}
      />
    </View>
  );
}

function ManualBarcode({ value, onChange, onSubmit, error, colors, styles, busy }) {
  return (
    <View style={styles.panel}>
      <Text style={styles.label}>{COPY.scanner.manualEntryHeading}</Text>
      <View style={styles.row}>
        <TextInput
          value={value}
          onChangeText={onChange}
          placeholder={COPY.scanner.manualEntryPlaceholder}
          placeholderTextColor={colors.muted}
          keyboardType="number-pad"
          autoCorrect={false}
          onSubmitEditing={onSubmit}
          style={styles.input}
        />
      </View>
      <Text style={styles.helper}>{COPY.scanner.manualEntryHelper}</Text>
      {error ? <Text style={styles.error}>{error}</Text> : null}
      <Pressable
        onPress={onSubmit}
        disabled={busy}
        accessibilityRole="button"
        style={[styles.primary, busy ? { opacity: 0.55 } : null]}
      >
        <Text style={styles.primaryText}>{COPY.scanner.manualEntryButton}</Text>
      </Pressable>
    </View>
  );
}

export function DiscoverResults({
  model,
  results,
  appearance = "day",
  brokerId = DEFAULT_BROKER_ID,
  renderCard,
  onLike,
  onSearchAnother,
  onSearchBrand,
  onTryAgain,
  onScanAnother,
  likingTicker,
  onLinkError,
  onShare,
  colors,
  styles,
}) {
  if (!model) return null;
  if (model.kind === "not_found") {
    const tone = badgeColors(colors, "not_found");
    return (
      <View style={styles.result}>
        <View style={[styles.badge, { backgroundColor: tone.bg }]}>
          <Text style={[styles.badgeText, { color: tone.text }]}>{model.badge}</Text>
        </View>
        <Text style={styles.body}>{model.title}</Text>
        {model.body ? <Text style={styles.helper}>{model.body}</Text> : null}
        {model.searchBrandLabel || model.tryAgainLabel || model.scanAnotherLabel ? (
          <View style={styles.actions}>
            {model.searchBrandLabel ? (
              <Pressable onPress={() => onSearchBrand(model.scannedBrand)} accessibilityRole="button" style={[styles.primary, styles.actionFill, { marginTop: 0 }]}>
                <Text style={styles.primaryText}>{model.searchBrandLabel}</Text>
              </Pressable>
            ) : null}
            {model.tryAgainLabel ? (
              <Pressable onPress={onTryAgain} accessibilityRole="button" style={[styles.quiet, styles.actionFill, { marginTop: 0 }]}>
                <Text style={styles.quietText}>{model.tryAgainLabel}</Text>
              </Pressable>
            ) : null}
            {model.scanAnotherLabel ? (
              <Pressable onPress={onScanAnother} accessibilityRole="button" style={[styles.quiet, styles.actionFill, { marginTop: 0 }]}>
                <Text style={styles.quietText}>{model.scanAnotherLabel}</Text>
              </Pressable>
            ) : null}
          </View>
        ) : null}
      </View>
    );
  }
  return (
    <View>
      {model.items.map((item, index) => {
        const tone = badgeColors(colors, item.state);
        const source = resolveDiscoverSource(item, Array.isArray(results) ? results[index] : undefined);
        const marked = item.state === "private" || item.state === "other_public";
        const quote = marked ? discoverQuoteText(source) : "";
        const title = item.ownershipLine || discoverMarkName(source);
        const preview = isPublicDiscoverMatch(item) ? stockPreviewFrom(item.card, source, item) : null;
        return (
          <View key={`${item.state}-${item.ticker || item.brandName}-${index}`} style={styles.result}>
            <View style={[styles.badge, { backgroundColor: tone.bg, borderWidth: tone.border ? 1 : 0, borderColor: tone.border }]}>
              <Text style={[styles.badgeText, { color: tone.text }]}>{item.badge}</Text>
            </View>
            {marked ? (
              <View style={styles.discoverHead}>
                <CompanyMark result={source} styles={styles} />
                {title || quote ? (
                  <View style={styles.discoverHeadCopy}>
                    {title ? <Text style={styles.headTitle}>{title}</Text> : null}
                    {quote ? (
                      <Text style={[styles.discoverQuote, { color: discoverQuoteColor(appearance, source.price_change_percent) }]}>
                        {quote}
                      </Text>
                    ) : null}
                  </View>
                ) : null}
              </View>
            ) : (
              item.ownershipLine ? <Text style={styles.ownership}>{item.ownershipLine}</Text> : null
            )}
            {item.scannedLine ? <Text style={styles.scanned}>{item.scannedLine}</Text> : null}
            {item.explanation ? <Text style={styles.body}>{item.explanation}</Text> : null}
            {item.helper ? <Text style={styles.helper}>{item.helper}</Text> : null}
            {item.alreadyMatchedNote ? <Text style={styles.helper}>{item.alreadyMatchedNote}</Text> : null}
            {item.privateCallout ? (
              <View style={styles.callout}>
                <Text style={styles.calloutTitle}>{item.privateCallout.heading}</Text>
                <Text style={styles.calloutBody}>{item.privateCallout.body}</Text>
              </View>
            ) : null}
            {item.card && renderCard ? <View style={styles.cardGap}>{renderCard(item.card)}</View> : null}
            {item.showLike ? (
              <Pressable
                onPress={() => onLike(item, source)}
                disabled={item.alreadyLiked || likingTicker === item.ticker}
                accessibilityRole="button"
                style={item.alreadyLiked ? styles.liked : styles.primary}
              >
                <Text style={item.alreadyLiked ? styles.likedText : styles.primaryText}>{item.likeLabel}</Text>
              </Pressable>
            ) : null}
            {preview ? (
              <Pressable
                onPress={() => onShare && onShare(preview)}
                accessibilityRole="button"
                accessibilityLabel="Share"
                style={styles.quiet}
              >
                <Text style={styles.quietText}>Share</Text>
              </Pressable>
            ) : null}
            {isPublicDiscoverMatch(item) ? (
              <BrokerOpenButton
                brokerId={brokerId}
                ticker={item.ticker}
                appearance={appearance}
                onError={onLinkError}
              />
            ) : null}
            {item.actionLabel ? (
              <Pressable onPress={onSearchAnother} accessibilityRole="button" style={styles.quiet}>
                <Text style={styles.quietText}>{item.actionLabel}</Text>
              </Pressable>
            ) : null}
          </View>
        );
      })}
    </View>
  );
}

export default function DiscoverScreen({
  userId,
  likedTickers = [],
  onLiked,
  renderCard,
  appearance = "day",
  brokerId = DEFAULT_BROKER_ID,
  onLinkError,
  onShare,
  active = true,
}) {
  const colors = APPEARANCE[appearance === "night" ? "night" : "day"];
  const styles = useMemo(() => createStyles(colors), [appearance]);
  const [permission, requestPermission] = useCameraPermissions();
  const [query, setQuery] = useState("");
  const [barcodeInput, setBarcodeInput] = useState("");
  const [manualOpen, setManualOpen] = useState(false);
  const [barcodeError, setBarcodeError] = useState("");
  const [status, setStatus] = useState("idle");
  const [errorMessage, setErrorMessage] = useState("");
  const [likeError, setLikeError] = useState("");
  const [payload, setPayload] = useState(null);
  const [origin, setOrigin] = useState("");
  const [lastAction, setLastAction] = useState(null);
  const [localLiked, setLocalLiked] = useState([]);
  const [revoked, setRevoked] = useState([]);
  const [likingTicker, setLikingTicker] = useState("");
  const [scannerOpen, setScannerOpen] = useState(false);
  const [torch, setTorch] = useState(false);
  const [acceptingScan, setAcceptingScan] = useState(true);
  const generation = useRef(0);
  const scanLock = useRef(false);
  const seenMatches = useRef(false);
  const prevMatches = useRef([]);
  const likedKey = Array.isArray(likedTickers) ? likedTickers.join("\n") : "";

  useEffect(() => {
    if (!active && scannerOpen) setScannerOpen(false);
  }, [active, scannerOpen]);

  useEffect(() => {
    const next = Array.isArray(likedTickers)
      ? likedTickers.filter((ticker) => typeof ticker === "string" && ticker)
      : [];
    if (!seenMatches.current) {
      seenMatches.current = true;
      prevMatches.current = next;
      return;
    }
    const prev = prevMatches.current;
    prevMatches.current = next;
    const nextSet = new Set(next);
    const dropped = prev.filter((ticker) => !nextSet.has(ticker));
    setRevoked((old) => {
      const kept = old.filter((ticker) => !nextSet.has(ticker));
      for (const ticker of dropped) {
        if (!kept.includes(ticker)) kept.push(ticker);
      }
      return kept;
    });
    setLocalLiked((old) => old.filter((ticker) => nextSet.has(ticker)));
  }, [likedKey]);

  const likeFlags = useMemo(() => ({
    likedTickers: Array.isArray(likedTickers) ? likedTickers : [],
    localTickers: localLiked,
    revokedTickers: revoked,
  }), [likedKey, localLiked, revoked]);

  const model = useMemo(() => {
    if (!payload) return null;
    if (origin === "barcode") return barcodeResultModel(payload, likeFlags);
    return searchResultModel(payload, likeFlags);
  }, [payload, origin, likeFlags]);

  const busy = status === "searching" || status === "checking";

  async function runSearch(text) {
    const local = blankQueryMessage(text);
    if (local) {
      generation.current += 1;
      setStatus("error");
      setErrorMessage(local);
      setPayload(null);
      setOrigin("search");
      setLikeError("");
      setLastAction(null);
      return;
    }
    const nextQuery = String(text).trim();
    setQuery(nextQuery);
    const id = ++generation.current;
    setStatus("searching");
    setErrorMessage("");
    setBarcodeError("");
    setLikeError("");
    setPayload(null);
    setOrigin("search");
    setLastAction({ type: "search", query: nextQuery });
    try {
      const data = await discoverSearch(nextQuery, userId);
      if (id !== generation.current) return;
      setPayload(data);
      setStatus("ready");
    } catch (err) {
      if (id !== generation.current) return;
      setStatus("error");
      setErrorMessage(discoverErrorMessage(err));
    }
  }

  async function runBarcode(raw) {
    const message = barcodeValidationMessage(raw);
    if (message) {
      setBarcodeError(message);
      return;
    }
    const code = normalizeBarcode(raw);
    setBarcodeInput(code);
    setBarcodeError("");
    const id = ++generation.current;
    setStatus("checking");
    setErrorMessage("");
    setLikeError("");
    setPayload(null);
    setOrigin("barcode");
    setLastAction({ type: "barcode", code });
    try {
      const data = await discoverBarcode(code, userId);
      if (id !== generation.current) return;
      setPayload(data);
      setStatus("ready");
    } catch (err) {
      if (id !== generation.current) return;
      setStatus("error");
      setErrorMessage(discoverErrorMessage(err));
    }
  }

  function clearAll() {
    generation.current += 1;
    setQuery("");
    setBarcodeInput("");
    setBarcodeError("");
    setPayload(null);
    setOrigin("");
    setStatus("idle");
    setErrorMessage("");
    setLikeError("");
    setLastAction(null);
  }

  function searchAnother() {
    generation.current += 1;
    setQuery("");
    setPayload(null);
    setOrigin("");
    setStatus("idle");
    setErrorMessage("");
    setLikeError("");
    setLastAction(null);
  }

  function searchBrand(brand) {
    const next = typeof brand === "string" ? brand : "";
    setQuery(next);
    setScannerOpen(false);
    setManualOpen(false);
    runSearch(next);
  }

  function openScanner() {
    scanLock.current = false;
    setAcceptingScan(true);
    setTorch(false);
    setScannerOpen(true);
  }

  function closeScanner() {
    scanLock.current = false;
    setAcceptingScan(true);
    setTorch(false);
    setScannerOpen(false);
  }

  function onBarcodeScanned(result) {
    if (scanLock.current) return;
    const code = normalizeBarcode(result && result.data);
    if (!code) return;
    scanLock.current = true;
    setAcceptingScan(false);
    setScannerOpen(false);
    setTorch(false);
    runBarcode(code);
  }

  function retry() {
    if (!lastAction) return;
    if (lastAction.type === "barcode") runBarcode(lastAction.code);
    else runSearch(lastAction.query);
  }

  async function like(item, source) {
    if (!item || !item.ticker || item.alreadyLiked || likingTicker) return;
    setLikingTicker(item.ticker);
    setLikeError("");
    try {
      const hints = discoverLikeHints({
        ...(item.card && typeof item.card === "object" ? item.card : {}),
        company_name: item.companyName,
        parent_name: (source && source.parent_name) || item.parentName,
        logo_url: source && source.logo_url,
        logoUrl: item.logoUrl,
        current_price: source && source.current_price,
        currentPrice: item.currentPrice,
        price_change_percent: source && source.price_change_percent,
        priceChangePercent: item.priceChangePercent,
        short_description: item.shortDescription,
        explanation: item.explanation,
      });
      await likeCompany(userId, item.ticker, "discover", hints);
      setLocalLiked((prev) => (prev.includes(item.ticker) ? prev : [...prev, item.ticker]));
      setRevoked((prev) => prev.filter((ticker) => ticker !== item.ticker));
      const preview = item.card && typeof item.card === "object" ? item.card : {
        ticker: item.ticker,
        company_name: hints.company_name || item.brandName || item.ticker,
        logo_url: hints.logo_url ?? null,
        current_price: hints.current_price ?? null,
        price_change_percent: hints.price_change_percent ?? null,
        short_description: hints.short_description ?? null,
        is_curated: false,
        interest: "Discover",
        why_line: "Saved from Discover",
        price_available: hints.current_price != null && hints.price_change_percent != null,
        news_available: false,
        news_status: "unavailable",
      };
      if (onLiked) await onLiked(preview);
    } catch (_err) {
      setLikeError(COPY.errors.likeFailed);
    } finally {
      setLikingTicker("");
    }
  }

  const cameraGranted = Boolean(permission && permission.granted);
  const canAsk = !permission || permission.canAskAgain !== false;

  return (
    <View style={styles.block}>
      <Text style={styles.title}>{COPY.screen.title}</Text>
      <Text style={styles.subtitle}>{COPY.screen.subtitle}</Text>
      <Text style={styles.label}>{COPY.screen.searchLabel}</Text>
      <View style={styles.row}>
        <TextInput
          value={query}
          onChangeText={setQuery}
          placeholder={COPY.screen.searchPlaceholder}
          placeholderTextColor={colors.muted}
          autoCorrect={false}
          autoCapitalize="none"
          returnKeyType="search"
          onSubmitEditing={() => runSearch(query)}
          style={styles.input}
        />
      </View>
      <View style={styles.actions}>
        <Pressable
          onPress={() => runSearch(query)}
          disabled={busy}
          accessibilityRole="button"
          style={[styles.primary, styles.actionFill, busy ? { opacity: 0.55 } : null]}
        >
          <Text style={styles.primaryText}>{COPY.screen.searchButton}</Text>
        </Pressable>
        <Pressable onPress={clearAll} accessibilityRole="button" style={[styles.quiet, styles.actionFill]}>
          <Text style={styles.quietText}>{COPY.screen.clearButton}</Text>
        </Pressable>
      </View>
      <Text style={styles.label}>{COPY.screen.quickExamplesHeading}</Text>
      <View style={styles.chips}>
        {COPY.screen.quickExamples.map((example) => (
          <Pressable key={example} onPress={() => runSearch(example)} disabled={busy} accessibilityRole="button" style={styles.chip}>
            <Text style={styles.chipText}>{example}</Text>
          </Pressable>
        ))}
      </View>
      <Pressable onPress={openScanner} accessibilityRole="button" style={styles.primary}>
        <Text style={styles.primaryText}>{COPY.screen.scanCtaMobile}</Text>
      </Pressable>
      <Pressable onPress={() => setManualOpen((open) => !open)} accessibilityRole="button" style={styles.linkBtn}>
        <Text style={styles.linkText}>{COPY.screen.scanCtaWeb}</Text>
      </Pressable>
      {manualOpen ? (
        <ManualBarcode
          value={barcodeInput}
          onChange={(value) => {
            setBarcodeInput(value);
            if (barcodeError) setBarcodeError("");
          }}
          onSubmit={() => runBarcode(barcodeInput)}
          error={barcodeError}
          colors={colors}
          styles={styles}
          busy={busy}
        />
      ) : null}
      {status === "idle" ? <Text style={styles.body}>{COPY.screen.emptyPrompt}</Text> : null}
      {status === "searching" ? <Text style={styles.body}>{COPY.screen.searchingLabel}</Text> : null}
      {status === "checking" ? <Text style={styles.body}>{COPY.screen.scanningLookupLabel}</Text> : null}
      {status === "error" && errorMessage ? <Text style={styles.error}>{errorMessage}</Text> : null}
      {status === "error" && lastAction ? (
        <Pressable onPress={retry} accessibilityRole="button" style={styles.quiet}>
          <Text style={styles.quietText}>{COPY.states.notFound.tryAgainButton}</Text>
        </Pressable>
      ) : null}
      {likeError ? <Text style={styles.error}>{likeError}</Text> : null}
      <DiscoverResults
        model={status === "ready" ? model : null}
        results={status === "ready" ? payloadResults(payload, origin) : []}
        appearance={appearance === "night" ? "night" : "day"}
        brokerId={brokerId}
        renderCard={renderCard}
        onLinkError={onLinkError}
        onLike={like}
        onSearchAnother={searchAnother}
        onSearchBrand={searchBrand}
        onTryAgain={retry}
        onScanAnother={openScanner}
        likingTicker={likingTicker}
        onShare={onShare}
        colors={colors}
        styles={styles}
      />
      <Modal visible={scannerOpen} animationType="slide" onRequestClose={closeScanner}>
        <SafeAreaView style={styles.modal} edges={["top", "bottom", "left", "right"]}>
          <Text style={styles.modalTitle}>{COPY.scanner.modalTitle}</Text>
          {cameraGranted ? (
            <View style={styles.cameraWrap}>
              <CameraView
                style={styles.camera}
                facing="back"
                enableTorch={torch}
                barcodeScannerSettings={{ barcodeTypes: ["upc_a", "upc_e", "ean13", "ean8"] }}
                onBarcodeScanned={acceptingScan ? onBarcodeScanned : undefined}
              />
              <View pointerEvents="none" style={styles.finder} />
            </View>
          ) : (
            <View style={{ paddingHorizontal: 16, paddingTop: 12 }}>
              <Text style={styles.title}>{canAsk ? COPY.scanner.permissionTitle : COPY.scanner.permissionDeniedTitle}</Text>
              <Text style={styles.body}>{canAsk ? COPY.scanner.permissionBody : COPY.scanner.permissionDeniedBody}</Text>
              {canAsk ? (
                <Pressable
                  onPress={() => permission && requestPermission()}
                  disabled={!permission}
                  accessibilityRole="button"
                  style={styles.primary}
                >
                  <Text style={styles.primaryText}>{COPY.scanner.permissionAllowButton}</Text>
                </Pressable>
              ) : (
                <Pressable onPress={() => Linking.openSettings()} accessibilityRole="button" style={styles.primary}>
                  <Text style={styles.primaryText}>{COPY.scanner.permissionSettingsButton}</Text>
                </Pressable>
              )}
              {canAsk ? null : (
                <ManualBarcode
                  value={barcodeInput}
                  onChange={(value) => {
                    setBarcodeInput(value);
                    if (barcodeError) setBarcodeError("");
                  }}
                  onSubmit={() => {
                    if (barcodeValidationMessage(barcodeInput)) {
                      runBarcode(barcodeInput);
                      return;
                    }
                    closeScanner();
                    runBarcode(barcodeInput);
                  }}
                  error={barcodeError}
                  colors={colors}
                  styles={styles}
                  busy={busy}
                />
              )}
            </View>
          )}
          {cameraGranted ? (
            <Text style={styles.hint}>{COPY.scanner.frameHint}</Text>
          ) : null}
          {cameraGranted ? <Text style={styles.hint}>{COPY.scanner.supportedFormatsHint}</Text> : null}
          <View style={styles.modalActions}>
            {cameraGranted ? (
              <Pressable onPress={() => setTorch((on) => !on)} accessibilityRole="button" style={[styles.quiet, styles.actionFill, { marginTop: 0 }]}>
                <Text style={styles.quietText}>{torch ? COPY.scanner.torchOffButton : COPY.scanner.torchOnButton}</Text>
              </Pressable>
            ) : null}
            <Pressable onPress={closeScanner} accessibilityRole="button" style={[styles.quiet, styles.actionFill, { marginTop: 0 }]}>
              <Text style={styles.quietText}>{COPY.scanner.closeButton}</Text>
            </Pressable>
          </View>
        </SafeAreaView>
      </Modal>
    </View>
  );
}
