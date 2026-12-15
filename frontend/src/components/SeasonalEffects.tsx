import React, { useEffect, useMemo, useRef } from "react";

export type SeasonTheme =
  | "natal"
  | "ano_novo"
  | "carnaval"
  | "pascoa"
  | "namorados"
  | "junina"
  | "independencia"
  | "criancas"
  | "halloween"
  | "finados"
  | "none";

export const SEASON_OPTIONS: Array<{ theme: SeasonTheme; label: string; desc: string }> = [
  { theme: "natal", label: "Natal", desc: "Flocos de neve e guirlanda iluminada" },
  { theme: "ano_novo", label: "Ano Novo", desc: "Fogos de artifício estourando no fundo" },
  { theme: "carnaval", label: "Carnaval", desc: "Confetes e serpentinas coloridas" },
  { theme: "pascoa", label: "Páscoa", desc: "Ovos decorados em tons suaves" },
  { theme: "namorados", label: "Dia dos Namorados", desc: "Corações flutuantes" },
  { theme: "junina", label: "Festa Junina", desc: "Bandeirinhas no topo, fogueira e brasas" },
  { theme: "independencia", label: "7 de Setembro", desc: "Estrelas em verde, amarelo e azul" },
  { theme: "criancas", label: "Dia das Crianças", desc: "Balões coloridos subindo" },
  { theme: "halloween", label: "Halloween", desc: "Teia no canto e morcegos voando" },
  { theme: "finados", label: "Finados", desc: "Pétalas serenas e vela acesa" },
  { theme: "none", label: "Desligado", desc: "Sem efeitos visuais" },
];

function getEasterDate(year: number): Date {
  const a = year % 19;
  const b = Math.floor(year / 100);
  const c = year % 100;
  const d = Math.floor(b / 4);
  const e = b % 4;
  const f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3);
  const h = (19 * a + b - d - g + 15) % 30;
  const i = Math.floor(c / 4);
  const k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7;
  const m = Math.floor((a + 11 * h + 22 * l) / 451);
  const month = Math.floor((h + l - 7 * m + 114) / 31);
  const day = ((h + l - 7 * m + 114) % 31) + 1;
  return new Date(year, month - 1, day);
}

export function detectCurrentSeason(now = new Date()): { theme: SeasonTheme; label: string } {
  const y = now.getFullYear();
  const m = now.getMonth() + 1;
  const d = now.getDate();

  if ((m === 12 && d >= 27) || (m === 1 && d <= 3)) return { theme: "ano_novo", label: "Ano Novo" };
  if (m === 12 && d >= 1 && d <= 26) return { theme: "natal", label: "Natal" };
  if (m === 6 && d >= 10 && d <= 13) return { theme: "namorados", label: "Dia dos Namorados" };
  if (m === 6 && d >= 14 && d <= 30) return { theme: "junina", label: "Festa Junina" };
  if (m === 9 && d >= 5 && d <= 8) return { theme: "independencia", label: "7 de Setembro" };
  if (m === 10 && d >= 10 && d <= 13) return { theme: "criancas", label: "Dia das Crianças" };
  if (m === 10 && d >= 25) return { theme: "halloween", label: "Halloween" };
  if (m === 11 && d <= 2) return { theme: "finados", label: "Finados" };

  const easter = getEasterDate(y);
  const todayMidnight = new Date(y, now.getMonth(), d).getTime();
  const diffDays = Math.round((todayMidnight - easter.getTime()) / 86400000);

  if (diffDays >= -50 && diffDays <= -45) return { theme: "carnaval", label: "Carnaval" };
  if (diffDays >= -2 && diffDays <= 0) return { theme: "pascoa", label: "Páscoa" };

  return { theme: "none", label: "Padrão" };
}

const SeasonalDecorations: React.FC<{ theme: SeasonTheme }> = ({ theme }) => {
  if (theme === "natal") {
    return (
      <svg viewBox="0 0 64 64" className="pointer-events-none fixed bottom-4 right-5 z-20 h-12 w-12 opacity-65">
        <polygon points="32,8 14,34 50,34" fill="#15803d" />
        <polygon points="32,20 10,48 54,48" fill="#166534" />
        <rect x="28" y="48" width="8" height="8" rx="1" fill="#78350f" />
        <circle cx="32" cy="7" r="2.5" fill="#facc15" />
        <circle cx="26" cy="28" r="2" fill="#ef4444" />
        <circle cx="38" cy="39" r="2" fill="#38bdf8" />
        <circle cx="23" cy="42" r="2" fill="#facc15" />
      </svg>
    );
  }

  if (theme === "junina") {
    return (
      <svg viewBox="0 0 64 64" className="pointer-events-none fixed bottom-4 right-5 z-20 h-14 w-14 opacity-70">
        <rect x="16" y="48" width="32" height="6" rx="2" fill="#78350f" transform="rotate(-12 32 51)" />
        <rect x="16" y="48" width="32" height="6" rx="2" fill="#92400e" transform="rotate(12 32 51)" />
        <path d="M32,14 C22,28 20,38 32,48 C44,38 42,28 32,14 Z" fill="#f97316" />
        <path d="M32,24 C26,33 26,40 32,47 C38,40 38,33 32,24 Z" fill="#facc15" />
      </svg>
    );
  }

  if (theme === "halloween") {
    return (
      <svg viewBox="0 0 120 120" className="pointer-events-none fixed right-0 top-12 z-20 h-28 w-28 opacity-35">
        <path d="M120,0 L40,20 M120,0 L65,55 M120,0 L95,85 M120,0 L120,100" stroke="#d4d4d8" strokeWidth="1" />
        <path d="M60,15 Q82,30 85,55 Q102,68 120,65" fill="none" stroke="#d4d4d8" strokeWidth="1" />
        <path d="M85,8 Q98,20 100,38 Q110,46 120,44" fill="none" stroke="#d4d4d8" strokeWidth="1" />
      </svg>
    );
  }

  if (theme === "finados") {
    return (
      <svg viewBox="0 0 48 64" className="pointer-events-none fixed bottom-5 right-6 z-20 h-14 w-11 opacity-65">
        <rect x="16" y="28" width="16" height="30" rx="2" fill="#e4e4e7" />
        <path d="M24,10 C20,18 19,23 24,27 C29,23 28,18 24,10 Z" fill="#facc15" />
      </svg>
    );
  }

  return null;
};

type ShapeKind = "snow" | "firework" | "confetti" | "egg" | "heart" | "spark" | "star" | "balloon" | "bat" | "petal";

interface Particle {
  x: number;
  y: number;
  size: number;
  vx: number;
  vy: number;
  rot: number;
  vrot: number;
  alpha: number;
  life?: number;
  maxLife?: number;
  color: string;
}

export const SeasonalEffects: React.FC<{ themeOverride?: SeasonTheme | "auto" }> = ({ themeOverride = "auto" }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const autoSeason = useMemo(() => detectCurrentSeason(), []);
  const activeTheme: SeasonTheme = themeOverride === "auto" ? autoSeason.theme : themeOverride;

  useEffect(() => {
    if (activeTheme === "none") return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let animId = 0;
    const resize = () => {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
    };
    resize();
    window.addEventListener("resize", resize);

    const cfgMap: Record<Exclude<SeasonTheme, "none">, { colors: string[]; shape: ShapeKind; rising: boolean; count: number }> = {
      natal: { colors: ["#ffffff", "#bae6fd"], shape: "snow", rising: false, count: 38 },
      ano_novo: { colors: ["#facc15", "#38bdf8", "#f43f5e", "#ffffff"], shape: "firework", rising: false, count: 48 },
      carnaval: { colors: ["#f43f5e", "#3b82f6", "#facc15", "#10b981", "#a855f7"], shape: "confetti", rising: false, count: 44 },
      pascoa: { colors: ["#fde68a", "#ddd6fe", "#a7f3d0", "#fbcfe8"], shape: "egg", rising: false, count: 24 },
      namorados: { colors: ["#fb7185", "#f43f5e", "#fda4af"], shape: "heart", rising: true, count: 20 },
      junina: { colors: ["#fb923c", "#facc15", "#f87171"], shape: "spark", rising: true, count: 34 },
      independencia: { colors: ["#22c55e", "#facc15", "#3b82f6"], shape: "star", rising: false, count: 28 },
      criancas: { colors: ["#38bdf8", "#f472b6", "#facc15", "#4ade80"], shape: "balloon", rising: true, count: 18 },
      halloween: { colors: ["#a855f7", "#f97316"], shape: "bat", rising: false, count: 14 },
      finados: { colors: ["#fde047", "#e4e4e7", "#c4b5fd"], shape: "petal", rising: true, count: 20 },
    };

    const cfg = cfgMap[activeTheme];
    const spawnFireworkBurst = (arr: Particle[]) => {
      const cx = Math.random() * canvas.width;
      const cy = Math.random() * (canvas.height * 0.65);
      const col = cfg.colors[Math.floor(Math.random() * cfg.colors.length)];
      for (let i = 0; i < 16; i++) {
        const ang = (Math.PI * 2 * i) / 16;
        const spd = 0.8 + Math.random() * 1.8;
        arr.push({
          x: cx,
          y: cy,
          size: 2.2,
          vx: Math.cos(ang) * spd,
          vy: Math.sin(ang) * spd,
          rot: 0,
          vrot: 0,
          alpha: 0.9,
          life: 0,
          maxLife: 45 + Math.random() * 25,
          color: col,
        });
      }
    };

    let particles: Particle[] =
      cfg.shape === "firework"
        ? []
        : Array.from({ length: cfg.count }, () => ({
            x: Math.random() * canvas.width,
            y: Math.random() * canvas.height,
            size: cfg.shape === "balloon" ? 6 + Math.random() * 4 : 2.6 + Math.random() * 2.8,
            vx: cfg.shape === "bat" ? 0.6 + Math.random() * 0.8 : (Math.random() - 0.5) * 0.6,
            vy: cfg.rising ? -(0.4 + Math.random() * 0.7) : 0.4 + Math.random() * 0.8,
            rot: Math.random() * Math.PI * 2,
            vrot: (Math.random() - 0.5) * 0.04,
            alpha: 0.35 + Math.random() * 0.45,
            color: cfg.colors[Math.floor(Math.random() * cfg.colors.length)],
          }));

    let frame = 0;
    const tick = () => {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      frame++;

      if (cfg.shape === "firework") {
        if (frame % 45 === 1 || particles.length < 12) spawnFireworkBurst(particles);
        particles = particles.filter((p) => (p.life || 0) < (p.maxLife || 50));
        for (const p of particles) {
          p.life = (p.life || 0) + 1;
          p.x += p.vx;
          p.y += p.vy;
          p.vy += 0.025;
          p.alpha = Math.max(0, 1 - p.life / (p.maxLife || 50));
          ctx.globalAlpha = p.alpha;
          ctx.fillStyle = p.color;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;
        animId = requestAnimationFrame(tick);
        return;
      }

      for (const p of particles) {
        p.x += p.vx + Math.sin(p.y * 0.015) * 0.25;
        p.y += p.vy;
        p.rot += p.vrot;

        if (!cfg.rising && p.y > canvas.height + 16) {
          p.y = -16;
          p.x = Math.random() * canvas.width;
        } else if (cfg.rising && p.y < -16) {
          p.y = canvas.height + 16;
          p.x = Math.random() * canvas.width;
        }
        if (p.x > canvas.width + 16) p.x = -16;
        if (p.x < -16) p.x = canvas.width + 16;

        ctx.save();
        ctx.translate(p.x, p.y);
        if (cfg.shape !== "balloon" && cfg.shape !== "bat") ctx.rotate(p.rot);
        ctx.globalAlpha = p.alpha;

        if (cfg.shape === "snow") {
          const grad = ctx.createRadialGradient(0, 0, 0, 0, 0, p.size * 0.9);
          grad.addColorStop(0, "rgba(255,255,255,0.65)");
          grad.addColorStop(1, "rgba(255,255,255,0)");
          ctx.fillStyle = grad;
          ctx.beginPath();
          ctx.arc(0, 0, p.size * 0.9, 0, Math.PI * 2);
          ctx.fill();
        } else if (cfg.shape === "confetti") {
          ctx.fillStyle = p.color;
          ctx.fillRect(-p.size, -p.size * 0.5, p.size * 2, p.size);
        } else if (cfg.shape === "egg") {
          ctx.fillStyle = p.color;
          ctx.beginPath();
          ctx.ellipse(0, 0, p.size * 0.85, p.size * 1.2, 0, 0, Math.PI * 2);
          ctx.fill();
        } else if (cfg.shape === "heart") {
          const s = p.size * 1.4;
          ctx.fillStyle = p.color;
          ctx.beginPath();
          ctx.moveTo(0, s * 0.4);
          ctx.bezierCurveTo(-s, -s * 0.4, -s * 1.1, s * 0.8, 0, s * 1.4);
          ctx.bezierCurveTo(s * 1.1, s * 0.8, s, -s * 0.4, 0, s * 0.4);
          ctx.fill();
        } else if (cfg.shape === "balloon") {
          ctx.fillStyle = p.color;
          ctx.beginPath();
          ctx.ellipse(0, 0, p.size * 0.8, p.size, 0, 0, Math.PI * 2);
          ctx.fill();
          ctx.strokeStyle = "rgba(255,255,255,0.3)";
          ctx.beginPath();
          ctx.moveTo(0, p.size);
          ctx.lineTo(0, p.size + 10);
          ctx.stroke();
        } else if (cfg.shape === "bat") {
          const flap = Math.sin(frame * 0.15 + p.x) * 3;
          ctx.fillStyle = p.color;
          ctx.beginPath();
          ctx.moveTo(-p.size * 2, flap);
          ctx.quadraticCurveTo(-p.size, -p.size, 0, 0);
          ctx.quadraticCurveTo(p.size, -p.size, p.size * 2, flap);
          ctx.quadraticCurveTo(p.size * 0.7, p.size * 0.5, 0, p.size * 0.3);
          ctx.quadraticCurveTo(-p.size * 0.7, p.size * 0.5, -p.size * 2, flap);
          ctx.fill();
        } else if (cfg.shape === "star") {
          ctx.fillStyle = p.color;
          ctx.beginPath();
          for (let i = 0; i < 5; i++) {
            const a = (i * 4 * Math.PI) / 5;
            ctx.lineTo(Math.cos(a) * p.size * 1.4, Math.sin(a) * p.size * 1.4);
          }
          ctx.closePath();
          ctx.fill();
        } else {
          ctx.fillStyle = p.color;
          ctx.beginPath();
          ctx.arc(0, 0, p.size * 0.85, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }
      ctx.globalAlpha = 1;
      animId = requestAnimationFrame(tick);
    };

    animId = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(animId);
      window.removeEventListener("resize", resize);
    };
  }, [activeTheme]);

  if (activeTheme === "none") return null;

  return (
    <>
      <SeasonalDecorations theme={activeTheme} />
      <canvas ref={canvasRef} className="pointer-events-none fixed inset-0 z-10" aria-hidden="true" />
    </>
  );
};
