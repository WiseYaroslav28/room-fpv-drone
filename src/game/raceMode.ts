import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { AI_PRESETS, AiRacer, MINI_KART_SCALE } from './ai';
import { KartAudio } from './audio';
import { InputManager } from './input';
import type { MobileRaceState } from './mobileControls';
import { ParticleSystem } from './particles';
import { KartPhysics } from './physics';
import type { TrackData } from './types';

export type RaceCamMode = 'chase' | 'cockpit' | 'diorama';

export interface RaceHudUpdate {
  active: boolean;
  finished: boolean;
  position: number;
  totalRacers: number;
  lap: number;
  totalLaps: number;
  speedKmh: number;
  boostPct: number;
  raceTime: number;
  bannerText: string;
  activeDevice: string;
}

/**
 * Self-contained Elevated Room Grand Prix Micro-Kart Racing Mode!
 * Loads room_race_track.glb, room_race_track.json, and kart_mini.glb lazily on first entry,
 * spawns the player's RGB micro-kart + 3 competitive AI rivals, and supports Chase / Cockpit / Diorama views.
 */
export class RoomRaceMode {
  public readonly root = new THREE.Group();
  public active = false;
  public loaded = false;
  public camMode: RaceCamMode = 'chase';
  public trackData: TrackData | null = null;
  public finished = false;
  public finishPos = 1;
  public raceTime = 0;

  private loader = new GLTFLoader();
  private physics: KartPhysics | null = null;
  private ais: AiRacer[] = [];
  private playerRoot = new THREE.Group();
  private playerVisual: THREE.Object3D | null = null;
  private spinWheels: THREE.Object3D[] = [];
  private steerPivots: THREE.Group[] = [];
  private playerHeadlight: THREE.SpotLight | null = null;
  private playerUnderglow: THREE.PointLight | null = null;
  private underglowMat: THREE.MeshBasicMaterial | null = null;

  public readonly audio = new KartAudio();
  public readonly input = new InputManager();
  private particles: ParticleSystem;

  private countdown = 0;
  private prevCountNum = 4;
  private goBannerTimer = 0;
  private totalLaps = 3;
  private camPos = new THREE.Vector3();
  private camLook = new THREE.Vector3();
  private elapsed = 0;

  constructor(private scene: THREE.Scene) {
    this.particles = new ParticleSystem(this.root);
    this.root.visible = false;
    this.scene.add(this.root);
  }

  public async ensureLoaded(): Promise<void> {
    if (this.loaded) return;
    const [trackGltf, kartGltf, trackJson] = await Promise.all([
      this.loader.loadAsync('./models/room_race_track.glb'),
      this.loader.loadAsync('./models/kart_mini.glb'),
      fetch('./models/room_race_track.json').then((r) => r.json() as Promise<TrackData>),
    ]);

    this.trackData = trackJson;

    trackGltf.scene.traverse((obj) => {
      if (obj instanceof THREE.Mesh) {
        obj.receiveShadow = true;
        obj.castShadow = false;
      }
    });
    this.root.add(trackGltf.scene);

    // Miniature 1:50 Player Micro-Kart (0.42x scale -> ~4.2 cm wide on 33 cm track!)
    this.playerVisual = kartGltf.scene.clone(true);
    this.playerVisual.scale.setScalar(MINI_KART_SCALE);
    this.playerVisual.traverse((obj) => {
      if (obj instanceof THREE.Mesh) {
        obj.castShadow = true;
        obj.receiveShadow = true;
      }
    });
    for (const wName of ['Wheel_FL', 'Wheel_FR', 'Wheel_RL', 'Wheel_RR']) {
      const wheel = this.playerVisual.getObjectByName(wName);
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

    // Proportioned RGB underglow plate & headlights on Player Mini-Kart!
    this.underglowMat = new THREE.MeshBasicMaterial({ color: 0x00f0ff });
    const glowStrip = new THREE.Mesh(new THREE.BoxGeometry(0.028, 0.0028, 0.048), this.underglowMat);
    glowStrip.position.set(0, 0.005, 0);
    this.playerRoot.add(glowStrip);

    this.playerUnderglow = new THREE.PointLight(0x00f0ff, 0.35, 0.42, 1.8);
    this.playerUnderglow.position.set(0, 0.012, 0);
    this.playerRoot.add(this.playerUnderglow);

    this.playerHeadlight = new THREE.SpotLight(0xfff6e0, 0.5, 2.2, Math.PI / 3.8, 0.6, 1.4);
    this.playerHeadlight.position.set(0, 0.020, 0.030);
    this.playerHeadlight.target.position.set(0, 0.0, 0.65);
    this.playerRoot.add(this.playerHeadlight, this.playerHeadlight.target);

    this.playerRoot.add(this.playerVisual);
    this.root.add(this.playerRoot);

    this.physics = new KartPhysics(trackJson);

    // Spawn 3 competitive colored AI mini-karts on the 2x2 F1 start grid!
    this.ais = [];
    for (let i = 0; i < 3; i++) {
      const ai = new AiRacer(AI_PRESETS[i], trackJson, kartGltf.scene, i + 1);
      const rGlow = new THREE.Mesh(
        new THREE.BoxGeometry(0.026, 0.0026, 0.044),
        new THREE.MeshBasicMaterial({ color: AI_PRESETS[i].colorHex }),
      );
      rGlow.position.set(0, 0.005, 0);
      ai.root.add(rGlow);
      this.root.add(ai.root);
      this.ais.push(ai);
    }

    this.loaded = true;
  }

  public startRace(): void {
    if (!this.physics || !this.trackData) return;
    this.active = true;
    this.finished = false;
    this.raceTime = 0;
    this.countdown = 3.2;
    this.prevCountNum = 4;
    this.goBannerTimer = 0;
    this.root.visible = true;
    this.audio.unlock();
    this.audio.setSilent(false);

    this.physics.resetToStart();
    this.ais.forEach((ai, i) => ai.resetToGrid(i + 1));

    // Snap camera right behind miniature player kart on the spacious 2x2 F1 start grid
    const fx = Math.sin(this.physics.yaw);
    const fz = Math.cos(this.physics.yaw);
    this.camPos.set(this.physics.x - fx * 0.21, this.physics.y + 0.095, this.physics.z - fz * 0.21);
    this.camLook.set(this.physics.x + fx * 0.24, this.physics.y + 0.028, this.physics.z + fz * 0.24);
    this.syncPlayerVisual();
  }

  public stopRace(): void {
    this.active = false;
    this.finished = false;
    this.root.visible = false;
    this.audio.setSilent(true);
  }

  public cycleCamera(): RaceCamMode {
    const order: RaceCamMode[] = ['chase', 'cockpit', 'diorama'];
    this.camMode = order[(order.indexOf(this.camMode) + 1) % order.length];
    if (this.playerVisual) {
      this.playerVisual.visible = this.camMode !== 'cockpit';
    }
    return this.camMode;
  }

  public resetKart(): void {
    this.physics?.resetToTrack();
  }

  private syncPlayerVisual(): void {
    if (!this.physics) return;
    this.playerRoot.position.set(
      this.physics.x,
      this.physics.y + Math.max(-0.015, Math.min(0.02, this.physics.suspensionY)),
      this.physics.z,
    );
    this.playerRoot.rotation.order = 'YXZ';
    this.playerRoot.rotation.set(this.physics.pitch, this.physics.yaw, this.physics.roll);
    for (const p of this.steerPivots) p.rotation.y = -this.physics.steerVisual * 0.45;
    for (const w of this.spinWheels) w.rotation.x = this.physics.wheelSpin;
  }

  public step(
    dt: number,
    xrSession: XRSession | null,
    camera: THREE.PerspectiveCamera,
    nightAmount: number,
    dialogOpen: boolean,
    mobileInput?: MobileRaceState,
  ): RaceHudUpdate {
    this.elapsed += dt;
    if (!this.active || !this.physics || !this.trackData) {
      return {
        active: false, finished: false, position: 1, totalRacers: 4,
        lap: 1, totalLaps: this.totalLaps, speedKmh: 0, boostPct: 0,
        raceTime: 0, bannerText: '', activeDevice: 'Клавиатура',
      };
    }

    // Animate cyberpunk RGB underglow & night headlights!
    const hue = (this.elapsed * 0.25) % 1.0;
    const rgbCol = new THREE.Color().setHSL(hue, 0.95, 0.55);
    if (this.underglowMat) this.underglowMat.color.copy(rgbCol);
    if (this.playerUnderglow) {
      this.playerUnderglow.color.copy(rgbCol);
      this.playerUnderglow.intensity = THREE.MathUtils.lerp(0.35, 1.35, nightAmount);
    }
    if (this.playerHeadlight) {
      this.playerHeadlight.intensity = THREE.MathUtils.lerp(0.3, 2.8, nightAmount);
    }

    const ctrl = this.input.poll(xrSession, mobileInput);
    if (ctrl.cameraPressed && !dialogOpen) this.cycleCamera();
    if (ctrl.resetPressed && !dialogOpen) this.resetKart();

    // Countdown sequence 3 -> 2 -> 1 -> GO!
    let bannerText = '';
    let canDrive = !dialogOpen && !this.finished;
    if (this.countdown > 0) {
      canDrive = false;
      this.countdown = Math.max(0, this.countdown - dt);
      const num = Math.ceil(this.countdown);
      if (num > 0) {
        bannerText = String(num);
        if (num < this.prevCountNum) {
          this.prevCountNum = num;
          this.audio.playBeep(false);
        }
      } else {
        this.audio.playBeep(true);
        this.goBannerTimer = 1.0;
      }
    } else if (this.goBannerTimer > 0) {
      this.goBannerTimer = Math.max(0, this.goBannerTimer - dt);
      bannerText = 'СТАРТ!';
    }

    if (canDrive) {
      this.raceTime += dt;
    }

    const ev = this.physics.step(dt, ctrl, canDrive);

    // Step AI racers & mini-kart gentle bumper collisions (plus AI-to-AI separation!)
    for (const ai of this.ais) {
      ai.step(dt, canDrive, this.physics.progress);
      const dx = this.physics.x - ai.x;
      const dz = this.physics.z - ai.z;
      const dist = Math.hypot(dx, dz);
      const minD = 0.052;
      if (dist > 0.001 && dist < minD && Math.abs(this.physics.y - ai.y) < 0.06) {
        const nx = dx / dist;
        const nz = dz / dist;
        this.physics.applyBump(nx, nz, 0.22);
        ai.applyBump(-nx, -nz, 0.28);
        ev.bumped = Math.max(ev.bumped, 0.45);
      }
    }
    for (let i = 0; i < this.ais.length; i++) {
      for (let j = i + 1; j < this.ais.length; j++) {
        const a = this.ais[i];
        const b = this.ais[j];
        const dx = a.x - b.x;
        const dz = a.z - b.z;
        const dist = Math.hypot(dx, dz);
        if (dist > 0.001 && dist < 0.052 && Math.abs(a.y - b.y) < 0.06) {
          const nx = dx / dist;
          const nz = dz / dist;
          a.applyBump(nx, nz, 0.20);
          b.applyBump(-nx, -nz, 0.20);
        }
      }
    }

    // Audio & Particle feedback
    if (ev.boosted) this.audio.playBoost();
    if (ev.bumped > 0.15) this.audio.playBump(ev.bumped);
    if (ev.lapCompleted) {
      if (this.physics.currentLap > this.totalLaps) {
        this.finished = true;
        this.audio.playLapChime(true);
      } else {
        this.audio.playLapChime(false);
        bannerText = `КРУГ ${this.physics.currentLap} / ${this.totalLaps}`;
      }
    }

    // Drift sparks & boost flames scaled to miniature 0.42x karts
    const fx = Math.sin(this.physics.yaw);
    const fz = Math.cos(this.physics.yaw);
    if (ev.driftSparkTier > 0) {
      const col = ev.driftSparkTier === 2 ? 0x00e5ff : 0xffaa22;
      this.particles.emit(
        this.physics.x - fx * 0.028,
        this.physics.y + 0.008,
        this.physics.z - fz * 0.028,
        (Math.random() - 0.5) * 0.35 - fx * 0.32,
        0.18 + Math.random() * 0.22,
        (Math.random() - 0.5) * 0.35 - fz * 0.32,
        col,
        0.42,
        0.22,
      );
    }
    if (this.physics.boostTimer > 0) {
      this.particles.emit(
        this.physics.x - fx * 0.032,
        this.physics.y + 0.012,
        this.physics.z - fz * 0.032,
        -fx * 0.55 + (Math.random() - 0.5) * 0.14,
        0.08 + Math.random() * 0.10,
        -fz * 0.55 + (Math.random() - 0.5) * 0.14,
        0x00f0ff,
        0.52,
        0.18,
      );
    }
    this.particles.update(dt);

    const speedNorm = Math.min(1.3, Math.abs(this.physics.speed) / 0.92);
    this.audio.updateEngine(speedNorm, canDrive ? ctrl.throttle : 0, this.physics.drifting, this.physics.boostTimer > 0, this.physics.grounded);

    this.syncPlayerVisual();

    // Compute live standing (1..4)
    let pos = 1;
    for (const ai of this.ais) {
      if (ai.progress > this.physics.progress) pos++;
    }
    if (!this.finished) this.finishPos = pos;

    // Update Race Camera (Closer 1:50 Micro-Chase / Cockpit / Diorama!)
    if (!xrSession) {
      if (this.camMode === 'chase') {
        camera.fov = this.physics.boostTimer > 0 ? 74 : 68;
        camera.updateProjectionMatrix();
        const desired = new THREE.Vector3(
          Math.max(-2.76, Math.min(2.64, this.physics.x - fx * 0.21)),
          Math.max(0.06, Math.min(2.35, this.physics.y + 0.095)),
          Math.max(-1.36, Math.min(2.48, this.physics.z - fz * 0.21)),
        );
        this.camPos.lerp(desired, Math.min(1, dt * 11));
        this.camLook.lerp(
          new THREE.Vector3(this.physics.x + fx * 0.24, this.physics.y + 0.028, this.physics.z + fz * 0.24),
          Math.min(1, dt * 14),
        );
        camera.position.copy(this.camPos);
        camera.lookAt(this.camLook);
      } else if (this.camMode === 'cockpit') {
        camera.fov = 78;
        camera.updateProjectionMatrix();
        camera.position.set(this.physics.x + fx * 0.012, this.physics.y + 0.038, this.physics.z + fz * 0.012);
        camera.lookAt(this.physics.x + fx * 0.75, this.physics.y + 0.025 - this.physics.pitch * 0.45, this.physics.z + fz * 0.75);
      } else {
        camera.fov = 64;
        camera.updateProjectionMatrix();
        camera.position.set(-0.75, 1.72, 0.95);
        camera.lookAt(this.physics.x, this.physics.y + 0.03, this.physics.z);
      }
    }

    const boostPct = this.physics.boostTimer > 0
      ? 100
      : Math.min(100, Math.round((this.physics.driftCharge / 1.25) * 100));

    return {
      active: true,
      finished: this.finished,
      position: this.finishPos,
      totalRacers: 1 + this.ais.length,
      lap: Math.min(this.totalLaps, this.physics.currentLap),
      totalLaps: this.totalLaps,
      speedKmh: Math.round(Math.abs(this.physics.speed) * 125), // 1:50 Micro-Machines scale km/h!
      boostPct,
      raceTime: this.raceTime,
      bannerText,
      activeDevice: ctrl.activeDevice,
    };
  }

  public getMinimapRacers(): { x: number; z: number; yaw: number; color: string; isPlayer: boolean }[] {
    if (!this.physics) return [];
    const list = this.ais.map((ai) => ({
      x: ai.x,
      z: ai.z,
      yaw: ai.yaw,
      color: ai.cfg.cssColor,
      isPlayer: false,
    }));
    list.push({
      x: this.physics.x,
      z: this.physics.z,
      yaw: this.physics.yaw,
      color: '#ff3b4f',
      isPlayer: true,
    });
    return list;
  }

  public getPlayerPosition(): THREE.Vector3 | null {
    if (!this.physics) return null;
    return new THREE.Vector3(this.physics.x, this.physics.y, this.physics.z);
  }
}
