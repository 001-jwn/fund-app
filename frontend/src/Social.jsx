import { useEffect, useState } from "react";
import { BrokerOpenLink } from "./BrokerControls";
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

function pageOrigin() {
  if (typeof window === "undefined" || !window.location) return "";
  return window.location.origin || "";
}

function LogoMark({ card }) {
  const [failed, setFailed] = useState(null);
  const src = companyLogoSrc(card, failed);
  const ticker = card && typeof card.ticker === "string" ? card.ticker : "";
  if (!src) {
    return <div className="monogram" aria-hidden="true">{monogramLetter(card)}</div>;
  }
  return (
    <div className="logo-badge" style={LOGO_BADGE}>
      <img
        src={src}
        alt=""
        onError={() => setFailed({ ticker, url: src })}
        style={{ width: "100%", height: "100%", objectFit: "contain" }}
      />
    </div>
  );
}

function ShareCode({ text }) {
  const grid = shareCodeGrid(text || "fund");
  return (
    <div
      className="share-code"
      role="img"
      aria-label={SOCIAL_COPY.shareCodeLabel}
      style={{ gridTemplateColumns: `repeat(${grid.size}, 6px)` }}
    >
      {grid.modules.map((cell, index) => (
        <span key={index} className={cell ? "on" : "off"} />
      ))}
    </div>
  );
}

function quoteColor(appearance, percent) {
  if (appearance === "night") return priceChangeColor("night", percent);
  const down = typeof percent === "number" && Number.isFinite(percent) && percent < 0;
  return down ? APPEARANCE.day.sinceDownText : APPEARANCE.day.sinceUpText;
}

function PriceLine({ card, appearance }) {
  const line = priceLine(card);
  if (!line) return null;
  return (
    <p className="social-price" style={{ color: quoteColor(appearance, card && card.price_change_percent) }}>
      {line}
    </p>
  );
}

async function shareWebLink(url, title) {
  if (typeof navigator !== "undefined" && typeof navigator.share === "function" && (url || title)) {
    try {
      const payload = url
        ? { title: title || "fun(d)", text: title || "", url }
        : { title: "fun(d)", text: title || "" };
      await navigator.share(payload);
      return "shared";
    } catch (err) {
      if (err && err.name === "AbortError") return "cancelled";
    }
  }
  const value = url || title;
  if (
    typeof navigator !== "undefined"
    && navigator.clipboard
    && typeof navigator.clipboard.writeText === "function"
    && value
  ) {
    try {
      await navigator.clipboard.writeText(value);
      return "copied";
    } catch (_err) {
      return "failed";
    }
  }
  return "failed";
}

function shareStatusText(result) {
  if (result === "shared") return SOCIAL_COPY.shared;
  if (result === "copied") return SOCIAL_COPY.copied;
  if (result === "failed") return "Couldn't share that link. Try again.";
  return "";
}

function Field({ label, children, message }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {message ? <span className="field-error" role="alert">{message}</span> : null}
    </label>
  );
}

export function AccountCard({
  userId,
  profile,
  status,
  onClaimed,
  onSignedIn,
  onSignedOut,
  onProfile,
  onRetry,
}) {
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

  async function submit(event) {
    event.preventDefault();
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

  async function saveName(event) {
    event.preventDefault();
    if (!profile) return;
    setSaving(true);
    setFormError("");
    setNotice("");
    try {
      const patch = profilePatch({ display_name: nameDraft });
      const data = await socialUpdateMe(patch);
      const next = profileFromSession(data) || { ...profile, ...patch };
      onProfile(next);
      setNotice("Saved.");
    } catch (err) {
      setFormError(socialFailure(err).message);
    } finally {
      setSaving(false);
    }
  }

  async function toggleLikes() {
    if (!profile || saving) return;
    const nextValue = profile.share_activity !== true;
    setSaving(true);
    setFormError("");
    setNotice("");
    try {
      const patch = profilePatch({ share_activity: nextValue });
      const data = await socialUpdateMe(patch);
      const next = profileFromSession(data) || { ...profile, ...patch };
      onProfile(next);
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
    const result = await shareWebLink("", text);
    setNotice(shareStatusText(result));
  }

  const signedIn = status === "ready" && profile && profile.handle;
  const inviteText = signedIn ? buildProfileShareText(profile.handle, pageOrigin()) : "";

  return (
    <div className="account-card">
      <h3 className="profile-label">{SOCIAL_COPY.accountTitle}</h3>
      {status === "loading" ? <p className="subtitle">{SOCIAL_COPY.checkingAccount}</p> : null}
      {status === "unavailable" ? (
        <div className="state">
          <p>{SOCIAL_UNAVAILABLE}</p>
          <button type="button" className="primary" onClick={onRetry}>{SOCIAL_COPY.tryAgain}</button>
        </div>
      ) : null}
      {status === "anonymous" ? (
        <>
          <p className="subtitle">{SOCIAL_COPY.signedOutBody}</p>
          <div className="switcher segment" role="tablist" aria-label={SOCIAL_COPY.accountTitle}>
            <button
              type="button"
              className={mode === "claim" ? "active" : ""}
              aria-pressed={mode === "claim"}
              onClick={() => switchMode("claim")}
            >
              {SOCIAL_COPY.claimMode}
            </button>
            <button
              type="button"
              className={mode === "login" ? "active" : ""}
              aria-pressed={mode === "login"}
              onClick={() => switchMode("login")}
            >
              {SOCIAL_COPY.signInMode}
            </button>
          </div>
          <form onSubmit={submit}>
            <Field label={SOCIAL_COPY.handle} message={handleMessage}>
              <input
                value={handle}
                onChange={(event) => setHandle(event.target.value)}
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                autoComplete="username"
                placeholder="@name"
              />
            </Field>
            {mode === "claim" ? (
              <Field label={SOCIAL_COPY.displayName}>
                <input
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  autoComplete="nickname"
                  maxLength={48}
                />
              </Field>
            ) : null}
            <Field label={SOCIAL_COPY.password} message={passwordMessage}>
              <input
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
              />
            </Field>
            {formError ? <p className="error" role="alert">{formError}</p> : null}
            <button type="submit" className="primary" disabled={saving}>
              {mode === "login" ? SOCIAL_COPY.signInButton : SOCIAL_COPY.claimButton}
            </button>
          </form>
        </>
      ) : null}
      {signedIn ? (
        <>
          <p className="social-handle">{displayHandle(profile.handle)}</p>
          <form onSubmit={saveName}>
            <Field label={SOCIAL_COPY.displayName}>
              <input
                value={nameDraft}
                onChange={(event) => setNameDraft(event.target.value)}
                autoComplete="nickname"
                maxLength={48}
              />
            </Field>
            <button type="submit" disabled={saving}>{SOCIAL_COPY.save}</button>
          </form>
          <button
            type="button"
            className={profile.share_activity ? "pref-row on" : "pref-row"}
            aria-pressed={profile.share_activity === true}
            onClick={toggleLikes}
            disabled={saving}
          >
            <span>
              <span className="pref-label">{SOCIAL_COPY.shareLikes}</span>
              <span className="pref-help">{SOCIAL_COPY.shareLikesHelp}</span>
            </span>
            <span className="knob-track" aria-hidden="true"><span className="knob" /></span>
          </button>
          <button type="button" onClick={() => setInviteOpen((open) => !open)}>
            {SOCIAL_COPY.shareHandle}
          </button>
          {inviteOpen ? (
            <div className="invite-panel">
              <p className="subtitle">{inviteText}</p>
              <ShareCode text={inviteText} />
              <p className="helper">{SOCIAL_COPY.showCode}</p>
              <button type="button" onClick={shareProfile}>{SOCIAL_COPY.shareLink}</button>
            </div>
          ) : null}
          {formError ? <p className="error" role="alert">{formError}</p> : null}
          {notice ? <p className="status-note" role="status">{notice}</p> : null}
          <button type="button" onClick={signOut} disabled={saving}>{SOCIAL_COPY.signOut}</button>
        </>
      ) : null}
    </div>
  );
}

function PaneSwitch({ pane, onChange }) {
  const options = [
    ["feed", SOCIAL_COPY.feed],
    ["friends", SOCIAL_COPY.friends],
    ["messages", SOCIAL_COPY.messages],
  ];
  return (
    <div className="switcher segment" role="tablist" aria-label={SOCIAL_COPY.screenTitle}>
      {options.map(([id, label]) => (
        <button
          key={id}
          type="button"
          className={pane === id ? "active" : ""}
          aria-pressed={pane === id}
          onClick={() => onChange(id)}
        >
          {label}
        </button>
      ))}
    </div>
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
}) {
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
        if (cancelled) return;
        setItems(feedItems(data));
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
        if (cancelled) return;
        setLists(friendLists(data));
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
        if (cancelled) return;
        setThreads(messageThreads(data));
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
    if (!signedIn || !peer || !(peer.peer_user_id || peer.user_id)) return undefined;
    let cancelled = false;
    setLoading(true);
    setNote("");
    const userId = peer.peer_user_id || peer.user_id;
    getMessages(userId, 50)
      .then((data) => {
        if (cancelled) return;
        setMessages(messageRows(data));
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

  async function runSearch(event) {
    event.preventDefault();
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
      setResults(userSearchResults(data));
      if (userSearchResults(data).length === 0) setNote(SOCIAL_COPY.searchEmpty);
      else setNote("");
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

  async function submitMessage(event) {
    event.preventDefault();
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
    <section className="social-screen">
      <h2>{SOCIAL_COPY.screenTitle}</h2>
      {status === "loading" ? <p>{SOCIAL_COPY.checkingAccount}</p> : null}
      {status === "unavailable" ? (
        <div className="state">
          <p>{SOCIAL_UNAVAILABLE}</p>
          <button type="button" className="primary" onClick={onRetry}>{SOCIAL_COPY.tryAgain}</button>
        </div>
      ) : null}
      {status === "anonymous" ? (
        <div className="state">
          <p>{SOCIAL_COPY.signedOutBody}</p>
          <button type="button" className="primary" onClick={onOpenProfile}>{SOCIAL_COPY.signedOutAction}</button>
        </div>
      ) : null}
      {signedIn ? (
        <>
          <PaneSwitch pane={pane} onChange={(next) => { setPane(next); setPeer(null); setNote(""); }} />
          {loading ? <p>{SOCIAL_COPY.loading}</p> : null}
          {note ? <p className="helper" role="status">{note}</p> : null}
          {pane === "feed" ? (
            <>
              {!loading && !note && items.length === 0 ? <div className="state"><p>{SOCIAL_COPY.feedEmpty}</p></div> : null}
              {items.map((item) => (
                <article key={item.id || item.ticker} className="social-card">
                  <div className="social-card-top">
                    <LogoMark card={item} />
                    <div className="social-card-copy">
                      <p className="social-name">{item.short_name || item.company_name}</p>
                      <p className="social-meta">{item.ticker}</p>
                      <PriceLine card={item} appearance={appearance} />
                    </div>
                  </div>
                  <p className="social-meta">
                    {personLabel({
                      display_name: item.actor_display_name,
                      handle: item.actor_handle,
                    })}
                    {item.created_at ? ` · ${formatRelativeTime(item.created_at)}` : ""}
                  </p>
                  <div className="actions">
                    <button type="button" className="share-btn" onClick={() => onShare(stockPreviewFrom(item))}>Share</button>
                  </div>
                  <BrokerOpenLink brokerId={brokerId} ticker={item.ticker} />
                </article>
              ))}
            </>
          ) : null}
          {pane === "friends" ? (
            <>
              <form className="discover-search-row" onSubmit={runSearch}>
                <input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder={SOCIAL_COPY.searchPlaceholder}
                  aria-label={SOCIAL_COPY.searchPlaceholder}
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                />
                <button type="submit">{SOCIAL_COPY.searchButton}</button>
              </form>
              {searchError ? <p className="field-error" role="alert">{searchError}</p> : null}
              {results.map((user) => (
                <div key={`search-${user.handle}`} className="social-card">
                  <p className="social-name">{personLabel(user)}</p>
                  <FriendActions user={user} onAdd={addFriend} onReply={reply} onMessage={openThread} />
                </div>
              ))}
              <FriendSection title={SOCIAL_COPY.incoming} rows={lists.incoming} kind="incoming" onReply={reply} />
              <FriendSection title={SOCIAL_COPY.outgoing} rows={lists.outgoing} kind="outgoing" />
              <FriendSection title={SOCIAL_COPY.friendsHeading} rows={lists.friends} kind="friends" onReply={reply} onMessage={openThread} />
              {!loading && !note && friendsEmpty ? <div className="state"><p>{SOCIAL_COPY.friendsEmpty}</p></div> : null}
            </>
          ) : null}
          {pane === "messages" && !peer ? (
            <>
              {!loading && !note && threads.length === 0 ? <div className="state"><p>{SOCIAL_COPY.messagesEmpty}</p></div> : null}
              {threads.map((thread) => {
                const badge = unreadLabel(thread.unread_count);
                return (
                  <button
                    key={thread.peer_user_id || thread.peer_handle}
                    type="button"
                    className="thread"
                    onClick={() => openThread(thread)}
                  >
                    <span className="social-name">{personLabel(thread)}</span>
                    {badge ? <span className="unread-badge">{badge}</span> : null}
                    {thread.last_message ? <span className="thread-preview">{thread.last_message}</span> : null}
                  </button>
                );
              })}
            </>
          ) : null}
          {pane === "messages" && peer ? (
            <>
              <button type="button" className="texty" onClick={() => { setPeer(null); setMessages([]); }}>
                {SOCIAL_COPY.back}
              </button>
              <h3 className="profile-label">{personLabel(peer)}</h3>
              {messages.map((message) => {
                const mine = profile && message.sender_user_id && message.sender_user_id === profile.user_id;
                return (
                  <div key={message.id || `${message.created_at}-${message.body}`} className={mine ? "bubble mine" : "bubble"}>
                    {message.body ? <p>{message.body}</p> : null}
                    {message.stock_preview ? (
                      <div className="mini-stock">
                        <LogoMark card={message.stock_preview} />
                        <div>
                          <p className="social-name">{message.stock_preview.short_name}</p>
                          <p className="social-meta">{message.stock_preview.ticker}</p>
                          <PriceLine card={message.stock_preview} appearance={appearance} />
                        </div>
                      </div>
                    ) : null}
                    {message.created_at ? <p className="social-meta">{formatRelativeTime(message.created_at)}</p> : null}
                  </div>
                );
              })}
              <form onSubmit={submitMessage}>
                <Field label={SOCIAL_COPY.messagePlaceholder}>
                  <textarea
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    rows={3}
                    placeholder={SOCIAL_COPY.messagePlaceholder}
                  />
                </Field>
                <Field label={SOCIAL_COPY.tickerPlaceholder}>
                  <input
                    value={tickerDraft}
                    onChange={(event) => setTickerDraft(event.target.value)}
                    placeholder={SOCIAL_COPY.tickerPlaceholder}
                    autoCapitalize="characters"
                    autoCorrect="off"
                    spellCheck={false}
                  />
                </Field>
                <button type="submit" className="primary">{SOCIAL_COPY.send}</button>
              </form>
            </>
          ) : null}
        </>
      ) : null}
    </section>
  );
}

function FriendSection({ title, rows, kind, onReply, onMessage }) {
  if (!rows || rows.length === 0) return null;
  return (
    <div>
      <h3 className="profile-label">{title}</h3>
      {rows.map((row) => (
        <div key={row.request_id || row.user_id || row.handle} className="social-card">
          <p className="social-name">{personLabel(row)}</p>
          {kind === "incoming" ? (
            <div className="actions">
              <button type="button" className="primary" onClick={() => onReply(row, "accept")}>{SOCIAL_COPY.accept}</button>
              <button type="button" onClick={() => onReply(row, "decline")}>{SOCIAL_COPY.decline}</button>
            </div>
          ) : null}
          {kind === "outgoing" ? <p className="helper">{SOCIAL_COPY.requested}</p> : null}
          {kind === "friends" ? (
            <div className="actions">
              <button type="button" className="primary" onClick={() => onMessage(row)}>{SOCIAL_COPY.message}</button>
              <button type="button" onClick={() => onReply(row, "remove")}>{SOCIAL_COPY.remove}</button>
            </div>
          ) : null}
        </div>
      ))}
    </div>
  );
}

function FriendActions({ user, onAdd, onReply, onMessage }) {
  const status = user.friendship_status;
  if (status === "friends") {
    return (
      <div className="actions">
        <button type="button" className="primary" onClick={() => onMessage(user)}>{SOCIAL_COPY.message}</button>
        <button type="button" onClick={() => onReply(user, "remove")}>{SOCIAL_COPY.remove}</button>
      </div>
    );
  }
  if (status === "pending_incoming") {
    return (
      <div className="actions">
        <button type="button" className="primary" onClick={() => onReply(user, "accept")}>{SOCIAL_COPY.accept}</button>
        <button type="button" onClick={() => onReply(user, "decline")}>{SOCIAL_COPY.decline}</button>
      </div>
    );
  }
  if (status === "pending_outgoing") return <p className="helper">{SOCIAL_COPY.requested}</p>;
  return (
    <button type="button" className="primary" onClick={() => onAdd(user)}>{SOCIAL_COPY.addFriend}</button>
  );
}

export function ShareSheet({
  stock,
  problem,
  signedIn,
  onClose,
  onOpenProfile,
  appearance = "day",
}) {
  const [friends, setFriends] = useState([]);
  const [friendId, setFriendId] = useState("");
  const [note, setNote] = useState("");
  const [status, setStatus] = useState("");
  const [sending, setSending] = useState(false);
  const open = Boolean(stock) || Boolean(problem);

  useEffect(() => {
    if (!open) return undefined;
    function onKey(event) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (!stock || !signedIn) {
      setFriends([]);
      return undefined;
    }
    let cancelled = false;
    getFriends()
      .then((data) => {
        if (cancelled) return;
        setFriends(friendLists(data).friends);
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

  if (!open) return null;
  const preview = stockPreviewFrom(stock);
  const origin = pageOrigin();
  const url = preview ? buildStockShareUrl(origin, preview.ticker, preview.share_url_path) : "";
  const linkText = preview ? shareLinkText(preview, origin) : "";
  const chosen = friends.find((friend) => (friend.user_id || friend.handle) === friendId) || null;

  async function copyOrShare() {
    const result = await shareWebLink(url, preview ? preview.company_name : "fun(d)");
    setStatus(shareStatusText(result));
  }

  async function sendToFriend(event) {
    event.preventDefault();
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
    <div className="sheet-backdrop share-backdrop" role="presentation" onClick={onClose}>
      <div
        className="sheet"
        role="dialog"
        aria-modal="true"
        aria-label={SOCIAL_COPY.shareSheetTitle}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="sheet-head">
          <h2 className="sheet-title">{SOCIAL_COPY.shareSheetTitle}</h2>
          <button type="button" className="sheet-close" onClick={onClose}>{SOCIAL_COPY.close}</button>
        </div>
        {problem && !preview ? <p className="error" role="alert">{problem}</p> : null}
        {preview ? (
          <div className="social-card-top share-preview">
            <LogoMark card={preview} />
            <div className="social-card-copy">
              <p className="social-name">{preview.company_name}</p>
              <p className="social-meta">{preview.ticker}</p>
              <PriceLine card={preview} appearance={appearance} />
            </div>
          </div>
        ) : null}
        {preview && signedIn ? (
          <form onSubmit={sendToFriend}>
            <h3 className="quiet-title">{SOCIAL_COPY.sendToFriend}</h3>
            {friends.length === 0 ? <p className="helper">{SOCIAL_COPY.noFriends}</p> : null}
            {friends.length > 0 ? (
              <div className="pill-row" role="listbox" aria-label={SOCIAL_COPY.sendToFriend}>
                {friends.map((friend) => (
                  <button
                    key={friend.user_id || friend.handle}
                    type="button"
                    className={(friend.user_id || friend.handle) === friendId ? "pill on" : "pill"}
                    aria-pressed={(friend.user_id || friend.handle) === friendId}
                    onClick={() => setFriendId(friend.user_id || friend.handle)}
                  >
                    {personLabel(friend)}
                  </button>
                ))}
              </div>
            ) : null}
            <Field label={SOCIAL_COPY.notePlaceholder}>
              <input
                value={note}
                onChange={(event) => setNote(event.target.value)}
                placeholder={SOCIAL_COPY.notePlaceholder}
              />
            </Field>
            <button type="submit" className="primary" disabled={!chosen || sending}>{SOCIAL_COPY.send}</button>
          </form>
        ) : null}
        {preview && !signedIn ? (
          <div className="state">
            <p>{SOCIAL_COPY.signInToSend}</p>
            <button type="button" onClick={onOpenProfile}>{SOCIAL_COPY.signedOutAction}</button>
          </div>
        ) : null}
        {preview ? (
          <>
            <button type="button" className="share-btn" onClick={copyOrShare}>{SOCIAL_COPY.shareLink}</button>
            {status ? <p className="status-note" role="status">{status}</p> : null}
            <ShareCode text={linkText || url} />
            <p className="helper">{SOCIAL_COPY.showCode}</p>
          </>
        ) : null}
      </div>
    </div>
  );
}
