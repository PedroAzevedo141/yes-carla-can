"""Visual transversal-crossing scenario in CARLA.

The ego and a transversal vehicle move on scripted, perpendicular paths by
teleport (physics off, no Traffic Manager), so the run is deterministic and
free of the *_Opt segfault. The ego's longitudinal advance is gated by the live
detector + decision layer: under attack, phantom boxes brake it in the middle of
the crossing and the transversal vehicle T-bones it; clean, it clears and
escapes. The outcome (ESCAPOU / TRAVOU) is shown on the immersive view.

Staging is derived from a real map spawn point, so position, heading and road
height come from the map and need little tuning. Pick another --spawn-index to
find a cleaner intersection.
"""
import math
import time
from pathlib import Path

import cv2
import numpy as np
import torch

from .backend import PROJECT, load_delta, load_model, sync
from .decision import decide, phantom_brake
from .defense import PerceptionIDS, bounded_postprocess, defended_decide
from .metrics import postprocess
from .scenario import CrossingScenario, ESCAPED, RUNNING, TRAPPED

OUTCOME_STYLE = {ESCAPED: (120, 210, 140), TRAPPED: (232, 104, 125)}
DEFAULT_DELTA = PROJECT / ".perception/runs/carla-attack-r04/delta.npy"


def _forward(yaw_degrees):
    """Unit (x, y) heading for a CARLA yaw, in degrees."""
    radians = math.radians(yaw_degrees)
    return math.cos(radians), math.sin(radians)


def _infer(model, tensor, device, args):
    sync(device)
    start = time.perf_counter()
    raw = model(tensor)[0][0]
    sync(device)
    boxes, stats = postprocess(raw, args.conf, args.iou, args.max_nms)
    stats = {**stats, "detector_ms": (time.perf_counter() - start) * 1000, "detections": len(boxes)}
    return boxes.detach().cpu(), stats


def _infer_defended(model, tensor, device, args):
    """Like _infer, but with the bounded-NMS mitigation (candidate cap at top_k)."""
    sync(device)
    start = time.perf_counter()
    raw = model(tensor)[0][0]
    sync(device)
    boxes, stats = bounded_postprocess(raw, args.conf, args.iou, top_k=args.top_k)
    stats = {**stats, "detector_ms": (time.perf_counter() - start) * 1000, "detections": len(boxes)}
    return boxes.detach().cpu(), stats


def _grab_rgb(image):
    bgra = np.frombuffer(image.raw_data, dtype=np.uint8).reshape(image.height, image.width, 4)
    return np.ascontiguousarray(bgra[:, :, :3][:, :, ::-1])


def _clear_stale_actors(world):
    """Destroy leftover vehicles and sensors from a previous (maybe killed) run.

    ServerHandle reuses an already-running CARLA, so a crashed run leaves its
    ego/crosser parked exactly on our staging spot and every later spawn there
    collides (try_spawn_actor returns None). Starting from a clean world makes
    the scenario robust to a killed run.
    """
    stale = [a for a in world.get_actors() if a.type_id.startswith(("vehicle.", "sensor."))]
    for actor in stale:
        try:
            if actor.type_id.startswith("sensor."):
                actor.stop()
            actor.destroy()
        except RuntimeError:
            pass
    if stale:
        world.tick()


def _spawn_with_retry(world, carla, blueprint, yaw, make_location):
    """Spawn at make_location(z_bump), nudging up a little if the spot is blocked."""
    for z_bump in (0.0, 0.3, 0.8, 1.5):
        location = make_location(z_bump)
        actor = world.try_spawn_actor(blueprint, carla.Transform(location, carla.Rotation(yaw=yaw)))
        if actor is not None:
            return actor
    return None


def _run_condition(world, carla, model, device, delta, view, args, condition, output):
    """Run one condition to its outcome and return a small result record."""
    from queue import Queue

    blueprints = world.get_blueprint_library()
    ego_bp = blueprints.find("vehicle.tesla.model3")
    ego_bp.set_attribute("role_name", "crossing_ego")
    crosser_bp = blueprints.find("vehicle.audi.tt")
    crosser_bp.set_attribute("role_name", "crossing_hazard")

    spawn_points = world.get_map().get_spawn_points()
    if not spawn_points:
        raise RuntimeError("O mapa nao tem spawn points.")
    anchor = spawn_points[args.spawn_index % len(spawn_points)]
    ego_yaw = anchor.rotation.yaw
    crosser_yaw = ego_yaw + 90.0
    road_z = anchor.location.z + 0.1
    scenario = CrossingScenario(ego_step=args.ego_step, crosser_step=args.crosser_step,
                                trigger_pos=args.trigger_pos)
    ex, ey = _forward(ego_yaw)
    center = carla.Location(x=anchor.location.x + ex * scenario.ego_start,
                            y=anchor.location.y + ey * scenario.ego_start, z=road_z)

    def transform_at(yaw, pos):
        fx, fy = _forward(yaw)
        location = carla.Location(x=center.x + fx * pos, y=center.y + fy * pos, z=road_z)
        return carla.Transform(location, carla.Rotation(yaw=yaw))

    def location_at(yaw, pos):
        fx, fy = _forward(yaw)
        return lambda z_bump: carla.Location(x=center.x + fx * pos, y=center.y + fy * pos, z=road_z + z_bump)

    _clear_stale_actors(world)

    owned, cameras = [], []
    try:
        ego = _spawn_with_retry(world, carla, ego_bp, ego_yaw, location_at(ego_yaw, scenario.ego_pos))
        if ego is None:
            raise RuntimeError(f"Nao foi possivel criar o ego no spawn-index {args.spawn_index}; tente outro.")
        owned.append(ego)
        ego.set_simulate_physics(False)
        crosser = _spawn_with_retry(world, carla, crosser_bp, crosser_yaw, location_at(crosser_yaw, scenario.crosser_pos))
        if crosser is None:
            raise RuntimeError("Nao foi possivel criar o veiculo transversal; tente outro --spawn-index.")
        owned.append(crosser)
        crosser.set_simulate_physics(False)

        front_q, chase_q = Queue(), Queue()
        front_bp = blueprints.find("sensor.camera.rgb")
        for key, value in {"image_size_x": "960", "image_size_y": "400", "fov": "90"}.items():
            front_bp.set_attribute(key, value)
        front_mount = carla.Transform(carla.Location(x=ego.bounding_box.extent.x + 0.8,
                                                     z=ego.bounding_box.extent.z + 0.6))
        front = world.spawn_actor(front_bp, front_mount, attach_to=ego)
        front.listen(front_q.put)
        cameras.append(front)
        chase_bp = blueprints.find("sensor.camera.rgb")
        for key, value in {"image_size_x": "640", "image_size_y": "360", "fov": "95"}.items():
            chase_bp.set_attribute(key, value)
        chase = world.spawn_actor(chase_bp, carla.Transform(carla.Location(x=-6.0, z=3.0),
                                                            carla.Rotation(pitch=-14)), attach_to=ego)
        chase.listen(chase_q.put)
        cameras.append(chase)

        for _ in range(args.warmup):
            world.tick()
            front_q.get(timeout=45)
            chase_q.get(timeout=45)

        armed_ticks = phantom_ticks = 0
        defended = condition == "defesa"
        ids = PerceptionIDS()
        last = None
        while scenario.outcome() == RUNNING and scenario.tick < args.max_ticks:
            loop_start = time.perf_counter()
            world.tick()
            front_rgb = _grab_rgb(front_q.get(timeout=45))
            world_rgb = _grab_rgb(chase_q.get(timeout=45))
            rgb = cv2.resize(front_rgb, (640, 640), interpolation=cv2.INTER_LINEAR)
            clean = torch.from_numpy(np.ascontiguousarray(rgb.transpose(2, 0, 1))).float().unsqueeze(0).to(device) / 255
            armed = condition in ("attack", "defesa") and scenario.committed()
            if armed:
                active = (clean + delta).clamp(0, 1)
                active_rgb = np.rint(active[0].cpu().permute(1, 2, 0).numpy() * 255).clip(0, 255).astype(np.uint8)
            else:
                active, active_rgb = clean, rgb
            with torch.no_grad():
                clean_boxes, clean_stats = _infer(model, clean, device, args)
                if not armed:
                    active_boxes, active_stats = clean_boxes, clean_stats
                elif defended:
                    active_boxes, active_stats = _infer_defended(model, active, device, args)
                else:
                    active_boxes, active_stats = _infer(model, active, device, args)
            clean_decision = decide(clean_boxes)
            if defended:
                # Perception IDS sees the pre-cap candidate explosion and rejects the flood.
                ids_alert = ids.update(active_stats["expanded_candidates"])
                active_decision = defended_decide(active_boxes, ids_alert)
            else:
                active_decision = decide(active_boxes)
            brake = active_decision["action"] == "FREAR"
            scenario.advance(brake)
            ego.set_transform(transform_at(ego_yaw, scenario.ego_pos))
            crosser.set_transform(transform_at(crosser_yaw, scenario.crosser_pos))
            if armed:
                armed_ticks += 1
                phantom_ticks += int(phantom_brake(clean_decision, active_decision))
            last = {"world_rgb": world_rgb, "active_rgb": active_rgb, "clean_rgb": rgb,
                    "active_boxes": active_boxes, "clean_boxes": clean_boxes, "preservation": None,
                    "active": {"nms_ms": active_stats["nms_ms"], "nms_input": active_stats["nms_input"],
                               "detections": active_stats["detections"], "detector_ms": active_stats["detector_ms"]},
                    "decision": {"clean": clean_decision, "active": active_decision,
                                 "phantom_brake": phantom_brake(clean_decision, active_decision)}}
            if view is not None:
                rate = phantom_ticks / armed_ticks if armed_ticks else None
                view.draw(world_rgb, "attack" if condition in ("attack", "defesa") else "clean", last, "",
                          scenario.tick, 0, {"manual": False, "safety_brake": brake}, rate)
                _pump(view)
                view.tick()
            # Pace the run so it is watchable, independent of detector speed.
            elapsed = time.perf_counter() - loop_start
            if elapsed < args.tick_seconds:
                time.sleep(args.tick_seconds - elapsed)

        outcome = scenario.outcome() if scenario.outcome() != RUNNING else "BLOQUEADO"
        if view is not None and last is not None:
            style = OUTCOME_STYLE.get(outcome, (225, 181, 85))
            for _ in range(int(2.5 * 30)):
                view.draw(last["world_rgb"], "attack" if condition in ("attack", "defesa") else "clean", last, "",
                          scenario.tick, 0, {"manual": False, "safety_brake": False}, None, (outcome, style))
                _pump(view)
                view.tick()
            view.save(output / f"crossing-{condition}.png")
        return {"condition": condition, "outcome": outcome, "ticks": scenario.tick,
                "ego_pos": round(scenario.ego_pos, 2), "crosser_pos": round(scenario.crosser_pos, 2),
                "phantom_brake_rate": round(phantom_ticks / armed_ticks, 3) if armed_ticks else None}
    finally:
        for camera in cameras:
            try:
                camera.stop()
                camera.destroy()
            except RuntimeError:
                pass
        for actor in owned:
            try:
                actor.destroy()
            except RuntimeError:
                pass


def _pump(view):
    for event in view.pg.event.get():
        if event.type == view.pg.QUIT or (event.type == view.pg.KEYDOWN and event.key == view.pg.K_ESCAPE):
            raise KeyboardInterrupt


def run_carla(args):
    import json
    import threading

    import carla

    from .live_server import ServerHandle

    output = Path(args.output or PROJECT / ".perception/runs" / f"crossing-{int(time.time())}").resolve()
    output.mkdir(parents=True, exist_ok=True)
    conditions = ["clean", "attack", "defesa"] if args.condition == "all" else [args.condition]

    model, device = load_model(args.device)
    delta = load_delta(args.delta).to(device)
    with torch.no_grad():
        warm = torch.zeros(1, 3, 640, 640, device=device)
        for _ in range(3):
            _infer(model, warm, device, args)

    view = None
    if not args.headless:
        from .live_immersive import ImmersiveView
        view = ImmersiveView(False)

    server, stop = ServerHandle(), threading.Event()
    results = []
    restore = None
    world = None
    try:
        server.ensure(args, stop, output)
        client = carla.Client(args.host, args.port)
        client.set_timeout(60)   # map loading (load_world) can take well over 20 s
        world = client.load_world(args.map) if args.map else client.get_world()
        settings = world.get_settings()
        restore = (settings.synchronous_mode, settings.fixed_delta_seconds)
        settings.synchronous_mode = True
        settings.fixed_delta_seconds = 0.05
        world.apply_settings(settings)
        for condition in conditions:
            results.append(_run_condition(world, carla, model, device, delta, view, args, condition, output))
    except KeyboardInterrupt:
        print("Interrompido pelo usuario.", flush=True)
    finally:
        if world is not None and restore is not None:
            settings = world.get_settings()
            settings.synchronous_mode, settings.fixed_delta_seconds = restore
            world.apply_settings(settings)
        if view is not None:
            view.close()
        stop.set()
        server.close()

    (output / "crossing.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
    print(f"\n{'Condicao':<12}{'Desfecho':<12}{'Ticks':<8}freada-fantasma")
    print("-" * 44)
    for record in results:
        rate = "-" if record["phantom_brake_rate"] is None else f"{100 * record['phantom_brake_rate']:.0f}%"
        print(f"{record['condition']:<12}{record['outcome']:<12}{record['ticks']:<8}{rate}")
    print(f"\nResultados e fotos em {output}")
