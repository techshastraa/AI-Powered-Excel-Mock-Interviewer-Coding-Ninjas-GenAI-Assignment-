

import os
import json
import time
import textwrap
import google.api_core.exceptions
from dataclasses import dataclass, asdict
from typing import List, Dict, Any, Optional

import streamlit as st

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY", None) if hasattr(st, "secrets") else None
if GEMINI_API_KEY:
    try:
        import google.generativeai as genai
        genai.configure(api_key=GEMINI_API_KEY)
        _GEMINI_AVAILABLE = True
    except Exception as e:
        _GEMINI_AVAILABLE = False
else:
    _GEMINI_AVAILABLE = False

@dataclass
class RubricScore:
    correctness: int
    completeness: int
    fluency: int           # Excel fluency / best-practice usage
    reasoning: int         # clarity and structureion
    notes: str

    def total(self) -> int:
        return self.correctness + self.completeness + self.fluency + self.reasoning


@dataclass
class QARecord:
    question_id: str
    question_text: str
    candidate_answer: str
    rubric: RubricScore



APP_TITLE = "AI‑Powered Excel Mock Interviewer"
DEFAULT_ROLE = "Data Analyst (Finance)"
DEFAULT_DIFFICULTY = "Mid"

QUESTION_BANK: List[Dict[str, Any]] = [
    {
        "id": "q1_monthly_total",
        "topic": "Pivot & Aggregation",
        "text": "You have a table with CustomerID, InvoiceDate, and Amount. How would you total Amount by month? Provide both a PivotTable and a formula-based approach if possible.",
        "hints": ["PivotTable with grouping by Month", "Helper column with EOMONTH + SUMIFS"],
    },
    {
        "id": "q2_lookup_price",
        "topic": "Lookup Functions",
        "text": "You need to fetch UnitPrice for a given SKU from a reference table. Which Excel function(s) would you use and why? Include error handling.",
        "hints": ["XLOOKUP exact match", "INDEX/MATCH legacy", "IFERROR"],
    },
    {
        "id": "q3_date_cleaning",
        "topic": "Data Cleaning & Date Math",
        "text": "Some dates are stored as text and months are inconsistent. Explain how you would normalize dates and compute a MonthKey that supports reliable grouping and analysis.",
        "hints": ["DATEVALUE/TEXT normalization", "EOMONTH", "Data type checks"],
    },
    {
        "id": "q4_chart_choice",
        "topic": "Charting & Communication",
        "text": "For monthly revenue with YoY comparison, which chart would you choose and why? Describe any enhancements for readability and comparison.",
        "hints": ["Clustered column + line", "Small multiples", "Labels/slicers"],
    },
    {
        "id": "q5_scenario",
        "topic": "What-if & Scenario Analysis",
        "text": "You must model the impact of a 5% price increase and a 3% volume decline across 12 months. Outline an Excel-based approach using scenarios or sensitivity tools.",
        "hints": ["Data Tables", "Scenario Manager", "Assumption cells"],
    },
]

FEW_SHOTS = [
    {
        "answer": "I'd insert a PivotTable, group InvoiceDate by Month, and sum Amount. That's it.",
        "score": {"correctness": 4, "completeness": 3, "fluency": 3, "reasoning": 3, "notes": "Solid pivot approach; lacks formula alternative and data cleaning mention."}
    },
    {
        "answer": "Use XLOOKUP(SKU, Ref[SKU], Ref[UnitPrice], \"Not Found\", 0). For older files, INDEX/MATCH. Add Data Validation on SKU input.",
        "score": {"correctness": 5, "completeness": 5, "fluency": 5, "reasoning": 4, "notes": "Robust; covers legacy and validation."}
    },
    {
        "answer": "Maybe VLOOKUP but not sure how to set it up.",
        "score": {"correctness": 2, "completeness": 1, "fluency": 1, "reasoning": 1, "notes": "Guesswork; missing specifics."}
    }
]


def initialize_interview():
    """Initialize all session state variables."""
    st.session_state.setdefault("started", False)
    st.session_state.setdefault("finished", False)
    st.session_state.setdefault("role", DEFAULT_ROLE)
    st.session_state.setdefault("difficulty", DEFAULT_DIFFICULTY)
    st.session_state.setdefault("current_index", 0)
    st.session_state.setdefault("records", [])  # list[QARecord as dict]
    st.session_state.setdefault("start_ts", time.time())
    st.session_state.setdefault("final_report", None)


def get_current_question() -> Dict[str, Any]:
    idx = st.session_state["current_index"]
    return QUESTION_BANK[idx]


def next_question():
    st.session_state["current_index"] += 1
    if st.session_state["current_index"] >= len(QUESTION_BANK):
        st.session_state["finished"] = True


def llm_prompt(role: str, difficulty: str, question: str, answer: str) -> str:
    """Build the system-style prompt for rubric-based scoring with JSON output."""
    rubric = textwrap.dedent(f"""
    You are an expert Excel interviewer for the role: {role}, difficulty: {difficulty}.
    Score the candidate's answer using the rubric below (0–5 each, integers only):
      - correctness: factual accuracy and the right Excel concepts
      - completeness: covers key steps, alternatives, and edge cases
      - fluency: Excel literacy and best-practice usage (modern functions, error handling)
      - reasoning: clarity, structure, and explanation quality

    Return ONLY a JSON object with this exact schema:
    {{
      "correctness": int,
      "completeness": int,
      "fluency": int,
      "reasoning": int,
      "notes": "short rationale, <= 80 words"
    }}

    Few-shot references (for calibration, do NOT copy text verbatim):
    """).strip()

    few_shots = []
    for ex in FEW_SHOTS:
        few_shots.append(f'- EX_ANSWER: "{ex["answer"]}" -> EX_SCORE: {json.dumps(ex["score"], ensure_ascii=False)}')
    few = "\n".join(few_shots)

    user_block = textwrap.dedent(f"""
    QUESTION:
    {question}

    CANDIDATE_ANSWER:
    {answer}
    """).strip()

    return rubric + "\n" + few + "\n\n" + user_block


import time
import google.api_core.exceptions

def evaluate_with_llm(role: str, difficulty: str, question: str, answer: str) -> RubricScore:
    """Calls Gemini to get a rubric score. Falls back to heuristic scoring offline or when quota is exceeded."""
    if _GEMINI_AVAILABLE:
        model = genai.GenerativeModel("gemini-1.5-pro")
        prompt = llm_prompt(role, difficulty, question, answer)

        retries = 3
        for attempt in range(retries):
            try:
                resp = model.generate_content([prompt])  # single-turn
                text = resp.text or "{}"

                # Attempt to locate JSON in the response
                start = text.find("{")
                end = text.rfind("}")
                obj = json.loads(text[start:end+1])

                return RubricScore(
                    correctness=int(obj.get("correctness", 0)),
                    completeness=int(obj.get("completeness", 0)),
                    fluency=int(obj.get("fluency", 0)),
                    reasoning=int(obj.get("reasoning", 0)),
                    notes=str(obj.get("notes", "")).strip()[:400],
                )

            except google.api_core.exceptions.ResourceExhausted as e:
                # Detect per-minute vs per-day quota
                wait_time = 60 if "PerMinute" in str(e) else 3600
                print(f"[Quota exceeded] {e}. Retrying in {wait_time}s (attempt {attempt+1}/{retries})...")
                time.sleep(wait_time)

            except Exception as e:
                print(f"[Gemini Error] {e}. Falling back to heuristic scoring.")
                break

        # If all retries fail → neutral fallback
        return RubricScore(3, 3, 3, 3, "LLM unavailable or quota exceeded; assigned neutral mid scores.")

    else:
        # -----------------------------
        # Heuristic scoring (no API)
        # -----------------------------
        a = answer.lower()
        correctness = 0
        completeness = 0
        fluency = 0
        reasoning = 0

        if "pivot" in a or "sumifs" in a or "eomonth" in a:
            correctness += 3
            fluency += 2
        if "xlookup" in a or "index" in a or "match" in a or "vlookup" in a:
            correctness += 3
            fluency += 2
        if "iferror" in a or "data validation" in a:
            completeness += 2
            fluency += 1
        if "scenario" in a or "data table" in a or "sensitivity" in a:
            correctness += 2
            completeness += 2
        if len(answer.split()) > 30:
            reasoning += 2
            completeness += 1
        if any(k in a for k in ["normalize", "datevalue", "text(", "format", "clean"]):
            correctness += 2
            completeness += 1

        # Clamp values 0..5
        correctness = max(0, min(5, correctness))
        completeness = max(0, min(5, completeness))
        fluency = max(0, min(5, fluency))
        reasoning = max(0, min(5, reasoning if reasoning else 1))  # ensure at least 1

        notes = "Heuristic scoring mode (no API key or quota exceeded)."
        return RubricScore(correctness, completeness, fluency, reasoning, notes)


def add_record(question: Dict[str, Any], answer: str, score: RubricScore):
    rec = QARecord(
        question_id=question["id"],
        question_text=question["text"],
        candidate_answer=answer,
        rubric=score,
    )
    st.session_state["records"].append(asdict(rec))


def build_final_report() -> Dict[str, Any]:
    records = st.session_state["records"]
    totals = [r["rubric"]["correctness"] + r["rubric"]["completeness"] + r["rubric"]["fluency"] + r["rubric"]["reasoning"] for r in records]
    overall = sum(totals)
    max_total = 20 * len(records)

    # Topic breakdown
    by_topic = {}
    for r in records:
        q = next(q for q in QUESTION_BANK if q["id"] == r["question_id"])
        topic = q["topic"]
        by_topic.setdefault(topic, {"score": 0, "count": 0})
        by_topic[topic]["score"] += r["rubric"]["correctness"] + r["rubric"]["completeness"] + r["rubric"]["fluency"] + r["rubric"]["reasoning"]
        by_topic[topic]["count"] += 1

    topic_summary = {t: round(v["score"] / (20 * v["count"]) * 100, 1) for t, v in by_topic.items()}

    strengths = []
    risks = []

    for t, pct in topic_summary.items():
        if pct >= 80:
            strengths.append(f"{t} ({pct}%)")
        elif pct <= 50:
            risks.append(f"{t} ({pct}%)")

    recommendation = "Proceed to next round" if overall >= 0.7 * max_total else ("Borderline — consider manager review" if overall >= 0.5 * max_total else "Reject — below threshold")

    return {
        "role": st.session_state["role"],
        "difficulty": st.session_state["difficulty"],
        "total_score": overall,
        "max_score": max_total,
        "percentage": round(overall / max_total * 100, 1) if max_total else 0.0,
        "topic_summary_pct": topic_summary,
        "strengths": strengths or ["N/A"],
        "risks": risks or ["N/A"],
        "recommendation": recommendation,
        "records": records,
    }


def download_report_button(report: Dict[str, Any]):
    """Offer a JSON download of the final report."""
    st.download_button(
        "Download Report (JSON)",
        data=json.dumps(report, indent=2, ensure_ascii=False),
        file_name="excel_mock_interview_report.json",
        mime="application/json",
        use_container_width=True
    )

def render_welcome():
    st.title(APP_TITLE)
    st.markdown("Automate Excel skill screening for Finance, Operations, and Data Analytics roles.")

    with st.form("config_form", clear_on_submit=False):
        role = st.selectbox("Role", ["Finance Analyst", "Operations Analyst", "Data Analyst (Finance)"], index=2)
        difficulty = st.selectbox("Difficulty", ["Junior", "Mid", "Senior"], index=1)
        start = st.form_submit_button("Start Interview")
        if start:
            st.session_state["role"] = role
            st.session_state["difficulty"] = difficulty
            st.session_state["started"] = True
            st.session_state["current_index"] = 0
            st.session_state["records"] = []
            st.session_state["finished"] = False


def render_question():
    q = get_current_question()
    st.subheader(f"Question {st.session_state['current_index']+1} of {len(QUESTION_BANK)}")
    st.markdown(f"**Topic:** {q['topic']}")
    st.write(q["text"])
    with st.expander("Hints (optional)"):
        st.write(" • " + "\n • ".join(q["hints"]))

    answer = st.text_area("Your answer:", key=f"answer_{q['id']}", height=160, placeholder="Type your approach, formulas, and reasoning...")
    col1, col2 = st.columns([1,1])
    with col1:
        submitted = st.button("Submit Answer", type="primary", use_container_width=True)
    with col2:
        skip = st.button("Skip", use_container_width=True)

    if submitted:
        if not answer.strip():
            st.warning("Please enter an answer or use Skip.")
            return
        with st.spinner("Evaluating your answer..."):
            score = evaluate_with_llm(st.session_state["role"], st.session_state["difficulty"], q["text"], answer.strip())
            add_record(q, answer.strip(), score)
        # Show feedback
        st.success("Evaluation ready.")
        st.markdown(f"**Scores** (0–5): Correctness **{score.correctness}**, Completeness **{score.completeness}**, Fluency **{score.fluency}**, Reasoning **{score.reasoning}**")
        st.markdown(f"**Feedback:** {score.notes}")
        st.divider()
        st.button("Next Question", on_click=next_question, type="secondary", use_container_width=True)

    if skip:
        zero = RubricScore(0,0,0,0,"Skipped by candidate.")
        add_record(q, "(skipped)", zero)
        next_question()


def render_finish():
    st.header("Final Summary Report")
    if st.session_state["final_report"] is None:
        st.session_state["final_report"] = build_final_report()
    r = st.session_state["final_report"]

    st.metric("Overall Score", f"{r['total_score']} / {r['max_score']}", f"{r['percentage']}%")
    st.write(f"**Role:** {r['role']} | **Difficulty:** {r['difficulty']}")
    st.write(f"**Recommendation:** {r['recommendation']}")

    st.subheader("Topic-wise Performance")
    for topic, pct in r["topic_summary_pct"].items():
        st.progress(min(1.0, pct/100), text=f"{topic}: {pct}%")

    st.subheader("Strengths")
    st.write(", ".join(r["strengths"]))
    st.subheader("Risks / Gaps")
    st.write(", ".join(r["risks"]))

    st.subheader("Detailed Per-Question Breakdown")
    for rec in r["records"]:
        with st.expander(f"{rec['question_id']} — scores: {rec['rubric']['correctness']}/{rec['rubric']['completeness']}/{rec['rubric']['fluency']}/{rec['rubric']['reasoning']}"):
            st.markdown(f"**Question:** {rec['question_text']}")
            st.markdown(f"**Answer:** {rec['candidate_answer']}")
            st.markdown(f"**Notes:** {rec['rubric']['notes']}")

    st.divider()
    download_report_button(r)
    st.button("Restart", on_click=lambda: st.session_state.update({"started": False, "finished": False, "records": [], "current_index": 0, "final_report": None}), use_container_width=True)


# -------------------------------
# Main
# -------------------------------

def main():
    initialize_interview()

    # Banner about evaluation mode (LLM or heuristic)
    mode = "Gemini LLM" if _GEMINI_AVAILABLE else "Heuristic (offline)"
    st.toast(f"Evaluation mode: {mode}", icon="🧠")

    if not st.session_state["started"]:
        render_welcome()
        return

    if st.session_state["finished"]:
        render_finish()
        return

    render_question()


if __name__ == "__main__":
    main()
