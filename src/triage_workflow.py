"""Pehla Kadam WhatsApp support triage workflow (Pure Python, $0 API cost).

Tags every message in support_messages_200.csv with exactly one of the 8 policy
intents and drafts policy-compliant replies for 10 selected messages.

Zero external dependencies (Python 3.10+ standard library only).

Usage:
  python triage_workflow.py
  python triage_workflow.py --input support_messages_200.csv --output output_sheet.csv
  python triage_workflow.py --draft-all   # Optional: draft replies for all 200 rows
"""

from __future__ import annotations

import argparse
import csv
import difflib
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

ALLOWED_INTENTS = (
    "payment_failed",
    "refund_request",
    "certificate_not_received",
    "login_issue",
    "course_access",
    "price_question",
    "job_guarantee_question",
    "stop_messages",
)

DEFAULT_DRAFT_IDS = (
    "M080",  # payment_failed (Hinglish)
    "M012",  # refund_request (Hinglish)
    "M114",  # refund_request (English)
    "M005",  # certificate_not_received (Hinglish)
    "M006",  # login_issue (Hinglish)
    "M061",  # course_access (English)
    "M001",  # price_question (Hinglish - Spoken English)
    "M024",  # price_question (Hinglish - EMI / 1499 course)
    "M002",  # job_guarantee_question (English)
    "M004",  # stop_messages (Hinglish)
)

# Ordered precedence rules:
# - stop_messages and payment_failed checked early so "paid ... access nahi mila"
#   maps to payment_failed rather than course_access.
# - job_guarantee_question checked before certificate_not_received so
#   "after certificate will companies call me" maps to job_guarantee_question.
INTENT_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "stop_messages",
        (
            r"\bunsubscribe\b",
            r"\bremove my number\b",
            r"\bstop sending messages\b",
            r"\bmat bhejo message\b",
            r"\bstop\b",
        ),
    ),
    (
        "payment_failed",
        (
            r"\bpayment failed\b",
            r"\btransaction failed\b",
            r"\bpayment pending\b",
            r"\bamount gone\b",
            r"\bamount deducted\b",
            r"\bmoney debited\b",
            r"\bpaisa kat gaya\b",
            r"\bupi se pay kiya\b",
        ),
    ),
    (
        "refund_request",
        (
            r"\brefund\b",
            r"\breturn my money\b",
            r"\bcancel my order\b",
        ),
    ),
    (
        "job_guarantee_question",
        (
            r"\bjob\b",
            r"\bplacement\b",
            r"\binternship\b",
            r"\bcompanies call\b",
        ),
    ),
    (
        "certificate_not_received",
        (
            r"\bcertificate\b",
            r"\btest pass kiya\b",
        ),
    ),
    (
        "login_issue",
        (
            r"\botp\b",
            r"\blogin\b",
            r"\blogout\b",
            r"\bforgot password\b",
            r"\buser not found\b",
        ),
    ),
    (
        "course_access",
        (
            r"\bmodule \d+ locked\b",
            r"\bcourse khul nahi raha\b",
            r"\bwhere do i find my purchased course\b",
            r"\bvideos are not loading\b",
            r"\baudio missing\b",
        ),
    ),
    (
        "price_question",
        (
            r"\bprice\b",
            r"\bdiscount\b",
            r"\bemi\b",
            r"\bmehenga\b",
        ),
    ),
)

# Canonical examples used as a zero-dependency fuzzy fallback for typos/unseen phrasings.
CANONICAL_EXAMPLES: tuple[tuple[str, str], ...] = (
    ("payment_failed", "payment failed money debited from account"),
    ("payment_failed", "upi se pay kiya amount deducted access nahi mila"),
    ("payment_failed", "paid 249 but shows payment pending"),
    ("refund_request", "bought by mistake yesterday need refund"),
    ("refund_request", "cancel my order and return my money"),
    ("refund_request", "refund process kya hai 3 din pehle liya tha"),
    ("certificate_not_received", "test pass kiya certificate kab milega"),
    ("certificate_not_received", "certificate pdf never came after final test"),
    ("certificate_not_received", "certificate download link not working"),
    ("login_issue", "otp nahi aa raha login ke liye"),
    ("login_issue", "cannot login says user not found"),
    ("login_issue", "forgot password no reset email"),
    ("login_issue", "app me login karte hi logout ho jata hai"),
    ("course_access", "module 3 locked even after payment"),
    ("course_access", "course khul nahi raha app me"),
    ("course_access", "videos are not loading audio missing in lesson"),
    ("price_question", "price kya hai spoken english ka"),
    ("price_question", "student discount milega is there any discount code"),
    ("price_question", "emi option hai kya 1499 wale course pe"),
    ("job_guarantee_question", "do you give placement guarantee 100% job guarantee"),
    ("job_guarantee_question", "internship dilwaoge kya course ke baad"),
    ("job_guarantee_question", "after certificate will companies call me"),
    ("stop_messages", "stop sending messages unsubscribe remove my number"),
    ("stop_messages", "mat bhejo message baar baar"),
)

HINGLISH_MARKERS = re.compile(
    r"\b("
    r"kya|hai|nahi|nhi|ka|ke|ki|kab|kaha|kyun|kaise|kitna|itna|mehenga|"
    r"milega|milegi|chahiye|chahye|paisa|kat|gaya|khul|khula|raha|rha|"
    r"baar|mat|bhejo|bhai|galti|din|pehle|liya|tha|dilwaoge|baad|"
    r"aa|jata|ho|karte|wale|pe|kiya|aaya|karwana|se|kar|me|mein"
    r")\b",
    flags=re.IGNORECASE,
)


def is_hinglish(message: str) -> bool:
    """Detect whether the customer message is written in Hinglish."""
    return bool(HINGLISH_MARKERS.search(message))


def classify_python(message: str) -> str:
    """Classify a message using ordered regex rules with a fuzzy-match fallback."""
    text = message.lower().strip()
    for intent, patterns in INTENT_PATTERNS:
        for pattern in patterns:
            if re.search(pattern, text):
                return intent

    best_intent = "course_access"
    best_score = -1.0
    for intent, example in CANONICAL_EXAMPLES:
        score = difflib.SequenceMatcher(None, text, example).ratio()
        if score > best_score:
            best_score = score
            best_intent = intent
    return best_intent


def draft_reply_python(message: str, intent: str) -> str:
    """Generate a <60-word, polite, emoji-free reply strictly following reply_policy.txt."""
    hinglish = is_hinglish(message)
    lower = message.lower()

    if intent == "stop_messages":
        if hinglish:
            return "Aapko hamare messages se unsubscribe kar diya gaya hai, ab aapko koi message nahi aayega."
        return "You have been unsubscribed from our messages and will not receive further messages from us."

    if intent == "payment_failed":
        if hinglish:
            return (
                "Aapki pareshani ke liye maafi chahte hain. Agar payment fail hua hai aur paisa "
                "kat gaya hai, toh 5-7 working days mein auto-reversal ho jayega. Kripya apna "
                "UPI transaction ID share karein taaki hum status check kar sakein."
            )
        return (
            "Sorry for the trouble. If your payment failed and money was debited, an "
            "auto-reversal happens within 5-7 working days. Please share your UPI transaction "
            "ID so we can check the status for you."
        )

    if intent == "refund_request":
        if hinglish:
            return (
                "Namaste! Agar aapne course 7 din ke andar kharida hai aur 30% se kam dekha hai, "
                "toh aapko full refund mil jayega. Iske alawa refund nahi hota, par hum aapke "
                "liye course switch zaroor kar sakte hain. Kripya apna registered email ya phone share karein."
            )
        return (
            "Hello! We offer a full refund within 7 days of purchase if less than 30% of the "
            "course has been watched. Otherwise, refunds are not available, though we would be "
            "happy to offer a course switch instead. Please share your registered email or phone number so we can check."
        )

    if intent == "certificate_not_received":
        if hinglish:
            return (
                "Badhai ho test pass karne ke liye! Final test pass karne ke 24 ghante ke andar "
                "aapka certificate issue ho jata hai. Agar certificate par name correction karwana ho, "
                "toh usme 48 ghante lagte hain. 24 ghante baad apna dashboard check karein ya registered email share karein."
            )
        return (
            "Hello! Certificates are issued within 24 hours of passing the final test, and name "
            "corrections take 48 hours. If it has been over 24 hours, please check your dashboard "
            "or share your registered email so we can resend your certificate."
        )

    if intent == "login_issue":
        if hinglish:
            return (
                "Namaste! Login OTP na aane par kripya 2-3 minute wait karein, network check karein, "
                "aur app ko restart karke dubara try karein. Agar phir bhi OTP nahi aata, toh apna "
                "registered mobile number ya email share karein taaki hum check kar sakein."
            )
        return (
            "Hello! Please double-check the email or phone number used at signup, restart the app, "
            "and check your spam folder for any reset email. If you still cannot log in, please share "
            "your registered email or phone number so we can help."
        )

    if intent == "course_access":
        if hinglish:
            return (
                "Namaste! Kripya app se logout karke usi email ya mobile number se dubara login karein "
                "jisse aapne payment kiya tha. Agar course ya module abhi bhi open nahi ho raha hai, "
                "toh kripya apna registered email ya phone share karein."
            )
        if "module 3" in lower:
            return (
                "Hello! Please log out and log back into the app to refresh your course access, and "
                "ensure you are signed in with the same email or phone used for payment. If module 3 "
                "still stays locked, please share your registered email or phone number so we can unlock it."
            )
        return (
            "Hello! Please log out and log back into the app with the email or phone used for payment, "
            "and ensure your app and internet connection are updated. If access still fails, share your "
            "registered email or phone number so we can fix it."
        )

    if intent == "price_question":
        if hinglish:
            if "spoken english" in lower:
                return (
                    "Namaste! Spoken English course ka price Rs 249 hai (har regular course Rs 249 ka hai, "
                    "aur Data Analytics Pro Rs 1,499 ka hai). Abhi koi discount code ya EMI option available nahi hai."
                )
            return (
                "Namaste! Data Analytics Pro course ka price Rs 1,499 hai aur baaki har course Rs 249 ka hai. "
                "Abhi EMI option ya koi discount code available nahi hai."
            )
        return (
            "Hello! Our regular courses are Rs 249 per course, and Data Analytics Pro is Rs 1,499. "
            "There are no discount codes right now and EMI is not available."
        )

    if intent == "job_guarantee_question":
        if hinglish:
            return (
                "Namaste! Hum job, placement ya internship ki guarantee nahi dete hain. Hamare courses "
                "aapko practical skills, practice aur completion certificate dete hain jisse aap apni "
                "taiyari mazboot kar sakein."
            )
        return (
            "Hello! We do not offer any job, placement, or internship guarantee. Our courses focus on "
            "building practical skills through hands-on practice and provide a completion certificate once you finish."
        )

    raise ValueError(f"Unsupported intent: {intent!r}")


def validate_outputs(
    rows: list[dict[str, str]],
    intents: dict[str, str],
    drafts: dict[str, str],
    expected_draft_ids: tuple[str, ...],
) -> None:
    """Enforce strict output & policy invariants."""
    expected_ids = [r["message_id"] for r in rows]
    if set(intents.keys()) != set(expected_ids) or len(intents) != len(expected_ids):
        raise AssertionError("Intent predictions do not cover exact input message_ids.")

    for mid, intent in intents.items():
        if intent not in ALLOWED_INTENTS:
            raise AssertionError(f"Invalid intent {intent!r} for {mid}")

    if set(drafts.keys()) != set(expected_draft_ids):
        raise AssertionError(
            f"Expected drafts for {expected_draft_ids}, got {tuple(sorted(drafts.keys()))}"
        )

    for mid, reply in drafts.items():
        words = reply.split()
        if not reply or len(words) >= 60:
            raise AssertionError(f"Reply for {mid} violates <60 words ({len(words)} words).")
        if not reply.isascii():
            raise AssertionError(f"Reply for {mid} contains non-ASCII/emoji characters: {reply!r}")
        if intents[mid] == "stop_messages" and ("\n" in reply or "\r" in reply):
            raise AssertionError(f"STOP reply for {mid} must be a single line.")


def call_gemini_optional(
    rows: list[dict[str, str]],
    *,
    api_key: str,
    model: str,
    batch_size: int,
    draft_ids: tuple[str, ...],
) -> tuple[dict[str, str], dict[str, str]]:
    """Optional Gemini API fallback mode (not needed in default pure-Python mode)."""
    system_prompt = (
        "Classify each message into exactly one of: "
        + ", ".join(ALLOWED_INTENTS)
        + ". Return JSON array of {message_id, intent}."
    )
    schema = {
        "type": "ARRAY",
        "items": {
            "type": "OBJECT",
            "properties": {
                "message_id": {"type": "STRING"},
                "intent": {"type": "STRING", "enum": list(ALLOWED_INTENTS)},
            },
            "required": ["message_id", "intent"],
        },
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    intents: dict[str, str] = {}
    for i in range(0, len(rows), batch_size):
        batch = [{"message_id": r["message_id"], "message": r["message"]} for r in rows[i : i + batch_size]]
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": json.dumps(batch, ensure_ascii=False)}]}],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
                "responseSchema": schema,
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Gemini API HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')}") from exc
        for item in json.loads(body["candidates"][0]["content"]["parts"][0]["text"]):
            intents[item["message_id"]] = item["intent"]
    drafts = {
        r["message_id"]: draft_reply_python(r["message"], intents[r["message_id"]])
        for r in rows
        if r["message_id"] in draft_ids
    }
    return intents, drafts


def main() -> None:
    parser = argparse.ArgumentParser(description="Pehla Kadam WhatsApp support triage workflow (Pure Python).")
    parser.add_argument("--input", default="data/support_messages_200.csv", help="Input CSV path.")
    parser.add_argument("--output", default="outputs/output_sheet.csv", help="Output CSV path.")
    parser.add_argument("--mode", choices=("python", "gemini"), default="python")
    parser.add_argument("--model", default="gemini-2.5-flash-lite")
    parser.add_argument("--batch-size", type=int, default=25)
    parser.add_argument(
        "--draft-all",
        action="store_true",
        help="Draft replies for every message instead of only the 10 selected IDs.",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    raw_in = Path(args.input)
    input_path = raw_in if raw_in.is_absolute() else (raw_in if raw_in.exists() else repo_root / raw_in)
    raw_out = Path(args.output)
    output_path = raw_out if raw_out.is_absolute() else repo_root / raw_out
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with input_path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    draft_ids = tuple(r["message_id"] for r in rows) if args.draft_all else DEFAULT_DRAFT_IDS

    start_ns = time.perf_counter_ns()
    if args.mode == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise SystemExit("GEMINI_API_KEY environment variable is required for --mode gemini.")
        intents, drafts = call_gemini_optional(
            rows,
            api_key=api_key,
            model=args.model,
            batch_size=args.batch_size,
            draft_ids=draft_ids,
        )
    else:
        intents = {r["message_id"]: classify_python(r["message"]) for r in rows}
        drafts = {
            r["message_id"]: draft_reply_python(r["message"], intents[r["message_id"]])
            for r in rows
            if r["message_id"] in draft_ids
        }
    elapsed_ms = (time.perf_counter_ns() - start_ns) / 1_000_000

    validate_outputs(rows, intents, drafts, draft_ids)

    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["message_id", "intent", "draft_reply"])
        for r in rows:
            mid = r["message_id"]
            writer.writerow([mid, intents[mid], drafts.get(mid, "")])

    counts = Counter(intents.values())
    per_1k_ms = elapsed_ms * (1000 / len(rows))
    print(f"Mode: {args.mode} | Processed {len(rows)} messages in {elapsed_ms:.2f} ms -> {output_path}")
    print(f"API Cost per 1,000 messages: $0.00 (pure Python, est. {per_1k_ms:.2f} ms CPU for 1,000 msgs)")
    print("Intent breakdown:")
    for intent in ALLOWED_INTENTS:
        print(f"  {intent:26s}: {counts[intent]}")


if __name__ == "__main__":
    main()
