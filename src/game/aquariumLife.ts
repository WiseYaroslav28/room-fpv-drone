import * as THREE from 'three';

interface MicroBubble {
  mesh: THREE.Mesh;
  startX: number;
  startY: number;
  driftLeft: number;
  age: number;
  life: number;
  radius: number;
  phase: number;
}

/**
 * Subtle, 100% authentic living accents layered cleanly over the user's restored 1:1 real-photo Aquarium
 * (NO invented cartoon fish or fake plants — preserves exact cabomba, driftwood island, snails & filter!):
 *  - Delicate fine micro-bubbles emerging strictly from the REAL black internal filter's L-shaped nozzle
 *    (exact photo position u=0.67, v_bot=0.77 -> X=1.916, Y=1.051, shooting gently left & rising to waterline Y=1.072)
 *  - Subtle undulating specular water-surface shimmer strip along the photo's real waterline
 *  - Gentle organic water-caustic light shimmer multiplier for the aquarium PointLight
 */
export class AquariumLife {
  public readonly root = new THREE.Group();
  public readonly center = new THREE.Vector3(1.855, 0.99, -1.245);

  private bubbles: MicroBubble[] = [];
  private bubbleMat: THREE.MeshBasicMaterial;
  private surfaceMat: THREE.MeshBasicMaterial;
  private surfaceMesh: THREE.Mesh;
  private elapsed = 0;
  private isLit = true;

  // Exact world coordinates on Aquarium_GlassFront (ax0=1.675..ax1=2.035, ay_rim=0.870..ay_top=1.105, az1=-1.135)
  private readonly NOZZLE_X = 1.916;
  private readonly NOZZLE_Y = 1.049;
  private readonly WATERLINE_Y = 1.073;
  private readonly GLASS_FRONT_Z = -1.1318; // 2.7 mm proud of front photo quad so bubbles stay razor-crisp on glass

  constructor(scene: THREE.Scene) {
    // 1. Delicate fine micro-bubbles streaming strictly from the real filter's L-nozzle!
    this.bubbleMat = new THREE.MeshBasicMaterial({
      color: 0xeafffb,
      transparent: true,
      opacity: 0.62,
      depthWrite: false,
    });
    const bubGeo = new THREE.SphereGeometry(1, 7, 7);

    for (let i = 0; i < 24; i++) {
      const mesh = new THREE.Mesh(bubGeo, this.bubbleMat);
      const life = 0.65 + Math.random() * 0.75;
      const radius = 0.0010 + Math.random() * 0.0014; // genuine 1.0-2.4 mm tiny air micro-bubbles
      const b: MicroBubble = {
        mesh,
        startX: this.NOZZLE_X - Math.random() * 0.012,
        startY: this.NOZZLE_Y + (Math.random() - 0.5) * 0.008,
        driftLeft: 0.035 + Math.random() * 0.075,
        age: Math.random() * life,
        life,
        radius,
        phase: Math.random() * Math.PI * 2,
      };
      mesh.scale.setScalar(radius);
      mesh.renderOrder = 4;
      this.root.add(mesh);
      this.bubbles.push(b);
    }

    // 2. Subtle shimmering specular waterline strip right across the photo's real water meniscus (Y = 1.073)
    this.surfaceMat = new THREE.MeshBasicMaterial({
      color: 0xc8ffea,
      transparent: true,
      opacity: 0.24,
      depthWrite: false,
    });
    const surfaceGeo = new THREE.PlaneGeometry(0.354, 0.0055);
    this.surfaceMesh = new THREE.Mesh(surfaceGeo, this.surfaceMat);
    this.surfaceMesh.position.set(1.855, this.WATERLINE_Y, this.GLASS_FRONT_Z + 0.0005);
    this.surfaceMesh.renderOrder = 4;
    this.root.add(this.surfaceMesh);

    scene.add(this.root);
  }

  public setLit(isOn: boolean): void {
    this.isLit = isOn;
    this.bubbleMat.opacity = isOn ? 0.62 : 0.14;
    this.surfaceMat.opacity = isOn ? 0.24 : 0.04;
  }

  /** Smooth natural underwater water-ripple caustic multiplier (0.91..1.09) for the aquarium light! */
  public getCausticMultiplier(): number {
    if (!this.isLit) return 0.0;
    const t = this.elapsed;
    return 1.0 + Math.sin(t * 3.7) * 0.055 + Math.sin(t * 7.1 + 1.3) * 0.032;
  }

  public update(dt: number): void {
    this.elapsed += dt;
    const t = this.elapsed;

    // Animate delicate micro-bubble jet shooting gently leftward & rising from the real black filter nozzle!
    for (const b of this.bubbles) {
      b.age += dt;
      if (b.age >= b.life) {
        b.age -= b.life;
        b.startX = this.NOZZLE_X - Math.random() * 0.010;
        b.startY = this.NOZZLE_Y + (Math.random() - 0.5) * 0.007;
        b.driftLeft = 0.032 + Math.random() * 0.072;
      }
      const u = b.age / b.life; // 0 = leaving nozzle, 1 = popping at waterline
      // Horizontal deceleration in water + buoyant upward curve to waterline
      const x = b.startX - b.driftLeft * (1 - Math.pow(1 - u, 1.75));
      const y = b.startY + (this.WATERLINE_Y - b.startY) * Math.pow(u, 0.88) + Math.sin(t * 9.0 + b.phase) * 0.0014;
      b.mesh.position.set(x, Math.min(this.WATERLINE_Y, y), this.GLASS_FRONT_Z);
      // Smooth appear & pop-shrink right at the surface
      const env = Math.sin(u * Math.PI);
      b.mesh.scale.setScalar(b.radius * (0.45 + 0.75 * env));
    }

    // Subtle shimmer on waterline meniscus
    if (this.isLit) {
      this.surfaceMat.opacity = 0.18 + Math.sin(t * 4.4) * 0.05 + Math.cos(t * 7.6) * 0.03;
      this.surfaceMesh.position.y = this.WATERLINE_Y + Math.sin(t * 3.6) * 0.0008;
    }
  }
}
