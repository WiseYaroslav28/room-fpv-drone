import * as THREE from 'three';
import { VRButton } from 'three/examples/jsm/webxr/VRButton.js';
import type { VrScaleMode } from './types';
import type { KartPhysics } from './physics';

/**
 * Manages WebXR VR integration with two comfortable camera rigs:
 *  - 'cockpit': Seated 1:1 inside the miniature kart (horizon-stabilized for VR comfort)
 *  - 'diorama': Standing at human eye height in your living room watching/driving your RC kart!
 */
export class VrManager {
  public rig = new THREE.Group();
  public scaleMode: VrScaleMode = 'cockpit';
  public isPresenting = false;
  private smoothedYaw = 0;

  constructor(
    private renderer: THREE.WebGLRenderer,
    camera: THREE.PerspectiveCamera,
    scene: THREE.Scene,
    buttonSlot: HTMLElement,
    onScaleChange?: (mode: VrScaleMode) => void,
  ) {
    this.renderer.xr.enabled = true;
    this.rig.add(camera);
    scene.add(this.rig);

    const vrBtn = VRButton.createButton(this.renderer);
    // Restyle Three.js VRButton so it fits neatly inside our settings dialog
    vrBtn.style.position = 'static';
    vrBtn.style.width = 'auto';
    vrBtn.style.minWidth = '150px';
    vrBtn.style.padding = '10px 18px';
    vrBtn.style.borderRadius = '999px';
    vrBtn.style.background = 'linear-gradient(135deg, #00c4ff, #0066ff)';
    vrBtn.style.border = 'none';
    vrBtn.style.fontWeight = '700';
    vrBtn.style.opacity = '1';
    buttonSlot.appendChild(vrBtn);

    this.renderer.xr.addEventListener('sessionstart', () => {
      this.isPresenting = true;
      onScaleChange?.(this.scaleMode);
    });
    this.renderer.xr.addEventListener('sessionend', () => {
      this.isPresenting = false;
      this.rig.position.set(0, 0, 0);
      this.rig.rotation.set(0, 0, 0);
      onScaleChange?.(this.scaleMode);
    });
  }

  public toggleScaleMode(): VrScaleMode {
    this.scaleMode = this.scaleMode === 'cockpit' ? 'diorama' : 'cockpit';
    return this.scaleMode;
  }

  public update(dt: number, physics: KartPhysics): void {
    if (!this.isPresenting) return;

    if (this.scaleMode === 'cockpit') {
      // Horizon-stabilized cockpit rig (follows kart XYZ + smooth yaw, zero nausea roll/pitch!)
      const diff = Math.atan2(Math.sin(physics.yaw - this.smoothedYaw), Math.cos(physics.yaw - this.smoothedYaw));
      this.smoothedYaw += diff * Math.min(1, dt * 8.0);
      this.rig.position.set(physics.x, physics.y + 0.14 + physics.suspensionY * 0.25, physics.z);
      // WebXR camera looks down -Z by default, while kart faces +Z -> rotate rig by yaw + PI
      this.rig.rotation.set(0, this.smoothedYaw + Math.PI, 0);
    } else {
      // Standing in the real room near the sofa/rug looking across the entire circuit!
      this.rig.position.set(-0.25, 0.0, 1.05);
      this.rig.rotation.set(0, 0, 0);
    }
  }
}
