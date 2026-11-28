export interface SplinePoint {
  x: number;
  y: number;
  z: number;
  tx: number;
  ty: number;
  tz: number;
  rx: number;
  rz: number;
}

export interface TrackBranch {
  id: string;
  name: string;
  startSplineIndex: number;
  endSplineIndex: number;
  halfWidth: number;
  points: SplinePoint[];
}

export interface Checkpoint {
  index: number;
  splineIndex: number;
  x: number;
  y: number;
  z: number;
  tx: number;
  tz: number;
}

export interface BoostPad {
  x: number;
  y: number;
  z: number;
  tx: number;
  tz: number;
  radius: number;
}

export interface ColliderAABB {
  name: string;
  xMin: number;
  xMax: number;
  yMin: number;
  yMax: number;
  zMin: number;
  zMax: number;
}

export interface TrackData {
  totalLength: number;
  halfWidth: number;
  kartScale: number;
  startIndex: number;
  startPos: { x: number; y: number; z: number; yaw: number };
  spline: SplinePoint[];
  branches: TrackBranch[];
  checkpoints: Checkpoint[];
  boostPads: BoostPad[];
  room: { width: number; depth: number; height: number };
  colliders: ColliderAABB[];
}

export interface RoomColliderBox {
  id: string;
  min: [number, number, number];
  max: [number, number, number];
}

export interface RoomColliders {
  room: {
    xMin: number;
    xMax: number;
    yMin: number;
    yMax: number;
    zMin: number;
    zMax: number;
  };
  boxes: RoomColliderBox[];
}

export interface SplatTransform {
  scale: number;
  position: [number, number, number];
  quaternion: [number, number, number, number]; // [x, y, z, w]
  roomBox?: {
    xMin: number;
    xMax: number;
    yMin: number;
    yMax: number;
    zMin: number;
    zMax: number;
  };
}

export type CameraMode = 'chase' | 'cockpit' | 'drone';
export type VrScaleMode = 'cockpit' | 'diorama';
export type PedalMode = 'triggers' | 'separate' | 'combined';

export interface GamepadConfig {
  steerAxis: number;
  pedalMode: PedalMode;
  throttleAxis: number;
  brakeAxis: number;
  invertThrottle: boolean;
  invertBrake: boolean;
  deadzone: number;
  sensitivity: number;
}

export interface ControlState {
  steer: number;
  throttle: number;
  brake: number;
  drift: boolean;
  resetPressed: boolean;
  cameraPressed: boolean;
  vrScalePressed: boolean;
  activeDevice: string;
}

export interface GhostSample {
  t: number;
  x: number;
  y: number;
  z: number;
  yaw: number;
  pitch: number;
  roll: number;
}

export interface RacerDot {
  x: number;
  z: number;
  yaw: number;
  color: string;
  isPlayer: boolean;
}
