"""Bounded "car buddy" conversation engine — MOD-028 (SPECS §19.6).

A goal-driven state machine: it walks a fixed checklist of fields, asks one
at a time in a warm persona, and ALWAYS ends within `MAX_TURNS` — whether the
checklist was completed or the budget ran out.

The two model-facing operations — extracting a value from a reply and
composing the next question — are injected callables, so the engine runs in
tests with deterministic fakes: no WhatsApp, no LLM.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Awaitable, Callable

# How many turns the conversation may run before it must end (AC: bounded).
MAX_TURNS = 8

# A stable, prompt-cache-friendly persona block (ARCH-025).
BUDDY_PERSONA = (
    "You are Torqe's car buddy — a warm, friendly check-in companion. You "
    "ask the owner a few short, easy questions about how they use their car. "
    "One question at a time, casual and brief. You are not a salesperson and "
    "never recommend paid work — you are only here to get to know their car."
)


@dataclass(frozen=True)
class BuddyField:
    """One field the buddy conversation aims to gather."""

    name: str
    target: str            # "vehicle_usage" | "customer_context"
    question_hint: str      # a warm question to ask for this field
    allowed: tuple[str, ...] | None  # closed value set, or None for free text


# The fixed checklist — the conversation's goal (SPECS §19.6).
CHECKLIST: tuple[BuddyField, ...] = (
    BuddyField(
        name="trip_pattern",
        target="vehicle_usage",
        question_hint=(
            "What are most of your drives like — quick short trips, a mix, "
            "or longer highway runs?"
        ),
        allowed=("short_trips", "mixed", "long_highway"),
    ),
    BuddyField(
        name="use_type",
        target="vehicle_usage",
        question_hint=(
            "And who's the car mostly for — just you, the family, or work?"
        ),
        allowed=("personal", "family", "commercial"),
    ),
    BuddyField(
        name="recent_issue",
        target="customer_context",
        question_hint=(
            "Anything you've noticed about the car lately — a sound, a "
            "feeling, anything at all?"
        ),
        allowed=None,
    ),
)

_FIELDS_BY_NAME = {f.name: f for f in CHECKLIST}

# Injected model-facing callables.
Extractor = Callable[[str, BuddyField], Awaitable[str | None]]
Composer = Callable[[BuddyField, dict[str, str]], Awaitable[str]]


@dataclass
class BuddyState:
    """The mutable conversation state — small enough to persist as JSON."""

    gathered: dict[str, str] = field(default_factory=dict)
    turns: int = 0
    asked_field: str | None = None


@dataclass(frozen=True)
class BuddyTurn:
    """The result of one engine step."""

    state: BuddyState
    message: str
    done: bool


def next_pending_field(state: BuddyState) -> BuddyField | None:
    """The first checklist field not yet gathered, or None when all are in."""
    for field_def in CHECKLIST:
        if field_def.name not in state.gathered:
            return field_def
    return None


def is_complete(state: BuddyState) -> bool:
    """True once every checklist field is gathered or the budget is spent."""
    return next_pending_field(state) is None or state.turns >= MAX_TURNS


def _closing_message(state: BuddyState) -> str:
    """A warm sign-off — acknowledges however much was gathered."""
    if next_pending_field(state) is None:
        return "Thanks so much — that's everything I needed. Take care!"
    return "No worries — thanks for chatting, we can pick this up another time!"


async def step(
    state: BuddyState,
    customer_message: str,
    *,
    extract: Extractor,
    compose: Composer,
) -> BuddyTurn:
    """Advance the conversation by one turn.

    Records an answer to the previously-asked field, counts the turn, then
    either asks the next pending field or ends. The conversation is opened by
    calling `step` with an empty `customer_message`.
    """
    # 1. Record an answer to whatever was last asked.
    if customer_message and state.asked_field:
        asked = _FIELDS_BY_NAME[state.asked_field]
        value = await extract(customer_message, asked)
        if value is not None:
            state.gathered[asked.name] = value

    # 2. Spend a turn.
    state.turns += 1

    # 3. End if the checklist is done or the budget is exhausted.
    pending = next_pending_field(state)
    if pending is None or state.turns >= MAX_TURNS:
        return BuddyTurn(state=state, message=_closing_message(state), done=True)

    # 4. Otherwise ask the next field.
    state.asked_field = pending.name
    message = await compose(pending, state.gathered)
    return BuddyTurn(state=state, message=message, done=False)
