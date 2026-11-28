import type { CameraMode, GhostSample, RacerDot, TrackData } from './types';
import type { KartPhysics } from './physics';

export function formatTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return '--:--.--';
  const mins = Math.floor(sec / 60);
  const rem = sec % 60;
  const whole = Math.floor(rem);
  const cs = Math.floor((rem - whole) * 100);
  return `${String(mins).padStart(2, '0')}:${String(whole).padStart(2, '0')}.${String(cs).padStart(2, '0')}`;
}

export class HudController {
  private lapVal = document.getElementById('hud-lap-val')!;
  private cpVal = document.getElementById('hud-checkpoint')!;
  private posVal = document.getElementById('hud-pos-val');
  private timeVal = document.getElementById('hud-time-val')!;
  private bestVal = document.getElementById('hud-best-val')!;
  private speedVal = document.getElementById('hud-speed')!;
  private boostFill = document.getElementById('hud-boost-fill')!;
  private inputBadge = document.getElementById('hud-input-badge')!;
  private camLabel = document.getElementById('cam-label')!;
  private banner = document.getElementById('center-banner')!;
  private minimap = document.getElementById('minimap-canvas') as HTMLCanvasElement;
  private mctx = this.minimap.getContext('2d')!;
  private bannerTimeout: number | null = null;

  public setCameraLabel(mode: CameraMode): void {
    const map: Record<CameraMode, string> = {
      chase: 'Сзади',
      cockpit: 'Кабина',
      drone: 'Сверху',
    };
    this.camLabel.textContent = map[mode];
  }

  public showBanner(text: string, durationMs = 1100): void {
    this.banner.textContent = text;
    this.banner.classList.remove('hidden');
    if (this.bannerTimeout !== null) {
      window.clearTimeout(this.bannerTimeout);
    }
    if (durationMs > 0) {
      this.bannerTimeout = window.setTimeout(() => {
        this.banner.classList.add('hidden');
      }, durationMs);
    }
  }

  public hideBanner(): void {
    this.banner.classList.add('hidden');
  }

  public update(
    physics: KartPhysics,
    track: TrackData,
    lapTime: number,
    bestLap: number,
    totalLaps: number,
    freeDrive: boolean,
    activeDevice: string,
    rank: number,
    totalRacers: number,
    racerDots: RacerDot[],
    ghostPos: GhostSample | null,
  ): void {
    this.lapVal.textContent = freeDrive ? 'СВОБОДНО' : `${Math.min(physics.currentLap, totalLaps)} / ${totalLaps}`;
    this.cpVal.textContent = `Чекпоинт ${physics.nextCheckpoint === 0 ? track.checkpoints.length : physics.nextCheckpoint - 1}/${track.checkpoints.length}`;
    if (this.posVal) {
      this.posVal.textContent = `${rank} / ${totalRacers}`;
    }
    this.timeVal.textContent = formatTime(lapTime);
    this.bestVal.textContent = `Рекорд: ${formatTime(bestLap)}`;

    // 1:24 Micro Machines scaled speed display (2.05 m/s -> ~110 km/h, boost -> ~154 km/h)
    const kmh = Math.round(Math.abs(physics.speed) * 54);
    this.speedVal.textContent = String(kmh);
    this.inputBadge.textContent = activeDevice;

    let pct = 0;
    if (physics.boostTimer > 0) {
      pct = Math.min(100, (physics.boostTimer / 1.25) * 100);
      this.boostFill.style.background = 'linear-gradient(90deg, #ff6a1a, #ffe047)';
    } else if (physics.drifting) {
      pct = Math.min(100, (physics.driftCharge / 1.25) * 100);
      this.boostFill.style.background =
        physics.driftCharge >= 1.25
          ? 'linear-gradient(90deg, #ff6a1a, #ffd43b)'
          : 'linear-gradient(90deg, #00e5ff, #38bdf8)';
    }
    this.boostFill.style.width = `${pct.toFixed(1)}%`;

    this.drawMinimap(track, racerDots, ghostPos);
  }

  private drawMinimap(track: TrackData, racerDots: RacerDot[], ghostPos: GhostSample | null): void {
    const ctx = this.mctx;
    const w = this.minimap.width;
    const h = this.minimap.height;
    ctx.clearRect(0, 0, w, h);

    const pad = 12;
    const mapX = (x: number) => pad + ((x + track.room.width / 2) / track.room.width) * (w - pad * 2);
    const mapY = (z: number) => pad + ((z + track.room.depth / 2) / track.room.depth) * (h - pad * 2);

    ctx.strokeStyle = 'rgba(255,255,255,0.2)';
    ctx.lineWidth = 1.5;
    ctx.strokeRect(pad, pad, w - pad * 2, h - pad * 2);

    // Main track spline
    ctx.beginPath();
    track.spline.forEach((p, i) => {
      const px = mapX(p.x);
      const py = mapY(p.z);
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    ctx.closePath();
    ctx.strokeStyle = 'rgba(255,255,255,0.45)';
    ctx.lineWidth = 5;
    ctx.lineJoin = 'round';
    ctx.stroke();

    // Alternate fork branches in glowing cyan/amber
    for (const br of track.branches) {
      ctx.beginPath();
      br.points.forEach((p, i) => {
        const px = mapX(p.x);
        const py = mapY(p.z);
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.strokeStyle = '#00e5ff';
      ctx.lineWidth = 3.5;
      ctx.stroke();
    }

    // Start/Finish marker
    const sp = track.startPos;
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(mapX(sp.x) - 2, mapY(sp.z) - 4, 4, 8);

    // Ghost dot
    if (ghostPos) {
      ctx.beginPath();
      ctx.arc(mapX(ghostPos.x), mapY(ghostPos.z), 3.2, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(0, 229, 255, 0.72)';
      ctx.fill();
    }

    // AI rival dots first, then player arrow on top
    for (const r of racerDots) {
      if (r.isPlayer) continue;
      ctx.beginPath();
      ctx.arc(mapX(r.x), mapY(r.z), 3.5, 0, Math.PI * 2);
      ctx.fillStyle = r.color;
      ctx.fill();
      ctx.strokeStyle = 'rgba(0,0,0,0.6)';
      ctx.lineWidth = 1;
      ctx.stroke();
    }

    const player = racerDots.find((d) => d.isPlayer);
    if (player) {
      const kx = mapX(player.x);
      const ky = mapY(player.z);
      ctx.save();
      ctx.translate(kx, ky);
      ctx.rotate(-player.yaw + Math.PI / 2);
      ctx.beginPath();
      ctx.moveTo(6.5, 0);
      ctx.lineTo(-4.5, -4);
      ctx.lineTo(-2.5, 0);
      ctx.lineTo(-4.5, 4);
      ctx.closePath();
      ctx.fillStyle = '#ff3b4f';
      ctx.fill();
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 1.2;
      ctx.stroke();
      ctx.restore();
    }
  }
}
