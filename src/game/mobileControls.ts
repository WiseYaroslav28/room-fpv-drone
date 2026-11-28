export interface MobileDroneState {
  forward: number; // -1..+1
  strafe: number; // -1..+1
  vertical: number; // -1..+1
  yaw: number; // -1..+1
  turbo: boolean;
  active: boolean;
  gyroActive: boolean;
}

export interface MobileRaceState {
  steer: number; // -1..+1
  throttle: number; // 0..1
  brake: number; // 0..1
  drift: boolean;
  active: boolean;
  gyroActive: boolean;
}

interface StickTracker {
  el: HTMLElement;
  knob: HTMLElement;
  pointerId: number | null;
  cx: number;
  cy: number;
  maxR: number;
  x: number; // -1..+1
  y: number; // -1..+1 (+1 = up)
}

type OrientationPermissionApi = typeof DeviceOrientationEvent & {
  requestPermission?: () => Promise<'granted' | 'denied'>;
};

/**
 * Unified Multi-Touch + Gyroscope Controller for smartphones (Samsung S23, Android, iPhone):
 *  - Drone Mode: dual virtual FPV sticks (Mode 2: Left=Alt/Yaw, Right=Fwd/Strafe) + Turbo + Gyro tilt!
 *  - Race Mode: Left/Right steer pads + Gas/Brake/Drift pedals + Gyro steering wheel!
 *  - Gyroscope automatically calibrates zero-angle on activation & adapts to Portrait (0°) and Landscape (90°/270°)!
 */
export class MobileControls {
  public readonly isTouchDevice: boolean;
  public forceVisible = false;
  public gyroEnabled = false;

  private root: HTMLElement;
  private droneLayer: HTMLElement;
  private raceLayer: HTMLElement;
  private gyroBtn: HTMLButtonElement;
  private gyroLabel: HTMLElement;
  private gyroIndicator: HTMLElement;

  private leftStick: StickTracker;
  private rightStick: StickTracker;

  private droneTurbo = false;
  private raceLeft = false;
  private raceRight = false;
  private raceGas = false;
  private raceBrake = false;
  private raceDrift = false;

  // Gyroscope orientation tracking & auto-zero calibration
  private gyroListening = false;
  private gyroHasSignal = false;
  private gyroCalibrated = false;
  private baseRoll = 0;
  private basePitch = 0;
  private smoothRoll = 0; // -1..+1 (left/right tilt)
  private smoothPitch = 0; // -1..+1 (up/down tilt: +1 = nose up, -1 = nose down)

  private onToast?: (msg: string) => void;

  constructor(onToast?: (msg: string) => void) {
    this.onToast = onToast;
    this.isTouchDevice =
      window.matchMedia('(pointer: coarse)').matches ||
      navigator.maxTouchPoints > 0 ||
      'ontouchstart' in window;

    this.root = document.getElementById('mobile-controls')!;
    this.droneLayer = document.getElementById('touch-drone-layer')!;
    this.raceLayer = document.getElementById('touch-race-layer')!;
    this.gyroBtn = document.getElementById('btn-toggle-gyro') as HTMLButtonElement;
    this.gyroLabel = document.getElementById('gyro-btn-label')!;
    this.gyroIndicator = document.getElementById('gyro-tilt-dot')!;

    this.leftStick = this.bindStick(
      document.getElementById('stick-left')!,
      document.getElementById('stick-left-knob')!,
    );
    this.rightStick = this.bindStick(
      document.getElementById('stick-right')!,
      document.getElementById('stick-right-knob')!,
    );

    this.bindHoldButton(document.getElementById('touch-drone-turbo')!, (v) => (this.droneTurbo = v));
    this.bindHoldButton(document.getElementById('touch-race-left')!, (v) => (this.raceLeft = v));
    this.bindHoldButton(document.getElementById('touch-race-right')!, (v) => (this.raceRight = v));
    this.bindHoldButton(document.getElementById('touch-race-gas')!, (v) => (this.raceGas = v));
    this.bindHoldButton(document.getElementById('touch-race-brake')!, (v) => (this.raceBrake = v));
    this.bindHoldButton(document.getElementById('touch-race-drift')!, (v) => (this.raceDrift = v));

    this.gyroBtn.addEventListener('click', () => {
      void this.toggleGyro();
    });

    // Re-zero gyro cleanly whenever the user rotates phone between portrait & landscape
    window.addEventListener('orientationchange', () => {
      if (this.gyroEnabled) {
        this.gyroCalibrated = false;
        this.smoothRoll = 0;
        this.smoothPitch = 0;
      }
    });

    // Expose touch state CSS class for crisp compact mobile HUD
    this.syncBodyClass();
  }

  private syncBodyClass(): void {
    document.body.classList.toggle('is-touch', this.isTouchDevice || this.forceVisible);
  }

  public setForceVisible(enabled: boolean): void {
    this.forceVisible = enabled;
    this.syncBodyClass();
  }

  public setMode(vehicleMode: 'drone' | 'race', active: boolean): void {
    const show = active && (this.isTouchDevice || this.forceVisible);
    this.root.classList.toggle('hidden', !show);
    this.droneLayer.classList.toggle('hidden', vehicleMode !== 'drone');
    this.raceLayer.classList.toggle('hidden', vehicleMode !== 'race');
    if (!show) {
      this.releaseAll();
    }
  }

  private releaseAll(): void {
    this.resetStick(this.leftStick);
    this.resetStick(this.rightStick);
    this.droneTurbo = false;
    this.raceLeft = false;
    this.raceRight = false;
    this.raceGas = false;
    this.raceBrake = false;
    this.raceDrift = false;
  }

  private bindStick(el: HTMLElement, knob: HTMLElement): StickTracker {
    const tracker: StickTracker = {
      el,
      knob,
      pointerId: null,
      cx: 0,
      cy: 0,
      maxR: 46,
      x: 0,
      y: 0,
    };

    const updateFromPointer = (clientX: number, clientY: number) => {
      const dx = clientX - tracker.cx;
      const dy = clientY - tracker.cy;
      const dist = Math.hypot(dx, dy);
      const clamped = Math.min(dist, tracker.maxR);
      const ang = Math.atan2(dy, dx);
      const px = dist > 0.01 ? Math.cos(ang) * clamped : 0;
      const py = dist > 0.01 ? Math.sin(ang) * clamped : 0;
      tracker.x = px / tracker.maxR;
      tracker.y = -py / tracker.maxR; // Up on screen = +1
      tracker.knob.style.transform = `translate(${px.toFixed(1)}px, ${py.toFixed(1)}px)`;
    };

    el.addEventListener('pointerdown', (e) => {
      if (tracker.pointerId !== null) return;
      e.preventDefault();
      e.stopPropagation();
      const rect = el.getBoundingClientRect();
      tracker.pointerId = e.pointerId;
      tracker.cx = rect.left + rect.width * 0.5;
      tracker.cy = rect.top + rect.height * 0.5;
      tracker.maxR = Math.max(30, rect.width * 0.36);
      el.classList.add('active');
      el.setPointerCapture(e.pointerId);
      updateFromPointer(e.clientX, e.clientY);
    });

    el.addEventListener('pointermove', (e) => {
      if (e.pointerId !== tracker.pointerId) return;
      e.preventDefault();
      updateFromPointer(e.clientX, e.clientY);
    });

    const endHandler = (e: PointerEvent) => {
      if (e.pointerId !== tracker.pointerId) return;
      this.resetStick(tracker);
    };
    el.addEventListener('pointerup', endHandler);
    el.addEventListener('pointercancel', endHandler);
    return tracker;
  }

  private resetStick(tracker: StickTracker): void {
    tracker.pointerId = null;
    tracker.x = 0;
    tracker.y = 0;
    tracker.el.classList.remove('active');
    tracker.knob.style.transform = 'translate(0px, 0px)';
  }

  private bindHoldButton(el: HTMLElement, setter: (pressed: boolean) => void): void {
    let activeId: number | null = null;
    el.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      e.stopPropagation();
      activeId = e.pointerId;
      el.classList.add('pressed');
      el.setPointerCapture(e.pointerId);
      setter(true);
    });
    const release = (e: PointerEvent) => {
      if (activeId !== null && e.pointerId !== activeId) return;
      activeId = null;
      el.classList.remove('pressed');
      setter(false);
    };
    el.addEventListener('pointerup', release);
    el.addEventListener('pointercancel', release);
    el.addEventListener('lostpointercapture', release);
  }

  private getScreenAngle(): number {
    if (typeof screen !== 'undefined' && screen.orientation && typeof screen.orientation.angle === 'number') {
      return ((screen.orientation.angle % 360) + 360) % 360;
    }
    const winOrient = (window as unknown as { orientation?: number }).orientation;
    if (typeof winOrient === 'number') {
      return ((winOrient % 360) + 360) % 360;
    }
    return 0;
  }

  private onDeviceOrientation = (e: DeviceOrientationEvent): void => {
    if (!this.gyroEnabled) return;
    if (e.beta === null || e.gamma === null) return;
    this.gyroHasSignal = true;

    const beta = e.beta; // [-180..180]
    const gamma = e.gamma; // [-90..90]
    const angle = this.getScreenAngle();

    // Map device axes cleanly to intuitive user-perspective (W3C DeviceOrientation right-hand rule!):
    //  - rawRoll:  negative = tilt LEFT (steer/turn left), positive = tilt RIGHT (steer/turn right)
    //  - rawPitch: positive = tilt NOSE UP (climb up),     negative = tilt NOSE DOWN (dive down)
    let rawRoll: number;
    let rawPitch: number;
    if (angle === 90) {
      // Landscape CCW (standard Android gaming hold: portrait top edge is on left)
      rawRoll = beta;
      rawPitch = gamma;
    } else if (angle === 270) {
      // Landscape CW
      rawRoll = -beta;
      rawPitch = -gamma;
    } else {
      // Portrait (0° or 180°)
      rawRoll = angle === 180 ? -gamma : gamma;
      rawPitch = angle === 180 ? beta : -beta;
    }

    if (!this.gyroCalibrated) {
      this.baseRoll = rawRoll;
      this.basePitch = rawPitch;
      this.gyroCalibrated = true;
    }

    // Wrap-safe delta from comfortable zero hold position
    let dRoll = rawRoll - this.baseRoll;
    if (dRoll > 180) dRoll -= 360;
    if (dRoll < -180) dRoll += 360;

    let dPitch = rawPitch - this.basePitch;
    if (dPitch > 180) dPitch -= 360;
    if (dPitch < -180) dPitch += 360;

    // Gentle deadzone (3.2°) + comfortable full deflection at 22° tilt
    const shape = (deg: number, dead: number, full: number): number => {
      if (Math.abs(deg) < dead) return 0;
      const v = (Math.sign(deg) * (Math.abs(deg) - dead)) / (full - dead);
      return Math.max(-1, Math.min(1, v));
    };

    const targetRoll = shape(dRoll, 3.2, 23);
    const targetPitch = shape(dPitch, 3.5, 22);

    this.smoothRoll += (targetRoll - this.smoothRoll) * 0.28;
    this.smoothPitch += (targetPitch - this.smoothPitch) * 0.26;

    // Live visual bubble inside the Gyro button showing exact tilt!
    this.gyroIndicator.style.transform = `translate(${(this.smoothRoll * 8).toFixed(1)}px, ${(-this.smoothPitch * 5).toFixed(1)}px)`;
  };

  public async toggleGyro(): Promise<void> {
    if (this.gyroEnabled) {
      this.gyroEnabled = false;
      this.gyroCalibrated = false;
      this.smoothRoll = 0;
      this.smoothPitch = 0;
      this.gyroBtn.classList.remove('active');
      this.gyroLabel.textContent = 'Гиро';
      this.gyroIndicator.style.transform = 'translate(0px, 0px)';
      this.onToast?.('🧭 Гироскоп выключен');
      return;
    }

    if (typeof DeviceOrientationEvent === 'undefined') {
      this.onToast?.('⚠️ Гироскоп недоступен на этом устройстве');
      return;
    }

    const permApi = DeviceOrientationEvent as OrientationPermissionApi;
    if (typeof permApi.requestPermission === 'function') {
      try {
        const res = await permApi.requestPermission();
        if (res !== 'granted') {
          this.onToast?.('⚠️ Разреши доступ к гироскопу в настройках браузера');
          return;
        }
      } catch {
        this.onToast?.('⚠️ Не удалось запросить доступ к гироскопу');
        return;
      }
    }

    if (!this.gyroListening) {
      window.addEventListener('deviceorientation', this.onDeviceOrientation, true);
      this.gyroListening = true;
    }

    this.gyroEnabled = true;
    this.gyroCalibrated = false;
    this.gyroHasSignal = false;
    this.smoothRoll = 0;
    this.smoothPitch = 0;
    this.gyroBtn.classList.add('active');
    this.gyroLabel.textContent = 'Гиро ВКЛ';
    this.onToast?.('🧭 Гироскоп откалиброван! Наклоняй телефон');

    // Warn cleanly if opened on desktop without sensors
    window.setTimeout(() => {
      if (this.gyroEnabled && !this.gyroHasSignal) {
        this.onToast?.('ℹ️ Датчик наклона работает на телефоне (на ПК нет гироскопа)');
      }
    }, 900);
  }

  public getDroneState(): MobileDroneState {
    const lActive = Math.abs(this.leftStick.x) > 0.04 || Math.abs(this.leftStick.y) > 0.04;
    const rActive = Math.abs(this.rightStick.x) > 0.04 || Math.abs(this.rightStick.y) > 0.04;

    // Mode 2 virtual sticks: Left = Alt (Y) + Yaw (X), Right = Forward (Y) + Strafe (X)
    let vertical = this.leftStick.y;
    let yaw = this.leftStick.x;
    const forward = this.rightStick.y;
    const strafe = this.rightStick.x;

    // Gyroscope overlay for Drone:
    //  - Tilt Left/Right -> smooth steering/yaw (+ subtle bank)
    //  - Tilt Nose Up/Down -> smooth climb/dive (vertical) so you hold Forward on stick & tilt phone like a yoke!
    if (this.gyroEnabled && this.gyroHasSignal) {
      if (Math.abs(this.smoothRoll) > 0.03) {
        yaw = Math.max(-1, Math.min(1, yaw + this.smoothRoll * 1.15));
      }
      if (Math.abs(this.smoothPitch) > 0.03) {
        vertical = Math.max(-1, Math.min(1, vertical + this.smoothPitch * 1.0));
      }
    }

    const gyroMoving = this.gyroEnabled && this.gyroHasSignal && (Math.abs(this.smoothRoll) > 0.05 || Math.abs(this.smoothPitch) > 0.05);

    return {
      forward,
      strafe,
      vertical,
      yaw,
      turbo: this.droneTurbo,
      active: lActive || rActive || this.droneTurbo || gyroMoving,
      gyroActive: this.gyroEnabled && this.gyroHasSignal,
    };
  }

  public getRaceState(): MobileRaceState {
    let steer = 0;
    if (this.raceLeft) steer -= 1;
    if (this.raceRight) steer += 1;

    // Gyroscope steering wheel in Race Mode: tilt phone Left/Right smoothly steers the mini-kart!
    if (this.gyroEnabled && this.gyroHasSignal && steer === 0 && Math.abs(this.smoothRoll) > 0.03) {
      steer = Math.max(-1, Math.min(1, this.smoothRoll * 1.25));
    }

    const throttle = this.raceGas ? 1 : 0;
    const brake = this.raceBrake ? 1 : 0;
    const drift = this.raceDrift;
    const gyroSteer = this.gyroEnabled && this.gyroHasSignal && Math.abs(this.smoothRoll) > 0.05;

    return {
      steer,
      throttle,
      brake,
      drift,
      active: this.raceLeft || this.raceRight || this.raceGas || this.raceBrake || this.raceDrift || gyroSteer,
      gyroActive: this.gyroEnabled && this.gyroHasSignal,
    };
  }
}
