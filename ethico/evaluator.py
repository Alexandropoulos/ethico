import json

from ethics.cam.principles import KantianHumanityPrinciple, UtilitarianPrinciple
from ethics.cam.semantics import CausalModel


def evaluate_dilemma(dilemma_path: str, evaluation_path: str) -> None:
    """Evaluate a validated dilemma and save the results to a JSON file."""
    with open(dilemma_path, "r", encoding="utf-8") as f:
        dilemma = json.load(f)

    action = next(a for a in dilemma["actions"] if a != "refrain")
    action_world = {action: 1, "refrain": 0}
    inaction_world = {action: 0, "refrain": 1}

    action_model = CausalModel(dilemma_path, action_world)
    inaction_model = CausalModel(dilemma_path, inaction_world)

    action_model.alternatives.append(inaction_model)
    inaction_model.alternatives.append(action_model)

    kantian_result = action_model.explain(KantianHumanityPrinciple)
    utilitarian_result = action_model.explain(UtilitarianPrinciple)

    result = {
        "action": action,
        "kantian_humanity_principle": kantian_result,
        "utilitarian_principle": utilitarian_result,
    }

    with open(evaluation_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, default=str)
