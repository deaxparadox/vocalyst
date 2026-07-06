from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "AIFFICIENT"
    ENV: str = "development"

    POSTGRES_DB: str = "aifficient"
    POSTGRES_USER: str = "admin"
    POSTGRES_PASSWORD: str = "password"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 20190

    DATABASE_URL: str
    REDIS_URL: str

    API_PREFIX: str = "/api/v1"
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int

    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_NAME: str = "Aifficient"
    APP_LOGIN_URL: str = "http://localhost:5173/login"

    # ------------------------------------------------------------------
    # AWS SES — global SMTP relay used to send org-scoped outbound email.
    # The From identity is resolved per-organization (sender_name +
    # verified sender_email); these credentials are shared across all orgs.
    # ------------------------------------------------------------------
    AWS_SES_SMTP_HOST: str = ""
    AWS_SES_SMTP_PORT: int = 587
    AWS_SES_SMTP_USER: str = ""
    AWS_SES_SMTP_PASS: str = ""

    # Frontend-only visibility switch for AWS SES UI (sending-mode option,
    # sender settings/verification card). Purely cosmetic: backend routes,
    # the email_routing/organization_email APIs, and the database are
    # unaffected either way — an org already in SES mode keeps sending via
    # SES even when this is False. Exposed to the frontend via /auth/me.
    # Defaults True so existing deployments see no change unless they
    # explicitly opt out.
    SES_ENABLED: bool = True

    # IMAP settings for inbound email reply detection (legacy fallback)
    IMAP_HOST: str = ""
    IMAP_PORT: int = 993
    IMAP_USER: str = ""
    IMAP_PASSWORD: str = ""
    IMAP_USE_SSL: bool = True
    # Seconds to wait when polling IMAP for a reply during a test run
    IMAP_REPLY_CHECK_TIMEOUT_SECONDS: int = 30

    # ------------------------------------------------------------------
    # Inbound email webhook (SendGrid / Mailgun / generic)
    # ------------------------------------------------------------------
    # Shared secret used to verify inbound webhook deliveries.
    # SendGrid: set X-Webhook-Secret header to this value in the Inbound
    #   Parse settings.
    # Mailgun: set as your Mailgun webhook signing key; the handler verifies
    #   the HMAC-SHA256 signature 
    # Generic: include the value in an X-Webhook-Secret request header.
    # Leave empty to accept all requests (dev/test only).
    INBOUND_EMAIL_WEBHOOK_SECRET: str = ""

    # Maximum number of AI reply turns per conversation before it auto-closes.
    # Prevents infinite back-and-forth loops.
    EMAIL_CONVERSATION_MAX_TURNS: int = 10

    # LiveKit
    LIVEKIT_URL: str = "ws://localhost:7880"
    LIVEKIT_API_KEY: str = ""
    LIVEKIT_API_SECRET: str = ""
    LIVEKIT_TOKEN_TTL_MINUTES: int = 60
    LIVEKIT_DEFAULT_EMPTY_TIMEOUT: int = 300
    LIVEKIT_DEFAULT_MAX_PARTICIPANTS: int = 20
    LIVEKIT_PROD_DEFAULT_PROCESSES: int = 4

    # ElevenLabs TTS
    ELEVENLABS_API_KEY: str = ""
    ELEVENLABS_VOICE_ID: str = ""
    ELEVENLABS_MODEL_ID: str = "eleven_turbo_v2_5"
    ELEVENLABS_SAMPLE_RATE: int = 24000
    ELEVENLABS_AGENT_IDENTITY: str = "ai-agent"
    ELEVENLABS_AGENT_NAME: str = "AI Agent"
    # Output format used for in-browser voice previews (an mp3 profile the
    # ElevenLabs SDK can emit and an <audio> element can play directly).
    ELEVENLABS_PREVIEW_FORMAT: str = "mp3_44100_128"
    # Optional JSON array overriding/extending the curated voice registry.
    # See modules.tts.voice_registry. Empty string = use built-in defaults.
    TTS_VOICE_REGISTRY_JSON: str = ""
    # When True, voice is selected from VOICE_COUNTRY_MAP based on the lead's
    # E.164 country code. Only fires when the playbook has no voice_id set.
    # Safe to enable/disable at any time — requires only a process restart.
    COUNTRY_BASED_VOICE_ENABLED: bool = False
    # Full country-to-voice map as a JSON object. When empty, country-based
    # resolution returns unresolved and the caller uses ELEVENLABS_VOICE_ID.
    # See .env.example for the full schema and a ready-to-use sample config.
    VOICE_COUNTRY_MAP_JSON: str = ""
    # Default gender when playbook.voice_gender is None. Must be a value in
    # ALL_GENDERS ("male" or "female"). Invalid values fall back to "female".
    COUNTRY_BASED_VOICE_DEFAULT_GENDER: str = "female"
    # When False (default), any resolution miss (unknown country, country not
    # in map, null voice with no fallback) goes straight to ELEVENLABS_VOICE_ID.
    # When True, the resolver tries the curated registry as an extra P3 step
    # before giving up. Enable only after filling in VOICE_COUNTRY_MAP_JSON for
    # all expected calling countries — otherwise P3 silently assigns arbitrary
    # registry voices to unconfigured countries.
    COUNTRY_VOICE_REGISTRY_FALLBACK_ENABLED: bool = False

    # Deepgram STT
    DEEPGRAM_API_KEY: str = ""
    DEEPGRAM_MODEL: str = "nova-3"
    DEEPGRAM_LANGUAGE: str = "en"
    DEEPGRAM_INTERIM_RESULTS: bool = True
    DEEPGRAM_VAD_EVENTS: bool = True
    # Browser / low-latency test rooms — shorter silence before a FINAL.
    DEEPGRAM_ENDPOINTING_MS: int = 300
    DEEPGRAM_UTTERANCE_END_MS: int = 1000
    # PSTN phone calls — longer pauses before Deepgram closes a turn so brief
    # mid-sentence gaps do not trigger a premature agent reply.
    # 1200 ms prevents FINAL on natural conversational pauses (breathing,
    # thinking); 750 ms was too aggressive and caused mid-sentence interrupts.
    DEEPGRAM_PHONE_ENDPOINTING_MS: int = 1200
    DEEPGRAM_PHONE_UTTERANCE_END_MS: int = 2500
    # Seconds to wait after the SIP participant joins before playing the
    # opening line. participant_connected fires before LiveKit has routed
    # the TTS track through the SIP bridge to the caller's earpiece; audio
    # published immediately is dropped at the media layer, causing the
    # intro to sound like it starts mid-sentence. 0.7 s is sufficient for most
    # SIP/PSTN media negotiation windows; tune up if audio still drops at start.
    PHONE_OPENING_DELAY_SECONDS: float = 0.7
    DEEPGRAM_SMART_FORMAT: bool = True
    DEEPGRAM_PUNCTUATE: bool = True
    DEEPGRAM_STT_AGENT_IDENTITY: str = "ai-stt-agent"
    DEEPGRAM_STT_AGENT_NAME: str = "AI STT Agent"
    # Drop FINAL transcripts below this Deepgram confidence. Filters
    # near-garbage (line noise, crosstalk, half-words) before it reaches
    # GPT and turns into a hallucinated reply. Kept low so genuine quiet or
    # accented speech is never discarded — only clear noise is dropped.
    STT_MIN_CONFIDENCE: float = 0.4

    # OpenAI / GPT-4o conversation engine
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str | None = None
    OPENAI_ORG_ID: str | None = None
    OPENAI_MODEL: str = "gpt-4o"
    # Lower temperature = more deterministic, less prone to inventing facts
    # on a live sales call. 0.3 keeps replies natural without the variance
    # that drives hallucination at 0.4+.
    OPENAI_TEMPERATURE: float = 0.3
    # Per-reply ceiling. Replies are meant to be 1-2 spoken sentences, so
    # this is a safety cap, not a target — 400 leaves headroom so a slightly
    # longer reply is never cut off mid-word (which sounds broken on voice).
    OPENAI_MAX_TOKENS: int = 400
    OPENAI_TIMEOUT_SECONDS: float = 30.0
    OPENAI_MAX_RETRIES: int = 2
    # ADR 0001: drive booking via LLM tool-calling instead of regex intent +
    # phase machine. OFF by default — the existing BookingHandler path is the
    # fallback until the tool path is validated on live calls (see spec §4).
    LLM_BOOKING_TOOLS_ENABLED: bool = False
    # Max tool round-trips per turn before forcing a text reply (safety cap).
    LLM_BOOKING_MAX_TOOL_ROUNDS: int = 3
    # ADR 0002 / Phase 4: route a dialed call to the separate LiveKit Agents worker
    # (dispatched by name) instead of spawning the in-process agent. OFF by default —
    # the embedded agent stays the default until the worker is validated on live calls.
    LIVEKIT_AGENT_WORKER_ENABLED: bool = False
    LIVEKIT_AGENT_NAME: str = "aifficient-booking"
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"
    OPENAI_EMBEDDING_BATCH_SIZE: int = 64
    # Application-level retries on top of the OpenAI SDK (which is set to 0).
    OPENAI_EMBEDDING_MAX_RETRIES: int = 2
    KNOWLEDGE_MAX_UPLOAD_BYTES: int = 25 * 1024 * 1024
    KNOWLEDGE_RETRIEVAL_TOP_K: int = 10
    KNOWLEDGE_MIN_SIMILARITY_SCORE: float = 0.75
    KNOWLEDGE_MAX_INDEXED_PAGES: int = 50
    KNOWLEDGE_PARALLEL_CRAWL_WORKERS: int = 10
    AI_MEMORY_TTL_SECONDS: int = 60 * 60 * 6  # 6h
    AI_MEMORY_MAX_TURNS: int = 24  # rolling window (user+assistant pairs)
    AI_QUALIFICATION_FRAMEWORK: str = "BANT"  # or MEDDICC
    AI_DEFAULT_PERSONA: str = "outbound_sdr"

    # ------------------------------------------------------------------
    # Interruption / recovery (barge-in pipeline)
    # ------------------------------------------------------------------

    # Use a Deepgram PARTIAL transcript with non-empty text as a *second*
    # barge-in trigger (in addition to SPEECH_STARTED). Improves
    # detection latency on carriers where VAD events are slow.
    BARGE_IN_ON_PARTIAL: bool = True
    # Minimum characters in a PARTIAL to count as a real interruption.
    # A 2-char threshold treated line noise / echo fragments ("uh", "ok",
    # stray tokens) as speech and cut the agent off. 15 chars (~3-4 words)
    # requires genuine intent before we interrupt the agent's own turn.
    BARGE_IN_PARTIAL_MIN_CHARS: int = 15
    # Barge-in on PSTN/phone-dialer calls. REQUIRED by the product spec so
    # prospects can interrupt mid-utterance ("natural conversation"). Safe to
    # keep on because false triggers are now suppressed upstream by the echo
    # filter (STT_ECHO_SIMILARITY_THRESHOLD), the confidence floor
    # (STT_MIN_CONFIDENCE), and BARGE_IN_PARTIAL_MIN_CHARS. Set False only as
    # an emergency stopgap if a specific carrier still leaks echo.
    PHONE_CALL_BARGE_IN_ENABLED: bool = True
    # Throttle: don't fire two barge-ins within this window (ms). Widened from
    # 250ms so a single speech burst (or its echo tail) can't double-trigger.
    BARGE_IN_COOLDOWN_MS: int = 500
    # A transcript whose similarity to a recent agent utterance is >= this is
    # treated as the agent's own voice echoing back over the line and dropped
    # (never sent to GPT, never used to trigger barge-in). 0.82 is strict
    # enough to avoid suppressing a prospect who genuinely echoes a phrase.
    STT_ECHO_SIMILARITY_THRESHOLD: float = 0.82
    # Number of interruption events to keep per call in Redis (FIFO).
    BARGE_IN_MAX_EVENTS_PER_CALL: int = 200
    # Text the agent speaks after entering RECOVERY because the LLM
    # failed irrecoverably for one turn.
    AI_RECOVERY_LLM_FALLBACK_TEXT: str = (
        "Sorry, I had a brief issue on my end. Could you say that again?"
    )
    # Text the agent speaks after a STT/TTS recovery so the lead doesn't
    # think the line dropped silently.
    AI_RECOVERY_PIPELINE_FALLBACK_TEXT: str = (
        "Apologies — I lost you for a moment. I'm back now, please go ahead."
    )

    # Per-turn retry policy for the LLM (independent of OpenAI SDK retries
    # which only cover transport errors; this layer adds backoff between
    # full HTTP attempts on rate limit / timeout / 5xx).
    AI_TURN_MAX_ATTEMPTS: int = 3
    AI_TURN_RETRY_BACKOFF_SECONDS: float = 0.4
    AI_TURN_TIMEOUT_SECONDS: float = 12.0

    # Deepgram socket reconnect.
    STT_MAX_RECONNECT_ATTEMPTS: int = 3
    STT_RECONNECT_BACKOFF_SECONDS: float = 0.5

    # ElevenLabs retry per utterance.
    TTS_MAX_ATTEMPTS: int = 2
    TTS_RETRY_BACKOFF_SECONDS: float = 0.3

    # LiveKit reconnect (we only attempt this once: a second failure
    # almost always means the room was destroyed).
    LIVEKIT_RECONNECT_ATTEMPTS: int = 1
    LIVEKIT_RECONNECT_BACKOFF_SECONDS: float = 1.0

    # Twilio PSTN
    # Account SID (AC...) — always required. Find it on the Twilio
    # console homepage; it is not a secret.
    TWILIO_ACCOUNT_SID: str = ""
    # Auth Token — only needed for X-Twilio-Signature validation. When
    # blank we force-disable signature validation.
    TWILIO_AUTH_TOKEN: str = ""
    # Optional API Key auth (preferred for production: scoped keys can
    # be rotated/revoked without touching the master auth token).
    # When both are set the SDK is initialised with API Key auth.
    TWILIO_API_KEY_SID: str = ""
    TWILIO_API_KEY_SECRET: str = ""
    TWILIO_PHONE_NUMBER: str = ""
    # Public base URL Twilio will hit for webhooks (must be HTTPS in prod).
    TWILIO_PUBLIC_BASE_URL: str = "http://localhost:8000"
    # If set, /telephony/webhooks/voice returns TwiML that dials the LiveKit
    # SIP gateway, bridging the PSTN leg into the AI agent's room.
    # Example: "sip.livekit.cloud" or "<region>.sip.livekit.cloud".
    LIVEKIT_SIP_URI: str = ""
    # LiveKit-originated outbound calling (preferred path). When set, the
    # backend dials the lead via LiveKit ``CreateSIPParticipant`` into the
    # agent's room instead of Twilio TwiML <Dial><Sip>. Provisioned by
    # ``scripts/setup_sip_trunk.py``.
    LIVEKIT_SIP_OUTBOUND_TRUNK_ID: str = ""
    # Ring timeout (seconds) for LiveKit-originated SIP calls.
    LIVEKIT_SIP_RING_TIMEOUT_SECONDS: float = 30.0
    # When False (dev), webhook signature validation is skipped.
    TWILIO_VALIDATE_SIGNATURE: bool = True
    # Default per-call timeouts.
    TWILIO_DIAL_TIMEOUT_SECONDS: int = 30
    TWILIO_CALL_RECORD: bool = False
    TWILIO_MAX_RETRIES: int = 2
    TWILIO_RETRY_BACKOFF_SECONDS: float = 5.0
    # Outbound caller-ID name shown on supported carriers.
    TWILIO_CALLER_ID_NAME: str = "Aifficient"

    # ------------------------------------------------------------------
    # Answering Machine Detection (AMD) + Voicemail Drop
    # ------------------------------------------------------------------
    # Master switch — when False the telephony layer never asks Twilio to
    # run AMD even if a campaign requests voicemail handling.
    TWILIO_AMD_ENABLED: bool = True
    # Twilio ``machine_detection`` mode: "Enable" (detect human vs machine)
    # or "DetectMessageEnd" (also wait for the greeting/beep to finish, which
    # is what you want before dropping a voicemail).
    TWILIO_AMD_MODE: str = "DetectMessageEnd"
    # Max seconds Twilio waits to classify the answer (3..59).
    TWILIO_AMD_TIMEOUT_SECONDS: int = 30
    # Asynchronous AMD. When True, Twilio fetches the voice TwiML (the
    # ``<Dial><Sip>`` bridge) IMMEDIATELY on answer and posts the AMD verdict
    # separately to ``async_amd_status_callback`` — so the human is bridged to
    # the AI agent within ~1s instead of waiting ~5s for synchronous AMD to
    # finish. Voicemail drop is then decided on the async callback, which
    # redirects the live call to the recording. Set False to restore the legacy
    # synchronous AMD path (voice TwiML gated on AMD completion).
    TWILIO_AMD_ASYNC: bool = True
    # Voicemail recording upload + validation.
    # Directory uploaded voicemail audio is written to (local FS until the
    # S3 integration lands — see deliverable notes).
    VOICEMAIL_UPLOAD_DIR: str = "uploads/voicemail"
    # Max upload size in bytes (default 5 MB).
    VOICEMAIL_MAX_BYTES: int = 5 * 1024 * 1024
    # Allowed audio content-types / extensions for uploads + configured URLs.
    VOICEMAIL_ALLOWED_FORMATS: str = "mp3,wav,x-wav,wave,ogg,mpeg,aac"
    # When True, configuring a voicemail by URL performs a best-effort network
    # HEAD request to confirm the URL is reachable + audio. Off by default so
    # CI / offline environments don't depend on the network.
    VOICEMAIL_URL_NETWORK_CHECK: bool = False
    # When True, reject voicemail URLs that Twilio cannot fetch over the public
    # internet (file://, localhost, loopback / private / link-local IPs,
    # ``*.local``). Twilio ``<Play>`` runs from Twilio's cloud, so a recording
    # behind a private address will silently fail to play. Disable only in
    # isolated dev where Twilio is mocked.
    VOICEMAIL_REQUIRE_PUBLIC_URL: bool = True
    # Public HTTP route uploaded recordings are served from (mounted onto
    # ``VOICEMAIL_UPLOAD_DIR``). The Twilio-reachable URL is
    # ``{TWILIO_PUBLIC_BASE_URL}{VOICEMAIL_PUBLIC_ROUTE}/{filename}``.
    VOICEMAIL_PUBLIC_ROUTE: str = "/media/voicemail"

    # ------------------------------------------------------------------
    # AWS / S3 — call recording storage
    # ------------------------------------------------------------------
    # On EC2 with an IAM role these can be left blank; boto3 auto-discovers
    # the role credentials. Set them explicitly when using IAM user keys.
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_REGION: str = "eu-west-2"
    # Bucket where completed call recordings are stored.
    S3_RECORDINGS_BUCKET: str = ""
    # Bucket for uploaded knowledge-base documents. Falls back to recordings bucket.
    S3_KNOWLEDGE_BUCKET: str = ""
    # Local directory for knowledge uploads (dev). When set, S3 is skipped.
    KNOWLEDGE_LOCAL_STORAGE_DIR: str = ""
    # Lifetime of presigned GET URLs returned to the frontend (seconds).
    S3_PRESIGNED_URL_EXPIRES: int = 3600
    # Delete the Twilio-hosted copy after a successful S3 upload to avoid
    # double storage charges. Set False to keep the Twilio copy as backup.
    RECORDING_DELETE_FROM_TWILIO: bool = True

    # ------------------------------------------------------------------
    # Pinecone — Company Knowledge Base vector store
    # ------------------------------------------------------------------
    # Master switch. When False, :class:`PineconeService.is_configured` is
    # False and callers receive :class:`PineconeConfigError` on use.
    PINECONE_ENABLED: bool = False
    PINECONE_API_KEY: str = ""
    # Prefer host (serverless indexes). Fall back to name when host unset.
    PINECONE_INDEX_HOST: str = ""
    PINECONE_INDEX_NAME: str = ""
    # Optional prefix prepended to each org UUID namespace (e.g. "dev-").
    PINECONE_NAMESPACE_PREFIX: str = ""
    PINECONE_DEFAULT_TOP_K: int = 5

    # ------------------------------------------------------------------
    # Firecrawl — Company Knowledge Base website ingestion
    # ------------------------------------------------------------------
    FIRECRAWL_ENABLED: bool = False
    FIRECRAWL_API_KEY: str = ""
    # Optional override for self-hosted Firecrawl instances.
    FIRECRAWL_API_URL: str = ""
    FIRECRAWL_DEFAULT_CRAWL_LIMIT: int = 20
    FIRECRAWL_POLL_INTERVAL_SECONDS: int = 5

    # ------------------------------------------------------------------
    # Crawl4AI — Docker-based website crawler (faster, no API cost)
    # ------------------------------------------------------------------
    CRAWL4AI_ENABLED: bool = False
    # URL of the Crawl4AI Docker service (matches docker-compose service name).
    CRAWL4AI_API_URL: str = "http://crawl4ai:11235"
    # Optional bearer token when the Crawl4AI container is secured.
    CRAWL4AI_API_TOKEN: str = ""
    # URLs sent per batch request to Crawl4AI.
    CRAWL4AI_BATCH_SIZE: int = 10
    # Concurrent batch requests in flight at once.
    CRAWL4AI_WORKERS: int = 5
    # Seconds to wait for a single crawl task before timing out.
    CRAWL4AI_TIMEOUT_SECONDS: int = 30

    # When True, the campaign execution worker places a real outbound
    # telephony call (Twilio + AMD + voicemail drop) per lead instead of the
    # legacy LLM-plan stub. The terminal call outcome is reconciled back onto
    # the execution via the Twilio status webhook. Off by default so existing
    # deployments/tests keep the in-process plan behaviour until telephony is
    # provisioned.
    CAMPAIGN_TELEPHONY_DIALING_ENABLED: bool = False

    # ------------------------------------------------------------------
    # Campaign dispatch transport (Celery -> FastAPI)
    # ------------------------------------------------------------------
    # The realtime AI agent (LiveKit room, STT/LLM/TTS sessions, SIP bridge)
    # MUST run inside the long-lived FastAPI/uvicorn event loop. The Celery
    # scheduler runs each tick in a short-lived ``asyncio.run`` loop that is
    # torn down the moment the coroutine returns — spawning the agent there
    # orphaned its background task and killed the shared async LiveKit/Redis
    # clients ("Event loop is closed" / "Future attached to a different loop").
    #
    # When True (default) the scheduler does NOT originate calls itself: it
    # builds the dial payload and sends an authenticated internal HTTP request
    # to ``POST {INTERNAL_API_BASE_URL}{API_PREFIX}/telephony/calls`` so the
    # FastAPI process owns room creation + agent lifecycle. Set False only to
    # restore the legacy in-process ``asyncio.run`` dial path (tests / debug).
    CAMPAIGN_DISPATCH_VIA_HTTP: bool = True
    # Base URL of the FastAPI process the scheduler dispatches calls to. In a
    # single-host bare-metal/PM2 deploy this is the local uvicorn bind.
    INTERNAL_API_BASE_URL: str = "http://localhost:8000"
    # Shared secret authenticating service-to-service calls (sent as the
    # ``X-Internal-Token`` header). Falls back to ``JWT_SECRET`` when unset so
    # the feature works out of the box on a single-tenant host; set an explicit
    # value in multi-host deployments.
    INTERNAL_SERVICE_TOKEN: str = ""
    # HTTP timeout (seconds) for the scheduler -> FastAPI dispatch request.
    CAMPAIGN_DISPATCH_HTTP_TIMEOUT_SECONDS: float = 30.0

    # ------------------------------------------------------------------
    # Google Calendar integration
    # ------------------------------------------------------------------
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    # Must match the Authorized Redirect URI configured in Google Cloud Console.
    GOOGLE_REDIRECT_URI: str
    # Gmail send OAuth (customer-owned email) — separate redirect from calendar.
    GOOGLE_EMAIL_REDIRECT_URI: str
    # Fernet key for encrypting OAuth tokens at rest.
    # Generate: from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())
    TOKEN_ENCRYPTION_KEY: str = ""

    # ------------------------------------------------------------------
    # Microsoft 365 email integration (delegated Mail.Send via Graph)
    # ------------------------------------------------------------------
    MICROSOFT_CLIENT_ID: str = ""
    MICROSOFT_CLIENT_SECRET: str = ""
    MICROSOFT_EMAIL_REDIRECT_URI: str = (
        "https://api.tellaigent.ai/auth/microsoft/email/callback"
    )
    # Default meeting duration when no override is specified (minutes).
    CALENDAR_DEFAULT_DURATION_MINUTES: int = 30
    # How many days ahead to search for free slots.
    CALENDAR_SLOTS_LOOKAHEAD_DAYS: int = 7
    # Redis TTL for cached free-slot responses (seconds).
    CALENDAR_SLOTS_CACHE_TTL_SECONDS: int = 300
    # Don't offer a slot starting sooner than this many minutes from now. Without
    # a buffer the system can offer an end-of-day slot that has already passed by
    # the time the prospect confirms a few seconds later ("that time has already
    # passed"). Also gives the prospect realistic lead time to join.
    CALENDAR_MIN_LEAD_MINUTES: int = 30

    # Business timezone used to book a meeting when neither the lead nor the
    # campaign supplies one. REQUIRED (no default) and must be a valid IANA zone
    # (e.g. "Asia/Kolkata") — a booking product with no business timezone is a
    # misconfiguration that must fail at startup, never silently fall back to UTC
    # (which booked meetings at 5:30 AM). See ADR 0001 / Increment 2 spec §3.4.
    BUSINESS_DEFAULT_TIMEZONE: str

    @property
    def internal_service_token(self) -> str:
        """Effective shared secret for internal service-to-service auth."""

        return self.INTERNAL_SERVICE_TOKEN or self.JWT_SECRET

    @property
    def s3_knowledge_bucket(self) -> str:
        """Bucket used for knowledge-base document blobs."""

        return self.S3_KNOWLEDGE_BUCKET or self.S3_RECORDINGS_BUCKET

    # ------------------------------------------------------------------
    # Campaign call-scheduling engine (Celery Beat + pacing)
    # ------------------------------------------------------------------
    # Broker / result backend for Celery. Both fall back to ``REDIS_URL``
    # when unset so a single Redis instance powers memory, rate limiting
    # and the task queue in development.
    CELERY_BROKER_URL: str | None = None
    CELERY_RESULT_BACKEND: str | None = None
    # How often Celery Beat fires the campaign scheduler tick (seconds).
    CAMPAIGN_SCHEDULER_INTERVAL_SECONDS: float = 60.0
    # Default pacing applied when a campaign doesn't set its own. ``0`` on
    # either field means "unlimited" for that constraint.
    CAMPAIGN_DEFAULT_CALLS_PER_HOUR: int = 60
    CAMPAIGN_DEFAULT_MAX_CONCURRENT_CALLS: int = 5

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_JSON: bool = False

    # ------------------------------------------------------------------
    # Rate limiting (Redis-backed sliding-window per identity)
    # ------------------------------------------------------------------
    # Default budget per identity. Tightened for unauthenticated auth
    # endpoints (see RATE_LIMIT_AUTH_*).
    RATE_LIMIT_REQUESTS: int = 300
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    # Stricter bucket applied to the login/register/refresh endpoints so
    # an attacker can't brute force from one IP.
    RATE_LIMIT_AUTH_REQUESTS: int = 10
    RATE_LIMIT_AUTH_WINDOW_SECONDS: int = 60
    # Dedicated budget for expensive AI inference calls (POST /ai/generate,
    # POST /ai/converse). Lower than the general API budget to prevent
    # runaway cost amplification.
    RATE_LIMIT_AI_REQUESTS: int = 30
    RATE_LIMIT_AI_WINDOW_SECONDS: int = 60
    # Dedicated budget for outbound telephony calls (POST /telephony/calls).
    # Prevents a single AGENT from initiating hundreds of real Twilio calls/min.
    RATE_LIMIT_TELEPHONY_REQUESTS: int = 60
    RATE_LIMIT_TELEPHONY_WINDOW_SECONDS: int = 60
    # Dedicated budget for campaign activation (POST /campaigns/activate).
    # Prevents mass re-activation in tight loops.
    RATE_LIMIT_CAMPAIGN_ACTIVATE_REQUESTS: int = 20
    RATE_LIMIT_CAMPAIGN_ACTIVATE_WINDOW_SECONDS: int = 60
    # Set to False in tests / load-gen environments to disable the
    # middleware entirely.
    RATE_LIMIT_ENABLED: bool = True
    # Comma-separated path prefixes that bypass the limiter (CORS
    # preflights are handled separately by checking the request method).
    RATE_LIMIT_EXEMPT_PATHS: str = (
        "/api/v1/health,/health,/,"
        "/api/v1/telephony/webhooks,/api/v1/inbound/email,"
        "/docs,/openapi.json,/redoc,/favicon.ico"
    )

    @model_validator(mode="after")
    def validate_knowledge_settings(self) -> "Settings":
        if self.KNOWLEDGE_MAX_INDEXED_PAGES < 1:
            raise ValueError("KNOWLEDGE_MAX_INDEXED_PAGES must be at least 1")
        if self.KNOWLEDGE_MAX_INDEXED_PAGES > 1000:
            raise ValueError("KNOWLEDGE_MAX_INDEXED_PAGES must be at most 1000")

        if self.KNOWLEDGE_PARALLEL_CRAWL_WORKERS < 1:
            raise ValueError("KNOWLEDGE_PARALLEL_CRAWL_WORKERS must be at least 1")
        if self.KNOWLEDGE_PARALLEL_CRAWL_WORKERS > 100:
            raise ValueError("KNOWLEDGE_PARALLEL_CRAWL_WORKERS must be at most 100")

        if not 0.0 <= self.KNOWLEDGE_MIN_SIMILARITY_SCORE <= 1.0:
            raise ValueError("KNOWLEDGE_MIN_SIMILARITY_SCORE must be between 0.0 and 1.0")

        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(self.BUSINESS_DEFAULT_TIMEZONE)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(
                "BUSINESS_DEFAULT_TIMEZONE must be a valid IANA timezone "
                f'(e.g. "Asia/Kolkata"); got {self.BUSINESS_DEFAULT_TIMEZONE!r}'
            )

        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
