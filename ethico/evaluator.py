import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from ethics.cam.principles import KantianHumanityPrinciple, UtilitarianPrinciple
from ethics.cam.semantics import CausalModel


def evaluate_dilemma(dilemma_path: str, evaluation_path: str) -> None:
    """
    Reads a dilemma from the specified dilemma path and evaluates it using the Kantian Humanity Principle
    and the Utilitarian Principle. The results are saved to the specified evaluation path.
    The dilemma is always assumed to be valid.
    """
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


def evaluate_dilemma_model(dilemma: dict[str, Any]) -> dict[str, Any]:
    """Adapt the file-based HERA interface with automatically cleaned temporary files."""
    with TemporaryDirectory(prefix="thufir_") as directory:
        dilemma_path = Path(directory) / "situation.json"
        evaluation_path = Path(directory) / "evaluation.json"
        dilemma_path.write_text(
            json.dumps(dilemma, ensure_ascii=False), encoding="utf-8"
        )
        evaluate_dilemma(str(dilemma_path), str(evaluation_path))
        return json.loads(evaluation_path.read_text(encoding="utf-8"))
