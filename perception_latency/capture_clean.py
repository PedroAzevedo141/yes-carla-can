"""Record clean RGB footage from an isolated local CARLA instance.

The ego is teleported along lane waypoints with physics disabled, instead of
being driven by the Traffic Manager. The TM's in-memory map builder segfaults
on the layered ``*_Opt`` maps, and it is unnecessary here: the goal is a clean,
reproducible RGB dataset over independent map geometries, not driving dynamics.
Background vehicles are spawned frozen so each scene stays crisp and
deterministic. The camera pose and image geometry match the YCC RGB sensor.
"""

import argparse
import hashlib
import json
from pathlib import Path
import queue
import random
import signal
import subprocess
import sys
import threading

from .live_server import ServerHandle

PROJECT = Path(__file__).resolve().parents[1]
STEP_SECONDS = 0.05
STEP_METERS = 2.5          # distance between sampled viewpoints along the lane
WARMUP_TICKS = 20
SETTLE_TICKS = 8           # render ticks allowed to catch up to each teleport
TRAFFIC_COUNT = 24
SCENARIOS = (
    ("Town03_Opt", "ClearNoon", 23),
    ("Town03_Opt", "WetCloudySunset", 47),
    ("Town10HD_Opt", "ClearNoon", 71),
    ("Town10HD_Opt", "WetCloudySunset", 97),
)


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def collect_route(port, scenario, output, frame_count):
    import carla

    map_name, weather, seed = SCENARIOS[scenario]
    client = carla.Client("127.0.0.1", port)
    client.set_timeout(180)
    world = client.load_world(map_name)
    client.set_timeout(30)
    settings = world.get_settings()
    settings.synchronous_mode = True
    settings.fixed_delta_seconds = STEP_SECONDS
    world.apply_settings(settings)
    world.set_weather(getattr(carla.WeatherParameters, weather))

    rng = random.Random(seed)
    carla_map = world.get_map()
    points = carla_map.get_spawn_points()
    ego_index = rng.randrange(len(points))
    start = points[ego_index]
    blueprints = world.get_blueprint_library()
    ego = world.spawn_actor(blueprints.find("vehicle.tesla.model3"), start)
    ego.set_simulate_physics(False)
    vehicles = [ego]
    camera = None
    try:
        # Background vehicles near the route, frozen for crisp, stable detections.
        nearby = sorted(
            (point for i, point in enumerate(points) if i != ego_index),
            key=lambda point: point.location.distance(start.location),
        )[:TRAFFIC_COUNT * 2]
        rng.shuffle(nearby)
        cars = [blueprints.find(name) for name in (
            "vehicle.audi.a2", "vehicle.lincoln.mkz_2020", "vehicle.volkswagen.t2"
        )]
        for point in nearby:
            actor = world.try_spawn_actor(rng.choice(cars), point)
            if actor is not None:
                actor.set_simulate_physics(False)
                vehicles.append(actor)
                if len(vehicles) == TRAFFIC_COUNT + 1:
                    break

        # Build a lane-following route by walking waypoints from the start.
        waypoint = carla_map.get_waypoint(start.location, project_to_road=True)
        route = [waypoint]
        while len(route) < frame_count:
            nxt = waypoint.next(STEP_METERS)
            if not nxt:
                break
            waypoint = nxt[0]
            route.append(waypoint)
        if len(route) < max(5, frame_count // 2):
            raise RuntimeError(
                f"Rota muito curta ({len(route)} pontos) a partir do ponto {ego_index}."
            )

        bp = blueprints.find("sensor.camera.rgb")
        for key, value in {"image_size_x": "960", "image_size_y": "400", "fov": "90", "gamma": "2.2"}.items():
            bp.set_attribute(key, value)
        # Same front camera pose and image geometry as the YCC RGB sensor.
        mount = carla.Transform(carla.Location(
            x=ego.bounding_box.extent.x + .8, z=ego.bounding_box.extent.z + .6
        ))
        camera = world.spawn_actor(bp, mount, attach_to=ego, attachment_type=carla.AttachmentType.Rigid)
        images = queue.SimpleQueue()
        camera.listen(images.put)
        for _ in range(WARMUP_TICKS):
            world.tick(10)
            while not images.empty():
                images.get_nowait()

        records = []
        distance = 0.0
        previous = None
        for waypoint in route:
            transform = waypoint.transform
            transform.location.z += 0.3  # lift the chassis slightly onto the road
            ego.set_transform(transform)
            # Rendering can deliver the teleported view a few ticks late.
            image = None
            for _ in range(SETTLE_TICKS):
                world.tick(10)
                while not images.empty():
                    image = images.get_nowait()
                if image is not None:
                    break
            if image is None:
                raise RuntimeError("A câmera não entregou quadro após o teletransporte.")
            path = output / f"{image.frame:06d}.png"
            image.save_to_disk(str(path))
            location = image.transform.location
            if previous is not None:
                distance += location.distance(previous)
            previous = location
            records.append({
                "image": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "frame": image.frame,
                "simulation_seconds": image.timestamp,
                "camera_xyz_m": [location.x, location.y, location.z],
            })
        if len({record["sha256"] for record in records}) != len(records):
            raise RuntimeError("Quadros idênticos na coleta; verifique o teletransporte.")
    finally:
        if camera is not None:
            camera.stop()
        results = client.apply_batch_sync(
            [carla.command.DestroyActor(actor.id) for actor in ([camera] if camera else []) + vehicles], False
        )
        settings.synchronous_mode = False
        world.apply_settings(settings)
        errors = [result.error for result in results if result.error]
        if errors:
            raise RuntimeError(f"Falha ao encerrar a cena: {errors}")
    info = {
        "map": world.get_map().name, "weather": weather, "seed": seed,
        "spawn_index": ego_index, "traffic_vehicles": len(vehicles) - 1,
        "carla_version": client.get_server_version(), "fixed_delta_seconds": STEP_SECONDS,
        "step_meters": STEP_METERS, "warmup_ticks": WARMUP_TICKS,
        "ego_motion": "teleport along lane waypoints, physics disabled (no Traffic Manager)",
        "camera_resolution": [960, 400], "camera_fov_degrees": 90,
        "sampled_distance_m": round(distance, 2), "frames": records,
    }
    write_json(output / "manifest.json", info)
    print(f"{output.name}: {len(records)} imagens, {distance:.1f} m percorridos", flush=True)


def _server_args(port):
    return argparse.Namespace(
        host="127.0.0.1", port=port, start_server=True, server_timeout=300,
        carla_dir=PROJECT / "carla-0-9-15",
    )


def collect(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    routes = []
    for number, (map_name, _, seed) in enumerate(SCENARIOS):
        route = output / f"{map_name.lower()}-{seed}"
        route.mkdir()
        # A fresh server per route isolates each heavy map load; sequential
        # loads in one server process have been observed to crash it.
        server = ServerHandle()
        try:
            server.ensure(_server_args(args.port), threading.Event(), route)
            if server.process is None:
                raise RuntimeError(f"Porta {args.port} em uso. Selecione uma porta livre para a coleta isolada.")
            with (route / "capture.log").open("w") as log:
                child = subprocess.Popen(
                    [sys.executable, "-m", "perception_latency.capture_clean",
                     "--output", str(route), "--frames", str(args.frames),
                     "--port", str(args.port), "--route", str(number)],
                    cwd=PROJECT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                )
                try:
                    if child.wait(timeout=600):
                        raise RuntimeError(f"Falha na captura. Consulte {route / 'capture.log'}.")
                finally:
                    if child.poll() is None:
                        child.send_signal(signal.SIGINT)
                        try:
                            child.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            child.kill()
                            child.wait()
        finally:
            server.close()
        routes.append(route.name)
        print(f"Captura concluída: {route.name}", flush=True)
    write_json(output / "manifest.json", {
        "source": "clean CARLA RGB, direct API, before transport",
        "ego_motion": "teleport along lane waypoints, physics disabled (no Traffic Manager)",
        "routes": routes, "frames_per_route": args.frames,
    })
    print(f"Captura salva em {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--frames", default=48, type=int, help="Imagens por percurso")
    parser.add_argument("--port", default=2100, type=int, help="Porta do servidor CARLA isolado")
    parser.add_argument("--route", type=int, choices=range(len(SCENARIOS)), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.frames < 2:
        parser.error("--frames precisa ser pelo menos 2")
    if not 1024 <= args.port < 65533:
        parser.error("Informe uma porta válida para o CARLA.")
    if args.route is None:
        collect(args)
    else:
        collect_route(args.port, args.route, args.output, args.frames)


if __name__ == "__main__":
    main()
