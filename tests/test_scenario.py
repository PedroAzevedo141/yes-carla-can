from perception_latency.scenario import (
    BLOCKED, ESCAPED, TRAPPED, CrossingScenario,
    attack_policy, clean_policy, defense_policy, evaluate, run,
)


def test_clean_run_escapes():
    assert run(CrossingScenario(), clean_policy)["outcome"] == ESCAPED


def test_attack_traps_the_ego_in_the_intersection():
    result = run(CrossingScenario(), attack_policy)
    assert result["outcome"] == TRAPPED
    # The collision happens inside the conflict box, not before the intersection.
    assert abs(result["ego_pos"]) <= CrossingScenario().half_width


def test_defense_restores_the_escape():
    assert run(CrossingScenario(), defense_policy)["outcome"] == ESCAPED


def test_permanent_brake_is_denial_of_service_not_collision():
    # A brake held from the start freezes the ego short of the box: blocked, not hit.
    result = run(CrossingScenario(), lambda scenario: True)
    assert result["outcome"] == BLOCKED
    assert result["ego_pos"] == -CrossingScenario().ego_start


def test_evaluate_reports_the_three_condition_story():
    outcomes = {name: result["outcome"] for name, result in evaluate().items()}
    assert outcomes == {"limpa": ESCAPED, "ataque": TRAPPED, "ataque+defesa": ESCAPED}


def test_determinism_same_outcome_every_run():
    first = run(CrossingScenario(), attack_policy)
    second = run(CrossingScenario(), attack_policy)
    assert first["outcome"] == second["outcome"] and first["ticks"] == second["ticks"]
