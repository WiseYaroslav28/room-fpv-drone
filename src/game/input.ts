import type { MobileRaceState } from './mobileControls';
import type { ControlState, GamepadConfig } from './types';

const STORAGE_KEY = 'room_gp_gamepad_cfg_v1';

export const DEFAULT_GAMEPAD_CONFIG: GamepadConfig = {
  steerAxis: 0,
  pedalMode: 'triggers',
  throttleAxis: 2,
  brakeAxis: 3,
  invertThrottle: true,
  invertBrake: true,
  deadzone: 0.06,
  sensitivity: 1.0,
};

export class InputManager {
  private keys = new Set<string>();
  private prevCamBtn = false;
  private prevResetBtn = false;
  private prevVrBtn = false;
  private queuedReset = false;
  private queuedCam = false;
  private queuedVrScale = false;
  public config: GamepadConfig;
  public connectedGamepadName = '';
  public rawAxes: number[] = [];

  constructor() {
    this.config = this.loadConfig();
    window.addEventListener('keydown', this.onKeyDown);
    window.addEventListener('keyup', this.onKeyUp);
    window.addEventListener('blur', () => this.keys.clear());
  }

  private loadConfig(): GamepadConfig {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        return { ...DEFAULT_GAMEPAD_CONFIG, ...JSON.parse(raw) };
      }
    } catch {
      // ignore storage errors
    }
    return { ...DEFAULT_GAMEPAD_CONFIG };
  }

  public saveConfig(): void {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(this.config));
    } catch {
      // ignore
    }
  }

  public resetConfig(): void {
    this.config = { ...DEFAULT_GAMEPAD_CONFIG };
    this.saveConfig();
  }

  public triggerReset(): void {
    this.queuedReset = true;
  }

  public triggerCamera(): void {
    this.queuedCam = true;
  }

  public triggerVrScale(): void {
    this.queuedVrScale = true;
  }

  private onKeyDown = (e: KeyboardEvent): void => {
    // Ignore typing inside form elements or open modal dialog
    const tag = (e.target as HTMLElement | null)?.tagName;
    if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;

    if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Space'].includes(e.code)) {
      e.preventDefault();
    }
    if (!this.keys.has(e.code)) {
      if (e.code === 'KeyC') this.queuedCam = true;
      if (e.code === 'KeyR') this.queuedReset = true;
      if (e.code === 'KeyV') this.queuedVrScale = true;
    }
    this.keys.add(e.code);
  };

  private onKeyUp = (e: KeyboardEvent): void => {
    this.keys.delete(e.code);
  };

  private applyDeadzone(val: number, dz: number): number {
    if (Math.abs(val) < dz) return 0;
    const sign = Math.sign(val);
    return (sign * (Math.abs(val) - dz)) / Math.max(1 - dz, 0.01);
  }

  private axisToPedal(raw: number, invert: boolean): number {
    // Convert [-1..1] pedal axis to [0..1]
    const norm = invert ? (1 - raw) * 0.5 : (raw + 1) * 0.5;
    return Math.max(0, Math.min(1, norm));
  }

  public poll(xrSession: XRSession | null, mobile?: MobileRaceState): ControlState {
    // 1. Keyboard baseline
    let kbSteer = 0;
    if (this.keys.has('KeyA') || this.keys.has('ArrowLeft')) kbSteer -= 1;
    if (this.keys.has('KeyD') || this.keys.has('ArrowRight')) kbSteer += 1;

    const kbThrottle = this.keys.has('KeyW') || this.keys.has('ArrowUp') ? 1 : 0;
    const kbBrake = this.keys.has('KeyS') || this.keys.has('ArrowDown') ? 1 : 0;
    const kbDrift = this.keys.has('Space') || this.keys.has('ShiftLeft') || this.keys.has('ShiftRight');

    let steer = kbSteer;
    let throttle = kbThrottle;
    let brake = kbBrake;
    let drift = kbDrift;
    let activeDevice = 'Клавиатура';

    let resetPressed = this.queuedReset;
    let cameraPressed = this.queuedCam;
    let vrScalePressed = this.queuedVrScale;
    this.queuedReset = false;
    this.queuedCam = false;
    this.queuedVrScale = false;

    // 2. Standard Gamepad / USB Steering Wheel / Joystick via Gamepad API
    const pads = navigator.getGamepads ? navigator.getGamepads() : [];
    let activePad: Gamepad | null = null;
    for (const p of pads) {
      if (p && p.connected) {
        activePad = p;
        break;
      }
    }

    if (activePad) {
      this.connectedGamepadName = activePad.id;
      this.rawAxes = Array.from(activePad.axes);

      const rawSteer = activePad.axes[this.config.steerAxis] ?? 0;
      const gpSteer = Math.max(
        -1,
        Math.min(1, this.applyDeadzone(rawSteer, this.config.deadzone) * this.config.sensitivity),
      );

      let gpThrottle = 0;
      let gpBrake = 0;

      if (this.config.pedalMode === 'triggers') {
        gpThrottle = activePad.buttons[7]?.value ?? 0;
        gpBrake = activePad.buttons[6]?.value ?? 0;
        // Also support right-stick / button A fallback
        if (gpThrottle < 0.05 && activePad.buttons[0]?.pressed) gpThrottle = 1;
        if (gpBrake < 0.05 && activePad.buttons[1]?.pressed) gpBrake = 1;
      } else if (this.config.pedalMode === 'separate') {
        const tRaw = activePad.axes[this.config.throttleAxis] ?? 1;
        const bRaw = activePad.axes[this.config.brakeAxis] ?? 1;
        gpThrottle = this.axisToPedal(tRaw, this.config.invertThrottle);
        gpBrake = this.axisToPedal(bRaw, this.config.invertBrake);
      } else {
        // Combined pedal axis: -1..0 throttle, 0..+1 brake (or inverted)
        const cRaw = activePad.axes[this.config.throttleAxis] ?? 0;
        const cVal = this.config.invertThrottle ? -cRaw : cRaw;
        gpThrottle = Math.max(0, Math.min(1, cVal));
        gpBrake = Math.max(0, Math.min(1, -cVal));
      }

      const gpDrift =
        Boolean(activePad.buttons[0]?.pressed) ||
        Boolean(activePad.buttons[2]?.pressed) ||
        Boolean(activePad.buttons[4]?.pressed) ||
        Boolean(activePad.buttons[5]?.pressed);

      const camNow = Boolean(activePad.buttons[3]?.pressed); // Y / Triangle
      const resetNow = Boolean(activePad.buttons[8]?.pressed || activePad.buttons[9]?.pressed); // Back/Start
      if (camNow && !this.prevCamBtn) cameraPressed = true;
      if (resetNow && !this.prevResetBtn) resetPressed = true;
      this.prevCamBtn = camNow;
      this.prevResetBtn = resetNow;

      const gpUsed =
        Math.abs(gpSteer) > 0.01 || gpThrottle > 0.04 || gpBrake > 0.04 || gpDrift;

      if (gpUsed || (kbSteer === 0 && kbThrottle === 0 && kbBrake === 0)) {
        if (Math.abs(gpSteer) > Math.abs(steer)) steer = gpSteer;
        throttle = Math.max(throttle, gpThrottle);
        brake = Math.max(brake, gpBrake);
        drift = drift || gpDrift;
        if (gpUsed) {
          const isWheel = /wheel|g29|g920|g923|thrustmaster|fanatec|moza|driving/i.test(activePad.id);
          activeDevice = isWheel ? 'Руль (Gamepad)' : 'Геймпад';
        }
      }
    } else {
      this.connectedGamepadName = '';
      this.rawAxes = [];
    }

    // 3. WebXR VR Hand Controllers (when inside VR session)
    if (xrSession) {
      let vrVrScaleNow = false;
      for (const source of xrSession.inputSources) {
        const gp = source.gamepad;
        if (!gp) continue;
        if (source.handedness === 'left') {
          const sx = gp.axes[2] ?? gp.axes[0] ?? 0;
          const dzSteer = this.applyDeadzone(sx, 0.12);
          if (Math.abs(dzSteer) > 0.01) {
            steer = dzSteer;
            activeDevice = 'VR Контроллеры';
          }
          const lt = gp.buttons[0]?.value ?? 0;
          if (lt > 0.05) brake = Math.max(brake, lt);
          if (gp.buttons[4]?.pressed) vrVrScaleNow = true; // X button
        } else if (source.handedness === 'right') {
          const rt = gp.buttons[0]?.value ?? 0;
          const grip = gp.buttons[1]?.value ?? 0;
          if (rt > 0.05) {
            throttle = Math.max(throttle, rt);
            activeDevice = 'VR Контроллеры';
          }
          if (grip > 0.4) drift = true;
          if (gp.buttons[4]?.pressed) vrVrScaleNow = true; // A button
        }
      }
      if (vrVrScaleNow && !this.prevVrBtn) vrScalePressed = true;
      this.prevVrBtn = vrVrScaleNow;
    }

    // 4. Mobile Touch Steering/Pedals + Gyroscope Steering Wheel
    if (mobile && mobile.active) {
      if (Math.abs(mobile.steer) > Math.abs(steer)) steer = mobile.steer;
      throttle = Math.max(throttle, mobile.throttle);
      brake = Math.max(brake, mobile.brake);
      drift = drift || mobile.drift;
      activeDevice = mobile.gyroActive ? 'Сенсор + Гироскоп' : 'Сенсорный экран';
    }

    return {
      steer,
      throttle,
      brake,
      drift,
      resetPressed,
      cameraPressed,
      vrScalePressed,
      activeDevice,
    };
  }

  public rumble(durationMs: number, weak: number, strong: number): void {
    const pads = navigator.getGamepads ? navigator.getGamepads() : [];
    for (const p of pads) {
      if (!p || !p.connected) continue;
      const act = p.vibrationActuator as
        | { playEffect?: (type: string, params: Record<string, number>) => Promise<string> }
        | undefined;
      if (act?.playEffect) {
        act
          .playEffect('dual-rumble', {
            startDelay: 0,
            duration: durationMs,
            weakMagnitude: Math.min(1, weak),
            strongMagnitude: Math.min(1, strong),
          })
          .catch(() => {});
        break;
      }
    }
  }
}
