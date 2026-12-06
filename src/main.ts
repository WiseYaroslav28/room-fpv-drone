import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { VRButton } from 'three/examples/jsm/webxr/VRButton.js';
import type { RoomColliders } from './game/types';
import { AquariumLife } from './game/aquariumLife';
import { DroneAudio } from './game/droneAudio';
import { FpvRingGame } from './game/droneGame';
import { DroneInputManager } from './game/droneInput';
import { DronePhysics } from './game/dronePhysics';
import { MobileControls } from './game/mobileControls';
import { RoomRaceMode } from './game/raceMode';

type DroneCamMode = 'chase' | 'fpv' | 'pilot';
type DroneVrMode = 'fpv' | 'pilot';
type VehicleMode = 'drone' | 'race';

interface TvMeshRef {
  mesh: THREE.Mesh;
  onMat: THREE.Material;
  offMat: THREE.MeshStandardMaterial;
}

interface AquariumMatRef {
  mat: THREE.MeshStandardMaterial;
  onEmissive: number;
  onColor: THREE.Color;
  offColor: THREE.Color;
}

interface ChandelierMatRef {
  mat: THREE.MeshStandardMaterial;
  onEmissive: number;
  onColor: THREE.Color;
}

async function init() {
  const canvas = document.getElementById('game-canvas') as HTMLCanvasElement;
  const loadingStatus = document.getElementById('loading-status')!;
  const startOverlay = document.getElementById('start-overlay')!;
  const finishOverlay = document.getElementById('game-finish-overlay')!;
  const raceBanner = document.getElementById('race-banner')!;
  const fpvReticle = document.getElementById('fpv-reticle')!;
  const horizonBar = document.getElementById('horizon-bar')!;
  const minimap = document.getElementById('minimap-canvas') as HTMLCanvasElement;
  const mctx = minimap.getContext('2d')!;

  // 1. High-FPS WebGL Renderer with Neutral PBR Tone Mapping
  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: true,
    powerPreference: 'high-performance',
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.xr.enabled = true;

  const maxAniso = Math.min(16, renderer.capabilities.getMaxAnisotropy());

  // 2. Scene, Camera & VR Rig
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0c1018);

  const camera = new THREE.PerspectiveCamera(68, window.innerWidth / window.innerHeight, 0.004, 30);
  const vrRig = new THREE.Group();
  vrRig.add(camera);
  scene.add(vrRig);

  // Main ceiling lighting (smoothly dimmable to realistic Night Mode with real opaque furniture shadows!)
  const dayAmbColor = new THREE.Color(0xfffcf8);
  const nightAmbColor = new THREE.Color(0x526a9c);
  const ambient = new THREE.AmbientLight(0xfffcf8, 0.96);
  scene.add(ambient);

  const hemi = new THREE.HemisphereLight(0xfffaf2, 0xcabca8, 0.48);
  scene.add(hemi);

  const dirLight = new THREE.DirectionalLight(0xfffbf4, 1.45);
  dirLight.position.set(0.10, 2.52, 0.08);
  dirLight.castShadow = true;
  dirLight.shadow.mapSize.set(2048, 2048);
  dirLight.shadow.bias = -0.0006;
  dirLight.shadow.normalBias = 0.016;
  dirLight.shadow.camera.left = -3.2;
  dirLight.shadow.camera.right = 3.2;
  dirLight.shadow.camera.top = 2.4;
  dirLight.shadow.camera.bottom = -2.4;
  dirLight.shadow.camera.near = 0.1;
  dirLight.shadow.camera.far = 6.0;
  scene.add(dirLight);

  const ceilingPoint = new THREE.PointLight(0xfff8ea, 1.85, 8.0, 1.55);
  ceilingPoint.position.set(0.10, 2.38, 0.02);
  ceilingPoint.castShadow = true;
  ceilingPoint.shadow.mapSize.set(512, 512);
  ceilingPoint.shadow.bias = -0.0014;
  ceilingPoint.shadow.normalBias = 0.018;
  ceilingPoint.shadow.camera.near = 0.14;
  ceilingPoint.shadow.camera.far = 6.5;
  scene.add(ceilingPoint);

  // Forward-ONLY shadow-casting SpotLight from the 65" Hisense TV screen (+Z into room!)
  // Real shadows behind coffee table/sofa & strictly ZERO bleed onto Wall_North behind TV!
  const tvSpotLight = new THREE.SpotLight(0x8bb6ff, 0.35, 5.2, Math.PI * 0.43, 0.88, 1.45);
  tvSpotLight.position.set(-0.42, 0.96, -1.16);
  tvSpotLight.target.position.set(-0.42, 0.56, 1.45);
  tvSpotLight.castShadow = true;
  tvSpotLight.shadow.mapSize.set(1024, 1024);
  tvSpotLight.shadow.bias = -0.0014;
  tvSpotLight.shadow.normalBias = 0.024;
  tvSpotLight.shadow.camera.near = 0.18;
  tvSpotLight.shadow.camera.far = 5.2;
  scene.add(tvSpotLight, tvSpotLight.target);

  // Shadow-casting Directional SpotLights emerging from inside the glowing water tank out ALL THREE glass sides
  // (Front +Z, Left -X toward white door, Right +X toward power strip/adapters & Qbrick toolboxes)!
  // Tight near-planes (0.03–0.05m) & normalBias < shelf thickness ensure AqCab_Top + Aquarium_BotRim are NEVER clipped
  // out of the shadow frustum -> 100% opaque wooden shelf & pitch-dark open basket niche underneath!
  const aquariumFrontSpot = new THREE.SpotLight(0xaef7c6, 0.42, 3.2, Math.PI * 0.39, 0.78, 1.65);
  aquariumFrontSpot.position.set(1.855, 0.995, -1.22);
  aquariumFrontSpot.target.position.set(1.855, 0.95, 1.25);
  aquariumFrontSpot.castShadow = true;
  aquariumFrontSpot.shadow.mapSize.set(1024, 1024);
  aquariumFrontSpot.shadow.bias = -0.0012;
  aquariumFrontSpot.shadow.normalBias = 0.014;
  aquariumFrontSpot.shadow.camera.near = 0.04;
  aquariumFrontSpot.shadow.camera.far = 3.2;
  scene.add(aquariumFrontSpot, aquariumFrontSpot.target);

  const aquariumLeftSpot = new THREE.SpotLight(0xaef7c6, 0.30, 2.4, Math.PI * 0.40, 0.78, 1.70);
  aquariumLeftSpot.position.set(1.78, 0.995, -1.245);
  aquariumLeftSpot.target.position.set(0.35, 0.97, -1.12);
  aquariumLeftSpot.castShadow = true;
  aquariumLeftSpot.shadow.mapSize.set(1024, 1024);
  aquariumLeftSpot.shadow.bias = -0.0015;
  aquariumLeftSpot.shadow.normalBias = 0.020;
  aquariumLeftSpot.shadow.camera.near = 0.05;
  aquariumLeftSpot.shadow.camera.far = 2.4;
  scene.add(aquariumLeftSpot, aquariumLeftSpot.target);

  const aquariumRightSpot = new THREE.SpotLight(0xaef7c6, 0.34, 2.6, Math.PI * 0.39, 0.74, 1.55);
  aquariumRightSpot.position.set(1.90, 0.995, -1.245);
  aquariumRightSpot.target.position.set(2.80, 0.96, -1.14);
  aquariumRightSpot.castShadow = true;
  aquariumRightSpot.shadow.mapSize.set(1024, 1024);
  aquariumRightSpot.shadow.bias = -0.0012;
  aquariumRightSpot.shadow.normalBias = 0.014;
  aquariumRightSpot.shadow.camera.near = 0.03;
  aquariumRightSpot.shadow.camera.far = 2.6;
  scene.add(aquariumRightSpot, aquariumRightSpot.target);

  // 3. Load Photo-Textured 3D Room, Colliders & Cinewhoop Drone in parallel!
  loadingStatus.textContent = 'Загрузка фото-комнаты и дрона...';
  const gltfLoader = new GLTFLoader();
  const [droneGltf, photoRoomGltf, colliders] = await Promise.all([
    gltfLoader.loadAsync('./models/drone.glb'),
    gltfLoader.loadAsync('./models/room_photo.glb'),
    fetch('./models/room_colliders.json')
      .then((r) => (r.ok ? (r.json() as Promise<RoomColliders>) : null))
      .catch(() => null),
  ]);

  const chandelierMats: ChandelierMatRef[] = [];
  const tvRefs: TvMeshRef[] = [];
  const aquariumMats: AquariumMatRef[] = [];

  const tvOffMat = new THREE.MeshStandardMaterial({
    color: 0x07090d,
    roughness: 0.08,
    metalness: 0.28,
    emissive: 0x000000,
    emissiveIntensity: 0.0,
  });

  const registerRoomDevices = (rootObj: THREE.Object3D) => {
    const seenChandelier = new Set<THREE.Material>();
    const seenAquarium = new Set<THREE.Material>();

    rootObj.traverse((obj) => {
      if (!(obj instanceof THREE.Mesh)) return;
      obj.receiveShadow = true;
      // Solid opaque furniture, shelves, cabinets & walls cast real shadows so lights NEVER bleed through shelves!
      const noCast =
        obj.name === 'Room_Ceiling' ||
        obj.name === 'Hall_Ceiling' ||
        obj.name === 'Room_Floor' ||
        obj.name === 'Hall_Floor' ||
        obj.name.startsWith('Room_MarbledRug') ||
        obj.name === 'Floor_CapTowel' ||
        obj.name === 'TV_DisplayScreen' ||
        obj.name.startsWith('Aquarium_Glass') ||
        obj.name === 'Aquarium_Core' ||
        obj.name === 'Aquarium_WaterTop' ||
        obj.name.startsWith('Chandelier_') ||
        obj.name.startsWith('Curtain_Sheer');
      obj.castShadow = !noCast;

      const mat = obj.material;
      if (mat instanceof THREE.MeshStandardMaterial && mat.map) {
        mat.map.anisotropy = maxAniso;
        mat.map.needsUpdate = true;
      }

      // Ceiling 6-ring LED chandelier emitters
      if (
        (obj.name === 'Chandelier_Hub' ||
          obj.name.endsWith('_LED') ||
          (mat && mat.name.includes('ChandelierLED')) ||
          (mat && mat.name.includes('LEDWarm'))) &&
        mat instanceof THREE.MeshStandardMaterial &&
        !seenChandelier.has(mat)
      ) {
        seenChandelier.add(mat);
        chandelierMats.push({
          mat,
          onEmissive: Math.max(2.6, mat.emissiveIntensity || 3.0),
          onColor: mat.color.clone(),
        });
      }

      // 65" Hisense Smart TV Display Screen
      if (obj.name === 'TV_DisplayScreen') {
        if (mat instanceof THREE.MeshStandardMaterial) {
          mat.emissiveIntensity = 0.85;
        }
        tvRefs.push({ mesh: obj, onMat: mat, offMat: tvOffMat });
      }

      // Restored 1:1 Authentic Real-Photo Aquarium faces (Front, Left w/ thermometer, Right w/ filter, WaterTop)
      // Left glass boosted cleanly so glow shines equally brightly through the denser plants toward the door!
      if (
        (obj.name.startsWith('Aquarium_Glass') ||
          obj.name === 'Aquarium_WaterTop' ||
          obj.name === 'Aquarium_BackdropPhoto') &&
        mat instanceof THREE.MeshStandardMaterial &&
        !seenAquarium.has(mat)
      ) {
        seenAquarium.add(mat);
        const onEmit =
          obj.name === 'Aquarium_GlassLeft'
            ? 0.95
            : obj.name === 'Aquarium_GlassRight'
              ? 0.88
              : obj.name === 'Aquarium_GlassFront'
                ? 0.72
                : 0.76;
        mat.emissiveIntensity = onEmit;
        aquariumMats.push({
          mat,
          onEmissive: onEmit,
          onColor: mat.color.clone(),
          offColor: mat.color.clone().multiplyScalar(0.24),
        });
      }
    });
  };

  const photoRoom = photoRoomGltf.scene;
  registerRoomDevices(photoRoom);
  scene.add(photoRoom);

  // Subtle Authentic Aquarium Life (micro-bubbles strictly from real filter nozzle + water caustic shimmer!)
  const aquariumLife = new AquariumLife(scene);

  // 4. True Nano-Scale 0.22x (~5.2 cm across!) RGB Neon Cinewhoop Drone so the Room Feels HUGE!
  const DRONE_SCALE = 0.22;
  const droneRoot = new THREE.Group();
  const droneVisual = droneGltf.scene;
  droneVisual.scale.setScalar(DRONE_SCALE);
  const props: { obj: THREE.Object3D; dir: number }[] = [];
  const droneFrontLedMats: { mat: THREE.MeshStandardMaterial; onEmissive: number; onColor: THREE.Color }[] = [];
  const droneRearLedMats: { mat: THREE.MeshStandardMaterial; onEmissive: number; onColor: THREE.Color }[] = [];
  const droneLedOffColor = new THREE.Color(0x161922);

  droneVisual.traverse((obj) => {
    if (obj instanceof THREE.Mesh) {
      obj.castShadow = true;
      obj.receiveShadow = true;
      const mat = obj.material;
      if (mat instanceof THREE.MeshStandardMaterial) {
        if (obj.name === 'Drone_FrontLED' || mat.name === 'Drone_LED_Front') {
          droneFrontLedMats.push({
            mat,
            onEmissive: Math.max(2.0, mat.emissiveIntensity || 2.5),
            onColor: mat.color.clone(),
          });
        } else if (obj.name === 'Drone_RearLED' || mat.name === 'Drone_LED_Rear') {
          droneRearLedMats.push({
            mat,
            onEmissive: Math.max(2.0, mat.emissiveIntensity || 2.5),
            onColor: mat.color.clone(),
          });
        }
      }
    }
    if (obj.name === 'Prop_FL') props.push({ obj, dir: 1 });
    if (obj.name === 'Prop_FR') props.push({ obj, dir: -1 });
    if (obj.name === 'Prop_RL') props.push({ obj, dir: -1 });
    if (obj.name === 'Prop_RR') props.push({ obj, dir: 1 });
  });

  // Separate Drone Neon RGB Kit vs Front Headlight LEDs so the pilot can toggle each independently!
  // Exact Blender duct coords * 0.22: center=(±0.01452, ±0.01452), r_outer=0.0099, top_rim_y=0.0077
  const droneNeonGroup = new THREE.Group();
  const rgbRingMats: THREE.MeshBasicMaterial[] = [];
  const ductRingGeo = new THREE.TorusGeometry(0.0099, 0.0010, 8, 24);
  ductRingGeo.rotateX(Math.PI / 2);
  const ductOffsets: [number, number][] = [
    [-0.01452, 0.01452],
    [0.01452, 0.01452],
    [-0.01452, -0.01452],
    [0.01452, -0.01452],
  ];
  ductOffsets.forEach(([dx, dz]) => {
    const rMat = new THREE.MeshBasicMaterial({ color: 0x00f5ff });
    rgbRingMats.push(rMat);
    const ring = new THREE.Mesh(ductRingGeo, rMat);
    ring.position.set(dx, 0.0077, dz);
    droneNeonGroup.add(ring);
  });
  const tailMat = new THREE.MeshBasicMaterial({ color: 0xff2a85 });
  const tailBar = new THREE.Mesh(new THREE.BoxGeometry(0.0088, 0.0016, 0.0016), tailMat);
  tailBar.position.set(0, 0.0055, -0.0106);
  droneNeonGroup.add(tailBar);

  // 2 Crisp White Front LED Headlight Bulbs (exact 0.22x chassis coordinates!)
  const droneHeadlightGroup = new THREE.Group();
  const headBulbMat = new THREE.MeshBasicMaterial({ color: 0xeefbff });
  const headBulbGeo = new THREE.SphereGeometry(0.0016, 8, 8);
  for (const hx of [-0.0038, 0.0038]) {
    const bulb = new THREE.Mesh(headBulbGeo, headBulbMat);
    bulb.position.set(hx, 0.0038, 0.0121);
    droneHeadlightGroup.add(bulb);
  }

  // Subtle downward RGB neon underglow PointLight + Shadow-Casting Forward FPV Headlight SpotLight!
  const droneRgbLight = new THREE.PointLight(0x00f0ff, 0.35, 0.85, 1.8);
  droneRgbLight.position.set(0, -0.006, 0);
  droneRoot.add(droneRgbLight);

  const droneSpot = new THREE.SpotLight(0xeef8ff, 0.65, 4.8, Math.PI / 3.4, 0.65, 1.35);
  droneSpot.position.set(0, 0.008, 0.020);
  droneSpot.target.position.set(0, -0.04, 0.85);
  droneSpot.castShadow = true;
  droneSpot.shadow.mapSize.set(1024, 1024);
  droneSpot.shadow.bias = -0.0014;
  droneSpot.shadow.normalBias = 0.020;
  droneSpot.shadow.camera.near = 0.08;
  droneSpot.shadow.camera.far = 4.8;
  droneRoot.add(droneSpot, droneSpot.target, droneNeonGroup, droneHeadlightGroup, droneVisual);
  scene.add(droneRoot);

  // 5. Smart Room & Drone Lighting State (Light / TV / Aquarium / Drone Headlight / Drone Neon)
  let lightOn = true;
  let tvOn = true;
  let aquariumOn = true;
  let droneHeadlightOn = true;
  let droneNeonOn = true;
  let lightLevel = 1.0;

  const btnLightsMenu = document.getElementById('btn-lights-menu')!;
  const btnLight = document.getElementById('btn-toggle-light')!;
  const btnTv = document.getElementById('btn-toggle-tv')!;
  const btnAquarium = document.getElementById('btn-toggle-aquarium')!;
  const btnDroneHeadlight = document.getElementById('btn-toggle-drone-headlight')!;
  const btnDroneNeon = document.getElementById('btn-toggle-drone-neon')!;

  const syncToggleRow = (btn: HTMLElement, on: boolean) => {
    btn.classList.toggle('smart-on', on);
    btn.setAttribute('aria-pressed', String(on));
    const pill = btn.querySelector('.light-row-pill');
    if (pill) pill.textContent = on ? 'ВКЛ' : 'ВЫКЛ';
  };

  const syncDeviceMaterials = () => {
    btnLightsMenu.classList.toggle(
      'smart-on',
      lightOn || tvOn || aquariumOn || droneHeadlightOn || droneNeonOn,
    );
    syncToggleRow(btnLight, lightOn);
    syncToggleRow(btnTv, tvOn);
    syncToggleRow(btnAquarium, aquariumOn);
    syncToggleRow(btnDroneHeadlight, droneHeadlightOn);
    syncToggleRow(btnDroneNeon, droneNeonOn);

    for (const tv of tvRefs) {
      tv.mesh.material = tvOn ? tv.onMat : tv.offMat;
    }
    for (const aq of aquariumMats) {
      aq.mat.emissiveIntensity = aquariumOn ? aq.onEmissive : 0.0;
      aq.mat.color.copy(aquariumOn ? aq.onColor : aq.offColor);
    }
    for (const led of droneFrontLedMats) {
      led.mat.emissiveIntensity = droneHeadlightOn ? led.onEmissive : 0.0;
      led.mat.color.copy(droneHeadlightOn ? led.onColor : droneLedOffColor);
    }
    for (const led of droneRearLedMats) {
      led.mat.emissiveIntensity = droneNeonOn ? led.onEmissive : 0.0;
      led.mat.color.copy(droneNeonOn ? led.onColor : droneLedOffColor);
    }
    aquariumLife.setLit(aquariumOn);
  };

  loadingStatus.textContent = '✓ Комната, аквариум, нано-дрон и трасса готовы!';

  // Release focus after clicking HUD buttons so Spacebar (altitude / drift) never re-triggers a HUD button
  document.querySelectorAll<HTMLButtonElement>('.hud-actions button').forEach((btn) => {
    btn.addEventListener('click', () => btn.blur());
  });

  const isLightsPanelOpen = () =>
    Object.hasOwn(HTMLElement.prototype, 'popover')
      ? lightsPanel.matches(':popover-open')
      : lightsPanel.classList.contains(':popover-open');

  // 6. Flight, FPV Ring Game, Elevated Micro-Kart Race Mode & Adaptive Mobile/Gyro Controls
  const audio = new DroneAudio();
  const fpvGame = new FpvRingGame(scene, audio);
  const raceMode = new RoomRaceMode(scene);
  const input = new DroneInputManager(
    canvas,
    () =>
      flying &&
      vehicleMode === 'drone' &&
      !settingsDialog.open &&
      !finishOverlayShown &&
      !isLightsPanelOpen(),
    (clientX, clientY) => raycastRoomTarget(clientX, clientY) !== null,
  );
  const physics = new DronePhysics();
  physics.setColliders(colliders);
  physics.reset();

  let systemToast = '';
  let systemToastTimer = 0;
  const showSystemToast = (msg: string) => {
    systemToast = msg;
    systemToastTimer = 2.4;
  };
  const mobileControls = new MobileControls(showSystemToast);

  let vehicleMode: VehicleMode = 'drone';
  let flying = false;
  let camMode: DroneCamMode = 'chase';
  let vrMode: DroneVrMode = 'fpv';
  let isVr = false;
  let smoothedVrYaw = physics.yaw;

  const camLabel = document.getElementById('cam-label')!;
  const vrScaleLabel = document.getElementById('vr-scale-label')!;
  const vrSlot = document.getElementById('vr-button-slot')!;
  const btnVehicle = document.getElementById('btn-vehicle-mode')!;
  const btnToggleGame = document.getElementById('btn-toggle-game')!;
  const gameBtnLabel = document.getElementById('game-btn-label')!;
  const hudGameBar = document.getElementById('hud-game-bar')!;
  const elGameScore = document.getElementById('game-score')!;
  const elGameCombo = document.getElementById('game-combo')!;
  const elGameTime = document.getElementById('game-time')!;
  const elGameBest = document.getElementById('game-best')!;
  const elGameToast = document.getElementById('game-toast')!;
  const elFinScore = document.getElementById('fin-score')!;
  const elFinCounts = document.getElementById('fin-counts')!;
  const elFinBest = document.getElementById('fin-best')!;
  const elFinTitle = document.getElementById('finish-title')!;
  const hudLeft1Label = document.getElementById('hud-left1-label')!;
  const hudLeft2Label = document.getElementById('hud-left2-label')!;
  const hudGaugeLabel = document.getElementById('hud-gauge-label')!;
  const minimapCaption = document.getElementById('minimap-caption')!;
  const controlsHint = document.getElementById('controls-hint')!;

  const vrBtn = VRButton.createButton(renderer);
  vrBtn.style.position = 'static';
  vrBtn.style.width = 'auto';
  vrBtn.style.minWidth = '150px';
  vrBtn.style.padding = '10px 18px';
  vrBtn.style.borderRadius = '999px';
  vrBtn.style.background = 'linear-gradient(135deg, #00c4ff, #0066ff)';
  vrBtn.style.border = 'none';
  vrBtn.style.fontWeight = '700';
  vrBtn.style.opacity = '1';
  vrBtn.addEventListener('click', () => audio.unlock(), true);
  vrSlot.appendChild(vrBtn);

  const btnVrQuick = document.getElementById('btn-vr-quick') as HTMLButtonElement;
  const btnStartVr = document.getElementById('btn-start-vr') as HTMLButtonElement;
  let vrSupported = false;

  const syncVrButtonUi = () => {
    btnVrQuick.classList.toggle('vr-supported', vrSupported);
    btnVrQuick.classList.toggle('vr-active', isVr);
    btnVrQuick.setAttribute('aria-pressed', String(isVr));
    btnVrQuick.innerHTML = isVr
      ? '✕<span class="btn-text"> Выход VR</span>'
      : '🥽<span class="btn-text"> VR</span>';

    btnStartVr.classList.toggle('vr-supported', vrSupported);
    btnStartVr.classList.toggle('vr-active', isVr);
    btnStartVr.setAttribute('aria-pressed', String(isVr));
    btnStartVr.textContent = isVr ? '✕ ВЫЙТИ ИЗ VR' : '🥽 ВОЙТИ В VR';
  };

  if ('xr' in navigator && navigator.xr) {
    navigator.xr
      .isSessionSupported('immersive-vr')
      .then((ok) => {
        vrSupported = ok;
        syncVrButtonUi();
      })
      .catch(() => {
        vrSupported = false;
        syncVrButtonUi();
      });
  }

  const vrHeadLocal = new THREE.Vector3(0, 1.5, 0);
  const vrHeadWorldOffset = new THREE.Vector3();
  const vrUpAxis = new THREE.Vector3(0, 1, 0);

  const syncVisibility = () => {
    if (vehicleMode === 'race') {
      droneRoot.visible = false;
      fpvReticle.classList.add('hidden');
      return;
    }
    droneRoot.visible = true;
    const isFpv = camMode === 'fpv' || (isVr && vrMode === 'fpv');
    droneVisual.visible = !isFpv;
    droneNeonGroup.visible = !isFpv && droneNeonOn;
    droneHeadlightGroup.visible = !isFpv && droneHeadlightOn;
    fpvReticle.classList.toggle('hidden', !flying || !isFpv || isVr);
  };

  // Smart Room & Drone Device Switch Handlers
  const toggleLight = (notify = false) => {
    lightOn = !lightOn;
    audio.playSwitchClick(lightOn);
    syncDeviceMaterials();
    if (notify) showSystemToast(lightOn ? '💡 Свет включён' : '💡 Свет выключен');
  };
  const toggleTv = (notify = false) => {
    tvOn = !tvOn;
    audio.playSwitchClick(tvOn);
    syncDeviceMaterials();
    if (notify) showSystemToast(tvOn ? '📺 Телевизор включён' : '📺 Телевизор выключен');
  };
  const toggleAquarium = (notify = false) => {
    aquariumOn = !aquariumOn;
    audio.playSwitchClick(aquariumOn);
    syncDeviceMaterials();
    if (notify) showSystemToast(aquariumOn ? '🐠 Подсветка аквариума ВКЛ' : '🐠 Подсветка аквариума ВЫКЛ');
  };
  const toggleDroneHeadlight = (notify = false) => {
    droneHeadlightOn = !droneHeadlightOn;
    audio.playSwitchClick(droneHeadlightOn);
    syncDeviceMaterials();
    syncVisibility();
    if (notify) showSystemToast(droneHeadlightOn ? '🔦 Фара дрона ВКЛ' : '🔦 Фара дрона ВЫКЛ');
  };
  const toggleDroneNeon = (notify = false) => {
    droneNeonOn = !droneNeonOn;
    audio.playSwitchClick(droneNeonOn);
    syncDeviceMaterials();
    syncVisibility();
    if (notify) showSystemToast(droneNeonOn ? '🌈 Неон дрона ВКЛ' : '🌈 Неон дрона ВЫКЛ');
  };
  btnLight.addEventListener('click', () => toggleLight(false));
  btnTv.addEventListener('click', () => toggleTv(false));
  btnAquarium.addEventListener('click', () => toggleAquarium(false));
  btnDroneHeadlight.addEventListener('click', () => toggleDroneHeadlight(false));
  btnDroneNeon.addEventListener('click', () => toggleDroneNeon(false));

  // Interactive 3D Object Raycasting: click/tap directly on TV, Wall Light Switch, Chandelier, or Aquarium!
  const raycaster = new THREE.Raycaster();
  const rayNdc = new THREE.Vector2();
  const canHoverDesktop = window.matchMedia('(hover: hover)').matches;

  const classifyInteractiveMesh = (name: string): 'tv' | 'light' | 'aquarium' | null => {
    if (name.startsWith('TV_')) {
      return 'tv';
    }
    if (name === 'South_LightSwitch' || name.startsWith('Chandelier_')) {
      return 'light';
    }
    if (name.startsWith('Aquarium_')) {
      return 'aquarium';
    }
    return null;
  };

  // Graceful fallback for older browsers without native HTML Popover API
  const lightsPanel = document.getElementById('lights-panel')!;
  if (!Object.hasOwn(HTMLElement.prototype, 'popover')) {
    btnLightsMenu.addEventListener('click', (e) => {
      e.stopPropagation();
      lightsPanel.classList.toggle(':popover-open');
    });
    document.addEventListener('click', (e) => {
      if (!lightsPanel.contains(e.target as Node) && e.target !== btnLightsMenu) {
        lightsPanel.classList.remove(':popover-open');
      }
    });
  }

  const raycastRoomTarget = (clientX: number, clientY: number): 'tv' | 'light' | 'aquarium' | null => {
    const rect = canvas.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    rayNdc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    rayNdc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(rayNdc, camera);
    const hits = raycaster.intersectObject(photoRoom, true);
    if (hits.length === 0) return null;
    return classifyInteractiveMesh(hits[0].object.name);
  };

  let tapDownX = 0;
  let tapDownY = 0;
  let tapDownTime = 0;
  let lastHoverCheck = 0;

  canvas.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    tapDownX = e.clientX;
    tapDownY = e.clientY;
    tapDownTime = performance.now();
  });

  canvas.addEventListener('pointerup', (e) => {
    if (e.button !== 0 || !flying || settingsDialog.open || finishOverlayShown) return;
    if (e.pointerType === 'mouse' && input.wasMouseDrag()) return;
    const moved = Math.hypot(e.clientX - tapDownX, e.clientY - tapDownY);
    if (moved > 8 || performance.now() - tapDownTime > 380) return;
    const hitType = raycastRoomTarget(e.clientX, e.clientY);
    if (hitType === 'tv') toggleTv(true);
    else if (hitType === 'light') toggleLight(true);
    else if (hitType === 'aquarium') toggleAquarium(true);
  });

  if (canHoverDesktop) {
    canvas.addEventListener('pointermove', (e) => {
      if (e.buttons !== 0 || !flying || settingsDialog.open || document.pointerLockElement === canvas) return;
      const now = performance.now();
      if (now - lastHoverCheck < 75) return;
      lastHoverCheck = now;
      const hitType = raycastRoomTarget(e.clientX, e.clientY);
      canvas.style.cursor = hitType ? 'pointer' : '';
    });
  }

  let finishOverlayShown = false;

  const stopGameRound = () => {
    fpvGame.stop();
    finishOverlay.classList.add('hidden');
    finishOverlayShown = false;
    btnToggleGame.classList.remove('active');
    gameBtnLabel.textContent = 'Игра: Кольца';
    hudGameBar.classList.add('hidden');
    elGameToast.classList.add('hidden');
  };

  let raceLoading = false;

  const enterDroneMode = (startRings = false) => {
    vehicleMode = 'drone';
    raceMode.stopRace();
    raceBanner.classList.add('hidden');
    finishOverlay.classList.add('hidden');
    finishOverlayShown = false;
    audio.unlock();
    audio.setDroneSilent(false);
    flying = true;
    startOverlay.classList.add('hidden');
    physics.reset();

    btnVehicle.classList.remove('racing');
    btnVehicle.innerHTML = '🏎️ <span id="vehicle-btn-label" class="btn-text">Гоночки</span>';
    btnToggleGame.classList.remove('hidden');
    hudLeft1Label.textContent = 'ВЫСОТА';
    hudLeft2Label.textContent = 'СКОРОСТЬ';
    hudGaugeLabel.textContent = 'ТЯГА ВИНТОВ (RPM)';
    minimapCaption.textContent = 'Позиция дрона в комнате';
    controlsHint.innerHTML =
      '<span><kbd>WASD</kbd> Полёт</span><span><kbd>Space</kbd>/<kbd>Shift</kbd> Высота</span><span><kbd>←→</kbd> / <b>Мышь</b> Поворот</span><span><kbd>1</kbd>–<kbd>5</kbd> Свет · ТВ · Акв · Фара · Неон</span><span><kbd>G</kbd> Кольца · <kbd>T</kbd> Гоночки</span>';
    camLabel.textContent = camMode === 'chase' ? 'За дроном' : camMode === 'fpv' ? 'FPV (1-е лицо)' : 'RC-пилот';

    if (startRings) {
      fpvGame.start();
      btnToggleGame.classList.add('active');
      gameBtnLabel.textContent = 'Стоп игра';
      hudGameBar.classList.remove('hidden');
    } else {
      stopGameRound();
    }
    syncVisibility();
  };

  const enterRaceMode = async () => {
    if (raceLoading) return;
    raceLoading = true;
    input.releasePointerLock();
    stopGameRound();
    audio.setDroneSilent(true);
    btnVehicle.textContent = '⏳ Загрузка трассы...';
    try {
      await raceMode.ensureLoaded();
    } finally {
      raceLoading = false;
    }
    vehicleMode = 'race';
    audio.setDroneSilent(true);
    flying = true;
    startOverlay.classList.add('hidden');
    finishOverlay.classList.add('hidden');
    finishOverlayShown = false;

    raceMode.startRace();
    btnVehicle.classList.add('racing');
    btnVehicle.innerHTML = '🚁 <span id="vehicle-btn-label" class="btn-text">К дрону</span>';
    btnToggleGame.classList.add('hidden');
    hudLeft1Label.textContent = 'МЕСТО / КРУГ';
    hudLeft2Label.textContent = 'СКОРОСТЬ';
    hudGaugeLabel.textContent = 'ТУРБО / ДРИФТ';
    minimapCaption.textContent = 'Трасса · 4 пилота';
    controlsHint.innerHTML =
      '<span><kbd>WASD</kbd> / <kbd>↑↓←→</kbd> Езда</span><span><kbd>Space</kbd> Дрифт-турбо</span><span><kbd>R</kbd> На трассу</span><span><kbd>1</kbd><kbd>2</kbd><kbd>3</kbd> Свет · ТВ · Акв</span><span><kbd>C</kbd> Камера · <kbd>T</kbd> Дрон</span>';
    camLabel.textContent = raceMode.camMode === 'chase' ? 'За картом' : raceMode.camMode === 'cockpit' ? 'Из кабины' : 'Обзор сверху';
    syncVisibility();
  };

  btnVehicle.addEventListener('click', () => {
    if (vehicleMode === 'race') enterDroneMode(false);
    else void enterRaceMode();
  });

  btnToggleGame.addEventListener('click', () => {
    if (vehicleMode === 'race') {
      enterDroneMode(true);
      return;
    }
    if (fpvGame.active) stopGameRound();
    else enterDroneMode(true);
  });

  document.getElementById('btn-start-flight')!.addEventListener('click', () => enterDroneMode(false));
  document.getElementById('btn-start-game-now')!.addEventListener('click', () => enterDroneMode(true));
  document.getElementById('btn-start-race-now')!.addEventListener('click', () => void enterRaceMode());

  document.getElementById('btn-play-again')!.addEventListener('click', () => {
    if (vehicleMode === 'race') {
      finishOverlay.classList.add('hidden');
      finishOverlayShown = false;
      raceMode.startRace();
    } else {
      enterDroneMode(true);
    }
  });
  document.getElementById('btn-back-free')!.addEventListener('click', () => enterDroneMode(false));

  document.getElementById('btn-camera')!.addEventListener('click', () => {
    if (vehicleMode === 'race') {
      const m = raceMode.cycleCamera();
      camLabel.textContent = m === 'chase' ? 'За картом' : m === 'cockpit' ? 'Из кабины' : 'Обзор сверху';
    } else {
      input.triggerCamera();
    }
  });
  document.getElementById('btn-reset')!.addEventListener('click', () => {
    if (vehicleMode === 'race') raceMode.resetKart();
    else input.triggerReset();
  });

  const muteBtn = document.getElementById('btn-mute')!;
  const toggleMute = () => {
    audio.unlock();
    const nextMuted = !audio.muted;
    audio.setMuted(nextMuted);
    raceMode.audio.setMuted(nextMuted);
    muteBtn.textContent = nextMuted ? '🔇' : '🔊';
  };
  muteBtn.addEventListener('click', toggleMute);

  // Fullscreen toggle (hides Android/Samsung navigation & address bar for true full-screen play!)
  const appRoot = document.getElementById('app')! as HTMLElement & {
    webkitRequestFullscreen?: () => Promise<void> | void;
  };
  const docFs = document as Document & {
    webkitFullscreenElement?: Element | null;
    webkitExitFullscreen?: () => Promise<void> | void;
  };
  const btnFullscreen = document.getElementById('btn-fullscreen') as HTMLButtonElement;
  const btnStartFullscreen = document.getElementById('btn-start-fullscreen') as HTMLButtonElement;

  const isFullscreen = () => Boolean(document.fullscreenElement || docFs.webkitFullscreenElement);
  const syncFullscreenUi = () => {
    const active = isFullscreen();
    btnFullscreen.classList.toggle('fs-active', active);
    btnFullscreen.setAttribute('aria-pressed', String(active));
    btnFullscreen.title = active ? 'Выйти из полноэкранного режима' : 'Полноэкранный режим';
    btnFullscreen.textContent = active ? '✕' : '⛶';
    btnStartFullscreen.classList.toggle('fs-active', active);
    btnStartFullscreen.setAttribute('aria-pressed', String(active));
    btnStartFullscreen.textContent = active ? '✕ ВЫЙТИ ИЗ ПОЛНОГО ЭКРАНА' : '⛶ НА ВЕСЬ ЭКРАН';
    // Re-sync WebGL canvas size cleanly after Android browser bars hide/show
    window.setTimeout(() => {
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    }, 80);
  };

  const toggleFullscreen = async () => {
    try {
      if (isFullscreen()) {
        if (document.exitFullscreen) await document.exitFullscreen();
        else if (docFs.webkitExitFullscreen) await docFs.webkitExitFullscreen();
      } else {
        if (appRoot.requestFullscreen) {
          await appRoot.requestFullscreen({ navigationUI: 'hide' });
        } else if (appRoot.webkitRequestFullscreen) {
          await appRoot.webkitRequestFullscreen();
        } else {
          showSystemToast('ℹ️ Полный экран недоступен в этом браузере (на iPhone: Поделиться → На экран Домой)');
        }
      }
    } catch {
      showSystemToast('⚠️ Браузер не разрешил полноэкранный режим');
    }
  };
  btnFullscreen.addEventListener('click', () => void toggleFullscreen());
  btnStartFullscreen.addEventListener('click', () => void toggleFullscreen());
  document.addEventListener('fullscreenchange', syncFullscreenUi);
  document.addEventListener('webkitfullscreenchange', syncFullscreenUi);

  // Native <dialog> Settings Modal
  const settingsDialog = document.getElementById('settings-dialog') as HTMLDialogElement;
  document.getElementById('btn-settings')!.addEventListener('click', () => {
    input.releasePointerLock();
    syncSettingsUi();
    settingsDialog.showModal();
  });
  settingsDialog.addEventListener('close', () => {
    settingsDialog.returnValue = '';
  });
  if (!('closedBy' in HTMLDialogElement.prototype)) {
    const outside = (e: PointerEvent, dlg: HTMLDialogElement) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    settingsDialog.addEventListener('pointerdown', (e) => {
      pressedOutside = outside(e, settingsDialog);
    });
    settingsDialog.addEventListener('pointerup', (e) => {
      if (pressedOutside && outside(e, settingsDialog)) settingsDialog.close();
    });
  }

  window.addEventListener('keydown', (e) => {
    if (settingsDialog.open) return;
    if (e.code === 'KeyM') toggleMute();
    else if (e.code === 'Digit1') toggleLight(true);
    else if (e.code === 'Digit2') toggleTv(true);
    else if (e.code === 'Digit3') toggleAquarium(true);
    else if (e.code === 'Digit4') toggleDroneHeadlight(true);
    else if (e.code === 'Digit5') toggleDroneNeon(true);
    else if (e.code === 'KeyT') {
      if (vehicleMode === 'race') enterDroneMode(false);
      else void enterRaceMode();
    } else if (e.code === 'KeyG' && vehicleMode === 'drone') {
      if (fpvGame.active) stopGameRound();
      else enterDroneMode(true);
    }
  });

  const chkMode2 = document.getElementById('cfg-mode2') as HTMLInputElement;
  const chkInvPitch = document.getElementById('cfg-inv-pitch') as HTMLInputElement;
  const chkInvThrot = document.getElementById('cfg-inv-throttle') as HTMLInputElement;
  const chkCollisions = document.getElementById('cfg-collisions') as HTMLInputElement;
  const chkTouchUi = document.getElementById('cfg-touch-ui') as HTMLInputElement;
  const rngDz = document.getElementById('cfg-deadzone') as HTMLInputElement;
  const rngSens = document.getElementById('cfg-sens') as HTMLInputElement;
  const valDz = document.getElementById('val-deadzone')!;
  const valSens = document.getElementById('val-sens')!;
  const gpStatus = document.getElementById('gp-status')!;
  const gpAxes = document.getElementById('gp-axes-monitor')!;

  const syncSettingsUi = () => {
    chkMode2.checked = input.config.fpvMode2;
    chkInvPitch.checked = input.config.invertPitch;
    chkInvThrot.checked = input.config.invertThrottle;
    chkCollisions.checked = physics.collisionsEnabled;
    chkTouchUi.checked = mobileControls.forceVisible || mobileControls.isTouchDevice;
    rngDz.value = String(input.config.deadzone);
    rngSens.value = String(input.config.sensitivity);
    valDz.textContent = input.config.deadzone.toFixed(2);
    valSens.textContent = input.config.sensitivity.toFixed(2);
  };

  const saveSettings = () => {
    input.config.fpvMode2 = chkMode2.checked;
    input.config.invertPitch = chkInvPitch.checked;
    input.config.invertThrottle = chkInvThrot.checked;
    physics.collisionsEnabled = chkCollisions.checked;
    mobileControls.setForceVisible(chkTouchUi.checked);
    input.config.deadzone = Number(rngDz.value);
    input.config.sensitivity = Number(rngSens.value);
    valDz.textContent = input.config.deadzone.toFixed(2);
    valSens.textContent = input.config.sensitivity.toFixed(2);
    input.saveConfig();
  };

  [chkMode2, chkInvPitch, chkInvThrot, chkCollisions, chkTouchUi, rngDz, rngSens].forEach((el) => {
    el.addEventListener('input', saveSettings);
    el.addEventListener('change', saveSettings);
  });

  document.getElementById('btn-vr-scale')!.addEventListener('click', () => {
    vrMode = vrMode === 'fpv' ? 'pilot' : 'fpv';
    vrScaleLabel.textContent = vrMode === 'fpv' ? 'FPV (на дроне)' : 'RC-пилот (стоя в комнате)';
    syncVisibility();
  });

  const requestQuickVr = () => {
    audio.unlock();
    if (vrSupported || isVr) {
      vrBtn.click();
    } else {
      const msg = window.isSecureContext
        ? 'ℹ️ WebXR не найден — открой ссылку в браузере VR-шлема (PICO / Quest)'
        : '⚠️ Для VR (WebXR) нужен HTTPS — открой сайт по https://';
      showSystemToast(msg);
    }
  };
  btnVrQuick.addEventListener('click', requestQuickVr);
  btnStartVr.addEventListener('click', requestQuickVr);

  const lightsPopoverEl = document.getElementById('lights-popover') as (HTMLElement & {
    hidePopover?: () => void;
  }) | null;

  renderer.xr.addEventListener('sessionstart', () => {
    isVr = true;
    input.releasePointerLock();
    if (settingsDialog.open) settingsDialog.close();
    try {
      lightsPopoverEl?.hidePopover?.();
    } catch {
      // Ignore if popover is already closed or unsupported
    }
    audio.unlock();
    if (!flying || (vehicleMode === 'drone' && fpvGame.finished)) {
      enterDroneMode(false);
    }
    smoothedVrYaw = physics.yaw;
    vrHeadLocal.set(0, 1.5, 0);
    syncVisibility();
    syncVrButtonUi();
  });
  renderer.xr.addEventListener('sessionend', () => {
    isVr = false;
    vrRig.position.set(0, 0, 0);
    vrRig.rotation.set(0, 0, 0);
    syncVisibility();
    syncVrButtonUi();
  });

  document.getElementById('btn-reset-cfg')!.addEventListener('click', () => {
    input.resetConfig();
    physics.collisionsEnabled = true;
    syncSettingsUi();
  });

  window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
  });

  const hudAlt = document.getElementById('hud-alt')!;
  const hudFlightMode = document.getElementById('hud-flight-mode')!;
  const hudSpeed = document.getElementById('hud-speed')!;
  const hudInputBadge = document.getElementById('hud-input-badge')!;
  const hudRpmPct = document.getElementById('hud-rpm-pct')!;
  const hudRpmFill = document.getElementById('hud-rpm-fill')!;
  const hudCoords = document.getElementById('hud-coords')!;

  const roomX0 = colliders?.room.xMin ?? -2.88;
  const roomX1 = colliders?.room.xMax ?? 2.76;
  const roomZ0 = colliders?.room.zMin ?? -1.44;
  const roomZ1 = colliders?.room.zMax ?? 1.64;

  const drawMinimap = (gatePos: THREE.Vector3 | null, crystalPositions: THREE.Vector3[], nowSec: number) => {
    const w = minimap.width;
    const h = minimap.height;
    mctx.clearRect(0, 0, w, h);
    const pad = 12;
    const zSpan = vehicleMode === 'race' ? 2.4 - roomZ0 : roomZ1 - roomZ0;
    const mapX = (x: number) => pad + ((x - roomX0) / (roomX1 - roomX0)) * (w - pad * 2);
    const mapY = (z: number) => pad + ((z - roomZ0) / zSpan) * (h - pad * 2);

    // Room perimeter
    mctx.strokeStyle = 'rgba(255,255,255,0.28)';
    mctx.lineWidth = 1.5;
    mctx.strokeRect(pad, pad, mapX(roomX1) - pad, mapY(roomZ1) - pad);

    // Real furniture footprints
    if (colliders) {
      mctx.fillStyle = 'rgba(130, 180, 235, 0.14)';
      mctx.strokeStyle = 'rgba(130, 180, 235, 0.30)';
      mctx.lineWidth = 1;
      for (const b of colliders.boxes) {
        const x0 = mapX(b.min[0]);
        const y0 = mapY(b.min[2]);
        const bw = mapX(b.max[0]) - x0;
        const bh = mapY(b.max[2]) - y0;
        mctx.fillRect(x0, y0, bw, bh);
        mctx.strokeRect(x0, y0, bw, bh);
      }
    }

    if (vehicleMode === 'race' && raceMode.trackData) {
      // Draw Race Circuit Spline + 4 Colored Racers!
      const pts = raceMode.trackData.spline;
      mctx.beginPath();
      pts.forEach((p, idx) => {
        const px = mapX(p.x);
        const py = mapY(p.z);
        if (idx === 0) mctx.moveTo(px, py);
        else mctx.lineTo(px, py);
      });
      mctx.closePath();
      mctx.strokeStyle = 'rgba(0, 229, 255, 0.65)';
      mctx.lineWidth = 3;
      mctx.stroke();

      for (const r of raceMode.getMinimapRacers()) {
        mctx.beginPath();
        mctx.arc(mapX(r.x), mapY(r.z), r.isPlayer ? 4.5 : 3.2, 0, Math.PI * 2);
        mctx.fillStyle = r.color;
        mctx.fill();
        if (r.isPlayer) {
          mctx.strokeStyle = '#ffffff';
          mctx.lineWidth = 1.4;
          mctx.stroke();
        }
      }
      return;
    }

    // Active FPV Game Crystals & Target Gate on minimap
    for (const cp of crystalPositions) {
      mctx.beginPath();
      mctx.arc(mapX(cp.x), mapY(cp.z), 2.8, 0, Math.PI * 2);
      mctx.fillStyle = '#ffcf40';
      mctx.fill();
    }
    if (gatePos) {
      const gx = mapX(gatePos.x);
      const gy = mapY(gatePos.z);
      const rPulse = 5.5 + Math.sin(nowSec * 6.5) * 1.6;
      mctx.beginPath();
      mctx.arc(gx, gy, rPulse, 0, Math.PI * 2);
      mctx.strokeStyle = '#00f0ff';
      mctx.lineWidth = 2;
      mctx.stroke();
      mctx.beginPath();
      mctx.arc(gx, gy, 2.5, 0, Math.PI * 2);
      mctx.fillStyle = '#00f0ff';
      mctx.fill();
    }

    // Drone heading cone + arrow
    const dx = mapX(physics.x);
    const dy = mapY(physics.z);
    mctx.save();
    mctx.translate(dx, dy);
    mctx.rotate(-physics.yaw + Math.PI / 2);

    mctx.beginPath();
    mctx.moveTo(0, 0);
    mctx.arc(0, 0, 22, -0.5, 0.5);
    mctx.closePath();
    mctx.fillStyle = 'rgba(0, 229, 255, 0.18)';
    mctx.fill();

    mctx.beginPath();
    mctx.moveTo(7.5, 0);
    mctx.lineTo(-4.5, -4.5);
    mctx.lineTo(-2.5, 0);
    mctx.lineTo(-4.5, 4.5);
    mctx.closePath();
    mctx.fillStyle = '#ff6a1a';
    mctx.fill();
    mctx.strokeStyle = '#ffffff';
    mctx.lineWidth = 1.2;
    mctx.stroke();
    mctx.restore();
  };

  syncDeviceMaterials();

  const camPos = new THREE.Vector3(-0.7, 1.25, 0.22);
  const camLook = new THREE.Vector3(0.4, 1.0, -0.2);
  const droneVec = new THREE.Vector3();
  const rgbTmp = new THREE.Color();
  let prevTime = performance.now();
  let orbitAng = 2.15;

  renderer.setAnimationLoop((now, frame?: XRFrame) => {
    const dt = Math.min(0.05, Math.max(0.001, (now - prevTime) / 1000));
    prevTime = now;
    const nowSec = now * 0.001;

    // 1. Smooth real-time room dimmer (Ceiling Light ON <-> Night Mode!)
    const targetLight = lightOn ? 1.0 : 0.0;
    lightLevel += (targetLight - lightLevel) * Math.min(1, dt * 8.0);
    const nightAmt = 1.0 - lightLevel;

    ambient.intensity = THREE.MathUtils.lerp(0.10, 0.96, lightLevel);
    ambient.color.copy(nightAmbColor).lerp(dayAmbColor, lightLevel);
    hemi.intensity = THREE.MathUtils.lerp(0.05, 0.48, lightLevel);
    dirLight.intensity = THREE.MathUtils.lerp(0.03, 1.45, lightLevel);
    ceilingPoint.intensity = 1.85 * lightLevel;

    const offChColor = new THREE.Color(0x9ca2ac);
    for (const ch of chandelierMats) {
      ch.mat.emissiveIntensity = ch.onEmissive * lightLevel;
      ch.mat.color.copy(offChColor).lerp(ch.onColor, lightLevel);
    }

    // 2. Always animate subtle authentic Aquarium micro-bubbles & water caustic shimmer!
    aquariumLife.update(dt);

    // Shadow-casting TV SpotLight & Aquarium Front/Left/Right SpotLights (opaque furniture blocks light cleanly!)
    tvSpotLight.intensity = tvOn ? THREE.MathUtils.lerp(0.35, 3.8, nightAmt) : 0.0;
    const aqCaustic = aquariumLife.getCausticMultiplier();
    aquariumFrontSpot.intensity = aquariumOn ? THREE.MathUtils.lerp(0.38, 1.85, nightAmt) * aqCaustic : 0.0;
    aquariumLeftSpot.intensity = aquariumOn ? THREE.MathUtils.lerp(0.28, 1.35, nightAmt) * aqCaustic : 0.0;
    aquariumRightSpot.intensity = aquariumOn ? THREE.MathUtils.lerp(0.32, 1.65, nightAmt) * aqCaustic : 0.0;

    // 3. Animate colorful Cyberpunk RGB Neon LEDs & independent Headlight on the miniature Cinewhoop Drone!
    const baseHue = (nowSec * 0.28) % 1.0;
    rgbRingMats.forEach((m, i) => {
      m.color.setHSL((baseHue + i * 0.14) % 1.0, 1.0, 0.55);
    });
    rgbTmp.setHSL(baseHue, 1.0, 0.55);
    droneRgbLight.color.copy(rgbTmp);
    droneRgbLight.intensity =
      vehicleMode === 'drone' && droneNeonOn ? THREE.MathUtils.lerp(0.35, 1.65, nightAmt) : 0.0;
    droneSpot.intensity =
      vehicleMode === 'drone' && droneHeadlightOn ? THREE.MathUtils.lerp(0.65, 3.6, nightAmt) : 0.0;

    // Sync mobile touch overlay visibility & system toast timer (e.g. Gyro calibration notices)
    const showTouch = flying && !settingsDialog.open && !finishOverlayShown && !isVr;
    mobileControls.setMode(vehicleMode, showTouch);
    if (systemToastTimer > 0) {
      systemToastTimer = Math.max(0, systemToastTimer - dt);
      if (systemToastTimer === 0) systemToast = '';
    }

    // 4. Branch cleanly between RACING KART mode and DRONE mode (mutually exclusive engine audio!)
    if (vehicleMode === 'race') {
      audio.setDroneSilent(true);
      const rh = raceMode.step(
        dt,
        renderer.xr.getSession(),
        camera,
        nightAmt,
        settingsDialog.open,
        mobileControls.getRaceState(),
      );
      hudAlt.textContent = `${rh.position}/${rh.totalRacers}`;
      hudFlightMode.textContent = `Круг ${rh.lap} из ${rh.totalLaps}`;
      hudSpeed.textContent = `${rh.speedKmh} км/ч`;
      hudInputBadge.textContent = rh.activeDevice;
      hudRpmPct.textContent = `${rh.boostPct}%`;
      hudRpmFill.style.width = `${rh.boostPct}%`;
      hudCoords.textContent = `Время: ${rh.raceTime.toFixed(1)}с`;

      if (systemToast) {
        elGameToast.textContent = systemToast;
        elGameToast.classList.remove('hidden');
      } else {
        elGameToast.classList.add('hidden');
      }

      if (rh.bannerText) {
        raceBanner.textContent = rh.bannerText;
        raceBanner.classList.remove('hidden');
      } else {
        raceBanner.classList.add('hidden');
      }

      if (rh.finished && !finishOverlayShown) {
        finishOverlayShown = true;
        elFinTitle.textContent = rh.position === 1 ? '🏆 ПОБЕДА В ГОНКЕ!' : `🏁 ФИНИШ: ${rh.position}-е МЕСТО!`;
        elFinScore.textContent = `${rh.position} / ${rh.totalRacers}`;
        elFinCounts.textContent = `${rh.totalLaps} круга`;
        elFinBest.textContent = `${rh.raceTime.toFixed(1)}с`;
        finishOverlay.classList.remove('hidden');
      }

      const kp = raceMode.getPlayerPosition();
      if (kp) {
        audio.updateAquariumAmbience(dt, kp.distanceTo(aquariumLife.center), true);
      }
      if (isVr) {
        vrRig.position.set(-1.05, 0.0, 0.55);
        vrRig.rotation.set(0, 0, 0);
      }
      drawMinimap(null, [], nowSec);
      renderer.render(scene, camera);
      return;
    }

    // --- DRONE FLIGHT MODE ---
    raceMode.audio.setSilent(true);
    audio.setDroneSilent(!flying || raceLoading);
    const ctrl = input.poll(renderer.xr.getSession(), mobileControls.getDroneState());

    if (settingsDialog.open) {
      if (input.connectedGamepadName) {
        gpStatus.textContent = `✓ Подключено: ${input.connectedGamepadName}`;
        gpAxes.innerHTML = input.rawAxes
          .slice(0, 6)
          .map((v, i) => {
            const pct = ((v + 1) * 50).toFixed(1);
            return `<div class="axis-pill mono">Axis ${i}: ${v.toFixed(2)}<div class="axis-bar"><div class="axis-dot" style="left:${pct}%"></div></div></div>`;
          })
          .join('');
      } else {
        gpStatus.textContent = 'Устройство не обнаружено — подключи геймпад или FPV-пульт и нажми кнопку.';
        gpAxes.innerHTML = '';
      }
    }

    if (ctrl.cameraPressed) {
      const modes: DroneCamMode[] = ['chase', 'fpv', 'pilot'];
      camMode = modes[(modes.indexOf(camMode) + 1) % modes.length];
      const names: Record<DroneCamMode, string> = {
        chase: 'За дроном',
        fpv: 'FPV (1-е лицо)',
        pilot: 'RC-пилот',
      };
      camLabel.textContent = names[camMode];
      syncVisibility();
    }
    if (ctrl.vrModePressed) {
      vrMode = vrMode === 'fpv' ? 'pilot' : 'fpv';
      vrScaleLabel.textContent = vrMode === 'fpv' ? 'FPV (на дроне)' : 'RC-пилот (стоя в комнате)';
      syncVisibility();
    }
    if (ctrl.resetPressed) {
      physics.reset();
    }

    const canFly = flying && !settingsDialog.open && !fpvGame.finished;
    physics.step(dt, ctrl, canFly);

    droneRoot.position.set(physics.x, physics.y, physics.z);
    droneRoot.rotation.order = 'YXZ';
    droneRoot.rotation.set(physics.pitch, physics.yaw, physics.roll);
    for (const p of props) {
      p.obj.rotation.y = physics.propAngle * p.dir;
    }

    droneVec.set(physics.x, physics.y, physics.z);
    audio.update(physics.rpmNorm, physics.speed, physics.landed);
    audio.updateAquariumAmbience(dt, droneVec.distanceTo(aquariumLife.center), true);

    // Update FPV Ring & Crystal Mini-Game
    const isFpvNow = camMode === 'fpv' || (isVr && vrMode === 'fpv');
    const gameHud = fpvGame.update(dt, droneVec, !isFpvNow);
    const toastToShow = systemToast || (gameHud.active ? gameHud.toast : '');
    if (toastToShow) {
      elGameToast.textContent = toastToShow;
      elGameToast.classList.remove('hidden');
    } else {
      elGameToast.classList.add('hidden');
    }

    if (gameHud.active) {
      elGameScore.textContent = String(gameHud.score);
      elGameCombo.textContent = `x${gameHud.combo}`;
      elGameTime.textContent = `${gameHud.timeLeft.toFixed(1)}с`;
      elGameTime.classList.toggle('low', gameHud.timeLeft <= 10.0);
      elGameBest.textContent = String(gameHud.bestScore);

      if (gameHud.finished && !finishOverlayShown) {
        finishOverlayShown = true;
        elFinScore.textContent = String(gameHud.score);
        elFinCounts.textContent = `${gameHud.gatesCleared} / ${gameHud.crystalsCollected}`;
        elFinBest.textContent = String(gameHud.bestScore);
        elFinTitle.textContent =
          gameHud.score >= gameHud.bestScore && gameHud.score > 0 ? '🏆 НОВЫЙ РЕКОРД!' : '🏁 РАУНД ЗАВЕРШЁН!';
        finishOverlay.classList.remove('hidden');
      }
    }

    const fwdX = Math.sin(physics.yaw);
    const fwdZ = Math.cos(physics.yaw);

    if (isVr) {
      if (vrMode === 'fpv') {
        const diff = Math.atan2(Math.sin(physics.yaw - smoothedVrYaw), Math.cos(physics.yaw - smoothedVrYaw));
        smoothedVrYaw += diff * Math.min(1, dt * 8);
        const rigYaw = smoothedVrYaw + Math.PI;
        const refSpace = renderer.xr.getReferenceSpace();
        const pose = frame && refSpace ? frame.getViewerPose(refSpace) : null;
        if (pose) {
          const p = pose.transform.position;
          vrHeadLocal.set(p.x, p.y, p.z);
        }
        // Compensate local-floor standing/seated head offset so eyes sit exactly on the drone
        vrHeadWorldOffset.copy(vrHeadLocal).applyAxisAngle(vrUpAxis, rigYaw);
        vrRig.position.set(
          physics.x - vrHeadWorldOffset.x,
          physics.y + 0.025 - vrHeadWorldOffset.y,
          physics.z - vrHeadWorldOffset.z,
        );
        vrRig.rotation.set(0, rigYaw, 0);
      } else {
        vrRig.position.set(-1.05, 0.0, 0.55);
        vrRig.rotation.set(0, 0, 0);
      }
    } else if (!flying) {
      orbitAng += dt * 0.16;
      camera.fov = 62;
      camera.updateProjectionMatrix();
      camera.position.set(
        -0.25 + Math.cos(orbitAng) * 0.72,
        1.28 + Math.sin(orbitAng * 0.7) * 0.06,
        0.05 + Math.sin(orbitAng) * 0.42,
      );
      camera.lookAt(0.95, 0.88, -0.15);
    } else if (camMode === 'chase') {
      // Intimate Nano-Whoop chase cam (~15.5cm behind the tiny 5.2cm drone) so the entire room feels GIGANTIC!
      camera.fov = 74;
      camera.updateProjectionMatrix();
      const dist = 0.155;
      const desired = new THREE.Vector3(
        Math.max(roomX0 + 0.06, Math.min(roomX1 - 0.06, physics.x - fwdX * dist)),
        Math.max(0.05, Math.min(2.50, physics.y + 0.052)),
        Math.max(roomZ0 + 0.06, Math.min(roomZ1 - 0.06, physics.z - fwdZ * dist)),
      );
      camPos.lerp(desired, Math.min(1, dt * 12));
      camLook.lerp(
        new THREE.Vector3(physics.x + fwdX * 0.28, physics.y + physics.camPitch * 0.28, physics.z + fwdZ * 0.28),
        Math.min(1, dt * 14),
      );
      camera.position.copy(camPos);
      camera.lookAt(camLook);
    } else if (camMode === 'fpv') {
      camera.fov = 84;
      camera.updateProjectionMatrix();
      camera.position.set(physics.x + fwdX * 0.016, physics.y + 0.009, physics.z + fwdZ * 0.016);
      const lookPitch = physics.camPitch - physics.pitch * 0.45;
      camera.lookAt(
        physics.x + fwdX * 1.2,
        physics.y + 0.009 + Math.tan(lookPitch) * 1.2,
        physics.z + fwdZ * 1.2,
      );
      horizonBar.style.transform = `rotate(${(-physics.roll * 57.3).toFixed(1)}deg) translateY(${(lookPitch * 45).toFixed(1)}px)`;
    } else {
      camera.fov = 64;
      camera.updateProjectionMatrix();
      camera.position.set(-1.05, 1.48, 0.55);
      camera.lookAt(physics.x, physics.y, physics.z);
    }

    hudAlt.textContent = `${physics.y.toFixed(2)} м`;
    hudFlightMode.textContent = physics.landed
      ? 'Посадка'
      : ctrl.turbo
        ? '⚡ Турбо'
        : ctrl.precision
          ? '🎯 Плавный режим'
          : 'Стабилизация';
    hudSpeed.textContent = `${physics.speed.toFixed(2)} м/с`;
    hudInputBadge.textContent = ctrl.activeDevice;
    const pct = Math.round(physics.rpmNorm * 100);
    hudRpmPct.textContent = `${pct}%`;
    hudRpmFill.style.width = `${pct}%`;
    hudCoords.textContent = `X: ${physics.x.toFixed(2)} · Z: ${physics.z.toFixed(2)}`;
    drawMinimap(gameHud.activeGatePos, gameHud.crystalPositions, nowSec);

    renderer.render(scene, camera);
  });
}

init().catch((err) => {
  console.error(err);
  const el = document.getElementById('loading-status');
  if (el) el.textContent = `Ошибка загрузки: ${String(err)}`;
});
