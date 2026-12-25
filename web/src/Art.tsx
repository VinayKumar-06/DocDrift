import { useEffect, useRef, useState } from "react";
import { Axis3D, RotateCcw, Pause, Play } from "lucide-react";

const clamp = (n: number, min = 0, max = 1) => Math.min(max, Math.max(min, n));
const ease = (n: number) => clamp(n) ** 2 * (3 - 2 * clamp(n));

// A lightweight perspective assembly also serves as the non-WebGL renderer.
function MechanicalFallback() {
  return (
    <div className="fallback" aria-hidden>
      <div className="fallback-unit">
        <div className="fallback-base" />
        <div className="fallback-core" />
        <div className="fallback-cap">
          <span>&lt;/&gt;</span>
        </div>
      </div>
    </div>
  );
}

export function Art() {
  const canvas = useRef<HTMLCanvasElement>(null),
    stage = useRef<HTMLDivElement>(null);
  const [loaded, ready] = useState(false),
    [paused, pause] = useState(false);
  const motion = useRef({
    paused: false,
    turn: 0,
    pitch: 0,
    px: 0,
    py: 0,
    drag: false,
    start: 0,
    y: 0,
  });
  const state = motion.current;
  const reset = () => {
    state.pitch = state.turn = state.px = state.py = 0;
  };
  useEffect(() => {
    const c = canvas.current!,
      el = stage.current!,
      control = motion.current;
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    let active = true,
      frame = 0,
      visible = true,
      dirty = true;
    let view: ReturnType<typeof import("./engine3d").makeUnit> | undefined;
    let last = performance.now(),
      clock = 0,
      currentYaw = -0.644,
      currentPitch = 0.042,
      spread = 0.61,
      shift = 0,
      roll = -0.055,
      progress = 0,
      scrollTime = 0;
    function size() {
      if (!active) return;
      const r = c.getBoundingClientRect();
      if (r.width && r.height) view?.resize(r.width, r.height);
      dirty = true;
    }
    const resize = new ResizeObserver(size);
    resize.observe(c);
    const enter = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      dirty = true;
    });
    enter.observe(el);
    function scroll() {
      const shell = el.closest(".story")!,
        bounds = shell.getBoundingClientRect();
      const mobile = innerWidth < 960;
      const offset = parseFloat(
        getComputedStyle(document.documentElement).getPropertyValue("--header"),
      );
      progress = mobile
        ? clamp(
            (offset - bounds.top) /
              Math.max(280, el.offsetTop + el.offsetHeight * 0.58 - offset),
          ) * 2
        : clamp((offset - bounds.top) / (bounds.height / 3), 0, 2);
      scrollTime = performance.now();
      dirty = true;
    }
    function change() {
      control.paused =
        media.matches || localStorage.getItem("dd-motion") === "paused";
      pause(control.paused);
      dirty = true;
    }
    function onVisibility() {
      dirty = true;
      last = performance.now();
    }
    change();
    scroll();
    const update = () => {
      scroll();
      size();
    };
    window.addEventListener("scroll", scroll, { passive: true });
    window.addEventListener("resize", update);
    document.addEventListener("visibilitychange", onVisibility);
    media.addEventListener("change", change);
    let oldState = "",
      previousPause = control.paused,
      freezeYaw = currentYaw,
      freezePitch = currentPitch;
    function draw(now: number) {
      if (!active) return;
      frame = requestAnimationFrame(draw);
      if (!visible || document.hidden) return;
      const dt = Math.min(0.06, (now - last) / 1000);
      if (dt < (control.drag || now - scrollTime < 380 ? 0.011 : 0.022)) return;
      last = now;
      const rest = control.paused;
      if (rest && !previousPause) {
        freezeYaw = currentYaw - control.turn;
        freezePitch = currentPitch - control.pitch;
      }
      previousPause = rest;
      const t = progress;
      if (!rest) clock += dt;
      const a = ease(t),
        b = ease(t - 1);
      const yaw =
        control.turn +
        (rest
          ? freezeYaw
          : -0.644 +
            a * 1.44 -
            b * 1.29 +
            control.px * 0.18 +
            Math.sin(clock * 0.48) * 0.045);
      const pitch = clamp(
        control.pitch +
          (rest
            ? freezePitch
            : 0.043 - 0.292 * a + 0.48 * b + control.py * 0.13),
        -0.37,
        0.7,
      );
      const gap = rest
        ? spread
        : 0.61 +
          0.34 * a -
          0.9 * b +
          Math.sin(clock * 1.15) * (0.042 - 0.024 * b);
      const y = rest ? shift : Math.sin(clock * 1.1) * 0.065;
      const factor = media.matches
        ? 1
        : 1 - Math.exp(-dt * (control.drag ? 26 : 9));
      currentYaw += (yaw - currentYaw) * factor;
      currentPitch += (pitch - currentPitch) * factor;
      spread += (gap - spread) * factor;
      shift += (y - shift) * factor;
      if (!rest) roll += (-0.055 + 0.17 * a - 0.14 * b - roll) * factor;
      const next = [currentYaw, currentPitch, spread, shift, roll]
        .map((k) => k.toFixed(4))
        .join(" ");
      if (!dirty && oldState === next) return;
      dirty = false;
      oldState = next;
      if (view) view.draw(currentYaw, currentPitch, spread, shift, roll);
      else {
        el.style.setProperty("--turn", currentYaw + "rad");
        el.style.setProperty("--tilt", 1 - currentPitch + "rad");
        el.style.setProperty(
          "--gap",
          (spread + 0.5) * 0.27 * c.clientWidth + "px",
        );
      }
    }
    const lost = (e: Event) => {
      e.preventDefault();
      ready(false);
      view?.dispose();
      view = undefined;
      dirty = true;
    };
    c.addEventListener("webglcontextlost", lost);
    if (
      c.getContext("webgl2", {
        alpha: true,
        antialias: true,
        powerPreference: "low-power",
      })
    )
      import("./engine3d")
        .then(({ makeUnit }) => {
          if (!active) return;
          view = makeUnit(c);
          size();
          view.draw(currentYaw, currentPitch, spread, 0, -0.055);
          ready(true);
        })
        .catch(() => {
          view?.dispose();
          view = undefined;
          dirty = true;
        });
    frame = requestAnimationFrame(draw);
    return () => {
      active = false;
      cancelAnimationFrame(frame);
      resize.disconnect();
      enter.disconnect();
      window.removeEventListener("scroll", scroll);
      window.removeEventListener("resize", update);
      document.removeEventListener("visibilitychange", onVisibility);
      media.removeEventListener("change", change);
      c.removeEventListener("webglcontextlost", lost);
      view?.dispose();
    };
  }, []);
  return (
    <div className="machine" ref={stage}>
      <div className="machine-grid" aria-hidden />
      <div className="marks" aria-hidden>
        <i />
        <i />
        <i />
        <i />
      </div>
      <div
        className="turntable"
        role="group"
        tabIndex={0}
        aria-label="3D DocDrift assembly. Drag or use arrow keys to rotate. Press Home to reset."
        onKeyDown={(e) => {
          if (
            ![
              "ArrowLeft",
              "ArrowRight",
              "ArrowUp",
              "ArrowDown",
              "Home",
            ].includes(e.key)
          )
            return;
          e.preventDefault();
          if (e.key === "Home") reset();
          if (e.key === "ArrowLeft") state.turn -= 0.28;
          if (e.key === "ArrowRight") state.turn += 0.28;
          if (e.key === "ArrowDown")
            state.pitch = clamp(state.pitch + 0.1, -0.35, 0.57);
          if (e.key === "ArrowUp")
            state.pitch = clamp(state.pitch - 0.1, -0.35, 0.57);
        }}
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          state.drag = true;
          state.start = e.clientX;
          state.y = e.clientY;
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          if (state.drag) {
            state.turn += (e.clientX - state.start) * 0.009;
            if (e.pointerType !== "touch")
              state.pitch = clamp(
                state.pitch + (e.clientY - state.y) * 0.005,
                -0.35,
                0.57,
              );
            state.start = e.clientX;
            state.y = e.clientY;
          } else if (e.pointerType === "mouse") {
            state.px = (e.clientX - r.left) / r.width - 0.5;
            state.py = (e.clientY - r.top) / r.height - 0.5;
          }
        }}
        onLostPointerCapture={() => {
          state.drag = false;
        }}
        onPointerLeave={() => {
          state.px = state.py = 0;
        }}
      >
        {!loaded && <MechanicalFallback />}
        <canvas
          aria-hidden
          ref={canvas}
          style={{ visibility: loaded ? "visible" : "hidden" }}
        />
      </div>
      <div className="machine-tools">
        <span>
          <Axis3D /> Drag to rotate
        </span>
        <button
          aria-label="Reset rotation"
          title="Reset rotation"
          onClick={reset}
        >
          <RotateCcw />
        </button>
        <button
          title={paused ? "Play motion" : "Pause motion"}
          aria-label={paused ? "Play motion" : "Pause motion"}
          onClick={() => {
            state.paused = !state.paused;
            localStorage.setItem(
              "dd-motion",
              state.paused ? "paused" : "playing",
            );
            pause(state.paused);
          }}
        >
          {paused ? <Play /> : <Pause />}
        </button>
      </div>
    </div>
  );
}
