import { useEffect, useRef } from 'react';

interface LowPolyBackgroundProps {
  /** 0 = hero view, 1 = search workspace */
  scrollProgress: number;
  darkMode: boolean;
}

interface PolyNode {
  bx: number;
  by: number;
  x: number;
  y: number;
  ampX: number;
  ampY: number;
  speed: number;
  phase: number;
}

interface Triangle {
  a: number;
  b: number;
  c: number;
  shade: number;
  isWarm: boolean;
}

/**
 * High-FPS drifting low-poly geometric background mesh.
 * Uses DPR=1 and batched canvas paths to stay smoothly above 30–60 FPS on all devices.
 */
export function LowPolyBackground({ scrollProgress, darkMode }: LowPolyBackgroundProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const progressRef = useRef<number>(scrollProgress);
  const darkRef = useRef<boolean>(darkMode);

  useEffect(() => {
    progressRef.current = Math.min(Math.max(scrollProgress, 0), 1);
  }, [scrollProgress]);

  useEffect(() => {
    darkRef.current = darkMode;
  }, [darkMode]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d', { alpha: true });
    if (!ctx) return;

    const prefersReducedMotion =
      window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    let width = 0;
    let height = 0;
    let nodes: PolyNode[] = [];
    let warmTriangles: Triangle[] = [];
    let inkTriangles: Triangle[] = [];
    let rafId = 0;
    let time = 0;
    let lastDraw = 0;

    const buildMesh = () => {
      width = window.innerWidth;
      height = window.innerHeight;
      // DPR=1 cuts pixel fill rate 4x on HiDPI displays while keeping soft facets crisp
      canvas.width = width;
      canvas.height = height;
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(1, 0, 0, 1, 0, 0);

      const cellSize = Math.max(Math.min(width / 5.5, 245), 160);
      const cols = Math.ceil(width / cellSize) + 2;
      const rows = Math.ceil(height / cellSize) + 2;

      const nextNodes: PolyNode[] = [];
      for (let r = 0; r <= rows; r += 1) {
        for (let c = 0; c <= cols; c += 1) {
          const isOuter = r === 0 || r === rows || c === 0 || c === cols;
          const jitterX = isOuter ? 0 : (Math.random() - 0.5) * cellSize * 0.6;
          const jitterY = isOuter ? 0 : (Math.random() - 0.5) * cellSize * 0.6;
          const bx = (c - 1) * cellSize + jitterX;
          const by = (r - 1) * cellSize + jitterY;
          nextNodes.push({
            bx,
            by,
            x: bx,
            y: by,
            ampX: isOuter ? 0 : 7 + Math.random() * 12,
            ampY: isOuter ? 0 : 7 + Math.random() * 12,
            speed: 0.25 + Math.random() * 0.3,
            phase: Math.random() * 6.283,
          });
        }
      }

      const stride = cols + 1;
      const nextWarm: Triangle[] = [];
      const nextInk: Triangle[] = [];
      const pushTri = (a: number, b: number, c: number) => {
        const isWarm = Math.random() < 0.16;
        const tri: Triangle = { a, b, c, shade: Math.random(), isWarm };
        if (isWarm) nextWarm.push(tri);
        else nextInk.push(tri);
      };

      for (let r = 0; r < rows; r += 1) {
        for (let c = 0; c < cols; c += 1) {
          const tl = r * stride + c;
          const tr = tl + 1;
          const bl = tl + stride;
          const br = bl + 1;

          if (Math.random() < 0.5) {
            pushTri(tl, tr, br);
            pushTri(tl, br, bl);
          } else {
            pushTri(tl, tr, bl);
            pushTri(tr, br, bl);
          }
        }
      }

      nodes = nextNodes;
      warmTriangles = nextWarm;
      inkTriangles = nextInk;
    };

    const draw = (now: number) => {
      // Gentle ~30fps cadence for slow ambient drift leaves maximum headroom for particles
      if (!prefersReducedMotion && now - lastDraw < 30) {
        rafId = window.requestAnimationFrame(draw);
        return;
      }
      lastDraw = now;
      time += prefersReducedMotion ? 0 : 0.025;
      const p = progressRef.current;

      ctx.clearRect(0, 0, width, height);

      for (let i = 0; i < nodes.length; i += 1) {
        const n = nodes[i];
        n.x = n.bx + Math.sin(time * n.speed + n.phase) * n.ampX;
        n.y = n.by + Math.cos(time * n.speed * 0.9 + n.phase) * n.ampY - p * 20;
      }

      const isDark = darkRef.current;

      // Batched ink / ivory triangles
      ctx.beginPath();
      for (let i = 0; i < inkTriangles.length; i += 1) {
        const t = inkTriangles[i];
        const a = nodes[t.a];
        const b = nodes[t.b];
        const c = nodes[t.c];
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.lineTo(c.x, c.y);
        ctx.closePath();
      }
      ctx.fillStyle = isDark ? 'rgba(250, 249, 245, 0.022)' : 'rgba(28, 27, 24, 0.026)';
      ctx.fill();
      ctx.strokeStyle = isDark ? 'rgba(250, 249, 245, 0.055)' : 'rgba(28, 27, 24, 0.055)';
      ctx.lineWidth = 0.8;
      ctx.stroke();

      // Batched warm orange accent facets
      ctx.beginPath();
      for (let i = 0; i < warmTriangles.length; i += 1) {
        const t = warmTriangles[i];
        const a = nodes[t.a];
        const b = nodes[t.b];
        const c = nodes[t.c];
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.lineTo(c.x, c.y);
        ctx.closePath();
      }
      ctx.fillStyle = isDark ? 'rgba(255, 122, 41, 0.038)' : 'rgba(232, 93, 4, 0.032)';
      ctx.fill();
      ctx.strokeStyle = isDark ? 'rgba(255, 122, 41, 0.095)' : 'rgba(232, 93, 4, 0.072)';
      ctx.lineWidth = 0.85;
      ctx.stroke();

      if (!prefersReducedMotion) {
        rafId = window.requestAnimationFrame(draw);
      }
    };

    buildMesh();
    rafId = window.requestAnimationFrame(draw);

    let resizeTimer = 0;
    const onResize = () => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(() => {
        buildMesh();
      }, 160);
    };

    window.addEventListener('resize', onResize);
    return () => {
      window.cancelAnimationFrame(rafId);
      window.clearTimeout(resizeTimer);
      window.removeEventListener('resize', onResize);
    };
  }, []);

  return <canvas ref={canvasRef} className="low-poly-bg-canvas" aria-hidden="true" />;
}
