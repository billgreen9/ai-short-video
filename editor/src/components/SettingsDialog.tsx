import { IMAGE_DEFAULT_SIZE, IMAGE_RATIOS, IMAGE_SIZES, formatImageSize } from '../lib/imageSizes';
import {
  IMAGE_MODEL_OPTIONS,
  VIDEO_ENGINE_OPTIONS,
  VIDEO_RATIOS,
  VIDEO_RESOLUTIONS,
  useSettingsStore,
} from '../store/settingsStore';
import { IconX } from './icons';

interface SettingsDialogProps {
  onClose: () => void;
}

/** 全局生成默认设置：只影响之后新建的图片/视频节点 */
export function SettingsDialog({ onClose }: SettingsDialogProps) {
  const settings = useSettingsStore();
  const setSetting = useSettingsStore((state) => state.setSetting);
  const reset = useSettingsStore((state) => state.reset);

  const imageSizes = IMAGE_SIZES[settings.imageRatio] ?? [];
  const imageSize = imageSizes.includes(settings.imageSize)
    ? settings.imageSize
    : IMAGE_DEFAULT_SIZE[settings.imageRatio] ?? imageSizes[0] ?? '';
  const videoResolutions = VIDEO_RESOLUTIONS[settings.videoEngine] ?? VIDEO_RESOLUTIONS.ffmpeg;

  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal settings-modal" onClick={(event) => event.stopPropagation()}>
        <button className="settings-close" title="关闭" onClick={onClose}>
          <IconX size={15} />
        </button>
        <h3>生成默认设置</h3>
        <p className="modal-sub">新建图片 / 视频节点时使用这些默认值，已有节点不受影响。</p>

        <div className="settings-section">
          <div className="settings-section-title">图片默认</div>
          <label className="settings-row">
            <span>模型</span>
            <select
              value={settings.imageModel}
              onChange={(event) => setSetting('imageModel', event.target.value)}
            >
              {IMAGE_MODEL_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label className="settings-row">
            <span>画面比例</span>
            <select
              value={settings.imageRatio}
              onChange={(event) => setSetting('imageRatio', event.target.value)}
            >
              {IMAGE_RATIOS.map((ratio) => (
                <option key={ratio} value={ratio}>
                  {ratio}
                </option>
              ))}
            </select>
          </label>
          <label className="settings-row">
            <span>尺寸</span>
            <select
              value={imageSize}
              onChange={(event) => setSetting('imageSize', event.target.value)}
            >
              {imageSizes.map((size) => (
                <option key={size} value={size}>
                  {formatImageSize(size)}
                  {size === IMAGE_DEFAULT_SIZE[settings.imageRatio] ? '（默认）' : ''}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="settings-section">
          <div className="settings-section-title">视频默认</div>
          <label className="settings-row">
            <span>引擎</span>
            <select
              value={settings.videoEngine}
              onChange={(event) => setSetting('videoEngine', event.target.value)}
            >
              {VIDEO_ENGINE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <div className="settings-row settings-row-duo">
            <label>
              <span>比例</span>
              <select
                value={settings.videoRatio}
                onChange={(event) => setSetting('videoRatio', event.target.value)}
              >
                {VIDEO_RATIOS.map((ratio) => (
                  <option key={ratio} value={ratio}>
                    {ratio}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>分辨率</span>
              <select
                value={settings.videoResolution}
                onChange={(event) => setSetting('videoResolution', event.target.value)}
              >
                {videoResolutions.map((resolution) => (
                  <option key={resolution} value={resolution}>
                    {resolution}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>时长</span>
              <input
                type="number"
                min={1}
                max={30}
                value={settings.videoDuration}
                onChange={(event) => setSetting('videoDuration', Number(event.target.value))}
              />
            </label>
          </div>
        </div>

        <div className="modal-actions settings-actions">
          <button onClick={reset}>恢复默认</button>
          <button className="primary" onClick={onClose}>
            完成
          </button>
        </div>
      </div>
    </div>
  );
}
