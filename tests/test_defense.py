"""Unit tests for the perception-layer defense (IDS + bounded NMS + safe decision).

None of these require CARLA, a GPU, or the research artifact; they run on CPU.
"""
import torch

from perception_latency.defense import PerceptionIDS, bounded_postprocess, defended_decide
from perception_latency.metrics import postprocess

# Boxes are rows of (x1, y1, x2, y2, score, class) in the 640x640 detector space.
CLOSE_CAR_IN_PATH = [280, 300, 360, 460, 0.9, 2]      # real obstacle: center, low, tall
FLOOD = [[300, 360, 330, 390, 0.5, 2] for _ in range(8)]  # phantom flood in the lane


def _fake_prediction(n, cls=2):
    """A YOLOv5-style raw prediction (N, 85) with n high-confidence boxes."""
    pred = torch.zeros(n, 85)
    pred[:, 0] = torch.linspace(10, 600, n)   # distinct cx so NMS does not merge them
    pred[:, 1] = 320.0
    pred[:, 2] = 18.0
    pred[:, 3] = 18.0
    pred[:, 4] = 0.9                           # objectness
    pred[:, 5 + cls] = 0.9                      # class score
    return pred


# --- PerceptionIDS (detection) ------------------------------------------------

def test_ids_ignores_normal_frames():
    ids = PerceptionIDS(floor=400)
    for _ in range(30):
        assert ids.update(90) is False          # clean candidate counts stay quiet
    assert ids.alert_rate == 0.0


def test_ids_flags_the_candidate_explosion():
    ids = PerceptionIDS(floor=400)
    for _ in range(10):
        ids.update(85)
    assert ids.update(13000) is True            # attack signature: M explodes
    assert ids.alerts == 1


def test_ids_baseline_cannot_be_poisoned_by_the_attack():
    # Feeding sustained attack counts must not drag the baseline up to hide them.
    ids = PerceptionIDS(floor=400)
    for _ in range(5):
        ids.update(90)
    for _ in range(20):
        assert ids.update(9000) is True


# --- bounded_postprocess (mitigation) -----------------------------------------

def test_bounded_nms_caps_candidates_but_reports_the_real_count():
    pred = _fake_prediction(500)
    _, undefended = postprocess(pred, max_nms=30000)
    _, defended = bounded_postprocess(pred, top_k=100)
    assert undefended["nms_input"] == 500               # attacker floods NMS
    assert defended["nms_input"] <= 100                 # mitigation bounds the cost
    assert defended["expanded_candidates"] == 500        # but the IDS still sees M


def test_bounded_nms_keeps_a_genuine_detection():
    pred = _fake_prediction(1)
    result, _ = bounded_postprocess(pred, top_k=100)
    assert len(result) == 1                              # the real box survives


# --- defended_decide (safe decision) ------------------------------------------

def test_defense_rejects_the_phantom_flood_when_alerted():
    assert defended_decide(FLOOD, ids_alert=True)["action"] == "SEGUIR"


def test_without_alert_the_flood_still_brakes():
    assert defended_decide(FLOOD, ids_alert=False)["action"] == "FREAR"


def test_defense_still_brakes_for_a_real_obstacle_under_alert():
    # A genuine close obstacle must still stop the car even while an attack is flagged.
    assert defended_decide([CLOSE_CAR_IN_PATH], ids_alert=True)["action"] == "FREAR"
