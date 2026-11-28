import type { DroneControlState } from './droneInput';
import type { RoomColliderBox, RoomColliders } from './types';

/**
 * Smooth, realistic indoor Cinewhoop quadcopter flight physics:
 * auto-hover stabilization, authentic banking tilt (pitch & roll), gentle micro-bobbing,
 * real 3D furniture AABB collisions (including landing on coffee table / sofa / bed!),
 * and soft room wall cushions.
 */
export class DronePhysics {
  public x = -0.35;
  public y = 1.15;
  public z = 0.05;
  public vx = 0;
  public vy = 0;
  public vz = 0;

  public yaw = Math.PI * 0.62;
  public pitch = 0;
  public roll = 0;
  public camPitch = -0.14;
  public propAngle = 0;
  public rpmNorm = 0.45;
  public speed = 0;
  public landed = false;
  public collisionsEnabled = true;

  private hoverTime = 0;

  // Room safe flight envelope (auto-updated from room_colliders.json)
  private minX = -2.72;
  private maxX = 2.58;
  private minZ = -1.28;
  private maxZ = 1.48;
  private minY = 0.04;
  private maxY = 2.42;

  private furnitureBoxes: RoomColliderBox[] = [];
  // True Nano-Whoop proportions (~5.2 cm across -> 4.5x smaller so the room feels HUGE!)
  private readonly DRONE_R = 0.036;
  private readonly DRONE_H = 0.022;

  public setColliders(colliders: RoomColliders | null): void {
    if (!colliders) return;
    const m = 0.07;
    this.minX = colliders.room.xMin + m;
    this.maxX = colliders.room.xMax - m;
    this.minZ = colliders.room.zMin + m;
    this.maxZ = colliders.room.zMax - m;
    this.minY = colliders.room.yMin + 0.018;
    this.maxY = colliders.room.yMax - 0.08;
    this.furnitureBoxes = colliders.boxes;
  }

  public reset(): void {
    this.x = -0.38;
    this.y = 1.12;
    this.z = 0.06;
    this.vx = 0;
    this.vy = 0;
    this.vz = 0;
    this.yaw = Math.PI * 0.62; // Facing Door, Painting, Glowing Aquarium, Curtains, Coffee Table & Sofa
    this.pitch = 0;
    this.roll = 0;
    this.camPitch = -0.14;
    this.landed = false;
  }

  public step(dt: number, input: DroneControlState, active: boolean): void {
    const cdt = Math.min(dt, 0.05);
    this.hoverTime += cdt;

    const fwd = active ? input.forward : 0;
    const str = active ? input.strafe : 0;
    const vert = active ? input.vertical : 0;
    const yawIn = active ? input.yaw : 0;

    // Nano-scale speed profile: crossing the 5.64m room takes ~7.2s so the room feels MASSIVE & spacious!
    const speedMult = input.precision ? 0.45 : input.turbo ? 1.85 : 1.0;
    const maxHoriz = 0.78 * speedMult;
    const maxVert = 0.56 * speedMult;

    this.yaw -= yawIn * 2.15 * cdt;

    if (active && Math.abs(input.camTiltDelta) > 0.0001) {
      this.camPitch = Math.max(-0.85, Math.min(0.65, this.camPitch + input.camTiltDelta));
    }

    const fwdX = Math.sin(this.yaw);
    const fwdZ = Math.cos(this.yaw);
    const rightX = -fwdZ;
    const rightZ = fwdX;

    const targetVx = (fwdX * fwd + rightX * str) * maxHoriz;
    const targetVz = (fwdZ * fwd + rightZ * str) * maxHoriz;
    const targetVy = vert * maxVert;

    const accelH = 6.2;
    const accelV = 6.8;
    this.vx += (targetVx - this.vx) * Math.min(1, accelH * cdt);
    this.vz += (targetVz - this.vz) * Math.min(1, accelH * cdt);
    this.vy += (targetVy - this.vy) * Math.min(1, accelV * cdt);

    this.x += this.vx * cdt;
    this.y += this.vy * cdt;
    this.z += this.vz * cdt;

    let restingOnSurface = false;

    // Room wall & ceiling/floor boundaries
    if (this.x < this.minX) {
      this.x = this.minX;
      this.vx = Math.max(0, -this.vx * 0.25);
    } else if (this.x > this.maxX) {
      this.x = this.maxX;
      this.vx = Math.min(0, -this.vx * 0.25);
    }
    if (this.z < this.minZ) {
      this.z = this.minZ;
      this.vz = Math.max(0, -this.vz * 0.25);
    } else if (this.z > this.maxZ) {
      this.z = this.maxZ;
      this.vz = Math.min(0, -this.vz * 0.25);
    }

    if (this.y <= this.minY) {
      this.y = this.minY;
      this.vy = Math.max(0, this.vy);
      restingOnSurface = true;
    } else if (this.y > this.maxY) {
      this.y = this.maxY;
      this.vy = Math.min(0, -this.vy * 0.2);
    }

    // Real 3D furniture AABB collisions (gentle bounce off sides, smooth landing on tops!)
    if (this.collisionsEnabled && this.furnitureBoxes.length > 0) {
      const r = this.DRONE_R;
      const h = this.DRONE_H;
      for (const box of this.furnitureBoxes) {
        const bx0 = box.min[0] - r;
        const bx1 = box.max[0] + r;
        const by0 = box.min[1] - h;
        const by1 = box.max[1] + 0.014;
        const bz0 = box.min[2] - r;
        const bz1 = box.max[2] + r;

        if (this.x > bx0 && this.x < bx1 && this.y > by0 && this.y < by1 && this.z > bz0 && this.z < bz1) {
          const penLeft = this.x - bx0;
          const penRight = bx1 - this.x;
          const penBot = this.y - by0;
          const penTop = by1 - this.y;
          const penBack = this.z - bz0;
          const penFront = bz1 - this.z;

          const minPen = Math.min(penLeft, penRight, penBot, penTop, penBack, penFront);
          if (minPen === penTop) {
            this.y = by1;
            this.vy = Math.max(0, this.vy);
            restingOnSurface = true;
          } else if (minPen === penBot) {
            this.y = by0;
            this.vy = Math.min(0, -this.vy * 0.2);
          } else if (minPen === penLeft) {
            this.x = bx0;
            this.vx = Math.min(0, -this.vx * 0.25);
          } else if (minPen === penRight) {
            this.x = bx1;
            this.vx = Math.max(0, -this.vx * 0.25);
          } else if (minPen === penBack) {
            this.z = bz0;
            this.vz = Math.min(0, -this.vz * 0.25);
          } else {
            this.z = bz1;
            this.vz = Math.max(0, -this.vz * 0.25);
          }
        }
      }
    }

    if (restingOnSurface) {
      this.landed = Math.abs(fwd) < 0.05 && Math.abs(str) < 0.05 && vert <= 0;
      if (this.landed) {
        this.vx *= 0.84;
        this.vz *= 0.84;
      }
    } else {
      this.landed = false;
    }

    const vFwd = this.vx * fwdX + this.vz * fwdZ;
    const vRight = this.vx * rightX + this.vz * rightZ;
    const targetPitch = this.landed ? 0 : Math.max(-0.38, Math.min(0.38, vFwd * 0.34 + fwd * 0.10));
    const targetRoll = this.landed ? 0 : Math.max(-0.38, Math.min(0.38, -vRight * 0.34 - str * 0.10 - yawIn * 0.06));
    this.pitch += (targetPitch - this.pitch) * Math.min(1, cdt * 11);
    this.roll += (targetRoll - this.roll) * Math.min(1, cdt * 11);

    const bob = this.landed ? 0 : Math.sin(this.hoverTime * 3.1) * 0.0018;
    this.y = Math.max(this.minY, Math.min(this.maxY, this.y + bob * cdt * 10));

    this.speed = Math.hypot(this.vx, this.vy, this.vz);
    const thrust = this.landed
      ? 0.1
      : Math.min(1.0, 0.42 + Math.max(0, vert) * 0.38 + (Math.abs(fwd) + Math.abs(str)) * 0.16 + (input.turbo ? 0.2 : 0));
    this.rpmNorm += (thrust - this.rpmNorm) * Math.min(1, cdt * 8);
    this.propAngle += (this.landed ? 12 : 42 + this.rpmNorm * 58) * cdt;
  }
}
