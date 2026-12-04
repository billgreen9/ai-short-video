/** 图片节点的尺寸白名单（与后端 executor.IMAGE_SIZES 保持一致） */
export const IMAGE_SIZES: Record<string, string[]> = {
  '16:9': ['256x144', '480x270', '640x360', '854x480', '960x540', '1280x720', '1920x1080'],
  '9:16': ['144x256', '270x480', '360x640', '480x854', '540x960', '720x1280', '1080x1920'],
  '1:1': ['320x320', '480x480', '512x512', '720x720', '1024x1024', '1280x1280', '1920x1920'],
  '4:3': ['640x480'],
  '3:4': ['480x640'],
};

export const IMAGE_DEFAULT_SIZE: Record<string, string> = {
  '16:9': '854x480',
  '9:16': '480x854',
  '1:1': '480x480',
  '4:3': '640x480',
  '3:4': '480x640',
};

export const IMAGE_RATIOS = Object.keys(IMAGE_SIZES);

export const formatImageSize = (size: string) => size.replace('x', ' × ');

/** 取该比例下合法的尺寸：无效时回退到该比例的默认尺寸 */
export function pickImageSize(ratio: string, size: unknown): string {
  const options = IMAGE_SIZES[ratio] ?? [];
  const value = String(size ?? '');
  if (options.includes(value)) return value;
  return IMAGE_DEFAULT_SIZE[ratio] ?? options[0] ?? '854x480';
}
