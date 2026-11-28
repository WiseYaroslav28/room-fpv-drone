import * as THREE from 'three';
import type { DroneAudio } from './droneAudio';

export interface FpvGateDef {
  pos: THREE.Vector3;
  yaw: number; // ring plane facing direction (radians around Y)
  label: string;
}

export interface FpvGameHudState {
  active: boolean;
  finished: boolean;
  score: number;
  bestScore: number;
  combo: number;
  timeLeft: number;
  gatesCleared: number;
  crystalsCollected: number;
  toast: string;
  toastTimer: number;
  activeGatePos: THREE.Vector3 | null;
  crystalPositions: THREE.Vector3[];
}

interface BurstParticle {
  mesh: THREE.Mesh;
  vel: THREE.Vector3;
  life: number;
  maxLife: number;
}

interface CrystalItem {
  mesh: THREE.Mesh;
  basePos: THREE.Vector3;
  phase: number;
  collected: boolean;
}

const BEST_SCORE_KEY = 'room_fpv_best_score_v1';

/**
 * Indoor FPV Tiny Whoop Ring & Crystal Rush mini-game!
 * Spawns glowing neon FPV slalom hoops + spinning golden energy crystals strictly in
 * verified open airspace across the room (looks awesome both with lights ON and in Night Mode!).
 */
export class FpvRingGame {
  public readonly root = new THREE.Group();
  public active = false;
  public finished = false;
  public score = 0;
  public bestScore = 0;
  public combo = 1;
  public timeLeft = 60;
  public gatesCleared = 0;
  public crystalsCollected = 0;

  private toast = '';
  private toastTimer = 0;
  private comboDecayTimer = 0;

  // Hand-plotted open indoor flight waypoints verified clear of all 18 furniture colliders
  private readonly gates: FpvGateDef[] = [
    { pos: new THREE.Vector3(0.30, 1.32, -0.52), yaw: Math.PI * 0.45, label: 'Ковёр у ТВ' },
    { pos: new THREE.Vector3(1.52, 1.54, -0.55), yaw: Math.PI * 0.80, label: 'Аквариум и картина' },
    { pos: new THREE.Vector3(2.06, 1.46, 0.24),  yaw: Math.PI * 1.15, label: 'Вдоль штор' },
    { pos: new THREE.Vector3(1.08, 1.14, 0.14),  yaw: Math.PI * 1.50, label: 'Над столиком' },
    { pos: new THREE.Vector3(-0.08, 1.28, 0.56), yaw: Math.PI * 1.55, label: 'Мимо стула и прохода' },
    { pos: new THREE.Vector3(-0.98, 1.44, 0.94), yaw: Math.PI * 1.75, label: 'У коридора' },
    { pos: new THREE.Vector3(-2.05, 1.24, 0.40), yaw: Math.PI * 0.02, label: 'Над кроватью' },
    { pos: new THREE.Vector3(-1.82, 1.58, -0.58), yaw: Math.PI * 0.42, label: 'У навесного шкафа' },
    { pos: new THREE.Vector3(-0.42, 1.66, -0.56), yaw: Math.PI * 0.55, label: 'Мимо 65" ТВ и часов' },
    { pos: new THREE.Vector3(0.18, 1.94, 0.08),  yaw: Math.PI * 0.35, label: 'Петля под люстрой' },
  ];

  private gateIndex = 0;
  private activeGateGroup = new THREE.Group();
  private nextGateGroup = new THREE.Group();
  private activeRingMat: THREE.MeshStandardMaterial;
  private activeInnerMat: THREE.MeshStandardMaterial;
  private gateLight: THREE.PointLight;
  private crystals: CrystalItem[] = [];
  private particles: BurstParticle[] = [];
  private particleGeo = new THREE.OctahedronGeometry(0.016, 0);
  private crystalGeo = new THREE.OctahedronGeometry(0.052, 0);
  private crystalMat: THREE.MeshStandardMaterial;

  // Holographic 3D waypoint arrow orbiting just above the drone when active
  private guideArrow = new THREE.Group();

  private elapsed = 0;
  private audio: DroneAudio;

  constructor(scene: THREE.Scene, audio: DroneAudio) {
    this.audio = audio;
    try {
      this.bestScore = Number(localStorage.getItem(BEST_SCORE_KEY) || '0') || 0;
    } catch {
      this.bestScore = 0;
    }

    // Active neon FPV gate (cyan outer tube + golden inner shimmer ring + 4 corner LEDs)
    this.activeRingMat = new THREE.MeshStandardMaterial({
      color: 0x00f0ff,
      emissive: 0x00e5ff,
      emissiveIntensity: 2.2,
      roughness: 0.2,
      metalness: 0.1,
    });
    this.activeInnerMat = new THREE.MeshStandardMaterial({
      color: 0xffcf40,
      emissive: 0xffaa00,
      emissiveIntensity: 1.6,
      roughness: 0.25,
      transparent: true,
      opacity: 0.85,
    });

    const outerTorus = new THREE.Mesh(new THREE.TorusGeometry(0.21, 0.014, 14, 48), this.activeRingMat);
    const innerTorus = new THREE.Mesh(new THREE.TorusGeometry(0.18, 0.005, 10, 48), this.activeInnerMat);
    this.activeGateGroup.add(outerTorus, innerTorus);

    // 4 small glowing beacon nodes around the gate perimeter
    const nodeGeo = new THREE.SphereGeometry(0.018, 12, 12);
    for (let i = 0; i < 4; i++) {
      const a = (i * Math.PI) / 2;
      const node = new THREE.Mesh(nodeGeo, this.activeInnerMat);
      node.position.set(Math.cos(a) * 0.21, Math.sin(a) * 0.21, 0);
      this.activeGateGroup.add(node);
    }

    this.gateLight = new THREE.PointLight(0x00e5ff, 1.5, 2.2, 1.8);
    this.activeGateGroup.add(this.gateLight);

    // Subtle preview of the next gate (translucent violet ghost ring)
    const nextMat = new THREE.MeshStandardMaterial({
      color: 0xa855f7,
      emissive: 0x9333ea,
      emissiveIntensity: 0.9,
      transparent: true,
      opacity: 0.28,
      roughness: 0.3,
    });
    const nextTorus = new THREE.Mesh(new THREE.TorusGeometry(0.20, 0.010, 10, 36), nextMat);
    this.nextGateGroup.add(nextTorus);

    // Golden energy crystal material
    this.crystalMat = new THREE.MeshStandardMaterial({
      color: 0xffdd44,
      emissive: 0xff9900,
      emissiveIntensity: 1.7,
      roughness: 0.18,
      metalness: 0.25,
    });

    // Sleek glowing directional pointer arrow floating softly above the drone
    const arrowMat = new THREE.MeshStandardMaterial({
      color: 0x00f5ff,
      emissive: 0x00e5ff,
      emissiveIntensity: 1.8,
      transparent: true,
      opacity: 0.85,
      roughness: 0.2,
    });
    const arrowCone = new THREE.Mesh(new THREE.ConeGeometry(0.016, 0.052, 10), arrowMat);
    arrowCone.rotation.x = Math.PI / 2;
    arrowCone.position.z = 0.018;
    const arrowTail = new THREE.Mesh(new THREE.CylinderGeometry(0.0055, 0.0055, 0.034, 8), arrowMat);
    arrowTail.rotation.x = Math.PI / 2;
    arrowTail.position.z = -0.022;
    this.guideArrow.add(arrowCone, arrowTail);

    this.root.add(this.activeGateGroup, this.nextGateGroup, this.guideArrow);
    this.root.visible = false;
    scene.add(this.root);
  }

  public start(): void {
    this.clearCrystals();
    this.clearParticles();
    this.active = true;
    this.finished = false;
    this.score = 0;
    this.combo = 1;
    this.timeLeft = 75;
    this.gatesCleared = 0;
    this.crystalsCollected = 0;
    this.comboDecayTimer = 8;
    this.gateIndex = 0;
    this.root.visible = true;
    this.positionGates();
    this.spawnCrystalsBetween(new THREE.Vector3(-0.38, 1.15, 0.06), this.gates[0].pos, 2);
    this.showToast('🏁 ПРОЛЕТАЙ ЧЕРЕЗ КОЛЬЦА!');
    this.audio.playGatePass(1);
  }

  public stop(): void {
    this.active = false;
    this.finished = false;
    this.root.visible = false;
    this.clearCrystals();
    this.clearParticles();
    this.toast = '';
    this.toastTimer = 0;
  }

  private showToast(msg: string): void {
    this.toast = msg;
    this.toastTimer = 1.65;
  }

  private positionGates(): void {
    const cur = this.gates[this.gateIndex % this.gates.length];
    const nxt = this.gates[(this.gateIndex + 1) % this.gates.length];
    this.activeGateGroup.position.copy(cur.pos);
    this.activeGateGroup.rotation.set(0, cur.yaw, 0);
    this.nextGateGroup.position.copy(nxt.pos);
    this.nextGateGroup.rotation.set(0, nxt.yaw, 0);
  }

  private clearCrystals(): void {
    for (const c of this.crystals) this.root.remove(c.mesh);
    this.crystals = [];
  }

  private clearParticles(): void {
    for (const p of this.particles) this.root.remove(p.mesh);
    this.particles = [];
  }

  private spawnCrystalsBetween(from: THREE.Vector3, to: THREE.Vector3, count = 3): void {
    this.clearCrystals();
    for (let i = 1; i <= count; i++) {
      const t = i / (count + 1);
      const pos = new THREE.Vector3().lerpVectors(from, to, t);
      // Slight joyful arc above straight line, clamped safely below ceiling & above furniture
      pos.y = Math.min(2.25, Math.max(1.05, pos.y + Math.sin(t * Math.PI) * 0.18));
      const mesh = new THREE.Mesh(this.crystalGeo, this.crystalMat);
      mesh.position.copy(pos);
      this.root.add(mesh);
      this.crystals.push({ mesh, basePos: pos.clone(), phase: i * 1.4, collected: false });
    }
  }

  private spawnBurst(origin: THREE.Vector3, hexColor: number, count = 16): void {
    const mat = new THREE.MeshBasicMaterial({ color: hexColor });
    for (let i = 0; i < count; i++) {
      const mesh = new THREE.Mesh(this.particleGeo, mat);
      mesh.position.copy(origin);
      const theta = Math.random() * Math.PI * 2;
      const phi = (Math.random() - 0.5) * Math.PI;
      const spd = 1.0 + Math.random() * 1.8;
      const vel = new THREE.Vector3(
        Math.cos(theta) * Math.cos(phi) * spd,
        Math.sin(phi) * spd + 0.4,
        Math.sin(theta) * Math.cos(phi) * spd,
      );
      this.root.add(mesh);
      this.particles.push({ mesh, vel, life: 0, maxLife: 0.45 + Math.random() * 0.25 });
    }
  }

  public update(dt: number, dronePos: THREE.Vector3, showArrow: boolean): FpvGameHudState {
    this.elapsed += dt;

    // Always animate celebration particles even right after finish
    for (let i = this.particles.length - 1; i >= 0; i--) {
      const p = this.particles[i];
      p.life += dt;
      if (p.life >= p.maxLife) {
        this.root.remove(p.mesh);
        this.particles.splice(i, 1);
      } else {
        p.mesh.position.addScaledVector(p.vel, dt);
        p.vel.y -= 2.4 * dt;
        const s = 1 - p.life / p.maxLife;
        p.mesh.scale.setScalar(Math.max(0.01, s));
        p.mesh.rotation.x += dt * 8;
        p.mesh.rotation.y += dt * 10;
      }
    }

    if (this.toastTimer > 0) {
      this.toastTimer = Math.max(0, this.toastTimer - dt);
      if (this.toastTimer === 0) this.toast = '';
    }

    if (!this.active || this.finished) {
      this.guideArrow.visible = false;
      return this.getHudState();
    }

    // Countdown timer
    this.timeLeft = Math.max(0, this.timeLeft - dt);
    if (this.timeLeft <= 0) {
      this.finished = true;
      this.guideArrow.visible = false;
      if (this.score > this.bestScore) {
        this.bestScore = this.score;
        try {
          localStorage.setItem(BEST_SCORE_KEY, String(this.bestScore));
        } catch {
          // ignore storage restriction
        }
      }
      this.audio.playFinish();
      return this.getHudState();
    }

    // Combo decay
    this.comboDecayTimer -= dt;
    if (this.comboDecayTimer <= 0 && this.combo > 1) {
      this.combo = Math.max(1, this.combo - 1);
      this.comboDecayTimer = 6.0;
    }

    // Pulse active neon gate + spin crystals
    const pulse = 1.0 + Math.sin(this.elapsed * 5.2) * 0.045;
    this.activeGateGroup.scale.setScalar(pulse);
    this.activeRingMat.emissiveIntensity = 1.9 + Math.sin(this.elapsed * 6.0) * 0.5;
    this.gateLight.intensity = 1.5 + Math.sin(this.elapsed * 6.0) * 0.45;
    this.nextGateGroup.scale.setScalar(0.95 + Math.sin(this.elapsed * 2.5) * 0.03);

    const curGate = this.gates[this.gateIndex % this.gates.length];

    // Floating guide arrow pointing from tiny nano-drone toward active gate!
    this.guideArrow.visible = showArrow;
    if (showArrow) {
      this.guideArrow.position.set(dronePos.x, dronePos.y + 0.062, dronePos.z);
      this.guideArrow.lookAt(curGate.pos);
    }

    // Check spinning crystals collection
    for (const c of this.crystals) {
      if (c.collected) continue;
      c.mesh.position.y = c.basePos.y + Math.sin(this.elapsed * 3.8 + c.phase) * 0.040;
      c.mesh.rotation.y = this.elapsed * 2.8 + c.phase;
      c.mesh.rotation.x = Math.sin(this.elapsed * 1.9 + c.phase) * 0.35;

      if (dronePos.distanceTo(c.mesh.position) < 0.21) {
        c.collected = true;
        c.mesh.visible = false;
        this.crystalsCollected++;
        const pts = 25 * this.combo;
        this.score += pts;
        this.comboDecayTimer = 8.5;
        this.spawnBurst(c.mesh.position, 0xffdd44, 10);
        this.audio.playCrystal(this.combo);
        this.showToast(`✦ +${pts}`);
      }
    }

    // Check passing through active FPV Gate!
    if (dronePos.distanceTo(curGate.pos) < 0.26) {
      const prevPos = curGate.pos.clone();
      this.gatesCleared++;
      const pts = 100 * this.combo;
      this.score += pts;
      this.combo = Math.min(5, this.combo + 1);
      this.comboDecayTimer = 9.5;
      this.timeLeft = Math.min(99, this.timeLeft + 4.5);
      this.spawnBurst(prevPos, 0x00f0ff, 22);
      this.audio.playGatePass(this.combo);
      this.showToast(`🎯 +${pts} · КОМБО x${this.combo}! (+4.5с)`);

      this.gateIndex = (this.gateIndex + 1) % this.gates.length;
      this.positionGates();
      this.spawnCrystalsBetween(prevPos, this.gates[this.gateIndex].pos, 3);
    }

    return this.getHudState();
  }

  public getHudState(): FpvGameHudState {
    return {
      active: this.active,
      finished: this.finished,
      score: this.score,
      bestScore: this.bestScore,
      combo: this.combo,
      timeLeft: this.timeLeft,
      gatesCleared: this.gatesCleared,
      crystalsCollected: this.crystalsCollected,
      toast: this.toast,
      toastTimer: this.toastTimer,
      activeGatePos: this.active && !this.finished ? this.gates[this.gateIndex % this.gates.length].pos : null,
      crystalPositions: this.crystals.filter((c) => !c.collected).map((c) => c.mesh.position),
    };
  }
}
