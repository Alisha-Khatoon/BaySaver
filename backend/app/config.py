"""BaySaver configuration: every business rule and assumption lives here.

Values come from industry sources, or are marked ASSUMPTION so they can be
explained and tuned in one place.
"""
import os
from pathlib import Path

# Load backend/.env if present (KEY=value lines), so API keys never live in code.
_env = Path(__file__).resolve().parent.parent / ".env"
if _env.exists():
    # utf-8-sig: Windows editors sometimes add an invisible marker at the start of the
    # file, which would otherwise turn the first key into "\ufeffGROQ_API_KEY".
    for _line in _env.read_text(encoding="utf-8-sig").splitlines():
        if "=" in _line and not _line.lstrip().startswith("#"):
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

# --- Shop clock -------------------------------------------------------------
# Time is stored as integer minutes after opening: the CP-SAT solver only
# works with integers, and it avoids any date/timezone handling.
DEALER_NAME = "Riverside Auto Service"   # fictional multi-brand service centre (demo)
OPEN_HOUR = 7                      # service drive opens 7:00 AM
DAY_MINUTES = 11 * 60              # closes 6:00 PM -> 660 minutes
DEMO_DOW = 0                       # demo day is a Monday (0 = Mon ... 4 = Fri)
DEMO_NOW = 125                     # demo starts 9:05 AM, right after Sarah's diagnosis

# --- Shop size: a mid-size franchised dealership ---------------------------
NUM_BAYS = 10                      # B1-B8 full lifts, B9-B10 express lane
NUM_TECHS = 12

# --- Money (USD) ------------------------------------------------------------
LABOR_RATE_PER_HOUR = 165          # dealer rates $150-250/h; Reynolds 2026 ELR ~ $153-161
LOANER_PER_DAY = 45                # NADA: dealers spend $40-50/day per loaner
COURIER_BASE = 16                  # ASSUMPTION: flat fee per inter-store courier run
COURIER_PER_KM = 0.5               # ASSUMPTION
RUSH_FEE = 60                      # ASSUMPTION: next-morning expedite from a supplier

# Shadow cost, not a real payment: how strongly the optimiser avoids breaking a
# pickup promise. Each dealer sets its own; default ~ 1/3 of one future repair order.
PROMISE_BREAK_WEIGHT = 150
# Shadow cost per business hour a customer waits past their promise, so being 2 hours
# late is never "as good as" being 2 weeks late. ASSUMPTION, dealer-tunable.
DELAY_COST_PER_HOUR = 10

COURIER_RUNS = [240, 420]          # inter-store runs leave 11:00 AM and 2:00 PM
MOVE_OUT_MINUTES = 10              # lower and park a stalled car to free the bay
# Borrowing a part reserved for a later car is only offered if, even when the
# replacement courier is this late, the lender's promise still holds. ASSUMPTION.
BORROW_SAFETY_MARGIN_MIN = 90
EXPRESS_MAX_MINUTES = 45           # express-lane bays only take short maintenance jobs

# --- Part sources -----------------------------------------------------------
# Warranty and safety-critical jobs must use OEM (or OEM-approved superseded)
# parts. The validator enforces this.
OEM_ONLY_FOR = ("warranty", "safety_critical")

# --- Decision engine --------------------------------------------------------
# Fixed thread count so the same input gives the same plan on every machine (a laptop
# with 8 cores and a 0.1-CPU server must agree). Overridable for big servers.
SOLVER_WORKERS = int(os.getenv("SOLVER_WORKERS", "2"))
SOLVER_TIME_LIMIT_S = 2.0          # CP-SAT time box per plan (computer thinking time)
# How the scheduler trades promises against extra revenue. Dealer-configurable.
#   "promise_first": first minimise lateness; only then fill spare capacity (our default,
#                    matches the deck: "keep the promise first, then lowest true cost")
#   "balanced":      one weighted score; a walk-in may cost a little lateness
SCHEDULER_POLICY = "promise_first"
# 3-tier consent policy (who must approve a change)
AUTO_NOTIFY_MAX_LATE_MIN = 30      # <= this late, no price/part change: do it + text new ETA
# anything later, any price increase, any part substitution, or next-day -> ask the customer
ETA_QUANTILE = 0.8                 # honest ETA = 80th percentile of real delivery time

# Parts-aware booking: act on predictions by confidence and part cost.
LIKELY_PARTS_ORDER_CONFIDENCE = 0.70   # >= 70% and cheap -> reserve/order now
LIKELY_PARTS_HOLD_CONFIDENCE = 0.40    # 40-70% or expensive -> check + soft-hold
LIKELY_PARTS_CHEAP_PART_USD = 150      # cheap enough to be wrong about
READINESS_RISK_THRESHOLD = 0.60        # known-parts booking below this is at risk

# --- Optional integrations (from environment, never hard-coded) -----------
LLM_API_KEY = os.getenv("GROQ_API_KEY") or os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
# Groq shut down llama-3.3-70b-versatile on 16 Aug 2026; gpt-oss-120b is its recommended
# replacement. Any OpenAI-compatible endpoint works (set LLM_BASE_URL / LLM_MODEL).
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
LLM_TIMEOUT_S = 20
AGENT_MAX_STEPS = 16               # hard cap on tool calls per run (bounded autonomy)

TWILIO_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM = os.getenv("TWILIO_FROM", "")
TWILIO_TO_OVERRIDE = os.getenv("TWILIO_TO", "")   # demo phone: every message goes HERE, never to a customer
TWILIO_CHANNEL = os.getenv("TWILIO_CHANNEL", "sms")   # sms | whatsapp (Sandbox)
TWILIO_CONTENT_SID = os.getenv("TWILIO_CONTENT_SID", "")   # HX...: a Twilio template (trial WhatsApp allows only these)
TWILIO_CONTENT_VARIABLES = os.getenv("TWILIO_CONTENT_VARIABLES", "")   # optional JSON, e.g. {"1":"12/1","2":"3pm"}
CALLMEBOT_PHONE = os.getenv("CALLMEBOT_PHONE", "")    # demo only: free WhatsApp to the team's own phone
CALLMEBOT_APIKEY = os.getenv("CALLMEBOT_APIKEY", "")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")   # demo only: message to the team's own Telegram
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
# "every_change": the agent proposes, an advisor approves each fix with one tap (the deck's promise).
# "overrides_only": the engine's own picks apply at once; only overrides need a person.
ADVISOR_APPROVAL = os.getenv("ADVISOR_APPROVAL", "every_change")
WARM_UP = os.getenv("WARM_UP", "1") == "1"   # at startup, pre-solve the demo day so visitors don't wait


def clock(minutes: float) -> str:
    """Minute offset -> '9:05 AM' (adds '+Nd' for later days)."""
    m = int(round(minutes))
    day, m = divmod(m, 24 * 60)
    h, mm = divmod(m, 60)
    h += OPEN_HOUR
    day += h // 24
    h %= 24
    label = f"{h % 12 or 12}:{mm:02d} {'AM' if h < 12 else 'PM'}"
    return label if day == 0 else f"{label} (+{day}d)"
