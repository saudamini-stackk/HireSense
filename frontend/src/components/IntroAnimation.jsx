import { useEffect, useRef, useState } from 'react';
import Logo from './Logo';

const SCULPTURE_SRC = '/assets/sculpture-clean.png';

function smooth(k) {
  return k * k * (3 - 2 * k);
}

function clamp(v) {
  return Math.max(0, Math.min(1, v));
}

export default function IntroAnimation({ replayCount, onComplete }) {
  const canvasRef = useRef(null);
  const logoRef = useRef(null);
  const rafRef = useRef(0);
  const tokenRef = useRef(0);
  const hideTimerRef = useRef(null);

  const [hidden, setHidden] = useState(() => {
    try {
      return Boolean(sessionStorage.getItem('hiresense-intro'));
    } catch {
      return false;
    }
  });
  const [fading, setFading] = useState(false);

  const finishIntro = () => {
    tokenRef.current += 1;
    cancelAnimationFrame(rafRef.current);
    setFading(true);
    try {
      sessionStorage.setItem('hiresense-intro', '1');
    } catch {
      // Ignore storage failures in restricted contexts
    }
    clearTimeout(hideTimerRef.current);
    hideTimerRef.current = setTimeout(() => {
      setHidden(true);
      onComplete?.();
    }, 680);
  };

  useEffect(() => {
    const isReplay = replayCount > 0;
    let alreadyPlayed = false;
    try {
      alreadyPlayed = Boolean(sessionStorage.getItem('hiresense-intro'));
    } catch {
      alreadyPlayed = false;
    }

    if (!isReplay) {
      if (alreadyPlayed) {
        setHidden(true);
        return;
      }
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        setHidden(true);
        return;
      }
    }

    clearTimeout(hideTimerRef.current);
    tokenRef.current += 1;
    const currentToken = tokenRef.current;
    cancelAnimationFrame(rafRef.current);

    setHidden(false);
    setFading(false);

    if (logoRef.current) {
      logoRef.current.style.opacity = '0';
      logoRef.current.style.transform = 'translateY(9px)';
    }

    const source = new Image();
    source.src = SCULPTURE_SRC;

    const runAnimation = () => {
      if (currentToken !== tokenRef.current) return;
      const canvas = canvasRef.current;
      const introLogo = logoRef.current;
      if (!canvas || !introLogo) return;

      const ctx = canvas.getContext('2d');
      const w = window.innerWidth;
      const h = window.innerHeight;
      const d = Math.min(window.devicePixelRatio || 1, 1.75);
      const iw = source.naturalWidth;
      const ih = source.naturalHeight;

      canvas.width = Math.round(w * d);
      canvas.height = Math.round(h * d);
      ctx.setTransform(d, 0, 0, d, 0, 0);

      const s = Math.min((w * 0.94) / iw, (h * 0.92) / ih);
      const dw = iw * s;
      const dh = ih * s;
      const ox = (w - dw) / 2;
      const oy = (h - dh) / 2;

      const tmp = document.createElement('canvas');
      tmp.width = iw;
      tmp.height = ih;
      const tctx = tmp.getContext('2d', { willReadFrequently: true });
      tctx.drawImage(source, 0, 0);
      const pixel = tctx.getImageData(0, 0, iw, ih).data;

      // Deterministic PRNG preserves the exact tile scatter pattern
      let seed = 37;
      const rand = () => {
        seed = (seed * 16807) % 2147483647;
        return seed / 2147483647;
      };

      const tiles = [];
      const size = Math.max(27, Math.round(iw / 50));

      for (let y = 0; y < ih; y += size) {
        for (let x = 0; x < iw; x += size) {
          let dark = 0;
          let n = 0;
          for (let yy = y; yy < Math.min(y + size, ih); yy += 6) {
            for (let xx = x; xx < Math.min(x + size, iw); xx += 6) {
              const k = (yy * iw + xx) * 4;
              dark += (pixel[k] + pixel[k + 1] + pixel[k + 2]) / 3 < 218 ? 1 : 0;
              n += 1;
            }
          }
          if (dark / n < 0.065) continue;

          const tw = Math.min(size, iw - x);
          const th = Math.min(size, ih - y);
          const cx = x + tw / 2;
          const cy = y + th / 2;
          const ang = rand() * Math.PI * 2;
          const dist = (0.28 + rand() * 0.58) * Math.min(w, h);

          tiles.push({
            x,
            y,
            tw,
            th,
            cx,
            cy,
            dx: Math.cos(ang) * dist,
            dy: Math.sin(ang) * dist,
            rot: (rand() - 0.5) * 3.2,
            delay: rand() * 0.5,
          });
        }
      }

      const start = performance.now();

      const tick = (now) => {
        if (currentToken !== tokenRef.current) return;
        const t = (now - start) / 1000;

        ctx.fillStyle = '#f5f3ef';
        ctx.fillRect(0, 0, w, h);

        const stable = smooth(clamp((t - 1.8) / 0.45));
        if (stable < 0.999) {
          ctx.globalAlpha = 1 - stable;
          for (const p of tiles) {
            const k = clamp((t - 0.05 - p.delay) / 1.65);
            const e = 1 - Math.pow(1 - k, 3);
            const alpha = smooth(clamp(k * 3));
            if (alpha <= 0) continue;

            const px = ox + p.cx * s + p.dx * (1 - e);
            const py = oy + p.cy * s + p.dy * (1 - e);
            const z = 0.6 + 0.4 * e;

            ctx.save();
            ctx.globalAlpha = alpha * (1 - stable);
            ctx.translate(px, py);
            ctx.rotate(p.rot * (1 - e));
            ctx.drawImage(
              source,
              p.x,
              p.y,
              p.tw,
              p.th,
              (-p.tw * s * z) / 2,
              (-p.th * s * z) / 2,
              p.tw * s * z + 0.35,
              p.th * s * z + 0.35
            );
            ctx.restore();
          }
        }

        if (stable > 0) {
          ctx.globalAlpha = stable;
          ctx.drawImage(source, ox, oy, dw, dh);
          ctx.globalAlpha = 1;
        }

        const reveal = smooth(clamp((t - 2.25) / 0.85));
        introLogo.style.opacity = String(reveal);
        introLogo.style.transform = `translateY(${(1 - reveal) * 9}px)`;

        if (t < 3.9) {
          rafRef.current = requestAnimationFrame(tick);
        } else {
          finishIntro();
        }
      };

      rafRef.current = requestAnimationFrame(tick);
    };

    const handleError = () => {
      if (currentToken === tokenRef.current) finishIntro();
    };

    if (source.complete && source.naturalWidth) {
      runAnimation();
    } else {
      source.addEventListener('load', runAnimation, { once: true });
      source.addEventListener('error', handleError, { once: true });
    }

    const fallbackTimer = setTimeout(() => {
      if (currentToken === tokenRef.current && !source.naturalWidth) {
        finishIntro();
      }
    }, 3500);

    return () => {
      tokenRef.current += 1;
      cancelAnimationFrame(rafRef.current);
      clearTimeout(fallbackTimer);
      clearTimeout(hideTimerRef.current);
      source.removeEventListener('load', runAnimation);
      source.removeEventListener('error', handleError);
    };
  }, [replayCount]);

  return (
    <div
      className={`intro${fading ? ' hide' : ''}`}
      id="intro"
      role="presentation"
      hidden={hidden}
    >
      <canvas ref={canvasRef} id="introCanvas" />
      <div className="intro-logo" ref={logoRef} id="introLogo">
        <Logo useWordmark={false} />
        <div className="tag">APPLICANT TRACKING SYSTEM</div>
      </div>
      <button type="button" className="skip-intro" onClick={finishIntro}>
        Skip intro
      </button>
    </div>
  );
}
