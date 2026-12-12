"""Request and response shapes for the Milestone 1 API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ApiErrorOut(BaseModel):
    """The JSON body every error response actually returns."""

    detail: str
    code: Literal[
        "not_found",
        "bad_request",
        "rate_limited",
        "data_unavailable",
        "server_error",
    ]


# OpenAPI only. These do not change the responses the handlers send.
# 405 is any method a path does not implement. The body is still {detail, code}.
API_ERROR_RESPONSES = {
    404: {"model": ApiErrorOut},
    405: {"model": ApiErrorOut},
    422: {"model": ApiErrorOut},
    500: {"model": ApiErrorOut},
}
# Onboarding is the only caller. It returns 400 for an unknown or empty list.
API_VALIDATION_RESPONSES = {
    400: {"model": ApiErrorOut},
    405: {"model": ApiErrorOut},
    422: {"model": ApiErrorOut},
    500: {"model": ApiErrorOut},
}
API_SERVER_RESPONSES = {
    405: {"model": ApiErrorOut},
    500: {"model": ApiErrorOut},
}
# Like and dislike return 400 when the company is inactive or outside the
# interests the user picked. Unlike does not, so it stays on API_ERROR_RESPONSES.
API_SWIPE_RESPONSES = {
    400: {"model": ApiErrorOut},
    **API_ERROR_RESPONSES,
}


class OnboardingIn(BaseModel):
    interests: list[str] = Field(default_factory=list)


class OnboardingOut(BaseModel):
    user_id: str
    interests: list[str] = Field(default_factory=list)


class UserInterestsOut(BaseModel):
    user_id: str
    interests: list[str] = Field(default_factory=list)
    resolved_pills: list[str] = Field(default_factory=list)


class InterestPillOut(BaseModel):
    slug: str
    label: str
    emoji: str
    group: str
    stock_count: int


class InterestGroupOut(BaseModel):
    slug: str
    label: str
    legacy_label: str
    emoji: str
    pills: list[InterestPillOut]


class InterestPillsOut(BaseModel):
    total_pills: int
    total_curated_stocks: int
    groups: list[InterestGroupOut]


class SwipeIn(BaseModel):
    user_id: str
    ticker: str
    # "discover" may like an active company outside onboarding interests.
    # Omitted requests stay on the swipe rules.
    source: Literal["swipe", "discover"] = "swipe"
    # Optional hints when Discover likes a stock that is not in the catalog yet.
    company_name: str | None = None
    logo_url: str | None = None
    current_price: float | None = None
    price_change_percent: float | None = None
    short_description: str | None = None


class SwipeOut(BaseModel):
    ok: bool
    user_id: str
    ticker: str
    matched: bool = False


class CardOut(BaseModel):
    ticker: str
    company_name: str
    short_name: str | None = None
    short_description: str | None = None
    current_price: float | None = None
    price_change_percent: float | None = None
    price_available: bool
    latest_news_headline: str | None = None
    latest_news_summary: str | None = None
    latest_news_date: str | None = None
    news_date_label: str | None = None
    news_available: bool
    news_status: str
    news_message: str | None = None
    # Separated from the headline. None when news_available is false, and
    # when the stored source, URL, or publish time is missing or unusable.
    latest_news_source: str | None = None
    latest_news_url: str | None = None
    latest_news_published_at: str | None = None
    quarterly_summary: str | None = None
    last_quarter_date: str | None = None
    quarter_label: str | None = None
    why_line: str
    interest: str
    logo_url: str | None = None
    because_liked: str | None = None
    # Curated sentences from the seed. The sparkline is cached daily closes,
    # or [] when fewer than two real points are stored.
    how_they_make_money: str | None = None
    bull_case: str | None = None
    bear_case: str | None = None
    sparkline_points: list[float] = Field(default_factory=list)
    # Seeded catalog companies are curated. Discover-saved other_public stocks are not.
    is_curated: bool = True
    # Company pill tags, and the subset that matched this user. Empty for a
    # Discover-saved other_public stock.
    interest_pills: list[str] = Field(default_factory=list)
    matched_pills: list[str] = Field(default_factory=list)


class CardsOut(BaseModel):
    cards: list[CardOut]


class MatchOut(CardOut):
    matched_at: str
    # Snapshot from the like, and the percent move versus the price on the card.
    # None when that price was not stored or cannot be shown.
    liked_price: float | None = None
    pct_since_liked: float | None = None


class MatchesOut(BaseModel):
    matches: list[MatchOut]


class UpdateOut(BaseModel):
    ticker: str
    lines: list[str]
    news_url: str | None = None


class AlertOut(BaseModel):
    id: int
    ticker: str
    short_name: str
    kind: str
    line: str
    created_at: str
    seen: bool
    url: str | None = None


class DigestItemOut(BaseModel):
    ticker: str
    short_name: str
    line: str


class DigestOut(BaseModel):
    date: str
    header: str
    items: list[DigestItemOut] = Field(default_factory=list)
    empty_line: str | None = None


class FilingOut(BaseModel):
    ticker: str
    short_name: str
    accession: str
    date_ny: str
    line: str
    filing_url: str | None = None


class UpdatesOut(BaseModel):
    updates: list[UpdateOut]
    alerts: list[AlertOut] = Field(default_factory=list)
    unseen_count: int = 0
    digest: DigestOut
    filings: list[FilingOut] = Field(default_factory=list)


class AlertsSeenIn(BaseModel):
    user_id: str


class AlertsSeenOut(BaseModel):
    unseen_count: int


class HealthOut(BaseModel):
    status: str
    database: str
    db_backend: Literal["postgresql", "sqlite"]
    companies_seeded: int
    finnhub_configured: bool
    # "on"/"off" keeps the existing web and iPhone live-quote indicator working.
    finnhub: Literal["on", "off"]
    background_refresh_enabled: bool


class CollectionItemOut(BaseModel):
    ticker: str
    name: str
    fact_line: str
    headline: str | None = None
    news_source: str | None = None
    news_date_label: str | None = None
    news_url: str | None = None


class CollectionOut(BaseModel):
    id: Literal["earnings_week", "moving", "in_news"]
    name: str
    subtitle: str
    updated_label: str
    updated_at: str
    helper: str | None = None
    items: list[CollectionItemOut]


class CollectionSectionOut(BaseModel):
    interest: str
    collections: list[CollectionOut]


class CollectionsOut(BaseModel):
    sections: list[CollectionSectionOut]


# GET /collections returns 400 for an interest outside the canonical ten.
COLLECTIONS_ERROR_RESPONSES = {
    400: {"model": ApiErrorOut},
    **API_ERROR_RESPONSES,
}


class DiscoverResultOut(BaseModel):
    state: Literal["catalog_public", "other_public", "private"]
    brand_name: str
    matched_alias: str | None = None
    parent_name: str | None = None
    ticker: str | None = None
    ownership_line: str
    note: str | None = None
    already_liked: bool = False
    card: CardOut | None = None
    # Logos for private and other_public come from the directory or Finnhub.
    # catalog_public copies card.logo_url. Prices are only filled for
    # other_public when a quote has a positive last price.
    logo_url: str | None = None
    current_price: float | None = None
    price_change_percent: float | None = None


class DiscoverSearchOut(BaseModel):
    query: str
    results: list[DiscoverResultOut] = Field(default_factory=list)
    empty_message: str | None = None


class DiscoverBarcodeOut(BaseModel):
    barcode: str
    state: Literal["catalog_public", "other_public", "private", "not_found"]
    product_name: str | None = None
    scanned_brand: str | None = None
    source: str | None = None
    lookup_available: bool = True
    result: DiscoverResultOut | None = None
    message: str | None = None


# Search returns 400 for a blank query and 422 for a limit outside 1..20.
# Barcode returns 400 for a code that is not 8 to 14 digits.
# Both return 404 when user_id is present and unknown.
API_DISCOVER_RESPONSES = {
    400: {"model": ApiErrorOut},
    404: {"model": ApiErrorOut},
    405: {"model": ApiErrorOut},
    422: {"model": ApiErrorOut},
    500: {"model": ApiErrorOut},
}


class NotificationRegisterIn(BaseModel):
    user_id: str
    expo_push_token: str


class NotificationRegisterOut(BaseModel):
    ok: bool
    user_id: str
    registered: bool


class NotificationPreferencesIn(BaseModel):
    user_id: str
    enabled: bool | None = None
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    timezone: str | None = None
    alert_big_moves: bool | None = None
    alert_earnings: bool | None = None
    alert_sec_filings: bool | None = None


class NotificationPreferencesOut(BaseModel):
    user_id: str
    enabled: bool
    quiet_hours_start: str
    quiet_hours_end: str
    timezone: str
    alert_big_moves: bool
    alert_earnings: bool
    alert_sec_filings: bool
    max_per_day: int = 2
    has_push_token: bool


# Register and preference updates return 400 for a bad token, clock, or timezone,
# and 404 when the user id is unknown. GET has no 400 of its own.
API_NOTIFICATION_RESPONSES = {
    400: {"model": ApiErrorOut},
    **API_ERROR_RESPONSES,
}


# Milestone 8 social layer. 401, 403, and 409 stay on the agreed error body.
API_SOCIAL_WRITE_RESPONSES = {
    400: {"model": ApiErrorOut},
    401: {"model": ApiErrorOut},
    403: {"model": ApiErrorOut},
    404: {"model": ApiErrorOut},
    405: {"model": ApiErrorOut},
    409: {"model": ApiErrorOut},
    422: {"model": ApiErrorOut},
    500: {"model": ApiErrorOut},
}
API_SOCIAL_READ_RESPONSES = {
    401: {"model": ApiErrorOut},
    403: {"model": ApiErrorOut},
    404: {"model": ApiErrorOut},
    405: {"model": ApiErrorOut},
    409: {"model": ApiErrorOut},
    422: {"model": ApiErrorOut},
    500: {"model": ApiErrorOut},
}
API_SOCIAL_PUBLIC_RESPONSES = {
    404: {"model": ApiErrorOut},
    405: {"model": ApiErrorOut},
    422: {"model": ApiErrorOut},
    500: {"model": ApiErrorOut},
}


class SocialProfileOut(BaseModel):
    user_id: str
    handle: str
    display_name: str
    share_activity: bool
    created_at: str


class SocialSessionOut(BaseModel):
    session_token: str
    profile: SocialProfileOut


class SocialOkOut(BaseModel):
    ok: bool


class RegisterIn(BaseModel):
    handle: str
    password: str
    display_name: str | None = None
    user_id: str | None = None


class LoginIn(BaseModel):
    handle: str
    password: str


class ProfileUpdateIn(BaseModel):
    display_name: str | None = None
    share_activity: bool | None = None


class UserSearchHitOut(BaseModel):
    user_id: str
    handle: str
    display_name: str
    friendship_status: Literal["none", "pending_outgoing", "pending_incoming", "friends"]


class UserSearchOut(BaseModel):
    users: list[UserSearchHitOut]


class FriendRequestIn(BaseModel):
    handle: str | None = None
    target_user_id: str | None = None


class FriendResolveIn(BaseModel):
    request_id: int | None = None
    handle: str | None = None


class FriendshipOut(BaseModel):
    request_id: int
    id: int
    status: Literal["pending", "accepted"]
    user_id: str
    handle: str
    display_name: str
    direction: Literal["incoming", "outgoing"]
    created_at: str


class FriendRequestOut(BaseModel):
    ok: bool
    friendship: FriendshipOut


class FriendEntryOut(BaseModel):
    request_id: int
    user_id: str
    handle: str
    display_name: str
    share_activity: bool
    since: str


class FriendsOut(BaseModel):
    friends: list[FriendEntryOut]
    incoming_requests: list[FriendEntryOut]
    outgoing_requests: list[FriendEntryOut]


class FeedItemOut(BaseModel):
    id: str
    actor_user_id: str
    actor_handle: str
    actor_display_name: str
    kind: Literal["liked_stock"]
    ticker: str
    company_name: str
    short_name: str | None = None
    logo_url: str | None = None
    current_price: float | None = None
    price_change_percent: float | None = None
    created_at: str


class ActivityFeedOut(BaseModel):
    items: list[FeedItemOut]


class StockShareOut(BaseModel):
    ticker: str
    company_name: str
    short_name: str | None = None
    logo_url: str | None = None
    short_description: str | None = None
    current_price: float | None = None
    price_change_percent: float | None = None
    price_available: bool
    interest: str | None = None
    is_curated: bool
    share_url_path: str


class StockPreviewOut(BaseModel):
    ticker: str
    company_name: str
    short_name: str | None = None
    logo_url: str | None = None
    current_price: float | None = None
    price_change_percent: float | None = None


class DirectMessageOut(BaseModel):
    id: int
    sender_user_id: str
    sender_handle: str | None = None
    recipient_user_id: str
    recipient_handle: str | None = None
    body: str | None = None
    ticker: str | None = None
    stock_preview: StockPreviewOut | None = None
    created_at: str
    read_at: str | None = None


class MessageThreadOut(BaseModel):
    peer_user_id: str
    peer_handle: str | None = None
    peer_display_name: str | None = None
    last_message: DirectMessageOut | None = None
    unread_count: int


class DirectMessagesOut(BaseModel):
    """Either a thread list or one thread. The unused key is omitted."""

    threads: list[MessageThreadOut] | None = None
    messages: list[DirectMessageOut] | None = None


class DirectMessageCreatedOut(BaseModel):
    message: DirectMessageOut


class MessageIn(BaseModel):
    recipient_user_id: str | None = None
    recipient_handle: str | None = None
    body: str | None = None
    ticker: str | None = None
