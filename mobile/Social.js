import { useEffect, useMemo, useState } from "react";
import {
  Image,
  Modal,
  Pressable,
  ScrollView,
  Share,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { BrokerOpenButton } from "./BrokerControls";
import {
  acceptFriend,
  declineFriend,
  getFriends,
  getMessages,
  getSocialFeed,
  requestFriend,
  searchUsers,
  sendMessage,
  socialLogin,
  socialLogout,
  socialRegister,
  socialUpdateMe,
} from "./api";
import { companyLogoSrc, priceLine } from "./cardText";
import {
  HANDLE_REQUIRED,
  SOCIAL_COPY,
  SOCIAL_UNAVAILABLE,
  accountForm,
  buildProfileShareText,
  buildStockShareUrl,
  displayHandle,
  feedItems,
  formatRelativeTime,
  friendLists,
  friendReplyBody,
  friendRequestBody,
  messagePayload,
  messageRows,
  messageThreads,
  personLabel,
  profileFromSession,
  profilePatch,
  searchQuery,
  shareCodeGrid,
  shareLinkText,
  socialFailure,
  stockPreviewFrom,
  unreadLabel,
  userSearchResults,
} from "./socialView";
import { APPEARANCE, monogramLetter, priceChangeColor } from "./theme";

function pageOrigin() {
  return "";
}

async function sharePhoneLink(url, title) {
  const message = title && url ? `${title}\n${url}` : (url || title || "");
  if (!message) return "failed";
  try {
    const payload = /^https?:\/\//i.test(url || "") ? { message: title || message, url } : { message };
    const result = await Share.share(payload);
    if (result && result.action === Share.dismissedAction) return "cancelled";
    return "shared";
  } catch (_err) {
    return "failed";
  }
}

function shareStatusText(result) {
  if (result === "shared") return SOCIAL_COPY.shared;
  if (result === "copied") return SOCIAL_COPY.copied;
  if (result === "failed") return "Couldn't share that link. Try again.";
  return "";
}

function LogoMark({ card, styles }) {
  const [failed, setFailed] = useState(null);
  const src = companyLogoSrc(card, failed);
  const ticker = card && typeof card.ticker === "string" ? card.ticker : "";
  if (!src) {
    return (
      <View style={styles.monogram}>
        <Text style={styles.monogramText}>{monogramLetter(card)}</Text>
      </View>
    );
  }
  return (
    <View style={styles.logoBadge}>
      <Image
        source={{ uri: src }}
        resizeMode="contain"
        accessibilityIgnoresInvertColors
        onError={() => setFailed({ ticker, url: src })}
        style={styles.logoImage}
      />
    </View>
  );
}

function ShareCode({ text, styles }) {
  const grid = shareCodeGrid(text || "fund");
  return (
    <View style={styles.code} accessibilityLabel={SOCIAL_COPY.shareCodeLabel}>
      <View style={{ width: grid.size * 6, flexDirection: "row", flexWrap: "wrap" }}>
        {grid.modules.map((cell, index) => (
          <View
            key={index}
            style={{ width: 6, height: 6, backgroundColor: cell ? "#000000" : "#FFFFFF" }}
          />
        ))}
      </View>
    </View>
  );
}

function quoteColor(appearance, percent) {
  if (appearance === "night") return priceChangeColor("night", percent);
  const down = typeof percent === "number" && Number.isFinite(percent) && percent < 0;
  return down ? APPEARANCE.day.sinceDownText : APPEARANCE.day.sinceUpText;
}

function PriceText({ card, appearance, styles }) {
  const line = priceLine(card);
  if (!line) return null;
  return (
    <Text style={[styles.price, { color: quoteColor(appearance, card && card.price_change_percent) }]}>
      {line}
    </Text>
  );
}

function Field({ label, message, styles, children }) {
  return (
    <View style={styles.field}>
      <Text style={styles.fieldLabel}>{label}</Text>
      {children}
      {message ? <Text style={styles.fieldError} accessibilityRole="alert">{message}</Text> : null}
    </View>
  );
}

export function AccountCard({
  userId,
  profile,
  status,
  appearance = "day",
  onClaimed,
  onSignedIn,
  onSignedOut,
  onProfile,
  onRetry,
}) {
  const colors = APPEARANCE[appearance === "night" ? "night" : "day"];
  const styles = useMemo(() => createStyles(colors), [appearance]);
  const [mode, setMode] = useState("claim");
  const [handle, setHandle] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [handleMessage, setHandleMessage] = useState("");
  const [passwordMessage, setPasswordMessage] = useState("");
  const [formError, setFormError] = useState("");
  const [notice, setNotice] = useState("");
  const [saving, setSaving] = useState(false);
  const [nameDraft, setNameDraft] = useState(profile && profile.display_name ? profile.display_name : "");
  const [inviteOpen, setInviteOpen] = useState(false);

  useEffect(() => {
    setNameDraft(profile && profile.display_name ? profile.display_name : "");
  }, [profile]);

  function switchMode(next) {
    setMode(next);
    setHandleMessage("");
    setPasswordMessage("");
    setFormError("");
    setNotice("");
  }

  async function submit() {
    const form = accountForm({
      mode: mode === "login" ? "login" : "claim",
      handle,
      password,
      displayName,
      userId,
    });
    setHandleMessage(form.handleMessage);
    setPasswordMessage(form.passwordMessage);
    setNotice("");
    if (!form.ok) return;
    setSaving(true);
    setFormError("");
    try {
      const result = mode === "login" ? await socialLogin(form.body) : await socialRegister(form.body);
      setPassword("");
      if (mode === "login") onSignedIn(result);
      else onClaimed(result);
    } catch (err) {
      setFormError(socialFailure(err).message);
    } finally {
      setSaving(false);
    }
  }

  async function saveName() {
    if (!profile) return;
    setSaving(true);
    setFormError("");
    setNotice("");
    try {
      const patch = profilePatch({ display_name: nameDraft });
      const data = await socialUpdateMe(patch);
      onProfile(profileFromSession(data) || { ...profile, ...patch });
      setNotice("Saved.");
    } catch (err) {
      setFormError(socialFailure(err).message);
    } finally {
      setSaving(false);
    }
  }

  async function toggleLikes(nextValue) {
    if (!profile || saving) return;
    const value = typeof nextValue === "boolean" ? nextValue : profile.share_activity !== true;
    setSaving(true);
    setFormError("");
    setNotice("");
    try {
      const patch = profilePatch({ share_activity: value });
      const data = await socialUpdateMe(patch);
      onProfile(profileFromSession(data) || { ...profile, ...patch });
    } catch (err) {
      setFormError(socialFailure(err).message);
    } finally {
      setSaving(false);
    }
  }

  async function signOut() {
    setSaving(true);
    setFormError("");
    try {
      await socialLogout();
      setInviteOpen(false);
      onSignedOut();
    } catch (err) {
      setFormError(socialFailure(err).message);
    } finally {
      setSaving(false);
    }
  }

  async function shareProfile() {
    const text = buildProfileShareText(profile && profile.handle, pageOrigin());
    setNotice(shareStatusText(await sharePhoneLink("", text)));
  }

  const signedIn = status === "ready" && profile && profile.handle;
  const inviteText = signedIn ? buildProfileShareText(profile.handle, pageOrigin()) : "";

  return (
    <View style={styles.card}>
      <Text style={styles.heading}>{SOCIAL_COPY.accountTitle}</Text>
      {status === "loading" ? <Text style={styles.subtitle}>{SOCIAL_COPY.checkingAccount}</Text> : null}
      {status === "unavailable" ? (
        <View style={styles.state}>
          <Text style={styles.body}>{SOCIAL_UNAVAILABLE}</Text>
          <Pressable onPress={onRetry} style={styles.primary} accessibilityRole="button">
            <Text style={styles.primaryText}>{SOCIAL_COPY.tryAgain}</Text>
          </Pressable>
        </View>
      ) : null}
      {status === "anonymous" ? (
        <View>
          <Text style={styles.subtitle}>{SOCIAL_COPY.signedOutBody}</Text>
          <View style={styles.segment}>
            <Pressable onPress={() => switchMode("claim")} style={[styles.segmentBtn, mode === "claim" ? styles.segmentOn : null]} accessibilityRole="button">
              <Text style={[styles.segmentText, mode === "claim" ? styles.segmentTextOn : null]}>{SOCIAL_COPY.claimMode}</Text>
            </Pressable>
            <Pressable onPress={() => switchMode("login")} style={[styles.segmentBtn, mode === "login" ? styles.segmentOn : null]} accessibilityRole="button">
              <Text style={[styles.segmentText, mode === "login" ? styles.segmentTextOn : null]}>{SOCIAL_COPY.signInMode}</Text>
            </Pressable>
          </View>
          <Field label={SOCIAL_COPY.handle} message={handleMessage} styles={styles}>
            <TextInput
              value={handle}
              onChangeText={setHandle}
              autoCapitalize="none"
              autoCorrect={false}
              placeholder="@name"
              placeholderTextColor={colors.muted}
              style={styles.input}
            />
          </Field>
          {mode === "claim" ? (
            <Field label={SOCIAL_COPY.displayName} styles={styles}>
              <TextInput
                value={displayName}
                onChangeText={setDisplayName}
                maxLength={48}
                placeholderTextColor={colors.muted}
                style={styles.input}
              />
            </Field>
          ) : null}
          <Field label={SOCIAL_COPY.password} message={passwordMessage} styles={styles}>
            <TextInput
              value={password}
              onChangeText={setPassword}
              secureTextEntry
              placeholderTextColor={colors.muted}
              style={styles.input}
            />
          </Field>
          {formError ? <Text style={styles.error} accessibilityRole="alert">{formError}</Text> : null}
          <Pressable onPress={submit} disabled={saving} style={styles.primary} accessibilityRole="button">
            <Text style={styles.primaryText}>{mode === "login" ? SOCIAL_COPY.signInButton : SOCIAL_COPY.claimButton}</Text>
          </Pressable>
        </View>
      ) : null}
      {signedIn ? (
        <View>
          <Text style={styles.handle}>{displayHandle(profile.handle)}</Text>
          <Field label={SOCIAL_COPY.displayName} styles={styles}>
            <TextInput
              value={nameDraft}
              onChangeText={setNameDraft}
              maxLength={48}
              placeholderTextColor={colors.muted}
              style={styles.input}
            />
          </Field>
          <Pressable onPress={saveName} disabled={saving} style={styles.quiet} accessibilityRole="button">
            <Text style={styles.quietText}>{SOCIAL_COPY.save}</Text>
          </Pressable>
          <View style={styles.toggleRow}>
            <View style={styles.toggleCopy}>
              <Text style={styles.toggleLabel}>{SOCIAL_COPY.shareLikes}</Text>
              <Text style={styles.subtitle}>{SOCIAL_COPY.shareLikesHelp}</Text>
            </View>
            <Switch
              value={profile.share_activity === true}
              onValueChange={toggleLikes}
              disabled={saving}
              trackColor={{ false: colors.deckPeek, true: colors.likeBg }}
              thumbColor="#FFFFFF"
              accessibilityLabel={SOCIAL_COPY.shareLikes}
            />
          </View>
          <Pressable onPress={() => setInviteOpen((open) => !open)} style={styles.quiet} accessibilityRole="button">
            <Text style={styles.quietText}>{SOCIAL_COPY.shareHandle}</Text>
          </Pressable>
          {inviteOpen ? (
            <View style={styles.invite}>
              <Text style={styles.subtitle}>{inviteText}</Text>
              <ShareCode text={inviteText} styles={styles} />
              <Text style={styles.helper}>{SOCIAL_COPY.showCode}</Text>
              <Pressable onPress={shareProfile} style={styles.quiet} accessibilityRole="button">
                <Text style={styles.quietText}>{SOCIAL_COPY.shareLink}</Text>
              </Pressable>
            </View>
          ) : null}
          {formError ? <Text style={styles.error} accessibilityRole="alert">{formError}</Text> : null}
          {notice ? <Text style={styles.notice}>{notice}</Text> : null}
          <Pressable onPress={signOut} disabled={saving} style={styles.quiet} accessibilityRole="button">
            <Text style={styles.quietText}>{SOCIAL_COPY.signOut}</Text>
          </Pressable>
        </View>
      ) : null}
    </View>
  );
}

function PaneSwitch({ pane, onChange, styles }) {
  const options = [
    ["feed", SOCIAL_COPY.feed],
    ["friends", SOCIAL_COPY.friends],
    ["messages", SOCIAL_COPY.messages],
  ];
  return (
    <View style={styles.segment}>
      {options.map(([id, label]) => (
        <Pressable
          key={id}
          onPress={() => onChange(id)}
          style={[styles.segmentBtn, pane === id ? styles.segmentOn : null]}
          accessibilityRole="button"
          accessibilityState={{ selected: pane === id }}
        >
          <Text style={[styles.segmentText, pane === id ? styles.segmentTextOn : null]}>{label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

export function SocialScreen({
  status,
  profile,
  brokerId,
  appearance = "day",
  onOpenProfile,
  onShare,
  onRetry,
  onLinkError,
}) {
  const colors = APPEARANCE[appearance === "night" ? "night" : "day"];
  const styles = useMemo(() => createStyles(colors), [appearance]);
  const [pane, setPane] = useState("feed");
  const [items, setItems] = useState([]);
  const [lists, setLists] = useState({ friends: [], incoming: [], outgoing: [] });
  const [results, setResults] = useState([]);
  const [query, setQuery] = useState("");
  const [threads, setThreads] = useState([]);
  const [messages, setMessages] = useState([]);
  const [peer, setPeer] = useState(null);
  const [draft, setDraft] = useState("");
  const [tickerDraft, setTickerDraft] = useState("");
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [reload, setReload] = useState(0);
  const signedIn = status === "ready" && profile && profile.handle;

  useEffect(() => {
    if (!signedIn || pane !== "feed") return undefined;
    let cancelled = false;
    setLoading(true);
    setNote("");
    getSocialFeed(30)
      .then((data) => {
        if (!cancelled) setItems(feedItems(data));
      })
      .catch((err) => {
        if (cancelled) return;
        setItems([]);
        setNote(socialFailure(err).message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [signedIn, pane, reload]);

  useEffect(() => {
    if (!signedIn || pane !== "friends") return undefined;
    let cancelled = false;
    setLoading(true);
    setNote("");
    getFriends()
      .then((data) => {
        if (!cancelled) setLists(friendLists(data));
      })
      .catch((err) => {
        if (cancelled) return;
        setLists({ friends: [], incoming: [], outgoing: [] });
        setNote(socialFailure(err).message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [signedIn, pane, reload]);

  useEffect(() => {
    if (!signedIn || pane !== "messages" || peer) return undefined;
    let cancelled = false;
    setLoading(true);
    setNote("");
    getMessages()
      .then((data) => {
        if (!cancelled) setThreads(messageThreads(data));
      })
      .catch((err) => {
        if (cancelled) return;
        setThreads([]);
        setNote(socialFailure(err).message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [signedIn, pane, peer, reload]);

  useEffect(() => {
    const userId = peer && (peer.peer_user_id || peer.user_id);
    if (!signedIn || !userId) return undefined;
    let cancelled = false;
    setLoading(true);
    setNote("");
    getMessages(userId, 50)
      .then((data) => {
        if (!cancelled) setMessages(messageRows(data));
      })
      .catch((err) => {
        if (cancelled) return;
        setMessages([]);
        setNote(socialFailure(err).message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [signedIn, peer, reload]);

  async function runSearch() {
    const next = searchQuery(query);
    if (!next) {
      setSearchError(HANDLE_REQUIRED);
      setResults([]);
      return;
    }
    setSearchError("");
    setLoading(true);
    try {
      const data = await searchUsers(next);
      const rows = userSearchResults(data);
      setResults(rows);
      setNote(rows.length === 0 ? SOCIAL_COPY.searchEmpty : "");
    } catch (err) {
      setResults([]);
      setNote(socialFailure(err).message);
    } finally {
      setLoading(false);
    }
  }

  async function addFriend(user) {
    const built = friendRequestBody(user);
    if (!built.ok) {
      setNote(built.message);
      return;
    }
    setNote("");
    try {
      await requestFriend(built.body);
      setResults((prev) => prev.map((row) => (
        row.handle === built.body.handle ? { ...row, friendship_status: "pending_outgoing" } : row
      )));
      setReload((value) => value + 1);
    } catch (err) {
      setNote(socialFailure(err).message);
    }
  }

  async function reply(row, action) {
    const built = friendReplyBody(row);
    if (!built.ok) {
      setNote(built.message);
      return;
    }
    setNote("");
    try {
      if (action === "accept") await acceptFriend(built.body);
      else await declineFriend(built.body);
      setReload((value) => value + 1);
    } catch (err) {
      setNote(socialFailure(err).message);
    }
  }

  function openThread(friend) {
    setPeer({
      peer_user_id: friend.user_id || friend.peer_user_id || "",
      peer_handle: friend.handle || friend.peer_handle || "",
      peer_display_name: friend.display_name || friend.peer_display_name || "",
    });
    setPane("messages");
    setDraft("");
    setTickerDraft("");
    setNote("");
  }

  async function submitMessage() {
    if (!peer) return;
    const built = messagePayload({
      recipientUserId: peer.peer_user_id || peer.user_id,
      recipientHandle: peer.peer_handle || peer.handle,
      body: draft,
      ticker: tickerDraft,
    });
    if (!built.ok) {
      setNote(built.message);
      return;
    }
    setNote("");
    try {
      const data = await sendMessage(built.payload);
      const created = messageRows({ messages: data && data.message ? [data.message] : [] });
      if (created.length) setMessages((prev) => [...prev, ...created]);
      setDraft("");
      setTickerDraft("");
    } catch (err) {
      setNote(socialFailure(err).message);
    }
  }

  const friendsEmpty = lists.friends.length === 0
    && lists.incoming.length === 0
    && lists.outgoing.length === 0
    && results.length === 0;

  return (
    <View>
      <Text style={styles.screenTitle}>{SOCIAL_COPY.screenTitle}</Text>
      {status === "loading" ? <Text style={styles.body}>{SOCIAL_COPY.checkingAccount}</Text> : null}
      {status === "unavailable" ? (
        <View style={styles.state}>
          <Text style={styles.body}>{SOCIAL_UNAVAILABLE}</Text>
          <Pressable onPress={onRetry} style={styles.primary} accessibilityRole="button">
            <Text style={styles.primaryText}>{SOCIAL_COPY.tryAgain}</Text>
          </Pressable>
        </View>
      ) : null}
      {status === "anonymous" ? (
        <View style={styles.state}>
          <Text style={styles.body}>{SOCIAL_COPY.signedOutBody}</Text>
          <Pressable onPress={onOpenProfile} style={styles.primary} accessibilityRole="button">
            <Text style={styles.primaryText}>{SOCIAL_COPY.signedOutAction}</Text>
          </Pressable>
        </View>
      ) : null}
      {signedIn ? (
        <View>
          <PaneSwitch
            pane={pane}
            styles={styles}
            onChange={(next) => {
              setPane(next);
              setPeer(null);
              setNote("");
            }}
          />
          {loading ? <Text style={styles.body}>{SOCIAL_COPY.loading}</Text> : null}
          {note ? <Text style={styles.helper}>{note}</Text> : null}
          {pane === "feed" ? (
            <View>
              {!loading && !note && items.length === 0 ? <Text style={styles.body}>{SOCIAL_COPY.feedEmpty}</Text> : null}
              {items.map((item) => (
                <View key={item.id || item.ticker} style={styles.card}>
                  <View style={styles.row}>
                    <LogoMark card={item} styles={styles} />
                    <View style={styles.copy}>
                      <Text style={styles.name}>{item.short_name || item.company_name}</Text>
                      <Text style={styles.meta}>{item.ticker}</Text>
                      <PriceText card={item} appearance={appearance} styles={styles} />
                    </View>
                  </View>
                  <Text style={styles.meta}>
                    {personLabel({ display_name: item.actor_display_name, handle: item.actor_handle })}
                    {item.created_at ? ` · ${formatRelativeTime(item.created_at)}` : ""}
                  </Text>
                  <Pressable onPress={() => onShare(stockPreviewFrom(item))} style={styles.quiet} accessibilityRole="button">
                    <Text style={styles.quietText}>Share</Text>
                  </Pressable>
                  <BrokerOpenButton
                    brokerId={brokerId}
                    ticker={item.ticker}
                    appearance={appearance}
                    onError={onLinkError}
                  />
                </View>
              ))}
            </View>
          ) : null}
          {pane === "friends" ? (
            <View>
              <View style={styles.searchRow}>
                <TextInput
                  value={query}
                  onChangeText={setQuery}
                  placeholder={SOCIAL_COPY.searchPlaceholder}
                  placeholderTextColor={colors.muted}
                  autoCapitalize="none"
                  autoCorrect={false}
                  style={[styles.input, styles.searchInput]}
                  accessibilityLabel={SOCIAL_COPY.searchPlaceholder}
                />
                <Pressable onPress={runSearch} style={styles.quiet} accessibilityRole="button">
                  <Text style={styles.quietText}>{SOCIAL_COPY.searchButton}</Text>
                </Pressable>
              </View>
              {searchError ? <Text style={styles.fieldError}>{searchError}</Text> : null}
              {results.map((user) => (
                <View key={`search-${user.handle}`} style={styles.card}>
                  <Text style={styles.name}>{personLabel(user)}</Text>
                  <FriendActions user={user} styles={styles} onAdd={addFriend} onReply={reply} onMessage={openThread} />
                </View>
              ))}
              <FriendSection title={SOCIAL_COPY.incoming} rows={lists.incoming} kind="incoming" styles={styles} onReply={reply} />
              <FriendSection title={SOCIAL_COPY.outgoing} rows={lists.outgoing} kind="outgoing" styles={styles} />
              <FriendSection title={SOCIAL_COPY.friendsHeading} rows={lists.friends} kind="friends" styles={styles} onReply={reply} onMessage={openThread} />
              {!loading && !note && friendsEmpty ? <Text style={styles.body}>{SOCIAL_COPY.friendsEmpty}</Text> : null}
            </View>
          ) : null}
          {pane === "messages" && !peer ? (
            <View>
              {!loading && !note && threads.length === 0 ? <Text style={styles.body}>{SOCIAL_COPY.messagesEmpty}</Text> : null}
              {threads.map((thread) => {
                const badge = unreadLabel(thread.unread_count);
                return (
                  <Pressable
                    key={thread.peer_user_id || thread.peer_handle}
                    onPress={() => openThread(thread)}
                    style={styles.thread}
                    accessibilityRole="button"
                  >
                    <View style={styles.threadTop}>
                      <Text style={styles.name}>{personLabel(thread)}</Text>
                      {badge ? <Text style={styles.badge}>{badge}</Text> : null}
                    </View>
                    {thread.last_message ? <Text style={styles.preview} numberOfLines={1}>{thread.last_message}</Text> : null}
                  </Pressable>
                );
              })}
            </View>
          ) : null}
          {pane === "messages" && peer ? (
            <View>
              <Pressable onPress={() => { setPeer(null); setMessages([]); }} accessibilityRole="button">
                <Text style={styles.link}>{SOCIAL_COPY.back}</Text>
              </Pressable>
              <Text style={styles.heading}>{personLabel(peer)}</Text>
              {messages.map((message) => {
                const mine = profile && message.sender_user_id && message.sender_user_id === profile.user_id;
                return (
                  <View key={message.id || `${message.created_at}-${message.body}`} style={[styles.bubble, mine ? styles.mine : null]}>
                    {message.body ? <Text style={styles.body}>{message.body}</Text> : null}
                    {message.stock_preview ? (
                      <View style={styles.row}>
                        <LogoMark card={message.stock_preview} styles={styles} />
                        <View style={styles.copy}>
                          <Text style={styles.name}>{message.stock_preview.short_name}</Text>
                          <Text style={styles.meta}>{message.stock_preview.ticker}</Text>
                          <PriceText card={message.stock_preview} appearance={appearance} styles={styles} />
                        </View>
                      </View>
                    ) : null}
                    {message.created_at ? <Text style={styles.meta}>{formatRelativeTime(message.created_at)}</Text> : null}
                  </View>
                );
              })}
              <Field label={SOCIAL_COPY.messagePlaceholder} styles={styles}>
                <TextInput
                  value={draft}
                  onChangeText={setDraft}
                  placeholder={SOCIAL_COPY.messagePlaceholder}
                  placeholderTextColor={colors.muted}
                  multiline
                  style={[styles.input, styles.area]}
                />
              </Field>
              <Field label={SOCIAL_COPY.tickerPlaceholder} styles={styles}>
                <TextInput
                  value={tickerDraft}
                  onChangeText={setTickerDraft}
                  placeholder={SOCIAL_COPY.tickerPlaceholder}
                  placeholderTextColor={colors.muted}
                  autoCapitalize="characters"
                  autoCorrect={false}
                  style={styles.input}
                />
              </Field>
              <Pressable onPress={submitMessage} style={styles.primary} accessibilityRole="button">
                <Text style={styles.primaryText}>{SOCIAL_COPY.send}</Text>
              </Pressable>
            </View>
          ) : null}
        </View>
      ) : null}
    </View>
  );
}

function FriendSection({ title, rows, kind, styles, onReply, onMessage }) {
  if (!rows || rows.length === 0) return null;
  return (
    <View>
      <Text style={styles.heading}>{title}</Text>
      {rows.map((row) => (
        <View key={row.request_id || row.user_id || row.handle} style={styles.card}>
          <Text style={styles.name}>{personLabel(row)}</Text>
          {kind === "incoming" ? (
            <View style={styles.actions}>
              <Pressable onPress={() => onReply(row, "accept")} style={[styles.primary, styles.actionFill]} accessibilityRole="button">
                <Text style={styles.primaryText}>{SOCIAL_COPY.accept}</Text>
              </Pressable>
              <Pressable onPress={() => onReply(row, "decline")} style={[styles.quiet, styles.actionFill]} accessibilityRole="button">
                <Text style={styles.quietText}>{SOCIAL_COPY.decline}</Text>
              </Pressable>
            </View>
          ) : null}
          {kind === "outgoing" ? <Text style={styles.helper}>{SOCIAL_COPY.requested}</Text> : null}
          {kind === "friends" ? (
            <View style={styles.actions}>
              <Pressable onPress={() => onMessage(row)} style={[styles.primary, styles.actionFill]} accessibilityRole="button">
                <Text style={styles.primaryText}>{SOCIAL_COPY.message}</Text>
              </Pressable>
              <Pressable onPress={() => onReply(row, "remove")} style={[styles.quiet, styles.actionFill]} accessibilityRole="button">
                <Text style={styles.quietText}>{SOCIAL_COPY.remove}</Text>
              </Pressable>
            </View>
          ) : null}
        </View>
      ))}
    </View>
  );
}

function FriendActions({ user, styles, onAdd, onReply, onMessage }) {
  const status = user.friendship_status;
  if (status === "friends") {
    return (
      <View style={styles.actions}>
        <Pressable onPress={() => onMessage(user)} style={[styles.primary, styles.actionFill]} accessibilityRole="button">
          <Text style={styles.primaryText}>{SOCIAL_COPY.message}</Text>
        </Pressable>
        <Pressable onPress={() => onReply(user, "remove")} style={[styles.quiet, styles.actionFill]} accessibilityRole="button">
          <Text style={styles.quietText}>{SOCIAL_COPY.remove}</Text>
        </Pressable>
      </View>
    );
  }
  if (status === "pending_incoming") {
    return (
      <View style={styles.actions}>
        <Pressable onPress={() => onReply(user, "accept")} style={[styles.primary, styles.actionFill]} accessibilityRole="button">
          <Text style={styles.primaryText}>{SOCIAL_COPY.accept}</Text>
        </Pressable>
        <Pressable onPress={() => onReply(user, "decline")} style={[styles.quiet, styles.actionFill]} accessibilityRole="button">
          <Text style={styles.quietText}>{SOCIAL_COPY.decline}</Text>
        </Pressable>
      </View>
    );
  }
  if (status === "pending_outgoing") return <Text style={styles.helper}>{SOCIAL_COPY.requested}</Text>;
  return (
    <Pressable onPress={() => onAdd(user)} style={styles.primary} accessibilityRole="button">
      <Text style={styles.primaryText}>{SOCIAL_COPY.addFriend}</Text>
    </Pressable>
  );
}

export function ShareSheet({
  stock,
  problem,
  signedIn,
  appearance = "day",
  onClose,
  onOpenProfile,
}) {
  const colors = APPEARANCE[appearance === "night" ? "night" : "day"];
  const styles = useMemo(() => createStyles(colors), [appearance]);
  const [friends, setFriends] = useState([]);
  const [friendId, setFriendId] = useState("");
  const [note, setNote] = useState("");
  const [status, setStatus] = useState("");
  const [sending, setSending] = useState(false);
  const open = Boolean(stock) || Boolean(problem);
  const preview = stockPreviewFrom(stock);
  const url = preview ? buildStockShareUrl(pageOrigin(), preview.ticker, preview.share_url_path) : "";
  const linkText = preview ? shareLinkText(preview, pageOrigin()) : "";
  const chosen = friends.find((friend) => (friend.user_id || friend.handle) === friendId) || null;

  useEffect(() => {
    if (!stock || !signedIn) {
      setFriends([]);
      return undefined;
    }
    let cancelled = false;
    getFriends()
      .then((data) => {
        if (!cancelled) setFriends(friendLists(data).friends);
      })
      .catch(() => {
        if (!cancelled) setFriends([]);
      });
    return () => {
      cancelled = true;
    };
  }, [stock, signedIn]);

  useEffect(() => {
    setNote("");
    setStatus("");
    setFriendId("");
    setSending(false);
  }, [stock, problem]);

  async function copyOrShare() {
    const result = await sharePhoneLink(url, preview ? `${preview.company_name} (${preview.ticker})` : "fun(d)");
    setStatus(shareStatusText(result));
  }

  async function sendToFriend() {
    if (!chosen || !preview) return;
    const built = messagePayload({
      recipientUserId: chosen.user_id,
      recipientHandle: chosen.handle,
      body: note,
      ticker: preview.ticker,
    });
    if (!built.ok) {
      setStatus(built.message);
      return;
    }
    setSending(true);
    setStatus("");
    try {
      await sendMessage(built.payload);
      setStatus(SOCIAL_COPY.sent);
      setNote("");
    } catch (err) {
      setStatus(socialFailure(err).message);
    } finally {
      setSending(false);
    }
  }

  return (
    <Modal visible={open} animationType="slide" transparent onRequestClose={onClose}>
      <SafeAreaView style={styles.modalRoot} edges={["top", "bottom", "left", "right"]}>
        <Pressable style={styles.modalBackdrop} onPress={onClose} accessibilityLabel={SOCIAL_COPY.close} />
        <ScrollView style={styles.sheet} contentContainerStyle={styles.sheetContent}>
          <View style={styles.sheetHead}>
            <Text style={styles.screenTitle}>{SOCIAL_COPY.shareSheetTitle}</Text>
            <Pressable onPress={onClose} accessibilityRole="button">
              <Text style={styles.link}>{SOCIAL_COPY.close}</Text>
            </Pressable>
          </View>
          {problem && !preview ? <Text style={styles.error}>{problem}</Text> : null}
          {preview ? (
            <View style={styles.row}>
              <LogoMark card={preview} styles={styles} />
              <View style={styles.copy}>
                <Text style={styles.name}>{preview.company_name}</Text>
                <Text style={styles.meta}>{preview.ticker}</Text>
                <PriceText card={preview} appearance={appearance} styles={styles} />
              </View>
            </View>
          ) : null}
          {preview && signedIn ? (
            <View>
              <Text style={styles.heading}>{SOCIAL_COPY.sendToFriend}</Text>
              {friends.length === 0 ? <Text style={styles.helper}>{SOCIAL_COPY.noFriends}</Text> : null}
              <View style={styles.pills}>
                {friends.map((friend) => {
                  const id = friend.user_id || friend.handle;
                  const on = id === friendId;
                  return (
                    <Pressable key={id} onPress={() => setFriendId(id)} style={[styles.pill, on ? styles.pillOn : null]} accessibilityRole="button">
                      <Text style={[styles.pillText, on ? styles.pillTextOn : null]}>{personLabel(friend)}</Text>
                    </Pressable>
                  );
                })}
              </View>
              <Field label={SOCIAL_COPY.notePlaceholder} styles={styles}>
                <TextInput
                  value={note}
                  onChangeText={setNote}
                  placeholder={SOCIAL_COPY.notePlaceholder}
                  placeholderTextColor={colors.muted}
                  style={styles.input}
                />
              </Field>
              <Pressable onPress={sendToFriend} disabled={!chosen || sending} style={styles.primary} accessibilityRole="button">
                <Text style={styles.primaryText}>{SOCIAL_COPY.send}</Text>
              </Pressable>
            </View>
          ) : null}
          {preview && !signedIn ? (
            <View style={styles.state}>
              <Text style={styles.body}>{SOCIAL_COPY.signInToSend}</Text>
              <Pressable onPress={onOpenProfile} style={styles.quiet} accessibilityRole="button">
                <Text style={styles.quietText}>{SOCIAL_COPY.signedOutAction}</Text>
              </Pressable>
            </View>
          ) : null}
          {preview ? (
            <View>
              <Pressable onPress={copyOrShare} style={styles.quiet} accessibilityRole="button">
                <Text style={styles.quietText}>{SOCIAL_COPY.shareLink}</Text>
              </Pressable>
              {status ? <Text style={styles.notice}>{status}</Text> : null}
              <ShareCode text={linkText || url} styles={styles} />
              <Text style={styles.helper}>{SOCIAL_COPY.showCode}</Text>
            </View>
          ) : null}
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}

function createStyles(colors) {
  return StyleSheet.create({
    screenTitle: { fontSize: 22, fontWeight: "700", color: colors.text, marginTop: 12, marginBottom: 8 },
    heading: { fontSize: 16, fontWeight: "700", color: colors.text, marginTop: 16, marginBottom: 8 },
    body: { fontSize: 16, lineHeight: 22, color: colors.text },
    subtitle: { fontSize: 14, lineHeight: 20, color: colors.secondary, marginBottom: 8 },
    helper: { fontSize: 13, lineHeight: 18, color: colors.secondary, marginTop: 6 },
    name: { fontSize: 16, fontWeight: "700", color: colors.text },
    handle: { fontSize: 20, fontWeight: "700", color: colors.text, marginBottom: 8 },
    meta: { fontSize: 13, lineHeight: 18, color: colors.secondary, marginTop: 2 },
    price: { fontSize: 13, fontWeight: "700", marginTop: 2 },
    error: { color: colors.error, fontWeight: "700", fontSize: 15, marginVertical: 8 },
    notice: { color: colors.text, fontSize: 14, marginTop: 8 },
    link: { color: colors.link, fontSize: 16, fontWeight: "700" },
    state: { marginTop: 8 },
    card: {
      backgroundColor: colors.card,
      borderColor: colors.cardBorder,
      borderWidth: 1,
      borderRadius: 16,
      padding: 12,
      marginTop: 12,
    },
    row: { flexDirection: "row", alignItems: "center", gap: 10 },
    copy: { flex: 1, minWidth: 0 },
    field: { marginTop: 8 },
    fieldLabel: { fontSize: 13, fontWeight: "700", color: colors.secondary, marginBottom: 4 },
    fieldError: { color: colors.error, fontSize: 13, marginTop: 4 },
    input: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      color: colors.text,
      borderRadius: 10,
      paddingHorizontal: 12,
      paddingVertical: 10,
      fontSize: 16,
    },
    area: { minHeight: 72, textAlignVertical: "top" },
    primary: {
      backgroundColor: colors.likeBg,
      borderRadius: 10,
      paddingVertical: 10,
      paddingHorizontal: 12,
      alignItems: "center",
      marginTop: 10,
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
    segment: {
      flexDirection: "row",
      backgroundColor: colors.switchBg,
      borderColor: colors.switchBorder,
      borderWidth: 1,
      borderRadius: 999,
      padding: 2,
      marginTop: 8,
      marginBottom: 8,
    },
    segmentBtn: { flex: 1, borderRadius: 999, paddingVertical: 8, alignItems: "center" },
    segmentOn: { backgroundColor: colors.switchActiveBg },
    segmentText: { fontSize: 13, fontWeight: "600", color: colors.switchInactive },
    segmentTextOn: { color: colors.switchActiveText, fontWeight: "700" },
    actions: { flexDirection: "row", gap: 8 },
    actionFill: { flex: 1 },
    searchRow: { flexDirection: "row", alignItems: "center", gap: 8 },
    searchInput: { flex: 1 },
    toggleRow: { flexDirection: "row", alignItems: "center", gap: 12, marginTop: 12 },
    toggleCopy: { flex: 1 },
    toggleLabel: { fontSize: 16, fontWeight: "700", color: colors.text },
    invite: { marginTop: 8 },
    thread: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      borderRadius: 16,
      padding: 12,
      marginTop: 8,
    },
    threadTop: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 },
    preview: { color: colors.secondary, fontSize: 13, marginTop: 4 },
    badge: {
      backgroundColor: colors.likeBg,
      color: colors.likeText,
      overflow: "hidden",
      borderRadius: 999,
      paddingHorizontal: 8,
      paddingVertical: 2,
      fontSize: 12,
      fontWeight: "700",
    },
    bubble: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      borderRadius: 14,
      padding: 10,
      marginTop: 8,
    },
    mine: { backgroundColor: colors.moneyBg, borderColor: colors.moneyBorder },
    pills: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 8 },
    pill: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      borderRadius: 999,
      paddingHorizontal: 12,
      paddingVertical: 8,
    },
    pillOn: { backgroundColor: colors.switchActiveBg, borderColor: colors.switchActiveBg },
    pillText: { color: colors.text, fontWeight: "600" },
    pillTextOn: { color: colors.switchActiveText },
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
    logoImage: { width: "100%", height: "100%" },
    monogram: {
      width: 36,
      height: 36,
      borderRadius: 11,
      backgroundColor: "#FFFFFF",
      alignItems: "center",
      justifyContent: "center",
    },
    monogramText: { color: "#1A1714", fontSize: 16, fontWeight: "700" },
    code: {
      alignSelf: "flex-start",
      backgroundColor: "#FFFFFF",
      padding: 8,
      borderRadius: 12,
      marginTop: 12,
    },
    modalRoot: { flex: 1, justifyContent: "flex-end", backgroundColor: "rgba(0,0,0,0.45)" },
    modalBackdrop: { flex: 1 },
    sheet: {
      maxHeight: "86%",
      backgroundColor: colors.canvas,
      borderTopLeftRadius: 22,
      borderTopRightRadius: 22,
      borderWidth: 1,
      borderColor: colors.cardBorder,
    },
    sheetContent: { padding: 16, paddingBottom: 28 },
    sheetHead: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 12 },
  });
}
