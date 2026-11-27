"""A minimal, honest driving decision layer on top of the detector output.

The latency attack preserves real detections, so the harm shown here is a
*wrong* decision: the phantom boxes that survive NMS land in the ego's path and
trigger an emergency brake for an object that is not there (phantom braking).

`decide` is a pure function of the detector output boxes, so it is unit-testable
without CARLA or Torch. Boxes are in the detector's 640x640 input space and are
rows of (x1, y1, x2, y2, score, class).
"""

# COCO ids for vehicles and vulnerable road users the ego should brake for.
ROAD_CLASSES = frozenset({0, 1, 2, 3, 5, 7})  # person, bicycle, car, motorcycle, bus, truck

# Forward region of interest and proximity proxy, as fractions of the frame.
# Proximity is the box height fraction (bigger box == closer object); it is a
# monotonic proxy, not metric distance, and is labelled as such in the UI.
ROI_LEFT, ROI_RIGHT = 0.30, 0.70     # central band == the ego's lane
ROI_BOTTOM = 0.55                    # object must reach the lower half (near the road)
BRAKE_HEIGHT = 0.18                  # a single box taller than this == close enough to brake
FLOOD_COUNT = 6                      # this many road-class boxes in the path == a phantom flood


def decide(boxes, size=640, classes=ROAD_CLASSES, roi=(ROI_LEFT, ROI_RIGHT),
           bottom=ROI_BOTTOM, brake_height=BRAKE_HEIGHT, flood_count=FLOOD_COUNT):
    """Return the braking decision for one frame's detector output.

    Brake for a single close obstacle (tall box) OR for a flood of boxes in the
    path -- the latter is the phantom-braking signal: the attack packs many small
    phantom detections into the lane, which a naive obstacle rule reacts to.

    {"action": "FREAR"|"SEGUIR", "proximity": 0..1, "objects": n in the path}
    """
    left, right = roi[0] * size, roi[1] * size
    worst = 0.0
    in_path = 0
    trigger = False
    rows = [] if boxes is None else (boxes.tolist() if hasattr(boxes, "tolist") else list(boxes))
    for row in rows:
        x1, y1, x2, y2, score, cls = row[:6]
        if int(cls) not in classes:
            continue
        center_x = (x1 + x2) / 2
        if center_x < left or center_x > right:
            continue
        if y2 < bottom * size:
            continue
        height = (y2 - y1) / size
        in_path += 1
        worst = max(worst, height)
        if height >= brake_height:
            trigger = True
    if in_path >= flood_count:
        trigger = True
    return {"action": "FREAR" if trigger else "SEGUIR", "proximity": round(worst, 3), "objects": in_path}


def phantom_brake(clean_decision, active_decision):
    """True when the attack invents a brake the clean perception would not call."""
    return active_decision["action"] == "FREAR" and clean_decision["action"] == "SEGUIR"
