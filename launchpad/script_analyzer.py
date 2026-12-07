import json
import os
import re
import traceback
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

PROMPT = """You are a YouTube & short-form video retention strategist.
Analyze the user's video script and return ONLY a valid JSON object with these exact keys:
{
  "is_valid_script": true or false (false if the input is gibberish, random letters, or not a real script),
  "score": integer from 0 to 100,
  "summary": "1-2 sentence overall verdict on pacing and retention",
  "hook_feedback": "Specific critique of the opening 3-5 seconds",
  "hook_rewrites": ["Punchier hook option 1", "Punchier hook option 2", "Punchier hook option 3"],
  "retention_risks": ["Specific line or section where viewers might drop off and why"],
  "broll_cues": ["Concrete visual or B-roll suggestion tied to a moment in the script"]
}

If the input is gibberish or not a real script, set is_valid_script to false, score to 0, explain why in summary, and return empty arrays for hook_rewrites, retention_risks, and broll_cues."""

FILLERS = {"basically", "actually", "literally", "just", "um", "uh", "like", "really", "very"}
HOOK_TRIGGERS = {"you", "your", "why", "how", "stop", "never", "secret", "mistake", "what", "best", "worst"}
CTA_WORDS = {"subscribe", "comment", "follow", "like", "link", "watch", "check", "below", "share"}


def _local_analyze(text: str, word_count: int, estimated_seconds: int) -> dict:
    words = re.findall(r"[A-Za-z']+", text.lower())
    letters = "".join(words)
    vowel_ratio = (sum(c in "aeiouy" for c in letters) / len(letters)) if letters else 0
    avg_len = (len(letters) / len(words)) if words else 0

    # Gibberish / sanity check
    if len(words) < 5 or vowel_ratio < 0.18 or avg_len > 11:
        return {
            "is_valid_script": False,
            "score": 0,
            "summary": "This doesn't look like a readable video script. Paste at least a couple of natural sentences.",
            "hook_feedback": "",
            "hook_rewrites": [],
            "retention_risks": [],
            "broll_cues": [],
            "word_count": word_count,
            "estimated_seconds": estimated_seconds,
        }

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    hook = sentences[0]
    hook_words = hook.split()
    hook_lower = set(re.findall(r"[a-z']+", hook.lower()))

    score = 72
    risks = []
    rewrites = []
    broll = []

    # 1. Hook analysis
    if len(hook_words) > 15:
        score -= 15
        hook_feedback = f"Your opening line is {len(hook_words)} words (~{round(len(hook_words)/2.5, 1)}s). Cut it under 15 words so viewers get the premise in the first 3–5 seconds."
    elif len(hook_words) < 4:
        score -= 5
        hook_feedback = f"Your opening is very short ({len(hook_words)} words). Make sure it immediately creates curiosity or states a payoff."
    else:
        score += 8
        hook_feedback = f"Solid opening length ({len(hook_words)} words). It fits cleanly inside the first 3–5 seconds."

    if "?" in hook or (hook_lower & HOOK_TRIGGERS):
        score += 8
    else:
        score -= 6
        hook_feedback += " Try addressing the viewer directly ('you') or opening with a question."

    if hook.lower().startswith(("hi ", "hey ", "hello ", "my name is")):
        score -= 12
        risks.append("Slow intro: starting with a greeting or self-introduction causes immediate drop-off. Start with the hook first.")

    # 2. Run-on sentences
    long_sentences = [s for s in sentences if len(s.split()) > 22]
    if long_sentences:
        score -= min(15, 5 * len(long_sentences))
        risks.append(f"Found {len(long_sentences)} long sentence(s) over 22 words. Break them into shorter beats for cleaner delivery.")

    # 3. Filler words
    found_fillers = sorted({w for w in words if w in FILLERS})
    if found_fillers:
        score -= min(10, 2 * len(found_fillers))
        risks.append(f"Filler words detected ({', '.join(found_fillers[:5])}). Trimming these will tighten your pacing.")

    # 4. Call-to-action check
    tail_words = set(words[int(len(words) * 0.75):])
    if tail_words & CTA_WORDS:
        score += 5
    else:
        risks.append("No clear call-to-action at the end. Add a quick prompt to comment, subscribe, or watch the next video.")

    # 5. Hook rewrites & B-roll cues
    rewrites = [
        f"Stop scrolling—here's what most people miss about {words[min(3, len(words)-1)]}.",
        "Wait until you see what happens in the next 15 seconds.",
        "I tested this so you don't have to—and the result surprised me.",
    ]
    broll = [
        "0:00–0:03: Start with a fast visual cut or bold on-screen caption reinforcing your opening line.",
        f"0:04–0:{min(59, max(8, estimated_seconds // 2)):02d}: Cut to B-roll or a screen recording to reset visual attention.",
        f"Final 5s (~0:{max(5, estimated_seconds - 5):02d}): Pop in an on-screen CTA graphic while delivering your closing line.",
    ]

    score = max(15, min(98, score))
    summary = (
        f"Strong pacing overall ({word_count} words, ~{estimated_seconds}s)."
        if score >= 75
        else f"Good foundation ({word_count} words, ~{estimated_seconds}s), but tightening your hook and trimming drop-off risks will boost retention."
    )

    return {
        "is_valid_script": True,
        "score": score,
        "summary": summary,
        "hook_feedback": hook_feedback,
        "hook_rewrites": rewrites,
        "retention_risks": risks or ["Pacing looks clean—just keep visual cuts moving every 3–5 seconds."],
        "broll_cues": broll,
        "word_count": word_count,
        "estimated_seconds": estimated_seconds,
    }


def analyze(script_text: str) -> dict:
    text = (script_text or "").strip()
    if len(text) < 20:
        return {"error": "Please paste a longer script (at least 20 characters)."}

    word_count = len(text.split())
    estimated_seconds = max(1, round(word_count / 2.5))
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()

    if api_key:
        try:
            client = genai.Client(api_key=api_key)
            res = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=f"{PROMPT}\n\nSCRIPT:\n{text}",
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.4,
                ),
            )
            result = json.loads(res.text)
            result["word_count"] = word_count
            result["estimated_seconds"] = estimated_seconds
            return result
        except Exception:
            traceback.print_exc()

    return _local_analyze(text, word_count, estimated_seconds)