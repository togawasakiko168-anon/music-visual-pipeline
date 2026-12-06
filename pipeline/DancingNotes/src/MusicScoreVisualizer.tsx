import React, {useEffect, useLayoutEffect, useMemo, useState} from 'react';
import {
  AbsoluteFill,
  Audio,
  Sequence,
  continueRender,
  delayRender,
  cancelRender,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import {ThreeCanvas} from '@remotion/three';
import {useThree, useStore} from '@react-three/fiber';
import * as THREE from 'three';
import {EffectComposer} from 'three/examples/jsm/postprocessing/EffectComposer.js';
import {RenderPass} from 'three/examples/jsm/postprocessing/RenderPass.js';
import {UnrealBloomPass} from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import {BokehPass} from 'three/examples/jsm/postprocessing/BokehPass.js';
import {OutputPass} from 'three/examples/jsm/postprocessing/OutputPass.js';
import rawData from './score-data.json';
import type {ScoreData} from './types';
import {STYLE, SCORE_SCALE, NOTE_RING, PERFORMER, TRAIL, CAMERA, POST, LIGHTING, SCENE, ACCENT, SCORE, RENDER} from './config';
import {cameraTrack} from './camera';
import {voiceColor} from './voiceColors';
const rawScore: ScoreData = rawData;

/**
 * Drop exact duplicate note events (identical staff, voice, pitch and time).
 * Such duplicates draw two sparkle rings at the same pixel position, which reads as one
 * over-bright blob. Notes that repeat the same pitch at a different time — or share a time
 * at a different pitch — are real musical events and are kept untouched.
 */
const dedupeActivations = (list: Activation[]): Activation[] => {
  const seen = new Set<string>();
  const out: Activation[] = [];
  for (const a of list) {
    const key = `${a.staff}|${a.voice ?? '1'}|${a.pitch}|${a.time.toFixed(6)}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(a);
  }
  return out;
};

const data: ScoreData = {...rawScore, activations: dedupeActivations(rawScore.activations)};
import {
  INTRO_FRAMES,
  activeRingsAt,
  groupLandings,
  isFrozenWindow,
  jumpInside,
  performanceAt,
  stateAt,
  type Activation,
} from './performance';

const S = SCORE_SCALE;

const voiceGroups = (() => {
  const buckets = new Map<string, Activation[]>();
  for (const a of data.activations) {
    const k = `${a.staff}|${a.voice ?? '1'}`;
    const arr = buckets.get(k) ?? [];
    arr.push(a);
    buckets.set(k, arr);
  }
  return [...buckets.entries()]
    .sort((a, b) => a[0].localeCompare(b[0]))
    .map(([key, arr], i) => ({
      key,
      color: voiceColor(arr[0].staff, arr[0].voice),
      landings: groupLandings(arr, arr[0].staff),
    }));
})();
console.log('VOICE-CODE-V3', JSON.stringify(voiceGroups.map((g) => [g.key, g.color.getHexString(), g.landings.length])));


// SVG is engraved from MusicXML. Rasterization happens only at GPU texture upload,
// retaining the same viewBox transform as the measured SVG notehead coordinates.
const useScoreTexture = () => {
  const [texture, setTexture] = useState<THREE.CanvasTexture | null>(null);
  const [handle] = useState(() => delayRender('Load engraved MusicXML SVG'));
  useEffect(() => {
    let disposed = false;
    let result: THREE.CanvasTexture | undefined;
    fetch(staticFile(data.svgPath))
      .then((r) => r.text())
      .then((svg) => {
        const image = new Image();
        const doc = new DOMParser().parseFromString(svg, 'image/svg+xml');
        if (doc.querySelector('parsererror')) throw new Error('Invalid score SVG');
        doc.documentElement.setAttribute('width', String(data.width*RENDER.texture.supersample));
        doc.documentElement.setAttribute('height', String(data.height*RENDER.texture.supersample));
        const url = URL.createObjectURL(new Blob(
          [new XMLSerializer().serializeToString(doc.documentElement)],
          {type:'image/svg+xml'},
        ));
        image.onload = () => {
          const canvas = document.createElement('canvas');
          canvas.width = data.width * RENDER.texture.supersample;
          canvas.height = (data.height + RENDER.texture.extraHeight) * RENDER.texture.supersample;
          const ctx = canvas.getContext('2d')!;
          ctx.fillStyle = SCORE.paper.texture;
          ctx.fillRect(0, 0, canvas.width, canvas.height);
          ctx.drawImage(image, 0, 400, data.width * RENDER.texture.supersample, data.height * RENDER.texture.supersample);
          ctx.fillStyle = SCORE.textColor;
          ctx.textAlign = 'center';
          ctx.font = `${SCORE.titlePx}px ${SCORE.fontFamily}`;
          ctx.fillText(data.title, canvas.width/2, SCORE.text.y[0]);
          ctx.font = `${SCORE.subtitlePx}px ${SCORE.fontFamily}`;
          ctx.fillText(data.subtitle, canvas.width/2, SCORE.text.y[1]);
          ctx.font = `${SCORE.composerPx}px ${SCORE.fontFamily}`;
          ctx.textAlign = 'right';
          ctx.fillText(data.composer, canvas.width-SCORE.text.xFromRight, SCORE.text.y[2]);
          result = new THREE.CanvasTexture(canvas);
          result.colorSpace = THREE.SRGBColorSpace;
          result.anisotropy = RENDER.texture.anisotropy;
          result.needsUpdate = true;
          URL.revokeObjectURL(url);
          if (!disposed) setTexture(result);
          else result.dispose();
          continueRender(handle);
        };
        image.onerror = () => {
          URL.revokeObjectURL(url);
          cancelRender(new Error('Score SVG failed to load'));
        };
        image.src = url;
      })
      .catch(cancelRender);
    return () => {
      disposed = true;
      result?.dispose();
    };
  }, [handle]);
  return texture;
};

const glowTexture = () => {
  const canvas = document.createElement('canvas');
  canvas.width = 128;
  canvas.height = 128;
  const c = canvas.getContext('2d')!;
  const g = c.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, 'rgba(255,255,255,0.6)');
  g.addColorStop(0.23, 'rgba(255,255,255,0.25)');
  g.addColorStop(0.6, 'rgba(255,255,255,0.05)');
  g.addColorStop(1, 'rgba(255,255,255,0)');
  c.fillStyle = g;
  c.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(canvas);
};





const NoteRing: React.FC<{note: Activation; t: number}> = ({note, t}) => {
  const age = t - note.time;
  // Transient landing cue only: feels like a ripple, never a persistent outline.
  if (age < 0 || age > NOTE_RING.lifetime) return null;
  const sustain = note.kind === 'sustain';
  const flash = Math.exp(-age / NOTE_RING.flashDecay) * (sustain ? 0.4 : 1);
  const fade = Math.max(0, 1 - age / NOTE_RING.lifetime) ** 1.6;
  const expansion = 1 + NOTE_RING.expand * (1 - Math.exp(-age / NOTE_RING.expandDecay));
  const color = voiceColor(note.staff, note.voice)
    .clone()
    .multiplyScalar((1.05 + 3.6 * flash) * (note.velocity / 80));
  return (
    <group
      position={[note.x * S, 0.028, note.y * S]}
      rotation={[-Math.PI / 2, 0, 0]}
      scale={expansion}
    >
      <mesh>
        <ringGeometry args={[0.142, 0.168, 64]} />
        <meshBasicMaterial
          color={color}
          transparent
          opacity={fade * (sustain ? 0.8 : 1)}
          toneMapped={false}
          depthWrite={false}
        />
      </mesh>
      <mesh position={[0, 0, 0.001]} scale={1 + 0.3 * (1 - flash)}>
        <ringGeometry args={[0.179, 0.19, 64]} />
        <meshBasicMaterial
          color={color}
          transparent
          opacity={flash * NOTE_RING.outerOpacity}
          toneMapped={false}
          depthWrite={false}
        />
      </mesh>
    </group>
  );
};

const smoothstep01 = (x: number) => {
  const t = Math.min(1, Math.max(0, x));
  return t * t * (3 - 2 * t);
};

// Lookdev switch for segment-end fading. 0 = A (off), 1 = B (mild), 2 = C (strong).
// Only vertex alpha is affected; geometry, width, colour and breaks must stay identical.
const TRAIL_FADE = {mode: 0, headFrac: 0.10, tailFrac: 0.10};

// One continuous camera-aligned ribbon. Path sampling is independent of note brightness.
const getStarTexture = (() => {
  let cached: THREE.Texture | null = null;
  return () => {
    if (cached) return cached;
    const S = 256, c0 = S / 2;
    const c = document.createElement('canvas');
    c.width = S; c.height = S;
    const g = c.getContext('2d')!;
    const tips: [number, number, number][] = [
      [0, -1, 116],   // up
      [1, 0, 74],     // right
      [0, 1, 116],    // down
      [-1, 0, 74],    // left
    ];
    g.beginPath();
    tips.forEach(([dx, dy, len], i) => {
      const x = c0 + dx * len, y = c0 + dy * len;
      if (i === 0) g.moveTo(x, y);
      else g.quadraticCurveTo(c0, c0, x, y);
    });
    g.quadraticCurveTo(c0, c0, c0, c0 - 116);
    g.closePath();
    const grad = g.createRadialGradient(c0, c0, 0, c0, c0, 120);
    grad.addColorStop(0, 'rgba(255,252,244,0.92)');
    grad.addColorStop(0.25, 'rgba(255,240,208,0.5)');
    grad.addColorStop(0.62, 'rgba(255,226,180,0.14)');
    grad.addColorStop(1, 'rgba(255,226,180,0)');
    g.fillStyle = grad;
    g.fill();
    const core = g.createRadialGradient(c0, c0, 0, c0, c0, 22);
    core.addColorStop(0, 'rgba(255,255,255,0.85)');
    core.addColorStop(1, 'rgba(255,242,214,0)');
    g.fillStyle = core;
    g.beginPath(); g.arc(c0, c0, 22, 0, Math.PI * 2); g.fill();
    cached = new THREE.CanvasTexture(c);
    return cached;
  };
})();

const Trail: React.FC<{landings: Activation[]; color: THREE.Color; t: number}> = ({landings, color, t}) => {
  const camera = useThree((s) => s.camera);
  const T = TRAIL.seconds, N = RENDER.trailSamples;
  const geom = useMemo(() => {
    if (t <= 0) return null;
    // Exact interval test: no note boundary inside the window, the pair is a rest, entry not started.
    if (isFrozenWindow(landings, t, T)) return null;

    // No history exists before t = 0: drop samples clamped to 0 (they can only make zero-area quads).
    const i0 = Math.max(0, Math.ceil(N * (1 - t / T)));
    const pts: THREE.Vector3[] = [];
    const sts: ReturnType<typeof stateAt>[] = [];
    const tss: number[] = [];
    for (let i = i0; i <= N; i++) {
      const ts = Math.max(0, t - T * (1 - i / N));
      pts.push(new THREE.Vector3(...performanceAt(landings, ts).position));
      sts.push(stateAt(landings, ts));
      tss.push(ts);
    }
    const pos: number[] = [];
    const col: number[] = [];
    const idx: number[] = [];
    const prevSide = new THREE.Vector3(1, 0, 0);
    let base = 0;
    let count = 0;
    let moved = false;
    for (let k = 1; k < pts.length; k++) {
      if (pts[k].distanceTo(pts[k - 1]) > 1e-6) { moved = true; break; }
    }
    if (!moved) return null;
    // Event density depends only on (landings, t): compute once, not 65 times.
    const dense = Math.max(0, landings.filter((l) => l.time <= t && t - l.time < T).length - TRAIL.fade.densityN);
    const atten = 1 / (1 + TRAIL.fade.densityK * dense);
    // Segment layout (one break per real position jump). Fade is per-segment, never across a break.
    const breaks: boolean[] = new Array(pts.length).fill(false);
    for (let k = 1; k < pts.length; k++) breaks[k] = jumpInside(landings, tss[k - 1], tss[k]);
    const segStart: number[] = new Array(pts.length).fill(0);
    const segEnd: number[] = new Array(pts.length).fill(pts.length - 1);
    let s0 = 0;
    for (let k = 0; k < pts.length; k++) {
      if (k > 0 && breaks[k]) s0 = k;
      segStart[k] = s0;
    }
    s0 = pts.length - 1;
    for (let k = pts.length - 1; k >= 0; k--) {
      if (k < pts.length - 1 && breaks[k + 1]) s0 = k;
      segEnd[k] = s0;
    }
    for (let k = 0; k < pts.length; k++) {
      const p = pts[k];
      // Ramp across the history that actually exists, so a truncated window still fades to zero.
      const u = pts.length > 1 ? k / (pts.length - 1) : 0;
      if (k > 0 && breaks[k]) { base += count; count = 0; }
      const tangent = pts[Math.min(pts.length - 1, k + 1)].clone().sub(pts[Math.max(0, k - 1)]).normalize();
      const view = camera.position.clone().sub(p).normalize();
      const side = new THREE.Vector3().crossVectors(tangent, view);
      if (side.lengthSq() < 1e-8) side.copy(prevSide);
      else {
        side.normalize();
        if (side.dot(prevSide) < 0) side.negate();
      }
      prevSide.copy(side);
      const w = TRAIL.shape.width * (TRAIL.shape.taper[0] + TRAIL.shape.taper[1] * smoothstep01(u));
      // Segment-local fade: affects alpha ONLY. Width, colour, position and break set are untouched.
      let segFade = 1;
      if (TRAIL_FADE.mode > 0) {
        const len = segEnd[k] - segStart[k] + 1;
        if (len >= 4) {                     // very short segments keep full alpha
          const v = (k - segStart[k]) / (len - 1);
          const fh = smoothstep01(Math.min(1, v / TRAIL_FADE.headFrac));
          const ft = smoothstep01(Math.min(1, (1 - v) / TRAIL_FADE.tailFrac));
          segFade = fh * ft;
        }
      }
      const a = TRAIL.fade.opacity * Math.pow(smoothstep01(u), TRAIL.fade.falloffExp) * atten * segFade;
      pos.push(p.x + side.x * w, p.y + side.y * w, p.z + side.z * w);
      pos.push(p.x - side.x * w, p.y - side.y * w, p.z - side.z * w);
      col.push(color.r, color.g, color.b, a, color.r, color.g, color.b, a);
      if (count > 0) {
        const b = base + count;
        idx.push(b - 2, b - 1, b, b - 1, b + 1, b);
      }
      count += 2;
    }
    if (idx.length === 0) return null;
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(col, 4));
    g.setIndex(idx);
    return g;
  }, [t, landings, color, camera]);
  useEffect(() => () => { geom?.dispose(); }, [geom]);
  if (!geom) return null;
  return (
    <mesh geometry={geom}>
      <meshBasicMaterial
        vertexColors
        transparent
        depthWrite={false}
        toneMapped={false}
        side={THREE.DoubleSide}
        blending={THREE.AdditiveBlending}
      />
    </mesh>
  );
};

const Performer: React.FC<{
  landings: Activation[];
  color: THREE.Color;
  t: number;
  glow: THREE.Texture;
}> = ({landings, color, t, glow}) => {
  if (!landings.length) return null;
  const motion = performanceAt(landings, t);

  const core = color
    .clone()
    .lerp(new THREE.Color('white'), 0.10)
    .multiplyScalar(motion.landed ? PERFORMER.brightness.landed : PERFORMER.brightness.flight);
  const power = motion.landed ? 1 : PERFORMER.brightness.flightLight;
  // Gentle size response to velocity: ~10-15% spread, brightness carries the dynamics.
  const vel = Math.min(1, (motion.to?.velocity ?? 80) / 127);
  const vscale = PERFORMER.size.base + PERFORMER.size.velocityGain * vel;
  // Accent sparkle: only strong, sustained notes - deterministic, no randomness.
  const landedNote = motion.departing ? motion.from : motion.to;
  const accent = motion.landed && landedNote && landedNote.velocity >= ACCENT.velocityMin && landedNote.duration >= ACCENT.durationMin;
  // Deterministic cap: only every third qualifying scoreId gets a star.
  const starGate = accent;
  const accentAge = starGate ? t - landedNote.time : 99;
  const sparkle = starGate ? Math.max(0, 1 - accentAge / ACCENT.life) ** ACCENT.decayExp : 0;
  return (
    <group>
      {/* An actual opaque, high-luminance sphere remains legible with Bloom disabled. */}
      <group position={motion.position} visible={motion.opacity > 0}>
        <mesh
          scale={[
            (1 + motion.pulse * 0.075) * vscale,
            (1 - motion.pulse * 0.15) * vscale,
            (1 + motion.pulse * 0.075) * vscale,
          ]}
        >
          <sphereGeometry args={[0.0955, 24, 16]} />
          <meshBasicMaterial color={core} toneMapped={false} transparent opacity={motion.opacity} />
        </mesh>
        <sprite scale={[0.34, 0.34, 1]}>
          <spriteMaterial
            map={glow}
            color={color.clone().multiplyScalar(1.25)}
            transparent
            opacity={0.17 * power * motion.opacity}
            depthWrite={false}
            toneMapped={false}
            blending={THREE.AdditiveBlending}
          />
        </sprite>
        {sparkle > 0.01 && (
          <mesh position={[0, 0.004, 0]} rotation={[-Math.PI / 2, 0, 0]}>
            <planeGeometry args={[1, 1]} />
            <meshBasicMaterial
              map={getStarTexture()}
              color={color.clone().multiplyScalar(1.15)}
              transparent
              opacity={ACCENT.opacity * sparkle * motion.opacity}
              depthWrite={false}
              toneMapped={false}
              blending={THREE.AdditiveBlending}
            />
          </mesh>
        )}
      </group>
      <Trail landings={landings} color={color} t={t} />
      <pointLight
        position={[motion.position[0], 1.25, motion.position[2]]}
        color={color}
        intensity={1.25 * power}
        distance={PERFORMER.light.distance}
        decay={PERFORMER.light.decay}
      />
      <mesh
        position={[motion.position[0], 0.012, motion.position[2]]}
        rotation={[-Math.PI / 2, 0, 0]}
      >
        <planeGeometry args={[PERFORMER.pool.width, PERFORMER.pool.depth]} />
        <meshBasicMaterial
          map={glow}
          color={color}
          transparent
          opacity={PERFORMER.pool.opacity * power}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
          toneMapped={false}
        />
      </mesh>
    </group>
  );
};

const Scene: React.FC<{texture: THREE.Texture}> = ({texture}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = (frame - INTRO_FRAMES) / fps;
  const state = useThree();
  const store = useStore();
  const {camera, gl, scene, size} = state;
  const glow = useMemo(glowTexture, []);
  const pipeline = useMemo(() => {
    const composer = new EffectComposer(gl);
    composer.addPass(new RenderPass(scene, camera));
    const dof = new BokehPass(scene, camera, {
      focus: 17,
      aperture: POST.dof.aperture,
      maxblur: POST.dof.maxblur,
    });
    composer.addPass(dof);
    const bloom = new UnrealBloomPass(
      new THREE.Vector2(size.width, size.height),
      POST.bloom.strength,
      POST.bloom.radius,
      POST.bloom.threshold,
    );
    composer.addPass(bloom);
    composer.addPass(new OutputPass());
    return {composer, dof, bloom};
  }, [gl, scene, camera, size.width, size.height]);
  useLayoutEffect(() => {
    pipeline.composer.setSize(size.width, size.height);
    // Subscribe only to ThreeCanvas's render dispatch. No clock-driven animation.
    const callback = {current: () => pipeline.composer.render(0)};
    return state.internal.subscribe(callback, 1, store);
  }, [pipeline, state, size, store]);
  useLayoutEffect(() => {
    const track = cameraTrack(data.camera,t);
    const x = track.x;
    const dolly = 1 - CAMERA.push * Math.max(0,t) / data.musicDuration;
    const distance = STYLE.cameraDistance * dolly;
    const aimZ = track.z - CAMERA.aim.z;
    camera.position.set(x + CAMERA.aim.x - CAMERA.framing.lateral*distance, CAMERA.framing.height*distance, aimZ + CAMERA.framing.depth*distance);
    camera.up.set(CAMERA.tilt,1,0);
    camera.lookAt(x+CAMERA.aim.x,0,aimZ);
    camera.updateMatrixWorld();
    const focusPoint = new THREE.Vector3(x, 0, track.z).applyMatrix4(
      camera.matrixWorldInverse,
    );
    (pipeline.dof.uniforms as Record<string, THREE.IUniform>).focus.value =
      -focusPoint.z;
    pipeline.bloom.strength =
      POST.accent.base +
      POST.accent.boost *
        Math.max(
          ...data.events.map((n) =>
            t >= n.time ? Math.exp(-(t - n.time) / POST.accent.decay) : 0,
          ),
        );
  }, [t, camera, pipeline]);
  useEffect(() => {
    state.advance(frame / fps);
  }, [frame, fps, state, pipeline]);
  useEffect(
    () => () => {
      glow.dispose();
      pipeline.composer.dispose();
      pipeline.bloom.dispose();
      pipeline.dof.dispose();
    },
    [glow, pipeline],
  );
  return (
    <>
      <color attach="background" args={[SCENE.background]} />\n      <fog attach="fog" args={[SCENE.background, SCENE.fog.near, SCENE.fog.far]} />
      <hemisphereLight args={[LIGHTING.hemisphere.sky, LIGHTING.hemisphere.ground, LIGHTING.hemisphere.intensity]} />
      {/* Restore readable paper while preserving the dark palette and emissive contrast. */}
      <ambientLight intensity={STYLE.ambient} />
      <directionalLight
        position={LIGHTING.key.position as [number, number, number]}
        intensity={STYLE.directional}
        color={LIGHTING.key.color}
      />
      <mesh
        rotation={[-Math.PI / 2, 0, 0]}
        position={[(data.width * S) / 2, -0.006, ((data.height - 100) * S) / 2]}
      >
        <planeGeometry args={[data.width * S, (data.height + 100) * S]} />
        <meshStandardMaterial map={texture} roughness={1} metalness={0} color={SCORE.paper.material} />
      </mesh>
      {/* Blank paper past the last measure. Single-line scores are scrolls, not pages:
          with CAMERA_TAIL_HOLD the camera stops at the final bar, and without this the
          frame would show void to the right of the paper. Data-driven and off by
          default, so existing scenes render byte-identically. */}
      {(data.paperTail ?? 0) > 0 && (
        <mesh
          rotation={[-Math.PI / 2, 0, 0]}
          position={[(data.width + (data.paperTail ?? 0) / 2) * S, -0.006, ((data.height - 100) * S) / 2]}
        >
          <planeGeometry args={[(data.paperTail ?? 0) * S, (data.height + 100) * S]} />
          <meshStandardMaterial roughness={1} metalness={0} color={SCORE.paper.material} />
        </mesh>
      )}
      {/* Ground must cover the score: on a long single-line piece the camera travels
          hundreds of units (BWV 578 reaches x≈596) while this plane was fixed at
          1000 wide centred on x=22, so it ended at x=522 and the frame showed void.
          Only the lateral extent grows, and only when the paper sticks out; depth
          stays 1000 so the sample's geometry is unchanged. */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={SCENE.ground.position as [number, number, number]}>
        <planeGeometry
          args={[
            Math.max(1000, 2 * (data.width * S - (SCENE.ground.position as [number, number, number])[0] + 58)),
            1000,
          ]}
        />
        <meshStandardMaterial color={SCENE.ground.color} roughness={1} />
      </mesh>
      {voiceGroups.map((g) => (
        <Performer key={g.key} landings={g.landings} color={g.color} t={t} glow={glow} />
      ))}
      {activeRingsAt(data.activations, t).map((note) => (
        <NoteRing key={note.eventId} note={note} t={t} />
      ))}
    </>
  );
};

const ReadyVisualizer: React.FC = () => {
  const {width, height} = useVideoConfig();
  const texture = useScoreTexture();
  return (
    <AbsoluteFill style={{background: '#111015'}}>
      {texture && (
        <ThreeCanvas
          width={width}
          height={height}
          frameloop="never"
          dpr={1}
          camera={{fov: CAMERA.fov, near: 0.1, far: 180}}
          gl={{
            antialias: true,
            alpha: false,
            toneMapping: THREE.ACESFilmicToneMapping,
            toneMappingExposure: STYLE.exposure,
            preserveDrawingBuffer: true,
          }}
        >
          <Scene texture={texture} />
        </ThreeCanvas>
      )}
      <AbsoluteFill
        style={{
          pointerEvents: 'none',
          background:
            `radial-gradient(ellipse at 50% 52%, transparent ${SCENE.vignette.clear}%, rgba(7,5,12,.20) ${SCENE.vignette.mid}%, rgba(3,2,7,.5) ${SCENE.vignette.edge}%)`,
        }}
      />
      <Sequence from={INTRO_FRAMES}>
      <Audio
        src={staticFile(data.audioPath)}
      />
      </Sequence>
    </AbsoluteFill>
  );
};

export const MusicScoreVisualizer: React.FC = () => {
  if (!data.activations.length || !data.camera.length) return (
    <AbsoluteFill style={{background:'#19171d',color:'#ddd',justifyContent:'center',alignItems:'center',fontSize:38}}>
      请先按 README 生成自己的谱面、音轨与 score-data.json
    </AbsoluteFill>
  );
  return <ReadyVisualizer />;
};
