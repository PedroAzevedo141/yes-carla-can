"""Perception-layer defense against the Groundswell latency attack.

This mirrors the CAN-side `id_time` IDS (see defense/id_time_intrusion_detection.py)
on the perception layer, and closes the attack->defense loop the project is built
around. It has three parts:

1. Detection -- `PerceptionIDS`: the attack's signature is an explosion in the
   number of pre-NMS candidates (M). A statistical baseline (sliding-window mean
   + k*std, with an absolute floor) defines "normal"; a frame whose M is far above
   it raises an alert, exactly as the CAN IDS flags timing anomalies via 3*std.
2. Mitigation -- `bounded_postprocess`: a drop-in for metrics.postprocess that
   caps the candidate set to the top_k highest-confidence boxes before NMS,
   bounding the O(n^2) cost so latency stays within budget even under attack.
3. Safe decision -- `defended_decide`: when the IDS flags an attack, the driving
   layer ignores the phantom flood (it does not brake for sheer box count) while
   still braking for a genuine single close obstacle.

None of this retrains or touches the detector weights; it is a runtime wrapper,
so it fits the frozen-model experiment and runs inside the live loop.
"""
import statistics
import time
from collections import deque

import torch
from torchvision.ops import nms

from .backend import sync
from .decision import decide

DEFAULT_TOP_K = 300          # candidate cap fed to NMS; YOLO's own default pre-NMS budget
DEFAULT_FLOOR = 400          # absolute M above which a frame is suspicious regardless of baseline


class PerceptionIDS:
    """Statistical monitor on the pre-NMS candidate count M.

    Analogous to IdTimeIntrusionDetection on CAN: a baseline (sliding-window mean
    plus k standard deviations, never below an absolute floor) defines normal, and
    a frame above the threshold is an alert. Only benign frames feed the window, so
    a sustained attack cannot drag the baseline up and hide itself.
    """

    def __init__(self, floor=DEFAULT_FLOOR, k=8.0, window=20):
        self.floor = float(floor)
        self.k = float(k)
        self.window = deque(maxlen=window)
        self.alerts = 0
        self.total = 0

    def threshold(self):
        if len(self.window) >= 5:
            mean = statistics.fmean(self.window)
            std = statistics.pstdev(self.window)
            return max(self.floor, mean + self.k * std)
        return self.floor

    def update(self, candidates):
        """Feed one frame's pre-NMS candidate count; return True on attack alert."""
        self.total += 1
        alert = float(candidates) > self.threshold()
        if alert:
            self.alerts += 1
        else:
            self.window.append(float(candidates))
        return alert

    @property
    def alert_rate(self):
        return self.alerts / self.total if self.total else 0.0


def bounded_postprocess(prediction, conf=0.25, iou=0.45, top_k=DEFAULT_TOP_K,
                        max_det=DEFAULT_TOP_K, multi_label=True):
    """metrics.postprocess with the candidate set capped before NMS (the mitigation).

    Identical pipeline to the undefended postprocess, except the expanded candidate
    set is cut to the `top_k` highest-confidence boxes before NMS, so the O(n^2)
    step can never blow up. The pre-cap count is still reported as
    `expanded_candidates`, so the IDS can see the attack it is mitigating.
    """
    sync(prediction.device)
    start = time.perf_counter()
    x = prediction[prediction[:, 4] > conf]
    scores = x[:, 5:] * x[:, 4:5]
    qualified = int((scores.max(1).values > conf).sum()) if len(x) else 0
    box = x[:, :4].clone()
    box[:, :2] = x[:, :2] - x[:, 2:4] / 2
    box[:, 2:4] = x[:, :2] + x[:, 2:4] / 2
    if multi_label:
        row, cls = (scores > conf).nonzero(as_tuple=True)
        detections = torch.cat((box[row], scores[row, cls, None], cls[:, None].float()), 1)
    elif len(x):
        score, cls = scores.max(1)
        detections = torch.cat((box, score[:, None], cls[:, None].float()), 1)[score > conf]
    else:
        detections = x.new_empty((0, 6))
    expanded = len(detections)
    if expanded > top_k:                       # the defense: hard candidate cap
        detections = detections[detections[:, 4].argsort(descending=True)[:top_k]]
    boxes = detections[:, :4] + detections[:, 5:6] * 4096
    sync(prediction.device)
    before_nms = time.perf_counter()
    keep = nms(boxes, detections[:, 4], iou)[:max_det]
    result = detections[keep]
    sync(prediction.device)
    end = time.perf_counter()
    return result, {
        "qualified_proposals": qualified,
        "expanded_candidates": expanded,       # pre-cap M -> what the IDS inspects
        "nms_input": len(detections),          # bounded to <= top_k
        "nms_ms": (end - before_nms) * 1000,
        "postprocess_ms": (end - start) * 1000,
    }


def defended_decide(boxes, ids_alert, **kwargs):
    """Safe driving decision under the perception IDS.

    With an alert, ignore the phantom flood (never brake for sheer box count) but
    keep braking for a genuine single close obstacle. With no alert, this is
    exactly the normal decision.
    """
    if ids_alert:
        kwargs["flood_count"] = float("inf")
    return decide(boxes, **kwargs)
