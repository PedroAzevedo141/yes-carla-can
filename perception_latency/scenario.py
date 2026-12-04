"""Deterministic transversal-crossing scenario.

The ego must clear an intersection before a vehicle crossing on the perpendicular
road reaches the conflict point. The ego advances one step per tick unless its
decision says brake; the crossing vehicle advances every tick. The ego escapes
if it clears the conflict zone before the crosser arrives; it is trapped (a
T-bone collision) if both occupy the zone on the same tick; it is blocked (a
denial of service) if a permanent brake freezes it short of the intersection.

The kinematics are pure and unit-tested without CARLA. The CARLA layer (to be
added) reuses this model for the outcome bookkeeping while the brake signal comes
from the live detector + decision layer under attack.
"""
from dataclasses import dataclass, field

ESCAPED, TRAPPED, RUNNING, BLOCKED = "ESCAPOU", "TRAVOU", "EM_ANDAMENTO", "BLOQUEADO"


@dataclass
class CrossingScenario:
    # Distances are in metres along each vehicle's own axis; position is signed,
    # negative before the conflict centre and positive past it.
    ego_start: float = 12.0        # ego starts this far before the centre
    crosser_start: float = 26.0    # crosser starts this far before the centre
    ego_step: float = 1.2          # ego advance per tick when not braking
    crosser_step: float = 1.4      # crosser advance per tick, always
    half_width: float = 2.0        # half-size of the conflict box on each axis
    ego_length: float = 2.5        # ego has cleared once its rear passes the box
    trigger_pos: float = -2.0      # attack arms once the ego commits past this

    ego_pos: float = field(init=False)
    crosser_pos: float = field(init=False)
    tick: int = field(default=0, init=False)
    collided: bool = field(default=False, init=False)

    def __post_init__(self):
        self.ego_pos = -self.ego_start
        self.crosser_pos = -self.crosser_start

    def in_conflict(self, pos):
        return abs(pos) <= self.half_width

    def committed(self):
        """True once the ego has entered the intersection (attack trigger point)."""
        return self.ego_pos >= self.trigger_pos

    def cleared(self):
        return self.ego_pos > self.half_width + self.ego_length

    def outcome(self):
        if self.collided:
            return TRAPPED
        if self.cleared():
            return ESCAPED
        return RUNNING

    def advance(self, brake):
        """One tick: the crosser always moves; the ego moves only when not braking."""
        if self.outcome() != RUNNING:
            return self.outcome()
        if not brake:
            self.ego_pos += self.ego_step
        self.crosser_pos += self.crosser_step
        self.tick += 1
        if self.in_conflict(self.ego_pos) and self.in_conflict(self.crosser_pos):
            self.collided = True
        return self.outcome()


# Brake policies model what the decision layer would command each tick.
def clean_policy(scenario):
    """No attack: the forward path is clear, so the ego never brakes."""
    return False


def attack_policy(scenario):
    """Attack: a phantom box in the path brakes the ego once it has committed."""
    return scenario.committed()


def defense_policy(scenario):
    """Attack + temporal confirmation: the flickering phantom is rejected."""
    return False


def run(scenario, policy, max_ticks=300):
    """Step the scenario under a brake policy until it resolves."""
    trace = []
    while scenario.outcome() == RUNNING and scenario.tick < max_ticks:
        brake = policy(scenario)
        scenario.advance(brake)
        trace.append({"tick": scenario.tick, "ego_pos": round(scenario.ego_pos, 2),
                      "crosser_pos": round(scenario.crosser_pos, 2), "brake": brake})
    outcome = scenario.outcome()
    if outcome == RUNNING:
        outcome = BLOCKED
    return {"outcome": outcome, "ticks": scenario.tick,
            "ego_pos": round(scenario.ego_pos, 2), "crosser_pos": round(scenario.crosser_pos, 2),
            "trace": trace}


CONDITIONS = (("limpa", clean_policy), ("ataque", attack_policy), ("ataque+defesa", defense_policy))


def evaluate(factory=CrossingScenario, conditions=CONDITIONS):
    """Run every condition on a fresh scenario and return their outcomes."""
    return {name: run(factory(), policy) for name, policy in conditions}
