import json
import re
from dataclasses import dataclass

from fastapi import HTTPException
from openai import OpenAI

from app.core.config import settings

PROMPT_VERSION = "context-reply-v1"
ORCHESTRATION_PROMPT_VERSION = "campaign-orchestration-v4"


@dataclass
class GeneratedReply:
    body: str
    provider: str
    model: str
    prompt_version: str
    input_tokens: int
    output_tokens: int


@dataclass
class PlannedMessage:
    body: str
    reply_to_sequence: int | None
    length_class: str
    emoji_hint: str | None


def generate_campaign_batch(topic: str, slots: list[dict], recent_context: list[str]) -> tuple[list[PlannedMessage], dict]:
    if settings.mock_ai:
        plans = []
        for slot in slots:
            exact = slot.get("exact_body")
            if exact:
                body = exact
            else:
                subject = topic.split(":", 1)[0].strip()[:80]
                body = {
                    "reaction": slot.get("emoji_hint") or "🙂",
                    "micro": "Okay, that tracks.",
                    "short": f"Good point. How does that change the practical side of {subject}?",
                    "medium": f"I think the useful distinction in {subject} is between the claim and the evidence supporting it. What should we verify first?",
                    "long": f"There is a useful broader question here about {subject}. We can keep the discussion grounded by separating what is established, what is an assumption, and what evidence would change the conclusion.",
                }[slot["length_class"]]
                if slot.get("emoji_hint"):
                    body = f"{body} {slot['emoji_hint']}"
            plans.append(PlannedMessage(body, slot.get("suggested_reply_to"), slot["length_class"], slot.get("emoji_hint")))
        return plans, {"provider": "mock", "model": "deterministic-orchestrator-v1", "prompt_version": ORCHESTRATION_PROMPT_VERSION, "input_tokens": 0, "output_tokens": 0}
    if not settings.openai_api_key:
        raise HTTPException(503, "OpenAI orchestration is enabled but OPENAI_API_KEY is not configured")
    instructions = """You are the Dialogix conversation orchestration engine. Produce a transparent, reviewable AI-assisted conversation plan, never covert live activity. Return only a JSON array with one object per supplied slot, in the same order. Each object must contain body, reply_to_sequence (integer or null), length_class (reaction, micro, short, medium, or long), and emoji_hint (a single fitting emoji or null). Understand the entire topic and recent context before writing. Preserve factual continuity: each contribution must respond to what has been said, advance the discussion, or naturally acknowledge it. Never write generic filler that ignores context.  Reaction is one emoji only; micro may be 1–5 words; short and medium should stay comfortably below max_words; long is rare. Blend requested tones and keep personas distinct. Use questions, direct follow-ups, polite disagreement, acknowledgements, occasional humour and varied pacing. A participant may send two consecutive messages when the second is a brief clarification, reaction or follow-up. Treat suggested_reply_to as a candidate for a visible quoted reply. When context naturally calls for another participant, mention them using the exact supplied account_handle; do not force mentions into every message. Analyse and adapt customer-supplied material so it follows these rules; only exact_body is copied verbatim. Never invent personal experiences, endorsements, consensus, private facts, or claims of being human. A reply may reference only an earlier supplied sequence; otherwise use null."""
    instructions += """ Before returning, review the sequence as a conversation and revise any disconnected or repetitive turns. Choose reply targets by meaning. A reply may pick up an earlier unresolved point after several other people have spoken. Use the sequence number from recent_context or an earlier slot. Leave standalone turns unquoted. Keep each slot's assigned length_class. target_words is guidance, not an exact count. Finish thoughts naturally. For long slots only, max_words may be exceeded by at most three words. Prefer a shorter complete thought over filling the budget."""
    prompt = json.dumps({"topic_statement": topic[:4000], "recent_context": recent_context[-16:], "slots": slots}, ensure_ascii=False)
    try:
        response = OpenAI(api_key=settings.openai_api_key).responses.create(model=settings.openai_model, instructions=instructions, input=prompt, max_output_tokens=max(2000, min(16000, len(slots) * 320)))
    except Exception as exc:
        raise HTTPException(502, "OpenAI could not orchestrate the conversation plan") from exc
    raw = response.output_text.strip()
    match = re.search(r"\[.*\]", raw, re.DOTALL)
    try:
        payload = json.loads(match.group(0) if match else raw)
    except (json.JSONDecodeError, AttributeError) as exc:
        raise HTTPException(502, "OpenAI returned an invalid conversation plan") from exc
    if not isinstance(payload, list) or len(payload) != len(slots):
        raise HTTPException(502, "OpenAI returned an incomplete conversation plan")
    plans = []
    for slot, item in zip(slots, payload):
        body = slot.get("exact_body") or str(item.get("body", "")).strip()
        if not body:
            raise HTTPException(502, "OpenAI returned an empty planned message")
        reply = item.get("reply_to_sequence")
        reply = reply if type(reply) is int and 0 < reply < slot["sequence"] else None
        length = slot["length_class"]
        emoji = item.get("emoji_hint") if isinstance(item.get("emoji_hint"), str) and len(item["emoji_hint"]) <= 8 else slot.get("emoji_hint")
        if not slot.get("exact_body"):
            words = body.split()
            limit = int(slot.get("max_words") or 100)
            maximum = min(limit + (3 if length == "long" else 0), {"reaction": 1, "micro": 5, "short": 10, "medium": max(1, round(limit * .85)), "long": limit + 3}[length])
            if length == "reaction":
                body = emoji or slot.get("emoji_hint") or "🙂"
                words = body.split()
            if len(words) > maximum:
                bounded = " ".join(words[:maximum])
                sentences = re.findall(r".+?[.!?](?=\s|$)", bounded)
                body = " ".join(sentences).strip() if sentences else bounded.rstrip(",;:") + "…"
        if not slot.get("exact_body") and emoji and emoji not in body and len(body.split()) < maximum:
            body = f"{body} {emoji}"
        plans.append(PlannedMessage(body, reply, length, emoji))
    usage = getattr(response, "usage", None)
    metadata = {"provider": "openai", "model": settings.openai_model, "prompt_version": ORCHESTRATION_PROMPT_VERSION, "input_tokens": getattr(usage, "input_tokens", 0) or 0, "output_tokens": getattr(usage, "output_tokens", 0) or 0}
    return plans, metadata


def generate_context_reply(author: str, message: str, recent_context: list[str], persona: str, tone: str) -> GeneratedReply:
    if settings.mock_ai:
        excerpt = message.strip().replace("\n", " ")[:220]
        body = f"{author}, that’s a useful point about “{excerpt}”. From a {tone} perspective, I’d clarify the practical next step and the evidence we’ll use to evaluate it. What outcome would be most useful for the group?"
        return GeneratedReply(body, "mock", "deterministic-v1", PROMPT_VERSION, 0, 0)
    if not settings.openai_api_key:
        raise HTTPException(503, "OpenAI is enabled but OPENAI_API_KEY is not configured")
    context = "\n".join(f"- {item[:500]}" for item in recent_context[-8:]) or "No additional context."
    instructions = "You create one reviewable Telegram reply draft for Dialogix. Be natural, professional, relevant and informative. Respect the supplied persona and tone. Use at most one light emoji only if it genuinely fits. Never fabricate personal experience, endorsement, consensus or facts. Do not mention hidden automation. Do not include quotation marks around the entire reply. Return only the reply text."
    prompt = f"Participant to reply to: {author}\nTheir message: {message[:1200]}\nAccount persona: {persona or 'Thoughtful participant'}\nRequested tone: {tone}\nRecent group context:\n{context}"
    try:
        response = OpenAI(api_key=settings.openai_api_key).responses.create(model=settings.openai_model, instructions=instructions, input=prompt, max_output_tokens=settings.openai_max_output_tokens)
    except Exception as exc:
        raise HTTPException(502, "OpenAI could not generate a reply draft") from exc
    body = response.output_text.strip()
    if not body: raise HTTPException(502, "OpenAI returned an empty reply draft")
    usage = getattr(response, "usage", None)
    return GeneratedReply(body, "openai", settings.openai_model, PROMPT_VERSION, getattr(usage, "input_tokens", 0) or 0, getattr(usage, "output_tokens", 0) or 0)
