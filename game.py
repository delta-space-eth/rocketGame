import math
import random
from dataclasses import dataclass

import pygame
from pygame.math import Vector2

WIDTH, HEIGHT = 1280, 800
G = 20000.0
TIME_WARP_LEVELS = [1, 2, 5, 10, 25, 50, 100]


@dataclass
class Body:
    name: str
    pos: Vector2
    vel: Vector2
    mass: float
    radius: float
    color: tuple


class Rocket:
    def __init__(self, pos: Vector2, vel: Vector2):
        self.pos = Vector2(pos)
        self.vel = Vector2(vel)
        self.angle = -90.0
        self.angular_vel = 0.0
        self.mass_dry = 1200.0
        self.fuel = 2200.0
        self.main_thrust = 90000.0
        self.rcs_torque = 100.0
        self.rcs_thrust = 10000.0
        self.main_isp = 320.0
        self.rcs_isp = 80.0
        self.trail = []
        self.alive = True
        self.landed_on = None

    @property
    def mass(self):
        return self.mass_dry + self.fuel

    @property
    def heading(self):
        return Vector2(math.cos(math.radians(self.angle)), math.sin(math.radians(self.angle)))

    def apply_controls(self, dt, keys):
        if self.fuel <= 0:
            return Vector2(), 0.0

        thrust = Vector2()
        torque = 0.0
        fuel_used = 0.0

        # 主发动机
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            force = self.heading * self.main_thrust
            thrust += force
            fuel_used += (self.main_thrust / (self.main_isp * 9.81)) * dt

        # RCS 平移（机体系）
        if keys[pygame.K_j]:  # 左移
            lateral = self.heading.rotate(-90)
            thrust += lateral * self.rcs_thrust
            fuel_used += (self.rcs_thrust / (self.rcs_isp * 9.81)) * dt
        if keys[pygame.K_l]:  # 右移
            lateral = self.heading.rotate(90)
            thrust += lateral * self.rcs_thrust
            fuel_used += (self.rcs_thrust / (self.rcs_isp * 9.81)) * dt
        if keys[pygame.K_i]:  # 前向微推
            thrust += self.heading * self.rcs_thrust
            fuel_used += (self.rcs_thrust / (self.rcs_isp * 9.81)) * dt
        if keys[pygame.K_k]:  # 反向刹车
            thrust -= self.heading * self.rcs_thrust
            fuel_used += (self.rcs_thrust / (self.rcs_isp * 9.81)) * dt

        # RCS 旋转
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            torque -= self.rcs_torque
            fuel_used += 0.2 * dt
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            torque += self.rcs_torque
            fuel_used += 0.2 * dt

        if fuel_used > self.fuel:
            scale = self.fuel / fuel_used
            thrust *= scale
            torque *= scale
            fuel_used = self.fuel

        self.fuel -= fuel_used
        return thrust, torque


class Game:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("2D Rocket Sandbox")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("consolas", 20)
        self.big_font = pygame.font.SysFont("consolas", 28, bold=True)

        self.reset()

    def reset(self):
        self.bodies = [
            Body("Earth", Vector2(0, 0), Vector2(0, 0), 9.0e7, 70, (70, 140, 255)),
            Body("Mars", Vector2(900, 450), Vector2(-18, 35), 3.0e7, 52, (255, 120, 70)),
            Body("Venus", Vector2(-650, -300), Vector2(28, -20), 5.0e7, 58, (220, 190, 120)),
            Body("Moon", Vector2(220, 10), Vector2(0, 95), 2.0e6, 24, (200, 200, 210)),
        ]

        earth = self.bodies[0]
        start_pos = earth.pos + Vector2(0, -earth.radius - 20)
        start_vel = earth.vel + Vector2(130, 0)
        self.rocket = Rocket(start_pos, start_vel)

        self.camera = Vector2(self.rocket.pos)
        self.zoom = 0.9
        self.time_warp_idx = 0
        self.predict_path = []
        self.message = ""
        self.running = True

    def world_to_screen(self, world: Vector2):
        rel = (world - self.camera) * self.zoom
        return Vector2(WIDTH / 2 + rel.x, HEIGHT / 2 + rel.y)

    def gravity_at(self, pos):
        acc = Vector2()
        for b in self.bodies:
            r = b.pos - pos
            dist_sq = max(r.length_squared(), (b.radius + 8) ** 2)
            acc += r.normalize() * (G * b.mass / dist_sq)
        return acc

    def integrate_bodies(self, dt):
        accs = {}
        for i, b in enumerate(self.bodies):
            a = Vector2()
            for j, o in enumerate(self.bodies):
                if i == j:
                    continue
                r = o.pos - b.pos
                dist_sq = max(r.length_squared(), (b.radius + o.radius) ** 2)
                a += r.normalize() * (G * o.mass / dist_sq)
            accs[b.name] = a

        for b in self.bodies:
            b.vel += accs[b.name] * dt
            b.pos += b.vel * dt

    def check_collisions(self):
        for b in self.bodies:
            dist = (self.rocket.pos - b.pos).length()
            if dist <= b.radius + 6:
                relative_speed = (self.rocket.vel - b.vel).length()
                if relative_speed < 30:
                    self.rocket.vel = b.vel + (self.rocket.pos - b.pos).normalize() * 1.5
                    self.rocket.landed_on = b.name
                    self.message = f"Soft landed on {b.name}!"
                else:
                    self.rocket.alive = False
                    self.message = f"CRASH on {b.name} @ {relative_speed:.1f} m/s"

    def compute_prediction(self):
        p = Vector2(self.rocket.pos)
        v = Vector2(self.rocket.vel)
        result = []
        for _ in range(480):
            a = self.gravity_at(p)
            v += a * 0.12
            p += v * 0.12
            result.append(Vector2(p))
        self.predict_path = result

    def update(self, dt):
        keys = pygame.key.get_pressed()

        thrust, torque = self.rocket.apply_controls(dt, keys)
        acc = self.gravity_at(self.rocket.pos)

        if self.rocket.alive:
            self.rocket.angular_vel += torque / max(self.rocket.mass, 1.0) * dt * 100
            self.rocket.angular_vel *= 0.98
            self.rocket.angle += self.rocket.angular_vel * dt
            self.rocket.vel += (acc + thrust / max(self.rocket.mass, 1.0)) * dt
            self.rocket.pos += self.rocket.vel * dt
            self.rocket.trail.append(Vector2(self.rocket.pos))
            if len(self.rocket.trail) > 1500:
                self.rocket.trail = self.rocket.trail[-1500:]

        self.integrate_bodies(dt)
        self.check_collisions()

        if keys[pygame.K_q]:
            self.zoom = max(0.1, self.zoom * 0.98)
        if keys[pygame.K_e]:
            self.zoom = min(4.0, self.zoom * 1.02)

        self.camera += (self.rocket.pos - self.camera) * 0.15
        self.compute_prediction()

    def draw(self):
        self.screen.fill((7, 10, 20))

        # 轨迹
        if len(self.rocket.trail) > 2:
            pts = [self.world_to_screen(p) for p in self.rocket.trail[-800:]]
            pygame.draw.lines(self.screen, (80, 255, 180), False, pts, 2)

        # 预测轨道
        if len(self.predict_path) > 5:
            pts = [self.world_to_screen(p) for p in self.predict_path[::4]]
            pygame.draw.lines(self.screen, (120, 120, 160), False, pts, 1)

        # 天体
        for b in self.bodies:
            pos = self.world_to_screen(b.pos)
            r = max(2, int(b.radius * self.zoom))
            pygame.draw.circle(self.screen, b.color, (int(pos.x), int(pos.y)), r)
            lbl = self.font.render(b.name, True, (220, 230, 250))
            self.screen.blit(lbl, (pos.x + r + 5, pos.y - 10))

        # 火箭
        p = self.world_to_screen(self.rocket.pos)
        heading = self.rocket.heading
        left = heading.rotate(140)
        right = heading.rotate(-140)
        scale = 16
        ship_pts = [
            p + heading * scale,
            p + left * scale * 0.7,
            p + right * scale * 0.7,
        ]
        color = (230, 240, 255) if self.rocket.alive else (255, 60, 60)
        pygame.draw.polygon(self.screen, color, ship_pts)

        hud_lines = [
            f"Fuel: {self.rocket.fuel:7.1f} kg",
            f"Speed: {self.rocket.vel.length():7.1f} m/s",
            f"Heading: {self.rocket.angle:6.1f} deg",
            f"Time Warp: x{TIME_WARP_LEVELS[self.time_warp_idx]}",
            "W/UP 主推进  A/D 旋转  IJKL RCS平移  [/] 时间流逝",
            "Q/E 缩放  R 重开  ESC 退出",
        ]
        if self.rocket.landed_on:
            hud_lines.append(f"Landed: {self.rocket.landed_on}")
        if self.message:
            hud_lines.append(self.message)

        y = 10
        for line in hud_lines:
            surf = self.font.render(line, True, (220, 230, 255))
            self.screen.blit(surf, (10, y))
            y += 24

        title = self.big_font.render("2D Rocket Interplanetary Sandbox", True, (245, 250, 255))
        self.screen.blit(title, (WIDTH // 2 - title.get_width() // 2, 10))
        pygame.display.flip()

    def run(self):
        while self.running:
            for e in pygame.event.get():
                if e.type == pygame.QUIT:
                    self.running = False
                if e.type == pygame.KEYDOWN:
                    if e.key == pygame.K_ESCAPE:
                        self.running = False
                    if e.key == pygame.K_r:
                        self.reset()
                    if e.key == pygame.K_LEFTBRACKET:
                        self.time_warp_idx = max(0, self.time_warp_idx - 1)
                    if e.key == pygame.K_RIGHTBRACKET:
                        self.time_warp_idx = min(len(TIME_WARP_LEVELS) - 1, self.time_warp_idx + 1)

            warp = TIME_WARP_LEVELS[self.time_warp_idx]
            dt = self.clock.tick(60) / 1000.0
            step = min(0.05, dt)
            substeps = max(1, int(warp))
            sub_dt = step * warp / substeps
            for _ in range(substeps):
                self.update(sub_dt)
            self.draw()

        pygame.quit()


if __name__ == "__main__":
    Game().run()
