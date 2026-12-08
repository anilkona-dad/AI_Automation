# Pehla Kadam WhatsApp Support Triage

Automated first-pass WhatsApp student support triage and policy-grounded reply drafting for **Pehla Kadam** (fictional ed-tech company), built in **pure Python** with **\$0 API cost** and zero external dependencies.

---

## Deliverables Checklist

| Requirement | Deliverable in this Repo |
| --- | --- |
| 1. Tag all 200 messages into the 8 policy intents | [`src/triage_workflow.py`](src/triage_workflow.py) + [`outputs/output_sheet.csv`](outputs/output_sheet.csv) |
| 2. Draft policy-compliant replies for 10 messages (all 8 intents) | Included below, in [`SUBMISSION.md`](SUBMISSION.md), and in [`outputs/output_sheet.csv`](outputs/output_sheet.csv) |
| 3. Google Sheet columns `message_id, intent, draft_reply` | [`outputs/output_sheet.csv`](outputs/output_sheet.csv) (ready for `sheets.new` → Import) |
| 4. Cost per 1,000 messages & calculation | **\$0.00 / 1,000 messages** (see [Cost Analysis](#cost-per-1000-messages)) |
| 5. Reproducible workflow | [`src/triage_workflow.py`](src/triage_workflow.py), [`tests/test_workflow.py`](tests/test_workflow.py), & [`prompts/prompts.md`](prompts/prompts.md) |

---

## Repository Structure

```text
pehla-kadam-support/
├── .github/workflows/ci.yml       # GitHub Actions CI (Python 3.10–3.12)
├── data/
│   ├── reply_policy.txt           # 8 intents & 7 reply rules
│   └── support_messages_200.csv   # 200 Hinglish & English WhatsApp messages
├── outputs/
│   └── output_sheet.csv           # Tagged output (message_id, intent, draft_reply)
├── prompts/
│   └── prompts.md                 # Optional LLM prompts (Gemini / ChatGPT / Claude / n8n)
├── src/
│   ├── __init__.py
│   └── triage_workflow.py         # Pure-Python classifier, reply drafter & policy validator
├── tests/
│   ├── __init__.py
│   └── test_workflow.py           # Unit tests covering all 200 rows & edge cases
├── .gitignore
├── LICENSE
├── pyproject.toml
├── README.md
└── SUBMISSION.md
```

---

## Quickstart

Requires **Python 3.10+** (no `pip install` needed).

```bash
# Run the full triage pipeline (outputs -> outputs/output_sheet.csv)
python src/triage_workflow.py

# Run the automated verification test suite
python -m unittest discover -s tests -v
```

### Optional Flags
```bash
# Draft replies for all 200 messages instead of only the 10 selected IDs
python src/triage_workflow.py --draft-all --output outputs/output_all_drafts.csv

# Optional: run classification via Gemini API instead of pure Python
GEMINI_API_KEY=your_key python src/triage_workflow.py --mode gemini --model gemini-2.5-flash-lite
```

---

## How the Workflow Works

1. **Ordered Rule Classifier + Fuzzy Fallback (`classify_python`)**
   - Prioritizes disambiguation rules so overlapping phrases map accurately:
     - `stop_messages` & `payment_failed` are evaluated before `course_access` (so *"UPI se pay kiya, amount deducted, access nahi mila"* maps to `payment_failed`, while *"module 3 locked even after payment"* maps to `course_access`).
     - `job_guarantee_question` is evaluated before `certificate_not_received` (so *"after certificate will companies call me"* maps to `job_guarantee_question`).
   - Falls back to `difflib.SequenceMatcher` against canonical intent examples if unseen phrasing or typos appear.
2. **Policy-Grounded Reply Drafter (`draft_reply_python`)**
   - Detects Hinglish vs. English automatically and selects policy-compliant templates enforcing [`data/reply_policy.txt`](data/reply_policy.txt).
3. **Invariant & Policy Validator (`validate_outputs`)**
   - Verifies exact 200 `message_id` coverage, valid intent enum, `draft_reply` populated only on the 10 chosen messages, `< 60` words per reply, zero emojis, and single-line `stop_messages` replies.

---

## Results Summary (200 Messages)

| Intent | Count |
| --- | ---: |
| `price_question` | 34 |
| `stop_messages` | 33 |
| `refund_request` | 26 |
| `login_issue` | 25 |
| `certificate_not_received` | 24 |
| `job_guarantee_question` | 23 |
| `payment_failed` | 19 |
| `course_access` | 16 |
| **Total** | **200** |

### 10 Drafted Replies (All 8 Intents Covered)

| ID | Intent | Words | Draft Reply |
| --- | --- | ---: | --- |
| `M080` | `payment_failed` | 38 | Aapki pareshani ke liye maafi chahte hain. Agar payment fail hua hai aur paisa kat gaya hai, toh 5-7 working days mein auto-reversal ho jayega. Kripya apna UPI transaction ID share karein taaki hum status check kar sakein. |
| `M012` | `refund_request` | 45 | Namaste! Agar aapne course 7 din ke andar kharida hai aur 30% se kam dekha hai, toh aapko full refund mil jayega. Iske alawa refund nahi hota, par hum aapke liye course switch zaroor kar sakte hain. Kripya apna registered email ya phone share karein. |
| `M114` | `refund_request` | 49 | Hello! We offer a full refund within 7 days of purchase if less than 30% of the course has been watched. Otherwise, refunds are not available, though we would be happy to offer a course switch instead. Please share your registered email or phone number so we can check. |
| `M005` | `certificate_not_received` | 47 | Badhai ho test pass karne ke liye! Final test pass karne ke 24 ghante ke andar aapka certificate issue ho jata hai. Agar certificate par name correction karwana ho, toh usme 48 ghante lagte hain. 24 ghante baad apna dashboard check karein ya registered email share karein. |
| `M006` | `login_issue` | 42 | Namaste! Login OTP na aane par kripya 2-3 minute wait karein, network check karein, aur app ko restart karke dubara try karein. Agar phir bhi OTP nahi aata, toh apna registered mobile number ya email share karein taaki hum check kar sakein. |
| `M061` | `course_access` | 49 | Hello! Please log out and log back into the app to refresh your course access, and ensure you are signed in with the same email or phone used for payment. If module 3 still stays locked, please share your registered email or phone number so we can unlock it. |
| `M001` | `price_question` | 34 | Namaste! Spoken English course ka price Rs 249 hai (har regular course Rs 249 ka hai, aur Data Analytics Pro Rs 1,499 ka hai). Abhi koi discount code ya EMI option available nahi hai. |
| `M024` | `price_question` | 28 | Namaste! Data Analytics Pro course ka price Rs 1,499 hai aur baaki har course Rs 249 ka hai. Abhi EMI option ya koi discount code available nahi hai. |
| `M002` | `job_guarantee_question` | 29 | Hello! We do not offer any job, placement, or internship guarantee. Our courses focus on building practical skills through hands-on practice and provide a completion certificate once you finish. |
| `M004` | `stop_messages` | 15 | Aapko hamare messages se unsubscribe kar diya gaya hai, ab aapko koi message nahi aayega. |

---

## Cost per 1,000 Messages

- **Pure-Python Workflow (`--mode python`):** **\$0.00 per 1,000 messages**
  - **Calculation:** Runs 100% locally using standard-library regex precedence, `difflib` fallback, and deterministic templates — **0 API tokens** consumed. Measured runtime on `support_messages_200.csv` scales linearly to **~31 ms of CPU time per 1,000 messages**, which runs free inside any existing cron job or GitHub Actions free tier.
- **Optional LLM Fallback Comparison (`--mode gemini`, batch size = 25):**
  - On `gemini-2.5-flash-lite` (\$0.10/1M input, \$0.40/1M output): ~38,200 input + ~15,000 output tokens per 1,000 messages = **~\$0.00982** for full LLM tagging, or **~\$0.001–\$0.002** if used only as a fallback for ~10–15% unmatched messages.

---

## Importing into Google Sheets

1. Open `https://sheets.new`
2. Click **File → Import → Upload** and choose [`outputs/output_sheet.csv`](outputs/output_sheet.csv).
3. Select **Replace spreadsheet** → **Import data** and share the sheet link.
