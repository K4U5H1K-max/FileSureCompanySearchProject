import { useEffect, useRef } from 'react';

interface DustHologramTitleProps {
  /** 0 = fully assembled in hero, 1 = fully dispersed away */
  disperseProgress: number;
  darkMode: boolean;
}

interface Particle {
  hx: number;
  hy: number;
  x: number;
  y: number;
  vx: number;
  vy: number;
  sx: number;
  sy: number;
  sDelay: number;
  invSpan: number;
  size: number;
  baseAlpha: number;
  phase: number;
  entropy: number;
  colorIdx: number;
}

const PALETTE_LIGHT = [
  '#151513', // 0 ink dark
  '#262521', // 1 ink mid
  '#45433c', // 2 ink dust
  '#e85d04', // 3 orange primary
  '#ff7a29', // 4 orange light
];

const PALETTE_DARK = [
  '#faf9f5', // 0 luminescent ivory core
  '#eae5d8', // 1 warm ivory mid
  '#cfc8b6', // 2 soft ivory dust
  '#ff7a29', // 3 glowing orange primary
  '#ffad70', // 4 glowing orange highlight
];

/**
 * High-FPS full-viewport interactive dust hologram canvas.
 * Left-aligned on desktop so the right side of the hero hosts the low-poly magnifying glass.
 */
export function DustHologramTitle({ disperseProgress, darkMode }: DustHologramTitleProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const progressRef = useRef<number>(disperseProgress);
  const darkRef = useRef<boolean>(darkMode);
  const isActiveRef = useRef<boolean>(true);
  const startLoopRef = useRef<(() => void) | null>(null);
  const glassGeoRef = useRef<{ cx: number; cy: number; outerR: number; innerR: number; active: boolean }>({
    cx: 0,
    cy: 0,
    outerR: 0,
    innerR: 0,
    active: false,
  });
  const pointerRef = useRef<{ x: number; y: number; active: boolean; vx: number; vy: number }>({
    x: -9999,
    y: -9999,
    active: false,
    vx: 0,
    vy: 0,
  });

  useEffect(() => {
    darkRef.current = darkMode;
    if (progressRef.current < 0.99 && !isActiveRef.current) {
      startLoopRef.current?.();
    }
  }, [darkMode]);

  useEffect(() => {
    const clamped = Math.min(Math.max(disperseProgress, 0), 1);
    progressRef.current = clamped;
    if (clamped < 0.99 && !isActiveRef.current) {
      startLoopRef.current?.();
    }
  }, [disperseProgress]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d', { alpha: true });
    if (!ctx) return;

    const prefersReducedMotion =
      window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    let width = 0;
    let height = 0;
    // Bucket particles by color index to minimize ctx.fillStyle changes per frame
    let buckets: Particle[][] = PALETTE_LIGHT.map(() => []);
    let rafId = 0;
    let time = 0;
    let destroyed = false;

    const buildParticles = () => {
      width = window.innerWidth;
      height = window.innerHeight;
      // DPR = 1 on particle canvas cuts fill-rate cost up to 4x on HiDPI laptops
      canvas.width = width;
      canvas.height = height;
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(1, 0, 0, 1, 0, 0);

      const off = document.createElement('canvas');
      off.width = width;
      off.height = height;
      const offCtx = off.getContext('2d', { willReadFrequently: true });
      if (!offCtx) return;

      offCtx.clearRect(0, 0, width, height);
      offCtx.textBaseline = 'middle';
      offCtx.fillStyle = '#151513';

      const isDesktop = width >= 900;
      const effectiveW = isDesktop ? Math.min(width * 0.56, 700) : Math.min(width * 0.92, 560);
      const mainSize = Math.round(Math.min(Math.max(effectiveW * 0.22, 58), 138));
      const subSize = Math.round(Math.min(Math.max(effectiveW * 0.072, 20), 46));
      const centerY = height * 0.45;
      const gapY = Math.round(mainSize * 0.65);
      const mainY = centerY - Math.round(gapY * 0.36);
      const subY = centerY + Math.round(gapY * 0.84);

      const anchorX = isDesktop
        ? Math.max(Math.floor((width - Math.min(width, 1280)) / 2) + 32, 40)
        : width / 2;

      // Line 1: FILESURE
      offCtx.textAlign = isDesktop ? 'left' : 'center';
      offCtx.font = `900 ${mainSize}px system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif`;
      offCtx.fillText('FILESURE', anchorX, mainY);

      // Orange hologram divider bar
      const dashW = Math.round(Math.min(effectiveW * 0.24, 120));
      offCtx.fillStyle = '#e85d04';
      const dashX = isDesktop ? anchorX : anchorX - dashW / 2;
      offCtx.fillRect(dashX, (mainY + subY) / 2 - 2, dashW, 5);

      // Line 2: COMPANY SEARCH with uniform tracking
      const subText = 'COMPANY SEARCH';
      const tracking = Math.max(subSize * 0.2, 4);
      offCtx.fillStyle = '#151513';
      offCtx.font = `700 ${subSize}px system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif`;

      let cursorX = anchorX;
      if (!isDesktop) {
        let totalSubW = 0;
        for (const ch of subText) totalSubW += offCtx.measureText(ch).width + tracking;
        totalSubW -= tracking;
        cursorX = anchorX - totalSubW / 2;
      }

      offCtx.textAlign = 'left';
      for (const ch of subText) {
        const w = offCtx.measureText(ch).width;
        offCtx.fillText(ch, cursorX, subY);
        cursorX += w + tracking;
      }

      // Low-poly magnifying glass on the right side of desktop hero (shares exact same hologram physics)
      let glassBounds = { left: 0, right: 0, top: 0, bottom: 0 };
      if (isDesktop) {
        const containerRight = Math.min(width - 40, anchorX + Math.min(width, 1280) - 64);
        const textRight = anchorX + effectiveW * 0.96;
        const glassCx = Math.round(textRight + (containerRight - textRight) * 0.56);
        const glassCy = Math.round(height * 0.42);
        const outerR = Math.round(Math.min(Math.max(width * 0.1, 84), 138));
        const innerR = Math.round(outerR * 0.72);
        const sides = 12;

        // Helper for polygon vertex
        const polyPt = (r: number, i: number, offset = -Math.PI / 2) => {
          const a = offset + (i * Math.PI * 2) / sides;
          return { x: glassCx + Math.cos(a) * r, y: glassCy + Math.sin(a) * r };
        };

        // Low-poly faceted lens rim (alternating ink & orange segments)
        for (let i = 0; i < sides; i += 1) {
          const o1 = polyPt(outerR, i);
          const o2 = polyPt(outerR, i + 1);
          const i1 = polyPt(innerR, i);
          const i2 = polyPt(innerR, i + 1);
          const isOrangeFacet = i === 1 || i === 2 || i === 7 || i === 8;

          offCtx.beginPath();
          offCtx.moveTo(o1.x, o1.y);
          offCtx.lineTo(o2.x, o2.y);
          offCtx.lineTo(i2.x, i2.y);
          offCtx.lineTo(i1.x, i1.y);
          offCtx.closePath();
          offCtx.fillStyle = isOrangeFacet ? '#e85d04' : '#151513';
          offCtx.fill();

          // Diagonal facet crease inside rim for low-poly look
          offCtx.beginPath();
          offCtx.moveTo(o1.x, o1.y);
          offCtx.lineTo(i2.x, i2.y);
          offCtx.strokeStyle = 'rgba(0,0,0,0)';
          offCtx.lineWidth = 2;
          offCtx.stroke();
        }

        // Subtle geometric lens triangulation wireframe inside the glass
        offCtx.strokeStyle = '#151513';
        offCtx.lineWidth = 4;
        const hubX = glassCx - innerR * 0.16;
        const hubY = glassCy - innerR * 0.18;
        for (let i = 0; i < sides; i += 2) {
          const v = polyPt(innerR * 0.94, i);
          offCtx.beginPath();
          offCtx.moveTo(hubX, hubY);
          offCtx.lineTo(v.x, v.y);
          offCtx.stroke();
        }

        // Orange glint triangle facet on upper-left lens
        const g1 = polyPt(innerR * 0.78, 9.5);
        const g2 = polyPt(innerR * 0.78, 10.6);
        const g3 = polyPt(innerR * 0.42, 10.1);
        offCtx.beginPath();
        offCtx.moveTo(g1.x, g1.y);
        offCtx.lineTo(g2.x, g2.y);
        offCtx.lineTo(g3.x, g3.y);
        offCtx.closePath();
        offCtx.fillStyle = '#e85d04';
        offCtx.fill();

        // Angled low-poly handle (45° down-right)
        const dirAngle = Math.PI * 0.25;
        const cosD = Math.cos(dirAngle);
        const sinD = Math.sin(dirAngle);
        const nx = -sinD;
        const ny = cosD;
        const collarStart = outerR - 2;
        const handleLen = Math.round(outerR * 0.96);
        const halfWStart = Math.round(outerR * 0.15);
        const halfWEnd = Math.round(outerR * 0.19);

        // Collar facet (orange accent)
        const cLen = Math.round(outerR * 0.22);
        offCtx.beginPath();
        offCtx.moveTo(glassCx + cosD * collarStart + nx * halfWStart, glassCy + sinD * collarStart + ny * halfWStart);
        offCtx.lineTo(glassCx + cosD * (collarStart + cLen) + nx * (halfWStart + 2), glassCy + sinD * (collarStart + cLen) + ny * (halfWStart + 2));
        offCtx.lineTo(glassCx + cosD * (collarStart + cLen) - nx * (halfWStart + 2), glassCy + sinD * (collarStart + cLen) - ny * (halfWStart + 2));
        offCtx.lineTo(glassCx + cosD * collarStart - nx * halfWStart, glassCy + sinD * collarStart - ny * halfWStart);
        offCtx.closePath();
        offCtx.fillStyle = '#e85d04';
        offCtx.fill();

        // Main grip body (ink)
        const gStart = collarStart + cLen + 5;
        const gEnd = collarStart + handleLen;
        offCtx.beginPath();
        offCtx.moveTo(glassCx + cosD * gStart + nx * halfWStart, glassCy + sinD * gStart + ny * halfWStart);
        offCtx.lineTo(glassCx + cosD * gEnd + nx * halfWEnd, glassCy + sinD * gEnd + ny * halfWEnd);
        offCtx.lineTo(glassCx + cosD * (gEnd + 10), glassCy + sinD * (gEnd + 10));
        offCtx.lineTo(glassCx + cosD * gEnd - nx * halfWEnd, glassCy + sinD * gEnd - ny * halfWEnd);
        offCtx.lineTo(glassCx + cosD * gStart - nx * halfWStart, glassCy + sinD * gStart - ny * halfWStart);
        offCtx.closePath();
        offCtx.fillStyle = '#151513';
        offCtx.fill();

        glassBounds = {
          left: Math.max(0, Math.floor(glassCx - outerR - 16)),
          right: Math.min(width, Math.ceil(glassCx + cosD * (gEnd + 20) + halfWEnd + 16)),
          top: Math.max(0, Math.floor(glassCy - outerR - 16)),
          bottom: Math.min(height, Math.ceil(glassCy + sinD * (gEnd + 20) + halfWEnd + 16)),
        };

        glassGeoRef.current = {
          cx: glassCx,
          cy: glassCy,
          outerR,
          innerR,
          active: true,
        };
      } else {
        glassGeoRef.current.active = false;
      }

      const imageData = offCtx.getImageData(0, 0, width, height);
      const data = imageData.data;

      // Tighter step = much denser, crisper, unmistakably readable dust hologram letters
      const step = 3;
      const scanTop = Math.max(0, Math.floor(centerY - mainSize * 1.15));
      const scanBottom = Math.min(height, Math.ceil(centerY + mainSize * 1.15));
      const scanRight = isDesktop ? Math.min(width, Math.ceil(anchorX + effectiveW + 140)) : width;
      const scanLeft = isDesktop ? Math.max(0, Math.floor(anchorX - 20)) : 0;

      const nextBuckets: Particle[][] = PALETTE_LIGHT.map(() => []);
      const originX = isDesktop ? anchorX + effectiveW * 0.45 : width / 2;

      const pushSampledRegion = (
        rLeft: number,
        rRight: number,
        rTop: number,
        rBottom: number,
        rStep: number,
        rOriginX: number,
        rOriginY: number,
        grainBase: number
      ) => {
        for (let y = rTop; y < rBottom; y += rStep) {
          const rowOffset = y * width;
          for (let x = rLeft; x < rRight; x += rStep) {
            const idx = (rowOffset + x) * 4;
            if (data[idx + 3] < 105) continue;

            const isOrangePixel = data[idx] > 150;
            const isAccent = isOrangePixel || Math.random() < 0.2;
            const colorIdx = isAccent
              ? 3 + (Math.random() < 0.35 ? 1 : 0)
              : Math.floor(Math.random() * 2);

            const hx = x + (Math.random() - 0.5) * 1.2;
            const hy = y + (Math.random() - 0.5) * 1.2;

            const dx = hx - rOriginX;
            const dy = hy - rOriginY;
            const angle = Math.atan2(dy, dx) + (Math.random() - 0.5) * 1.25;
            const scatterForce = 280 + Math.random() * 580;
            const sDelay = Math.random() * 0.2;

            nextBuckets[colorIdx].push({
              hx,
              hy,
              x: hx,
              y: hy,
              vx: 0,
              vy: 0,
              sx: Math.cos(angle) * scatterForce,
              sy: Math.sin(angle) * scatterForce - (70 + Math.random() * 200),
              sDelay,
              invSpan: 1 / (1 - sDelay),
              size: isAccent ? grainBase + 0.3 + Math.random() * 1.3 : grainBase + Math.random() * 1.2,
              baseAlpha: isAccent ? 0.92 : 0.88,
              phase: Math.random() * 6.283,
              entropy: 0.7 + Math.random() * 1.25,
              colorIdx,
            });
          }
        }
      };

      // Sample typography densely for sharp readability
      pushSampledRegion(scanLeft, scanRight, scanTop, scanBottom, step, originX, centerY, 2.9);

      // Sample low-poly magnifying glass right into the exact same buckets
      if (isDesktop && glassBounds.right > glassBounds.left) {
        const gOriginX = (glassBounds.left + glassBounds.right) * 0.5;
        const gOriginY = (glassBounds.top + glassBounds.bottom) * 0.5;
        pushSampledRegion(
          glassBounds.left,
          glassBounds.right,
          glassBounds.top,
          glassBounds.bottom,
          5,
          gOriginX,
          gOriginY,
          3.4
        );
      }

      // Sparse ambient floating dust motes
      const ambientCount = 55;
      for (let i = 0; i < ambientCount; i += 1) {
        const hx = Math.random() * (isDesktop ? width * 0.65 : width);
        const hy = Math.random() * height;
        const isAccent = Math.random() < 0.45;
        const colorIdx = isAccent ? 3 : 2;
        const angle = Math.random() * 6.283;
        const scatterForce = 180 + Math.random() * 320;
        const sDelay = Math.random() * 0.2;

        nextBuckets[colorIdx].push({
          hx,
          hy,
          x: hx,
          y: hy,
          vx: 0,
          vy: 0,
          sx: Math.cos(angle) * scatterForce,
          sy: Math.sin(angle) * scatterForce - 80,
          sDelay,
          invSpan: 1 / (1 - sDelay),
          size: 2.0 + Math.random() * 1.6,
          baseAlpha: 0.26,
          phase: Math.random() * 6.283,
          entropy: 0.85,
          colorIdx,
        });
      }

      buckets = nextBuckets;
    };

    const drawFrame = () => {
      if (destroyed) return;
      const pGlobal = progressRef.current;

      // Stop animation loop completely when hero hologram is fully dispersed off-screen
      if (pGlobal >= 0.99) {
        ctx.clearRect(0, 0, width, height);
        isActiveRef.current = false;
        rafId = 0;
        return;
      }

      time += 0.03;
      const pointer = pointerRef.current;
      const hasPointer = !prefersReducedMotion && pointer.active && pGlobal < 0.55;
      const px = pointer.x;
      const py = pointer.y;
      const pvx = pointer.vx;
      const pvy = pointer.vy;
      const pointerSpeedSq = pvx * pvx + pvy * pvy;
      const speedBonus = pointerSpeedSq > 1 ? Math.min(Math.sqrt(pointerSpeedSq) * 0.3, 14) : 0;

      const repelRadius = 112;
      const repelRadiusSq = repelRadius * repelRadius;
      const invRepel = 1 / repelRadius;

      const isDark = darkRef.current;
      const palette = isDark ? PALETTE_DARK : PALETTE_LIGHT;

      ctx.clearRect(0, 0, width, height);

      // Dark mode: low-poly luminescent ivory light streaming from the top edge of the lens
      // angled diagonally from right-mid-top down toward the left-bottom of the hero section.
      const g = glassGeoRef.current;
      if (isDark && g.active && pGlobal < 0.85) {
        const beamFade = Math.max(0, 1 - pGlobal / 0.85);
        const flicker = 0.93 + 0.07 * Math.sin(time * 2.1);

        // Anchor the top edge cleanly along the upper rim of the magnifying glass lens
        const topLx = g.cx - g.innerR * 0.72;
        const topLy = g.cy - g.innerR * 0.78;
        const topRx = g.cx + g.innerR * 0.62;
        const topRy = g.cy - g.innerR * 0.42;
        const topMx = (topLx + topRx) * 0.5;
        const topMy = (topLy + topRy) * 0.5;

        // Sweep diagonally down-left across the bottom of the hero viewport
        const botY = height + 24;
        const botLx = Math.max(-80, g.cx - g.outerR * 4.4);
        const botRx = g.cx - g.outerR * 0.35;

        const tMid = 0.48;
        const midLx = topLx + (botLx - topLx) * tMid;
        const midLy = topLy + (botY - topLy) * tMid;
        const midRx = topRx + (botRx - topRx) * tMid;
        const midRy = topRy + (botY - topRy) * tMid;
        const midMx = (midLx + midRx) * 0.5 + Math.sin(time * 0.65) * 14;
        const midMy = (midLy + midRy) * 0.5;

        // Diagonal gradient starts softly at 0 inside upper rim, peaks across lens, fades at bottom
        const diagGrad = ctx.createLinearGradient(topMx, topMy, (botLx + botRx) * 0.5, botY);
        diagGrad.addColorStop(0, 'rgba(250, 249, 245, 0)');
        diagGrad.addColorStop(0.14, `rgba(250, 249, 245, ${(0.17 * beamFade * flicker).toFixed(3)})`);
        diagGrad.addColorStop(0.5, `rgba(250, 249, 245, ${(0.085 * beamFade * flicker).toFixed(3)})`);
        diagGrad.addColorStop(1, `rgba(250, 249, 245, ${(0.015 * beamFade).toFixed(3)})`);

        // Facet 1: upper-left diagonal shard (smooth start from upper lens rim)
        ctx.beginPath();
        ctx.moveTo(topLx, topLy);
        ctx.lineTo(topMx, topMy);
        ctx.lineTo(midMx, midMy);
        ctx.lineTo(midLx, midLy);
        ctx.closePath();
        ctx.fillStyle = diagGrad;
        ctx.fill();

        // Facet 2: upper-right diagonal shard
        ctx.beginPath();
        ctx.moveTo(topMx, topMy);
        ctx.lineTo(topRx, topRy);
        ctx.lineTo(midRx, midRy);
        ctx.lineTo(midMx, midMy);
        ctx.closePath();
        ctx.fillStyle = diagGrad;
        ctx.fill();

        // Facet 3: subtle bright inner-lens crease highlight
        ctx.beginPath();
        ctx.moveTo(topMx, topMy);
        ctx.lineTo(topRx, topRy);
        ctx.lineTo(midMx, midMy);
        ctx.closePath();
        ctx.fillStyle = `rgba(250, 249, 245, ${(0.045 * beamFade * flicker).toFixed(3)})`;
        ctx.fill();

        // Facet 4: lower-left shard reaching toward bottom-left
        ctx.beginPath();
        ctx.moveTo(midLx, midLy);
        ctx.lineTo(midMx, midMy);
        ctx.lineTo(botLx, botY);
        ctx.closePath();
        ctx.fillStyle = `rgba(250, 249, 245, ${(0.05 * beamFade * flicker).toFixed(3)})`;
        ctx.fill();

        // Facet 5: lower-center shard
        ctx.beginPath();
        ctx.moveTo(midMx, midMy);
        ctx.lineTo(botRx, botY);
        ctx.lineTo(botLx, botY);
        ctx.closePath();
        ctx.fillStyle = `rgba(250, 249, 245, ${(0.065 * beamFade * flicker).toFixed(3)})`;
        ctx.fill();

        // Facet 6: lower-right warm-ivory shard
        ctx.beginPath();
        ctx.moveTo(midMx, midMy);
        ctx.lineTo(midRx, midRy);
        ctx.lineTo(botRx, botY);
        ctx.closePath();
        ctx.fillStyle = `rgba(255, 224, 194, ${(0.04 * beamFade * flicker).toFixed(3)})`;
        ctx.fill();

        // Soft low-poly wireframe edge lines fading smoothly from the upper rim
        const edgeGrad = ctx.createLinearGradient(topMx, topMy, (botLx + botRx) * 0.5, botY);
        edgeGrad.addColorStop(0, 'rgba(250, 249, 245, 0)');
        edgeGrad.addColorStop(0.2, `rgba(250, 249, 245, ${(0.13 * beamFade * flicker).toFixed(3)})`);
        edgeGrad.addColorStop(0.85, `rgba(250, 249, 245, ${(0.04 * beamFade).toFixed(3)})`);
        edgeGrad.addColorStop(1, 'rgba(250, 249, 245, 0)');

        ctx.beginPath();
        ctx.moveTo(topLx, topLy);
        ctx.lineTo(botLx, botY);
        ctx.moveTo(topRx, topRy);
        ctx.lineTo(botRx, botY);
        ctx.moveTo(topMx, topMy);
        ctx.lineTo(midMx, midMy);
        ctx.lineTo(botLx, botY);
        ctx.moveTo(midMx, midMy);
        ctx.lineTo(botRx, botY);
        ctx.moveTo(midLx, midLy);
        ctx.lineTo(midRx, midRy);
        ctx.strokeStyle = edgeGrad;
        ctx.lineWidth = 0.9;
        ctx.stroke();

        // Soft ambient ivory light pool along the bottom-left floor
        const poolCx = (botLx + botRx) * 0.5;
        const poolR = Math.max((botRx - botLx) * 0.72, 180);
        const poolGrad = ctx.createRadialGradient(poolCx, height - 8, 12, poolCx, height - 8, poolR);
        poolGrad.addColorStop(0, `rgba(250, 249, 245, ${(0.11 * beamFade * flicker).toFixed(3)})`);
        poolGrad.addColorStop(1, 'rgba(250, 249, 245, 0)');
        ctx.fillStyle = poolGrad;
        ctx.fillRect(poolCx - poolR, height - 150, poolR * 2, 160);
      }

      // Subtle hologram scanline sweep
      if (pGlobal < 0.6) {
        ctx.globalAlpha = (1 - pGlobal * 1.66) * (isDark ? 0.06 : 0.04);
        ctx.fillStyle = isDark ? '#ff9452' : '#e85d04';
        const sweepY = ((time * 52) % (height + 100)) - 50;
        ctx.fillRect(0, sweepY, width, 20);
      }

      const spring = 0.075;
      const damping = 0.8;

      for (let b = 0; b < buckets.length; b += 1) {
        const list = buckets[b];
        if (list.length === 0) continue;

        ctx.fillStyle = palette[b];
        // Slightly luminescent alpha boost in dark mode
        const globalAlpha = isDark ? (b >= 3 ? 0.96 : 0.92) : b >= 3 ? 0.88 : 0.8;
        ctx.globalAlpha = Math.max(0, globalAlpha * (1 - pGlobal * pGlobal));

        for (let i = 0; i < list.length; i += 1) {
          const pt = list[i];

          let localT = (pGlobal - pt.sDelay) * pt.invSpan;
          if (localT < 0) localT = 0;
          else if (localT > 1) localT = 1;
          const eased = localT * localT * (3 - 2 * localT);

          // Lightweight breathing float
          const floatX = Math.sin(time + pt.phase) * (1.0 + eased * 4.0);
          const floatY = Math.cos(time * 0.8 + pt.phase) * (1.0 + eased * 4.0);

          const tx = pt.hx + pt.sx * eased + floatX;
          const ty = pt.hy + pt.sy * eased + floatY;

          if (hasPointer) {
            const dx = pt.x - px;
            const dy = pt.y - py;
            const distSq = dx * dx + dy * dy;
            if (distSq < repelRadiusSq && distSq > 1) {
              const dist = Math.sqrt(distSq);
              const force = 1 - dist * invRepel;
              const nx = dx / dist;
              const ny = dy / dist;
              const burst = force * force * (15 + speedBonus) * pt.entropy;
              // Fast chaotic swirl without heavy trig per particle
              const rand = (Math.random() - 0.5) * 1.1;
              const swirl = (Math.random() - 0.5) * 8.0 * force;
              pt.vx += (nx - ny * rand) * burst + pvx * force * 0.22 + swirl;
              pt.vy += (ny + nx * rand) * burst + pvy * force * 0.22 - swirl;
            }
          }

          pt.vx = (pt.vx + (tx - pt.x) * spring) * damping;
          pt.vy = (pt.vy + (ty - pt.y) * spring) * damping;
          pt.x += pt.vx;
          pt.y += pt.vy;

          // Cull off-screen particles during dispersal
          if (pt.x < -10 || pt.x > width + 10 || pt.y < -10 || pt.y > height + 10) {
            continue;
          }

          const sz = pt.size + eased * 1.2;
          const half = sz * 0.5;
          ctx.fillRect(pt.x - half, pt.y - half, sz, sz);
        }
      }

      pointer.vx *= 0.78;
      pointer.vy *= 0.78;
      ctx.globalAlpha = 1;

      rafId = window.requestAnimationFrame(drawFrame);
    };

    const startLoop = () => {
      if (destroyed || isActiveRef.current) return;
      isActiveRef.current = true;
      rafId = window.requestAnimationFrame(drawFrame);
    };
    startLoopRef.current = startLoop;

    const handlePointerMove = (e: PointerEvent) => {
      const nx = e.clientX;
      const ny = e.clientY;
      if (pointerRef.current.active) {
        pointerRef.current.vx = nx - pointerRef.current.x;
        pointerRef.current.vy = ny - pointerRef.current.y;
      }
      pointerRef.current.x = nx;
      pointerRef.current.y = ny;
      pointerRef.current.active = true;
    };

    const handlePointerLeave = () => {
      pointerRef.current.active = false;
      pointerRef.current.x = -9999;
      pointerRef.current.y = -9999;
    };

    buildParticles();
    isActiveRef.current = true;
    rafId = window.requestAnimationFrame(drawFrame);

    let resizeTimer = 0;
    const onResize = () => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(() => {
        buildParticles();
        if (progressRef.current < 0.99) startLoop();
      }, 160);
    };

    window.addEventListener('resize', onResize);
    window.addEventListener('pointermove', handlePointerMove, { passive: true });
    window.addEventListener('pointerdown', handlePointerMove, { passive: true });
    window.addEventListener('pointercancel', handlePointerLeave);
    document.addEventListener('mouseleave', handlePointerLeave);

    return () => {
      destroyed = true;
      isActiveRef.current = false;
      window.cancelAnimationFrame(rafId);
      window.clearTimeout(resizeTimer);
      window.removeEventListener('resize', onResize);
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerdown', handlePointerMove);
      window.removeEventListener('pointercancel', handlePointerLeave);
      document.removeEventListener('mouseleave', handlePointerLeave);
    };
  }, []);

  return (
    <canvas
      ref={canvasRef}
      className="hologram-fullscreen-canvas"
      aria-hidden="true"
    />
  );
}
