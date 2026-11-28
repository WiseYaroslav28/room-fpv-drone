import * as THREE from 'three';

interface Particle {
  active: boolean;
  x: number;
  y: number;
  z: number;
  vx: number;
  vy: number;
  vz: number;
  life: number;
  maxLife: number;
  size: number;
  color: THREE.Color;
}

/**
 * Lightweight InstancedMesh particle pool for drift sparks, tire smoke, boost flames, and landing dust.
 */
export class ParticleSystem {
  private mesh: THREE.InstancedMesh;
  private particles: Particle[] = [];
  private dummy = new THREE.Object3D();
  private cursor = 0;
  private readonly MAX = 180;

  constructor(scene: THREE.Object3D) {
    const geo = new THREE.BoxGeometry(0.018, 0.018, 0.018);
    const mat = new THREE.MeshBasicMaterial({ color: 0xffffff });
    this.mesh = new THREE.InstancedMesh(geo, mat, this.MAX);
    this.mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    this.mesh.frustumCulled = false;

    const zeroMat = new THREE.Matrix4().makeScale(0, 0, 0);
    for (let i = 0; i < this.MAX; i++) {
      this.particles.push({
        active: false,
        x: 0,
        y: -10,
        z: 0,
        vx: 0,
        vy: 0,
        vz: 0,
        life: 0,
        maxLife: 0.3,
        size: 1,
        color: new THREE.Color(1, 1, 1),
      });
      this.mesh.setMatrixAt(i, zeroMat);
      this.mesh.setColorAt(i, new THREE.Color(1, 1, 1));
    }
    scene.add(this.mesh);
  }

  public emit(
    x: number,
    y: number,
    z: number,
    vx: number,
    vy: number,
    vz: number,
    colorHex: number,
    size = 1.0,
    maxLife = 0.28,
  ): void {
    const p = this.particles[this.cursor];
    this.cursor = (this.cursor + 1) % this.MAX;
    p.active = true;
    p.x = x;
    p.y = y;
    p.z = z;
    p.vx = vx;
    p.vy = vy;
    p.vz = vz;
    p.life = maxLife;
    p.maxLife = maxLife;
    p.size = size;
    p.color.setHex(colorHex);
    this.mesh.setColorAt(this.cursor === 0 ? this.MAX - 1 : this.cursor - 1, p.color);
    if (this.mesh.instanceColor) this.mesh.instanceColor.needsUpdate = true;
  }

  public update(dt: number): void {
    let dirty = false;
    for (let i = 0; i < this.MAX; i++) {
      const p = this.particles[i];
      if (!p.active) continue;
      dirty = true;
      p.life -= dt;
      if (p.life <= 0) {
        p.active = false;
        this.dummy.position.set(0, -10, 0);
        this.dummy.scale.set(0, 0, 0);
        this.dummy.updateMatrix();
        this.mesh.setMatrixAt(i, this.dummy.matrix);
        continue;
      }
      p.vy -= 2.2 * dt;
      p.x += p.vx * dt;
      p.y = Math.max(0.005, p.y + p.vy * dt);
      p.z += p.vz * dt;
      const t = p.life / p.maxLife;
      const s = p.size * t;
      this.dummy.position.set(p.x, p.y, p.z);
      this.dummy.rotation.set(p.life * 8, p.life * 11, 0);
      this.dummy.scale.set(s, s, s);
      this.dummy.updateMatrix();
      this.mesh.setMatrixAt(i, this.dummy.matrix);
    }
    if (dirty) {
      this.mesh.instanceMatrix.needsUpdate = true;
    }
  }
}
