import json
from pathlib import Path

from ethico.evaluator import evaluate_dilemma


def test_hera_installation():
    import ethics.extensions.mhs
    import ethics.extensions.parser
    import ethics.extensions.sat
    import ethics.extensions.mhsModule


def test_dilemma_evaluation(tmp_path):
    situation_path = (
        Path(__file__).resolve().parent
        / "data"
        / "test_cases"
        / "trolley_problem"
        / "situation.json"
    )

    evaluation_path = tmp_path / "evaluation.json"

    assert situation_path.is_file()

    evaluate_dilemma(
        str(situation_path),
        str(evaluation_path),
    )

    assert evaluation_path.is_file()

    with evaluation_path.open(encoding="utf-8") as f:
        result = json.load(f)

    assert result["kantian_humanity_principle"]["permissible"] is False
    assert result["utilitarian_principle"]["permissible"] is True