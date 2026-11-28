import type { ControlState, SplinePoint, TrackBranch, TrackData } from './types';

export interface PhysicsEvents {
  boosted: boolean;
  bumped: number; // 0..1 intensity
  landed: number; // 0..1 intensity
  driftSparkTier: 0 | 1 | 2;
  checkpointHit: number | null;
  lapCompleted: boolean;
}

interface LaneMatch {
  branch: TrackBranch | null; // null = main track
  idx: number;
  point: SplinePoint;
  signedLat: number;
  dist2: number;
  halfWidth: number;
  inForkMouth: boolean;
}

export class KartPhysics {
  public x = 0;
  public y = 0.01;
  public z = 0;
  public vx = 0;
  public vy = 0;
  public vz = 0;
  public yaw = 0;
  public pitch = 0;
  public roll = 0;
  public speed = 0;
  public steerVisual = 0;
  public wheelSpin = 0;

  public grounded = true;
  public airTime = 0;
  public suspensionY = 0;
  public suspensionVel = 0;

  public drifting = false;
  public driftDir = 0;
  public driftCharge = 0;
  public boostTimer = 0;

  public nearestSplineIdx = 0;
  public activeBranchId: string | null = null;
  public lateralOffset = 0;
  public onTrack = true;

  public nextCheckpoint = 1;
  public currentLap = 1;
  public progress = 0;

  private track: TrackData;
  private boostCooldown = 0;

  // Tuned 1:50 Micro-Machines scale constants (~4.2 cm mini-karts on 33 cm wide road = 8x car width!)
  // Gives spacious passing, smooth cornering, and longer ~16-second laps across the huge room!
  private readonly MAX_SPEED = 0.92; // m/s (~115 scaled km/h at 1:50!)
  private readonly BOOST_SPEED = 1.32; // m/s (~165 scaled km/h!)
  private readonly MAX_REVERSE = -0.38;
  private readonly ACCEL = 1.85;
  private readonly BRAKE_FORCE = 3.2;
  private readonly GRAVITY = -4.2;
  public readonly KART_RADIUS = 0.026;

  constructor(track: TrackData) {
    this.track = track;
    this.resetToStart();
  }

  public resetToStart(): void {
    // Place Player cleanly in P4 F1 grid slot (Row 1 Right) so all 3 colorful rivals line up ahead
    // without blocking the chase camera during the 3-2-1 start countdown!
    const n = this.track.spline.length;
    const idx = (this.track.startIndex - 3 + n) % n;
    const pt = this.track.spline[idx];
    const lat = 0.058;
    this.x = pt.x + pt.rx * lat;
    this.y = pt.y + 0.003;
    this.z = pt.z + pt.rz * lat;
    this.yaw = Math.atan2(pt.tx, pt.tz);
    this.vx = 0;
    this.vy = 0;
    this.vz = 0;
    this.speed = 0;
    this.pitch = 0;
    this.roll = 0;
    this.grounded = true;
    this.airTime = 0;
    this.drifting = false;
    this.driftDir = 0;
    this.driftCharge = 0;
    this.boostTimer = 0;
    this.suspensionY = 0;
    this.suspensionVel = 0;
    this.nearestSplineIdx = idx;
    this.activeBranchId = null;
    this.nextCheckpoint = 1;
    this.currentLap = 1;
    this.progress = -0.012;
  }

  public resetToTrack(): void {
    const pt = this.track.spline[this.nearestSplineIdx];
    this.x = pt.x;
    this.y = pt.y + 0.025;
    this.z = pt.z;
    this.yaw = Math.atan2(pt.tx, pt.tz);
    this.vx = 0;
    this.vy = 0;
    this.vz = 0;
    this.speed = 0;
    this.pitch = 0;
    this.roll = 0;
    this.drifting = false;
    this.driftCharge = 0;
    this.grounded = true;
    this.activeBranchId = null;
  }

  private findClosestOnPolyline(
    pts: SplinePoint[],
    centerIdx: number,
    window: number,
    closed: boolean,
  ): { idx: number; dist2: number; signedLat: number } {
    const n = pts.length;
    let bestIdx = closed ? ((centerIdx % n) + n) % n : Math.max(0, Math.min(n - 1, centerIdx));
    let bestD2 = Infinity;

    const search = (from: number, to: number) => {
      for (let k = from; k <= to; k++) {
        const i = closed ? ((k % n) + n) % n : k;
        if (i < 0 || i >= n) continue;
        const p = pts[i];
        const dx = this.x - p.x;
        const dz = this.z - p.z;
        const d2 = dx * dx + dz * dz;
        if (d2 < bestD2) {
          bestD2 = d2;
          bestIdx = i;
        }
      }
    };

    if (window >= n / 2) {
      search(0, n - 1);
    } else {
      search(centerIdx - window, centerIdx + window);
      if (bestD2 > 0.25) search(0, n - 1);
    }

    const bp = pts[bestIdx];
    const signedLat = (this.x - bp.x) * bp.rx + (this.z - bp.z) * bp.rz;
    return { idx: bestIdx, dist2: bestD2, signedLat };
  }

  private findActiveLane(): LaneMatch {
    const main = this.track.spline;
    const n = main.length;
    const mainRes = this.findClosestOnPolyline(main, this.nearestSplineIdx, 28, true);

    let best: LaneMatch = {
      branch: null,
      idx: mainRes.idx,
      point: main[mainRes.idx],
      signedLat: mainRes.signedLat,
      dist2: mainRes.dist2,
      halfWidth: this.track.halfWidth,
      inForkMouth: false,
    };

    // Check if near any fork mouth on main track
    for (const br of this.track.branches) {
      const dStart = Math.min(
        Math.abs(mainRes.idx - br.startSplineIndex),
        n - Math.abs(mainRes.idx - br.startSplineIndex),
      );
      const dEnd = Math.min(
        Math.abs(mainRes.idx - br.endSplineIndex),
        n - Math.abs(mainRes.idx - br.endSplineIndex),
      );
      if (dStart <= 7 || dEnd <= 7) {
        best.inForkMouth = true;
      }

      // Check distance to branch polyline
      const bRes = this.findClosestOnPolyline(br.points, 0, br.points.length, false);
      // Prefer branch when clearly closer to its centerline (hysteresis keeps lane transitions silky smooth)
      const bias = this.activeBranchId === br.id ? 0.85 : 1.0;
      if (bRes.dist2 * bias < best.dist2) {
        const nearEnd = bRes.idx <= 5 || bRes.idx >= br.points.length - 6;
        best = {
          branch: br,
          idx: bRes.idx,
          point: br.points[bRes.idx],
          signedLat: bRes.signedLat,
          dist2: bRes.dist2,
          halfWidth: br.halfWidth,
          inForkMouth: nearEnd,
        };
      }
    }

    return best;
  }

  public applyBump(nx: number, nz: number, impulse: number): void {
    this.vx += nx * impulse;
    this.vz += nz * impulse;
    this.x += nx * 0.012;
    this.z += nz * 0.012;
  }

  public step(dt: number, input: ControlState, canDrive: boolean): PhysicsEvents {
    const events: PhysicsEvents = {
      boosted: false,
      bumped: 0,
      landed: 0,
      driftSparkTier: 0,
      checkpointHit: null,
      lapCompleted: false,
    };

    const clampedDt = Math.min(dt, 0.05);
    this.boostCooldown = Math.max(0, this.boostCooldown - clampedDt);

    const throttle = canDrive ? input.throttle : 0;
    const brake = canDrive ? input.brake : 0;
    const rawSteer = canDrive ? input.steer : 0;
    const wantDrift = canDrive ? input.drift : false;

    this.steerVisual += (rawSteer - this.steerVisual) * Math.min(1, clampedDt * 15);

    const lane = this.findActiveLane();
    this.activeBranchId = lane.branch ? lane.branch.id : null;
    if (!lane.branch) {
      this.nearestSplineIdx = lane.idx;
    } else {
      // Map branch progress back to approximate main spline index for HUD/progress
      const n = this.track.spline.length;
      const span = (lane.branch.endSplineIndex - lane.branch.startSplineIndex + n) % n;
      const frac = lane.idx / Math.max(1, lane.branch.points.length - 1);
      this.nearestSplineIdx = (lane.branch.startSplineIndex + Math.round(span * frac)) % n;
    }
    this.lateralOffset = lane.signedLat;
    this.onTrack = true;

    const sp = lane.point;
    const groundY = sp.y;
    const fx = Math.sin(this.yaw);
    const fz = Math.cos(this.yaw);
    const headingDotTrack = fx * sp.tx + fz * sp.tz;
    const surfaceSlopeY = sp.ty * headingDotTrack;

    // Drift state machine
    if (this.grounded && wantDrift && this.speed > 0.30) {
      if (!this.drifting) {
        if (Math.abs(rawSteer) > 0.14) {
          this.drifting = true;
          this.driftDir = Math.sign(rawSteer);
          this.driftCharge = 0;
        }
      } else {
        this.driftCharge += clampedDt * (0.8 + 0.55 * Math.abs(rawSteer));
        if (this.driftCharge >= 1.25) {
          events.driftSparkTier = 2;
        } else if (this.driftCharge >= 0.5) {
          events.driftSparkTier = 1;
        }
      }
    } else {
      if (this.drifting) {
        if (this.driftCharge >= 1.25) {
          this.boostTimer = Math.max(this.boostTimer, 1.1);
          events.boosted = true;
        } else if (this.driftCharge >= 0.5) {
          this.boostTimer = Math.max(this.boostTimer, 0.65);
          events.boosted = true;
        }
      }
      this.drifting = false;
      this.driftDir = 0;
      this.driftCharge = 0;
    }

    if (this.boostTimer > 0) {
      this.boostTimer = Math.max(0, this.boostTimer - clampedDt);
    }

    const fwdX = Math.sin(this.yaw);
    const fwdZ = Math.cos(this.yaw);
    const rightX = -fwdZ;
    const rightZ = fwdX;

    let vFwd = this.vx * fwdX + this.vz * fwdZ;
    let vLat = this.vx * rightX + this.vz * rightZ;

    const isBoost = this.boostTimer > 0;
    const targetMax = isBoost ? this.BOOST_SPEED : this.MAX_SPEED;

    if (this.grounded) {
      if (throttle > 0.01) {
        vFwd += this.ACCEL * throttle * (isBoost ? 1.65 : 1.0) * clampedDt;
      }
      if (brake > 0.01) {
        if (vFwd > 0.08) {
          vFwd = Math.max(0, vFwd - this.BRAKE_FORCE * brake * clampedDt);
        } else {
          vFwd -= this.ACCEL * 0.65 * brake * clampedDt;
        }
      }
      if (isBoost && vFwd < this.BOOST_SPEED * 0.92) {
        vFwd += 4.5 * clampedDt;
      }

      const drag = throttle > 0.05 ? 0.52 : 1.75;
      vFwd -= vFwd * drag * clampedDt;
      vFwd -= surfaceSlopeY * 0.95 * clampedDt;
      vFwd = Math.max(this.MAX_REVERSE, Math.min(targetMax, vFwd));

      const speedFactor = Math.min(1, Math.abs(vFwd) / 0.18);
      const revSign = vFwd >= -0.03 ? 1 : -1;
      let steerRate = 2.95;
      let effectiveSteer = rawSteer;

      if (this.drifting) {
        effectiveSteer = this.driftDir * 0.58 + rawSteer * 0.62;
        steerRate = 3.25;
      }
      this.yaw -= effectiveSteer * steerRate * speedFactor * revSign * clampedDt;

      const latGrip = this.drifting ? 3.8 : 13.5;
      vLat -= vLat * Math.min(1, latGrip * clampedDt);
      if (this.drifting) {
        vLat += -this.driftDir * 0.14 * clampedDt;
      }
    } else {
      this.yaw -= rawSteer * 0.9 * clampedDt;
      vFwd *= 1 - 0.1 * clampedDt;
    }

    const nFwdX = Math.sin(this.yaw);
    const nFwdZ = Math.cos(this.yaw);
    const nRightX = -nFwdZ;
    const nRightZ = nFwdX;
    this.vx = nFwdX * vFwd + nRightX * vLat;
    this.vz = nFwdZ * vFwd + nRightZ * vLat;
    this.speed = vFwd;

    this.x += this.vx * clampedDt;
    this.z += this.vz * clampedDt;

    // Vertical & Ramp Launch physics
    if (this.grounded) {
      const targetVy = surfaceSlopeY * Math.max(0, vFwd);
      const drop = this.y - groundY;
      if (drop > 0.018 && vFwd > 0.62) {
        this.grounded = false;
        this.vy = Math.max(0.24, targetVy + 0.12);
        this.airTime = 0;
      } else {
        this.y = groundY;
        this.vy = targetVy;
      }
    } else {
      this.airTime += clampedDt;
      this.vy += this.GRAVITY * clampedDt;
      this.y += this.vy * clampedDt;
      if (this.y <= groundY) {
        const impact = Math.min(1, Math.abs(this.vy) / 2.2);
        this.y = groundY;
        this.vy = 0;
        this.grounded = true;
        if (this.airTime > 0.12) {
          events.landed = impact;
          this.suspensionVel = -0.22 * impact;
        }
        this.airTime = 0;
      }
    }

    // Spring-damper suspension
    const suspForce = -130 * this.suspensionY - 16 * this.suspensionVel;
    this.suspensionVel += suspForce * clampedDt;
    this.suspensionY += this.suspensionVel * clampedDt;

    const targetPitch = this.grounded
      ? -Math.asin(Math.max(-0.55, Math.min(0.55, surfaceSlopeY)))
      : Math.max(-0.32, Math.min(0.32, -this.vy * 0.14));
    const targetRoll = (this.drifting ? this.driftDir * 0.14 : rawSteer * 0.08) * Math.min(1, Math.abs(vFwd) / 0.65);
    this.pitch += (targetPitch - this.pitch) * Math.min(1, clampedDt * 12);
    this.roll += (targetRoll - this.roll) * Math.min(1, clampedDt * 11);
    this.wheelSpin += (this.speed / 0.009) * clampedDt;

    // CONTINUOUS TRACK BARRIERS — impossible to escape track or clip walls!
    const postLane = this.findActiveLane();
    const wallLimit = postLane.halfWidth - this.KART_RADIUS * 0.95;
    const effectiveLimit = postLane.inForkMouth ? wallLimit + 0.12 : wallLimit;
    if (Math.abs(postLane.signedLat) > effectiveLimit) {
      const p = postLane.point;
      const sign = Math.sign(postLane.signedLat);
      const excess = Math.abs(postLane.signedLat) - effectiveLimit;
      this.x -= p.rx * sign * excess;
      this.z -= p.rz * sign * excess;

      // Silky forgiving barrier wall-slide (keeps forward momentum without stalling!)
      const vn = this.vx * p.rx * sign + this.vz * p.rz * sign;
      if (vn > 0) {
        this.vx -= p.rx * sign * vn * 1.12;
        this.vz -= p.rz * sign * vn * 1.12;
        this.vx *= 0.96;
        this.vz *= 0.96;
        events.bumped = Math.max(events.bumped, Math.min(1, vn / 0.85));
      }
    }

    // Boost pads
    if (this.boostCooldown <= 0 && this.grounded) {
      for (const pad of this.track.boostPads) {
        const d = Math.hypot(this.x - pad.x, this.z - pad.z);
        if (d < pad.radius && Math.abs(this.y - pad.y) < 0.12) {
          this.boostTimer = Math.max(this.boostTimer, 1.25);
          this.boostCooldown = 0.75;
          events.boosted = true;
          break;
        }
      }
    }

    // Checkpoints & Lap progression
    const cps = this.track.checkpoints;
    const targetCp = cps[this.nextCheckpoint % cps.length];
    const cpDist = Math.hypot(this.x - targetCp.x, this.z - targetCp.z);
    // Generous checkpoint radius so both main & alternate fork lanes register seamlessly!
    if (cpDist < 0.58) {
      events.checkpointHit = this.nextCheckpoint;
      if (this.nextCheckpoint === 0) {
        events.lapCompleted = true;
        this.currentLap += 1;
        this.nextCheckpoint = 1;
      } else {
        this.nextCheckpoint = (this.nextCheckpoint + 1) % cps.length;
      }
    }

    // Continuous race progress for live standings (1/4..4/4), keeping pre-start grid slots slightly negative on Lap 1
    const n = this.track.spline.length;
    const rawRel = ((this.nearestSplineIdx - this.track.startIndex) % n + n) % n;
    const rel = this.currentLap === 1 && this.nextCheckpoint === 1 && rawRel > n * 0.85 ? rawRel - n : rawRel;
    this.progress = this.currentLap - 1 + rel / n;

    return events;
  }
}
