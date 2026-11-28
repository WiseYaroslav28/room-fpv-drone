import type { MobileDroneState } from './mobileControls';

export interface DroneControlState {
  forward: number; // -1..+1 (W/S or Right Stick Y)
  strafe: number; // -1..+1 (A/D or Right Stick X)
  vertical: number; // -1..+1 (Space/Shift or Left Stick Y)
  yaw: number; // -1..+1 (Left/Right arrows, Q/E, Mouse drag, or Left Stick X)
  camTiltDelta: number; // mouse vertical drag / Up-Down tilt adjustment
  precision: boolean; // Slow cinewhoop hover
  turbo: boolean; // Fast sport flight
  resetPressed: boolean;
  cameraPressed: boolean;
  vrModePressed: boolean;
  activeDevice: string;
}

export interface DroneGamepadConfig {
  deadzone: number;
  sensitivity: number;
  invertPitch: boolean;
  invertThrottle: boolean;
  fpvMode2: boolean; // True: Left=Throttle/Yaw, Right=Pitch/Roll
}

const STORAGE_KEY = 'room_drone_cfg_v1';

export const DEFAULT_DRONE_CFG: DroneGamepadConfig = {
  deadzone: 0.08,
  sensitivity: 1.0,
  invertPitch: false,
  invertThrottle: false,
  fpvMode2: true,
};

export class DroneInputManager {
  private keys = new Set<string>();
  private queuedReset = false;
  private queuedCamera = false;
  private queuedVrMode = false;
  private prevCamBtn = false;
  private prevResetBtn = false;
  private prevVrBtn = false;

  // Smooth mouse & single-finger touch drag look/yaw (uses clientX/Y deltas so mobile browsers work cleanly!)
  private dragging = false;
  private dragPointerId: number | null = null;
  private lastDragX = 0;
  private lastDragY = 0;
  private mouseDx = 0;
  private mouseDy = 0;

  public config: DroneGamepadConfig;
  public connectedGamepadName = '';
  public rawAxes: number[] = [];

  constructor(canvas: HTMLCanvasElement) {
    this.config = this.loadConfig();

    window.addEventListener('keydown', this.onKeyDown);
    window.addEventListener('keyup', this.onKeyUp);
    window.addEventListener('blur', () => {
      this.keys.clear();
      this.dragging = false;
      this.dragPointerId = null;
    });

    canvas.addEventListener('pointerdown', (e) => {
      if (e.button === 0 && this.dragPointerId === null) {
        this.dragging = true;
        this.dragPointerId = e.pointerId;
        this.lastDragX = e.clientX;
        this.lastDragY = e.clientY;
        canvas.setPointerCapture(e.pointerId);
      }
    });
    canvas.addEventListener('pointermove', (e) => {
      if (!this.dragging || e.pointerId !== this.dragPointerId) return;
      const dx = e.clientX - this.lastDragX;
      const dy = e.clientY - this.lastDragY;
      this.lastDragX = e.clientX;
      this.lastDragY = e.clientY;
      this.mouseDx += dx;
      this.mouseDy += dy;
    });
    const endDrag = (e: PointerEvent) => {
      if (e.pointerId !== this.dragPointerId) return;
      this.dragging = false;
      this.dragPointerId = null;
    };
    canvas.addEventListener('pointerup', endDrag);
    canvas.addEventListener('pointercancel', endDrag);
  }

  private loadConfig(): DroneGamepadConfig {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) return { ...DEFAULT_DRONE_CFG, ...JSON.parse(raw) };
    } catch {
      // ignore
    }
    return { ...DEFAULT_DRONE_CFG };
  }

  public saveConfig(): void {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(this.config));
    } catch {
      // ignore
    }
  }

  public resetConfig(): void {
    this.config = { ...DEFAULT_DRONE_CFG };
    this.saveConfig();
  }

  public triggerReset(): void {
    this.queuedReset = true;
  }

  public triggerCamera(): void {
    this.queuedCamera = true;
  }

  public triggerVrMode(): void {
    this.queuedVrMode = true;
  }

  private onKeyDown = (e: KeyboardEvent): void => {
    const tag = (e.target as HTMLElement | null)?.tagName;
    if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;

    if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Space'].includes(e.code)) {
      e.preventDefault();
    }
    if (!this.keys.has(e.code)) {
      if (e.code === 'KeyC') this.queuedCamera = true;
      if (e.code === 'KeyR') this.queuedReset = true;
      if (e.code === 'KeyV') this.queuedVrMode = true;
    }
    this.keys.add(e.code);
  };

  private onKeyUp = (e: KeyboardEvent): void => {
    this.keys.delete(e.code);
  };

  private dz(val: number): number {
    const d = this.config.deadzone;
    if (Math.abs(val) < d) return 0;
    return (Math.sign(val) * (Math.abs(val) - d)) / Math.max(1 - d, 0.01);
  }

  public poll(xrSession: XRSession | null, mobile?: MobileDroneState): DroneControlState {
    // 1. Keyboard controls (super intuitive!)
    let forward = 0;
    if (this.keys.has('KeyW') || this.keys.has('ArrowUp')) forward += 1;
    if (this.keys.has('KeyS') || this.keys.has('ArrowDown')) forward -= 1;

    let strafe = 0;
    if (this.keys.has('KeyD')) strafe += 1;
    if (this.keys.has('KeyA')) strafe -= 1;

    let vertical = 0;
    if (this.keys.has('Space') || this.keys.has('KeyE')) vertical += 1;
    if (this.keys.has('ShiftLeft') || this.keys.has('ShiftRight') || this.keys.has('KeyQ') || this.keys.has('ControlLeft')) {
      vertical -= 1;
    }

    let yaw = 0;
    if (this.keys.has('ArrowRight')) yaw += 1;
    if (this.keys.has('ArrowLeft')) yaw -= 1;

    // Mouse drag yaw + camera pitch
    const mdx = this.mouseDx;
    const mdy = this.mouseDy;
    this.mouseDx = 0;
    this.mouseDy = 0;
    if (Math.abs(mdx) > 0.1) {
      yaw += Math.max(-2.5, Math.min(2.5, mdx * 0.08));
    }
    const camTiltDelta = mdy * -0.004;

    let precision = this.keys.has('AltLeft') || this.keys.has('AltRight');
    let turbo = this.keys.has('KeyF');
    let activeDevice = 'Клавиатура + Мышь';

    let resetPressed = this.queuedReset;
    let cameraPressed = this.queuedCamera;
    let vrModePressed = this.queuedVrMode;
    this.queuedReset = false;
    this.queuedCamera = false;
    this.queuedVrMode = false;

    // 2. Gamepad / Real RC FPV Controller (Mode 2: Left=Throttle+Yaw, Right=Pitch+Roll!)
    const pads = navigator.getGamepads ? navigator.getGamepads() : [];
    let pad: Gamepad | null = null;
    for (const p of pads) {
      if (p && p.connected) {
        pad = p;
        break;
      }
    }

    if (pad) {
      this.connectedGamepadName = pad.id;
      this.rawAxes = Array.from(pad.axes);
      const s = this.config.sensitivity;
      const lx = this.dz(pad.axes[0] ?? 0) * s;
      const ly = this.dz(pad.axes[1] ?? 0) * s;
      const rx = this.dz(pad.axes[2] ?? 0) * s;
      const ry = this.dz(pad.axes[3] ?? 0) * s;

      const gpYaw = this.config.fpvMode2 ? lx : rx;
      const gpVert = (this.config.fpvMode2 ? -ly : -ry) * (this.config.invertThrottle ? -1 : 1);
      const gpFwd = (this.config.fpvMode2 ? -ry : -ly) * (this.config.invertPitch ? -1 : 1);
      const gpStrafe = this.config.fpvMode2 ? rx : lx;

      if (Math.abs(gpFwd) > 0.01) forward = Math.max(-1, Math.min(1, gpFwd));
      if (Math.abs(gpStrafe) > 0.01) strafe = Math.max(-1, Math.min(1, gpStrafe));
      if (Math.abs(gpVert) > 0.01) vertical = Math.max(-1, Math.min(1, gpVert));
      if (Math.abs(gpYaw) > 0.01) yaw = Math.max(-1, Math.min(1, gpYaw));

      if ((pad.buttons[7]?.value ?? 0) > 0.3) turbo = true;
      if ((pad.buttons[6]?.value ?? 0) > 0.3) precision = true;

      const camNow = Boolean(pad.buttons[3]?.pressed);
      const resetNow = Boolean(pad.buttons[8]?.pressed || pad.buttons[9]?.pressed);
      if (camNow && !this.prevCamBtn) cameraPressed = true;
      if (resetNow && !this.prevResetBtn) resetPressed = true;
      this.prevCamBtn = camNow;
      this.prevResetBtn = resetNow;

      if (Math.abs(gpFwd) + Math.abs(gpStrafe) + Math.abs(gpVert) + Math.abs(gpYaw) > 0.05) {
        activeDevice = /radio|tx|dji|taranis|jumper|tbs/i.test(pad.id) ? 'FPV Пульт' : 'Геймпад (Mode 2)';
      }
    } else {
      this.connectedGamepadName = '';
      this.rawAxes = [];
    }

    // 3. WebXR VR Hand Controllers
    if (xrSession) {
      let vrNow = false;
      for (const src of xrSession.inputSources) {
        const gp = src.gamepad;
        if (!gp) continue;
        const ax = this.dz(gp.axes[2] ?? gp.axes[0] ?? 0);
        const ay = this.dz(gp.axes[3] ?? gp.axes[1] ?? 0);
        if (src.handedness === 'left') {
          if (Math.abs(ax) > 0.01) yaw = ax;
          if (Math.abs(ay) > 0.01) vertical = -ay;
          if (gp.buttons[4]?.pressed) vrNow = true;
        } else if (src.handedness === 'right') {
          if (Math.abs(ax) > 0.01) strafe = ax;
          if (Math.abs(ay) > 0.01) forward = -ay;
          if ((gp.buttons[0]?.value ?? 0) > 0.4) turbo = true;
          if (gp.buttons[4]?.pressed) vrNow = true;
        }
        if (Math.abs(ax) + Math.abs(ay) > 0.05) activeDevice = 'VR Контроллеры';
      }
      if (vrNow && !this.prevVrBtn) vrModePressed = true;
      this.prevVrBtn = vrNow;
    }

    // 4. Mobile Touch Virtual Sticks + Gyroscope
    if (mobile && mobile.active) {
      if (Math.abs(mobile.forward) > 0.02) forward = Math.max(-1, Math.min(1, forward + mobile.forward));
      if (Math.abs(mobile.strafe) > 0.02) strafe = Math.max(-1, Math.min(1, strafe + mobile.strafe));
      if (Math.abs(mobile.vertical) > 0.02) vertical = Math.max(-1, Math.min(1, vertical + mobile.vertical));
      if (Math.abs(mobile.yaw) > 0.02) yaw = Math.max(-1, Math.min(1, yaw + mobile.yaw));
      if (mobile.turbo) turbo = true;
      activeDevice = mobile.gyroActive ? 'Сенсор + Гироскоп' : 'Сенсорный экран';
    }

    return {
      forward,
      strafe,
      vertical,
      yaw,
      camTiltDelta,
      precision,
      turbo,
      resetPressed,
      cameraPressed,
      vrModePressed,
      activeDevice,
    };
  }
}
