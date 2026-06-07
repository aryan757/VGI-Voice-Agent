"""
Distributes a total question count across competencies proportionally to weight.
"""
from typing import List, Dict


def distribute_questions(
    competency_weights: Dict[str, float],
    total: int,
) -> Dict[str, int]:
    """
    Given {competency_id: weight} and total questions to distribute,
    return {competency_id: question_count} with counts summing to total.

    Uses largest-remainder method to handle rounding fairly.
    """
    if not competency_weights:
        return {}

    # Initial allocation by weight
    raw = {cid: w * total for cid, w in competency_weights.items()}
    floor = {cid: int(v) for cid, v in raw.items()}
    remainders = {cid: raw[cid] - floor[cid] for cid in raw}

    allocated = sum(floor.values())
    leftover = total - allocated

    # Give leftover seats to largest remainders
    sorted_by_remainder = sorted(remainders.items(), key=lambda x: -x[1])
    for cid, _ in sorted_by_remainder[:leftover]:
        floor[cid] += 1

    # Ensure every competency gets at least 1 question
    for cid in floor:
        if floor[cid] == 0 and total >= len(competency_weights):
            # Steal from largest
            largest = max(floor, key=floor.get)
            floor[largest] -= 1
            floor[cid] = 1

    return floor
