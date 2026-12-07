/**
 * 正式渲染的运行时契约（D 组）。
 *
 * 作用：即使有人绕过 render_final.py 直接 `npx remotion render`，
 * 只要数据不满足 P2 v1.3 的 schema / verified 标定 / 证据链 / 时间一致性，
 * 模块加载时就会抛错，渲染不会产出。
 */

export class RenderContractError extends Error {
  code: string;
  constructor(code: string, detail: string) {
    super(`${code}: ${detail}`);
    this.code = code;
  }
}

const finite = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value);

const REQUIRED_THRESHOLDS = {
  coverageMin: 0.9,
  minAnchors: 200,
  residualP95MaxSec: 0.03,
  validationResidualP95MaxSec: 0.03,
  slopeAcceptedRange: [0.95, 1.05] as [number, number],
  maxSegments: 8,
};

const sameThresholds = (value: unknown): boolean => {
  if (!value || typeof value !== 'object') return false;
  const t = value as Record<string, unknown>;
  const range = t.slopeAcceptedRange as unknown;
  return (
    t.coverageMin === REQUIRED_THRESHOLDS.coverageMin &&
    t.minAnchors === REQUIRED_THRESHOLDS.minAnchors &&
    t.residualP95MaxSec === REQUIRED_THRESHOLDS.residualP95MaxSec &&
    t.validationResidualP95MaxSec === REQUIRED_THRESHOLDS.validationResidualP95MaxSec &&
    t.maxSegments === REQUIRED_THRESHOLDS.maxSegments &&
    Array.isArray(range) &&
    range[0] === REQUIRED_THRESHOLDS.slopeAcceptedRange[0] &&
    range[1] === REQUIRED_THRESHOLDS.slopeAcceptedRange[1]
  );
};

const mapCApply = (mapC: any, perf: number): number => {
  const segments = mapC.segments;
  if (mapC.type === 'affine') {
    return segments[0].a * perf + segments[0].b;
  }
  if (perf <= segments[0].p0) return segments[0].a * perf + segments[0].b;
  for (let i = 0; i < segments.length - 1; i++) {
    if (perf >= segments[i].p0 && perf < segments[i + 1].p0) {
      return segments[i].a * perf + segments[i].b;
    }
  }
  const last = segments[segments.length - 1];
  return last.a * perf + last.b;
};

const validateMapC = (mapC: any): void => {
  if (!mapC || (mapC.type !== 'affine' && mapC.type !== 'piecewise-affine')) {
    throw new RenderContractError('EVIDENCE_INVALID', 'mapC type invalid');
  }
  if (mapC.comparability !== 'verified') {
    throw new RenderContractError('UNVERIFIED_CALIBRATION', `comparability=${mapC.comparability}`);
  }
  if (!Array.isArray(mapC.segments) || mapC.segments.length === 0) {
    throw new RenderContractError('EVIDENCE_INVALID', 'segments missing');
  }
  mapC.segments.forEach((s: any, i: number) => {
    if (!finite(s?.p0) || !finite(s?.a) || !finite(s?.b) || s.a <= 0) {
      throw new RenderContractError('EVIDENCE_INVALID', `segment[${i}] invalid`);
    }
  });
  if (mapC.type === 'affine' && mapC.segments.length !== 1) {
    throw new RenderContractError('EVIDENCE_INVALID', 'affine must have one segment');
  }
  if (mapC.type === 'piecewise-affine') {
    for (let i = 0; i < mapC.segments.length - 1; i++) {
      const left = mapC.segments[i];
      const right = mapC.segments[i + 1];
      if (!(right.p0 > left.p0)) {
        throw new RenderContractError('EVIDENCE_INVALID', 'piecewise p0 not increasing');
      }
      const leftEnd = left.a * right.p0 + left.b;
      const rightStart = right.a * right.p0 + right.b;
      if (Math.abs(leftEnd - rightStart) > 1e-6) {
        throw new RenderContractError('EVIDENCE_INVALID', 'piecewise segments not continuous');
      }
    }
  }
  if (mapC.segments.length > REQUIRED_THRESHOLDS.maxSegments) {
    throw new RenderContractError('EVIDENCE_INVALID', 'segment count exceeds maxSegments');
  }
  const [slopeLow, slopeHigh] = REQUIRED_THRESHOLDS.slopeAcceptedRange;
  mapC.segments.forEach((s: any, i: number) => {
    if (s.a < slopeLow || s.a > slopeHigh) {
      throw new RenderContractError('EVIDENCE_INVALID', `segment[${i}].a outside accepted range`);
    }
  });
};

const validateSeries = (series: any[], label: string, mapC: any, duration: number): void => {
  if (!Array.isArray(series)) {
    throw new RenderContractError('INPUT_INVALID', `${label} missing`);
  }
  series.forEach((item: any, i: number) => {
    if (!finite(item?.performanceSec) || !finite(item?.audioSec)) {
      throw new RenderContractError('AUDIO_SEC_INCONSISTENT', `${label}[${i}] missing time`);
    }
    if (item.audioSec < 0 || item.audioSec > duration) {
      throw new RenderContractError(
        'AUDIO_SEC_INCONSISTENT',
        `${label}[${i}].audioSec ${item.audioSec} outside [0, ${duration}]`,
      );
    }
    const expected = mapCApply(mapC, item.performanceSec);
    if (Math.abs(item.audioSec - expected) > 1e-3) {
      throw new RenderContractError(
        'AUDIO_SEC_INCONSISTENT',
        `${label}[${i}].audioSec ${item.audioSec} != mapC(perf) ${expected}`,
      );
    }
  });
};

export type RenderManifest = {
  gate: string;
  schemaVersion: string;
  inputs: {eventsSha256: string; audioSha256: string; eventCount: number};
  output: {dataSha256: string};
};

export const assertRenderable = (doc: any, manifest: RenderManifest): void => {
  if (!doc || typeof doc !== 'object') {
    throw new RenderContractError('INPUT_INVALID', 'render data is not an object');
  }
  if (doc.schemaVersion !== 'p2-v1.3') {
    throw new RenderContractError('LEGACY_SCHEMA', `schemaVersion=${doc.schemaVersion}`);
  }
  validateMapC(doc.mapC);

  const evidence = doc.mapC.evidence;
  if (!evidence || evidence.evidenceVersion !== '1.1') {
    throw new RenderContractError('EVIDENCE_INVALID', 'evidenceVersion missing');
  }
  const inputs = evidence.inputs;
  const shaPattern = /^[0-9a-f]{64}$/i;
  if (!inputs || typeof inputs.audioSha256 !== 'string' ||
      typeof inputs.eventsSha256 !== 'string' ||
      !shaPattern.test(inputs.audioSha256) || !shaPattern.test(inputs.eventsSha256) ||
      !Number.isInteger(inputs.eventCount) || inputs.eventCount <= 0) {
    throw new RenderContractError('EVIDENCE_INVALID', 'evidence.inputs incomplete or invalid');
  }
  if (!Array.isArray(doc.events) || inputs.eventCount !== doc.events.length) {
    throw new RenderContractError(
      'INPUT_IDENTITY_MISMATCH',
      'evidence.inputs.eventCount != render events length',
    );
  }
  if (!doc.provenance || doc.provenance.eventsSha256 !== inputs.eventsSha256 ||
      doc.provenance.eventCount !== inputs.eventCount) {
    throw new RenderContractError('INPUT_IDENTITY_MISMATCH', 'provenance/evidence mismatch');
  }
  if (!sameThresholds(evidence.thresholds)) {
    throw new RenderContractError('EVIDENCE_INVALID', 'thresholds mismatch');
  }

  const split = evidence.splitIds;
  if (!split || !Array.isArray(split.fit) || !Array.isArray(split.valA) || !Array.isArray(split.valB)) {
    throw new RenderContractError('EVIDENCE_INVALID', 'splitIds missing');
  }
  (['fit', 'valA', 'valB'] as const).forEach((name) => {
    const group = split[name];
    if (group.some((id: any) => typeof id !== 'string' || !id)) {
      throw new RenderContractError('EVIDENCE_INVALID', `splitIds.${name} has invalid id`);
    }
    if (new Set(group).size !== group.length) {
      throw new RenderContractError('EVIDENCE_INVALID', `splitIds.${name} has duplicate id`);
    }
  });
  const fit = new Set(split.fit);
  const valA = new Set(split.valA);
  const valB = new Set(split.valB);
  const overlap = [...fit].some((id) => valA.has(id) || valB.has(id)) ||
    [...valA].some((id) => valB.has(id));
  if (overlap) {
    throw new RenderContractError('EVIDENCE_INVALID', 'splitIds overlap');
  }
  const eventIds = new Set((doc.events ?? []).map((e: any) => e.eventId));
  if (eventIds.size !== (doc.events ?? []).length) {
    throw new RenderContractError('EVIDENCE_INVALID', 'duplicate eventId in render events');
  }
  if (eventIds.size !== fit.size + valA.size + valB.size ||
      [...eventIds].some((id) => !fit.has(id) && !valA.has(id) && !valB.has(id))) {
    throw new RenderContractError('EVIDENCE_INVALID', 'splitIds do not cover events');
  }

  if (!manifest) {
    throw new RenderContractError('GATE_NOT_PASSED', 'manifest is required for formal render');
  }
  if (manifest.gate !== 'passed' || manifest.schemaVersion !== 'p2-v1.3') {
    throw new RenderContractError('GATE_NOT_PASSED', 'manifest gate is not passed');
  }
  if (manifest.inputs.eventsSha256 !== inputs.eventsSha256 ||
      manifest.inputs.audioSha256 !== inputs.audioSha256 ||
      manifest.inputs.eventCount !== inputs.eventCount) {
    throw new RenderContractError('INPUT_IDENTITY_MISMATCH', 'manifest inputs mismatch');
  }
  const declared = manifest.output?.dataSha256;
  if (typeof declared !== 'string' || !/^[0-9a-f]{64}$/i.test(declared)) {
    throw new RenderContractError(
      'EVIDENCE_INVALID',
      'manifest.output.dataSha256 missing or not a SHA-256 hex string',
    );
  }

  if (!Array.isArray(doc.events) || doc.events.length === 0) {
    throw new RenderContractError('INPUT_INVALID', 'events empty');
  }
  if (!finite(doc.audio?.durationSec) || doc.audio.durationSec <= 0) {
    throw new RenderContractError('INPUT_INVALID', 'audio.durationSec invalid');
  }
  validateSeries(doc.events, 'events', doc.mapC, doc.audio.durationSec);
  if (doc.camera !== undefined) {
    validateSeries(doc.camera, 'camera', doc.mapC, doc.audio.durationSec);
  }
  if (!Number.isInteger(doc.fps) || doc.fps <= 0) {
    throw new RenderContractError('INPUT_INVALID', 'fps must be a positive integer');
  }
  if (!Number.isInteger(doc.introFrames) || doc.introFrames < 0) {
    throw new RenderContractError('INPUT_INVALID', 'introFrames must be a non-negative integer');
  }
};
