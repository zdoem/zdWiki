export type Point3 = {x: number; y: number; z: number};
export type Camera3 = {yaw: number; pitch: number; roll: number; zoom: number};
export const DEFAULT_CAMERA: Camera3 = {yaw: 25, pitch: -15, roll: 0, zoom: 1};
export function project3d(point: Point3, camera: Camera3) {
  const yaw = camera.yaw * Math.PI / 180, pitch = camera.pitch * Math.PI / 180, roll = camera.roll * Math.PI / 180;
  const x = point.x * Math.cos(yaw) + point.z * Math.sin(yaw);
  const z = -point.x * Math.sin(yaw) + point.z * Math.cos(yaw);
  const y = point.y * Math.cos(pitch) - z * Math.sin(pitch);
  const depth = point.y * Math.sin(pitch) + z * Math.cos(pitch);
  const scale = 850 / (850 + depth) * camera.zoom;
  return {x: 500 + (x * Math.cos(roll) - y * Math.sin(roll)) * scale, y: 320 + (x * Math.sin(roll) + y * Math.cos(roll)) * scale, depth, scale};
}
export function spherePoint(index: number, count: number): Point3 {
  const y = 1 - 2 * (index + 0.5) / Math.max(count, 1);
  const angle = index * Math.PI * (3 - Math.sqrt(5));
  const radius = Math.sqrt(1 - y * y);
  return {x: 245 * radius * Math.cos(angle), y: 245 * y, z: 245 * radius * Math.sin(angle)};
}
