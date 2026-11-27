"""Immersive attack view: CARLA chase camera (world) beside the detector eye.

Presentation only. Inference and decoding never run in this loop. The left
panel shows a third-person chase camera of the CARLA world; the right panel
shows what the detector sees under the active condition, with its boxes drawn.
Driving keys are read continuously and pushed into a DriveControl bridge.
"""
import time

import cv2
import numpy as np

LABELS = {"clean": "Limpa", "attack": "Ataque", "random": "Ruido"}
BG, PANEL, TEXT, MUTED = (15, 22, 31), (24, 35, 47), (231, 238, 244), (150, 169, 184)
CYAN, RED, GOLD, GREEN = (62, 192, 186), (232, 104, 125), (225, 181, 85), (120, 210, 140)


class ImmersiveView:
    def __init__(self, headless=False):
        import pygame
        self.pg, self.headless = pygame, headless
        pygame.font.init()
        self.width, self.height = 1360, 720
        if headless:
            self.screen = pygame.Surface((self.width, self.height))
        else:
            pygame.display.init()
            info = pygame.display.Info()
            self.width = min(self.width, max(1100, info.current_w - 60))
            self.height = min(self.height, max(640, info.current_h - 90))
            self.screen = pygame.display.set_mode((self.width, self.height))
            pygame.display.set_caption("Yes, CARLA CAN | Imersao do ataque")
        self.font = pygame.font.SysFont("DejaVu Sans", 16)
        self.small = pygame.font.SysFont("DejaVu Sans", 13)
        self.title = pygame.font.SysFont("DejaVu Sans", 24, bold=True)
        self.big = pygame.font.SysFont("DejaVu Sans", 26, bold=True)
        self.huge = pygame.font.SysFont("DejaVu Sans", 52, bold=True)
        self.clock = self.pg.time.Clock()
        self.screenshot_requested = False

    def text(self, value, xy, color=TEXT, font=None):
        self.screen.blit((font or self.font).render(str(value), True, color), xy)

    def events(self, control, drive):
        """Handle discrete keys for condition/control and read continuous driving keys."""
        pg = self.pg
        if self.headless:
            return True
        for event in pg.event.get():
            if event.type == pg.QUIT:
                return False
            if event.type == pg.KEYDOWN:
                if event.key in (pg.K_ESCAPE,):
                    return False
                if event.key == pg.K_SPACE:
                    control.toggle()
                elif event.key == pg.K_c:
                    control.select("clean")
                elif event.key == pg.K_v:
                    control.select("attack")
                elif event.key == pg.K_n:
                    control.select("random")
                elif event.key == pg.K_m:
                    drive.toggle_manual()
                elif event.key == pg.K_p:
                    self.screenshot_requested = True
        keys = pg.key.get_pressed()
        throttle = 1.0 if keys[pg.K_w] or keys[pg.K_UP] else 0.0
        brake = 1.0 if keys[pg.K_s] or keys[pg.K_DOWN] else 0.0
        steer = 0.0
        if keys[pg.K_a] or keys[pg.K_LEFT]:
            steer -= 0.55
        if keys[pg.K_d] or keys[pg.K_RIGHT]:
            steer += 0.55
        reverse = bool(keys[pg.K_LSHIFT] or keys[pg.K_RSHIFT])
        drive.set_inputs(throttle, steer, brake, reverse)
        return True

    def surface(self, rgb, size):
        image = cv2.resize(rgb, size, interpolation=cv2.INTER_LINEAR)
        return self.pg.image.frombuffer(np.ascontiguousarray(image).tobytes(), size, "RGB").copy()

    def boxed(self, rgb, boxes, size, color, limit=60):
        """Draw detector boxes (640x640 space) scaled onto the panel image."""
        image = cv2.resize(rgb, size, interpolation=cv2.INTER_LINEAR)
        sx, sy = size[0] / 640, size[1] / 640
        for i, (x1, y1, x2, y2, score, cls) in enumerate(boxes[:limit].tolist()):
            x1, x2 = [max(0, min(size[0] - 1, round(v * sx))) for v in (x1, x2)]
            y1, y2 = [max(0, min(size[1] - 1, round(v * sy))) for v in (y1, y2)]
            cv2.rectangle(image, (x1, y1), (x2, y2), color, 1)
        return self.pg.image.frombuffer(np.ascontiguousarray(image).tobytes(), size, "RGB").copy()

    def banner(self, text, color, top):
        """Centre a large outcome label over the panels (e.g. ESCAPOU / TRAVOU)."""
        pg = self.pg
        surface = self.huge.render(text, True, color)
        bx = (self.width - surface.get_width()) // 2
        pg.draw.rect(self.screen, BG, (bx - 24, top - 6, surface.get_width() + 48, surface.get_height() + 12), border_radius=10)
        pg.draw.rect(self.screen, color, (bx - 24, top - 6, surface.get_width() + 48, surface.get_height() + 12), width=3, border_radius=10)
        self.screen.blit(surface, (bx, top))

    def draw(self, world_rgb, mode, result, status, processed, dropped, drive, phantom_rate=None, outcome=None):
        pg = self.pg
        active_color = RED if mode == "attack" else GOLD if mode == "random" else CYAN
        manual = drive["manual"]
        self.screen.fill(BG)
        self.text("Yes, CARLA CAN  |  Imersao do ataque", (18, 12), font=self.title)
        margin, gap = 18, 16
        top = 92
        pw = (self.width - 2 * margin - gap) // 2
        ph = min(int(pw * 9 / 16), self.height - top - 168)
        # Left: the CARLA world through a chase camera.
        self.text("Mundo CARLA  |  camera de perseguicao", (margin + 2, top - 24), GREEN)
        pg.draw.rect(self.screen, PANEL, (margin, top, pw, ph), border_radius=6)
        if world_rgb is not None:
            self.screen.blit(self.surface(world_rgb, (pw, ph)), (margin, top))
        else:
            self.text(status, (margin + 16, top + 16), MUTED)
        # Right: what the detector sees, with the active condition's boxes.
        rx = margin + pw + gap
        self.text("Olho do detector  |  " + LABELS[mode], (rx + 2, top - 24), active_color)
        pg.draw.rect(self.screen, PANEL, (rx, top, pw, ph), border_radius=6)
        if result is not None:
            rgb = result["active_rgb"] if mode != "clean" else result["clean_rgb"]
            boxes = result["active_boxes"] if mode != "clean" else result["clean_boxes"]
            self.screen.blit(self.boxed(rgb, boxes, (pw, ph), active_color), (rx, top))
        else:
            self.text("Aplicando condicao..." if processed else status, (rx + 16, top + 16), MUTED)
        # HUD: condition / control pills, live metrics, hints.
        hud_y = top + ph + 14
        attack_on = mode == "attack"
        self.pill(margin, hud_y, "ATAQUE: " + ("ATIVO" if attack_on else LABELS[mode].upper()),
                  RED if attack_on else PANEL, BG if attack_on else TEXT)
        self.pill(margin + 220, hud_y, "DIRECAO: " + ("MANUAL" if manual else "AUTOPILOT"),
                  GREEN if manual else PANEL, BG if manual else TEXT)
        braking = drive.get("safety_brake", False)
        self.pill(margin + 440, hud_y, "FREIO: " + ("ACIONADO" if braking else "livre"),
                  RED if braking else PANEL, BG if braking else TEXT)
        metrics = result["active"] if result is not None else None
        my = hud_y + 48
        if metrics is not None:
            self.text(f"NMS  {metrics['nms_ms']:.2f} ms", (margin, my), active_color, self.big)
            self.text(f"Candidatos ao NMS  {metrics['nms_input']:,}", (margin + 230, my + 4))
            self.text(f"Deteccoes  {metrics['detections']:,}", (margin + 520, my + 4))
            retained = "--" if result["preservation"] is None else f"{100 * result['preservation']:.1f}%"
            self.text(f"Detector  {metrics['detector_ms']:.2f} ms   |   Reais preservadas  {retained}",
                      (margin, my + 34), MUTED, self.small)
        decision = result.get("decision") if result is not None else None
        dy = my + 62
        if decision is not None:
            self.text(f"Decisao limpa: {decision['clean']['action']}", (margin, dy), CYAN)
            action = decision["active"]["action"]
            self.text(f"Decisao sob {LABELS[mode]}: {action}", (margin + 280, dy),
                      RED if action == "FREAR" else GREEN)
            if decision["phantom_brake"]:
                self.text("FRENAGEM-FANTASMA", (margin + 640, dy - 4), RED, self.big)
        if phantom_rate is not None:
            self.text(f"Freadas-fantasma: {100 * phantom_rate:.0f}% dos frames sob ataque",
                      (margin, dy + 26), MUTED, self.small)
        hint = ("Espaco: liga/desliga ataque   C/V/N: limpa/ataque/ruido   M: autopilot<->manual   "
                "WASD/setas: dirigir   Shift: re   P: foto   Esc: sair")
        self.text(hint, (margin, self.height - 26), MUTED, self.small)
        if outcome is not None:
            label, color = outcome
            self.banner(label, color, top + ph // 2 - 30)
        if not self.headless:
            pg.display.flip()

    def pill(self, x, y, label, bg, fg):
        rect = self.pg.Rect(x, y, 206, 34)
        self.pg.draw.rect(self.screen, bg, rect, border_radius=7)
        self.text(label, (x + 14, y + 6), fg)

    def tick(self):
        self.clock.tick(30)

    def save(self, path):
        self.pg.image.save(self.screen, str(path))

    def close(self):
        if not self.headless:
            self.pg.display.quit()
        self.pg.font.quit()
