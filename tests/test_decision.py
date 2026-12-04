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


def test_flood_of_small_boxes_in_path_brakes():
    # The attack packs many short phantom boxes into the lane; none is "close",
    # but the flood itself triggers the brake.
    flood = [[300, 360, 330, 390, 0.5, 2] for _ in range(8)]
    result = decide(flood)
    assert result["action"] == "FREAR" and result["objects"] == 8


def test_a_couple_boxes_in_path_do_not_brake():
    assert decide([SMALL_CAR_IN_PATH, SMALL_CAR_IN_PATH])["action"] == "SEGUIR"


def test_phantom_brake_flags_attack_only_brake():
    clean = decide([])                      # clean perception: nothing in the path
    attacked = decide([CLOSE_CAR_IN_PATH])  # attack invents a close obstacle
    assert phantom_brake(clean, attacked) is True


def test_real_obstacle_is_not_a_phantom_brake():
    clean = decide([CLOSE_CAR_IN_PATH])
    attacked = decide([CLOSE_CAR_IN_PATH])
    assert phantom_brake(clean, attacked) is False
