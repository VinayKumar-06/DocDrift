import * as T from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

// Studio cards reflected in machined faces. The scene has no external textures.
function studio() {
  const data = new Float32Array(256 * 128 * 4);
  for (let y = 0; y < 128; y++)
    for (let x = 0; x < 256; x++) {
      const t = y / 128,
        s = x / 256;
      let v = 0.027 + t ** 4 * 0.8;
      if (
        (s > 0.02 && s < 0.2 && t > 0.32 && t < 0.73) ||
        (s > 0.46 && s < 0.57 && t > 0.04 && t < 0.8)
      )
        v = 3.6;
      if (
        (s > 0.255 && s < 0.265) ||
        (s > 0.68 && s < 0.705) ||
        (s > 0.91 && s < 0.94)
      )
        v = 5.6;
      if (t > 0.81 && s > 0.3) v = 1.5;
      if (t > 0.965) v = 0.09;
      data.set([v * 0.935, v * 0.965, v, 1], (y * 256 + x) * 4);
    }
  const texture = new T.DataTexture(data, 256, 128, T.RGBAFormat, T.FloatType);
  texture.mapping = T.EquirectangularReflectionMapping;
  texture.needsUpdate = true;
  return texture;
}
function artwork(side: "face" | "board" | "optic" | "grain") {
  const canvas = document.createElement("canvas");
  const n = (canvas.width = canvas.height = 1024);
  const g = canvas.getContext("2d")!;
  const line = (
    x: number,
    y: number,
    u: number,
    v: number,
    w: number,
    color: string,
  ) => {
    g.lineWidth = w;
    g.strokeStyle = color;
    g.beginPath();
    g.moveTo(x, y);
    g.lineTo(u, v);
    g.stroke();
  };
  const rect = (p: number, r: number, color: string, w: number) => {
    g.beginPath();
    g.roundRect(p, p, n - 2 * p, n - 2 * p, r);
    g.lineWidth = w;
    g.strokeStyle = color;
    g.stroke();
  };
  let seed = 3725;
  const noise = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  if (side === "grain") {
    g.fillStyle = "#eee";
    g.fillRect(0, 0, n, n);
    for (let i = 0; i < 19000; i++) {
      const x = noise() * n,
        y = noise() * n;
      line(
        x,
        y,
        x + noise() * 260,
        y,
        0.8,
        "rgba(22,22,22," + noise() * 0.13 + ")",
      );
    }
  } else if (side === "face") {
    const dark = "#202327";
    g.fillStyle = dark;
    g.font = "bold 25px monospace";
    g.fillText("DD / 01", 145, 112);
    g.font = "bold 22px monospace";
    g.fillText("README", 790, 111);
    rect(38, 52, "#616660", 2);
    for (let i = 0; i < 34; i++) {
      const x = 147 + i * 5;
      line(x, 898, x, 938, i % 5 ? 1 : 4, dark);
    }
    for (let i = 0; i < 3; i++) {
      const x = 810 + i * 28;
      line(x, 932, x + 18, 900, 15, dark);
    }
    g.font = "bold 18px monospace";
    g.fillText("DOC DRIFT    /    SYNC UNIT", 384, 926);
    for (const x of [100, 924])
      for (const y of [245, 779]) {
        line(x - 10, y, x + 10, y, 2, dark);
        line(x, y - 10, x, y + 10, 2, dark);
      }
  } else {
    const optic = side === "optic";
    g.fillStyle = optic ? "#bbff38" : "#151818";
    g.fillRect(0, 0, n, n);
    for (let i = 0; i < 12; i++)
      rect(
        12 + i * 7,
        56 - i * 2,
        optic ? (i % 2 ? "#ecff97" : "#8acf14") : "#303334",
        3,
      );
    for (let i = 0; i < 4; i++) {
      for (let j = 0; j < 33; j++) {
        const x = 160 + j * 22;
        line(x, 105, x, 135, j % 4 ? 6 : 13, optic ? "#537f0a" : "#bdc0a3");
        const y = 135 + noise() * 225;
        line(x, 135, x, y, 3, optic ? "#92c514" : "#4a4d49");
        line(x, y, x + 36, y + 36, 3, optic ? "#92c514" : "#4a4d49");
      }
      g.translate(1024, 0);
      g.rotate(Math.PI / 2);
    }
    const shade = g.createRadialGradient(500, 500, 80, 500, 500, 560);
    shade.addColorStop(0, "rgba(0,0,0,.9)");
    shade.addColorStop(0.62, "rgba(0,0,0,.58)");
    shade.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = shade;
    g.fillRect(0, 0, n, n);
  }
  const tex = new T.CanvasTexture(canvas);
  tex.colorSpace = T.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}
type Material = T.Material;
function slab(width: number, h: number, r: number, b: number) {
  const shape = new T.Shape(),
    s = width / 2 - b;
  shape.moveTo(-s + r, -s);
  shape.lineTo(s - r, -s);
  shape.quadraticCurveTo(s, -s, s, -s + r);
  shape.lineTo(s, s - r);
  shape.quadraticCurveTo(s, s, s - r, s);
  shape.lineTo(-s + r, s);
  shape.quadraticCurveTo(-s, s, -s, s - r);
  shape.lineTo(-s, -s + r);
  shape.quadraticCurveTo(-s, -s, -s + r, -s);
  const geometry = new T.ExtrudeGeometry(shape, {
    depth: h - 2 * b,
    bevelSize: b,
    bevelThickness: b,
    bevelSegments: 4,
    curveSegments: 9,
  });
  geometry.center();
  geometry.rotateX(-Math.PI / 2);
  return geometry;
}

export function makeUnit(canvas: HTMLCanvasElement) {
  const renderer = new T.WebGLRenderer({
    canvas,
    antialias: true,
    alpha: true,
    powerPreference: "low-power",
  });
  const scene = new T.Scene(),
    camera = new T.OrthographicCamera(-3, 3, 3, -3, 0.1, 60);
  camera.position.set(0, 6.4, 10);
  camera.lookAt(0, 0, 0);
  const env = studio(),
    gen = new T.PMREMGenerator(renderer);
  const probe = gen.fromEquirectangular(env);
  scene.environment = probe.texture;
  env.dispose();
  gen.dispose();
  const unit = new T.Group(),
    lid = new T.Group(),
    core = new T.Group(),
    base = new T.Group();
  scene.add(unit);
  unit.add(lid, core, base);
  const mat = (color: number, metalness = 0.8, roughness = 0.32) =>
    new T.MeshStandardMaterial({ color, metalness, roughness });
  const flat = (color: number) => new T.MeshBasicMaterial({ color });
  const dark = mat(0x222429, 0.74, 0.33),
    silver = mat(0xd9dcdc, 0.69, 0.34),
    metal = mat(0x93989b, 0.83, 0.25);
  const graphite = mat(0x414546, 0.81, 0.29),
    ink = mat(0x0f1113, 0.45, 0.38),
    black = flat(0x070809);
  const lime = mat(0xa6fc0d, 0.37, 0.19);
  lime.emissive.setHex(0x8de800);
  lime.emissiveIntensity = 0.65;
  const laser = flat(0xe4ffa1),
    green = flat(0xb6fc20);
  const grain = artwork("grain");
  silver.map = grain;
  silver.bumpMap = grain;
  silver.bumpScale = 0.0015;
  function mesh(
    group: T.Group,
    geometry: T.BufferGeometry,
    material: Material,
    x = 0,
    y = 0,
    z = 0,
  ) {
    const m = new T.Mesh(geometry, material);
    group.add(m);
    m.position.set(x, y, z);
    return m;
  }
  function layer(
    g: T.Group,
    w: number,
    h: number,
    y: number,
    material: Material,
    b = 0.012,
    r = 0.22,
  ) {
    return mesh(g, slab(w, h, r, b), material, 0, y);
  }
  function sheet(
    g: T.Group,
    w: number,
    y: number,
    side: "face" | "board" | "optic",
  ) {
    const m = new T.MeshBasicMaterial({
      map: artwork(side),
      transparent: side === "face",
      depthWrite: false,
    });
    const p = mesh(g, new T.PlaneGeometry(w, w), m, 0, y);
    p.rotation.x = -Math.PI / 2;
  }
  function pin(
    g: T.Group,
    x: number,
    y: number,
    z: number,
    s: number,
    h: number,
    material: Material,
    segments = 32,
  ) {
    return mesh(
      g,
      new T.CylinderGeometry(s, s, h, segments),
      material,
      x,
      y,
      z,
    );
  }
  function box(
    g: T.Group,
    w: number,
    h: number,
    d: number,
    x: number,
    y: number,
    z: number,
    m: Material,
  ) {
    return mesh(g, new RoundedBoxGeometry(w, h, d, 2, 0.012), m, x, y, z);
  }
  // Upper shell, gasket and an inlaid code mark cut from three paths.
  const shell = layer(lid, 3.57, 0.29, 0, silver, 0.045, 0.215);
  // Continuous UVs across the top prevent the brushed grain stretching at the corners.
  const pos = shell.geometry.getAttribute("position"),
    uv = shell.geometry.getAttribute("uv");
  for (let i = 0; i < pos.count; i++)
    uv.setXY(i, pos.getX(i) / 3.57 + 0.5, pos.getZ(i) / 3.57 + 0.5);
  layer(lid, 3.53, 0.037, -0.154, metal, 0.009);
  layer(lid, 3.46, 0.07, -0.193, black);
  layer(lid, 3.4, 0.039, -0.238, graphite);
  sheet(lid, 3.52, 0.146, "face");
  const bracket = [
    [-0.535, -0.58],
    [-1.19, -0.08],
    [-1.19, 0.08],
    [-0.535, 0.58],
    [-0.405, 0.396],
    [-0.93, 0],
    [-0.405, -0.396],
  ];
  function mark(points: number[][]) {
    const shape = new T.Shape(points.map(([x, y]) => new T.Vector2(x, y)));
    const geom = new T.ExtrudeGeometry(shape, {
      depth: 0.013,
      bevelSize: 0.012,
      bevelThickness: 0.012,
      bevelSegments: 3,
    });
    geom.rotateX(-Math.PI / 2);
    mesh(lid, geom, ink, 0, 0.148, 0);
  }
  mark(bracket);
  mark(bracket.map(([x, y]) => [-x, y]));
  mark([
    [-0.322, -0.73],
    [-0.086, -0.73],
    [0.322, 0.73],
    [0.086, 0.73],
  ]);
  for (const x of [-1.47, 1.47])
    for (const z of [-1.47, 1.47]) {
      pin(lid, x, 0.148, z, 0.105, 0.005, ink);
      pin(lid, x, 0.153, z, 0.089, 0.011, metal);
      pin(lid, x, 0.161, z, 0.048, 0.006, black, 6);
      pin(lid, x, -0.293, z, 0.064, 0.098, metal);
      pin(base, x, 0.177, z, 0.101, 0.065, graphite);
      pin(base, x, 0.21, z, 0.071, 0.01, black);
    }
  // Flush status light and machined ventilation slots on the front edge.
  box(lid, 0.79, 0.088, 0.018, -0.95, 0.007, 1.787, ink);
  box(lid, 0.62, 0.029, 0.019, -0.95, 0.007, 1.796, green);
  for (let i = 0; i < 16; i++)
    box(lid, 0.029, 0.124, 0.016, 0.51 + i * 0.06, 0.002, 1.787, ink);
  for (let i = 0; i < 20; i++)
    box(lid, 0.014, 0.116, 0.025, 1.786, 0.005, -1.34 + i * 0.054, ink);
  // Layered optical substrate, light pipes, exposed ribs.
  layer(core, 3.38, 0.22, 0, lime, 0.023);
  layer(core, 3.4, 0.026, 0.113, laser, 0.006);
  layer(core, 3.4, 0.026, -0.113, green, 0.006);
  layer(core, 3.34, 0.054, 0.147, lime);
  layer(core, 3.34, 0.054, -0.147, lime);
  sheet(core, 3.19, 0.175, "optic");
  const ribs: T.BufferGeometry[] = [];
  for (let i = 0; i < 80; i++) {
    const x = -1.4 + (i * 2.8) / 79;
    for (const side of [-1, 1]) {
      ribs.push(
        new T.BoxGeometry(0.009, 0.17, 0.012).translate(x, 0, side * 1.7),
      );
      ribs.push(
        new T.BoxGeometry(0.012, 0.17, 0.009).translate(side * 1.7, 0, x),
      );
    }
  }
  mesh(core, mergeGeometries(ribs), laser);
  for (const g of ribs) g.dispose();
  // Lower enclosure with an inset circuit board and exposed heat sink.
  layer(base, 3.29, 0.146, -0.221, ink, 0.043);
  layer(base, 3.55, 0.25, -0.049, graphite, 0.035);
  layer(base, 3.57, 0.035, 0.069, metal, 0.008);
  layer(base, 3.55, 0.077, 0.118, dark, 0.021);
  sheet(base, 3.22, 0.158, "board");
  const fins: T.BufferGeometry[] = [];
  for (let i = 0; i < 46; i++) {
    const x = -1.4 + (i * 2.8) / 45;
    for (const side of [-1, 1]) {
      fins.push(
        new T.BoxGeometry(0.038, 0.168, 0.058).translate(x, -0.05, side * 1.78),
      );
      fins.push(
        new T.BoxGeometry(0.058, 0.168, 0.038).translate(side * 1.78, -0.05, x),
      );
    }
  }
  mesh(base, mergeGeometries(fins), ink);
  for (const g of fins) g.dispose();
  box(base, 0.94, 0.198, 0.087, 0.35, -0.05, 1.798, dark);
  box(base, 0.56, 0.074, 0.03, 0.35, -0.05, 1.843, black);
  box(base, 0.39, 0.019, 0.03, 0.35, -0.05, 1.85, metal);
  for (let i = 0; i < 3; i++)
    box(base, 0.06, 0.03, 0.02, 1.0 + 0.12 * i, -0.05, 1.82, green);
  const key = new T.DirectionalLight(0xffffff, 1.95);
  key.position.set(-4, 8, 5);
  const rim = new T.DirectionalLight(0xc7deff, 2.2);
  rim.position.set(3, 2, -6);
  const wash = new T.PointLight(0xb6ff34, 3, 3, 1.5);
  wash.position.set(0.4, 0, 1.85);
  const bounce = new T.PointLight(0xb9fe51, 2, 3, 1.7);
  bounce.position.set(1.82, 0, 0);
  unit.add(wash, bounce);
  scene.add(key, rim, new T.HemisphereLight(0xfaffff, 0x72818c, 0.57));
  // Merge fixed pieces once, so rotations never rebuild geometry.
  for (const section of [base, lid, core]) {
    const batches = new Map<Material, T.BufferGeometry[]>();
    for (const child of [...section.children]) {
      if (!(child instanceof T.Mesh)) continue;
      child.updateMatrix();
      const g = child.geometry.index
        ? child.geometry.toNonIndexed()
        : child.geometry.clone();
      g.applyMatrix4(child.matrix);
      const batch = batches.get(child.material) ?? [];
      batch.push(g);
      batches.set(child.material, batch);
      section.remove(child);
      child.geometry.dispose();
    }
    for (const [m, geos] of batches) {
      mesh(section, mergeGeometries(geos), m);
      geos.forEach((g) => g.dispose());
    }
  }
  return {
    resize(w: number, h: number) {
      renderer.setPixelRatio(Math.min(devicePixelRatio, 2, 1350 / w));
      renderer.setSize(w, h, false);
      const s = 2.93 * Math.max(1, (w / h) * 0.975);
      camera.left = -s;
      camera.right = s;
      camera.top = (s * h) / w;
      camera.bottom = -camera.top;
      camera.updateProjectionMatrix();
    },
    draw(
      yaw: number,
      pitch: number,
      spread: number,
      lift: number,
      roll: number,
    ) {
      unit.rotation.set(pitch, yaw, roll, "ZXY");
      unit.position.y = lift;
      lid.position.y = 0.505 + spread;
      base.position.y = -0.426 - spread;
      renderer.render(scene, camera);
    },
    dispose() {
      const materials = new Set<T.Material>();
      scene.traverse((c) => {
        if (c instanceof T.Mesh) {
          c.geometry.dispose();
          materials.add(c.material);
        }
      });
      materials.forEach((m) => {
        if ("map" in m && m.map instanceof T.Texture) m.map.dispose();
        m.dispose();
      });
      probe.dispose();
      renderer.dispose();
    },
  };
}
