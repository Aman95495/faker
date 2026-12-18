"use strict";

// One shared, off-screen WebGL context. Each character has a hierarchy of rigid
// joints. A joint moves all its children, but never scales their local space.
const Mascots = (() => {
  const { sin, cos, PI, exp, max, min } = Math;
  const identity = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0];
  function joint(m, x, y, z, pitch = 0, yaw = 0, roll = 0) {
    const a = cos(pitch),
      b = sin(pitch),
      c = cos(yaw),
      d = sin(yaw),
      e = cos(roll),
      f = sin(roll);
    const out = [];
    for (const [u, v, w] of [
      [c * e + b * d * f, a * f, b * c * f - d * e],
      [b * d * e - c * f, a * e, d * f + b * c * e],
      [a * d, -b, a * c],
      [x, y, z],
    ]) {
      for (let i = 0; i < 3; i++) out.push(m[i] * u + m[i + 3] * v + m[i + 6] * w);
    }
    for (let i = 9; i < 12; i++) out[i] += m[i];
    return out;
  }

  // Parametric surfaces: ellipsoids, rounded rectangular props and tubular rings.
  function mesh(power, ring = false, band = false) {
    const signed = (v, p) => Math.sign(v) * Math.pow(Math.abs(v), p);
    const points = [],
      indices = [],
      rows = ring ? 12 : 20,
      cols = 36;
    for (let i = 0; i <= rows; i++) {
      const v = (i / rows - 0.5) * PI * (ring ? 2 : 1);
      for (let j = 0; j <= cols; j++) {
        const u = ((band ? 1 : 2) * PI * j) / cols;
        const n = [cos(u) * cos(v), sin(u) * cos(v), sin(v)];
        const p = n.map((t) => signed(t, power));
        if (ring) points.push(cos(u) + 0.105 * n[0], sin(u) + 0.105 * n[1], 0.105 * n[2], ...n);
        else points.push(...p, ...n.map((t) => signed(t, 2 - power)));
        const k = i * (cols + 1) + j;
        if (i < rows && j < cols) indices.push(k, k + 1, k + cols + 1, k + 1, k + cols + 2, k + cols + 1);
      }
    }
    return { points: new Float32Array(points), indices: new Uint16Array(indices) };
  }

  function renderer() {
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl2", { alpha: true, antialias: true, premultipliedAlpha: true });
    if (!gl) return null;
    const program = gl.createProgram();
    function shader(type, code) {
      const sh = gl.createShader(type);
      gl.shaderSource(sh, "#version 300 es\n" + code);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(sh));
      gl.attachShader(program, sh);
      gl.deleteShader(sh);
    }
    shader(
      gl.VERTEX_SHADER,
      `
      layout(location=0) in vec3 p;
      layout(location=1) in vec3 n;
      layout(location=2) in mat3 basis;
      layout(location=5) in vec3 origin;
      layout(location=6) in vec3 radii;
      layout(location=7) in vec3 paint;
      out vec3 N, color, point;
      void main(){
        point=origin+basis*(radii*p);
        N=normalize(basis*(n/radii));
        color=paint;
        gl_Position=vec4(point.x*.73,(point.y-.055)*.73,-point.z*.28,1.);
      }`,
    );
    shader(
      gl.FRAGMENT_SHADER,
      `
      precision highp float;
      in vec3 N,color,point;
      out vec4 pixel;
      void main(){
        vec3 n=normalize(N);
        vec3 light=normalize(vec3(-.54,.8,.65));
        float key=max(0.,dot(n,light)*.68+.32);
        float edge=pow(1.-max(0.,n.z),3.);
        float rim=max(0.,dot(n,normalize(vec3(.8,.65,-.25))));
        float sparkle=pow(max(0.,dot(n,normalize(light+vec3(0,0,1)))),48.);
        vec3 albedo=color*(vec3(.55,.54,.64)+key*vec3(.5,.49,.43)+n.y*.09);
        float grain=fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453);
        vec3 shine=vec3(.84,.8,1.)*(edge*.15+rim*rim*.23+sparkle*.09);
        float floorShadow=smoothstep(-1.28,-.84,point.y);
        pixel=vec4(albedo*(.87+.13*floorShadow)+shine+(grain-.5)*.021,1.);
      }`,
    );
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw Error("Mascot shader link failed");
    gl.useProgram(program);
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.CULL_FACE);
    const groups = [mesh(1), mesh(0.24), mesh(1, true), mesh(1, true, true)].map(({ points, indices }) => {
      const vao = gl.createVertexArray();
      gl.bindVertexArray(vao);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, points, gl.STATIC_DRAW);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
      const instances = gl.createBuffer();
      for (let i = 0; i < 8; i++) {
        if (i === 2) gl.bindBuffer(gl.ARRAY_BUFFER, instances);
        gl.enableVertexAttribArray(i);
        gl.vertexAttribPointer(i, 3, gl.FLOAT, false, i < 2 ? 24 : 72, (i < 2 ? i : i - 2) * 12);
        if (i >= 2) gl.vertexAttribDivisor(i, 1);
      }
      return { vao, instances, count: indices.length };
    });
    canvas.width = canvas.height = 608;
    return (target, batches) => {
      if (gl.isContextLost()) return false;
      const size = target.width;
      gl.viewport(0, 0, size, size);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      groups.forEach(({ vao, instances, count }, i) => {
        if (!batches[i].length) return;
        gl.bindVertexArray(vao);
        gl.bindBuffer(gl.ARRAY_BUFFER, instances);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(batches[i]), gl.DYNAMIC_DRAW);
        gl.drawElementsInstanced(gl.TRIANGLES, count, gl.UNSIGNED_SHORT, 0, batches[i].length / 18);
      });
      const ctx = target.getContext("2d");
      ctx.clearRect(0, 0, size, size);
      ctx.drawImage(canvas, 0, canvas.height - size, size, size, 0, 0, size, size);
      return true;
    };
  }

  const white = [1, 0.985, 0.96],
    cream = [0.93, 0.905, 0.89],
    orange = [1, 0.57, 0.08],
    amber = [0.97, 0.36, 0.035],
    purple = [0.59, 0.36, 0.94],
    lavender = [0.78, 0.65, 1],
    ink = [0.095, 0.082, 0.15],
    eye = [0.065, 0.048, 0.075],
    teal = [0.12, 0.78, 0.72],
    mint = [0.31, 0.91, 0.53],
    metal = [0.5, 0.5, 0.62],
    silver = [0.81, 0.85, 0.93],
    blue = [0.26, 0.56, 1];

  function character(role, t, hover, action, lookX, lookY, working) {
    const parts = [[], [], [], []];
    function shape(m, x, y, z, w, h, d, paint, kind = 0, roll = 0, pitch = 0, yaw = 0) {
      parts[kind].push(...joint(m, x, y, z, pitch, yaw, roll), w, h, d, ...paint);
    }
    const beat = sin(2.35 * t);
    const moment = sin(PI * action);
    const wave = moment * sin(4 * PI * action);
    const greet = hover * 0.55 + moment;
    const typing = role === 4 || role === 6;
    const speed = working ? 1 : 0.22;
    const busy = typing && working;
    const angle = (typing ? 0.68 : 0.27) + lookX * 0.42 - hover * (typing ? 0.55 : 0.27) + 0.04 * sin(t * 1.37);
    const bounce = moment * 0.105 - 0.055 * wave;
    const root = joint(identity, 0, bounce - 0.032, 0, 0.12, 0, 0);
    const torso = joint(root, 0, -0.51 + 0.016 * beat, 0, -0.08, angle * 0.46, 0.025 * beat + 0.05 * wave);
    const head = joint(
      torso,
      0,
      0.97 + 0.017 * beat - 0.045 * wave,
      0,
      0.04 + (busy ? 0.22 : 0) + lookY * 0.23 - 0.08 * greet + 0.04 * sin(t * 1.9) + 0.12 * wave,
      angle * 0.56 + sin(t * 1.05) * 0.065,
      -0.045 + 0.045 * sin(t * 1.27) - 0.16 * hover + 0.09 * moment,
    );
    const hands = joint(torso, 0, 0, 0);
    for (const side of [-1, 1]) {
      const foot = joint(root, side * 0.27, -1.06, 0.25 + side * wave * 0.075, 0, side * 0.18);
      shape(foot, 0, 0, 0, 0.23, 0.098, 0.28, orange);
      shape(foot, 0, 0.01, 0.12, 0.22, 0.09, 0.22, orange);
    }
    shape(torso, 0, 0, 0, 0.57, 0.615, 0.53, cream);
    shape(torso, 0, -0.04, 0.115, 0.515, 0.53, 0.455, white);
    shape(torso, 0, 0.49, 0, 0.365, 0.46, 0.365, cream);
    shape(head, 0, 0, 0, 0.69, 0.661, 0.622, white);
    const blink = max(0.025, 1 - 1.2 * Math.pow(max(0, cos(t * 1.63 + role * 1.27)), 240));
    const talk = moment * (0.45 + 0.55 * sin(6 * PI * action)) + 0.25 * hover;
    for (const side of [-1, 1]) {
      const socket = joint(head, side * 0.265, 0.028, 0.563, 0, side * 0.32);
      const gaze = joint(socket, lookX * 0.026, -lookY * 0.021 + 0.022 * moment, 0.014);
      if (action > 0.27 && action < 0.64) {
        // Happy closed eyes are two short curved lids, independent of the head turn.
        for (let j = -2; j <= 2; j++)
          shape(gaze, j * 0.028, 0.02 - j * j * 0.01, 0.01, 0.023, 0.016, 0.016, eye, 0, -j * 0.4);
      } else shape(gaze, 0, 0, 0, 0.071, 0.105 * blink, 0.038 * blink, eye);
      if (blink > 0.48 && !(action > 0.27 && action < 0.64)) {
        shape(gaze, -0.019, 0.036 * blink, 0.037, 0.018, 0.021, 0.009, white);
        shape(gaze, 0.018, -0.015, 0.036, 0.008, 0.009, 0.006, silver);
      }
      if (greet > 0.18) shape(socket, 0, 0.179 + 0.03 * greet, 0, 0.064, 0.012, 0.013, ink, 0, side * 0.13);
      shape(socket, side * 0.09, -0.129, -0.012, 0.079, 0.036, 0.015, [1, 0.77, 0.69]);
    }
    const mouth = joint(head, 0, -0.116, 0.61);
    const lower = joint(mouth, 0, -0.041, 0.006, 0.12 + talk * 0.45);
    shape(lower, 0, -0.033, 0.124, 0.186, 0.056, 0.19, amber);
    shape(lower, 0, 0.006, 0.125, 0.17, 0.028, 0.18, [0.39, 0.105, 0.074]);
    shape(lower, 0, 0.027, 0.196, 0.115, 0.018, 0.093, [1, 0.4, 0.4]);
    shape(mouth, 0, 0.017, 0.115, 0.21, 0.088, 0.218, orange);
    shape(mouth, 0, 0.037, 0.012, 0.16, 0.107, 0.113, orange);
    for (const s of [-1, 1]) shape(mouth, s * 0.075, 0.099, 0.116, 0.017, 0.008, 0.022, [0.62, 0.29, 0.07]);

    if ([0, 6, 7, 8].includes(role)) {
      shape(head, 0, 0.018, -0.035, 0.675, 0.684, 0.84, purple, 3);
      for (const s of [-1, 1]) {
        shape(head, s * 0.648, 0, -0.01, 0.132, 0.278, 0.255, ink);
        shape(head, s * 0.732, 0, -0.01, 0.134, 0.265, 0.245, purple);
        shape(head, s * 0.816, 0, -0.01, 0.06, 0.203, 0.195, lavender);
        shape(head, s * 0.838, 0, -0.01, 0.052, 0.184, 0.179, purple);
      }
      if (role === 0) {
        shape(head, -0.57, -0.163, 0.255, 0.034, 0.03, 0.369, ink, 0, 0, 0.31, 0.53);
        shape(head, -0.381, -0.275, 0.58, 0.109, 0.07, 0.071, ink);
      }
    }
    if (role === 3 || role === 5) {
      const frame = role === 3 ? teal : ink;
      for (const s of [-1, 1]) {
        shape(head, s * 0.276, 0.034, 0.598, 0.21, 0.204, role === 3 ? 0.63 : 0.25, frame, 2, 0, 0, s * 0.36);
        shape(head, s * 0.56, 0.067, 0.288, 0.028, 0.027, 0.285, frame, 0, 0, 0, -s * 0.44);
      }
      shape(head, 0, 0.06, 0.673, 0.086, 0.023, 0.027, frame);
    }
    const prop = joint(hands, 0, -0.043 + 0.07 * moment, 0.69, -0.13, -0.1, 0.055 * beat + 0.07 * wave);
    if (typing) {
      const computer = joint(root, 0.29, -0.86, 0.63, 0, 0.76);
      shape(computer, 0, 0, 0, 0.692, 0.048, 0.416, metal, 1);
      for (let j = 0; j < 3; j++) shape(computer, 0, 0.05, -0.22 + j * 0.117, 0.55, 0.017, 0.048, ink, 1);
      const lid = joint(computer, 0, 0, 0.368, 0.26 - 0.055 * greet);
      shape(lid, 0, 0.332, 0, 0.647, 0.364, 0.047, role === 4 ? purple : [0.225, 0.205, 0.32], 1);
      shape(lid, 0, 0.39, 0.054, 0.097, 0.086, 0.016, lavender);
      shape(lid, 0.05, 0.466, 0.054, 0.054, 0.057, 0.016, white);
    }
    if (role === 2) {
      shape(prop, 0, 0, 0, 0.61, 0.315, 0.024, blue, 1);
      for (let j = -2; j <= 2; j++) {
        shape(prop, 0, j * 0.103, 0.026, 0.55, 0.005, 0.004, silver);
        shape(prop, j * 0.19, 0, 0.026, 0.005, 0.28, 0.004, silver);
      }
      for (const s of [-1, 1]) shape(prop, s * 0.56, 0, 0.024, 0.07, 0.355, 0.079, blue, 1);
    }
    if (role === 1) {
      const lens = joint(
        hands,
        0.52 - 0.225 * greet,
        0.24 + 0.38 * hover + 0.27 * moment,
        0.75,
        0,
        -0.15,
        -0.24 + 0.16 * wave,
      );
      shape(lens, 0, -0.48, 0, 0.061, 0.285, 0.061, ink, 1);
      shape(lens, 0, 0, 0, 0.31, 0.31, 0.64, metal, 2);
      shape(lens, 0, 0, 0.044, 0.289, 0.289, 0.23, silver, 2);
    }
    if (role === 3) {
      const tube = joint(prop, 0.409, 0.135 + 0.069 * beat, 0, 0, 0, -0.35 + 0.28 * wave);
      shape(tube, 0, 0, 0, 0.123, 0.302, 0.123, silver, 1);
      shape(tube, 0, 0.281, 0, 0.153, 0.041, 0.153, white, 1);
      shape(tube, 0, -0.111, 0.033, 0.124, 0.175, 0.119, mint, 1);
      for (let i = 0; i < 3; i++) {
        const age = (t * 0.58 + hover * 0.18 + i / 3) % 1;
        const r = 0.046 * (1 - age) + 0.01;
        shape(tube, 0.067 * sin(t * 4 + i), 0.32 + 0.48 * age, 0, r, r, r, mint);
      }
    }
    if (role === 5 || role === 7) {
      shape(prop, 0, 0, 0, 0.394, 0.414, 0.042, ink, 1);
      shape(prop, 0, 0, 0.046, 0.349, 0.38, 0.025, white, 1);
      shape(prop, 0, 0.369, 0.074, 0.15, 0.061, 0.045, metal, 1);
      shape(prop, -0.102, -0.048, 0.087, 0.121, 0.044, 0.018, mint, 1, -0.76);
      shape(prop, 0.076, 0.023, 0.087, 0.212, 0.045, 0.018, mint, 1, 0.84);
    }
    if (role === 8) {
      const bulb = joint(root, 0.895, 0.73 + beat * 0.055, 0, 0, 0, -0.33);
      shape(bulb, 0, -0.17, 0, 0.088, 0.09, 0.09, metal, 1);
      shape(bulb, 0, 0, 0, 0.181, 0.195, 0.177, [1, 0.8, 0.19]);
      shape(bulb, -0.06, 0.06, 0.147, 0.037, 0.059, 0.014, white);
    }
    for (const s of [-1, 1]) {
      const isWave = (role === 0 || role === 8 || role === 7) && s === -1;
      const lift = isWave ? min(1, hover + 0.8 * moment) : 0;
      const tap = typing ? 0.098 * sin(t * 10 + 1.7 * s) * min(1, speed + hover + moment) : 0;
      const elbow = joint(
        hands,
        s * 0.437,
        0.106,
        0.075,
        -lift * 1.9,
        -s * 0.18,
        s * (lift * (0.95 + 0.29 * sin(t * 8)) + 0.12 * wave),
      );
      const wing = joint(
        elbow,
        s * 0.072,
        -0.08 + tap,
        typing ? 0.34 : 0.278,
        -0.03 - tap * 1.5,
        -s * 0.245,
        s * 0.14,
      );
      shape(wing, 0, 0, 0, 0.186, 0.198, 0.432, cream);
      for (let j = -1; j <= 1; j++) {
        shape(wing, 0, 0.062 * j, 0.237, 0.161, 0.102, 0.212 - 0.03 * Math.abs(j), white);
      }
    }
    return parts;
  }

  let draw;
  const states = new Map();
  let frame = 0;
  let previous = 0;
  function reduced() {
    return document.body.classList.contains("paused") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  }
  function tick(now) {
    frame = 0;
    if (document.hidden || !draw || reduced()) return;
    if (now - previous >= 33) {
      const smooth = 1 - exp(-min(100, now - previous) / 75);
      previous = now;
      for (const state of states.values()) {
        const { canvas, element, role } = state;
        if (!canvas.isConnected) continue;
        const bounds = element.getBoundingClientRect();
        if (!bounds.width || bounds.top > innerHeight || bounds.bottom < 0) continue;
        const w = max(1, min(608, Math.round(bounds.width * min(2.5, devicePixelRatio * 1.65))));
        if (w !== canvas.width) canvas.width = canvas.height = w;
        const action = max(0, min(1, (now - state.clicked) / 1000));
        const hover = state.hover;
        const working = element.closest(".working,.agent.active");
        if (!hover && !working && action === 1 && now - state.last < 100) continue;
        state.last = now;
        for (const key of ["x", "y", "attention"]) state[key] += (state.target[key] - state[key]) * smooth;
        const batches = character(role, now / 1000 + role, state.attention, action, state.x, state.y, !!working);
        if (!draw(canvas, batches)) {
          document.querySelectorAll(".rigged").forEach((n) => n.classList.remove("rigged"));
          draw = null;
          return;
        }
        element.classList.add("rigged");
      }
    }
    frame = requestAnimationFrame(tick);
  }
  function resume() {
    if (draw === undefined && !reduced()) {
      mount();
      return;
    }
    if (!frame && draw && !reduced()) frame = requestAnimationFrame(tick);
  }
  function mount() {
    if (draw === undefined && !reduced()) {
      try {
        draw = renderer();
      } catch {
        draw = null;
      }
    }
    if (draw === null) return;
    const before = new Map(states);
    states.clear();
    document.querySelectorAll("button .bird").forEach((element) => {
      const button = element.closest("button");
      const canvas = document.createElement("canvas");
      const role = Number(element.dataset.index);
      const old = before.get(button.id);
      const state = {
        canvas,
        element,
        role,
        last: -1000,
        clicked: old?.clicked ?? -1000,
        x: old?.x || 0,
        y: old?.y || 0,
        attention: old?.attention || 0,
        hover: false,
        target: { x: 0, y: 0, attention: 0 },
      };
      states.set(button.id, state);
      if (old?.element.classList.contains("rigged") && role === old.role) {
        canvas.width = canvas.height = old.canvas.width;
        canvas.getContext("2d").drawImage(old.canvas, 0, 0);
        element.classList.add("rigged");
      }
      element.append(canvas);
      const track = (event) => {
        if (button.disabled) return;
        const box = button.getBoundingClientRect();
        state.target.x = (2 * (event.clientX - box.left)) / box.width - 1;
        state.target.y = (2 * (event.clientY - box.top)) / box.height - 1;
        state.hover = true;
        state.target.attention = 1;
      };
      const leave = () => {
        state.hover = false;
        state.target = { x: 0, y: 0, attention: 0 };
      };
      button.addEventListener("pointermove", track);
      button.addEventListener("pointerleave", leave);
      button.addEventListener("blur", leave);
    });
    resume();
  }
  function gesture(node, click) {
    const state = states.get(node.id);
    if (!draw || !state) return false;
    if (click) state.clicked = performance.now();
    else {
      state.target.attention = 1;
      state.hover = true;
    }
    resume();
    return true;
  }
  if (typeof document === "undefined") return { character, mesh };
  document.addEventListener("visibilitychange", resume);
  matchMedia("(prefers-reduced-motion: reduce)").addEventListener("change", resume);
  return { mount, gesture, resume };
})();
