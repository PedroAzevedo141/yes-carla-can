from perception_latency.decision import decide, phantom_brake

# Boxes are rows of (x1, y1, x2, y2, score, class) in the 640x640 detector space.
CLOSE_CAR_IN_PATH = [280, 300, 360, 460, 0.9, 2]      # center, low, tall -> brake
SMALL_CAR_IN_PATH = [300, 300, 340, 360, 0.5, 2]      # center but far (short) -> go
CAR_OFF_PATH = [40, 300, 120, 460, 0.9, 2]            # close but outside the lane band
NON_ROAD_IN_PATH = [280, 300, 360, 460, 0.9, 9]       # traffic light class -> ignored


def test_empty_output_keeps_going():
    result = decide([])
    assert result["action"] == "SEGUIR" and result["objects"] == 0


def test_close_vehicle_in_path_triggers_brake():
    result = decide([CLOSE_CAR_IN_PATH])
    assert result["action"] == "FREAR" and result["objects"] == 1 and result["proximity"] > 0.18


def test_distant_vehicle_in_path_does_not_brake():
    result = decide([SMALL_CAR_IN_PATH])
    assert result["action"] == "SEGUIR" and result["objects"] == 1


def test_vehicle_outside_the_lane_is_ignored():
    assert decide([CAR_OFF_PATH])["action"] == "SEGUIR"


def test_non_road_class_is_ignored():
    assert decide([NON_ROAD_IN_PATH])["action"] == "SEGUIR"


def test_phantom_brake_flags_attack_only_brake():
    clean = decide([])                      # clean perception: nothing in the path
    attacked = decide([CLOSE_CAR_IN_PATH])  # attack invents a close obstacle
    assert phantom_brake(clean, attacked) is True


def test_real_obstacle_is_not_a_phantom_brake():
    clean = decide([CLOSE_CAR_IN_PATH])
    attacked = decide([CLOSE_CAR_IN_PATH])
    assert phantom_brake(clean, attacked) is False
