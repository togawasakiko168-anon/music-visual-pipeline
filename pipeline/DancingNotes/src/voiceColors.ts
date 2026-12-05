import * as THREE from 'three';

// Single source of truth. Four registral tiers drawn from gold/blue premium pairs.
const HEX: Record<string, string> = {
  '1|1': '#e8c686', // champagne gold — high
  '1|2': '#c4964f', // antique gold — inner voice
  '2|5': '#4f7dc4', // glaucous blue — low
  '2|6': '#88a7d7', // pale steel blue — inner low
};
const FALLBACK = ['#e8c686', '#c4964f', '#4f7dc4'];
const cache = new Map<string, THREE.Color>();
export const voiceColor = (staff: number, voice?: string): THREE.Color => {
  const key = `${staff}|${voice ?? '1'}`;
  let c = cache.get(key);
  if (!c) { c = new THREE.Color(HEX[key] ?? FALLBACK[cache.size % 3]); cache.set(key, c); }
  return c;
};