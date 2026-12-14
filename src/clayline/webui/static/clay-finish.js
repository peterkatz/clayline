"use strict";

// Display only. The three design views use the same matte stoneware finish.
// The original line geometry stays available for picking and inspection.
(() => {

  const finish = `
  float grainNoise() {
    float grain = fract(52.982 * fract(dot(gl_FragCoord.xy, vec2(.06711,.005838))));
    return (grain-.5)*8.;
  }
  vec3 stoneware(float l) {
    vec3 clay = vec3(65.,29.,18.) + vec3(170.,141.,109.) * l + vec3(0.,19.,25.) * l*l;
    return (min(clay, vec3(253.,244.,233.)) + grainNoise()) / 255.;
  }
  float clayLight(vec3 direction, float roll, float ratio, float facing) {
    vec3 n = normalize(direction);
    float light = dot(n, normalize(vec3(-.73,.54,.44)));
    float l = .37 + .64*max(-.2,light) + .055*ratio;
    float edge = pow(abs(roll),4.);
    l += .048*roll - .116*edge - .112*exp(-ratio*24.) + .135*(ratio-.5);
    l *= 1. - .58*smoothstep(.12,.75,-facing)*(1.-.35*ratio);
    return l;
  }
  vec3 lightClay(vec3 direction, float roll, float ratio, float facing) {
    return stoneware(clayLight(direction,roll,ratio,facing));
  }
  `;

  const varying = `
    varying vec3 viewNormal;
    varying float roll;
    varying float ratio;
    varying float facing;
    varying float flow;
    #ifdef PATH_COIL
      varying float isSupport;
    #endif`;

  // One scale for the editor rings, the inspection path and both legends.
  const flowStops = [[43, 16, 28], [232, 104, 44], [255, 244, 196]];
  const flowGradient = "linear-gradient(to right, " +
    flowStops.map((rgb) => "rgb(" + rgb.join(",") + ")").join(", ") + ")";

  function flowTone(amount, range) {
    if (!range || !(range.max > range.min)) return 128;
    const value = ((amount ?? 1) - range.min) / (range.max - range.min);
    return Math.round(255 * Math.max(0, Math.min(1, value)));
  }

  // The path can have millions of moves. Reuse the shader's 256 tones
  // instead of allocating a new RGB triple for every deposit.
  const flowPalette = Array.from({ length: 256 }, (_, tone) => {
    const t = tone / 255 * 2;
    const i = t < 1 ? 0 : 1;
    return flowStops[i].map((v, k) => (v + (flowStops[i + 1][k] - v) * (t - i)) / 255);
  });
  function flowColorRgb(amount, range) {
    return flowPalette[flowTone(amount, range)];
  }

  // Bodies are in millimetres and Z-up. Use a second pair of vertex
  // attributes for the main path so a long job needs no expanded triangle
  // buffer on the CPU. The editor's closed rings already supply their normals.
  function coilMaterial(instanced = false) {
    return new THREE.ShaderMaterial({
      side: THREE.DoubleSide,
      uniforms: {
        middle: { value: new THREE.Vector3() },
        tall: { value: 1 },
        solid: { value: false },
        openWork: { value: false },
        colorSupports: { value: false },
        showFlow: { value: false },
        flowLow: { value: new THREE.Vector3(...flowStops[0]) },
        flowMid: { value: new THREE.Vector3(...flowStops[1]) },
        flowHigh: { value: new THREE.Vector3(...flowStops[2]) },
      },
      defines: instanced ? { PATH_COIL: 1 } : {},
      vertexShader:
        varying +
        `
        uniform vec3 middle;
        uniform float tall;
        uniform bool solid;
        uniform bool openWork;
        attribute float flowTone;
        #ifdef PATH_COIL
          attribute vec3 beadStart;
          attribute vec3 beadEnd;
          attribute vec4 sideNormals;
          attribute float support;
        #endif
        void main() {
          vec3 p = position;
          vec3 up = normal;
          flow = flowTone;
          #ifdef PATH_COIL
            isSupport = support;
            vec2 side = mix(sideNormals.xy,sideNormals.zw,position.z);
            p = mix(beadStart,beadEnd,position.z) + vec3(side*position.x,position.y);
            up = vec3(side*normal.x,normal.y);
          #endif
          vec3 center = p-middle;
          ratio = clamp(center.z/tall+.5,0.,1.);
          roll = solid ? 0. : up.z;
          facing = (solid || openWork) ? 1. : dot(up.xy,normalize(center.xy+vec2(.0001)));
          vec3 n = solid ? up : vec3(up.xy,up.z*(openWork ? .59 : .25));
          viewNormal = normalMatrix*n;
          gl_Position = projectionMatrix*modelViewMatrix*vec4(p,1.);
        }`,
      fragmentShader:
        varying +
        finish +
        `
        uniform bool colorSupports;
        uniform bool showFlow;
        uniform vec3 flowLow, flowMid, flowHigh;
        void main() {
          float l = clayLight(viewNormal,roll,ratio,facing);
          vec3 color;
          if (showFlow) {
            // Flow sets the color. Limit the influence of the lamp so a
            // low-flow ridge stays dark even when it faces the light.
            vec3 base = flow < .5 ? mix(flowLow, flowMid, 2.*flow)
                                  : mix(flowMid, flowHigh, 2.*flow - 1.);
            float relief = 38.*(clamp(l, 0., 1.) - .55) + 9.*roll - 14.*pow(abs(roll), 4.);
            color = (base + relief + grainNoise()) / 255.;
          } else color = stoneware(l);
          #ifdef PATH_COIL
            if (colorSupports && isSupport > .5) {
              color = vec3(.184,.435,.561) * (.4 + lightClay(viewNormal,roll,ratio,facing).r);
            }
          #endif
          gl_FragColor=vec4(color,1.);
        }`,
    });
  }

  // A coating on Clayline's existing material keeps ray casting, normals,
  // face picking, hover, warning tints and the transparent source ghost intact.
  function coat(material, wall = false) {
    const middle = { value: new THREE.Vector3() };
    const tall = { value: 1 };
    const base = { value: material.color.clone() };
    const layer = { value: 0 };
    material.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, {
        clayMiddle: middle,
        clayHeight: tall,
        clayBase: base,
        clayPitch: layer,
      });
      shader.vertexShader =
        (wall ? "attribute float clayMark; varying float tileMark;\n" : "") +
        "varying vec3 clayPoint;\n" +
        shader.vertexShader.replace(
          "#include <begin_vertex>",
          "#include <begin_vertex>\nclayPoint = position;" + (wall ? "\ntileMark = clayMark;" : ""),
        );
      const clay = wall
        ? `
          float key = dot(normal,normalize(vec3(-.78,.32,.53)));
          float variation = clamp((clayPoint.z-clayMiddle.z)*.018,-.12,.12);
          float l = .395+.61*max(-.3,key)+variation+.04*(ratio-.5);
          if (clayPitch>0.) {
            float phase = clayPoint.x/clayPitch;
            float visible = 1.-smoothstep(.28,.8,fwidth(phase));
            float edge = pow(abs(fract(phase)*2.-1.),4.);
            l -= visible*(.043*edge + .012*sin(6.283185*phase));
          }
          // A tile at risk stays red even while it is selected.
          outgoingLight = stoneware(l);
          if (tileMark > 3.5) {
            vec3 teal = vec3(.015+.075*l,.13+.36*l,.125+.335*l);
            outgoingLight = tileMark>4.5 ? teal+vec3(.09,.13,.13) : teal;
          } else if (tileMark > 1.5) {
            vec3 red = vec3(.51+.52*l, .038+.24*l, .026+.19*l);
            outgoingLight = tileMark>2.5 ? red+vec3(.12,.095,.05) : red;
          } else if (tileMark>.5) {
            outgoingLight = mix(outgoingLight,vec3(.62+.52*l,.24+.55*l,.02+.35*l),.87);
          }
        `
        : `
          outgoingLight = lightClay(normal,0.,ratio,1.) + .48*(diffuse-clayBase);
        `;
      shader.fragmentShader =
        (wall ? "varying float tileMark;\n" : "") +
        `
        uniform vec3 clayMiddle;
        uniform float clayHeight;
        uniform vec3 clayBase;
        uniform float clayPitch;
        varying vec3 clayPoint;
      ` +
        finish +
        shader.fragmentShader.replace(
          "#include <output_fragment>",
          `
        if (opacity > .999) {
          float ratio = clamp((clayPoint.${wall ? "y" : "z"} - clayMiddle.${wall ? "y" : "z"})/clayHeight+.5,0.,1.);
          ${clay}
        }
        #include <output_fragment>`,
        );
    };
    material.customProgramCacheKey = () => (wall ? "clayline-wall" : "clayline-form");
    return (geometry, pitch = 0) => {
      if (!geometry) return;
      if (!geometry.boundingBox) geometry.computeBoundingBox();
      const box = geometry.boundingBox;
      box.getCenter(middle.value);
      const axis = wall ? "y" : "z";
      tall.value = Math.max(1, box.max[axis] - box.min[axis]);
      layer.value = Number.isFinite(pitch) && pitch > 0 ? pitch : 0;
    };
  }

  // One instance per actual deposit. No sampling or bridges over travel
  // moves, even on a very large print. Neighbouring sections share tangents.
  function deposits(positions, pairs, bead, layer, openWork, support, flow, range) {
    const count = pairs.length / 2;
    if (!count || !Number.isFinite(layer) || layer <= 0) return null;
    const sides = count > 160000 ? 6 : count > 90000 ? 8 : 12;
    const xyz = [],
      normals = [],
      indices = [];
    for (let i = 0; i < 2; ++i) {
      for (let j = 0; j < sides; ++j) {
        const a = (j * Math.PI * 2) / sides;
        const c = Math.cos(a),
          s = Math.sin(a);
        xyz.push(
          Math.sign(c) * Math.pow(Math.abs(c), 0.63) * bead * 0.5,
          Math.sign(s) * Math.pow(Math.abs(s), 0.74) * layer * 0.56,
          i,
        );
        normals.push(c, s, 0);
        if (i) {
          const x = j + sides,
            y = ((j + 1) % sides) + sides;
          indices.push(x - sides, x, y, y, y - sides, x - sides);
        }
      }
    }
    // Side and face normals are stored together, as full-precision pairs.
    const starts = new Float32Array(count * 3),
      ends = new Float32Array(count * 3);
    const joins = new Float32Array(count * 4);
    const flags = new Uint8Array(count);
    const tones = new Uint8Array(count);
    const bounds = new THREE.Box3(),
      point = new THREE.Vector3();
    let nx = 1,
      ny = 0;
    function direction(a, b) {
      const dx = positions[b] - positions[a],
        dy = positions[b + 1] - positions[a + 1];
      const len = Math.sqrt(dx * dx + dy * dy);
      if (len > 1e-5) {
        nx = dy / len;
        ny = -dx / len;
      }
    }
    for (let j = 0; j < count; j++) {
      const a = pairs[j * 2] * 3,
        b = pairs[j * 2 + 1] * 3,
        i = j * 3;
      for (let k = 0; k < 3; ++k) {
        starts[i + k] = positions[a + k];
        ends[i + k] = positions[b + k];
      }
      // The first position is the origin of move zero.
      const move = pairs[2 * j + 1] - 1;
      if (support?.[move]) flags[j] = 1;
      tones[j] = flowTone(flow?.[move], range);
      bounds.expandByPoint(point.fromArray(positions, a));
      bounds.expandByPoint(point.fromArray(positions, b));
      if (j === 0 || pairs[j * 2 - 1] !== pairs[j * 2]) direction(a, b);
      joins[4 * j] = nx;
      joins[4 * j + 1] = ny;
      const contiguous = j + 1 < count && pairs[j * 2 + 1] === pairs[j * 2 + 2];
      direction(a, contiguous ? pairs[j * 2 + 3] * 3 : b);
      joins[4 * j + 2] = nx;
      joins[4 * j + 3] = ny;
    }
    const geometry = new THREE.InstancedBufferGeometry();
    geometry.setIndex(indices);
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(xyz, 3));
    geometry.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
    geometry.setAttribute("beadStart", new THREE.InstancedBufferAttribute(starts, 3));
    geometry.setAttribute("beadEnd", new THREE.InstancedBufferAttribute(ends, 3));
    geometry.setAttribute("sideNormals", new THREE.InstancedBufferAttribute(joins, 4));
    geometry.setAttribute("support", new THREE.InstancedBufferAttribute(flags, 1));
    geometry.setAttribute("flowTone", new THREE.InstancedBufferAttribute(tones, 1, true));
    geometry.instanceCount = count;
    geometry.boundingBox = bounds.expandByVector(
      new THREE.Vector3(bead * 0.5, bead * 0.5, layer * 0.56),
    );
    geometry.boundingSphere = bounds.getBoundingSphere(new THREE.Sphere());
    const material = coilMaterial(true);
    bounds.getCenter(material.uniforms.middle.value);
    material.uniforms.tall.value = Math.max(1, bounds.max.z - bounds.min.z);
    material.uniforms.openWork.value = !!openWork;
    return new THREE.Mesh(geometry, material);
  }
  // Draw the shadow on the mounting plane, in wall coordinates. Use the
  // planner's joint mask so an omitted tile or an opening casts no shadow.
  // Two penumbras avoid another full-resolution render pass during orbit.
  function wallShadow(grid, margin) {
    const { columns, rows, joint, width_mm: width, height_mm: height } = grid;
    const scale = 1024 / (Math.max(width, height) + 2 * margin);
    const w = Math.max(1, Math.round(scale * width)),
      h = Math.max(1, Math.round(scale * height));
    const mask = document.createElement("canvas");
    mask.width = w;
    mask.height = h;
    const ink = mask.getContext("2d");
    const tile = ink.createImageData(w, h);
    for (let y = 0, p = 0; y < h; y++) {
      const row = Math.min(rows - 1, Math.floor(((h - y - 0.5) * rows) / h));
      for (let x = 0; x < w; x++, p += 4) {
        if (!joint[row * columns + Math.floor(((x + 0.5) * columns) / w)]) tile.data[p + 3] = 255;
      }
    }
    ink.putImageData(tile, 0, 0);
    const result = document.createElement("canvas");
    const pad = Math.ceil(margin * scale);
    result.width = w + 2 * pad;
    result.height = h + 2 * pad;
    const ctx = result.getContext("2d");
    // The mask is drawn off the surface, leaving only the translucent shadows.
    for (const [dx, dy, blur, opacity] of [
      [1.4, 3, 7, 0.32],
      [9, 16, 26, 0.28],
    ]) {
      ctx.shadowColor = "rgba(65,37,20," + opacity + ")";
      ctx.shadowOffsetX = dx + w + pad;
      ctx.shadowOffsetY = dy;
      ctx.shadowBlur = blur;
      ctx.drawImage(mask, -w, pad);
    }
    return new THREE.CanvasTexture(result);
  }

  window.claylineFinish = Object.freeze({
    coat, coilMaterial, deposits, flowTone, flowColorRgb, flowGradient, wallShadow,
  });
})();
