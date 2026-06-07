"""
Service for scoring answers and deciding follow-ups.
Fully stateless: the client supplies the full question object.
"""
from app.core.config import settings
from app.rubrics.judge import score_answer
from app.schemas.answer import AnswerSubmission, ScoreResult


def evaluate_answer(submission: AnswerSubmission) -> ScoreResult:
    """
    Score the candidate's answer and decide whether to issue a follow-up.
    """
    q = submission.question

    judge_output = score_answer(
        question_prompt=q.prompt,
        competency=q.competency,
        expected_points=q.expected_answer_points,
        red_flags=q.red_flags,
        candidate_answer=submission.candidate_answer,
    )

    score = judge_output.score
    score_pct = (score / 5.0) * 100

    # Decide if a follow-up is needed
    current_followup_idx = submission.followup_index
    needs_followup = False
    next_followup = None
    next_followup_index = None

    if score < settings.SCORE_THRESHOLD:
        # Score is weak — issue next follow-up if any remain
        next_idx = 0 if current_followup_idx is None else current_followup_idx + 1
        max_idx = min(len(q.followups), settings.MAX_FOLLOWUPS_PER_QUESTION) - 1

        if next_idx <= max_idx and next_idx < len(q.followups):
            needs_followup = True
            next_followup = q.followups[next_idx]
            next_followup_index = next_idx

    return ScoreResult(
        score=score,
        score_percentage=round(score_pct, 1),
        rationale=judge_output.rationale,
        matched_points=judge_output.matched_points,
        missed_points=judge_output.missed_points,
        red_flags_triggered=judge_output.red_flags_triggered,
        needs_followup=needs_followup,
        next_followup=next_followup,
        next_followup_index=next_followup_index,
    )
