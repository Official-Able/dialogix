from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import AccountStatus, CampaignState, DraftStatus


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AccountOut(ORMModel):
    id: str
    display_name: str
    handle: str
    persona: str
    status: AccountStatus
    is_simulated: bool
    tone_profile: str
    hourly_message_limit: int
    connection_state: str
    phone_masked: str | None


class AccountCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    handle: str = Field(min_length=1, max_length=120)
    persona: str = Field(default="", max_length=240)
    tone_profile: str = Field(default="professional", max_length=80)
    hourly_message_limit: int = Field(default=12, ge=1, le=60)
    is_simulated: bool = True

    @field_validator("tone_profile")
    @classmethod
    def validate_tones(cls, value: str) -> str:
        tones = list(dict.fromkeys(item.strip().lower().replace(" ", "_") for item in value.split(",") if item.strip()))
        if not 1 <= len(tones) <= 5: raise ValueError("Select between one and five account tones")
        return ",".join(tones)


class AccountUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    handle: str | None = Field(default=None, min_length=1, max_length=120)
    persona: str | None = Field(default=None, max_length=240)
    tone_profile: str | None = Field(default=None, max_length=80)
    hourly_message_limit: int | None = Field(default=None, ge=1, le=60)

    @field_validator("tone_profile")
    @classmethod
    def validate_tones(cls, value: str | None) -> str | None:
        if value is None: return value
        tones = list(dict.fromkeys(item.strip().lower().replace(" ", "_") for item in value.split(",") if item.strip()))
        if not 1 <= len(tones) <= 5: raise ValueError("Select between one and five account tones")
        return ",".join(tones)


class TelegramConnectStart(BaseModel):
    account_id: str
    phone_number: str = Field(min_length=7, max_length=24)


class TelegramConnectVerify(BaseModel):
    connection_id: str
    code: str = Field(min_length=3, max_length=12)
    password: str | None = Field(default=None, max_length=128)


class TelegramConnectResend(BaseModel):
    connection_id: str


class TelegramGroupAuthorize(BaseModel):
    account_id: str
    account_ids: list[str] = Field(default_factory=list, max_length=10)
    telegram_chat_id: str
    title: str = Field(min_length=1, max_length=160)
    disclosure_text: str = Field(min_length=1, max_length=280)


class TelegramCommonGroups(BaseModel):
    account_ids: list[str] = Field(min_length=1, max_length=10)


class PilotSendInput(BaseModel):
    draft_id: str


class PilotContextSync(BaseModel):
    campaign_id: str
    account_id: str
    limit: int = Field(default=20, ge=1, le=50)


class ContextDraftCreate(BaseModel):
    account_id: str
    tone_profile: str | None = Field(default=None, max_length=80)


class GroupOut(ORMModel):
    id: str
    title: str
    disclosure_text: str
    is_simulated: bool
    telegram_chat_id: str | None = None
    is_authorized: bool = False


class CampaignInput(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    group_id: str
    start_at_utc: datetime
    end_at_utc: datetime
    timezone: str = "Africa/Lagos"
    target_min: int = Field(ge=1, le=10000)
    target_max: int = Field(ge=1, le=10000)
    max_words_per_message: int = Field(default=60, ge=1, le=300)
    account_ids: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_campaign(self):
        if self.end_at_utc <= self.start_at_utc:
            raise ValueError("end_at_utc must be after start_at_utc")
        if self.target_min > self.target_max:
            raise ValueError("target_min cannot exceed target_max")
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("timezone must be a valid IANA timezone") from exc
        if len(set(self.account_ids)) != len(self.account_ids):
            raise ValueError("account_ids must be unique")
        return self


class CampaignPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    start_at_utc: datetime | None = None
    end_at_utc: datetime | None = None
    timezone: str | None = None
    target_min: int | None = Field(default=None, ge=1, le=10000)
    target_max: int | None = Field(default=None, ge=1, le=10000)
    max_words_per_message: int | None = Field(default=None, ge=1, le=300)
    account_ids: list[str] | None = None


class CampaignReschedule(BaseModel):
    start_at_utc: datetime
    end_at_utc: datetime

    @model_validator(mode="after")
    def validate_window(self):
        if self.end_at_utc <= self.start_at_utc:
            raise ValueError("end_at_utc must be after start_at_utc")
        return self


class CampaignOut(ORMModel):
    id: str
    name: str
    group_id: str
    start_at_utc: datetime
    end_at_utc: datetime
    timezone: str
    target_min: int
    target_max: int
    max_words_per_message: int
    state: CampaignState
    auto_delivery_enabled: bool
    version: int
    account_ids: list[str]


class TopicCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    prompt: str = Field(min_length=1)


class TopicOut(TopicCreate, ORMModel):
    id: str
    campaign_id: str


class MessageCreate(BaseModel):
    body: str = Field(min_length=1)
    editable: bool = False
    tags: str = Field(default="", max_length=240)


class MessageOut(MessageCreate, ORMModel):
    id: str
    campaign_id: str


class SimulateRequest(BaseModel):
    message_count: int | None = Field(default=None, ge=1, le=10000)
    use_group_history: bool = False


class DraftPatch(BaseModel):
    body: str | None = Field(default=None, min_length=1)
    account_id: str | None = None
    scheduled_at_utc: datetime | None = None
    reply_to_draft_id: str | None = None
    emoji_hint: str | None = Field(default=None, max_length=16)


class DraftOut(ORMModel):
    id: str
    campaign_id: str
    account_id: str
    account_name: str
    body: str
    origin: str
    sequence: int
    scheduled_at_utc: datetime
    status: DraftStatus
    content_hash: str
    reply_to_draft_id: str | None = None
    length_class: str = "medium"
    emoji_hint: str | None = None


class LoginInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class AdminOtpInput(BaseModel):
    challenge_id: str
    code: str = Field(pattern=r"^\d{6}$")


class AdminOtpResendInput(BaseModel):
    challenge_id: str


class SignupInput(LoginInput):
    display_name: str = Field(min_length=2, max_length=120)


class VerifyEmailInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    code: str = Field(pattern=r"^\d{6}$")


class ResendVerificationInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class PasswordResetRequestInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class PasswordResetConfirmInput(PasswordResetRequestInput):
    code: str = Field(pattern=r"^\d{6}$")
    new_password: str = Field(min_length=8, max_length=128)


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=2, max_length=120)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class PlanRequestCreate(BaseModel):
    plan_id: str
    workspace_name: str = Field(min_length=2, max_length=120)


class PlanUpgradeRequest(BaseModel):
    plan_id: str


class RegisterInput(LoginInput):
    display_name: str = Field(min_length=2, max_length=120)
    workspace_name: str = Field(min_length=2, max_length=120)
    access_code: str = Field(min_length=12, max_length=64)


class RedeemInput(BaseModel):
    access_code: str = Field(min_length=12, max_length=64)


class PlanCreate(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]+$", min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=120)
    duration_days: int = Field(ge=1, le=3660)
    max_accounts: int = Field(ge=1, le=1000)
    max_active_campaigns: int = Field(ge=1, le=1000)
    max_campaign_hours: int = Field(ge=1, le=744)
    max_workspace_members: int = Field(ge=1, le=1000)
    monthly_ai_drafts: int = Field(ge=1, le=10_000_000)
    max_campaign_messages: int = Field(default=120, ge=1, le=100_000)
    report_retention_days: int = Field(default=30, ge=1, le=3650)
    is_free_trial: bool = False
    price_minor: int = Field(default=0, ge=0)
    currency: str = Field(default="NGN", min_length=3, max_length=3)
    show_price: bool = False
    is_custom: bool = False


class PlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    duration_days: int | None = Field(default=None, ge=1, le=3660)
    max_accounts: int | None = Field(default=None, ge=1, le=1000)
    max_active_campaigns: int | None = Field(default=None, ge=1, le=1000)
    max_campaign_hours: int | None = Field(default=None, ge=1, le=744)
    max_workspace_members: int | None = Field(default=None, ge=1, le=1000)
    monthly_ai_drafts: int | None = Field(default=None, ge=1, le=10_000_000)
    max_campaign_messages: int | None = Field(default=None, ge=1, le=100_000)
    report_retention_days: int | None = Field(default=None, ge=1, le=3650)
    price_minor: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    show_price: bool | None = None
    is_custom: bool | None = None
    is_active: bool | None = None


class PrivacyRequestCreate(BaseModel):
    request_type: str = Field(pattern=r"^(export|erasure)$")
    confirmation: str = Field(min_length=6, max_length=120)


class PrivacyRequestDecision(BaseModel):
    confirmation: str = Field(pattern=r"^ERASE PERSONAL DATA$")


class PlanQuote(BaseModel):
    price_minor: int = Field(ge=1)
    currency: str = Field(default="NGN", min_length=3, max_length=3)


class SupportTicketCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=254)
    category: str = Field(default="general", pattern=r"^(general|account|billing|telegram|campaign|technical)$")
    subject: str = Field(min_length=3, max_length=160)
    message: str = Field(min_length=10, max_length=5000)
    page_url: str = Field(default="", max_length=500)
    website: str = Field(default="", max_length=0)


class AccessCodeCreate(BaseModel):
    plan_id: str
    code_type: str = Field(default="free_pilot", pattern=r"^(free_pilot|professional_waiver)$")
    max_redemptions: int = Field(default=1, ge=1, le=10000)
    expires_at: datetime | None = None

