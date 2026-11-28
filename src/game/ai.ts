import * as THREE from 'three';
import type { SplinePoint, TrackData } from './types';

export const MINI_KART_SCALE = 0.42;

export interface AiRacerConfig {
  name: string;
  colorHex: number;
  cssColor: string;
  baseSpeed: number;
  laneBias: number; // -0.50..+0.50 fraction of safe track half-width
  preferBranchChance: number;
}

// Tuned 1:50 Micro-Machines scale speeds (~0.78..0.89 m/s matching player MAX_SPEED=0.92 m/s!)
export const AI_PRESETS: AiRacerConfig[] = [
  { name: 'Volt', colorHex: 0x1d8cf8, cssColor: '#1d8cf8', baseSpeed: 0.85, laneBias: 0.34, preferBranchChance: 0.75 },
  { name: 'Viper', colorHex: 0x22c55e, cssColor: '#22c55e', baseSpeed: 0.80, laneBias: -0.34, preferBranchChance: 0.25 },
  { name: 'Flash', colorHex: 0xfacc15, cssColor: '#facc15', baseSpeed: 0.89, laneBias: 0.04, preferBranchChance: 0.6 },
  { name: 'Blaze', colorHex: 0xff6a1a, cssColor: '#ff6a1a', baseSpeed: 0.78, laneBias: -0.18, preferBranchChance: 0.45 },
  { name: 'Nova', colorHex: 0xa855f7, cssColor: '#a855f7', baseSpeed: 0.83, laneBias: 0.24, preferBranchChance: 0.85 },
];

/**
 * Miniature 1:50 AI Racer strictly locked to the spline road corridor with clamped lateral offset,
 * mathematically guaranteeing ZERO wall/barrier clipping or cutting across corners!
 */
export class AiRacer {
  public x = 0;
  public y = 0.01;
  public z = 0;
  public vx = 0;
  public vz = 0;
  public yaw = 0;
  public pitch = 0;
  public roll = 0;
  public speed = 0;
  public wheelSpin = 0;
  public steerVisual = 0;
  public boostTimer = 0;

  // Progress metrics for live race standings (1st..4th)
  public lap = 1;
  public progress = 0;
  public splineFloat = 0;

  private lanePhase = Math.random() * Math.PI * 2;
  private lateralOffset = 0;
  private bumpLatOffset = 0;
  private bumpLatVel = 0;

  public root = new THREE.Group();
  private spinWheels: THREE.Object3D[] = [];
  private steerPivots: THREE.Group[] = [];

  constructor(
    public cfg: AiRacerConfig,
    private track: TrackData,
    kartTemplate: THREE.Object3D,
    gridSlot: number,
  ) {
    const clone = kartTemplate.clone(true);
    clone.scale.setScalar(MINI_KART_SCALE);
    const bodyMat = new THREE.MeshStandardMaterial({
      color: cfg.colorHex,
      roughness: 0.22,
      metalness: 0.35,
    });
    clone.traverse((obj) => {
      if (obj instanceof THREE.Mesh) {
        obj.castShadow = true;
        obj.receiveShadow = true;
        if (
          obj.name.includes('MainBody') ||
          obj.name.includes('NoseCone') ||
          obj.name.includes('SidePod') ||
          obj.name.includes('RearWing') ||
          obj.name.includes('Driver_Torso')
        ) {
          obj.material = bodyMat;
        }
      }
    });

    for (const wName of ['Wheel_FL', 'Wheel_FR', 'Wheel_RL', 'Wheel_RR']) {
      const wheel = clone.getObjectByName(wName);
      if (!wheel) continue;
      this.spinWheels.push(wheel);
      if (wName === 'Wheel_FL' || wName === 'Wheel_FR') {
        const pivot = new THREE.Group();
        pivot.position.copy(wheel.position);
        wheel.parent?.add(pivot);
        wheel.position.set(0, 0, 0);
        pivot.add(wheel);
        this.steerPivots.push(pivot);
      }
    }

    this.root.add(clone);
    this.resetToGrid(gridSlot);
  }

  /**
   * Clean 2x2 F1 Starting Grid strictly on the dead-straight TV start section:
   *  - AI 1 (gridSlot=1): Row 0, Left  (startIndex,     lat = -0.058)
   *  - AI 2 (gridSlot=2): Row 0, Right (startIndex,     lat = +0.058)
   *  - AI 3 (gridSlot=3): Row 1, Left  (startIndex - 3, lat = -0.058)
   *  - Player (P4):       Row 1, Right (startIndex - 3, lat = +0.058) — clear view of the entire pack!
   */
  public resetToGrid(gridSlot: number): void {
    const n = this.track.spline.length;
    const slot0 = Math.max(0, gridSlot - 1); // 0, 1, 2
    const row = Math.floor(slot0 / 2);
    const side = slot0 % 2 === 0 ? -1 : 1;
    const idx = (this.track.startIndex - row * 3 + n) % n;
    const pt = this.track.spline[idx];
    this.lateralOffset = side * 0.058;
    this.bumpLatOffset = 0;
    this.bumpLatVel = 0;
    this.x = pt.x + pt.rx * this.lateralOffset;
    this.y = pt.y + 0.003;
    this.z = pt.z + pt.rz * this.lateralOffset;
    this.yaw = Math.atan2(pt.tx, pt.tz);
    this.pitch = 0;
    this.roll = 0;
    this.vx = 0;
    this.vz = 0;
    this.speed = 0;
    this.boostTimer = 0;
    this.lap = 1;
    this.splineFloat = idx;
    this.progress = -row * 0.011 + (side < 0 ? 0.001 : 0);
    this.syncVisual();
  }

  private samplePolyline(pts: SplinePoint[], fIdx: number): SplinePoint {
    const n = pts.length;
    const i0 = ((Math.floor(fIdx) % n) + n) % n;
    const i1 = (i0 + 1) % n;
    const u = Math.max(0, Math.min(1, fIdx - Math.floor(fIdx)));
    const a = pts[i0];
    const b = pts[i1];
    // Re-normalize interpolated right vector so lateral offsets stay exact on curves
    const rx = a.rx + (b.rx - a.rx) * u;
    const rz = a.rz + (b.rz - a.rz) * u;
    const rLen = Math.hypot(rx, rz) || 1;
    return {
      x: a.x + (b.x - a.x) * u,
      y: a.y + (b.y - a.y) * u,
      z: a.z + (b.z - a.z) * u,
      tx: a.tx + (b.tx - a.tx) * u,
      ty: a.ty + (b.ty - a.ty) * u,
      tz: a.tz + (b.tz - a.tz) * u,
      rx: rx / rLen,
      rz: rz / rLen,
    };
  }

  public step(dt: number, canDrive: boolean, playerProgress: number): void {
    const cdt = Math.min(dt, 0.05);
    if (!canDrive) {
      this.syncVisual();
      return;
    }

    const spline = this.track.spline;
    const n = spline.length;
    const segLen = this.track.totalLength / n;
    const safeMaxLat = Math.max(0.05, this.track.halfWidth - 0.036); // strictly inside asphalt!

    // Gentle competitive rubber-banding so the pack races closely without teleporting
    const gap = playerProgress - this.progress;
    const rubber = Math.max(-0.10, Math.min(0.14, gap * 0.35));

    // Check boost pads
    for (const pad of this.track.boostPads) {
      if (Math.hypot(this.x - pad.x, this.z - pad.z) < pad.radius * 1.05 && Math.abs(this.y - pad.y) < 0.10) {
        this.boostTimer = Math.max(this.boostTimer, 1.0);
      }
    }
    this.boostTimer = Math.max(0, this.boostTimer - cdt);

    // Smooth racing line weaving strictly inside the wide road corridor
    this.lanePhase += cdt * 0.72;
    const targetLat = Math.max(
      -safeMaxLat * 0.85,
      Math.min(safeMaxLat * 0.85, (this.cfg.laneBias + Math.sin(this.lanePhase) * 0.24) * safeMaxLat),
    );
    this.lateralOffset += (targetLat - this.lateralOffset) * Math.min(1, cdt * 2.1);

    // Spring-damper decay of any temporary lateral bump from player/rival collisions
    const springF = -26 * this.bumpLatOffset - 7.5 * this.bumpLatVel;
    this.bumpLatVel += springF * cdt;
    this.bumpLatOffset += this.bumpLatVel * cdt;

    // Look ahead along spline to slow naturally for sharp corners (e.g. hallway hairpin!)
    const curPt = this.samplePolyline(spline, this.splineFloat);
    const ahead = this.samplePolyline(spline, this.splineFloat + 8);
    const dot = curPt.tx * ahead.tx + curPt.tz * ahead.tz;
    const cornerSlow = dot < 0.65 ? 0.74 : dot < 0.86 ? 0.88 : 1.0;

    const desiredSpeed =
      (this.cfg.baseSpeed + rubber) * cornerSlow * (this.boostTimer > 0 ? 1.32 : 1.0);
    this.speed += (desiredSpeed - this.speed) * Math.min(1, cdt * 3.8);

    // Advance strictly along spline — mathematically IMPOSSIBLE to clip walls or cut across corners!
    const dStep = (this.speed * cdt) / Math.max(segLen, 0.02);
    const prevRel = ((this.splineFloat - this.track.startIndex) % n + n) % n;
    this.splineFloat = (this.splineFloat + dStep) % n;
    const nextRel = ((this.splineFloat - this.track.startIndex) % n + n) % n;
    if (prevRel > n * 0.75 && nextRel < n * 0.25) {
      this.lap += 1;
    }

    const prevX = this.x;
    const prevZ = this.z;
    const lanePt = this.samplePolyline(spline, this.splineFloat);
    const clampedLat = Math.max(-safeMaxLat, Math.min(safeMaxLat, this.lateralOffset + this.bumpLatOffset));
    this.x = lanePt.x + lanePt.rx * clampedLat;
    this.z = lanePt.z + lanePt.rz * clampedLat;
    this.y = lanePt.y + 0.003;

    const moveDx = this.x - prevX;
    const moveDz = this.z - prevZ;
    this.vx = moveDx / Math.max(cdt, 0.001);
    this.vz = moveDz / Math.max(cdt, 0.001);

    // Compute smooth heading directly from true motion along track
    const desiredYaw = Math.hypot(moveDx, moveDz) > 0.0005 ? Math.atan2(moveDx, moveDz) : Math.atan2(lanePt.tx, lanePt.tz);
    const yawDiff = Math.atan2(Math.sin(desiredYaw - this.yaw), Math.cos(desiredYaw - this.yaw));
    this.steerVisual += (Math.max(-1, Math.min(1, -yawDiff * 3.2)) - this.steerVisual) * Math.min(1, cdt * 12);
    this.yaw += yawDiff * Math.min(1, cdt * 14);

    const targetPitch = -Math.asin(Math.max(-0.5, Math.min(0.5, lanePt.ty)));
    this.pitch += (targetPitch - this.pitch) * Math.min(1, cdt * 12);
    this.roll += (this.steerVisual * 0.09 - this.roll) * Math.min(1, cdt * 10);
    this.wheelSpin += (this.speed / 0.009) * cdt;

    const rawRel = ((this.splineFloat - this.track.startIndex + n) % n);
    const relIdx = this.lap === 1 && rawRel > n * 0.85 ? rawRel - n : rawRel;
    this.progress = this.lap - 1 + relIdx / n;

    this.syncVisual();
  }

  public applyBump(nx: number, nz: number, impulse: number): void {
    // Project bump strictly onto track lateral axis so AI yields cleanly inside the road without ever leaving it!
    const lanePt = this.samplePolyline(this.track.spline, this.splineFloat);
    const latImp = (nx * lanePt.rx + nz * lanePt.rz) * impulse;
    this.bumpLatVel += latImp * 0.45;
  }

  private syncVisual(): void {
    this.root.position.set(this.x, this.y, this.z);
    this.root.rotation.order = 'YXZ';
    this.root.rotation.set(this.pitch, this.yaw, this.roll);
    for (const p of this.steerPivots) {
      p.rotation.y = -this.steerVisual * 0.42;
    }
    for (const w of this.spinWheels) {
      w.rotation.x = this.wheelSpin;
    }
  }
}
