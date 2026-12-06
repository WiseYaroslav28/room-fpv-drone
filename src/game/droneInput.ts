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
  private prevXrResetBtn = false;

  // Smooth mouse drag with Pointer Lock (keeps OS cursor frozen in place & never escapes onto a 2nd monitor!)
  // plus single-finger touch drag fallback using clientX/Y deltas for mobile browsers.
  private canvas: HTMLCanvasElement;
  private allowPointerLock: () => boolean;
  private isInteractiveTarget: (clientX: number, clientY: number) => boolean;
  private mouseDragging = false;
  private mouseDragButton = -1;
  private pointerLockRequested = false;
  private wasLockedThisDrag = false;
  private skipLockedTransitionMove = false;
  private dragTotalTravel = 0;
  private lastGestureWasDrag = false;

  private touchDragging = false;
  private dragPointerId: number | null = null;
  private lastDragX = 0;
  private lastDragY = 0;
  private mouseDx = 0;
  private mouseDy = 0;

  public config: DroneGamepadConfig;
  public connectedGamepadName = '';
  public rawAxes: number[] = [];

  constructor(
    canvas: HTMLCanvasElement,
    allowPointerLock: () => boolean = () => true,
    isInteractiveTarget: (clientX: number, clientY: number) => boolean = () => false,
  ) {
    this.canvas = canvas;
    this.allowPointerLock = allowPointerLock;
    this.isInteractiveTarget = isInteractiveTarget;
    this.config = this.loadConfig();

    window.addEventListener('keydown', this.onKeyDown);
    window.addEventListener('keyup', this.onKeyUp);
    window.addEventListener('blur', () => {
      this.keys.clear();
      this.endMouseDrag();
      this.touchDragging = false;
      this.dragPointerId = null;
    });

    document.addEventListener('pointerlockchange', () => {
      const locked = document.pointerLockElement === this.canvas;
      if (locked) {
        if (!this.mouseDragging) {
          // Button was already released before async pointer lock resolved -> unlock immediately
          this.releasePointerLock();
          return;
        }
        this.wasLockedThisDrag = true;
        this.skipLockedTransitionMove = true;
      } else {
        this.pointerLockRequested = false;
        this.skipLockedTransitionMove = false;
      }
    });

    // Prevent context menu & native HTML drag/selection so mouse Pointer Lock never conflicts with browser drag
    canvas.addEventListener('contextmenu', (e) => e.preventDefault());
    canvas.addEventListener('dragstart', (e) => e.preventDefault());

    // Desktop Mouse Hold-to-Drag with Pointer Lock (mousedown + document mousemove/mouseup):
    // Avoids Chromium's pointermove buttons===0 desync bug during Pointer Lock transitions!
    canvas.addEventListener('mousedown', (e) => {
      if (e.button !== 0 && e.button !== 2) return;
      e.preventDefault();
      this.mouseDragging = true;
      this.mouseDragButton = e.button;
      this.lastDragX = e.clientX;
      this.lastDragY = e.clientY;
      this.dragTotalTravel = 0;
      this.pointerLockRequested = false;
      this.wasLockedThisDrag = false;
      this.lastGestureWasDrag = false;
      // Lock immediately on mousedown (0px OS cursor drift, guaranteed user gesture in Chrome/Edge/Firefox/Safari!)
      // EXCEPT when pressing LMB directly over a clickable 3D device (TV/Aquarium/Light Switch),
      // where we defer lock until >= 3px drag so short clicks toggle devices with zero cursor flicker!
      if (e.button === 2 || !this.isInteractiveTarget(e.clientX, e.clientY)) {
        this.tryRequestPointerLock();
      }
    });

    document.addEventListener('mousemove', (e) => {
      if (!this.mouseDragging) return;
      if (document.pointerLockElement === this.canvas) {
        const dx = e.movementX;
        const dy = e.movementY;
        if (dx === 0 && dy === 0) return;
        if (this.skipLockedTransitionMove) {
          this.skipLockedTransitionMove = false;
          if (Math.abs(dx) > 100 || Math.abs(dy) > 100) return;
        }
        if (Math.abs(dx) < 300 && Math.abs(dy) < 300) {
          this.mouseDx += dx;
          this.mouseDy += dy;
          this.dragTotalTravel += Math.hypot(dx, dy);
        }
      } else {
        const dx = e.clientX - this.lastDragX;
        const dy = e.clientY - this.lastDragY;
        this.lastDragX = e.clientX;
        this.lastDragY = e.clientY;
        this.mouseDx += dx;
        this.mouseDy += dy;
        this.dragTotalTravel += Math.hypot(dx, dy);
        if (this.dragTotalTravel >= 3 && !this.pointerLockRequested) {
          this.tryRequestPointerLock();
        }
      }
    });

    const onMouseRelease = (e: MouseEvent) => {
      if (!this.mouseDragging) return;
      if (e.button === this.mouseDragButton || e.buttons === 0) {
        this.endMouseDrag();
      }
    };
    document.addEventListener('mouseup', onMouseRelease);
    window.addEventListener('mouseup', onMouseRelease);

    // Touch / Pen single-finger drag (strictly separate from desktop mouse)
    canvas.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse') return;
      if (e.button === 0 && this.dragPointerId === null) {
        this.touchDragging = true;
        this.dragPointerId = e.pointerId;
        this.lastDragX = e.clientX;
        this.lastDragY = e.clientY;
        canvas.setPointerCapture(e.pointerId);
      }
    });

    canvas.addEventListener('pointermove', (e) => {
      if (e.pointerType === 'mouse') return;
      if (!this.touchDragging || e.pointerId !== this.dragPointerId) return;
      const dx = e.clientX - this.lastDragX;
      const dy = e.clientY - this.lastDragY;
      this.lastDragX = e.clientX;
      this.lastDragY = e.clientY;
      this.mouseDx += dx;
      this.mouseDy += dy;
    });

    const endTouchDrag = (e: PointerEvent) => {
      if (e.pointerType === 'mouse') return;
      if (e.pointerId !== this.dragPointerId) return;
      this.touchDragging = false;
      this.dragPointerId = null;
    };
    canvas.addEventListener('pointerup', endTouchDrag);
    canvas.addEventListener('pointercancel', endTouchDrag);
  }

  private tryRequestPointerLock(): void {
    if (this.pointerLockRequested || !this.allowPointerLock()) return;
    if (document.pointerLockElement === this.canvas) {
      this.wasLockedThisDrag = true;
      return;
    }
    if (typeof this.canvas.requestPointerLock !== 'function') return;
    // Only attempt once per drag gesture (no per-frame spam if browser rejects e.g. after Esc)
    this.pointerLockRequested = true;
    try {
      const res = this.canvas.requestPointerLock() as unknown as Promise<void> | void;
      if (res && typeof res.catch === 'function') {
        res.catch(() => {
          // Non-locked mousemove delta fallback continues steering seamlessly
        });
      }
    } catch {
      // Non-locked mousemove delta fallback continues steering seamlessly
    }
  }

  public releasePointerLock(): void {
    if (document.pointerLockElement === this.canvas && typeof document.exitPointerLock === 'function') {
      try {
        document.exitPointerLock();
      } catch {
        // ignore
      }
    }
  }

  private endMouseDrag(): void {
    if (!this.mouseDragging) return;
    this.lastGestureWasDrag = this.wasLockedThisDrag || this.dragTotalTravel >= 6;
    this.mouseDragging = false;
    this.mouseDragButton = -1;
    this.pointerLockRequested = false;
    this.wasLockedThisDrag = false;
    this.skipLockedTransitionMove = false;
    this.releasePointerLock();
  }

  /** True if the current/just-finished mouse gesture was a steering drag (not a short 3D object click). */
  public wasMouseDrag(): boolean {
    return this.wasLockedThisDrag || this.dragTotalTravel >= 6 || this.lastGestureWasDrag;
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
      let xrResetNow = false;
      for (const src of xrSession.inputSources) {
        const gp = src.gamepad;
        if (!gp) continue;
        const ax = this.dz(gp.axes[2] ?? gp.axes[0] ?? 0);
        const ay = this.dz(gp.axes[3] ?? gp.axes[1] ?? 0);
        if (src.handedness === 'left') {
          if (Math.abs(ax) > 0.01) yaw = ax;
          if (Math.abs(ay) > 0.01) vertical = -ay;
          if (gp.buttons[4]?.pressed) vrNow = true;
          if (gp.buttons[5]?.pressed) xrResetNow = true;
        } else if (src.handedness === 'right') {
          if (Math.abs(ax) > 0.01) strafe = ax;
          if (Math.abs(ay) > 0.01) forward = -ay;
          if ((gp.buttons[0]?.value ?? 0) > 0.4) turbo = true;
          if (gp.buttons[4]?.pressed) vrNow = true;
          if (gp.buttons[5]?.pressed) xrResetNow = true;
        }
        if (Math.abs(ax) + Math.abs(ay) > 0.05) activeDevice = 'VR Контроллеры';
      }
      if (vrNow && !this.prevVrBtn) vrModePressed = true;
      if (xrResetNow && !this.prevXrResetBtn) resetPressed = true;
      this.prevVrBtn = vrNow;
      this.prevXrResetBtn = xrResetNow;
    } else {
      this.prevVrBtn = false;
      this.prevXrResetBtn = false;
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
